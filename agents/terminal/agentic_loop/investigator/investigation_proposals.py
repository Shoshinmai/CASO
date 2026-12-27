from __future__ import annotations

from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    InvestigationCompletionAssessment,
    InvestigationStatus,
    QuestionResolutionAssessment,
    QuestionStatus,
)


def _normalize_uuid_reference(value: object) -> str:
    try:
        return str(UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Reference must be a valid UUID.") from exc


def _normalize_uuid_list(
    values: object,
    *,
    field_name: str,
) -> list[str]:
    if not isinstance(values, (list, tuple)):
        raise ValueError(f"{field_name} must be a list.")

    normalized = [_normalize_uuid_reference(value) for value in values]

    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{field_name} must not contain duplicates.")

    return normalized


def _normalize_opaque_reference_list(
    values: list[str],
    *,
    field_name: str,
) -> list[str]:
    normalized = [value.strip() for value in values]

    if any(not value for value in normalized):
        raise ValueError(f"{field_name} must not contain blank values.")

    if len(normalized) != len(set(normalized)):
        raise ValueError(f"{field_name} must not contain duplicates.")

    return normalized


def _normalize_required_text(value: str, *, field_name: str) -> str:
    value = value.strip()
    if not value:
        raise ValueError(f"{field_name} must not be blank.")
    return value


class InitialInvestigationQuestionsProposal(BaseModel):
    """Untrusted initial Question proposal produced by the Investigation Agent."""

    model_config = ConfigDict(extra="forbid")

    questions: list[str] = Field(min_length=1)

    @field_validator("questions")
    @classmethod
    def validate_questions(cls, values: list[str]) -> list[str]:
        normalized = []
        seen: set[str] = set()

        for question in values:
            question = question.strip()

            if not question:
                raise ValueError("Initial investigation questions must not be blank.")

            key = question.casefold()
            if key in seen:
                raise ValueError(
                    "Initial investigation questions must not contain duplicates."
                )

            seen.add(key)
            normalized.append(question)

        return normalized


class InvestigationFindingProposal(BaseModel):
    """Untrusted proposal for adding one Finding to an Investigation."""

    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)
    question_ids: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    related_finding_ids: list[str] = Field(default_factory=list)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        return _normalize_required_text(value, field_name="Finding content")

    @field_validator(
        "question_ids",
        "related_finding_ids",
        mode="before",
    )
    @classmethod
    def validate_uuid_references(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="UUID references",
        )

    @field_validator("evidence_ids")
    @classmethod
    def validate_evidence_references(
        cls,
        values: list[str],
    ) -> list[str]:
        return _normalize_opaque_reference_list(
            values,
            field_name="Evidence IDs",
        )


class QuestionTransitionProposal(BaseModel):
    """Untrusted intent to transition one pre-existing Question."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    target_status: QuestionStatus
    rationale: str = Field(min_length=1)
    source_event_ids: list[str] = Field(min_length=1)

    linked_finding_ids: list[str] = Field(default_factory=list)
    remaining_gap: str | None = None

    blocker_description: str | None = None
    resume_condition: str | None = None

    blocker_resolution: str | None = None
    reopening_reason: str | None = None
    reopening_evidence_ids: list[str] = Field(default_factory=list)

    resolution_assessment: QuestionResolutionAssessment | None = None

    @field_validator("question_id", mode="before")
    @classmethod
    def validate_question_id(cls, value: object) -> str:
        return _normalize_uuid_reference(value)

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def validate_source_event_ids(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="Question transition source_event_ids",
        )

    @field_validator("linked_finding_ids", mode="before")
    @classmethod
    def validate_linked_finding_ids(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="linked_finding_ids",
        )

    @field_validator("reopening_evidence_ids")
    @classmethod
    def validate_reopening_evidence_ids(
        cls,
        values: list[str],
    ) -> list[str]:
        return _normalize_opaque_reference_list(
            values,
            field_name="reopening_evidence_ids",
        )

    @field_validator(
        "rationale",
        "remaining_gap",
        "blocker_description",
        "resume_condition",
        "blocker_resolution",
        "reopening_reason",
    )
    @classmethod
    def validate_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_required_text(value, field_name="Text field")

    @model_validator(mode="after")
    def validate_transition_payload(self) -> QuestionTransitionProposal:
        if self.target_status == QuestionStatus.OPEN:
            raise ValueError("A Question transition must not target OPEN.")
        if self.target_status == QuestionStatus.RESOLVED:
            if self.resolution_assessment is None:
                raise ValueError("RESOLVED requires a resolution_assessment.")
        elif self.resolution_assessment is not None:
            raise ValueError("resolution_assessment is only valid for RESOLVED.")

        if self.target_status == QuestionStatus.PARTIALLY_RESOLVED:
            if not self.linked_finding_ids:
                raise ValueError("PARTIALLY_RESOLVED requires linked Findings.")
            if not self.remaining_gap:
                raise ValueError("PARTIALLY_RESOLVED requires remaining_gap.")
        elif self.linked_finding_ids or self.remaining_gap is not None:
            raise ValueError(
                "linked_finding_ids and remaining_gap are only valid "
                "for PARTIALLY_RESOLVED."
            )

        if self.target_status == QuestionStatus.BLOCKED:
            if not self.blocker_description:
                raise ValueError("BLOCKED requires a concrete blocker_description.")
        elif self.blocker_description is not None or self.resume_condition is not None:
            raise ValueError(
                "blocker_description and resume_condition are only valid "
                "for BLOCKED."
            )

        return self


class FindingTransitionProposal(BaseModel):
    """Untrusted intent to transition one pre-existing Finding."""

    model_config = ConfigDict(extra="forbid")

    finding_id: str
    target_status: FindingStatus
    rationale: str = Field(min_length=1)
    source_event_ids: list[str] = Field(min_length=1)

    supporting_evidence_ids: list[str] = Field(default_factory=list)
    contradicting_evidence_ids: list[str] = Field(default_factory=list)
    invalidating_evidence_ids: list[str] = Field(default_factory=list)

    replacement_finding_id: str | None = None

    @field_validator("finding_id", mode="before")
    @classmethod
    def validate_finding_id(cls, value: object) -> str:
        return _normalize_uuid_reference(value)

    @field_validator("replacement_finding_id", mode="before")
    @classmethod
    def validate_replacement_finding_id(
        cls,
        value: object,
    ) -> str | None:
        if value is None:
            return None
        return _normalize_uuid_reference(value)

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def validate_source_event_ids(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="Finding transition source_event_ids",
        )

    @field_validator(
        "supporting_evidence_ids",
        "contradicting_evidence_ids",
        "invalidating_evidence_ids",
    )
    @classmethod
    def validate_evidence_ids(cls, values: list[str]) -> list[str]:
        return _normalize_opaque_reference_list(
            values,
            field_name="Evidence IDs",
        )

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        return _normalize_required_text(value, field_name="Rationale")
    
    @model_validator(mode="after")
    def validate_transition_payload(self) -> FindingTransitionProposal:
        if self.target_status == FindingStatus.PROPOSED:
            raise ValueError(
                "A Finding transition must not target PROPOSED."
            )

        if self.target_status == FindingStatus.SUPPORTED:
            if not self.supporting_evidence_ids:
                raise ValueError(
                    "SUPPORTED requires supporting Evidence IDs."
                )

            if self.contradicting_evidence_ids:
                raise ValueError(
                    "contradicting_evidence_ids are not valid "
                    "for SUPPORTED."
                )

            if self.invalidating_evidence_ids:
                raise ValueError(
                    "invalidating_evidence_ids are not valid "
                    "for SUPPORTED."
                )

        elif self.target_status == FindingStatus.CONTESTED:
            if not self.contradicting_evidence_ids:
                raise ValueError(
                    "CONTESTED requires contradicting Evidence IDs."
                )

            if self.supporting_evidence_ids:
                raise ValueError(
                    "supporting_evidence_ids are not valid "
                    "for CONTESTED."
                )

            if self.invalidating_evidence_ids:
                raise ValueError(
                    "invalidating_evidence_ids are not valid "
                    "for CONTESTED."
                )

        elif self.target_status == FindingStatus.RETRACTED:
            if self.supporting_evidence_ids:
                raise ValueError(
                    "supporting_evidence_ids are not valid "
                    "for RETRACTED."
                )

            if self.contradicting_evidence_ids:
                raise ValueError(
                    "contradicting_evidence_ids are not valid "
                    "for RETRACTED."
                )

        else:
            if (
                self.supporting_evidence_ids
                or self.contradicting_evidence_ids
                or self.invalidating_evidence_ids
            ):
                raise ValueError(
                    "Evidence references are not valid for this "
                    "Finding transition target."
                )

        if self.target_status == FindingStatus.SUPERSEDED:
            if self.replacement_finding_id is None:
                raise ValueError(
                    "SUPERSEDED requires replacement_finding_id."
                )
        elif self.replacement_finding_id is not None:
            raise ValueError(
                "replacement_finding_id is only valid for SUPERSEDED."
            )

        return self

class InvestigationTransitionProposal(BaseModel):
    """Untrusted intent to transition the Investigation lifecycle."""

    model_config = ConfigDict(extra="forbid")

    target_status: InvestigationStatus
    rationale: str = Field(min_length=1)
    source_event_ids: list[str] = Field(min_length=1)

    blocker_description: str | None = None
    affected_question_ids: list[str] = Field(default_factory=list)
    blocker_resolution: str | None = None

    completion_assessment: InvestigationCompletionAssessment | None = None

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def validate_source_event_ids(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="Investigation transition source_event_ids",
        )

    @field_validator("affected_question_ids", mode="before")
    @classmethod
    def validate_affected_question_ids(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="affected_question_ids",
        )

    @field_validator(
        "rationale",
        "blocker_description",
        "blocker_resolution",
    )
    @classmethod
    def validate_text_fields(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return _normalize_required_text(value, field_name="Text field")

    @model_validator(mode="after")
    def validate_transition_payload(
        self,
    ) -> InvestigationTransitionProposal:
        if self.target_status == InvestigationStatus.BLOCKED:
            if not self.blocker_description:
                raise ValueError("BLOCKED requires a concrete blocker_description.")
        elif self.blocker_description is not None or self.affected_question_ids:
            raise ValueError(
                "blocker_description and affected_question_ids are only "
                "valid for BLOCKED."
            )

        if self.target_status == InvestigationStatus.COMPLETED:
            if self.completion_assessment is None:
                raise ValueError("COMPLETED requires a completion_assessment.")
        elif self.completion_assessment is not None:
            raise ValueError("completion_assessment is only valid for COMPLETED.")

        return self


class InvestigationUpdateProposal(BaseModel):
    """One atomic proposal for updating an Investigation."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    expected_revision: int = Field(ge=0)
    source_event_ids: list[str] = Field(min_length=1)

    add_questions: list[str] = Field(default_factory=list)
    add_findings: list[InvestigationFindingProposal] = Field(default_factory=list)

    question_transitions: list[QuestionTransitionProposal] = Field(default_factory=list)
    finding_transitions: list[FindingTransitionProposal] = Field(default_factory=list)
    investigation_transition: InvestigationTransitionProposal | None = None

    @field_validator("proposal_id", mode="before")
    @classmethod
    def validate_proposal_id(cls, value: object) -> str:
        return _normalize_uuid_reference(value)

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def validate_source_event_ids(cls, values: object) -> list[str]:
        return _normalize_uuid_list(
            values,
            field_name="proposal source_event_ids",
        )

    @field_validator("add_questions")
    @classmethod
    def validate_add_questions(cls, values: list[str]) -> list[str]:
        normalized = []
        seen: set[str] = set()

        for question in values:
            question = question.strip()

            if not question:
                raise ValueError("Proposed questions must not be blank.")

            key = question.casefold()
            if key in seen:
                raise ValueError("Proposed questions must not contain duplicates.")

            seen.add(key)
            normalized.append(question)

        return normalized

    @model_validator(mode="after")
    def validate_proposal(self) -> InvestigationUpdateProposal:
        has_changes = bool(
            self.add_questions
            or self.add_findings
            or self.question_transitions
            or self.finding_transitions
            or self.investigation_transition is not None
        )

        if not has_changes:
            raise ValueError(
                "An Investigation update must propose at least one change."
            )

        question_ids = [item.question_id for item in self.question_transitions]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("A Question may have at most one transition per proposal.")

        finding_ids = [item.finding_id for item in self.finding_transitions]
        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("A Finding may have at most one transition per proposal.")

        envelope_event_ids = set(self.source_event_ids)

        transitions = [
            *self.question_transitions,
            *self.finding_transitions,
        ]

        if self.investigation_transition is not None:
            transitions.append(self.investigation_transition)

        for transition in transitions:
            if not set(transition.source_event_ids).issubset(envelope_event_ids):
                raise ValueError(
                    "Every transition source event must belong to "
                    "the proposal source_event_ids."
                )

        return self
