
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from agents.terminal.agentic_loop.investigator.investigation_contracts import (
    InvestigationAcceptedResultSnapshot,
    InvestigationEntityType,
    InvestigationIdempotencyRecord,
    InvestigationLifecycleRecord,
    QuestionLifecycleDetails,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
    InvestigationQuestion,
)


def _uuid() -> str:
    return str(uuid4())


def _investigation() -> Investigation:
    return Investigation(
        thread_id="thread-123",
        objective="Investigate database connectivity.",
        questions=[
            InvestigationQuestion(
                content="Why is database connectivity failing?"
            )
        ],
        revision=1,
    )


def _creation_record(investigation: Investigation):
    return InvestigationLifecycleRecord(
        record_id=_uuid(),
        proposal_id=_uuid(),
        investigation_id=investigation.investigation_id,
        entity_type=InvestigationEntityType.QUESTION,
        entity_id=_uuid(),
        from_status=None,
        to_status="OPEN",
        source_event_ids=(_uuid(),),
        occurred_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
        resulting_revision=1,
    )


def test_lifecycle_creation_record_has_no_transition_details():
    investigation = _investigation()
    record = _creation_record(investigation)

    assert record.from_status is None
    assert record.to_status == "OPEN"
    assert record.transition_details is None
    assert record.rationale is None


def test_lifecycle_creation_record_rejects_non_initial_status():
    investigation = _investigation()

    with pytest.raises(ValidationError, match="initial status"):
        InvestigationLifecycleRecord(
            record_id=_uuid(),
            proposal_id=_uuid(),
            investigation_id=investigation.investigation_id,
            entity_type=InvestigationEntityType.QUESTION,
            entity_id=_uuid(),
            from_status=None,
            to_status="IN_PROGRESS",
            source_event_ids=(_uuid(),),
            occurred_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
            resulting_revision=1,
        )


def test_lifecycle_transition_requires_typed_details():
    investigation = _investigation()

    with pytest.raises(ValidationError, match="typed transition details"):
        InvestigationLifecycleRecord(
            record_id=_uuid(),
            proposal_id=_uuid(),
            investigation_id=investigation.investigation_id,
            entity_type=InvestigationEntityType.QUESTION,
            entity_id=investigation.questions[0].question_id,
            from_status="OPEN",
            to_status="IN_PROGRESS",
            rationale="Investigation started.",
            source_event_ids=(_uuid(),),
            occurred_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
            resulting_revision=1,
        )


def test_lifecycle_transition_rejects_mismatched_details_type():
    investigation = _investigation()

    with pytest.raises(ValidationError, match="match the lifecycle entity type"):
        InvestigationLifecycleRecord(
            record_id=_uuid(),
            proposal_id=_uuid(),
            investigation_id=investigation.investigation_id,
            entity_type=InvestigationEntityType.QUESTION,
            entity_id=investigation.questions[0].question_id,
            from_status="OPEN",
            to_status="IN_PROGRESS",
            rationale="Investigation started.",
            source_event_ids=(_uuid(),),
            occurred_at=datetime(2026, 12, 31, tzinfo=timezone.utc),
            resulting_revision=1,
            transition_details=QuestionLifecycleDetails(
                blocker_description="This does not apply to IN_PROGRESS."
            ),
        )


def test_snapshot_round_trip_reconstructs_independent_objects():
    investigation = _investigation()
    record = _creation_record(investigation)

    snapshot = InvestigationAcceptedResultSnapshot.capture(
        investigation=investigation,
        ledger_entries=(record,),
    )

    restored_investigation = snapshot.to_investigation()
    restored_records = snapshot.to_ledger_entries()

    assert restored_investigation == investigation
    assert restored_records == (record,)

    assert restored_investigation is not investigation
    assert restored_records[0] is not record


def test_snapshot_rejects_ledger_from_another_investigation():
    investigation = _investigation()
    record = _creation_record(investigation).model_copy(
        update={"investigation_id": _uuid()}
    )

    with pytest.raises(ValidationError):
        InvestigationAcceptedResultSnapshot.capture(
            investigation=investigation,
            ledger_entries=(record,),
        )


def test_idempotency_record_requires_matching_proposal_identity():
    investigation = _investigation()
    record = _creation_record(investigation)

    snapshot = InvestigationAcceptedResultSnapshot.capture(
        investigation=investigation,
        ledger_entries=(record,),
    )

    with pytest.raises(ValidationError, match="belong to the idempotency proposal"):
        InvestigationIdempotencyRecord(
            proposal_id=_uuid(),
            semantic_fingerprint="a" * 64,
            accepted_at=record.occurred_at,
            result_snapshot=snapshot,
        )


def test_idempotency_record_requires_matching_timestamp():
    investigation = _investigation()
    record = _creation_record(investigation)

    snapshot = InvestigationAcceptedResultSnapshot.capture(
        investigation=investigation,
        ledger_entries=(record,),
    )

    with pytest.raises(ValidationError, match="accepted proposal timestamp"):
        InvestigationIdempotencyRecord(
            proposal_id=record.proposal_id,
            semantic_fingerprint="a" * 64,
            accepted_at=datetime(2026, 12, 30, tzinfo=timezone.utc),
            result_snapshot=snapshot,
        )
