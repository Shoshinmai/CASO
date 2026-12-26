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
    QuestionResolutionAssessment,
    QuestionStatus,
)


def _normalize_uuid_reference(value: object) -> str:
    try:
        return str(UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Reference must be a valid UUID.") from exc


class InitialInvestigationQuestionsProposal(BaseModel):
    """Untrusted initial Question proposal produced by the Investigation Agent."""

    model_config = ConfigDict(extra="forbid")

    questions: list[str] = Field(
        min_length=1,
        description="Initial information needs to investigate.",
    )

    @field_validator("questions")
    @classmethod
    def validate_questions(cls, values: list[str]) -> list[str]:
        normalized = []
        seen: set[str] = set()

        for question in values:
            question = question.strip()

            if not question:
                raise ValueError("Initial investigation questions must not be blank.")

            normalized_question = question.casefold()

            if normalized_question in seen:
                raise ValueError(
                    "Initial investigation questions must not contain duplicates."
                )

            seen.add(normalized_question)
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
        value = value.strip()

        if not value:
            raise ValueError("Finding content must not be blank.")

        return value

    @field_validator(
        "question_ids",
        "related_finding_ids",
        mode="before",
    )
    @classmethod
    def validate_uuid_references(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("UUID references must be provided as a list.")

        normalized = [_normalize_uuid_reference(value) for value in values]

        if len(normalized) != len(set(normalized)):
            raise ValueError("UUID references must not contain duplicates.")

        return normalized

    @field_validator("evidence_ids")
    @classmethod
    def validate_evidence_references(
        cls,
        values: list[str],
    ) -> list[str]:
        normalized = [value.strip() for value in values]

        if any(not value for value in normalized):
            raise ValueError("Evidence IDs must not be blank.")

        if len(normalized) != len(set(normalized)):
            raise ValueError("Evidence IDs must not contain duplicates.")

        return normalized


class InvestigationUpdateProposal(BaseModel):
    """One atomic proposal for updating an Investigation."""

    model_config = ConfigDict(extra="forbid")

    proposal_id: str
    expected_revision: int = Field(ge=0)

    source_event_ids: list[str] = Field(min_length=1)

    add_questions: list[str] = Field(default_factory=list)

    add_findings: list[InvestigationFindingProposal] = Field(default_factory=list)

    question_transitions: list[QuestionTransitionProposal] = Field(default_factory=list)

    @field_validator("proposal_id", mode="before")
    @classmethod
    def validate_proposal_id(cls, value: object) -> str:
        return _normalize_uuid_reference(value)

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def validate_source_event_ids(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("source_event_ids must be a list.")

        normalized = [_normalize_uuid_reference(value) for value in values]

        if not normalized:
            raise ValueError("At least one source event is required.")

        if len(normalized) != len(set(normalized)):
            raise ValueError("Source event IDs must not contain duplicates.")

        return normalized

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
        if not (self.add_questions or self.add_findings or self.question_transitions):
            raise ValueError(
                "An Investigation update must propose at least one change."
            )

        question_ids = [
            transition.question_id for transition in self.question_transitions
        ]

        if len(question_ids) != len(set(question_ids)):
            raise ValueError("A Question may have at most one transition per proposal.")

        envelope_event_ids = set(self.source_event_ids)

        for transition in self.question_transitions:
            if not set(transition.source_event_ids).issubset(envelope_event_ids):
                raise ValueError(
                    "Every Question transition event must belong "
                    "to the proposal source_event_ids."
                )

        return self


class QuestionTransitionProposal(BaseModel):
    """Untrusted intent to transition one existing Question."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    target_status: QuestionStatus
    rationale: str = Field(min_length=1)
    source_event_ids: list[str] = Field(min_length=1)

    linked_finding_ids: list[str] = Field(default_factory=list)

    remaining_gap: str | None = None

    blocker: str | None = None
    resume_condition: str | None = None

    blocker_resolution: str | None = None
    reopening_reason: str | None = None

    resolution_assessment: QuestionResolutionAssessment | None = None

    @field_validator("question_id", mode="before")
    @classmethod
    def validate_question_id(cls, value: object) -> str:
        return _normalize_uuid_reference(value)

    @field_validator("source_event_ids", mode="before")
    @classmethod
    def validate_source_event_ids(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("source_event_ids must be a list.")

        normalized = [_normalize_uuid_reference(value) for value in values]

        if not normalized:
            raise ValueError("At least one source event is required.")

        if len(normalized) != len(set(normalized)):
            raise ValueError("Source event IDs must not contain duplicates.")

        return normalized

    @field_validator("linked_finding_ids", mode="before")
    @classmethod
    def validate_linked_finding_ids(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("linked_finding_ids must be a list.")

        normalized = [_normalize_uuid_reference(value) for value in values]

        if len(normalized) != len(set(normalized)):
            raise ValueError("Linked Finding IDs must not contain duplicates.")

        return normalized

    @field_validator(
        "rationale",
        "remaining_gap",
        "blocker",
        "resume_condition",
        "blocker_resolution",
        "reopening_reason",
    )
    @classmethod
    def normalize_optional_text(cls, value: str | None) -> str | None:
        if value is None:
            return None

        value = value.strip()

        if not value:
            raise ValueError("Text fields must not be blank.")

        return value
