from uuid import uuid4

import pytest

from agents.terminal.agentic_loop import agentic_loop_nodes
from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
)
from agents.terminal.agentic_loop.events.event_models import (
    AgentDecisionRecordedEvent,
    CapabilityAttemptAnalyzedEvent,
    CapabilityAttemptStartedEvent,
    DecisionBlockedEvent,
    InvestigationStartedEvent,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ObservationRecord,
    ObservationSource,
    ResultCompleteness,
    ToolExecutionOutcome,
    ToolResultRecord,
)


def _event_log():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    attempt_id = str(uuid4())

    started = InvestigationStartedEvent(
        investigation_id=investigation_id,
        event_sequence=1,
        thread_id="thread-123",
        objective="Investigate database connectivity",
    )

    decision = AgentDecisionRecordedEvent(
        investigation_id=investigation_id,
        event_sequence=2,
        decision_id=decision_id,
        decision_sequence=1,
        decision=AgenticLoopDecision(
            action=AgenticLoopAction.CAPABILITY,
            rationale="Find database configuration.",
            capability_name="search_files",
        ),
    )

    attempt_started = CapabilityAttemptStartedEvent(
        investigation_id=investigation_id,
        event_sequence=3,
        decision_id=decision_id,
        attempt_id=attempt_id,
        attempt_sequence=1,
        capability_name="search_files",
    )

    return (
        investigation_id,
        decision_id,
        attempt_id,
        [started, decision, attempt_started],
    )


def _observation(sequence=1, content="Found the database configuration."):
    return ObservationRecord(
        sequence=sequence,
        source=ObservationSource.CAPABILITY,
        source_name="search_files",
        content=content,
        tool_result_sequence=10,
    )


def _state_for_analysis(outcome=ToolExecutionOutcome.RETURNED):
    (
        investigation_id,
        decision_id,
        attempt_id,
        events,
    ) = _event_log()

    if outcome == ToolExecutionOutcome.RAISED_EXCEPTION:
        tool_result = ToolResultRecord(
            sequence=10,
            tool_name="search_files",
            outcome=outcome,
            completeness=ResultCompleteness.UNAVAILABLE,
            error_message="TimeoutError: operation timed out",
        )

    else:
        tool_result = ToolResultRecord(
            sequence=10,
            tool_name="search_files",
            outcome=outcome,
            completeness=(
                ResultCompleteness.UNAVAILABLE
                if outcome == ToolExecutionOutcome.NOT_ATTEMPTED
                else ResultCompleteness.COMPLETE
            ),
        )

    return {
        "agentic_loop_investigation_id": investigation_id,
        "agentic_loop_investigation_events": events,

        "agentic_loop_tool_results": [tool_result],

        "agentic_loop_observations": [
            _observation(content="Provisional capability observation.")
        ],

        "agentic_loop_pending_tool_result": {"raw": "result"},
        "agentic_loop_pending_tool_result_sequence": 10,

        "agentic_loop_pending_decision_id": (
            None
            if outcome == ToolExecutionOutcome.NOT_ATTEMPTED
            else decision_id
        ),

        "agentic_loop_pending_attempt_id": (
            None
            if outcome == ToolExecutionOutcome.NOT_ATTEMPTED
            else attempt_id
        ),

        "agentic_loop_pending_attempt_sequence": (
            None
            if outcome == ToolExecutionOutcome.NOT_ATTEMPTED
            else 1
        ),
    }


@pytest.mark.asyncio
async def test_analyzer_publishes_analyzed_event_and_clears_pending_state(
    monkeypatch,
):
    state = _state_for_analysis()

    final_observation = _observation(
        content="The database configuration is in src/config/database.py."
    )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "analyze_capability_result",
        lambda *args, **kwargs: final_observation,
    )

    result = await agentic_loop_nodes.agentic_loop_tool_analyzer_node(state)

    events = result["agentic_loop_investigation_events"]

    analyzed_events = [
        event
        for event in events
        if isinstance(event, CapabilityAttemptAnalyzedEvent)
    ]

    assert len(analyzed_events) == 1

    analyzed = analyzed_events[0]

    assert analyzed.event_sequence == 4
    assert analyzed.decision_id == state["agentic_loop_pending_decision_id"]
    assert analyzed.attempt_id == state["agentic_loop_pending_attempt_id"]
    assert analyzed.outcome == ToolExecutionOutcome.RETURNED

    assert (
        analyzed.observation
        == "The database configuration is in src/config/database.py."
    )

    assert result["agentic_loop_pending_tool_result"] is None
    assert result["agentic_loop_pending_tool_result_sequence"] is None

    assert result["agentic_loop_pending_decision_id"] is None
    assert result["agentic_loop_pending_attempt_id"] is None
    assert result["agentic_loop_pending_attempt_sequence"] is None


@pytest.mark.asyncio
async def test_analyzer_preserves_execution_exception_in_event(
    monkeypatch,
):
    state = _state_for_analysis(
        ToolExecutionOutcome.RAISED_EXCEPTION
    )

    monkeypatch.setattr(
        agentic_loop_nodes,
        "analyze_capability_result",
        lambda *args, **kwargs: _observation(
            content="The capability failed with a timeout."
        ),
    )

    result = await agentic_loop_nodes.agentic_loop_tool_analyzer_node(state)

    analyzed = next(
        event
        for event in result["agentic_loop_investigation_events"]
        if isinstance(event, CapabilityAttemptAnalyzedEvent)
    )

    assert analyzed.outcome == ToolExecutionOutcome.RAISED_EXCEPTION
    assert analyzed.completeness == ResultCompleteness.UNAVAILABLE
    assert analyzed.error_message == "TimeoutError: operation timed out"


@pytest.mark.asyncio
async def test_pre_execution_block_does_not_publish_analyzed_event(
    monkeypatch,
):
    state = _state_for_analysis(
        ToolExecutionOutcome.NOT_ATTEMPTED
    )

    investigation_id = state["agentic_loop_investigation_id"]
    decision_id = state["agentic_loop_investigation_events"][1].decision_id

    blocked = DecisionBlockedEvent(
        investigation_id=investigation_id,
        event_sequence=4,
        decision_id=decision_id,
        decision_sequence=1,
        capability_name="search_files",
        block_reason="Capability was unavailable.",
        observation_sequence=2,
        observation="The capability was not executed.",
    )

    state["agentic_loop_investigation_events"].append(blocked)

    monkeypatch.setattr(
        agentic_loop_nodes,
        "analyze_capability_result",
        lambda *args, **kwargs: _observation(
            content="Capability was unavailable."
        ),
    )

    result = await agentic_loop_nodes.agentic_loop_tool_analyzer_node(state)

    events = result["agentic_loop_investigation_events"]

    assert not any(
        isinstance(event, CapabilityAttemptAnalyzedEvent)
        for event in events
    )

    assert events[-1].event_type == "DECISION_BLOCKED"

    assert result["agentic_loop_pending_decision_id"] is None
    assert result["agentic_loop_pending_attempt_id"] is None
    assert result["agentic_loop_pending_attempt_sequence"] is None