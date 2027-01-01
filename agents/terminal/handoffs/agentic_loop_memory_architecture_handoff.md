# CASO Terminal Agent — Agentic Loop Memory Architecture Hand-off

**Prepared:** December 15, 2026  
**Repository:** Shoshinmai/CASO  
**Branch:** domain-expansion/knowledge-and-self-improvement-design  
**Primary design report:** agents/terminal/investigation_state_and_decision_continuity_report.md  
**Primary report commit:** 69c02701a05fbd8fd5f671ec5dae1a5c1f48806e  
**Status:** Architecture discussion captured; detailed design not yet started; no runtime implementation authorized or performed.

---

## 1. Purpose of this hand-off

This hand-off carries the current Agentic Loop memory architecture discussion into a new conversation.

The immediate next activity is to derive the Agentic Loop's memory requirements from first principles and design its dedicated memory architecture. Do not begin by adapting existing TaskPlan memory classes or creating implementation models before the responsibilities and lifecycle are understood.

Use the current branch source and the linked investigation report as the source of truth. Distinguish:
- source-verified current behavior;
- explicit user architectural decisions;
- proposals that are not yet accepted;
- unresolved design questions.

Do not assume that a conceptual diagram implies separate databases, classes, services, or stores.

## 2. Project and execution-architecture context

- CASO is the larger project; Terminal Agent is a subagent of CASO.
- Implementation scope is under agents/terminal.
- The current intended execution architecture is the graph-based isolated Agentic Loop in runtime_graph.py.
- The isolated Agentic Loop was introduced to bypass the complex TaskPlan planning/execution workflow, not to replace LangGraph with a Python while-loop.
- The long-term direction is one execution path: the graph-based Agentic Loop.
- The separate standalone run_agentic_loop() Python while-loop runner is not the intended parallel execution architecture and is intended to be phased out as a separate runner.
- The complex TaskPlan workflow is deferred. The user has a different idea for that workflow to discuss later.
- TaskPlan-related nodes may remain registered in the graph; registration does not mean they are on the active Agentic Loop entry path.

Do not redesign the runtime graph merely to solve memory or output representation concerns. The memory design must fit the chosen graph-based Agentic Loop.

## 3. Explicit architectural decisions from the discussion

### 3.1 Dedicated Agentic Loop memory

The Agentic Loop must have its own memory architecture, designed around iterative goal-directed investigation, decision continuity, retained knowledge, and bounded decision context.

### 3.2 Exclude ActiveTaskMemory

The user explicitly decided that TaskPlan-oriented ActiveTaskMemory must not be included in the Agentic Loop memory architecture.

Rationale:
- ActiveTaskMemory was designed for the TaskPlan workflow.
- Reusing it would import TaskPlan-specific assumptions into a different execution model.
- Keeping it as a second representation alongside new Agentic Loop memory would create redundancy and synchronization obligations.

Scope:
- This decision excludes ActiveTaskMemory from the Agentic Loop architecture.
- It does not propose deleting or redesigning ActiveTaskMemory for the TaskPlan workflow.
- This is a target architecture decision. The current source still has ActiveTaskMemory coupling; that implementation has not yet been changed.

### 3.3 Do not assume four separate stores

The discussion identified four logical responsibilities as an initial decomposition. They are not approved as four separate databases, stores, services, or classes.

1. **Investigation State** — structured progress: what the investigation is trying to establish, what is established, unresolved, uncertain, blocked, or verified.
2. **Action History** — decisions and execution attempts: what was attempted, why, with which arguments, what happened, and the observations/evidence produced.
3. **Knowledge / Evidence** — discovered source-grounded information and provenance. This must build on the existing Prototype 3 Evidence Store and Retrieval architecture rather than create a competing evidence owner.
4. **Working Context** — a bounded, decision-specific projection assembled from relevant investigation progress, action history, and retrieved knowledge/evidence. It is derived context, not another source of truth.

These responsibilities are a starting point for requirements analysis, not a final schema.

## 4. Current source observations verified on this branch

The following files were inspected on the branch named above.

### 4.1 Active graph path

File: agents/terminal/runtime_graph.py

- The graph entry point is task_initializer.
- The active isolated path proceeds from task_initializer to agentic_loop_decision.
- The capability result path goes through agentic_loop_capability and agentic_loop_tool_analyzer, then returns to agentic_loop_decision.
- Critic consultation is part of the isolated loop path.
- TaskPlan/runtime nodes remain registered, but the TaskPlan runtime initialization and routing entry are commented out/bypassed for this isolated path.
- The module creates a MemorySaver, but active compilation is runtime_graph = builder.compile(). The compile call does not pass the checkpointer; the checkpointer-enabled compile remains commented.
- The terminal node ends the isolated graph path.

### 4.2 Task initialization and state

Files:
- agents/terminal/nodes/task_initializer.py
- agents/terminal/state.py

Current source behavior:
- task_initializer requires a LangGraph thread_id from config.
- It reuses an incoming thread_memory if present; otherwise it initializes ThreadMemory.
- It creates a fresh TaskContext.
- It resets task-scoped Agentic Loop observations, tool results, recent actions, counters, critic state, and result.
- It also initializes ActiveTaskMemory, ExecutionMemory, PersistentMemory, and EphemeralExecutionState.
- TerminalState still contains TaskPlan-oriented and legacy fields alongside Agentic Loop fields.

A future dedicated memory lifecycle must deliberately distinguish a new task from a continuation. The current initializer's reset behavior is not itself a complete task-continuation design.

### 4.3 Current decision context still has TaskPlan coupling

File: agents/terminal/agentic_loop/agentic_loop_context.py

The current context builder reads:
- active_memory and formats an Active Task Memory section;
- task_plan and formats a Current Task Plan section;
- execution_memory and formats a Recent Execution History section;
- agentic_loop_recent_actions;
- workspace and selected runtime fields.

It does not currently include thread_memory.

This is a current implementation observation, not an accepted future design. The future Agentic Loop context builder must not rely on ActiveTaskMemory. Whether any execution history or TaskPlan-derived fields should be removed, replaced, or represented differently must be decided explicitly rather than assuming all fields are interchangeable.

### 4.4 Current capability result and Evidence retention

Files:
- agents/terminal/agentic_loop/agentic_loop_operations.py
- agents/terminal/agentic_loop/evidence.py
- agents/terminal/evidence/sqlite_store.py

Current source behavior:
- The graph capability node calls the shared execute_selected_capability() operation.
- For returned capability results, that operation calls retain_agentic_loop_evidence().
- The Evidence builder creates an EvidenceRecord from the original capability result and ToolResultRecord metadata.
- The retention operation obtains a workspace-scoped SQLiteEvidenceStore through get_workspace_evidence_store(workspace_root) and persists the record for the thread.
- After persistence, the capability operation calls index_persisted_evidence() as a best-effort step.
- Indexing failure is logged and does not undo Evidence persistence or change a successful capability result.
- ArtifactStore remains a separate in-memory raw-result artifact mechanism.
- The Agentic Loop does not currently call the shared process_tool_result() / extract_evidence() pipeline. Its direct Evidence retention path is connected and should not be misdescribed as no Evidence retention.

Keep these distinct:
- EvidenceStore owns the persisted EvidenceRecord.
- Dense/lexical indexes are projections.
- ArtifactStore retains raw capability results separately.
- The relationship between the dedicated Agentic Loop Evidence processing path and the shared Runtime Processing Pipeline remains a design question.

### 4.5 Other decision-continuity findings to revalidate before implementation

The investigation report identifies:
- action/observation records do not yet form a full structured attempt ledger linking question, rationale, original arguments, execution outcome, and progress change;
- duplicate-action prevention is a safeguard, not a complete investigation-progress mechanism;
- critic advice has no explicit disposition record (followed, rejected, deferred, already addressed);
- the graph critic node updates inner consultation state but returns the top-level response counter unchanged;
- the inspected graph/standalone control paths lack an enforced overall decision budget;
- current checkpointer is not wired into active graph compilation.

These observations are captured in the report. Re-check source before writing patches because implementation may change.

## 5. Relationships to other subsystems

| Mechanism | Responsibility / boundary |
|---|---|
| Agentic Loop dedicated memory | Goal-scoped investigation progress, action continuity, and bounded next-decision context |
| Prototype 3 Evidence Store | Authoritative source-grounded EvidenceRecords and provenance |
| Retrieval/indexing | Searchable projections and relevant Evidence discovery; not authoritative action accounting |
| LangGraph checkpointer | Graph execution-state checkpointing/restoration; does not by itself define semantic investigation memory |
| Mem0, if evaluated later | Potential reusable semantic knowledge across tasks; not authoritative investigation progress, action-attempt accounting, or retry enforcement |
| TaskPlan ActiveTaskMemory | TaskPlan-oriented memory; explicitly excluded from Agentic Loop target architecture |

Do not make Mem0 a prerequisite for the first Agentic Loop memory design. Its potential role is optional and later, after ownership and retention boundaries are clear.

## 6. Design principles to preserve

1. **No duplicate Evidence owner.** Investigation State and Action History should reference Evidence IDs, artifacts, and observations rather than copy full source payloads.
2. **Preserve provenance and uncertainty.** Compression must not turn hypotheses into facts or discard the source of a conclusion.
3. **Progress is not execution success.** A successful capability call does not prove the investigation question or overall goal is verified.
4. **Incomplete evidence is not negative evidence.** An incomplete search must not establish absence.
5. **Deterministic controls remain deterministic.** Attempt counters, retry eligibility, action identity, and decision budgets must not depend solely on prompt instructions.
6. **Semantic interpretation remains evidence-grounded.** LLM-assisted question/progress interpretation must reference retained observations/evidence and have defined validation/authority.
7. **Working Context is a projection.** It is bounded for the next decision, inspectable, and reconstructable from authoritative information; it must not independently contradict that information.
8. **Do not introduce architecture bypasses.** Capability execution produces results; authoritative updates occur through explicit processing/reconciliation boundaries.
9. **Optimize understanding per context token.** The context should contain the most decision-relevant state, not all retained information.
10. **Keep lifetimes and scopes distinct.** Current-action scratch information, task/investigation state, thread continuity, workspace evidence, and reusable cross-task knowledge are not automatically the same memory.

## 7. Unresolved design questions

These should guide the next design discussion. Do not answer them by inheriting existing class fields.

### Scope and lifecycle
- Is Investigation State scoped to one task, one graph thread, or a task within a longer-lived thread?
- What defines a new investigation versus a continuation?
- What happens when the user changes the goal, narrows it, or introduces a related follow-up?
- How should a completed or abandoned investigation be closed and later resumed?

### Authoritative records
- What is the minimal authoritative Investigation State model?
- Is Action History a separate record collection, an append-only event log, or a structured part of Investigation State?
- Which details must be retained exactly (for example, original arguments and rationale) and which can be linked to existing ToolResultRecord/ObservationRecord data?
- How should critic advice and its disposition be linked to decisions and attempts?

### Updating and validation
- Which updates are deterministic?
- Which updates may be proposed by an LLM?
- How are proposed question-status or progress updates checked against Evidence and uncertainty?
- How are contradictions, superseded conclusions, and new evidence handled?

### Working Context
- How is relevant state selected for each decision?
- What is the token/size budget?
- How are relevant Evidence records retrieved?
- How does the system explain why a memory item was included?
- What minimum context is required to avoid repeating failed or already-sufficient work?

### Persistence and recovery
- What belongs in LangGraph checkpoint state versus durable memory persistence?
- Should memory be recoverable when a process restarts or a graph thread is resumed elsewhere?
- What is the authoritative store and transaction/update boundary?
- How are IDs and references preserved across task continuation?

### Runtime integration
- Where should an attempt be created, finalized, and reconciled?
- How does the design work through the one graph-based execution path?
- Which current ActiveTaskMemory/TaskPlan context dependencies must be removed or replaced?
- What is the intended relationship between existing Observations, ToolResultRecords, ArtifactStore, EvidenceStore, and the new memory records?

## 8. Recommended next activity

Start with a requirements and lifecycle design for the Agentic Loop, not implementation.

A productive sequence:

1. Define what the Agentic Loop must remember to make progressively better decisions toward a goal.
2. Establish memory scopes and lifetimes (action, investigation/task, thread, workspace, reusable cross-task).
3. Define the authoritative information and event/record relationships.
4. Define how capability results become observations, Evidence references, Action History entries, and investigation-progress updates.
5. Define how Working Context is built for one decision and how its selection is grounded/explained.
6. Define persistence and restoration responsibilities alongside LangGraph checkpointing.
7. Map the design to the current graph source and identify the exact decoupling required from ActiveTaskMemory.
8. Only after agreement, define schemas and implementation stages.

Do not jump straight to four stores or four model classes. The design should determine the minimum structure needed.

## 9. Report and hand-off links

- Investigation report: agents/terminal/investigation_state_and_decision_continuity_report.md
- This hand-off: agents/terminal/agentic_loop_memory_architecture_handoff.md
- Branch: domain-expansion/knowledge-and-self-improvement-design
- Repository: Shoshinmai/CASO

The investigation report was amended to:
- clarify the dedicated Agentic Loop memory architecture;
- explicitly exclude TaskPlan-oriented ActiveTaskMemory from that architecture;
- distinguish the current implementation from the target architecture;
- correct the older Evidence-retention description using current source;
- record that current Evidence retention uses workspace-scoped SQLite and then best-effort indexing;
- preserve the separation between Evidence retention and the still-distinct shared Runtime Processing Pipeline.

## 10. Work completed in this session

- Updated the investigation report and committed the documentation changes to the branch.
- Rechecked current graph, state, initializer, Agentic Loop context, capability operation, Evidence retention, and SQLite Evidence store source.
- Prepared this hand-off document.
- No runtime code changed.
- No tests were run.
- No implementation work was authorized or started.

**Next conversation should begin with Section 7 and Section 8 of this hand-off.**
