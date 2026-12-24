from uuid import uuid4

import pytest

from agents.terminal.agentic_loop.events.event_models import (
    InvestigationStartedEvent,
)

from agents.terminal.agentic_loop.investigator import investigation_agent

from agents.terminal.agentic_loop.investigator.investigation_models import (
    InvestigationStatus,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InitialInvestigationQuestionsProposal,
)


def _started_event() -> InvestigationStartedEvent:
    return InvestigationStartedEvent(
        investigation_id=str(uuid4()),
        event_sequence=1,
        thread_id="thread-123",
        objective="Investigate why database connectivity is failing.",
    )


@pytest.mark.asyncio
async def test_handler_requests_structured_questions_and_builds_investigation(
    monkeypatch,
):
    event = _started_event()

    proposal = InitialInvestigationQuestionsProposal(
        questions=[
            "Which database is configured?",
            "Can the application reach the database?",
            "Are the connection credentials valid?",
        ]
    )

    captured = {}

    async def fake_call_nvidia(**kwargs):
        captured.update(kwargs)
        return proposal

    monkeypatch.setattr(
        investigation_agent,
        "call_nvidia",
        fake_call_nvidia,
    )

    investigation = await investigation_agent.handle_investigation_started(
        event,
        model="test-investigation-model",
    )

    assert captured["model"] == "test-investigation-model"
    assert captured["subagent"] is True

    assert (
        captured["state_model"]
        is InitialInvestigationQuestionsProposal
    )

    assert event.objective in captured["prompt"]

    assert investigation.investigation_id == event.investigation_id
    assert investigation.thread_id == event.thread_id
    assert investigation.objective == event.objective

    assert investigation.status == InvestigationStatus.ACTIVE

    assert [
        question.content
        for question in investigation.questions
    ] == proposal.questions

    assert all(
        question.status == QuestionStatus.OPEN
        for question in investigation.questions
    )

    assert investigation.findings == []


@pytest.mark.asyncio
async def test_handler_rejects_invalid_event_type():
    with pytest.raises(TypeError, match="InvestigationStartedEvent"):
        await investigation_agent.handle_investigation_started(
            {},
            model="test-model",
        )


@pytest.mark.asyncio
async def test_handler_requires_explicit_nonempty_model():
    event = _started_event()

    with pytest.raises(ValueError, match="model"):
        await investigation_agent.handle_investigation_started(
            event,
            model=" ",
        )


@pytest.mark.asyncio
async def test_handler_rejects_unexpected_llm_output(monkeypatch):
    async def fake_call_nvidia(**kwargs):
        return {"questions": ["Which database is configured?"]}

    monkeypatch.setattr(
        investigation_agent,
        "call_nvidia",
        fake_call_nvidia,
    )

    with pytest.raises(TypeError, match="unexpected proposal type"):
        await investigation_agent.handle_investigation_started(
            _started_event(),
            model="test-model",
        )


@pytest.mark.asyncio
async def test_handler_propagates_llm_failure(monkeypatch):
    async def fake_call_nvidia(**kwargs):
        raise RuntimeError("LLM provider unavailable.")

    monkeypatch.setattr(
        investigation_agent,
        "call_nvidia",
        fake_call_nvidia,
    )

    with pytest.raises(RuntimeError, match="LLM provider unavailable"):
        await investigation_agent.handle_investigation_started(
            _started_event(),
            model="test-model",
        )