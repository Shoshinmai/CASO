from uuid import uuid4

import pytest

from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
)
from agents.terminal.agentic_loop.events.event_models import (
    AgentDecisionRecordedEvent,
    InvestigationStartedEvent,
)
from agents.terminal.agentic_loop.events.event_publisher import (
    append_investigation_event,
    next_event_sequence,
)


def _started(investigation_id: str | None = None):
    return InvestigationStartedEvent(
        investigation_id=investigation_id or str(uuid4()),
        event_sequence=1,
        thread_id="thread-123",
        objective="Investigate database connectivity",
    )


def _decision(
    investigation_id: str,
    event_sequence: int = 2,
):
    return AgentDecisionRecordedEvent(
        investigation_id=investigation_id,
        event_sequence=event_sequence,
        decision_sequence=1,
        decision=AgenticLoopDecision(
            action=AgenticLoopAction.CAPABILITY,
            rationale="Find the database configuration.",
            capability_name="search_files",
            arguments={
                "pattern": "database",
            },
        ),
    )


def test_next_event_sequence_starts_at_one_and_advances():
    started = _started()

    assert next_event_sequence([]) == 1
    assert next_event_sequence([started]) == 2


def test_append_event_returns_new_list_without_mutating_previous_list():
    started = _started()
    original = [started]

    decision = _decision(started.investigation_id)

    updated = append_investigation_event(
        original,
        decision,
    )

    assert original == [started]
    assert updated == [started, decision]
    assert updated is not original


def test_append_requires_contiguous_event_sequence():
    started = _started()

    out_of_order = _decision(
        started.investigation_id,
        event_sequence=3,
    )

    with pytest.raises(ValueError, match="contiguous"):
        append_investigation_event(
            [started],
            out_of_order,
        )


def test_append_rejects_event_from_another_investigation():
    started = _started()

    foreign_event = _decision(
        str(uuid4()),
    )

    with pytest.raises(ValueError, match="multiple investigations"):
        append_investigation_event(
            [started],
            foreign_event,
        )


def test_append_rejects_duplicate_event_id():
    started = _started()

    duplicate = _decision(
        started.investigation_id,
    ).model_copy(
        update={
            "event_id": started.event_id,
            "event_sequence": 2,
        }
    )

    with pytest.raises(ValueError, match="event_id must be unique"):
        append_investigation_event(
            [started],
            duplicate,
        )
