
from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from agents.terminal.agentic_loop.events.event_models import (
    AgentDecisionRecordedEvent,
    CapabilityAttemptAnalyzedEvent,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
)
from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InvestigationUpdateProposal,
)


class InvestigationInterpretationStatus(StrEnum):
    UPDATE_PROPOSED = "UPDATE_PROPOSED"
    NO_UPDATE = "NO_UPDATE"


class InvestigationInterpretationInput(BaseModel):
    """Focused, read-only context supplied to the Investigation Agent."""

    model_config = ConfigDict(extra="forbid")

    investigation: Investigation
    analyzed_event: CapabilityAttemptAnalyzedEvent
    decision_event: AgentDecisionRecordedEvent | None = None

    # Each item contains the identifier and readable content of one
    # Evidence record resolved by the caller.
    evidence_context: list[str] = Field(default_factory=list)

    @field_validator("evidence_context")
    @classmethod
    def validate_evidence_context(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]

        if any(not value for value in normalized):
            raise ValueError("Evidence context entries must not be blank.")

        return normalized

    @model_validator(mode="after")
    def validate_context_relationships(
        self,
    ) -> InvestigationInterpretationInput:
        if (
            self.investigation.investigation_id
            != self.analyzed_event.investigation_id
        ):
            raise ValueError(
                "The analyzed event must belong to the supplied Investigation."
            )

        if self.decision_event is not None:
            if (
                self.decision_event.investigation_id
                != self.investigation.investigation_id
            ):
                raise ValueError(
                    "The decision event must belong to the supplied Investigation."
                )

            if (
                self.decision_event.decision_id
                != self.analyzed_event.decision_id
            ):
                raise ValueError(
                    "The decision event must match the analyzed event decision_id."
                )

        return self


class InvestigationInterpretationOutcome(BaseModel):
    """Structured result returned by the Investigation Agent."""

    model_config = ConfigDict(extra="forbid")

    outcome: InvestigationInterpretationStatus
    reason: str
    proposal: InvestigationUpdateProposal | None = None

    @field_validator("reason")
    @classmethod
    def validate_reason(cls, value: str) -> str:
        normalized = value.strip()

        if not normalized:
            raise ValueError("Interpretation reason must not be blank.")

        return normalized

    @model_validator(mode="after")
    def validate_outcome_payload(
        self,
    ) -> InvestigationInterpretationOutcome:
        if (
            self.outcome == InvestigationInterpretationStatus.UPDATE_PROPOSED
            and self.proposal is None
        ):
            raise ValueError(
                "UPDATE_PROPOSED requires an Investigation update proposal."
            )

        if (
            self.outcome == InvestigationInterpretationStatus.NO_UPDATE
            and self.proposal is not None
        ):
            raise ValueError(
                "NO_UPDATE must not contain an Investigation update proposal."
            )

        return self