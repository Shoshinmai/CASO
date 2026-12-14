from __future__ import annotations

from types import SimpleNamespace

import pytest

from agents.terminal.agentic_loop import agentic_loop_operations as operations
from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
)
from agents.terminal.evidence.models import EvidenceProvenance, EvidenceRecord
from agents.terminal.observer.agentic_loop_observation_models import (
    ToolExecutionOutcome,
)


class _Capability:
    name = "test_capability"

    async def ainvoke(self, arguments):
        return {"answer": "original payload"}


def _decision() -> AgenticLoopDecision:
    return AgenticLoopDecision(
        action=AgenticLoopAction.CAPABILITY,
        rationale="Exercise the capability execution boundary.",
        capability_name="test_capability",
        arguments={},
    )


def _patch_artifact_store(monkeypatch):
    monkeypatch.setattr(
        operations.artifact_store,
        "save_tool_result",
        lambda **kwargs: "artifact-test",
    )
    monkeypatch.setattr(
        operations.artifact_store,
        "get",
        lambda artifact_id: object(),
    )


@pytest.mark.asyncio
async def test_execute_selected_capability_indexes_only_after_evidence_persistence(
    monkeypatch,
    tmp_path,
):
    _patch_artifact_store(monkeypatch)
    events = []
    evidence = EvidenceRecord(
        evidence_id="evidence-1",
        content="Persisted capability evidence.",
        provenance=EvidenceProvenance(
            tool_name="test_capability",
            source_identifier="test-capability:1",
        ),
    )

    async def retain(**kwargs):
        events.append(("persist", kwargs["raw_result"]))
        return evidence

    async def index(**kwargs):
        assert kwargs["evidence_records"][0] is evidence
        events.append(("index", kwargs["evidence_records"][0].evidence_id))
        return SimpleNamespace(outcomes=(), status_persistence_errors=())

    monkeypatch.setattr(operations, "retain_agentic_loop_evidence", retain)
    monkeypatch.setattr(
        "agents.terminal.agentic_loop.indexing.index_persisted_evidence",
        index,
        raising=False,
    )

    step = await operations.execute_selected_capability(
        _decision(),
        capabilities=[_Capability()],
        sequence=1,
        thread_id="thread-1",
        goal="test",
        workspace_root=str(tmp_path),
    )

    assert events == [
        ("persist", {"answer": "original payload"}),
        ("index", "evidence-1"),
    ]
    assert step.raw_result == {"answer": "original payload"}
    assert step.tool_result.outcome == ToolExecutionOutcome.RETURNED
    assert step.tool_result.evidence_id == "evidence-1"


@pytest.mark.asyncio
async def test_indexing_failure_does_not_change_returned_capability_result(
    monkeypatch,
    tmp_path,
):
    _patch_artifact_store(monkeypatch)
    evidence = SimpleNamespace(evidence_id="evidence-2")
    indexed = []

    async def retain(**kwargs):
        return evidence

    async def index(**kwargs):
        indexed.append(kwargs["evidence_records"][0].evidence_id)
        raise RuntimeError("projection backend unavailable")

    monkeypatch.setattr(operations, "retain_agentic_loop_evidence", retain)
    monkeypatch.setattr(
        "agents.terminal.agentic_loop.indexing.index_persisted_evidence",
        index,
        raising=False,
    )

    step = await operations.execute_selected_capability(
        _decision(),
        capabilities=[_Capability()],
        sequence=2,
        thread_id="thread-2",
        goal="test",
        workspace_root=str(tmp_path),
    )

    assert indexed == ["evidence-2"]
    assert step.tool_result.outcome == ToolExecutionOutcome.RETURNED
    assert step.tool_result.evidence_id == "evidence-2"
    assert step.tool_result.evidence_storage_error is None
    assert step.raw_result == {"answer": "original payload"}


@pytest.mark.asyncio
async def test_evidence_persistence_failure_skips_indexing_and_preserves_returned_result(
    monkeypatch,
    tmp_path,
):
    _patch_artifact_store(monkeypatch)
    indexed = []

    async def retain(**kwargs):
        raise OSError("Evidence database unavailable")

    async def index(**kwargs):
        indexed.append(kwargs)

    monkeypatch.setattr(operations, "retain_agentic_loop_evidence", retain)
    monkeypatch.setattr(
        "agents.terminal.agentic_loop.indexing.index_persisted_evidence",
        index,
        raising=False,
    )

    step = await operations.execute_selected_capability(
        _decision(),
        capabilities=[_Capability()],
        sequence=3,
        thread_id="thread-3",
        goal="test",
        workspace_root=str(tmp_path),
    )

    assert indexed == []
    assert step.tool_result.outcome == ToolExecutionOutcome.RETURNED
    assert step.tool_result.evidence_id is None
    assert "Evidence database unavailable" in step.tool_result.evidence_storage_error
    assert step.raw_result == {"answer": "original payload"}


@pytest.mark.asyncio
async def test_missing_persisted_evidence_skips_indexing(
    monkeypatch,
    tmp_path,
):
    _patch_artifact_store(monkeypatch)
    indexed = []

    async def retain(**kwargs):
        return None

    async def index(**kwargs):
        indexed.append(kwargs)

    monkeypatch.setattr(operations, "retain_agentic_loop_evidence", retain)
    monkeypatch.setattr(
        "agents.terminal.agentic_loop.indexing.index_persisted_evidence",
        index,
        raising=False,
    )

    step = await operations.execute_selected_capability(
        _decision(),
        capabilities=[_Capability()],
        sequence=4,
        thread_id="thread-4",
        goal="test",
        workspace_root=str(tmp_path),
    )

    assert indexed == []
    assert step.tool_result.outcome == ToolExecutionOutcome.RETURNED
    assert step.tool_result.evidence_id is None
    assert step.tool_result.evidence_storage_error is None
    assert step.raw_result == {"answer": "original payload"}
