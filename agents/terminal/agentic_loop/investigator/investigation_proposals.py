from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class InitialInvestigationQuestionsProposal(BaseModel):
    """Untrusted initial Question proposal produced by the Investigation Agent."""

    model_config = ConfigDict(extra="forbid")

    questions: list[str] = Field(
        min_length=1,
        description=(
            "Initial information needs that should be investigated "
            "to make progress toward the original objective."
        ),
    )

    @field_validator("questions")
    @classmethod
    def validate_questions(cls, values: list[str]) -> list[str]:
        normalized = []
        seen: set[str] = set()

        for question in values:
            question = question.strip()

            if not question:
                raise ValueError(
                    "Initial investigation questions must not be blank."
                )

            normalized_question = question.casefold()

            if normalized_question in seen:
                raise ValueError(
                    "Initial investigation questions must not contain duplicates."
                )

            seen.add(normalized_question)
            normalized.append(question)

        return normalized