from __future__ import annotations
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import datetime

from agents.terminal.agentic_loop.investigator.investigation_contracts import (
    InvestigationIdempotencyRecord,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationFinding,
    InvestigationQuestion,
    InvestigationStatus,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InvestigationUpdateProposal,
)
from agents.terminal.evidence.store import EvidenceStore

SourceEventValidator = Callable[
    [Investigation, tuple[str, ...]],
    Awaitable[None],
]

IdGenerator = Callable[[], str]

Clock = Callable[[], datetime]


async def apply_investigation_update(
    *,
    investigation: Investigation,
    proposal: InvestigationUpdateProposal,
    source_event_validator: SourceEventValidator,
    evidence_store: EvidenceStore,
    id_generator: IdGenerator,
    clock: Clock,
    idempotency_records: MutableMapping[
        str,
        InvestigationIdempotencyRecord,
    ],
) -> Investigation:
    """Validate and apply an Investigation update.

    Dependencies are injected by the caller:

    - source_event_validator validates source-event existence and ownership.
    - evidence_store provides thread-scoped Evidence lookup.
    - id_generator supplies IDs for application-created records.
    - clock supplies the accepted update timestamp.
    - idempotency_records stores accepted proposal records, keyed by proposal ID.
      The caller owns the mapping and its lifetime.

    The application boundary does not own or construct these dependencies.

    The deterministic update orchestration and dependency usage will be
    implemented in the subsequent application step.
    """

    if not isinstance(investigation, Investigation):
        raise TypeError("investigation must be an Investigation.")

    if not isinstance(proposal, InvestigationUpdateProposal):
        raise TypeError("proposal must be an InvestigationUpdateProposal.")

    # Reconstruct the current aggregate from its serialized data.
    # This ensures existing nested relationships are validated again
    # rather than trusting potentially mutated in-memory collections.
    current = Investigation.model_validate(investigation.model_dump(mode="python"))

    if current.status != InvestigationStatus.ACTIVE:
        raise ValueError("Only ACTIVE Investigations can accept append-only updates.")

    # ==========================================================
    # VALIDATE AND CREATE NEW QUESTIONS
    # ==========================================================

    existing_question_contents = {
        question.content.casefold() for question in current.questions
    }

    new_questions = []

    for content in proposal.add_questions:

        normalized_content = content.casefold()

        if normalized_content in existing_question_contents:
            raise ValueError(
                "A proposed Question already exists in this Investigation: "
                f"{content}"
            )

        existing_question_contents.add(normalized_content)

        new_questions.append(
            InvestigationQuestion(
                content=content,
                status=QuestionStatus.OPEN,
            )
        )

    # ==========================================================
    # VALIDATE AND CREATE NEW FINDINGS
    # ==========================================================

    existing_question_ids = {question.question_id for question in current.questions}

    existing_finding_ids = {finding.finding_id for finding in current.findings}

    new_findings = []

    for finding_proposal in proposal.add_findings:

        missing_questions = set(finding_proposal.question_ids) - existing_question_ids

        if missing_questions:
            raise ValueError(
                "A proposed Finding references Questions that do not "
                "exist in the current Investigation: "
                f"{sorted(missing_questions)}"
            )

        missing_findings = (
            set(finding_proposal.related_finding_ids) - existing_finding_ids
        )

        if missing_findings:
            raise ValueError(
                "A proposed Finding references related Findings that "
                "do not exist in the current Investigation: "
                f"{sorted(missing_findings)}"
            )

        new_findings.append(
            InvestigationFinding(
                content=finding_proposal.content,
                status=FindingStatus.PROPOSED,
                question_ids=finding_proposal.question_ids,
                evidence_ids=finding_proposal.evidence_ids,
                related_finding_ids=finding_proposal.related_finding_ids,
            )
        )

    # ==========================================================
    # BUILD A NEW AGGREGATE
    # ==========================================================

    updated_data = current.model_dump(mode="python")

    updated_data["questions"] = [
        question.model_dump(mode="python")
        for question in [
            *current.questions,
            *new_questions,
        ]
    ]

    updated_data["findings"] = [
        finding.model_dump(mode="python")
        for finding in [
            *current.findings,
            *new_findings,
        ]
    ]

    # Reconstructing the aggregate runs the authoritative domain
    # validation again, including all internal relationship checks.
    return Investigation.model_validate(updated_data)
