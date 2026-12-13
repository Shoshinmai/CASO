from __future__ import annotations

from dataclasses import replace
from pathlib import Path

import pytest

from agents.terminal.evidence.models import EvidenceProvenance, EvidenceRecord
from agents.terminal.evidence.sqlite_store import SQLiteEvidenceStore
from agents.terminal.evidence.store import EvidenceBackfillCheckpoint
from agents.terminal.retrieval.backfill_runner import EvidenceBackfillRunner
from agents.terminal.retrieval.indexing_coordinator import (
    EvidenceIndexingReport,
    EvidenceProjectionOutcome,
    ProjectionOutcome,
    ProjectionState,
)


def make_evidence(evidence_id: str) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content=f"Evidence content for {evidence_id}",
        provenance=EvidenceProvenance(tool_name="run_terminal"),
        resource_refs=["repo/default.py"],
    )


class FakeIndexingCoordinator:
    def __init__(
        self,
        status_store: SQLiteEvidenceStore,
        *,
        fail_threads: set[str] | None = None,
        status_persistence_errors: bool = False,
    ) -> None:
        self.status_store = status_store
        self.fail_threads = fail_threads or set()
        self.return_status_persistence_errors = status_persistence_errors
        self.calls: list[tuple[str, list[str]]] = []

    async def index_evidence(
        self,
        *,
        evidence_records: list[EvidenceRecord],
        thread_id: str,
        workspace_root: str | Path,
    ) -> EvidenceIndexingReport:
        ids = [item.evidence_id for item in evidence_records]
        self.calls.append((thread_id, ids))

        if thread_id in self.fail_threads:
            raise RuntimeError(f"simulated indexing failure for {thread_id}")

        outcomes = []
        for evidence in evidence_records:
            outcomes.append(
                EvidenceProjectionOutcome(
                    evidence_id=evidence.evidence_id,
                    dense=ProjectionOutcome(state=ProjectionState.INDEXED, document_count=1),
                    lexical=ProjectionOutcome(state=ProjectionState.INDEXED, document_count=1),
                )
            )

            if not self.return_status_persistence_errors:
                await self.status_store.update_indexing_status(
                    thread_id,
                    evidence.evidence_id,
                    dense_status="indexed",
                    lexical_status="indexed",
                )

        errors = (
            ("simulated status persistence failure",)
            if self.return_status_persistence_errors
            else ()
        )
        return EvidenceIndexingReport(
            outcomes=tuple(outcomes),
            status_persistence_errors=errors,
        )


def make_runner(
    store: SQLiteEvidenceStore,
    *,
    page_size: int = 2,
    coordinator: FakeIndexingCoordinator | None = None,
) -> tuple[EvidenceBackfillRunner, FakeIndexingCoordinator]:
    fake = coordinator or FakeIndexingCoordinator(store)
    return (
        EvidenceBackfillRunner(
            evidence_store=store,
            indexing_coordinator=fake,
            workspace_root="test-workspace",
            page_size=page_size,
        ),
        fake,
    )


@pytest.mark.asyncio
async def test_backfill_processes_bounded_pages_and_completes_checkpoint(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    for evidence_id in ("one", "two", "three", "four", "five"):
        await store.add("thread-a", make_evidence(evidence_id))

    runner, coordinator = make_runner(store, page_size=2)
    report = await runner.run()

    assert report.successful
    assert len(report.thread_results) == 1
    result = report.thread_results[0]
    assert (result.status, result.pages_processed, result.evidence_processed) == (
        "completed", 3, 5
    )
    assert [len(ids) for _, ids in coordinator.calls] == [2, 2, 1]

    checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert checkpoint is not None
    assert checkpoint.status == "completed"
    assert checkpoint.last_processed_sequence == checkpoint.high_water_sequence == 5


@pytest.mark.asyncio
async def test_backfill_resumes_failed_checkpoint_and_skips_terminal_projections(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    for evidence_id in ("one", "two", "three", "four"):
        await store.add("thread-a", make_evidence(evidence_id))

    await store.update_indexing_status(
        "thread-a", "one", dense_status="indexed", lexical_status="indexed"
    )
    await store.update_indexing_status(
        "thread-a", "two", dense_status="skipped", lexical_status="indexed"
    )
    checkpoint = await store.get_or_create_backfill_checkpoint(
        "thread-a", high_water_sequence=4
    )
    await store.save_backfill_checkpoint(
        replace(checkpoint, last_processed_sequence=2, status="failed")
    )

    runner, coordinator = make_runner(store, page_size=2)
    report = await runner.run()

    assert report.successful
    assert coordinator.calls == [("thread-a", ["three", "four"])]
    result = report.thread_results[0]
    assert result.evidence_processed == 2
    assert result.status == "completed"


@pytest.mark.asyncio
async def test_completed_checkpoint_is_not_reprocessed(tmp_path: Path):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("one"))
    checkpoint = await store.get_or_create_backfill_checkpoint(
        "thread-a", high_water_sequence=1
    )
    await store.save_backfill_checkpoint(
        replace(
            checkpoint,
            last_processed_sequence=1,
            status="completed",
        )
    )

    runner, coordinator = make_runner(store)
    report = await runner.run()

    assert report.successful
    assert report.thread_results[0].status == "completed"
    assert report.thread_results[0].pages_processed == 0
    assert coordinator.calls == []


@pytest.mark.asyncio
async def test_thread_failure_is_recorded_and_does_not_block_other_threads(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("a-one"))
    await store.add("thread-b", make_evidence("b-one"))

    coordinator = FakeIndexingCoordinator(store, fail_threads={"thread-a"})
    runner, _ = make_runner(store, coordinator=coordinator)
    report = await runner.run()

    assert not report.successful
    results = {item.thread_id: item for item in report.thread_results}
    assert results["thread-a"].status == "failed"
    assert "simulated indexing failure" in (results["thread-a"].error or "")
    assert results["thread-b"].status == "completed"

    failed_checkpoint = await store.get_backfill_checkpoint("thread-a")
    completed_checkpoint = await store.get_backfill_checkpoint("thread-b")
    assert failed_checkpoint is not None and failed_checkpoint.status == "failed"
    assert completed_checkpoint is not None and completed_checkpoint.status == "completed"


@pytest.mark.asyncio
async def test_status_persistence_error_prevents_checkpoint_cursor_advance(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("one"))
    await store.add("thread-a", make_evidence("two"))

    coordinator = FakeIndexingCoordinator(
        store,
        status_persistence_errors=True,
    )
    runner, _ = make_runner(store, coordinator=coordinator)
    report = await runner.run()

    assert not report.successful
    result = report.thread_results[0]
    assert result.status == "failed"
    assert "status persistence failed" in (result.error or "")

    checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert checkpoint is not None
    assert checkpoint.status == "failed"
    assert checkpoint.last_processed_sequence == 0


@pytest.mark.asyncio
async def test_empty_page_before_high_water_fails_without_advancing_cursor(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("one"))

    async def empty_page(*args, **kwargs):
        return []

    monkeypatch.setattr(store, "get_page", empty_page)
    runner, coordinator = make_runner(store)
    report = await runner.run()

    assert not report.successful
    assert report.thread_results[0].status == "failed"
    assert "empty before" in (report.thread_results[0].error or "")
    assert coordinator.calls == []

    checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert checkpoint is not None
    assert checkpoint.last_processed_sequence == 0
    assert checkpoint.status == "failed"


@pytest.mark.asyncio
async def test_evidence_already_terminal_is_not_sent_to_indexer(tmp_path: Path):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("one"))
    await store.add("thread-a", make_evidence("two"))
    for evidence_id in ("one", "two"):
        await store.update_indexing_status(
            "thread-a",
            evidence_id,
            dense_status="indexed",
            lexical_status="skipped",
        )

    runner, coordinator = make_runner(store)
    report = await runner.run()

    assert report.successful
    assert coordinator.calls == []
    assert report.thread_results[0].evidence_processed == 2
    checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert checkpoint is not None and checkpoint.status == "completed"


@pytest.mark.asyncio
async def test_runner_rejects_coordinator_using_different_status_store(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    other_store = SQLiteEvidenceStore(tmp_path / "other.sqlite3")
    coordinator = FakeIndexingCoordinator(other_store)

    with pytest.raises(ValueError, match="same EvidenceStore"):
        make_runner(store, coordinator=coordinator)


@pytest.mark.asyncio
async def test_backfill_rejects_page_larger_than_configured_page_size(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    for evidence_id in ("one", "two", "three"):
        await store.add("thread-a", make_evidence(evidence_id))

    original_get_page = store.get_page

    async def oversized_page(*args, **kwargs):
        # Deliberately violate the requested limit to exercise the runner guard.
        return await original_get_page(
            *args,
            **{**kwargs, "limit": 3},
        )

    monkeypatch.setattr(store, "get_page", oversized_page)
    runner, coordinator = make_runner(store, page_size=2)

    report = await runner.run()

    assert not report.successful
    result = report.thread_results[0]
    assert result.status == "failed"
    assert "larger than the configured page size" in (result.error or "")
    assert coordinator.calls == []

    checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert checkpoint is not None
    assert checkpoint.last_processed_sequence == 0
    assert checkpoint.status == "failed"


@pytest.mark.asyncio
async def test_failed_projection_prevents_checkpoint_cursor_advance(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("one"))

    class FailedProjectionCoordinator:
        status_store = store

        async def index_evidence(
            self,
            *,
            evidence_records: list[EvidenceRecord],
            thread_id: str,
            workspace_root: str | Path,
        ) -> EvidenceIndexingReport:
            outcomes = []
            for evidence in evidence_records:
                await store.update_indexing_status(
                    thread_id,
                    evidence.evidence_id,
                    dense_status="failed",
                    dense_error="simulated dense projection failure",
                    lexical_status="indexed",
                )
                outcomes.append(
                    EvidenceProjectionOutcome(
                        evidence_id=evidence.evidence_id,
                        dense=ProjectionOutcome(
                            state=ProjectionState.FAILED,
                            error="simulated dense projection failure",
                        ),
                        lexical=ProjectionOutcome(
                            state=ProjectionState.INDEXED,
                            document_count=1,
                        ),
                    )
                )
            return EvidenceIndexingReport(outcomes=tuple(outcomes))

    runner = EvidenceBackfillRunner(
        evidence_store=store,
        indexing_coordinator=FailedProjectionCoordinator(),
        workspace_root="test-workspace",
        page_size=2,
    )

    report = await runner.run()

    assert not report.successful
    result = report.thread_results[0]
    assert result.status == "failed"
    assert "did not reach terminal" in (result.error or "")

    checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert checkpoint is not None
    assert checkpoint.last_processed_sequence == 0
    assert checkpoint.status == "failed"


@pytest.mark.asyncio
async def test_backfill_retry_reprocesses_page_after_transient_indexing_failure(
    tmp_path: Path,
):
    store = SQLiteEvidenceStore(tmp_path / "evidence.sqlite3")
    await store.add("thread-a", make_evidence("one"))
    await store.add("thread-a", make_evidence("two"))

    coordinator = FakeIndexingCoordinator(
        store,
        fail_threads={"thread-a"},
    )
    runner, _ = make_runner(store, coordinator=coordinator, page_size=2)

    first_report = await runner.run()

    assert not first_report.successful
    first_checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert first_checkpoint is not None
    assert first_checkpoint.status == "failed"
    assert first_checkpoint.last_processed_sequence == 0

    # Simulate recovery of the indexing dependency and resume the same runner.
    coordinator.fail_threads.clear()
    second_report = await runner.run()

    assert second_report.successful
    assert second_report.thread_results[0].status == "completed"
    assert coordinator.calls == [
        ("thread-a", ["one", "two"]),
        ("thread-a", ["one", "two"]),
    ]

    final_checkpoint = await store.get_backfill_checkpoint("thread-a")
    assert final_checkpoint is not None
    assert final_checkpoint.status == "completed"
    assert final_checkpoint.last_processed_sequence == 2

