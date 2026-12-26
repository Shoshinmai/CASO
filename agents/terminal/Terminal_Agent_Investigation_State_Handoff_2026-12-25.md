# Terminal Agent — Investigation State & Decision Continuity
## Handoff: accepted transition contract and next implementation slice

**Date:** 25 December 2026  
**Repository:** `Shoshinmai/CASO`  
**Branch:** `domain-expansion/knowledge-and-self-improvement-design`  
**Design report:** `agents/terminal/investigation_state_and_decision_continuity_report.md`  
**Latest report commit from this session:** `7d3ba2d47e3c997918f08c5f967cdb16eb7e06db`  
**Implementation status:** Design decisions recorded; **no implementation was started in this session**.

---

## 1. Purpose of this handoff

This document records the design discussion and decisions accepted in the current conversation, the current implementation context known at handoff time, and the exact boundary for the next coding slice.

The next session should treat the decisions in Sections 4–8 as agreed design constraints. Do not reopen them unless new source inspection reveals a concrete contradiction or the user explicitly asks to revisit a decision.

The immediate next task is to begin the first implementation slice only after inspecting the current branch source files. Do not jump directly into runtime graph integration or persistence work.

## 2. Project and architecture context

- Terminal Agent is a subagent of CASO; it is not CASO itself.
- The current Main Agent uses the existing LangGraph runtime path. The principal graph file is `agents/terminal/runtime_graph.py`.
- The isolated Agentic Loop remains part of the existing architecture; do not add a second main-agent runner or create a parallel orchestration path.
- The Investigation Agent is a distinct, concurrent, event-driven component. The Main Agent publishes events; the Investigation Agent consumes selected trigger events, interprets them with an LLM, and proposes structured changes. A deterministic boundary validates and applies accepted changes.
- Event selection determines which events trigger LLM interpretation. Not every event causes an Investigation Agent call.
- The event log currently discussed is invocation-local. Live event delivery, queues, workers, batching, delivery guarantees, and backpressure are deferred.
- One Agentic Loop invocation corresponds to one Investigation. `investigation_id` is distinct from `thread_id`.
- Complex execution planning/execution workflow handoff semantics are out of scope for this design slice.
- Durable EvidenceRecords remain owned by the existing EvidenceStore. Investigation Findings reference Evidence IDs; they must not duplicate raw source material.

### Relevant package paths

```text
agents/terminal/agentic_loop/
    events/
        event_models.py
        event_publisher.py
    investigator/
        investigation_models.py
        investigation_proposals.py
        investigation_factory.py
        investigation_agent.py
        investigation_updates.py
```

Prompt file:

```text
agents/terminal/prompts/investigation_agent_prompt.py
```

Event tests are under `agents/terminal/agentic_loop/events/`, not under `investigator/`.

## 3. Current implementation baseline (before the next slice)

The following source-level context was previously reviewed. Re-fetch the current files from the branch before writing code; do not assume they have not changed.

### 3.1 Existing domain models

`investigation_models.py` currently defines:

- `InvestigationStatus`: `ACTIVE`, `COMPLETED`, `BLOCKED`, `FAILED`.
- `QuestionStatus`: `OPEN`, `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED`.
- `FindingStatus`: `PROPOSED`, `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, `RETRACTED`.
- `InvestigationQuestion`.
- `InvestigationFinding`.
- `Investigation` aggregate.

The aggregate has `investigation_id`, `thread_id`, `objective`, `status`, `questions`, and `findings`. It validates IDs and in-aggregate relationships on construction. The agreed next slice adds a `revision` field initialized to zero.

Pydantic model validation does not replace application-level validation against the event stream or EvidenceStore. Current nested mutable lists also mean the deterministic application path should construct/revalidate a new candidate rather than mutate the input aggregate.

### 3.2 Existing proposal models

`investigation_proposals.py` currently contains:

- `InitialInvestigationQuestionsProposal`.
- `InvestigationFindingProposal`.
- `InvestigationUpdateProposal`.

The current update proposal is append-only: it has question/finding additions but no final agreed revision/idempotency envelope or status-transition collections yet.

### 3.3 Initial-question creation and Investigation kickoff

- `investigation_factory.py` deterministically builds an `Investigation` from the `INVESTIGATION_STARTED` event and an `InitialInvestigationQuestionsProposal`.
- The start event supplies the `investigation_id`, `thread_id`, and original objective.
- New Questions receive deterministic-boundary-generated IDs and start as `OPEN`.
- The Investigation starts as `ACTIVE` with no Findings.
- `investigation_agent.py` handles the start event, calls the existing NVIDIA LLM client with a typed output model, validates the returned proposal type, and delegates aggregate construction to the factory.
- Model selection remains an explicit required input; no model-selection policy was agreed.

### 3.4 Existing update application

`investigation_updates.py` currently exposes `apply_investigation_update()` and:

- requires typed domain and proposal instances;
- reconstructs/revalidates the input aggregate before applying changes;
- accepts updates only while the Investigation is `ACTIVE`;
- rejects duplicate Question content (case-insensitive exact text comparison);
- checks references to existing Questions/Findings;
- creates new Questions as `OPEN` and new Findings as `PROPOSED`;
- returns a newly constructed aggregate and does not mutate the original.

It currently has no status-transition implementation, revision handling, idempotency ledger, transition ledger, or external Evidence/Event reference validator.

### 3.5 Events already in place

`event_models.py` and `event_publisher.py` already define and publish the six accepted event types:

- `INVESTIGATION_STARTED` — LLM trigger; generate initial Questions.
- `AGENT_DECISION_RECORDED` — no LLM trigger.
- `CAPABILITY_ATTEMPT_STARTED` — no LLM trigger.
- `CAPABILITY_ATTEMPT_ANALYZED` — LLM trigger.
- `DECISION_BLOCKED` — LLM trigger.
- `AGENTIC_LOOP_TERMINATED` — LLM trigger for final Investigation assessment.

The publisher enforces one Investigation ID per batch, unique event IDs, and contiguous event sequence.

## 4. Accepted architectural choices

All three choices were explicitly accepted in this conversation.

### 4.1 Separate transition ledger

Keep the Investigation aggregate as the current-state projection. Store immutable status-transition and lifecycle history in a separate logical append-only ledger.

Do not embed an ever-growing transition-history list in the Investigation aggregate.

The ledger is distinct from:

- Main-Agent runtime events (what happened in the runtime);
- Action History (decisions and execution attempts);
- the current Investigation aggregate (current interpreted progress).

The aggregate carries the current revision. The ledger carries the history.

### 4.2 QuestionResolutionAssessment only in transition history

`QuestionResolutionAssessment` is stored only on the transition record that moves a Question to `RESOLVED`.

Do not duplicate the latest assessment on the Question entity. Reopening a Question does not erase the earlier resolution record; the audit history preserves what supported resolution at that revision.

### 4.3 Replacement Finding must pre-exist supersession

For the first implementation, a Finding cannot be superseded by another Finding created in the same proposal.

Use two updates:

1. Create the replacement Finding (it starts as `PROPOSED`) and transition it in a later proposal to `TENTATIVE` or `SUPPORTED`.
2. In another proposal, transition the old Finding to `SUPERSEDED`, with an explicit `replacement_finding_id`.

Do not introduce proposal-local temporary IDs or same-proposal creation-and-supersession in the first slice.

## 5. Accepted status-transition rules

The LLM proposes target statuses and rationales. The deterministic boundary derives the current status from authoritative state and decides whether each transition is legal.

### 5.1 Question transition matrix

| Current status | Allowed next statuses |
|---|---|
| `OPEN` | `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED` |
| `IN_PROGRESS` | `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED` |
| `PARTIALLY_RESOLVED` | `IN_PROGRESS`, `RESOLVED`, `BLOCKED` |
| `BLOCKED` | `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED` |
| `RESOLVED` | `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `BLOCKED` |

There is no transition back to `OPEN`.

Required conditions:

- `IN_PROGRESS`: non-empty rationale and a relevant source event explaining why work started or resumed.
- `PARTIALLY_RESOLVED`: at least one linked Finding plus rationale identifying the remaining gap. The linked Finding may be tentative or contested; do not overstate its standing.
- `RESOLVED`: mandatory typed `QuestionResolutionAssessment`, recorded in the transition ledger. It contains a non-empty rationale, one or more supporting Finding IDs, and one or more supporting Evidence IDs. Every supporting Finding must belong to the same Investigation, link to this Question, and be `SUPPORTED` in the candidate post-update state. Every listed supporting Evidence ID must be referenced by at least one of those Findings.
- `BLOCKED`: concrete blocker description and, where known, a condition for resuming. Uncertainty alone is not a blocker.
- Leaving `BLOCKED`: explanation of blocker resolution and a relevant source event.
- Leaving `RESOLVED`: reopening reason plus a new relevant source event; include new/contradicting evidence references when the reason is evidential. Explain why the previous resolution no longer suffices.

### 5.2 Finding transition matrix

| Current status | Allowed next statuses |
|---|---|
| `PROPOSED` | `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, `RETRACTED` |
| `TENTATIVE` | `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, `RETRACTED` |
| `SUPPORTED` | `TENTATIVE`, `CONTESTED`, `SUPERSEDED`, `RETRACTED` |
| `CONTESTED` | `TENTATIVE`, `SUPPORTED`, `SUPERSEDED`, `RETRACTED` |
| `SUPERSEDED` | None |
| `RETRACTED` | None |

Required conditions:

- `TENTATIVE`: rationale explains material uncertainty.
- `SUPPORTED`: at least one supporting EvidenceRecord reference and a rationale explaining why no known material contradiction remains unaddressed.
- `CONTESTED`: at least one contradicting EvidenceRecord reference and a rationale identifying the conflict.
- `CONTESTED → SUPPORTED`: explain how the conflict was resolved or shown not to apply; provide supporting evidence.
- `RETRACTED`: specific withdrawal rationale; provide invalidating Evidence references when available, or explicitly explain insufficient support and cite the relevant interpretation/source event.
- `SUPERSEDED`: exactly one explicit `replacement_finding_id` in transition metadata. The replacement must pre-exist the proposal, belong to the same Investigation, be `TENTATIVE` or `SUPPORTED`, and share at least one Question with the old Finding.

`SUPERSEDED` and `RETRACTED` Findings are terminal. If the conclusion becomes relevant again, create a new Finding. `related_finding_ids` must not implicitly mean supersession; the transition record is authoritative for the directed supersession relationship.

### 5.3 Investigation transition matrix

| Current status | Allowed next statuses |
|---|---|
| `ACTIVE` | `BLOCKED`, `COMPLETED`, `FAILED` |
| `BLOCKED` | `ACTIVE`, `COMPLETED`, `FAILED` |
| `COMPLETED` | None |
| `FAILED` | None |

Required conditions:

- `BLOCKED`: concrete blocker and affected Question IDs where applicable. External blockers may exist without a Question.
- `BLOCKED → ACTIVE`: explain that the blocker was removed or a viable path became available, with a relevant source event.
- `FAILED`: rationale that this invocation cannot reasonably continue. A transient provider/transport failure alone is insufficient until applicable recovery has been exhausted or continuation is otherwise impossible.
- `COMPLETED`: mandatory typed `InvestigationCompletionAssessment` (see below).

`COMPLETED` and `FAILED` are terminal for one invocation. A later invocation creates a new Investigation. Main-Agent termination does not itself mean Investigation completion. Complex-execution handoff semantics remain out of scope.

### 5.4 InvestigationCompletionAssessment

The already-accepted typed assessment is mandatory for `ACTIVE/BLOCKED → COMPLETED` and contains:

- `objective_satisfaction_rationale`;
- `supporting_finding_ids`;
- `supporting_evidence_ids`;
- `non_blocking_questions`, each with `question_id` and rationale.

Validation requirements:

- Supporting Findings exist in the same Investigation and are `SUPPORTED` in the final candidate state.
- Supporting Evidence IDs are referenced by those Findings and are validated against the EvidenceStore at the application boundary.
- Every Question whose final status is not `RESOLVED` appears exactly once in `non_blocking_questions`.
- Each listed Question belongs to the same Investigation, is not `RESOLVED`, retains its actual status, and has a non-empty rationale.
- Completion is assessed against the original objective. Unresolved exploratory Questions may remain, but none may be silently relabelled `RESOLVED` or omitted from the assessment.
- Deterministic checks establish referential integrity and completeness; the LLM provides the semantic judgement and rationale. Structural validation does not prove the rationale is true.

### 5.5 Cross-entity consistency

Validate the complete candidate post-update aggregate, not each operation in isolation.

- A Question cannot remain `RESOLVED` if its latest resolution support has been invalidated. The proposal must preserve qualifying support or reopen the Question for reassessment.
- If a Finding recorded in the latest QuestionResolutionAssessment moves away from `SUPPORTED`, the same proposal must not leave the Question silently resolved on that obsolete support.
- An Investigation completion assessment must refer to Findings that remain `SUPPORTED` in the final candidate state.
- If Question statuses change in a proposal that completes the Investigation, non-blocking-question coverage is checked against final candidate statuses.
- Supersession requires a valid, already-existing replacement.
- Deterministic validation enforces status and referential consistency; semantic relevance and sufficiency remain represented by the LLM's typed assessments and rationales.

## 6. Accepted atomic InvestigationUpdateProposal contract

### 6.1 Logical proposal shape

```text
InvestigationUpdateProposal
├── proposal_id: UUID
├── expected_revision: int
├── source_event_ids: list[UUID]
├── add_questions: list[QuestionAdditionProposal]
├── add_findings: list[InvestigationFindingProposal]
├── question_transitions: list[QuestionTransitionProposal]
├── finding_transitions: list[FindingTransitionProposal]
└── investigation_transition: InvestigationTransitionProposal | None
```

The LLM supplies proposed intent, target status, rationale, typed assessments, and references. It does not supply authoritative `from_status`, generated domain IDs, transition IDs, timestamps, or the resulting revision.

### 6.2 Atomicity and empty proposals

- The envelope must contain at least one actual addition or transition.
- The proposal is all-or-nothing. If any operation or invariant fails, no addition, transition, revision increment, or ledger entry is applied.
- An accepted state-changing proposal increments the Investigation revision exactly once, regardless of how many changes it contains.
- A rejected proposal does not change aggregate state or revision.

### 6.3 Revision control

- Each Investigation starts at `revision = 0`.
- `expected_revision` must exactly match the current revision for a new proposal.
- Stale proposals are rejected without mutation.
- Each ledger entry created by one accepted proposal uses the same resulting aggregate revision.

### 6.4 Idempotency

- Idempotency key: `proposal_id`.
- Store a canonical fingerprint of normalized semantic proposal content. The fingerprint covers all meaning-bearing fields (including expected revision and provenance) and excludes the proposal ID itself, which is the lookup key.
- Check idempotency **before** checking current revision.
- Same accepted proposal ID + same fingerprint: return the previous committed result; do not reapply, even if the current revision advanced.
- Same accepted proposal ID + different fingerprint: reject as an ID/fingerprint conflict.
- Only successfully accepted proposals create accepted-idempotency records. Rejected proposals are not recorded as accepted; a corrected request is submitted with a new proposal ID.
- The idempotency ledger belongs to the State Manager/application persistence boundary, not the LLM model or aggregate alone.

### 6.5 Event and Evidence provenance

- `source_event_ids` is non-empty for each state-changing proposal.
- Every individual status transition cites at least one relevant event from the envelope's source-event set.
- The application boundary verifies that every event exists and belongs to the same Investigation.
- The application boundary verifies that Evidence IDs exist in the authoritative EvidenceStore and satisfy the applicable Investigation/thread ownership rules.
- Pydantic/domain models validate shapes and duplicate-free IDs but do not perform event-store or EvidenceStore I/O.

### 6.6 One transition per entity per proposal

An existing entity may appear in at most one status transition in one proposal. At most one Investigation transition is allowed. Do not encode multi-step status chains for the same entity inside one envelope. This avoids order-dependent intermediate states and audit ambiguity.

### 6.7 Existing-entity references only in the first implementation

- New Questions are created as `OPEN`; new Findings are created as `PROPOSED`.
- The deterministic boundary assigns their IDs.
- New Findings may link only to Questions that existed before the proposal.
- Transitions can target only entities that existed before the proposal.
- Newly created IDs cannot be referenced by another operation inside that same proposal.
- A replacement Finding for a supersession must already exist before the supersession proposal.

This intentionally avoids proposal-local temporary IDs and same-proposal identity resolution in the first coding slice.

## 7. Transition/lifecycle ledger contract

Use a separate append-only ledger. A conceptual transition record includes:

- `transition_id` (generated UUID);
- `entity_type` (`QUESTION`, `FINDING`, or `INVESTIGATION`);
- `entity_id`;
- `from_status` and `to_status`;
- non-empty rationale;
- relevant `source_event_ids`;
- supporting Evidence IDs;
- contradicting Evidence IDs;
- UTC `occurred_at` generated by the deterministic boundary;
- `aggregate_revision`;
- optional typed metadata, including blocker details, replacement Finding ID, QuestionResolutionAssessment, or InvestigationCompletionAssessment.

Record entity creation as a lifecycle entry with `from_status = null` and the initial status in `to_status`. Do not fabricate a status transition for creation. Additions and transitions in one accepted proposal can produce multiple ledger records, all at the same resulting aggregate revision. No-op transitions are rejected.

The logical persistent commit must include all three together:

1. updated Investigation aggregate;
2. ledger entries;
3. idempotency record.

The first in-memory slice must preserve this all-or-nothing result contract without claiming to solve database/distributed transaction semantics.

## 8. Agreed processing sequence

For a new proposal:

1. Validate proposal structure.
2. Compute canonical fingerprint and check `proposal_id` in the idempotency ledger.
3. If the ID/fingerprint matches an accepted proposal, return the previous result. If the ID exists with a different fingerprint, reject it.
4. For a new proposal ID, compare `expected_revision` with current aggregate revision; reject if stale.
5. Validate source-event and EvidenceRecord references through injected application-boundary validators.
6. Reconstruct/build a candidate aggregate without mutating the caller's aggregate.
7. Apply additions and proposed transitions to the candidate, deriving current statuses and generated IDs deterministically.
8. Validate status matrices, transition preconditions, and cross-entity invariants against the complete final candidate state.
9. On success, increment revision once and create lifecycle/transition ledger entries.
10. Return a complete accepted result suitable for the caller/State Manager to commit with the ledger and idempotency record. On any failure, return/reject without mutating original state.

The order of idempotency lookup before revision comparison is intentional and required for safe retries.

## 9. Implementation boundary and deferred work

### First implementation slice is authorized to cover

- typed transition proposal models;
- typed `QuestionResolutionAssessment` and `InvestigationCompletionAssessment` models, reusing/aligning any existing completion model if present;
- typed transition/lifecycle ledger record models;
- `revision` on the Investigation aggregate, defaulting to zero;
- the expanded `InvestigationUpdateProposal` envelope;
- deterministic in-memory candidate application and validation;
- injected event/Evidence reference-validation interface(s), with test doubles for focused tests;
- idempotency/revision semantics at the pure application boundary as far as can be represented without persistence;
- focused tests for accepted/rejected transitions, preconditions, cross-entity consistency, atomicity/non-mutation, revision behavior, and idempotency.

### Explicitly deferred

- database-backed persistence and real transaction implementation;
- distributed or cross-store atomicity with EvidenceStore;
- concurrency coordination/locking or compare-and-swap persistence;
- live event queue, workers, retries/delivery guarantees, batching, backpressure;
- runtime graph / Main Agent integration;
- complex execution workflow and handoff semantics;
- proposal-local temporary IDs and same-proposal new-Finding supersession.

The in-memory application boundary should expose clean seams for later State Manager and persistence integration, but should not pretend that process-local structures provide durable idempotency or concurrency safety.

## 10. Report update completed in this session

The design report was updated on the target branch by appending **Section 19.22 — Accepted decision: status-transition rules and atomic update-proposal contract**.

- File: `agents/terminal/investigation_state_and_decision_continuity_report.md`
- Branch: `domain-expansion/knowledge-and-self-improvement-design`
- Commit: `7d3ba2d47e3c997918f08c5f967cdb16eb7e06db`
- Commit message: `docs(terminal): record accepted investigation transition contract`
- The new section records the three accepted architecture choices, the Question/Finding/Investigation transition rules, cross-entity checks, proposal envelope, revision/idempotency rules, provenance requirements, ledger semantics, processing sequence, and implementation boundary.
- No application source code was edited and no tests were run in this session.

Repository file:

[Open the updated Investigation State and Decision Continuity report](https://github.com/Shoshinmai/CASO/blob/domain-expansion/knowledge-and-self-improvement-design/agents/terminal/investigation_state_and_decision_continuity_report.md)

## 11. Next-session instructions

1. Re-fetch the current branch versions of `investigation_models.py`, `investigation_proposals.py`, `investigation_updates.py`, `investigation_factory.py`, `investigation_agent.py`, and any existing tests before proposing code. Confirm whether the working tree/branch has moved since this handoff.
2. Search the repository for existing completion assessment, transition, evidence validator, or state-manager types before adding duplicates.
3. Design the first coding slice in a way that preserves the accepted contract. Prefer small, reviewable steps and complete file-level code snippets with exact paths.
4. Do not edit the GitHub source files on the user's behalf. The user applies source patches manually. Repository report updates are performed through the GitHub connector when requested.
5. Do not include persistent storage, runtime graph integration, or live event delivery in this first slice.
6. Do not mark a slice complete merely because models compile. The deterministic application and invariants need focused tests.
7. Be explicit about which tests were actually run by the user versus which were run by the assistant. Do not claim tests passed unless there is evidence.

**Immediate next objective:** inspect the current source and tests, then implement the typed transition/proposal/assessment/ledger models and deterministic in-memory update application under the accepted contract. Do not begin with runtime integration.
