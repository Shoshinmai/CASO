from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal, Union
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopDecision,
    AgenticLoopStatus,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ResultCompleteness,
    ToolExecutionOutcome,
)


def _normalize_uuid(value: object) -> str:
    """Return a canonical UUID string or raise a validation-friendly error."""
    try:
        return str(UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Value must be a valid UUID.") from exc


class InvestigationEventType(StrEnum):
    """Event types emitted by the authoritative LangGraph Main Agent loop."""

    INVESTIGATION_STARTED = "INVESTIGATION_STARTED"
    AGENT_DECISION_RECORDED = "AGENT_DECISION_RECORDED"
    CAPABILITY_ATTEMPT_STARTED = "CAPABILITY_ATTEMPT_STARTED"
    CAPABILITY_ATTEMPT_ANALYZED = "CAPABILITY_ATTEMPT_ANALYZED"
    DECISION_BLOCKED = "DECISION_BLOCKED"
    AGENTIC_LOOP_TERMINATED = "AGENTIC_LOOP_TERMINATED"


class InvestigationEventBase(BaseModel):
    """Common envelope fields shared by every Investigation event.

    event_sequence is monotonically increasing within one investigation.
    It is separate from decision_sequence, attempt_sequence, and the
    observation/tool-result sequence numbers used by existing runtime records.
    """

    model_config = ConfigDict(extra="forbid")

    event_id: str = Field(default_factory=lambda: str(uuid4()))
    investigation_id: str
    event_sequence: int = Field(ge=1)
    occurred_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("event_id", "investigation_id", mode="before")
    @classmethod
    def validate_uuid_fields(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("occurred_at")
    @classmethod
    def normalize_aware_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware.")
        return value.astimezone(timezone.utc)


class InvestigationStartedEvent(InvestigationEventBase):
    """Signals creation/startup of one invocation-scoped Investigation."""

    event_type: Literal["INVESTIGATION_STARTED"] = "INVESTIGATION_STARTED"
    thread_id: str = Field(min_length=1)
    objective: str = Field(min_length=1)

    @field_validator("thread_id", "objective")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank.")
        return value


class AgentDecisionRecordedEvent(InvestigationEventBase):
    """Records one structured Main-Agent decision and its rationale."""

    event_type: Literal["AGENT_DECISION_RECORDED"] = "AGENT_DECISION_RECORDED"
    decision_id: str = Field(default_factory=lambda: str(uuid4()))
    decision_sequence: int = Field(ge=1)
    decision: AgenticLoopDecision
    question_ids: list[str] = Field(default_factory=list)

    @field_validator("decision_id", mode="before")
    @classmethod
    def validate_decision_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("question_ids", mode="before")
    @classmethod
    def validate_question_ids(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("question_ids must be a list of UUID references.")
        normalized = [_normalize_uuid(value) for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("question_ids must not contain duplicates.")
        return normalized


class CapabilityAttemptStartedEvent(InvestigationEventBase):
    """Marks the boundary at which a selected capability actually starts."""

    event_type: Literal["CAPABILITY_ATTEMPT_STARTED"] = "CAPABILITY_ATTEMPT_STARTED"
    decision_id: str
    attempt_id: str = Field(default_factory=lambda: str(uuid4()))
    attempt_sequence: int = Field(ge=1)
    capability_name: str = Field(min_length=1, max_length=200)

    @field_validator("decision_id", "attempt_id", mode="before")
    @classmethod
    def validate_link_ids(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("capability_name")
    @classmethod
    def validate_capability_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("capability_name must not be blank.")
        return value


class CapabilityAttemptAnalyzedEvent(InvestigationEventBase):
    """Carries the analyzed outcome and references for one actual attempt.

    The original raw result is deliberately excluded. Source-grounded content
    remains in the existing artifact/evidence mechanisms; this event carries
    an observation plus opaque references to those records.
    """

    event_type: Literal["CAPABILITY_ATTEMPT_ANALYZED"] = "CAPABILITY_ATTEMPT_ANALYZED"
    decision_id: str
    attempt_id: str
    outcome: ToolExecutionOutcome
    completeness: ResultCompleteness = ResultCompleteness.UNKNOWN
    observation_sequence: int = Field(ge=1)
    observation: str = Field(min_length=1)
    artifact_id: str | None = Field(default=None, min_length=1)
    evidence_id: str | None = Field(default=None, min_length=1)
    artifact_storage_error: str | None = Field(default=None, max_length=2_000)
    evidence_storage_error: str | None = Field(default=None, max_length=2_000)
    error_message: str | None = Field(default=None, max_length=2_000)

    @field_validator("decision_id", "attempt_id", mode="before")
    @classmethod
    def validate_link_ids(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("observation")
    @classmethod
    def validate_observation(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("observation must not be blank.")
        return value

    @field_validator("artifact_id", "evidence_id")
    @classmethod
    def normalize_optional_reference(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Reference IDs must not be blank.")
        return value

    @model_validator(mode="after")
    def validate_attempt_outcome(self) -> CapabilityAttemptAnalyzedEvent:
        if self.outcome == ToolExecutionOutcome.NOT_ATTEMPTED:
            raise ValueError(
                "CAPABILITY_ATTEMPT_ANALYZED requires an actual execution attempt."
            )

        if self.outcome == ToolExecutionOutcome.RAISED_EXCEPTION:
            if self.completeness != ResultCompleteness.UNAVAILABLE:
                raise ValueError(
                    "RAISED_EXCEPTION requires UNAVAILABLE completeness."
                )
            if not self.error_message or not self.error_message.strip():
                raise ValueError(
                    "RAISED_EXCEPTION requires a non-empty error_message."
                )
            if self.artifact_id is not None or self.evidence_id is not None:
                raise ValueError(
                    "A raised exception cannot publish artifact_id or evidence_id."
                )

        elif self.error_message is not None:
            raise ValueError(
                "A returned capability result must not have error_message."
            )

        if self.evidence_id is not None and self.evidence_storage_error is not None:
            raise ValueError(
                "evidence_id and evidence_storage_error cannot both be present."
            )

        if self.artifact_id is not None and self.artifact_storage_error is not None:
            raise ValueError(
                "artifact_id and artifact_storage_error cannot both be present."
            )

        return self


class DecisionBlockedEvent(InvestigationEventBase):
    """Records a selected decision prevented from executing.

    There is intentionally no attempt_id: a pre-execution block is not an
    execution attempt under the agreed Action History contract.
    """

    event_type: Literal["DECISION_BLOCKED"] = "DECISION_BLOCKED"
    decision_id: str
    decision_sequence: int = Field(ge=1)
    capability_name: str | None = Field(default=None, max_length=200)
    block_reason: str = Field(min_length=1)
    observation_sequence: int = Field(ge=1)
    observation: str = Field(min_length=1)

    @field_validator("decision_id", mode="before")
    @classmethod
    def validate_decision_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("capability_name", "block_reason", "observation")
    @classmethod
    def validate_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("Text values must not be blank.")
        return value


class AgenticLoopTerminatedEvent(InvestigationEventBase):
    """Signals that the Main Agent's LangGraph loop has terminated."""

    event_type: Literal["AGENTIC_LOOP_TERMINATED"] = "AGENTIC_LOOP_TERMINATED"
    terminal_status: AgenticLoopStatus
    decisions_made: int = Field(ge=0)
    final_response: str | None = None
    clarification_question: str | None = None
    rationale: str | None = None
    completion_evidence: list[str] = Field(default_factory=list)
    error: str | None = None

    @model_validator(mode="after")
    def validate_terminal_payload(self) -> AgenticLoopTerminatedEvent:
        if self.terminal_status == AgenticLoopStatus.FINISHED:
            if not self.final_response or not self.final_response.strip():
                raise ValueError("FINISHED requires a non-empty final_response.")
        elif self.terminal_status == AgenticLoopStatus.CLARIFICATION_REQUIRED:
            if (
                not self.clarification_question
                or not self.clarification_question.strip()
            ):
                raise ValueError(
                    "CLARIFICATION_REQUIRED requires a non-empty clarification_question."
                )
        elif self.terminal_status == AgenticLoopStatus.FAILED:
            if not self.error or not self.error.strip():
                raise ValueError("FAILED requires a non-empty error.")
        return self


InvestigationEvent = Annotated[
    Union[
        InvestigationStartedEvent,
        AgentDecisionRecordedEvent,
        CapabilityAttemptStartedEvent,
        CapabilityAttemptAnalyzedEvent,
        DecisionBlockedEvent,
        AgenticLoopTerminatedEvent,
    ],
    Field(discriminator="event_type"),
]


class InvestigationEventBatch(BaseModel):
    """A same-investigation, sequence-ordered group of published events."""

    model_config = ConfigDict(extra="forbid")

    events: list[InvestigationEvent] = Field(min_length=1)

    @model_validator(mode="after")
    def validate_batch(self) -> InvestigationEventBatch:
        validate_event_batch_order(self.events)
        return self


def validate_event_batch_order(events: Sequence[InvestigationEvent]) -> None:
    """Validate ordering and local decision/attempt consistency in a batch.

    Event sequences must be strictly increasing, but need not be contiguous:
    an interpretation batch may contain only selected trigger events while
    non-trigger events are consumed without an LLM turn.
    """
    if not events:
        return

    investigation_ids = {event.investigation_id for event in events}
    if len(investigation_ids) != 1:
        raise ValueError("An event batch must contain one investigation_id.")

    event_ids = [event.event_id for event in events]
    if len(event_ids) != len(set(event_ids)):
        raise ValueError("event_id values must be unique within an event batch.")

    sequences = [event.event_sequence for event in events]
    if any(current <= previous for previous, current in zip(sequences, sequences[1:])):
        raise ValueError("event_sequence values must be strictly increasing.")

    decision_ids = [
        event.decision_id
        for event in events
        if isinstance(event, AgentDecisionRecordedEvent)
    ]
    if len(decision_ids) != len(set(decision_ids)):
        raise ValueError("A decision_id may be recorded only once in an event batch.")

    decision_events = {
        event.decision_id: event
        for event in events
        if isinstance(event, AgentDecisionRecordedEvent)
    }
    blocked_events = {
        event.decision_id: event
        for event in events
        if isinstance(event, DecisionBlockedEvent)
    }
    attempt_starts: dict[str, CapabilityAttemptStartedEvent] = {}
    decision_to_attempt: dict[str, CapabilityAttemptStartedEvent] = {}
    analyzed_attempts: dict[str, CapabilityAttemptAnalyzedEvent] = {}

    for event in events:
        if isinstance(event, CapabilityAttemptStartedEvent):
            if event.attempt_id in attempt_starts:
                raise ValueError("An attempt_id may have only one start event.")

            if event.decision_id in decision_to_attempt:
                raise ValueError(
                    "An Agent-selected decision may have at most one execution attempt."
                )

            attempt_starts[event.attempt_id] = event
            decision_to_attempt[event.decision_id] = event

        elif isinstance(event, CapabilityAttemptAnalyzedEvent):
            if event.attempt_id in analyzed_attempts:
                raise ValueError(
                    "An attempt_id may have only one analyzed outcome event."
                )
            analyzed_attempts[event.attempt_id] = event

    # Validate relationships after collecting all events so that event order
    # in the batch cannot hide a start/analyzed ordering error.
    for decision_id, start_event in decision_to_attempt.items():
        decision_event = decision_events.get(decision_id)
        if (
            decision_event is not None
            and decision_event.event_sequence >= start_event.event_sequence
        ):
            raise ValueError(
                "AGENT_DECISION_RECORDED must precede CAPABILITY_ATTEMPT_STARTED."
            )
        if decision_id in blocked_events:
            raise ValueError(
                "A decision cannot be both blocked and started for execution."
            )

    for attempt_id, analyzed_event in analyzed_attempts.items():
        start_event = attempt_starts.get(attempt_id)
        if start_event is not None:
            if start_event.decision_id != analyzed_event.decision_id:
                raise ValueError(
                    "Analyzed attempt decision_id does not match its start event."
                )
            if start_event.event_sequence >= analyzed_event.event_sequence:
                raise ValueError(
                    "CAPABILITY_ATTEMPT_STARTED must precede CAPABILITY_ATTEMPT_ANALYZED."
                )

    for decision_id, blocked_event in blocked_events.items():
        decision_event = decision_events.get(decision_id)
        if (
            decision_event is not None
            and decision_event.event_sequence >= blocked_event.event_sequence
        ):
            raise ValueError(
                "AGENT_DECISION_RECORDED must precede DECISION_BLOCKED."
            )
