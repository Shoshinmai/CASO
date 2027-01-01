from uuid import uuid4

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
)
from agents.terminal.agentic_loop.events.event_models import (
    AgentDecisionRecordedEvent,
    CapabilityAttemptAnalyzedEvent,
    InvestigationStartedEvent,
)
from agents.terminal.agentic_loop.investigator.investigation_interpretation import (
    InvestigationInterpretationInput,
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
from agents.terminal.observer.agentic_loop_observation_models import (
    ResultCompleteness,
    ToolExecutionOutcome,
)
from agents.terminal.agentic_loop.investigator import investigation_agent


def _context():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())

    started = InvestigationStartedEvent(
        investigation_id=investigation_id,
        event_sequence=1,
        thread_id="thread-123",
        objective="Investigate database connectivity.",
    )

    investigation = Investigation(
        investigation_id=investigation_id,
        thread_id="thread-123",
        objective=started.objective,
        questions=[
            InvestigationQuestion(content="Why is database connectivity failing?")
        ],
    )

    decision = AgentDecisionRecordedEvent(
        investigation_id=investigation_id,
        event_sequence=2,
        decision_id=decision_id,
        decision_sequence=1,
        decision=AgenticLoopDecision(
            action=AgenticLoopAction.CAPABILITY,
            rationale="Inspect the database configuration.",
            capability_name="read_file",
        ),
    )

    analyzed = CapabilityAttemptAnalyzedEvent(
        investigation_id=investigation_id,
        event_sequence=4,
        decision_id=decision_id,
        attempt_id=str(uuid4()),
        outcome=ToolExecutionOutcome.RETURNED,
        completeness=ResultCompleteness.COMPLETE,
        observation_sequence=1,
        observation="The configured database host is localhost.",
    )

    return InvestigationInterpretationInput(
        investigation=investigation,
        analyzed_event=analyzed,
        decision_event=decision,
        evidence_context=["evidence-123: Database configuration contains localhost."],
    )


def _proposal(context):
    return InvestigationUpdateProposal(
        proposal_id=str(uuid4()),
        expected_revision=context.investigation.revision,
        source_event_ids=[context.analyzed_event.event_id],
        add_questions=["Is the database service running locally?"],
    )


def test_input_accepts_matching_investigation_and_decision_context():
    context = _context()

    assert (
        context.investigation.investigation_id
        == context.analyzed_event.investigation_id
    )
    assert context.decision_event.decision_id == context.analyzed_event.decision_id


def test_input_rejects_decision_for_another_analyzed_event():
    context = _context()

    wrong_decision = context.decision_event.model_copy(
        update={"decision_id": str(uuid4())}
    )

    with pytest.raises(ValidationError, match="decision_id"):
        InvestigationInterpretationInput(
            investigation=context.investigation,
            analyzed_event=context.analyzed_event,
            decision_event=wrong_decision,
        )


def test_update_proposed_requires_proposal():
    with pytest.raises(ValidationError, match="requires an Investigation update"):
        InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.UPDATE_PROPOSED,
            reason="The analyzed result justifies a new investigation question.",
        )


def test_update_proposed_accepts_valid_proposal():
    context = _context()
    proposal = _proposal(context)

    outcome = InvestigationInterpretationOutcome(
        outcome=InvestigationInterpretationStatus.UPDATE_PROPOSED,
        reason="The analyzed result establishes a new information need.",
        proposal=proposal,
    )

    assert outcome.outcome == InvestigationInterpretationStatus.UPDATE_PROPOSED
    assert outcome.proposal == proposal


def test_no_update_does_not_accept_proposal():
    context = _context()
    proposal = _proposal(context)

    with pytest.raises(ValidationError, match="NO_UPDATE"):
        InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.NO_UPDATE,
            reason="The analyzed result does not change the current investigation.",
            proposal=proposal,
        )


def test_no_update_accepts_absent_proposal():
    outcome = InvestigationInterpretationOutcome(
        outcome=InvestigationInterpretationStatus.NO_UPDATE,
        reason="The analyzed result provides no meaningful new information.",
    )

    assert outcome.outcome == InvestigationInterpretationStatus.NO_UPDATE
    assert outcome.proposal is None


@pytest.mark.asyncio
async def test_interpretation_operation_requests_structured_outcome(monkeypatch):
    context = _context()

    expected = InvestigationInterpretationOutcome(
        outcome=InvestigationInterpretationStatus.NO_UPDATE,
        reason="The analyzed result does not justify an investigation update.",
    )

    captured = {}

    async def fake_call_nvidia(**kwargs):
        captured.update(kwargs)
        return expected

    monkeypatch.setattr(
        investigation_agent,
        "call_nvidia",
        fake_call_nvidia,
    )

    result = await investigation_agent.interpret_investigation_event(
        context,
        model="test-investigation-model",
    )

    assert result == expected
    assert captured["model"] == "test-investigation-model"
    assert captured["subagent"] is True
    assert captured["state_model"] is InvestigationInterpretationOutcome
    assert context.analyzed_event.observation in captured["prompt"]
    assert context.investigation.objective in captured["prompt"]


@pytest.mark.asyncio
async def test_interpretation_operation_rejects_unexpected_llm_output(monkeypatch):
    async def fake_call_nvidia(**kwargs):
        return {"outcome": "NO_UPDATE"}

    monkeypatch.setattr(
        investigation_agent,
        "call_nvidia",
        fake_call_nvidia,
    )

    with pytest.raises(TypeError, match="unexpected interpretation outcome"):
        await investigation_agent.interpret_investigation_event(
            _context(),
            model="test-model",
        )


@pytest.mark.asyncio
async def test_interpretation_operation_propagates_llm_failure(monkeypatch):
    async def fake_call_nvidia(**kwargs):
        raise RuntimeError("LLM provider unavailable.")

    monkeypatch.setattr(
        investigation_agent,
        "call_nvidia",
        fake_call_nvidia,
    )

    with pytest.raises(RuntimeError, match="LLM provider unavailable"):
        await investigation_agent.interpret_investigation_event(
            _context(),
            model="test-model",
        )


def test_interpretation_outcome_requires_reason():
    with pytest.raises(ValidationError, match="reason"):
        InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.NO_UPDATE,
        )


def test_interpretation_outcome_rejects_blank_reason():
    with pytest.raises(ValidationError, match="reason"):
        InvestigationInterpretationOutcome(
            outcome=InvestigationInterpretationStatus.NO_UPDATE,
            reason="   ",
        )
