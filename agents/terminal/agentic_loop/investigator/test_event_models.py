from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from pydantic import TypeAdapter, ValidationError

from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
    AgenticLoopStatus,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ResultCompleteness,
    ToolExecutionOutcome,
)
from agents.terminal.agentic_loop.investigator.event_models import (
    AgentDecisionRecordedEvent,
    AgenticLoopTerminatedEvent,
    CapabilityAttemptAnalyzedEvent,
    CapabilityAttemptStartedEvent,
    DecisionBlockedEvent,
    InvestigationEvent,
    InvestigationEventBatch,
    InvestigationEventType,
    InvestigationStartedEvent,
)


def _ids():
    return str(uuid4()), str(uuid4())


def _started(*, event_sequence=1, investigation_id=None):
    return InvestigationStartedEvent(
        investigation_id=investigation_id or str(uuid4()),
        event_sequence=event_sequence,
        thread_id="thread-123",
        objective="Investigate database connectivity",
    )


def _decision(*, event_sequence=2, investigation_id, decision_id=None):
    return AgentDecisionRecordedEvent(
        investigation_id=investigation_id,
        event_sequence=event_sequence,
        decision_id=decision_id or str(uuid4()),
        decision_sequence=1,
        decision=AgenticLoopDecision(
            action=AgenticLoopAction.CAPABILITY,
            rationale="Locate the database configuration.",
            capability_name="search_files",
            arguments={"pattern": "database"},
        ),
    )


def _attempt_started(*, event_sequence=3, investigation_id, decision_id, attempt_id=None):
    return CapabilityAttemptStartedEvent(
        investigation_id=investigation_id,
        event_sequence=event_sequence,
        decision_id=decision_id,
        attempt_id=attempt_id or str(uuid4()),
        attempt_sequence=1,
        capability_name="search_files",
    )


def _attempt_analyzed(*, event_sequence=4, investigation_id, decision_id, attempt_id):
    return CapabilityAttemptAnalyzedEvent(
        investigation_id=investigation_id,
        event_sequence=event_sequence,
        decision_id=decision_id,
        attempt_id=attempt_id,
        outcome=ToolExecutionOutcome.RETURNED,
        completeness=ResultCompleteness.COMPLETE,
        observation_sequence=1,
        observation="Found src/config/database.py.",
        artifact_id="artifact-123",
        evidence_id="evidence-456",
    )


def test_event_types_match_the_accepted_six_event_contract():
    assert {event.value for event in InvestigationEventType} == {
        "INVESTIGATION_STARTED",
        "AGENT_DECISION_RECORDED",
        "CAPABILITY_ATTEMPT_STARTED",
        "CAPABILITY_ATTEMPT_ANALYZED",
        "DECISION_BLOCKED",
        "AGENTIC_LOOP_TERMINATED",
    }


def test_event_envelope_generates_uuid_and_utc_timestamp_defaults():
    event = _started()

    assert str(UUID(event.event_id)) == event.event_id
    assert str(UUID(event.investigation_id)) == event.investigation_id
    assert event.occurred_at.tzinfo is not None
    assert event.occurred_at.utcoffset().total_seconds() == 0


def test_event_envelope_rejects_invalid_ids_and_nonpositive_sequence():
    with pytest.raises(ValidationError, match="valid UUID"):
        InvestigationStartedEvent(
            event_id="not-a-uuid",
            investigation_id=str(uuid4()),
            event_sequence=1,
            thread_id="thread-1",
            objective="Goal",
        )

    with pytest.raises(ValidationError):
        _started(event_sequence=0)


def test_event_timestamp_must_be_timezone_aware():
    with pytest.raises(ValidationError, match="timezone-aware"):
        InvestigationStartedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            occurred_at=datetime(2026, 1, 1),
            thread_id="thread-1",
            objective="Goal",
        )


def test_investigation_started_requires_nonblank_thread_and_objective():
    with pytest.raises(ValidationError):
        InvestigationStartedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            thread_id=" ",
            objective="Goal",
        )

    with pytest.raises(ValidationError):
        InvestigationStartedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            thread_id="thread-1",
            objective=" ",
        )


def test_decision_event_preserves_existing_structured_agentic_loop_decision():
    investigation_id = str(uuid4())
    question_id = str(uuid4())
    event = _decision(investigation_id=investigation_id)
    event = event.model_copy(update={"question_ids": [question_id]})

    assert event.question_ids == [question_id]
    assert event.decision.action == AgenticLoopAction.CAPABILITY
    assert event.decision.capability_name == "search_files"
    assert event.decision.rationale == "Locate the database configuration."


def test_decision_event_requires_positive_decision_sequence():
    with pytest.raises(ValidationError):
        AgentDecisionRecordedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            decision_sequence=0,
            decision=AgenticLoopDecision(
                action=AgenticLoopAction.FINISH,
                rationale="Complete.",
                final_response="Done.",
            ),
        )



def test_decision_event_rejects_duplicate_question_references():
    question_id = str(uuid4())
    with pytest.raises(ValidationError, match="question_ids must not contain duplicates"):
        AgentDecisionRecordedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            decision_sequence=1,
            decision=AgenticLoopDecision(
                action=AgenticLoopAction.FINISH,
                rationale="Complete.",
                final_response="Done.",
            ),
            question_ids=[question_id, question_id],
        )

def test_attempt_start_requires_stable_decision_and_attempt_ids():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    event = _attempt_started(
        investigation_id=investigation_id,
        decision_id=decision_id,
    )

    assert str(UUID(event.decision_id)) == event.decision_id
    assert str(UUID(event.attempt_id)) == event.attempt_id


def test_attempt_start_rejects_blank_capability_name():
    with pytest.raises(ValidationError):
        CapabilityAttemptStartedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            decision_id=str(uuid4()),
            attempt_sequence=1,
            capability_name=" ",
        )


def test_attempt_analyzed_carries_observation_and_opaque_references():
    event = _attempt_analyzed(
        investigation_id=str(uuid4()),
        decision_id=str(uuid4()),
        attempt_id=str(uuid4()),
    )

    assert event.observation == "Found src/config/database.py."
    assert event.artifact_id == "artifact-123"
    assert event.evidence_id == "evidence-456"


def test_attempt_analyzed_rejects_not_attempted_outcome():
    with pytest.raises(ValidationError, match="actual execution attempt"):
        CapabilityAttemptAnalyzedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            decision_id=str(uuid4()),
            attempt_id=str(uuid4()),
            outcome=ToolExecutionOutcome.NOT_ATTEMPTED,
            completeness=ResultCompleteness.UNAVAILABLE,
            observation_sequence=1,
            observation="Capability was not attempted.",
        )


def test_raised_exception_attempt_requires_unavailable_and_error():
    common = {
        "investigation_id": str(uuid4()),
        "event_sequence": 1,
        "decision_id": str(uuid4()),
        "attempt_id": str(uuid4()),
        "outcome": ToolExecutionOutcome.RAISED_EXCEPTION,
        "completeness": ResultCompleteness.UNAVAILABLE,
        "observation_sequence": 1,
        "observation": "Capability raised an exception.",
    }
    with pytest.raises(ValidationError, match="error_message"):
        CapabilityAttemptAnalyzedEvent(**common)

    event = CapabilityAttemptAnalyzedEvent(**common, error_message="TimeoutError")
    assert event.error_message == "TimeoutError"


def test_evidence_id_and_evidence_storage_error_are_mutually_exclusive():
    with pytest.raises(ValidationError, match="cannot both be present"):
        CapabilityAttemptAnalyzedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            decision_id=str(uuid4()),
            attempt_id=str(uuid4()),
            outcome=ToolExecutionOutcome.RETURNED,
            completeness=ResultCompleteness.COMPLETE,
            observation_sequence=1,
            observation="Read completed.",
            evidence_id="evidence-1",
            evidence_storage_error="disk unavailable",
        )


def test_blocked_decision_has_no_attempt_id_and_requires_reason():
    event = DecisionBlockedEvent(
        investigation_id=str(uuid4()),
        event_sequence=1,
        decision_id=str(uuid4()),
        decision_sequence=1,
        capability_name="read_file",
        block_reason="Path is outside the permitted workspace.",
        observation_sequence=1,
        observation="The requested file path was rejected before execution.",
    )

    assert event.event_type == InvestigationEventType.DECISION_BLOCKED
    assert not hasattr(event, "attempt_id")


def test_blocked_event_rejects_attempt_id_as_extra_field():
    with pytest.raises(ValidationError, match="attempt_id"):
        DecisionBlockedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            decision_id=str(uuid4()),
            decision_sequence=1,
            block_reason="Blocked.",
            observation_sequence=1,
            observation="Blocked before execution.",
            attempt_id=str(uuid4()),
        )


def test_terminated_event_validates_finished_payload():
    event = AgenticLoopTerminatedEvent(
        investigation_id=str(uuid4()),
        event_sequence=1,
        terminal_status=AgenticLoopStatus.FINISHED,
        decisions_made=3,
        final_response="The likely cause is an incorrect database port.",
        rationale="The configuration and connection tests support this.",
        completion_evidence=["evidence-123"],
    )
    assert event.decisions_made == 3

    with pytest.raises(ValidationError, match="final_response"):
        AgenticLoopTerminatedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            terminal_status=AgenticLoopStatus.FINISHED,
            decisions_made=3,
        )


def test_terminated_event_validates_clarification_and_failure_payloads():
    with pytest.raises(ValidationError, match="clarification_question"):
        AgenticLoopTerminatedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            terminal_status=AgenticLoopStatus.CLARIFICATION_REQUIRED,
            decisions_made=1,
        )

    with pytest.raises(ValidationError, match="error"):
        AgenticLoopTerminatedEvent(
            investigation_id=str(uuid4()),
            event_sequence=1,
            terminal_status=AgenticLoopStatus.FAILED,
            decisions_made=1,
        )


def test_event_union_parses_discriminated_event_type():
    event = _started()
    parsed = TypeAdapter(InvestigationEvent).validate_python(
        event.model_dump(mode="json")
    )

    assert isinstance(parsed, InvestigationStartedEvent)


def test_event_batch_accepts_ordered_noncontiguous_trigger_events():
    investigation_id = str(uuid4())
    events = [
        _started(event_sequence=1, investigation_id=investigation_id),
        DecisionBlockedEvent(
            investigation_id=investigation_id,
            event_sequence=4,
            decision_id=str(uuid4()),
            decision_sequence=2,
            block_reason="Duplicate action blocked.",
            observation_sequence=2,
            observation="The repeated capability request was blocked.",
        ),
    ]

    batch = InvestigationEventBatch(events=events)
    assert [event.event_sequence for event in batch.events] == [1, 4]


def test_event_batch_requires_one_investigation():
    with pytest.raises(ValidationError, match="one investigation_id"):
        InvestigationEventBatch(
            events=[
                _started(event_sequence=1),
                _started(event_sequence=2),
            ]
        )


def test_event_batch_requires_strictly_increasing_sequence():
    investigation_id = str(uuid4())
    with pytest.raises(ValidationError, match="strictly increasing"):
        InvestigationEventBatch(
            events=[
                _started(event_sequence=2, investigation_id=investigation_id),
                DecisionBlockedEvent(
                    investigation_id=investigation_id,
                    event_sequence=2,
                    decision_id=str(uuid4()),
                    decision_sequence=1,
                    block_reason="Blocked.",
                    observation_sequence=1,
                    observation="Blocked.",
                ),
            ]
        )


def test_event_batch_rejects_duplicate_event_ids():
    investigation_id = str(uuid4())
    event = _started(event_sequence=1, investigation_id=investigation_id)
    duplicate = _started(event_sequence=2, investigation_id=investigation_id)
    duplicate.event_id = event.event_id

    with pytest.raises(ValidationError, match="event_id values must be unique"):
        InvestigationEventBatch(events=[event, duplicate])


def test_event_batch_enforces_at_most_one_attempt_per_decision():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    with pytest.raises(ValidationError, match="at most one execution attempt"):
        InvestigationEventBatch(
            events=[
                _attempt_started(
                    event_sequence=1,
                    investigation_id=investigation_id,
                    decision_id=decision_id,
                ),
                _attempt_started(
                    event_sequence=2,
                    investigation_id=investigation_id,
                    decision_id=decision_id,
                ),
            ]
        )


def test_event_batch_rejects_duplicate_attempt_start_event():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    attempt_id = str(uuid4())
    first = _attempt_started(
        event_sequence=1,
        investigation_id=investigation_id,
        decision_id=decision_id,
        attempt_id=attempt_id,
    )
    second = _attempt_started(
        event_sequence=2,
        investigation_id=investigation_id,
        decision_id=decision_id,
        attempt_id=attempt_id,
    )

    with pytest.raises(ValidationError, match="only one start event"):
        InvestigationEventBatch(events=[first, second])


def test_event_batch_requires_attempt_start_before_analysis():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    attempt_id = str(uuid4())
    analyzed = _attempt_analyzed(
        event_sequence=1,
        investigation_id=investigation_id,
        decision_id=decision_id,
        attempt_id=attempt_id,
    )
    started = _attempt_started(
        event_sequence=2,
        investigation_id=investigation_id,
        decision_id=decision_id,
        attempt_id=attempt_id,
    )

    with pytest.raises(ValidationError, match="must precede"):
        InvestigationEventBatch(events=[analyzed, started])


def test_event_batch_requires_decision_before_attempt_start():
    investigation_id = str(uuid4())
    decision = _decision(event_sequence=2, investigation_id=investigation_id)
    started = _attempt_started(
        event_sequence=1,
        investigation_id=investigation_id,
        decision_id=decision.decision_id,
    )

    with pytest.raises(ValidationError, match="must precede"):
        InvestigationEventBatch(events=[started, decision])


def test_event_batch_rejects_decision_both_blocked_and_started():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    started = _attempt_started(
        event_sequence=2,
        investigation_id=investigation_id,
        decision_id=decision_id,
    )
    blocked = DecisionBlockedEvent(
        investigation_id=investigation_id,
        event_sequence=3,
        decision_id=decision_id,
        decision_sequence=1,
        block_reason="Runtime blocked the capability.",
        observation_sequence=1,
        observation="Not executed.",
    )

    with pytest.raises(ValidationError, match="both blocked and started"):
        InvestigationEventBatch(events=[started, blocked])


def test_event_batch_checks_analyzed_attempt_decision_link_when_start_is_present():
    investigation_id = str(uuid4())
    decision_id = str(uuid4())
    started = _attempt_started(
        event_sequence=1,
        investigation_id=investigation_id,
        decision_id=decision_id,
    )
    analyzed = _attempt_analyzed(
        event_sequence=2,
        investigation_id=investigation_id,
        decision_id=str(uuid4()),
        attempt_id=started.attempt_id,
    )

    with pytest.raises(ValidationError, match="does not match its start event"):
        InvestigationEventBatch(events=[started, analyzed])
