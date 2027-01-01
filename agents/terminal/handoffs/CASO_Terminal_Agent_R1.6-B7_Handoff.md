# CASO Terminal Agent --- R1.6-B7 Hand-off

**Prepared:** December 13, 2026\
**Repository:** `Shoshinmai/CASO`\
**Branch:** `domain-expansion/knowledge-and-self-improvement-design`\
**Design record:**
`agents/terminal/terminal_agent_prototype_3_design.md`\
**Latest report update:** `6ff12841a002174a9806163e857b7f717253aa44`

## 1. Purpose and instructions for the next chat

This document synchronizes a fresh conversation with the current
Terminal Agent project state. The next milestone is **R1.6-B7 ---
runtime indexing integration**.

The user has not yet authorized code edits or test execution for B7.
Begin by inspecting and explaining the current source flow and the
proposed integration boundary. Do not jump directly into implementation.

Treat current branch source and the latest design report as
authoritative for exact signatures and behavior. Distinguish
source-verified facts, report decisions, user-reported test results, and
recommendations/inferences. Verify file paths and signatures before
proposing patches.

## 2. Project identity and architecture

-   CASO is the larger project. **Terminal Agent is a subagent of CASO,
    not CASO itself.**
-   Implementation scope: `agents/terminal`.
-   Prototype 2's runtime/execution architecture is considered healthy.
    Do not redesign the runtime graph to solve output or representation
    issues.
-   Prototype 3 adds durable Evidence retention, processing, and
    retrieval around the existing runtime.
-   `EvidenceStore` is authoritative. Dense and lexical indexes are
    rebuildable projections.
-   `SearchDocumentBuilder` builds the common search representation.
-   `EvidenceIndexingCoordinator` coordinates dense and lexical indexing
    and records outcomes.
-   Indexing status is persisted separately from Evidence content.
-   B6 is historical indexing/backfill and recovery. B7 is live indexing
    in the normal capability flow.
-   R1.7 retrieval evaluation and R1.8 retrieval-trigger/orchestration
    policy are later, separate phases.

### Invariants to preserve

1.  Persisted Evidence must not be invalidated by indexing failure.
2.  Indexing is best-effort relative to successful capability execution.
3.  Dense and lexical indexing are attempted independently.
4.  Indexing or status-persistence failure must never turn a successful
    capability execution into a failure.
5.  Preserve the original capability result and
    `ToolExecutionOutcome.RETURNED`.
6.  Do not replace the capability result with an indexing report.
7.  Use the shared capability execution boundary; do not add separate
    graph-node and standalone integrations.
8.  Do not redesign the runtime graph.
9.  Do not add blanket automatic retrieval before every reasoning step.
10. Continue treating Evidence as authoritative and indexes as
    rebuildable projections.

## 3. R1.6 status --- B4 through B6 complete

### B4 --- Indexing coordinator

`EvidenceIndexingCoordinator`: - accepts already-persisted
`EvidenceRecord` objects and explicit thread/workspace scope; - builds
and validates `SearchDocument` projections; - classifies
empty/non-searchable projections as `SKIPPED` for both indexes; -
attempts dense and lexical indexing independently; - checks returned
document counts; - emits per-Evidence outcomes and separately records
status-persistence errors; - handles projection batch failures
explicitly; deterministic IDs/upserts make replay safe.

**B7 should use the coordinator.** Do not call dense and lexical
indexers independently from the runtime integration.

### B5 --- Durable projection status

SQLite stores independent dense and lexical status in
`evidence_indexing_status`, keyed by `(thread_id, evidence_id)`.

-   New Evidence and its initial pending status are inserted atomically.
-   Status values are validated; error strings are bounded to 2,000
    characters.
-   Missing status can be created for existing historical Evidence.
-   Status updates for nonexistent Evidence are rejected to prevent
    orphan rows.
-   B6 page reads use `LEFT JOIN`, retaining historical Evidence without
    a status row.
-   Dense and lexical statuses update independently.

### B6 --- Bounded resumable backfill

**B6.1 --- Monotonic sequence allocation** - Persisted `store_sequence`
on Evidence rows and a metadata counter. - Legacy rows get deterministic
sequence values ordered by `created_at`, `thread_id`, `evidence_id`. -
New allocation is serialized with `BEGIN IMMEDIATE`. - Upserting an
existing Evidence record preserves its sequence.

**B6.2 --- Bounded keyset pagination** - `EvidencePageItem` carries
sequence, EvidenceRecord, and optional indexing status. - `get_page()`
uses thread ID, exclusive `after_sequence`, optional inclusive
`through_sequence`, filters, and bounded limit. - Filtering, ordering,
and limiting happen in SQL. - Resource-ref filtering uses SQLite
`json_each`. - `MAX_EVIDENCE_PAGE_SIZE` is 500. - `LEFT JOIN` ensures
historical Evidence with no status row is still returned.

**B6.3 --- Thread enumeration/high-water** -
`list_thread_high_water_marks()` returns thread IDs and per-thread max
sequence. - SQLite captures these in one grouped query/snapshot. - Each
backfill has a fixed high-water boundary. Evidence arriving after it is
outside that run and must be handled by B7 live indexing or a separately
defined future backfill.

**B6.4 --- Durable checkpoints** - SQLite
`evidence_backfill_checkpoints`, keyed by thread ID. - Initialization is
idempotent and preserves an existing checkpoint. - High-water is
immutable; cursor cannot move backwards or beyond high-water. - Cannot
complete before cursor reaches high-water; completed state cannot
regress.

**B6.5 --- Resumable runner** - Processes threads and bounded pages
sequentially. - Resumes from durable per-thread cursor and original
high-water. - Cursor advances only after each submitted Evidence has
exactly one coordinator outcome, both projections are terminal
(`indexed` or `skipped`), and status persistence has no errors. - If
statuses partially persist but cursor save fails, replay is safe because
upserts are idempotent. - Empty page below high-water is an
inconsistency. - Per-thread failure does not block later threads. -
Skips records where both projections are terminal. - Enforces configured
page size against actual returned page size. - Requires the runner's
Evidence store and coordinator status store to be the same object and
support `update_indexing_status()`. SQLite is the durable runner store;
`InMemoryEvidenceStore` is not. - No distributed lease exists.
Operationally, run one backfill runner per workspace DB at a time.

### B4--B6 audit and tests

The user reported the focused Evidence/retrieval suite passing after
adding three B6.5 tests: - reject pages larger than configured page
size; - do not advance cursor when a projection fails; - retry after
transient indexing failure.

Other tests reportedly cover sequence migration/allocation, page
boundaries/filters/status joins, high-water capture, checkpoint
invariants, resume, thread isolation, status-persistence failure,
empty-page failure, terminal-status skipping, and same-store
enforcement.

**Validation qualification:** the audit did not independently run the
tests. The passing result is user-reported. Tests do not prove
production-scale behavior or full end-to-end behavior against configured
external embedding/vector services.

### Non-blocking audit notes

1.  `EvidenceBackfillRunner` is annotated against `EvidenceStore` but
    also needs `update_indexing_status()` at runtime. The protocol does
    not declare it; SQLite satisfies the requirement, InMemory does not.
    Future type-contract cleanup is possible.
2.  `EvidenceIndexingReport.successful` does not include
    `status_persistence_errors`. B6 checks them separately. **B7 must
    inspect them too**, while preserving capability success.
3.  Direct Evidence-based dense and lexical indexers have asymmetric
    empty-projection behavior. The coordinator centralizes `SKIPPED`;
    use it.
4.  InMemory store is not a durable backfill store.
5.  There is an unreachable return after `save_backfill_checkpoint()` in
    the in-memory store; minor cleanup only.
6.  Only one runner per workspace DB at a time.

The current design report records the source audit and B7 readiness in
**Section 84.31**.

## 4. Deferred future improvement --- keep out of B7

A **Future Improvements (Deferred)** section was added near the
beginning of the report. It records:

### F1 --- Projection-specific retry independent of backfill traversal

Current B6 behavior is conservative: if dense succeeds but lexical fails
for a page, the cursor does not advance. The page is replayed;
deterministic IDs/upserts make repeating the successful projection safe.

Potential future optimization: separate: - traversal progress (how far
backfill has visited); - projection completion (whether each Evidence
record's dense and lexical projections succeeded).

A future design could durably record per-projection outcomes, advance
traversal once outcomes are safely persisted, query for incomplete
projections independently of the cursor, and retry only the failed
projection. It must never advance if status persistence failed and the
result cannot be recovered.

Example: dense succeeds and lexical fails for Evidence 61--80. After
durable outcome persistence, cursor could advance to 80; a later retry
query would select only failed lexical work.

Trade-off: less repeated work on large backfills, but requires a
separate retry/discovery mechanism and more complex recovery semantics.

**Decision: deferred.** Do not change B6 or fold this optimization into
B7 unless the user explicitly reopens it.

## 5. R1.6-B7 --- next milestone

### Goal and accepted integration boundary

Integrate the existing coordinator into normal capability execution so
newly persisted Evidence is indexed during live agent operation.

The design report directs B7 to invoke the coordinator **immediately
after Evidence persistence inside `execute_selected_capability()`**, in
the shared capability execution operation.

The existing flow calls `retain_agentic_loop_evidence()` after a
returned capability result. Build on this shared boundary. Do not add
separate graph-node and standalone-runner integrations.

### Required behavior

For a successfully returned capability: 1. Preserve the original
capability result and `ToolExecutionOutcome.RETURNED`. 2. Persist
Evidence using the existing retention path. 3. After successful Evidence
persistence, pass persisted EvidenceRecords to
`EvidenceIndexingCoordinator` with correct explicit thread/workspace
scope. 4. Coordinator attempts dense and lexical projections
independently. 5. Inspect per-record outcomes and
`status_persistence_errors`. 6. Catch
indexing/coordinator/status-persistence exceptions at the B7 boundary.
7. Record indexing failure through an existing logging/telemetry
mechanism if available, without changing capability outcome. 8. Return
the original capability result unchanged. 9. Let coordinator classify
empty/non-searchable projections as `SKIPPED`. 10. Do not invent a
parallel Evidence persistence path or index records that were not
persisted.

### Source questions to resolve before coding

Inspect the current branch and answer: - What does
`execute_selected_capability()` return, and how is
`ToolExecutionOutcome` represented? - Does
`retain_agentic_loop_evidence()` return persisted records, IDs, a
report, or nothing? - Where do thread/workspace identifiers come from? -
Where is EvidenceStore constructed/injected? - Where are dense/lexical
indexers and coordinator constructed? Is there an existing composition
root/factory/DI boundary? - Should coordinator be injected into the
operation or created at an existing composition root? - What existing
logging/telemetry mechanism should record best-effort indexing
failures? - Are there sync/async constraints? - How do graph-driven and
standalone execution share this operation? Verify from source.

Do not guess these from memory.

### Suggested focused B7 tests (verify existing coverage first)

-   capability succeeds, Evidence persists, both projections succeed;
-   dense fails but lexical succeeds; capability still returns original
    success;
-   lexical fails but dense succeeds; capability still returns original
    success;
-   both projections fail; capability still returns original success;
-   status persistence reports an error or raises; capability still
    returns original success;
-   Evidence persistence fails or returns no persisted records; indexing
    is not invoked and existing capability semantics remain;
-   empty/non-searchable Evidence is classified `SKIPPED`;
-   exact original capability result and `RETURNED` outcome survive
    unchanged;
-   integration runs once at shared boundary, not once per graph node
    and again standalone;
-   coordinator receives persisted EvidenceRecords.

Use current test conventions and avoid duplicating existing coverage. Do
not claim production-backend end-to-end validation unless real
embedding/vector services are exercised.

## 6. Relevant source paths

Evidence: - `agents/terminal/evidence/models.py` -
`agents/terminal/evidence/store.py` -
`agents/terminal/evidence/sqlite_store.py`

Retrieval: - `agents/terminal/retrieval/contracts.py` -
`agents/terminal/retrieval/search_document.py` -
`agents/terminal/retrieval/indexing_coordinator.py` -
`agents/terminal/retrieval/backfill_runner.py` -
`agents/terminal/retrieval/dense_retriever/dense_indexer.py` -
`agents/terminal/retrieval/lexical_retriever/lexical_indexer.py` -
`agents/terminal/retrieval/lexical_retriever/lexical_sqlite.py`

B7 target: - `execute_selected_capability()` in the shared agentic-loop
operation; historically identified as
`agents/terminal/.../agentic_loop_operations.py` --- verify exact
current path/signature. - `retain_agentic_loop_evidence()` --- verify
exact definition and return contract. - Find existing tests for both
before designing new tests.

## 7. Design report / branch

-   Branch: `domain-expansion/knowledge-and-self-improvement-design`
-   Latest report commit: `6ff12841a002174a9806163e857b7f717253aa44`
-   Report: `agents/terminal/terminal_agent_prototype_3_design.md`
-   URL:
    https://github.com/Shoshinmai/CASO/blob/domain-expansion/knowledge-and-self-improvement-design/agents/terminal/terminal_agent_prototype_3_design.md
-   Latest update added the deferred Future Improvements section,
    recorded F1, and changed the immediate next step to B7.

## 8. Collaboration preferences

-   Explain why a design exists, not just what to do.
-   Be precise and source-grounded; identify assumptions and
    uncertainty.
-   Prefer incremental patches with exact file paths and locations.
-   Do not edit, commit, or run tests unless explicitly asked.
-   User often wants to understand architecture before implementation;
    use realistic examples.
-   Do not broaden scope or introduce unsolicited architecture changes.
-   Do not change runtime architecture to address output/presentation
    representation issues.
-   User previously said they own the old circular-import issue if it
    reappears; do not silently fix it unless asked.
-   Do not address the user by name unless asked.
-   Keep R1.7 and R1.8 separate from B7.

## 9. Recommended first steps in the new chat

1.  Confirm next milestone is R1.6-B7 and that no code changes are
    authorized yet.
2.  Fetch current branch report and read Section 84.31.
3.  Inspect current source for `execute_selected_capability()`,
    `retain_agentic_loop_evidence()`, result/outcome models, coordinator
    construction, and dependency wiring.
4.  Draw the actual current execution sequence from source.
5.  Explain the precise B7 insertion point and failure-isolation
    boundary.
6.  Identify missing return values/dependencies/contracts before
    suggesting patches.
7.  Ask for explicit authorization before editing or running tests.

**Caution:** This hand-off summarizes the known state as of December 13,
2026. Verify current branch content before implementation; do not assume
historical paths or signatures are exact.
