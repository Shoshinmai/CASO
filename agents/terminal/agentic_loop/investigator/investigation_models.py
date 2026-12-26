from __future__ import annotations

from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

def _normalize_uuid(value: object) -> str:
    """Return a canonical UUID string or raise a validation-friendly error."""
    try:
        return str(UUID(str(value)))
    except (AttributeError, TypeError, ValueError) as exc:
        raise ValueError("Value must be a valid UUID.") from exc


class InvestigationStatus(StrEnum):
    """Overall lifecycle state of one Agentic Loop investigation."""

    ACTIVE = "ACTIVE"
    COMPLETED = "COMPLETED"
    BLOCKED = "BLOCKED"
    FAILED = "FAILED"


class QuestionStatus(StrEnum):
    """Progress state of one investigation question."""

    OPEN = "OPEN"
    IN_PROGRESS = "IN_PROGRESS"
    PARTIALLY_RESOLVED = "PARTIALLY_RESOLVED"
    RESOLVED = "RESOLVED"
    BLOCKED = "BLOCKED"


class FindingStatus(StrEnum):
    """Current standing of one interpreted investigation finding."""

    PROPOSED = "PROPOSED"
    TENTATIVE = "TENTATIVE"
    SUPPORTED = "SUPPORTED"
    CONTESTED = "CONTESTED"
    SUPERSEDED = "SUPERSEDED"
    RETRACTED = "RETRACTED"
class QuestionResolutionAssessment(BaseModel):
    """Historical assessment establishing why a Question is resolved."""

    model_config = ConfigDict(extra="forbid")

    rationale: str = Field(min_length=1)
    supporting_finding_ids: list[str] = Field(min_length=1)
    supporting_evidence_ids: list[str] = Field(min_length=1)

    @field_validator(
        "supporting_finding_ids",
        mode="before",
    )
    @classmethod
    def validate_finding_ids(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("Supporting Finding IDs must be a list.")

        normalized = [_normalize_uuid(value) for value in values]

        if len(normalized) != len(set(normalized)):
            raise ValueError("Supporting Finding IDs must not contain duplicates.")

        return normalized

    @field_validator("supporting_evidence_ids")
    @classmethod
    def validate_evidence_ids(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]

        if any(not value for value in normalized):
            raise ValueError("Supporting Evidence IDs must not be blank.")

        if len(normalized) != len(set(normalized)):
            raise ValueError(
                "Supporting Evidence IDs must not contain duplicates."
            )

        return normalized

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        value = value.strip()

        if not value:
            raise ValueError("Rationale must not be blank.")

        return value

class NonBlockingQuestionAssessment(BaseModel):
    """Why an unresolved Question does not block objective completion."""

    model_config = ConfigDict(extra="forbid")

    question_id: str
    status: QuestionStatus
    rationale: str = Field(min_length=1)

    @field_validator("question_id", mode="before")
    @classmethod
    def validate_question_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Rationale must not be blank.")
        return value

    @model_validator(mode="after")
    def validate_unresolved_status(self) -> NonBlockingQuestionAssessment:
        if self.status == QuestionStatus.RESOLVED:
            raise ValueError(
                "A non-blocking Question must not have RESOLVED status."
            )
        return self


class InvestigationCompletionAssessment(BaseModel):
    """Typed evidence-backed assessment of objective satisfaction."""

    model_config = ConfigDict(extra="forbid")

    objective_satisfaction_rationale: str = Field(min_length=1)
    supporting_finding_ids: list[str] = Field(min_length=1)
    supporting_evidence_ids: list[str] = Field(min_length=1)
    non_blocking_questions: list[NonBlockingQuestionAssessment] = Field(
        default_factory=list
    )

    @field_validator("objective_satisfaction_rationale")
    @classmethod
    def validate_rationale(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Objective satisfaction rationale must not be blank.")
        return value

    @field_validator("supporting_finding_ids", mode="before")
    @classmethod
    def validate_finding_ids(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("Supporting Finding IDs must be a list.")

        normalized = [_normalize_uuid(value) for value in values]

        if len(normalized) != len(set(normalized)):
            raise ValueError("Supporting Finding IDs must not contain duplicates.")

        return normalized

    @field_validator("supporting_evidence_ids")
    @classmethod
    def validate_evidence_ids(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]

        if any(not value for value in normalized):
            raise ValueError("Supporting Evidence IDs must not be blank.")

        if len(normalized) != len(set(normalized)):
            raise ValueError(
                "Supporting Evidence IDs must not contain duplicates."
            )

        return normalized

    @model_validator(mode="after")
    def validate_non_blocking_questions(
        self,
    ) -> InvestigationCompletionAssessment:
        question_ids = [
            item.question_id for item in self.non_blocking_questions
        ]

        if len(question_ids) != len(set(question_ids)):
            raise ValueError(
                "Non-blocking Question IDs must not contain duplicates."
            )

        return self

class InvestigationQuestion(BaseModel):
    """An information need that contributes to an investigation objective."""

    question_id: str = Field(default_factory=lambda: str(uuid4()))
    content: str = Field(min_length=1)
    status: QuestionStatus = Field(default=QuestionStatus.OPEN)

    @field_validator("question_id", mode="before")
    @classmethod
    def validate_question_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Question content must not be blank.")
        return value


class InvestigationFinding(BaseModel):
    """An interpreted conclusion linked to questions and source evidence."""

    finding_id: str = Field(default_factory=lambda: str(uuid4()))
    content: str = Field(min_length=1)
    status: FindingStatus = Field(default=FindingStatus.PROPOSED)
    question_ids: list[str] = Field(min_length=1)
    evidence_ids: list[str] = Field(default_factory=list)
    related_finding_ids: list[str] = Field(default_factory=list)

    @field_validator("finding_id", mode="before")
    @classmethod
    def validate_finding_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("content")
    @classmethod
    def validate_content(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Finding content must not be blank.")
        return value

    @field_validator("question_ids", "related_finding_ids", mode="before")
    @classmethod
    def validate_uuid_references(cls, values: object) -> list[str]:
        if not isinstance(values, (list, tuple)):
            raise ValueError("UUID references must be provided as a list.")
        normalized = [_normalize_uuid(value) for value in values]
        if len(normalized) != len(set(normalized)):
            raise ValueError("UUID reference lists must not contain duplicates.")
        return normalized

    @field_validator("evidence_ids")
    @classmethod
    def validate_evidence_references(cls, values: list[str]) -> list[str]:
        normalized = [value.strip() for value in values]
        if any(not value for value in normalized):
            raise ValueError("Evidence IDs must not be blank.")
        if len(normalized) != len(set(normalized)):
            raise ValueError("Evidence IDs must not contain duplicates.")
        return normalized


class Investigation(BaseModel):
    """Aggregate owning the questions and findings for one loop invocation."""

    investigation_id: str = Field(default_factory=lambda: str(uuid4()))
    thread_id: str = Field(min_length=1)
    objective: str = Field(min_length=1)
    status: InvestigationStatus = Field(default=InvestigationStatus.ACTIVE)
    revision: int = Field(default=0, ge=0)
    questions: list[InvestigationQuestion] = Field(min_length=1)
    findings: list[InvestigationFinding] = Field(default_factory=list)

    @field_validator("investigation_id", mode="before")
    @classmethod
    def validate_investigation_id(cls, value: object) -> str:
        return _normalize_uuid(value)

    @field_validator("thread_id", "objective")
    @classmethod
    def validate_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Value must not be blank.")
        return value

    @model_validator(mode="after")
    def validate_aggregate_relationships(self) -> Investigation:
        question_ids = [question.question_id for question in self.questions]
        if len(question_ids) != len(set(question_ids)):
            raise ValueError("Question IDs must be unique within an investigation.")

        finding_ids = [finding.finding_id for finding in self.findings]
        if len(finding_ids) != len(set(finding_ids)):
            raise ValueError("Finding IDs must be unique within an investigation.")

        question_id_set = set(question_ids)
        finding_id_set = set(finding_ids)

        for finding in self.findings:
            if not set(finding.question_ids).issubset(question_id_set):
                raise ValueError(
                    "Each finding question_id must reference a question "
                    "within the same investigation."
                )

            if finding.finding_id in finding.related_finding_ids:
                raise ValueError("A finding must not reference itself.")

            if not set(finding.related_finding_ids).issubset(finding_id_set):
                raise ValueError(
                    "Each related_finding_id must reference a finding "
                    "within the same investigation."
                )

        return self
