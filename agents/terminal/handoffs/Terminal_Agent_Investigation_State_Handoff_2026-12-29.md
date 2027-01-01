# CASO Terminal Agent --- Investigation State & Decision Continuity

## Handoff Report: Step 3 Complete; Step 4 Dependency Injection Next

**Handoff date:** 29 December 2026\
**Repository:** `Shoshinmai/CASO`\
**Branch:** `domain-expansion/knowledge-and-self-improvement-design`\
**Design report:**
`agents/terminal/investigation_state_and_decision_continuity_report.md`\
**Current implementation focus:**
`agents/terminal/agentic_loop/investigator/`\
**Current milestone status:** Step 1 COMPLETE · Step 2 COMPLETE · Step 3
COMPLETE · Step 4 NOT STARTED\
**Tests:** Intentionally deferred until Step 6\
**Source-editing rule:** The user applies source-code patches manually.
Do not edit source files in GitHub. Updating the design report and
preparing handoff documents are permitted.

------------------------------------------------------------------------

## 1. Purpose and how to use this handoff

This document consolidates the accepted Investigation
lifecycle/application design, the implementation sequence, the work
reviewed during the conversation, the exact current state, and the next
actions.

Treat accepted decisions in this report and in the repository design
report as constraints. Do not reopen them without a concrete
contradiction in the current source or an explicit request from the
user.

The immediate next task is **Step 4 --- inject application
dependencies**. Do not skip ahead to Step 5 orchestration. Do not run
tests until Step 6 unless the user explicitly changes the agreed
sequence.

The latest source and report states must be fetched from the target
branch before further work. This handoff records the exact source
revision reviewed in this conversation, not a guarantee that the branch
has not changed since.

## 2. Project and architecture context

-   Terminal Agent is a **subagent of CASO**, not CASO itself.
-   The current Main Agent uses the existing LangGraph runtime path.
    `agents/terminal/runtime_graph.py` is the authoritative graph
    implementation.
-   The LangGraph implementation is the single Main Agent loop. Do not
    design a second main-loop runner or parallel execution path.
-   The isolated Agentic Loop is part of the existing architecture.
    Complex execution planning/execution workflow and its handoff
    semantics are outside this Investigation update slice.
-   The Investigation Agent is a distinct, concurrent, event-driven
    component. The Main Agent publishes events; the Investigation Agent
    consumes selected trigger events, interprets them with an LLM, and
    proposes structured changes. A deterministic application boundary
    validates and applies accepted proposals.
-   Event selection determines which events trigger LLM interpretation.
    Not every event triggers an Investigation Agent call.
-   The event log currently discussed is invocation-local. Live event
    delivery, queues, workers, batching, delivery guarantees, retries,
    and backpressure are deferred.
-   One Agentic Loop invocation corresponds to one Investigation.
    `investigation_id` is distinct from `thread_id`.
-   Durable EvidenceRecords remain owned by the existing EvidenceStore.
    Investigation Findings reference Evidence IDs; they must not
    duplicate raw source material.
-   The Investigation aggregate is the current-state projection.
    Lifecycle history is separate and append-only.
-   The implementation slice is a deterministic **in-memory**
    application boundary. It must not claim durable persistence,
    database transactionality, cross-store atomicity, or cross-process
    concurrency safety.

### Relevant paths

``` text
agents/terminal/
    runtime_graph.py

    agentic_loop/
        events/
            event_models.py
            event_publisher.py
        investigator/
            investigation_models.py
            investigation_proposals.py
            investigation_transitions.py
            investigation_contracts.py
            investigation_factory.py
            investigation_agent.py
            investigation_updates.py

    prompts/
        investigation_agent_prompt.py

    investigation_state_and_decision_continuity_report.md
```

Event tests are under `agents/terminal/agentic_loop/events/`, not
necessarily under `investigator/`. Re-discover the current test layout
before Step 6.

## 3. Previous accepted design baseline

The earlier handoff (25 December 2026) established the accepted
lifecycle and atomic update contract, recorded in Section 19.22 of the
repository design report. The following decisions remain binding.

### 3.1 Separate lifecycle ledger

Keep the Investigation aggregate as current-state projection. Store
immutable lifecycle/status history in a separate logical append-only
ledger.

Do not embed an ever-growing transition-history list in the aggregate.

The ledger is distinct from: - Main-Agent runtime events (what happened
in the runtime); - Action History (decisions and execution attempts); -
the current Investigation aggregate (current interpreted progress).

The aggregate carries the current revision. The ledger carries the
history.

### 3.2 Resolution assessment is historical

`QuestionResolutionAssessment` is stored on the lifecycle record that
moves a Question to `RESOLVED`. Do not duplicate the latest assessment
on the Question entity. Reopening a Question does not erase the earlier
resolution record; the ledger preserves the historical assessment.

### 3.3 Replacement Finding must pre-exist supersession

A Finding cannot be superseded by another Finding created in the same
proposal.

Use separate updates: 1. Create the replacement Finding (initially
`PROPOSED`). 2. In a later proposal, transition it to `TENTATIVE` or
`SUPPORTED`. 3. In another proposal, transition the old Finding to
`SUPERSEDED`, specifying `replacement_finding_id`.

Do not add proposal-local temporary IDs or same-proposal
create-and-supersede behavior in this first implementation.

## 4. Accepted lifecycle contract (Section 19.22)

The LLM proposes target statuses, rationales, typed assessments, and
references. The deterministic boundary derives authoritative
`from_status` values and decides whether transitions are legal.

### 4.1 Question lifecycle

  Current status         Allowed next statuses
  ---------------------- ------------------------------------------------------------
  `OPEN`                 `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED`
  `IN_PROGRESS`          `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED`
  `PARTIALLY_RESOLVED`   `IN_PROGRESS`, `RESOLVED`, `BLOCKED`
  `BLOCKED`              `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`
  `RESOLVED`             `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `BLOCKED`

There is no transition back to `OPEN`.

Requirements: - `IN_PROGRESS`: non-empty rationale and a relevant source
event explaining why work started or resumed. - `PARTIALLY_RESOLVED`: at
least one linked Finding and a non-empty remaining gap. The linked
Finding may be tentative or contested; do not overstate its standing. -
`RESOLVED`: mandatory typed `QuestionResolutionAssessment` with
non-empty rationale, one or more supporting Finding IDs, and one or more
supporting Evidence IDs. Supporting Findings must belong to the same
Investigation, link to the Question, and be `SUPPORTED` in the final
candidate state. Each listed supporting Evidence ID must be referenced
by at least one supporting Finding. - `BLOCKED`: concrete blocker
description and, where known, a resume condition. Uncertainty alone is
not a blocker. - Leaving `BLOCKED`: blocker-resolution explanation and
relevant source event. - Leaving `RESOLVED`: reopening reason and a new
relevant source event. Include new/contradicting Evidence references
when the reason is evidential and explain why the previous resolution no
longer suffices.

### 4.2 Finding lifecycle

  -----------------------------------------------------------------------
  Current status                      Allowed next statuses
  ----------------------------------- -----------------------------------
  `PROPOSED`                          `TENTATIVE`, `SUPPORTED`,
                                      `CONTESTED`, `SUPERSEDED`,
                                      `RETRACTED`

  `TENTATIVE`                         `SUPPORTED`, `CONTESTED`,
                                      `SUPERSEDED`, `RETRACTED`

  `SUPPORTED`                         `TENTATIVE`, `CONTESTED`,
                                      `SUPERSEDED`, `RETRACTED`

  `CONTESTED`                         `TENTATIVE`, `SUPPORTED`,
                                      `SUPERSEDED`, `RETRACTED`

  `SUPERSEDED`                        None

  `RETRACTED`                         None
  -----------------------------------------------------------------------

Requirements: - `TENTATIVE`: rationale explains material uncertainty. -
`SUPPORTED`: at least one supporting Evidence reference and rationale
explaining why no known material contradiction remains unaddressed. -
`CONTESTED`: at least one contradicting Evidence reference and rationale
identifying the conflict. - `CONTESTED → SUPPORTED`: rationale explains
how the conflict was resolved or shown not to apply, with supporting
Evidence. - `RETRACTED`: specific withdrawal rationale; provide
invalidating Evidence references when available, or explain insufficient
support and cite the relevant interpretation/source event. -
`SUPERSEDED`: explicit replacement Finding ID. The replacement must
pre-exist the proposal, belong to the same Investigation, be `TENTATIVE`
or `SUPPORTED`, and share at least one Question with the old Finding.

`SUPERSEDED` and `RETRACTED` are terminal. If a conclusion becomes
relevant again, create a new Finding. `related_finding_ids` does not
implicitly mean supersession; the lifecycle record is authoritative for
that directed relationship.

### 4.3 Investigation lifecycle

  Current status   Allowed next statuses
  ---------------- ----------------------------------
  `ACTIVE`         `BLOCKED`, `COMPLETED`, `FAILED`
  `BLOCKED`        `ACTIVE`, `COMPLETED`, `FAILED`
  `COMPLETED`      None
  `FAILED`         None

Requirements: - `BLOCKED`: concrete blocker and affected Question IDs
where applicable. External blockers may exist without a Question. -
`BLOCKED → ACTIVE`: explain that the blocker was removed or a viable
path became available, supported by a relevant event. - `FAILED`:
rationale that this invocation cannot reasonably continue. A transient
provider/transport failure alone is insufficient until applicable
recovery is exhausted or continuation is otherwise impossible. -
`COMPLETED`: mandatory typed `InvestigationCompletionAssessment`.

`COMPLETED` and `FAILED` are terminal for one invocation. A later
invocation creates a new Investigation. Main-Agent termination does not
itself mean Investigation completion. Complex-execution handoff
semantics remain out of scope.

### 4.4 InvestigationCompletionAssessment

The assessment contains: - `objective_satisfaction_rationale`; -
`supporting_finding_ids`; - `supporting_evidence_ids`; -
`non_blocking_questions`, each with `question_id`, actual unresolved
status, and rationale.

Validation requirements: - Supporting Findings exist in the same
Investigation and are `SUPPORTED` in the final candidate state. -
Supporting Evidence IDs are referenced by those Findings and are
validated against the EvidenceStore at the application boundary. - Every
final Question whose status is not `RESOLVED` appears exactly once in
`non_blocking_questions`. - Each listed Question belongs to the
Investigation, is not `RESOLVED`, retains its actual final status, and
has non-empty rationale. - Completion is assessed against the original
objective. Unresolved exploratory Questions may remain, but none may be
silently relabelled `RESOLVED` or omitted. - Deterministic checks
establish referential integrity and completeness; the LLM provides
semantic judgement and rationale. Structural validation cannot prove the
rationale is true.

### 4.5 Cross-entity consistency

Validate the complete final candidate state, not each operation in
isolation: - A Question cannot remain `RESOLVED` if its latest
resolution support has been invalidated. - If a Finding recorded in the
latest QuestionResolutionAssessment moves away from `SUPPORTED`, the
same proposal must not leave the Question silently resolved on obsolete
support. - An Investigation completion assessment must refer to Findings
that remain `SUPPORTED` in the final candidate. - If Question statuses
change in a proposal that completes the Investigation, non-blocking
coverage is checked against final candidate statuses. - Supersession
must reference a valid pre-existing replacement. - Deterministic
validation enforces status/reference consistency; semantic relevance and
sufficiency remain represented by typed assessments and rationales.

## 5. Accepted atomic proposal contract

The proposal envelope is:

``` text
InvestigationUpdateProposal
├── proposal_id: UUID
├── expected_revision: int >= 0
├── source_event_ids: non-empty list[UUID]
├── add_questions
├── add_findings
├── question_transitions
├── finding_transitions
└── investigation_transition: optional
```

The LLM does not provide authoritative `from_status`, generated domain
IDs, lifecycle-record IDs, timestamps, or resulting revision.

### 5.1 Atomicity and no-op behavior

-   At least one actual addition or transition is required.
-   The proposal is all-or-nothing.
-   If any operation or invariant fails, no addition, transition,
    revision increment, or ledger entry is applied.
-   An accepted state-changing proposal increments the Investigation
    revision exactly once, regardless of the number of changes.
-   A rejected proposal does not change aggregate state or revision.

### 5.2 Revision control

-   Each Investigation starts at `revision = 0`.
-   For a new proposal ID, `expected_revision` must exactly match
    current revision.
-   Stale proposals are rejected without mutation.
-   All lifecycle records from one accepted proposal use the same
    resulting revision.

### 5.3 Idempotency

-   Idempotency lookup key: `proposal_id`.
-   Store a canonical fingerprint of normalized semantic proposal
    content.
-   Fingerprint includes every meaning-bearing field, including expected
    revision and provenance, and excludes proposal ID itself.
-   Check idempotency **before** revision comparison.
-   Same proposal ID + same fingerprint: return the original accepted
    result even if current revision has advanced; do not reapply.
-   Same proposal ID + different fingerprint: reject with proposal
    conflict.
-   Only accepted proposals receive idempotency records. Rejected
    proposals are not stored as accepted; correction requires a new
    proposal ID.
-   The idempotency ledger belongs to the State Manager/application
    persistence boundary, not the LLM model or aggregate alone.

### 5.4 Provenance and ownership

-   Proposal-level `source_event_ids` is non-empty.
-   Each transition cites at least one event from the proposal envelope.
-   Application boundary verifies source-event existence and
    Investigation ownership.
-   Application boundary verifies Evidence existence and
    Investigation/thread ownership against the authoritative
    EvidenceStore.
-   Pydantic models validate shape, IDs, and duplicate constraints; they
    do not perform event-store or EvidenceStore I/O.

### 5.5 One transition per entity per proposal

An existing Question or Finding can have at most one transition in one
proposal. At most one Investigation transition is allowed. Do not encode
multi-step status chains for one entity in one envelope.

### 5.6 Existing-entity references only

-   New Questions begin `OPEN`; new Findings begin `PROPOSED`.
-   IDs are assigned by the deterministic boundary.
-   New Findings may link only to Questions that existed before the
    proposal.
-   Transitions target only pre-existing entities.
-   Newly created entities cannot be cross-referenced or transitioned
    within the same proposal.
-   Supersession replacement must pre-exist the proposal.

## 6. Lifecycle ledger and accepted result contract

### 6.1 Separate immutable ledger

A lifecycle record covers Investigation, Question, or Finding
creation/status transition. It preserves: - record ID; - proposal ID; -
Investigation ID; - entity type and entity ID; - `from_status` and
`to_status`; - rationale where applicable; - source-event IDs; - UTC
timestamp; - resulting aggregate revision; - entity-specific typed
transition details.

Creation is represented by `from_status = null` and the initial status
in `to_status`, not a synthetic status transition. Creation records have
no transition details or transition rationale. Status transitions
require a rationale and matching typed details.

All records generated by one accepted proposal share the same timestamp
and resulting revision.

### 6.2 Accepted result

`InvestigationUpdateResult` contains: - resulting `investigation`; -
tuple of `ledger_entries`; - `idempotency_record`; - `was_replayed`.

The accepted-result snapshot serializes both the Investigation and
ledger entries. It does not retain mutable aggregate/ledger objects.
Replay reconstructs independent typed objects from the original
snapshot.

The logical commit boundary must return the aggregate, ledger entries,
and idempotency record together. The first slice preserves the
all-or-nothing result contract in memory only; it does not implement a
database transaction.

## 7. Application processing sequence (accepted)

For a new proposal:

1.  Validate proposal structure.
2.  Compute canonical semantic fingerprint.
3.  Check proposal ID in idempotency ledger.
4.  If same ID and same fingerprint, return original accepted snapshot;
    if same ID and different fingerprint, reject.
5.  For a new proposal ID, compare expected revision with current
    revision.
6.  Validate source-event and Evidence references through injected
    application-boundary validators.
7.  Build/reconstruct a candidate aggregate without mutating the
    caller's aggregate.
8.  Apply additions and transitions, deriving source statuses and
    generated IDs.
9.  Validate transition matrices, preconditions, and complete
    cross-entity invariants against the final candidate.
10. Increment revision once and create lifecycle records only after
    candidate validation succeeds.
11. Return a complete accepted result; any rejection leaves original
    aggregate unchanged.

Idempotency lookup before revision comparison is intentional and
required for safe retries.

## 8. Implementation sequence and progress

The agreed implementation order is:

1.  **Step 1 --- Fix existing defects: COMPLETE.**
2.  **Step 2 --- Complete transition foundation: COMPLETE.**
3.  **Step 3 --- Complete application contract types: COMPLETE.**
4.  **Step 4 --- Inject dependencies: NOT STARTED.**
5.  **Step 5 --- Implement deterministic atomic application: NOT
    STARTED.**
6.  **Step 6 --- Test the completed Step 1--5 implementation: NOT
    STARTED; intentionally deferred.**

### 8.1 Step 1 --- existing defect correction

The Question transition helper in `investigation_transitions.py` was
corrected and reviewed against the proposal schema and accepted
lifecycle contract.

Corrections: 1. Blocker field mismatch fixed: helper reads
`proposal.blocker_description`, not nonexistent `proposal.blocker`. 2.
`PARTIALLY_RESOLVED` validates that each linked Finding exists and links
to the Question being transitioned. 3. Transition-specific applicability
enforced: - blocker resolution only when leaving `BLOCKED`; - reopening
details only when leaving `RESOLVED`; - reopening Evidence requires a
reopening reason.

Follow-up review confirmed: - leaving `BLOCKED` for any allowed target
requires blocker resolution; - leaving `RESOLVED` for any allowed target
requires reopening reason; - partial resolution requires linked Findings
and remaining gap; - resolution requires typed assessment with
supporting Findings that exist, link to the Question, and are
`SUPPORTED`; Evidence references must be drawn from those Findings; -
blocking requires a concrete blocker.

External event/Evidence existence and ownership checks remain in Step 4
injected validators, not the transition helper.

**Tests were not run.** Testing was deferred to Step 6.

### 8.2 Step 2 --- transition foundation

The Finding and Investigation transition foundation and full
candidate-state invariants were implemented and source-reviewed. The
review covered: - `investigation_transitions.py`; -
`investigation_proposals.py`; - `investigation_models.py`; -
`investigation_updates.py` to confirm the Step 5 boundary remained
unchanged.

Reviewed behavior: - Question, Finding, and Investigation matrices match
Section 19.22. - Finding support/contestation, contested-to-supported
rationale, supersession, and retraction requirements are represented. -
Investigation blocker/recovery/completion and terminal states are
represented. - Transition helpers copy entities, apply target states,
and produce transition records. - Finding transitions incorporate
Evidence references without duplicating existing references.

Candidate-state invariants reviewed: - Investigation identity, thread
ownership, and objective remain unchanged; candidate revision is not
incremented during candidate construction. - Pre-existing Questions and
Findings are preserved. - Existing Question content and existing Finding
content/Question links/related-Finding links cannot be changed through a
proposal. - Existing status changes correspond exactly to declared
transitions; existing Finding Evidence references may only be extended
by Evidence in its transition. - New Questions and Findings match
proposal additions and begin `OPEN` and `PROPOSED`; duplicate Question
content is rejected. - New Findings reference only pre-existing
Questions and Findings. - Transitions target only pre-existing
entities. - Same-proposal references are blocked for Question transition
Finding references, Finding replacements, Investigation affected
Questions, completion non-blocking Questions, and completion supporting
Findings. - Partial resolution, resolution, supersession, and completion
relationships are checked against final candidate state. - Candidate is
reconstructed through the authoritative Investigation model invariants.

Patch L closed same-proposal Question-reference paths for
`affected_question_ids` and
`completion_assessment.non_blocking_questions`.

Limitations acknowledged: - Structural validation cannot prove semantic
truth/adequacy of free-text rationales. - External source-event and
Evidence existence/ownership checks are deferred to Step 4. -
`apply_investigation_update()` remained append-only by design until Step
5. - Tests were not run.

**Step 2 was marked COMPLETE.**

### 8.3 Step 3 --- application contract types

#### Module organization decision (Section 19.34)

All Step 3 contracts were placed in one focused module:

`agents/terminal/agentic_loop/investigator/investigation_contracts.py`

Ownership: - `InvestigationUpdateResult`; - focused exception
hierarchy; - unified immutable lifecycle record; - idempotency record
and accepted-result snapshot.

`apply_investigation_update()` remains public in
`investigation_updates.py`. Transition algorithms remain in
`investigation_transitions.py`. No new application service/class was
introduced.

#### Typed transition details decision (Section 19.35)

The unified lifecycle record preserves complete entity-specific
transition details through a discriminated typed union:

1.  Question:
    -   resolution assessment;
    -   linked Finding IDs;
    -   remaining gap;
    -   blocker description;
    -   resume condition;
    -   blocker resolution;
    -   reopening reason;
    -   reopening Evidence IDs.
2.  Finding:
    -   supporting Evidence IDs;
    -   contradicting Evidence IDs;
    -   invalidating Evidence IDs;
    -   replacement Finding ID.
3.  Investigation:
    -   blocker description;
    -   affected Question IDs;
    -   blocker resolution;
    -   completion assessment.

Creation records have no details, use `from_status = null`, and record
the entity's initial status. Record IDs are required input so the
application boundary can inject the ID generator and clock. Snapshot
serializes both aggregate and ledger entries.

#### Contract module reviewed

The current branch version was reviewed in this conversation. It
contains: - normalization helpers for UUIDs, UUID tuples, text tuples,
optional text, and timestamps; - exception hierarchy: -
`InvestigationUpdateError`; - `InvestigationUpdateValidationError`; -
`InvestigationRevisionConflictError`; -
`InvestigationProposalConflictError`; - frozen
`ImmutableContractModel`; - typed details models: -
`QuestionLifecycleDetails`; - `FindingLifecycleDetails`; -
`InvestigationLifecycleDetails`; - discriminated
`InvestigationTransitionDetails` union; - `InvestigationEntityType`; -
initial-status and allowed-status maps; -
`InvestigationLifecycleRecord`; - serialized
`InvestigationAcceptedResultSnapshot`; -
`InvestigationIdempotencyRecord`; - frozen `InvestigationUpdateResult`.

The lifecycle record enforces: - UUID identity fields; - non-empty,
duplicate-free source-event IDs; - valid entity-specific statuses; -
Investigation record entity ID equals Investigation ID; - creation
records use initial status, no transition details, and no transition
rationale; - status transitions change status, require rationale and
typed details matching entity type; - entity/status-specific transition
details are applicable only where allowed.

The snapshot enforces: - valid serialized Investigation and ledger
entries; - non-empty ledger; - all entries belong to one proposal and
the same Investigation; - all entries use the snapshot aggregate's
resulting revision.

The idempotency record enforces: - canonical UUID proposal ID; -
lowercase SHA-256 hex fingerprint shape; - UTC accepted timestamp; - all
ledger entries belong to the same proposal and use the accepted
timestamp.

The result checks: - returned Investigation equals the snapshot's
reconstructed Investigation; - returned ledger entries equal the
snapshot's reconstructed entries; - all result ledger entries belong to
the idempotency proposal.

#### Final review corrections confirmed

The previous review requested two small corrections: 1. Remove an
ineffective Question validator that checked whether a
`Literal["QUESTION"]` discriminator was anything other than
`"QUESTION"`. 2. Add an explicit string type guard to
`_normalize_text_tuple()` before calling `.strip()`.

Both corrections were confirmed in the latest source: - the redundant
`QuestionLifecycleDetails.validate_field_applicability()` validator is
absent; - `_normalize_text_tuple()` rejects non-string values with a
deliberate `ValueError` before normalization.

No other Step 3 contract blocker was identified.

#### Investigation initialization boundary

Important: the Investigation already exists at revision 0 before
`apply_investigation_update()` is called.

**Do not fabricate an Investigation creation record inside the update
application boundary.** Creation records emitted by this boundary should
represent entities actually created by the accepted proposal (e.g. new
Questions and Findings). Investigation initialization lifecycle
recording belongs outside this boundary unless a separate initialization
contract is explicitly established.

#### Step 3 completion

Step 3 was marked COMPLETE after source review. No tests were run, in
accordance with the sequence.

## 9. Exact repository/report state at handoff

### 9.1 Current source file reviewed

File:
`agents/terminal/agentic_loop/investigator/investigation_contracts.py`

Branch: `domain-expansion/knowledge-and-self-improvement-design`

Source SHA reviewed: `554a5f24dd31cba177dd6f8de06427bb963b53b5`

This is the version in which the two final cleanup corrections were
confirmed. Fetch the file again before continuing.

### 9.2 Design report update

File:
`agents/terminal/investigation_state_and_decision_continuity_report.md`

Branch: `domain-expansion/knowledge-and-self-improvement-design`

Section 19.37 was appended: **"Step 3 application-contract completion
review"**

It records: - the two final corrections; - lifecycle provenance and
identity checks; - transition payload applicability; -
snapshot/idempotency consistency; - result consistency; - Investigation
initialization boundary; - tests deferred until Step 6; - Step 3
completion and Step 4 as next work.

Successful report commit: `17e40f531bc1a1d764fbafa93c8954def81cd4e9`

Commit message:
`docs(terminal): record Step 3 contract completion review`

Report content SHA returned by the update:
`86bede8077619299c89ab5cc58e93d1abbea9c41`

Repository report:
https://github.com/Shoshinmai/CASO/blob/domain-expansion/knowledge-and-self-improvement-design/agents/terminal/investigation_state_and_decision_continuity_report.md

**Do not claim any further report update unless a new report commit
succeeds.**

## 10. Step 4 --- next implementation slice

Step 4 introduces four injected dependencies into the deterministic
application boundary:

1.  **Source-event validator** --- validates that referenced source
    events exist and belong to the same Investigation.
2.  **Evidence validator** --- validates Evidence existence and
    Investigation/thread ownership against the authoritative
    EvidenceStore.
3.  **ID generator** --- generates IDs for newly created Questions,
    Findings, and lifecycle records. Do not rely on uncontrolled model
    `default_factory` generation where the application contract requires
    injected deterministic generation.
4.  **Clock** --- supplies the accepted timestamp. One timestamp must be
    reused across every lifecycle record and the idempotency record for
    one accepted proposal.

### Step 4 constraints

-   Keep source-event and Evidence validators separate; they represent
    distinct ownership/reference domains.
-   Inject dependencies at the existing application boundary. Do not
    create a new application service/class; the public
    `apply_investigation_update()` remains in
    `investigation_updates.py`.
-   Keep transition algorithms in `investigation_transitions.py`.
-   Keep typed result/exception/ledger/idempotency contracts in
    `investigation_contracts.py`.
-   Do not implement Step 5 orchestration as part of Step 4.
-   Do not run tests until Step 6.
-   First inspect current signatures, types, factories, and call sites.
    Decide the smallest dependency contract needed; do not invent
    unnecessary abstractions.
-   Ensure ID generation can cover both entity IDs and lifecycle record
    IDs.
-   Ensure clock output is timezone-aware and normalized to UTC by the
    existing contract.
-   Keep dependency validation deterministic and test-double-friendly
    for Step 6.

### Recommended review sequence for Step 4

1.  Fetch current `investigation_updates.py`,
    `investigation_contracts.py`, `investigation_models.py`,
    `investigation_proposals.py`, and relevant factory/call sites.
2.  Search for existing validator protocols/interfaces, EvidenceStore
    APIs, event-store APIs, ID providers, and clock abstractions before
    introducing new ones.
3.  Define the narrow callable/protocol contracts for source-event
    validation and Evidence validation.
4.  Define how ID generation is injected and invoked for each created
    entity/ledger record.
5.  Define the clock dependency and timestamp normalization boundary.
6.  Review dependency ownership, error propagation, and API shape
    without implementing atomic application yet.
7.  Update the repository design report immediately when a new design
    decision is mutually agreed, per the user's standing rule.

## 11. Step 5 --- explicitly not yet authorized by sequence

Step 5 will later replace the current append-only behavior in
`investigation_updates.py` with deterministic atomic application. Its
accepted sequence is:

1.  Validate proposal structure.
2.  Compute canonical semantic fingerprint.
3.  Look up idempotency before revision comparison.
4.  Return exact original snapshot on matching replay; reject same
    ID/different fingerprint.
5.  Compare expected revision for new IDs.
6.  Validate source-event and Evidence references using Step 4
    dependencies.
7.  Build candidate without mutating original.
8.  Apply additions and transitions, deriving authoritative from-status
    values and injected IDs.
9.  Validate full final candidate and cross-entity invariants.
10. Increment revision exactly once.
11. Create lifecycle records with the same injected timestamp and
    resulting revision.
12. Capture accepted snapshot and idempotency record.
13. Return `InvestigationUpdateResult`.

The update boundary must not fabricate an Investigation creation record
for the pre-existing revision-0 aggregate.

Do not start this sequence until Step 4 is complete and reviewed.

## 12. Step 6 --- tests intentionally deferred

No tests were run during the Step 1--3 work recorded here. This is
intentional and matches the accepted plan.

Step 6 is the first agreed point for test migration and execution, after
Steps 1--5 are complete.

Expected coverage includes: - proposal validation and no-op rejection; -
all legal/illegal Question, Finding, and Investigation transitions; -
transition metadata applicability; - event and Evidence validator
invocation, success, and failure; - event/Evidence ownership failures; -
injected ID generation for entities and ledger records; - injected clock
and shared timestamp; - revision increment exactly once; - stale
revision conflict; - idempotency exact replay before revision check; -
same proposal ID with different fingerprint conflict; - original
accepted snapshot replay rather than latest aggregate; - lifecycle
creation and transition records; - one resulting revision for all
entries in a proposal; - Investigation initialization not fabricated as
update creation; - complete candidate cross-entity invariants; -
original aggregate non-mutation on every rejection path; - returned
result/snapshot consistency.

Be explicit about which tests were actually run by the user versus the
assistant. Do not claim tests passed without evidence.

## 13. Deferred scope --- do not pull into this slice

Explicitly deferred: - database-backed persistence and real transaction
implementation; - durable idempotency across process restarts; -
distributed or cross-store atomicity with EvidenceStore; - cross-process
concurrency coordination, locking, compare-and-swap; - live event
queues, workers, retries/delivery guarantees, batching, backpressure; -
runtime graph/Main Agent integration; - complex execution
planning/execution workflow and handoff semantics; - proposal-local
temporary IDs; - same-proposal creation-and-supersession; - new
application service/class; - duplicate transition matrices in
`investigation_contracts.py`.

The first implementation boundary is deterministic and in-memory only.
It should expose clean seams for later State Manager/persistence
integration without pretending to provide durability or distributed
safety.

## 14. Working rules and collaboration constraints

1.  **Do not edit source files in GitHub.** Provide exact manual patches
    for the user to apply.
2.  After the user says a patch is applied, fetch the actual current
    branch file and review the saved state. Never assume it was applied
    correctly.
3.  **Update the repository design report whenever a design decision is
    mutually agreed.** The user explicitly established this as a
    standing rule. Do not wait for a second reminder.
4.  Do not claim a report was updated until the GitHub update action
    succeeds and a commit is returned.
5.  Keep work incremental and reviewable. Do not skip agreed steps.
6.  Be a strict mentor: challenge unsupported assumptions, point out
    incorrect reasoning directly, and do not agree merely to be
    agreeable.
7.  Highlight important decisions and risks clearly.
8.  Do not run tests before Step 6 unless the user explicitly changes
    the plan.
9.  Do not reopen accepted decisions without a concrete source
    contradiction or explicit user request.
10. Do not introduce parallel Main Agent loops or redesign
    complex-execution handling in this task.

## 15. Immediate next-session checklist

-   [ ] Fetch current branch and confirm it is
    `domain-expansion/knowledge-and-self-improvement-design`.
-   [ ] Fetch current `investigation_updates.py`.
-   [ ] Fetch current `investigation_contracts.py` and confirm whether
    its SHA still matches `554a5f24dd31cba177dd6f8de06427bb963b53b5` or
    has advanced.
-   [ ] Fetch current `investigation_models.py` and
    `investigation_proposals.py`.
-   [ ] Inspect `investigation_factory.py`, `investigation_agent.py`,
    and all call sites of `apply_investigation_update()`.
-   [ ] Search existing event-store/EvidenceStore APIs and any
    established ID/clock/validator abstractions.
-   [ ] Begin Step 4 dependency contract design/implementation only.
-   [ ] Do not begin Step 5 until Step 4 review is complete.
-   [ ] Do not run tests until Step 6.
-   [ ] Update the repository design report immediately when a new
    design decision is agreed.

**Immediate objective: Step 4 --- inject the source-event validator,
Evidence validator, ID generator, and clock into the existing
application boundary, without implementing the atomic application yet.**

------------------------------------------------------------------------

## 16. Change log for this handoff

  --------------------------------------------------------------------------------------------
  Date                    Work                    Outcome
  ----------------------- ----------------------- --------------------------------------------
  25 Dec 2026             Accepted lifecycle      Recorded in report Section 19.22
                          transition and atomic   
                          proposal contract       

  Implementation sequence Step 1 defect           Complete and source-reviewed
                          correction              

  Implementation sequence Step 2 transition       Complete and source-reviewed
                          foundation              

  29 Dec 2026             Step 3 contract module  Recorded in Section 19.34
                          organization            

  29 Dec 2026             Typed lifecycle         Recorded in Section 19.35
                          transition payload      
                          decision                

  29 Dec 2026             Final contract source   Both corrections confirmed
                          review and two cleanup  
                          corrections             

  29 Dec 2026             Step 3 completion       Recorded in Section 19.37; report commit
                                                  `17e40f531bc1a1d764fbafa93c8954def81cd4e9`

  Next                    Step 4 dependency       Not started
                          injection               
  --------------------------------------------------------------------------------------------
