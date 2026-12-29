
from __future__ import annotations

import re

from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
)


# ============================================================
# APPLICATION EXCEPTIONS
# ============================================================


class InvestigationUpdateError(Exception):
    """Base exception for deterministic Investigation update failures."""


class InvestigationUpdateValidationError(InvestigationUpdateError):
    """The proposal or resulting candidate violates the domain contract."""


class InvestigationRevisionConflictError(InvestigationUpdateError):
    """The proposal was based on a stale Investigation revision."""


class InvestigationProposalConflictError(InvestigationUpdateError):
    """A proposal ID was reused with different semantic content."""


# ============================================================
# LIFECYCLE LEDGER
# ============================================================


class InvestigationEntityType(StrEnum):
    INVESTIGATION = "INVESTIGATION"
    QUESTION = "QUESTION"
    FINDING = "FINDING"


class InvestigationLifecycleRecord(BaseModel):
    """Immutable creation or status-transition record for one entity."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    record_id: str = Field(default_factory=lambda: str(uuid4()))

    proposal_id: str
    investigation_id: str

    entity_type: InvestigationEntityType
    entity_id: str

    from_status: str | None = None
    to_status: str

    rationale: str | None = None
    source_event_ids: tuple[str, ...] = Field(min_length=1)

    occurred_at: datetime
    resulting_revision: int = Field(ge=1)

    @field_validator(
        "record_id",
        "proposal_id",
        "investigation_id",
        "entity_id",
        mode="before",
    )
    @classmethod
    def normalize_uuid_fields(cls, value: object) -> str:
        try:
            return str(UUID(str(value)))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("Value must be a valid UUID.") from exc

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def normalize_source_event_ids(
        cls,
        values: object,
    ) -> tuple[str, ...]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("source_event_ids must be a sequence.")

        try:
            normalized = tuple(str(UUID(str(value))) for value in values)
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError(
                "Every source event reference must be a valid UUID."
            ) from exc

        if not normalized:
            raise ValueError("At least one source event is required.")

        if len(normalized) != len(set(normalized)):
            raise ValueError("source_event_ids must not contain duplicates.")

        return normalized

    @field_validator("from_status", "to_status", "rationale")
    @classmethod
    def normalize_optional_text(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        value = value.strip()

        if not value:
            raise ValueError("Text values must not be blank.")

        return value

    @field_validator("occurred_at")
    @classmethod
    def normalize_timestamp(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("occurred_at must be timezone-aware.")

        return value.astimezone(timezone.utc)

    @model_validator(mode="after")
    def validate_lifecycle_change(self) -> InvestigationLifecycleRecord:
        # Creation is represented by a null previous status.
        if self.from_status is None:
            return self

        if self.from_status == self.to_status:
            raise ValueError(
                "A lifecycle transition must change the entity status."
            )

        return self


# ============================================================
# IMMUTABLE ACCEPTED-RESULT SNAPSHOT
# ============================================================


class InvestigationAcceptedResultSnapshot(BaseModel):
    """Immutable snapshot of the original accepted application result.

    Investigation is stored as serialized JSON rather than as a mutable
    Pydantic object. This prevents later mutations of an aggregate from
    silently changing the accepted result associated with an idempotency key.
    """

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    investigation_json: str = Field(min_length=1)

    ledger_entries: tuple[InvestigationLifecycleRecord, ...] = Field(
        min_length=1
    )

    @field_validator("investigation_json")
    @classmethod
    def validate_investigation_snapshot(cls, value: str) -> str:
        try:
            Investigation.model_validate_json(value)
        except Exception as exc:
            raise ValueError(
                "investigation_json must contain a valid Investigation."
            ) from exc

        return value

    @model_validator(mode="after")
    def validate_snapshot_consistency(
        self,
    ) -> InvestigationAcceptedResultSnapshot:
        investigation = self.to_investigation()

        for record in self.ledger_entries:
            if record.investigation_id != investigation.investigation_id:
                raise ValueError(
                    "Every ledger record must belong to the snapshot Investigation."
                )

            if record.resulting_revision != investigation.revision:
                raise ValueError(
                    "Every ledger record must use the snapshot's resulting revision."
                )

        return self

    @classmethod
    def capture(
        cls,
        *,
        investigation: Investigation,
        ledger_entries: tuple[InvestigationLifecycleRecord, ...],
    ) -> InvestigationAcceptedResultSnapshot:
        """Capture a validated aggregate without retaining mutable references."""

        return cls(
            investigation_json=investigation.model_dump_json(),
            ledger_entries=ledger_entries,
        )

    def to_investigation(self) -> Investigation:
        """Reconstruct an independent aggregate from the accepted snapshot."""

        return Investigation.model_validate_json(self.investigation_json)


# ============================================================
# IDEMPOTENCY RECORD
# ============================================================


class InvestigationIdempotencyRecord(BaseModel):
    """Accepted proposal identity and its original successful result."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )

    proposal_id: str
    semantic_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")

    accepted_at: datetime

    result_snapshot: InvestigationAcceptedResultSnapshot

    @field_validator("proposal_id", mode="before")
    @classmethod
    def normalize_proposal_id(cls, value: object) -> str:
        try:
            return str(UUID(str(value)))
        except (TypeError, ValueError, AttributeError) as exc:
            raise ValueError("proposal_id must be a valid UUID.") from exc

    @field_validator("accepted_at")
    @classmethod
    def normalize_accepted_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("accepted_at must be timezone-aware.")

        return value.astimezone(timezone.utc)


# ============================================================
# SUCCESSFUL APPLICATION RESULT
# ============================================================


@dataclass(frozen=True)
class InvestigationUpdateResult:
    """Successful result returned by apply_investigation_update()."""

    investigation: Investigation

    ledger_entries: tuple[InvestigationLifecycleRecord, ...]

    idempotency_record: InvestigationIdempotencyRecord

    was_replayed: bool = False
