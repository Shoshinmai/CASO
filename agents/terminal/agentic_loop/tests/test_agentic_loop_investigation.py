from uuid import uuid4
from types import SimpleNamespace

import pytest

from agents.terminal.agentic_loop import agentic_loop_nodes
from agents.terminal.agentic_loop.agentic_loop_context import build_agentic_loop_context
from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
)
from agents.terminal.agentic_loop.events.event_models import (
    AgentDecisionRecordedEvent,
    CapabilityAttemptAnalyzedEvent,
    InvestigationStartedEvent,
)
from agents.terminal.agentic_loop.events.event_publisher import (
    append_investigation_event,
)
from agents.terminal.agentic_loop.investigator.investigation_agent import (
    interpret_investigation_event,
)
from agents.terminal.agentic_loop.investigator.investigation_interpretation import (
    InvestigationInterpretationOutcome,
    InvestigationInterpretationStatus,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
    InvestigationQuestion,
)
from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InvestigationUpdateProposal,
)
from agents.terminal.agentic_loop.investigator.investigation_updates import (
    apply_investigation_update,
)
from agents.terminal.agentic_loop.events.event_models import (
    InvestigationEvent,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ToolExecutionOutcome,
)
from agents.terminal.runtime_graph import runtime_graph


def _uuid():
    return str(uuid4())


class FakeEvidenceStore:
    def __init__(self, records=None):
        self.records = records or {}
        self.calls = []

    async def get(self, thread_id, evidence_id):
        self.calls.append((thread_id, evidence_id))
        return self.records.get((thread_id, evidence_id))


def _investigation():
    return Investigation(
        thread_id="thread-123",
        objective="Investigate database connectivity.",
        questions=[
            InvestigationQuestion(content="Why is database connectivity failing?")
        ],
    )


def _proposal(source_event_id, **overrides):
    payload = {
        "proposal_id": _uuid(),
        "expected_revision": 0,
        "source_event_ids": [source_event_id],
        "add_questions": ["Which database host is configured?"],
    }
    payload.update(overrides)
    return InvestigationUpdateProposal(**payload)


def _state(*, evidence_id=None):
    investigation = _investigation()
    investigation_id = investigation.investigation_id

    started_event = InvestigationStartedEvent(
        investigation_id=investigation_id,
        event_sequence=1,
        thread_id="thread-123",
        objective=investigation.objective,
    )

    decision = AgenticLoopDecision(
        action=AgenticLoopAction.CAPABILITY,
        rationale="Inspect database configuration.",
        capability_name="inspect_database",
        arguments={},
    )

    decision_event = AgentDecisionRecordedEvent(
        investigation_id=investigation_id,
        event_sequence=2,
        decision_sequence=1,
        decision=decision,
    )

    analyzed_event = CapabilityAttemptAnalyzedEvent(
        investigation_id=investigation_id,
        event_sequence=3,
        decision_id=decision_event.decision_id,
        attempt_id=_uuid(),
        outcome=ToolExecutionOutcome.RETURNED,
        observation_sequence=1,
        observation="Database configuration was inspected.",
        evidence_id=evidence_id,
    )

    events = append_investigation_event(
        [started_event],
        decision_event,
    )
    events = append_investigation_event(
        events,
        analyzed_event,
    )

    return (
        {
            "task": {"thread_id": "thread-123"},
            "workspace": "/tmp",
            "agentic_loop_investigation": investigation,
            "agentic_loop_investigation_id": investigation_id,
            "agentic_loop_investigation_events": events,
            "agentic_loop_investigation_ledger": [],
            "agentic_loop_investigation_idempotency": {},
            "agentic_loop_pending_analyzed_event_id": analyzed_event.event_id,
            "agentic_loop_observations": [],
        },
        decision_event,
        analyzed_event,
    )


@pytest.mark.asyncio
async def test_no_pending_event_does_not_interpret(monkeypatch):
    called = []

    async def fake_interpret(*args, **kwargs):
        called.append(True)
        raise AssertionError("Interpretation must not be called.")

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    state, _, _ = _state()
    state["agentic_loop_pending_analyzed_event_id"] = None

    result = await agentic_loop_nodes.agentic_loop_investigation_node(state)

    assert result == {}
    assert called == []


@pytest.mark.asyncio
async def test_accepted_update_resolves_decision_and_optional_evidence(
    monkeypatch,
):
    evidence_id = "evidence-123"
    evidence = SimpleNamespace(
        evidence_id=evidence_id,
        content="Database host is db.internal.",
    )
    store = FakeEvidenceStore(
        {
            ("thread-123", evidence_id): evidence,
        }
    )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "get_workspace_evidence_store",
        lambda workspace: store,
    )

    state, decision_event, analyzed_event = _state(evidence_id=evidence_id)
    proposal = _proposal(analyzed_event.event_id)

    captured = {}

    async def fake_interpret(context, *, model):
        captured["context"] = context
        captured["model"] = model

        return InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.UPDATE_PROPOSED,
            reason="A new configuration question is warranted.",
            proposal=proposal,
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    result = await agentic_loop_nodes.agentic_loop_investigation_node(state)

    context = captured["context"]

    assert context.analyzed_event.event_id == analyzed_event.event_id
    assert context.decision_event.event_id == decision_event.event_id
    assert context.evidence_context == [
        f"Evidence ID: {evidence_id}\n" "Content:\n" "Database host is db.internal."
    ]

    assert store.calls == [("thread-123", evidence_id)]

    updated = result["agentic_loop_investigation"]

    assert updated.revision == 1
    assert len(updated.questions) == 2
    assert len(result["agentic_loop_investigation_ledger"]) == 1
    assert proposal.proposal_id in (result["agentic_loop_investigation_idempotency"])
    assert result["agentic_loop_pending_analyzed_event_id"] is None


@pytest.mark.asyncio
async def test_no_update_preserves_investigation_state(monkeypatch):
    state, _, _ = _state()

    original_investigation = state["agentic_loop_investigation"]
    original_ledger = state["agentic_loop_investigation_ledger"]
    original_registry = state["agentic_loop_investigation_idempotency"]

    store = FakeEvidenceStore()

    monkeypatch.setattr(
        agentic_loop_nodes,
        "get_workspace_evidence_store",
        lambda workspace: store,
    )

    async def fake_interpret(context, *, model):
        assert context.evidence_context == []

        return InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.NO_UPDATE,
            reason="The observation does not change the investigation.",
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    result = await agentic_loop_nodes.agentic_loop_investigation_node(state)

    assert result == {"agentic_loop_pending_analyzed_event_id": None}
    assert state["agentic_loop_investigation"] is original_investigation
    assert state["agentic_loop_investigation_ledger"] is original_ledger
    assert state["agentic_loop_investigation_idempotency"] is original_registry


@pytest.mark.asyncio
async def test_invalid_source_event_reference_preserves_state(monkeypatch):
    state, _, analyzed_event = _state()

    original_investigation = state["agentic_loop_investigation"]
    original_ledger = list(state["agentic_loop_investigation_ledger"])
    original_registry = dict(state["agentic_loop_investigation_idempotency"])

    monkeypatch.setattr(
        agentic_loop_nodes,
        "get_workspace_evidence_store",
        lambda workspace: FakeEvidenceStore(),
    )

    proposal = _proposal(_uuid())

    async def fake_interpret(context, *, model):
        return InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.UPDATE_PROPOSED,
            reason="Proposed update.",
            proposal=proposal,
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    result = await agentic_loop_nodes.agentic_loop_investigation_node(state)

    assert "agentic_loop_investigation" not in result

    assert state["agentic_loop_investigation"] is original_investigation
    assert result.get("agentic_loop_investigation_ledger") is None
    assert result.get("agentic_loop_investigation_idempotency") is None
    assert result["agentic_loop_pending_analyzed_event_id"] is None

    observations = result["agentic_loop_observations"]
    assert observations[-1].source_name == "investigation_agent"
    assert "Source-event reference validation failed." in (observations[-1].content)

    assert original_ledger == state["agentic_loop_investigation_ledger"]
    assert original_registry == state["agentic_loop_investigation_idempotency"]


@pytest.mark.asyncio
async def test_missing_referenced_evidence_preserves_state(monkeypatch):
    state, _, _ = _state(evidence_id="missing-evidence")

    original_investigation = state["agentic_loop_investigation"]

    store = FakeEvidenceStore()

    monkeypatch.setattr(
        agentic_loop_nodes,
        "get_workspace_evidence_store",
        lambda workspace: store,
    )

    async def fake_interpret(*args, **kwargs):
        raise AssertionError(
            "Interpretation must not run when referenced Evidence is missing."
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    result = await agentic_loop_nodes.agentic_loop_investigation_node(state)

    assert state["agentic_loop_investigation"] is original_investigation
    assert result["agentic_loop_pending_analyzed_event_id"] is None
    assert "could not be resolved" in (result["agentic_loop_observations"][-1].content)


@pytest.mark.asyncio
async def test_idempotent_replay_preserves_newer_aggregate_and_ledger(
    monkeypatch,
):
    state, _, analyzed_event = _state()

    investigation = state["agentic_loop_investigation"]
    proposal = _proposal(analyzed_event.event_id)

    async def valid_source_events(investigation, event_ids):
        assert event_ids == (analyzed_event.event_id,)

    store = FakeEvidenceStore()

    first_result = await apply_investigation_update(
        investigation=investigation,
        proposal=proposal,
        source_event_validator=valid_source_events,
        evidence_store=store,
        id_generator=_uuid,
        clock=lambda: __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ),
        idempotency_records={},
    )

    second_proposal = _proposal(
        analyzed_event.event_id,
        expected_revision=1,
        add_questions=["Which port is configured?"],
    )

    registry = {proposal.proposal_id: first_result.idempotency_record}

    second_result = await apply_investigation_update(
        investigation=first_result.investigation,
        proposal=second_proposal,
        source_event_validator=valid_source_events,
        evidence_store=store,
        id_generator=_uuid,
        clock=lambda: __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ),
        idempotency_records=registry,
    )

    state["agentic_loop_investigation"] = second_result.investigation
    state["agentic_loop_investigation_ledger"] = [
        *first_result.ledger_entries,
        *second_result.ledger_entries,
    ]
    state["agentic_loop_investigation_idempotency"] = registry

    original_aggregate = state["agentic_loop_investigation"]
    original_ledger = list(state["agentic_loop_investigation_ledger"])
    original_registry = dict(state["agentic_loop_investigation_idempotency"])

    monkeypatch.setattr(
        agentic_loop_nodes,
        "get_workspace_evidence_store",
        lambda workspace: store,
    )

    async def fake_interpret(context, *, model):
        return InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.UPDATE_PROPOSED,
            reason="Replay the previously accepted proposal.",
            proposal=proposal,
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    result = await agentic_loop_nodes.agentic_loop_investigation_node(state)

    assert result == {"agentic_loop_pending_analyzed_event_id": None}

    assert state["agentic_loop_investigation"] is original_aggregate
    assert state["agentic_loop_investigation"].revision == 2
    assert state["agentic_loop_investigation_ledger"] == original_ledger
    assert state["agentic_loop_investigation_idempotency"] == original_registry


def test_runtime_graph_routes_through_investigation_node():
    edges = {(edge.source, edge.target) for edge in runtime_graph.get_graph().edges}

    assert (
        "agentic_loop_tool_analyzer",
        "agentic_loop_investigation",
    ) in edges

    assert (
        "agentic_loop_investigation",
        "agentic_loop_decision",
    ) in edges

    assert (
        "agentic_loop_critic",
        "agentic_loop_decision",
    ) in edges

    assert (
        "agentic_loop_terminal",
        "__end__",
    ) in edges


@pytest.mark.asyncio
async def test_accepted_investigation_update_reaches_next_decision_context(
    monkeypatch,
):
    state, _, analyzed_event = _state()
    proposal = _proposal(analyzed_event.event_id)

    monkeypatch.setattr(
        agentic_loop_nodes,
        "get_workspace_evidence_store",
        lambda workspace: FakeEvidenceStore(),
    )

    async def fake_interpret(context, *, model):
        return InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.UPDATE_PROPOSED,
            reason="The observation warrants an additional question.",
            proposal=proposal,
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "interpret_investigation_event",
        fake_interpret,
    )

    investigation_result = await agentic_loop_nodes.agentic_loop_investigation_node(
        state
    )

    assert investigation_result["agentic_loop_pending_analyzed_event_id"] is None

    # Simulate LangGraph applying the Investigation node's state update.
    next_state = {
        **state,
        **investigation_result,
    }

    captured = {}

    async def fake_decide_next_action(
        decision_state,
        *,
        observations,
        capabilities,
        goal,
        critic_feedback,
        model,
    ):
        captured["state"] = decision_state
        captured["context"] = build_agentic_loop_context(
            state=decision_state,
            observations=observations,
            capabilities=capabilities,
            goal=goal,
        )

        return AgenticLoopDecision(
            action=AgenticLoopAction.FINISH,
            rationale="The updated Investigation is available.",
        )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "decide_next_action",
        fake_decide_next_action,
    )

    next_state["task"]["goal"] = "Investigate database connectivity."

    await agentic_loop_nodes.agentic_loop_decision_node(next_state)

    context = captured["context"]

    assert "## Investigation" in context.loop_context
    assert "Revision: 1" in context.loop_context
    assert "Which database host is configured?" in context.loop_context

    assert "agentic_loop_pending_analyzed_event_id" in captured["state"]
    assert captured["state"]["agentic_loop_pending_analyzed_event_id"] is None

    # Internal lifecycle bookkeeping must not enter the prompt projection.
    assert "agentic_loop_investigation_ledger" not in context.loop_context
    assert "agentic_loop_investigation_idempotency" not in context.loop_context
