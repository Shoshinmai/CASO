from uuid import UUID

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.events.event_models import (
    InvestigationStartedEvent,
)

from agents.terminal.agentic_loop.investigator.investigation_factory import (
    create_initial_investigation,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    InvestigationStatus,
    QuestionStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InitialInvestigationQuestionsProposal,
)


def _started_event() -> InvestigationStartedEvent:
    return InvestigationStartedEvent(
        investigation_id="00000000-0000-0000-0000-000000000001",
        event_sequence=1,
        thread_id="thread-123",
        objective="Investigate database connectivity.",
    )


def test_proposal_requires_at_least_one_question():
    with pytest.raises(ValidationError):
        InitialInvestigationQuestionsProposal(
            questions=[]
        )


@pytest.mark.parametrize(
    "questions",
    [
        [" "],
        ["A valid question", "  "],
    ],
)
def test_proposal_rejects_blank_questions(questions):
    with pytest.raises(ValidationError, match="must not be blank"):
        InitialInvestigationQuestionsProposal(
            questions=questions
        )


def test_proposal_normalizes_question_content():
    proposal = InitialInvestigationQuestionsProposal(
        questions=[
            "  Which database is configured?  ",
            "  Is the database reachable? ",
        ]
    )

    assert proposal.questions == [
        "Which database is configured?",
        "Is the database reachable?",
    ]


def test_proposal_rejects_unexpected_fields():
    with pytest.raises(ValidationError):
        InitialInvestigationQuestionsProposal(
            questions=["Which database is configured?"],
            investigation_id="unexpected",
        )


def test_factory_constructs_valid_initial_investigation():
    started_event = _started_event()

    proposal = InitialInvestigationQuestionsProposal(
        questions=[
            "Which database is configured?",
            "Is the database reachable?",
            "Are the connection credentials valid?",
        ]
    )

    investigation = create_initial_investigation(
        started_event=started_event,
        proposal=proposal,
    )

    assert investigation.investigation_id == started_event.investigation_id
    assert investigation.thread_id == started_event.thread_id
    assert investigation.objective == started_event.objective

    assert investigation.status == InvestigationStatus.ACTIVE

    assert len(investigation.questions) == 3

    assert [
        question.content
        for question in investigation.questions
    ] == proposal.questions

    assert all(
        question.status == QuestionStatus.OPEN
        for question in investigation.questions
    )

    assert investigation.findings == []


def test_factory_generates_unique_question_ids():
    proposal = InitialInvestigationQuestionsProposal(
        questions=[
            "Which database is configured?",
            "Is the database reachable?",
            "Are the connection credentials valid?",
        ]
    )

    investigation = create_initial_investigation(
        started_event=_started_event(),
        proposal=proposal,
    )

    question_ids = [
        question.question_id
        for question in investigation.questions
    ]

    assert len(question_ids) == len(set(question_ids))

    for question_id in question_ids:
        assert str(UUID(question_id)) == question_id


def test_factory_requires_validated_input_models():
    with pytest.raises(TypeError, match="InvestigationStartedEvent"):
        create_initial_investigation(
            started_event={},
            proposal=InitialInvestigationQuestionsProposal(
                questions=["Which database is configured?"]
            ),
        )

    with pytest.raises(TypeError, match="InitialInvestigationQuestionsProposal"):
        create_initial_investigation(
            started_event=_started_event(),
            proposal={"questions": ["Which database is configured?"]},
        )
        
def test_proposal_rejects_duplicate_questions_after_normalization():
    with pytest.raises(
        ValidationError,
        match="must not contain duplicates",
    ):
        InitialInvestigationQuestionsProposal(
            questions=[
                "Which database is configured?",
                "  which database is configured?  ",
            ]
        )