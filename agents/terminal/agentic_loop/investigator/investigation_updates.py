from __future__ import annotations

import hashlib
import json
from collections.abc import Awaitable, Callable, MutableMapping
from datetime import datetime, timezone
from uuid import UUID

from agents.terminal.agentic_loop.investigator.investigation_contracts import (
    FindingLifecycleDetails,
    InvestigationEntityType,
    InvestigationIdempotencyRecord,
    InvestigationLifecycleDetails,
    InvestigationLifecycleRecord,
    InvestigationProposalConflictError,
    InvestigationRevisionConflictError,
    InvestigationUpdateResult,
    InvestigationUpdateValidationError,
    QuestionLifecycleDetails,
    InvestigationAcceptedResultSnapshot,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationFinding,
    InvestigationQuestion,
    InvestigationStatus,
)
from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InvestigationUpdateProposal,
)
from agents.terminal.agentic_loop.investigator.investigation_transitions import (
    apply_finding_transitions,
    apply_investigation_transition,
    apply_question_transitions,
    validate_candidate_investigation,
)
from agents.terminal.evidence.store import EvidenceStore

SourceEventValidator = Callable[
    [Investigation, tuple[str, ...]],
    Awaitable[None],
]

IdGenerator = Callable[[], str]

Clock = Callable[[], datetime]


def _proposal_fingerprint(proposal: InvestigationUpdateProposal) -> str:
    """Hash normalized proposal semantics, excluding the idempotency lookup key."""

    payload = proposal.model_dump(mode="json", exclude={"proposal_id"})
    canonical = json.dumps(
        payload,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()


def _referenced_evidence_ids(
    proposal: InvestigationUpdateProposal,
) -> tuple[str, ...]:
    evidence_ids: set[str] = set()

    for finding in proposal.add_findings:
        evidence_ids.update(finding.evidence_ids)

    for transition in proposal.question_transitions:
        evidence_ids.update(transition.reopening_evidence_ids)
        if transition.resolution_assessment is not None:
            evidence_ids.update(
                transition.resolution_assessment.supporting_evidence_ids
            )

    for transition in proposal.finding_transitions:
        evidence_ids.update(transition.supporting_evidence_ids)
        evidence_ids.update(transition.contradicting_evidence_ids)
        evidence_ids.update(transition.invalidating_evidence_ids)

    if proposal.investigation_transition is not None:
        assessment = proposal.investigation_transition.completion_assessment
        if assessment is not None:
            evidence_ids.update(assessment.supporting_evidence_ids)

    return tuple(sorted(evidence_ids))


def _new_uuid(id_generator: IdGenerator, *, used_ids: set[str]) -> str:
    value = id_generator()
    try:
        normalized = str(UUID(str(value)))
    except (TypeError, ValueError, AttributeError) as exc:
        raise InvestigationUpdateValidationError(
            "The injected ID generator must return valid UUID values."
        ) from exc

    if normalized in used_ids:
        raise InvestigationUpdateValidationError(
            "The injected ID generator returned a duplicate ID."
        )

    used_ids.add(normalized)
    return normalized


async def _validate_external_references(
    *,
    investigation: Investigation,
    proposal: InvestigationUpdateProposal,
    source_event_validator: SourceEventValidator,
    evidence_store: EvidenceStore,
) -> None:
    try:
        await source_event_validator(
            investigation,
            tuple(proposal.source_event_ids),
        )
    except Exception as exc:
        raise InvestigationUpdateValidationError(
            "Source-event reference validation failed."
        ) from exc

    for evidence_id in _referenced_evidence_ids(proposal):
        try:
            evidence = await evidence_store.get(
                investigation.thread_id,
                evidence_id,
            )
        except Exception as exc:
            raise InvestigationUpdateValidationError(
                f"Evidence lookup failed for {evidence_id!r}."
            ) from exc

        if evidence is None:
            raise InvestigationUpdateValidationError(
                f"Evidence {evidence_id!r} does not exist in the Investigation thread."
            )

        if evidence.evidence_id != evidence_id:
            raise InvestigationUpdateValidationError(
                "EvidenceStore returned a record with a mismatched Evidence ID."
            )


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
) -> InvestigationUpdateResult:
    """Validate and atomically construct one accepted in-memory Investigation update.

    The caller owns the idempotency mapping and the authoritative aggregate
    reference. This function does not mutate the supplied Investigation.
    """

    if not isinstance(investigation, Investigation):
        raise TypeError("investigation must be an Investigation.")

    if not isinstance(proposal, InvestigationUpdateProposal):
        raise TypeError("proposal must be an InvestigationUpdateProposal.")

    if not isinstance(idempotency_records, MutableMapping):
        raise TypeError("idempotency_records must be a mutable mapping.")

    try:
        current = Investigation.model_validate(investigation.model_dump(mode="python"))
    except Exception as exc:
        raise InvestigationUpdateValidationError(
            "The current Investigation aggregate is invalid."
        ) from exc

    fingerprint = _proposal_fingerprint(proposal)
    existing_record = idempotency_records.get(proposal.proposal_id)

    # Idempotency lookup deliberately precedes the revision check.
    if existing_record is not None:
        if not isinstance(existing_record, InvestigationIdempotencyRecord):
            raise InvestigationUpdateValidationError(
                "The idempotency registry contains an invalid record."
            )

        if existing_record.proposal_id != proposal.proposal_id:
            raise InvestigationUpdateValidationError(
                "The idempotency registry key does not match its record."
            )

        if existing_record.semantic_fingerprint != fingerprint:
            raise InvestigationProposalConflictError(
                "The proposal ID was already accepted with different semantic content."
            )

        replay_investigation = existing_record.result_snapshot.to_investigation()
        if replay_investigation.investigation_id != current.investigation_id:
            raise InvestigationProposalConflictError(
                "The accepted proposal ID belongs to a different Investigation."
            )

        return InvestigationUpdateResult(
            investigation=replay_investigation,
            ledger_entries=existing_record.result_snapshot.to_ledger_entries(),
            idempotency_record=existing_record,
            was_replayed=True,
        )

    if proposal.expected_revision != current.revision:
        raise InvestigationRevisionConflictError(
            f"Expected Investigation revision {proposal.expected_revision}, "
            f"but current revision is {current.revision}."
        )

    if current.status in {
        InvestigationStatus.COMPLETED,
        InvestigationStatus.FAILED,
    }:
        raise InvestigationUpdateValidationError(
            "A terminal Investigation cannot accept further updates."
        )

    try:
        await _validate_external_references(
            investigation=current,
            proposal=proposal,
            source_event_validator=source_event_validator,
            evidence_store=evidence_store,
        )
    except InvestigationUpdateValidationError:
        raise

    resulting_revision = current.revision + 1
    used_ids = {
        current.investigation_id,
        *(question.question_id for question in current.questions),
        *(finding.finding_id for finding in current.findings),
        proposal.proposal_id,
    }

    # Construct new entities with IDs supplied by the injected generator.
    new_questions = [
        InvestigationQuestion(
            question_id=_new_uuid(id_generator, used_ids=used_ids),
            content=content,
        )
        for content in proposal.add_questions
    ]

    existing_question_ids = {question.question_id for question in current.questions}
    existing_finding_ids = {finding.finding_id for finding in current.findings}
    new_findings: list[InvestigationFinding] = []

    for finding_proposal in proposal.add_findings:
        missing_questions = set(finding_proposal.question_ids) - existing_question_ids
        if missing_questions:
            raise InvestigationUpdateValidationError(
                "A proposed Finding references Questions that do not exist "
                f"in the current Investigation: {sorted(missing_questions)}"
            )

        missing_findings = (
            set(finding_proposal.related_finding_ids) - existing_finding_ids
        )
        if missing_findings:
            raise InvestigationUpdateValidationError(
                "A proposed Finding references related Findings that do not exist "
                f"in the current Investigation: {sorted(missing_findings)}"
            )

        new_findings.append(
            InvestigationFinding(
                finding_id=_new_uuid(id_generator, used_ids=used_ids),
                content=finding_proposal.content,
                status=FindingStatus.PROPOSED,
                question_ids=finding_proposal.question_ids,
                evidence_ids=finding_proposal.evidence_ids,
                related_finding_ids=finding_proposal.related_finding_ids,
            )
        )

    # Build a complete staged candidate. Transition helpers then validate
    # transition legality against original statuses and cross-entity rules
    # against this final candidate.
    staged_questions = [
        question.model_copy(deep=True) for question in current.questions
    ] + new_questions
    staged_findings = [
        finding.model_copy(deep=True) for finding in current.findings
    ] + new_findings

    staged_questions_by_id = {
        question.question_id: question for question in staged_questions
    }
    staged_findings_by_id = {finding.finding_id: finding for finding in staged_findings}

    for transition in proposal.question_transitions:
        question = staged_questions_by_id.get(transition.question_id)
        if question is None:
            raise InvestigationUpdateValidationError(
                "Question transition references an unknown Question."
            )
        question.status = transition.target_status

    for transition in proposal.finding_transitions:
        finding = staged_findings_by_id.get(transition.finding_id)
        if finding is None:
            raise InvestigationUpdateValidationError(
                "Finding transition references an unknown Finding."
            )
        finding.status = transition.target_status
        transition_evidence_ids = (
            *transition.supporting_evidence_ids,
            *transition.contradicting_evidence_ids,
            *transition.invalidating_evidence_ids,
        )
        finding.evidence_ids = list(
            dict.fromkeys([*finding.evidence_ids, *transition_evidence_ids])
        )

    staged_status = (
        proposal.investigation_transition.target_status
        if proposal.investigation_transition is not None
        else current.status
    )
    
    try:
        staged_candidate = Investigation.model_validate(
            {
                **current.model_dump(mode="python"),
                "status": staged_status,
                "questions": staged_questions,
                "findings": staged_findings,
            }
        )
        validate_candidate_investigation(
            original=current,
            candidate=staged_candidate,
            proposal=proposal,
        )

        questions, question_transition_records = apply_question_transitions(
            investigation=current,
            proposals=proposal.question_transitions,
            resulting_revision=resulting_revision,
            validation_investigation=staged_candidate,
        )
        findings, finding_transition_records = apply_finding_transitions(
            investigation=current,
            proposals=proposal.finding_transitions,
            resulting_revision=resulting_revision,
            validation_investigation=staged_candidate,
        )

        final_status = current.status
        investigation_transition_record = None

        if proposal.investigation_transition is not None:
            transitioned, investigation_transition_record = (
                apply_investigation_transition(
                    investigation=current,
                    proposal=proposal.investigation_transition,
                    resulting_revision=resulting_revision,
                    validation_investigation=staged_candidate,
                )
            )
            final_status = transitioned.status

        # Construct the complete candidate regardless of whether
        # an Investigation lifecycle transition was proposed.
        candidate = Investigation.model_validate(
            {
                **current.model_dump(mode="python"),
                "status": final_status,
                "revision": current.revision,
                "questions": [*questions, *new_questions],
                "findings": [*findings, *new_findings],
            }
        )

        validate_candidate_investigation(
            original=current,
            candidate=candidate,
            proposal=proposal,
        )

        # Increment the revision only after the complete candidate
        # has passed all domain and cross-entity validation.
        candidate = candidate.model_copy(
            update={"revision": resulting_revision}
        )

    except InvestigationUpdateValidationError:
        raise
    except Exception as exc:
        raise InvestigationUpdateValidationError(
            "The proposed Investigation update violates the domain contract."
        ) from exc

    # The timestamp is captured once, only after the complete candidate passes.
    try:
        accepted_at = clock()
        if not isinstance(accepted_at, datetime):
            raise TypeError("clock must return a datetime.")
        if accepted_at.tzinfo is None or accepted_at.utcoffset() is None:
            raise ValueError("clock must return a timezone-aware datetime.")
    except Exception as exc:
        raise InvestigationUpdateValidationError(
            "The injected clock must return a timezone-aware datetime."
        ) from exc

    accepted_at = accepted_at.astimezone(timezone.utc)

    ledger_entries: list[InvestigationLifecycleRecord] = []

    def add_creation_record(
        *,
        entity_type: InvestigationEntityType,
        entity_id: str,
        to_status: str,
    ) -> None:
        ledger_entries.append(
            InvestigationLifecycleRecord(
                record_id=_new_uuid(id_generator, used_ids=used_ids),
                proposal_id=proposal.proposal_id,
                investigation_id=current.investigation_id,
                entity_type=entity_type,
                entity_id=entity_id,
                from_status=None,
                to_status=to_status,
                rationale=None,
                source_event_ids=tuple(proposal.source_event_ids),
                occurred_at=accepted_at,
                resulting_revision=resulting_revision,
            )
        )

    for question in new_questions:
        add_creation_record(
            entity_type=InvestigationEntityType.QUESTION,
            entity_id=question.question_id,
            to_status=question.status.value,
        )

    for finding in new_findings:
        add_creation_record(
            entity_type=InvestigationEntityType.FINDING,
            entity_id=finding.finding_id,
            to_status=finding.status.value,
        )

    for record in question_transition_records:
        transition = next(
            item
            for item in proposal.question_transitions
            if item.question_id == record.question_id
        )
        ledger_entries.append(
            InvestigationLifecycleRecord(
                record_id=_new_uuid(id_generator, used_ids=used_ids),
                proposal_id=proposal.proposal_id,
                investigation_id=current.investigation_id,
                entity_type=InvestigationEntityType.QUESTION,
                entity_id=record.question_id,
                from_status=record.from_status.value,
                to_status=record.to_status.value,
                rationale=record.rationale,
                source_event_ids=record.source_event_ids,
                occurred_at=accepted_at,
                resulting_revision=resulting_revision,
                transition_details=QuestionLifecycleDetails(
                    resolution_assessment_json=(
                        transition.resolution_assessment.model_dump_json()
                        if transition.resolution_assessment is not None
                        else None
                    ),
                    linked_finding_ids=tuple(transition.linked_finding_ids),
                    remaining_gap=transition.remaining_gap,
                    blocker_description=transition.blocker_description,
                    resume_condition=transition.resume_condition,
                    blocker_resolution=transition.blocker_resolution,
                    reopening_reason=transition.reopening_reason,
                    reopening_evidence_ids=tuple(transition.reopening_evidence_ids),
                ),
            )
        )

    for record in finding_transition_records:
        transition = next(
            item
            for item in proposal.finding_transitions
            if item.finding_id == record.finding_id
        )
        ledger_entries.append(
            InvestigationLifecycleRecord(
                record_id=_new_uuid(id_generator, used_ids=used_ids),
                proposal_id=proposal.proposal_id,
                investigation_id=current.investigation_id,
                entity_type=InvestigationEntityType.FINDING,
                entity_id=record.finding_id,
                from_status=record.from_status.value,
                to_status=record.to_status.value,
                rationale=record.rationale,
                source_event_ids=record.source_event_ids,
                occurred_at=accepted_at,
                resulting_revision=resulting_revision,
                transition_details=FindingLifecycleDetails(
                    supporting_evidence_ids=tuple(transition.supporting_evidence_ids),
                    contradicting_evidence_ids=tuple(
                        transition.contradicting_evidence_ids
                    ),
                    invalidating_evidence_ids=tuple(
                        transition.invalidating_evidence_ids
                    ),
                    replacement_finding_id=transition.replacement_finding_id,
                ),
            )
        )

    if investigation_transition_record is not None:
        transition = proposal.investigation_transition
        ledger_entries.append(
            InvestigationLifecycleRecord(
                record_id=_new_uuid(id_generator, used_ids=used_ids),
                proposal_id=proposal.proposal_id,
                investigation_id=current.investigation_id,
                entity_type=InvestigationEntityType.INVESTIGATION,
                entity_id=current.investigation_id,
                from_status=investigation_transition_record.from_status.value,
                to_status=investigation_transition_record.to_status.value,
                rationale=investigation_transition_record.rationale,
                source_event_ids=investigation_transition_record.source_event_ids,
                occurred_at=accepted_at,
                resulting_revision=resulting_revision,
                transition_details=InvestigationLifecycleDetails(
                    blocker_description=transition.blocker_description,
                    affected_question_ids=tuple(transition.affected_question_ids),
                    blocker_resolution=transition.blocker_resolution,
                    completion_assessment_json=(
                        transition.completion_assessment.model_dump_json()
                        if transition.completion_assessment is not None
                        else None
                    ),
                ),
            )
        )

    try:
        ledger_tuple = tuple(ledger_entries)
        snapshot = InvestigationAcceptedResultSnapshot.capture(
            investigation=candidate,
            ledger_entries=ledger_tuple,
        )
        idempotency_record = InvestigationIdempotencyRecord(
            proposal_id=proposal.proposal_id,
            semantic_fingerprint=fingerprint,
            accepted_at=accepted_at,
            result_snapshot=snapshot,
        )
        result = InvestigationUpdateResult(
            investigation=candidate,
            ledger_entries=ledger_tuple,
            idempotency_record=idempotency_record,
            was_replayed=False,
        )
    except Exception as exc:
        raise InvestigationUpdateValidationError(
            "The accepted Investigation result could not be represented by its contracts."
        ) from exc

    # Publish the idempotency record only after every candidate and result
    # contract has passed. The caller-owned mapping is the in-memory commit.
    idempotency_records[proposal.proposal_id] = idempotency_record
    return result
