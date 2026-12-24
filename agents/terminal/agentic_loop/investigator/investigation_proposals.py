from __future__ import annotations

from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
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
    """Append-only changes proposed for an existing Investigation.

    This proposal cannot modify existing records or assign domain
    identifiers and lifecycle statuses.
    """

    model_config = ConfigDict(extra="forbid")

    add_questions: list[str] = Field(default_factory=list)

    add_findings: list[InvestigationFindingProposal] = Field(default_factory=list)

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
    def require_at_least_one_update(self) -> InvestigationUpdateProposal:
        if not self.add_questions and not self.add_findings:
            raise ValueError(
                "An Investigation update must propose at least one change."
            )

        return self
