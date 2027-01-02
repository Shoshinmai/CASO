# Investigation State and Decision Continuity
## A lifecycle analysis of the Terminal Agent's decision-making and information retention

**Project:** CASO — Terminal Agent  
**Branch reviewed:** `domain-expansion/knowledge-and-self-improvement-design`  
**Report type:** Architectural diagnosis and design proposal  
**Status:** Investigation/Question/Finding domain-model slice, transition/proposal foundation, application contracts, dependency injection, deterministic in-memory atomic application, and focused test migration/verification are complete. See Sections 19.25–19.26 and 19.39–19.41.

---

## 1. Executive Summary

The Terminal Agent currently has mechanisms for executing capabilities, recording observations, retaining artifacts, consulting a critic, and preventing certain repeated actions. Prototype 3 introduces a more structured information system for extracting, retaining, and retrieving evidence.

However, these mechanisms do not yet form a continuous lifecycle.

The agent can retain information about what happened without consistently preserving the structured progress of the investigation that produced that information. As a result, previously acquired information does not always constrain or improve subsequent decisions.

This problem appeared in two different agent runs:

- A code-intelligence investigation completed successfully but required repeated discovery and retrieval. Previously established information was not consistently represented as accumulated investigation progress.
- A Steam-games discovery run encountered repeated requests, duplicate blocks, incomplete-search interpretation problems, and weak adaptation to critic feedback. It eventually found useful information, but its final status and completion semantics did not establish that the entire objective had been satisfied.

The code inspection confirms several implementation gaps:

1. The active agentic-loop path retains returned capability results through a dedicated Evidence construction and persistence path. It still does not call the shared `process_tool_result()` / `extract_evidence()` pipeline.
2. The standalone runner maintains recent action history locally but does not populate the state field consumed by the context builder.
3. Existing observation and tool-result records do not constitute a complete structured attempt history.
4. Duplicate-action prevention does not guarantee meaningful investigation progress.
5. Critic advice is retained, but its disposition and influence on subsequent decisions are not explicitly recorded.
6. The graph critic node does not increment its top-level response counter.
7. There is no application-level overall decision budget in the inspected standalone or graph control paths.
8. The graph defines a `MemorySaver`, but the active graph compilation does not wire it in.

The central diagnosis is:

> The system records observations and execution events, but does not consistently maintain an explicit representation of what the investigation is trying to establish, what has already been established, what has been attempted, and how those attempts should constrain the next decision.

This report proposes adding a distinct **Investigation State / Decision Continuity** responsibility to the Agentic Loop architecture. A later discussion clarified that this must be part of a dedicated Agentic Loop memory architecture, not an adaptation of TaskPlan-oriented `ActiveTaskMemory`.

This is an extension to Prototype 3, not a replacement for its Evidence and Retrieval architecture.

No implementation changes are proposed or performed by this report.

---

## 2. Scope and Investigation Method

The investigation followed five lifecycle boundaries:

1. Trace how a capability result becomes an observation and how the Agentic Loop and shared Runtime Processing Pipeline retain/process Evidence.
2. Trace how observations and action history reach the next main-agent decision in standalone and graph execution paths.
3. Trace how duplicate blocks and failures affect subsequent decisions.
4. Trace how critic feedback is persisted, presented, and accounted for.
5. Establish where deterministic retry constraints and overall decision limits belong.

The review focused on the current agentic-loop implementation, its state and observation models, result processing, evidence storage, retrieval contracts, and graph construction.

The relevant files included:

- `agents/terminal/agentic_loop/agentic_loop_runner.py`
- `agents/terminal/agentic_loop/agentic_loop_nodes.py`
- `agents/terminal/agentic_loop/agentic_loop_operations.py`
- `agents/terminal/agentic_loop/agentic_loop_context.py`
- `agents/terminal/agentic_loop/agentic_loop_models.py`
- `agents/terminal/agentic_loop/agentic_loop_critic_models.py`
- `agents/terminal/observer/agentic_loop_observation_models.py`
- `agents/terminal/runtime_graph.py`
- `agents/terminal/result_processing/processor.py`
- `agents/terminal/result_processing/evidence/extractor.py`
- `agents/terminal/evidence/store.py`
- `agents/terminal/evidence/models.py`
- `agents/terminal/retrieval/contracts.py`
- `agents/terminal/retrieval/dense_lancedb.py`
- `agents/terminal/memory/artifact_store.py`

Two run reports were also considered:

- `TIA_code_intelligence_run_problem_report.md`
- `TIA_deferred_agent_run_analysis.md`

### Evidence classification

This report distinguishes:

- **Confirmed:** Directly established by the inspected code or report.
- **Inferred impact:** A reasonable consequence of the confirmed implementation, but not itself proven as the cause of a particular run symptom.
- **Unknown:** Requires further runtime evidence, historical version comparison, or testing.

This distinction is important. The run reports identify symptoms and possible causes; they do not independently prove every underlying implementation cause.

---

## 3. Capability Result to Observation: Evidence Processing and Retention Paths

### 3.1 Active agentic-loop execution path

The active agentic-loop path processes capability results through the following sequence:

```text
Capability invocation
        |
        v
execute_selected_capability()
        |
        +--> Save raw result to ArtifactStore
        |
        +--> Create ToolResultRecord
        |
        +--> Create provisional ObservationRecord
                    |
                    v
          analyze_capability_result()
                    |
                    v
          Final ObservationRecord
                    |
                    v
          Next main-agent decision
```

In the graph path, this work is divided between:

- `agentic_loop_capability_node()`
- `agentic_loop_tool_analyzer_node()`

The standalone runner performs the corresponding operations directly.

The result is represented through `ToolResultRecord` and `ObservationRecord`.

### 3.2 Prototype 3 result-processing path

Separately, Prototype 3 has a result-processing pipeline:

```text
Raw tool result
        |
        v
normalize_result()
        |
        v
Artifact decision
        |
        v
Formatted observation
        |
        v
Memory condensation
        |
        v
extract_evidence()
        |
        v
RuntimeProcessingResult
        |
        +--> normalized_result
        +--> artifact_decision
        +--> memory_update
        +--> formatted_observation
        +--> evidence[]
```

`process_tool_result()` returns the extracted EvidenceRecord objects in `RuntimeProcessingResult`.

The processor is intentionally non-mutating. It does not itself write those records to EvidenceStore.

### 3.3 Historical integration finding (superseded by current source)

**Status note:** The following analysis captures the source state at the time of the original investigation. It is not the current Evidence-retention status. See Section 17.8 for the current source-verified path.

The active agentic-loop execution path does not call:

- `process_tool_result()`
- `extract_evidence()`

It also does not write its results into the current EvidenceStore.

Therefore, the existence of Prototype 3's evidence extractor does not mean that active agentic-loop executions are retained through that evidence pipeline.

There are two separate missing connections:

1. The active agentic loop does not use the Prototype 3 evidence-processing path.
2. The processing path returns evidence but requires a caller to persist it.

This is an integration gap between the runtime and the information system.

### 3.4 Historical persistence qualification (superseded for the active Agentic Loop Evidence path)

**Status note:** The following text describes the earlier persistence implementation. The current Agentic Loop path uses a workspace-scoped SQLite EvidenceStore, as documented in Section 17.8.

The current `InMemoryEvidenceStore` is process-local.

The current `ArtifactStore` is also an in-memory dictionary.

The LanceDB dense index provides persistent local index storage, but the Prototype 3 design identifies EvidenceStore as the authoritative owner of evidence.

Consequently, the current in-memory EvidenceStore does not provide durable authoritative evidence records across process restarts.

The eventual evidence-resolution path must ensure that a retrieved index hit can resolve to its authoritative EvidenceRecord after a process restart.

This is a separate persistence concern and should not be confused with the investigation-continuity problem.

---

## 4. Observation and Action History: The Next Decision Context

The standalone runner and graph path do not propagate action history in exactly the same way.

### 4.1 Standalone runner

The standalone runner maintains a local list:

```python
recent_actions: list[str] = []
```

It updates this list after capability executions, duplicate blocks, and critic consultations.

However, the context builder reads the state field:

```python
state.get("agentic_loop_recent_actions")
```

The standalone runner does not copy its local `recent_actions` list into this state field before calling the next decision.

**Confirmed finding:** The standalone runner maintains action summaries, but the dedicated recent-actions context field is not populated from that local list.

Observations are still passed into the next decision. Some action information is therefore available through chronological observation content.

The problem is that the intended structured recent-actions section is missing from the standalone decision context.

### 4.2 Graph path

The graph path uses state fields for observations and recent actions.

The capability node appends action summaries and observations. The analyzer node replaces the provisional observation with its analyzed version. The decision node then passes the state and observations to `decide_next_action()`.

The context builder reads the recent-action state field.

The graph path therefore propagates recent-action summaries through the intended context mechanism.

### 4.3 Existing records do not form a complete attempt ledger

`ToolResultRecord` contains:

- sequence,
- tool name,
- action signature,
- outcome,
- completeness,
- storage status,
- artifact reference or storage error,
- error information.

`ObservationRecord` contains:

- sequence,
- source,
- source name,
- action signature,
- observation content,
- related tool-result sequence,
- truncation information,
- artifact reference.

These are useful execution and observation records.

However, they do not preserve a complete structured account of the original request and its decision context.

In particular, the action signature is a hash of the capability name and arguments. It can identify a repeated request, but it cannot reconstruct the original arguments.

The records also do not provide a structured relationship between:

- the question being investigated,
- the reason for selecting an action,
- the action's execution result,
- the evidence produced,
- the change in investigation progress.

### 4.4 Inferred impact

The model can receive chronological observations without receiving a clear representation of accumulated progress.

This encourages rediscovery and repeated reasoning over earlier results.

The issue is not necessarily that the agent has no memory. It is that retained information is not consistently transformed into a decision-relevant state.

---

## 5. Duplicate Blocks and Failure Handling

The current implementation includes `should_block_repeated_action()`.

It uses:

- capability name,
- a stable signature derived from sorted arguments,
- previous observations with matching signatures,
- failure markers in prior observation content,
- retry-related language in the new rationale.

Its broad behavior is:

| Situation | Current behavior |
|---|---|
| First execution | Allowed |
| Repeated identical request without retry justification | Blocked |
| One justified retry after a recognized failure | Allowed |
| Further identical repetition | Blocked |
| Repetition after apparent success | Blocked |

This is a useful deterministic safeguard.

It should be preserved and improved rather than replaced with an LLM-only mechanism.

### 5.1 Limitations

**Failure detection is text-based.**

The implementation searches observation text for failure markers such as `timeout`, `exception`, `failed`, and `"success": false`.

It does not rely on a complete structured execution outcome to determine retry eligibility.

**Retry justification is weakly defined.**

The guard looks for retry-related language in the rationale. It does not establish that the retry addresses the previous failure or changes the execution approach meaningfully.

**Blocking does not establish progress.**

A blocked action creates another observation, but it does not update a structured question-level progress record.

The next decision may know that the request was blocked without knowing which investigation question remains unresolved or which alternative approach is appropriate.

### 5.2 Core distinction

> Duplicate prevention is not the same as decision continuity.

The duplicate guard prevents certain repeated executions. It does not ensure that the agent learns from previous attempts or converges toward an answer.

---

## 6. Critic Feedback: Persistence, Presentation, and Disposition

The critic is advisory. The main agent remains responsible for deciding what to do with its recommendations.

### 6.1 Existing critic state

`CriticConsultationState` stores:

- consultation status,
- response count,
- dialogue summary,
- recent exchange,
- last advice.

The critic request can include:

- goal,
- question,
- relevant observations,
- recent actions,
- proposed approach,
- dialogue context.

The critic response includes advice, uncertainty, and a follow-up question.

The advice is rendered into feedback for the main-agent decision.

### 6.2 Standalone runner

The standalone runner updates its local critic state and feedback after a response.

It also increments its top-level response counter when a response is received.

### 6.3 Graph path counter discrepancy

The graph critic node stores the updated critic state, but returns the existing top-level response counter unchanged.

The relevant behavior is equivalent to:

```python
"agentic_loop_critic_responses_received": state.get(
    "agentic_loop_critic_responses_received", 0
),
```

The inner consultation state's response count can therefore increase while the top-level graph counter remains unchanged.

**Confirmed finding:** The graph node does not increment this top-level counter.

**Unknown:** Whether this exactly explains the zero response count in the Steam run. That requires verifying the code version used for that run and its runtime state.

### 6.4 Missing advice disposition

The current system records what the critic recommended.

It does not explicitly record whether the main agent:

- followed the recommendation,
- rejected it,
- deferred it,
- had already attempted it,
- selected a subsequent action because of it.

This makes it difficult to determine whether critic feedback actually changed the investigation.

The design should preserve the relationship between critic advice and the subsequent decision.

---

## 7. Decision Limits and Runtime Persistence

### 7.1 Retry limits

Retry eligibility should be enforced deterministically at the execution/control boundary.

The main agent can propose an action and provide its rationale. The runtime should determine whether the action is permitted based on structured attempt history and retry policy.

The existing duplicate guard is a starting point.

### 7.2 Overall decision budget

The standalone runner documents an unbounded loop until a terminal action or execution failure.

The graph increments `agentic_loop_decisions_made`, but the inspected decision and routing path does not enforce an overall decision budget.

This creates a distinction between counting decisions and limiting them.

A counter alone does not prevent an unbounded loop.

### 7.3 Graph checkpointer

`runtime_graph.py` defines a `MemorySaver`, but the active graph compilation uses:

```python
runtime_graph = builder.compile()
```

The compile call does not pass the defined checkpointer.

Thus, this module's active graph construction does not wire in that `MemorySaver`.

An external deployment platform could provide additional checkpointing, but that is not established by this module.

### 7.4 Responsibility boundaries

| Responsibility | Appropriate owner |
|---|---|
| Decision budget configuration | Runtime/orchestration policy |
| Decision and attempt counters | Structured loop state |
| Retry eligibility | Deterministic execution/control policy |
| Question progress | Investigation State |
| Evidence interpretation | Information/evidence processing |
| Relevant evidence retrieval | Retrieval subsystem |
| Prompt context construction | Decision Context Builder |
| Choosing the next investigative action | Main agent |

Neither the EvidenceStore nor semantic retriever should enforce overall decision budgets.

---

## 8. Shared Root Causes and Independent Issues

Not every problem identified in the run reports should be solved by adding Investigation State.

| Finding | Root cause category | Relationship to Investigation State |
|---|---|---|
| Repeated discovery and rediscovery | Missing structured investigation progress | Directly addressed |
| Standalone recent-action context omission | Runner/context integration mismatch | Requires a runner fix |
| Agentic-loop Evidence retention | Dedicated persistence path now writes Evidence to the workspace-scoped SQLite EvidenceStore; shared result-processing pipeline remains separate | Evidence persistence is connected; pipeline alignment is a separate question |
| Processor does not persist emitted evidence | Persistence/integration gap | Requires a store write path |
| Duplicate blocks without meaningful progress | Missing structured attempt and question state | Directly addressed |
| Critic advice not visibly acted upon | Missing advice disposition | Directly addressed |
| Graph critic counter remains unchanged | Counter implementation bug | Requires a code fix |
| No application-level decision budget | Missing orchestration policy | Requires deterministic enforcement |
| Incomplete searches treated as negative evidence | Evidence interpretation and coverage semantics | Partly addressed by explicit completeness state |
| Incorrect timestamp conversions | Normalization/derived-fact correctness | Independent |
| Manifest `StateFlags` interpretation | Domain-specific normalization | Independent |
| Malformed structured output | Output parsing and repair diagnostics | Independent |
| Execution termination treated as objective completion | Completion-gate integration | Independent |

The new subsystem must not become a catch-all for analyzer, normalization, validation, or output-layer defects.

Its responsibility is to connect the information those components produce to the progress and constraints of the investigation.

---

## 9. Proposed Design: Investigation State / Decision Continuity

### 9.1 Purpose

Add a distinct responsibility to the Terminal Agent information architecture:

**Investigation State / Decision Continuity**

Its purpose is to maintain a structured, evolving representation of the investigation across decisions.

It should answer:

- What questions are we trying to establish?
- What has already been established?
- What remains uncertain?
- What actions have been attempted?
- What happened during those attempts?
- Which constraints should affect the next decision?
- What advice was received, and how was it handled?

This state should be larger and richer than the prompt context.

The Decision Context Builder should create a bounded projection of it for the main agent.

### 9.2 Conceptual architecture

```text
                    Agent Control Loop
                            |
                            v
             Investigation State / Decision
                       Continuity
                            |
                +-----------+-----------+
                |                       |
                v                       v
          Information System      Execution Runtime
                |                       |
                |                       |
          Evidence and             Capabilities
          Retrieval                and Results
                |                       |
                +-----------+-----------+
                            |
                            v
                Decision Context Builder
                            |
                            v
                    Main Agent
                            |
                            v
                    Next Decision
```

The Information System and Execution Runtime remain separate domains.

Investigation State connects their outputs into a coherent representation of progress.

### 9.3 Conceptual records

The initial design should define four conceptual records.

They do not all need to become persistent database models immediately.

#### A. InvestigationQuestion

Represents an information need or question that the investigation is trying to resolve.

Suggested information:

- question identifier,
- question description,
- current status,
- supporting evidence references,
- contradicting evidence references,
- remaining uncertainties,
- related attempts.

Initial statuses:

- `UNRESOLVED`
- `PARTIALLY_ESTABLISHED`
- `ESTABLISHED`
- `VERIFIED`
- `BLOCKED`

The distinction between `ESTABLISHED` and `VERIFIED` matters.

A finding can be supported by available evidence without having passed the required verification standard.

#### B. ActionAttempt

Represents one attempt to advance an investigation question.

Suggested information:

- attempt identifier,
- related question identifiers,
- capability name,
- original arguments,
- action signature,
- rationale,
- execution outcome,
- completeness,
- failure or block reason,
- observation references,
- artifact references,
- evidence references.

This record should link to existing observations, artifacts, and evidence rather than duplicating their full content.

#### C. DecisionConstraint

Represents a constraint that should affect subsequent action selection.

Examples:

- Do not repeat an identical blocked request without a changed approach.
- A failed attempt requires a different strategy or a justified retry.
- An incomplete search cannot establish that a resource does not exist.
- A question cannot be marked verified without its required evidence.
- Stop selecting actions when the decision budget is exhausted.

Some constraints are deterministic runtime rules. Others may be informational constraints presented to the main agent.

The distinction must be explicit.

#### D. AdviceDisposition

Represents what happened to a critic recommendation.

Suggested information:

- advice identifier,
- critic recommendation,
- uncertainty,
- related question,
- disposition,
- reason for disposition,
- subsequent action reference.

Initial dispositions:

- `FOLLOWED`
- `REJECTED`
- `DEFERRED`
- `ALREADY_ADDRESSED`

This makes the relationship between critic advice and subsequent action observable.

### 9.4 Relationships

The conceptual relationships are:

```text
Investigation
    |
    +--> InvestigationQuestion
    |          |
    |          +--> ActionAttempt
    |          |       |
    |          |       +--> Observation
    |          |       +--> Artifact
    |          |       +--> Evidence
    |          |
    |          +--> Supporting Evidence
    |          +--> Contradicting Evidence
    |
    +--> DecisionConstraint
    |
    +--> AdviceDisposition
                |
                +--> Subsequent ActionAttempt
```

Evidence remains an independent information domain.

Investigation State references evidence; it does not become the owner of evidence.

---

## 10. Proposed Lifecycle

The following lifecycle should guide the eventual implementation.

### Step 1: Establish investigation questions

The system identifies the questions or information needs implied by the user's goal.

These questions become the units of investigation progress.

### Step 2: Build decision context

The Decision Context Builder combines:

- current investigation questions and statuses,
- relevant evidence,
- previous attempts,
- execution constraints,
- unresolved uncertainties,
- critic advice and its disposition.

It produces a bounded context for the main agent.

### Step 3: Select an action

The main agent chooses an action and provides a rationale.

The action should be linked to one or more investigation questions where applicable.

### Step 4: Enforce deterministic constraints

Before execution, the runtime checks:

- duplicate-action constraints,
- retry eligibility,
- capability restrictions,
- decision budget,
- other execution policies.

The LLM proposes actions; deterministic code enforces these boundaries.

### Step 5: Execute and record the attempt

The runtime executes the capability and records the structured attempt.

The record should preserve the original request and rationale, not only a hash.

### Step 6: Process the result

The result-processing pipeline produces:

- normalized execution outcome,
- observation,
- artifact information,
- extracted evidence,
- completeness information.

The active Agentic Loop already retains Evidence through its dedicated persistence path (Section 17.8). Whether its result processing should be aligned with this shared pipeline remains an open integration-design question.

### Step 7: Update investigation progress

Investigation State is updated using the attempt outcome and its linked observations and evidence.

A failed or incomplete action must not automatically establish the target question.

A successful execution must not automatically mean the objective has been verified.

### Step 8: Record critic disposition

If the critic provides advice, the system records how the main agent handles it and links the disposition to the subsequent action where appropriate.

### Step 9: Build the next decision context

The context builder projects the updated investigation state and relevant evidence into the next main-agent decision.

The process repeats until a valid terminal condition or deterministic runtime limit is reached.

---

## 11. Deterministic Control Versus LLM Reasoning

A key design rule is that the new subsystem must not turn every responsibility into an LLM call.

| Responsibility | Deterministic or LLM? | Reason |
|---|---|---|
| Action signature calculation | Deterministic | Stable identity |
| Attempt recording | Deterministic | Reliable history |
| Decision counter | Deterministic | Runtime accounting |
| Decision budget enforcement | Deterministic | Bounded execution |
| Retry eligibility | Deterministic | Execution safety |
| Evidence extraction | Primarily deterministic initially | Preserve source-grounded information |
| Question identification | LLM-assisted where necessary | Semantic interpretation of user goals |
| Question progress interpretation | LLM-assisted with evidence references and validation | Requires semantic assessment |
| Evidence retrieval | Retrieval subsystem | Search and filtering |
| Advice disposition | Main-agent decision, then structured recording | The main agent chooses whether to follow advice |
| Final verification | Explicit verification policy, with deterministic checks where possible | Avoid equating execution termination with objective completion |

The semantic model should not be responsible for enforcing retry limits or loop budgets.

Likewise, deterministic code should not pretend to understand whether a complex investigative question has been semantically established merely because a tool returned successfully.

---

## 12. Relationship to Prototype 3

The original Prototype 3 premise remains correct:

> The model's context should be a projection of a larger information system.

The proposed extension is that this larger system must preserve both:

1. **What the agent discovered** — evidence, facts, resources, artifacts, and relationships.
2. **How the investigation progressed** — questions, attempts, outcomes, constraints, and advice dispositions.

The responsibilities remain distinct:

| Existing Prototype 3 responsibility | Proposed treatment |
|---|---|
| EvidenceRecord | Preserve |
| EvidenceStore | Preserve |
| SearchDocument | Preserve |
| DenseIndex | Preserve |
| EvidenceRetriever | Preserve |
| Repository/workspace isolation | Preserve |
| Thread-level retrieval filtering | Preserve |
| Agentic Loop Evidence retention | Already connected through a dedicated direct-retention path; alignment with the shared `process_tool_result()` / `extract_evidence()` pipeline remains a separate design question |
| Decision Context Builder | Extend to project Investigation State |
| Investigation State | Add as a new responsibility |
| Self-improvement / global Agent Knowledge | Keep separate and deferred |

Investigation State should not be implemented as another semantic index.

It contains structured operational state that must be directly accessible and updated deterministically where appropriate.

Semantic retrieval remains appropriate for discovering relevant evidence, not for enforcing execution constraints or reconstructing exact attempt counts.

---

## 13. Existing R1.3-C Gate Is Unchanged

The current Prototype 3 design document marks R1.3-C as **IN PROGRESS**.

Its existing completion requirements remain:

1. Declare and pin the selected LanceDB dependency in `agents/terminal/requirements.txt`.
2. Implement a stable repository/workspace identity-to-database-path resolver or factory.
3. Ensure normal index construction uses that resolver.
4. Add a workspace-isolation test proving separate workspaces cannot retrieve each other's index rows.
5. Verify clean-environment installation and focused LanceDB tests using the declared dependencies.

The existing thread-isolation test remains necessary and does not replace workspace isolation.

**This report does not change, waive, reorder, or mark complete any R1.3-C requirement.**

The Investigation State proposal is a separate architectural concern. It must not silently alter the existing retrieval work order.

---

## 14. Recommended Follow-up Work

**Working method: design and implementation proceed together.**

The architecture will be developed through short, reviewable vertical slices. We will not complete every design discussion or close every open question before writing code.

For each slice:

1. Inspect the relevant current source and identify the narrowest safe integration point.
2. Agree on the contract needed for that slice, including ownership, provenance, and lifecycle invariants.
3. Implement that slice in the repository.
4. Add or update focused tests that exercise the new behavior and its boundaries.
5. Review the implementation and test results against the agreed design.
6. Update this report with the decisions, implementation status, and any newly discovered design questions before moving to the next slice.

If implementation reveals that a contract is incomplete, pause only the affected slice, discuss the concrete issue, update the report, and then continue. Do not design speculative edge cases without a real implementation need.

### Stage 1 — Incremental Investigation State contract and implementation

Begin with the Investigation State concepts already agreed:

- One investigation per Agentic Loop invocation, with one primary objective and a dynamically extensible set of related questions.
- Investigation has its own lifecycle status: `ACTIVE`, `COMPLETED`, `BLOCKED`, or `FAILED`.
- Questions and Findings are separate concepts.
- Every Finding links explicitly to at least one Question; a Finding may be linked to multiple relevant Questions, and a Question may have multiple Findings.
- Findings have their own status, independent of Question status.
- The initial Finding status vocabulary is `PROPOSED`, `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, and `RETRACTED`.
- Finding status is revisable as evidence changes. At minimum, `SUPPORTED` and `CONTESTED` can move in either direction when justified. `SUPERSEDED` and `RETRACTED` are terminal for an individual Finding record; a later recovery or re-establishment is represented by a new Finding linked to the earlier one.
- EvidenceStore remains authoritative for source-grounded EvidenceRecords; Findings link to evidence rather than duplicating it.

For each concept, define only the fields, validation rules, and persistence requirements needed by the next working slice. Implement and test it before expanding the contract.

### Stage 2 — Action History contract and implementation

Incrementally implement the agreed Action History behavior:

- Record every actual Agent capability-selection decision with a concise operational justification.
- Associate each Agent-selected action decision with at most one execution attempt.
- Create an execution-attempt record only when capability execution actually starts.
- Preserve pre-execution blocks as decision dispositions, not execution attempts.
- Link decisions and attempts to the relevant investigation/question and to execution outcomes, observations, artifacts, or EvidenceRecords.
- Preserve consequential advice dispositions and finding changes as they are brought into scope.

Reuse existing execution and observation records where appropriate. Avoid creating duplicate owners for raw results, artifacts, or EvidenceRecords.

### Stage 3 — Working Context and the first complete vertical slice

Build a bounded Working Context from the current authoritative Investigation State, relevant Action History, and retrieved EvidenceRecords.

Prove the complete feedback loop:

```text
Investigation + Questions
          |
          v
     Working Context
          |
          v
  Agent Decision Record
          |
          v
   Capability Execution
          |
          v
  Execution Attempt Record
          |
          v
 Observation + Evidence
          |
          v
 Validated Investigation Update
          |
          v
 Updated Working Context
          |
          v
    Next Decision
```

The first vertical slice is complete when a previous attempt and its result demonstrably change the structured context available to the next decision. Implement against one execution path first, then verify equivalent behavior in the other path.

### Stage 4 — Runtime, critic, and deterministic control integration

As the core loop becomes operational:

- Identify and use the appropriate shared boundaries for standalone and graph execution.
- Ensure both execution paths produce equivalent investigation and history semantics.
- Review whether the Agentic Loop's specialized Evidence-retention path should remain specialized or align with the shared result-processing pipeline.
- Preserve the invariant that index projection happens only after authoritative EvidenceRecord persistence.
- Replace text-only retry eligibility with structured outcome information where appropriate.
- Preserve duplicate-action protection and add deterministic decision-budget enforcement.
- Record critic advice disposition and correct graph response accounting.

Automatic internal retry representation remains deferred until a concrete capability/runtime path requires it.

### Stage 5 — Investigation-level verification and hardening

Add broader tests as the corresponding behavior is implemented. Tests should establish that:

- an incomplete search does not establish absence;
- a failed attempt remains available to the next decision;
- an identical blocked request does not repeatedly execute;
- an Agent-selected retry is distinguishable from unchanged repetition;
- critic advice can be traced to its disposition and subsequent action;
- evidence can be linked to the question(s) and finding(s) it supports;
- finding status changes are evidence-grounded and auditable;
- execution termination is not automatically interpreted as objective verification;
- decision budgets are enforced independently of LLM behavior;
- standalone and graph execution preserve the same memory contracts.

Implementation and design are considered complete only when the behavior is covered by tests and the report reflects the actual code state. No stage should be treated as complete merely because its conceptual design has been discussed.

## 15. Open Design Questions and Their Implementation Timing

Design and implementation proceed iteratively. The questions below are not a gate that must be closed in full before implementation. Resolve each question when the next implementation slice requires it, and update the code, tests, and this report together.

**Investigation State questions:**

1. What are the concrete Investigation, Question, and Finding fields, identifiers, and validation rules, including the explicit relationship cardinalities?
2. What is the complete Finding status transition matrix and validation contract, including how a new Finding links to an earlier `SUPERSEDED` or `RETRACTED` Finding when a conclusion is revisited?
3. How are uncertainty, completeness, confidence, and supporting EvidenceRecord references represented without confusing a Finding with its source evidence?
4. Which question/finding updates may be proposed by the LLM, and what validation is required before they become authoritative?

**Action History questions:**

5. Which decision and execution metadata must be stored directly, and which existing execution/observation/artifact records should be referenced?
6. How are critic advice disposition and finding status changes represented and linked to decisions?

**Working Context and runtime questions:**

7. What is the bounded Working Context contract for the next Agent decision?
8. Which shared execution/result-processing boundary keeps standalone and graph behavior consistent?
9. Where should Investigation State and Action History live during the current one-shot invocation, and what persistence is actually required?
10. Should the Agentic Loop's specialized Evidence-retention path remain specialized or align with the shared result-processing pipeline?

**Later hardening questions:**

11. How should Investigation State be recovered across process restarts or future resumable invocations?
12. What is the relationship between deterministic decision budgets and user-visible partial completion?
13. What additional retry and critic controls are needed after the basic continuity loop works?

These questions are intentionally resolved incrementally. A question blocks only the slice whose correctness depends on it; unrelated open questions must not delay implementation.
### 15.1 Discussion 1: Investigation-State-Oriented vs. History-Oriented Memory

The first design discussion examined two possible foundations for the Agentic Loop's memory architecture.

**Investigation-state-oriented memory**

The system maintains an explicit representation of the investigation's current progress. Previous decisions, attempts, observations, and EvidenceRecords support updates to this state.

The next decision can directly access the current investigation understanding without reconstructing the entire history.

The principal concern is state correctness: an incorrect or insufficiently supported update could make the persisted investigation state inaccurate.

**History-oriented memory**

The system maintains an authoritative sequence of decisions, actions, and outcomes. Current investigation progress is reconstructed from this history.

This provides a natural audit trail and preserves how the agent reached its conclusions. However, reconstruction, replay consistency, and growing history introduce additional complexity.

**Decision: Adopt a hybrid architecture with separate authority domains.**

The Agentic Loop will maintain both Action History and Investigation State. They will have distinct responsibilities rather than competing to own the same information.

| Responsibility | Authority |
|---|---|
| Which actions were attempted? | Action History |
| What arguments and rationale were associated with an action? | Action History |
| What execution outcome occurred? | Action History, linked to execution records |
| What does the investigation currently understand? | Investigation State |
| Which questions are established, uncertain, unresolved, or blocked? | Investigation State |
| What source material supports a finding? | EvidenceStore |
| What information reaches the next decision? | Working Context, as a derived projection |

**Ownership principles:**

1. Action History preserves what happened, including unsuccessful attempts, decisions, and incorrect conclusions. Historical records must not be rewritten merely because the agent's understanding changes.
2. Investigation State represents the current interpreted progress of the investigation. It can be updated when new information changes the agent's understanding.
3. EvidenceStore remains authoritative for retained source-grounded EvidenceRecords.
4. Working Context is derived from the authoritative information and is not an independent source of truth.
5. Relationships between these responsibilities must be explicit. Investigation State should reference supporting EvidenceRecords and relevant historical events rather than duplicate their complete contents.
6. A proposed investigation-state update must not automatically become authoritative merely because an LLM generated it. The update and validation responsibilities require further design.

**Example:**

Suppose the agent initially concludes that token expiration is checked by authentication middleware. Later, it discovers that expiration checking actually occurs in a separate service.

Action History preserves the original investigation actions and the earlier incorrect conclusion.

Investigation State is updated to represent the corrected understanding, supported by the newly discovered evidence.

The original history remains intact while the current investigation understanding changes.

**Decision status: AGREED.**

The next discussion will establish the scope and lifecycle of these responsibilities: what constitutes an investigation, how it relates to a conversation thread, and how it continues across separate invocations or process restarts.

### 15.2 Discussion 2: Current Execution Lifecycle Constraint

During the investigation-scope discussion, the current Agentic Loop execution architecture was inspected to establish which lifecycle scenarios are supported today.

**Current source findings:**

1. The active graph executes the Agentic Loop internally until a terminal action or failure.
2. `runtime_graph.py` defines a `MemorySaver`, but the active graph compilation does not pass it as a checkpointer.
3. `task_initializer_node()` creates a new `TaskContext` and resets Agentic Loop observations, action summaries, decision counters, critic state, and result.
4. Incoming `thread_memory` is retained when present, but this does not establish Agentic Loop investigation restoration.
5. The standalone `run_agentic_loop()` uses an internal loop and returns only when a terminal condition or failure occurs.
6. No user-facing interruption, mid-execution goal modification, or investigation-resumption contract is established by the inspected implementation.

**Design consequence:**

The current architecture should be treated as an uninterrupted execution lifecycle.

The following questions are therefore deferred until interruption and continuation become supported capabilities:

- Modifying an active investigation's goal.
- Narrowing or expanding an active investigation while it is executing.
- Merging active investigations.
- Resuming an interrupted investigation.

These questions must not prematurely complicate the initial memory architecture.

**Important distinction:**

An execution/run is one invocation of the Agentic Loop. An investigation is the coherent effort to satisfy a goal. They may correspond one-to-one in the current implementation, but their conceptual responsibilities and lifetimes should not be assumed identical without an explicit decision.

**Status:** Current implementation behavior confirmed; long-term interruption and continuation semantics deferred.


### 15.3 Discussion 3: One Investigation per Invocation and Dynamic Investigation Scope

The next discussion considered whether one Agentic Loop invocation should represent exactly one investigation or whether a single invocation should manage multiple independent investigations.

**Decision: Adopt one investigation per Agentic Loop invocation for the current architecture (Option A).**

The rationale is that the current Agentic Loop receives one primary goal and iteratively chooses actions to make progress toward that goal. Multiple questions, information needs, and lines of inquiry do not, by themselves, constitute multiple investigations. They can be managed as parts of one coherent investigation.

Under this decision:

- One invocation owns one investigation with one primary objective.
- That investigation may contain multiple questions or information needs.
- The investigation may pursue multiple related lines of inquiry when they contribute to the same primary objective.
- The invocation produces one terminal investigation result.
- Managing multiple independently completed investigations and aggregating their results within one invocation is outside the current design.

**Dynamic question set:**

The initial question set is not fixed for the lifetime of the investigation. As the Agent learns more, it may discover that the existing questions are insufficient to explain the problem or satisfy the primary objective. It must be possible to add a new question to the same investigation when that question is relevant to the original objective.

For example, consider the goal:

> Investigate why my application is failing to start.

The investigation may initially contain these questions:

1. Is the application configuration valid?
2. Are all required dependencies available?
3. Are there errors during application initialization?

While inspecting configuration, the Agent discovers that the database host is reachable and the connection string appears valid, but authentication fails. This discovery motivates a new question:

> Why is database authentication failing?

The new question is added to the existing investigation. It does not create a second investigation, discard previous findings, or rewrite the Action History. The investigation now contains the initial questions plus the newly discovered information need.

**Investigation-scope principles agreed so far:**

1. **One primary objective:** An investigation is organized around the goal that caused it to be created.
2. **Dynamic questions:** The investigation's questions or information needs may be added as discoveries reveal gaps in the current inquiry.
3. **Question refinement:** Existing questions may need to be made more specific as the Agent develops a better understanding. The exact update semantics remain to be designed.
4. **Preserve history:** Adding or refining a question must not rewrite the historical decisions, attempts, or outcomes that led to that change.
5. **Keep the objective boundary:** A newly discovered question belongs to the investigation when it contributes to satisfying or explaining the original objective. An unrelated issue should not automatically expand the investigation.
6. **Progress is not execution success:** The existence of findings or completion of individual questions does not, by itself, prove that the primary objective has been satisfied. Completion semantics remain a separate design question.

**Illustrative state after the new question is added:**

| Question | Illustrative status |
|---|---|
| Is the application configuration valid? | Established, subject to supporting evidence |
| Are all required dependencies available? | Unresolved |
| Are there errors during application initialization? | Unresolved |
| Why is database authentication failing? | Open |

The statuses above are illustrative only; the authoritative status vocabulary and transition rules remain to be designed.

**Relationship to the hybrid memory decision:**

- Investigation State represents the current question set and its interpreted progress.
- Action History records the decision and actions that led the Agent to identify and add the new question, including the rationale and relevant outcome references.
- EvidenceStore remains authoritative for source-grounded EvidenceRecords supporting the findings.
- Working Context presents a bounded projection of the relevant current questions, progress, history, and retrieved evidence to the next decision.

The new question should not become authoritative merely because an LLM proposed it. The validation and update authority for question creation and refinement remain open design topics.

**Decision status: AGREED for the current architecture.**

One invocation will represent one investigation, and that investigation will have one primary objective with a dynamically extensible set of related questions. Multiple independent investigations within one invocation are not part of the current design.

**Remaining lifecycle questions:**

This decision does not yet settle how an invocation's investigation is created, assigned an identity, closed, or represented when a later invocation repeats or continues a similar goal. Those questions remain open, particularly because the current implementation does not provide a supported pause/resume or mid-execution user-interruption contract. The previously recorded deferral in Section 15.2 remains in force.


### 15.4 Discussion 4: Decision-and-Execution Action History

The next design discussion considered what the Agentic Loop's Action History should preserve.

**Option A — Execution-oriented history:** Record executed actions and their outcomes. This preserves what the Agent did, but may not preserve why it selected an action or why it changed approach after an outcome.

**Option B — Decision-and-execution history:** Record consequential investigative decisions as well as their associated execution attempts and outcomes. This preserves both what the Agent did and the concise decision context needed to understand how the investigation progressed.

**Decision: Adopt Option B.**

Action History must preserve consequential decisions and their relationship to execution. It is not merely a chronological list of tool calls.

For example, consider an investigation into why an application cannot connect to its database:

1. The Agent decides to search for database configuration because its location is unknown.
2. It executes a file search and discovers candidate files.
3. The Agent decides to read a candidate configuration path because it appears relevant.
4. The read fails because the path does not exist.
5. The Agent decides to broaden discovery because the configuration location remains unknown and the earlier path was incorrect.
6. It executes the broader search, discovers the actual path, and reads the file.
7. The resulting information helps establish that the configured database port is incorrect.

A decision-and-execution history preserves the links between the investigation question, the selected approach, the concise reason for selecting it, the attempt, and the resulting outcome. This makes the change in approach after the failed read understandable rather than leaving only a sequence of tool names and results.

**Conceptual responsibilities of Action History:**

- **Decision record:** Preserve the consequential investigative choice, the question or information need it addresses, the selected approach, and a concise justification.
- **Attempt record:** Preserve what was actually attempted, including the capability/tool and arguments, and whether it executed, failed, was blocked, or otherwise did not proceed.
- **Outcome linkage:** Link the attempt to its execution outcome and relevant observation, artifact, or EvidenceRecord references.
- **Decision-to-attempt relationship:** Preserve which attempt or attempts resulted from a decision. A decision may be blocked or abandoned before execution; that fact should remain distinguishable from an executed attempt.
- **Change-of-approach continuity:** Preserve the subsequent decision that responds to a failed, incomplete, or unhelpful attempt, including the relevant prior outcome reference.
- **Advice disposition:** Preserve consequential decisions about critic advice, such as whether it was followed, rejected, deferred, or already addressed, with a concise justification and relevant references.

The exact record types, fields, identifiers, and relationship cardinalities remain to be designed. This decision establishes the information Action History must preserve; it does not prescribe a schema or require a separate storage system for every conceptual record.

**Rationale is not a private reasoning transcript:**

Action History should retain concise, structured decision justifications that are useful for understanding and auditing the investigation. It should not attempt to store every internal LLM reasoning step or reproduce a private chain-of-thought transcript. The purpose is to capture the operational basis for a consequential decision, not the model's full internal deliberation.

**History integrity and ownership:**

1. Action History is historical. It preserves what was decided and attempted, including unsuccessful attempts and decisions that were later shown to be incorrect. New events may explain or supersede earlier conclusions, but the historical record should not be rewritten to make past decisions appear correct.
2. Investigation State remains authoritative for the current interpreted understanding and progress. It may change when new information changes the investigation's conclusions.
3. EvidenceStore remains authoritative for retained source-grounded EvidenceRecords. Action History should link to evidence and observations rather than duplicate their complete contents.
4. Raw execution results and artifacts should remain with their respective execution/artifact mechanisms where appropriate. Action History should preserve the relevant references and decision context, not become another raw-output store.
5. Action History should associate decisions and attempts with the relevant investigation and, where applicable, the question or information need they address.

**Decision status: AGREED.**

The Agentic Loop will use decision-and-execution history. Action History will preserve consequential investigative decisions, concise justifications, associated attempts and outcomes, and links to relevant observations, artifacts, and EvidenceRecords. It will not be a transcript of all internal model reasoning.

The precise event model, fields, retention policy, and persistence boundaries remain open for later design.


### 15.5 Discussion 4 follow-up: Action History Granularity

A follow-up discussion considered whether Action History should record every capability-selection decision or only a selected subset of significant decisions.

**Decision: Record every actual capability-selection decision, with a concise justification.**

Action History should not be limited to exceptional events such as retries, changes in approach, newly added questions, or responses to critic advice. Routine capability selections also form part of the investigative path and can be important when reconstructing why the Agent reached a finding or how it obtained supporting information.

For example, if the Agent selects `read_file` to inspect a configuration file, that selection should have a decision record even if the read succeeds normally and does not cause a change in approach. The record should identify the question being addressed and briefly explain why reading that file is the appropriate next action. The associated execution attempt and outcome should be linked to that decision.

**Recording boundary:**

- Record each actual capability-selection decision made by the Agent.
- Record the concise operational justification for the selection, not a full internal reasoning transcript.
- Link the decision to the resulting execution attempt and outcome when execution occurs.
- Preserve the distinction between a selected action that executes, one that is blocked, and one that is abandoned or otherwise does not proceed.
- Continue recording other consequential investigation decisions already covered in Section 15.4, including critic-advice disposition and decisions that introduce or refine investigation questions.
- Do not create records for every internal model thought, token, or unexpressed deliberation. The recordable unit is an identifiable decision made by the Agent in the investigation workflow.

The intent is comprehensive decision continuity without turning Action History into a verbose conversational or reasoning transcript. The exact representation, storage cost controls, summarization/retention policy, and archival strategy remain open design questions; they must not silently remove the authoritative record of what decisions and attempts occurred.

**Decision status: AGREED.**


### 15.6 Discussion 4 follow-up: Decision-to-Attempt Cardinality

A follow-up discussion considered whether one Agent-selected action decision may be associated with multiple execution attempts or whether each newly selected action should have its own decision record.

**Decision: Adopt Option A — one Agent-selected action decision corresponds to one execution attempt.**

Whenever the Agent selects a capability/action to address an investigation question, that selection is recorded as a decision. The execution attempt resulting from that selection is linked to that decision.

If the attempt fails, produces an incomplete result, or otherwise does not achieve the intended progress, and the Agent then chooses to retry or take an alternative approach, the Agent's new selection is a new decision with its own associated attempt.

For example:

```text
Decision 1: Read config/database.py
    └── Attempt 1: Failed — file not found

Decision 2: Search for the database configuration file
    └── Attempt 2: Successful — discovered src/config/database.py

Decision 3: Read src/config/database.py
    └── Attempt 3: Successful — configuration retrieved
```

This preserves the distinction between the original action selection and the Agent's subsequent adaptation. It avoids grouping several different Agent choices under one broad decision and losing the rationale for each change in approach.

**Relationship cardinality and outcomes:**

- Each Agent-selected capability/action decision is associated with at most one execution attempt.
- When the selected action is executed, its single execution attempt is linked to that decision.
- The decision and its disposition must remain recordable even when execution does not occur, such as when the action is blocked or abandoned before execution. In such cases, the record must not imply that an execution attempt took place.
- A retry or alternative action explicitly selected by the Agent is represented by a new decision and, if executed, its own attempt.
- The decision record and attempt record remain conceptually distinct: the former captures the Agent's selection and concise justification; the latter captures what was executed and the outcome.

This decision concerns Agent-selected actions and their corresponding attempts. Whether the runtime may perform transparent, automatic low-level retries within a single execution operation, and how those are represented, is not settled by this discussion and remains a separate runtime/execution contract question.

**Decision status: AGREED.**

The Action History will represent each new Agent-selected action as a new decision associated with one execution attempt at most. Agent-selected retries and alternative approaches create new decision records rather than adding more attempts to the prior decision.



### 15.7 Discussion 4 follow-up: Execution-Attempt Boundary

A follow-up discussion considered when an execution attempt should be considered to have occurred: when the runtime receives an Agent-selected action, or only when the selected capability actually begins executing.

**Decision: Adopt Option A — an execution attempt begins only when the selected capability actually starts executing.**

A decision and an execution attempt are distinct records. The Agent's selection is recorded even if the runtime prevents it from executing. However, a request rejected before the capability begins execution must not be represented as an execution attempt.

For example, the Agent selects `read_file` with a path outside the permitted workspace:

- **Decision record:** Preserve the Agent's selection, the question it was intended to address, and its concise justification.
- **Decision disposition:** Record that the runtime blocked or rejected the selected action before execution.
- **Execution attempt:** None, because the capability did not begin executing.

By contrast, if the runtime permits the action and the capability begins executing but then returns an error, an execution attempt exists and its outcome records that failure.

**Boundary principles:**

1. Every Agent-selected action decision is recorded, regardless of whether execution follows.
2. A pre-execution rejection, policy block, or validation failure is represented as the disposition of the decision; it does not create an execution attempt.
3. An execution attempt is created when the selected capability actually begins executing.
4. Once execution has begun, its result is recorded against that attempt, including success, failure, or an incomplete outcome.
5. A blocked decision must remain distinguishable from an executed attempt that failed.
6. The exact runtime event or instrumentation point that establishes the capability-start boundary remains an implementation-contract question.

**Decision status: AGREED.**

Action History records a decision even when the runtime blocks it, but an execution attempt exists only when the selected capability actually begins executing. Pre-execution rejection is therefore a decision disposition, not an execution attempt.

### 15.8 Deferred implementation detail: Automatic internal retries

The discussion raised a possible case in which a capability or runtime component transparently retries an internal operation without another Agent-selected action.

**Decision: Defer this detail until implementation encounters a concrete need.**

The conceptual Action History contract already distinguishes Agent-selected decisions from capability execution. It is not necessary to design a separate representation for every possible internal retry mechanism before beginning implementation.

When a concrete capability or runtime path uses automatic retries, its representation can be decided at that point without reopening the agreed principles for Agent-selected decisions and pre-execution blocks.

**Status: DEFERRED — not an implementation entry requirement.**


### 15.9 Discussion 5: Separate Questions and Findings

The next Investigation State design discussion considered whether findings should be stored inside the questions they answer or represented as separate entities linked to questions.

**Option A — Findings embedded in questions:** Each question owns its accumulated findings. This is straightforward, but makes it harder to represent a finding that is relevant to more than one question without duplicating it.

**Option B — Questions and findings as separate entities:** Questions represent the information needs the investigation is trying to resolve. Findings represent the current interpreted understanding or conclusions reached while addressing those needs. Findings are explicitly linked to the questions they help answer.

**Decision: Adopt Option B — Questions and Findings are separate conceptual entities within Investigation State.**

The separation reflects two distinct concepts:

- A **Question** represents an information need: something the Agent needs to establish to make progress toward the investigation's primary objective.
- A **Finding** represents something the Agent currently understands, has inferred, or has established in response to one or more investigation questions.

**Question-to-finding relationship:**

1. Every finding must be explicitly linked to at least one question that it helps answer. An unlinked finding must not be treated as investigation progress.
2. A question may have multiple associated findings as the Agent accumulates information.
3. A finding may be relevant to more than one question. The relationship should therefore allow a finding to be linked to multiple questions where justified, rather than requiring duplicate copies of the same finding.
4. The association must be explicit and inspectable; it must not depend only on the finding's wording or on an LLM reconstructing the relationship later.
5. A finding's question links explain its investigative relevance. They do not replace links to the source EvidenceRecords that support it.

**Example:**

Investigation objective:

> Determine why the application cannot connect to its database.

Questions:

- Q1: Why is database connectivity failing?
- Q2: Are all required application environment variables configured?

Findings:

- F1: The database host is reachable. Linked to Q1.
- F2: The configured database port is incorrect. Linked to Q1.
- F3: The database password environment variable is missing. Linked to Q1 and Q2.

F3 is represented once and linked to both relevant questions. Its supporting source material remains in EvidenceStore and is referenced by the finding; the finding does not become a duplicate evidence store.

**Finding and Evidence distinction:**

A finding is not itself an EvidenceRecord.

For example:

- **EvidenceRecord:** The configuration file contains `DB_PORT=5433`.
- **Finding:** The application is configured to use port `5433`, while the database service is expected to listen on `5432`.

The EvidenceRecord preserves source-grounded material and provenance. The finding captures the Agent's current interpretation of that material in the context of an investigation question. A finding should be traceable to its supporting EvidenceRecords, and its confidence or uncertainty must not exceed what its support justifies. The exact support and confidence contract remains to be designed.

**Ownership boundaries:**

- Investigation State owns the current questions and findings, including their status and explicit relationships.
- Action History preserves the decisions and attempts that produced, changed, challenged, or superseded a finding.
- EvidenceStore remains authoritative for source-grounded EvidenceRecords and their provenance.
- Working Context presents the relevant questions, findings, and evidence references as a bounded decision-specific projection.

**Decision status: AGREED.**

Questions and Findings are separate conceptual entities within Investigation State. Every finding must link explicitly to at least one question it helps answer. A finding may be linked to multiple relevant questions, and a question may have multiple findings. Evidence remains separately owned by EvidenceStore.

The concrete data model, finding status vocabulary, support requirements, confidence representation, and rules for revising or superseding findings remain open design work.


### 15.10 Discussion 5 follow-up: Finding Status

A follow-up discussion considered whether a finding should simply be edited whenever the Agent's understanding changes, or whether findings should have an explicit lifecycle status of their own.

**Option A — Current-understanding-only findings:** Update a finding in place when later information changes the Agent's understanding. Action History preserves the earlier decision and interpretation.

**Option B — Findings with explicit lifecycle status:** Give each finding a status that communicates its current standing. When a conclusion is challenged or replaced, the earlier finding remains represented but its status changes; the newer or corrected finding is represented separately and linked to its supporting evidence and relevant question(s).

**Decision: Adopt Option B — Findings have an explicit status independent of the status of the questions they answer.**

A question's status and a finding's status describe different things:

- **Question status** describes the investigation's progress toward resolving an information need.
- **Finding status** describes the current standing of a particular interpreted conclusion.

For example, the question "What database port does the application effectively use?" may remain unresolved while the Agent has a tentative finding about one configuration file. Later, another configuration source may show that the first value is overridden. The Agent can preserve the earlier finding as superseded and record a new finding describing the effective configuration. The question's status is updated separately based on the total available findings and evidence.

**Illustrative example:**

| Finding | Related question | Illustrative status |
|---|---|---|
| F1: One configuration file sets the port to 5433. | Q1: What database port does the application effectively use? | Superseded as an effective-configuration conclusion |
| F2: The active configuration overrides the port to 5432. | Q1: What database port does the application effectively use? | Supported |

The example is intended to show the distinction between a finding's lifecycle and the question's progress. The exact status vocabulary and transition rules have not yet been selected.

**Finding lifecycle principles:**

1. A finding's status is maintained separately from the status of every question linked to it.
2. When later information challenges, corrects, or replaces a finding, the system must preserve the earlier finding and its historical relationships rather than silently rewriting it.
3. A revised or replacement conclusion should be represented in a way that preserves its relationship to the prior finding, its supporting EvidenceRecords, and the relevant question(s).
4. A finding may be tentative or uncertain even while its related question remains open. Conversely, one supported finding does not automatically mean the entire question is resolved.
5. Finding status must not be treated as a substitute for evidence provenance, source completeness, or confidence. Those concerns need explicit representation and validation in the detailed contract.
6. Action History records the decisions and attempts that caused a finding to be proposed, challenged, revised, superseded, or otherwise change status.

**Decision status: AGREED.**

Each Finding will have an explicit lifecycle status, independent of the status of its related Question(s). Earlier findings are preserved when the Agent's understanding changes; their status and links make their current standing inspectable.

The authoritative finding-status vocabulary, allowed transitions, rules for challenging or superseding findings, and relationship to confidence and evidence sufficiency remain open design work.


### 15.11 Discussion 5 follow-up: Finding Status Vocabulary

A follow-up discussion established the initial lifecycle status vocabulary for Findings.

**Decision: Adopt the following six Finding statuses.**

| Status | Meaning |
|---|---|
| `PROPOSED` | The Agent has identified a possible finding, but it has not yet been adequately evaluated. |
| `TENTATIVE` | Some supporting information exists, but material uncertainty remains. |
| `SUPPORTED` | The available evidence supports the finding, and no unresolved contradiction is currently known. This does not mean the conclusion has been proven absolutely. |
| `CONTESTED` | Conflicting evidence or a credible challenge to the finding exists. |
| `SUPERSEDED` | A newer finding has replaced this finding as the current understanding for the relevant question or context. |
| `RETRACTED` | The finding has been determined to be incorrect or unsupported and has been withdrawn. |

**Illustrative lifecycle:**

1. The Agent identifies a possible conclusion that the database port is `5433`; it records the finding as `PROPOSED`.
2. It locates configuration material that supports the value, but has not yet established whether that configuration is effective; the finding becomes `TENTATIVE`.
3. After examining the relevant configuration behavior, the available evidence supports the conclusion and no unresolved contradiction is known; the finding becomes `SUPPORTED`.
4. The Agent later discovers an overriding configuration source. The earlier finding is no longer the current effective-configuration conclusion and becomes `SUPERSEDED`; a new finding records the updated understanding.
5. If a finding is instead determined to be false or unsupported and should no longer be retained as a valid conclusion, it becomes `RETRACTED`.

A credible conflicting source may cause a currently supported finding to become `CONTESTED` while the conflict is investigated. The statuses describe the standing of an individual finding; they do not directly determine whether its related question is resolved.

**Status semantics and safeguards:**

- `SUPPORTED` is an evidence-relative assessment, not a claim of absolute certainty.
- `CONTESTED` indicates an unresolved challenge or conflict; it should not be used merely because uncertainty exists in the abstract.
- `SUPERSEDED` means another finding has taken its place as the current understanding in a relevant context. It does not necessarily mean the earlier statement was false; it may have been locally accurate but incomplete or no longer applicable.
- `RETRACTED` is appropriate when the finding itself has been withdrawn as incorrect or unsupported, rather than simply replaced by a more specific or contextually current finding.
- A finding's status remains independent of the status of the question(s) it addresses.
- Status changes must be traceable through Action History and must not erase the finding's earlier status or supporting references.

**Decision status: AGREED.**

The initial Finding status vocabulary is `PROPOSED`, `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, and `RETRACTED`. The meanings above are accepted as the design-level definitions.

The complete allowed transition matrix, transition validation rules, and precise semantics for context-specific supersession remain to be specified in the detailed contract. This decision establishes the vocabulary and intended meanings without prematurely defining every transition.


### 15.12 Discussion 5 follow-up: Reversible Finding Status

A follow-up discussion considered whether a finding's current status may change in both directions as evidence is added, challenged, or re-evaluated.

**Decision: Adopt Option A — finding status is allowed to change as the current evidence assessment changes.**

Finding statuses such as `SUPPORTED` and `CONTESTED` describe the current standing of a conclusion, not an irreversible chronological stage. For example:

1. A finding is `SUPPORTED` because the available evidence supports it and no unresolved contradiction is known.
2. New, credible conflicting evidence appears, so the finding becomes `CONTESTED`.
3. Further investigation resolves the apparent conflict in favour of the original conclusion. The same finding may return to `SUPPORTED`, provided the current evidence justifies that assessment.

**Status-change principles:**

- A status change must be based on a change in, or re-evaluation of, the available supporting and contradicting information. It must not be an arbitrary label change.
- The current Finding record exposes its current status.
- Earlier status changes must remain traceable through Action History or an explicitly linked status-change event; changing the current status must not erase the fact that the finding was previously contested or supported.
- The finding retains its question links and EvidenceRecord references as its status changes. Those links may be supplemented or corrected through explicit updates.
- Reassessment of a finding's status does not itself resolve or reopen its related question; question progress is assessed independently.
- This decision confirms that statuses such as `SUPPORTED` and `CONTESTED` can move in either direction when justified by the evidence.

**Not decided by this agreement:**

This decision does not yet establish whether `SUPERSEDED` and `RETRACTED` may transition back to another status, or under what conditions. Their recovery/reinstatement semantics remain open and should be addressed when the full transition contract is designed.

**Decision status: AGREED.**

Finding status is a revisable assessment of the current evidence. In particular, a finding may move from `SUPPORTED` to `CONTESTED` and later return to `SUPPORTED` when the conflict is resolved. Every transition must remain auditable. The transition semantics of `SUPERSEDED` and `RETRACTED` remain open.


### 15.13 Discussion 5 follow-up: SUPERSEDED and RETRACTED Finding Records

A follow-up discussion considered whether a Finding that becomes `SUPERSEDED` or `RETRACTED` may later be moved back to an active status, or whether the historical record should remain unchanged and a new Finding should represent the later understanding.

**Decision: Adopt Option A — preserve the original terminal status and create a new linked Finding when the understanding is later recovered or revised.**

Under this decision:

- A Finding that becomes `SUPERSEDED` remains `SUPERSEDED`. It is not changed back to `SUPPORTED` or another active status.
- A Finding that becomes `RETRACTED` remains `RETRACTED`. It is not reactivated if later information appears to support a similar conclusion.
- If later information establishes a conclusion that resembles or recovers an earlier superseded/retracted conclusion, the Agent creates a new Finding.
- The new Finding must explicitly link to the earlier Finding and preserve the relationship that explains why the conclusion is being revisited, corrected, or re-established.
- The new Finding receives its own status based on the current supporting and contradicting evidence.
- The earlier Finding, its status history, question links, and EvidenceRecord references remain preserved.

**Rationale:**

`SUPERSEDED` and `RETRACTED` record a historical disposition of a particular Finding record. Reopening that same record would blur the distinction between what was concluded at the earlier point in the investigation and what is understood now. A new linked Finding preserves both the historical record and the later conclusion.

**Illustrative example:**

1. F1 states that the effective database port is `5433`.
2. New information shows that another configuration overrides it, so F1 becomes `SUPERSEDED`.
3. Later, the Agent discovers that the override applies only to development and not production.
4. The Agent creates F2 to represent the production-specific conclusion and links F2 to F1, explaining why the earlier conclusion is being revisited. F1 remains `SUPERSEDED`; F2 receives its own evidence-based status.

The same principle applies to a `RETRACTED` finding: a later reassessment creates a new linked Finding rather than reversing the old record's retraction.

**Decision status: AGREED.**

For an individual Finding record, `SUPERSEDED` and `RETRACTED` are terminal statuses. A later recovery, correction, or re-establishment is represented by a new Finding linked to the earlier record, not by changing the earlier record's status.


### 15.14 Implementation Readiness Checkpoint

The minimum Investigation, Question, and Finding fields and their internal relationship/ownership rules are agreed in Sections 15.19–15.21. No additional conceptual design decision is required before the first domain-model implementation slice.

**First implementation slice:**

The patch scope is defined in Section 15.22:

- Add the dedicated domain models in `agents/terminal/agentic_loop/investigator/investigation_models.py`.
- Add focused validation tests in `agents/terminal/agentic_loop/investigator/test_investigation_models.py`.
- Keep this slice independent of runtime wiring, persistence, prompts, Action History, and Working Context.

After the patch is applied, run the focused tests, review any failures, and update this report with the actual implementation/test status. Runtime integration follows in a separate slice.

This checkpoint does not imply that source code has already been changed.
### 15.15 Discussion 5 follow-up: Question Status Vocabulary

A follow-up discussion established the initial status vocabulary for Investigation Questions.

**Decision: Adopt the following five Question statuses.**

| Status | Meaning |
|---|---|
| `OPEN` | The question has been identified, but active investigation has not yet begun. |
| `IN_PROGRESS` | The Agent is actively investigating the question. |
| `PARTIALLY_RESOLVED` | Some aspects of the question have been established, but additional information is still required. |
| `RESOLVED` | Sufficient information has been established to answer the question for the purposes of the investigation. |
| `BLOCKED` | Progress cannot currently continue because of a dependency, missing input, permission boundary, unavailable resource, or other limitation. |

**Question and Finding status are independent:**

- Question status describes progress toward resolving an information need.
- Finding status describes the current standing of an individual interpreted conclusion.
- Uncertainty belongs to the relevant Finding and its support assessment; a separate `UNCERTAIN` Question status is not introduced.
- A question may have multiple findings with different statuses. The question's status must reflect the overall progress toward answering the question, not simply copy the status of one finding.
- A `BLOCKED` question may become `IN_PROGRESS` again if the blocking condition is removed. A `PARTIALLY_RESOLVED` question may also return to active investigation if a gap or contradiction is discovered.

The precise transition validation rules and criteria for deciding when a question is sufficiently resolved remain to be specified with the first implementation slice. The five statuses and their design-level meanings are agreed.

**Decision status: AGREED.**

The initial Question status vocabulary is `OPEN`, `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, and `BLOCKED`. Finding uncertainty is represented at the Finding level rather than by adding an `UNCERTAIN` Question status.


### 15.16 Discussion 5 follow-up: Investigation Identity and Conversation Scope

A follow-up discussion established how an Investigation is identified and how it relates to the conversation thread and Agentic Loop invocation.

**Decision: Give every Investigation its own unique identifier, distinct from the conversation `thread_id`. Create one Investigation for each Agentic Loop invocation.**

The accepted conceptual fields at this level are:

- `investigation_id`: A unique identifier for this investigation. The proposed identifier format is UUID.
- `thread_id`: The existing conversation thread identifier. It associates the investigation with its conversation but does not identify the investigation itself.
- `objective`: The original goal supplied for this Agentic Loop invocation.
- `questions`: The set of Question records belonging to this investigation. The set is dynamically extensible as relevant information needs are discovered.
- `findings`: The set of Finding records belonging to this investigation. Each Finding must explicitly reference at least one relevant Question and supporting EvidenceRecord references where available.

The exact field types, identifier-generation implementation, timestamp fields, lifecycle metadata, and whether the collections are stored inline or represented through references remain part of the minimum model-contract discussion.

**Example:**

```text
Conversation thread: thread-123
    |
    +-- Investigation A: UUID-A
    |      Objective: Investigate database connectivity
    |
    +-- Investigation B: UUID-B
           Objective: Investigate application startup
```

Both investigations may belong to the same conversation thread while remaining separate investigative lifecycles with independent questions, findings, and decision histories.

**Ownership and scope principles:**

1. `thread_id` identifies the conversation scope; `investigation_id` identifies one investigation within that conversation.
2. One Agentic Loop invocation creates and owns one Investigation under the current architecture.
3. A later invocation in the same thread creates a new Investigation rather than implicitly reusing the previous investigation.
4. EvidenceStore's existing thread-scoped ownership is not changed by this decision. Investigation-specific evidence relationships must be represented through explicit references; the EvidenceStore does not become the owner of Investigation State.
5. This decision does not introduce cross-invocation investigation resumption or continuation, which remains outside the currently supported lifecycle.

**Decision status: AGREED.**

Each invocation has one Investigation with a UUID-style unique `investigation_id`, linked to the conversation by the existing `thread_id`. The Investigation retains its original objective and owns its dynamically extensible Question and Finding collections.


### 15.17 Discussion 5 follow-up: Question and Finding Identifiers

A follow-up discussion established the identifier strategy for Investigation, Question, and Finding entities.

**Decision: Use UUID identifiers for all three entity types.**

- Every Investigation has a unique `investigation_id`.
- Every Question has a unique `question_id`.
- Every Finding has a unique `finding_id`.

These identifiers are independent of the conversation `thread_id`, evidence identifiers, and sequence numbers used by existing execution records.

**Relationship example:**

```text
Investigation: UUID-A

Questions:
    Q1: UUID-B
    Q2: UUID-C

Findings:
    F1: UUID-D -> Q1
    F2: UUID-E -> Q1, Q2
```

Stable identifiers allow findings to link explicitly to one or more questions and allow later findings to refer to earlier findings without relying on mutable text or list positions.

The current EvidenceRecord model uses its own `evidence_id` contract. Investigation Findings will reference those existing EvidenceRecord identifiers rather than introducing a new identifier system for evidence.

**Decision status: AGREED.**

Investigation, Question, and Finding identifiers will use UUIDs. The exact UUID representation and generation mechanism will be set in the domain-model implementation, consistently with existing repository conventions.


### 15.18 Discussion 5 follow-up: Investigation Lifecycle Status

A follow-up discussion considered whether Investigation itself should have a lifecycle status, independent of its Question and Finding statuses.

**Decision: Give Investigation an explicit lifecycle status with four initial values.**

| Status | Meaning |
|---|---|
| `ACTIVE` | The investigation is ongoing and the Agent can continue working toward its primary objective. |
| `COMPLETED` | The primary objective has been sufficiently satisfied for the purposes of the investigation. |
| `BLOCKED` | Progress cannot currently continue because of an unresolved dependency, missing input, permission boundary, unavailable resource, or other limitation. |
| `FAILED` | The investigation could not continue because of an unrecoverable execution or processing failure. |

**Investigation status is independent of Question and Finding statuses:**

- Investigation status describes the overall lifecycle condition of the investigation.
- Question status describes progress toward resolving an individual information need.
- Finding status describes the current standing of an individual interpreted conclusion.
- An investigation may be `ACTIVE` while some questions are `OPEN`, `IN_PROGRESS`, or `PARTIALLY_RESOLVED`.
- An investigation may become `BLOCKED` when a necessary question cannot currently be progressed.
- `COMPLETED` must mean the primary objective has been sufficiently satisfied. Reaching a terminal Agentic Loop action or exhausting execution steps does not, by itself, establish completion.
- `BLOCKED` and `FAILED` are distinct: a blocked investigation may become workable again if its dependency is removed; a failed investigation has encountered an unrecoverable failure in the current execution lifecycle.

**Complex execution is explicitly deferred:**

The Agentic Loop's `COMPLEX_EXECUTION` action and its handoff semantics are not part of this status decision. Do not add a `COMPLEX_EXECUTION` Investigation status or decide how that action maps to an Investigation lifecycle status now. Defer that integration question until a concrete runtime implementation requires it.

The exact mapping between all Agentic Loop terminal results (including clarification and partial/inconclusive finish outcomes) and Investigation status will be finalized during runtime integration. The four lifecycle values and their meanings above are the agreed domain-level contract; they do not prescribe that mapping.

**Decision status: AGREED.**

Investigation has an explicit status with the initial vocabulary `ACTIVE`, `COMPLETED`, `BLOCKED`, and `FAILED`. Complex-execution handoff semantics are explicitly deferred and must not expand this initial domain-model slice.


### 15.19 Discussion 5 follow-up: Minimum Question Fields

A follow-up discussion established the minimum conceptual fields for an Investigation Question.

**Decision: A Question has three minimum fields.**

| Field | Type / contract | Purpose |
|---|---|---|
| `question_id` | UUID | Stable, unique identifier for the question. |
| `content` | Non-empty string | Describes the information the Agent needs to establish. |
| `status` | `QuestionStatus` | Represents the question's current investigation progress using the agreed Question status vocabulary. |

The agreed `QuestionStatus` values are `OPEN`, `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, and `BLOCKED`, as defined in Section 15.15.

**Relationship ownership:**

- Question does not contain its own duplicate list of findings.
- Finding carries the explicit `question_ids` relationship, with validation that each referenced Question belongs to the same Investigation.
- Question does not store a separate progress summary. Its current status and linked Findings, together with Action History, provide the relevant progress information.
- The Question's identifier and content remain stable references for Action History and Finding relationships. Any later question refinement semantics must preserve historical meaning and will be designed when required.

The exact Python/Pydantic field constraints, UUID generation behavior, and whether Question content may be amended in place remain implementation details to confirm in the model patch. This decision establishes the minimum domain fields and avoids duplicating the finding relationship on both sides.

**Decision status: AGREED.**

The minimum Question model consists of `question_id`, `content`, and `status`. Findings own the explicit `question_ids` links; Question does not duplicate a findings collection or maintain a separate progress summary.


### 15.20 Discussion 5 follow-up: Minimum Finding Fields

A follow-up discussion established the minimum conceptual fields for an Investigation Finding.

**Decision: A Finding has five core fields and one optional relationship field.**

| Field | Type / contract | Purpose |
|---|---|---|
| `finding_id` | UUID | Stable, unique identifier for the finding. |
| `content` | Non-empty string | Describes what the Agent currently understands, infers, or has established. |
| `status` | `FindingStatus` | Represents the finding's current standing using the agreed Finding status vocabulary. |
| `question_ids` | List[UUID] | Explicitly identifies the one or more investigation questions this finding helps answer. Must contain at least one question reference. |
| `evidence_ids` | List[str] | References the existing EvidenceRecords that support, challenge, or otherwise inform the finding. |
| `related_finding_ids` | Optional list[UUID] | References other findings related to this finding, including earlier findings that were superseded or retracted and later findings that revisit them. |

The agreed Finding statuses are `PROPOSED`, `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, and `RETRACTED`, as defined in Section 15.11.

**Relationship and ownership rules:**

1. Every Finding must reference at least one Question through `question_ids`. A Finding may reference multiple Questions; each referenced Question must belong to the same Investigation.
2. `evidence_ids` contains identifiers of existing EvidenceRecords. The Finding does not embed or duplicate EvidenceRecord content.
3. `related_finding_ids` is optional and may be empty. When populated, each referenced Finding must belong to the same Investigation.
4. `related_finding_ids` preserves explicit relationships between conclusions. In particular, a new Finding that revisits an earlier `SUPERSEDED` or `RETRACTED` Finding references that earlier Finding while the earlier record retains its terminal status.
5. Related-finding links must not be used as a substitute for the explicit Question links or EvidenceRecord references.
6. The exact relationship type/direction semantics (for example, whether a link is specifically "supersedes", "revisits", or another relation) can be made more precise when the transition/update contract requires it. The initial domain model only needs to preserve stable references without inventing a more detailed relationship taxonomy prematurely.

**Decision status: AGREED.**

The minimum Finding model consists of `finding_id`, `content`, `status`, `question_ids`, and `evidence_ids`, with optional `related_finding_ids` for explicit relationships to other findings. Question and EvidenceRecord ownership remains with their respective domain/store; the Finding holds references.


### 15.21 Discussion 5 follow-up: Minimum Investigation Fields and Initial Question Requirement

A follow-up discussion established the minimum Investigation container fields and how it owns its Questions and Findings.

**Decision: The Investigation has six minimum fields.**

| Field | Type / contract | Purpose |
|---|---|---|
| `investigation_id` | UUID | Unique identity for this investigation. |
| `thread_id` | Non-empty string | Associates the investigation with its conversation thread. |
| `objective` | Non-empty string | Preserves the original goal supplied for this Agentic Loop invocation. |
| `status` | `InvestigationStatus` | Represents the overall lifecycle condition of the investigation. |
| `questions` | List[InvestigationQuestion] | Contains the questions owned by this investigation. Must contain at least one question at creation. |
| `findings` | List[InvestigationFinding] | Contains findings owned by this investigation. May be empty when the investigation is first created. |

The accepted `InvestigationStatus` values are `ACTIVE`, `COMPLETED`, `BLOCKED`, and `FAILED`, as defined in Section 15.18.

**Ownership and relationship representation:**

- Investigation owns its Question and Finding collections as nested domain entities.
- At least one initial Question is required when an Investigation is created. Additional Questions may be added dynamically as relevant information needs are discovered.
- The Finding collection may be empty at creation; Findings are created as the investigation produces interpreted information.
- Each Finding must link to at least one Question through `question_ids`. Every referenced Question must exist within the same Investigation.
- Every `related_finding_id` must reference another Finding within the same Investigation. A Finding must not refer to itself.
- Question and Finding identifiers must be unique within their owning Investigation.
- `evidence_ids` remain references to existing EvidenceRecords. The Investigation model does not own, embed, or validate the contents of EvidenceStore records; EvidenceStore remains authoritative for those records.
- The Investigation aggregate validates relationships that can be checked within its own Question and Finding collections. It does not perform external EvidenceStore lookups as part of ordinary Pydantic model construction.

**Illustrative structure:**

```text
Investigation
    investigation_id
    thread_id
    objective
    status: ACTIVE

    questions: [one or more InvestigationQuestion]
    findings: [] initially; populated as information is established
```

The concrete Pydantic representation, nested model class names, timestamp/audit metadata, mutation API, and persistence format remain implementation details. The agreed model contract is the six fields and ownership/validation rules above.

**Decision status: AGREED.**

Investigation contains `investigation_id`, `thread_id`, `objective`, `status`, `questions`, and `findings`. It must be created with at least one Question; its Finding collection may initially be empty. Questions and Findings are owned as nested entities, with internal references validated against the same Investigation.


### 15.22 First Implementation Slice: Investigation Domain Models

Following agreement on the six-field Investigation model and the requirement for at least one initial Question, the first code patch is scoped as a domain-model foundation.

**Files in the patch:**

- Add `agents/terminal/agentic_loop/investigator/investigation_models.py`.
- Add `agents/terminal/agentic_loop/investigator/test_investigation_models.py`.

**Domain types in scope:**

- `InvestigationStatus`: `ACTIVE`, `COMPLETED`, `BLOCKED`, `FAILED`.
- `QuestionStatus`: `OPEN`, `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED`.
- `FindingStatus`: `PROPOSED`, `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, `RETRACTED`.
- `InvestigationQuestion`: `question_id`, `content`, `status`.
- `InvestigationFinding`: `finding_id`, `content`, `status`, `question_ids`, `evidence_ids`, optional `related_finding_ids`.
- `Investigation`: `investigation_id`, `thread_id`, `objective`, `status`, `questions`, `findings`.

**Initial model and aggregate validation:**

- Generate UUIDs for Investigation, Question, and Finding identifiers when not supplied.
- Use initial lifecycle defaults appropriate to newly created entities: Investigation `ACTIVE`, Question `OPEN`, Finding `PROPOSED`.
- Require non-empty `thread_id`, objective, Question content, and Finding content.
- Require at least one Question in a newly constructed Investigation.
- Allow an empty Finding collection at creation.
- Require every Finding to reference at least one Question.
- Validate Question and Finding identifier uniqueness within an Investigation.
- Validate that each Finding's `question_ids` and `related_finding_ids` resolve within the same Investigation; reject self-links and duplicate references.
- Treat `evidence_ids` as opaque identifiers for existing EvidenceRecords. Validate basic non-empty/duplicate-free input, but do not query or copy EvidenceStore records during model construction.

**Test scope:**

Focused tests will cover UUID/default behavior, enum values and defaults, required/non-empty fields, initial Question requirement, empty initial Findings, multi-question links, cross-investigation/missing relationship rejection, self/duplicate references, and preservation of EvidenceRecord identifiers without external store access.

**Explicit exclusions from this patch:**

No changes to `TerminalState`, standalone runner, graph nodes, prompts, persistence, EvidenceStore, Working Context, or Action History are included. The patch introduces and validates the domain representation only. Runtime integration and lifecycle mutation behavior will be designed and implemented in subsequent slices.

**Status: USER REPORTS PATCH APPLIED LOCALLY; 22 FOCUSED TESTS PASS.**

The user reports that the original two-file domain-model patch and the supplemental UUID-reference input guard have been applied to their working tree, and that the focused test suite now reports **22 passed**.

The latest GitHub branch snapshot available during this review did not contain `agents/terminal/agentic_loop/investigator/investigation_models.py` or `test_investigation_models.py`. Therefore, the applied source files and the 22-test result are recorded as user-reported; they have not been independently rerun from the remote branch in this review.

**Review limitation for runtime integration:** Pydantic aggregate validation runs when the Investigation is constructed or explicitly revalidated. Direct mutation of nested lists (for example, appending a Finding with an invalid Question reference) bypasses the aggregate validator. Runtime integration must therefore use validated aggregate updates or reconstruct/revalidate the aggregate rather than mutating relationship lists unchecked.

The first slice remains limited to domain representation and aggregate-local construction validation. Runtime integration and persistence have not yet been implemented.

### 15.23 Discussion 6: LLM-Generated Initial Investigation Questions

A follow-up discussion considered how the initial Question collection should be created when a new Investigation begins.

**Option A — Deterministic initial question:** The runtime creates one generic opening Question directly from the objective, and the Agent adds more specific questions later.

**Option B — LLM-generated initial questions:** An LLM interprets the user's objective and proposes an initial set of specific investigative questions before the Agentic Loop begins its capability/action cycle.

**Decision: Adopt Option B — use an LLM to generate the initial investigation questions.**

The rationale is that an Investigation is not merely a container for the user's objective. Its initial Question set should reflect a semantic interpretation of what must be established to make progress toward that objective. A deterministic transformation of the objective into one generic question would not provide that understanding.

**Conceptual responsibility boundary:**

- The LLM interprets the original objective and proposes an initial set of relevant, actionable Questions.
- The deterministic domain/runtime layer remains responsible for constructing the Investigation, assigning its identifiers and initial lifecycle values, and validating the proposed Questions against the agreed domain-model contract.
- LLM-generated questions are proposals that must pass domain validation; LLM output does not bypass required fields, UUID assignment, status defaults, or aggregate relationship validation.
- The initial Investigation must still contain at least one valid Question.
- The Question set remains dynamically extensible. The initial LLM-generated set is a starting point, not a fixed plan or an exhaustive inventory of every question that may become relevant.

This decision establishes the use of semantic LLM interpretation for initial question generation. It does not yet settle the precise prompt/schema, model selection, number or granularity of questions, whether workspace/capability context is supplied, retry/failure behavior if generation fails, or whether the standalone and graph paths invoke a shared initializer function. Those details should be designed against the actual runtime integration slice.

**Decision status: AGREED.**

Initial Investigation Questions will be generated by an LLM interpreting the original user objective. The runtime then constructs and validates the Investigation deterministically. A generic deterministic placeholder question is not the default initialization strategy.

---


**Subsequent implementation-mechanism qualification:** The later proposal to introduce a dedicated Investigation Agent (recorded in Section 19) refines how this LLM interpretation will be performed. The initial-question generation responsibility remains valid, but it should be considered the Investigation Agent's kickoff work rather than assumed to be a one-off initializer call owned directly by the runtime. The companion-agent design and event-trigger policy must be settled before the next implementation patch.

## 16. Final Conclusion

The problems observed in the code-intelligence and Steam-games runs are not all caused by one defect.

Some are independent implementation problems involving result processing, normalization, counters, completion semantics, and output validation.

However, several of the most important decision-quality problems share a common architectural weakness:

The agent does not maintain a sufficiently explicit representation of investigation progress across decisions.

It can record observations, retain artifacts, block duplicate actions, and consult a critic. But these mechanisms do not yet form one coherent lifecycle that tells the next decision:

- what is already known,
- what remains unknown,
- what has been tried,
- why it was tried,
- what happened,
- what constraints now apply,
- and what advice has or has not been acted upon.

The Agentic Loop should therefore be given a dedicated memory architecture that includes **Investigation State / Decision Continuity**, without reusing TaskPlan-oriented `ActiveTaskMemory`.

The original evidence architecture remains valid. The proposed change adds the missing connection between acquired knowledge and the investigative process that produces it.

> The information system must preserve not only what the agent discovered, but also the state of the investigation that produced those discoveries.

That is the central architectural change recommended by this report.

**Implementation status:** Initial Investigation/Question/Finding domain-model slice reported applied in the user's working tree; 22 focused tests reported passing. Runtime initialization and integration remain pending.  
**Design status:** Initial architectural ownership decisions clarified; detailed contracts, lifecycle, persistence, and integration design remain open.  
**Prototype 3 R1.3-C:** Unchanged; existing validation gate remains in progress.

---

## 17. Architectural Clarification: Dedicated Memory for the Agentic Loop

### 17.1 Context for this amendment

A subsequent architecture discussion clarified the relationship between Investigation State and the existing `ActiveTaskMemory`.

The earlier proposal left open whether Investigation State should become authoritative short-term task memory while `ActiveTaskMemory` served as its bounded working projection. That proposal is superseded for the Agentic Loop architecture.

`ActiveTaskMemory` belongs to and was designed around the TaskPlan workflow. Reusing it as the Agentic Loop's working memory would import assumptions from a different execution architecture and introduce an unnecessary parallel representation.

### 17.2 Decision: Do not use ActiveTaskMemory in the Agentic Loop

The Agentic Loop memory architecture must be designed independently.

- The Agentic Loop must not depend on `ActiveTaskMemory`.
- The Agentic Loop must not adapt, repurpose, or extend `ActiveTaskMemory` merely to share a memory abstraction with the TaskPlan workflow.
- The existing `ActiveTaskMemory` remains associated with the TaskPlan workflow; this decision does not propose removing or changing it there.
- The Agentic Loop will receive a dedicated memory model whose concepts, ownership, lifecycle, and context projection are derived from its own iterative investigation and decision-making requirements.

This is an architectural decision for the Agentic Loop, not an implementation claim. No code has been changed by this report amendment.

### 17.3 Refined responsibilities for the Agentic Loop memory architecture

The discussion identified four logical responsibilities as an initial decomposition. These are conceptual responsibilities, not yet approved as four independent stores, classes, or services.

1. **Investigation State** — maintains the structured progress of the investigation: questions or information needs, their status, established findings, uncertainty, and what remains unresolved or blocked.
2. **Action History** — records the decisions and execution attempts that matter to continuity: what was attempted, why, with which arguments, what happened, and which observations or evidence resulted.
3. **Knowledge / Evidence** — retains discovered information and its provenance. This responsibility must build on and remain correctly related to the existing Prototype 3 Evidence Store and Retrieval architecture; it must not create a duplicate evidence owner.
4. **Working Context** — constructs a bounded, decision-specific projection from relevant investigation progress, action history, and retrieved knowledge/evidence. It is a derived context, not an independent source of truth.

The precise data models, storage boundaries, and whether some responsibilities share underlying persistence remain unresolved.

### 17.4 Conceptual flow

```text
                    Agentic Loop
                         |
                  Dedicated Memory
                         |
          +--------------+--------------+
          |              |              |
          v              v              v
   Investigation    Action History   Knowledge /
       State                         Evidence
          |              |              |
          +--------------+--------------+
                         |
                         v
                  Working Context
                         |
                         v
                  Agent Decision
                         |
                         v
              Capability Execution
                         |
                         v
                 Result Processing
                         |
                         v
              Authoritative Updates
```

This diagram expresses logical responsibilities and information flow. It does not prescribe separate databases or imply that every result should be copied into every representation.

### 17.5 Ownership and integrity principles

The following principles should guide the detailed design:

- Investigation State represents investigation progress; it should not become a semantic index.
- Action History preserves structured attempt and decision continuity; it should link to observations, artifacts, and evidence rather than duplicating their full contents.
- Evidence Store remains the authoritative owner of retained source-grounded EvidenceRecords.
- Working Context is rebuilt or updated as a bounded projection; it must not independently override authoritative state.
- Capability execution produces results. Updates to authoritative investigation/memory state must occur through explicit processing and reconciliation boundaries, not arbitrary executor mutation.
- Deterministic runtime controls (such as attempt accounting, retry eligibility, and decision budgets) must remain enforceable without relying solely on prompt instructions.
- LLM-assisted interpretation may propose question identification or progress updates, but the design must define validation and authority for those updates.

### 17.6 Relationship to the other state and memory mechanisms

This dedicated Agentic Loop memory architecture does not replace or collapse the following concerns:

| Mechanism | Responsibility |
|---|---|
| Agentic Loop dedicated memory | Investigation progress, action continuity, and bounded decision context for the Agentic Loop |
| Prototype 3 Evidence Store / Retrieval | Source-grounded evidence retention and retrieval |
| LangGraph checkpointer | Graph execution-state checkpointing and restoration |
| Mem0 (if adopted) | Potential reusable semantic knowledge across tasks; not authoritative investigation progress or execution accounting |
| TaskPlan `ActiveTaskMemory` | Existing TaskPlan-oriented working memory; excluded from the Agentic Loop architecture |

These mechanisms have different ownership and lifecycle semantics. The exact integration contracts remain to be designed.

### 17.7 Revised design question and follow-up

The earlier question of whether `ActiveTaskMemory` should be the bounded projection of Investigation State is closed for the Agentic Loop: it should not be used there.

The next design activity should derive Agentic Loop memory requirements from first principles:

> What must the Agentic Loop retain to make progressively better decisions toward a goal, avoid rediscovering information, learn from unsuccessful attempts, preserve uncertainty and provenance, and construct a bounded context for each subsequent decision?

Before implementation, the design must settle:

- the authoritative records and their relationships;
- the lifecycle for creating, updating, and closing an investigation;
- how attempts and results update investigation progress;
- how existing EvidenceRecords are linked and retrieved;
- how Working Context is selected, bounded, and explained;
- what is persisted in graph state versus durable storage;
- how state is restored after an invocation or process restart;
- which controls are deterministic and which interpretations may be LLM-assisted.

The four responsibilities above are a starting decomposition, not a final schema or a commitment to four separate storage systems.

---

### 17.8 Current source status: Evidence retention and TaskPlan-memory coupling

The current source was rechecked after the original investigation. This section records the current implementation separately from the target architecture decisions above.

**Evidence retention:**

- The shared `execute_selected_capability()` operation calls `retain_agentic_loop_evidence()` for returned capability results.
- `build_agentic_loop_evidence()` constructs the EvidenceRecord from the original capability result and its ToolResultRecord metadata.
- `retain_agentic_loop_evidence()` obtains the workspace-scoped store through `get_workspace_evidence_store(workspace_root)` and persists the record under the current thread.
- The current store is `SQLiteEvidenceStore`, with a database path derived from the resolved workspace identity under the application's user-data directory. This replaces the earlier description of active-loop Evidence retention as process-local.
- After persistence, the operation calls `index_persisted_evidence()` as a best-effort projection. Indexing failure is logged and does not undo Evidence persistence or change a successful capability outcome.
- The Agentic Loop still does not call `process_tool_result()` or `extract_evidence()`. Its direct Evidence-retention path is connected, but it remains distinct from the shared Runtime Processing Pipeline.

Accordingly, the original report's claim that active Agentic Loop results are not written to EvidenceStore is superseded. The remaining question is whether the dedicated Evidence path should stay specialized or be aligned with the shared result-processing pipeline. That is not an absence-of-retention issue.

**Existing TaskPlan-memory coupling:**

The current `agentic_loop_context.py` still reads the `active_memory` state value and renders an "Active Task Memory" section in the Agentic Loop prompt context. It also formats `task_plan` and `execution_memory` into that context. The shared capability operation also carries an `active_memory` value through its result structure.

This current-source observation must be distinguished from the target architecture decision:

- **Target architecture:** the Agentic Loop's dedicated memory architecture must not depend on or reuse TaskPlan-oriented `ActiveTaskMemory`.
- **Current implementation:** the Agentic Loop context builder still consumes the active-memory state value and includes TaskPlan-related context fields.
- **Implementation implication:** a later source change will need to remove or replace these TaskPlan-oriented memory/context dependencies as part of the dedicated Agentic Loop memory design. This report amendment does not make that code change.

The exact scope of decoupling remains to be established during implementation analysis. The presence of task_plan and execution_memory in the existing context does not, by itself, decide whether each field should be removed, transformed, or replaced.

---

## 18. Status and Scope of This Amendment

This amendment records the subsequent architectural discussion and supersedes the earlier open suggestion that `ActiveTaskMemory` might serve as the Agentic Loop's working projection.

**Current design position:**
- Investigation State / Decision Continuity remains a proposed new responsibility for the Agentic Loop.
- The Agentic Loop will have a dedicated memory architecture.
- TaskPlan-oriented `ActiveTaskMemory` is excluded from that architecture.
- Action History, Knowledge/Evidence, and Working Context are identified as additional logical responsibilities to design alongside Investigation State.
- The existing Prototype 3 Evidence Store and Retrieval responsibilities remain; ownership must not be duplicated.
- The four-part decomposition is conceptual and requires detailed contract design.
- Design and implementation are to proceed together in incremental, testable slices; the project must not wait for every architectural detail to be settled before coding.
- Each slice requires an agreed minimal contract, source-grounded implementation, focused tests, and a report update.
- The current branch contains the Investigation domain models and focused tests under the investigator package. The user reports 22 focused tests pass; that test result has not been independently rerun during this report update.
- A dedicated Investigation Agent has since been proposed as a separate companion component to the Main Agentic Loop; the user selected a concurrent, event-driven operating model. See Section 19.
- The user selected explicit runtime/event-policy interpretation triggers (Case B) for the initial implementation. The agreed initial six-event set and trigger choices are recorded in Section 19.8.
- Automatic internal retry representation is explicitly deferred until a concrete implementation case requires it.

**Unchanged constraints:**
- The existing R1.3-C gate remains unchanged and in progress as previously recorded.
- This amendment does not waive, reorder, or mark complete any Prototype 3 requirement.
- This amendment does not authorize changes to the runtime, graph, memory models, or persistence implementation.


---

## 19. Dedicated Investigation Agent: Concurrent Event-Driven Companion

### 19.1 Architectural proposal

A subsequent discussion introduced a dedicated **Investigation Agent** that operates alongside the Main Agentic Loop and continuously maintains the Investigation State.

This is a change in architectural shape from the earlier idea of making a single LLM call to generate initial Questions before the Agentic Loop begins. Initial Question generation remains necessary, but it becomes part of the Investigation Agent's startup responsibility rather than defining the whole feature.

The proposed responsibility split is:

| Component | Primary responsibility |
|---|---|
| Main Agent (Agentic Loop) | Pursue the user's objective: choose actions/capabilities, execute them, inspect results, and decide what to do next |
| Investigation Agent | Interpret the objective and the evolving runtime activity; propose changes to Questions, Findings, uncertainty, and Investigation status |
| Investigation State Manager / deterministic domain boundary | Validate and apply accepted state changes while enforcing domain invariants |
| EvidenceStore | Remain the authoritative owner of source-grounded EvidenceRecords; the Investigation Agent references evidence rather than duplicating it |

The Investigation Agent is a separate architectural component. It is not merely an initialization function, a new prompt inside the Main Agent, or another name for the Investigation State data model.

### 19.2 Execution model decision: concurrent and event-driven

**Decision: Use a concurrent, event-driven Investigation Agent alongside the Main Agent.**

The user selected this operating model rather than a sequential observer that is called inline after each Main Agent action.

Under this model, the Main Agent publishes structured runtime events as meaningful lifecycle transitions occur. The Investigation Agent consumes those events while the Main Agent continues its own work. It uses semantic interpretation to determine whether the Investigation State should change and, where appropriate, emits a structured update proposal.

Illustrative event categories include:

- Investigation/run start, carrying the objective and invocation identity.
- Main-Agent decision recorded, carrying the selected action and its operational rationale.
- Capability execution started.
- Capability completed, failed, or was blocked, with bounded result metadata and references.
- Observation created or updated.
- Evidence persisted, carrying EvidenceRecord identifiers rather than copied evidence payloads.
- Main-Agent termination, carrying the terminal outcome.

These names are illustrative. The event vocabulary, payload schemas, ordering guarantees, and delivery semantics have not yet been specified.

### 19.3 Authority and state integrity

The Investigation Agent should interpret activity and propose domain changes; it should not gain unrestricted write access to authoritative Investigation collections.

The intended responsibility boundary is:

1. The Main Agent emits events describing decisions and execution lifecycle transitions.
2. The event-driven Investigation Agent consumes relevant events and performs LLM-assisted interpretation.
3. It emits a typed update proposal (for example, add/refine a Question, propose or revise a Finding, or recommend a Question/Investigation status transition).
4. A deterministic state boundary validates the proposal against the Investigation domain contract and applies it through validation-safe aggregate updates.
5. The Main Agent's subsequent decision context receives an appropriate projection of the latest accepted Investigation State.

This preserves the distinction between semantic interpretation and authoritative state mutation. LLM output does not bypass model validation, relationship checks, lifecycle constraints, or evidence-reference integrity rules.

The Investigation Agent must not take over the Main Agent's responsibility for choosing or executing investigative capabilities. Its purpose is to maintain the representation of investigative progress, not to become a second action executor.

### 19.4 Concurrency implications

Concurrent operation means the Investigation Agent can process events independently while the Main Agent continues its loop. It does **not** by itself settle how concurrent updates are made safe.

The implementation design must address at least:

- event ordering and sequence/version information;
- duplicate delivery and idempotent event handling;
- event loss, retries, and recovery after worker failure;
- whether events are processed in order per investigation;
- how competing or stale update proposals are detected;
- serialized/atomic application of Investigation State changes;
- how the Main Agent obtains a sufficiently fresh Investigation State before constructing its next decision context;
- how the Investigation Agent is drained or finalized when the Main Agent terminates.

The Main Agent and Investigation Agent should not independently mutate the same Investigation object without a defined consistency mechanism. A concurrent worker can produce proposals, while a single state manager or equivalent serialized boundary owns authoritative application.

A synchronization point may still be required before a Main-Agent decision that depends on a pending Investigation update. The existence and scope of such a barrier are open design details; they do not change the selected concurrent event-driven execution model.

### 19.5 Interpretation-trigger policy: explicit event-triggered LLM turns

The design considered two alternatives for deciding when the Investigation Agent invokes semantic interpretation:

- **Alternative A:** The Investigation Agent consumes the event stream and decides for itself whether an event or accumulated event sequence warrants an LLM turn.
- **Alternative B:** The runtime/event policy identifies event types or event combinations that trigger an Investigation Agent LLM turn. The Investigation Agent interprets the triggering event payload together with relevant investigation context.

**Decision: Adopt Alternative B for the initial implementation.**

The runtime/event policy will define explicit interpretation triggers. The Investigation Agent remains responsible for semantic interpretation and for proposing Investigation State changes; it does not become responsible for scheduling its own LLM turns.

The decision is motivated by implementation predictability and testability. The event contracts, concurrency behavior, and state-update boundaries are still being established. Giving the Investigation Agent an additional adaptive decision mechanism for scheduling its own LLM calls would add another layer of behavior before the basic lifecycle has been validated.

**This does not mean invoking the LLM for every event.** The trigger policy should identify meaningful event types or event combinations, and it should support batching related events so that one interpretation turn can consider accumulated context. Routine events may be consumed, recorded, or coalesced without causing an LLM call.

For example, the runtime may publish action-selected and capability-started events without triggering interpretation, while a capability completion/failure or evidence-persisted event may trigger an interpretation turn. The initial trigger set is now recorded in Section 19.8. Exact typed payload schemas, batching/coalescing rules, event ordering, and delivery semantics remain to be specified.

The Investigation Agent still determines what the triggering information means, whether Questions or Findings should change, and what update proposal to emit. The deterministic state boundary validates and applies accepted proposals.

This choice is for the initial implementation. The trigger policy may be revisited if runtime evidence shows that fixed event triggers systematically miss meaningful progress or cause unnecessary LLM invocations.

### 19.6 Relationship to the earlier initial-Question decision

Section 15.23 records the decision to use LLM semantic interpretation to propose initial Questions. That decision remains in force.

The new architecture refines its placement:

- On investigation start, the Investigation Agent receives the objective and proposes the initial Question set.
- The deterministic domain layer constructs and validates the Investigation aggregate.
- During the run, subsequent events allow the Investigation Agent to propose additional Questions, refine the investigation's interpretation, and update Findings/statuses as evidence and outcomes accumulate.
- The initial Question set is therefore a starting state maintained by a continuing companion, not a static plan that the Main Agent is expected to maintain by itself.


### 19.7 Current design status and implementation boundary

**Agreed:**
- The Investigation Agent is a separate architectural component.
- It operates concurrently alongside the Main Agent.
- Communication is event-driven.
- It uses LLM-assisted semantic interpretation to propose updates to the Investigation State.
- Deterministic validation/application remains responsible for authoritative state integrity.
- Initial Question generation is part of the Investigation Agent's startup responsibility.
- The user selected explicit runtime/event-policy interpretation triggers (Case B), with the accepted six-event set recorded in Section 19.8.
- The LangGraph implementation is the single authoritative Main Agent loop. Complex execution remains deferred to the user's separate design.

**Implemented in the current branch and reviewed at source level (Slice 2A):**
- Typed event models are present in `agents/terminal/agentic_loop/events/event_models.py`.
- Event-log append and sequence helpers are present in `agents/terminal/agentic_loop/events/event_publisher.py`.
- `TerminalState` contains the invocation-scoped Investigation ID and event log, plus the current Main-Agent decision ID and decision sequence.
- `task_initializer_node()` creates an invocation-scoped Investigation ID and appends `INVESTIGATION_STARTED` as event sequence 1.
- `agentic_loop_decision_node()` appends `AGENT_DECISION_RECORDED` after each successful structured Main-Agent decision, assigning a decision ID and decision sequence.
- Focused event-model tests are present in `agents/terminal/agentic_loop/investigator/test_event_models.py`; event-publisher tests are present in `agents/terminal/agentic_loop/events/test_event_publisher.py`.

The user reports that the focused event tests pass. The full Terminal Agent test suite was not run for this slice, by deliberate scope choice. The source changes were inspected in the current branch, but the tests were not independently executed during this review.

**Still open:**
- Runtime publication of `CAPABILITY_ATTEMPT_ANALYZED` and `AGENTIC_LOOP_TERMINATED`; the two capability-start/block events are now present in the capability node.
- Event batching/coalescing and delivery guarantees for the concurrent Investigation Agent consumer.
- Idempotency and recovery behavior when events are delivered more than once or a consumer fails.
- The exact ownership/API of the Investigation State Manager.
- Concurrency control and update conflict handling.
- Freshness/synchronization requirements before Main-Agent decisions.
- Failure recovery, shutdown, and finalization behavior.
- How observations, Action History records, and EvidenceRecord references are projected into the Investigation Agent's bounded context.

**Implementation status:** The event schema/publisher foundation, the first two LangGraph event publications, and capability-start/pre-execution-block event recording are present in the current branch. Analyzed-result and loop-termination publication, the concurrent Investigation Agent worker, event dispatch/queue, Investigation aggregate initialization, update proposals, and authoritative state application are not yet implemented.

### 19.8 Agreed initial event set and interpretation triggers

The user reviewed and accepted the proposed six-event initial contract, including **DECISION_BLOCKED as an Investigation Agent interpretation trigger**.

The initial event set is:

| Event | Meaning | Triggers Investigation Agent LLM? |
|---|---|---:|
| INVESTIGATION_STARTED | A new invocation-scoped Investigation is beginning; carries its identity, conversation thread, and objective. | Yes — generate initial Questions. |
| AGENT_DECISION_RECORDED | The Main Agent selected an action and recorded its concise operational rationale. | No. |
| CAPABILITY_ATTEMPT_STARTED | A selected capability has passed pre-execution checks and is actually beginning execution. | No. |
| CAPABILITY_ATTEMPT_ANALYZED | The capability's outcome has been processed into a bounded ObservationRecord and linked result/evidence references. | Yes. |
| DECISION_BLOCKED | A selected action was prevented from executing; no execution attempt is created. | Yes. |
| AGENTIC_LOOP_TERMINATED | The Main Agent's loop has reached a terminal outcome. | Yes — final Investigation assessment. |

These event names and trigger choices are the agreed initial set. Typed payload/envelope models and event-batch validation are now defined in `agents/terminal/agentic_loop/events/event_models.py`. Runtime publication of the four capability/termination events and batching/coalescing behavior for the concurrent consumer remain to be implemented.

**Section 15 constraints applied to the event contract:**

- Section 15.3: each event belongs to one invocation-scoped Investigation and must carry its investigation_id; thread_id remains a separate conversation identifier.
- Sections 15.4–15.5: decision events must preserve every actual Main-Agent capability-selection decision and its concise operational rationale, not only exceptional decisions.
- Section 15.6: a new Agent-selected retry or alternative action is a new decision. Its event must not be represented as another attempt under the previous decision.
- Section 15.7: CAPABILITY_ATTEMPT_STARTED is emitted only at the actual execution boundary. A pre-execution block is represented by DECISION_BLOCKED and has no attempt identifier.
- Section 15.18: loop termination is an input to final Investigation assessment, not proof that the Investigation is COMPLETED.
- Section 15.20: capability-result events carry EvidenceRecord references such as evidence_id; they do not duplicate the EvidenceStore's source material.
- Section 15.23: the Investigation Agent's handling of INVESTIGATION_STARTED includes LLM-proposed initial Questions, followed by deterministic aggregate construction and validation.

**Relationship to the existing Agentic Loop records:**

The event contract should reuse or reference the existing AgenticLoopDecision, ToolResultRecord, and ObservationRecord information where appropriate. It must not conflate their existing sequence fields with a new event sequence or assume that a tool-result sequence is a durable Action History identifier. Stable decision/attempt identifiers and event-envelope sequencing must be specified explicitly in the event-model slice.

**The six events do not replace Action History or Investigation State.** Events communicate what happened; Action History preserves the decision-and-execution record; Investigation State represents the current interpreted progress. The Investigation Agent consumes events and emits update proposals, which the deterministic state boundary validates and applies.

### 19.9 Existing Investigation domain models and new event models

The initial Investigation domain models are located at:

- `agents/terminal/agentic_loop/investigator/investigation_models.py`
- `agents/terminal/agentic_loop/investigator/test_investigation_models.py`

These files remain the domain-model foundation agreed in Section 15.22. They define the Investigation aggregate, Question and Finding entities, statuses, identifiers, and aggregate-local relationship validation.

The event contract is a separate model concern:

- **Investigation domain models** represent current authoritative investigation state.
- **Event models** represent immutable facts published by the Main Agent/runtime.
- **Investigation update proposals** represent the Investigation Agent's suggested changes after LLM interpretation.
- **The deterministic state boundary** validates and applies accepted proposals to the Investigation aggregate.

Event models must not replace or be folded into the Investigation aggregate. Likewise, the event stream is not itself the durable Action History. It supplies structured facts from which Action History can be maintained and Investigation State can be interpreted.

The current package separation is:

- Investigation domain models remain in `agents/terminal/agentic_loop/investigator/investigation_models.py`.
- Event payload/envelope models live in the sibling package `agents/terminal/agentic_loop/events/event_models.py`.
- Event-log append and sequence helpers live in `agents/terminal/agentic_loop/events/event_publisher.py`.

This separation is intentional: the `investigator` package owns the domain representation of current investigative progress, while the `events` package defines immutable runtime facts and event-log operations. Do not create a duplicate Investigation aggregate inside the event package.

### 19.10 Main Agent loop and event-publishing boundary

The user's clarification establishes the **LangGraph implementation as the single authoritative Main Agent loop** for this architecture. The graph was intentionally made the main loop while complex execution remains outside the current scope and is reserved for a separate design.

The earlier description of `agentic_loop_runner.py` as a second, alternative execution path was incorrect for the project architecture and must not guide the event design. The presence of helper/runner code in the repository does not establish a second main loop or authorize a parallel orchestration design.

Accordingly:

- `runtime_graph.py` and its Agentic Loop nodes are the source of truth for Main Agent orchestration.
- The six accepted Investigation events are designed for this LangGraph loop.
- Event contract types and reusable event-construction/publishing helpers live in the sibling `events` package; integration follows the LangGraph lifecycle and its actual node/operation boundaries.
- Do not introduce or optimize a separate standalone main-loop path as part of this work.
- Complex execution and its separate architecture remain explicitly deferred. Do not alter, implement, or infer its handoff semantics while implementing the Investigation Agent event contract.

The event-model foundation is in place and remains separate from graph wiring. Slice 2A then connected only `INVESTIGATION_STARTED` and `AGENT_DECISION_RECORDED` to the authoritative LangGraph loop. The next slice should instrument the capability lifecycle and terminal boundary without introducing the Investigation Agent consumer yet.


### 19.11 Slice 2A review: initial LangGraph event publication

This review covers the first runtime integration slice after the event-model and event-publisher foundation.

**Source-level verification:**

1. `agents/terminal/state.py` imports the event union from `agents.terminal.agentic_loop.events.event_models` and declares:
   - `agentic_loop_investigation_id`;
   - `agentic_loop_investigation_events`;
   - `agentic_loop_current_decision_id`;
   - `agentic_loop_current_decision_sequence`.

2. `agents/terminal/nodes/task_initializer.py`:
   - creates a new UUID-style Investigation ID for the invocation;
   - constructs `InvestigationStartedEvent` with the current `thread_id` and original objective;
   - initializes the event log with that event at sequence 1;
   - resets the current decision identity/sequence.

3. `agents/terminal/agentic_loop/agentic_loop_nodes.py`:
   - publishes a decision event after `decide_next_action()` returns a valid structured decision;
   - creates a new `decision_id` for each successful decision;
   - increments the decision sequence from the existing decision counter;
   - assigns the next event sequence from the event log;
   - returns the updated event log and current decision identity in the LangGraph state update.

4. `agents/terminal/agentic_loop/events/event_publisher.py`:
   - returns a new event list rather than mutating the existing list;
   - enforces a single Investigation ID within the append operation;
   - rejects duplicate event IDs;
   - enforces contiguous sequence allocation for the complete event log.

**Tests and verification boundary:**

The repository contains focused event-model tests at `agents/terminal/agentic_loop/investigator/test_event_models.py` and event-publisher tests at `agents/terminal/agentic_loop/events/test_event_publisher.py`. The user reports that the event tests pass. The full Terminal Agent suite was intentionally not run for this slice. There are not yet dedicated node-level integration tests proving that `task_initializer_node()` and `agentic_loop_decision_node()` publish the expected events when executed through the graph. Those should be added as integration coverage when the event-publishing lifecycle is extended.

**Known limitation retained for a later slice:**

`AgentDecisionRecordedEvent` supports `question_ids`, but the current LangGraph decision node does not populate them. The Investigation aggregate and initial Question generation are not yet wired into runtime state. Therefore, decision-to-question associations remain empty/unavailable at this stage; this is not treated as evidence that a decision is unrelated to a question. The association should be supplied once Investigation initialization and the relevant decision-context contract are integrated.

**Slice 2A status: USER REPORTS FOCUSED EVENT TESTS PASS; SOURCE CHANGES VERIFIED IN THE CURRENT BRANCH.**

The slice is complete for its deliberately narrow scope: the LangGraph loop now records investigation start and successful Main-Agent decisions. Capability-start, blocked-decision, analyzed-result, and loop-termination events remain for the next runtime instrumentation slice.


### 19.12 Slice 2B review: capability start and blocked-decision instrumentation

The user reports that the focused tests for Slice 2B pass. The current GitHub branch was inspected at source level. The full Terminal Agent suite was not requested and was not run during this review.

**Verified in the current branch:**

1. `TerminalState` now declares:
   - `agentic_loop_attempts_made`;
   - `agentic_loop_pending_decision_id`;
   - `agentic_loop_pending_attempt_id`;
   - `agentic_loop_pending_attempt_sequence`.

2. `task_initializer_node()` resets these fields for each invocation.

3. `execute_selected_capability()` accepts an `on_attempt_started` callback. It invokes the callback after capability lookup and entry into the workspace scope, immediately before `capability.ainvoke()`. It distinguishes:
   - a capability that actually started and raised an exception;
   - a capability that returned a result;
   - a pre-execution failure where no attempt started.

4. `agentic_loop_capability_node()`:
   - emits `DECISION_BLOCKED` for the repeated-action guard;
   - creates a stable attempt ID and attempt sequence for a candidate execution;
   - creates `CAPABILITY_ATTEMPT_STARTED` from the execution-boundary callback;
   - appends that start event to the invocation event log after the shared capability operation returns;
   - increments the attempt counter only when the callback ran;
   - emits `DECISION_BLOCKED` when capability lookup or runtime preparation prevents execution;
   - retains the decision/attempt links for the pending analyzer stage after a real attempt.

**Review findings / remaining issues:**

1. **The analyzer node has not yet been updated in the current branch snapshot.** Its current implementation still only replaces the provisional ObservationRecord and clears `agentic_loop_pending_tool_result` and `agentic_loop_pending_tool_result_sequence`. It does not append `CAPABILITY_ATTEMPT_ANALYZED`, and it does not clear `agentic_loop_pending_decision_id`, `agentic_loop_pending_attempt_id`, or `agentic_loop_pending_attempt_sequence`. Therefore Slice 2B is not complete end-to-end in the branch snapshot available for review. The next corrective patch must add the analyzed event and clear all pending attempt metadata at that boundary.

2. **The new callback test file is not present in the current GitHub branch snapshot.** The user reports that the tests pass locally; the added file `agents/terminal/agentic_loop/events/test_capability_attempt_callback.py` could not be inspected remotely. This is a review visibility limitation, not a claim that the user's local test failed.

3. **Attempt-start recording is currently deferred until the capability operation returns.** The callback creates the `CapabilityAttemptStartedEvent` at the correct execution boundary, but the event is appended to the LangGraph state log only after `execute_selected_capability()` returns. This is adequate for the current invocation-local event log, but it does not yet let a concurrent Investigation Agent consume the start event while a long-running capability is still executing. Actual live dispatch will require a publisher/sink that can deliver the event from the callback boundary.

4. **Workspace context cleanup edge case:** `result_was_returned` is set after the `with workspace_scope(...)` block exits. If `capability.ainvoke()` returns successfully but the workspace context manager's exit logic raises, the code classifies the result as an execution exception and does not preserve the returned payload. This is uncommon but is a real boundary ambiguity. Set `result_was_returned = True` and retain `raw_result` immediately after the await, inside the context manager, before its exit can raise; then distinguish cleanup failure from capability failure if that case is explicitly surfaced.

**Test status:** The user reports all focused tests pass. The callback test source is not visible in the current remote branch snapshot, so its coverage cannot be independently assessed here. No full-suite result is claimed.

**Slice 2B status: PARTIALLY VERIFIED; NOT YET COMPLETE IN THE CURRENT BRANCH SNAPSHOT.** Capability-start and pre-execution-block event recording are present. The analyzed-result event is still missing from the analyzer node and pending attempt metadata is not yet cleared there. Correct these before treating the six-event lifecycle as fully instrumented.


### 19.13 Slice 2B corrective review: analyzed-result publication and result preservation

The user reports that all focused tests for the corrective patch pass. The current GitHub branch was inspected at source level after the changes became visible. The full Terminal Agent suite was not run as part of this review.

**Verified in the current branch:**

1. `agentic_loop_tool_analyzer_node()` now publishes `CAPABILITY_ATTEMPT_ANALYZED` after it has constructed the final ObservationRecord for a real capability attempt.
2. The analyzer links the event to the pending `decision_id` and `attempt_id`, includes the capability outcome/completeness, the analyzed observation, and artifact/evidence references or storage/execution errors where available.
3. The analyzer rejects inconsistent pending decision/attempt identity, a missing attempt sequence, a missing ToolResultRecord for a real attempt, and a `NOT_ATTEMPTED` outcome being represented as an analyzed execution attempt.
4. The analyzer clears all pending capability-result and attempt-linkage fields after successful processing, including `agentic_loop_pending_decision_id`, `agentic_loop_pending_attempt_id`, and `agentic_loop_pending_attempt_sequence`.
5. `execute_selected_capability()` now captures `raw_result` and marks the result as returned immediately after `capability.ainvoke()` completes, while still inside the workspace context. If workspace cleanup then raises, the capability outcome remains `RETURNED`; the original payload is still persisted/retained and the observation/action summary records the cleanup warning. The cleanup failure is no longer misclassified as a capability execution exception.

**Focused tests visible in the branch:**

- `events/test_capability_analyzed_event.py` covers returned results, raised execution exceptions, and the rule that pre-execution blocks do not produce analyzed-attempt events. It also verifies pending-state cleanup.
- `events/test_capability_workspace_cleanup.py` covers preservation of a successfully returned payload when workspace context cleanup subsequently fails.
- The user reports that all focused tests pass. Test execution was not independently performed during this source review, and no full-suite result is claimed.

**Known limitation retained:**

The capability-start callback constructs the start event at the actual execution boundary, but the current LangGraph node appends it to the invocation-local event log after `execute_selected_capability()` returns. This is sufficient for the current state-log implementation. It does not provide live delivery to a concurrently running Investigation Agent during a long-running capability. A future event sink/dispatch design is still required for live concurrent consumption.

**Slice 2B status: COMPLETE FOR THE CURRENT INVOCATION-LOCAL EVENT-LOG SCOPE.** Capability start, pre-execution block, analyzed outcome publication, pending-state cleanup, and workspace-cleanup result preservation are present in the current branch. Live event delivery and graph-level integration coverage remain future work; neither is required to close this narrow slice.


### 19.14 Slice 2C review: Main-Agent termination event publication

The user reports that all focused tests for Slice 2C pass. The current GitHub branch was inspected at source level after the changes became visible. Test execution was not independently performed during this review, and no full Terminal Agent suite result is claimed.

**Verified in the current branch:**

1. `agentic_loop_terminal_node()` constructs or reuses the final `AgenticLoopResult` before publishing the terminal event.
2. It requires an initialized Investigation ID and an event log that begins with the matching `INVESTIGATION_STARTED` event.
3. It publishes `AGENTIC_LOOP_TERMINATED` with the terminal status, decision count, final response or clarification question, rationale, completion evidence, and error payload.
4. It appends the event through the shared event-publisher helper, preserving contiguous event sequencing and the single-investigation constraint.
5. It protects terminal-node retries/resumes: an existing terminal event is reused only when its payload matches the current result, and it must remain the final event in the log. Multiple terminal events or a mismatched/non-final existing event are rejected.
6. The node returns the updated event log alongside the terminal result and user-facing output. The existing distinction between Main-Agent termination and authoritative Investigation completion is preserved.

**Focused tests visible in the branch:**

- `events/test_terminal_event_publication.py` covers FINISHED, CLARIFICATION_REQUIRED, COMPLEX_EXECUTION_REQUESTED, and missing-decision/FAILED outcomes.
- It verifies a single terminal event, final event position, retry idempotency, and rejection of a mismatched existing terminal payload.
- The user reports all focused tests pass. The tests were not independently executed during this source review.

**Review note:** The tests verify terminal status and core event identity, but could assert more of the status-specific payload fields (for example, final_response, clarification_question, rationale, completion_evidence, and error). This is a coverage improvement, not a blocker to the current slice: the source maps those fields directly from the validated `AgenticLoopResult` into the event.

**Slice 2C status: COMPLETE FOR THE CURRENT INVOCATION-LOCAL EVENT-LOG SCOPE.** All six agreed event types now have Main-Agent publication points in the LangGraph lifecycle. This does not yet implement live event delivery, event batching/consumption, or the concurrent Investigation Agent.


**Additional repository consistency finding:** During the same review, the existing `agents/terminal/agentic_loop/investigator/test_event_models.py` was inspected. Its imports still reference `agents.terminal.agentic_loop.investigator.event_models`, but the event model implementation is located at `agents.terminal.agentic_loop.events.event_models`; the former module path is absent in the current branch. This test module will fail to import when collected unless its import path is corrected. The Slice 2C focused command did not include this older test module, which explains why the user's reported passing result does not establish that this stale test file is healthy. Correct the import path before relying on that test module or claiming the broader event-model test set passes.


### 19.15 Slice 3A review: initial-question proposal contract and deterministic Investigation factory

The user reports that all focused Slice 3A tests pass. The current GitHub branch was inspected at source level. Test execution was not independently performed during this review.

**Verified in the current branch:**

1. `InitialInvestigationQuestionsProposal` is a distinct, strict Pydantic proposal model. It requires at least one question, rejects blank entries, and normalizes surrounding whitespace. It does not accept additional fields.
2. `create_initial_investigation()` is deterministic and does not invoke an LLM. It requires validated `InvestigationStartedEvent` and `InitialInvestigationQuestionsProposal` instances.
3. The factory copies `investigation_id`, `thread_id`, and `objective` from the start event rather than accepting duplicate caller-supplied identity metadata.
4. It constructs new `InvestigationQuestion` entities, allowing the domain model to assign IDs and OPEN status, and constructs an ACTIVE Investigation with an empty Finding collection. The Investigation model validates the resulting aggregate.
5. The focused factory tests cover proposal validation/normalization, strict extra-field rejection, deterministic metadata ownership, status defaults, empty initial Findings, UUID generation, and rejection of unvalidated input types.
6. The event-model test has been relocated to `agents/terminal/agentic_loop/events/test_event_models.py` and its import now points to the sibling `events.event_models` module. This resolves the stale import path reported during the Slice 2C review; the old `investigator/test_event_models.py` path is absent.

**Review note:** The proposal validator does not reject repeated question text (including exact duplicates after whitespace normalization), and it does not impose an operational upper bound on the number of proposed Questions. Neither issue invalidates the current deterministic factory contract, but duplicate-question validation should be added before treating LLM-generated proposals as a robust input boundary. A semantic near-duplicate check is outside the deterministic model's responsibility.

**Slice 3A status: COMPLETE FOR THE PROPOSAL-MODEL AND DETERMINISTIC-FACTORY SCOPE.** The LLM call, prompt, event handler, retry policy, and concurrent event delivery remain outside this slice.


### 19.16 Slice 3B review: Investigation Agent startup handler

The user reports that all focused Slice 3B tests pass. The current GitHub branch was inspected at source level. Test execution was not independently performed during this review.

**Verified in the current branch:**

1. `InitialInvestigationQuestionsProposal` now normalizes surrounding whitespace and rejects case-insensitive exact duplicate question strings after normalization. Semantic near-duplicate detection is intentionally not attempted by this deterministic validator.
2. `INVESTIGATION_INITIAL_QUESTIONS_PROMPT` defines the Investigation Agent's narrow startup responsibility: propose investigation questions, not actions, tools, answers, Findings, IDs, statuses, or an execution plan.
3. `handle_investigation_started()` accepts only an `InvestigationStartedEvent`, requires an explicit non-empty model selection, builds the prompt from the event's original objective, and calls the existing `call_nvidia()` interface with `InitialInvestigationQuestionsProposal` as its structured-output model.
4. The handler rejects an unexpected output type and passes a validated proposal plus the original event to the deterministic factory.
5. The factory remains the sole constructor of the authoritative Investigation aggregate. Its identity, thread, and objective originate from the start event; Question IDs and OPEN statuses are generated by the domain layer; the Investigation starts ACTIVE with no Findings.
6. LLM/provider errors propagate. The handler does not fabricate a placeholder Question or return an incomplete aggregate when generation fails.
7. Model selection, retry/recovery policy, event dispatch, concurrent execution, and persistence remain explicitly deferred; the mandatory model parameter avoids inventing a model-selection policy.

**Focused tests visible in the branch:**

- `investigator/test_investigation_agent.py` covers the structured call contract, successful construction, invalid event type, missing model, unexpected LLM output, and propagation of provider failure.
- `investigator/test_investigation_factory.py` includes the normalized duplicate-question rejection test.
- The user reports all focused tests pass. Test execution was not independently performed during this source review.

**Review note:** The handler currently accepts any correctly typed `InvestigationStartedEvent` without separately enforcing that its event_sequence is 1. The event model itself defines the event payload, while the event publisher and event-log lifecycle enforce ordering. The handler is a typed event handler, not a second event-log validator; this is acceptable for the current isolated handler scope.

**Slice 3B status: COMPLETE FOR THE INVESTIGATION-STARTED HANDLER SCOPE.** A valid start event and structured LLM proposal produce one validated Investigation aggregate. No event consumer, worker, retry policy, persistence, or concurrent event delivery is claimed.


### 19.17 Slice 3C review: append-only deterministic Investigation updates

The user reports that all focused Slice 3C tests pass. The current GitHub branch was inspected at source level. The test file `agents/terminal/agentic_loop/investigator/test_investigation_updates.py` was not present at the inspected branch path, so its contents and assertions could not be independently reviewed. Test execution was not performed during this review.

**Verified in the current branch:**

1. `InvestigationUpdateProposal` and `InvestigationFindingProposal` are distinct strict Pydantic proposal models. They reject extra fields, normalize/reject blank text and UUID references, reject duplicate references/question text, and require at least one proposed change.
2. The proposal does not permit the LLM to assign Finding IDs or statuses. The deterministic boundary creates new Questions as `OPEN` and new Findings as `PROPOSED`.
3. `apply_investigation_update()` requires domain/proposal instances, reconstructs the existing Investigation from its serialized data to re-run aggregate validation, and accepts updates only while the Investigation is `ACTIVE`.
4. The boundary rejects Question content already present in the aggregate, rejects Finding references to unknown Questions or Findings, and constructs a replacement aggregate rather than mutating the input object.
5. The original aggregate remains the source used for copying. New Questions/Findings are accumulated locally and only included in the replacement after proposal-level checks pass; final aggregate reconstruction re-runs internal relationship validation.
6. Existing Questions, Findings, statuses, identifiers, and evidence references are carried forward unchanged. Existing Finding statuses are not changed in this slice.

**Scope limitations / follow-up:**

1. Evidence IDs are currently treated as opaque strings and checked for non-empty/duplicate values by the proposal/domain models. The update boundary does not query EvidenceStore to confirm that each referenced EvidenceRecord exists. This is consistent with the slice's stated no-store-lookup scope, but it means external evidence-reference integrity is not yet enforced at this boundary. A later state-manager/application service must resolve this through the EvidenceStore contract without making the Pydantic aggregate itself perform I/O.
2. New Findings can link only to Questions and Findings already present in the current aggregate. They cannot reference Questions/Findings being created in the same proposal because those IDs are assigned by the deterministic boundary. This is an intentional first-slice restriction.
3. The append-only implementation does not yet update Question, Finding, or Investigation statuses. The next design step must define transition contracts and audit requirements before status mutation is added.
4. Related Finding references are currently opaque same-aggregate links. The status-transition design must define how a `SUPERSEDED` Finding identifies the replacing Finding and how the replacement links back to the earlier record.
5. The current `test_investigation_updates.py` source was not visible at the inspected branch path. The user's passing test report is recorded, but test coverage cannot be independently confirmed until the test file is visible in the branch.

**Slice 3C status: COMPLETE FOR THE APPEND-ONLY, AGGREGATE-LOCAL UPDATE SCOPE, SUBJECT TO THE EXTERNAL EVIDENCE-REFERENCE VALIDATION LIMITATION ABOVE.** No Question/Finding/Investigation status-transition behavior, Action History audit persistence, EvidenceStore lookup, event dispatch, or concurrency control is claimed.


### 19.18 Draft design: Investigation status-transition contract (pending user agreement)

This section proposes the next domain contract. It is a design proposal, not an implementation decision until the user reviews and agrees.

#### A. Slice 3C source review

The current branch contains the append-only proposal types and `apply_investigation_update()`.

Verified behavior:
- Proposals reject extra fields and require at least one append operation.
- The LLM cannot assign domain IDs or statuses for new Questions and Findings.
- The update function reconstructs and revalidates the existing aggregate before use.
- It accepts only ACTIVE Investigations, rejects duplicate Question content and unresolved in-aggregate references, constructs a new aggregate, and does not mutate the input.
- Existing statuses and records remain unchanged in this slice.

Limitations:
- `test_investigation_updates.py` was not present at the inspected branch path. The user reports all tests pass, but the test source and exact assertions could not be independently reviewed.
- Evidence IDs are treated as opaque references; existence in EvidenceStore is not checked here.
- New Findings can link only to Questions/Findings already present in the aggregate, not entities created in the same proposal.
- The current model's `related_finding_ids` does not encode the direction or meaning of a relationship such as supersession.
- Question duplicate checks use trimming plus case-folding but do not collapse repeated internal whitespace. Exact text normalization can be hardened separately; semantic near-duplicate detection remains an LLM responsibility.

**Slice 3C review status: SOURCE IMPLEMENTATION VERIFIED; USER REPORTS TESTS PASS; TEST FILE NOT VISIBLE IN THE REVIEWED BRANCH.** The append-only scope is complete; the above limitations remain explicit.

#### B. General transition rules

1. The Investigation Agent may propose a transition, but the deterministic update boundary owns the current status.
2. Every accepted transition must include a non-empty rationale and references to the triggering event(s). Evidence references are required when the transition claims evidential support or contradiction.
3. No-op transitions (from a status to itself) are rejected. Adding evidence or context without a status change is a separate append-only update.
4. Transition proposals include the expected current status. A stale proposal is rejected rather than silently applied to a different state.
5. The full multi-entity update is validated and applied atomically: either all proposed additions/transitions pass, or none are applied.
6. Status history must be append-only and inspectable. A current status field is a projection of the latest accepted transition, not the only surviving record of that transition.
7. Deterministic validation enforces structure, allowed edges, entity relationships, and required references. It does not claim to prove the semantic truth of an LLM's interpretation.

#### C. Proposed Question transition matrix

| Current status | Allowed next statuses |
|---|---|
| OPEN | IN_PROGRESS, PARTIALLY_RESOLVED, RESOLVED, BLOCKED |
| IN_PROGRESS | PARTIALLY_RESOLVED, RESOLVED, BLOCKED |
| PARTIALLY_RESOLVED | IN_PROGRESS, RESOLVED, BLOCKED |
| BLOCKED | IN_PROGRESS, PARTIALLY_RESOLVED, RESOLVED |
| RESOLVED | IN_PROGRESS, PARTIALLY_RESOLVED, BLOCKED |

No transition returns a Question to OPEN. Question statuses are not terminal: a RESOLVED Question may be reopened when new evidence, a contradiction, a scope correction, or a newly discovered gap undermines the previous answer. Reopening requires a rationale and a relevant new event/evidence reference; it is not an arbitrary status toggle.

Proposed preconditions:
- PARTIALLY_RESOLVED requires at least one linked Finding that contributes evidence to the Question, plus a rationale describing what remains unresolved.
- RESOLVED requires at least one linked SUPPORTED Finding with evidence references and an explicit resolution rationale. The LLM must also state why no material gap or unresolved contradiction prevents answering the Question.
- BLOCKED requires a concrete blocker description and the condition/dependency that would allow progress to resume.
- Returning from BLOCKED requires evidence or an event showing that the blocker has been removed or that a viable path is available.
- IN_PROGRESS requires a rationale that investigation can proceed; it does not require a Finding.

These are structural and evidence-reference preconditions. The semantic judgement that an answer is sufficient remains an Investigation Agent proposal assessed against supplied evidence/context, not a conclusion mechanically inferred from Finding counts.

#### D. Proposed Finding transition matrix

| Current status | Allowed next statuses |
|---|---|
| PROPOSED | TENTATIVE, SUPPORTED, CONTESTED, SUPERSEDED, RETRACTED |
| TENTATIVE | SUPPORTED, CONTESTED, SUPERSEDED, RETRACTED |
| SUPPORTED | TENTATIVE, CONTESTED, SUPERSEDED, RETRACTED |
| CONTESTED | TENTATIVE, SUPPORTED, SUPERSEDED, RETRACTED |
| SUPERSEDED | none |
| RETRACTED | none |

This preserves the accepted decisions:
- SUPPORTED and CONTESTED are revisable assessments and may transition in either direction when the evidence assessment changes.
- SUPERSEDED and RETRACTED are terminal for an individual Finding record.
- A later recovery/re-establishment creates a new Finding linked to the earlier record; it does not reactivate the old record.

Proposed preconditions:
- TENTATIVE requires a rationale identifying material uncertainty and evidence/context references relevant to the tentative conclusion.
- SUPPORTED requires at least one supporting EvidenceRecord reference and a rationale that no unresolved contradiction is currently known.
- CONTESTED requires at least one credible contradictory/challenging EvidenceRecord reference and an explanation of the conflict.
- Moving from CONTESTED to SUPPORTED requires an explanation of how the conflict was resolved or shown not to apply.
- RETRACTED requires a specific reason the claim is withdrawn, with references to invalidating evidence or an explicit explanation that the original claim lacked adequate support.
- SUPERSEDED requires a replacement Finding in the same atomic update or an already-existing replacement Finding. The replacement must share at least one Question with the old Finding and be at least TENTATIVE or SUPPORTED. The old Finding retains its content, question links, and historical evidence references.

The current flat `evidence_ids` list does not distinguish supporting from contradicting evidence. A transition record should therefore retain separate `supporting_evidence_ids` and `contradicting_evidence_ids`, while the Finding's `evidence_ids` remains the union of its provenance references. EvidenceStore existence checks belong in the application/state-manager boundary, not in the Pydantic domain model.

The current `related_finding_ids` is too ambiguous to establish supersession on its own. Add an explicit directed supersession relationship (for example, `supersedes_finding_ids` on a replacement Finding or a replacement reference in the supersession transition record). Keep `related_finding_ids` for general relationships; do not overload it with hidden direction semantics.

#### E. Proposed Investigation transition matrix

| Current status | Allowed next statuses |
|---|---|
| ACTIVE | BLOCKED, COMPLETED, FAILED |
| BLOCKED | ACTIVE, COMPLETED, FAILED |
| COMPLETED | none |
| FAILED | none |

Proposed preconditions:
- BLOCKED requires an explanation of why no currently viable path can progress the primary objective, plus the relevant blocked Question(s) or external blocker.
- BLOCKED to ACTIVE requires a reason/event showing that a viable path has reopened.
- COMPLETED requires an objective-level rationale and evidence references that support the claim that the original objective has been sufficiently satisfied. Main-Agent termination or exhaustion of actions is not, by itself, sufficient.
- FAILED is reserved for an unrecoverable failure in this invocation. Transient LLM/provider errors should not automatically mark an Investigation FAILED; retry/recovery policy must be applied first.
- COMPLETED and FAILED are terminal for this invocation. A later invocation creates a new Investigation rather than reopening the old one.
- Complex-execution handoff semantics remain explicitly outside this matrix and must not be inferred here.

#### F. Atomic cross-entity consistency

A status update may affect more than one entity. For example, when the only evidence-backed Finding supporting a RESOLVED Question becomes CONTESTED or RETRACTED, the same accepted update must either:
- move the Question back to PARTIALLY_RESOLVED or IN_PROGRESS; or
- provide another eligible SUPPORTED Finding that still supports the Question's resolved answer.

Similarly, superseding a Finding requires the replacement relation and the old Finding's transition to SUPERSEDED to be accepted atomically. A partially applied state in which the old Finding is SUPERSEDED but no valid replacement exists must never be observable.

The exact rule for deciding whether a Finding is the only material support for a Question depends on the evidence-to-finding relationship semantics. The state manager must not infer that every related Finding contradicts another; typed relation semantics are required where contradiction/supersession matters.

#### G. Audit and concurrency requirements for the eventual implementation

The update boundary should evolve to include:
- an aggregate revision number and `expected_revision` on the proposal, so a proposal interpreted from stale state is rejected;
- a proposal/update UUID for idempotent duplicate-delivery handling;
- source event IDs for traceability to the triggering runtime facts;
- append-only status-transition records containing entity type/ID, prior status, new status, rationale, supporting/contradicting evidence references, source event IDs, timestamp, and revision;
- atomic validation/application through one Investigation State Manager. No LLM receives direct mutation access.

This history is domain-state audit, not a replacement for the Main Agent runtime event log or the Action History responsibility. The event log remains facts published by the Main Agent; Action History preserves decisions/attempts; Investigation State and its transition ledger preserve the interpreted current state and how it changed.

#### H. Decision still required before implementation

The main unresolved semantic question is whether an Investigation may become COMPLETED while some nonessential Questions remain OPEN or PARTIALLY_RESOLVED. The recommended position is yes: completion is defined against the original primary objective, not the exhaustion of every exploratory question. In that case the completion proposal must explicitly identify why remaining Questions are non-blocking. If the user instead requires every Question to be RESOLVED, the model will need a separate disposition for Questions that become irrelevant or out of scope; BLOCKED must not be misused as a synonym for cancelled.

**Status: DRAFT FOR USER REVIEW.** No status-transition implementation should begin until the Question/ Finding/Investigation matrices, evidence preconditions, supersession representation, and completion rule are agreed.


### 19.19 Accepted decision: objective-based Investigation completion

The user reviewed and accepted Option A from Section 19.18-H.

**Decision: An Investigation may transition to `COMPLETED` while some Questions remain unresolved, provided every remaining unresolved Question is explicitly identified and justified as non-blocking to the original objective.**

Consequences of this decision:

1. Investigation completion is assessed against the original `objective`, not by requiring every exploratory Question to reach `RESOLVED`.
2. An unresolved Question is not silently marked `RESOLVED`, and it is not mislabelled `BLOCKED` merely to close the Investigation.
3. At completion, the transition assessment must explicitly enumerate each remaining non-resolved Question by its stable `question_id`, preserve its actual current status, and provide a rationale explaining why it does not prevent satisfaction of the primary objective.
4. The completion assessment must state why the original objective is sufficiently satisfied and reference the supporting Finding/Evidence records or other source event references that justify that conclusion.
5. The deterministic boundary validates that every listed non-blocking Question exists in the same Investigation and is not already RESOLVED; it also validates that every unresolved Question is accounted for by the completion assessment. The LLM supplies the semantic rationale; deterministic validation enforces referential completeness and contract structure, not the truth of the reasoning.
6. If any unresolved Question materially blocks satisfaction of the original objective, the Investigation must not be marked COMPLETED. It should remain ACTIVE or become BLOCKED according to the actual lifecycle condition.

The representation of this completion assessment (whether stored as a typed Investigation completion record or embedded in an append-only Investigation transition record) remains to be finalized in the transition-model design. No new Question status is introduced by this decision.

**Decision status: AGREED.** The status-transition implementation must honour objective-based completion and explicit non-blocking dispositions for unresolved Questions.


### 19.20 Accepted decision: typed completion assessment

The user approved the proposed `InvestigationCompletionAssessment` representation from the discussion following Section 19.19.

**Decision: Every transition of an Investigation to `COMPLETED` must carry a dedicated typed completion assessment.** The assessment is part of the Investigation status-transition record, not a free-form field supplied directly on the Investigation Agent's LLM proposal.

The agreed conceptual fields are:

- `objective_satisfaction_rationale`: why the original objective is sufficiently satisfied.
- `supporting_finding_ids`: stable IDs of Findings supporting the completion judgement.
- `supporting_evidence_ids`: references to source-grounded EvidenceRecords supporting the judgement.
- `non_blocking_questions`: explicit entries containing each unresolved Question's `question_id` and a rationale for why it does not prevent satisfaction of the original objective.

**Deterministic validation requirements:**

1. The assessment is mandatory for a transition to `COMPLETED` and forbidden/omitted for unrelated transitions unless a future use case is explicitly designed.
2. Every supporting Finding ID must resolve to a Finding in the same Investigation. The detailed implementation contract should require supporting Findings to be `SUPPORTED`.
3. Every supporting Evidence ID must be referenced by the supporting Findings; EvidenceStore existence is checked at the application/state-manager boundary, not by Pydantic construction.
4. Every Question whose current status is not `RESOLVED` must appear exactly once in `non_blocking_questions`.
5. Every Question listed as non-blocking must belong to the same Investigation and must not currently be `RESOLVED`.
6. The aggregate's Question status values remain unchanged by completion. The assessment must not silently relabel OPEN, IN_PROGRESS, PARTIALLY_RESOLVED, or BLOCKED Questions as RESOLVED.
7. The deterministic layer checks referential integrity and completeness of the assessment. The LLM supplies the semantic explanation; structural validation does not prove that the rationale is true.

The assessment's detailed Pydantic schema and how it is embedded in the transition record are implementation details for the transition-model slice.

**Decision status: AGREED.** Objective-based completion is explicit, auditable, and permitted with unresolved Questions only when each such Question is individually identified and justified as non-blocking.


### 19.21 Refined proposal: transition command, revision, audit, and evidence contracts

This section refines the draft transition design in Section 19.18 and incorporates the accepted objective-based completion and typed completion-assessment decisions in Sections 19.19–19.20. The following is proposed for review; it is not implementation authorization until the remaining domain semantics are agreed.

#### A. One atomic Investigation update command

Use one `InvestigationUpdateProposal` as the command envelope for one semantic interpretation turn. Extend it with:

- `proposal_id`: UUID used for idempotent application.
- `expected_revision`: the aggregate revision against which the Investigation Agent interpreted its context.
- `source_event_ids`: one or more event IDs from the same Investigation event stream that triggered or materially informed this interpretation.
- `add_questions`: existing append-only Question proposals.
- `add_findings`: existing append-only Finding proposals.
- `question_transitions`: proposed Question status changes.
- `finding_transitions`: proposed Finding status changes.
- `investigation_transition`: zero or one proposed Investigation lifecycle status change.

An envelope must contain at least one actual addition or transition. The LLM supplies the proposed target status and rationale; it does not supply authoritative current statuses, generated domain IDs, transition IDs, timestamps, or resulting revision values.

All changes in the envelope are validated against one candidate post-update aggregate and applied atomically. If any change fails, no addition, transition, revision increment, or audit record is committed.

Each transition carries its own non-empty `source_event_ids` subset, rationale, and relevant evidence references. The envelope-level source IDs are the interpretation's source set; each individual transition must cite at least one relevant event from that set.

#### B. Revision and idempotency

Add `revision: int = 0` to the Investigation aggregate. Initial construction starts at revision 0. Every accepted state-changing update increments revision exactly once, regardless of how many Questions, Findings, or statuses it changes. Every transition record created by one update shares the resulting revision number.

Application order:
1. Compute a canonical fingerprint of the normalized proposal payload.
2. Check the idempotency ledger for `proposal_id`.
3. If this proposal ID was already accepted with the same fingerprint, return the previously committed result without applying it again, even if the aggregate revision has since advanced.
4. If the ID exists with a different fingerprint, reject it as an idempotency conflict.
5. For a new proposal ID, compare `expected_revision` to the current aggregate revision. Reject stale proposals without mutation.
6. Validate all changes, construct the candidate aggregate and transition records, and atomically commit the new aggregate, history entries, and idempotency record.

The idempotency ledger belongs to the Investigation State Manager/application persistence boundary, not the LLM proposal or the Pydantic aggregate. A unique `proposal_id` alone is not enough: the manager must retain the canonical fingerprint and committed result/revision.

#### C. Append-only status-transition records

Keep current entity status fields as the fast current-state projection. For audit, append one immutable transition record for every accepted status change. Conceptual common fields:

- `transition_id`: generated UUID.
- `entity_type`: QUESTION, FINDING, or INVESTIGATION.
- `entity_id`: UUID of the changed entity.
- `from_status` and `to_status`: statuses validated against the entity type.
- `rationale`: non-empty explanation of why the transition is justified.
- `source_event_ids`: one or more source event IDs from the same Investigation.
- `supporting_evidence_ids`: EvidenceRecord references used as support for this transition.
- `contradicting_evidence_ids`: EvidenceRecord references used as contradiction/challenge for this transition.
- `occurred_at`: deterministic-layer UTC timestamp.
- `aggregate_revision`: revision produced by the atomic update.
- Optional typed transition metadata: blocker details, replacement Finding ID, Question resolution assessment, or Investigation completion assessment as required by the transition.

No-op transitions are rejected and do not create audit records. Additions that do not change status remain append-only domain changes and still increment the aggregate revision, but do not manufacture a status-transition record.

The transition history is distinct from:
- Main-Agent runtime events, which record what the Main Agent did;
- Action History, which preserves decisions and execution attempts;
- the current Investigation aggregate, which exposes interpreted progress.

The persistence shape (embedded list versus a separately stored ledger) is not fixed here. Whichever representation is selected must commit atomically with the current aggregate revision.

#### D. Question transitions and resolution proof

The proposed Question transition matrix in Section 19.18-C is retained for review:
- OPEN -> IN_PROGRESS, PARTIALLY_RESOLVED, RESOLVED, BLOCKED.
- IN_PROGRESS -> PARTIALLY_RESOLVED, RESOLVED, BLOCKED.
- PARTIALLY_RESOLVED -> IN_PROGRESS, RESOLVED, BLOCKED.
- BLOCKED -> IN_PROGRESS, PARTIALLY_RESOLVED, RESOLVED.
- RESOLVED -> IN_PROGRESS, PARTIALLY_RESOLVED, BLOCKED.
- No transition returns to OPEN.

Refine the status-specific requirements as follows:

- IN_PROGRESS: rationale plus source event(s) explaining why investigation can proceed. It does not require a Finding.
- PARTIALLY_RESOLVED: rationale identifying the remaining gap and at least one linked Finding contributing to the currently established portion of the answer. The Finding need not be SUPPORTED if its own status is tentative/contested; the transition must not overstate its standing.
- RESOLVED: require a typed `QuestionResolutionAssessment` with a non-empty rationale, one or more `supporting_finding_ids`, and one or more `supporting_evidence_ids`. Every supporting Finding must belong to this Investigation, link to this Question, and currently be SUPPORTED in the candidate post-update state. Every listed supporting Evidence ID must be referenced by at least one of those Findings. The semantic judgement that the answer is sufficient remains the Investigation Agent's responsibility, captured in the rationale.
- BLOCKED: require a concrete `blocker_description` and, where known, the condition needed to resume. A missing input, denied permission, unavailable resource, or dependency is suitable; mere uncertainty is not itself a blocker.
- Leaving BLOCKED: require a `blocker_resolution` explanation and a source event showing the blocker changed or a viable path became available.
- Leaving RESOLVED: require a `reopening_reason` plus a relevant new source event and, where the reason is evidential, contradicting/new EvidenceRecord references. The transition must explicitly explain why the prior resolution no longer suffices.

A QuestionResolutionAssessment is attached to the transition record that establishes RESOLVED, not supplied as unrestricted mutable text on the Question entity. It records which Findings supported the resolution at that revision. This gives later updates a deterministic reference set for identifying when a resolved Question loses its recorded support.

#### E. Finding transitions and directed supersession

The proposed Finding transition matrix in Section 19.18-D is retained for review:
- PROPOSED -> TENTATIVE, SUPPORTED, CONTESTED, SUPERSEDED, RETRACTED.
- TENTATIVE -> SUPPORTED, CONTESTED, SUPERSEDED, RETRACTED.
- SUPPORTED -> TENTATIVE, CONTESTED, SUPERSEDED, RETRACTED.
- CONTESTED -> TENTATIVE, SUPPORTED, SUPERSEDED, RETRACTED.
- SUPERSEDED and RETRACTED have no outgoing transitions.

Status-specific requirements:
- TENTATIVE: rationale describes material uncertainty; at least one relevant supporting Evidence ID or source event is referenced.
- SUPPORTED: at least one supporting EvidenceRecord reference, and rationale explains why no unresolved material contradiction is currently known.
- CONTESTED: at least one contradicting EvidenceRecord reference and a rationale identifying the conflict.
- CONTESTED -> SUPPORTED: the rationale must explain how the identified conflict was resolved or shown not to apply; supporting evidence must be provided.
- RETRACTED: rationale explains why the claim is withdrawn; provide invalidating EvidenceRecord references when available, or explicitly state that the finding is withdrawn for insufficient support and cite the interpretation/source event.
- SUPERSEDED: the transition record must include exactly one `replacement_finding_id`. The replacement must exist in the candidate post-update aggregate, be TENTATIVE or SUPPORTED, and share at least one Question ID with the superseded Finding. The replacement ID is directional metadata on the supersession transition; do not overload the legacy `related_finding_ids` field. The replacement Finding may still include the old Finding in `related_finding_ids` for general navigability, but the transition record is authoritative for supersession direction.

When a Finding is added and transitioned within the same atomic proposal, deterministic construction may assign its ID before validating references in the rest of that proposal. The proposal still cannot choose the generated ID itself; a proposal-local reference mechanism or deterministic preallocation step is needed if this use case is supported. Otherwise, keep the first implementation restricted to transitions of pre-existing Findings.

#### F. Investigation transitions and completion assessment

The proposed Investigation transition matrix in Section 19.18-E is retained:
- ACTIVE -> BLOCKED, COMPLETED, FAILED.
- BLOCKED -> ACTIVE, COMPLETED, FAILED.
- COMPLETED and FAILED have no outgoing transitions in this invocation.

Requirements:
- BLOCKED: require a concrete blocker description, plus affected Question IDs where the blocker maps to existing Questions. An external blocker may be recorded without a Question.
- BLOCKED -> ACTIVE: require a blocker-resolution explanation and source event(s) showing that a viable path is open again.
- FAILED: require an unrecoverable-failure rationale. A transient provider/transport failure must not mark the Investigation FAILED until the configured recovery policy has been exhausted or the runtime has otherwise established that the invocation cannot continue.
- COMPLETED: require the accepted `InvestigationCompletionAssessment` from Section 19.20. Its supporting Findings must exist in the candidate aggregate and have status SUPPORTED. The supporting Evidence IDs must be referenced by those Findings. Its `non_blocking_questions` list must contain exactly every Question that is not RESOLVED in the candidate post-update aggregate, once each, preserving each Question's actual current status and a non-empty rationale. No unresolved Question may be silently changed to RESOLVED as part of completion.
- A COMPLETED or FAILED Investigation is terminal for this invocation. A later invocation creates a new Investigation.
- Complex-execution handoff semantics remain outside this contract.

#### G. Cross-entity consistency

Apply cross-entity invariants to the complete candidate post-update aggregate:

1. When a Question is transitioned to RESOLVED, the QuestionResolutionAssessment must reference one or more linked SUPPORTED Findings with evidence references.
2. If a Finding listed in the latest QuestionResolutionAssessment is moved away from SUPPORTED, the same atomic proposal must either provide another eligible SUPPORTED Finding and update the QuestionResolutionAssessment, or reopen the Question to PARTIALLY_RESOLVED, IN_PROGRESS, or BLOCKED.
3. When a Finding is transitioned to SUPERSEDED, its replacement Finding must be valid in the candidate aggregate; a superseded record without a valid replacement cannot be committed.
4. When a Finding supporting Investigation completion is moved away from SUPPORTED in the same update, the completion assessment must be revised to cite other eligible SUPPORTED Findings or the Investigation must not transition/remain COMPLETED.
5. If an Investigation transitions to COMPLETED in an update that also changes Question statuses, completion coverage is evaluated against the final candidate statuses, not the pre-update snapshot.
6. Cross-entity consistency is deterministic; relevance and semantic sufficiency remain the responsibility of the Investigation Agent and are represented in typed assessments/rationales.

#### H. Evidence and event reference validation

Pydantic models validate reference shape and duplicate-free lists. The Investigation State Manager/application boundary must verify:
- each source event ID exists in the event stream for the same `investigation_id`;
- each Evidence ID exists in the authoritative EvidenceStore under the expected thread/investigation ownership rules;
- evidence references supplied as supporting or contradicting are actually among the referenced Findings' `evidence_ids` or are added to the relevant Finding in the same atomic update.

No Pydantic domain model performs EvidenceStore or event-store I/O. Store lookups are performed as a pre-commit validation stage, and the final aggregate/history/idempotency writes are committed atomically. If the EvidenceStore cannot participate in the same database transaction, the implementation must define a safe preflight/consistency strategy rather than claiming distributed atomicity.

#### I. Remaining design choices before implementation

1. Confirm the transition matrices and the evidence/rationale preconditions above.
2. Decide whether `QuestionResolutionAssessment` should be persisted in Question transition history only (recommended) or also projected as a latest-current assessment on the Question record.
3. Decide the first implementation boundary: implement typed transition/proposal models and pure in-memory deterministic aggregate application first, or introduce the persistence-backed Investigation State Manager and revision/idempotency ledger in the same slice. Recommendation: start with typed models and pure deterministic application, while designing the interface to accept an injected evidence/event reference validator; wire persistence/concurrency after the pure invariants are tested.
4. Resolve whether the first transition implementation supports a new Finding and its supersession transition in the same proposal, or temporarily requires the replacement Finding to exist already. The safer first slice is to require an existing replacement and add same-proposal replacement in a later extension.

**Status: DRAFT FOR USER REVIEW.** No transition implementation should begin until the remaining decisions above are accepted.



### 19.22 Accepted decision: status-transition rules and atomic update-proposal contract

Following review of Sections 19.18–19.21, the user approved the status-transition matrices and their validation conditions, the three remaining design choices described in the preceding discussion, and the atomic `InvestigationUpdateProposal` contract. This section records the agreed contract and supersedes any conflicting "remaining decision" or provisional wording in Section 19.21. It authorizes the next design-to-code step, but no implementation was performed as part of this review.

#### A. Three architectural choices now settled

1. **Separate append-only transition ledger.** The Investigation aggregate remains the current-state projection and carries its current revision. Immutable transition/lifecycle history is stored in a separate logical ledger, not embedded as a growing history list in the aggregate. The ledger is distinct from the Main-Agent event stream and Action History. Accepted aggregate changes, ledger entries, and idempotency records must be committed atomically by a future persistence-backed State Manager.
2. **QuestionResolutionAssessment is stored only in transition history.** The Question entity does not duplicate a latest assessment field. The transition record that establishes `RESOLVED` retains the assessment and its supporting Finding/Evidence references. Reopening a Question does not erase its earlier resolution record.
3. **Supersession requires a pre-existing replacement Finding.** The replacement must exist before the proposal that supersedes the old Finding is applied. The first implementation uses two updates: create the replacement Finding, then establish that it is at least `TENTATIVE` (or `SUPPORTED`), and subsequently supersede the old Finding in a later proposal. Same-proposal creation-and-supersession and proposal-local temporary IDs are out of scope for the first implementation.

#### B. Accepted Question transition matrix and requirements

Accepted transitions:

- `OPEN` -> `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED`.
- `IN_PROGRESS` -> `PARTIALLY_RESOLVED`, `RESOLVED`, `BLOCKED`.
- `PARTIALLY_RESOLVED` -> `IN_PROGRESS`, `RESOLVED`, `BLOCKED`.
- `BLOCKED` -> `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `RESOLVED`.
- `RESOLVED` -> `IN_PROGRESS`, `PARTIALLY_RESOLVED`, `BLOCKED`.
- No transition returns to `OPEN`.

Requirements:

- `IN_PROGRESS`: non-empty rationale and a source event explaining why work started or resumed.
- `PARTIALLY_RESOLVED`: at least one linked Finding and a rationale identifying the remaining gap. A linked Finding may be tentative or contested; the transition must not overstate its evidential standing.
- `RESOLVED`: mandatory typed `QuestionResolutionAssessment`, stored on the transition record, with a non-empty rationale, one or more supporting Finding IDs, and one or more supporting Evidence IDs. Every supporting Finding must belong to this Investigation, link to this Question, and be `SUPPORTED` in the candidate post-update state. Each assessment Evidence ID must be referenced by at least one of those Findings.
- `BLOCKED`: concrete blocker description and, where known, a condition for resuming. Uncertainty alone is not a blocker.
- Leaving `BLOCKED`: explanation of blocker resolution and a relevant source event.
- Leaving `RESOLVED`: reopening reason and a new relevant source event; include new/contradicting evidence references when the reason is evidential. The record must explain why the previous resolution no longer suffices.

The assessment is a historical proof of the resolution decision at that revision. It is not a mutable field on the Question.

#### C. Accepted Finding transition matrix and requirements

Accepted transitions:

- `PROPOSED` -> `TENTATIVE`, `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, `RETRACTED`.
- `TENTATIVE` -> `SUPPORTED`, `CONTESTED`, `SUPERSEDED`, `RETRACTED`.
- `SUPPORTED` -> `TENTATIVE`, `CONTESTED`, `SUPERSEDED`, `RETRACTED`.
- `CONTESTED` -> `TENTATIVE`, `SUPPORTED`, `SUPERSEDED`, `RETRACTED`.
- `SUPERSEDED` and `RETRACTED` are terminal.

Requirements:

- `TENTATIVE`: rationale explains material uncertainty.
- `SUPPORTED`: at least one supporting EvidenceRecord reference and rationale explaining why no known material contradiction remains unaddressed.
- `CONTESTED`: at least one contradicting EvidenceRecord reference and rationale identifying the conflict.
- `CONTESTED` -> `SUPPORTED`: rationale explains how the conflict was resolved or shown not to apply, with supporting evidence.
- `RETRACTED`: specific withdrawal rationale; reference invalidating Evidence where available, or explain insufficient support and cite the relevant interpretation/source event.
- `SUPERSEDED`: exactly one explicit `replacement_finding_id` in transition metadata. The replacement must pre-exist the proposal, belong to the same Investigation, be `TENTATIVE` or `SUPPORTED`, and share at least one Question with the old Finding. `related_finding_ids` must not be overloaded to imply supersession.

A Finding that is `SUPERSEDED` or `RETRACTED` has no outgoing transitions. If a conclusion becomes relevant again, create a new Finding.

#### D. Accepted Investigation transition matrix and completion requirements

Accepted transitions:

- `ACTIVE` -> `BLOCKED`, `COMPLETED`, `FAILED`.
- `BLOCKED` -> `ACTIVE`, `COMPLETED`, `FAILED`.
- `COMPLETED` and `FAILED` are terminal for the invocation.

Requirements:

- `BLOCKED`: concrete blocker and, where applicable, affected Question IDs.
- `BLOCKED` -> `ACTIVE`: explanation that the blocker is removed or a viable path is available, supported by a relevant source event.
- `FAILED`: rationale that the invocation cannot reasonably continue. Transient provider/transport failures alone are insufficient until applicable recovery has been exhausted or continuation is otherwise impossible.
- `COMPLETED`: mandatory typed `InvestigationCompletionAssessment` as specified in Section 19.20. Supporting Findings must exist in the same Investigation and be `SUPPORTED`; supporting Evidence IDs must be referenced by those Findings. Every Question not `RESOLVED` in the final candidate aggregate must appear exactly once in `non_blocking_questions`, with its actual status preserved and a non-empty rationale. Completion is assessed against the original objective, not by forcing every exploratory Question to `RESOLVED`.

Main-Agent termination is not equivalent to Investigation completion. Complex-execution handoff semantics remain outside this contract.

#### E. Cross-entity validation

The complete candidate post-update aggregate is validated as a whole. Individual operations must not be validated only against the pre-update snapshot.

- A Question can be `RESOLVED` only with a valid assessment referencing linked `SUPPORTED` Findings and their evidence.
- If an update removes the support recorded by a Question's latest resolution assessment, the proposal must not leave that Question silently resolved. It must preserve qualifying support under the recorded assessment or reopen the Question so it can be reassessed.
- A supersession transition must reference a valid pre-existing replacement Finding.
- An Investigation completion assessment must reference Findings that remain `SUPPORTED` in the final candidate state.
- When a proposal both changes Question statuses and completes an Investigation, non-blocking-question coverage is evaluated against the final candidate statuses.
- Deterministic validation enforces structure, status legality, and referential consistency. The LLM-provided rationale remains a semantic judgement; structural validation does not prove that the rationale is true.

#### F. Accepted atomic `InvestigationUpdateProposal` contract

The proposal is one atomic command envelope for one Investigation interpretation/update. Its agreed logical fields are:

- `proposal_id: UUID`
- `expected_revision: int` (non-negative)
- `source_event_ids: list[UUID]` (non-empty for a state-changing proposal)
- `add_questions`
- `add_findings`
- `question_transitions`
- `finding_transitions`
- `investigation_transition` (zero or one)

The LLM proposes intent and rationale. It does not provide authoritative current statuses, generated domain IDs, transition IDs, timestamps, or resulting revision values.

Proposal rules:

1. An envelope must contain at least one actual addition or transition; empty/no-op proposals are rejected.
2. Every state-changing proposal must identify at least one source event. Every transition must cite at least one relevant event from the envelope's source-event set.
3. The event validator must establish that referenced events exist and belong to the same Investigation. The application boundary must also verify that referenced Evidence IDs exist in the authoritative EvidenceStore and satisfy Investigation/thread ownership rules.
4. An existing entity may appear in at most one status transition per proposal. The proposal may contain at most one Investigation transition. This avoids order-dependent chains of transitions inside one command.
5. Newly added Questions and Findings receive IDs from the deterministic boundary and begin at their defined initial statuses. For the first implementation, new Findings may link only to Questions that existed before the proposal; status transitions target only pre-existing entities. Newly created entities cannot be targeted or cross-referenced by other operations in the same proposal.
6. In particular, supersession cannot use a replacement Finding created in the same proposal. The replacement must already exist before the supersession proposal.
7. The proposal contains proposed target status and rationale, not a caller-selected `from_status`. The deterministic boundary derives the current status from authoritative aggregate state and validates the requested transition.
8. Additions and transitions are all-or-nothing. If any validation fails, no part of the proposal is applied.

#### G. Revision and idempotency

- Each Investigation starts at `revision = 0`.
- Every accepted state-changing proposal increments the Investigation revision exactly once, regardless of the number of additions or transitions it contains.
- Every lifecycle/transition ledger entry generated by one proposal carries the same resulting aggregate revision.
- A rejected proposal does not change the aggregate or revision.
- A proposal's `expected_revision` must exactly match the current revision for a new proposal; stale proposals are rejected.
- Idempotency is keyed by `proposal_id` and a canonical fingerprint of the normalized semantic proposal content. The fingerprint includes every field that changes meaning (including expected revision and provenance) and excludes the proposal ID itself, which is the lookup key.
- Idempotency lookup occurs before revision comparison. Replaying an already accepted proposal with the same ID and fingerprint returns its previously committed result even if the current revision has since advanced.
- Reusing an accepted proposal ID with a different fingerprint is an ID conflict.
- Only successfully accepted proposals create idempotency records. A rejected proposal is not recorded as accepted; a corrected request should be submitted as a new proposal with a new ID.

The idempotency ledger belongs to the State Manager/application persistence boundary, not the LLM proposal model or Investigation aggregate alone.

#### H. Accepted transition/lifecycle ledger and application sequence

The ledger is separate from the Investigation aggregate. It records immutable status transitions and entity lifecycle creation. A creation entry uses `from_status = null` and the entity's initial `to_status`; it is not treated as a fabricated status change. A proposal with several changes can therefore produce multiple ledger entries, all associated with one resulting aggregate revision. No-op transitions are rejected.

For a new proposal, the agreed logical processing sequence is:

1. Validate proposal structure.
2. Check `proposal_id` and its canonical fingerprint. Return the previous accepted result for an exact replay; reject an ID/fingerprint conflict.
3. For a new proposal ID, validate `expected_revision` against the current aggregate revision.
4. Validate source-event and EvidenceRecord references through application-boundary validators.
5. Build a candidate aggregate without mutating the original.
6. Apply additions and requested transitions to the candidate, deriving current/from statuses and generated IDs deterministically.
7. Validate legal transitions, transition-specific preconditions, and cross-entity invariants against the complete final candidate state.
8. If valid, increment revision once and create lifecycle/transition ledger entries.
9. Commit the updated aggregate, ledger entries, and idempotency record atomically in the persistence-backed design.

The initial implementation boundary is deliberately smaller: typed models, a deterministic in-memory candidate-application boundary, and an injectable event/evidence reference validator. Database persistence, concurrency coordination, event delivery/queues/workers, and runtime-graph integration remain deferred. The in-memory boundary must not mutate the caller's original aggregate and must preserve the all-or-nothing result contract so a later State Manager can provide the atomic persistent commit.

#### I. Readiness and implementation boundary

**Decision status: AGREED.** The three previously open design choices, Question/Finding/Investigation status-transition rules, and atomic proposal/revision/idempotency/provenance contract are now accepted. No implementation was started in this review.

The next implementation slice may begin with typed transition/assessment/proposal models and deterministic in-memory update application. It must preserve the agreed separate-ledger abstraction and be covered by focused tests for allowed and rejected transitions, transition preconditions, cross-entity consistency, atomicity/non-mutation, revision behavior, and idempotency. Persistent storage and runtime integration are explicitly later work.


### 19.23 Implementation checkpoint: transition scaffolding reviewed against the accepted contract

This section records a source review of the current branch after the first transition-related code changes appeared. It supplements Section 19.22; it does not change the accepted contract.

**Review scope**

The review inspected the current versions of:

- `investigator/investigation_models.py`
- `investigator/investigation_proposals.py`
- `investigator/investigation_transitions.py`
- `investigator/investigation_updates.py`
- the existing Investigation model, factory, agent, and update tests under `investigator/tests/`

The review was source inspection only. The test suite was not executed in this review, so no passing/failing test result is claimed.

#### A. Changes currently present in the branch

1. `Investigation` now has a non-negative `revision` field defaulting to zero.
2. `QuestionResolutionAssessment` exists as a typed model with a rationale, supporting Finding UUIDs, and opaque Evidence IDs. Its shape and basic duplicate/blank validation align with the accepted contract.
3. `InvestigationUpdateProposal` now declares `proposal_id`, `expected_revision`, and proposal-level `source_event_ids`, in addition to additions and Question transitions.
4. `QuestionTransitionProposal` captures target status, rationale, event references, linked Finding IDs, remaining gap, blocker/resumption metadata, blocker resolution, reopening reason, and an optional resolution assessment.
5. `investigation_transitions.py` defines the accepted Question transition matrix, a reference-validator Protocol, a Question transition record, transition precondition checks, resolution-assessment checks, and a helper that copies Questions before applying transitions.

These are useful foundations, but they are not yet an integrated implementation of Section 19.22.

#### B. Review findings and required corrections

**Finding 1 — The update application path is still append-only.**

`apply_investigation_update()` in `investigation_updates.py` has not been connected to `investigation_transitions.py`. It still accepts only ACTIVE Investigations and applies additions. It does not:

- compare `proposal.expected_revision` with the current revision;
- increment the revision exactly once after an accepted state-changing proposal;
- apply Question transitions;
- create or return transition/lifecycle ledger records;
- invoke the event/Evidence reference validator; or
- validate the complete candidate aggregate after all operations.

Consequently, the newly declared revision and transition fields currently do not control state changes. **This is the main integration gap.**

**Finding 2 — The proposal schema does not yet represent the complete accepted command.**

The current `InvestigationUpdateProposal` has `question_transitions`, but it does not yet declare:

- `finding_transitions`; or
- the optional `investigation_transition`.

The accepted `InvestigationCompletionAssessment` and its non-blocking-question coverage model are also not present in the inspected domain model. The current schema therefore cannot express the complete Section 19.22 proposal contract.

**Finding 3 — PARTIALLY_RESOLVED does not validate its linked Findings.**

`validate_question_transition()` requires `linked_finding_ids` and `remaining_gap` for `PARTIALLY_RESOLVED`, but it does not verify that each linked Finding exists in the same Investigation and links to the Question. The accepted contract permits tentative or contested linked Findings, but still requires valid references. This must be checked against the candidate aggregate.

**Finding 4 — The reference-validator interface is declared but unused.**

`InvestigationReferenceValidator` describes event and Evidence validation, but no application path invokes it. The current code therefore does not establish that source events exist for the same Investigation or that Evidence IDs resolve under the expected thread/Investigation ownership rules. These checks belong at the application boundary, not in Pydantic model validators.

**Finding 5 — The transition helper is not yet a complete ledger/application boundary.**

`QuestionTransitionRecord` captures the Investigation, Question, from/to statuses, rationale, source events, resulting revision, and resolution assessment. However, the helper receives `resulting_revision` from its caller and is not itself connected to the authoritative revision check or atomic candidate application. It also emits only Question status-transition records; the accepted ledger must cover lifecycle creation and Question, Finding, and Investigation transitions. The helper should remain a lower-level operation, not be treated as the State Manager or the atomic update boundary.

**Finding 6 — The existing tests have not been migrated to the new required proposal envelope.**

The current `test_investigation_updates.py` still constructs `InvestigationUpdateProposal` without `proposal_id`, `expected_revision`, or `source_event_ids`. Those fields are now required. In particular, the test expecting an empty proposal to fail with the “at least one change” message may instead fail earlier on missing required fields. The remaining update tests also use the old constructor shape. The test suite must be updated with valid proposal helpers before its results can be trusted.

There are no `test_investigation_transitions.py` tests in the current branch. The existing model tests also do not yet cover `QuestionResolutionAssessment` or revision behavior. No focused transition test result is currently established.

#### C. Important invariants still to preserve during integration

- A Question resolution assessment is historical transition data, not a mutable field on the Question.
- A Question cannot be left RESOLVED if a later Finding transition invalidates all support recorded by its resolution assessment. The Finding-transition slice must enforce this cross-entity invariant against the complete candidate state.
- Proposal-level event IDs and per-transition event IDs must have explicit semantics. Per-transition event IDs should be a subset of the envelope, while the application boundary verifies that each event exists and belongs to the same Investigation.
- All generated transition records for one accepted proposal must carry the same resulting revision.
- Candidate application must not mutate the original aggregate. Any failed validation must leave the original aggregate and revision unchanged.
- The first supersession implementation must continue to require a pre-existing replacement Finding; same-proposal creation-and-supersession remains out of scope.

#### D. Recommended next patch sequence

1. Complete the proposal and assessment models for Finding transitions and the optional Investigation transition, including the typed completion assessment and non-blocking-question entries.
2. Strengthen Question transition validation, especially linked-Finding existence and Question linkage for `PARTIALLY_RESOLVED`.
3. Implement the single deterministic candidate-application boundary: validate the proposal envelope, check expected revision, call the injected event/Evidence validator, apply additions and all supported transitions to a candidate, validate cross-entity invariants, increment revision once, and return the candidate plus immutable lifecycle records.
4. Update existing tests to construct valid proposal envelopes and add focused tests for Question transitions, reference validation, atomicity/non-mutation, and revision behavior.
5. Add Finding and Investigation transition tests and cross-entity consistency tests before treating the accepted contract as implemented.

Persistence-backed atomic writes, database concurrency, event delivery, and runtime-graph integration remain deferred as stated in Section 19.22.

**Status: PARTIAL SCAFFOLDING ONLY — NOT READY TO PROCEED TO RUNTIME INTEGRATION.** The current branch contains useful model and Question-transition foundations, but the accepted atomic update contract is not yet implemented end to end.

### 19.24 Implementation checkpoint: proposal/model tests passing; atomic application remains next

This checkpoint records the test status after the proposal and assessment test scaffolding was added and the test-construction mistakes identified during the first run were corrected. It supplements Sections 19.22 and 19.23; it does not alter the accepted design contract.

#### A. Verification status

The focused suite covering:

- `test_investigation_models.py`
- `test_investigation_proposals.py`
- `test_investigation_updates.py`

was rerun by the implementer after correcting the test helper and one incorrect assertion. The implementer reported that **all 94 tests passed**.

The first run had 14 failures and 80 passes. Review of the failure output established that:
- 13 failures were caused by a test helper accidentally calling itself recursively instead of constructing an `InvestigationUpdateProposal`.
- One failure was caused by an incorrect expected count: the test added one Question but asserted that two had been added.

These were test-patch defects, not evidence of 14 production-code defects. The helper now constructs `InvestigationUpdateProposal(**payload)`, and the assertion expects one added Question.

The passing result is based on the implementer's reported rerun; this report update did not independently execute the test suite.

#### B. What the passing tests establish

The passing focused suite establishes that the current model, proposal, and existing append-only update tests are internally consistent for the covered cases, including the new proposal envelope requirements and assessment/proposal validation cases.

It does **not** establish that the accepted lifecycle and atomic-update contract in Section 19.22 is implemented. In particular, passing schema tests do not prove:
- legal from-status/target-status transitions are enforced at application time;
- source-event and Evidence references are validated against authoritative stores;
- the complete candidate aggregate is validated after all changes;
- additions and transitions are applied all-or-nothing;
- revision checks/increments and idempotency are implemented; or
- lifecycle/transition ledger records are generated consistently.

#### C. Next implementation slice

Before beginning atomic application, close the two identified proposal-schema holes:

1. A Question transition proposal must not target `OPEN`; `OPEN` is an initial state, not a valid transition target.
2. A Finding transition proposal must not target `PROPOSED`; `PROPOSED` is an initial state, not a valid transition target.

Add explicit model validation and focused rejection tests for both cases. Do not attempt to validate from-status-dependent transition legality in the proposal model: the authoritative current status is only available at the application boundary.

After these schema corrections pass, proceed to the deterministic in-memory atomic candidate-application boundary defined in Section 19.22. Persistence, distributed concurrency, event delivery, and runtime-graph integration remain deferred.

**Status: MODEL/PROPOSAL TESTS PASSING — initial-state transition-target restrictions are now implemented and tested (96 focused tests reported passing); deterministic atomic application remains unimplemented. See Section 19.25.**

### 19.25 Implementation checkpoint: transition-target schema hardening passed

The proposal schema was hardened to reject initial lifecycle states as transition destinations:

- `QuestionTransitionProposal` rejects `QuestionStatus.OPEN` as a target.
- `FindingTransitionProposal` rejects `FindingStatus.PROPOSED` as a target.

Focused rejection tests were added for both cases. The implementer reports that the focused model/proposal/update test suite passes after these changes: **96 tests passed**.

This checkpoint is based on the implementer's reported test result; the report update did not independently execute the suite.

The change closes the two identified schema holes. It does not implement from-status transition legality, candidate-state validation, atomic application, revision handling, idempotency, reference validation, or lifecycle/transition ledger generation. Those responsibilities remain at the deterministic application boundary as defined in Section 19.22.

**Status: PROPOSAL SCHEMA HARDENING PASSED — READY FOR THE ATOMIC APPLICATION DESIGN/IMPLEMENTATION SLICE.**

### 19.26 Patch 6 design decision: retain `apply_investigation_update()` as the public application boundary

The first Patch 6 design decision was discussed and explicitly accepted.

**Decision: Option A — evolve the existing `apply_investigation_update()` function in `investigation_updates.py` into the public deterministic application boundary.**

The function already owns the responsibility of applying an Investigation update. The accepted atomic proposal contract expands that responsibility; a new application class is not required solely to rename or wrap the same operation.

The public function will coordinate the complete application process, while its implementation should remain decomposed into focused internal helpers. It must not become a monolithic function containing all validation, candidate construction, transition application, and ledger construction inline.

The application boundary is expected to coordinate the responsibilities already accepted in Section 19.22, including:

- proposal/idempotency and expected-revision checks;
- injected source-event and Evidence reference validation;
- non-mutating candidate aggregate construction;
- application of additions and status transitions;
- complete candidate-state and cross-entity validation;
- one revision increment for an accepted state-changing proposal; and
- creation of the corresponding immutable lifecycle/transition ledger records.

**Boundary clarification:** In this first implementation slice, `apply_investigation_update()` performs deterministic in-memory application and returns a complete accepted result. It does not write to a database or claim to provide durable persistence, cross-store transactions, or concurrency coordination. A future State Manager/persistence boundary can consume the returned aggregate, ledger entries, and idempotency record and commit them atomically.

This decision does not change the accepted proposal, transition, provenance, revision, idempotency, or ledger semantics in Section 19.22. It also does not authorize runtime-graph integration or any of the explicitly deferred work.

**Decision status: AGREED.** The next Patch 6 design decision should address the application function's return contract: the exact typed result it returns on acceptance, and how rejection/conflict outcomes are represented.

## 19.27 Patch 6 design decision: return contract

**Decision: Option A — successful application returns a typed result; rejected proposals raise typed exceptions.**

The public `apply_investigation_update()` boundary returns an `InvestigationUpdateResult` on success, with the following fields:

- `investigation: Investigation` — the complete candidate aggregate after successful application.
- `ledger_entries: list[InvestigationLifecycleRecord]` — the immutable lifecycle/transition records generated by the accepted proposal.
- `idempotency_record: InvestigationIdempotencyRecord` — the accepted proposal's idempotency record, including the proposal identity and canonical fingerprint and the accepted result reference/data needed for replay.
- `was_replayed: bool = False` — indicates whether the accepted result was returned from an earlier idempotent application rather than newly applied.

Invalid proposals, stale revisions, proposal-ID/fingerprint conflicts, invalid references, and failed invariants are represented by specific typed exceptions. They do not return a candidate aggregate that could be mistaken for a usable accepted result. The original aggregate remains unchanged on rejection.

This keeps the success path unambiguous and consistent with the existing exception-oriented application boundary. A small, specific exception hierarchy is preferred over generic `ValueError` handling. Exact exception class names and hierarchy remain implementation details to be defined during implementation.

This decision does not alter the accepted lifecycle, transition, provenance, revision, idempotency, or ledger semantics in Section 19.22. It does not introduce persistence, concurrency coordination, or runtime-graph integration.

## 19.28 Patch 6 design decision: validation dependency contract

**Decision: inject two narrow validation dependencies into the deterministic application boundary.**

The application boundary receives separate validators for source events and Evidence references:

1. **Source-event validator** — verifies that each referenced source event exists and belongs to the relevant Investigation/thread.
2. **Evidence validator** — verifies that each referenced Evidence record exists and satisfies the required Investigation/thread ownership constraints.

The validators are supplied to `apply_investigation_update()`; the application boundary must not perform direct database access or rely on global state to resolve these references.

The dependency contract is:

- Successful validation returns normally.
- Failed validation raises a specific typed exception.
- The application boundary owns validation orchestration, candidate construction, and complete candidate-state validation.
- Validators do not mutate the Investigation aggregate.

This keeps deterministic domain application testable and allows a future persistence layer to provide database-backed validation without moving persistence concerns into the application function. It does not introduce database persistence, concurrency coordination, or runtime-graph integration.

**Decision status: AGREED.** The next Patch 6 design decision should address exact idempotency replay semantics and the data that must be retained to reproduce an accepted result.

## 19.29 Patch 6 design decision: idempotency replay semantics

**Decision: Option A — an idempotent replay returns the original accepted result, not the latest Investigation aggregate.**

When a proposal is submitted again with the same proposal ID and the same canonical semantic fingerprint, the application boundary returns the result originally accepted for that proposal:

- the Investigation snapshot at the revision produced by the original acceptance;
- the original lifecycle/transition ledger entries;
- the original accepted idempotency record; and
- `was_replayed=True`.

The proposal is not applied again and the replay does not substitute a newer aggregate that may include subsequent accepted proposals. A caller that needs the latest Investigation state must retrieve it separately.

The idempotency record or the persistence boundary must therefore retain or reference an immutable representation of the accepted result. A reference to a mutable current aggregate is insufficient to guarantee exact replay semantics.

This decision preserves the idempotency lookup ordering and proposal-ID/fingerprint rules already accepted in Section 19.22. It does not introduce persistence or concurrency coordination; durable storage and atomic commit remain deferred to the future persistence boundary.

**Decision status: AGREED.** The next Patch 6 design decision should address deterministic ID and timestamp generation for candidate application and lifecycle/transition ledger records.

## 19.30 Patch 6 design decision: ID and timestamp generation

**Decision: inject an ID generator and a clock into the deterministic application boundary.**

The application boundary receives two narrow dependencies:

- **ID generator** — supplies unique IDs for newly created Questions, Findings, lifecycle/transition records, and idempotency records.
- **Clock** — supplies timestamps for accepted application and generated records.

The accepted application captures one timestamp and reuses it consistently across all records generated by that proposal. The dependencies are injected; application logic must not scatter direct calls to global UUID or wall-clock functions.

Rejected proposals must not leave partially committed generated records or mutate the original aggregate. An idempotent replay returns the original accepted result, including its original generated IDs and timestamps; it does not generate replacements.

The ID generator is not required to derive IDs deterministically from proposal content. It may generate unique IDs while remaining controllable in tests. Dependency injection makes the application boundary testable and ensures consistent timestamps within one accepted proposal.

This decision does not change the accepted proposal, revision, idempotency, or ledger semantics in Section 19.22, and does not introduce persistence or concurrency coordination.

**Decision status: AGREED.** The five substantive Patch 6 design decisions are now agreed. Before implementation, perform a final source/contract consistency pass and identify any genuinely unresolved implementation prerequisites; do not manufacture additional design decisions where details can be settled within the accepted contract.

## 19.31 Patch 6 implementation-readiness review

A source-level readiness review was performed against the current branch `domain-expansion/knowledge-and-self-improvement-design`. The reviewed implementation is under `agents/terminal/agentic_loop/investigator/` (not the shorter paths used in earlier notes):

- `investigation_models.py`
- `investigation_proposals.py`
- `investigation_transitions.py`
- `investigation_updates.py`
- the existing model, proposal, and update tests.

This was a GitHub source inspection. The test suite was not executed as part of this review; the previously recorded 96 passing tests remain an implementer-reported result from Section 19.25, not a fresh verification.

### A. Current foundations confirmed

1. The Investigation aggregate has a non-negative revision field, and its model validates internal Question/Finding identity and relationship consistency.
2. Typed Question resolution and Investigation completion assessments exist, including non-blocking Question entries.
3. The proposal envelope already represents Question, Finding, and Investigation transitions, addition proposals, expected revision, proposal ID, and proposal-level source-event IDs.
4. Proposal schema validation rejects empty change sets, duplicate transitions for the same entity, and transition event IDs outside the proposal envelope.
5. Question transition rules and a partial Question transition record/helper exist.
6. Existing tests cover model/proposal validation and the current append-only update behavior.

### B. Readiness gaps that must be closed in the implementation

**1. The public application boundary remains append-only.**

`apply_investigation_update()` still returns only `Investigation`. It applies additions but does not perform expected-revision checks, revision increments, idempotency lookup, canonical fingerprinting, external-reference validation, complete transition application, or lifecycle/transition ledger generation. It also currently rejects every non-ACTIVE Investigation rather than applying the accepted Investigation lifecycle transition rules.

**2. The agreed result and ledger types are absent.**

There is no `InvestigationUpdateResult`, no accepted idempotency-record model, and no complete immutable lifecycle/transition ledger abstraction covering creation plus Question, Finding, and Investigation transitions. The existing `QuestionTransitionRecord` is a partial Question-only record and is not yet the accepted aggregate ledger contract.

**3. Finding and Investigation application are not implemented.**

The proposal models exist, but there are no corresponding application helpers in the inspected transition module. The accepted Finding and Investigation transition matrices, their transition preconditions, and cross-entity candidate-state invariants are therefore not enforced by the application boundary.

**4. The existing Question transition helper is incomplete and currently inconsistent with its proposal schema.**

The helper checks `proposal.blocker`, while `QuestionTransitionProposal` defines `blocker_description`. This mismatch will fail when validating a transition to BLOCKED. The helper also needs to validate `linked_finding_ids` against the candidate Investigation for PARTIALLY_RESOLVED and must ensure reopening evidence and blocker-resolution provenance satisfy the accepted contract.

**5. The agreed two-validator dependency contract is not yet reflected in the application API.**

The current `InvestigationReferenceValidator` Protocol combines event and Evidence validation into one interface in `investigation_transitions.py`, and the append-only application function does not invoke it. Patch 6's accepted design requires two separately injected narrow dependencies: a source-event validator and an Evidence validator. Their contracts and call sites must be introduced at the application boundary.

**6. Idempotency replay cannot yet be implemented.**

There is no canonical semantic fingerprint function, idempotency record, or immutable accepted-result snapshot/reference. The application boundary therefore cannot distinguish exact replay from proposal-ID conflict or return the original accepted result after later revisions.

**7. ID and clock dependencies are absent.**

New domain IDs currently rely on model `default_factory` calls to `uuid4()`. There is no injected ID generator or clock and no single captured application timestamp shared by generated records.

**8. Test coverage is not yet sufficient for the accepted contract.**

The inspected test tree contains model, proposal, and append-only update tests, but no dedicated transition test module. Existing update tests assert the old return type and call signature, so they will need migration to the accepted `InvestigationUpdateResult` contract and injected dependencies. New tests must cover revision/idempotency, original-result replay, validator invocation and failure, all three lifecycle transition types, complete cross-entity validation, ledger contents, generated IDs/timestamps, and non-mutation on every rejection path.

### C. Implementation-readiness conclusion

**The design is ready for implementation, but the current code is not yet implementation-complete.** No additional substantive design decision is required before starting. The remaining items above are implementation work under the already accepted contract, not reasons to reopen Patch 6 design.

Recommended implementation order:

1. Add typed application result, exception hierarchy, immutable lifecycle/transition ledger records, and idempotency record/snapshot types.
2. Define and inject the separate source-event validator, Evidence validator, ID generator, and clock dependencies.
3. Implement canonical proposal fingerprinting and idempotency lookup/replay before expected-revision comparison.
4. Implement non-mutating candidate construction and additions, then Question, Finding, and Investigation transitions with complete cross-entity validation.
5. Increment revision once and create all ledger records with the shared application timestamp only after the candidate passes validation.
6. Migrate and expand focused tests for success, rejection, atomicity, revision conflicts, exact replay, validators, transitions, and generated metadata.

The implementation remains an in-memory deterministic application boundary only. Durable database transactions, cross-process concurrency coordination, event delivery/workers, and runtime-graph integration remain deferred.

### 19.32 Step 1 defect-correction review and implementation sequence

The implementation sequence was revisited after the Patch 6 readiness review. The original ordering in Section 19.31 moved directly into application result and dependency types before correcting defects already present in the Question transition foundation. The agreed sequence is therefore revised: **correct existing defects first, then build the application boundary on top of a sound transition foundation.**

#### A. Step 1 — existing defect correction

The Question transition helper in `agents/terminal/agentic_loop/investigator/investigation_transitions.py` was reviewed against the proposal schema and the accepted Question lifecycle contract.

The following corrections were applied by the implementer:

1. **Blocker field mismatch:** the helper now reads `proposal.blocker_description`, matching `QuestionTransitionProposal`, rather than the nonexistent `proposal.blocker`.
2. **Partial-resolution Finding references:** `PARTIALLY_RESOLVED` now checks that every linked Finding exists in the Investigation and links to the Question being transitioned.
3. **Transition-specific field applicability:** `blocker_resolution` is rejected unless the current Question is BLOCKED; reopening details are rejected unless the current Question is RESOLVED; reopening Evidence references require a reopening reason.

A follow-up source review confirmed that the helper's remaining transition preconditions align with the accepted matrix:

- Leaving BLOCKED for IN_PROGRESS, PARTIALLY_RESOLVED, or RESOLVED requires `blocker_resolution`.
- Leaving RESOLVED for IN_PROGRESS, PARTIALLY_RESOLVED, or BLOCKED requires `reopening_reason`.
- PARTIALLY_RESOLVED requires linked Findings and a non-empty remaining gap, and linked Findings must exist and reference the Question.
- RESOLVED requires a typed resolution assessment; its supporting Findings must exist, link to the Question, and be SUPPORTED, and the assessment's Evidence IDs must be drawn from those Findings' Evidence references.
- BLOCKED requires a concrete `blocker_description`.

No additional defect was identified in the reviewed Question transition helper for the accepted transition matrix. The transition matrix itself remains unchanged.

#### B. Validation boundary retained

This Step 1 review does not move external reference ownership checks into the transition helper. Source-event existence/ownership and Evidence existence/ownership remain responsibilities of the separately injected application-boundary validators accepted in Section 19.28.

The review also does not change the candidate-aggregate sequencing requirement. When the complete application boundary is implemented, transition validation must operate against the appropriate candidate state so that cross-entity invariants reflect all accepted changes in the proposal. That broader integration remains part of the later atomic-application work.

#### C. Agreed implementation sequence

The implementation work will proceed in this order:

1. **Step 1 — Fix existing defects:** correct and review the existing transition/proposal foundation before introducing new application-boundary structures.
2. **Step 2 — Complete the transition foundation:** implement and validate the remaining Finding and Investigation transition behavior and the complete candidate-state transition invariants required by Section 19.22.
3. **Step 3 — Complete the application contract types:** define the typed successful result, focused exception hierarchy, immutable lifecycle/transition ledger records, and idempotency record/result snapshot types.
4. **Step 4 — Introduce application dependencies:** inject separate source-event and Evidence validators, an ID generator, and a clock.
5. **Step 5 — Implement deterministic atomic application:** implement fingerprinting and replay ordering, revision checks, non-mutating candidate construction, additions and transitions, complete candidate validation, one revision increment, and ledger generation.
6. **Step 6 — Test the completed Step 1–5 implementation:** migrate existing tests and add focused regression, lifecycle, reference-validation, revision, idempotency, ledger, and non-mutation coverage. Testing is intentionally being run after the Step 1 correction work is complete, rather than between individual Step 1 patches.

This order changes implementation sequencing only. It does not change the accepted domain lifecycle, proposal envelope, provenance, revision, idempotency, ledger, or persistence-boundary semantics in Section 19.22, nor the design decisions in Sections 19.26–19.30. Database persistence, cross-process concurrency coordination, event delivery/workers, and runtime-graph integration remain deferred.

**Status:** Step 1 source corrections have been applied and reviewed against the accepted Question transition contract. The focused test suite has not yet been rerun; verification is deferred until the agreed Step 1 correction work is complete.

### 19.33 Step 2 transition foundation completion review

A final source-level review was performed after Patch L was applied to the transition foundation on `domain-expansion/knowledge-and-self-improvement-design`. The review covered:

- `investigation_transitions.py`
- `investigation_proposals.py`
- `investigation_models.py`
- `investigation_updates.py` (to confirm the expected Step 5 boundary remains unchanged)

**Step 2 is complete.** Patches H–L establish the Finding and Investigation transition foundation and validate the complete candidate aggregate against the accepted contract in Section 19.22.

#### A. Transition behavior reviewed

1. **Question transitions:** the accepted transition matrix is represented; transition-specific requirements cover partial resolution, resolution assessment, blockers, leaving BLOCKED, and reopening RESOLVED Questions.
2. **Finding transitions:** the accepted matrix is represented, including supported/contested evidence requirements, contested-to-supported rationale, supersession replacement constraints, and retraction rationale.
3. **Investigation transitions:** ACTIVE/BLOCKED lifecycle transitions and terminal COMPLETED/FAILED states are represented; BLOCKED requires a concrete description, BLOCKED-to-ACTIVE requires blocker resolution, and COMPLETED requires a typed completion assessment.
4. Transition application helpers copy entities, apply target states, and produce immutable transition records. The Finding helper also incorporates transition Evidence references without duplicating existing references.

#### B. Candidate-state invariants reviewed

The candidate validator now enforces that:

- Investigation identity, thread ownership, and objective remain unchanged, and revision is not incremented during candidate construction.
- Every pre-existing Question and Finding is preserved.
- Existing Question content and existing Finding content/Question links/related-Finding links cannot be modified through a proposal.
- Existing entity status changes must correspond to exactly the declared transition; existing Finding Evidence references may only be extended by Evidence references in that Finding's transition.
- New Questions and Findings exactly match the proposal additions and begin in OPEN and PROPOSED respectively; duplicate Question content is rejected.
- New Findings can reference only pre-existing Questions and Findings.
- Question and Finding transitions can target only pre-existing entities.
- Question transition Finding references, Finding replacement references, Investigation affected-Question references, completion-assessment non-blocking Question references, and completion-assessment supporting-Finding references cannot point to entities created in the same proposal.
- Partial-resolution, resolution, supersession, and completion relationships are checked against the complete candidate state, followed by reconstruction through the authoritative Investigation model invariants.

**Patch L closes the last identified same-proposal Question-reference paths**: `affected_question_ids` and `completion_assessment.non_blocking_questions` are now checked against the original Question set. The existing checks also prevent same-proposal Findings from being used in Question transition assessments or Investigation completion assessments.

#### C. Scope and limitations

This was a source inspection; **tests were not run**, as agreed. Test migration and execution remain deferred to Step 6.

The transition validators can enforce structural requirements and reference relationships, but cannot prove the semantic truth or adequacy of free-text rationales (for example, whether all material contradictions have genuinely been addressed or whether recovery was truly exhausted before FAILED). External source-event and Evidence existence/ownership checks also remain for the separately injected application-boundary validators in Step 4.

The append-only `apply_investigation_update()` boundary remains unchanged and is not considered a Step 2 defect; replacing it with the accepted deterministic atomic application is Step 5 work. The existing transition-specific records are likewise not yet the unified lifecycle ledger; that is Step 3 work.

#### D. Completion decision

**Step 2 — Complete the transition foundation: COMPLETE.** The source review found no remaining Step 2 blocker against the accepted Section 19.22 contract. Patches H, I, J, K, and L are reflected in the current branch.

**Next: Step 3 — Complete the application contract types.** Define the typed successful result, focused exception hierarchy, immutable lifecycle/transition ledger records (including creation records), and idempotency record plus immutable accepted-result snapshot types. Preserve the accepted decisions in Sections 19.22 and 19.26–19.30. Do not begin application dependency injection or orchestration ahead of the agreed sequence.

### 19.34 Step 3 contract-module organization decision

The Step 3 implementation will define the application-boundary contracts in one focused module:

`agents/terminal/agentic_loop/investigator/investigation_contracts.py`

This module will own the following contract groups:

1. **Successful application result:** `InvestigationUpdateResult`, containing the resulting Investigation, immutable lifecycle-ledger entries, the accepted idempotency record, and the replay indicator.
2. **Focused application exceptions:** a common `InvestigationUpdateError` base with distinct validation, revision-conflict, and proposal-ID/fingerprint-conflict exceptions. The hierarchy will remain deliberately small rather than creating one exception per validation rule.
3. **Unified immutable lifecycle ledger:** one record type for Investigation, Question, and Finding creation/status transitions. Creation is represented by a null `from_status` and the entity's initial `to_status`; it is not represented as a synthetic transition.
4. **Idempotency record and accepted-result snapshot:** the record stores the proposal ID, canonical semantic fingerprint, and an immutable serialized snapshot of the original accepted Investigation and ledger entries. The snapshot does not contain the idempotency record itself. Replay reconstructs the original accepted result rather than returning a later mutable aggregate state.

The existing public `apply_investigation_update()` function remains in `investigation_updates.py`; it will import and return these contracts when Step 5 replaces its current append-only behavior. No new application service/class is introduced.

The existing three transition-specific record types will be superseded by the unified lifecycle record when the application boundary is implemented. Transition validation and application helpers remain in `investigation_transitions.py`; the contract module will not absorb transition algorithms.

This is a module-organization and type-contract decision only. It does not change the accepted semantics in Sections 19.22 and 19.26–19.30. Persistence, cross-process concurrency, and runtime integration remain deferred. Tests remain deferred until Step 6.

**Status:** Step 3 contract organization and snapshot representation agreed. Next work: define the concrete models and invariants in `investigation_contracts.py`, then review the contracts before proceeding to Step 4.

### 19.35 Step 3 unified lifecycle-record payload decision

The unified lifecycle ledger will preserve the complete transition-specific information currently represented by the Question, Finding, and Investigation transition proposals/records. A single ledger record must not collapse these details into only a generic rationale and source-event list.

The record will use one typed transition-details union with three entity-specific payload models:

1. **Question transition details:** resolution assessment, linked Finding IDs, remaining gap, blocker description, resume condition, blocker resolution, reopening reason, and reopening Evidence IDs.
2. **Finding transition details:** supporting, contradicting, and invalidating Evidence IDs, plus the replacement Finding ID.
3. **Investigation transition details:** blocker description, affected Question IDs, blocker resolution, and completion assessment.

The details payload must match the record's entity type. Creation records have no transition-details payload, use `from_status = null`, and record the entity's initial status. Status-transition records require the matching typed details payload and preserve their rationale and source-event provenance.

The ledger record ID is required input; it is not generated by a model default. This preserves Section 19.30's requirement that the application boundary inject the ID generator and clock.

To make accepted snapshots genuinely independent of mutable nested Pydantic objects, the idempotency snapshot will serialize both the Investigation and ledger entries. It will reconstruct independent typed objects when replayed. The public result continues to expose typed ledger entries; the serialized representation is an internal snapshot boundary.

This refines the Step 3 type representation without changing lifecycle rules, transition semantics, proposal fingerprinting, replay ordering, or persistence scope.

**Status: AGREED.** Implement these contracts in `investigation_contracts.py`. Step 4 dependency injection and Step 5 application orchestration remain out of scope until Step 3 contract review is complete. Tests remain deferred until Step 6.


### 19.36 Step 3 application-contract source review

A follow-up source review was performed against the current branch after the implementer reported completing the two final contract cleanups. The review covered the current `agents/terminal/agentic_loop/investigator/investigation_contracts.py` implementation.

#### A. Corrections confirmed

1. **Removed ineffective Question validator:** the redundant `QuestionLifecycleDetails.validate_field_applicability()` validator is no longer present. The entity-specific applicability checks remain in `InvestigationLifecycleRecord._validate_transition_requirements()`, where they have access to the actual transition's source and target statuses.
2. **Lifecycle provenance and identity:** lifecycle records require non-empty source-event IDs, validate status values against the entity type, and enforce that an Investigation record's entity ID equals its Investigation ID.
3. **Transition payload applicability:** Question, Finding, and Investigation transition details are checked against the relevant target status and, where necessary, source status. Creation records use the initial status, have no transition details, and do not carry transition rationale.
4. **Snapshot and idempotency consistency:** accepted snapshots validate that ledger entries belong to one proposal and one Investigation, use the snapshot Investigation's resulting revision, and that the idempotency record's proposal ID and accepted timestamp match the ledger.
5. **Result consistency:** `InvestigationUpdateResult` checks that its Investigation and ledger entries match the immutable accepted-result snapshot and proposal identity.

#### B. One remaining correction

The shared `_normalize_text_tuple()` helper still calls `value.strip()` without first checking that every supplied item is a string. The previously requested explicit type guard is **not present in the current branch version reviewed**. Add a check before normalization:

```python
if any(not isinstance(value, str) for value in values):
    raise ValueError(f"{field_name} must contain only strings.")

normalized = tuple(value.strip() for value in values)
```

This ensures malformed direct inputs produce a deliberate validation error instead of leaking an `AttributeError`. No other Step 3 blocker was identified in this source review.

#### C. Scope and completion status

No tests were run. This preserves the agreed sequence: test migration and execution remain deferred until Step 6, after dependency injection and deterministic application are implemented.

The distinction between Investigation initialization and update application must also be preserved in Step 5: the Investigation exists at revision 0 before an update is applied. The update application must not fabricate an Investigation creation record for an already-existing aggregate. Creation records generated by this boundary should represent entities actually created by the accepted proposal (such as newly added Questions and Findings); Investigation initialization lifecycle recording belongs outside this update boundary unless a separate initialization contract is explicitly established.

**Status: Step 3 is not yet closed.** The redundant validator removal and the other reviewed contract corrections are present, but the explicit non-string guard in `_normalize_text_tuple()` remains outstanding. After that small correction is applied and source-reviewed, Step 3 can be marked complete. Next: Step 4 — inject the separate source-event validator, Evidence validator, ID generator, and clock. Do not begin Step 5 orchestration early, and continue to defer tests until Step 6.


### 19.37 Step 3 application-contract completion review

A follow-up source review was performed against the current branch version of `agents/terminal/agentic_loop/investigator/investigation_contracts.py` after the final requested cleanups.

#### A. Corrections confirmed

1. **Removed ineffective Question validator:** `QuestionLifecycleDetails` no longer contains the redundant `kind != "QUESTION"` check. Transition-detail applicability remains in `InvestigationLifecycleRecord._validate_transition_requirements()`, where the actual source and target statuses are available.
2. **Explicit text tuple type validation:** `_normalize_text_tuple()` now rejects non-string values before calling `.strip()`, producing a deliberate validation error rather than leaking an `AttributeError`.
3. **Lifecycle provenance and identity:** records require non-empty source-event provenance, validate entity-specific statuses, and enforce that an Investigation lifecycle record uses the Investigation ID as its entity ID.
4. **Transition payload applicability:** Question, Finding, and Investigation details are checked against the transition's target status and relevant source status. Creation records use the entity's initial status, have no transition details, and carry no transition rationale.
5. **Accepted snapshot consistency:** snapshot ledger entries must belong to one proposal and the same Investigation, and every entry must use the resulting Investigation revision. The idempotency record also checks proposal identity and timestamp consistency.
6. **Result consistency:** `InvestigationUpdateResult` verifies that its aggregate and ledger entries match the accepted-result snapshot and that ledger entries belong to the idempotency proposal.

#### B. Investigation initialization boundary

The review preserves the distinction established in Section 19.36: the Investigation already exists at revision 0 when `apply_investigation_update()` is called. The update application must not fabricate an Investigation creation record. Creation records produced by this boundary represent entities actually created by the accepted proposal, such as newly added Questions and Findings. Recording Investigation initialization belongs outside this update boundary unless a separate initialization contract is explicitly established.

#### C. Scope and verification status

This was a source-level review only. **Tests were not run**, in accordance with the agreed implementation sequence; test migration and execution remain deferred until Step 6, after dependency injection and deterministic atomic application are complete.

No additional Step 3 contract blocker was identified in the reviewed implementation. This review does not claim that the end-to-end application boundary is implemented: dependency injection remains Step 4, and deterministic atomic application remains Step 5. The accepted in-memory scope and deferred persistence, concurrency, event-delivery, and runtime-integration boundaries remain unchanged.

#### D. Completion decision

**Step 3 — Complete the application contract types: COMPLETE.** The final two requested corrections are present, and the reviewed contract module implements the agreed typed result, exception hierarchy, unified lifecycle record and typed transition details, accepted-result snapshot, and idempotency record contracts.

**Next: Step 4 — Inject dependencies:** separate source-event validator, Evidence validator, ID generator, and clock. Do not begin Step 5 application orchestration ahead of the agreed sequence. Continue to defer tests until Step 6.

### 19.38 Step 4 asynchronous application boundary and dependency contracts

The application boundary `apply_investigation_update()` is asynchronous. This decision was made because the existing `EvidenceStore` exposes an asynchronous, thread-scoped `get(thread_id, evidence_id)` operation. Making the application boundary asynchronous allows it to use the existing EvidenceStore directly rather than introducing synchronous wrappers or moving Evidence validation outside the boundary.

The dependency contract consists of five injected dependencies:

1. **Source-event validator:** an asynchronous callable receiving the Investigation and the proposal's source-event IDs. Its implementation validates that referenced events exist and belong to the relevant Investigation and thread. The event log currently resides in LangGraph state; no separate Investigation Event Store is introduced for this purpose.
2. **EvidenceStore:** the existing `agents.terminal.evidence.store.EvidenceStore` Protocol. Its thread-scoped lookup is the authoritative access path for validating referenced Evidence.
3. **ID generator:** a synchronous callable returning a string ID. Step 5 will use it for application-created Questions, Findings, and lifecycle records. The idempotency record does not require a separate generated ID; its identity is the proposal ID.
4. **Clock:** a synchronous callable returning a datetime. Step 5 will capture one timestamp for an accepted proposal and reuse it across the records created by that application. The existing contract normalization converts the timestamp to UTC and rejects naive timestamps.
5. **Idempotency registry:** a caller-owned `MutableMapping[str, InvestigationIdempotencyRecord]`, keyed by proposal ID. The caller owns the mapping and its lifetime. It retains accepted proposal records and their immutable result snapshots, allowing exact replay and detection of proposal-ID reuse with different semantic content.

The public function remains in `investigation_updates.py`. No new application service, dependency container, Event Store, or Evidence validation framework is introduced. Transition algorithms remain in `investigation_transitions.py`, and result, exception, lifecycle-ledger, and idempotency contracts remain in `investigation_contracts.py`.

The function signature now exposes all five dependencies, but the existing append-only implementation has not yet been replaced and does not consume them. That implementation work belongs to Step 5. The function's asynchronous signature also means existing callers and tests using the previous synchronous API must be migrated; test migration remains deferred to Step 6.

#### Scope and verification

The updated `investigation_updates.py` was fetched from the agreed branch and reviewed. The dependency imports, callable contracts, asynchronous signature, keyword-only dependency parameters, and caller-owned idempotency registry match the accepted decision.

No tests were run. No atomic application orchestration, persistence, concurrency mechanism, or runtime-graph integration was implemented as part of this step.

**Status: Step 4 — Inject application dependencies: COMPLETE.** All five dependencies are represented in the public application-boundary signature. The function body intentionally remains the previous append-only implementation. Step 5 is responsible for deterministic atomic application, including idempotency lookup and replay ordering.


### 19.39 Step 5 deterministic atomic application — source review and completion

The current branch implementation of `agents/terminal/agentic_loop/investigator/investigation_updates.py` was fetched and reviewed after the final candidate-construction correction was applied.

#### A. Application flow confirmed

The implementation now follows the accepted application-boundary sequence:

1. Validate the supplied aggregate, proposal, and caller-owned mutable idempotency mapping.
2. Reconstruct the current Investigation as an independent aggregate.
3. Compute a canonical semantic fingerprint that excludes the proposal ID.
4. Look up the proposal ID in the idempotency registry **before** checking the expected revision. Exact semantic replay reconstructs and returns the original accepted snapshot; reuse of the same proposal ID with different semantic content raises a proposal conflict.
5. Check the expected revision and reject updates to terminal COMPLETED/FAILED Investigations.
6. Validate source-event references through the injected asynchronous validator and validate every referenced Evidence item through the existing thread-scoped EvidenceStore.
7. Construct proposed Questions and Findings using the injected ID generator, and build a staged candidate for cross-entity validation.
8. Apply Question and Finding transitions against the original aggregate while using the staged candidate for cross-entity checks. Apply the Investigation transition when present.
9. Construct and validate the complete final candidate **regardless of whether an Investigation lifecycle transition was proposed**. This confirms the corrected control flow handles proposals that only add Questions/Findings or transition Questions/Findings; final candidate construction is not conditional on an Investigation transition.
10. Increment the revision only after candidate validation succeeds.
11. Capture one timezone-aware UTC timestamp, construct the unified lifecycle records and immutable accepted-result snapshot, and construct the successful result.
12. Publish the idempotency record to the caller-owned mapping only after all preceding construction and contract validation succeeds.

#### B. Atomicity and scope

The supplied Investigation is not mutated by the application function. The accepted aggregate and ledger are constructed before the idempotency registry is updated. Within the agreed **single-process, in-memory** scope, the final registry assignment is the publication/commit point.

The implementation uses the existing EvidenceStore and injected source-event validator; it does not add a new persistence layer, event store, transaction manager, dependency container, or concurrency mechanism. Cross-process durability, concurrent writers, and crash-safe persistence remain deferred.

#### C. Review outcome

The previously identified candidate-construction indentation defect is corrected in the current branch. The complete candidate is now always constructed after the optional Investigation transition block. The review also confirmed idempotency lookup ordering, terminal-state rejection, revision sequencing, thread-scoped Evidence lookup, single timestamp capture, lifecycle-record construction, immutable result snapshot construction, and final idempotency publication ordering against the accepted Step 4/5 contract.

This is a source-level review. **Tests have not yet been run.** No test success is claimed by this section.

**Status: Step 5 — Implement deterministic atomic application: COMPLETE (source review).**

### 19.40 Step 6 — test migration and verification

With Steps 1–5 complete, the focused tests for the accepted application boundary and its transition/contracts foundation were migrated and executed.

The test scope covered:

- Successful application for supported proposal shapes, including proposals without an Investigation lifecycle transition.
- Question, Finding, and Investigation transition behavior and cross-entity validation.
- Source-event and thread-scoped Evidence reference validation.
- Revision conflicts and terminal Investigation rejection.
- Exact idempotent replay, replay before revision comparison, and proposal-ID reuse with different semantic content.
- Failure atomicity: rejected proposals must not publish an idempotency record or mutate the supplied Investigation.
- Injected ID and clock behavior, lifecycle-ledger contents, and immutable accepted-result snapshot reconstruction.

The first focused run reported **107 passed and 1 failed**. The remaining failure was in the Investigation-transition test setup: the transition's source_event_ids contained an event ID that was not included in the parent InvestigationUpdateProposal source_event_ids. The proposal contract correctly rejected that inconsistent test input. This was a test-fixture defect, not an application implementation defect.

The test was corrected locally by supplying the same event_id in the parent proposal's source_event_ids. The user then reran the focused investigator test suite and confirmed that **all tests passed**. The correction is in the user's local working tree; the saved GitHub test file was not changed as part of this report update.

#### Scope boundary

The verification remains limited to the focused investigator tests and the agreed single-process, in-memory application boundary. It does not establish persistence, cross-process durability, concurrent-writer safety, crash recovery, or runtime-graph integration. Those remain deferred and must not be pulled into this milestone.

**Status: Step 6 — Test migration and verification: COMPLETE.** Steps 1–6 are complete for the current Investigation application milestone.

## 20. Runtime Integration Design — Investigation Agent and Trigger Boundary

This section records the initial design decisions for integrating Investigation State into the active LangGraph Agentic Loop. These are architectural decisions only; no runtime or source-code changes are implied.

### 20.1 Decision 1 — Responsibility for interpreting runtime events

**Decision: Adopt Option A — extend the existing Investigation Agent with a separate interpretation operation.**

The existing Investigation Agent will retain its initialization responsibility and gain a separate operation for interpreting relevant runtime events against the current Investigation. The two operations will have distinct prompts and structured output contracts:

- **Initialization operation:** interprets the invocation's primary objective and proposes the initial Investigation Questions.
- **Event-interpretation operation:** interprets relevant runtime events in the context of the current Investigation and produces an `InvestigationUpdateProposal`.

The existing `InvestigationUpdateProposal` contract is the structured proposal boundary for the latter operation. The Investigation Agent proposes domain changes; it does not directly mutate the authoritative Investigation aggregate.

The responsibility split is:

| Component | Responsibility |
|---|---|
| Main Agent | Decides what action to take and executes it. |
| Investigation Agent | Interprets runtime events against the current Investigation and proposes domain-state changes. |
| Deterministic application boundary | Validates and applies accepted proposals through `apply_investigation_update()`. |

This keeps execution decision-making separate from interpretation of investigative progress while reusing the existing Investigation Agent. A separate Investigation Interpreter Agent is not introduced at this stage.

### 20.2 Decision 2 — Runtime event trigger for investigation interpretation

**Decision: Invoke the Investigation Agent after `CAPABILITY_ATTEMPT_ANALYZED` events.**

The analyzed capability-attempt event is the current trigger boundary because it represents a capability result that has already been interpreted into an observation and may reference retained Evidence. It therefore provides the relevant information from which the Investigation Agent can assess whether the current Investigation should change.

The following principles apply:

1. A `CAPABILITY_ATTEMPT_ANALYZED` event is the trigger for an event-interpretation operation.
2. The Investigation Agent receives the current Investigation and the relevant event context, then proposes an update where meaningful.
3. The deterministic application boundary remains responsible for validating and applying the proposal.
4. The system does not invoke the Investigation Agent after every Main-Agent decision or every runtime event. An event that does not represent new analyzed capability information does not independently trigger interpretation under this decision.
5. A recorded Main-Agent decision, including its optional Question references, may remain part of the context supplied when interpreting a later analyzed capability result. A decision by itself does not trigger a separate Investigation interpretation operation.

The distinction is intentional: **a decision expresses intended action; an analyzed capability result provides an observation that may change the Investigation State.**

This trigger decision does not yet specify event batching, scheduling, retries, failure handling, or whether multiple analyzed events may be interpreted in one proposal. Those details should be designed only when required by the concrete runtime integration.

### 20.3 Scope and implementation boundary

These decisions establish who interprets runtime progress and which event currently triggers that interpretation. They do not establish that the integration is implemented.

The following remain implementation work:

- Creating and retaining the initial Investigation during invocation initialization.
- Making the authoritative Investigation available to the active LangGraph loop and its decision context.
- Invoking the Investigation Agent after the agreed trigger event.
- Supplying the source-event validator, EvidenceStore, ID generator, clock, and caller-owned idempotency registry to the deterministic application boundary.
- Publishing the accepted Investigation aggregate and lifecycle ledger back into the appropriate runtime state.

The Main-Agent event stream and Investigation lifecycle ledger remain separate: runtime events record what occurred in the Agentic Loop, while the lifecycle ledger records accepted, interpreted changes to the Investigation domain state.

**Status: Decisions 1 and 2 — AGREED.** Runtime integration has not yet been implemented or tested. The existing Investigation application milestone (Steps 1–6 in Section 19) remains complete within its previously documented scope; these integration decisions define subsequent work and do not expand that completed milestone retroactively.



### 20.4 Decision 3 — Placement of Investigation interpretation in the LangGraph workflow

**Decision: Adopt Option A — use a dedicated Investigation node after the Tool Analyzer node.**

The agreed workflow is:

```text
Capability Node
      |
      v
Tool Analyzer Node
      |
      | publishes CAPABILITY_ATTEMPT_ANALYZED
      v
Investigation Node
      |
      | interprets the analyzed result, proposes an update,
      | and passes the proposal through deterministic application
      v
Main Agent Decision Node
```

The responsibilities remain distinct:

- **Tool Analyzer Node:** interprets the capability result into an analyzed observation and publishes the corresponding `CAPABILITY_ATTEMPT_ANALYZED` event.
- **Investigation Node:** invokes the event-interpretation operation of the existing Investigation Agent against the current Investigation and relevant event context. It then submits the resulting `InvestigationUpdateProposal` to the deterministic application boundary.
- **Main Agent Decision Node:** chooses the next action using the Investigation State made available by the preceding node.

A dedicated node makes the domain interpretation boundary explicit and independently testable. It also preserves the separation between capability-result analysis and interpretation of investigative progress. Integrating both responsibilities inside the Tool Analyzer was considered but not selected.

The node must preserve the current Investigation when interpretation produces no meaningful update; it must not manufacture a domain change merely to advance the workflow. The exact no-op representation and proposal contract remain to be settled separately.

**Status: Decision 3 — AGREED.** This records workflow placement only. It does not claim that the node, routing, or runtime integration has been implemented or tested.


### 20.5 Decision 4 — Context supplied to the Investigation Agent

**Decision: Adopt Option A — provide focused event context.**

The event-interpretation operation of the Investigation Agent receives:

1. **Current Investigation aggregate:** the authoritative Questions, Findings, their current statuses, Investigation status, and revision.
2. **Triggering `CAPABILITY_ATTEMPT_ANALYZED` event:** the analyzed observation and its Evidence reference, together with the event identity and provenance needed for the proposal.
3. **Related Main-Agent decision event, when available:** the decision context associated with the capability attempt, including its rationale and any referenced Question IDs.
4. **Referenced Evidence content:** Evidence is resolved through the existing EvidenceStore and supplied for interpretation, rather than relying only on the summarized observation.

The triggering analyzed event is the center of the interpretation context. The related decision and referenced Evidence are supporting context; unrelated runtime history and unrestricted execution memory are not supplied.

The Investigation Agent uses this context to produce an interpretation outcome. The deterministic application boundary independently validates source-event and Evidence references before accepting any proposed domain changes. Supplying Evidence content to the model does not replace that validation.

**Status: Decision 4 — AGREED.** The context boundary is a design decision; its runtime data assembly and retrieval have not yet been implemented or tested.


### 20.6 Decision 5 — Representation of an interpretation with no meaningful update

**Decision: Adopt Option A — represent no-update as a separate interpretation outcome, not as an empty update proposal.**

The existing `InvestigationUpdateProposal` contract requires at least one proposed change. That invariant is retained: every valid update proposal must represent an actual intended domain change.

The Investigation Agent's interpretation operation therefore has two possible outcomes:

- **UPDATE_PROPOSED:** an actual `InvestigationUpdateProposal` is produced and passed to the deterministic application boundary.
- **NO_UPDATE:** no proposal is produced; the current Investigation remains unchanged and the graph continues to the Main Agent Decision Node.

A no-update outcome must not be sent to `apply_investigation_update()`. It does not increment the Investigation revision or create lifecycle-ledger records.

This keeps no-op interpretation separate from domain-state mutation and avoids weakening the existing update-proposal contract.

**Status: Decision 5 — AGREED.** The outcome handling is a design decision and has not yet been implemented or tested.

### 20.7 Decision 6 — Structured contract for the interpretation outcome

**Decision: Adopt Option A — use one structured interpretation-outcome model with conditional payload validation.**

The event-interpretation operation returns one structured result with the following conceptual fields:

```python
class InvestigationInterpretationOutcome:
    status: Literal["UPDATE_PROPOSED", "NO_UPDATE"]
    proposal: InvestigationUpdateProposal | None
    reason: str
```

The contract must enforce:

- **UPDATE_PROPOSED:** `proposal` is required.
- **NO_UPDATE:** `proposal` must be absent.
- **Both outcomes:** `reason` is required and briefly explains the interpretation.

The model is the return contract of the Investigation Agent's event-interpretation operation. It does not replace or weaken `InvestigationUpdateProposal`; the proposal remains the separate structured payload passed to the deterministic application boundary when an update is warranted.

A single outcome type keeps the operation's return contract explicit and straightforward while preserving the distinction between interpretation and application.

**Status: Decision 6 — AGREED.** This records the proposed result contract only. The model, prompt, and runtime handling have not yet been implemented or tested.


### 20.8 Decision 7 — Event provenance for proposed Investigation changes

**Decision: Adopt Option A — include only events that directly support a proposed domain change in proposal provenance.**

The event-interpretation context and the proposal's source-event provenance serve different purposes. The Investigation Agent may receive related Main-Agent decision events as context, but those events do not automatically become proposal provenance.

The `InvestigationUpdateProposal.source_event_ids` envelope, and the source-event IDs on individual transitions, must identify the events that directly justify the proposed Investigation changes.

For example, a `CAPABILITY_ATTEMPT_ANALYZED` event that provides the observation supporting a new Finding or Question transition belongs in provenance. A related Main-Agent decision event that merely explains why the capability was selected may inform interpretation without being cited as the source of the resulting domain change.

This preserves the distinction between **context used to interpret an observation** and **event provenance that justifies an accepted domain-state change**. It also keeps lifecycle-ledger provenance meaningful and traceable.

**Status: Decision 7 — AGREED.** This defines provenance semantics; runtime event correlation and proposal validation remain implementation/design work.


### 20.9 Decision 8 — Location of authoritative Investigation state in LangGraph

**Decision: Adopt Option A — retain the Investigation aggregate and its associated runtime records directly in `TerminalState`.**

The active LangGraph state will carry dedicated fields for:

- **Investigation aggregate:** the authoritative current `Investigation`.
- **Investigation lifecycle ledger:** the accepted `InvestigationLifecycleRecord` entries.
- **Investigation idempotency records:** the caller-owned proposal application records needed to support idempotent application during the invocation.

The Investigation node reads the current values and publishes updated values after successful application. The Main Agent context builder reads the authoritative aggregate and constructs the Investigation context needed by the decision model.

The Main-Agent event stream remains a separate state responsibility. Runtime events record what occurred in the Agentic Loop; the Investigation lifecycle ledger records accepted domain-state changes. They are not merged.

This choice keeps invocation-scoped mutable Investigation state within the existing LangGraph state boundary and avoids introducing a separate runtime state service or synchronization mechanism without a present requirement.

**Status: Decision 8 — AGREED.** This is a state-ownership design decision; the fields, reducers, initialization, and node integration have not yet been implemented or tested.


### 20.10 Decision 9 — Correlation between a capability attempt and its Main-Agent decision

**Decision: Adopt Option A — use the explicit decision identifier carried by capability-attempt events.**

The relationship between a Main-Agent decision and the capability attempt it selects must be explicit, not inferred from event order or text.

A source review of the current `agents/terminal/agentic_loop/events/event_models.py` confirms that this correlation is already represented:

- `AgentDecisionRecordedEvent` carries a `decision_id`.
- `CapabilityAttemptStartedEvent` carries the corresponding `decision_id`.
- `CapabilityAttemptAnalyzedEvent` also carries the `decision_id` and `attempt_id`.
- Event-batch validation checks that a recorded decision precedes its attempt start when both are present, and that the analyzed event's decision ID matches the attempt-start event's decision ID.

Therefore, the agreed correlation contract does not require introducing a second correlation identifier. The Investigation node can use the triggering analyzed event's `decision_id` to locate the related `AgentDecisionRecordedEvent` in the invocation event stream. The decision remains interpretation context only; it does not automatically become proposal provenance.

This decision adopts and uses the existing explicit correlation field. It does not establish that the Investigation node's lookup has been implemented.

**Status: Decision 9 — AGREED.** Existing event-model support is source-confirmed; integration of the correlation into Investigation context assembly remains unimplemented and untested.


### 20.11 Decision 10 — Failure handling for Investigation interpretation and application

**Decision: Adopt Option A — preserve the last accepted Investigation State and continue the Main-Agent loop.**

An Investigation interpretation or application failure must not, by itself, terminate the Main-Agent Agentic Loop or invalidate a capability result that has already been retained.

The agreed behavior is:

- **Interpretation failure:** retain the current authoritative Investigation aggregate and lifecycle ledger. Record an appropriate runtime error/observation and continue to the Main Agent Decision Node using the last successfully accepted Investigation State.
- **Application failure or rejection:** do not publish a partially updated Investigation aggregate or lifecycle ledger. Preserve the previous accepted values, record an appropriate runtime error/observation, and continue to the Main Agent Decision Node using the last successfully accepted Investigation State.
- **Capability result and Evidence:** remain retained independently of whether Investigation interpretation or application succeeds.

This separates capability execution and retention from domain interpretation and domain-state application. The Investigation subsystem contributes structured progress but is not made a single point of failure for the Main Agent.

This decision does not define automatic retries, retry limits, or recovery scheduling. Those mechanisms remain unspecified and should not be added without a concrete requirement.

**Status: Decision 10 — AGREED.** The failure policy is a design decision; runtime error recording, state-preserving node behavior, and graph continuation have not yet been implemented or tested.


### 20.12 Decision 11 — Failure during initial Investigation construction

**Decision: Fail invocation initialization cleanly if the initial Investigation cannot be constructed.**

The initial Investigation is a required part of the active Agentic Loop state. The Main Agent must not begin making decisions without an authoritative Investigation aggregate.

If the Investigation Agent fails to produce a valid initial-question proposal, or deterministic construction of the initial aggregate fails, initialization must fail. The initializer must not silently continue without an Investigation and must not fabricate fallback Questions.

This boundary is intentionally different from Decision 10. Decision 10 applies after a valid Investigation has already been established and protects the last accepted state from later interpretation/application failures. At initialization there is no accepted Investigation to preserve, so continuing would violate the state contract.

**Status: Decision 11 — AGREED.** The initialization failure behavior has not yet been implemented or tested.

### 20.13 Decision 12 — Initial Investigation lifecycle ledger

**Decision: Initialize the Investigation lifecycle ledger as an empty list.**

The INVESTIGATION_STARTED event remains in the Main-Agent invocation event stream. It records the runtime start of the Investigation and is not duplicated as an initial lifecycle-ledger entry.

The lifecycle ledger records accepted, interpreted changes to the Investigation domain aggregate. It therefore begins empty and receives records only when a subsequent Investigation update is successfully accepted by the deterministic application boundary.

This preserves the separation between:
- **Main-Agent event stream:** records runtime events, including INVESTIGATION_STARTED.
- **Investigation lifecycle ledger:** records accepted domain-state transitions and changes.

No synthetic creation record or second initialization-recording mechanism is introduced.

**Status: Decision 12 — AGREED.** Initial ledger construction and publication through TerminalState have not yet been implemented or tested.

### 20.14 Consolidated runtime-integration decision status

The runtime-integration design decisions recorded in this section are now agreed:

1. Extend the existing Investigation Agent with a separate event-interpretation operation.
2. Trigger interpretation after CAPABILITY_ATTEMPT_ANALYZED.
3. Place interpretation in a dedicated LangGraph node after the Tool Analyzer.
4. Supply focused context: current Investigation, triggering analyzed event, related decision context when available, and referenced Evidence content.
5. Represent no meaningful change as a separate NO_UPDATE interpretation outcome.
6. Use one structured interpretation-outcome contract with conditional proposal validation.
7. Include only directly supporting events in proposal provenance.
8. Keep the authoritative Investigation aggregate, lifecycle ledger, and idempotency records in TerminalState.
9. Correlate capability attempts with Main-Agent decisions using the existing decision_id.
10. On post-initialization interpretation/application failure, preserve the last accepted Investigation State and continue the Main-Agent loop.
11. Fail invocation initialization cleanly if the initial Investigation cannot be constructed.
12. Initialize the Investigation lifecycle ledger as empty; keep INVESTIGATION_STARTED in the separate runtime event stream.

These decisions define the intended integration boundary. **They do not mean that runtime integration has been implemented or tested.** The previously completed Investigation application milestone in Section 19 remains complete within its documented single-process, in-memory scope.

The next activity is implementation preparation: map the agreed contracts onto the current source files, confirm state typing and graph routing details, identify the exact dependency construction points, and prepare a minimal ordered set of manual source patches and focused tests. Source and test files are not changed by this report update.


### 20.15 Agreed implementation order

**Implementation will proceed in four sequential patch groups.** Each group will be prepared as complete manual source/test patches, reviewed against the current saved repository files, and verified before the next group begins. Source and test files will not be edited directly in GitHub as part of this workflow.

#### Group 1 — TerminalState and initial Investigation construction

Scope:
- Add the authoritative Investigation aggregate, lifecycle ledger, and idempotency registry to `TerminalState` using the existing Investigation model and contract types.
- Make `task_initializer_node` asynchronous and invoke the existing Investigation Agent initialization operation.
- Publish the constructed Investigation, an empty lifecycle ledger, and an empty idempotency registry as part of the initialized state.
- Preserve the existing `INVESTIGATION_STARTED` event in the runtime event stream.
- Propagate initialization failure; do not fabricate fallback Questions or enter the Main-Agent loop without a valid Investigation.

Verification:
- Test successful initialization and the initial state values.
- Test that an invalid/failed initial proposal or construction failure prevents successful initialization.
- Confirm that the event stream contains `INVESTIGATION_STARTED` while the lifecycle ledger remains empty.

#### Group 2 — Investigation Agent event-interpretation operation

Scope:
- Add the structured `InvestigationInterpretationOutcome` contract with `UPDATE_PROPOSED` and `NO_UPDATE` outcomes and conditional proposal validation.
- Add a separate event-interpretation operation to the existing Investigation Agent, with a dedicated prompt and focused input contract.
- Reuse `InvestigationUpdateProposal` unchanged for actual domain updates; do not weaken its existing validation.
- Keep initialization and event interpretation as separate operations.

Verification:
- Test valid `UPDATE_PROPOSED` outcomes and proposal payload validation.
- Test valid `NO_UPDATE` outcomes without a proposal.
- Test rejection of inconsistent outcome/payload combinations.

#### Group 3 — Investigation node and LangGraph integration

Scope:
- Add a pending analyzed-event identity to `TerminalState`; have the Tool Analyzer set it only when it publishes a new `CAPABILITY_ATTEMPT_ANALYZED` event.
- Implement a dedicated Investigation node after the Tool Analyzer and before the Main-Agent Decision node.
- Resolve the triggering event and related decision by their explicit IDs; resolve referenced Evidence through the existing EvidenceStore.
- Supply the current Investigation and focused event/decision/Evidence context to the interpretation operation.
- Validate proposal source-event references against the invocation event stream and validate Evidence through the existing deterministic application boundary.
- Apply accepted proposals using `apply_investigation_update()` and the state-owned idempotency registry.
- Publish the accepted aggregate and lifecycle entries atomically at the node boundary. On replay, preserve the latest aggregate and ledger rather than rolling state backward or duplicating entries.
- For `NO_UPDATE`, leave the Investigation, ledger, and idempotency registry unchanged.
- On post-initialization interpretation or application failure, preserve the last accepted Investigation and ledger, record an appropriate runtime error/observation, and continue to the Main-Agent Decision node.
- Clear the pending analyzed-event identity after it has been handled so an older event cannot be reinterpreted on a later graph pass.

Verification:
- Test that only the newly pending analyzed event triggers interpretation.
- Test decision correlation and Evidence resolution, including absent optional Evidence.
- Test accepted updates, no-update, invalid source references, application rejection, and idempotent replay.
- Test that interpretation/application failures preserve accepted state and allow graph continuation.
- Test graph routing from Tool Analyzer through Investigation to Main-Agent Decision, while preserving existing critic and terminal routes.

#### Group 4 — Main-Agent context and end-to-end integration verification

Scope:
- Extend the Main-Agent context builder with a bounded summary of the authoritative Investigation: objective/status/revision, Question and Finding content/status, and relevant relationships.
- Do not expose the complete lifecycle ledger or idempotency registry to the Main Agent.
- Verify the complete capability-result → Tool Analyzer → Investigation → Main-Agent Decision cycle.

Verification:
- Test the bounded Investigation context and ensure unrelated runtime state is not added.
- Run focused tests for the modified Agentic Loop components.
- Run the relevant integration tests and confirm that initialization, update, no-update, failure preservation, and graph continuation behave according to Decisions 1–12.

#### Patch and verification discipline

1. Before preparing each group, fetch the exact current source and relevant test files from the target branch; do not rely on stale snippets or inferred test paths.
2. Provide complete manual patches for source and test files. Do not directly commit source/test changes through GitHub.
3. After the user applies a group, fetch the saved branch files and review the actual applied contents before proceeding.
4. Run the focused tests for that group before starting the next group. Do not mark a group complete based only on source review.
5. Keep the implementation within the agreed invocation-scoped LangGraph design. Do not add durable checkpoint recovery, cross-process idempotency, automatic retry scheduling, a new Evidence repository, or speculative orchestration.

**Status: Implementation order — AGREED; ALL FOUR GROUPS IMPLEMENTED.** Groups 1–4 have since been applied and reviewed against the saved branch files; see Sections 20.16–20.21. Group 4's accepted-update handoff and focused context tests are complete, but the full compiled-LangGraph capability-result → Tool Analyzer → Investigation → Main-Agent Decision cycle has not yet been demonstrated by the tests reviewed in Section 20.22.

### 20.16 Group 1 implementation review — TerminalState and initial Investigation construction

**Status: GROUP 1 IMPLEMENTED; SAVED SOURCE REVIEWED; USER-REPORTED TESTS PASS.**

The Group 1 changes were applied to the target branch and reviewed from the saved files.

Files reviewed:

- `agents/terminal/state.py`
- `agents/terminal/nodes/task_initializer.py`
- `agents/terminal/nodes/tests/test_task_initializer.py`

The saved implementation establishes the following:

- `TerminalState` now carries the authoritative `Investigation` aggregate, the invocation-scoped lifecycle ledger, and the invocation-scoped idempotency registry.
- `task_initializer_node` is asynchronous and invokes the existing `handle_investigation_started()` operation.
- The initializer uses the existing `DEFAULT_AGENTIC_LOOP_MODEL` constant, shared with the Main Agent, rather than introducing a second model configuration.
- The initializer retains `INVESTIGATION_STARTED` in the runtime event stream and initializes the lifecycle ledger and idempotency registry as empty collections.
- Initialization exceptions propagate; the initializer does not return an initialized state without a valid Investigation.
- The added tests cover successful construction and initial state, propagation of Investigation initialization failure, and rejection of a missing LangGraph thread ID.

The saved test file is located at `agents/terminal/nodes/tests/test_task_initializer.py`. The user reports that all tests pass. The tests have not been independently executed in this review environment.

No Group 1 source changes were made by this review. The saved source review confirms the agreed Group 1 implementation shape. Group 1 does not add the pending analyzed-event identity or modify graph routing; those remain in Group 3 as planned.

**Group 1 review conclusion:** the implementation matches the agreed Group 1 scope. Proceed to Group 2.

### 20.17 Group 2 implementation review — Investigation Agent event interpretation

**Status: GROUP 2 IMPLEMENTED; SAVED SOURCE REVIEWED; USER-REPORTED TESTS PASS; CONTRACT MISMATCH REQUIRES RESOLUTION BEFORE GROUP 2 CAN BE CLOSED.**

The following saved branch files were reviewed:

- `agents/terminal/agentic_loop/investigator/investigation_interpretation.py`
- `agents/terminal/prompts/investigation_agent_prompt.py`
- `agents/terminal/agentic_loop/investigator/investigation_agent.py`
- `agents/terminal/agentic_loop/investigator/tests/test_investigation_interpretation.py`

The saved implementation establishes the following:

- A separate `InvestigationInterpretationInput` contract supplies the current Investigation, one analyzed capability event, an optional related decision event, and optional resolved Evidence context.
- Input validation checks that the analyzed event belongs to the supplied Investigation and, when supplied, that the decision event belongs to that Investigation and matches the analyzed event's `decision_id`.
- Evidence context entries are normalized and blank entries are rejected.
- A separate `InvestigationInterpretationOutcome` contract distinguishes `UPDATE_PROPOSED` from `NO_UPDATE` and rejects inconsistent proposal payloads.
- The dedicated event-interpretation prompt now includes the serialized structured context through its `{context}` placeholder. The previous missing-placeholder defect is corrected in the saved file.
- `interpret_investigation_event()` validates its input and model arguments, invokes the LLM with `InvestigationInterpretationOutcome` as the structured response model, and rejects an unexpected returned type.
- The existing initialization operation remains separate, and the existing `InvestigationUpdateProposal` type is reused rather than replaced.
- Tests cover input relationships, both outcome variants, inconsistent outcome/payload combinations, structured LLM invocation, context inclusion in the prompt, unexpected LLM output, and LLM failure propagation.

**Review finding — Decision 6 contract mismatch:**

Section 20.7 explicitly requires a `reason` field in the interpretation outcome and states that it is required for both `UPDATE_PROPOSED` and `NO_UPDATE`. The saved `InvestigationInterpretationOutcome` model currently contains only `outcome` and `proposal`; it does not define or validate `reason`. The current tests likewise do not assert the required reason field.

This is not merely a naming difference: the agreed contract makes the reason mandatory, while the implementation omits it. The passing test result therefore does not establish full conformance with Decision 6. The mismatch must be resolved before Group 2 is marked complete. Do not silently treat the report's agreed contract as superseded by the current implementation. The smallest correction is to add a required, non-blank reason field to the outcome model, update the prompt response contract, and update the focused tests for both outcomes.

The user reports that all tests pass after correcting the prompt context placeholder. The tests have not been independently executed in this review environment.

No source or test files were changed by this review. The prompt-context defect is confirmed corrected in the saved source; the missing required `reason` field remains outstanding.

**Group 2 review conclusion:** the implementation is substantially in place, but Group 2 is not yet closed because the outcome model does not fully satisfy the already-agreed Decision 6 contract. Resolve the reason-field mismatch and rerun the focused Investigation Agent tests before proceeding to Group 3.


### 20.18 Group 2 follow-up review — Required interpretation reason

**Status: GROUP 2 COMPLETE; SAVED SOURCE REVIEWED; USER-REPORTED TESTS PASS.**

Following the contract mismatch recorded in Section 20.17, the user applied the required correction. The saved branch files were fetched and reviewed again:

- `agents/terminal/agentic_loop/investigator/investigation_interpretation.py`
- `agents/terminal/prompts/investigation_agent_prompt.py`
- `agents/terminal/agentic_loop/investigator/investigation_agent.py`
- `agents/terminal/agentic_loop/investigator/tests/test_investigation_interpretation.py`

The follow-up review confirms:

- `InvestigationInterpretationOutcome.reason` is now a required string field.
- The reason validator strips surrounding whitespace and rejects blank/whitespace-only values.
- The existing conditional proposal validation remains intact: `UPDATE_PROPOSED` requires a proposal, while `NO_UPDATE` rejects one.
- The dedicated prompt explicitly requires a concise reason for both outcomes and specifies the proposal/null relationship.
- The Investigation Agent continues to serialize the complete focused input context into the prompt and requests the structured `InvestigationInterpretationOutcome` response model.
- The tests now cover missing and blank reasons, provide reasons in valid outcome cases, and retain coverage for proposal requirements, input relationship validation, prompt context inclusion, unexpected LLM output, and LLM failure propagation.
- The existing initialization operation remains separate, and `InvestigationUpdateProposal` remains the proposal payload type.

The user reports that all tests pass after this correction. Tests have not been independently executed in this review environment.

No remaining Group 2 mismatch was found against the agreed scope and Decisions 1–7. In particular, proposal source-event provenance validation and deterministic proposal application remain assigned to Group 3; they are not missing Group 2 responsibilities.

**Group 2 review conclusion:** the required reason-field mismatch from Section 20.17 is resolved. The saved implementation now conforms to the agreed Group 2 scope. Group 2 is complete; proceed to Group 3 source inspection and implementation preparation.


### 20.19 Group 3 source inspection — Runtime integration preparation

**Status: SOURCE INSPECTION COMPLETE; IMPLEMENTATION NOT STARTED; NO SOURCE OR TEST FILES CHANGED.**

The Group 3 preparation review fetched the current saved source from the target branch. The inspection covered the active LangGraph wiring, TerminalState, task initialization, Main-Agent decision/capability/Tool Analyzer nodes, event contracts and publisher, Investigation interpretation contracts and operation, deterministic update application and result contracts, and the existing EvidenceStore protocol and workspace-backed implementation.

#### 20.19.1 Confirmed existing implementation

The following required foundations already exist and should be reused:

- `TerminalState` owns the authoritative Investigation aggregate, lifecycle ledger, idempotency registry, invocation event log, and current Main-Agent decision identity.
- `task_initializer_node` is asynchronous, constructs the initial Investigation through `handle_investigation_started()`, publishes the `INVESTIGATION_STARTED` event, and initializes the ledger and idempotency registry as empty collections.
- `agentic_loop_decision_node` publishes an `AgentDecisionRecordedEvent` and records its explicit `decision_id` in state.
- `agentic_loop_capability_node` uses that decision identity when publishing a capability-attempt start event and retains pending decision/attempt metadata for analysis.
- `agentic_loop_tool_analyzer_node` publishes a `CapabilityAttemptAnalyzedEvent` only for a real attempt (the pending attempt ID is present). The analyzed event contains the explicit `decision_id`, `attempt_id`, optional `evidence_id`, and observation data. Pre-execution blocks do not produce analyzed-attempt events.
- `InvestigationInterpretationInput` already accepts the current Investigation, one analyzed event, an optional related decision event, and Evidence context. Its validators enforce Investigation identity and decision correlation.
- `interpret_investigation_event()` already calls the Investigation Agent with the dedicated prompt and structured `InvestigationInterpretationOutcome`.
- `apply_investigation_update()` is asynchronous, accepts a source-event validator and the existing `EvidenceStore`, performs deterministic validation, and returns an immutable accepted result. It writes the caller-owned idempotency registry only after all candidate and result contracts pass.
- `get_workspace_evidence_store(workspace_root)` is the existing factory used by capability execution to retain Evidence. The resulting store implements the existing asynchronous `EvidenceStore.get(thread_id, evidence_id)` contract. No new Evidence repository or dependency container is required.

#### 20.19.2 Confirmed integration gaps

1. **No pending analyzed-event identity exists yet.** The Tool Analyzer appends the analyzed event to the event log but does not publish its `event_id` as pending state. Add one optional `agentic_loop_pending_analyzed_event_id` field. Set it to the newly appended event's ID only when a new `CapabilityAttemptAnalyzedEvent` is emitted; otherwise return it as `None` when the analyzer processes a pending result without an analyzed event.

2. **No Investigation node is registered.** The active graph currently routes `agentic_loop_tool_analyzer` directly to `agentic_loop_decision`. Register a dedicated Investigation node and route Tool Analyzer → Investigation → Main-Agent Decision. The existing critic and terminal routing should remain unchanged.

3. **No Group 3 source-event validator is wired.** The deterministic application boundary already accepts an asynchronous validator. Group 3 should supply a small invocation-scoped validator that confirms every proposed source event ID exists in the current event log and belongs to the same Investigation. The validator must not silently accept unknown IDs. Proposal provenance remains the LLM proposal's directly supporting event references; the related decision event is interpretation context and is not automatically added to provenance.

4. **Evidence resolution belongs at the node boundary.** For the analyzed event's optional `evidence_id`, resolve the record using `get_workspace_evidence_store(state["workspace"])` and the Investigation's `thread_id`. If the event has no Evidence ID, provide empty Evidence context. If an Evidence ID is present but lookup fails or returns no matching record, treat that as an interpretation/application integration failure under Decision 10; do not fabricate Evidence content. The deterministic application boundary independently validates every Evidence ID referenced by an accepted proposal.

5. **The application result needs careful replay handling.** `apply_investigation_update()` returns the original accepted snapshot on an idempotent replay. That snapshot may predate later accepted Investigation changes. Therefore, when `was_replayed` is true, the node must not replace the current aggregate or ledger with the replay snapshot and must not append duplicate lifecycle entries. Preserve the latest state-owned aggregate and ledger. For a newly accepted result, publish the returned aggregate, append its ledger entries, and publish its idempotency record together in one node-state update.

6. **Failure preservation is not implemented in a node yet.** The existing Tool Analyzer and decision node do not implement the agreed Investigation interpretation/application failure boundary. The new node must catch post-initialization failures, preserve the existing aggregate/ledger/idempotency registry, record a bounded runtime observation/error, and return control to the Main-Agent Decision node. It must not catch or mask failures from initial Investigation construction, which remain fatal under Decision 11.

7. **Pending-event consumption must be explicit.** The Investigation node must clear the pending analyzed-event ID after handling, including NO_UPDATE and handled failure paths. It should resolve only the event matching that ID, not scan and reinterpret historical analyzed events.

#### 20.19.3 Confirmed source paths and dependency points

The current implementation points relevant to Group 3 are:

- `agents/terminal/state.py` — typed runtime state fields.
- `agents/terminal/nodes/task_initializer.py` — per-invocation state initialization.
- `agents/terminal/agentic_loop/agentic_loop_nodes.py` — Tool Analyzer and the location for the new Investigation node.
- `agents/terminal/runtime_graph.py` — node registration and active graph edges.
- `agents/terminal/agentic_loop/events/event_models.py` and `events/event_publisher.py` — event identity, relationships, and append validation.
- `agents/terminal/agentic_loop/investigator/investigation_interpretation.py` and `investigation_agent.py` — focused input and interpretation operation.
- `agents/terminal/agentic_loop/investigator/investigation_updates.py` and `investigation_contracts.py` — deterministic application and immutable result/replay contracts.
- `agents/terminal/evidence/store.py` and `evidence/sqlite_store.py` — existing Evidence lookup contract and implementation.
- `agents/terminal/agentic_loop/agentic_loop_operations.py` — capability execution already retains Evidence using the workspace EvidenceStore factory.

The workspace root is resolved and stored in TerminalState by the existing initializer. Capability execution already uses the same workspace-scoped EvidenceStore factory, so the Investigation node can resolve the same Evidence using the existing thread ID and workspace. The current EvidenceStore is workspace-backed, while its `get` operation is thread-scoped.

#### 20.19.4 Minimal Group 3 patch sequence confirmed

The inspection supports the existing Group 3 scope and patch order, with no need for a new service/container or Evidence abstraction:

- **Patch 3.1:** Add the pending analyzed-event ID to TerminalState and initializer defaults; publish the new event ID from the Tool Analyzer only when it appends a new analyzed event.
- **Patch 3.2:** Add the dedicated Investigation node. Resolve the pending event and optional decision by explicit IDs, resolve optional Evidence through the existing store, build the existing interpretation input, and call the existing interpretation operation.
- **Patch 3.3:** Add the invocation-event source validator and deterministic application call. Handle NO_UPDATE, newly accepted updates, idempotent replay, and post-initialization failures while preserving state as specified above.
- **Patch 3.4:** Register the node and update the active graph edge to Tool Analyzer → Investigation → Main-Agent Decision without changing critic or terminal routing.
- **Patch 3.5:** Add focused tests for node behavior and graph routing, including event trigger identity, decision correlation, Evidence lookup, accepted/no-update/rejected/replayed outcomes, failure preservation, and pending-event clearing.

Before each patch, fetch the exact current file contents and relevant tests again. Source and test patches remain manual for the user to apply; after application, review the saved branch files before proceeding. Testing remains deferred until the agreed Group 3 verification step.

**Group 3 inspection conclusion:** The required contracts and persistence mechanisms are already present. The main missing pieces are the pending event trigger, the dedicated graph node, its deterministic wiring, and failure/replay-safe state publication. Proceed with Patch 3.1 only; do not expand scope beyond the agreed Group 3 requirements.

---

## 20.20 Group 3 completion and Group 4 context-boundary review

### A. Group 3 verification

**Status: GROUP 3 IMPLEMENTED; SAVED SOURCE REVIEWED; USER-REPORTED FOCUSED TESTS PASS.**

The user reports that the focused Group 3 test file now passes all seven tests after correcting the invalid-source-reference test assertion to check the stable wrapped validation error exposed by the update application boundary.

Group 3 is therefore treated as complete under the agreed verification process. This is a user-reported test result; no independent test execution is claimed here.

### B. Group 4 scope clarification — remove TaskPlan-oriented context

Before implementing the Investigation context projection, the existing Main-Agent context builder must be decoupled from TaskPlan-oriented memory.

The current `agents/terminal/agentic_loop/agentic_loop_context.py` builder includes:
- Active Task Memory, formatted from `state["active_memory"]`.
- Current Task Plan, formatted from `state["task_plan"]`.
- Recent Execution History, formatted from `state["execution_memory"]`.

These are not part of the agreed Agentic Loop memory architecture. The Agentic Loop has its own Investigation state, event stream, observations, tool-result records, and recent-action summaries. Therefore:

1. Remove the Active Task Memory section and its formatter dependency from the Agentic Loop decision context.
2. Remove the Current Task Plan section and its formatter dependency from the Agentic Loop decision context.
3. Do not replace either section with another TaskPlan-derived representation.
4. Keep the change scoped to the Agentic Loop context builder and its tests; do not remove shared state fields or alter the broader TaskPlan workflow as part of this patch.

### C. Execution-history source inspection

The existing Recent Execution History section reads `state["execution_memory"]` and formats `ExecutionMemory.attempts` through `format_execution_summary()`.

The current source path explains why this section has appeared empty in runtime prompts:

- `task_initializer_node` initializes `execution_memory` with a new, empty `ExecutionMemory()`.
- The active Agentic Loop capability node calls `execute_selected_capability()` and publishes the returned observation, tool-result record, recent-action summary, and updated `active_memory`.
- That capability node does not publish an updated `execution_memory` or append an execution attempt to `ExecutionMemory.attempts`.
- `format_execution_summary()` returns “No execution history available.” whenever `execution_memory.attempts` is empty.
- The `execution_memory_finalize_node` and related legacy execution-memory nodes are registered in `runtime_graph.py`, but the graph source labels these legacy execution nodes as intentionally not part of the active execution path.

**Finding:** the existing `execution_memory` field is not a useful source of execution history for the active isolated Agentic Loop path. Its empty prompt section is consistent with the current implementation; this is not merely a formatting defect.

The active loop already maintains separate runtime records:
- `agentic_loop_recent_actions` for concise action summaries;
- `agentic_loop_observations` for analyzed and runtime observations;
- `agentic_loop_tool_results` for structured capability-result metadata;
- Investigation events for decision and capability-attempt correlation.

These are the current Agentic Loop-owned sources. The existing TaskPlan `ExecutionMemory` must not be treated as if it were populated by this loop.

**Group 4 decision:** remove the existing Recent Execution History section from the Main-Agent context builder rather than presenting an always-empty TaskPlan execution-memory projection. Do not add a replacement attempt-history section in this patch. The Main Agent already receives recent action summaries and observations; Investigation context will add the structured objective/question/finding progress. Any future need for a richer attempt-history projection must be justified by a concrete gap in those existing Agentic Loop-owned records and handled as a separately agreed change.

### D. Revised Group 4 implementation order

**Patch 4.1 — Decouple and extend Main-Agent context**

Modify `agents/terminal/agentic_loop/agentic_loop_context.py` and focused tests to:
1. Remove Active Task Memory from the context projection.
2. Remove Current Task Plan from the context projection.
3. Remove Recent Execution History from the context projection because the active Agentic Loop does not populate `ExecutionMemory.attempts`.
4. Add a bounded deterministic Investigation projection containing objective, status, revision, Question content/status, Finding content/status, and relevant Finding-to-Question / Finding-to-Finding relationships.
5. Keep existing workspace, recent-action, runtime-situation, capability, and observation context behavior unless a test demonstrates a direct conflict.
6. Never expose the complete lifecycle ledger or idempotency registry.

The projection must be bounded by explicit small constants for the number of Questions and Findings and for rendered text lengths. It must handle missing or invalid optional Investigation state without serializing the full state or introducing fallback domain facts.

**Patch 4.2 — Integration verification**

Verify that:
- An accepted Investigation update is visible to the next Main-Agent decision context.
- NO_UPDATE leaves the Investigation projection unchanged.
- Investigation interpretation/application failure preserves the accepted Investigation projection and allows the next decision.
- TaskPlan, ActiveTaskMemory, and ExecutionMemory content is not included in the Main-Agent context.
- Lifecycle ledger and idempotency registry contents are not exposed.
- The capability-result → Tool Analyzer → Investigation → Main-Agent Decision cycle behaves as agreed.

No source or test files were changed by this report amendment. The implementation remains limited to the existing invocation-scoped LangGraph Agentic Loop.


---

## 20.21 Group 4 completion — Main-Agent Investigation context and handoff verification

**Status: GROUP 4 IMPLEMENTED; SAVED SOURCE REVIEWED; USER-REPORTED FOCUSED TESTS PASS.**

The user reports that both focused Group 4 test files pass after correcting the integration test fixture to provide the task goal through the top-level `state["goal"]` field expected by the existing `_goal()` helper.

The saved Group 4 implementation was reviewed in the target branch:

- `agents/terminal/agentic_loop/agentic_loop_context.py`
- `agents/terminal/agentic_loop/tests/test_agentic_loop_context.py`
- `agents/terminal/agentic_loop/tests/test_agentic_loop_investigation.py`
- `agents/terminal/agentic_loop/agentic_loop_nodes.py`
- `agents/terminal/runtime_graph.py`

### 20.21.1 Patch 4.1 — Context projection

The Main-Agent context builder now removes the following TaskPlan-oriented sections:

1. Active Task Memory.
2. Current Task Plan.
3. Recent Execution History.
4. Latest Plan Execution Outcome.

The builder adds a bounded deterministic Investigation projection containing the Investigation objective, status and revision, bounded Question and Finding entries, and the relevant relationship IDs. The existing workspace, recent-action, runtime-situation, capability, and observation context remains in place.

The projection does not read or render the Investigation lifecycle ledger or idempotency registry. The implementation uses explicit limits for the number of Questions and Findings, rendered text length, and relationship IDs.

The removal of Latest Plan Execution Outcome is part of the same context-boundary decision: it is TaskPlan execution output and does not belong in the isolated Agentic Loop's Main-Agent context. It must not be reintroduced as a substitute for Investigation state.

### 20.21.2 Patch 4.2 — Accepted update reaches the next decision

The added integration test exercises the following sequence:

1. The Investigation node receives the pending analyzed event and accepts an Investigation update.
2. The test applies the node's returned state update to the state, simulating LangGraph's state merge.
3. The Main-Agent decision node is invoked with that merged state.
4. The decision operation is mocked, and the test captures the context built for that decision.
5. Assertions verify that the next decision context contains the updated Investigation revision and newly accepted Question, while lifecycle ledger and idempotency registry data remain absent from the prompt projection.

The first test run exposed a test-fixture mismatch, not a production-code defect. The existing `_goal()` helper reads an object-style task goal and otherwise falls back to the top-level `state["goal"]`; it does not read `state["task"]["goal"]` when task is a dictionary. The fixture was corrected to set the top-level goal. No production change was required.

This is a node-to-node integration test with a simulated LangGraph state merge, not a full compiled-graph execution with a real LLM. That scope is sufficient for the specific state-handoff/context-projection contract. Existing tests separately cover NO_UPDATE, handled failure preservation, and graph routing; duplicating those cases in this handoff test is not required.

### 20.21.3 Verification and conclusion

The user reports that both focused test files pass:

- `agents/terminal/agentic_loop/tests/test_agentic_loop_investigation.py`
- `agents/terminal/agentic_loop/tests/test_agentic_loop_context.py`

The tests were not independently executed in this review environment. This report records the user's test result and does not claim independent execution.

**Group 4 conclusion:** the agreed context-boundary and accepted-update handoff requirements are implemented and the user reports the focused tests pass. Group 4 is complete. Do not expand this scope with a new execution-history mechanism, TaskPlan-derived context, or additional speculative memory projection. The next work should follow the separately agreed implementation order; Group 4 does not authorize reopening the broader runtime architecture.


## 20.22 Final Group 4 integration-coverage review

### A. Source and test files reviewed

The following saved branch files were inspected for the final Group 4 coverage check:

- `agents/terminal/agentic_loop/tests/test_agentic_loop_investigation.py`
- `agents/terminal/agentic_loop/tests/test_agentic_loop_context.py`
- `agents/terminal/runtime_graph.py`

The reviewed investigation test file contains:
- Investigation-node behavior tests for no pending event, accepted update, NO_UPDATE, invalid source-event reference, missing referenced Evidence, and idempotent replay;
- A graph-edge test confirming Tool Analyzer → Investigation → Main-Agent Decision, while preserving critic and terminal edges;
- A node-to-node handoff test that invokes the Investigation node, manually merges its returned state update into a dictionary, then invokes the Main-Agent decision node and inspects the projected context.

The context test file covers the bounded Investigation projection and exclusion of TaskPlan-oriented and internal lifecycle bookkeeping fields.

### B. Coverage conclusion

**The reviewed tests do not execute the complete capability-result → Tool Analyzer → Investigation → Main-Agent Decision sequence through the compiled `runtime_graph`.**

The node-to-node handoff test is useful and verifies the accepted Investigation state is visible to the next decision. However, its state merge is simulated by the test, and it begins with a preconstructed analyzed event and pending-event identity. The graph-edge test verifies topology only. Neither test proves that a capability result is published by the real graph path, analyzed by the Tool Analyzer, interpreted/applied by the Investigation node, and then consumed by the next Main-Agent decision in one compiled-graph invocation.

This is a **test-coverage gap**, not evidence of a production runtime defect. No production architecture or runtime code change is justified by this finding.

### C. Remaining verification action

Before closing the original Group 4 acceptance criteria, add the smallest focused integration test that exercises the existing compiled LangGraph path and verifies the complete cycle. Keep external/model operations deterministic through test doubles or monkeypatching; do not introduce a second graph, standalone runner, alternate execution path, or production abstraction solely for the test.

The test should establish only the agreed path:
1. A capability result reaches the Tool Analyzer through the compiled graph.
2. The Tool Analyzer publishes the analyzed event and pending-event identity.
3. The Investigation node processes that event and applies an accepted Investigation update.
4. The subsequent Main-Agent decision receives the updated Investigation projection.

Existing tests remain responsible for the already-covered NO_UPDATE, failure-preservation, Evidence-resolution, idempotency, and routing contracts; do not duplicate those cases in the new integration test unless the compiled-graph setup makes a specific assertion necessary.

**Status:** Group 4's implementation and focused node/context tests remain complete as recorded in Section 20.21. The broader end-to-end verification item in Section 20.15 remains open pending this one compiled-graph integration test. No tests were run during this review, and no source or test files were changed.


---

## 20.23 Investigation Agent structured-output parsing failure — run analysis and source inspection

**Status: RUN SYMPTOMS CONFIRMED; RELEVANT SOURCE INSPECTED; ROOT CAUSE NOT YET ISOLATED.**  
**Scope:** Investigation Agent structured interpretation and its shared LLM client/parser path. This section records the January 2, 2027 run-log analysis and the saved branch source inspected afterward. No source-code or test files were modified, and no tests were run.

### 20.23.1 Run evidence and symptoms

The supplied run log records repeated Investigation interpretation failures after capability results for directory listing, code-intelligence inspection, and code-intelligence reading. Each reaches the same terminal parser exception:

`OutputParserException: Failed to parse or heal structured output.`

The run also records failed automatic healing attempts. The relevant run-log excerpts are at lines 823–858, 902–932, and 965–985 of the supplied log.

At least one captured malformed-output excerpt ends partway through a JSON field. This is consistent with truncation, but the log alone does not prove whether the provider actually truncated the response or whether the logging/capture path shortened it. Preserve this as an unresolved hypothesis until the raw response and provider completion metadata are captured before parsing.

The Investigation state revision remains at its initial expected revision in the failed cycles. That is consistent with proposals not being accepted; it is not, by itself, an independent cause.

### 20.23.2 Saved source inspected

The following saved files were inspected on `domain-expansion/knowledge-and-self-improvement-design`:

- `llm/llmclient.py` — blob SHA `098457c4abfba09799577c15327e98e033f38c75`.
- `agents/terminal/agentic_loop/investigator/investigation_agent.py` — blob SHA `e54279a4022d0cc3f6b9e605dc215fc028cd1a6a`.
- `agents/terminal/agentic_loop/investigator/investigation_interpretation.py` — blob SHA `1f6b9eff999ddb41f6497d3a1e9a5e665dfbf857`.
- `agents/terminal/agentic_loop/investigator/investigation_proposals.py` — blob SHA `7a1ad302a64e2b1824582469adfb7b08674407eb`.
- `agents/terminal/prompts/investigation_agent_prompt.py` — blob SHA `dc582755b6af7f0b615cf9f04e3afeb3a0194c0e`.
- `agents/terminal/agentic_loop/agentic_loop_nodes.py` — inspected as part of the Investigation node/error boundary.

The Investigation Agent calls `call_nvidia(..., subagent=True, state_model=InvestigationInterpretationOutcome)`. The interpretation output is an envelope containing an outcome enum, non-empty reason, and optional proposal. `UPDATE_PROPOSED` requires a proposal; `NO_UPDATE` forbids one. The nested proposal includes UUID-normalized identifiers, non-empty source references, multiple nested transition models, status-dependent required fields, and `extra="forbid"` throughout the relevant proposal contracts.

The event-interpretation prompt asks for one such envelope and embeds the complete serialized Investigation, analyzed event, related decision, and resolved Evidence context. The prompt also appends Pydantic format instructions in the LLM client.

### 20.23.3 LLM-client findings

The structured NVIDIA path currently:

1. Builds separate streaming and non-streaming OmniRoute ChatOpenAI clients.
2. Streams the complete model response through `_stream_llm_response()`.
3. Accumulates only each chunk's `content` into `full_content`.
4. Passes that string to `_robust_pydantic_parse_async()`.
5. Uses the non-streaming client for two LLM healing attempts if local parsing fails.

There are several concrete weaknesses in this path:

**A. The streaming helper discards provider completion metadata.**  
`_stream_llm_response()` returns only the concatenated content string. It does not preserve the final chunk's generation metadata, finish reason, usage, or any provider-specific indication that the output ended because a token limit was reached. Consequently, the structured parser cannot distinguish an ordinary completed response from a length-limited/incomplete response.

**B. The current parser suppresses the diagnostic exception at every meaningful validation stage.**  
Direct parsing, normalized parsing, JSON decoding, and candidate Pydantic validation all discard the actual exceptions. `_validate_candidate()` catches every exception and returns `None`. The final exception therefore reports only that parsing/healing failed; it does not tell us whether the failure was malformed JSON, missing fields, an invalid enum, a UUID failure, a cross-field validator rejection, or forbidden extra data. This is a confirmed observability defect and materially obstructs diagnosis.

**C. The balanced JSON extractor cannot repair a genuinely truncated object.**  
It extracts only fully balanced candidates. If generation ends mid-object, it returns no complete root candidate, after which the parser immediately escalates to LLM healing. The extractor is not inherently wrong here; it simply cannot recover omitted content.

**D. Healing repeats the same large-context/large-schema problem.**  
Both healing prompts include the original structured prompt, the complete malformed output, and the full Pydantic schema instructions. The second attempt asks for reconstruction from the same content. If the response was truncated because the output contract is too large or provider output budget is insufficient, these retries do not address that constraint and may reproduce it. They can also obscure the distinction between invalid syntax and valid JSON that violates domain validation.

**E. The OmniRoute request sets a 16,384-token maximum completion budget, but this is only a configured ceiling.**  
The source sets `max_completion_tokens=16384` as the default and passes it to ChatOpenAI as `max_tokens`. This does not prove that the provider/model actually delivered that budget, nor that the stream ended due to this limit. Current logging does not record the finish reason or response usage, so the run cannot establish the actual cause.

**F. The stream path and healing path use different client invocations.**  
The main output is generated by the streaming client with a 600-second timeout. Healing uses a separate non-streaming client with the default shorter timeout. This is not necessarily a bug, but failures in healing may represent different timeout/provider behavior. Healing exceptions are printed, but the final parse exception does not retain structured details from each attempt.

### 20.23.4 What is and is not established

**Confirmed:**
- The same Investigation structured-output parser path is used for each failed interpretation call.
- Parsing failures are converted into generic exceptions after swallowed parsing/validation errors.
- Stream completion metadata is dropped before parsing.
- The proposal schema is nested and contains conditional and cross-field validation.
- Healing uses a large prompt containing the original request, full schema instructions, and malformed output.
- The Investigation node catches the resulting exception, records a bounded runtime observation, clears the pending trigger, preserves accepted Investigation state, and allows the graph to continue.

**Not yet established:**
- That the provider truncated the JSON.
- That the output-token limit was reached.
- That any particular Pydantic field or validator is the failing constraint.
- That OmniRoute model mapping caused these failures.
- That the Investigation prompt alone is too large.
- That a parser rewrite or schema simplification is required.

The apparent partial JSON tail in the run log makes truncation plausible, but it is not sufficient evidence to claim it as the root cause.

### 20.23.5 Separate semantic-quality findings from the parse defect

The same run contains reasoning errors that remain independent of parser mechanics:

- A directory listing explicitly marked incomplete is treated as sufficient to resolve a broad directory-coverage question.
- A zero-symbol code-intelligence inspection is treated as more conclusive than its result warrants.
- `main.py` is elevated from a plausible candidate to the confirmed application entry point without evidence ruling out the other runtime scripts.

These are output-quality and evidence-interpretation problems. They should not be conflated with the structured-output parser defect. A syntactically valid and schema-valid proposal can still be semantically unsupported.

The main agent also returns FINISH while the terminal output explicitly says the authoritative completion gate was not run and the result is partial completion. The user-facing answer nevertheless claims that all questions were resolved. This is a completion-claim consistency problem, not a parser failure. Do not change the runtime architecture to address it as part of the parsing investigation.

### 20.23.6 Next investigation sequence

Proceed in this order, without changing the architecture or expanding the feature scope:

1. **Make parsing failures observable.** Preserve and report the last JSON decoding exception and the Pydantic validation exception for the largest extracted candidate. Distinguish empty output, malformed/incomplete JSON, valid JSON with schema errors, and parser-format noise. Do not silently suppress all candidate validation errors.
2. **Capture the stream terminal metadata.** Retain the final generation chunk metadata and, where available, the provider finish reason and usage. Log the response character count and a bounded raw-output tail/head. Avoid logging full sensitive prompts or unbounded response bodies.
3. **Verify provider behavior.** Check actual OmniRoute/provider finish reason and usage for one reproduced call. Only then decide whether generation truncation is present.
4. **Inspect model-level validation failures.** Use the real Pydantic exception to identify the precise invalid/missing field or validator. Check whether the schema is imposing fields that the prompt/model frequently omit or whether conditional contracts are too demanding for one large response.
5. **Only then choose the smallest correction.** A confirmed token-limit failure, schema-contract issue, content-normalization bug, or model/provider behavior requires a different targeted fix. Do not simplify the domain model or redesign the Investigation Agent before identifying the actual failure category.

### 20.23.7 Scope guard

The first code change, once agreed, should be limited to diagnostic visibility in `llm/llmclient.py` and its focused tests. Do not change the Investigation domain model, update application, Main-Agent prompt, graph topology, or memory architecture in the same patch.

Source and test files must continue to be patched manually by the user. After a patch is applied, inspect the saved branch files before proceeding. Keep tests deferred until the user agrees on the verification step. No code or test files were changed and no tests were run during this inspection.
