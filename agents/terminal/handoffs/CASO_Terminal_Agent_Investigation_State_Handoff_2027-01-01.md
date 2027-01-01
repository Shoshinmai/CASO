# CASO Terminal Agent — Investigation State and Decision Continuity
## Handoff for the next conversation

**Prepared:** 2027-01-01  
**Repository:** `Shoshinmai/CASO`  
**Branch:** `domain-expansion/knowledge-and-self-improvement-design`  
**Authoritative report:** `agents/terminal/investigation_state_and_decision_continuity_report.md`  
**Latest report commit:** `ea6b7fed510c24b121b3e5ab1c035f2699838e42`  
**Current stage:** Groups 1 and 2 complete and reviewed. Group 3 is next; Group 4 is pending.

---

## 1. Immediate continuation point

Continue with **Group 3 — Investigation node and LangGraph integration**.

Do not begin by writing patches. First fetch and inspect the exact current saved source and tests on the target branch, map the existing runtime flow, identify the current event/Evidence/application APIs and dependency wiring, then prepare a minimal source-grounded implementation plan.

The user expects careful review and manual patches, not direct source edits or speculative architecture expansion.

## 2. Project and collaboration context

- Terminal Agent is a subagent of CASO, not CASO itself.
- The main Agentic Loop is the LangGraph implementation.
- `agents/terminal/runtime_graph.py` is the graph source of truth.
- Do not treat a standalone runner as a second main execution path.
- The LangGraph loop intentionally isolates the simpler Agentic Loop from complex execution planning/execution. The separate complex-execution design is deferred; do not reopen it unless the user explicitly asks.
- Keep the current implementation invocation-scoped and within the agreed design.

### Working rules

1. Act as a strict mentor. Challenge unsupported assumptions and say directly when something is wrong.
2. Inspect actual saved source before proposing code.
3. **Never edit or commit source-code or test files directly in GitHub.** Give complete manual patches for the user to apply.
4. Do not provide diffs where complete replacements or exact insertion instructions are clearer.
5. Before each patch group, fetch exact current source and relevant tests from the target branch.
6. After the user applies a patch, fetch saved files and review the actual contents.
7. Do not mark a group complete from source review alone; require the user's test result.
8. Design-report changes can be committed directly when recording agreed decisions or implementation reviews.
9. Build the minimal working skeleton. Do not implement speculative future capabilities. Record useful future ideas as deferred work.
10. Avoid endless architecture growth and unrelated runtime changes.

## 3. Agreed runtime-integration decisions (1–12)

These decisions are the binding design baseline for Groups 3 and 4.

### 1 — Interpretation ownership
Extend the existing Investigation Agent with a separate event-interpretation operation. Initialization and interpretation have separate operations, prompts, and structured contracts. Investigation Agent proposes; it does not mutate authoritative state. Main Agent decides/executes; Investigation Agent interprets; deterministic application validates/applies through `apply_investigation_update()`. No separate interpreter agent.

### 2 — Trigger
Interpret after `CAPABILITY_ATTEMPT_ANALYZED`. Main-Agent decisions alone do not trigger interpretation. A related decision may be context for the analyzed result. Do not interpret after every event/decision. Batching and retries remain deferred.

### 3 — Graph placement
A dedicated Investigation node follows Tool Analyzer and precedes Main-Agent Decision. Tool Analyzer interprets capability results into observations/Evidence references; Investigation node interprets the analyzed result against the Investigation; Main-Agent Decision sees the updated state.

### 4 — Focused context
Supply current Investigation, the triggering analyzed event, related decision context when available, and referenced Evidence content when available. Do not dump full runtime state or unrelated memory.

### 5 — No update
Use distinct `NO_UPDATE`. Leave Investigation unchanged; do not call `apply_investigation_update()`, increment revision, or create lifecycle records.

### 6 — Outcome contract
One structured outcome model:
- `UPDATE_PROPOSED` requires an `InvestigationUpdateProposal`.
- `NO_UPDATE` must not contain a proposal.
- Both outcomes require a non-blank `reason`.
- Reuse existing `InvestigationUpdateProposal` unchanged.

### 7 — Provenance
Only events directly supporting proposed domain changes belong in proposal provenance. Decision events may be context but do not automatically become provenance.

### 8 — State ownership
Keep authoritative Investigation aggregate, lifecycle ledger, and idempotency registry directly in `TerminalState`. Keep runtime event stream separate from Investigation lifecycle ledger.

### 9 — Correlation
Use existing explicit `decision_id`. Do not add another correlation ID. Resolve related `AgentDecisionRecordedEvent` using the analyzed event's `decision_id`. `question_ids` is optional and is not currently populated by Main-Agent decisions; do not expand speculatively.

### 10 — Post-initialization failure
On interpretation or application failure, preserve the last accepted Investigation and ledger, record an appropriate runtime error/observation, and continue to Main-Agent Decision using the last accepted state. Capability result and Evidence remain independently retained. No automatic retry/recovery scheduling.

### 11 — Initial construction failure
If initial Investigation construction fails, fail invocation initialization cleanly. Main Agent must not start without an authoritative Investigation. Do not fabricate fallback Questions.

### 12 — Initial ledger
Initialize lifecycle ledger as empty. `INVESTIGATION_STARTED` remains in the separate runtime event stream. No synthetic initial lifecycle record.

## 4. Agreed implementation order and status

### Group 1 — TerminalState and initial Investigation construction
**Complete; saved source reviewed; user-reported tests pass.**

Delivered:
- `TerminalState` carries authoritative Investigation, invocation-scoped lifecycle ledger, and invocation-scoped idempotency registry.
- `task_initializer_node` is async and invokes `handle_investigation_started()`.
- Uses existing `DEFAULT_AGENTIC_LOOP_MODEL` shared with Main Agent.
- Keeps `INVESTIGATION_STARTED` in runtime event stream.
- Starts ledger and idempotency registry empty.
- Initialization failures propagate; no fallback Investigation.

Files reviewed:
- `agents/terminal/state.py`
- `agents/terminal/nodes/task_initializer.py`
- `agents/terminal/nodes/tests/test_task_initializer.py`

Tests reportedly cover success/initial values, failure propagation, and missing LangGraph thread ID. User reported all tests pass; assistant did not independently execute them. Review is documented in report Section 20.16.

### Group 2 — Investigation Agent event interpretation
**Complete; saved source reviewed; user-reported tests pass.**

Delivered:
- `InvestigationInterpretationInput`.
- `InvestigationInterpretationOutcome`.
- `UPDATE_PROPOSED` and `NO_UPDATE`.
- Conditional proposal validation.
- Required non-blank `reason`.
- Separate event-interpretation operation on existing Investigation Agent.
- Dedicated prompt receiving serialized focused context.
- Reuses `InvestigationUpdateProposal` unchanged.
- Initialization and interpretation remain separate.

Files reviewed:
- `agents/terminal/agentic_loop/investigator/investigation_interpretation.py`
- `agents/terminal/prompts/investigation_agent_prompt.py`
- `agents/terminal/agentic_loop/investigator/investigation_agent.py`
- `agents/terminal/agentic_loop/investigator/tests/test_investigation_interpretation.py`

Two review defects were corrected:
1. Prompt originally lacked `{context}`; now serialized input is inserted.
2. Outcome originally lacked the agreed `reason`; it is now required and whitespace-only values are rejected. Prompt and tests were updated.

Final review confirmed:
- Analyzed event must belong to supplied Investigation.
- Optional decision event must belong to same Investigation and match analyzed event `decision_id`.
- Evidence context entries are stripped; blank entries rejected.
- `UPDATE_PROPOSED` requires proposal; `NO_UPDATE` rejects proposal.
- Both outcomes require non-blank reason.
- LLM call requests `InvestigationInterpretationOutcome` as structured response.
- Unexpected response type is rejected.
- LLM errors propagate from the operation; Group 3 must contain failures and continue as agreed.

User reported tests pass; assistant did not independently execute them. Review and closure are recorded in report Sections 20.17 and 20.18. Section 20.15 status reflects Groups 1 and 2 complete.

## 5. Group 3 — Next work

**Inspect first. Do not write patches until current source is mapped.**

### Required source inspection

Fetch the current branch versions of:

1. `agents/terminal/runtime_graph.py`
2. Current `TerminalState` definition, types, and reducers.
3. Tool Analyzer node and tests.
4. Event stream storage, event publication, lookup, and validation utilities.
5. Existing EvidenceStore interface and relevant Evidence models.
6. `apply_investigation_update()` implementation and related contracts/result types.
7. Main-Agent Decision node and graph routing.
8. Relevant graph/node integration tests and fixtures.
9. Dependency construction/wiring points.

Do not assume paths or APIs from older snippets. Search the repository when necessary and fetch full relevant files.

### Agreed Group 3 scope

- Add pending analyzed-event identity to `TerminalState`.
- Tool Analyzer sets it only when publishing a new `CAPABILITY_ATTEMPT_ANALYZED`.
- Add dedicated Investigation node after Tool Analyzer and before Main-Agent Decision.
- Resolve triggering analyzed event and related decision by explicit IDs.
- Resolve referenced Evidence through existing EvidenceStore.
- Build focused `InvestigationInterpretationInput` with current Investigation, analyzed event, optional decision, and resolved Evidence content.
- Validate proposal source-event references against invocation event stream.
- Validate Evidence through existing deterministic application boundary.
- Apply proposals with `apply_investigation_update()` and state-owned idempotency registry.
- Publish accepted aggregate and lifecycle entries atomically at node boundary.
- On replay, preserve latest aggregate/ledger; do not roll state backward or duplicate entries.
- `NO_UPDATE` leaves Investigation, ledger, and registry unchanged.
- On post-initialization interpretation/application failure, preserve accepted Investigation and ledger, record appropriate runtime error/observation, and continue to Main-Agent Decision.
- Clear pending analyzed-event identity after handling so old events cannot be reinterpreted on later graph passes.

### Group 3 verification

Cover:
- Only newly pending analyzed event triggers interpretation.
- Triggering event lookup.
- Decision correlation by `decision_id`.
- Evidence resolution, including absent optional Evidence.
- Accepted update.
- `NO_UPDATE` leaves aggregate/ledger/registry unchanged.
- Invalid proposal source-event references.
- Application rejection/failure.
- Idempotent replay and preservation of latest accepted aggregate/ledger.
- Interpretation failure preserves state and continues.
- Routing Tool Analyzer → Investigation → Main-Agent Decision.
- Existing critic and terminal routes remain intact.

### Group 3 boundaries

Use existing event, EvidenceStore, application, and runtime error mechanisms where possible. Do not introduce:
- New Evidence repository.
- Second graph or alternate Agentic Loop.
- Durable checkpoint recovery.
- Cross-process/distributed idempotency.
- Automatic retry scheduling.
- Batching/multi-event orchestration.
- New correlation identifiers.
- Speculative Main-Agent Question ID population.
- Full runtime-state prompt dumps.
- Synthetic initial lifecycle records.

## 6. Group 4 — Later, not current scope

After Group 3 is implemented and verified:
- Extend Main-Agent context builder with bounded Investigation summary: objective, status, revision, Question/Finding content and status, relevant relationships.
- Do not expose complete lifecycle ledger or idempotency registry to Main Agent.
- Verify capability-result → Tool Analyzer → Investigation → Main-Agent Decision.
- Run focused and relevant integration tests.

Do not start Group 4 while Group 3 is incomplete.

## 7. Report and repository state

Repository: `Shoshinmai/CASO`  
Branch: `domain-expansion/knowledge-and-self-improvement-design`  
Report: `agents/terminal/investigation_state_and_decision_continuity_report.md`  
Latest report commit: `ea6b7fed510c24b121b3e5ab1c035f2699838e42`

The report contains:
- Decisions 1–12: Sections 20.1–20.14.
- Four-group implementation order: Section 20.15.
- Group 1 review: Section 20.16.
- Initial Group 2 review and mismatch: Section 20.17.
- Group 2 follow-up review and closure: Section 20.18.

Preserve prior report history. Append future review milestones; do not silently rewrite accepted decisions.

## 8. Immediate next-session checklist

- [ ] Read this handoff and report Sections 20.1–20.18.
- [ ] Confirm repository/branch.
- [ ] Fetch `runtime_graph.py`, `TerminalState`, Tool Analyzer, EvidenceStore, event APIs, `apply_investigation_update()`, Main-Agent Decision node, and relevant tests.
- [ ] Trace actual capability-result → Tool Analyzer → Investigation → Main-Agent Decision data flow.
- [ ] Identify exact pending-event semantics, event/Evidence lookup contracts, dependency wiring, and error/observation mechanisms.
- [ ] Present a source-grounded Group 3 integration map and only genuine unresolved design questions.
- [ ] After alignment, prepare minimal manual Group 3 patches and tests.

---

**Handoff status:** Groups 1 and 2 are complete and reviewed. Group 3 is the immediate next stage. Group 4 remains pending. The repository report is the authoritative detailed decision record.
