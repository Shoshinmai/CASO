from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from typing import Protocol

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationCompletionAssessment,
    InvestigationFinding,
    InvestigationQuestion,
    InvestigationStatus,
    QuestionResolutionAssessment,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    FindingTransitionProposal,
    InvestigationTransitionProposal,
    InvestigationUpdateProposal,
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
    FindingStatus.PROPOSED: frozenset(
        {
            FindingStatus.TENTATIVE,
            FindingStatus.SUPPORTED,
            FindingStatus.CONTESTED,
            FindingStatus.SUPERSEDED,
            FindingStatus.RETRACTED,
        }
    ),
    FindingStatus.TENTATIVE: frozenset(
        {
            FindingStatus.SUPPORTED,
            FindingStatus.CONTESTED,
            FindingStatus.SUPERSEDED,
            FindingStatus.RETRACTED,
        }
    ),
    FindingStatus.SUPPORTED: frozenset(
        {
            FindingStatus.TENTATIVE,
            FindingStatus.CONTESTED,
            FindingStatus.SUPERSEDED,
            FindingStatus.RETRACTED,
        }
    ),
    FindingStatus.CONTESTED: frozenset(
        {
            FindingStatus.TENTATIVE,
            FindingStatus.SUPPORTED,
            FindingStatus.SUPERSEDED,
            FindingStatus.RETRACTED,
        }
    ),
    FindingStatus.SUPERSEDED: frozenset(),
    FindingStatus.RETRACTED: frozenset(),
}

INVESTIGATION_TRANSITIONS: dict[
    InvestigationStatus,
    frozenset[InvestigationStatus],
] = {
    InvestigationStatus.ACTIVE: frozenset(
        {
            InvestigationStatus.BLOCKED,
            InvestigationStatus.COMPLETED,
            InvestigationStatus.FAILED,
        }
    ),
    InvestigationStatus.BLOCKED: frozenset(
        {
            InvestigationStatus.ACTIVE,
            InvestigationStatus.COMPLETED,
            InvestigationStatus.FAILED,
        }
    ),
    InvestigationStatus.COMPLETED: frozenset(),
    InvestigationStatus.FAILED: frozenset(),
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


@dataclass(frozen=True)
class InvestigationTransitionRecord:
    """Immutable history record for an Investigation lifecycle transition."""

    investigation_id: str

    from_status: InvestigationStatus
    to_status: InvestigationStatus

    rationale: str
    source_event_ids: tuple[str, ...]

    resulting_revision: int

    blocker_description: str | None = None
    affected_question_ids: tuple[str, ...] = ()
    blocker_resolution: str | None = None
    completion_assessment: InvestigationCompletionAssessment | None = None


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
            raise ValueError("SUPPORTED requires supporting Evidence IDs.")

        if current_status == FindingStatus.CONTESTED:
            if not proposal.rationale:
                raise ValueError(
                    "CONTESTED -> SUPPORTED requires an explanation "
                    "of how the conflict was resolved or why it "
                    "does not apply."
                )

    elif target_status == FindingStatus.CONTESTED:
        if not proposal.contradicting_evidence_ids:
            raise ValueError("CONTESTED requires contradicting Evidence IDs.")

    elif target_status == FindingStatus.SUPERSEDED:
        replacement_id = proposal.replacement_finding_id

        if replacement_id is None:
            raise ValueError("SUPERSEDED requires a replacement Finding.")

        if replacement_id == finding.finding_id:
            raise ValueError("A Finding cannot supersede itself.")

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
                "Replacement Finding does not exist " "in this Investigation."
            )

        if replacement.status not in {
            FindingStatus.TENTATIVE,
            FindingStatus.SUPPORTED,
        }:
            raise ValueError("Replacement Finding must be TENTATIVE or SUPPORTED.")

        if not set(finding.question_ids).intersection(replacement.question_ids):
            raise ValueError(
                "Replacement Finding must share at least one "
                "Question with the superseded Finding."
            )

    elif target_status == FindingStatus.RETRACTED:
        if not proposal.rationale.strip():
            raise ValueError("RETRACTED requires a specific withdrawal rationale.")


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


def _validate_completion_assessment(
    *,
    investigation: Investigation,
    assessment: InvestigationCompletionAssessment,
) -> None:
    findings_by_id = {finding.finding_id: finding for finding in investigation.findings}

    supporting_findings = []

    for finding_id in assessment.supporting_finding_ids:
        finding = findings_by_id.get(finding_id)

        if finding is None:
            raise ValueError("Completion assessment references an unknown Finding.")

        if finding.status != FindingStatus.SUPPORTED:
            raise ValueError("Completion assessment Findings must be SUPPORTED.")

        supporting_findings.append(finding)

    available_evidence_ids = {
        evidence_id
        for finding in supporting_findings
        for evidence_id in finding.evidence_ids
    }

    if not set(assessment.supporting_evidence_ids).issubset(available_evidence_ids):
        raise ValueError(
            "Completion assessment Evidence must be referenced "
            "by its supporting Findings."
        )

    unresolved_questions = {
        question.question_id: question
        for question in investigation.questions
        if question.status != QuestionStatus.RESOLVED
    }

    assessed_questions = {
        item.question_id: item for item in assessment.non_blocking_questions
    }

    if set(assessed_questions) != set(unresolved_questions):
        raise ValueError(
            "Completion assessment must include every non-RESOLVED "
            "Question exactly once and no other Questions."
        )

    for question_id, question in unresolved_questions.items():
        assessment_item = assessed_questions[question_id]

        if assessment_item.status != question.status:
            raise ValueError(
                "Non-blocking Question assessment status must match "
                "the candidate Investigation Question status."
            )


def validate_investigation_transition(
    *,
    investigation: Investigation,
    proposal: InvestigationTransitionProposal,
    validation_investigation: Investigation | None = None,
) -> None:
    assessment_investigation = (
        validation_investigation
        if validation_investigation is not None
        else investigation
    )
    current_status = investigation.status
    target_status = proposal.target_status

    if target_status not in INVESTIGATION_TRANSITIONS[current_status]:
        raise ValueError(
            f"Illegal Investigation transition: "
            f"{current_status.value} -> {target_status.value}."
        )

    if proposal.blocker_resolution is not None and not (
        current_status == InvestigationStatus.BLOCKED
        and target_status == InvestigationStatus.ACTIVE
    ):
        raise ValueError("blocker_resolution is only valid for BLOCKED -> ACTIVE.")

    if target_status == InvestigationStatus.ACTIVE:
        if current_status == InvestigationStatus.BLOCKED:
            if not proposal.blocker_resolution:
                raise ValueError("BLOCKED -> ACTIVE requires blocker_resolution.")

    elif target_status == InvestigationStatus.BLOCKED:
        if not proposal.blocker_description:
            raise ValueError("BLOCKED requires a concrete blocker_description.")

        question_ids = {question.question_id for question in investigation.questions}

        if not set(proposal.affected_question_ids).issubset(question_ids):
            raise ValueError("BLOCKED references an unknown affected Question.")

    elif target_status == InvestigationStatus.COMPLETED:
        assessment = proposal.completion_assessment

        if assessment is None:
            raise ValueError("COMPLETED requires a completion_assessment.")

        _validate_completion_assessment(
            investigation=assessment_investigation,
            assessment=assessment,
        )


def _validate_candidate_proposal_delta(
    *,
    original: Investigation,
    candidate: Investigation,
    proposal: InvestigationUpdateProposal,
) -> None:
    """Ensure the candidate contains only changes authorized by the proposal."""

    original_questions = {
        question.question_id: question for question in original.questions
    }
    candidate_questions = {
        question.question_id: question for question in candidate.questions
    }

    original_findings = {finding.finding_id: finding for finding in original.findings}
    candidate_findings = {finding.finding_id: finding for finding in candidate.findings}

    original_question_ids = set(original_questions)
    original_finding_ids = set(original_findings)

    # ------------------------------------------------------
    # Existing entities must never disappear.
    # ------------------------------------------------------

    if not original_question_ids.issubset(candidate_questions):
        raise ValueError("Candidate state must preserve every pre-existing Question.")

    if not original_finding_ids.issubset(candidate_findings):
        raise ValueError("Candidate state must preserve every pre-existing Finding.")

    # ------------------------------------------------------
    # Validate Question changes.
    # ------------------------------------------------------

    question_transitions = {
        item.question_id: item for item in proposal.question_transitions
    }

    for question_id, original_question in original_questions.items():
        candidate_question = candidate_questions[question_id]
        transition = question_transitions.get(question_id)

        expected_status = (
            transition.target_status
            if transition is not None
            else original_question.status
        )

        if candidate_question.content != original_question.content:
            raise ValueError("A proposal must not modify existing Question content.")

        if candidate_question.status != expected_status:
            raise ValueError(
                "Existing Question status must change only through "
                "its proposed transition."
            )

    new_questions = [
        question
        for question_id, question in candidate_questions.items()
        if question_id not in original_question_ids
    ]

    expected_question_contents = Counter(proposal.add_questions)
    actual_question_contents = Counter(question.content for question in new_questions)

    if actual_question_contents != expected_question_contents:
        raise ValueError(
            "Candidate Questions must exactly match the proposed additions."
        )

    if any(question.status != QuestionStatus.OPEN for question in new_questions):
        raise ValueError("New Questions must begin with OPEN status.")

    all_question_contents = [
        question.content.casefold() for question in candidate.questions
    ]

    if len(all_question_contents) != len(set(all_question_contents)):
        raise ValueError(
            "Candidate Investigation must not contain duplicate Questions."
        )

    # ------------------------------------------------------
    # Validate Finding changes.
    # ------------------------------------------------------

    finding_transitions = {
        item.finding_id: item for item in proposal.finding_transitions
    }

    for finding_id, original_finding in original_findings.items():
        candidate_finding = candidate_findings[finding_id]
        transition = finding_transitions.get(finding_id)

        expected_status = (
            transition.target_status
            if transition is not None
            else original_finding.status
        )

        if candidate_finding.content != original_finding.content:
            raise ValueError("A proposal must not modify existing Finding content.")

        if candidate_finding.question_ids != original_finding.question_ids:
            raise ValueError(
                "A proposal must not modify existing Finding Question links."
            )

        if (
            candidate_finding.related_finding_ids
            != original_finding.related_finding_ids
        ):
            raise ValueError(
                "A proposal must not modify existing Finding relationships."
            )

        if candidate_finding.status != expected_status:
            raise ValueError(
                "Existing Finding status must change only through "
                "its proposed transition."
            )

        expected_evidence_ids = list(original_finding.evidence_ids)

        if transition is not None:
            transition_evidence_ids = (
                *transition.supporting_evidence_ids,
                *transition.contradicting_evidence_ids,
                *transition.invalidating_evidence_ids,
            )

            expected_evidence_ids = list(
                dict.fromkeys(
                    [
                        *expected_evidence_ids,
                        *transition_evidence_ids,
                    ]
                )
            )

        if candidate_finding.evidence_ids != expected_evidence_ids:
            raise ValueError(
                "Existing Finding Evidence may only be extended by "
                "Evidence references in its proposed transition."
            )

    # ------------------------------------------------------
    # Validate new Finding additions.
    # ------------------------------------------------------

    new_findings = [
        finding
        for finding_id, finding in candidate_findings.items()
        if finding_id not in original_finding_ids
    ]

    def finding_payload(
        *,
        content: str,
        question_ids: list[str],
        evidence_ids: list[str],
        related_finding_ids: list[str],
    ) -> tuple:
        return (
            content,
            tuple(question_ids),
            tuple(evidence_ids),
            tuple(related_finding_ids),
        )

    expected_finding_payloads = Counter(
        finding_payload(
            content=item.content,
            question_ids=item.question_ids,
            evidence_ids=item.evidence_ids,
            related_finding_ids=item.related_finding_ids,
        )
        for item in proposal.add_findings
    )

    actual_finding_payloads = Counter(
        finding_payload(
            content=item.content,
            question_ids=item.question_ids,
            evidence_ids=item.evidence_ids,
            related_finding_ids=item.related_finding_ids,
        )
        for item in new_findings
    )

    if actual_finding_payloads != expected_finding_payloads:
        raise ValueError(
            "Candidate Findings must exactly match the proposed additions."
        )

    for finding in new_findings:
        if finding.status != FindingStatus.PROPOSED:
            raise ValueError("New Findings must begin with PROPOSED status.")

        if not set(finding.question_ids).issubset(original_question_ids):
            raise ValueError("New Findings may only reference pre-existing Questions.")

        if not set(finding.related_finding_ids).issubset(original_finding_ids):
            raise ValueError("New Findings may only reference pre-existing Findings.")


def validate_candidate_investigation(
    *,
    original: Investigation,
    candidate: Investigation,
    proposal: InvestigationUpdateProposal,
) -> None:
    """Validate cross-entity invariants against the complete candidate state."""

    if candidate.investigation_id != original.investigation_id:
        raise ValueError("Candidate Investigation identity must not change.")

    if candidate.thread_id != original.thread_id:
        raise ValueError("Candidate Investigation thread ownership must not change.")

    if candidate.objective != original.objective:
        raise ValueError("Candidate Investigation objective must not change.")

    original_question_ids = {question.question_id for question in original.questions}

    original_finding_ids = {finding.finding_id for finding in original.findings}

    candidate_questions = {
        question.question_id: question for question in candidate.questions
    }

    candidate_findings = {finding.finding_id: finding for finding in candidate.findings}

    _validate_candidate_proposal_delta(
        original=original,
        candidate=candidate,
        proposal=proposal,
    )
    # ------------------------------------------------------
    # Validate revision and Investigation lifecycle state.
    # ------------------------------------------------------

    if candidate.revision != original.revision:
        raise ValueError(
            "Candidate revision must remain unchanged until "
            "the application boundary accepts the proposal."
        )

    expected_investigation_status = (
        proposal.investigation_transition.target_status
        if proposal.investigation_transition is not None
        else original.status
    )

    if candidate.status != expected_investigation_status:
        raise ValueError(
            "Candidate Investigation status does not match "
            "the proposed lifecycle transition."
        )

    # ------------------------------------------------------
    # Validate that every proposed entity transition was
    # actually reflected in the candidate state.
    # ------------------------------------------------------

    for transition in proposal.question_transitions:
        question = candidate_questions.get(transition.question_id)

        if question is None:
            raise ValueError("Candidate state is missing a transitioned Question.")

        if question.status != transition.target_status:
            raise ValueError(
                "Candidate Question status does not match " "its proposed transition."
            )

    for transition in proposal.finding_transitions:
        finding = candidate_findings.get(transition.finding_id)

        if finding is None:
            raise ValueError("Candidate state is missing a transitioned Finding.")

        if finding.status != transition.target_status:
            raise ValueError(
                "Candidate Finding status does not match " "its proposed transition."
            )

    # ------------------------------------------------------
    # Validate that transitions target pre-existing entities.
    # ------------------------------------------------------

    for transition in proposal.question_transitions:
        if transition.question_id not in original_question_ids:
            raise ValueError(
                "Question transitions may only target Questions "
                "that existed before the proposal."
            )

    for transition in proposal.finding_transitions:
        if transition.finding_id not in original_finding_ids:
            raise ValueError(
                "Finding transitions may only target Findings "
                "that existed before the proposal."
            )

    original_questions_by_id = {
        question.question_id: question for question in original.questions
    }

    original_findings_by_id = {
        finding.finding_id: finding for finding in original.findings
    }

    # Validate transition legality using original entity statuses,
    # but validate cross-entity references against the final candidate.

    for transition in proposal.question_transitions:
        validate_question_transition(
            investigation=candidate,
            question=original_questions_by_id[transition.question_id],
            proposal=transition,
        )

    for transition in proposal.finding_transitions:
        validate_finding_transition(
            investigation=candidate,
            finding=original_findings_by_id[transition.finding_id],
            proposal=transition,
        )

    if proposal.investigation_transition is not None:
        validate_investigation_transition(
            investigation=original,
            proposal=proposal.investigation_transition,
            validation_investigation=candidate,
        )

    # ------------------------------------------------------
    # Transition and assessment references may only target
    # Findings that existed before this proposal.
    # ------------------------------------------------------

    for transition in proposal.question_transitions:
        referenced_finding_ids = set(transition.linked_finding_ids)

        if transition.resolution_assessment is not None:
            referenced_finding_ids.update(
                transition.resolution_assessment.supporting_finding_ids
            )

        if not referenced_finding_ids.issubset(original_finding_ids):
            raise ValueError(
                "Question transitions and resolution assessments "
                "may only reference pre-existing Findings."
            )

    for transition in proposal.finding_transitions:
        if (
            transition.replacement_finding_id is not None
            and transition.replacement_finding_id not in original_finding_ids
        ):
            raise ValueError("A replacement Finding must exist before the proposal.")

    if proposal.investigation_transition is not None:
        transition = proposal.investigation_transition

        # Investigation transitions may only reference Questions
        # that existed before this proposal.
        referenced_question_ids = set(transition.affected_question_ids)

        assessment = transition.completion_assessment

        if assessment is not None:
            referenced_question_ids.update(
                item.question_id for item in assessment.non_blocking_questions
            )

            if not set(assessment.supporting_finding_ids).issubset(
                original_finding_ids
            ):
                raise ValueError(
                    "Investigation completion assessments may only "
                    "reference pre-existing Findings."
                )

        if not referenced_question_ids.issubset(original_question_ids):
            raise ValueError(
                "Investigation transitions and completion assessments "
                "may only reference pre-existing Questions."
            )

    # ------------------------------------------------------
    # Validate Question transition relationships against
    # the final candidate Findings.
    # ------------------------------------------------------

    for transition in proposal.question_transitions:
        question = candidate_questions.get(transition.question_id)

        if question is None:
            raise ValueError("Candidate state is missing a transitioned Question.")

        if transition.target_status == QuestionStatus.PARTIALLY_RESOLVED:
            for finding_id in transition.linked_finding_ids:
                finding = candidate_findings.get(finding_id)

                if finding is None:
                    raise ValueError(
                        "PARTIALLY_RESOLVED references an unknown " "candidate Finding."
                    )

                if question.question_id not in finding.question_ids:
                    raise ValueError(
                        "PARTIALLY_RESOLVED Findings must link "
                        "to the transitioned Question."
                    )

        elif transition.target_status == QuestionStatus.RESOLVED:
            assessment = transition.resolution_assessment

            if assessment is None:
                raise ValueError("RESOLVED requires a resolution_assessment.")

            _validate_resolution_assessment(
                investigation=candidate,
                question=question,
                assessment=assessment,
            )

    # ------------------------------------------------------
    # Validate supersession against final replacement status.
    # ------------------------------------------------------

    for transition in proposal.finding_transitions:
        if transition.target_status != FindingStatus.SUPERSEDED:
            continue

        finding = candidate_findings.get(transition.finding_id)
        replacement_id = transition.replacement_finding_id

        if finding is None or replacement_id is None:
            raise ValueError("Candidate supersession references an invalid Finding.")

        replacement = candidate_findings.get(replacement_id)

        if replacement is None:
            raise ValueError("Candidate replacement Finding does not exist.")

        if replacement.status not in {
            FindingStatus.TENTATIVE,
            FindingStatus.SUPPORTED,
        }:
            raise ValueError(
                "Final replacement Finding must be TENTATIVE " "or SUPPORTED."
            )

        if not set(finding.question_ids).intersection(replacement.question_ids):
            raise ValueError(
                "Replacement Finding must share at least one "
                "Question with the superseded Finding."
            )

    # ------------------------------------------------------
    # Validate final Investigation completion assessment.
    # ------------------------------------------------------

    if proposal.investigation_transition is not None:
        transition = proposal.investigation_transition

        if transition.target_status == InvestigationStatus.COMPLETED:
            assessment = transition.completion_assessment

            if assessment is None:
                raise ValueError("COMPLETED requires a completion_assessment.")

            _validate_completion_assessment(
                investigation=candidate,
                assessment=assessment,
            )

    # ------------------------------------------------------
    # Reconstruct the aggregate to run authoritative model
    # invariants against the complete candidate state.
    # ------------------------------------------------------

    Investigation.model_validate(candidate.model_dump(mode="python"))


def apply_question_transitions(
    *,
    investigation: Investigation,
    proposals: list[QuestionTransitionProposal],
    resulting_revision: int,
    validation_investigation: Investigation | None = None,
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
            investigation=(
                validation_investigation
                if validation_investigation is not None
                else investigation
            ),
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
    validation_investigation: Investigation | None = None,
) -> tuple[
    list[InvestigationFinding],
    tuple[FindingTransitionRecord, ...],
]:
    """Apply Finding transitions to copies and return immutable records."""

    findings = [finding.model_copy(deep=True) for finding in investigation.findings]

    findings_by_id = {finding.finding_id: finding for finding in findings}

    proposal_finding_ids = [proposal.finding_id for proposal in proposals]

    if len(proposal_finding_ids) != len(set(proposal_finding_ids)):
        raise ValueError("A Finding may have at most one transition per application.")

    records: list[FindingTransitionRecord] = []

    for proposal in proposals:
        finding = findings_by_id.get(proposal.finding_id)

        if finding is None:
            raise ValueError("Finding transition references an unknown Finding.")

        validate_finding_transition(
            investigation=(
                validation_investigation
                if validation_investigation is not None
                else investigation
            ),
            finding=finding,
            proposal=proposal,
        )

        previous_status = finding.status
        finding.status = proposal.target_status

        transition_evidence_ids = (
            *proposal.supporting_evidence_ids,
            *proposal.contradicting_evidence_ids,
            *proposal.invalidating_evidence_ids,
        )

        finding.evidence_ids = list(
            dict.fromkeys(
                [
                    *finding.evidence_ids,
                    *transition_evidence_ids,
                ]
            )
        )

        records.append(
            FindingTransitionRecord(
                investigation_id=investigation.investigation_id,
                finding_id=finding.finding_id,
                from_status=previous_status,
                to_status=proposal.target_status,
                rationale=proposal.rationale,
                source_event_ids=tuple(proposal.source_event_ids),
                resulting_revision=resulting_revision,
                supporting_evidence_ids=tuple(proposal.supporting_evidence_ids),
                contradicting_evidence_ids=tuple(proposal.contradicting_evidence_ids),
                invalidating_evidence_ids=tuple(proposal.invalidating_evidence_ids),
                replacement_finding_id=proposal.replacement_finding_id,
            )
        )

    return findings, tuple(records)


def apply_investigation_transition(
    *,
    investigation: Investigation,
    proposal: InvestigationTransitionProposal,
    resulting_revision: int,
    validation_investigation: Investigation | None = None,
) -> tuple[Investigation, InvestigationTransitionRecord]:
    """Apply one lifecycle transition to a copied candidate Investigation."""

    candidate = investigation.model_copy(deep=True)

    validate_investigation_transition(
        investigation=investigation,
        proposal=proposal,
        validation_investigation=validation_investigation,
    )

    previous_status = candidate.status
    candidate.status = proposal.target_status

    record = InvestigationTransitionRecord(
        investigation_id=candidate.investigation_id,
        from_status=previous_status,
        to_status=proposal.target_status,
        rationale=proposal.rationale,
        source_event_ids=tuple(proposal.source_event_ids),
        resulting_revision=resulting_revision,
        blocker_description=proposal.blocker_description,
        affected_question_ids=tuple(proposal.affected_question_ids),
        blocker_resolution=proposal.blocker_resolution,
        completion_assessment=(
            proposal.completion_assessment.model_copy(deep=True)
            if proposal.completion_assessment is not None
            else None
        ),
    )

    return candidate, record
