from uuid import uuid4

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationFinding,
    InvestigationQuestion,
    InvestigationStatus,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InvestigationFindingProposal,
    InvestigationUpdateProposal,
)

from agents.terminal.agentic_loop.investigator.investigation_updates import (
    apply_investigation_update,
)

def _proposal(**overrides) -> InvestigationUpdateProposal:
    payload = {
        "proposal_id": str(uuid4()),
        "expected_revision": 0,
        "source_event_ids": [str(uuid4())],
    }
    payload.update(overrides)
    return InvestigationUpdateProposal(**payload)

def _investigation() -> Investigation:
    question = InvestigationQuestion(
        content="Why is database connectivity failing?"
    )

    finding = InvestigationFinding(
        content="The application uses PostgreSQL.",
        question_ids=[question.question_id],
        evidence_ids=["evidence-123"],
    )

    return Investigation(
        thread_id="thread-123",
        objective="Investigate database connectivity.",
        questions=[question],
        findings=[finding],
    )


def test_update_proposal_requires_at_least_one_change():
    with pytest.raises(ValidationError, match="at least one change"):
        _proposal()


def test_update_proposal_normalizes_and_rejects_duplicate_questions():
    proposal = _proposal(
        add_questions=[
            "  Which database is configured? ",
            "Is the database reachable?",
        ]
    )

    assert proposal.add_questions == [
        "Which database is configured?",
        "Is the database reachable?",
    ]

    with pytest.raises(ValidationError, match="duplicates"):
        _proposal(
            add_questions=[
                "Which database is configured?",
                " which database is configured? ",
            ]
        )


def test_finding_proposal_rejects_invalid_question_references():
    with pytest.raises(ValidationError, match="valid UUID"):
        InvestigationFindingProposal(
            content="The database uses PostgreSQL.",
            question_ids=["not-a-uuid"],
        )


def test_finding_proposal_rejects_duplicate_references():
    question_id = str(uuid4())

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        InvestigationFindingProposal(
            content="A finding.",
            question_ids=[question_id, question_id],
        )


def test_update_adds_questions_without_mutating_original():
    investigation = _investigation()

    original_dump = investigation.model_dump(mode="json")

    proposal = _proposal(
        add_questions=[
            "Which database host is configured?",
            "Which port is being used?",
        ]
    )

    updated = apply_investigation_update(
        investigation=investigation,
        proposal=proposal,
    )

    assert updated is not investigation

    assert len(updated.questions) == 3

    assert updated.questions[0].question_id == investigation.questions[0].question_id

    assert updated.questions[1].content == (
        "Which database host is configured?"
    )

    assert updated.questions[2].content == (
        "Which port is being used?"
    )

    assert all(
        question.status == QuestionStatus.OPEN
        for question in updated.questions[1:]
    )

    assert updated.findings == investigation.findings

    assert investigation.model_dump(mode="json") == original_dump


def test_update_rejects_question_already_present():
    investigation = _investigation()

    proposal = _proposal(
        add_questions=[
            "  WHY IS DATABASE CONNECTIVITY FAILING?  "
        ]
    )

    with pytest.raises(ValueError, match="already exists"):
        apply_investigation_update(
            investigation=investigation,
            proposal=proposal,
        )


def test_update_adds_finding_with_deterministic_status_and_references():
    investigation = _investigation()

    question_id = investigation.questions[0].question_id
    existing_finding_id = investigation.findings[0].finding_id

    proposal = _proposal(
        add_findings=[
            InvestigationFindingProposal(
                content="The configured database port is 5432.",
                question_ids=[question_id],
                evidence_ids=["evidence-456"],
                related_finding_ids=[existing_finding_id],
            )
        ]
    )

    updated = apply_investigation_update(
        investigation=investigation,
        proposal=proposal,
    )

    assert len(updated.findings) == 2

    new_finding = updated.findings[1]

    assert new_finding.status == FindingStatus.PROPOSED
    assert new_finding.question_ids == [question_id]
    assert new_finding.evidence_ids == ["evidence-456"]
    assert new_finding.related_finding_ids == [existing_finding_id]

    assert updated.findings[0].finding_id == existing_finding_id


def test_update_rejects_finding_with_unknown_question_reference():
    investigation = _investigation()

    proposal = _proposal(
        add_findings=[
            InvestigationFindingProposal(
                content="A finding.",
                question_ids=[str(uuid4())],
            )
        ]
    )

    with pytest.raises(ValueError, match="Questions that do not exist"):
        apply_investigation_update(
            investigation=investigation,
            proposal=proposal,
        )


def test_update_rejects_finding_with_unknown_related_finding_reference():
    investigation = _investigation()

    proposal = _proposal(
        add_findings=[
            InvestigationFindingProposal(
                content="A finding.",
                question_ids=[
                    investigation.questions[0].question_id
                ],
                related_finding_ids=[str(uuid4())],
            )
        ]
    )

    with pytest.raises(ValueError, match="related Findings that do not exist"):
        apply_investigation_update(
            investigation=investigation,
            proposal=proposal,
        )


def test_update_rejects_status_changes_in_proposal():
    with pytest.raises(ValidationError):
        _proposal(
            add_questions=["A new question."],
            investigation_status=InvestigationStatus.COMPLETED,
        )

    with pytest.raises(ValidationError):
        InvestigationFindingProposal(
            content="A finding.",
            question_ids=[str(uuid4())],
            status=FindingStatus.SUPPORTED,
        )


@pytest.mark.parametrize(
    "status",
    [
        InvestigationStatus.BLOCKED,
        InvestigationStatus.COMPLETED,
        InvestigationStatus.FAILED,
    ],
)
def test_update_rejects_non_active_investigation(status):
    investigation = _investigation().model_copy(
        update={"status": status}
    )

    proposal = _proposal(
        add_questions=["A new question."]
    )

    with pytest.raises(ValueError, match="Only ACTIVE"):
        apply_investigation_update(
            investigation=investigation,
            proposal=proposal,
        )


def test_update_revalidates_current_aggregate_before_applying():
    investigation = _investigation()

    invalid_finding = InvestigationFinding(
        content="An invalid relationship.",
        question_ids=[str(uuid4())],
    )

    # Simulate an invalid direct mutation outside the update boundary.
    investigation.findings.append(invalid_finding)

    proposal = _proposal(
        add_questions=["A new question."]
    )

    with pytest.raises(ValidationError, match="same investigation"):
        apply_investigation_update(
            investigation=investigation,
            proposal=proposal,
        )

def test_update_requires_validated_models():
    with pytest.raises(TypeError, match="must be an Investigation"):
        apply_investigation_update(
            investigation={},
            proposal=_proposal(
                add_questions=["A question."]
            ),
        )

    with pytest.raises(TypeError, match="InvestigationUpdateProposal"):
        apply_investigation_update(
            investigation=_investigation(),
            proposal={"add_questions": ["A question."]},
        )