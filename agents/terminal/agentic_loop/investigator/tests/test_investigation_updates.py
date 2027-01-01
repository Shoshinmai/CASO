
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.investigator.investigation_contracts import (
    InvestigationProposalConflictError,
    InvestigationRevisionConflictError,
    InvestigationUpdateValidationError,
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
    FindingTransitionProposal,
    InvestigationFindingProposal,
    InvestigationTransitionProposal,
    InvestigationUpdateProposal,
    QuestionTransitionProposal,
)
from agents.terminal.agentic_loop.investigator.investigation_updates import (
    apply_investigation_update,
)
from agents.terminal.evidence.models import (
    EvidenceProvenance,
    EvidenceRecord,
)
from agents.terminal.evidence.store import InMemoryEvidenceStore


def _uuid() -> str:
    return str(uuid4())


def _proposal(**overrides) -> InvestigationUpdateProposal:
    payload = {
        "proposal_id": _uuid(),
        "expected_revision": 0,
        "source_event_ids": [_uuid()],
        "add_questions": ["Which database host is configured?"],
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
    )
    return Investigation(
        thread_id="thread-123",
        objective="Investigate database connectivity.",
        questions=[question],
        findings=[finding],
    )


def _dependencies():
    evidence_store = InMemoryEvidenceStore()
    idempotency_records = {}

    async def source_event_validator(investigation, event_ids):
        assert investigation.thread_id == "thread-123"
        assert event_ids

    return {
        "source_event_validator": source_event_validator,
        "evidence_store": evidence_store,
        "id_generator": _uuid,
        "clock": lambda: datetime(
            2026, 12, 31, 12, 0, tzinfo=timezone.utc
        ),
        "idempotency_records": idempotency_records,
    }


def _apply(investigation, proposal, dependencies):
    return asyncio.run(
        apply_investigation_update(
            investigation=investigation,
            proposal=proposal,
            **dependencies,
        )
    )


def _evidence(evidence_id: str) -> EvidenceRecord:
    return EvidenceRecord(
        evidence_id=evidence_id,
        content="Observed database configuration.",
        provenance=EvidenceProvenance(tool_name="test_tool"),
    )


def test_update_proposal_requires_at_least_one_change():
    with pytest.raises(ValidationError, match="at least one change"):
        _proposal(
            add_questions=[],
            add_findings=[],
            question_transitions=[],
            finding_transitions=[],
            investigation_transition=None,
        )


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
            content="A finding.",
            question_ids=["not-a-uuid"],
        )


def test_finding_proposal_rejects_duplicate_references():
    question_id = _uuid()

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

    result = _apply(investigation, proposal, _dependencies())

    assert result.investigation is not investigation
    assert result.investigation.revision == 1
    assert len(result.investigation.questions) == 3

    assert result.investigation.questions[1].content == (
        "Which database host is configured?"
    )
    assert result.investigation.questions[2].content == (
        "Which port is being used?"
    )
    assert all(
        question.status == QuestionStatus.OPEN
        for question in result.investigation.questions[1:]
    )

    assert investigation.model_dump(mode="json") == original_dump
    assert len(result.ledger_entries) == 2
    assert all(
        entry.resulting_revision == 1
        for entry in result.ledger_entries
    )
    assert not result.was_replayed


def test_update_adds_finding_and_validates_thread_scoped_evidence():
    investigation = _investigation()
    dependencies = _dependencies()
    evidence_id = "evidence-new"

    asyncio.run(
        dependencies["evidence_store"].add(
            investigation.thread_id,
            _evidence(evidence_id),
        )
    )

    proposal = _proposal(
        add_questions=[],
        add_findings=[
            InvestigationFindingProposal(
                content="The configured database port is 5432.",
                question_ids=[investigation.questions[0].question_id],
                evidence_ids=[evidence_id],
            )
        ],
    )

    result = _apply(investigation, proposal, dependencies)

    assert len(result.investigation.findings) == 2
    new_finding = result.investigation.findings[-1]

    assert new_finding.status == FindingStatus.PROPOSED
    assert new_finding.evidence_ids == [evidence_id]
    assert new_finding.question_ids == [
        investigation.questions[0].question_id
    ]


def test_update_rejects_evidence_missing_from_investigation_thread():
    investigation = _investigation()
    dependencies = _dependencies()

    # The same Evidence ID exists in another thread, not this one.
    asyncio.run(
        dependencies["evidence_store"].add(
            "another-thread",
            _evidence("evidence-foreign"),
        )
    )

    proposal = _proposal(
        add_questions=[],
        add_findings=[
            InvestigationFindingProposal(
                content="A finding.",
                question_ids=[investigation.questions[0].question_id],
                evidence_ids=["evidence-foreign"],
            )
        ],
    )

    with pytest.raises(
        InvestigationUpdateValidationError,
        match="does not exist in the Investigation thread",
    ):
        _apply(investigation, proposal, dependencies)

    assert dependencies["idempotency_records"] == {}
    assert investigation.revision == 0


def test_update_rejects_unknown_question_reference_without_mutation():
    investigation = _investigation()
    original_dump = investigation.model_dump(mode="json")
    dependencies = _dependencies()

    proposal = _proposal(
        add_questions=[],
        add_findings=[
            InvestigationFindingProposal(
                content="A finding.",
                question_ids=[_uuid()],
            )
        ],
    )

    with pytest.raises(
        InvestigationUpdateValidationError,
        match="Questions that do not exist",
    ):
        _apply(investigation, proposal, dependencies)

    assert investigation.model_dump(mode="json") == original_dump
    assert dependencies["idempotency_records"] == {}


def test_question_transition_is_applied_and_recorded():
    investigation = _investigation()
    question = investigation.questions[0]
    event_id = _uuid()

    proposal = _proposal(
        add_questions=[],
        source_event_ids=[event_id],
        question_transitions=[
            QuestionTransitionProposal(
                question_id=question.question_id,
                target_status=QuestionStatus.IN_PROGRESS,
                rationale="Investigation of this question has started.",
                source_event_ids=[event_id],
            )
        ],
    )

    result = _apply(investigation, proposal, _dependencies())

    assert result.investigation.questions[0].status == QuestionStatus.IN_PROGRESS
    assert len(result.ledger_entries) == 1

    record = result.ledger_entries[0]
    assert record.from_status == QuestionStatus.OPEN.value
    assert record.to_status == QuestionStatus.IN_PROGRESS.value
    assert record.entity_id == question.question_id


def test_finding_transition_is_applied_and_recorded():
    investigation = _investigation()
    finding = investigation.findings[0]
    event_id = _uuid()

    proposal = _proposal(
        add_questions=[],
        source_event_ids=[event_id],
        finding_transitions=[
            FindingTransitionProposal(
                finding_id=finding.finding_id,
                target_status=FindingStatus.TENTATIVE,
                rationale="The finding is plausible but not yet verified.",
                source_event_ids=[event_id],
            )
        ],
    )

    result = _apply(investigation, proposal, _dependencies())

    assert result.investigation.findings[0].status == FindingStatus.TENTATIVE
    assert len(result.ledger_entries) == 1
    assert result.ledger_entries[0].to_status == FindingStatus.TENTATIVE.value


def test_investigation_transition_is_applied_and_recorded():
    investigation = _investigation()
    event_id = _uuid()

    proposal = _proposal(
        add_questions=[],
        source_event_ids=[event_id],
        investigation_transition=InvestigationTransitionProposal(
            target_status=InvestigationStatus.BLOCKED,
            rationale="The required external service is unavailable.",
            source_event_ids=[event_id],
            blocker_description="External service unavailable.",
        ),
    )

    result = _apply(investigation, proposal, _dependencies())

    assert result.investigation.status == InvestigationStatus.BLOCKED
    assert len(result.ledger_entries) == 1
    assert result.ledger_entries[0].to_status == InvestigationStatus.BLOCKED.value


def test_update_rejects_revision_conflict():
    investigation = _investigation()
    proposal = _proposal(expected_revision=1)

    with pytest.raises(InvestigationRevisionConflictError):
        _apply(investigation, proposal, _dependencies())


@pytest.mark.parametrize(
    "status",
    [
        InvestigationStatus.COMPLETED,
        InvestigationStatus.FAILED,
    ],
)
def test_update_rejects_terminal_investigation(status):
    investigation = _investigation().model_copy(
        update={"status": status}
    )
    proposal = _proposal()

    with pytest.raises(
        InvestigationUpdateValidationError,
        match="terminal Investigation",
    ):
        _apply(investigation, proposal, _dependencies())


def test_exact_replay_returns_original_snapshot_before_revision_check():
    investigation = _investigation()
    proposal = _proposal()
    dependencies = _dependencies()

    first_result = _apply(investigation, proposal, dependencies)

    # The proposal expects revision 0, but the supplied aggregate is now
    # revision 1. Exact replay must be checked before revision comparison.
    replay_result = _apply(
        first_result.investigation,
        proposal,
        dependencies,
    )

    assert replay_result.was_replayed
    assert replay_result.investigation == first_result.investigation
    assert replay_result.ledger_entries == first_result.ledger_entries
    assert replay_result.idempotency_record == first_result.idempotency_record


def test_reusing_proposal_id_with_different_content_is_rejected():
    investigation = _investigation()
    proposal = _proposal()
    dependencies = _dependencies()

    _apply(investigation, proposal, dependencies)

    changed_proposal = proposal.model_copy(
        update={"add_questions": ["A semantically different question."]}
    )

    with pytest.raises(InvestigationProposalConflictError):
        _apply(investigation, changed_proposal, dependencies)


def test_source_event_validation_failure_does_not_commit():
    investigation = _investigation()
    dependencies = _dependencies()

    async def rejecting_validator(investigation, event_ids):
        raise ValueError("Unknown event.")

    dependencies["source_event_validator"] = rejecting_validator
    proposal = _proposal()

    with pytest.raises(
        InvestigationUpdateValidationError,
        match="Source-event reference validation failed",
    ):
        _apply(investigation, proposal, dependencies)

    assert dependencies["idempotency_records"] == {}
    assert investigation.revision == 0


def test_idempotency_record_is_published_only_after_success():
    investigation = _investigation()
    dependencies = _dependencies()
    proposal = _proposal()

    result = _apply(investigation, proposal, dependencies)

    assert proposal.proposal_id in dependencies["idempotency_records"]
    assert (
        dependencies["idempotency_records"][proposal.proposal_id]
        == result.idempotency_record
    )


def test_update_requires_validated_models():
    dependencies = _dependencies()

    with pytest.raises(TypeError, match="must be an Investigation"):
        _apply({}, _proposal(), dependencies)

    with pytest.raises(TypeError, match="InvestigationUpdateProposal"):
        _apply(_investigation(), {"add_questions": ["A question."]}, dependencies)
