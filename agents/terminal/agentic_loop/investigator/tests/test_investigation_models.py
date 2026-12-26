from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationCompletionAssessment,
    InvestigationFinding,
    InvestigationQuestion,
    InvestigationStatus,
    NonBlockingQuestionAssessment,
    QuestionResolutionAssessment,
    QuestionStatus,
)


def _question(**overrides) -> InvestigationQuestion:
    return InvestigationQuestion(
        content="Why is database connectivity failing?",
        **overrides,
    )


def _investigation(**overrides) -> Investigation:
    payload = {
        "thread_id": "thread-123",
        "objective": "Investigate database connectivity",
        "questions": [_question()],
        **overrides,
    }
    return Investigation(**payload)


def test_status_enums_match_the_agreed_vocabulary():
    assert {status.value for status in InvestigationStatus} == {
        "ACTIVE",
        "COMPLETED",
        "BLOCKED",
        "FAILED",
    }
    assert {status.value for status in QuestionStatus} == {
        "OPEN",
        "IN_PROGRESS",
        "PARTIALLY_RESOLVED",
        "RESOLVED",
        "BLOCKED",
    }
    assert {status.value for status in FindingStatus} == {
        "PROPOSED",
        "TENTATIVE",
        "SUPPORTED",
        "CONTESTED",
        "SUPERSEDED",
        "RETRACTED",
    }


def test_ids_are_generated_as_uuids():
    investigation = _investigation()
    question = investigation.questions[0]
    finding = InvestigationFinding(
        content="The database host is reachable.",
        question_ids=[question.question_id],
    )

    assert str(UUID(investigation.investigation_id)) == investigation.investigation_id
    assert str(UUID(question.question_id)) == question.question_id
    assert str(UUID(finding.finding_id)) == finding.finding_id


def test_initial_status_defaults_are_applied():
    investigation = _investigation()
    question = investigation.questions[0]
    finding = InvestigationFinding(
        content="The database host is reachable.",
        question_ids=[question.question_id],
    )

    assert investigation.status == InvestigationStatus.ACTIVE
    assert question.status == QuestionStatus.OPEN
    assert finding.status == FindingStatus.PROPOSED


def test_investigation_requires_nonblank_thread_and_objective():
    with pytest.raises(ValidationError):
        Investigation(thread_id=" ", objective="Goal", questions=[_question()])

    with pytest.raises(ValidationError):
        Investigation(thread_id="thread-123", objective="  ", questions=[_question()])


def test_investigation_requires_at_least_one_question():
    with pytest.raises(ValidationError):
        Investigation(thread_id="thread-123", objective="Goal", questions=[])


def test_findings_may_be_empty_at_creation():
    investigation = _investigation()

    assert investigation.findings == []


def test_question_and_finding_content_must_not_be_blank():
    with pytest.raises(ValidationError):
        InvestigationQuestion(content="  ")

    with pytest.raises(ValidationError):
        InvestigationFinding(content="  ", question_ids=[UUID(int=1)])


def test_finding_requires_at_least_one_question_reference():
    with pytest.raises(ValidationError):
        InvestigationFinding(content="A finding", question_ids=[])


def test_finding_can_reference_multiple_questions():
    q1 = _question()
    q2 = _question()
    finding = InvestigationFinding(
        content="The missing password explains both issues.",
        question_ids=[q1.question_id, q2.question_id],
    )
    investigation = _investigation(questions=[q1, q2], findings=[finding])

    assert investigation.findings[0].question_ids == [q1.question_id, q2.question_id]


def test_finding_question_references_must_belong_to_same_investigation():
    foreign_question_id = UUID(int=999)
    finding = InvestigationFinding(
        content="A finding",
        question_ids=[foreign_question_id],
    )

    with pytest.raises(ValidationError, match="same investigation"):
        _investigation(findings=[finding])


def test_question_ids_must_be_unique_within_investigation():
    question = _question()

    with pytest.raises(ValidationError, match="Question IDs must be unique"):
        _investigation(questions=[question, question.model_copy(deep=True)])


def test_finding_ids_must_be_unique_within_investigation():
    question = _question()
    finding = InvestigationFinding(
        content="A finding",
        question_ids=[question.question_id],
    )

    with pytest.raises(ValidationError, match="Finding IDs must be unique"):
        _investigation(
            questions=[question],
            findings=[finding, finding.model_copy(deep=True)],
        )


def test_related_finding_must_exist_in_same_investigation():
    question = _question()
    foreign_finding_id = UUID(int=555)
    finding = InvestigationFinding(
        content="A later finding",
        question_ids=[question.question_id],
        related_finding_ids=[foreign_finding_id],
    )

    with pytest.raises(ValidationError, match="same investigation"):
        _investigation(questions=[question], findings=[finding])


def test_finding_must_not_reference_itself():
    question = _question()
    finding_id = UUID(int=777)
    finding = InvestigationFinding(
        finding_id=finding_id,
        content="A finding",
        question_ids=[question.question_id],
        related_finding_ids=[finding_id],
    )

    with pytest.raises(ValidationError, match="must not reference itself"):
        _investigation(questions=[question], findings=[finding])


def test_related_findings_can_reference_another_finding_in_same_investigation():
    question = _question()
    earlier = InvestigationFinding(
        content="The configured port is 5433.",
        status=FindingStatus.SUPERSEDED,
        question_ids=[question.question_id],
    )
    later = InvestigationFinding(
        content="The production port is 5433.",
        status=FindingStatus.SUPPORTED,
        question_ids=[question.question_id],
        related_finding_ids=[earlier.finding_id],
    )
    investigation = _investigation(questions=[question], findings=[earlier, later])

    assert investigation.findings[1].related_finding_ids == [earlier.finding_id]
    assert investigation.findings[0].status == FindingStatus.SUPERSEDED


def test_evidence_ids_are_kept_as_opaque_references():
    question = _question()
    finding = InvestigationFinding(
        content="The configuration uses port 5433.",
        question_ids=[question.question_id],
        evidence_ids=["evidence-123", "evidence-456"],
    )
    investigation = _investigation(questions=[question], findings=[finding])

    assert investigation.findings[0].evidence_ids == ["evidence-123", "evidence-456"]


def test_duplicate_evidence_ids_are_rejected():
    with pytest.raises(
        ValidationError,
        match="Evidence IDs must not contain duplicates",
    ):
        InvestigationFinding(
            content="The configuration uses port 5433.",
            question_ids=[UUID(int=1)],
            evidence_ids=["evidence-1", "evidence-1"],
        )


def test_invalid_entity_identifiers_are_rejected():
    with pytest.raises(ValidationError, match="valid UUID"):
        InvestigationQuestion(question_id="not-a-uuid", content="A question")

    with pytest.raises(ValidationError, match="valid UUID"):
        InvestigationFinding(
            finding_id="not-a-uuid",
            content="A finding",
            question_ids=[str(uuid4())],
        )

    with pytest.raises(ValidationError, match="valid UUID"):
        _investigation(investigation_id="not-a-uuid")


def test_uuid_reference_fields_reject_none_with_validation_error():
    message = "UUID references must be provided as a list"

    with pytest.raises(ValidationError, match=message):
        InvestigationFinding(
            content="A finding",
            question_ids=None,
        )

    with pytest.raises(ValidationError, match=message):
        InvestigationFinding(
            content="A finding",
            question_ids=[str(uuid4())],
            related_finding_ids=None,
        )


def test_duplicate_question_references_are_rejected():
    question_id = str(uuid4())

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        InvestigationFinding(
            content="A finding",
            question_ids=[question_id, question_id],
        )


def test_duplicate_related_finding_references_are_rejected():
    finding_id = str(uuid4())

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        InvestigationFinding(
            content="A finding",
            question_ids=[str(uuid4())],
            related_finding_ids=[finding_id, finding_id],
        )


def test_blank_evidence_ids_are_rejected():
    with pytest.raises(ValidationError, match="Evidence IDs must not be blank"):
        InvestigationFinding(
            content="A finding",
            question_ids=[str(uuid4())],
            evidence_ids=["  "],
        )


def test_question_resolution_assessment_normalizes_and_validates_references():
    finding_id = str(uuid4())

    assessment = QuestionResolutionAssessment(
        rationale="The available evidence resolves the question.",
        supporting_finding_ids=[finding_id],
        supporting_evidence_ids=[" evidence-123 "],
    )

    assert assessment.supporting_finding_ids == [finding_id]
    assert assessment.supporting_evidence_ids == ["evidence-123"]


def test_question_resolution_assessment_rejects_duplicate_finding_ids():
    finding_id = str(uuid4())

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        QuestionResolutionAssessment(
            rationale="Supported.",
            supporting_finding_ids=[finding_id, finding_id],
            supporting_evidence_ids=["evidence-123"],
        )


def test_question_resolution_assessment_rejects_duplicate_evidence_ids():
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        QuestionResolutionAssessment(
            rationale="Supported.",
            supporting_finding_ids=[str(uuid4())],
            supporting_evidence_ids=["evidence-123", "evidence-123"],
        )


def test_question_resolution_assessment_rejects_blank_rationale():
    with pytest.raises(ValidationError, match="must not be blank"):
        QuestionResolutionAssessment(
            rationale="  ",
            supporting_finding_ids=[str(uuid4())],
            supporting_evidence_ids=["evidence-123"],
        )


def test_non_blocking_question_assessment_rejects_resolved_status():
    with pytest.raises(ValidationError, match="must not have RESOLVED"):
        NonBlockingQuestionAssessment(
            question_id=str(uuid4()),
            status=QuestionStatus.RESOLVED,
            rationale="This question is supposedly non-blocking.",
        )


def test_non_blocking_question_assessment_rejects_blank_rationale():
    with pytest.raises(ValidationError, match="must not be blank"):
        NonBlockingQuestionAssessment(
            question_id=str(uuid4()),
            status=QuestionStatus.OPEN,
            rationale="  ",
        )


def test_completion_assessment_accepts_unresolved_questions():
    question_id = str(uuid4())

    assessment = InvestigationCompletionAssessment(
        objective_satisfaction_rationale=("The original objective has been satisfied."),
        supporting_finding_ids=[str(uuid4())],
        supporting_evidence_ids=["evidence-123"],
        non_blocking_questions=[
            {
                "question_id": question_id,
                "status": QuestionStatus.PARTIALLY_RESOLVED,
                "rationale": "The remaining detail does not affect the objective.",
            }
        ],
    )

    assert assessment.non_blocking_questions[0].question_id == question_id
    assert (
        assessment.non_blocking_questions[0].status == QuestionStatus.PARTIALLY_RESOLVED
    )


def test_completion_assessment_rejects_duplicate_non_blocking_questions():
    question_id = str(uuid4())

    with pytest.raises(
        ValidationError,
        match="Non-blocking Question IDs must not contain duplicates",
    ):
        InvestigationCompletionAssessment(
            objective_satisfaction_rationale="Objective satisfied.",
            supporting_finding_ids=[str(uuid4())],
            supporting_evidence_ids=["evidence-123"],
            non_blocking_questions=[
                {
                    "question_id": question_id,
                    "status": QuestionStatus.OPEN,
                    "rationale": "Reason one.",
                },
                {
                    "question_id": question_id,
                    "status": QuestionStatus.BLOCKED,
                    "rationale": "Reason two.",
                },
            ],
        )


def test_completion_assessment_rejects_duplicate_supporting_findings():
    finding_id = str(uuid4())

    with pytest.raises(ValidationError, match="must not contain duplicates"):
        InvestigationCompletionAssessment(
            objective_satisfaction_rationale="Objective satisfied.",
            supporting_finding_ids=[finding_id, finding_id],
            supporting_evidence_ids=["evidence-123"],
        )


def test_completion_assessment_rejects_duplicate_supporting_evidence():
    with pytest.raises(ValidationError, match="must not contain duplicates"):
        InvestigationCompletionAssessment(
            objective_satisfaction_rationale="Objective satisfied.",
            supporting_finding_ids=[str(uuid4())],
            supporting_evidence_ids=["evidence-123", "evidence-123"],
        )


def test_completion_assessment_rejects_blank_objective_rationale():
    with pytest.raises(ValidationError, match="must not be blank"):
        InvestigationCompletionAssessment(
            objective_satisfaction_rationale="  ",
            supporting_finding_ids=[str(uuid4())],
            supporting_evidence_ids=["evidence-123"],
        )
