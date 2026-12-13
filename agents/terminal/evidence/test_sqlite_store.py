from __future__ import annotations

import asyncio
import json
import sqlite3
from pathlib import Path

import pytest

from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
)
from agents.terminal.evidence.store import (
    EvidenceBackfillCheckpoint,
    MAX_EVIDENCE_PAGE_SIZE,
)
from agents.terminal.evidence.sqlite_store import SQLiteEvidenceStore


def make_evidence(
    evidence_id: str,
    *,
    tool_name: str = "run_terminal",
    resource_refs: list[str] | None = None,
    content: str | None = None,
) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=content or f"Evidence content for {evidence_id}",
        provenance=EvidenceProvenance(
            tool_name=tool_name,
            attempt=1,
        ),
        resource_refs=resource_refs or ["repo/default.py"],
    )


def create_legacy_database(path: Path) -> None:
    """Create the pre-sequence Evidence schema with stable migration inputs."""
    records = [
        (
            "thread-b",
            "evidence-2",
            "read_file",
            make_evidence("evidence-2", tool_name="read_file").model_dump_json(),
            "2025-01-02 00:00:00",
        ),
        (
            "thread-a",
            "evidence-3",
            "run_terminal",
            make_evidence("evidence-3").model_dump_json(),
            "2025-01-03 00:00:00",
        ),
        (
            "thread-a",
            "evidence-1",
            "run_terminal",
            make_evidence("evidence-1").model_dump_json(),
            "2025-01-01 00:00:00",
        ),
    ]
    connection = sqlite3.connect(path)
    try:
        connection.execute(
            """
            CREATE TABLE evidence_records (
                thread_id TEXT NOT NULL,
                evidence_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                record_json TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                PRIMARY KEY (thread_id, evidence_id)
            )
            """
        )
        connection.executemany(
            """
            INSERT INTO evidence_records (
                thread_id, evidence_id, tool_name, record_json, created_at
            )
            VALUES (?, ?, ?, ?, ?)
            """,
            records,
        )
        connection.commit()
    finally:
        connection.close()


@pytest.mark.asyncio
async def test_store_sequence_is_monotonic_across_threads_and_concurrent_writes(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")

    await asyncio.gather(
        *(
            store.add(
                f"thread-{index % 3}",
                make_evidence(f"evidence-{index}"),
            )
            for index in range(18)
        )
    )

    sequences = []
    for thread_id in ("thread-0", "thread-1", "thread-2"):
        page = await store.get_page(thread_id, limit=MAX_EVIDENCE_PAGE_SIZE)
        sequences.extend(item.store_sequence for item in page)

    assert sorted(sequences) == list(range(1, 19))
    assert len(set(sequences)) == 18


@pytest.mark.asyncio
async def test_upsert_preserves_original_store_sequence(tmp_path: Path):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")

    await store.add("thread-a", make_evidence("first"))
    await store.add("thread-a", make_evidence("second"))

    before = await store.get_page("thread-a", limit=10)
    original_sequence = {
        item.evidence.evidence_id: item.store_sequence
        for item in before
    }

    await store.add(
        "thread-a",
        make_evidence("first", content="Updated authoritative content"),
    )

    after = await store.get_page("thread-a", limit=10)

    assert [item.evidence.evidence_id for item in after] == ["first", "second"]
    assert {
        item.evidence.evidence_id: item.store_sequence
        for item in after
    } == original_sequence
    assert after[0].evidence.content == "Updated authoritative content"


@pytest.mark.asyncio
async def test_legacy_migration_assigns_deterministic_sequences_and_is_idempotent(
    tmp_path: Path,
):
    database_path = tmp_path / "legacy.sqlite3"
    create_legacy_database(database_path)
    store = SQLiteEvidenceStore(database_path)

    first_read = await store.get_page(
        "thread-a",
        limit=MAX_EVIDENCE_PAGE_SIZE,
    )
    thread_b = await store.get_page(
        "thread-b",
        limit=MAX_EVIDENCE_PAGE_SIZE,
    )

    assert [
        (item.evidence.evidence_id, item.store_sequence)
        for item in first_read
    ] == [("evidence-1", 1), ("evidence-3", 3)]
    assert [
        (item.evidence.evidence_id, item.store_sequence)
        for item in thread_b
    ] == [("evidence-2", 2)]

    # Reopening the store must not renumber already-migrated records.
    reopened = SQLiteEvidenceStore(database_path)
    second_read = await reopened.get_page(
        "thread-a",
        limit=MAX_EVIDENCE_PAGE_SIZE,
    )
    assert [
        (item.evidence.evidence_id, item.store_sequence)
        for item in second_read
    ] == [
        (item.evidence.evidence_id, item.store_sequence)
        for item in first_read
    ]

    await reopened.add("thread-c", make_evidence("after-migration"))
    thread_c = await reopened.get_page("thread-c", limit=10)
    assert thread_c[0].store_sequence == 4


@pytest.mark.asyncio
async def test_get_page_uses_exclusive_cursor_inclusive_high_water_and_limit(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    for evidence_id in ("one", "two", "three", "four"):
        await store.add("thread-a", make_evidence(evidence_id))

    first_page = await store.get_page(
        "thread-a",
        after_sequence=0,
        through_sequence=3,
        limit=2,
    )
    assert [
        (item.evidence.evidence_id, item.store_sequence)
        for item in first_page
    ] == [("one", 1), ("two", 2)]

    second_page = await store.get_page(
        "thread-a",
        after_sequence=first_page[-1].store_sequence,
        through_sequence=3,
        limit=2,
    )
    assert [
        (item.evidence.evidence_id, item.store_sequence)
        for item in second_page
    ] == [("three", 3)]

    assert await store.get_page(
        "thread-a",
        after_sequence=3,
        through_sequence=3,
        limit=2,
    ) == []


@pytest.mark.asyncio
async def test_get_page_applies_thread_resource_and_tool_filters(tmp_path: Path):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add(
        "thread-a",
        make_evidence(
            "terminal-match",
            tool_name="run_terminal",
            resource_refs=["repo/target.py"],
        ),
    )
    await store.add(
        "thread-a",
        make_evidence(
            "file-match",
            tool_name="read_file",
            resource_refs=["repo/target.py"],
        ),
    )
    await store.add(
        "thread-a",
        make_evidence(
            "other-resource",
            tool_name="run_terminal",
            resource_refs=["repo/other.py"],
        ),
    )
    await store.add(
        "thread-b",
        make_evidence(
            "other-thread",
            tool_name="run_terminal",
            resource_refs=["repo/target.py"],
        ),
    )

    page = await store.get_page(
        "thread-a",
        resource_ref="repo/target.py",
        tool_name="run_terminal",
        limit=10,
    )

    assert [item.evidence.evidence_id for item in page] == ["terminal-match"]


@pytest.mark.asyncio
async def test_get_page_includes_indexing_status_and_tolerates_missing_status_row(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("with-status"))
    await store.add("thread-a", make_evidence("without-status"))

    await store.update_indexing_status(
        "thread-a",
        "with-status",
        dense_status="indexed",
        lexical_status="skipped",
    )

    connection = sqlite3.connect(store.path)
    try:
        connection.execute(
            """
            DELETE FROM evidence_indexing_status
            WHERE thread_id = ? AND evidence_id = ?
            """,
            ("thread-a", "without-status"),
        )
        connection.commit()
    finally:
        connection.close()

    page = await store.get_page("thread-a", limit=10)
    by_id = {item.evidence.evidence_id: item for item in page}

    assert by_id["with-status"].indexing_status is not None
    assert by_id["with-status"].indexing_status.dense_status == "indexed"
    assert by_id["with-status"].indexing_status.lexical_status == "skipped"
    assert by_id["without-status"].indexing_status is None


@pytest.mark.asyncio
async def test_get_page_rejects_invalid_bounds_and_page_sizes(tmp_path: Path):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")

    with pytest.raises(ValueError, match="after_sequence"):
        await store.get_page("thread-a", after_sequence=-1)

    with pytest.raises(ValueError, match="through_sequence"):
        await store.get_page("thread-a", through_sequence=-1)

    with pytest.raises(ValueError, match="limit"):
        await store.get_page("thread-a", limit=0)

    with pytest.raises(ValueError, match="limit"):
        await store.get_page(
            "thread-a",
            limit=MAX_EVIDENCE_PAGE_SIZE + 1,
        )

    with pytest.raises(ValueError, match="thread_id"):
        await store.get_page("  ")


@pytest.mark.asyncio
async def test_thread_high_water_marks_are_sorted_and_exclude_empty_threads(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-z", make_evidence("z-1"))
    await store.add("thread-a", make_evidence("a-1"))
    await store.add("thread-z", make_evidence("z-2"))

    marks = await store.list_thread_high_water_marks()

    assert [
        (mark.thread_id, mark.high_water_sequence)
        for mark in marks
    ] == [("thread-a", 2), ("thread-z", 3)]


@pytest.mark.asyncio
async def test_checkpoint_creation_is_idempotent_and_preserves_snapshot_boundary(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")

    initial = await store.get_or_create_backfill_checkpoint(
        "thread-a",
        high_water_sequence=12,
    )
    resumed = await store.get_or_create_backfill_checkpoint(
        "thread-a",
        high_water_sequence=99,
    )

    assert resumed == initial
    assert resumed.high_water_sequence == 12
    assert resumed.last_processed_sequence == 0
    assert resumed.status == "pending"


@pytest.mark.asyncio
async def test_checkpoint_cursor_and_status_survive_store_reopen(tmp_path: Path):
    database_path = tmp_path / "evidence.sqlite3"
    store = SQLiteEvidenceStore(database_path)
    checkpoint = await store.get_or_create_backfill_checkpoint(
        "thread-a",
        high_water_sequence=10,
    )

    updated = await store.save_backfill_checkpoint(
        EvidenceBackfillCheckpoint(
            thread_id=checkpoint.thread_id,
            high_water_sequence=checkpoint.high_water_sequence,
            last_processed_sequence=6,
            status="in_progress",
            created_at=checkpoint.created_at,
            updated_at=checkpoint.updated_at,
        )
    )

    reopened = SQLiteEvidenceStore(database_path)
    persisted = await reopened.get_backfill_checkpoint("thread-a")

    assert persisted == updated
    assert persisted is not None
    assert persisted.last_processed_sequence == 6
    assert persisted.status == "in_progress"


@pytest.mark.asyncio
async def test_checkpoint_rejects_high_water_changes_and_backward_cursor(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    checkpoint = await store.get_or_create_backfill_checkpoint(
        "thread-a",
        high_water_sequence=10,
    )
    progressed = await store.save_backfill_checkpoint(
        EvidenceBackfillCheckpoint(
            thread_id="thread-a",
            high_water_sequence=10,
            last_processed_sequence=5,
            status="in_progress",
            created_at=checkpoint.created_at,
            updated_at=checkpoint.updated_at,
        )
    )

    with pytest.raises(ValueError, match="high-water sequence cannot be changed"):
        await store.save_backfill_checkpoint(
            EvidenceBackfillCheckpoint(
                thread_id="thread-a",
                high_water_sequence=11,
                last_processed_sequence=5,
                status="in_progress",
                created_at=progressed.created_at,
                updated_at=progressed.updated_at,
            )
        )

    with pytest.raises(ValueError, match="cannot move backwards"):
        await store.save_backfill_checkpoint(
            EvidenceBackfillCheckpoint(
                thread_id="thread-a",
                high_water_sequence=10,
                last_processed_sequence=4,
                status="in_progress",
                created_at=progressed.created_at,
                updated_at=progressed.updated_at,
            )
        )


@pytest.mark.asyncio
async def test_checkpoint_must_reach_high_water_before_completion_and_cannot_regress(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    checkpoint = await store.get_or_create_backfill_checkpoint(
        "thread-a",
        high_water_sequence=10,
    )

    with pytest.raises(ValueError, match="before reaching its high-water"):
        await store.save_backfill_checkpoint(
            EvidenceBackfillCheckpoint(
                thread_id="thread-a",
                high_water_sequence=10,
                last_processed_sequence=9,
                status="completed",
                created_at=checkpoint.created_at,
                updated_at=checkpoint.updated_at,
            )
        )

    completed = await store.save_backfill_checkpoint(
        EvidenceBackfillCheckpoint(
            thread_id="thread-a",
            high_water_sequence=10,
            last_processed_sequence=10,
            status="completed",
            created_at=checkpoint.created_at,
            updated_at=checkpoint.updated_at,
        )
    )
    assert completed.status == "completed"

    with pytest.raises(ValueError, match="cannot return to an unfinished state"):
        await store.save_backfill_checkpoint(
            EvidenceBackfillCheckpoint(
                thread_id="thread-a",
                high_water_sequence=10,
                last_processed_sequence=10,
                status="in_progress",
                created_at=completed.created_at,
                updated_at=completed.updated_at,
            )
        )
