from uuid import uuid4

import pytest

from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
    AgenticLoopStatus,
)
from agents.terminal.agentic_loop.agentic_loop_nodes import (
    agentic_loop_terminal_node,
)
from agents.terminal.agentic_loop.events.event_models import (
    AgenticLoopTerminatedEvent,
    InvestigationStartedEvent,
)


def _state(decision=None):
    investigation_id = str(uuid4())

    started_event = InvestigationStartedEvent(
        investigation_id=investigation_id,
        event_sequence=1,
        thread_id="thread-123",
        objective="Investigate database connectivity.",
    )

    return {
        "agentic_loop_investigation_id": investigation_id,
        "agentic_loop_investigation_events": [started_event],
        "agentic_loop_decision": decision,
        "agentic_loop_result": None,
        "agentic_loop_decisions_made": 3,
        "agentic_loop_critic_responses_received": 1,
        "agentic_loop_observations": [],
    }


@pytest.mark.parametrize(
    ("decision", "expected_status"),
    [
        (
            AgenticLoopDecision(
                action=AgenticLoopAction.FINISH,
                rationale="The requested investigation is complete.",
                final_response="Database configuration was located.",
                completion_evidence=["evidence-123"],
            ),
            AgenticLoopStatus.FINISHED,
        ),
        (
            AgenticLoopDecision(
                action=AgenticLoopAction.CLARIFICATION,
                rationale="The target environment is ambiguous.",
                clarification_question="Which environment should I inspect?",
            ),
            AgenticLoopStatus.CLARIFICATION_REQUIRED,
        ),
        (
            AgenticLoopDecision(
                action=AgenticLoopAction.COMPLEX_EXECUTION,
                rationale="The requested operation needs a separate workflow.",
            ),
            AgenticLoopStatus.COMPLEX_EXECUTION_REQUESTED,
        ),
        (
            None,
            AgenticLoopStatus.FAILED,
        ),
    ],
)
def test_terminal_node_publishes_termination_event(
    decision,
    expected_status,
):
    state = _state(decision)

    result = agentic_loop_terminal_node(state)

    events = result["agentic_loop_investigation_events"]

    terminal_events = [
        event
        for event in events
        if isinstance(event, AgenticLoopTerminatedEvent)
    ]

    assert len(terminal_events) == 1

    terminal_event = terminal_events[0]

    assert terminal_event.event_sequence == 2
    assert terminal_event.investigation_id == state[
        "agentic_loop_investigation_id"
    ]
    assert terminal_event.terminal_status == expected_status
    assert terminal_event.decisions_made == 3

    assert events[-1] == terminal_event


def test_terminal_node_does_not_publish_duplicate_event_on_retry():
    state = _state(
        AgenticLoopDecision(
            action=AgenticLoopAction.FINISH,
            rationale="The investigation is complete.",
            final_response="Database configuration was located.",
            completion_evidence=["evidence-123"],
        )
    )

    first_result = agentic_loop_terminal_node(state)

    resumed_state = {
        **state,
        **first_result,
    }

    second_result = agentic_loop_terminal_node(resumed_state)

    first_events = first_result["agentic_loop_investigation_events"]
    second_events = second_result["agentic_loop_investigation_events"]

    first_terminal = [
        event
        for event in first_events
        if isinstance(event, AgenticLoopTerminatedEvent)
    ]

    second_terminal = [
        event
        for event in second_events
        if isinstance(event, AgenticLoopTerminatedEvent)
    ]

    assert len(first_terminal) == 1
    assert len(second_terminal) == 1

    assert (
        first_terminal[0].event_id
        == second_terminal[0].event_id
    )


def test_terminal_node_rejects_mismatched_existing_event():
    state = _state(
        AgenticLoopDecision(
            action=AgenticLoopAction.FINISH,
            rationale="The investigation is complete.",
            final_response="Database configuration was located.",
        )
    )

    first_result = agentic_loop_terminal_node(state)

    events = list(first_result["agentic_loop_investigation_events"])

    existing_terminal = events[-1]

    mismatched_terminal = existing_terminal.model_copy(
        update={
            "final_response": "A different result.",
        }
    )

    events[-1] = mismatched_terminal

    resumed_state = {
        **state,
        **first_result,
        "agentic_loop_investigation_events": events,
    }

    with pytest.raises(
        RuntimeError,
        match="does not match",
    ):
        agentic_loop_terminal_node(resumed_state)