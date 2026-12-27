from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationFinding,
    InvestigationQuestion,
    QuestionResolutionAssessment,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    FindingTransitionProposal,
    QuestionTransitionProposal,
)

QUESTION_TRANSITIONS: dict[
    QuestionStatus,
    frozenset[QuestionStatus],
] = {
    QuestionStatus.OPEN: frozenset(
        {
            QuestionStatus.IN_PROGRESS,
            QuestionStatus.PARTIALLY_RESOLVED,
            QuestionStatus.RESOLVED,
            QuestionStatus.BLOCKED,
        }
    ),
    QuestionStatus.IN_PROGRESS: frozenset(
        {
            QuestionStatus.PARTIALLY_RESOLVED,
            QuestionStatus.RESOLVED,
            QuestionStatus.BLOCKED,
        }
    ),
    QuestionStatus.PARTIALLY_RESOLVED: frozenset(
        {
            QuestionStatus.IN_PROGRESS,
            QuestionStatus.RESOLVED,
            QuestionStatus.BLOCKED,
        }
    ),
    QuestionStatus.BLOCKED: frozenset(
        {
            QuestionStatus.IN_PROGRESS,
            QuestionStatus.PARTIALLY_RESOLVED,
            QuestionStatus.RESOLVED,
        }
    ),
    QuestionStatus.RESOLVED: frozenset(
        {
            QuestionStatus.IN_PROGRESS,
            QuestionStatus.PARTIALLY_RESOLVED,
            QuestionStatus.BLOCKED,
        }
    ),
}

FINDING_TRANSITIONS: dict[
    FindingStatus,
    frozenset[FindingStatus],
] = {
    FindingStatus.PROPOSED: frozenset({
        FindingStatus.TENTATIVE,
        FindingStatus.SUPPORTED,
        FindingStatus.CONTESTED,
        FindingStatus.SUPERSEDED,
        FindingStatus.RETRACTED,
    }),
    FindingStatus.TENTATIVE: frozenset({
        FindingStatus.SUPPORTED,
        FindingStatus.CONTESTED,
        FindingStatus.SUPERSEDED,
        FindingStatus.RETRACTED,
    }),
    FindingStatus.SUPPORTED: frozenset({
        FindingStatus.TENTATIVE,
        FindingStatus.CONTESTED,
        FindingStatus.SUPERSEDED,
        FindingStatus.RETRACTED,
    }),
    FindingStatus.CONTESTED: frozenset({
        FindingStatus.TENTATIVE,
        FindingStatus.SUPPORTED,
        FindingStatus.SUPERSEDED,
        FindingStatus.RETRACTED,
    }),
    FindingStatus.SUPERSEDED: frozenset(),
    FindingStatus.RETRACTED: frozenset(),
}

class InvestigationReferenceValidator(Protocol):
    """Application-boundary validation of external references."""

    def validate_event_references(
        self,
        *,
        investigation_id: str,
        event_ids: set[str],
    ) -> None: ...

    def validate_evidence_references(
        self,
        *,
        investigation_id: str,
        thread_id: str,
        evidence_ids: set[str],
    ) -> None: ...


@dataclass(frozen=True)
class QuestionTransitionRecord:
    """Immutable history record for one Question status transition."""

    investigation_id: str
    question_id: str

    from_status: QuestionStatus
    to_status: QuestionStatus

    rationale: str
    source_event_ids: tuple[str, ...]

    resulting_revision: int

    resolution_assessment: QuestionResolutionAssessment | None = None

@dataclass(frozen=True)
class FindingTransitionRecord:
    """Immutable history record for one Finding status transition."""

    investigation_id: str
    finding_id: str

    from_status: FindingStatus
    to_status: FindingStatus

    rationale: str
    source_event_ids: tuple[str, ...]

    resulting_revision: int

    supporting_evidence_ids: tuple[str, ...] = ()
    contradicting_evidence_ids: tuple[str, ...] = ()
    invalidating_evidence_ids: tuple[str, ...] = ()
    replacement_finding_id: str | None = None

def validate_question_transition(
    *,
    investigation: Investigation,
    question: InvestigationQuestion,
    proposal: QuestionTransitionProposal,
) -> None:
    current_status = question.status
    target_status = proposal.target_status

    if target_status not in QUESTION_TRANSITIONS[current_status]:
        raise ValueError(
            f"Illegal Question transition: "
            f"{current_status.value} -> {target_status.value}."
        )

    if (
        current_status != QuestionStatus.BLOCKED
        and proposal.blocker_resolution is not None
    ):
        raise ValueError("blocker_resolution is only valid when leaving BLOCKED.")

    if current_status != QuestionStatus.RESOLVED and (
        proposal.reopening_reason is not None or proposal.reopening_evidence_ids
    ):
        raise ValueError("Reopening details are only valid when leaving RESOLVED.")

    if proposal.reopening_evidence_ids and not proposal.reopening_reason:
        raise ValueError("Reopening Evidence requires a reopening_reason.")

    if target_status == QuestionStatus.IN_PROGRESS:
        if current_status == QuestionStatus.BLOCKED:
            if not proposal.blocker_resolution:
                raise ValueError("Leaving BLOCKED requires blocker_resolution.")

        if current_status == QuestionStatus.RESOLVED:
            if not proposal.reopening_reason:
                raise ValueError("Leaving RESOLVED requires reopening_reason.")

    elif target_status == QuestionStatus.PARTIALLY_RESOLVED:
        if not proposal.linked_finding_ids:
            raise ValueError("PARTIALLY_RESOLVED requires linked Findings.")

        if not proposal.remaining_gap:
            raise ValueError("PARTIALLY_RESOLVED requires remaining_gap.")

        findings_by_id = {
            finding.finding_id: finding for finding in investigation.findings
        }

        for finding_id in proposal.linked_finding_ids:
            finding = findings_by_id.get(finding_id)

            if finding is None:
                raise ValueError("PARTIALLY_RESOLVED references an unknown Finding.")

            if question.question_id not in finding.question_ids:
                raise ValueError(
                    "PARTIALLY_RESOLVED Findings must link to the Question."
                )

        if current_status == QuestionStatus.BLOCKED:
            if not proposal.blocker_resolution:
                raise ValueError("Leaving BLOCKED requires blocker_resolution.")

        if current_status == QuestionStatus.RESOLVED:
            if not proposal.reopening_reason:
                raise ValueError("Leaving RESOLVED requires reopening_reason.")

    elif target_status == QuestionStatus.RESOLVED:
        assessment = proposal.resolution_assessment

        if assessment is None:
            raise ValueError("RESOLVED requires a resolution_assessment.")

        if current_status == QuestionStatus.BLOCKED:
            if not proposal.blocker_resolution:
                raise ValueError("Leaving BLOCKED requires blocker_resolution.")

        if current_status == QuestionStatus.RESOLVED:
            raise ValueError("A no-op RESOLVED transition is not allowed.")

        _validate_resolution_assessment(
            investigation=investigation,
            question=question,
            assessment=assessment,
        )

    elif target_status == QuestionStatus.BLOCKED:
        if not proposal.blocker_description:
            raise ValueError("BLOCKED requires a concrete blocker.")

        if current_status == QuestionStatus.RESOLVED:
            if not proposal.reopening_reason:
                raise ValueError("Leaving RESOLVED requires reopening_reason.")

def validate_finding_transition(
    *,
    investigation: Investigation,
    finding: InvestigationFinding,
    proposal: FindingTransitionProposal,
) -> None:
    current_status = finding.status
    target_status = proposal.target_status

    if target_status not in FINDING_TRANSITIONS[current_status]:
        raise ValueError(
            f"Illegal Finding transition: "
            f"{current_status.value} -> {target_status.value}."
        )

    if target_status == FindingStatus.SUPPORTED:
        if not proposal.supporting_evidence_ids:
            raise ValueError(
                "SUPPORTED requires supporting Evidence IDs."
            )

        if current_status == FindingStatus.CONTESTED:
            if not proposal.rationale:
                raise ValueError(
                    "CONTESTED -> SUPPORTED requires an explanation "
                    "of how the conflict was resolved or why it "
                    "does not apply."
                )

    elif target_status == FindingStatus.CONTESTED:
        if not proposal.contradicting_evidence_ids:
            raise ValueError(
                "CONTESTED requires contradicting Evidence IDs."
            )

    elif target_status == FindingStatus.SUPERSEDED:
        replacement_id = proposal.replacement_finding_id

        if replacement_id is None:
            raise ValueError(
                "SUPERSEDED requires a replacement Finding."
            )

        if replacement_id == finding.finding_id:
            raise ValueError(
                "A Finding cannot supersede itself."
            )

        replacement = next(
            (
                item
                for item in investigation.findings
                if item.finding_id == replacement_id
            ),
            None,
        )

        if replacement is None:
            raise ValueError(
                "Replacement Finding does not exist "
                "in this Investigation."
            )

        if replacement.status not in {
            FindingStatus.TENTATIVE,
            FindingStatus.SUPPORTED,
        }:
            raise ValueError(
                "Replacement Finding must be TENTATIVE or SUPPORTED."
            )

        if not set(finding.question_ids).intersection(
            replacement.question_ids
        ):
            raise ValueError(
                "Replacement Finding must share at least one "
                "Question with the superseded Finding."
            )

    elif target_status == FindingStatus.RETRACTED:
        if not proposal.rationale.strip():
            raise ValueError(
                "RETRACTED requires a specific withdrawal rationale."
            )

def _validate_resolution_assessment(
    *,
    investigation: Investigation,
    question: InvestigationQuestion,
    assessment: QuestionResolutionAssessment,
) -> None:
    findings_by_id = {finding.finding_id: finding for finding in investigation.findings}

    supporting_findings: list[InvestigationFinding] = []

    for finding_id in assessment.supporting_finding_ids:
        finding = findings_by_id.get(finding_id)

        if finding is None:
            raise ValueError("Resolution assessment references an unknown Finding.")

        if question.question_id not in finding.question_ids:
            raise ValueError("Resolution assessment Finding must link to the Question.")

        if finding.status != FindingStatus.SUPPORTED:
            raise ValueError("Resolution assessment Findings must be SUPPORTED.")

        supporting_findings.append(finding)

    available_evidence_ids = {
        evidence_id
        for finding in supporting_findings
        for evidence_id in finding.evidence_ids
    }

    if not set(assessment.supporting_evidence_ids).issubset(available_evidence_ids):
        raise ValueError(
            "Resolution assessment Evidence must be referenced "
            "by its supporting Findings."
        )


def apply_question_transitions(
    *,
    investigation: Investigation,
    proposals: list[QuestionTransitionProposal],
    resulting_revision: int,
) -> tuple[
    list[InvestigationQuestion],
    tuple[QuestionTransitionRecord, ...],
]:
    """Apply transitions to copied Questions and return ledger records."""

    questions = [question.model_copy(deep=True) for question in investigation.questions]

    questions_by_id = {question.question_id: question for question in questions}

    records: list[QuestionTransitionRecord] = []

    for proposal in proposals:
        question = questions_by_id.get(proposal.question_id)

        if question is None:
            raise ValueError("Question transition references an unknown Question.")

        validate_question_transition(
            investigation=investigation,
            question=question,
            proposal=proposal,
        )

        previous_status = question.status

        question.status = proposal.target_status

        records.append(
            QuestionTransitionRecord(
                investigation_id=investigation.investigation_id,
                question_id=question.question_id,
                from_status=previous_status,
                to_status=proposal.target_status,
                rationale=proposal.rationale,
                source_event_ids=tuple(proposal.source_event_ids),
                resulting_revision=resulting_revision,
                resolution_assessment=proposal.resolution_assessment,
            )
        )

    return questions, tuple(records)

def apply_finding_transitions(
    *,
    investigation: Investigation,
    proposals: list[FindingTransitionProposal],
    resulting_revision: int,
) -> tuple[
    list[InvestigationFinding],
    tuple[FindingTransitionRecord, ...],
]:
    """Apply Finding transitions to copies and return immutable records."""

    findings = [
        finding.model_copy(deep=True)
        for finding in investigation.findings
    ]

    findings_by_id = {
        finding.finding_id: finding
        for finding in findings
    }

    proposal_finding_ids = [
        proposal.finding_id
        for proposal in proposals
    ]

    if len(proposal_finding_ids) != len(set(proposal_finding_ids)):
        raise ValueError(
            "A Finding may have at most one transition per application."
        )

    records: list[FindingTransitionRecord] = []

    for proposal in proposals:
        finding = findings_by_id.get(proposal.finding_id)

        if finding is None:
            raise ValueError(
                "Finding transition references an unknown Finding."
            )

        validate_finding_transition(
            investigation=investigation,
            finding=finding,
            proposal=proposal,
        )

        previous_status = finding.status
        finding.status = proposal.target_status

        records.append(
            FindingTransitionRecord(
                investigation_id=investigation.investigation_id,
                finding_id=finding.finding_id,
                from_status=previous_status,
                to_status=proposal.target_status,
                rationale=proposal.rationale,
                source_event_ids=tuple(proposal.source_event_ids),
                resulting_revision=resulting_revision,
                supporting_evidence_ids=tuple(
                    proposal.supporting_evidence_ids
                ),
                contradicting_evidence_ids=tuple(
                    proposal.contradicting_evidence_ids
                ),
                invalidating_evidence_ids=tuple(
                    proposal.invalidating_evidence_ids
                ),
                replacement_finding_id=proposal.replacement_finding_id,
            )
        )

    return findings, tuple(records)