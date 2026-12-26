
from uuid import uuid4

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    InvestigationCompletionAssessment,
    InvestigationStatus,
    QuestionResolutionAssessment,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    FindingTransitionProposal,
    InvestigationFindingProposal,
    InvestigationTransitionProposal,
    InvestigationUpdateProposal,
    QuestionTransitionProposal,
)


def _event_id() -> str:
    return str(uuid4())


def _question_transition(**overrides) -> QuestionTransitionProposal:
    payload = {
        "question_id": str(uuid4()),
        "target_status": QuestionStatus.IN_PROGRESS,
        "rationale": "Investigation has started.",
        "source_event_ids": [_event_id()],
    }
    payload.update(overrides)
    return QuestionTransitionProposal(**payload)


def _finding_transition(**overrides) -> FindingTransitionProposal:
    payload = {
        "finding_id": str(uuid4()),
        "target_status": FindingStatus.TENTATIVE,
        "rationale": "The interpretation is plausible but not conclusive.",
        "source_event_ids": [_event_id()],
    }
    payload.update(overrides)
    return FindingTransitionProposal(**payload)


def _investigation_transition(**overrides) -> InvestigationTransitionProposal:
    payload = {
        "target_status": InvestigationStatus.FAILED,
        "rationale": "No viable continuation path remains.",
        "source_event_ids": [_event_id()],
    }
    payload.update(overrides)
    return InvestigationTransitionProposal(**payload)


def _completion_assessment() -> InvestigationCompletionAssessment:
    return InvestigationCompletionAssessment(
        objective_satisfaction_rationale="The original objective is satisfied.",
        supporting_finding_ids=[str(uuid4())],
        supporting_evidence_ids=["evidence-123"],
    )


def _proposal(**overrides) -> InvestigationUpdateProposal:
    payload = {
        "proposal_id": str(uuid4()),
        "expected_revision": 0,
        "source_event_ids": [_event_id()],
        "add_questions": ["A new question."],
    }
    payload.update(overrides)
    return InvestigationUpdateProposal(**payload)


def test_question_transition_normalizes_uuid_references():
    question_id = str(uuid4())
    event_id = str(uuid4())

    transition = _question_transition(
        question_id=question_id.upper(),
        source_event_ids=[event_id.upper()],
    )

    assert transition.question_id == question_id
    assert transition.source_event_ids == [event_id]


def test_question_transition_requires_resolution_assessment():
    with pytest.raises(ValidationError, match="requires a resolution_assessment"):
        _question_transition(target_status=QuestionStatus.RESOLVED)


def test_question_transition_rejects_resolution_assessment_for_other_status():
    assessment = QuestionResolutionAssessment(
        rationale="Resolved by evidence.",
        supporting_finding_ids=[str(uuid4())],
        supporting_evidence_ids=["evidence-123"],
    )

    with pytest.raises(ValidationError, match="only valid for RESOLVED"):
        _question_transition(
            resolution_assessment=assessment,
        )


def test_question_transition_requires_linked_findings_and_gap_when_partial():
    with pytest.raises(ValidationError, match="requires linked Findings"):
        _question_transition(
            target_status=QuestionStatus.PARTIALLY_RESOLVED,
            remaining_gap="The host is still unknown.",
        )

    with pytest.raises(ValidationError, match="requires remaining_gap"):
        _question_transition(
            target_status=QuestionStatus.PARTIALLY_RESOLVED,
            linked_finding_ids=[str(uuid4())],
        )


def test_question_transition_rejects_partial_fields_for_other_statuses():
    with pytest.raises(ValidationError, match="only valid for PARTIALLY_RESOLVED"):
        _question_transition(
            linked_finding_ids=[str(uuid4())],
        )


def test_question_transition_requires_blocker_description():
    with pytest.raises(ValidationError, match="requires a concrete blocker"):
        _question_transition(target_status=QuestionStatus.BLOCKED)


def test_question_transition_rejects_blocker_fields_for_other_statuses():
    with pytest.raises(ValidationError, match="only valid for BLOCKED"):
        _question_transition(
            resume_condition="The service becomes available.",
        )


def test_question_transition_requires_nonempty_source_events():
    with pytest.raises(ValidationError):
        _question_transition(source_event_ids=[])


def test_question_transition_rejects_duplicate_source_events():
    event_id = _event_id()

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        _question_transition(source_event_ids=[event_id, event_id])


def test_question_transition_rejects_invalid_question_id():
    with pytest.raises(ValidationError, match="valid UUID"):
        _question_transition(question_id="not-a-uuid")


def test_finding_transition_supported_requires_supporting_evidence():
    with pytest.raises(ValidationError, match="requires supporting Evidence IDs"):
        _finding_transition(target_status=FindingStatus.SUPPORTED)


def test_finding_transition_contested_requires_contradicting_evidence():
    with pytest.raises(ValidationError, match="requires contradicting Evidence IDs"):
        _finding_transition(target_status=FindingStatus.CONTESTED)


def test_finding_transition_superseded_requires_replacement():
    with pytest.raises(ValidationError, match="requires replacement_finding_id"):
        _finding_transition(target_status=FindingStatus.SUPERSEDED)


def test_finding_transition_rejects_replacement_for_non_superseded_status():
    with pytest.raises(ValidationError, match="only valid for SUPERSEDED"):
        _finding_transition(
            replacement_finding_id=str(uuid4()),
        )


def test_finding_transition_normalizes_replacement_id():
    replacement_id = str(uuid4())

    transition = _finding_transition(
        target_status=FindingStatus.SUPERSEDED,
        replacement_finding_id=replacement_id.upper(),
    )

    assert transition.replacement_finding_id == replacement_id


def test_finding_transition_rejects_duplicate_evidence_references():
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        _finding_transition(
            target_status=FindingStatus.SUPPORTED,
            supporting_evidence_ids=["evidence-1", "evidence-1"],
        )


def test_finding_transition_rejects_duplicate_source_events():
    event_id = _event_id()

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        _finding_transition(source_event_ids=[event_id, event_id])


def test_investigation_transition_blocked_requires_description():
    with pytest.raises(ValidationError, match="requires a concrete blocker"):
        _investigation_transition(
            target_status=InvestigationStatus.BLOCKED,
        )


def test_investigation_transition_completed_requires_assessment():
    with pytest.raises(ValidationError, match="requires a completion_assessment"):
        _investigation_transition(
            target_status=InvestigationStatus.COMPLETED,
        )


def test_investigation_transition_rejects_assessment_for_non_completed_status():
    with pytest.raises(ValidationError, match="only valid for COMPLETED"):
        _investigation_transition(
            completion_assessment=_completion_assessment(),
        )


def test_investigation_transition_rejects_blocker_fields_for_other_statuses():
    with pytest.raises(ValidationError, match="only valid for BLOCKED"):
        _investigation_transition(
            blocker_description="The service is unavailable.",
        )


def test_proposal_requires_valid_proposal_id():
    with pytest.raises(ValidationError, match="valid UUID"):
        _proposal(proposal_id="invalid-id")


def test_proposal_requires_nonnegative_revision():
    with pytest.raises(ValidationError):
        _proposal(expected_revision=-1)


def test_proposal_rejects_empty_source_event_ids():
    with pytest.raises(ValidationError):
        _proposal(source_event_ids=[])


def test_proposal_rejects_duplicate_envelope_source_events():
    event_id = _event_id()

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        _proposal(source_event_ids=[event_id, event_id])


def test_proposal_rejects_empty_change_set():
    with pytest.raises(ValidationError, match="at least one change"):
        _proposal(
            add_questions=[],
            add_findings=[],
            question_transitions=[],
            finding_transitions=[],
            investigation_transition=None,
        )


def test_proposal_rejects_duplicate_question_transitions():
    question_id = str(uuid4())

    with pytest.raises(ValidationError, match="at most one transition"):
        _proposal(
            question_transitions=[
                _question_transition(question_id=question_id),
                _question_transition(question_id=question_id),
            ],
        )


def test_proposal_rejects_duplicate_finding_transitions():
    finding_id = str(uuid4())

    with pytest.raises(ValidationError, match="at most one transition"):
        _proposal(
            finding_transitions=[
                _finding_transition(finding_id=finding_id),
                _finding_transition(finding_id=finding_id),
            ],
        )


def test_proposal_requires_transition_events_to_belong_to_envelope():
    with pytest.raises(ValidationError, match="must belong to"):
        _proposal(
            question_transitions=[_question_transition()],
        )


def test_proposal_accepts_transition_events_in_envelope():
    event_id = _event_id()

    proposal = _proposal(
        source_event_ids=[event_id],
        question_transitions=[
            _question_transition(source_event_ids=[event_id]),
        ],
    )

    assert proposal.question_transitions[0].source_event_ids == [event_id]


def test_proposal_accepts_all_change_categories_together():
    event_id = _event_id()

    proposal = _proposal(
        source_event_ids=[event_id],
        add_questions=["Another question."],
        add_findings=[
            InvestigationFindingProposal(
                content="A new finding.",
                question_ids=[str(uuid4())],
            )
        ],
        question_transitions=[
            _question_transition(source_event_ids=[event_id]),
        ],
        finding_transitions=[
            _finding_transition(source_event_ids=[event_id]),
        ],
        investigation_transition=_investigation_transition(
            source_event_ids=[event_id],
        ),
    )

    assert len(proposal.add_questions) == 1
    assert len(proposal.add_findings) == 1
    assert len(proposal.question_transitions) == 1
    assert len(proposal.finding_transitions) == 1
    assert proposal.investigation_transition is not None


def test_proposal_rejects_invalid_nested_transition_payload():
    with pytest.raises(ValidationError):
        _proposal(
            question_transitions=[
                {
                    "question_id": str(uuid4()),
                    "target_status": QuestionStatus.RESOLVED,
                    "rationale": "Resolved.",
                    "source_event_ids": [_event_id()],
                }
            ],
        )

def test_question_transition_rejects_open_target():
    with pytest.raises(
        ValidationError,
        match="must not target OPEN",
    ):
        _question_transition(target_status=QuestionStatus.OPEN)


def test_finding_transition_rejects_proposed_target():
    with pytest.raises(
        ValidationError,
        match="must not target PROPOSED",
    ):
        _finding_transition(target_status=FindingStatus.PROPOSED)