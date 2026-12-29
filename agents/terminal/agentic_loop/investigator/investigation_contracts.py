from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timezone
from enum import StrEnum
from typing import Annotated, Literal, Union
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    TypeAdapter,
    field_validator,
    model_validator,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationCompletionAssessment,
    InvestigationStatus,
    QuestionResolutionAssessment,
    QuestionStatus,
)

# ============================================================
# SHARED NORMALIZATION
# ============================================================


def _normalize_uuid(value: object) -> str:
    try:
        return str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValueError("Value must be a valid UUID.") from exc


def _normalize_uuid_tuple(
    values: object,
    *,
    field_name: str,
) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{field_name} must be a sequence.")

    normalized = tuple(_normalize_uuid(value) for value in values)

    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{field_name} must not contain duplicates.")

    return normalized


def _normalize_text_tuple(
    values: object,
    *,
    field_name: str,
) -> tuple[str, ...]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{field_name} must be a sequence.")

    normalized = tuple(value.strip() for value in values)

    if any(not value for value in normalized):
        raise ValueError(f"{field_name} must not contain blank values.")

    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{field_name} must not contain duplicates.")

    return normalized


def _normalize_optional_text(value: str | None) -> str | None:
    if value is None:
        return None

    value = value.strip()

    if not value:
        raise ValueError("Text values must not be blank.")

    return value


def _normalize_timestamp(value: datetime) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("Timestamp must be timezone-aware.")

    return value.astimezone(timezone.utc)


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
# TRANSITION DETAIL CONTRACTS
# ============================================================


class ImmutableContractModel(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
    )


class QuestionLifecycleDetails(ImmutableContractModel):
    """Question-specific information preserved by a lifecycle transition."""

    kind: Literal["QUESTION"] = "QUESTION"

    resolution_assessment_json: str | None = None

    linked_finding_ids: tuple[str, ...] = ()
    remaining_gap: str | None = None

    blocker_description: str | None = None
    resume_condition: str | None = None
    blocker_resolution: str | None = None

    reopening_reason: str | None = None
    reopening_evidence_ids: tuple[str, ...] = ()

    @field_validator("linked_finding_ids", mode="before")
    @classmethod
    def normalize_linked_findings(cls, values: object) -> tuple[str, ...]:
        return _normalize_uuid_tuple(
            values,
            field_name="linked_finding_ids",
        )

    @field_validator("reopening_evidence_ids", mode="before")
    @classmethod
    def normalize_reopening_evidence(
        cls,
        values: object,
    ) -> tuple[str, ...]:
        return _normalize_text_tuple(
            values,
            field_name="reopening_evidence_ids",
        )

    @model_validator(mode="after")
    def validate_field_applicability(self) -> QuestionLifecycleDetails:
        if self.resolution_assessment_json is not None and self.kind != "QUESTION":
            raise ValueError("Invalid Question transition details.")

        return self

    @field_validator(
        "remaining_gap",
        "blocker_description",
        "resume_condition",
        "blocker_resolution",
        "reopening_reason",
    )
    @classmethod
    def normalize_text_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @field_validator("resolution_assessment_json")
    @classmethod
    def validate_resolution_assessment(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        try:
            assessment = QuestionResolutionAssessment.model_validate_json(value)
        except Exception as exc:
            raise ValueError(
                "resolution_assessment_json must contain a valid "
                "QuestionResolutionAssessment."
            ) from exc

        return assessment.model_dump_json()

    def to_resolution_assessment(
        self,
    ) -> QuestionResolutionAssessment | None:
        if self.resolution_assessment_json is None:
            return None

        return QuestionResolutionAssessment.model_validate_json(
            self.resolution_assessment_json
        )


class FindingLifecycleDetails(ImmutableContractModel):
    """Finding-specific information preserved by a lifecycle transition."""

    kind: Literal["FINDING"] = "FINDING"

    supporting_evidence_ids: tuple[str, ...] = ()
    contradicting_evidence_ids: tuple[str, ...] = ()
    invalidating_evidence_ids: tuple[str, ...] = ()

    replacement_finding_id: str | None = None

    @field_validator(
        "supporting_evidence_ids",
        "contradicting_evidence_ids",
        "invalidating_evidence_ids",
        mode="before",
    )
    @classmethod
    def normalize_evidence_ids(cls, values: object) -> tuple[str, ...]:
        return _normalize_text_tuple(
            values,
            field_name="Evidence IDs",
        )

    @field_validator("replacement_finding_id", mode="before")
    @classmethod
    def normalize_replacement_id(
        cls,
        value: object,
    ) -> str | None:
        if value is None:
            return None

        return _normalize_uuid(value)


class InvestigationLifecycleDetails(ImmutableContractModel):
    """Investigation-specific information preserved by a lifecycle transition."""

    kind: Literal["INVESTIGATION"] = "INVESTIGATION"

    blocker_description: str | None = None
    affected_question_ids: tuple[str, ...] = ()
    blocker_resolution: str | None = None

    completion_assessment_json: str | None = None

    @field_validator("affected_question_ids", mode="before")
    @classmethod
    def normalize_affected_questions(
        cls,
        values: object,
    ) -> tuple[str, ...]:
        return _normalize_uuid_tuple(
            values,
            field_name="affected_question_ids",
        )

    @field_validator(
        "blocker_description",
        "blocker_resolution",
    )
    @classmethod
    def normalize_text_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @field_validator("completion_assessment_json")
    @classmethod
    def validate_completion_assessment(
        cls,
        value: str | None,
    ) -> str | None:
        if value is None:
            return None

        try:
            assessment = InvestigationCompletionAssessment.model_validate_json(value)
        except Exception as exc:
            raise ValueError(
                "completion_assessment_json must contain a valid "
                "InvestigationCompletionAssessment."
            ) from exc

        return assessment.model_dump_json()

    def to_completion_assessment(
        self,
    ) -> InvestigationCompletionAssessment | None:
        if self.completion_assessment_json is None:
            return None

        return InvestigationCompletionAssessment.model_validate_json(
            self.completion_assessment_json
        )


InvestigationTransitionDetails = Annotated[
    Union[
        QuestionLifecycleDetails,
        FindingLifecycleDetails,
        InvestigationLifecycleDetails,
    ],
    Field(discriminator="kind"),
]


# ============================================================
# UNIFIED LIFECYCLE LEDGER
# ============================================================


class InvestigationEntityType(StrEnum):
    INVESTIGATION = "INVESTIGATION"
    QUESTION = "QUESTION"
    FINDING = "FINDING"


_INITIAL_STATUSES = {
    InvestigationEntityType.INVESTIGATION: InvestigationStatus.ACTIVE.value,
    InvestigationEntityType.QUESTION: QuestionStatus.OPEN.value,
    InvestigationEntityType.FINDING: FindingStatus.PROPOSED.value,
}

_STATUS_VALUES = {
    InvestigationEntityType.INVESTIGATION: {item.value for item in InvestigationStatus},
    InvestigationEntityType.QUESTION: {item.value for item in QuestionStatus},
    InvestigationEntityType.FINDING: {item.value for item in FindingStatus},
}


class InvestigationLifecycleRecord(ImmutableContractModel):
    """Immutable creation or status-transition record for one entity."""

    record_id: str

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

    transition_details: InvestigationTransitionDetails | None = None

    @field_validator(
        "record_id",
        "proposal_id",
        "investigation_id",
        "entity_id",
        mode="before",
    )
    @classmethod
    def normalize_uuid_fields(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def normalize_source_event_ids(cls, values: object) -> tuple[str, ...]:
        return _normalize_uuid_tuple(
            values,
            field_name="source_event_ids",
        )

    @field_validator("from_status", "to_status", "rationale")
    @classmethod
    def normalize_text_fields(cls, value: str | None) -> str | None:
        return _normalize_optional_text(value)

    @field_validator("occurred_at")
    @classmethod
    def validate_timestamp(cls, value: datetime) -> datetime:
        return _normalize_timestamp(value)

    @model_validator(mode="after")
    def validate_lifecycle_record(self) -> InvestigationLifecycleRecord:
        allowed_statuses = _STATUS_VALUES[self.entity_type]

        if self.to_status not in allowed_statuses:
            raise ValueError(
                f"{self.to_status!r} is not a valid status for "
                f"{self.entity_type.value}."
            )
        if (
            self.entity_type == InvestigationEntityType.INVESTIGATION
            and self.entity_id != self.investigation_id
        ):
            raise ValueError(
                "An Investigation lifecycle record must use "
                "the Investigation ID as its entity ID."
            )

        # Creation record.
        if self.from_status is None:
            if self.to_status != _INITIAL_STATUSES[self.entity_type]:
                raise ValueError(
                    "Creation records must use the entity's initial status."
                )

            if self.transition_details is not None:
                raise ValueError(
                    "Creation records must not contain transition details."
                )

            if self.rationale is not None:
                raise ValueError(
                    "Creation records must not contain transition rationale."
                )

            return self

        # Status-transition record.
        if self.from_status not in allowed_statuses:
            raise ValueError(
                f"{self.from_status!r} is not a valid previous status for "
                f"{self.entity_type.value}."
            )

        if self.from_status == self.to_status:
            raise ValueError("A lifecycle transition must change status.")

        if not self.rationale:
            raise ValueError("Status transitions require a rationale.")

        if self.transition_details is None:
            raise ValueError("Status transitions require typed transition details.")

        expected_detail_types = {
            InvestigationEntityType.QUESTION: QuestionLifecycleDetails,
            InvestigationEntityType.FINDING: FindingLifecycleDetails,
            InvestigationEntityType.INVESTIGATION: InvestigationLifecycleDetails,
        }

        if not isinstance(
            self.transition_details,
            expected_detail_types[self.entity_type],
        ):
            raise ValueError("Transition details must match the lifecycle entity type.")

        self._validate_transition_requirements()

        return self

    def _validate_transition_requirements(self) -> None:
        details = self.transition_details

        if isinstance(details, QuestionLifecycleDetails):
            if self.to_status == QuestionStatus.PARTIALLY_RESOLVED.value:
                if not details.linked_finding_ids or not details.remaining_gap:
                    raise ValueError(
                        "PARTIALLY_RESOLVED requires linked Findings "
                        "and a remaining gap."
                    )
            elif details.linked_finding_ids or details.remaining_gap is not None:
                raise ValueError(
                    "Linked Findings and remaining_gap are only valid "
                    "for PARTIALLY_RESOLVED."
                )

            if self.to_status == QuestionStatus.RESOLVED.value:
                if details.resolution_assessment_json is None:
                    raise ValueError("RESOLVED requires a resolution assessment.")
            elif details.resolution_assessment_json is not None:
                raise ValueError("resolution_assessment is only valid for RESOLVED.")

            if self.to_status == QuestionStatus.BLOCKED.value:
                if details.blocker_description is None:
                    raise ValueError("BLOCKED requires a blocker description.")
            elif (
                details.blocker_description is not None
                or details.resume_condition is not None
            ):
                raise ValueError(
                    "Blocker description and resume condition are only valid "
                    "for BLOCKED."
                )

            if self.from_status == QuestionStatus.BLOCKED.value:
                if details.blocker_resolution is None:
                    raise ValueError("Leaving BLOCKED requires a blocker resolution.")
            elif details.blocker_resolution is not None:
                raise ValueError(
                    "blocker_resolution is only valid when leaving BLOCKED."
                )

            if self.from_status == QuestionStatus.RESOLVED.value:
                if details.reopening_reason is None:
                    raise ValueError("Leaving RESOLVED requires a reopening reason.")
            elif details.reopening_reason is not None or details.reopening_evidence_ids:
                raise ValueError(
                    "Reopening details are only valid when leaving RESOLVED."
                )

            if details.reopening_evidence_ids and details.reopening_reason is None:
                raise ValueError("Reopening Evidence requires a reopening reason.")

        elif isinstance(details, FindingLifecycleDetails):
            if self.to_status == FindingStatus.SUPPORTED.value:
                if not details.supporting_evidence_ids:
                    raise ValueError("SUPPORTED requires supporting Evidence IDs.")

                if (
                    details.contradicting_evidence_ids
                    or details.invalidating_evidence_ids
                ):
                    raise ValueError(
                        "CONTESTED and RETRACTED Evidence fields are invalid for SUPPORTED."
                    )

            elif self.to_status == FindingStatus.CONTESTED.value:
                if not details.contradicting_evidence_ids:
                    raise ValueError("CONTESTED requires contradicting Evidence IDs.")

                if details.supporting_evidence_ids or details.invalidating_evidence_ids:
                    raise ValueError(
                        "SUPPORTING and invalidating Evidence fields are invalid for CONTESTED."
                    )

            elif self.to_status == FindingStatus.RETRACTED.value:
                if (
                    details.supporting_evidence_ids
                    or details.contradicting_evidence_ids
                ):
                    raise ValueError(
                        "RETRACTED cannot contain supporting or contradicting Evidence."
                    )

            elif (
                details.supporting_evidence_ids
                or details.contradicting_evidence_ids
                or details.invalidating_evidence_ids
            ):
                raise ValueError(
                    "Evidence references are not valid for this Finding transition."
                )

            if self.to_status == FindingStatus.SUPERSEDED.value:
                if details.replacement_finding_id is None:
                    raise ValueError("SUPERSEDED requires a replacement Finding ID.")
            elif details.replacement_finding_id is not None:
                raise ValueError("replacement_finding_id is only valid for SUPERSEDED.")

        elif isinstance(details, InvestigationLifecycleDetails):
            if self.to_status == InvestigationStatus.BLOCKED.value:
                if details.blocker_description is None:
                    raise ValueError("BLOCKED requires a blocker description.")
            elif (
                details.blocker_description is not None or details.affected_question_ids
            ):
                raise ValueError(
                    "Blocker description and affected Questions are only valid "
                    "for BLOCKED."
                )

            if (
                self.from_status == InvestigationStatus.BLOCKED.value
                and self.to_status == InvestigationStatus.ACTIVE.value
            ):
                if details.blocker_resolution is None:
                    raise ValueError("BLOCKED -> ACTIVE requires a blocker resolution.")
            elif details.blocker_resolution is not None:
                raise ValueError(
                    "blocker_resolution is only valid for BLOCKED -> ACTIVE."
                )

            if self.to_status == InvestigationStatus.COMPLETED.value:
                if details.completion_assessment_json is None:
                    raise ValueError("COMPLETED requires a completion assessment.")
            elif details.completion_assessment_json is not None:
                raise ValueError("completion_assessment is only valid for COMPLETED.")


# ============================================================
# IMMUTABLE ACCEPTED-RESULT SNAPSHOT
# ============================================================


_LEDGER_ENTRIES_ADAPTER = TypeAdapter(list[InvestigationLifecycleRecord])


class InvestigationAcceptedResultSnapshot(ImmutableContractModel):
    """Immutable snapshot of an accepted Investigation and its ledger entries.

    Both components are serialized. No mutable aggregate or nested ledger
    object is retained by the snapshot.
    """

    investigation_json: str = Field(min_length=1)
    ledger_entries_json: str = Field(min_length=1)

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

    @field_validator("ledger_entries_json")
    @classmethod
    def validate_ledger_snapshot(cls, value: str) -> str:
        try:
            entries = _LEDGER_ENTRIES_ADAPTER.validate_json(value)
        except Exception as exc:
            raise ValueError(
                "ledger_entries_json must contain valid lifecycle records."
            ) from exc

        if not entries:
            raise ValueError("An accepted result must contain ledger entries.")

        return _LEDGER_ENTRIES_ADAPTER.dump_json(entries).decode("utf-8")

    @model_validator(mode="after")
    def validate_snapshot_consistency(
        self,
    ) -> InvestigationAcceptedResultSnapshot:
        investigation = self.to_investigation()
        ledger_entries = self.to_ledger_entries()

        proposal_ids = {entry.proposal_id for entry in ledger_entries}

        if len(proposal_ids) != 1:
            raise ValueError(
                "All ledger entries in an accepted result must belong "
                "to the same proposal."
            )

        for entry in ledger_entries:
            if entry.investigation_id != investigation.investigation_id:
                raise ValueError(
                    "Every ledger record must belong to the snapshot Investigation."
                )

            if entry.resulting_revision != investigation.revision:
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
        """Capture independent serialized representations of the accepted result."""

        if not ledger_entries:
            raise ValueError("An accepted result must contain ledger entries.")

        ledger_json = _LEDGER_ENTRIES_ADAPTER.dump_json(list(ledger_entries)).decode(
            "utf-8"
        )

        return cls(
            investigation_json=investigation.model_dump_json(),
            ledger_entries_json=ledger_json,
        )

    def to_investigation(self) -> Investigation:
        """Reconstruct an independent Investigation aggregate."""

        return Investigation.model_validate_json(self.investigation_json)

    def to_ledger_entries(
        self,
    ) -> tuple[InvestigationLifecycleRecord, ...]:
        """Reconstruct independent typed lifecycle records."""

        return tuple(_LEDGER_ENTRIES_ADAPTER.validate_json(self.ledger_entries_json))


# ============================================================
# IDEMPOTENCY RECORD
# ============================================================


class InvestigationIdempotencyRecord(ImmutableContractModel):
    """Accepted proposal identity and its original successful result."""

    proposal_id: str

    semantic_fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")

    accepted_at: datetime

    result_snapshot: InvestigationAcceptedResultSnapshot

    @field_validator("proposal_id", mode="before")
    @classmethod
    def normalize_proposal_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("accepted_at")
    @classmethod
    def normalize_accepted_at(cls, value: datetime) -> datetime:
        return _normalize_timestamp(value)

    @model_validator(mode="after")
    def validate_snapshot_consistency(self) -> InvestigationIdempotencyRecord:
        entries = self.result_snapshot.to_ledger_entries()

        if any(entry.proposal_id != self.proposal_id for entry in entries):
            raise ValueError(
                "The accepted snapshot must belong to the idempotency proposal."
            )

        if any(entry.occurred_at != self.accepted_at for entry in entries):
            raise ValueError(
                "All lifecycle records must use the accepted proposal timestamp."
            )

        return self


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

    def __post_init__(self) -> None:
        snapshot = self.idempotency_record.result_snapshot

        if self.investigation != snapshot.to_investigation():
            raise ValueError("Result Investigation must match the accepted snapshot.")

        if self.ledger_entries != snapshot.to_ledger_entries():
            raise ValueError("Result ledger entries must match the accepted snapshot.")

        if any(
            entry.proposal_id != self.idempotency_record.proposal_id
            for entry in self.ledger_entries
        ):
            raise ValueError(
                "Result ledger entries must belong to the idempotency proposal."
            )
