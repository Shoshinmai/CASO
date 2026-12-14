from __future__ import annotations

from types import SimpleNamespace

import pytest

from agents.terminal.evidence.models import EvidenceProvenance, EvidenceRecord
from agents.terminal.retrieval.indexing_coordinator import (
    EvidenceIndexingCoordinator,
    ProjectionState,
)
from agents.terminal.retrieval.models import SearchDocument


def _evidence(evidence_id: str = "evidence-1") -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content="The capability returned a useful result.",
        provenance=EvidenceProvenance(
            tool_name="test_capability",
            source_identifier="test-capability:1",
        ),
    )


class _Builder:
    def build(self, *, thread_id, evidence):
        return [
            SearchDocument(
                document_id=f"{evidence.evidence_id}:0",
                evidence_id=evidence.evidence_id,
                text=evidence.content,
                thread_id=thread_id,
                tool_name=evidence.provenance.tool_name,
            )
        ]


class _Indexer:
    def __init__(self, *, should_fail=False):
        self.should_fail = should_fail
        self.calls = []

    async def index_documents(
        self,
        *,
        documents,
        evidence_count,
        thread_id,
        workspace_root,
    ):
        self.calls.append(
            {
                "documents": documents,
                "evidence_count": evidence_count,
                "thread_id": thread_id,
                "workspace_root": workspace_root,
            }
        )
        if self.should_fail:
            raise RuntimeError("projection failed")
        return SimpleNamespace(document_count=len(documents))


class _StatusStore:
    def __init__(self, *, should_fail=False):
        self.should_fail = should_fail
        self.calls = []

    async def update_indexing_status(
        self,
        thread_id,
        evidence_id,
        *,
        dense_status=None,
        dense_error=None,
        lexical_status=None,
        lexical_error=None,
    ):
        self.calls.append((thread_id, evidence_id, dense_status, lexical_status))
        if self.should_fail:
            raise OSError("status database unavailable")


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("dense_fails", "lexical_fails"),
    [
        (False, False),
        (True, False),
        (False, True),
        (True, True),
    ],
)
async def test_dense_and_lexical_projection_failures_are_independent(
    dense_fails,
    lexical_fails,
    tmp_path,
):
    dense = _Indexer(should_fail=dense_fails)
    lexical = _Indexer(should_fail=lexical_fails)
    status_store = _StatusStore()
    coordinator = EvidenceIndexingCoordinator(
        document_builder=_Builder(),
        dense_indexer=dense,
        lexical_indexer=lexical,
        status_store=status_store,
    )

    report = await coordinator.index_evidence(
        evidence_records=[_evidence()],
        thread_id="thread-1",
        workspace_root=tmp_path,
    )

    assert len(dense.calls) == 1
    assert len(lexical.calls) == 1
    assert len(status_store.calls) == 1
    assert status_store.calls[0][0:2] == ("thread-1", "evidence-1")
    outcome = report.outcomes[0]
    assert outcome.dense.state == (
        ProjectionState.FAILED if dense_fails else ProjectionState.INDEXED
    )
    assert outcome.lexical.state == (
        ProjectionState.FAILED if lexical_fails else ProjectionState.INDEXED
    )
    assert report.successful is not (dense_fails or lexical_fails)


@pytest.mark.asyncio
async def test_status_persistence_failure_is_reported_separately(tmp_path):
    dense = _Indexer()
    lexical = _Indexer()
    status_store = _StatusStore(should_fail=True)
    coordinator = EvidenceIndexingCoordinator(
        document_builder=_Builder(),
        dense_indexer=dense,
        lexical_indexer=lexical,
        status_store=status_store,
    )

    report = await coordinator.index_evidence(
        evidence_records=[_evidence()],
        thread_id="thread-2",
        workspace_root=tmp_path,
    )

    assert report.successful is True
    assert report.status_persistence_errors
    assert "status database unavailable" in report.status_persistence_errors[0]
    assert report.outcomes[0].dense.state == ProjectionState.INDEXED
    assert report.outcomes[0].lexical.state == ProjectionState.INDEXED


@pytest.mark.asyncio
async def test_workspace_coordinators_bind_distinct_evidence_status_stores(
    monkeypatch,
    tmp_path,
):
    from agents.terminal.agentic_loop import indexing

    status_store_a = object()
    status_store_b = object()
    resolved_stores = []

    def get_store(workspace_root):
        resolved_stores.append(workspace_root)
        return status_store_a if workspace_root == tmp_path / "workspace-a" else status_store_b

    builder = _Builder()
    dense = _Indexer()
    lexical = _Indexer()

    monkeypatch.setattr(indexing, "get_workspace_evidence_store", get_store)
    monkeypatch.setattr(
        indexing,
        "_shared_indexing_components",
        lambda: (builder, dense, lexical),
    )

    coordinator_a = indexing.create_workspace_indexing_coordinator(
        tmp_path / "workspace-a"
    )
    coordinator_b = indexing.create_workspace_indexing_coordinator(
        tmp_path / "workspace-b"
    )

    assert coordinator_a.status_store is status_store_a
    assert coordinator_b.status_store is status_store_b
    assert coordinator_a.status_store is not coordinator_b.status_store

    async def exercise(coordinator, workspace):
        return await coordinator.index_evidence(
            evidence_records=[_evidence()],
            thread_id="thread-workspace",
            workspace_root=workspace,
        )

    workspace_a = (tmp_path / "workspace-a").resolve()
    workspace_b = (tmp_path / "workspace-b").resolve()
    await exercise(coordinator_a, workspace_a)
    await exercise(coordinator_b, workspace_b)

    assert dense.calls[0]["workspace_root"] == workspace_a
    assert lexical.calls[0]["workspace_root"] == workspace_a
    assert dense.calls[1]["workspace_root"] == workspace_b
    assert lexical.calls[1]["workspace_root"] == workspace_b
    assert resolved_stores == [workspace_a, workspace_b]


class _EmptyBuilder:
    def build(self, *, thread_id, evidence):
        return []


@pytest.mark.asyncio
async def test_empty_searchable_projection_is_skipped_without_indexer_calls(
    tmp_path,
):
    dense = _Indexer()
    lexical = _Indexer()
    status_store = _StatusStore()
    coordinator = EvidenceIndexingCoordinator(
        document_builder=_EmptyBuilder(),
        dense_indexer=dense,
        lexical_indexer=lexical,
        status_store=status_store,
    )

    report = await coordinator.index_evidence(
        evidence_records=[_evidence("empty-evidence")],
        thread_id="thread-empty",
        workspace_root=tmp_path,
    )

    assert dense.calls == []
    assert lexical.calls == []
    assert len(status_store.calls) == 1
    assert status_store.calls[0] == (
        "thread-empty",
        "empty-evidence",
        "skipped",
        "skipped",
    )
    outcome = report.outcomes[0]
    assert outcome.dense.state == ProjectionState.SKIPPED
    assert outcome.lexical.state == ProjectionState.SKIPPED
    assert report.successful is True
