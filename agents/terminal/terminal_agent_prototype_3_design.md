# CASO Terminal Agent — Prototype 3 Design Record

> **Status:** Living design record; R1.3-A through R1.3-H and R1.4-A through R1.4-F complete (R1.4-D/E/F test validation user-reported); R1.4-G end-to-end test gate explicitly waived; **R1.5-A through R1.5-D complete; focused and full retrieval tests user-reported passing**; **R1.6-B B4–B7 implementation recorded; B7 source audit and user-reported tests recorded, but milestone closure/acceptance is not confirmed**; remaining R1.6 agent-facing retrieval work is still open.  
> **Repository:** `Shoshinmai/CASO`  
> **Branch:** `domain-expansion/knowledge-and-self-improvement-design`  
> **Scope:** `agents/terminal`  
> **Important:** Terminal Agent is a **subagent of CASO**, not CASO itself.

---

## Future Improvements (Deferred)

This section captures useful improvements identified during implementation or design discussions that are intentionally deferred so they do not expand the scope of the active milestone. These items are proposals, not current implementation requirements.

### F1 — Projection-specific retry independent of backfill traversal

**Origin:** R1.6-B B6 discussion — December 13, 2026.

The current B6.5 runner uses a conservative page-checkpoint rule: it advances a thread cursor only after every Evidence record in the page has terminal outcomes for both dense and lexical projections and the corresponding status persistence has succeeded. If one projection fails while the other succeeds, the page is retried; idempotent index upserts make replay of the successful projection safe.

A possible future optimization is to separate **backfill traversal progress** from **per-projection completion**:

- Advance the traversal cursor once each Evidence record's per-projection outcomes have been durably recorded, even if one projection remains failed.
- Preserve independent dense and lexical status for each Evidence record.
- Add a way to query Evidence with a pending/failed projection, independently of the traversal cursor.
- Retry only the failed projection, avoiding unnecessary repetition of a projection that has already succeeded.
- Ensure status-persistence failures never allow the traversal cursor to move past work whose outcome cannot be reliably recovered.

For example, if dense indexing succeeds and lexical indexing fails for Evidence records 61–80, the cursor could advance to 80 after those distinct outcomes are durably persisted. A later retry operation would select the failed lexical projection for those records without rewriting their successful dense entries.

**Trade-off:** This may reduce redundant indexing work for large backfills, especially when one projection is expensive or intermittently unavailable. It introduces a separate incomplete-projection discovery/retry mechanism and a more complex recovery contract. The current conservative B6 behavior remains unchanged unless this improvement is explicitly designed, implemented, and tested in a later work item.

---

## 0. Purpose of This Document

This document is the living design record for **Terminal Agent Prototype 3**.

### Current project status — December 14, 2026

This summary is the current source of truth for phase status. Earlier implementation logs and status snapshots are retained as historical records of what was known at the time; where an older snapshot conflicts with this summary or the later completion records, the later record takes precedence.

| Area | Current status | Notes |
|---|---|---|
| Terminal Agent Prototype 2 runtime | **Complete baseline** | Runtime/execution architecture is retained; do not redesign it to solve output representation. |
| Evidence + provenance foundation | **Complete** | Evidence is distinct from active memory and retained independently. |
| Workspace-scoped authoritative EvidenceStore | **Implemented** | SQLite owns authoritative EvidenceRecords; thread isolation is within workspace scope. |
| R1.1 contracts/search representation | **Complete** | Backend-independent retrieval contracts established. |
| R1.2 semantic projection + embedding | **Complete** | Deterministic SearchDocument projection and Qwen3 embedding provider validated, including the real-provider smoke boundary recorded in Section 69. |
| R1.3-A through R1.3-H dense retrieval | **Complete** | Persistent workspace-scoped LanceDB, DenseIndexer, DenseSemanticRetriever, filtering, consistency checks, and pipeline tests are recorded in Sections 80–84. |
| Active runtime Evidence retention | **Connected** | Successful capability results are retained to SQLite through the shared agentic-loop execution operation. |
| Dense indexing / semantic retrieval in active runtime graph | **Connected through R1.6-B B7** | Newly persisted Evidence is sent to the shared indexing coordinator after capability execution; dense and lexical projections are attempted independently on a best-effort basis. This does not add automatic retrieval to reasoning. See Section 84.32. |
| R1.4 lexical/BM25 retrieval | **R1.4-A through R1.4-F complete; R1.4-G waived** | Contracts, normalization/query encoding, persistent SQLite FTS5/BM25 index, LexicalIndexer, Evidence-resolving LexicalRetriever, and scope/filter verification are complete. The separate end-to-end pipeline/regression test phase was explicitly waived; this is not recorded as a passing test gate. See Sections 84.17 and 84.11–84.16 for the historical plan. |
| R1.5 RRF + hybrid retrieval | **Complete — R1.5-A through R1.5-D** | RRF, concurrent hybrid orchestration, public package exports, and composed dense → lexical → hybrid → RRF regression tests are present on the target branch. The user reports the focused pipeline tests and full retrieval suite pass. See Sections 84.18–84.21. |
| R1.6 agent-facing retrieval integration | **In progress — B4–B7 implementation recorded; B7 closure/acceptance not confirmed** | Conservative Evidence eligibility, indexing/backfill, and live post-persistence indexing are recorded as implemented. The user challenged the prior declaration that B7 was closed; implementation/test status must not be conflated with user acceptance or phase closure. Remaining agent-facing retrieval service/capability work is open. No blanket automatic retrieval before every reasoning step. See Sections 84.24, 84.32, and 84.33. |
| R1.7 LangSmith evaluation and observability | **Planned after R1.6** | Evaluate retrieval and agent-level context usefulness with reproducible datasets, reviewed relevance judgments, traces, metrics, latency, and failure analysis. LangSmith is not a production retrieval dependency. |
| R1.8 retrieval orchestration / trigger policy | **Planned after evaluation** | Decide when the agent should explicitly invoke retrieval based on information need and context sufficiency; do not retrieve automatically before every reasoning step. |
| R2–R5 advanced retrieval | **Future, evidence-driven** | R2 reranking; R3 context quality, semantic deduplication and MMR; R4 multi-hop / relationship-aware retrieval and query reformulation; R5 retrieval self-improvement. |
| Evidence quality assessment / knowledge synthesis | **Later P3-6 workstream** | LLM-assisted assessment and synthesis may annotate or derive knowledge from retained evidence; it must not replace raw evidence or become an ingestion gate. |
| Investigation State / Decision Continuity | **Accepted architecture; implementation not started** | Separate task/thread-scoped operational state, not part of EvidenceStore or LanceDB. See Section 76. |
| Output/presentation layer | **Deferred** | Raw/stale internal state representation must be handled at the output boundary, not by destabilizing the healthy runtime. |

**Immediate next step:** **R1 work is paused by user direction** while more serious concerns are raised and assessed. Do not proceed with additional R1.6 retrieval service/capability design or implementation until those concerns have been discussed. B4–B7 implementation details and reported test status remain documented, but the user's objection to declaring B7 closed means milestone acceptance/closure is not confirmed. Do not interpret B7 as automatic retrieval before every reasoning step or as completion of all R1.6 work. R1.6-A design/contracts are recorded in Section 84.24. R1.4-G remains explicitly waived, not passed, and its missing end-to-end lexical validation remains a known risk. Preserve the healthy runtime architecture: no runtime-graph redesign is implied. R1.7 and R1.8 remain later phases, not current work.

**Important distinction:** R1.3 completion means the dense retrieval subsystem and its storage boundaries are implemented and tested. It does not mean the agent automatically indexes or retrieves evidence during a whole-agent run.

Its purpose is to preserve:

- why Prototype 3 exists,
- the problem we are solving,
- research/design principles established before implementation,
- architectural requirements and invariants,
- the design decisions made in Steps 1–5,
- decisions intentionally left open,
- implementation discoveries,
- changes to the architecture as implementation progresses,
- and future design decisions.

This document should be **updated as the implementation teaches us more**.

The design is not considered immutable. Steps 1–5 represent our current architectural hypothesis. Implementation and testing may refine the boundaries.

---

# 1. Context — What Came Before Prototype 3

## 1.1 Terminal Agent vs CASO

The Terminal Agent is a **subagent of CASO**.

It is responsible for terminal-oriented agent work such as:

- inspecting codebases,
- reading files,
- running terminal tools,
- investigating repositories,
- executing tasks,
- reasoning about discovered information,
- and eventually producing rich outputs/reports.

Prototype 3 is therefore a **Terminal Agent architecture effort**, not a redesign of CASO as a whole.

---

## 1.2 Prototype 2

Prototype 2 established a functioning runtime/execution architecture.

The important conclusion from Prototype 2 was:

> **The runtime flow and execution architecture are healthy.**

The latest end-to-end testing established that the runtime itself should not be redesigned merely because the representation of internal state/memory is too raw for user-facing output.

That representation issue was deliberately deferred to a later output/presentation layer.

### Prototype 2 principle

**Do not destabilize the healthy runtime to solve a representation problem.**

Prototype 3 must therefore build on top of the existing execution/runtime foundation rather than replacing it.

---

# 2. The Problem That Initiated Prototype 3

The Terminal Agent currently relies heavily on **active/working memory as the information available to its reasoning process**.

This works for small tasks, but becomes problematic for larger investigation/reporting tasks.

Example:

> User asks the Terminal Agent to produce a detailed report about a codebase.

The agent may need to:

1. search the repository,
2. inspect many files,
3. understand relationships between components,
4. compare implementations,
5. inspect tests,
6. trace execution,
7. revisit earlier discoveries,
8. synthesize the information,
9. produce a report.

The problem is that the agent cannot simply keep all of this rich information inside its immediate context.

A simplified representation of the existing problem is:

```text
Environment
    ↓
Tools / File Reads
    ↓
Rich Information
    ↓
Active / Working Memory
    ↓
Context limitations
    ↓
Information becomes unavailable or overly compressed
```

This creates the fundamental Prototype 3 problem:

> **How can the Terminal Agent retain rich information, progressively process it into richer understanding, retrieve it later, and use it for reasoning without requiring the entire investigation to remain inside the immediate context?**

---

# 3. Core Goal of Prototype 3

Prototype 3 should allow the Terminal Agent to:

```text
Acquire information
      ↓
Retain information
      ↓
Process information
      ↓
Build understanding
      ↓
Preserve relationships/provenance
      ↓
Retrieve relevant information later
      ↓
Reconstruct useful working context
      ↓
Reason over it
      ↓
Continue investigating when necessary
```

The core success condition is:

> **The agent can investigate something larger than its immediate context, retain what it learned in a structured form, forget it from immediate working context, retrieve it later, and continue reasoning from the retrieved information.**

---

# 4. Research Before Architecture

Before designing Prototype 3, research was performed into how modern coding/agent systems approach large-context codebase understanding.

The research included systems and discussions around:

- Cursor codebase indexing,
- Claude-style agent workflows,
- Codex-style repository interaction,
- codebase indexing and retrieval,
- search-oriented agent workflows,
- persistent/contextual knowledge,
- and Prime Agent/self-improvement concepts.

Specific research links were also examined, including:

- Towards Data Science — Cursor codebase indexing
- Cursor — secure codebase indexing
- Medium — Cursor indexing large codebases
- LinkedIn discussion on codebase indexing
- YouTube discussions about Cursor/codebase understanding
- X/article discussion related to Cursor/indexing
- Prime Agent related articles/documentation

The research was used as **input to design principles**, not as a blueprint to copy.

---

# 5. Design Principles Extracted From Research

The following principles became the basis for Prototype 3.

## 5.1 Do not treat the entire codebase as one context

The agent should not attempt to put the entire repository into its active context.

Instead:

```text
Repository
   ↓
Information acquisition
   ↓
Structured representations
   ↓
Relevant retrieval
   ↓
Working context
```

---

## 5.2 Search/retrieve information when needed

The agent should be able to retrieve relevant information rather than relying solely on what happened to remain in active memory.

This creates a distinction between:

- information that exists,
- information that is relevant,
- and information currently visible to the model.

---

## 5.3 Working context is not the same as knowledge

The immediate context should be treated as a **working representation**, not the permanent source of truth.

This is one of the most important Prototype 3 principles.

```text
Persistent Information
        ↓
Context Assembly
        ↓
Working Context
        ↓
LLM
```

---

## 5.4 Progressive synthesis

Raw information should be progressively transformed into more useful representations.

Conceptually:

```text
Raw Evidence
     ↓
Finding
     ↓
Relationship
     ↓
Understanding
     ↓
Knowledge
```

The agent should be able to build richer information from previously acquired information.

---

## 5.5 Preserve provenance

Derived understanding should remain traceable to the information that supports it.

Example:

```text
Understanding U1
    ↓ supported by
Finding F1
Finding F2
    ↓ derived from
Evidence E1
Evidence E2
```

This allows the agent to verify and refine its own understanding.

---

## 5.6 Retrieval and reasoning should be separate

Retrieval answers:

> What information might be relevant?

Context assembly answers:

> What information should the model actually see?

Reasoning answers:

> What does the information mean?

These should remain separate responsibilities.

---

## 5.7 Self-improvement should be separate from task knowledge

Task knowledge describes the environment/project.

Self-improvement knowledge describes how the agent itself can work better.

```text
Task Knowledge
    → What I know about the task/project

Agent Knowledge
    → What I know about how to operate better
```

---

## 5.8 Self-improvement should not destabilize task execution

Self-improvement should operate as a separate loop and should not constantly interrupt the active task.

Experience can be collected during execution and reflected upon at appropriate boundaries.

---

## 5.9 Execution and cognition should be separated

Execution answers:

> How do I perform an action?

Cognition/information processing answers:

> What did I learn from that action, and what does it mean?

Prototype 3 should not turn the executor into a knowledge manager.

---

## 5.10 Storage and intelligence should be separated

The information store should not decide what information means.

Likewise, the intelligence layer should not depend on a specific storage implementation.

---

# 6. Architectural Requirements / Invariants

These principles were converted into architectural requirements.

## Requirement 1 — Runtime preservation

Prototype 3 must not require restructuring the healthy Prototype 2 execution runtime.

---

## Requirement 2 — Working-memory limitation must not imply knowledge loss

Information leaving active/working context must remain recoverable when appropriate.

---

## Requirement 3 — Evidence must have a durable boundary

Tool/environment results should enter the information system through a structured evidence boundary.

---

## Requirement 4 — Information must be progressively processable

The architecture must support transformations such as:

```text
Evidence
→ Finding
→ Understanding
→ Knowledge
```

---

## Requirement 5 — Provenance must survive transformation

Derived information must remain traceable to supporting evidence.

---

## Requirement 6 — Retrieval must be independent of working memory

The agent must be able to retrieve previously retained information without depending on that information still being present in active memory.

---

## Requirement 7 — Context must be constructed

The model should receive a context assembled for the current goal/question rather than directly consuming the entire information system.

---

## Requirement 8 — Investigation must be question-driven

Information acquisition should be driven by unresolved information needs rather than indiscriminate exploration.

---

## Requirement 9 — Retrieval should precede redundant investigation

When useful retained information already exists, the system should attempt to retrieve it before reacquiring the same information.

---

## Requirement 10 — Knowledge must evolve

New evidence must be capable of:

- confirming,
- refining,
- contradicting,
- superseding,
- or invalidating existing knowledge.

---

## Requirement 11 — Task knowledge and agent knowledge are distinct

Knowledge about the project/task must remain conceptually separate from knowledge about improving the agent's own behavior.

---

## Requirement 12 — Self-improvement is isolated

Self-improvement must not become a source of instability for the active task execution loop.

---

## Requirement 13 — Investigation progress must survive decision boundaries

The system must preserve the structured state of an investigation across main-agent decisions. This includes the questions being investigated, what is established or uncertain, the actions attempted, their outcomes, and constraints that apply to future actions.

---

## Requirement 14 — Evidence and investigation history are separate linked domains

Evidence represents what the agent observed. Investigation State represents what the agent was trying to establish and how the investigation progressed. Investigation State references evidence, observations, and artifacts; it does not own or replace them.

---

## Requirement 15 — Action attempts must be reconstructable

A stable action signature is useful for identity and duplicate detection, but is not a substitute for the original capability arguments, rationale, outcome, and links to resulting observations/evidence.

---

## Requirement 16 — Deterministic controls must not depend on semantic retrieval

Attempt counts, duplicate constraints, retry eligibility, and decision budgets must be directly accessible and enforceable by deterministic runtime/control code. Semantic retrieval is for relevant information discovery, not execution-policy enforcement.

---

## Requirement 17 — Execution completion is not objective verification

A successful tool call, exhausted action list, or terminated control loop must not by itself establish that an investigation question or the user's objective is verified.

# 7. Step 1 — Lifecycle

The first architectural step established the high-level lifecycle.

The Terminal Agent should move through an iterative cycle:

```text
Goal
 ↓
Establish investigation questions
 ↓
Build decision context from current Investigation State + relevant information
 ↓
Retrieve existing evidence
 ↓
If insufficient → select an investigative action
 ↓
Check deterministic constraints / budgets
 ↓
Execute through the existing runtime
 ↓
Record ActionAttempt + observation/artifact/result ↓Process and retain evidence
 ↓
Update Investigation State and question progress
 ↓
Build the next bounded decision context
 ↓
Main-agent reasoning
 ↓
Record advice disposition where applicable
 ↓
Repeat until verified, blocked, or bounded termination
 ↓
Produce result
```

This means the agent should not be modeled as:

```text
Plan once
→ execute everything
→ answer
```

Instead it should be capable of iterative information acquisition and reasoning.

---

# 8. Step 2 — Information Model

The information architecture was conceptually divided into levels.

## 8.1 Evidence

Raw information acquired from the environment.

Examples:

- file contents,
- terminal output,
- search results,
- test output,
- artifacts,
- execution results.

Evidence should retain provenance.

---

## 8.2 Finding

A meaningful observation derived from evidence.

Example:

```text
Evidence:
Several files mutate runtime state.

Finding:
Runtime state mutation is centralized through a particular boundary.
```

---

## 8.3 Relationship

A connection between information entities.

Examples:

```text
Component A → calls → Component B

Finding F1 → supports → Understanding U1

File A → implements → Component B
```

Relationships are important because codebase understanding is not only a collection of independent facts.

---

## 8.4 Understanding

A synthesized representation built from findings, relationships, and evidence.

Example:

```text
Understanding:
Task execution is coordinated by X, while state mutation is
centralized through Y and reconciliation is handled by Z.
```

---

## 8.5 Knowledge

Information considered useful enough to retain for future retrieval.

Knowledge may be:

- task-scoped,
- project-scoped,
- or eventually more durable/generalized.

---

## 8.6 Working Context

A temporary representation assembled for the current reasoning step.

Working Context is **not authoritative storage**.

It is a projection of relevant information.

---

## 8.7 Experience

Information about what happened while the agent operated.

Examples:

- successful strategy,
- failed strategy,
- repeated mistake,
- recovery pattern,
- inefficient investigation path,
- useful tool-selection pattern.

---

## 8.8 Agent Knowledge

Knowledge derived from experience that can improve future agent behavior.

```text
Experience
    ↓
Reflection
    ↓
Improvement candidate
    ↓
Evaluation
    ↓
Agent Knowledge
```

---

## 8.9 Investigation State

Investigation State is the task/thread-scoped operational representation of how an investigation is progressing.

It is distinct from Evidence and from durable project knowledge:

- **Evidence:** what the agent observed, with provenance.
- **Findings/Understanding/Knowledge:** what the agent derives from evidence.
- **Investigation State:** what the agent is trying to establish, what progress has been made, what has been attempted, and what constrains the next decision.

Investigation State links to EvidenceRecords, ObservationRecords, artifacts, and execution results by reference. It must not duplicate their full payloads or become another semantic index.

The initial conceptual records are defined in Section 25. Investigation State is scoped to an active investigation/thread; repository-level knowledge remains a separate information scope.
---

# 9. Step 3 — Operations

The information system needs operations rather than only passive storage.

Conceptual operations identified:

```text
Acquire
Normalize
Extract
Derive
Relate
Synthesize
Validate
Retain
Retrieve
Refine
Invalidate
Supersede
Compress
Archive
Reflect
Generalize
Evaluate
```

These operations should not necessarily become one class per operation.

They are architectural responsibilities.

---

# 10. Step 4 — Architectural Responsibilities

The responsibilities were divided into domains.

## 10.1 Execution Domain

Responsible for:

- task execution,
- runtime state,
- tools,
- workers,
- orchestration,
- reconciliation.

Prototype 2 owns this foundation.

---

## 10.2 Evidence Acquisition

Responsible for turning environment/tool outputs into structured evidence.

```text
Tool
 ↓
Tool Result
 ↓
Evidence
```

---

## 10.3 Information Processing

Responsible for transforming evidence into:

- findings,
- relationships,
- understanding.

---

## 10.4 Knowledge Management

Responsible for:

- retaining,
- refining,
- promoting,
- invalidating,
- superseding,
- archiving information.

---

## 10.5 Information Storage

Infrastructure for retaining and retrieving information.

The storage technology is deliberately not fixed yet.

---

## 10.6 Retrieval Engine

Responsible for finding information relevant to the current goal/question.

---

## 10.7 Context Builder

Responsible for:

- selection,
- prioritization,
- ordering,
- compression,
- deduplication,
- relationship preservation,
- context budgeting.

It produces a bounded projection for a particular decision. It must not treat raw TerminalState, the complete event history, or the entire information store as prompt context.

---

## 10.8 Investigation State / Decision Continuity

Responsible for maintaining the structured progress of the current investigation across decision boundaries.

It coordinates linked operational records for:

- investigation questions and their status,
- action attempts and their outcomes,
- decision constraints,
- critic-advice dispositions.

It references, but does not own, EvidenceRecords, observations, artifacts, or raw tool results. It is not the executor, EvidenceStore, semantic retriever, or self-improvement store.

The subsystem should expose structured state to the Decision Context Builder and deterministic control policies. The main agent remains responsible for choosing the next investigative action.

---

## 10.9 Working Memory

The current working representation available for reasoning.

It should not be treated as the complete knowledge system.

---

## 10.10 Validation / Reconciliation of Knowledge

Responsible for checking new evidence against existing understanding.

Possible outcomes:

```text
confirm
refine
contradict
invalidate
```

---

## 10.11 Experience Collector

Captures experience about agent operation.

---

## 10.12 Reflection / Self-Improvement

Transforms experience into possible reusable improvements.

---

## 10.13 Agent Knowledge

Retains validated improvements to the agent's behavior.

---

# 11. Step 5 — Control & Data Flow

The architectural control model introduced an **Agent Control Loop**.

The Agent Control Loop is the top-level cognitive orchestrator.

It coordinates domains but does not own their internal logic.

---

## 11.1 High-level control flow

```text
Goal
 ↓
Agent Control
 ↓
Initialize / update Investigation State
 ↓
Decision Context Builder
   ├── Investigation State
   ├── relevant Evidence / Knowledge
   ├── prior ActionAttempts
   ├── DecisionConstraints
   └── AdviceDispositions
 ↓
Main-agent decision
 ↓
Deterministic pre-execution checks
   ├── duplicate / retry policy
   ├── capability constraints
   └── decision budget
 ↓
Existing Execution Runtime
 ↓
Action result + observation + artifact
 ↓
Information Processing / Evidence retention
 ↓
Investigation State update
 ↓
Next Decision Context
```

---

## 11.2 Investigation Loop

```text
InvestigationQuestion
        ↓
Build decision context
        ↓
Main agent selects action + rationale
        ↓
Deterministic constraints / budget check
        ↓
ActionAttempt created
        ↓
Existing runtime executes
        ↓
Observation + artifact + normalized result
        ↓
Evidence extraction / retention
        ↓
Investigation State update
        ↓
Question progress assessment
        ↓
Next decision context
        ↺
```

Investigation remains question-driven, but question-driven acquisition alone is not enough. The state of the investigation and its attempts must persist across decisions. A question is not resolved merely because an execution succeeded or the loop terminated.

---

## 11.3 Knowledge Loop

```text
Evidence
 ↓
Findings
 ↓
Relationships
 ↓
Understanding
 ↓
Validation
 ↓
Retention
```

The loop should not necessarily run after every individual tool call. Meaningful batches/boundaries may be processed together.

---

## 11.4 Retrieval Loop

```text
Current Question
 ↓
Retrieval Query
 ↓
Relevant information
 ↓
Relevance filtering
 ↓
Context Builder
```

If retrieval is insufficient:

```text
Retrieval
 ↓
insufficient
 ↓
Investigation
```

---

## 11.5 Reasoning Loop

```text
Context
 ↓
LLM
 ↓
Information need
 ↓
Retrieve / investigate
 ↓
New Context
 ↓
LLM
```

This allows iterative reasoning.

---

## 11.6 Self-Improvement Loop

```text
Execution
 ↓
Experience
 ↓
Reflection
 ↓
Improvement Candidate
 ↓
Evaluation
 ↓
Agent Knowledge ↓
Future behavior```

Self-improvement should preferably not block the main task unnecessarily.

---

# 12. Control vs Execution

A critical boundary established in Step 5:

```text
Decision
   ≠
Execution
```

The Agent Control Loop can decide:

> "Inspect the executor implementation."

But the existing Prototype 2 runtime performs the action.

```text
Agent Control
 ↓
Action Request
 ↓
Prototype 2 Runtime
 ↓
Tool Execution
 ↓
Execution Result
 ↓
Information Domain
```

---

# 13. Prototype 2 / Prototype 3 Boundary

Prototype 3 should sit conceptually above the existing execution runtime.

```text
                 PROTOTYPE 3
              Cognitive Layer
                     │
                     ▼
               Agent Control
                     │
                     │ action request
                     ▼
              PROTOTYPE 2
                 Runtime
                     │
                     ▼
                  Tools
                     │
                     ▼
                 Evidence
                     │
                     ▼
              Prototype 3
            Information Layer
```

This preserves the healthy Prototype 2 runtime.

---

# 14. Context as a Projection

One of the strongest design decisions is:

> **Working Memory should become a projection of the information system rather than the authoritative source of information.**

Conceptually:

```text
Information System
       │
       ├── Evidence
       ├── Findings
       ├── Understanding
       ├── Knowledge
       └── Relationships
                │
                ▼
          Context Builder
                │
                ▼
          Working Memory
                │
                ▼
               LLM
```

This directly addresses the original problem.

---

# 15. Controller Responsibility

The Agent Controller is:

> **A conductor, not the entire brain.**

It should:

- coordinate,
- issue requests,
- observe outcomes,
- maintain the high-level task lifecycle.

It should not contain all retrieval, knowledge, investigation, storage, execution, and reflection logic.

---

# 16. Commands and Events

The architecture should use a hybrid communication model.

## Commands

A command asks something to happen.

Example:

```text
"Retrieve information relevant to Question Q1."
```

## Events

An event records something that happened.

Example:

```text
"Evidence E7 was acquired."
```

Conceptually:

```text
Controller
   │
   │ command
   ▼
Subsystem
   │
   │ event
   ▼
System
```

Not every operation needs to be an event. Direct request/response is acceptable where appropriate.

---

# 17. Self-Improvement Design Decision

Prime Agent research raised the question of whether Terminal Agent should also contain a self-improvement mechanism.

Decision:

> **Yes, Prototype 3 should include a self-improvement capability, but it should be a separate domain and should not dominate the first implementation.**

The distinction is:

```text
Task Knowledge
    ↓
What the agent learns about the environment/task

Agent Knowledge
    ↓
What the agent learns about how it should operate
```

Self-improvement is therefore part of the architecture, but can be implemented after the core information/knowledge path is working.

---

# 18. What We Deliberately Do NOT Finalize Yet

The architecture is intentionally incomplete in several implementation-level areas.

We have **not** finalized:

- physical storage technology,
- vector database vs relational vs graph vs hybrid storage,
- exact retrieval algorithm,
- embedding strategy,
- exact knowledge schema,
- exact confidence model,
- exact contradiction model,
- exact compression algorithm,
- exact promotion rules,
- exact staleness/decay policy,
- exact self-improvement trigger policy,
- exact event taxonomy,
- exact Agent Controller implementation,
- exact module/class structure.

These should be discovered/refined during implementation.

---

# 19. Why We Are Starting Implementation Now

We decided not to continue designing indefinitely.

The reasoning:

> The architecture is now sufficiently defined to establish boundaries, but implementation will expose constraints that cannot be predicted reliably through abstract design alone.

Therefore:

```text
Design hypothesis
      ↓
Implementation
      ↓
Testing
      ↓
Observed constraints
      ↓
Architecture refinement
      ↓
Next implementation slice
```

Prototype 3 should be developed iteratively.

---

# 20. Implementation Method

Every implementation step should follow:

```text
1. Inspect
       ↓
2. Design
       ↓
3. Implement
       ↓
4. Test
       ↓
5. Learn
       ↓
6. Refine architecture
```

Do not blindly implement the entire architecture upfront.

---

# 21. First Implementation Seam

After inspecting the current Terminal Agent branch:

`domain-expansion/knowledge-and-self-improvement-design`

the first implementation seam was identified around the **existing runtime-processing boundary**.

The current architecture already has a flow conceptually similar to:

```text
Tool Result
    ↓
normalize_result()
    ↓
artifact policy
    ↓
observation/formatting
    ↓
condense_memory()
    ↓
MemoryUpdateProposal
    ↓
mutate_state()
```

The current processing path already produces structured information such as:

- known facts,
- discovered resources,
- completed work,
- unresolved needs,
- evidence.

This makes it the natural seam for introducing the Prototype 3 information layer.

---

# 22. First Implementation Milestone

The first vertical slice should be:

## Prototype 3 — Information Foundation: Evidence + Provenance

Target flow:

```text
Tool Execution
      ↓
Runtime Processing
      ↓
Normalized Result
      ↓
Information Extraction
      ↓
Evidence Record
      ↓
Provenance
      ↓
Retained Information
      ↓
Later Retrieval
```

The first milestone should **not** attempt to implement the entire knowledge system.

---

# 23. Why Evidence Comes First

The original problem is information loss.

Before implementing sophisticated:

- knowledge graphs,
- embeddings,
- semantic retrieval,
- self-improvement,
- advanced context reconstruction,

we first need to establish:

> **A reliable representation of what the agent actually observed.**

If evidence cannot be retained reliably, every higher-level representation becomes questionable.

Therefore the first progression should be:

```text
Evidence
   ↓
Finding
   ↓
Understanding
   ↓
Knowledge
   ↓
Retrieval
   ↓
Context reconstruction
   ↓
Self-improvement
```

---

# 24. What Should Remain Untouched During the First Slice

The first implementation should avoid unnecessary changes to:

- runtime kernel,
- concurrent execution,
- TaskPlan,
- TaskExecutionCoordinator,
- ConcurrentTaskExecutor,
- workers,
- reconciliation,
- critics,
- core Prototype 2 execution behavior.

The goal is to add the information foundation **around the existing runtime**, not redesign it.

---

# 25. Current Architectural Picture

The architecture now distinguishes **Investigation State / Decision Continuity** from the Evidence and Knowledge Information System.

The Agent Control Loop coordinates the investigation, but it does not absorb the responsibilities of the subsystems.

```text
                         TERMINAL AGENT
                              │
                              ▼
                       AGENT CONTROL LOOP
                              │
                              ▼
              INVESTIGATION STATE / DECISION CONTINUITY
                 │              │                │
                 │              │                │
                 ▼              ▼                ▼
          Investigation     ActionAttempt   DecisionConstraint
            Questions          Ledger        + AdviceDisposition
                 │              │                │
                 └──────────────┼────────────────┘
                                │
                                ▼
                     DECISION CONTEXT BUILDER
                                ▲
                                │
                    ┌───────────┴───────────┐
                    │                       │
                    ▼                       ▼
             INFORMATION SYSTEM       EXECUTION RUNTIME
                    │                       │
          ┌─────────┼─────────┐             │
          ▼         ▼         ▼             ▼
        Evidence  Findings  Knowledge   Capabilities / Tools
          │         │         │             │
          └─────────┴─────────┘             │
                    │                       │
                    └───────────┬───────────┘
                                │
                                ▼
                       BOUNDED DECISION CONTEXT
                                │
                                ▼
                           MAIN AGENT
                                │
                                ▼
                         NEXT ACTION / DECISION

             SELF-IMPROVEMENT remains a separate domain.
```

### 25.1 Investigation State conceptual contracts

These are conceptual records and responsibilities, not a commitment to create four independent database tables or four top-level classes immediately.

#### InvestigationQuestion

Represents an information need that the current investigation is trying to resolve.

Minimum conceptual fields:

- stable question identifier;
- question/claim to establish;
- status;
- supporting and contradicting EvidenceRecord references;
- remaining uncertainties;
- related ActionAttempt identifiers.

Initial status vocabulary:

- `UNRESOLVED`
- `PARTIALLY_ESTABLISHED`
- `ESTABLISHED`
- `VERIFIED`
- `BLOCKED`

`ESTABLISHED` means the available evidence supports the question's answer. `VERIFIED` means the applicable verification requirements have also been satisfied. The transition must not be inferred from tool success alone.

#### ActionAttempt

Represents one action proposed to advance one or more InvestigationQuestions.

Minimum conceptual fields:

- attempt identifier;
- related question identifiers;
- capability/tool name;
- original arguments;
- stable action signature;
- decision rationale;
- execution outcome and completeness;
- failure or block reason;
- observation, artifact, and EvidenceRecord references.

The signature supports identity and duplicate detection but cannot replace the original arguments or rationale. The ActionAttempt links existing records; it does not duplicate their raw payloads.

#### DecisionConstraint

Represents a constraint that affects future decisions or execution eligibility.

Examples include:

- do not repeat an identical blocked request without a meaningfully changed approach;
- allow retries only under an explicit retry policy;
- incomplete search results are inconclusive and cannot establish absence;
- do not mark a question verified without its verification requirements;
- stop action selection when the decision budget is exhausted.

Constraints that must be enforced are deterministic runtime policy. Other constraints may be advisory context for the main agent. The two categories must remain distinguishable.

#### AdviceDisposition

Represents how the main agent handled a critic recommendation.

Minimum conceptual fields:
- advice identifier and recommendation;
- uncertainty or caveat;
- related question identifier;- disposition;
- rationale for the disposition;
- subsequent ActionAttempt reference, where applicable.

Initial dispositions:

- `FOLLOWED`
- `REJECTED`
- `DEFERRED`
- `ALREADY_ADDRESSED`

Critic advice is neither factual evidence nor an execution result. The main agent remains the decision-maker; the disposition makes the outcome traceable.

### 25.2 Domain boundaries and invariants

1. **Evidence is what was observed.** Investigation State is what the agent is trying to establish and how it is progressing.
2. Investigation State references observations, artifacts, execution results, and EvidenceRecords; it does not own their payloads.
3. The EvidenceStore remains authoritative for EvidenceRecord. SearchDocument and dense/lexical indexes remain derived retrieval representations.
4. Investigation State is structured operational state, not another semantic index. Exact attempt counts, duplicate identity, retry eligibility, and budgets must not depend on semantic retrieval.
5. The Decision Context Builder produces a bounded projection from Investigation State and relevant information. It must not dump raw TerminalState or complete event history into the LLM context.
6. The main agent proposes actions and reasons about semantic progress. Deterministic control code enforces action eligibility, retries, capability constraints, and budgets.
7. A successful execution does not by itself establish that the related question is answered. A terminated loop does not by itself verify the user's objective.
8. Standalone and graph execution paths must eventually update and expose equivalent Investigation State, even if their orchestration implementations differ.
9. Investigation State is scoped to the active task/thread. Repository/workspace Evidence scope and future global Agent Knowledge remain separate scopes.

### 25.3 End-to-end lifecycle

```text
Goal
  ↓
Establish / update InvestigationQuestions
  ↓
Retrieve relevant retained Evidence and Knowledge
  ↓
Build bounded Decision Context
  ↓
Main agent selects action + rationale
  ↓
Deterministic constraint and budget checks
  ↓
Create ActionAttempt
  ↓
Execute through existing runtime
  ↓
Record normalized result + Observation + Artifact
  ↓
Extract and persist Evidence through the information pipeline
  ↓
Update ActionAttempt outcome and Investigation State
  ↓
Assess question progress with evidence references and uncertainty
  ↓
Record AdviceDisposition when critic advice is received
  ↓
Build next Decision Context
  ↺

Terminal outcomes require an explicit completion/verification decision,
a blocked condition, or a deterministic runtime limit.
```

---

# 26. Current Design Invariants

These should be treated as the strongest constraints during implementation.

1. **Terminal Agent is a subagent of CASO.**
2. **Prototype 2 runtime is considered healthy and should not be destabilized.**
3. **Working memory is not the authoritative knowledge store.**
4. **Information leaving working context should not automatically become lost.**
5. **Evidence must be retainable and traceable.**
6. **Derived understanding should preserve provenance.**
7. **Retrieval and context assembly are separate responsibilities.**
8. **Investigation is driven by information needs/questions.**
9. **Execution and cognition are separate domains.**
10. **Task knowledge and agent/self-improvement knowledge are separate concepts.**
11. **Self-improvement must not compromise active task execution.**
12. **Architecture should evolve based on implementation evidence.**
13. **Do not introduce complexity before the current vertical slice requires it.**
14. **Do not redesign the runtime merely to solve representation-layer problems.**
15. **Investigation State preserves decision continuity across main-agent decisions.**
16. **Evidence and Investigation State are distinct linked domains with separate ownership.**
17. **Action attempts preserve original intent, arguments, outcomes, and links—not only signatures or prose observations.**
18. **Deterministic retry, duplicate, and decision-budget controls do not depend on semantic retrieval or LLM compliance.**
19. **Critic advice has an explicit disposition; advice itself is not treated as evidence.**
20. **Execution success and loop termination are not substitutes for question/objective verification.**

---

# 27. Open Questions to Resolve During Implementation

These are intentionally deferred.

## Information representation

- What exactly is an Evidence record?
- How should source/provenance be represented?
- How much raw content should be retained?
- How do we represent relationships?

## Processing

- When should raw evidence become a Finding?
- When should findings be synthesized into Understanding?
- Which transformations require an LLM?
- Which transformations should be deterministic?

## Storage

- What persistence mechanism is appropriate?
- What should be indexed?
- What should remain raw?
- How should task/project scope be represented?

## Retrieval

- Keyword?
- semantic?
- structural?
- graph-based?
- hybrid?

## Context

- How do we rank retrieved information?
- How do we budget context?
- How do we preserve important relationships while compressing?

## Knowledge evolution

- How do we detect contradiction?
- How do we handle stale codebase knowledge?
- How do we supersede older information?

## Self-improvement

- When should reflection happen?
- What counts as an improvement?
- How is an improvement evaluated?
- How is unsafe/unhelpful self-modification prevented?

These should be resolved when implementation provides enough concrete evidence to make the decision meaningful.

---

# 28. Prototype 3 Development Philosophy

The guiding philosophy is:

> **Build the smallest system that proves the information-retention problem is solved, then expand the information lifecycle based on real usage.**

We are not building a generic memory framework.

We are building an information/knowledge architecture specifically for the Terminal Agent's real workflow:

```text
Inspect
→ Understand
→ Retain
→ Retrieve
→ Reason
→ Investigate further
→ Synthesize
→ Produce rich output
```

---

# 29. Immediate Next Step

The next implementation action is:

> **Implement the Evidence + Provenance foundation at the existing runtime-processing boundary.**

Before writing code:

1. inspect the exact current `result_processing` implementation,
2. identify the minimal new information model,
3. define how it receives normalized runtime results,
4. implement the smallest vertical slice,
5. test retention and retrieval,
6. then update this document with what implementation taught us.

---

# 30. Design Change Log

This section should be updated throughout Prototype 3.

| Date | Change | Reason | Status |
|---|---|---|---|
| Initial | Prototype 3 introduced | Solve rich-information retention/readability problem | Accepted |
| Initial | Runtime preserved | Prototype 2 runtime considered healthy | Accepted |
| Initial | Working memory separated from knowledge | Avoid information loss due to context limitations | Accepted |
| Initial | Evidence introduced as first durable information boundary | Establish reliable source information before higher abstractions | Accepted |
| Initial | Self-improvement included as a separate domain | Incorporate useful Prime Agent concept without coupling it to task execution | Accepted |
| Initial | Implementation-first refinement strategy adopted | Avoid over-designing before concrete implementation constraints are known | Accepted |

---

# 31. Implementation Log

Use this section to record actual implementation discoveries.

## Iteration 1 — Evidence + Provenance

**Status:** Not started

### Goal

Create the first durable representation of acquired information without restructuring Prototype 2.

### Planned seam

```text
Runtime Processing
      ↓
Evidence Foundation
```

### Findings

_To be filled during implementation._

### Design changes

_To be filled during implementation._

### Tests

_To be filled during implementation._

---

# 32. Future Architecture Evolution

This document should evolve through implementation.

The expected progression is:

```text
Prototype 3
     │
     ▼
Evidence Foundation
     │
     ▼
Findings
     │
     ▼
Understanding
     │
     ▼
Knowledge
     │
     ▼
Retrieval
     │
     ▼
Context Reconstruction
     │
     ▼
Knowledge Refinement
     │
     ▼
Experience
     │
     ▼
Self-Improvement
```

The actual order may change if implementation reveals a better dependency structure.

---

# 33. Final Working Principle

The most important idea behind Prototype 3 is:

> **The model's context should be treated as a window into the Terminal Agent's information system, not as the Terminal Agent's entire memory.**

The Terminal Agent should be capable of:

```text
Observe
   ↓
Retain
   ↓
Understand
   ↓
Retrieve
   ↓
Reason
   ↓
Learn
   ↓
Improve
```

while keeping the existing execution runtime stable.

**Prototype 3 begins when we turn this principle into the first working Evidence + Provenance implementation.**


---

# 34. Prototype 3 Current Status — Evidence Retention Complete

The first evidence-retention vertical slice has now been implemented and validated.

## 34.1 Evidence boundary

The runtime-processing boundary now produces structured `EvidenceRecord` objects from normalized tool results.

Evidence preserves:

- evidence identity,
- tool provenance,
- execution attempt,
- resource references,
- human-readable content,
- structured execution data.

The evidence path is deliberately downstream of runtime execution:

```
Tool Result
    ↓
Normalization
    ↓
Runtime Processing
    ↓
EvidenceRecord
    ↓
Evidence Store
```

The runtime itself remains unchanged.

## 34.2 Evidence storage

The first persistence seam is an `InMemoryEvidenceStore`.

The store is scoped by execution/thread identity so that evidence from one task/thread cannot leak into another.

The store supports:

- storing evidence,
- retrieving evidence by thread,
- retaining multiple executions in one thread,
- filtering within a thread boundary.

This is a prototype storage implementation, not the final persistence technology.

## 34.3 Boundary tests

The evidence foundation was validated with seven tests:

- evidence is emitted from tool-result processing,
- emitted evidence matches the normalized result,
- evidence generation does not mutate active memory,
- evidence is stored by thread,
- evidence is isolated between threads,
- multiple executions are retained in one thread,
- listing/filtering does not cross thread boundaries.

All seven tests pass.

This establishes the first important Prototype 3 invariant:

> **Information acquired during execution can leave active memory without being lost, while remaining traceable to its execution provenance.**

## 34.4 Important boundary

Evidence generation is currently deterministic.

The system should not ask an LLM merely to copy or persist raw execution results.

LLM-based processing belongs to higher-level transformations such as:

```
Evidence
   ↓
Finding
   ↓
Understanding
   ↓
Knowledge
```

This keeps the evidence layer reliable and auditable.

---

# 35. Retrieval Architecture — R1

With evidence retention established, the next architectural target is **R1: semantic retrieval**.

The retrieval problem is now:

> Given the current goal/information need, retrieve previously retained evidence that is semantically relevant enough to reconstruct useful working context.

The retrieval system should not read directly from active memory.

```
Information Need
      ↓
Retrieval Query
      ↓
Evidence Retrieval
      ↓
Candidate Evidence
      ↓
Relevance / Ranking
      ↓
Context Builder
      ↓
Working Memory
```

## 35.1 Retrieval remains separate from context assembly

Retrieval answers:

> Which retained evidence is potentially relevant?

Context assembly answers:

> Which retrieved evidence should actually enter the model context, in what order and representation?

These responsibilities remain separate.

---

# 36. R1 Retrieval Strategy

The current working design is a **semantic-first retrieval architecture with a deterministic lexical path available as a complementary signal**, rather than introducing an LLM decision-maker to choose retrieval modes.

The intended candidate flow is:

```
Query
  │
  ├───────────────┐
  ▼               ▼
Semantic Search   Lexical Search
  │               │
  └───────┬───────┘
          ▼
       RRF Fusion
          ▼
   Candidate Pool
          ▼
      Reranking
          ▼
   Retrieved Evidence
```

The important architectural decision is:

> **Retrieval strategy selection should not itself require an LLM call.**

An LLM deciding whether to use semantic or lexical retrieval would add latency, cost, and another failure surface to a component whose job should remain deterministic and measurable.

The system can combine retrieval signals directly and let ranking determine relevance.

---

# 37. Why Semantic Retrieval Is the Primary Signal

Terminal Agent questions are often expressed differently from the exact language contained in evidence.

For example:

```
Query:
"Where is runtime state reconciled?"

Evidence:
"Execution state is merged during the reconciliation stage..."
```

A semantic representation can connect these even when exact lexical overlap is limited.

Semantic retrieval is therefore particularly useful for:

- conceptual questions,
- architectural understanding,
- paraphrased questions,
- relationships expressed in different language,
- finding evidence that supports a broader investigation goal.

However, semantic similarity alone should not be assumed to be sufficient for all codebase information.

Exact identifiers, filenames, symbols, error messages, and command output often benefit from lexical matching.
Therefore R1 should measure both signals rather than prematurely committing the entire system to a single retrieval mechanism.

---
# 38. Candidate R1 Technology

The current technology candidates are:

## Vector database

**LanceDB** is the current prototype candidate.

Reasons:

- purpose-built vector retrieval,
- metadata filtering,
- support for payloads alongside vectors,
- straightforward local/self-hosted deployment,
- suitable separation between evidence storage and retrieval index.

The final storage technology remains replaceable.

## Embeddings

**Jina Embeddings v4** is the current embedding candidate for experimentation.

The embedding provider must remain behind an interface so the retrieval architecture does not become coupled to one model.

Conceptually:

```
EmbeddingProvider
       │
       ├── Jina implementation
       └── future implementation
```

The embedding model should therefore be treated as an implementation choice, not an architectural invariant.

---

# 39. Evidence Store vs Retrieval Index

A critical distinction:

```
Evidence Store
    ↓
Source of truth

Retrieval Index
    ↓
Derived searchable representation
```

The vector index must never become the authoritative copy of evidence.

If an index is rebuilt, changed, or deleted, the underlying evidence must remain recoverable from the evidence store.

Conceptually:

```
                 Evidence Store
                  /           \
                 /             \
                ▼               ▼
        Semantic Index     Lexical Index
                \               /
                 \             /
                  ▼           ▼
                    Retrieval
```

This preserves storage/retrieval separation.

---

# 40. Evidence Metadata for Retrieval

R1 retrieval should not rely only on the embedding.

Evidence should expose metadata that can constrain or improve retrieval, including where available:

- thread/task scope,
- provenance/tool name,
- execution attempt,
- resource references,
- evidence type,
- creation timestamp,
- content,
- structured data,
- source identity.

Metadata enables deterministic filtering before or alongside semantic ranking.

Examples:

```
thread_id = current_thread
resource = agents/terminal/...
tool = run_terminal
```

This prevents semantically similar evidence from unrelated tasks from entering the candidate pool.

---

# 41. R1 Retrieval Contract

The retrieval boundary should be expressed as a contract rather than coupled directly to Qdrant or another backend.

Conceptually:

```text
retrieve(
    query,
    scope,
    filters,
    limit
) -> RetrievalResult
```

The contract should allow the caller to specify:

- natural-language query,
- retrieval scope,
- metadata filters,
- candidate limit.

The result should return evidence references plus retrieval metadata such as:

- evidence ID,
- relevance score,
- retrieval source,
- rank,
- provenance.

The contract should not expose vector-database-specific concepts to the rest of the Terminal Agent.

---

# 42. R1 Retrieval Trigger

Retrieval should be triggered by an **information need**, not by every tool call.

The intended control flow is:

```
Agent reasoning
      ↓
Information need detected
      ↓
Retrieval request
      ↓
Relevant evidence
      ↓
Context assembly
```

A tool execution may produce new evidence, but producing evidence does not automatically mean the system must perform another retrieval operation.

This avoids unnecessary retrieval churn.

Retrieval can be triggered when:

- the current context is insufficient,
- the agent needs to recall an earlier discovery,
- the agent is about to investigate something already likely to have retained evidence,
- the context builder needs supporting evidence,
- a synthesis step requires historical evidence.

---

# 43. Retrieval Quality Requirements

R1 should be evaluated experimentally rather than assumed to work because a vector database is present.

The initial evaluation should measure:

1. **Recall** — did relevant evidence appear?
2. **Precision@K** — how much of the returned top-K evidence is relevant?
3. **Ranking quality** — does the most useful evidence appear early?
4. **Scope isolation** — does retrieval stay within the correct thread/task boundary?
5. **Latency** — is retrieval cheap enough for iterative agent reasoning?
6. **Context usefulness** — does retrieved evidence actually improve downstream reasoning?

The final metric is especially important.

A retrieval system that returns semantically similar text but does not improve the agent's ability to answer the actual task is not solving the Prototype 3 problem.

---

# 44. R1 Does Not Yet Include

The following remain intentionally deferred:

- graph retrieval,
- multi-hop retrieval,
- sophisticated knowledge-graph construction,
- learned retrieval policies,
- query planning by LLM,
- automatic retrieval-mode selection by LLM,
- long-term generalized agent memory,
- advanced self-improvement,
- automatic knowledge promotion,
- complex contradiction resolution.

These can be added only when the simpler retrieval boundary demonstrates a real need for them.

---

# 45. Planned Retrieval Progression

The current Prototype 3 roadmap is:

```
P3-1  Evidence + Provenance          COMPLETE
          ↓
P3-2  R1 Retrieval Foundation        NEXT
          ↓
P3-3  Reranking / relevance quality
          ↓
P3-4  Context quality + diversity
          ↓
P3-5  Multi-hop / relationship-aware retrieval
          ↓
P3-6  Knowledge synthesis
          ↓
P3-7  Self-improvement
```

This is a working roadmap, not a rigid commitment.

Each stage should be validated before the next layer is introduced.

---

# 46. Implementation Principle Added After Evidence Work

A new implementation principle emerged from the first vertical slice:

> **Do not make the evidence layer intelligent before making it reliable.**

The system should first preserve what happened accurately.

Only after reliable retention exists should the system introduce increasingly intelligent transformations.

```
Reliable evidence
      ↓
Reliable retrieval
      ↓
Useful synthesis
      ↓
Useful self-improvement
```

This ordering reduces the risk of building sophisticated reasoning on top of corrupted, incomplete, or untraceable information.

---

# 47. Updated Immediate Next Step

The next implementation action is now:

> **Implement R1 retrieval against the retained EvidenceRecord boundary without changing the existing runtime architecture.**

The implementation should proceed in this order:

1. define the retrieval contract,
2. define the embedding/index seam,
3. create the first retrieval index,
4. index retained evidence,
5. implement semantic candidate retrieval,
6. add lexical/RRF fusion if the current design validates the need,
7. add ranking/reranking only after candidate retrieval is measurable,
8. test thread/scope isolation,
9. evaluate retrieval quality,
10. update this document with observed results.

The retrieval implementation must remain replaceable and must not make the evidence store dependent on the chosen search technology.

---

# 48. Current Prototype 3 Status

| Component | Status |
|---|---|
| Architecture principles | Complete |
| Architectural requirements/invariants | Complete |
| Evidence model | Complete |
| Evidence provenance | Complete |
| Runtime-processing integration | Complete |
| In-memory evidence store | Complete |
| Evidence boundary tests | Complete — 7/7 |
| Retrieval contracts | Established |
| R1 semantic retrieval design | Established |
| Investigation State / Decision Continuity architecture | Added to design; implementation not started |
| InvestigationQuestion / ActionAttempt / DecisionConstraint / AdviceDisposition contracts | Conceptual; field-level contracts remain to be finalized |
| Standalone/graph lifecycle unification | Integration analysis required |
| Retrieval backend | Candidate: Qdrant |
| Embedding model | Candidate: Jina Embeddings v4 |
| RRF/lexical fusion | Planned for R1 evaluation |
| Reranking | Later |
| Context reconstruction | Later; must include bounded Investigation State projection |
| Knowledge synthesis | Later |
| Self-improvement | Later |

---

# 49. Design Change Log — Latest

| Current architecture amendment | Investigation State / Decision Continuity added as a distinct task-scoped responsibility | Lifecycle review showed retained evidence alone does not preserve investigation progress or constrain subsequent decisions | Accepted; implementation not started |
| Current architecture amendment | Evidence and Investigation State explicitly separated and linked | Preserve source-of-truth and subsystem boundaries | Accepted |

| Date | Change | Reason | Status |
|---|---|---|---|
| Current iteration | Evidence retention implemented | Establish durable information boundary | Complete |
| Current iteration | In-memory evidence store added | Establish thread-scoped retention seam | Complete |
| Current iteration | Seven boundary tests passing | Validate evidence/store invariants | Complete |
| Current iteration | Evidence generation kept deterministic | Preserve auditable source information | Accepted |
| Current iteration | Retrieval separated from evidence storage | Keep source of truth independent from search infrastructure | Accepted |
| Current iteration | R1 semantic retrieval defined | Enable retrieval of retained information outside active memory | Accepted |
| Current iteration | LLM retrieval-mode selection rejected | Avoid unnecessary latency/cost and preserve deterministic retrieval behavior | Accepted |
| Current iteration | Qdrant selected as current vector-store candidate | Prototype semantic retrieval infrastructure | Candidate |
| Current iteration | Jina Embeddings v4 selected as current embedding candidate | Prototype semantic representation | Candidate |
| Current iteration | RRF fusion retained as an evaluation path | Combine semantic and lexical signals without an LLM router | Planned |

---

# 50. Implementation Log — Iteration 1

## Evidence + Provenance

**Status:** Complete

### Result

The runtime-processing boundary now emits evidence independently of active-memory mutation.

Evidence can be retained by thread and retrieved without requiring the evidence to remain in active memory.

### Tests

**7/7 passing.**

### Architectural conclusion

The evidence boundary is sufficiently stable to begin retrieval work.

---

## Iteration 2 — R1 Retrieval

**Status:** Next

### Goal

Retrieve previously retained evidence using the current information need and construct a candidate set for later context assembly.

### Findings

_To be filled during implementation._

### Design changes

_To be filled during implementation._

### Tests

_To be filled during implementation._



---

# 51. Retrieval Phases — R1 to R5

The retrieval architecture is intentionally being developed in phases. Each phase should prove a specific capability before the next layer is introduced.

## R1 — Retrieval Foundation

**Goal:** Establish reliable retrieval over retained Evidence.

Scope:

- Search Document representation.
- Embedding provider abstraction.
- Dense semantic retrieval.
- Lexical/BM25 retrieval.
- Thread/scope filtering.
- Candidate generation.
- RRF candidate fusion.

Target flow:

```text
EvidenceStore
     ↓
Search Representation
     ↓
 ┌───────────────┐
 │               │
 ▼               ▼
Dense           BM25
 │               │
 └───────┬───────┘
         ▼
        RRF
         ▼
Candidate Evidence
```

**R1 success condition:**

The Terminal Agent can retrieve relevant retained Evidence for realistic information needs without requiring an LLM to choose the retrieval mechanism.

---

## R2 — Precision / Reranking

**Goal:** Improve ordering and precision after broad candidate generation.

Scope:

- Reranker interface.
- Candidate scoring.
- Top-K selection.
- Retrieval evaluation against realistic Terminal Agent questions.

Target flow:

```text
R1 Candidate Pool
       ↓
    Reranker
       ↓
 Ranked Evidence
       ↓
      Top-K
```

The reranker operates only on the relatively small R1 candidate set. It is not responsible for searching the entire Evidence corpus.

**R2 success condition:**

The most useful evidence consistently appears near the top of the retrieved set, with measurable improvement over the R1 ranking.

---

## R3 — Context Quality / Diversity

**Goal:** Turn retrieved evidence into a compact, useful reasoning context.

Scope:

- duplicate reduction,
- evidence diversity,
- context budgeting,
- ordering,
- compression where justified,
- preservation of provenance/resource references.

Potential technique:

- MMR or another diversity-selection mechanism.

Target flow:

```text
Ranked Evidence
       ↓
Diversity / Deduplication
       ↓
Context Budgeting
       ↓
Context Builder
       ↓
Working Context
```

**R3 success condition:**

The context contains complementary evidence rather than many near-duplicate results, while staying within the intended context budget.

---

## R4 — Multi-Hop / Relationship-Aware Retrieval

**Goal:** Support repository questions that cannot be answered from a single retrieval pass.

Scope:

- iterative information needs,
- query reformulation,
- relationship-aware traversal,
- follow-up retrieval,
- dependency exploration,
- evidence chains.
Target flow:

```text
Information Need
       ↓Retrieve
       ↓
Evidence
       ↓
Reason
       ↓
Unresolved dependency?
   ├── No → Continue
   └── Yes
          ↓
     New retrieval query
          ↓
       Retrieve
          ↓
         ...
```

Typical Terminal Agent example:

```text
"What is responsible for task execution?"

        ↓

retrieve executor evidence

        ↓

discover coordinator dependency

        ↓

retrieve coordinator evidence

        ↓

discover reconciliation

        ↓

retrieve reconciliation evidence

        ↓

build a complete understanding
```

**R4 success condition:**

The agent can follow multi-step evidence chains and accumulate enough related evidence to answer repository-level questions that a single retrieval pass cannot resolve.

---

## R5 — Retrieval Self-Improvement

**Goal:** Use Terminal Agent experience to improve retrieval quality over time.

Scope:

- retrieval trajectory capture,
- successful/failed retrieval analysis,
- missed-evidence detection,
- query reformulation analysis,
- ranking feedback,
- retrieval evaluation history,
- candidate training/evaluation datasets.

Potential signal:

```text
Goal
 ↓
Queries issued
 ↓
Evidence retrieved
 ↓
Files/resources inspected
 ↓
Reasoning
 ↓
Successful conclusion
```

This can be analyzed to determine:

- which evidence should have been retrieved earlier,
- which retrieval results were unnecessary,
- where semantic ranking failed,
- where lexical retrieval was important,
- which query formulations work well,
- where the agent repeatedly performs redundant investigation.

The long-term architecture is:

```text
Agent Trajectory
      ↓
Retrieval Feedback
      ↓
Evaluation
      ↓
Retrieval Improvement
      ↓
Future Retrieval
```

R5 is intentionally later than the base retrieval pipeline. We should not attempt retrieval-model self-training before R1–R4 are measurable.

**R5 success condition:**

Retrieval quality can improve from accumulated Terminal Agent experience without making self-improvement part of the critical execution path.

---

# 52. Retrieval Phase Dependency

The intended dependency is:

```text
R1 Foundation
      ↓
R2 Reranking
      ↓
R3 Context Quality
      ↓
R4 Multi-Hop
      ↓
R5 Self-Improvement
```

A later phase may be pulled forward only when implementation evidence shows a strong dependency.

The phases are **capability boundaries**, not arbitrary milestones.

---

# 53. Retrieval Technology Stack — Current Direction

The current experimental stack is:

```text
EvidenceStore
      ↓
Search Document Builder
      ↓
Embedding Provider
      ↓
Dense Index

EvidenceStore
      ↓
Search Document Builder
      ↓
BM25 / Sparse Index

Dense + Sparse
      ↓
RRF
      ↓
Reranker
      ↓
Diversity / Context Builder
```

Current technology candidates:

| Capability | Current candidate | Notes |
|---|---|---|
| Dense embeddings | Jina Embeddings v4 | Candidate only; hidden behind provider interface |
| Dense/vector index | Qdrant | Leading candidate; replaceable |
| Sparse retrieval | BM25 | Strong exact/code identifier baseline |
| Candidate fusion | RRF | Initial fusion mechanism |
| Reranking | Dedicated reranker | To be selected/evaluated in R2 |
| Diversity | MMR | To be introduced only if evaluation justifies it |
| Multi-hop | Agent-driven iterative retrieval | R4 |
| Retrieval improvement | Trajectory-based feedback | R5 |

These technology choices remain subject to evaluation.

---

# 54. Retrieval Design Invariants

The following retrieval-specific invariants are now added:

1. **EvidenceStore remains the authoritative source of retained information.**
2. **Dense and sparse retrieval are complementary signals rather than mutually exclusive modes.**
3. **No LLM call is required merely to select dense versus sparse retrieval.**
4. **Retrieval indexes are derived state and must be rebuildable from retained Evidence.**
5. **Search representations may differ from authoritative EvidenceRecords.**
6. **Retrieval must remain thread/scope aware.**
7. **Retrieval returns Evidence; Context Builder decides what enters model context.**
8. **Reranking operates on a bounded candidate set rather than the entire Evidence corpus.**
9. **Multi-hop retrieval is an iterative reasoning capability, not a requirement for the first retrieval implementation.**
10. **Retrieval self-improvement must remain outside the critical execution path.**
11. **Advanced retrieval techniques must be justified by measured failure modes.**


---

# 55. R1.1 — Retrieval Contract & Search Representation Design

**Status:** Locked design; implementation next.

R1.1 establishes the stable interfaces between retained Evidence and future retrieval implementations. It intentionally stops before introducing Qdrant, an embedding model, BM25 implementation, RRF, reranking, runtime integration, or retrieval triggering.

The purpose is to make the retrieval subsystem replaceable and testable before infrastructure is introduced.

## 55.1 R1.1 boundary

```text
EvidenceRecord
      ↓
SearchDocumentBuilder
      ↓
SearchDocument
      ↓
 ┌───────────────┐
 │               │
 ▼               ▼
Dense Retrieval  Lexical Retrieval
```

R1.1 defines the contracts and representations represented by the boxes. Later subphases implement the arrows.

## 55.2 Existing retrieval query

The existing `EvidenceRetrievalQuery` is retained as the public information-need contract:

```text
query
resource_refs
tool_name
limit
```

The query expresses:

- the semantic information need,
- optional deterministic resource constraints,
- optional tool constraint,
- desired result limit.

It must not expose backend-specific concepts such as vector dimensions, Qdrant collections, BM25 parameters, or reranker configuration.

## 55.3 RetrievedEvidence

Retrieval should return ranked evidence rather than bare EvidenceRecord objects.

Conceptually:

```text
RetrievedEvidence
├── evidence
├── score
├── rank
└── source
```

The `source` identifies how the result was produced, for example:

- `semantic`
- `lexical`
- `rrf`
- later `reranked`

This makes the retrieval system observable and gives R1 measurable ranking information.

## 55.4 EvidenceRetrievalResult

The public retrieval result becomes:

```text
EvidenceRetrievalResult
├── query
├── results[]
└── total_candidates
```

The result therefore describes both the original information request and its ranked retrieved evidence.

## 55.5 SearchDocument

`SearchDocument` is derived searchable state, not authoritative Evidence.

Conceptually:

```text
SearchDocument
├── document_id
├── evidence_id
├── text
├── thread_id
├── resource_refs
├── tool_name
└── metadata
```

The `thread_id` is included in the derived search representation so retrieval indexes can enforce the same isolation boundary as the EvidenceStore.

EvidenceRecord itself does not need to duplicate this ownership information.

## 55.6 SearchDocumentBuilder

A dedicated builder converts an authoritative EvidenceRecord into a retrieval representation:

```text
EvidenceRecord
      ↓
SearchDocumentBuilder
      ↓
SearchDocument
```

The builder is responsible for producing contextualized searchable text and retrieval metadata.

It does **not**:

- generate embeddings,
- write to an index,
- perform retrieval,
- mutate the EvidenceRecord.

This keeps representation, indexing, and retrieval separate.

## 55.7 EmbeddingProvider

R1.1 defines a replaceable embedding boundary:

```text
EmbeddingProvider
      ↓
text(s) → vector(s)
```

The interface must not expose a specific embedding vendor or model to the rest of Terminal Agent.

The current experimental candidate remains Jina Embeddings v4, but that is a technology choice rather than an architectural invariant.

## 55.8 DenseIndex

The dense index owns vector storage/search:

```text
SearchDocument
      ↓
EmbeddingProvider
      ↓
vector
      ↓
DenseIndex
```

Its interface should support:

- indexing/upserting searchable documents with vectors,
- thread-scoped vector search,
- bounded candidate retrieval.

The rest of Terminal Agent must not depend directly on Qdrant or another vector engine.

## 55.9 LexicalIndex

The lexical index is the complementary exact/lexical retrieval boundary.

The intended first implementation is BM25.

It should support:

- indexing SearchDocuments,
- thread-scoped lexical search,
- bounded candidate retrieval.

The lexical implementation remains replaceable.

## 55.10 EvidenceRetriever

The public retrieval abstraction hides all backend details:

```text
EvidenceRetrievalQuery
        ↓
EvidenceRetriever
        ↓
EvidenceRetrievalResult
```

The caller should not need to know whether retrieval used:

- Qdrant,
- FAISS,
- BM25,
- Jina,
- another embedding model,
- or another future implementation.

## 55.11 R1.1 dependency structure

```text
                    EvidenceStore
                         │
                         ▼
               SearchDocumentBuilder
                         │
                         ▼
                  SearchDocument
                    /         \
                   /           \
                  ▼             ▼
          EmbeddingProvider   LexicalIndex
                  │
                  ▼
              DenseIndex
                    \         /
                     \       /
                      ▼     ▼
                    Retrieval
```

R1.1 defines this dependency structure but does not yet implement candidate generation.

## 55.12 R1.1 invariants

1. EvidenceRecord remains the source of truth.
2. SearchDocument is derived state.
3. SearchDocument is retrieval-oriented and must not replace EvidenceRecord.
4. Retrieval never mutates Evidence.
5. Retrieval is thread/scope aware.
6. Query models must remain backend-agnostic.
7. Retrieval results expose rank, score, and source.
8. Embedding providers are replaceable.
9. Dense and lexical index implementations are replaceable.
10. Artifact retrieval remains separate from Evidence retrieval.
11. Context Builder decides what retrieved evidence enters model context.
12. No runtime architecture changes are required for R1.1.

---

# 56. R1.1 → R1.8 Implementation Subphases

R1 is divided into eight implementation subphases. Each subphase has a concrete capability boundary and should be validated before progressing.

## R1.1 — Contracts & Search Representation

**Goal:** Establish the stable retrieval interfaces.

Scope:

- `EvidenceRetrievalQuery`
- `RetrievedEvidence`
- `EvidenceRetrievalResult`
- `SearchDocument`
- `SearchDocumentBuilder`
- `EmbeddingProvider`
- `DenseIndex`
- `LexicalIndex`
- `EvidenceRetriever`

No retrieval infrastructure is introduced here.

**Exit condition:**

All contracts can be instantiated/tested independently and contain no backend-specific dependencies.

---

## R1.2 — Search Representation + Embedding Seam

**Goal:** Turn retained Evidence into an indexable semantic representation.

Flow:

```text
EvidenceRecord
      ↓
SearchDocumentBuilder
      ↓
SearchDocument
      ↓
EmbeddingProvider
      ↓
Vector
```

Scope:

- contextual searchable text generation,
- metadata construction,
- embedding provider implementation seam,
- deterministic handling of empty/invalid text,
- vector shape validation.

Initial technology experiment:

- Jina Embeddings v4 candidate.
**Exit condition:**

A retained EvidenceRecord can deterministically produce a SearchDocument and a valid embedding through the abstraction.

---
## R1.3 — Dense Semantic Retrieval

**Goal:** Prove semantic retrieval independently.

Flow:

```text
RetrievalQuery
      ↓
EmbeddingProvider
      ↓
Query Vector
      ↓
DenseIndex
      ↓
Semantic Candidates
```

Scope:

- dense index implementation,
- indexing SearchDocuments,
- query embedding,
- similarity search,
- thread-scoped filtering,
- score/rank mapping.

Initial technology candidate:

- Qdrant,
- with a local/in-memory alternative available for isolated tests where useful.

**Exit condition:**

Relevant Evidence can be recovered by semantic similarity within the correct thread/scope.

---

## R1.4 — Lexical / BM25 Retrieval

**Goal:** Add exact lexical retrieval for identifiers, filenames, symbols, errors, and other terms where semantic search can be weak.

Flow:

```text
RetrievalQuery
      ↓
LexicalIndex / BM25
      ↓
Lexical Candidates
```

Scope:

- BM25 index,
- SearchDocument indexing,
- thread/scope filtering,
- lexical score/rank mapping.

**Exit condition:**

Exact and lexical-heavy Terminal Agent queries can retrieve relevant Evidence reliably.

---

## R1.5 — Candidate Fusion / RRF

**Goal:** combine dense and lexical candidate sets without an LLM routing decision.

Flow:

```text
Dense Candidates
       +
Lexical Candidates
       ↓
RRF
       ↓
Unified Candidate Ranking
```

Scope:

- Reciprocal Rank Fusion,
- duplicate evidence merging,
- deterministic tie handling,
- unified `RetrievedEvidence` representation.

The retriever should run both candidate generators rather than asking an LLM which one to use.

**Exit condition:**

Hybrid retrieval improves coverage over either signal alone on the initial evaluation set.

---

## R1.6 — Agent-Facing Retrieval Integration

**Goal:** connect the already implemented evidence and hybrid retrieval components to the Terminal Agent through an explicit capability, without redesigning the healthy runtime architecture.

Scope:

- **Evidence eligibility:** add a conservative deterministic policy for admitting returned capability results as Evidence. Distinguish useful results, empty/no-match observations, incomplete results, and failed/exceptional executions. Preserve potentially useful incomplete raw results with status and provenance; do not introduce an LLM evidence judge.
- **Indexing integration:** after authoritative Evidence persistence, synchronously attempt dense and lexical indexing on a best-effort basis. Indexing failure must be observable and recoverable without converting an otherwise successful capability execution into a failure.
- **Historical backfill:** add true keyset pagination to EvidenceStore enumeration, with stable ordering, a bounded high-water mark, resumable cursor/checkpoint, and idempotent index upserts. Confirm the actual SQLite schema before implementing the query.
- **Retrieval service construction:** compose the existing dense, lexical, and hybrid retrievers behind a workspace/thread-scoped service boundary.
- **Explicit agent-facing capability:** expose retrieval as an action the agent can invoke when it has an information need. Supply thread/workspace scope from trusted runtime context, not model-controlled arguments.
- **Bounded result contract:** return ranked Evidence with provenance and resource references under an explicit result/context-size bound.
- **Integration tests:** verify new-evidence indexing, historical backfill, authoritative Evidence resolution, thread/workspace isolation, filtering, failure isolation, and capability invocation.

**Important boundaries:**

- Retrieval remains an **explicit capability**. R1.6 does not automatically retrieve before every LLM reasoning step.
- R1.6 does not define the final retrieval-trigger policy or implement a full Context Builder.
- Do not introduce an LLM-based Evidence quality judge, semantic deduplication, reranking, query rewriting, MMR, or multi-hop retrieval in this phase.
- Indexes remain derived projections; SQLite EvidenceStore remains authoritative.
- Preserve the existing runtime graph and integrate at the established capability/agentic-loop boundary.

**Exit condition:**

The agent can explicitly invoke hybrid retrieval and receive bounded, ranked, thread/workspace-scoped authoritative Evidence. Newly retained evidence is indexed best-effort, historical evidence can be backfilled safely, and failures are observable without corrupting successful capability execution.

---

## R1.7 — LangSmith Retrieval and Agent Evaluation

**Goal:** measure the quality and operational effect of the integrated retrieval capability before introducing advanced retrieval techniques or broad automatic triggering.

Scope:

- versioned, representative Terminal Agent query/evidence evaluation set;
- independently reviewed relevant Evidence IDs and optional graded relevance;
- reproducible dense-only, lexical-only, and hybrid retrieval comparisons;
- Recall@K, Precision@K, MRR and/or NDCG where the relevance labels support them;
- LangSmith traces for retrieval calls and the surrounding agent trajectory;
- context usefulness, grounding, and task effectiveness review—not just similarity scores;
- latency, empty retrievals, indexing failures, retrieval errors, scope violations, and redundant-result analysis;
- failure attribution across evidence absence, eligibility, indexing/projection, retrieval, ranking, and downstream use.

LangSmith is an **observability and evaluation layer**, not a production retrieval dependency and not a component that decides which retrieval strategy the agent uses. The agent does not need to migrate to LangChain or LangGraph to use LangSmith.

Keep offline retrieval evaluation distinct from agent-level evaluation: a relevant EvidenceRecord appearing in top-K does not by itself prove that the agent used it correctly or completed the task.

**Exit condition:**

The project has reproducible retrieval and agent-level evaluation results, reviewed datasets, useful traces, per-query and aggregate metrics, operational measurements, and a documented failure analysis that can justify—or reject—each proposed retrieval enhancement.

---

## R1.8 — Selective Retrieval Orchestration / Trigger Policy

**Goal:** decide when the agent should invoke the explicit retrieval capability, based on a real information need, without turning retrieval into an unconditional pre-reasoning step.

Scope:

- define retrieval-trigger conditions such as insufficient current context, recall of an earlier discovery, likely previously retained evidence, or a synthesis step requiring historical support;
- define when retrieval is unnecessary, including when the current observation/context already answers the question;
- determine how the agent expresses a focused retrieval query and scope;
- bound retrieval frequency, result count, and context cost;
- preserve deterministic scope and execution controls;
- evaluate trigger precision, missed retrieval opportunities, unnecessary calls, latency, and task impact using the R1.7 evaluation harness.

The trigger policy may be LLM-assisted where semantic judgment is needed, but its inputs, allowed scope, budgets, and observable outcomes must remain explicit. It must not become an unbounded loop or a requirement to retrieve before every reasoning call.

**Exit condition:**

The agent invokes retrieval at appropriate information-need boundaries, avoids unnecessary calls, and improves task/context outcomes without destabilizing the existing execution loop.

---

# 57. R1 Subphase Dependency

```text
R1.1 Contracts
      ↓
R1.2 Search Representation
      ↓
R1.3 Dense Retrieval
      ↓
R1.4 Lexical Retrieval
      ↓
R1.5 RRF Fusion
      ↓
R1.6 Agent-Facing Integration
      ↓
R1.7 LangSmith Evaluation
      ↓
R1.8 Selective Retrieval Orchestration
```

R1.7 evaluates the integrated baseline before R2 reranking or other advanced retrieval techniques are considered. R1.8 defines selective invocation only after the explicit capability and its quality/operational behavior have been measured.

---

# 58. R1 Technology Boundary

The following are **current implementation candidates**, not permanent architectural decisions:

| Layer | Current candidate | Architectural rule |
|---|---|---|
| Embedding model | Jina Embeddings v4 | Hidden behind EmbeddingProvider |
| Dense index | Qdrant | Hidden behind DenseIndex |
| Lexical retrieval | BM25 | Hidden behind LexicalIndex |
| Fusion | RRF | Implemented independently of storage |
| Agent-facing retrieval capability | R1.6 | Explicit capability; not unconditional automatic retrieval |
| LangSmith evaluation | R1.7 | Observability/evaluation only; not a production retrieval dependency |
| Retrieval trigger policy | R1.8 | Selective invocation after integration and evaluation |
| Reranking | Deferred to R2 | Must be justified by R1.7 evaluation |
| Diversity, semantic deduplication and MMR | Deferred to R3 | Context-quality work; must be justified by measured redundancy |
| Multi-hop and query reformulation | Deferred to R4 | Higher-level iterative, relationship-aware retrieval |
| LLM-assisted Evidence quality assessment / knowledge synthesis | P3-6 | Post-retention assessment/synthesis; never a gate that discards raw Evidence |
| Retrieval self-improvement | Deferred to R5 | Trajectory-based feedback; outside critical retrieval path |

---

# 59. R1 Completion Criteria

R1 is complete only when all of the following are demonstrated:

1. Retained Evidence can be transformed into searchable representation.
2. Semantic retrieval works within thread/scope boundaries.
3. Lexical retrieval works for exact/code-oriented queries.
4. Dense and lexical candidates can be fused deterministically.
5. Retrieval results expose useful ranking metadata.
6. Retrieval quality has a reproducible evaluation baseline.
7. Terminal Agent can call retrieval through the public contract.
8. No backend-specific concepts leak into Terminal Agent's higher-level control logic.
9. The existing Prototype 2 execution architecture remains unchanged.
10. Retrieval is ready to become an input to the later Context Builder.

---

# 60. R1.1 Implementation Checklist

- [ ] Add `RetrievedEvidence`
- [ ] Update `EvidenceRetrievalResult`
- [ ] Add `SearchDocument`
- [ ] Add `SearchDocumentBuilder`
- [ ] Add `EmbeddingProvider` protocol
- [ ] Add `DenseIndex` protocol
- [ ] Add `LexicalIndex` protocol
- [ ] Add `EvidenceRetriever` protocol
- [ ] Keep EvidenceStore unchanged
- [ ] Keep ArtifactRetriever unchanged
- [ ] Add focused contract/model tests
- [ ] Update this design record with implementation findings

---

# 61. Design Status

**R1.1 is locked for implementation.**

The next code change should implement only the R1.1 contracts and search representation models.

No Qdrant setup, embedding model integration, BM25 implementation, RRF, runtime integration, or retrieval trigger should be introduced until the R1.1 boundary is validated.


---

# 62. R1.2-A — Semantic Projection Locked

**Status:** Locked.

R1.2-A establishes the semantic projection from authoritative Evidence into retrieval-oriented SearchDocuments.

## 62.1 Core distinction

```
EvidenceRecord
    = authoritative observed information

SearchDocument
    = derived retrieval unit

RetrievedEvidence
    = ranked retrieval result
```

`RetrievedEvidence` must never be embedded because `score`, `rank`, and `source` describe retrieval state rather than the underlying information.

## 62.2 Semantic projection

The projection is deterministic for the initial Prototype 3 implementation:

```
EvidenceRecord
      ↓
Semantic Projection
      ↓
Search text + retrieval metadata
      ↓
SearchDocument
```

The initial searchable text should preserve:

- primary evidence content,
- resource/file/path identifiers verbatim,
- relevant structured execution information,
- useful terminal output/error information.

The following remain metadata rather than primary semantic content:

- evidence ID,
- thread ID,
- execution bookkeeping,
- provenance fields used only for filtering/audit,
- artifact references where they do not contribute semantic meaning.

## 62.3 Large evidence and chunking

An EvidenceRecord is the authoritative retention unit, but it is not required to be a single retrieval unit.

```
Small/coherent EvidenceRecord
        ↓
   one SearchDocument

Large/multi-topic EvidenceRecord
        ↓
 multiple SearchDocuments
```

Chunking exists to avoid semantic dilution and to allow retrieval to target a relevant portion of large terminal/file/tool output.

Chunking must **not** destroy the original evidence. The complete EvidenceRecord remains in EvidenceStore.

Each derived chunk retains:

- original `evidence_id`,
- stable `chunk_id`,
- `thread_id`,
- resource references,
- provenance metadata.

Chunking thresholds and overlap strategy remain implementation/evaluation decisions rather than arbitrary fixed values.

## 62.4 SearchDocument identity

Derived search documents must have deterministic identity so re-indexing remains idempotent.

Conceptually:

```
document_id = stable(evidence_id, chunk_id)
```

The exact identifier/hash implementation is an R1.2 implementation detail.

## 62.5 Search representation rule

The initial representation uses **one canonical searchable text** for both dense and lexical retrieval.

We do not create separate semantic and lexical projections yet.

R1.6 evaluation may justify splitting them later.

## 62.6 LLM contextualization decision

The initial SearchDocument projection is deterministic.

No LLM is required to summarize or rewrite evidence before indexing.

This preserves:

- reproducibility,
- auditability,
- exact identifiers,
- original evidence fidelity.

An explicit semantic-enrichment stage may be added later only if evaluation demonstrates that deterministic projection is insufficient.

## 62.7 R1.2-A invariants

1. EvidenceRecord remains authoritative.
2. SearchDocument is derived and rebuildable.
3. RetrievedEvidence is never an embedding source.
4. Exact identifiers, paths, filenames, symbols, commands, and error strings are preserved.
5. Metadata is not blindly serialized into semantic text.
6. Large Evidence may produce multiple SearchDocuments.
7. All derived chunks retain the original evidence identity.
8. SearchDocument identity is deterministic.
9. Initial projection is deterministic and does not require an LLM.
10. Complete source Evidence remains retained independently of search chunks.

---

# 63. R1.2-B — Qwen3 Embedding Provider Design

**Status:** Provider selected; implementation design locked.

## 63.1 Selected provider

The initial free/local embedding model for Terminal Agent Prototype 3 is:

```
Qwen/Qwen3-Embedding-0.6B
```

The model is selected as an initial implementation candidate because it is open-weight, Apache-2.0 licensed, designed for retrieval workloads including code-oriented use cases, supports long inputs, and can be run locally without per-request API cost.

This is a technology choice, not a permanent architecture dependency.

## 63.2 Provider abstraction

The provider-specific implementation remains behind the provider contract.

The rest of Terminal Agent interacts with:

```
EmbeddingProvider
      ↓
embed_documents()
embed_queries()
```

rather than directly importing Qwen classes.

## 63.3 Query/document asymmetry

Qwen3 retrieval usage distinguishes document encoding from query encoding.

Therefore the provider contract should expose two explicit operations:

```
embed_documents(texts)
embed_queries(texts)
```

Documents are encoded as searchable document text.

Queries may use a configurable retrieval instruction/prefix appropriate to the embedding model.

This model-specific behavior remains inside `Qwen3EmbeddingProvider`.

## 63.4 Initial provider configuration

The initial configuration is:

| Property | Initial value |
|---|---|
| Model | `Qwen/Qwen3-Embedding-0.6B` |
| Default dimension | 1024 |
| Maximum input context | 32K tokens |
| Execution | Local |
| Device | Configurable |
| Batch size | Configurable |
| Normalization | Configurable |
| Query instruction | Configurable |

The architecture must not hard-code 1024 dimensions as a global system invariant because the model supports configurable output dimensions.

## 63.5 Batch-first API

Embedding APIs operate on lists:

```
embed_documents(list[str])
embed_queries(list[str])
```

This supports efficient indexing and avoids forcing the indexing layer into one-request-per-document operation.

## 63.6 Validation

The provider must validate:

- empty batch behavior,
- non-empty text requirements for individual documents,
- document/vector count alignment,
- consistent vector dimensions within a batch,
- invalid provider responses,
- configured dimension compatibility.

No silent truncation or vector/document mismatch is acceptable.

## 63.7 Dependency choice

The existing Terminal Agent environment already includes SentenceTransformers and the transformer stack.

The first provider implementation may therefore use SentenceTransformers as the execution wrapper while keeping the public architecture provider-agnostic.

## 63.8 R1.2-B invariants

1. Qwen3 is an implementation choice, not a system-wide dependency.
2. Document and query embedding paths remain distinct.
3. EmbeddingProvider exposes no Qwen-specific object types.
4. Batch processing is the default API shape.
5. Vector count must match input count.
6. Vector dimensionality must be consistent for an embedding-provider instance.
7. Provider configuration owns model/device/batch/normalization/instruction details.
8. SearchDocument and EvidenceRecord remain independent of the embedding implementation.
9. No vector database is introduced in R1.2-B.

---

# 64. R1.2 Implementation Boundary

R1.2 is divided into:

```
R1.2-A
Semantic Projection
        ↓
R1.2-B
Embedding Provider
        ↓
R1.3
Dense Index / Semantic Retrieval
```

The intended R1.2 flow is therefore:
```
EvidenceRecord
      ↓
SearchDocumentBuilder
      ↓
SearchDocument      ↓
Qwen3EmbeddingProvider
      ↓
Embedded representation
```

R1.2 does not search the index.

R1.2 does not perform BM25 retrieval.

R1.2 does not perform RRF.

R1.2 does not perform reranking.

R1.2 does not modify the runtime graph.

---

# 65. R1.2-B Technology Decision Notes

The provider comparison considered:

- Qwen3-Embedding-0.6B,
- Qwen3-Embedding-4B,
- Qwen3-Embedding-8B,
- BGE-M3,
- Nomic Embed v1.5,
- Jina Embeddings v4.

The current choice is Qwen3-Embedding-0.6B because Prototype 3 prioritizes:

- free/local operation,
- manageable resource requirements,
- code-oriented retrieval suitability,
- long input support,
- replaceable provider architecture,
- fast experimental iteration.

Higher-capacity models remain candidates for later evaluation if R1.6 demonstrates a quality gap.

---

# 66. Immediate R1.2 Implementation Checklist

## R1.2-A

- [x] Implement deterministic SearchDocumentBuilder
- [x] Preserve paths/symbols/identifiers
- [x] Project relevant structured execution data
- [x] Define large-evidence handling boundary
- [x] Define stable document/chunk IDs
- [ ] Add projection tests — existing tests still expect a single SearchDocument; their update is deferred (see Section 83).

## R1.2-B

- [x] Refine EmbeddingProvider to separate document/query embedding
- [x] Implement Qwen3EmbeddingProvider
- [x] Add provider configuration
- [x] Add batch embedding
- [x] Validate vector count
- [x] Validate vector dimensions
- [x] Handle empty input
- [x] Add provider tests
- [x] Keep index/backend integration out of R1.2

## R1.2 exit condition

A retained EvidenceRecord can be deterministically converted into one or more SearchDocuments and those documents can be embedded locally through the selected Qwen3 provider with validated vector output.

---

# 67. R1.2 Implementation Progress

**Status:** Implementation complete at the unit-test boundary; real-provider smoke validation pending.

The R1.2 implementation now contains:

- deterministic `SearchDocument` projection,
- stable document identity,
- `chunk_id` support in the search representation,
- provider-agnostic `EmbeddingProvider` with separate document/query paths,
- `EmbeddedDocument`,
- `Qwen3EmbeddingConfig`,
- `Qwen3EmbeddingProvider`,
- vector count validation,
- vector dimension validation,
- batch embedding,
- empty-input handling,
- provider error handling.

The focused R1.2 tests pass, including projection and provider-contract tests.

However, the unit tests inject a fake embedding model. Therefore the R1.2 exit condition is not yet considered fully demonstrated.

## 67.1 Remaining R1.2 validation

Before R1.3 begins, run a real local smoke test using:

```
Qwen/Qwen3-Embedding-0.6B
```

The smoke test must demonstrate:

1. the model loads successfully in the current Terminal Agent environment,
2. a SearchDocument can be embedded,
3. a retrieval query can be embedded,
4. document/query vector dimensions are correct and equal,
5. batch embedding works,
6. document/query encoding remain distinct,
7. no unexpected dependency or device failure occurs.

Only after this validation is R1.2 considered fully complete.

---

# 68. Immediate Next Step

The next action is **R1.2 real-provider smoke validation**, not R1.3 implementation.

```
R1.2 unit boundary       COMPLETE
        ↓
R1.2 real Qwen smoke     ← NEXT
        ↓
R1.2 completion
        ↓
R1.3 Dense Semantic Retrieval
```

R1.3 begins only after the selected embedding provider is proven in the actual Terminal Agent environment.

---

# 69. R1.2 Completion — Real Provider Validation

**Status:** COMPLETE

R1.2 is now validated end-to-end at the embedding-provider boundary.

## 69.1 Real-provider smoke validation

The selected local provider was tested using:

```
Ollama
  ↓
qwen3-embedding:0.6b
  ↓
Qwen3EmbeddingProvider
```

The real smoke test passed:

```
1 passed in 51.32s
```

Observed semantic sanity-check scores:

```
relevant_similarity   = 0.7758466947569013
unrelated_similarity = 0.3184739954223959
```

The relevant document therefore scored substantially higher than the unrelated document for the test query.

The smoke validation demonstrated that:

- Ollama is reachable from the Terminal Agent environment.
- `qwen3-embedding:0.6b` loads and serves embeddings successfully.
- SearchDocument text can be embedded through the provider.
- Query text can be embedded through the provider.
- Document and query vectors have the configured dimension.
- Batch embedding works.
- The provider produces finite normalized vectors.
- The semantic sanity check distinguishes a relevant document from an unrelated document.

## 69.2 R1.2 final status

The R1.2 implementation and validation boundary is now:

```
EvidenceRecord
      ↓
DeterministicSearchDocumentBuilder
      ↓
SearchDocument
      ↓
Qwen3EmbeddingProvider
      ↓
Ollama / qwen3-embedding:0.6b
      ↓
Validated embedding vector
```

R1.2 is therefore considered complete.

---

# 70. R1.3 — Dense Semantic Retrieval

**Status: COMPLETE — R1.3-A through R1.3-H.** The detailed implementation and validation record is in Sections 80–84.

R1.3 starts from the validated embedding boundary and introduces the first actual dense retrieval implementation.

Target flow:

```
SearchDocument
      ↓
Qwen3EmbeddingProvider
      ↓
Vector
      ↓
DenseIndex
      ↓
Similarity Search
      ↓
RetrievedEvidence
```

R1.3 should introduce only:

- dense index implementation,
- document/vector upsert,
- query embedding,
- similarity search,
- thread-scoped filtering,
- score/rank mapping,
- focused retrieval tests.

R1.3 should not yet introduce:

- BM25,
- RRF,
- reranking,
- MMR,
- multi-hop retrieval,
- retrieval-trigger policy,
- Context Builder integration.

## 70.1 R1.3 implementation principle

The first dense retrieval implementation must validate the retrieval architecture independently of lexical search and reranking.

The central question is:

> Can the Terminal Agent retrieve the correct retained Evidence from a bounded thread using semantic similarity?

Only after that boundary is measured should lexical retrieval and hybrid fusion be added.

---

# 71. Retrieval Progress Status

```
R1.1 Contracts & Representation       COMPLETE
R1.2 Projection + Embedding           COMPLETE
R1.3 Dense Semantic Retrieval         COMPLETE
R1.4 Lexical / BM25                   NEXT
R1.5 RRF Fusion                       PLANNED
R1.6 Evaluation                       PLANNED
R1.7 Integration                      PLANNED
```

The selected embedding provider for the current prototype is:

```
Qwen/Qwen3-Embedding-0.6B
served locally through Ollama
```

This remains replaceable behind `EmbeddingProvider`.

---

# 71. R1.3 — Dense Semantic Retrieval Design

**Status: IMPLEMENTED — R1.3-A through R1.3-H complete.** This section records the design contract; implementation and validation are recorded in Sections 80–84.

R1.3 introduces the first actual semantic retrieval capability using the validated R1.2 embedding boundary.

## 71.1 Core question

Can the Terminal Agent retrieve the correct retained Evidence from a bounded thread using dense semantic similarity?

R1.3 deliberately stops before lexical retrieval, fusion, reranking, diversity selection, multi-hop retrieval, retrieval-trigger policy, and Context Builder integration.

## 71.2 Correct dependency boundary

EvidenceStore → SearchDocumentBuilder → SearchDocument → EmbeddingProvider → DenseIndex → DenseSearchHit[] → DenseSemanticRetriever → EvidenceStore.get() → RetrievedEvidence[] → EvidenceRetrievalResult

The DenseIndex must return index-level search hits, not RetrievedEvidence. RetrievedEvidence is a public retrieval result; EvidenceStore remains the authoritative source of EvidenceRecord objects.

## 71.3 DenseSearchHit

R1.3's implemented index-level result contains:

- `document_id` — indexed SearchDocument/chunk identity;
- `evidence_id` — authoritative EvidenceRecord identity;
- `score`;
- `rank`.

The `evidence_id` addition is the later contract amendment documented in Section 84.5.

The DenseIndex knows only searchable document identity and ranking information. It does not own authoritative EvidenceRecord instances.

## 71.4 DenseIndex responsibility

DenseIndex supports:

- upserting SearchDocuments with vectors,
- thread-scoped semantic search,
- bounded candidate retrieval.

DenseIndex does not:

- access EvidenceStore,
- construct RetrievedEvidence,
- perform higher-level relevance decisions,
- perform reranking,
- perform lexical retrieval.

## 71.5 Dense indexing lifecycle

EvidenceRecord → SearchDocumentBuilder → SearchDocument → EmbeddingProvider.embed_documents() → DenseIndex.upsert()

Indexing is derived from authoritative Evidence. If indexing fails, retained Evidence remains intact.

## 71.6 Dense query lifecycle

EvidenceRetrievalQuery → EmbeddingProvider.embed_queries() → query vector → DenseIndex.search() → DenseSearchHit[] → EvidenceStore.get() → RetrievedEvidence[] → EvidenceRetrievalResult

The DenseSemanticRetriever resolves search hits back to authoritative Evidence.

## 71.7 Thread isolation

Thread scope is enforced at the DenseIndex boundary. A query for thread A must search only vectors belonging to thread A rather than searching all vectors and filtering after ranking.

## 71.8 Similarity

R1.3 initially uses cosine similarity. The R1.2 provider is configured for normalized vectors, making cosine similarity appropriate for the initial implementation.

No hard relevance threshold is introduced in R1.3. Score thresholds are deferred until R1.6 provides evidence about real score distributions.

## 71.9 Top-K

The public query exposes limit. R1.3 initially uses that limit for dense candidate retrieval. Later R2 reranking may introduce a larger candidate pool, but R1.3 does not need that complexity yet.

## 71.10 Chunk handling

Search operates at SearchDocument level. If one EvidenceRecord later produces multiple chunks, R1.3 does not collapse them by evidence_id. Deduplication and diversity are deferred to R3.

## 71.11 Evidence resolution

DenseSearchHit identifies a stable document_id. The retriever resolves that document to its evidence_id and fetches the authoritative EvidenceRecord from EvidenceStore.

If an index hit cannot be resolved to retained Evidence, the system must surface an explicit index-consistency problem rather than fabricate RetrievedEvidence.

## 71.12 Dense backend

The initial backend is LanceDB in persistent local/embedded mode.

LanceDB-specific types must remain inside the DenseIndex implementation.

The current table direction is terminal_agent_evidence, with thread_id stored as searchable metadata rather than one table per thread.

The persistent LanceDB database is repository/workspace scoped, with thread-level isolation inside that database.

## 71.13 Source-of-truth invariant

EvidenceStore is authoritative. DenseIndex is derived state.

EvidenceStore healthy + DenseIndex unavailable means Evidence remains retained while retrieval may be unavailable.

DenseIndex hit + EvidenceStore missing means an orphaned search result and must be observable as an index-consistency failure.

---

# 72. R1.3 Implementation Subphases

## R1.3-A — DenseIndex Contract Correction

**Status: COMPLETE.** Change the contract from DenseIndex returning RetrievedEvidence to DenseIndex returning DenseSearchHit.

Exit condition: DenseIndex depends only on search-document/index abstractions and has no EvidenceStore dependency.

## R1.3-B — DenseSearchHit Model

**Status: COMPLETE.** Add document identity, score, and rank with rank validation; the later R1.3-E amendment adds `evidence_id` for authoritative resolution.

Exit condition: the model is usable by DenseIndex without importing EvidenceStore.

## R1.3-C — LanceDB Dense Index

**Status: COMPLETE.** Implement local persistent LanceDB initialization, table creation, vector upsert, metadata construction, thread filtering, and cosine similarity search.

Exit condition: SearchDocuments can be written and semantically searched within a thread, the LanceDB dependency is declared for reproducible environment setup, and the database path is resolved from a stable repository/workspace identity so unrelated workspaces cannot share an Evidence index.

## R1.3-D — DenseIndexer Write Path

**Status: COMPLETE.** Implement the orchestration from EvidenceRecord to SearchDocument to embedding to DenseIndex.upsert().

Exit condition: retained Evidence can be indexed through one deterministic write path.

## R1.3-E — DenseSemanticRetriever

**Status: COMPLETE.** Implement query embedding, DenseIndex search, hit resolution, EvidenceStore lookup, and RetrievedEvidence construction.

Exit condition: the public EvidenceRetriever contract returns ranked authoritative Evidence from dense hits.

## R1.3-F — Thread/Scope Filtering

**Status: COMPLETE.** Prove that semantic search cannot cross thread boundaries.

Exit condition: cross-thread leakage is absent through the normal DenseIndex path.

## R1.3-G — Evidence Resolution & Consistency

**Status: COMPLETE.** Validate successful hit resolution and explicit handling of orphaned index results.

Exit condition: the source-of-truth boundary is preserved under normal and failure conditions.

## R1.3-H — Dense Retrieval Tests

**Status: COMPLETE — user-reported test validation.** Cover upsert/search, semantic relevance, ranking, limit, thread isolation, evidence resolution, orphan detection, and index-failure preservation of Evidence.

Exit condition: R1.3 dense retrieval behavior is reproducible and measurable.

---

# 73. R1.3 Non-Goals

R1.3 does not include BM25, RRF, reranking, MMR, context compression, query rewriting, LLM retrieval routing, multi-hop retrieval, automatic retrieval triggers, or runtime graph modification.

---

# 74. R1.3 Invariants

1. DenseIndex never returns authoritative EvidenceRecord objects.
2. DenseIndex returns only index-level search hits.
3. EvidenceStore remains the source of truth.
4. DenseIndex is derived state.
5. Dense retrieval is thread/scope aware.
6. No arbitrary relevance threshold is introduced in R1.3.
7. Similarity scores remain observable.
8. Evidence resolution happens after index search.
9. Missing Evidence for a search hit is an explicit consistency problem.
10. Index failure never deletes or mutates retained Evidence.
11. LanceDB-specific types do not leak outside the DenseIndex implementation.
12. R1.3 operates at SearchDocument level; chunk deduplication is deferred.
13. The existing Prototype 2 runtime architecture remains unchanged.

---

# 75. R1.3 Work Order — Completed

R1.3-A → R1.3-B → R1.3-C → R1.3-D → R1.3-E → R1.3-F → R1.3-G → R1.3-H

**All eight subphases are complete.** Their implementation boundaries and validation records are in Sections 80–84. The next retrieval phase is R1.4 — Lexical / BM25 Retrieval.

---

# 76. Architecture Amendment — Investigation State / Decision Continuity

**Status:** ARCHITECTURAL RESPONSIBILITY ACCEPTED; implementation not started.

The run-level lifecycle analysis documented in `investigation_state_and_decision_continuity_report.md` identified a gap not fully represented in the earlier Prototype 3 architecture: the system retains information, but does not consistently preserve the progress and constraints of the investigation across decisions.

Prototype 3 is therefore extended, not replaced.

## 76.1 Why this is an architectural extension

The original information-retention architecture answers:

- What did the agent observe?
- What evidence was retained?
- What information is relevant to the current question?
- What should be included in working context?

The extended architecture must also answer:

- What is the investigation trying to establish?
- Which questions are unresolved, partially established, established, verified, or blocked?
- Which actions have already been attempted, with what original arguments and rationale?
- What did those attempts produce?
- What constraints now apply to subsequent decisions?
- What happened to critic advice?

This is not a reason to turn EvidenceStore into an execution ledger. It is a separate structured responsibility connected to the information system and runtime.

## 76.2 Confirmed implementation gaps to account for
The lifecycle review identified these integration concerns. They are recorded as implementation gaps, not as a claim that every one must be solved in the same implementation slice:

1. The active agentic-loop execution path does not currently invoke the Prototype 3 `process_tool_result()` / `extract_evidence()` path or persist its emitted EvidenceRecords through EvidenceStore.
2. `process_tool_result()` emits EvidenceRecords but does not itself persist them; the caller owns that write.
3. In the standalone runner, local recent-action summaries are not copied into the state key consumed by the decision context builder. Observations still carry some action details, so this is a missing structured context section rather than total absence of history.
4. Existing `ToolResultRecord` and `ObservationRecord` do not together constitute a complete ActionAttempt ledger: the action signature cannot reconstruct original arguments or decision rationale.
5. Duplicate-action prevention is useful but relies partly on text markers and retry wording; it does not itself establish investigation progress or guarantee convergence.6. Critic advice has no explicit followed/rejected/deferred/already-addressed disposition linked to a subsequent action.
7. The graph critic node leaves the top-level critic response counter unchanged. This is a confirmed accounting defect in the inspected path; whether it explains a specific historical run's zero count remains unproven.
8. The inspected standalone and graph loops do not enforce an overall decision budget. Counting decisions is not the same as bounding them.
9. The inspected graph compilation does not pass the locally defined `MemorySaver`; this module therefore does not wire that checkpointer into the active graph. External checkpointing, if any, is outside this finding.

These gaps should be handled at their correct boundaries. In particular, result normalization, domain-specific parsing, malformed-output repair, and objective completion gates remain separate concerns.

## 76.3 Deterministic control versus semantic reasoning

The architectural boundary is:

| Responsibility | Owner |
|---|---|
| Stable action signature | Deterministic runtime |
| Original ActionAttempt recording | Deterministic runtime/state |
| Attempt and decision counters | Structured loop state |
| Duplicate and retry eligibility | Deterministic control policy |
| Overall decision budget | Runtime/orchestration policy |
| Evidence extraction and persistence invocation | Information processing/integration boundary |
| Evidence retrieval | Retrieval subsystem |
| Question identification and semantic progress assessment | Main-agent/LLM-assisted reasoning, grounded in evidence references |
| Question status validation and required verification checks | Explicit state-transition/verification policy |
| Advice disposition choice | Main agent; structured disposition recorded by runtime/state |
| Bounded prompt projection | Decision Context Builder |

The LLM must not be the enforcement mechanism for retry limits, duplicate prevention, or decision budgets. Conversely, deterministic execution success must not be treated as semantic proof that a question is established.

## 76.4 Implementation sequencing

The first implementation should be a minimal vertical slice, not a broad rewrite:

1. Define the Investigation State ownership and record contracts.
2. Establish a shared lifecycle seam for standalone and graph execution.
3. Record one structured ActionAttempt, including original arguments and rationale.
4. Connect the attempt to its normalized outcome, observation, artifact, and EvidenceRecord references.
5. Update one InvestigationQuestion from that grounded result.
6. Project the updated state into the next bounded decision context.
7. Test that the prior attempt changes the next decision context and that deterministic constraints are enforced.

Critic disposition, full retry-policy migration, decision budgets, and graph/runner parity can follow as separately testable increments.

## 76.5 Scope and persistence

Investigation State belongs to the active investigation/task/thread. It is not the repository-wide Evidence database and not global Agent Knowledge.

The exact persistence technology and restart/recovery contract remain to be designed. Do not infer that LanceDB should store ActionAttempt or InvestigationQuestion records: the dense index is for derived search representations, not authoritative operational state.

The Decision Context Builder reads structured Investigation State and relevant retrieved information. It does not reconstruct exact attempt counts or enforce policies by asking semantic retrieval to rediscover operational history.

---

# 78. R1.3-C — Storage Scope Decision

**Status:** LOCKED

The persistent LanceDB dense index is **repository/workspace scoped**, not PC-global.

The scope hierarchy for retained task information is:

```
Repository / Workspace
        ↓
LanceDB Evidence Store / Retrieval Index
        ↓
Thread
        ↓
SearchDocument / Chunk
        ↓
Evidence
```

## 78.1 Repository/workspace-scoped Evidence

Each repository/workspace receives its own persistent local LanceDB database.

Conceptually:

```
Terminal Agent Storage
│
├── Repository A
│   └── LanceDB
│       └── terminal_agent_evidence
│           ├── thread-A1
│           └── thread-A2
│
├── Repository B
│   └── LanceDB
│       └── terminal_agent_evidence
│           ├── thread-B1
│           └── thread-B2
│
└── Repository C
    └── LanceDB
        └── terminal_agent_evidence
            └── thread-C1
```

Evidence from unrelated repositories must not enter the same task-retrieval space by default.

This provides a stronger boundary than `thread_id` alone because different repositories may contain identical filenames, symbols, or concepts.

## 78.2 Thread isolation inside a repository

Multiple threads for the same repository share that repository's LanceDB database.

`thread_id` remains a mandatory retrieval-scope discriminator:

```
Repository DB
    ↓
thread_id filter
    ↓
thread-scoped semantic retrieval
```

Thus:

- repository/workspace isolates the knowledge domain,
- thread_id isolates the execution/task context inside that domain.

## 78.3 Why not one PC-wide Evidence database

A PC-wide Evidence database would create a single retrieval space for unrelated repositories:

```
Repo A evidence
Repo B evidence
Repo C evidence
       ↓
one global semantic space
```

This increases the risk of retrieving semantically similar but repository-irrelevant evidence.

The repository boundary therefore exists before thread-level filtering.

## 78.4 Global Agent Knowledge is different

The future self-improvement system may use a separate PC/global knowledge store.

The conceptual separation is:

```
Task / Repository Knowledge
        ↓
repository/workspace scoped

Agent Knowledge
        ↓
global across repositories
```

Agent Knowledge may eventually contain:

- reusable strategies,
- successful investigation patterns,
- tool-use lessons,
- recovery patterns,
- validated self-improvements.

This global store is **not part of R1.3-C** and must not be mixed with repository Evidence.

## 78.5 Storage-scope invariant

The current Prototype 3 storage model is therefore:

> **Persistent Evidence retrieval is repository/workspace scoped; thread_id provides isolation within that scope; future Agent Knowledge is separately scoped at the global agent level.**

The physical storage path and stable repository/workspace identity mechanism remain implementation details for R1.3-C.

---

# 79. Updated R1.3-C Architecture

```
                 Repository / Workspace
                           │
                           ▼
                 Persistent LanceDB
                           │
                  terminal_agent_evidence
                           │
                    thread_id filter
                           │
                           ▼
                 LanceDBDenseIndex
                           │
                    DenseSearchHit
                           │
                           ▼
               DenseSemanticRetriever
                           │
                    EvidenceStore
                           │
                           ▼
                  RetrievedEvidence
```

Repository/workspace selection happens before task/thread retrieval.

The dense index remains derived state, while authoritative Evidence remains owned by the EvidenceStore domain.

---

# 80. Updated R1.3 Work Order

```
R1.3-A  DenseIndex contract correction         COMPLETE
R1.3-B  DenseSearchHit model                  COMPLETE
R1.3-C  Persistent local LanceDB Dense Index  COMPLETE
          ├── core upsert/search + thread filter + persistence tests: complete
          ├── LanceDB dependency declaration: resolved by user
          └── workspace path resolver/factory + isolation test: complete
R1.3-D  DenseIndexer                          COMPLETE
R1.3-E  DenseSemanticRetriever                COMPLETE
R1.3-F  Thread/scope filtering               COMPLETE
R1.3-G  Evidence resolution                  COMPLETE
R1.3-H  Dense retrieval tests                COMPLETE (user-reported)

**R1.3 is complete. R1.4 — Lexical / BM25 Retrieval is next.**
```

R1.3-C implementation must preserve the repository/workspace boundary and must not introduce a PC-global Evidence database.

The workspace-path resolver now present for the authoritative SQLite EvidenceStore is a separate storage boundary. It does **not** resolve the LanceDB database path and does not satisfy the R1.3-C LanceDB resolver requirement.


---

# 81. R1.3-C Implementation Validation

**Status: COMPLETE — December 3, 2026, based on the implementation present on this branch and the user's confirmation that the focused tests pass and the LanceDB dependency pin is resolved.**

## 81.1 What the current implementation demonstrates

The current `LanceDBDenseIndex` implementation provides:

- persistent local LanceDB connection and table access;
- idempotent document upsert keyed by `document_id`;
- vector-dimension and finite-value validation;
- cosine search with higher-is-better score mapping;
- mandatory `thread_id` filtering at the dense-index query boundary;
- bounded result count and sequential ranks.

The focused `test_dense_lancedb.py` suite covers semantic ranking, result limits, thread isolation, idempotent upsert, persistence across index instances, empty-index search, invalid inputs, deterministic workspace path resolution, and cross-workspace isolation using the same thread ID.

**Validation source:** The user explicitly confirmed in this conversation that all focused tests pass. This report records that confirmation; the assistant did not run the tests.

## 81.2 Completion record

### A. Dependency declaration

**Complete — user-confirmed.** The user reports that the selected LanceDB dependency pin has been added/resolved. This was not independently re-read or verified by the assistant during this documentation update.

### B. Repository/workspace database-path resolution

**Complete.** `resolve_workspace_lancedb_db_path()` maps a canonical workspace identity to a deterministic LanceDB database directory under the CASO user-data directory.

`get_workspace_dense_index()` is the standard construction entry point. It resolves the workspace path internally and constructs `LanceDBDenseIndex` with that path, rather than requiring ordinary callers to invent a database path.

The SQLite EvidenceStore has a separate workspace-scoped path resolver. It selects the authoritative SQLite database only and is not used as the LanceDB resolver.

The DenseIndexer introduced in R1.3-D must use `get_workspace_dense_index()` as its construction boundary. The factory is in place now; R1.3-D will be the first orchestration layer to consume it as part of the indexing write path.

### C. Workspace-isolation test

**Complete.** The test creates two workspaces, constructs their indexes through the workspace factory, and writes documents using the same `thread_id` and vector. Each index returns only its own workspace's document.

The user confirms that the focused LanceDB test suite passes.

### D. Clean-environment reproducibility

**Complete — user-confirmed.** The user reports that the dependency pin is resolved and all focused tests pass. The assistant has not independently recreated the environment or run the suite during this update.

## 81.3 Completion gate

R1.3-C must not be marked complete until all of the following are true:

1. LanceDB is declared in `agents/terminal/requirements.txt` with the selected version pinned.
2. A stable repository/workspace identity is mapped to a deterministic persistent database path by an explicit resolver or factory.
3. The normal index-construction path uses that resolver rather than relying on callers to invent the correct path.
4. A workspace-isolation test proves that separate workspaces cannot share or retrieve each other's Evidence index rows.
5. The focused LanceDB tests pass after installing dependencies from the declared manifest.

All five completion conditions are now recorded as satisfied. R1.3-C is COMPLETE. R1.3-D may begin, and its DenseIndexer must construct the index through `get_workspace_dense_index()` so the workspace boundary is preserved.


---

# 82. Resume Point — Remaining R1.3-C Work Before R1.3-D

**Status: COMPLETE — the user confirmed that the dependency pin is resolved and all focused tests pass.**

- [x] **Declare the dependency:** selected, pinned LanceDB version resolved by the user.
- [x] **Implement workspace path resolution:** deterministic workspace resolver and factory are present.
- [x] **Use the resolver in normal construction:** the standard workspace DenseIndex factory constructs the adapter using the resolved path. R1.3-D must use this factory.
- [x] **Prove workspace isolation:** the focused test covers two workspaces with the same thread ID and confirms that results remain separate.
- [x] **Verify clean-environment reproducibility:** user-confirmed dependency resolution and passing focused tests; not independently rerun by the assistant.

**Completion rule:** R1.3-C is COMPLETE. Proceed to R1.3-D (DenseIndexer). The existing thread-isolation test remains necessary and does not replace workspace isolation.

---

# 83. R1.2 Implementation Synchronization — Evidence Retention and Search Projection

**Date:** December 3, 2026

**Branch:** `domain-expansion/knowledge-and-self-improvement-design`

**Status:** Source implementation is present on this branch. The additions described below have not been independently test-verified as part of this documentation update.

This section records the follow-on implementation that synchronizes the previously defined Evidence and SearchDocument contracts with the active Terminal Agent execution path. It does not change the formal R1.3-C completion gate.

## 83.1 Active agentic-loop Evidence creation

The active agentic loop now creates Evidence through:

`agents/terminal/agentic_loop/evidence.py`

The dedicated Evidence factory builds an EvidenceRecord from the original capability result and retains it through the shared execution operation.

This implementation deliberately does **not** reconnect the legacy result-processing route:

- `process_tool_result()`
- `extract_evidence()`
- the legacy extraction/normalization pipeline

The Tool Analyzer remains responsible for producing bounded observations for the main agent. Its formatted observation is not substituted for the original capability result when constructing authoritative Evidence.

The shared capability execution operation provides the retention path used by both standalone and graph execution.

## 83.2 Authoritative SQLite EvidenceStore

A persistent SQLite-backed EvidenceStore is now present:

`agents/terminal/evidence/sqlite_store.py`

Its responsibilities include:

- persisting complete authoritative EvidenceRecord data;
- deriving a deterministic SQLite database location from workspace identity;
- isolating records by required `thread_id` within the workspace database;
- supporting EvidenceRecord add, get, and list operations.

The database is workspace-scoped, with thread-level isolation inside it. SQLite is the authoritative Evidence store; it is not the semantic vector index.

The graph and standalone agentic-loop paths use the shared Evidence-retention operation. The legacy concurrent-execution path has also been moved to the shared workspace-scoped EvidenceStore construction path. This does not reconnect the legacy result-processing extractor to the agentic loop.

The ArtifactStore remains a separate artifact-retention mechanism. Its current in-memory lifecycle should not be confused with the durable EvidenceRecord stored in SQLite.

## 83.3 One-to-many SearchDocument projection

The SearchDocument builder now exposes a one-to-many contract:

`EvidenceRecord -> list[SearchDocument]`

The implementation supports deterministic chunk projection while retaining the Evidence identity, thread scope, provenance, and resource metadata in the derived documents. Chunk/document identifiers are deterministic.

The SearchDocument projection is derived data. It does not replace or mutate the authoritative EvidenceRecord.

## 83.4 LanceDB metadata serialization

The LanceDB row representation now serializes SearchDocument metadata into `metadata_json`.

This is intended to preserve the document metadata through dense-index writes and reads. Compatibility/migration for LanceDB tables created with the previous row schema has not been addressed in this implementation slice and is explicitly deferred below.

## 83.5 Deferred follow-up items

The following items are intentionally deferred. They are not represented as completed, and none is an additional formal R1.3-C exit criterion:

1. **SearchDocument test contract update.** Existing tests still assume that `SearchDocumentBuilder.build()` returns one SearchDocument rather than a list. The tests should be adapted to the one-to-many contract in a later test-maintenance step.
2. **Standalone runner thread-ID timing.** The standalone runner currently resolves its thread ID eagerly, before it is known whether a capability execution requiring Evidence retention will occur. The lazy-resolution refinement is deferred.
3. **Existing LanceDB schema compatibility.** Migration or compatibility handling for persistent tables created before `metadata_json` was added is deferred.
4. **Additional SQLite and agentic-loop tests.** Focused tests for SQLite persistence/isolation and the agentic-loop Evidence-retention integration remain to be added or verified.

These are follow-up quality, compatibility, and validation tasks. Their deferral does not waive the separate R1.3-C LanceDB requirements.

## 83.6 R1.3-C boundary — unchanged

The formal R1.3-C completion gate in Section 81.3 remains unchanged and still requires all five conditions:

1. Declare and pin the selected LanceDB version in `agents/terminal/requirements.txt`.
2. Map stable repository/workspace identity to a deterministic persistent **LanceDB** database path through an explicit resolver or factory.
3. Ensure normal DenseIndex construction uses that LanceDB resolver.
4. Prove workspace isolation with a test showing separate workspaces cannot share or retrieve each other's index rows.
5. Install from the declared dependency manifest and pass the focused LanceDB tests in that environment.

The SQLite workspace resolver described in Section 83.2 is for the authoritative Evidence database only. It does not satisfy condition 2 or condition 3 for LanceDB.

The existing thread-isolation requirement remains distinct from workspace isolation. The formal R1.3-C gate is not weakened, reordered, or marked complete by this R1.2 synchronization.

## 83.7 Current phase boundary

- R1.2 semantic projection and embedding provider: previously completed at the documented provider-validation boundary.
- Evidence retention synchronization and one-to-many SearchDocument projection: implementation present; additional tests/compatibility items deferred as listed above.
- R1.3-A and R1.3-B: complete as recorded in Section 80.
- R1.3-C: **COMPLETE**; all five gate conditions are satisfied according to the implementation record and user confirmation.
- R1.3-D: **COMPLETE** — DenseIndexer write path; implementation and focused orchestration tests are present as recorded in Section 84.
- R1.3-E: **COMPLETE** — DenseSemanticRetriever; implementation and focused tests are recorded in Section 84.6.
- R1.3-F: **COMPLETE** — thread/workspace isolation and real LanceDB resource/tool prefilter verification.
- R1.3-G: **COMPLETE** — authoritative Evidence resolution and index-consistency failure coverage.
- R1.3-H: **COMPLETE by user-reported test result** — dense retrieval pipeline integration and failure-preservation validation. The test source used for this final validation was not present in the branch tree when this report was updated; see Section 84.9.
- Investigation State / Decision Continuity: a separate accepted architectural responsibility; it is not implemented by the Evidence-retention changes recorded here.

The SQLite persistence layer alone did not constitute dense indexing, DenseIndexer, DenseSemanticRetriever, or evidence resolution. Those later capabilities are now implemented and recorded in Section 84; SQLite remains the authoritative Evidence store.

---

# 84. R1.3-C through R1.3-H Completion

**R1.3-C status:** COMPLETE  
**R1.3-D status:** COMPLETE  
**R1.3-E status:** COMPLETE  
**R1.3-F status:** COMPLETE  
**R1.3-G status:** COMPLETE  
**R1.3-H status:** COMPLETE — user-reported test validation  

R1.3-C established the persistent LanceDB DenseIndex boundary:

- local persistent LanceDB database and table operations;
- document/vector upsert and cosine similarity search;
- mandatory thread filtering inside each workspace index;
- a deterministic workspace-to-database-path resolver;
- a standard workspace-scoped factory, `get_workspace_dense_index()`;
- workspace-isolation coverage, including two workspaces using the same `thread_id`;
- dependency pin and focused test completion as confirmed by the user.

The SQLite EvidenceStore and LanceDB remain separate physical stores. SQLite owns authoritative EvidenceRecords; LanceDB owns derived SearchDocument/vector rows.

## 84.1 R1.3-D — DenseIndexer responsibility

R1.3-D implements the deterministic write orchestration that converts retained Evidence into searchable dense-index documents.

Target flow:

```
EvidenceRecord
      |
      v
SearchDocumentBuilder.build()
      |
      v
list[SearchDocument]
      |
      v
EmbeddingProvider.embed_documents()
      |
      v
list[vector]
      |
      v
get_workspace_dense_index(workspace_root)
      |
      v
DenseIndex.upsert(documents, vectors)
```

The DenseIndexer is responsible for:

1. Accepting authoritative EvidenceRecords and the workspace/thread scope required to project them.
2. Calling SearchDocumentBuilder and supporting its one-to-many result.
3. Sending the complete list of SearchDocument texts through the batch document-embedding API.
4. Verifying document/vector count alignment before writing.
5. Constructing the DenseIndex through `get_workspace_dense_index()`, never by inventing or accepting an arbitrary production database path.
6. Upserting the documents and their corresponding vectors.
7. Reporting indexing failures without deleting or mutating authoritative Evidence.

## 84.2 R1.3-D boundaries and non-goals

R1.3-D is the **write path only**.

It does not:

- embed user queries;
- perform similarity search;
- resolve DenseSearchHit objects back to EvidenceRecords;
- construct RetrievedEvidence;
- perform lexical retrieval, fusion, or reranking;
- decide when the agent should retrieve evidence;
- modify the active agentic-loop/runtime graph.

Those responsibilities belong to later retrieval phases.

## 84.3 R1.3-D exit condition

Given one or more retained EvidenceRecords, the DenseIndexer deterministically creates their SearchDocuments, embeds every resulting document, and writes the document/vector pairs to the correct workspace-scoped LanceDB index through the standard factory.

The operation must preserve EvidenceStore as the source of truth: a dense-index failure must not delete or mutate the original EvidenceRecord.


## 84.4 R1.3-D implementation and validation record

**Status: COMPLETE — December 4, 2026.**

The branch now contains the DenseIndexer orchestration implementation:

- `agents/terminal/retrieval/dense_indexer.py`
- `agents/terminal/retrieval/test_dense_indexer.py`
- Public exports from `agents/terminal/retrieval/__init__.py`
### A. Implemented behavior

`DenseIndexer.index_evidence()` accepts a list of authoritative `EvidenceRecord` objects plus the task `thread_id` and `workspace_root`.

For non-empty input, it:

1. validates the supplied scope and EvidenceRecord input types;
2. calls `SearchDocumentBuilder.build()` for each EvidenceRecord and collects the one-to-many SearchDocument results;
3. verifies each projected document's Evidence identity and thread scope and rejects duplicate document IDs;
4. sends all projected document texts to `EmbeddingProvider.embed_documents()` in one batch;
5. validates vector count, dimension, numeric values, and finiteness before writing;
6. obtains the workspace index through the default `get_workspace_dense_index(workspace_root, vector_dimension=...)` factory path;
7. upserts the aligned document/vector batch;
8. returns a `DenseIndexingResult` containing Evidence and document counts.

Empty input returns zero counts without embedding or constructing a dense index.

The indexer receives EvidenceRecords from its caller. It does not query or mutate SQLite EvidenceStore. A dense-index failure is propagated to the caller; the indexer does not delete or rewrite authoritative Evidence.

### B. Test coverage

`test_dense_indexer.py` covers:

- one-to-many chunk projection and a single batch embedding call;
- indexing multiple EvidenceRecords;
- empty input without embedding or index construction;
- embedding/document count mismatch preventing upsert;
- vector-dimension mismatch preventing upsert;
- invalid thread scope being rejected before embedding;
- preservation of the original EvidenceRecord when the index upsert fails.

**Test result:** The user confirmed that all tests pass after applying the R1.3-D patches. This is user-reported validation; the assistant inspected the committed source and test files but did not independently execute the test suite.

### C. Implementation review and remaining test-hardening

Source inspection confirms that the production default factory is `get_workspace_dense_index` and receives the supplied workspace root and configured vector dimension. The tests currently inject a fake factory, so they verify the factory call contract but do not exercise the real workspace factory from within the DenseIndexer test itself.

Additional hardening that is useful but not an R1.3-D exit blocker:

1. Add a test that exercises the default `get_workspace_dense_index()` path with the workspace resolver isolated/mocked.
2. Add direct tests for duplicate projected document IDs, projected Evidence/thread mismatches, and non-finite or non-numeric vector values.
3. Consider whether a future indexing coordinator should retry failed derived-index writes. No retry/reconciliation mechanism is introduced here; SQLite remains authoritative.

### D. Boundary confirmation

R1.3-D does not:

- connect DenseIndexer to the active agentic-loop/runtime graph;
- query EvidenceStore;
- embed user queries or perform similarity search;
- resolve DenseSearchHit objects to EvidenceRecords;
- construct RetrievedEvidence;
- perform lexical retrieval, fusion, or reranking.

Those remain outside R1.3. R1.3-E through R1.3-H are complete as recorded in Sections 84.6–84.9; R1.4 is the next retrieval phase.

## 84.5 R1.3-E contract amendment — DenseSearchHit identity and deterministic filters

**Status: IMPLEMENTED — December 4, 2026.**

The original contract gap was that `DenseSearchHit` exposed `document_id`, `score`, and `rank`, while `EvidenceStore.get()` resolves authoritative records by `thread_id` and `evidence_id`. LanceDB rows already retained both identifiers, but the dense search result did not expose `evidence_id`. R1.3-E resolves this gap by returning both identifiers and using `evidence_id` for authoritative EvidenceStore lookup.

### A. Contract amendment

Add `evidence_id` to `DenseSearchHit`:

- `document_id`: identity of the indexed SearchDocument/chunk;
- `evidence_id`: identity of the authoritative EvidenceRecord represented by that document;
- `score`: dense similarity score;
- `rank`: dense result rank.

LanceDB's dense search implementation must copy both identifiers from each returned row into DenseSearchHit. The DenseIndex remains an index-level abstraction: it returns identifiers and ranking metadata, never EvidenceRecord objects.

### B. Resolution boundary

DenseSemanticRetriever uses `thread_id` and `hit.evidence_id` to call `EvidenceStore.get()`. EvidenceStore remains the sole authority for the returned EvidenceRecord. The retriever must verify that a returned record matches the requested evidence identity and must surface a missing record as an explicit index-consistency error; it must not fabricate or silently omit unresolved hits.

### C. R1.3-E behavior boundaries

- Preserve the order, score, and rank returned by DenseIndex.
- Keep SearchDocument/chunk-level results; do not deduplicate multiple hits belonging to one EvidenceRecord. Chunk deduplication remains deferred to R3 as specified in Section 71.10.
- Do not introduce a relevance threshold.
- Use the same workspace-scoped LanceDB factory as DenseIndexer, with the EvidenceStore injected for the corresponding workspace.
- Apply deterministic constraints inside DenseIndex before the result limit: `thread_id` is mandatory; every supplied `resource_refs` value must be present on a SearchDocument (AND/set-containment semantics); and a supplied `tool_name` must match exactly. Empty `resource_refs` means no resource filter. These constraints are forwarded by DenseSemanticRetriever and implemented by LanceDB prefiltering.
- Do not add lexical retrieval, fusion, reranking, retrieval-trigger policy, or runtime graph integration.

### D. Implementation updates

The DenseSearchHit construction in LanceDB and affected fixtures now include `evidence_id`. DenseSemanticRetriever tests cover query embedding, empty search results, authoritative Evidence resolution, ranking/score preservation, filter forwarding, and explicit failures for missing or filter-inconsistent authoritative Evidence. The broader orphan-index consistency matrix was completed in R1.3-G; see Section 84.8.

This amendment resolves the identifier and filter-contract gaps without weakening the EvidenceStore/DenseIndex ownership boundary.

## 84.6 R1.3-E implementation and validation record

**Status: COMPLETE — December 4, 2026.**

The branch contains the DenseSemanticRetriever implementation and focused tests:

- `agents/terminal/retrieval/dense_semantic_retriever.py`
- `agents/terminal/retrieval/test_dense_semantic_retriever.py`
- `agents/terminal/retrieval/test_dense_lancedb_search.py`
- Updated `agents/terminal/retrieval/models.py`
- Updated `agents/terminal/retrieval/contracts.py`
- Updated `agents/terminal/retrieval/dense_lancedb.py`
- Public exports from `agents/terminal/retrieval/__init__.py`

### A. Implemented retrieval flow

The implementation follows this flow:

```
EvidenceRetrievalQuery
        |
        v
EmbeddingProvider.embed_queries([query])
        |
        v
Validate one query vector and its dimension
        |
        v
get_workspace_dense_index(workspace_root)
        |
        v
DenseIndex.search(thread_id, vector, limit, filters)
        |
        v
DenseSearchHit(document_id, evidence_id, score, rank)
        |
        v
EvidenceStore.get(thread_id, evidence_id)
        |
        v
RetrievedEvidence[]
        |
        v
EvidenceRetrievalResult
```

`DenseSemanticRetriever.retrieve()`:

1. validates the thread and query;
2. embeds exactly one query through `EmbeddingProvider.embed_queries()`;
3. validates the returned vector count, dimension, numeric values, and finiteness;
4. constructs the workspace-scoped DenseIndex through the same `get_workspace_dense_index()` factory used by DenseIndexer;
5. forwards the thread, requested limit, resource references, and tool-name constraint to DenseIndex.search();
6. resolves each distinct `evidence_id` through the injected authoritative EvidenceStore;
7. verifies the resolved Evidence identity and re-checks the authoritative record against the requested resource/tool constraints;
8. constructs one RetrievedEvidence per DenseSearchHit, preserving hit order, score, rank, and the `dense` source label;
9. returns EvidenceRetrievalResult, with `total_candidates` equal to the number of dense hits returned.

The EvidenceStore is injected rather than constructed inside the retriever, so the caller must supply the store corresponding to the same workspace as the dense index.

### B. DenseSearchHit identity

`DenseSearchHit` now contains:

- `document_id`: the indexed SearchDocument/chunk identity;
- `evidence_id`: the authoritative EvidenceRecord identity;
- `score`: the dense similarity score;
- `rank`: the rank assigned by DenseIndex.

LanceDB reads both identifiers from its stored row and returns them in each hit. DenseIndex continues to return index-level identifiers and ranking metadata only; it does not return EvidenceRecord objects.

### C. Deterministic filter semantics

The public DenseIndex.search contract now accepts optional `resource_refs` and `tool_name` filters in addition to mandatory `thread_id`.

- **Thread:** exact thread isolation is always applied.
- **Resource references:** when the query supplies multiple references, a SearchDocument must contain **all** of them. This is AND/set-containment semantics, not OR. An empty list applies no resource constraint.
- **Tool name:** when supplied, the indexed document's tool name must equal the requested value.
- **Ordering of operations:** the constraints are combined into the LanceDB filter and applied with `prefilter=True` before `limit`, so the limit applies to eligible candidates rather than unfiltered nearest neighbors.

The resource constraint is expressed using LanceDB's `array_has_all(resource_refs, [...])` predicate. The tool constraint is an exact equality predicate. The retriever independently checks the authoritative EvidenceRecord against these constraints so stale or inconsistent index metadata cannot silently produce an invalid result.

### D. Evidence resolution and chunk-level behavior

- A missing authoritative EvidenceRecord for a returned hit raises `EvidenceIndexConsistencyError`.
- A resolved record whose identity does not match the hit also raises an explicit consistency error.
- A resolved record that no longer satisfies the requested resource/tool constraints raises an explicit consistency error.
- Multiple SearchDocument hits that point to the same EvidenceRecord are preserved as separate RetrievedEvidence results. The retriever caches the EvidenceStore lookup for that evidence identity, but does not deduplicate the chunk-level hits.
- DenseIndex hit order, score, and rank are preserved. No relevance threshold is introduced.
- `total_candidates` counts the returned DenseSearchHit rows, not distinct EvidenceRecord identities.

### E. Test coverage and validation record

The new focused tests cover:

- query embedding and query-vector forwarding;
- workspace-scoped factory invocation;
- forwarding of all deterministic filters;
- preservation of multiple chunk hits and their rank/score;
- empty dense-search results;
- authoritative EvidenceStore resolution;
- explicit failure for missing Evidence;
- explicit failure when authoritative resource/tool metadata does not satisfy the query;
- invalid thread scope rejected before embedding;
- rejection of a query-embedding count mismatch;
- construction of the combined thread/resource/tool LanceDB filter with prefiltering before the limit;
- propagation of `evidence_id` in dense hits.

**Test result:** The user reports that all tests pass after applying the R1.3-E patches. This is user-reported validation. The assistant inspected the branch implementation and test files but did not independently execute the repository test suite.

**Test-hardening resolution:** The original fake-query-chain test remains useful for asserting the generated filter expression, and R1.3-F adds a real LanceDB integration test that exercises resource-reference and tool-name filtering before the result limit. The user confirmed that the R1.3-F tests pass. The earlier real-table filter caveat is therefore closed at the focused test boundary.

### F. R1.3-E boundaries

R1.3-E does not add:

- lexical retrieval, BM25, reciprocal-rank fusion, reranking, or MMR;
- chunk deduplication or result diversity policy;
- automatic retrieval triggers or query rewriting;
- a retrieval context builder or runtime graph integration;
- automatic index repair or orphan-index reconciliation.

The active runtime graph remains unchanged by R1.3-E. R1.3-F, R1.3-G, and R1.3-H are now recorded as complete in Sections 84.7–84.9. Dense indexing and semantic retrieval are still not wired into the active runtime graph; see Section 84.9.



## 84.7 R1.3-F — Thread/Scope Filtering Verification

**Status: COMPLETE — December 4, 2026.**

The focused scope-verification tests cover the isolation boundaries required by the dense retrieval design:

- retrieval results are isolated between different `thread_id` values within a workspace;
- retrieval results are isolated between different workspace roots, even when thread identifiers are the same;
- the real LanceDB implementation applies the combined resource-reference and tool-name constraints before the requested result limit.

The real LanceDB test is important because it verifies the resource/tool filter behavior against a table rather than only asserting a generated query expression through a fake query chain.

**Test result:** The user confirmed that all R1.3-F tests pass. This is user-reported validation; the assistant inspected the committed test source but did not independently execute the test suite.

## 84.8 R1.3-G — Evidence Resolution & Consistency

**Status: COMPLETE — December 4, 2026.**

R1.3-G hardens the boundary between derived dense-index rows and authoritative SQLite EvidenceRecords. The test matrix covers:

- a returned hit whose `evidence_id` does not match the resolved EvidenceRecord;
- EvidenceStore lookup failures propagating as storage errors rather than being misclassified as missing records;
- mixed valid and orphaned hits failing the retrieval operation rather than returning a partial result.

Together with the earlier R1.3-E tests, this preserves the rule that DenseIndex supplies ranked identifiers while EvidenceStore remains authoritative. Missing or inconsistent authoritative records are surfaced explicitly.

**Test result:** The user confirmed that all R1.3-G tests pass. This is user-reported validation; the assistant did not independently execute the test suite.

## 84.9 R1.3-H — Dense Retrieval Pipeline Tests

**Status: COMPLETE — December 4, 2026 (user-reported test validation).**

The final integration-test scope exercises the dense retrieval path across its storage boundaries:

1. Persist authoritative EvidenceRecords in SQLite, index their SearchDocument projections and embeddings into the real workspace-scoped LanceDB index, then retrieve semantically and resolve the returned hits back through SQLite.
2. Simulate a dense-index upsert failure after Evidence has been persisted and verify that the authoritative SQLite EvidenceRecord remains unchanged.

These tests validate the end-to-end relationship between the two stores without merging their ownership responsibilities: SQLite remains authoritative; LanceDB remains a derived search index.

**Test result:** The user confirmed that all R1.3-H tests pass. The assistant did not independently execute the test suite.

**Repository synchronization:** The branch contains `agents/terminal/retrieval/test_dense_retrieval_pipeline.py`. It covers both the complete SQLite → DenseIndexer → LanceDB → DenseSemanticRetriever → SQLite resolution path and preservation of authoritative SQLite Evidence when dense-index upsert fails. The user confirmed that all tests pass; this remains user-reported validation rather than an independently executed test run.

### Runtime integration boundary

R1.3-H does **not** connect DenseIndexer or DenseSemanticRetriever to the active runtime graph.

The current graph's isolated agentic-loop path routes from `task_initializer` to `agentic_loop_decision`, then through capability execution / tool analysis / critic decisions. The graph has no DenseIndexer or DenseSemanticRetriever node and no retrieval call in that active path.

There is an important partial integration already present: successful capability results are retained as authoritative Evidence in the workspace-scoped SQLite EvidenceStore through the shared capability execution operation. However, that retention path does not automatically call DenseIndexer, write vectors to LanceDB, or invoke DenseSemanticRetriever before the next agent decision.

Consequently:

- a whole-agent run can exercise the existing capability-result-to-SQLite-Evidence retention path;
- a whole-agent run does **not** currently exercise dense indexing or semantic retrieval;
- passing R1.3-A through R1.3-H tests validates the retrieval subsystem and its storage boundaries, not end-to-end runtime use of semantic retrieval.

Runtime graph integration, including the policy for when to index and when to retrieve, remains a separate future implementation step. Do not infer that retrieval is active merely because the retriever is exported or because Evidence retention is connected.


## 84.10 Consolidated status, remaining work, and next phase

### Completed retrieval foundation

- **R1.1:** contracts and search representation.
- **R1.2-A/B:** deterministic semantic projection, chunk-aware SearchDocuments, Qwen3 embedding provider, batch/query embedding separation, validation, and real-provider smoke validation.
- **R1.3-A/B:** DenseIndex contract and DenseSearchHit model.
- **R1.3-C:** persistent workspace-scoped LanceDB index, dependency declaration, resolver/factory, thread and workspace isolation.
- **R1.3-D:** DenseIndexer write orchestration.
- **R1.3-E:** DenseSemanticRetriever with authoritative EvidenceStore resolution.
- **R1.3-F:** thread/workspace isolation and real LanceDB resource/tool prefilter tests.
- **R1.3-G:** identity, orphan-hit, and authoritative-store failure consistency tests.
- **R1.3-H:** end-to-end dense indexing/retrieval and index-failure preservation tests.

### Remaining R1 sequence

| Phase | Scope | Status |
|---|---|---|
| **R1.4** | Lexical / BM25 retrieval | **NEXT — design/contract preparation** |
| R1.5 | Dense + lexical candidate fusion using deterministic RRF | Planned |
| R1.6 | Retrieval evaluation: Recall@K, Precision@K, ranking, latency, scope, and failure analysis | Planned |
| R1.7 | Narrow agent-facing retrieval integration boundary | Planned |

R1.7 is the phase that exposes the validated retrieval capability to the Terminal Agent through the public retrieval contract. It is not permission to redesign the existing runtime graph, nor does it settle the final retrieval-trigger policy or implement the Context Builder.

### Separate accepted architectural work

Investigation State / Decision Continuity remains an accepted, separate responsibility with implementation not started. Its minimal vertical slice and sequencing are defined in Section 76. It must remain separate from EvidenceStore and the dense index. Before starting that work, explicitly decide whether it is to be interleaved with the R1.4–R1.7 retrieval sequence or scheduled as a parallel workstream; the existing R1 dependency chain itself still makes R1.4 the next retrieval phase.

### Deferred / non-goal items that remain open

- Dense indexing and semantic retrieval are not automatically invoked by the active runtime graph; integration is scheduled at R1.7.
- Retrieval trigger policy and Context Builder integration remain higher-level work beyond the narrow R1.7 boundary.
- Investigation State / Decision Continuity implementation, including ActionAttempt and InvestigationQuestion lifecycle contracts, bounded decision-context projection, and deterministic budgets/constraints.
- Additional SQLite and agentic-loop Evidence-retention tests not already covered by the dense pipeline tests.
- SearchDocument projection test maintenance where older tests still assume a one-to-one builder result.
- Lazy thread-ID resolution in the standalone runner.
- Compatibility/migration for LanceDB tables created before the current `metadata_json` row schema.
- R2 reranking, R3 diversity/MMR and chunk deduplication, R4 multi-hop retrieval, and R5 retrieval self-improvement.
- The previously deferred output/presentation layer for converting raw internal runtime state into useful user-facing output. This must not be addressed by changing the healthy runtime architecture.

### Runtime integration status

The active agentic-loop execution path already retains successful capability results as authoritative Evidence in SQLite. It does not automatically invoke DenseIndexer, write vectors to LanceDB, or call DenseSemanticRetriever before subsequent decisions. Therefore a whole-agent run validates the current runtime and Evidence-retention path, but not automatic semantic retrieval. Keep this boundary explicit until the R1.7 integration work is implemented and tested.

## 84.11 R1.4 Kickoff — Lexical / BM25 Retrieval

**Status: KICKOFF / DESIGN PREPARATION. Implementation has not started.**

R1.4 adds a lexical candidate generator alongside the completed dense retrieval path. Its purpose is to improve retrieval for exact technical terms—such as filenames, paths, identifiers, symbols, error messages, and distinctive phrases—that may be poorly represented by semantic similarity alone.

### A. Current repository baseline

The current branch was inspected before recording this plan. The relevant existing contracts and models are:

- `LexicalIndex` is already declared in `agents/terminal/retrieval/contracts.py`.
- Its current `upsert()` accepts `SearchDocument` objects.
- Its current `search()` accepts `thread_id`, `query`, and `limit`, and returns `list[RetrievedEvidence]`.
- The current search contract does not accept `resource_refs` or `tool_name`.
- Returning `RetrievedEvidence` directly from the index couples the derived index to authoritative Evidence resolution. This differs from the boundary established by R1.3, where an index returns lightweight ranked hits and a separate retriever resolves authoritative records.
- `SearchDocument` already carries the fields needed to scope lexical candidates: `document_id`, `evidence_id`, `chunk_id`, `text`, `thread_id`, `resource_refs`, `tool_name`, and derived metadata.
- There is not yet a lexical hit model, BM25 index implementation, lexical indexer, or lexical retriever in the inspected retrieval package.

This is the starting point for R1.4, not a claim that the existing contract is already sufficient.

### B. Contract and ownership direction

R1.4 should preserve the same ownership separation established by dense retrieval:

```text
EvidenceStore (authoritative EvidenceRecords)
        |
        | EvidenceRecord
        v
SearchDocumentBuilder
        |
        | SearchDocument projections
        v
LexicalIndexer
        |
        v
LexicalIndex (derived BM25 index)
        |
        | LexicalSearchHit rows only
        v
LexicalRetriever
        |
        | resolve by (thread_id, evidence_id)
        v
EvidenceStore
        |
        v
RetrievedEvidence
```

The intended contract direction is:

1. Introduce a lightweight `LexicalSearchHit` containing the indexed `document_id`, authoritative `evidence_id`, lexical `score`, and one-based `rank`.
2. Keep `LexicalIndex` responsible only for indexing/searching derived `SearchDocument` rows and returning hit metadata. It must not return authoritative `EvidenceRecord` objects or `RetrievedEvidence`.
3. Add a separate lexical retriever that resolves each hit through the injected authoritative EvidenceStore using `(thread_id, evidence_id)`.
4. Preserve the dense retriever's consistency boundary: missing or mismatched authoritative Evidence, or authoritative metadata that no longer satisfies requested filters, must be surfaced explicitly rather than silently accepted.
5. Extend lexical search to support optional `resource_refs` and `tool_name` constraints, matching the dense retrieval filter semantics.

These are the intended design constraints for the R1.4 contract work. Exact names and signatures should be finalized against the current models and tests during R1.4-A.

### C. Scope and behavioral requirements

R1.4 includes:

- a BM25-backed lexical index over the existing `SearchDocument` representation;
- indexing/upsert orchestration from SearchDocuments;
- persistent workspace-scoped index storage;
- mandatory thread isolation within a workspace;
- optional resource-reference and tool-name filtering;
- filter application before the requested result limit;
- lexical score and rank preservation through the retriever;
- authoritative EvidenceStore resolution and consistency checks;
- tests for indexing, updates, scope isolation, filtering, ranking, and storage-failure boundaries.

The following requirements carry forward from R1.3:

- SQLite EvidenceStore remains the authoritative owner of EvidenceRecords. A lexical index is derived and must not become a second Evidence source.
- Workspace identity and thread identity are distinct. The lexical database is workspace-scoped, while every query is isolated by `thread_id`.
- Multiple chunk hits that refer to the same EvidenceRecord remain separate results. Do not deduplicate chunks in R1.4; chunk/result deduplication belongs to the later R3 diversity work.
- Preserve the index's ordering, score, and one-based rank. Do not add an arbitrary relevance threshold.
- Resource-reference filtering retains the established all-supplied-refs (AND/set-containment) semantics; tool-name filtering is exact equality.
- A lexical-index write failure must not mutate, corrupt, or replace authoritative Evidence in SQLite.
- Retrieval remains separate from reasoning and context construction.

### D. Backend and tokenization decisions still to make

SQLite FTS5 is a candidate backend because it provides a local persistent full-text index with BM25 ranking. **It is not yet a locked decision.** Before selecting it, verify that the Python/SQLite runtime used by this project has FTS5 enabled and test the required query/filter behavior. A different backend should be considered only if the runtime or required semantics make FTS5 unsuitable.

Tokenization must be designed for code-oriented retrieval rather than assumed from general prose search. In particular, test behavior for:

- filenames and file paths;
- snake_case and camelCase identifiers;
- class, function, and variable names;
- dotted/module-qualified names;
- error messages and stack-trace fragments;
- punctuation and quoted/special characters in user queries;
- common technical terms and exact multi-token phrases.

Do not assume that a backend's default tokenizer handles underscores, case transitions, paths, or punctuation in the desired way. Choose preprocessing/tokenization based on focused tests and document the resulting behavior. Query input must be safely translated/escaped so ordinary user text cannot accidentally become invalid backend query syntax.

BM25 score direction and public score convention must also be explicit. For example, SQLite FTS5's raw `bm25()` values sort lower-first; if the public retrieval contract uses higher-is-better scores, normalize consistently and test both score meaning and result ordering. Do not silently mix opposite score conventions between dense and lexical results; R1.5 will define fusion based on ranks, but each source's score should remain interpretable.

Resource filtering must be implemented as a reliable pre-limit constraint. Avoid fragile substring matching against serialized JSON. A normalized resource-reference relation or an equivalent queryable representation should be used if required by the chosen backend.

### E. Proposed implementation sequence

| Subphase | Work | Exit condition |
|---|---|---|
| **R1.4-A** | Correct lexical index/retriever contracts and add the lexical hit model. | Index returns lightweight hit rows; authoritative Evidence resolution is a separate responsibility. |
| **R1.4-B** | Specify and test tokenization, query parsing/escaping, and BM25 score convention. | Code-oriented lexical behavior is explicit and covered by focused tests. |
| **R1.4-C** | Implement the persistent workspace-scoped BM25 index and its resolver/factory. | Index can be reopened for the same workspace and remains isolated across workspaces. |
| **R1.4-D** | Implement the LexicalIndexer over SearchDocument projections. | SearchDocuments can be inserted and updated without changing authoritative Evidence. |
| **R1.4-E** | Implement the LexicalRetriever and authoritative EvidenceStore resolution. | Ranked lexical hits become validated RetrievedEvidence results. |
| **R1.4-F** | Verify thread, workspace, resource-reference, and tool-name filtering. | All constraints are applied before limit and pass isolation tests. |
| **R1.4-G** | Add end-to-end pipeline and regression tests. | The lexical path is validated across indexing, search, Evidence resolution, and failure boundaries. |

The first implementation task should be R1.4-A. Backend selection and tokenization should be finalized in their own steps rather than being entangled with the initial contract correction.

### F. Explicit non-goals

R1.4 does not include:

- reciprocal-rank fusion or candidate merging (R1.5);
- score-based fusion between dense and lexical sources;
- LLM-based retrieval routing or query rewriting;
- reranking, MMR, diversity policy, or chunk deduplication;
- multi-hop retrieval;
- automatic retrieval triggers or Context Builder integration;
- active runtime graph changes;
- final agent-facing integration, which remains R1.7.

The active runtime graph must remain unchanged throughout R1.4. Successful capability execution continues to retain authoritative Evidence through the existing SQLite path; this does not imply that lexical indexing or lexical retrieval is automatically invoked during a whole-agent run.

### G. Validation and decision log

No R1.4 implementation or test result is claimed by this kickoff record. Each subphase should record the actual files changed, test commands/results, and any deviations from the proposed contracts. Backend selection (including FTS5 availability), tokenizer behavior, and exact public score convention remain open until verified in the implementation environment.



## 84.12 R1.4-A Status and R1.4-B Design — Tokenization, Query Safety, and Score Semantics

### A. R1.4-A repository status

The current branch contains the R1.4-A contract changes:

- `LexicalSearchHit` is defined in `agents/terminal/retrieval/models.py` with `document_id`, `evidence_id`, `score`, and one-based `rank`.
- `LexicalIndex.upsert` accepts `SearchDocument` objects.
- `LexicalIndex.search` accepts `thread_id`, `query`, `limit`, optional `resource_refs`, and optional `tool_name`, and returns `list[LexicalSearchHit]`.
- `LexicalSearchHit` is exported from the retrieval package.

**Validation is not yet complete.** In `agents/terminal/retrieval/test_lexical_contracts.py`, the assertion for the optional `tool_name` annotation currently uses identity comparison:

```python
assert hints["tool_name"] is str | None
```

It must use equality, consistent with the adjacent `resource_refs` assertion:

```python
assert hints["tool_name"] == str | None
```

The implementation annotation itself is correct. Until the test assertion is corrected and the focused test file passes, R1.4-A is recorded as implemented but not fully validated. The branch also has two unused imports in `contracts.py` (`ast.List` and `RetrievedEvidence`) that should be removed as cleanup; they do not change the contract.

### B. R1.4-B scope

R1.4-B is a specification-and-focused-tests phase. It must settle three connected behaviors before R1.4-C chooses and implements the persistent BM25 backend:
1. How searchable document text and user queries are normalized/tokenized for code-oriented retrieval.
2. How user query text is translated safely into backend query syntax, including punctuation and quoted/special characters.
3. What score direction the public lexical retrieval contract exposes and how backend-native scores are normalized.

R1.4-B must not implement the persistent index, LexicalIndexer, LexicalRetriever, EvidenceStore resolution, RRF, runtime integration, or retrieval triggering. Those remain later R1.4 phases or explicit non-goals.

### C. Repository facts relevant to backend selection

The existing authoritative store is implemented in `agents/terminal/evidence/sqlite_store.py` using Python's standard-library `sqlite3`. It creates a workspace-scoped SQLite database, uses parameterized SQL for values, and stores authoritative EvidenceRecords separately from derived retrieval indexes.
The repository's `requirements.txt` does not declare a separate SQLite driver or an FTS5 package. That does **not** establish whether the actual Python/SQLite runtime has FTS5 enabled. FTS5 availability must be checked in the exact Python interpreter/environment used by the project, for example by attempting to create a temporary FTS5 virtual table and recording `sqlite3.sqlite_version` and the result. Do not infer FTS5 support from the Python version or from the presence of `sqlite3`.

SQLite FTS5 remains a candidate, not a locked backend. If FTS5 is available, verify its tokenizer and query semantics against the tests below before committing to it. If it is unavailable, assess a viable local BM25 implementation without changing the EvidenceStore authority boundary.

### D. Code-oriented tokenization test specification

The tests should describe observable retrieval behavior, not merely assert an internal tokenizer's token list. Build a small deterministic corpus and queries that establish whether relevant documents are retrievable and correctly ranked.

The minimum corpus/query cases are:

| Category | Representative content/query | Behavior to establish |
|---|---|---|
| File names and paths | `runtime_critic_result_node.py`, `agents/terminal/retrieval/` | Filename and path components remain searchable; path punctuation does not make the query invalid. |
| snake_case | `update_remaining_tasks` | Exact identifier and component terms can be found. |
| camelCase / PascalCase | `TaskPlanManager`, `updateRemainingTasks` | Case transitions are handled consistently; whole identifier and useful subterms are discoverable. |
| Dotted names | `agents.terminal.evidence.sqlite_store`, `EvidenceStore.get` | Module/member components remain searchable without requiring users to reproduce punctuation exactly. |
| Error text | `EvidenceIndexConsistencyError: missing authoritative record` | Error class names and meaningful message terms are retrievable. |
| Punctuation / symbols | `C:\\workspace\\src\\file.py`, `foo::bar()`, `--flag=value` | Ordinary punctuation-heavy input is safe and does not accidentally become query operators or malformed syntax. |
| Quoted phrases | `"authoritative EvidenceRecord"` | Phrase intent is either supported explicitly or treated literally under a documented policy. |
| Technical terms | repeated common words plus rare identifiers | Ranking favors more discriminative matches while retaining useful matches for common technical vocabulary. |

The exact normalization strategy is still open. Do not assume the backend's default tokenizer handles underscores, camel-case boundaries, dots, slashes, backslashes, colons, or Unicode as desired. Compare candidate approaches using the same corpus. If normalization expands identifiers into component terms, preserve the ability to search the intact identifier as well; avoid a transformation that makes exact identifier queries impossible.

Document normalization and query normalization must be compatible. The implementation must apply the same relevant token-boundary rules to both sides. Keep the original `SearchDocument.text` unchanged as the derived source representation; any normalized/index-specific text should remain an index projection rather than mutating EvidenceRecord or SearchDocument authority.

### E. Query parsing and safety contract

Treat the user's query as data, not as trusted backend query-language syntax.

The R1.4-B tests must establish:

- ordinary unquoted text is accepted, including punctuation-heavy code terms;
- malformed quotes, unmatched parentheses, operator-looking words, wildcard characters, and backend-specific syntax cannot cause an uncaught parser error;
- a user cannot broaden or alter the query by injecting backend operators;
- any supported phrase syntax is explicit and documented; otherwise quoted text is handled literally;
- empty/whitespace-only queries are rejected or return an explicitly documented empty result, consistently with the retrieval API's validation policy;
- backend values are bound/escaped through the backend's safe interface rather than interpolated into SQL or FTS expressions.

For SQLite specifically, parameterized SQL protects SQL values, but it does not by itself make an FTS5 MATCH expression literal: the MATCH value has its own query grammar. The implementation must therefore use a deliberate query encoder/parser or a documented literal-token strategy, and tests must include syntax characters that would otherwise be interpreted by FTS5.

Do not silently strip meaningful code punctuation before query construction. Normalization should preserve the searchable identity of code symbols while preventing user input from becoming executable query syntax.

### F. BM25 score convention

Adopt **higher-is-better** as the public score convention for `LexicalSearchHit.score`.

This is consistent with the dense retrieval adapter, which exposes cosine similarity as `1.0 - distance`, and avoids making callers remember that a lexical backend may use the opposite ordering. The lexical index must return results ordered best-first, with one-based ranks matching that order.

If SQLite FTS5 is selected, its raw `bm25()` values use lower-is-better ordering. The adapter must normalize the value (for example, by negating the raw score) before exposing it through `LexicalSearchHit.score`. Preserve the normalized score's numeric meaning and test that a more relevant match receives a higher public score. Do not apply arbitrary min-max normalization across a query's result set unless a later measured requirement justifies it.

Dense and lexical scores are not assumed to be directly comparable. R1.5 fusion is rank-based reciprocal-rank fusion; it must not rely on comparing raw dense and lexical score magnitudes. Keep the lexical score interpretable within its own retrieval source.

### G. R1.4-B focused exit criteria

R1.4-B is complete only when:

1. The chosen tokenizer/normalization behavior is documented and covered by deterministic code-oriented retrieval tests.
2. Query parsing/escaping safely handles punctuation, quotes, malformed syntax, and operator-looking input without uncaught backend errors or query broadening.
3. Public lexical scores are higher-is-better, ordered best-first, and ranks are one-based and consistent with the order.
4. The actual runtime's FTS5 availability is recorded if FTS5 remains the selected candidate; if unavailable, the alternative backend decision and rationale are recorded.
5. The tests demonstrate the intended behavior against the selected backend rather than only testing helper functions in isolation.

No BM25 backend implementation, lexical indexing pipeline, retrieval integration, or RRF work is claimed by this section. R1.4-C remains the next implementation phase after R1.4-B's decisions are validated.


## 84.13 R1.4-A Completion and R1.4-B Implementation Status

This section supersedes the validation-pending statements in Section 84.12. Section 84.12 is retained as the design snapshot recorded before the local implementation and validation.

### A. Branch verification

The branch `domain-expansion/knowledge-and-self-improvement-design` is two commits ahead of the previous report update commit `70edd802d53bab3eb855c46f60ec67bc147c2714`, with no commits behind that baseline. The two-commit comparison shows these source/test changes:

| File | Change | Verified contents |
|---|---|---|
| `agents/terminal/retrieval/lexical_text.py` | Added | Code-oriented lexical normalization and FTS5 query encoding |
| `agents/terminal/retrieval/test_lexical_text.py` | Added | Focused normalization, query-safety, and in-memory FTS5 behavior tests |
| `agents/terminal/retrieval/test_lexical_contracts.py` | Modified | Corrected the optional `tool_name` annotation assertion from identity comparison to equality |

The current branch file contents were inspected. The report update does not change implementation files.

### B. R1.4-A status — complete

The lightweight lexical contract is present:

- `LexicalSearchHit` carries `document_id`, `evidence_id`, `score`, and one-based `rank`.
- `LexicalIndex.upsert` accepts `SearchDocument` objects.
- `LexicalIndex.search` accepts thread scope, query, limit, and optional resource/tool filters, and returns lightweight `LexicalSearchHit` objects.
- `LexicalSearchHit` is exported from the retrieval package.
- The incorrect `tool_name` annotation assertion identified in Section 84.12 has been corrected in the latest branch change.

The user reports that the corrected lexical contract test passes. The assistant inspected the repository changes but did not independently execute pytest.

### C. R1.4-B implementation — present; tests user-reported passing

The branch adds `agents/terminal/retrieval/lexical_text.py` with two public helpers:

- `normalize_lexical_text(text)`: produces a derived, FTS5-friendly representation. It extracts alphanumeric identifier segments, case-folds them, splits common code separators and camel-case/acronym boundaries, and adds a compact identifier token for structured identifiers.
- `build_fts5_query(query)`: applies the same normalization to query text, quotes each normalized token, and joins terms with FTS5 `OR`. User-supplied punctuation and query syntax are not copied into the MATCH expression. Empty or punctuation-only input produces an empty query.

The original `SearchDocument.text` is not modified. The normalization function produces a separate index-oriented string, preserving the source representation for other retrieval paths.

The selected FTS5 tokenizer in the focused fixture is `unicode61`. The user previously confirmed SQLite 3.43.1 with FTS5 available in the project interpreter. The new tests create an in-memory FTS5 virtual table and exercise actual MATCH behavior rather than testing only helper output.

The added test coverage includes:

- snake_case, camelCase/PascalCase, dotted module names, and Windows-style paths;
- retrieval by identifier components;
- error-class names combined with meaningful error-message terms;
- quoted input, punctuation-heavy terms, unmatched quotes/parentheses, wildcard characters, and operator-looking words;
- empty and punctuation-only queries;
- confirmation that normalized query terms are quoted in the generated MATCH expression.

The user reports that both commands pass:

```bash
pytest agents/terminal/retrieval/test_lexical_text.py -q
pytest agents/terminal/retrieval/test_lexical_contracts.py -q
```

These results are recorded as **user-reported**; they were not independently executed during this repository review.

### D. Decisions established by R1.4-B

| Concern | Decision |
|---|---|
| Backend candidate | SQLite FTS5; FTS5 availability confirmed in the user's SQLite 3.43.1 environment |
| FTS5 tokenizer in focused tests | `unicode61` |
| Identifier normalization | Retain searchable components and add a compact token for structured identifiers |
| Query normalization | Use the same normalization rules as indexed text |
| Query syntax | Treat user input as data; quote normalized terms and join them with OR |
| Phrase behavior | Quotation marks in input are treated as delimiters; they do not request phrase search |
| Empty/punctuation-only query | Encode as an empty string; the focused fixture returns no hits |
| Original SearchDocument | Remains unchanged; normalized text is a derived lexical representation |
| Public lexical score convention | Higher-is-better; results are intended to be best-first with one-based ranks |

The OR query semantics deliberately favor recall. The compact identifier token supports lookup by a complete normalized identifier while the component tokens allow retrieval when users search for only part of a symbol.

### E. Scope boundary and remaining validation

R1.4-B establishes normalization and query-encoding behavior. It does **not** implement the persistent BM25 index, indexer, retriever, EvidenceStore resolution, scope/filter enforcement, RRF, or runtime integration.

The higher-is-better score convention is now a design decision, but the actual FTS5 `bm25()` conversion, score ordering, and rank assignment cannot be validated until the index implementation exists. SQLite FTS5's native BM25 ordering is lower-is-better; R1.4-C must normalize that convention before exposing `LexicalSearchHit.score`. R1.4-C must add backend-level tests proving that more relevant results receive higher public scores and that ranks match best-first order.

The focused tests establish that the normalizer and query encoder work with the selected FTS5 tokenizer for the covered examples. They do not yet establish corpus-level ranking quality, exact identifier weighting, or behavior under a persistent workspace-scoped index. Those remain implementation/evaluation concerns rather than reasons to expand R1.4-B.

### F. Current phase status and next step

- **R1.4-A:** complete; contract correction and test assertion fix are present.
- **R1.4-B:** normalization/query-encoding implementation and focused FTS5 tests are present; test success is user-reported. Higher-is-better score convention is decided; backend score conversion remains for R1.4-C.
- **R1.4-C:** next — implement the persistent workspace-scoped SQLite FTS5/BM25 index and resolver/factory.

The active runtime graph remains unchanged. Lexical indexing and retrieval are not automatically invoked by whole-agent execution. R1.7 remains the planned narrow integration boundary.


## 84.14 R1.4-C Implementation Review and Completion

This section records the R1.4-C implementation review and supersedes the R1.4-C “next” status in Section 84.13. The review is limited to the lexical-index boundary; it does not claim that lexical indexing is wired into the active runtime graph.

### A. R1.4-C decision

R1.4-C selected a persistent, workspace-scoped SQLite FTS5 index using the standard-library `sqlite3` interface. This is the correct decision for the current architecture:

- SQLite FTS5 is available in the project interpreter (the user previously confirmed SQLite 3.43.1 with FTS5 support).
- It provides a local persistent full-text index and BM25 ranking without introducing another database service or a separate SQLite driver.
- It keeps lexical retrieval physically separate from the authoritative EvidenceStore and from the LanceDB dense index.
- It allows the same workspace identity convention to be used for the lexical database while retaining thread-level filtering inside the index.

The implementation uses a separate `lexical.sqlite3` file under the existing CASO user-data workspace directory. It does not add lexical tables to `evidence.sqlite3`, and it does not store vectors or alter EvidenceRecord.

### B. Implementation verified in the branch

The following repository files were inspected:

| File | Verified implementation |
|---|---|
| `agents/terminal/retrieval/lexical_sqlite.py` | Persistent SQLite FTS5 adapter, workspace path resolver, factory, upsert/search operations, BM25 score mapping, and input validation |
| `agents/terminal/retrieval/lexical_text.py` | Shared document/query normalization and FTS5 query encoding established in R1.4-B |
| `agents/terminal/retrieval/models.py` | Lightweight `LexicalSearchHit` result model and derived `SearchDocument` model |
| `agents/terminal/retrieval/contracts.py` | Provider-agnostic `LexicalIndex` protocol |
| `agents/terminal/retrieval/__init__.py` | Public exports for the lexical index implementation and factory |
| `agents/terminal/evidence/sqlite_store.py` | Existing authoritative EvidenceStore and workspace identity convention |
| `agents/terminal/retrieval/search_document.py` | Deterministic SearchDocument identity includes thread, evidence, and chunk identity |

The concrete implementation decisions are:

1. **Separate derived store:** `SQLiteFTS5LexicalIndex` writes only to the workspace's `lexical.sqlite3`. SQLite EvidenceStore remains authoritative for EvidenceRecords.
2. **Workspace identity:** `resolve_workspace_lexical_db_path` resolves an existing workspace directory, applies the same normalized-path SHA-256 workspace key convention as EvidenceStore, and places the database at `terminal-agent/workspaces/<workspace-key>/lexical.sqlite3`.
3. **FTS schema:** the `lexical_documents` FTS5 virtual table stores normalized text plus unindexed document/evidence/thread/tool identifiers and uses the `unicode61` tokenizer.
4. **Resource filtering:** resource references are stored in a separate relational table keyed by document and reference. The search query enforces all requested references through a count-of-distinct-matches predicate.
5. **Thread/tool filtering:** thread scope is mandatory; tool filtering is exact when supplied. These predicates and the resource predicate are part of the SQL query before `LIMIT` is applied.
6. **Replacement semantics:** upsert deletes the previous FTS row and resource rows for each document identifier, then inserts the replacement within one SQLite transaction. Duplicate document identifiers in a single upsert batch are rejected.
7. **Ranking semantics:** FTS5 `bm25()` is ordered ascending (lower native values are better). The adapter exposes the negated value so `LexicalSearchHit.score` follows the public higher-is-better convention. Returned ranks are one-based and follow the SQL best-first ordering; row ID provides deterministic tie ordering.
8. **Async boundary:** database work is dispatched through `asyncio.to_thread`; connections use a timeout, busy timeout, and WAL mode.
9. **Error boundary:** SQLite failures are surfaced as `LexicalIndexError`; FTS5 initialization failures are identified at connection/schema initialization.
10. **Scope boundary:** the adapter does not build SearchDocuments, access EvidenceStore, resolve EvidenceRecords, perform RRF, or invoke runtime retrieval orchestration.

The deterministic SearchDocument builder includes `thread_id`, `evidence_id`, and `chunk_id` in its document identity. This makes document-level replacement compatible with the current builder's identity convention while keeping thread filtering explicit at query time.

### C. R1.4-C test coverage and validation status

The R1.4-C focused test module is `agents/terminal/retrieval/test_lexical_sqlite.py`. Its intended coverage includes:

- persistence across separate index instances;
- replacing an existing document rather than retaining stale indexed content;
- thread isolation;
- resource and tool filtering before the result limit;
- requiring every requested resource reference;
- higher-is-better public BM25 scores and rank/order consistency;
- empty and punctuation-only queries;
- duplicate document-ID rejection and invalid search arguments;
- deterministic workspace database paths and factory construction.

The user confirms that the corrected local test suite now passes. This is recorded as **user-reported validation**; pytest was not independently executed as part of this repository review. The implementation and its surrounding contracts were inspected in the target branch.

### D. R1.4-C scope and non-goals

R1.4-C completes the persistent lexical index adapter and its storage/query contracts. It does not complete the full lexical retrieval pipeline.

The following remain outside R1.4-C:

- a lexical indexing orchestrator that projects authoritative EvidenceRecords into SearchDocuments and writes them to this index;
- a lexical retriever that resolves returned evidence identifiers against EvidenceStore and produces the public retrieved-evidence result;
- dense/lexical candidate fusion (R1.5);
- retrieval evaluation and corpus-level tuning (R1.6);
- automatic indexing/retrieval invocation from the active runtime graph;
- runtime retrieval triggering, context construction, reranking, diversity, or deduplication.

The active runtime graph remains unchanged. The EvidenceStore is still the authority; the lexical index is a derived workspace-scoped search representation. The R1.7 narrow integration boundary remains the planned point for introducing retrieval into runtime orchestration.

### E. R1.4 status and next step

- **R1.4-A:** complete — lexical result model and provider-agnostic index protocol.
- **R1.4-B:** complete — code-oriented normalization, FTS5 query encoding, query-safety behavior, and higher-is-better score convention.
- **R1.4-C:** complete — persistent workspace-scoped SQLite FTS5/BM25 index, resolver/factory, replacement semantics, filtering, and score/rank mapping.
- **R1.4-D:** specified in Section 84.11; next — implement the LexicalIndexer over the existing SearchDocument representation and persistent LexicalIndex.
- **R1.4-E:** specified in Section 84.11; implement the LexicalRetriever that resolves lexical hits through the authoritative EvidenceStore and returns validated RetrievedEvidence results.
- **R1.4-F:** specified in Section 84.11; verify combined thread/workspace/resource/tool isolation and pre-limit filtering. R1.4-C implements the backend mechanisms, but the formal verification gate remains open until its coverage is explicitly established.
- **R1.4-G:** specified in Section 84.11; add end-to-end indexing → lexical search → authoritative Evidence resolution and failure-boundary regression tests.
- **R1.5:** follows completion of R1.4-G — dense/lexical candidate fusion using rank-based reciprocal-rank fusion.

No runtime architecture change is required for R1.4-C. The next work should build on the existing `LexicalIndex` contract rather than expanding the SQLite adapter into an EvidenceStore client or runtime orchestrator.

## 84.15 Current R1 Roadmap Reconciliation and Next Work Order

**Status:** Current authoritative roadmap snapshot — December 7, 2026.

This section reconciles the R1.4-C completion record with the original R1.4 scope and the formal subphase sequence in Section 84.11. It supersedes the earlier shorthand in Section 84.14 that described R1.5 as the immediate next implementation phase.

### A. What R1.4-C completed — and what it did not

R1.4-C completed the persistent workspace-scoped SQLite FTS5/BM25 **index adapter**. It established the storage, upsert, query, filtering, and score/rank behavior of the `LexicalIndex` boundary.

That is not the same as completing R1.4 lexical retrieval. The adapter accepts derived `SearchDocument` rows and returns lightweight `LexicalSearchHit` identifiers/ranking metadata. It does not itself:

- orchestrate the projection/indexing of retained Evidence into the lexical index;
- resolve lexical hits against the authoritative EvidenceStore;
- construct validated `RetrievedEvidence` / `EvidenceRetrievalResult` outputs;
- establish the complete end-to-end lexical pipeline.

Therefore, **R1.4 as a whole is still in progress**. The R1.4 exit condition remains the one defined in the roadmap: exact and lexical-heavy Terminal Agent queries can retrieve relevant authoritative Evidence reliably.

### B. Correct R1.4 work order

The subphase sequence already defined in Section 84.11 is the governing implementation plan. The remaining work is not a new architecture phase; it is the completion of the planned R1.4-D through R1.4-G steps.

| Subphase | Status | Responsibility / completion gate |
|---|---|---|
| **R1.4-A — Lexical contracts** | **Complete** | Lightweight `LexicalSearchHit` and provider-agnostic `LexicalIndex` contract; index hits remain separate from authoritative Evidence resolution. |
| **R1.4-B — Lexical text/query behavior** | **Complete** | Code-oriented normalization, safe FTS5 query encoding, documented OR semantics, and higher-is-better public score convention. |
| **R1.4-C — Persistent lexical index** | **Complete** | Workspace-scoped SQLite FTS5/BM25 adapter, resolver/factory, transactional replacement, query filters, and public score/rank mapping. |
| **R1.4-D — LexicalIndexer** | **Complete** | `LexicalIndexer` projects supplied authoritative EvidenceRecords through the existing `SearchDocumentBuilder`, validates projection identity/scope and duplicate document IDs, then upserts the derived documents through `LexicalIndex`. It does not access or mutate EvidenceStore. Focused tests are reported passing by the user. See Section 84.16. |
| **R1.4-E — LexicalRetriever** | **Complete** | `LexicalRetriever` queries the LexicalIndex, resolves each hit through the injected EvidenceStore using `(thread_id, evidence_id)`, validates evidence identity and authoritative resource/tool filters, and returns `RetrievedEvidence` while preserving chunk hits, lexical rank, score, and order. Focused tests are reported passing by the user. See Section 84.16. |
| **R1.4-F — Scope/filter verification** | **Next** | Verify thread and workspace isolation plus all-requested-resource (AND) and exact-tool filtering before limit. R1.4-C already implements the backend mechanisms; avoid duplicating implementation. Confirm combined behavior and explicit workspace-isolation coverage at the lexical path boundary. |
| **R1.4-G — Pipeline/regression tests** | **Pending** | Validate indexing → lexical search → authoritative Evidence resolution, including persistence, updates, missing/stale Evidence consistency failures, and the guarantee that index failures do not mutate authoritative Evidence. |

### C. Immediate implementation target — R1.4-F

R1.4-D and R1.4-E are complete. The next work is verification, not another retrieval abstraction:

1. Verify that lexical index data is isolated by workspace identity, including separate workspace roots.
2. Verify mandatory `thread_id` isolation within a workspace.
3. Verify that every requested `resource_ref` is required (AND semantics), not merely any one of them.
4. Verify exact `tool_name` filtering.
5. Verify scope and filter predicates are applied before `LIMIT`, so out-of-scope or nonmatching rows cannot crowd out valid candidates.
6. Exercise these constraints through the lexical path boundary where appropriate, while keeping the SQLite adapter as the owner of index-level filtering and `LexicalRetriever` as the authoritative Evidence validation boundary.
7. Add or adjust focused tests for missing/stale authoritative Evidence and workspace/thread separation only where the current test suite does not already establish those guarantees.

Do not add RRF, chunk deduplication, retrieval triggering, or runtime-graph integration as part of R1.4-F. The active runtime retention path remains separate; runtime retrieval integration remains R1.7.

### D. What follows R1.4

The correct dependency order is:

```text
R1.4-D LexicalIndexer
        ↓
R1.4-E LexicalRetriever
        ↓
R1.4-F Scope/filter verification
        ↓
R1.4-G End-to-end pipeline/regression tests
        ↓
R1.4 exit condition demonstrated
        ↓
R1.5 Dense + lexical Candidate Fusion (RRF)
        ↓
R1.6 Retrieval Evaluation & Failure Analysis
        ↓
R1.7 Narrow retrieval integration boundary
```

R1.5 should begin only when both dense and lexical candidate generators can produce validated, thread/workspace-scoped candidates and the R1.4-G pipeline gate passes. RRF then merges candidates by rank; it must not compare raw dense and lexical score magnitudes.

R1.6 measures the fused baseline before any R2 reranking is considered. R1.7 exposes the validated retrieval capability through the narrow agent-facing contract; it does not, by itself, define the final retrieval trigger policy or implement the Context Builder.

### E. Historical roadmap snapshots

Earlier sections such as the initial P3-2 retrieval roadmap and the pre-implementation R1 status tables are retained as historical design snapshots. They are not additional work orders and must not override the current subphase sequence in Section 84.11 or this status reconciliation.

The accepted Investigation State / Decision Continuity architecture remains a separate workstream whose implementation has not started. This reconciliation does not silently move it into R1.4 or change its accepted domain boundaries.

The active runtime graph and the deferred output/presentation layer remain unchanged by this roadmap correction.


## 84.16 R1.4-D and R1.4-E Implementation Review and Completion

**Status:** R1.4-D and R1.4-E implementation review — December 7, 2026.

This section records the completion of the lexical indexing orchestrator and the Evidence-resolving lexical retriever. It updates the work order in Section 84.15; it does not change the overall R1.4 exit condition or introduce runtime integration.

### A. R1.4-D — LexicalIndexer

The branch contains `agents/terminal/retrieval/lexical_retriever/lexical_indexer.py`.

The implementation:

1. Accepts supplied authoritative `EvidenceRecord` objects and a `thread_id` / `workspace_root` scope.
2. Uses the injected `SearchDocumentBuilder` to create derived `SearchDocument` projections.
3. Validates returned document types, evidence identity, thread identity, and duplicate document IDs.
4. Uses the workspace-scoped `LexicalIndex` factory and performs a batch upsert.
5. Returns an indexing summary with evidence and document counts.
6. Leaves EvidenceStore ownership unchanged; it does not query or mutate authoritative Evidence, generate embeddings, retrieve results, or decide when indexing runs.

The focused LexicalIndexer tests were reported passing by the user. This is recorded as **user-reported validation**; this review inspected the branch source but did not independently execute pytest.

### B. R1.4-E — LexicalRetriever

The branch contains `agents/terminal/retrieval/lexical_retriever/lexical_retriever.py`.

The implementation:

1. Validates the retrieval query and non-empty thread scope before constructing the lexical index.
2. Forwards the query, limit, resource references, and tool filter to `LexicalIndex.search`.
3. Resolves each `LexicalSearchHit` through the injected authoritative `EvidenceStore.get(thread_id, evidence_id)`.
4. Raises the shared `EvidenceIndexConsistencyError` when an index hit cannot be reconciled with authoritative Evidence or when authoritative resource/tool metadata does not satisfy the requested filters.
5. Caches resolved EvidenceRecords within one retrieval call so multiple chunk hits for one evidence record do not cause repeated store reads.
6. Preserves each chunk hit as a separate `RetrievedEvidence`, including its lexical score, rank, and order. Chunk deduplication remains deferred to the later retrieval/fusion work.
7. Returns `EvidenceRetrievalResult` with the original query and candidate count.
8. Keeps EvidenceStore failures unwrapped and does not perform RRF, indexing, chunk deduplication, or runtime retrieval orchestration.

The shared retrieval error definitions are in `agents/terminal/retrieval/error.py`. `LexicalRetrieverError` derives from `RetrievalError`; `EvidenceIndexConsistencyError` is a separate shared consistency boundary.

### C. R1.4-E focused test coverage

The branch contains `agents/terminal/retrieval/lexical_retriever/test_lexical_retriever.py`. The tests cover:

- successful lexical-hit resolution and forwarding of deterministic filters;
- preserving multiple chunk hits while resolving the same authoritative EvidenceRecord once;
- empty lexical results;
- missing authoritative Evidence and mismatched evidence identity;
- authoritative resource-reference and tool-name filter mismatches;
- propagation of EvidenceStore failures;
- invalid hit types;
- rejecting an invalid thread ID before index creation;
- the shared retrieval-error inheritance boundary.

The user reports that **all tests pass**. This is recorded as **user-reported validation**. The repository review inspected the implementation and test source but did not independently run the test suite or verify a CI run.

### D. Review notes and boundaries

Two non-blocking cleanup items were observed during review:

- `agents/terminal/retrieval/__init__.py` imports `DenseSemanticRetrieverError` and `EvidenceIndexConsistencyError` through the dense retriever module and then imports the same names from the shared `retrieval.error` module. The duplicate import can be removed in a cleanup pass.
- `agents/terminal/retrieval/lexical_retriever/lexical_indexer.py` retains a `pyright: ignore[reportUnreachable]` suppression on the evidence-list type check. It can be removed if the project type checker confirms it is unnecessary.

These are cleanup observations, not blockers for the R1.4-D/E behavior or the next verification stage.

R1.4-D/E do not add automatic indexing or retrieval to the active runtime graph. **The runtime graph remains unchanged**, RRF remains R1.5, and the narrow runtime integration boundary remains R1.7.

### E. Updated R1.4 work order

- **R1.4-A:** complete — lexical contracts.
- **R1.4-B:** complete — lexical normalization and query encoding.
- **R1.4-C:** complete — persistent SQLite FTS5/BM25 index.
- **R1.4-D:** complete — LexicalIndexer.
- **R1.4-E:** complete — LexicalRetriever and authoritative Evidence resolution.
- **R1.4-F:** complete — scope/filter verification, including workspace/thread isolation and pre-limit filtering; user reports all focused and retrieval tests pass.
- **R1.4-G:** waived — end-to-end indexing → lexical search → authoritative Evidence resolution and regression tests were a verification-only phase; they were not run as a separate gate and are not marked passed.
- **R1.5:** next — proceed with RRF under the explicit R1.4-G waiver; preserve the end-to-end validation gap as a known risk.


## 84.17 R1.4-F Completion and R1.4-G Waiver

**Status:** R1.4-F complete; R1.4-G explicitly waived — December 7, 2026.

This section is the current completion record and supersedes the R1.4-F/R1.4-G next-step statements in the earlier roadmap snapshots, including Sections 84.15 and 84.16.

### A. R1.4-F — Scope/filter verification complete

The user confirms that **all tests pass** after the R1.4-F workspace-isolation verification work. This is recorded as **user-reported validation**; the repository reviewer did not independently execute pytest or verify a CI run.

The verification review established the following coverage:

- **Workspace isolation:** separate workspace roots resolve to separate lexical database paths; an explicit test was added to exercise data isolation across those workspaces.
- **Thread isolation:** lexical search is constrained to the requested thread.
- **Resource filtering:** all requested resource references must match (AND/set-containment semantics).
- **Tool filtering:** supplied tool names are matched exactly.
- **Filter-before-limit behavior:** scope and metadata predicates are applied before the SQL result limit.
- **Authoritative filter validation:** LexicalRetriever checks resolved Evidence metadata against requested filters and reports consistency failures rather than returning mismatched evidence.

The SQLite query implementation did not require a behavior change for this phase; the outstanding gap identified in review was explicit cross-workspace data-isolation coverage. The user reports the resulting tests pass.

### B. R1.4-G — End-to-end/regression test phase waived

R1.4-G was defined as a **test-only verification phase**, not as a new production implementation component. Its proposed coverage was:

- end-to-end LexicalIndexer → SQLite FTS5 search → LexicalRetriever → authoritative EvidenceStore resolution;
- persistence and update behavior across the complete path;
- missing/stale authoritative Evidence consistency failures;
- regression protection for the boundary that derived-index failures do not mutate authoritative Evidence.

The user elected to skip this separate testing phase. Therefore:

- R1.4-G is marked **waived/skipped**, not complete or passed.
- No claim is made that the complete end-to-end lexical pipeline was independently validated by this gate.
- The individually implemented R1.4 components and their focused tests remain the basis for proceeding.
- The missing end-to-end regression coverage is retained as a **known validation risk** for subsequent work.

This waiver changes the work order; it does not change the underlying architecture or retroactively satisfy the original R1.4-G test criteria.

### C. Updated roadmap and next step

- **R1.4-A through R1.4-F:** complete.
- **R1.4-G:** waived by explicit project decision; end-to-end regression validation remains unverified.
- **R1.5:** next — implement dense/lexical candidate fusion using rank-based Reciprocal Rank Fusion (RRF). Do not compare raw dense and lexical score magnitudes.
- **R1.6:** retrieval evaluation remains planned; establish a reproducible quality baseline before reranking.
- **R1.7:** narrow runtime retrieval integration boundary remains planned.

The R1.4-G waiver does **not** authorize runtime-graph integration, retrieval-trigger policy, Context Builder implementation, reranking, or chunk deduplication ahead of their planned phases. The active runtime graph remains unchanged.


## 84.18 R1.5-A Evidence-Level Reciprocal Rank Fusion — Implementation Review

**Status:** R1.5-A implementation present; focused tests reported passing by the user — December 8, 2026.

This section records the implementation review of the first R1.5 subphase. It supersedes the earlier statements in Sections 0 and 84.17 that describe R1.5 as wholly pending. It does not claim that the hybrid retrieval pipeline, public package integration, or end-to-end retrieval evaluation is complete.

### A. Branch artifacts inspected

The target branch contains:

- `agents/terminal/retrieval/reciprocal_rank_fusion.py` — the standalone RRF fusion component.
- `agents/terminal/retrieval/test_reciprocal_rank_fusion.py` — focused tests for the component.
- `ReciprocalRankFusionError` in `agents/terminal/retrieval/error.py` — the shared retrieval-subsystem error boundary for fusion failures.

The existing `EvidenceRetrievalResult` and `RetrievedEvidence` models are reused. No new retrieval result model or change to the existing model contracts was required.

### B. R1.5-A behavior established by the implementation

The implementation uses **evidence-level identity**: candidates are merged by `evidence_id`, not by `document_id` or `chunk_id`.

Its behavior is:

1. **Rank-only fusion:** for each evidence record, the fused score is the sum of its source contributions, `1 / (k + rank)`, using the default `k=60`. Dense and lexical raw scores are not compared or used in the fusion calculation.
2. **One contribution per source:** when one evidence record appears in multiple chunk hits from the same source, only its best (lowest) rank from that source contributes. A matching candidate can contribute once from dense and once from lexical.
3. **Union semantics:** dense-only and lexical-only candidates remain eligible; candidates found by both sources receive both contributions.
4. **Deterministic ordering:** candidates sort by fused score descending, then best source rank ascending, then `evidence_id` ascending.
5. **Unified result metadata:** output source is `dense`, `lexical`, or `hybrid`, based on which source lists contained the evidence record. Output ranks are reassigned as contiguous one-based ranks.
6. **Limit after fusion:** the shared query's limit is applied after the union has been fused and sorted. `total_candidates` records the number of unique evidence IDs before that final limit.
7. **Consistency checks:** dense and lexical results must carry equal queries. If the same `evidence_id` is associated with conflicting authoritative EvidenceRecords across sources, fusion raises `ReciprocalRankFusionError`.
8. **Input immutability:** the component constructs output results without mutating the source result objects.
9. **Validation:** the RRF constant `k` must be a positive integer; booleans and non-integer values are rejected.

The implementation remains a focused, storage-independent component. It does not own indexes, embeddings, EvidenceStore access, query rewriting, chunk construction, retrieval triggering, or runtime orchestration.

### C. Focused test coverage and validation status

The branch contains 14 focused test cases in `test_reciprocal_rank_fusion.py`, covering:

- invalid RRF constants;
- dense-only and lexical-only candidates;
- contribution combination for candidates found by both sources;
- repeated chunk hits collapsed to the best rank once per source;
- independence from raw dense and lexical score magnitudes;
- applying the result limit after fusion;
- unique pre-limit `total_candidates`;
- contiguous one-based output ranks;
- deterministic evidence-ID tie-breaking;
- best-source-rank secondary tie-breaking;
- rejection of mismatched queries;
- rejection of conflicting authoritative EvidenceRecords sharing an ID;
- non-mutation of input results.

The user confirms that **all focused R1.5-A tests pass**. This is recorded as **user-reported validation**. The GitHub source and test files were inspected on the target branch, but pytest was not independently executed through this repository review and no CI run is claimed here.

### D. Integration boundary and deferred work

The current `agents/terminal/retrieval/__init__.py` does not yet export `ReciprocalRankFusion` or `ReciprocalRankFusionError`. This is intentional at this stage: public package exports are reserved for R1.5-C.

R1.5-A does not:

- invoke dense or lexical retrievers;
- construct or own the hybrid orchestration flow;
- add package-level public exports;
- add automatic retrieval to the active runtime graph;
- perform retrieval evaluation or claim improved Recall@K/Precision@K;
- add reranking, query rewriting, MMR, multi-hop retrieval, or runtime Context Builder behavior.

The R1.4-G waiver remains in effect. R1.5-A does not close the known gap in end-to-end lexical pipeline validation.

### E. R1.5 work order — historical snapshot, superseded by Sections 84.19–84.21

At the time this implementation review was first written, R1.5-A was complete and R1.5-B through R1.5-D were pending. The subsequent completion records in Sections 84.19–84.21 supersede that earlier sequencing snapshot. The enduring boundary remains: R1.5 does not integrate retrieval into the active runtime graph; R1.7 is the planned narrow agent-facing integration phase.


## 84.19 R1.5-B Local Validation and Branch Synchronization Status

**Status:** R1.5-B complete; target-branch synchronization gap closed — December 8, 2026.

This section began as a record of local validation while branch synchronization was pending. The subsequent target-branch inspection confirmed that the implementation and test file were committed; the earlier pending-synchronization status below is superseded by this completion note and the R1.5-D record in Section 84.21.

### A. User-reported local test result

The user reports that all **9 focused tests** in agents/terminal/retrieval/test_hybrid_retriever.py pass after correcting three test assertions. The corrected failure tests assert that the original retrieval exception is propagated unchanged; the sibling-cancellation test additionally verifies that the unfinished sibling is cancelled.

The nine reported passing cases cover:

- forwarding the same query object and thread ID to both retrievers;
- concurrent execution of dense and lexical retrieval;
- fusion of dense-only, lexical-only, and shared candidates;
- empty results from both sources;
- unchanged propagation of dense retrieval failures;
- unchanged propagation of lexical retrieval failures;
- cancellation of unfinished sibling work after a retrieval failure;
- rejection of mismatched queries by the fusion boundary;
- applying the query limit after fusion while retaining the pre-limit unique candidate count.

This is recorded as **user-reported local validation**. The report reviewer did not independently execute pytest. The user said all tests passed; no separate full-suite command/output was included in the confirmation available for this update, so this section makes no claim about the complete retrieval suite.

### B. Target-branch inspection and synchronization gap

The target branch was inspected before updating this report. At that point:

- agents/terminal/retrieval/hybrid_retriever.py contained only a class skeleton: the constructor and retrieve method bodies were placeholders (...).
- agents/terminal/retrieval/test_hybrid_retriever.py was not present at the expected path on the target branch (GitHub returned not found).
- The existing reciprocal_rank_fusion.py implementation was present.

That was the state observed during the earlier review. A later inspection confirmed that `hybrid_retriever.py` contains the implementation and `test_hybrid_retriever.py` is present on the target branch. **The synchronization gap is closed and R1.5-B is complete.** The user reported all nine focused tests passing; this remains user-reported validation, not an independently executed pytest result.

### C. R1.5-B intended responsibility and boundaries

The R1.5-B hybrid orchestrator remains a narrow composition layer:

1. Invoke the dense and lexical EvidenceRetriever implementations concurrently.
2. Forward the same thread_id and EvidenceRetrievalQuery to both.
3. Pass both successful results to the existing ReciprocalRankFusion component.
4. If either retrieval fails or the caller cancels, cancel unfinished sibling work, await task cleanup, and propagate the original exception rather than translating it into an RRF validation error.

The orchestrator does not own indexes, embeddings, EvidenceStore resolution, or fusion mathematics. The existing retrievers remain responsible for their own retrieval and authoritative Evidence resolution.

### D. Updated work order and deferred boundaries — historical snapshot

The pending states in this earlier snapshot have been superseded: **R1.5-A, R1.5-B, R1.5-C, and R1.5-D are now complete.** R1.6 retrieval evaluation is next. R1.7 remains the later narrow agent-facing retrieval integration boundary. Do not integrate hybrid retrieval into the active runtime graph before R1.7.

The R1.4-G end-to-end lexical pipeline test waiver remains in effect and remains a known validation risk. This R1.5-B update does not waive or close that gap, and it does not authorize reranking, query rewriting, MMR, multi-hop retrieval, retrieval-trigger policy, Context Builder implementation, or changes to the healthy runtime graph.

## 84.20 R1.5-C Public API Completion and R1.5-D Test Plan

**Status:** R1.5-C complete; its R1.5-D test-plan content is now fulfilled by Section 84.21 — December 8, 2026.

This section records the public retrieval API boundary. It does not authorize runtime-graph integration.

### A. R1.5-C branch artifacts inspected

The target branch contains the R1.5-C changes:

- `agents/terminal/retrieval/__init__.py` imports and exports `HybridEvidenceRetriever`, `ReciprocalRankFusion`, and `ReciprocalRankFusionError`.
- All three symbols are included in the package's explicit `__all__`.
- `agents/terminal/retrieval/test_public_api.py` verifies that each package-level symbol is the same object as its implementation/error definition and that each appears in `__all__`.

The existing retrieval exports are retained. No top-level `agents/terminal/__init__.py` export is introduced; the supported public boundary is `agents.terminal.retrieval`.

The user confirms that **all tests pass**, including R1.5-C and the retrieval suite. This is recorded as **user-reported validation**; this review inspected the target-branch source and tests but did not independently execute pytest or verify a CI run.

### B. Public API and composition contract

The package-level API now exposes the hybrid retriever and its fusion component. A caller composes the capability by constructing the dense and lexical `EvidenceRetriever` implementations and injecting them into `HybridEvidenceRetriever`.

The responsibilities remain separated:

1. `DenseSemanticRetriever` owns dense query embedding, dense-index access, and authoritative Evidence resolution.
2. `LexicalRetriever` owns lexical-index access and authoritative Evidence resolution.
3. `HybridEvidenceRetriever` invokes both retrievers concurrently with the same `thread_id` and `EvidenceRetrievalQuery`, handles sibling cancellation/exception propagation, and delegates fusion.
4. `ReciprocalRankFusion` merges the validated results by evidence-level rank.

No factory, service locator, application-specific configuration, or runtime dependency wiring is added in R1.5-C.

### C. R1.5-D — Regression/integration test objective

**Goal:** verify that the already implemented dense retriever, lexical retriever, hybrid orchestrator, and RRF component compose correctly across their existing contracts.

R1.5-D is a test phase. It should add the smallest integration/regression suite that exercises the combined path without duplicating every unit-level assertion already present in the dense, lexical, RRF, and hybrid test modules.

### D. Proposed bounded test coverage

1. **Successful composed retrieval:** construct the real `DenseSemanticRetriever`, `LexicalRetriever`, and `HybridEvidenceRetriever` with controlled test doubles at their external seams (embedding provider, index factories/indexes, and EvidenceStore). Verify that both source paths resolve authoritative Evidence and the hybrid layer returns the fused result.
2. **Shared query and scope:** verify the same query object, thread ID, requested resource references, and tool filter reach both retrieval paths; verify that source-specific filters are preserved and that the final result retains the original query.
3. **Candidate union and overlap:** include dense-only, lexical-only, and shared evidence IDs. Verify evidence-level fusion, deterministic order/ranks, source metadata, and pre-limit unique candidate count using the actual component composition.
4. **Empty-source behavior:** verify that an empty dense or lexical candidate set does not suppress valid candidates from the other source, and that two empty sources produce an empty valid result.
5. **Authoritative Evidence boundary:** verify that both retrievers resolve index hits through the EvidenceStore and that missing/stale authoritative Evidence remains a consistency failure rather than leaking an index-only candidate into the fused result.
6. **Failure/cancellation regression:** retain the existing hybrid tests as the primary unit coverage for unchanged exception propagation and sibling cancellation. Add a composed-path assertion only if needed to prove a source failure cannot yield a partial fused success.
7. **Input/result integrity:** verify that fusion does not mutate either source result and that the final result obeys the existing `EvidenceRetrievalResult` contract.

Use deterministic fakes and temporary workspace/database paths where appropriate. Do not require live embedding services, network access, model calls, or persistent user workspace state for this test phase.

### E. Explicit non-goals

R1.5-D must not:

- change production retrieval algorithms or public models/contracts merely to make tests pass;
- repeat the separately waived R1.4-G end-to-end lexical pipeline gate or relabel that waiver as satisfied;
- add reranking, query rewriting, MMR, chunk deduplication, multi-hop retrieval, or retrieval-trigger policy;
- add automatic indexing or retrieval to the active runtime graph;
- implement the Context Builder or output/presentation layer;
- introduce dependency wiring or runtime service lifecycle management reserved for R1.7.

### F. Exit condition and next sequence

R1.5-D is complete when the composed dense → lexical → hybrid → RRF path has deterministic regression coverage for success, scope/query propagation, candidate union/overlap, empty-source behavior, authoritative Evidence resolution, and relevant failure boundaries, and the user confirms the focused and full retrieval test commands pass.

After R1.5-D:

- **R1.5:** complete — RRF, hybrid orchestration, public exports, and combined-path regression/integration tests.
- **R1.6:** next — retrieval evaluation with a labeled Terminal Agent query set and measurable Recall@K, Precision@K, ranking quality, scope isolation, latency, redundancy, and failure analysis.
- **R1.7:** remains the later narrow agent-facing integration boundary. Do not integrate retrieval into the active runtime graph before R1.7.

The R1.4-G waiver remains a separate, explicit known validation risk. The active runtime graph remains unchanged throughout R1.5.


## 84.21 R1.5-D Composed Retrieval Pipeline — Completion Record

**Status:** Implementation and test file present on the target branch; focused pipeline tests and full retrieval suite reported passing by the user — December 8, 2026.

### A. Branch artifact inspected

The target branch contains:

- `agents/terminal/retrieval/test_hybrid_pipeline.py` — deterministic composed-path regression tests.
- The test composes the real `DenseSemanticRetriever`, `LexicalRetriever`, `HybridEvidenceRetriever`, and `ReciprocalRankFusion`.
- External dependencies are replaced with deterministic fakes for query embedding, dense and lexical index access, and authoritative EvidenceStore lookup.
- No production source file was changed for R1.5-D; the implementation commit added the test module only.

The test module was fetched and reviewed after commit. The user confirms **all tests pass**, including the focused R1.5-D test and the full retrieval suite. This is recorded as user-reported validation; pytest was not independently executed during this repository review.

### B. Composed-path coverage delivered

The new tests cover:

1. **Successful composition:** dense and lexical candidates flow through the real retrievers and hybrid fusion layer; authoritative EvidenceRecords are returned.
2. **Query and scope propagation:** the requested thread, query, resource reference, and tool filter reach the respective index calls; the result retains the retrieval query.
3. **Candidate union and overlap:** dense-only, lexical-only, and shared evidence candidates are fused with evidence-level source metadata and RRF scores.
4. **Empty-source behavior:** dense-only results, lexical-only results, and two empty source results are handled.
5. **Post-fusion limit:** the query limit is applied after candidate fusion, while `total_candidates` retains the pre-limit unique evidence count.
6. **Authoritative Evidence boundary:** an index hit without a corresponding EvidenceRecord is rejected.
7. **Scope consistency:** authoritative Evidence outside the requested resource scope is rejected.
8. **Failure boundary:** a source retrieval failure propagates rather than returning a partial fused result.

Existing focused R1.5-B tests continue to cover concurrent invocation and sibling cancellation on source failure. Existing RRF tests cover fusion input immutability and the fusion-level validation contract; those behaviors are not duplicated in this composed-path module.

### C. R1.5-D completion decision

R1.5-D is complete based on the presence of the composed-path regression module and the user's confirmation that both the focused and full retrieval test commands pass.

**R1.5 is now complete across all four subphases:**

- R1.5-A — evidence-level Reciprocal Rank Fusion.
- R1.5-B — concurrent hybrid retrieval orchestration.
- R1.5-C — public retrieval package exports.
- R1.5-D — composed dense → lexical → hybrid → RRF regression coverage.

### D. Boundaries retained

R1.5-D does not close or repeat the separately waived R1.4-G end-to-end lexical validation gate. It does not establish retrieval quality, relevance thresholds, or real-world Recall@K/Precision@K. Those questions belong to R1.6.

No reranking, query rewriting, MMR, chunk deduplication, multi-hop retrieval, retrieval-trigger policy, Context Builder implementation, or active runtime graph integration is introduced. The active runtime graph remains unchanged. The narrow agent-facing integration boundary remains R1.7.

---

## 84.22 Historical R1.6 Retrieval Evaluation Plan — Superseded

**Status:** Historical roadmap snapshot — December 8, 2026. The plan below originally assigned evaluation to R1.6. It is retained to preserve the decision history, but its phase numbering and sequence are superseded by Section 84.23: agent-facing integration is now R1.6 and LangSmith-backed evaluation is R1.7.

### A. Objective

R1.6 must establish a reproducible quality baseline for the existing dense, lexical, and hybrid retrieval approaches before any decision to add reranking or other retrieval enhancements.

The evaluation must answer:

- Are relevant EvidenceRecords retrieved for realistic Terminal Agent information needs?
- Does hybrid retrieval improve retrieval quality over dense-only and lexical-only retrieval?
- Are results correctly isolated by thread and requested resource/tool scope?
- What are the latency and redundancy costs?
- Which failures are caused by missing evidence, indexing/projection, retrieval, filtering, or ranking?

### B. Recommended work order

1. **R1.6-A — Define the evaluation corpus and query set.** Select representative retained EvidenceRecords and write realistic Terminal Agent questions that require retrieving them. Include semantic questions, exact technical identifiers (paths, filenames, symbols, commands, and error text), mixed semantic/exact queries, and queries with explicit resource/tool scope.
2. **R1.6-B — Establish relevance judgments.** For each query, record the relevant Evidence IDs and, where useful, graded relevance. Keep the expected relevant set independent of the retriever outputs; do not label retrieved results as relevant merely because a retriever returned them.
3. **R1.6-C — Define a reproducible runner.** Run dense-only, lexical-only, and hybrid retrieval against the same fixed corpus, query, scope, and top-K settings. Keep the dataset and run configuration versioned so later changes can be compared against the same baseline.
4. **R1.6-D — Compute retrieval metrics.** At minimum report Recall@K and Precision@K. Add a ranking-sensitive metric such as reciprocal-rank-based quality or NDCG only after the relevance-label format is settled. Report per-query results as well as aggregate results so a strong average cannot hide important failures.
5. **R1.6-E — Measure operational behavior.** Record latency per retriever and query, result count, duplicate/redundant evidence, empty-result rate, and errors. Separate cold-start/index initialization effects from steady-state retrieval where applicable.
6. **R1.6-F — Evaluate scope isolation and failure modes.** Include negative tests with evidence from another thread/resource/tool scope, missing or stale index references, empty indexes, and source failures. Distinguish a genuine no-relevant-evidence case from a retrieval defect.
7. **R1.6-G — Analyze and decide.** Document where dense, lexical, and hybrid retrieval succeed or fail. Recommend the smallest justified next change, or explicitly retain the current algorithms if the measurements do not demonstrate a concrete gap.

### C. Evaluation principles and non-goals

- Use a fixed, labeled query set and authoritative Evidence IDs as ground truth.
- Compare dense, lexical, and hybrid retrieval under equivalent corpus and scope conditions.
- Preserve the existing EvidenceStore authority boundary and thread/resource isolation.
- Do not tune against the evaluation set and then present the same set as independent evidence of generalization; record any iterative tuning and keep a held-out subset if the dataset is large enough.
- Do not introduce reranking, query rewriting, MMR, multi-hop retrieval, or relevance thresholds before the baseline exposes a concrete failure mode.
- Do not integrate retrieval into the active runtime graph in R1.6. R1.7 remains the narrow integration phase.

### D. R1.6 exit condition

R1.6 is complete when the project has a versioned evaluation corpus, query set, relevance judgments, reproducible runner, per-query and aggregate quality metrics, latency and redundancy measurements, scope-isolation results, and a documented failure analysis with an evidence-based recommendation for what—if anything—should change before R1.7.



## 84.23 Revised Retrieval Integration, Evaluation, and Advanced-Capability Roadmap

**Status:** Accepted roadmap update — December 9, 2026. This section is the current source of truth for the ordering of R1.6 onward and supersedes conflicting earlier phase tables and kickoff snapshots, including the old R1.6/R1.7 ordering in Sections 56–58 and 84.22.

### A. Why the roadmap changed

The earlier plan placed offline retrieval evaluation before agent-facing integration. After reviewing the existing components and agreeing on the implementation boundary, the sequence is now:

1. Integrate the existing retrieval subsystem through an explicit agent-facing capability.
2. Evaluate the integrated retrieval and agent behavior with LangSmith plus reviewed evaluation datasets.
3. Use those results to design selective retrieval orchestration and decide when the agent should call retrieval.
4. Add advanced retrieval and knowledge-processing capabilities only when their prerequisites and measured failure modes justify them.

This ordering does not mean LangSmith is required at runtime. It is an evaluation/observability layer and does not make the production retrieval subsystem dependent on LangChain or LangGraph.

### B. Revised R1 sequence

| Phase | Responsibility | Status / boundary |
|---|---|---|
| R1.1–R1.5 | Contracts, search representation, dense and lexical retrieval, and RRF hybrid composition | Complete; see Sections 84.18–84.21 |
| **R1.6** | Agent-facing retrieval integration | In progress; R1.6-A design/contracts accepted; R1.6-B indexing integration next. Includes conservative Evidence eligibility, indexing/backfill, hybrid service construction, explicit capability, bounded result contract, and integration tests |
| **R1.7** | LangSmith retrieval and agent evaluation | Planned after R1.6; traces, reviewed datasets, retrieval metrics, context usefulness, task effectiveness, and operational failure analysis |
| **R1.8** | Selective retrieval orchestration / trigger policy | Planned after R1.7; decide when to invoke the explicit capability, not unconditional retrieval before every reasoning step |

### C. R1.6 implementation decisions already agreed

The following decisions are accepted for R1.6:

- **Explicit retrieval capability:** the agent can invoke retrieval when it has an information need. Do not insert an unconditional retrieval call before every reasoning step.
- **Synchronous best-effort indexing:** after authoritative Evidence persistence, attempt dense and lexical indexing synchronously. Indexing failures must be observable/recoverable and must not turn a successful capability result into a failed execution.
- **Conservative deterministic Evidence eligibility:** filter only clearly ineligible outcomes. Preserve potentially useful incomplete results and their status/provenance. Do not add an LLM-based evidence judge.
- **True historical pagination:** add keyset pagination with stable ordering, a high-water mark, resumable cursor/checkpoint, and idempotent upserts. Verify the actual SQLite schema before writing the query.
- **Authoritative storage:** SQLite EvidenceStore remains the source of truth; dense and lexical indexes are derived projections.
- **Scope trust:** thread/workspace scope comes from trusted runtime context, not model-controlled tool arguments.
- **Runtime preservation:** integrate at the existing capability/agentic-loop boundary. Do not redesign the healthy runtime graph.

### D. Where each deferred capability belongs

The earlier report already allocated several advanced techniques to R2–R5. The revised roadmap makes the mapping explicit and adds the missing assignments.

| Capability | Planned phase | Intended responsibility and guardrail |
|---|---|---|
| LLM-based Evidence quality assessment | **P3-6 — Knowledge synthesis / Evidence interpretation** | Assess or annotate retained Evidence for quality, completeness, confidence, relevance, and usefulness. This is post-retention interpretation, not an ingestion gate. Preserve raw Evidence and provenance even when the assessment is uncertain or negative. |
| Semantic deduplication | **R3 — Context quality / diversity** | Identify near-duplicate or overlapping evidence/chunks to reduce redundant context. Do not conflate this with R1.5's evidence-level RRF candidate fusion or deterministic identity handling. |
| Automatic retrieval before every reasoning step | **Not planned** | The project has not decided to do this, and the revised architecture explicitly rejects unconditional retrieval. |
| Retrieval trigger policy / selective automatic invocation | **R1.8 — Retrieval orchestration** | Decide when an information need warrants invoking the explicit retrieval capability, using context sufficiency and prior discoveries as signals. Bound calls and evaluate unnecessary/missed retrievals. |
| Reranking | **R2 — Precision / reranking** | Reorder a bounded R1 candidate pool and demonstrate measurable improvement over the R1.7 baseline. |
| MMR / diversity selection | **R3 — Context quality / diversity** | Select complementary evidence under a context budget; introduce MMR only if redundancy measurements justify it. |
| Query rewriting / reformulation | **R4 — Multi-hop / relationship-aware retrieval** | Reformulate follow-up queries as the agent discovers unresolved dependencies or new information needs. Do not add a query-rewriting model to the initial R1.6 capability. |
| Multi-hop retrieval | **R4 — Multi-hop / relationship-aware retrieval** | Iteratively retrieve evidence across discovered dependencies and relationships when one retrieval pass is insufficient. |
| Retrieval self-improvement | **R5 — Retrieval self-improvement** | Analyze trajectories, missed evidence, unnecessary retrievals, ranking feedback, and evaluation history. Keep improvement outside the critical execution path. |

### E. Evidence quality assessment is not Evidence admission

The terms must remain separate:

1. **Eligibility/admission (R1.6):** deterministic handling of execution outcomes. It prevents clearly invalid outcomes from being represented as successful findings, but preserves empty/no-match observations and potentially useful incomplete results with explicit status.
2. **Quality assessment (P3-6):** a later LLM-assisted interpretation/annotation of already retained Evidence. It may estimate completeness, reliability, relevance, confidence, or usefulness for a particular purpose.
3. **Retrieval relevance (R1.7 and later):** whether Evidence is relevant to a particular query, measured with reviewed relevance judgments and retrieval metrics.
4. **Context selection (R3):** which retrieved Evidence should be included in a bounded reasoning context.

An LLM assessment must not silently delete, overwrite, or demote the authoritative raw EvidenceRecord. Any derived assessment must retain provenance and remain distinguishable from the source observation.

### F. Evaluation gates before advanced techniques

- **R1.7** establishes retrieval and agent-level baselines. Use LangSmith for traces and evaluation workflows, with a versioned query/evidence dataset and human-reviewed relevance judgments. Track Recall@K, Precision@K, MRR/NDCG where appropriate, context usefulness, grounding, task effectiveness, latency, empty results, errors, and redundant results.
- **R2** should proceed only if the R1.7 results show a ranking/precision problem that a reranker can plausibly solve.
- **R3** should proceed only if the evaluation shows material redundancy or context-budget problems. Semantic deduplication and MMR belong here, not in the basic hybrid retrieval integration.
- **R4** should proceed when evaluation or real agent trajectories show that single-pass retrieval cannot resolve linked information needs. Query reformulation is part of this iterative process.
- **P3-6 knowledge synthesis / Evidence interpretation** should build on reliable retained Evidence and provenance. It must not be pulled into R1.6 as an LLM call on every tool result.
- **R5** should use accumulated retrieval trajectories and evaluation evidence; do not make retrieval self-improvement a dependency of live task execution.

### G. Explicit non-goals retained

- No unconditional retrieval before every reasoning call.
- No LLM-based Evidence quality judge in the R1.6 ingestion path.
- No semantic deduplication, MMR, reranking, query rewriting, or multi-hop retrieval in R1.6.
- No LangSmith dependency in production retrieval or runtime decision-making.
- No broad runtime graph redesign.
- No changes to the deferred output/presentation layer as part of this retrieval roadmap.

The active runtime graph remains healthy and should be preserved. R1.6 is a narrow capability integration; R1.7 measures it; R1.8 determines when it should be invoked; later phases add only evidence-justified enhancements.


---

## 84.24 R1.6-A Integration Architecture and Indexing Contracts — Accepted

**Status:** Design/contracts accepted by the user — December 9, 2026. This section records the settled R1.6-A decisions and is the implementation contract for R1.6-B onward. No R1.6 production implementation is claimed complete by this design record.

### A. Evidence retention and search-index eligibility are separate

The authoritative EvidenceStore records returned observations. Whether an observation should be projected into dense and lexical search indexes is a separate deterministic decision.

- A capability that was not attempted or raised an exception does not produce a successful tool-result EvidenceRecord through the current agentic-loop Evidence builder.
- A normally returned result is retained, including incomplete or empty observations, with execution outcome, completeness, and artifact-storage status preserved in provenance metadata.
- **Genuinely empty returned payloads remain in EvidenceStore as explicitly classified observations, but are not search-index eligible.**
- **Meaningful structured no-match results remain index eligible.** For example, a structured search response with an empty `matches` list still communicates what was searched and that no matches were returned; it is not equivalent to an absent/empty payload.
- Partial, unknown-completeness, and unavailable-completeness returned observations are not rejected solely because of their completeness label. Their known status must remain visible in provenance, and deterministic eligibility depends on whether the result contains meaningful searchable information.
- No LLM-based Evidence judge is introduced in R1.6.

For the initial contract, preserve the existing EvidenceRecord model shape and store standardized status values in `EvidenceProvenance.metadata`; do not add top-level model fields unless implementation proves the metadata contract insufficient. The intended metadata vocabulary is `outcome`, `completeness`, `result_state` (`non_empty` or `empty`), and `artifact_storage_status`.

The SearchDocumentBuilder must represent a known non-searchable empty observation as **zero SearchDocuments**, not as an indexing exception. A meaningful structured no-match response must still produce a searchable representation. Do not classify every nested empty collection as an empty result: the decision must distinguish an empty payload from a meaningful response whose result set happens to be empty.

### B. Persistence and best-effort indexing order

1. Persist the authoritative EvidenceRecord to SQLite EvidenceStore first.
2. Evaluate deterministic search-index eligibility from the retained record and its provenance/content.
3. If eligible, attempt dense and lexical indexing independently. A failure in one projection must not prevent attempting the other.
4. Record the outcome of each projection separately, including enough error detail to support diagnosis and retry.
5. Indexing failure must not convert a successfully returned and persisted capability result into a failed capability execution.
6. Use deterministic document IDs derived from thread, evidence, and chunk identity so retrying an upsert is idempotent.
7. A known non-searchable empty observation is a successful no-op for indexing, not an index failure.

The indexes remain derived projections. SQLite EvidenceStore remains authoritative. The active runtime graph is not redesigned; the integration belongs at the existing capability/agentic-loop boundary.

### C. Historical backfill and recovery contract

Historical Evidence must be indexed through bounded, resumable pages rather than an unbounded `list()` call.

- Extend the EvidenceStore contract with thread enumeration, a bounded page read, and high-water-mark support.
- Use a stable keyset cursor based on the immutable ordering tuple `(created_at, evidence_id)`; do not rely on SQLite's implicit `rowid` as a durable cursor.
- Capture a per-thread high-water mark when a backfill run starts so records arriving later do not make the current run unbounded.
- Persist a per-thread checkpoint/cursor so a process restart can resume.
- Process a bounded page at a time. Apply deterministic eligibility to each record and index eligible records in both projections.
- Advance the page checkpoint only after both dense and lexical indexing for that page have succeeded (or after each record has been conclusively classified as non-indexable). If either projection fails, leave the page retryable; repeating successful upserts is safe.
- New Evidence continues to receive synchronous best-effort indexing. A later backfill run reconciles records missed by a transient failure.

The exact checkpoint table/model and page API names are implementation details to be settled in R1.6-B after inspecting the existing storage/indexer contracts. The cursor ordering and checkpoint semantics above are fixed.

### D. Oversized results and artifacts

Preserve the original result when artifact storage succeeds and keep the Evidence/search projection bounded. The EvidenceRecord must retain the artifact reference and explicit truncation/storage provenance where applicable. Never silently discard the original merely because it is large. If artifact storage fails, preserve the original payload through the existing fallback path. Do not invent an inline-size threshold: select it only after inspecting the actual artifact-storage and observation-bounding behavior in the implementation.

### E. R1.6-A acceptance and R1.6-B boundary

R1.6-A is accepted as a design/contracts phase. Its settled outcomes are:

- deterministic separation of Evidence retention from index eligibility;
- empty returned observations retained but not indexed when genuinely empty;
- structured no-match observations remain index eligible;
- independent best-effort dense and lexical indexing after persistence;
- observable and retryable projection failures;
- stable keyset pagination with a per-thread high-water mark and durable resumable checkpoint;
- idempotent indexing retries;
- bounded searchable representations with original artifact preservation.

**R1.6-B begins implementation of the indexing/persistence integration and the necessary EvidenceStore pagination/checkpoint substrate.** It must first inspect and respect the actual indexer, artifact, and capability execution contracts. R1.6-B does not implement the hybrid retrieval service, agent-facing capability, result formatting, or trigger policy; those remain later R1.6 subphases. No runtime-graph redesign, LangSmith dependency, LLM Evidence judge, reranker, MMR, query rewriting, or multi-hop retrieval is authorized by this phase.


---

## 84.25 R1.6-B Branch Inspection — Implementation Findings and Work Order

**Status:** Source inspection complete; implementation scope established — December 9, 2026. This section records the actual target-branch behavior inspected for R1.6-B. It does not claim production changes or tests are complete.

### A. Current Evidence persistence and result classification

Inspected:

- `agents/terminal/agentic_loop/evidence.py`
- `agents/terminal/evidence/models.py`
- `agents/terminal/evidence/sqlite_store.py`
- `agents/terminal/observer/agentic_loop_observation_models.py`

Findings:

1. `build_agentic_loop_evidence()` currently retains only `ToolExecutionOutcome.RETURNED` results. It preserves `completeness` and `artifact_storage_status` in provenance metadata, but it does not record a normalized empty/non-empty result state.
2. Empty strings are currently converted to the literal `"(empty tool result)"`; other JSON-compatible values are serialized normally. Consequently, an empty list/dict/null is not currently distinguished from a meaningful structured result at the Evidence boundary.
3. `EvidenceRecord` has no dedicated completeness or result-state fields. For R1.6, retain the accepted metadata-based approach unless implementation demonstrates that it cannot express the required contract.
4. SQLite `evidence_records` has `thread_id`, `evidence_id`, `tool_name`, `record_json`, and `created_at`. The primary key is `(thread_id, evidence_id)`; `created_at` defaults to SQLite `CURRENT_TIMESTAMP`.
5. `SQLiteEvidenceStore.add()` is an idempotent upsert by thread/evidence ID. Its current `list()` implementation fetches all rows for the thread (or tool filter), orders by `rowid DESC`, and only then applies the Python-side resource filter and limit. This is not bounded database pagination.
6. `EvidenceStore` currently exposes only `add`, `get`, and `list`; it has no thread enumeration, high-water mark, page cursor, or durable backfill checkpoint API.

### B. Current search projection and indexer behavior

Inspected:

- `agents/terminal/retrieval/search_document.py`
- `agents/terminal/retrieval/dense_retriever/dense_indexer.py`
- `agents/terminal/retrieval/lexical_retriever/lexical_indexer.py`
- `agents/terminal/retrieval/models.py`

Findings:

1. `DeterministicSearchDocumentBuilder.build()` raises when its generated search body is empty. For canonical structured content it falls back to serializing the structured payload, so an empty structured payload can currently become a searchable JSON representation.
2. Both DenseIndexer and LexicalIndexer reject an EvidenceRecord that produces an empty SearchDocument list. They also process a batch as a single projection operation; a single empty record currently aborts that projection batch.
3. The builder already derives deterministic document IDs from `thread_id`, `evidence_id`, and `chunk_id`. The underlying dense LanceDB index uses merge/upsert semantics by `document_id`; the lexical index uses its own persistent SQLite/FTS5 storage.
4. The builder's `max_chunk_chars` is a per-chunk bound, not a total searchable-content bound. Its current splitting behavior can create an arbitrary number of chunks for a large EvidenceRecord. R1.6-B must introduce an explicit bounded searchable projection while retaining the complete authoritative EvidenceRecord.
5. The public retrieval package already exports the embedding provider, document builder, DenseIndexer, LexicalIndexer, and their result/error types. No new retrieval algorithm or change to the existing retriever contracts is needed for indexing integration.

### C. Current capability and artifact-storage flow

Inspected:

- `agents/terminal/agentic_loop/agentic_loop_operations.py`
- `agents/terminal/agentic_loop/agentic_loop_nodes.py`
- `agents/terminal/agentic_loop/agentic_loop_runner.py`
- `agents/terminal/memory/artifact_store.py`
- `agents/terminal/memory/artifact.py`

Findings:

1. `execute_selected_capability()` invokes a capability, attempts to store its original result in ArtifactStore, then calls `retain_agentic_loop_evidence()`. Evidence persistence failures are caught and represented separately; they do not rewrite a returned capability into an execution failure.
2. **Neither DenseIndexer nor LexicalIndexer is invoked after Evidence persistence today.** This is the direct integration point for R1.6-B: after successful Evidence persistence, invoke a dedicated indexing coordinator without changing capability execution semantics.
3. `ToolResultRecord` already distinguishes execution outcome, completeness, artifact-storage status, Evidence ID, and Evidence-storage error. It has no per-index status fields. Durable projection outcomes should not be represented only in transient observation text.
4. The current `ArtifactStore` is a process-local dictionary. It stores original tool results but is not restart-durable. By contrast, the current EvidenceRecord stores the serialized original result in the workspace-scoped SQLite EvidenceStore. Therefore, EvidenceStore—not the current ArtifactStore—must remain the durable source for retained result content in this phase. Do not claim that ArtifactStore references survive process restart.
5. The current capability flow uses the shared `execute_selected_capability()` operation from both the graph node and standalone runner. Integrate at this shared operation so both paths receive the same best-effort indexing behavior; do not add separate indexing calls to the graph node and runner.

### D. R1.6-B implementation work order

R1.6-B should be implemented in the following bounded sequence:

1. **B1 — Deterministic result-state classification.** Normalize the returned payload once and record `result_state` in Evidence provenance. Define genuinely empty top-level payloads explicitly (for example null, blank strings, and empty top-level collections). Do not classify meaningful values such as `0` or `false` as empty. Do not treat a structured response such as `{"matches": []}` as empty merely because its result collection has no entries.
2. **B2 — Search-document eligibility and bounded projection.** Return zero SearchDocuments for records explicitly classified as genuinely empty. Preserve meaningful structured no-match responses as searchable. Bound total projected content/chunks independently from the per-chunk character limit; retain the full original payload in authoritative Evidence and record projection truncation metadata. Do not mutate EvidenceRecord.
3. **B3 — Empty-safe indexer semantics.** Both indexers must accept zero projected documents as a successful no-op. In mixed batches, skip only the records that produce no documents and continue indexing the eligible records. Preserve validation for malformed builder output and invalid document identity/scope.
4. **B4 — Indexing coordinator and report.** Add one service that receives the persisted EvidenceRecord and trusted `thread_id`/`workspace_root`, invokes DenseIndexer and LexicalIndexer independently, and returns a typed per-projection outcome. A failure in one must not suppress the other. A non-indexable observation is reported as a deliberate skip, not a failure.
5. **B5 — Durable projection status.** Persist dense and lexical status independently in workspace-scoped SQLite, keyed by `(thread_id, evidence_id)`, with bounded error details and update time. This status is separate from authoritative Evidence content and is the basis for observability and retry. Do not rely solely on `ToolResultRecord` or graph state for recovery.
6. **B6 — SQLite page and checkpoint substrate.** Extend the EvidenceStore contract with bounded page reads, thread enumeration, high-water capture, and durable checkpoint read/write. Use the accepted `(created_at, evidence_id)` ordering tuple and fixed high-water boundary; do not use implicit `rowid`. Page reads must apply filters and limits in SQL rather than fetching the whole thread. Checkpoint only after all eligible records in the page have successful dense and lexical outcomes, with known non-indexable records treated as successfully classified skips.
7. **B7 — Shared capability-flow integration.** Invoke the coordinator immediately after Evidence persistence inside `execute_selected_capability()`. Catch and record indexing failures separately. Do not change `ToolExecutionOutcome.RETURNED`, do not replace the original capability result, and do not let indexing failure abort the agentic loop.
8. **B8 — Focused tests.** Cover empty top-level values versus structured no-match results; mixed batches containing empty and searchable Evidence; independent dense/lexical failure; persisted projection status; idempotent retries; keyset page boundaries and stable tie ordering; high-water behavior; checkpoint resume/retry; and capability outcome preservation when indexing fails.

### E. Important implementation constraints and open technical detail

- The embedding provider is the existing Ollama-backed `Qwen3EmbeddingProvider` (default model `qwen3-embedding:0.6b`, dimension 1024). Dense indexing may fail because the local Ollama service/model is unavailable; that must not prevent lexical indexing.
- Use the same deterministic SearchDocumentBuilder contract for both projections so the two indexes receive consistent document IDs and content.
- The current SQLite `created_at` default has second-level precision. The implementation must verify that the accepted `(created_at, evidence_id)` cursor and high-water semantics remain correct when many rows share a timestamp and when inserts occur during backfill. If the existing timestamp representation cannot provide a safe fixed boundary, add a monotonic persisted ordering key through a schema migration rather than falling back to implicit `rowid`; document the compatibility behavior for existing rows.
- The existing EvidenceRecord stores the full normalized payload. The bounded search projection must not truncate or overwrite that authoritative content.
- The in-memory ArtifactStore is not made durable by R1.6-B unless a separately justified artifact-lifecycle requirement is approved. The durable retained result is the EvidenceRecord in SQLite; artifact references must not be represented as restart-safe.
- Do not introduce retrieval calls, hybrid retriever wiring, an agent-facing capability, LangSmith, retrieval trigger policy, output-layer work, or runtime-graph redesign in R1.6-B.

### F. R1.6-B exit condition

R1.6-B is complete when returned Evidence is deterministically classified and persisted, searchable projections are bounded and empty-safe, dense and lexical indexing run independently with durable per-projection outcomes, the EvidenceStore supports bounded resumable keyset backfill with durable checkpoints, and the shared capability operation invokes best-effort indexing without changing the successful execution outcome. Focused tests must prove these contracts, including recovery after a failed projection and process restart.

---

# 84.26 R1.6-B Implementation Review — B4/B5 Present, B6/B7 Outstanding

**Status:** Read-only implementation review of branch `domain-expansion/knowledge-and-self-improvement-design` — December 11, 2026. This section supersedes the forward-looking B4–B8 implementation instructions in Section 84.25 wherever the current implementation has moved beyond them. No tests were run during this review.

## A. Files and changes reviewed

Reviewed the current branch versions of:

- `agents/terminal/retrieval/indexing_coordinator.py`
- `agents/terminal/retrieval/dense_retriever/dense_indexer.py`
- `agents/terminal/retrieval/lexical_retriever/lexical_indexer.py`
- `agents/terminal/evidence/sqlite_store.py`
- `agents/terminal/evidence/models.py`
- `agents/terminal/agentic_loop/agentic_loop_operations.py`

The latest branch commits add the thread-scoped `index_documents()` entry points and coordinator arguments, and add the SQLite projection-status table/API. The review is against the pushed branch snapshot, not uncommitted local working-tree changes.

## B. B4 — Indexing coordinator implementation is present; tests remain outstanding

The current `EvidenceIndexingCoordinator`:

1. Accepts already-persisted EvidenceRecords and a trusted thread/workspace scope.
2. Builds SearchDocuments once for coordinator validation and groups them by Evidence ID.
3. Rejects malformed builder output, mismatched Evidence IDs, mismatched thread IDs, and duplicate Evidence IDs in the batch.
4. Classifies a zero-document projection as `SKIPPED` for both indexes.
5. Marks a builder/validation failure as `FAILED` for both projections for that EvidenceRecord.
6. Sends the eligible SearchDocuments to DenseIndexer and LexicalIndexer in separate calls. An exception from one call does not prevent attempting the other.
7. Checks each indexer's reported document count against the coordinator's expected count and returns typed per-Evidence/per-projection outcomes.
8. Bounds exception strings produced by the coordinator to 2,000 characters.

Both indexers now expose `index_documents()` with an explicit `thread_id`, validate the workspace/thread scope, and reject documents whose thread ID differs from the requested thread. Their existing Evidence-based methods remain available and empty-safe.

**Review notes:**

- The coordinator performs one batch operation per projection. If a projection batch fails, every eligible EvidenceRecord in that batch is reported failed for that projection. This is consistent with the current batch-level indexer API, but it is not per-record fault isolation; retries may repeat successful upserts from that batch. Deterministic document IDs/upserts make that replay strategy appropriate, subject to tests.
- The coordinator's prebuilt documents and the indexers' `index_documents()` methods avoid rebuilding the projection during the write. This keeps the submitted batch aligned with the coordinator's validated document set.
- In `indexing_coordinator.py`, the dense call currently spells the keyword as `thread_id = thread_id`. This is valid Python, but should be normalized to `thread_id=thread_id` for consistency.
- The `successful` property reports whether any projection outcome is failed; an empty report is therefore successful. That is reasonable for an empty batch, but should be explicitly covered by the focused tests.

**Assessment:** B4 implementation is present in source, but B4 is not validated/closed until the deferred tests establish independent failure behavior, skip behavior, malformed-output handling, and idempotent batch replay.

## C. B5 — Durable projection-status implementation is present; hardening and tests remain

The current `SQLiteEvidenceStore` creates a separate `evidence_indexing_status` table keyed by `(thread_id, evidence_id)`, with independent dense and lexical states/errors and an update timestamp. Allowed states are constrained to `pending`, `indexed`, `skipped`, and `failed`.

The current implementation also:

- Creates a pending status row in the same SQLite transaction that inserts/upserts an EvidenceRecord.
- Exposes `get_indexing_status()` and bounded `list_indexing_status()`.
- Supports filtering the list to rows with pending or failed projection states.
- Exposes `update_indexing_status()`, updating only the projection columns explicitly supplied.
- Allows the coordinator to receive an optional structural `status_store` dependency and persist the two outcomes for each EvidenceRecord.
- Returns status-persistence failures separately in `EvidenceIndexingReport.status_persistence_errors`; it does not raise those errors out of the coordinator.

**Review notes:**

1. The coordinator truncates error strings to 2,000 characters before persistence, but `SQLiteEvidenceStore.update_indexing_status()` itself does not enforce that bound. The storage API can therefore persist unbounded error strings if called directly. Enforce the bound at the storage boundary as well.
2. `update_indexing_status()` currently inserts a status row when none exists, even if the corresponding EvidenceRecord does not exist. This can create orphan status rows. Prefer updating only an existing Evidence row/status row, or explicitly verify the EvidenceRecord exists before creating status.
3. The status table has no foreign-key constraint to `evidence_records`. The current same-transaction creation path is sound for newly persisted Evidence, but the update API's insert behavior weakens that relationship.
4. A missing status row for historical Evidence must be treated as pending by the future backfill/reconciliation logic. The existing `list_indexing_status(pending_or_failed_only=True)` cannot discover missing rows by itself; B6 must query Evidence and left-join status (or otherwise detect missing status).
5. The coordinator persists both projection statuses for each EvidenceRecord in one store call. The SQLite method updates the supplied projection columns independently and in one transaction, which preserves the other projection's state.

**Assessment:** B5 schema, CRUD, and coordinator persistence integration are present. B5 is not validated/closed until tests cover independent state updates, persistence across store reopening, error bounds, missing status, and the orphan-row behavior is resolved.

## D. B6 — Backfill pagination and durable checkpoints are not implemented

The current `sqlite_store.py` still exposes the original `add()`, `get()`, and `list()` Evidence operations plus projection-status methods. Its Evidence table still uses `created_at` with SQLite's second-level `CURRENT_TIMESTAMP` default. The existing `list()` still reads rows ordered by `rowid` and applies its resource filter/limit in Python after fetching the rows.

The branch does **not** currently contain:

- a persisted monotonic `store_sequence` column or its migration;
- a bounded keyset `get_page()` API;
- thread enumeration for backfill;
- a stable high-water-mark API;
- durable per-thread backfill checkpoints;
- a backfill runner that resumes from a saved cursor and retries incomplete pages.

The earlier accepted `(created_at, evidence_id)` cursor should not be implemented as-is without proving its high-water behavior under concurrent inserts. Because `created_at` has second-level precision, a newly inserted record can share a timestamp with the captured boundary and sort before its evidence-ID component. The safer implementation direction remains a dedicated monotonic persisted `store_sequence`, with a deterministic migration for existing rows and sequence preservation on Evidence upsert.

B6 is therefore **not started/implemented** in the current branch snapshot. It remains a prerequisite for claiming historical recovery and resumable backfill.

## E. B7 — Runtime indexing integration remains intentionally absent

The reviewed `execute_selected_capability()` in `agentic_loop_operations.py` still calls `retain_agentic_loop_evidence()` after a returned capability result, but it does not construct or invoke `EvidenceIndexingCoordinator`.

No runtime call site was found constructing the coordinator in the reviewed integration path. This is consistent with the agreed sequencing: do not wire indexing into the capability flow until B4–B6 have been implemented and validated.

When B7 begins, use the shared `execute_selected_capability()` operation after successful Evidence persistence. Keep indexing best-effort and preserve the capability's `RETURNED` outcome if either projection or status persistence fails. Do not add separate graph-node and standalone-runner integrations, and do not redesign the runtime graph.

## F. Updated R1.6-B status and next work order

| Work item | Current branch status | Remaining gate |
|---|---|---|
| B1 — Result-state classification | Previously implemented in the branch | Include in the deferred focused test pass |
| B2 — Bounded SearchDocument projection | Previously implemented in the branch | Verify aggregate bound, truncation metadata, and source Evidence immutability in tests |
| B3 — Empty-safe indexers | Previously implemented in the branch | Verify mixed/all-empty batches and malformed builder output |
| B4 — Indexing coordinator | Implementation present | Focused tests; confirm batch-level retry semantics |
| B5 — Durable projection status | Schema/API/coordinator persistence present | Focused tests and the storage-boundary hardening noted above |
| B6 — Bounded resumable backfill | Not implemented | Implement sequence migration, page/high-water APIs, checkpoints, and recovery runner |
| B7 — Shared capability-flow integration | Not implemented; deliberately deferred | Integrate only after B4–B6 are validated |
| B8 — Focused tests | Deferred by user | Run after the remaining code patches are applied |

Recommended order from this review:

1. Finish the small B5 storage hardening: enforce the error-length bound at the SQLite API and prevent orphan status rows.
2. Implement B6's `store_sequence` migration, bounded page reads, high-water capture, and durable checkpoint API.
3. Implement the B6 backfill coordinator/runner with missing-status detection and page-level checkpoint rules.
4. After the user is ready, run the deferred B4–B6 focused tests and fix any failures.
5. Only then implement B7 at the shared post-persistence capability boundary.

**Current conclusion:** B4 and B5 have source implementations on the branch, but remain untested. B6 is not implemented, B7 remains intentionally deferred, and R1.6-B is not complete. The authoritative EvidenceStore remains the source of truth; dense and lexical indexes remain rebuildable projections. No tests were run and no runtime wiring was changed as part of this review.

---

# 84.27 R1.6-B B6.1 Implementation Review — Sequence Migration Present, B6.2–B6.5 Outstanding

**Status:** Read-only review of the pushed branch `domain-expansion/knowledge-and-self-improvement-design` — December 12, 2026. This section supersedes the B6 status and next-work-order statements in Section 84.26. The review covers source implementation only; no tests were run.

## A. Files reviewed

- `agents/terminal/evidence/sqlite_store.py`
- `agents/terminal/evidence/store.py`
- `agents/terminal/evidence/models.py`
- `agents/terminal/retrieval/indexing_coordinator.py`

The latest reviewed `sqlite_store.py` blob is `ba2751496a62a9e4a7dc83ee54c248d53378db57`.

## B. B6.1 — Monotonic sequence migration and allocation are implemented

The current `SQLiteEvidenceStore` source now includes:

1. **Sequence metadata key.** `STORE_SEQUENCE_METADATA_KEY` identifies the next workspace-database-wide sequence value in `evidence_store_metadata`.
2. **Schema migration.** `_ensure_store_sequence_schema()` detects whether the sequence column, metadata table/counter, and named sequence index exist. If the migration is needed, it acquires a write transaction, rebuilds `evidence_records` with a non-null unique `store_sequence`, and assigns existing records deterministic sequence values using `ROW_NUMBER()` ordered by `created_at`, `thread_id`, and `evidence_id`.
3. **Index and metadata setup.** The migration recreates the thread/tool index, creates the named unique sequence index, creates `evidence_store_metadata`, and initializes or advances the next-sequence counter to at least `MAX(store_sequence) + 1`.
4. **Connection integration.** `_connect()` invokes the migration helper after creating the existing Evidence and indexing-status tables. The helper has a fast path when its expected schema objects and counter are already present.
5. **Serialized allocation.** `_allocate_store_sequence()` chooses the greater of the persisted next value and `MAX(store_sequence) + 1`, advances the metadata counter, and returns the allocated value.
6. **Sequence-preserving upsert.** `_add_sync()` starts a `BEGIN IMMEDIATE` transaction. New Evidence receives an allocated sequence; an existing `(thread_id, evidence_id)` retains its current sequence. The upsert deliberately does not update `store_sequence`. Evidence persistence and pending indexing-status creation remain in the same transaction.

**Assessment:** B6.1 is implemented in the pushed source. Its core invariants are represented correctly: deterministic legacy ordering, a persisted monotonic counter, serialized allocation, and stable sequence identity across Evidence upserts.

## C. Review notes and non-blocking cleanup

1. **Redundant unique indexing.** The rebuilt table declares `store_sequence INTEGER NOT NULL UNIQUE`, which causes SQLite to create an automatic unique index. The migration then creates a second named unique index on the same column. This is redundant storage and write overhead. Prefer either retaining the table-level `UNIQUE` constraint and checking for its autoindex, or removing the inline `UNIQUE` and keeping the named index. The current implementation still enforces uniqueness.
2. **Migration compatibility.** The migration uses `ROW_NUMBER()`, which requires SQLite 3.25.0 or newer. Confirm the project's minimum supported SQLite runtime before declaring compatibility with older Python distributions.
3. **One-time table rebuild.** The first connection to a legacy database performs a full table rebuild. This is an expected one-time migration cost, but it should be exercised against a populated legacy database in the deferred test pass.
4. **Existing list behavior is unchanged.** The legacy `list()` method still orders by `rowid` and performs the resource-reference filter in Python. That is outside B6.1 and remains to be replaced or supplemented by the bounded page API in B6.2.
5. **Formatting only.** There are a few whitespace/import-order nits around the new methods; they do not affect the sequence semantics.

No blocking source-level defect was identified in the reviewed B6.1 path. The migration and concurrent-writer behavior remain unverified until tests are run.

## D. B6 status after this review

| Work item | Current branch status | Remaining gate |
|---|---|---|
| B6.1 — Sequence schema migration and allocation | Implementation present | Test legacy migration, idempotence, concurrent allocation, and upsert preservation |
| B6.2 — Bounded keyset page API | Not implemented | Add SQL-bounded, thread-scoped page reads using `store_sequence` and optional status left join |
| B6.3 — Thread enumeration and high-water capture | Not implemented | Add thread enumeration and fixed per-thread high-water capture |
| B6.4 — Durable checkpoints | Not implemented | Add checkpoint schema and read/write API with cursor/high-water state |
| B6.5 — Resumable backfill runner | Not implemented | Add page processing, missing-status detection, retry behavior, and conservative checkpoint advancement |

## E. Updated next work order

1. Proceed to **B6.2 — bounded keyset page API**. Keep page reads thread-scoped, apply filters and limits in SQL, order by `store_sequence`, and return the stored sequence alongside the EvidenceRecord and optional indexing status.
2. Implement B6.3 high-water capture and thread enumeration after the page contract is settled.
3. Implement B6.4 durable checkpoints.
4. Implement B6.5 backfill orchestration and page-level checkpoint rules.
5. Run the deferred B4–B6 focused tests after the code patches are complete.
6. Only after B4–B6 are validated, proceed to B7 shared capability-flow integration.

**Current conclusion:** B4 and B5 source implementations are present but remain untested. B6.1 is now implemented but untested. B6.2–B6.5 remain outstanding. B7 remains deliberately deferred. The EvidenceStore remains authoritative; dense and lexical indexes remain rebuildable projections. No tests were run and no runtime wiring was changed during this review.

---

# 84.28 R1.6-B B6.2 Repository Review — Page API Present, Import Cycle Must Be Fixed

**Status:** Read-only review of the pushed branch `domain-expansion/knowledge-and-self-improvement-design` — December 12, 2026. This section supersedes the B6.2 status and next-work-order statements in Sections 84.26–84.27. Source was inspected; no tests were run and no implementation code was changed during this review.

## A. Files reviewed

- `agents/terminal/evidence/sqlite_store.py` — blob `084309dd931fedddfdfda2a44d476396704d79f2`
- `agents/terminal/evidence/store.py` — blob `36ebee72eba72e7bcb0b31309dee15ca6102b6f4`
- `agents/terminal/evidence/models.py`
- This design report — prior blob `aa1031fddd57094692ed66547caba84bed243f98`

## B. B6.2 — Bounded page API is present in source

The current source adds the following contract types in `evidence/store.py`:

- `EvidenceIndexingStatus`: dense and lexical status/error fields and update timestamp.
- `EvidencePageItem`: `store_sequence`, `EvidenceRecord`, and optional `indexing_status`.

The `EvidenceStore` protocol now declares `get_page()` with:

- mandatory `thread_id`;
- exclusive `after_sequence` cursor;
- optional inclusive `through_sequence` upper bound;
- optional `resource_ref` and `tool_name` filters;
- bounded `limit`.

The SQLite implementation in `sqlite_store.py` now includes:

1. An async `get_page()` wrapper with cursor/upper-bound validation and a maximum page size of 500.
2. A synchronous `_get_page_sync()` implementation.
3. SQL predicates for thread, sequence cursor, optional high-water bound, tool name, and resource reference.
4. A `LEFT JOIN` to `evidence_indexing_status`, so Evidence rows without status are retained and represented with `indexing_status=None`.
5. Ascending `store_sequence` ordering and SQL `LIMIT`, with only the selected page materialized into Python.
6. A corresponding process-local `InMemoryEvidenceStore.get_page()` implementation, with process-local sequence allocation and no persisted indexing status.

**Assessment:** The intended B6.2 page behavior is represented in the current source. However, the implementation has a blocking module import cycle (see Section C), so B6.2 should be treated as **written but not integration-ready** until that is fixed and import behavior is verified.

## C. Blocking issue — circular import between store modules

Current imports create this cycle:

- `sqlite_store.py` imports `EvidenceIndexingStatus` and `EvidencePageItem` from `evidence.store`.
- `evidence.store` imports `MAX_EVIDENCE_PAGE_SIZE` from `evidence.sqlite_store`.

When either module is imported first, Python may encounter the other module while it is only partially initialized. In particular, importing `sqlite_store.py` starts importing `store.py`, which then tries to import `MAX_EVIDENCE_PAGE_SIZE` from the still-initializing `sqlite_store.py`. That name has not yet been defined at the point the import is attempted.

**Required correction:** Move `MAX_EVIDENCE_PAGE_SIZE` into `evidence/store.py` (the contract-owning module) or a separate dependency-neutral constants module. Then have `sqlite_store.py` import the constant and the shared dataclasses from `store.py`. Do not make `store.py` depend on the SQLite implementation.

This is a source-level dependency defect identified by inspection; it has not been confirmed by running an import or test.

## D. Additional review notes

1. **JSON1 dependency.** The resource-reference predicate uses SQLite `json_each(e.record_json, '$.resource_refs')`. This correctly keeps filtering inside SQL, but requires SQLite JSON functionality. Confirm availability in the supported Python/SQLite runtime during the deferred test phase.
2. **In-memory validation parity.** The SQLite method explicitly rejects booleans and non-integers for sequence cursors. The in-memory implementation only checks whether the values are less than zero; values such as booleans or strings can therefore behave differently or raise incidental Python errors. Align its validation with the SQLite method.
3. **Thread ID validation parity.** SQLite validates `thread_id`; the in-memory `get_page()` does not. Align behavior with the shared EvidenceStore contract.
4. **Missing status behavior.** The SQLite `LEFT JOIN` correctly distinguishes a missing status row from a row whose dense/lexical states are pending. This is important for backfill reconciliation.
5. **Page cursor semantics.** The query uses `store_sequence > after_sequence` and, when supplied, `store_sequence <= through_sequence`. The upper bound is intentionally ready for B6.3; B6.2 itself does not capture a high-water mark.
6. **Legacy `list()` unchanged.** The existing `list()` still uses `rowid` and Python-side resource filtering. B6.2 adds a new page API; it does not silently change the behavior of existing callers.

## E. Updated B6 status

| Work item | Current branch status | Remaining gate |
|---|---|---|
| B6.1 — Sequence migration and allocation | Implemented in source | Deferred migration/idempotence/concurrency/upsert tests |
| B6.2 — Bounded keyset page API | Implemented in source; blocked by circular import | Fix dependency direction; align in-memory validation; verify JSON1 and query behavior |
| B6.3 — Thread enumeration and high-water capture | Not implemented | Add enumeration and fixed per-thread high-water capture |
| B6.4 — Durable checkpoints | Not implemented | Add durable checkpoint schema and read/write contract |
| B6.5 — Resumable backfill runner | Not implemented | Add page processing, missing-status handling, retry and conservative checkpoint advancement |

## F. Next work order

1. Fix the B6.2 import cycle by moving the page-size constant out of `sqlite_store.py` and keeping the dependency direction `sqlite_store -> store`, never `store -> sqlite_store`.
2. Align `InMemoryEvidenceStore.get_page()` input validation with SQLite.
3. Once the user has completed the remaining code patches, run the deferred import and B4–B6 focused tests, including JSON1 support and page boundary/filter/status cases.
4. Then proceed to B6.3 thread enumeration and high-water capture.
5. Continue with B6.4 checkpoints and B6.5 resumable backfill.
6. Keep B7 runtime integration deferred until B4–B6 are implemented and validated.

**Current conclusion:** B6.1 and B6.2 have source implementations. B6.2 has a blocking circular import that must be corrected before it is considered integration-ready. Neither B6.1 nor B6.2 has been test-validated. B6.3–B6.5 remain outstanding; B7 remains deliberately deferred. The EvidenceStore remains authoritative, and dense/lexical indexes remain rebuildable projections. No tests were run and no runtime wiring was changed during this review.



---

# 84.29 R1.6-B B6.2 Follow-up Review and B6.3 Implementation — Thread Enumeration and High-Water Capture

**Status:** Source review and implementation on `domain-expansion/knowledge-and-self-improvement-design` — December 12, 2026. No tests were run, in accordance with the deferred test phase. The known `store.py` / `sqlite_store.py` dependency cycle is intentionally left for the user to resolve.

## A. B6.2 follow-up review

The latest source was reviewed after the in-memory validation changes. The two requested parity fixes are present in `InMemoryEvidenceStore.get_page()`:

- `after_sequence` and `through_sequence` reject booleans, non-integers, and negative values, matching SQLite's strict cursor validation.
- `thread_id` must be a non-empty string, matching the SQLite implementation.

The method also retains the bounded page-size check and the existing exclusive-lower/inclusive-upper cursor semantics.

**Remaining known issue:** the module dependency cycle remains present in the current import graph. This is deliberately not changed in this implementation because the user has taken ownership of that correction. B6.2 must not be treated as import-validated until that work and the deferred test pass are complete.

## B. B6.3 contract

B6.3 adds a read-only EvidenceStore operation that returns one high-water boundary for every thread containing Evidence:

`list_thread_high_water_marks() -> list[EvidenceThreadHighWaterMark]`

Each immutable `EvidenceThreadHighWaterMark` contains:

- `thread_id`: the LangGraph thread whose Evidence is included;
- `high_water_sequence`: the maximum persisted `store_sequence` for that thread at capture time.

The returned list is sorted by `thread_id` for deterministic enumeration. Threads without Evidence are omitted because there is no Evidence sequence to backfill.

## C. SQLite implementation

`SQLiteEvidenceStore.list_thread_high_water_marks()` delegates the synchronous database operation through `asyncio.to_thread`, preserving the asynchronous store interface.

The synchronous implementation uses one grouped SQL statement:

```sql
SELECT
    thread_id,
    MAX(store_sequence) AS high_water_sequence
FROM evidence_records
GROUP BY thread_id
ORDER BY thread_id ASC
```

This gives the caller a consistent statement-level database snapshot of thread IDs and their maximum sequence values. The resulting per-thread high-water value can be passed to B6.2's `get_page(through_sequence=...)` on every page for that thread. Evidence inserted after the snapshot receives a greater workspace-wide sequence and is excluded from that thread's bounded backfill.

The operation does not mutate Evidence, indexing status, or runtime state.

## D. In-memory implementation

`InMemoryEvidenceStore` implements the same protocol by computing the maximum sequence from each non-empty thread's sequence map and returning the results sorted by thread ID. This remains a process-local implementation; it does not claim persistence across process restarts.

## E. Files and reviewed revisions

- `agents/terminal/evidence/store.py` — B6.2 validation parity plus `EvidenceThreadHighWaterMark`, protocol method, and in-memory implementation. Blob: `feb06c85b81d66d365b7b3ce3f7a46aae9b47f81`.
- `agents/terminal/evidence/sqlite_store.py` — SQLite high-water capture API and grouped query. Blob: `57407194b5b0eff765f11b4936942156e8cd854b`.

## F. Updated B6 status and next work order

| Work item | Current source status | Remaining gate |
|---|---|---|
| B6.1 — Monotonic sequence migration/allocation | Implemented | Deferred migration, idempotence, concurrency, and upsert tests |
| B6.2 — Bounded keyset page API | Implemented; in-memory validation parity fixes present | User-owned import-cycle correction; deferred query/JSON1/page tests |
| B6.3 — Thread enumeration and high-water capture | Implemented in SQLite and in-memory stores | Deferred snapshot/concurrent-insert and protocol tests |
| B6.4 — Durable per-thread checkpoints | Not implemented | Add checkpoint schema and read/write contract |
| B6.5 — Resumable backfill runner | Not implemented | Add bounded page processing, missing-status handling, retry, and conservative checkpoint advancement |
| B7 — Runtime indexing integration | Deliberately deferred | Only after B4–B6 implementation and validation |

**Current conclusion:** B6.1–B6.3 now have source implementations, but remain unvalidated. B6.2's import cycle is still outstanding and is explicitly assigned to the user. Next is B6.4 durable checkpoints, followed by B6.5 resumable backfill. B7 remains deferred. No tests were run and no runtime wiring was changed.


---

# 84.30 R1.6-B B6.4–B6.5 Repository Review — Durable Checkpoints and Resumable Backfill

**Status:** Read-only implementation review of the pushed branch domain-expansion/knowledge-and-self-improvement-design — December 13, 2026. The B6.3 in-memory high-water return correction, B6.4 checkpoint implementation, and B6.5 backfill runner are present in the inspected branch. No tests were run, no runtime integration was performed, and no implementation code was changed during this review. This section supersedes the outstanding-work statements for B6.2–B6.5 in Sections 84.27–84.29.

## A. Files and revisions reviewed

- agents/terminal/retrieval/backfill_runner.py — blob d41c30684f10144d0735d077d60522ee95d9b8c2.
- agents/terminal/evidence/store.py — blob 2de62290514cd52d0ae0c46b4e3a1fd38ba13cb6.
- agents/terminal/evidence/sqlite_store.py — blob 6155551450de58940ef4b484b4c1fbe9941d2e78.
- agents/terminal/retrieval/indexing_coordinator.py — inspected on the same branch.
- This design report — prior blob 55a290693c966b7a4b64e2474a82a916418fa5dc.

## B. B6.2 and B6.3 follow-up verification

The current dependency direction is now correct:

- evidence/store.py owns MAX_EVIDENCE_PAGE_SIZE, the shared Evidence page/status/checkpoint dataclasses, and the EvidenceStore protocol.
- evidence/sqlite_store.py imports those contracts from evidence.store.
- evidence.store no longer imports the SQLite implementation.

The previously recorded store.py / sqlite_store.py circular-import issue is therefore resolved in the inspected branch source. This is source inspection only; import behavior remains part of the deferred test phase.

The B6.3 in-memory list_thread_high_water_marks() now returns the sorted snapshots from inside the method. The earlier misplaced, unreachable return is corrected in the pushed branch.

## C. B6.4 — Durable checkpoint review

The SQLite store contains the evidence_backfill_checkpoints table and the corresponding read, initialize, and save operations.

Verified source properties:

1. Checkpoints are keyed by thread_id.
2. Initialization uses a transaction with BEGIN IMMEDIATE and INSERT ... ON CONFLICT DO NOTHING, so an existing checkpoint is retained rather than reset.
3. An existing checkpoint retains its original high_water_sequence.
4. Saving rejects a changed high-water boundary and a cursor that moves backwards.
5. A completed checkpoint cannot transition back to an unfinished state.
6. A checkpoint cannot be marked completed while its cursor is below its high-water sequence.
7. The in-memory store also has process-local checkpoint operations, but it is not a durable substitute for the SQLite implementation.

**Assessment:** B6.4's durable checkpoint contract is present and the invariants required by the runner are enforced in the SQLite source. It remains untested.

## D. B6.5 — Resumable backfill runner review

The new EvidenceBackfillRunner is present in retrieval/backfill_runner.py. It processes threads sequentially and pages each thread using the captured high-water boundary.

The review checked the following behaviors against the current store and coordinator implementations:

1. **Failed checkpoint resume.** A failed checkpoint is reloaded on the next run. The runner moves it back to in_progress without changing its original high-water boundary or cursor, then resumes from the saved cursor.
2. **Conservative cursor advancement.** The cursor is saved only after page processing returns successfully, all submitted Evidence IDs have exactly one corresponding coordinator outcome, both projections have terminal indexed or skipped outcomes, and status persistence reports no errors.
3. **Partial status persistence.** The coordinator records per-Evidence status-persistence errors. The runner treats any such error as a page failure and does not advance the cursor. Status rows that did persist can be reused on retry; items without terminal persisted status are submitted again.
4. **Restart after a completed page.** The next page is requested strictly after the durable cursor. If a process stops after status writes but before cursor persistence, the same page is retried; the indexing coordinator and indexers use upsert-style projection operations, making this retry strategy compatible with idempotent indexing.
5. **Completed checkpoint.** A completed checkpoint is returned as completed without reprocessing. Its original high-water boundary is retained; Evidence added after that snapshot is outside this backfill run.
6. **Empty page handling.** An empty page is accepted only when the cursor equals the checkpoint high-water sequence. An empty page below the high-water boundary is treated as an inconsistency and the thread is marked failed.
7. **Thread isolation.** Exceptions are caught per thread, and the outer loop continues to process subsequent high-water marks.
8. **Authoritative store and status consistency.** Construction requires the coordinator's status_store to be the exact same object as the runner's evidence_store, and requires that store to implement update_indexing_status(). This correctly excludes the current InMemoryEvidenceStore, which does not persist indexing status, from this durable runner.
9. **Bounded work.** The configured page size is validated against MAX_EVIDENCE_PAGE_SIZE; the store query uses the page limit and fixed high-water boundary.

**Assessment:** No blocking source-level correctness defect was identified in B6.5. The implementation follows the intended conservative-resume contract. This is not test validation.

### B6.5 configured-page-size hardening — applied

After the source review, the runner was hardened in commit 6c65e900303d10f0407fb3b26f302a9157bdb5a1. The call to _validate_page() now passes the runner instance's configured self.page_size, and _validate_page() rejects a returned page larger than that configured limit. The global MAX_EVIDENCE_PAGE_SIZE guard remains as a second defensive boundary.

This protects the runner contract even if an alternate or faulty EvidenceStore implementation ignores the requested page limit. The change is source-reviewed but remains untested.

## E. Snapshot and operational boundary

The runner captures the thread high-water list once at the beginning of run(). Each thread's checkpoint preserves its first captured high-water boundary across retries. Therefore:

- Evidence at or below the captured per-thread boundary belongs to this backfill.
- Evidence added after that boundary is intentionally excluded from that checkpoint's run.
- A completed checkpoint will not automatically reopen to include later Evidence.

This is appropriate for a bounded historical backfill. It also means ongoing/new Evidence must be covered by the later B7 runtime indexing integration or by a deliberately defined subsequent backfill generation. B7 remains deferred until B4–B6 are validated.

## F. Updated R1.6-B implementation status

| Work item | Current branch source status | Remaining gate |
|---|---|---|
| B4 — Indexing coordinator | Implemented | Deferred focused tests |
| B5 — Durable indexing status | Implemented in SQLite | Deferred persistence and failure-path tests |
| B6.1 — Monotonic sequence migration/allocation | Implemented | Deferred migration, idempotence, concurrency, and upsert tests |
| B6.2 — Bounded keyset page API | Implemented; import-cycle dependency direction corrected | Deferred import, query, JSON1, page-boundary, filter, and status-join tests |
| B6.3 — Thread enumeration/high-water capture | Implemented in SQLite and in-memory stores; return-placement correction present | Deferred snapshot and concurrent-insert tests |
| B6.4 — Durable per-thread checkpoints | Implemented in SQLite and in-memory stores | Deferred initialization, resume, monotonicity, and terminal-state tests |
| B6.5 — Resumable backfill runner | Implemented and source-reviewed | Deferred runner recovery, partial-status, page-boundary, and thread-isolation tests |
| B7 — Runtime indexing integration | Deliberately deferred | Only after B4–B6 implementation and validation |

## G. Next work order

1. The B6.5 configured-page-size hardening is now applied; no further B6.5 code patch is currently identified by this review.
2. Finish any remaining R1.6-B code patches. Do not begin B7 runtime wiring yet.
3. Once the code-patch phase is declared complete, run the deferred B4–B6 focused tests. Include at least:
   - module import checks, including the former circular-import path;
   - sequence migration, monotonic allocation, idempotent upsert, and concurrent allocation;
   - page ordering, exclusive cursor, inclusive high-water boundary, filters, maximum/configured page limits, and missing-status LEFT JOIN behavior;
   - high-water snapshot behavior when Evidence is inserted during a backfill;
   - checkpoint initialization, immutable high-water, monotonic cursor, failed-to-in-progress resume, and completed-state protection;
   - runner restart after a page's status writes but before cursor persistence;
   - partial status-persistence failure and retry of only non-terminal Evidence;
   - dense/lexical failure and idempotent retry;
   - empty page below versus at the high-water boundary;
   - one failed thread not preventing later threads from processing;
   - completed-checkpoint restart behavior and Evidence arriving after the captured snapshot.
4. Fix any failures and rerun the focused B4–B6 suite until the complete set passes.
5. Only then proceed to B7 shared capability-flow integration, preserving the invariant that indexing failures never invalidate persisted Evidence or turn a successful capability execution into a failure.
6. Keep R1.7 retrieval evaluation and R1.8 retrieval orchestration as later, separate work; R1.6-B is the agent-facing indexing/backfill substrate, not retrieval evaluation.

**Current conclusion:** B4, B5, and B6.1–B6.5 now have source implementations in the inspected branch. B6.2's earlier import-cycle defect and B6.3's misplaced-return defect are corrected in the pushed source. B6.5 passes source review with no blocking issue identified; the configured-page-size defensive check has since been applied in commit 6c65e900303d10f0407fb3b26f302a9157bdb5a1 and remains untested. The entire B4–B6 implementation remains unvalidated because tests are still deferred. B7 remains deliberately deferred. No tests were run and no runtime wiring was changed.

---

# 84.31 R1.6-B B4–B6 Implementation Audit — Test Suite Passing, B7 Gate Review

**Status:** Source audit of branch `domain-expansion/knowledge-and-self-improvement-design` — December 13, 2026. The user reports that the focused Evidence/retrieval test suite passes after the B6.5 runner tests were added. This review inspected the current pushed source and test files; tests were not independently executed as part of this audit. No runtime integration was performed.

This section supersedes the remaining test-deferred statements in Section 84.30. It records the B4–B6 source audit and the user-reported test result. It does not claim that the real dense/lexical backends have been exercised in a production workspace or that B7 has been implemented.

## A. Files reviewed

- `agents/terminal/evidence/models.py`
- `agents/terminal/evidence/store.py`
- `agents/terminal/evidence/sqlite_store.py`
- `agents/terminal/retrieval/backfill_runner.py`
- `agents/terminal/retrieval/indexing_coordinator.py`
- `agents/terminal/retrieval/contracts.py`
- `agents/terminal/retrieval/search_document.py`
- `agents/terminal/retrieval/dense_retriever/dense_indexer.py`
- `agents/terminal/retrieval/lexical_retriever/lexical_indexer.py`
- `agents/terminal/retrieval/lexical_retriever/lexical_sqlite.py`
- `agents/terminal/evidence/test_sqlite_store.py`
- `agents/terminal/retrieval/test_backfill_runner.py`
- `agents/terminal/retrieval/lexical_retriever/test_lexical_indexer.py`

## B. B4 — Indexing coordinator audit

The current `EvidenceIndexingCoordinator` is the correct coordination boundary for agent-facing indexing:

1. It accepts already-persisted `EvidenceRecord` objects and an explicit thread/workspace scope.
2. It builds and validates SearchDocuments before dispatching projection writes.
3. It treats an empty projection as `SKIPPED` for both dense and lexical indexes.
4. It attempts dense and lexical indexing independently; one projection's exception does not prevent attempting the other.
5. It checks the returned document count against the validated projection batch.
6. It emits one typed outcome per EvidenceRecord and separately collects status-persistence errors.
7. The batch-level failure model is explicit: a failed indexer batch marks all eligible Evidence in that batch failed for that projection. Deterministic document IDs and upsert semantics make retrying the batch viable.

**Assessment:** B4's implementation and failure-isolation contract are present. The coordinator remains the intended entry point; callers should not bypass it and independently invoke the two indexers for the same Evidence batch.

## C. B5 — Durable indexing-status audit

The SQLite Evidence store maintains a separate status row for each EvidenceRecord, with independent dense and lexical states and bounded error text.

Verified properties:

- New Evidence and its initial pending status row are written in the same SQLite transaction.
- Status updates validate the requested states and bound stored error strings to 2,000 characters.
- A missing historical status row can be created for an existing EvidenceRecord without resetting an existing status.
- The update path rejects status writes for a nonexistent EvidenceRecord, preventing normal API use from creating orphan status rows.
- The B6 page query uses a `LEFT JOIN`, so historical Evidence with no status row remains visible to backfill as unindexed.
- Dense and lexical status fields can be updated independently.

**Assessment:** B5's durable status and historical reconciliation requirements are represented in source.

## D. B6.1–B6.3 — Sequence, pagination, and high-water audit

The current SQLite implementation uses a workspace-database-wide persisted `store_sequence`.

- Legacy rows receive deterministic sequence values ordered by `created_at`, `thread_id`, and `evidence_id`.
- New sequence allocation is serialized with `BEGIN IMMEDIATE` and a persisted metadata counter.
- Evidence upserts preserve the original sequence.
- `get_page()` uses an exclusive lower cursor, an optional inclusive high-water bound, SQL-side thread/tool/resource filters, ascending sequence order, and SQL `LIMIT`.
- The status `LEFT JOIN` does not filter out Evidence that has no status row.
- Resource filtering uses SQLite `json_each`; the user's passing local test run provides environment-level test evidence for this query path.
- Thread high-water marks are captured by one grouped SQL query and returned in stable thread order.

**Assessment:** B6.1–B6.3 are implemented with the intended bounded keyset semantics. A backfill checkpoint's high-water boundary is a snapshot: later Evidence is intentionally excluded from that checkpoint and must be covered by subsequent runtime indexing or a separately defined backfill generation.

## E. B6.4–B6.5 — Checkpoint and runner audit

The SQLite checkpoint implementation and runner preserve the conservative-resume contract:

1. Checkpoint creation is idempotent and does not replace an existing snapshot boundary.
2. The high-water sequence is immutable for a checkpoint.
3. The cursor cannot move backwards or exceed the high-water sequence.
4. A checkpoint cannot become completed before reaching its high-water sequence; completed state cannot regress.
5. The runner captures thread high-water marks once per run and processes each thread sequentially.
6. It skips Evidence whose dense and lexical statuses are both terminal (`indexed` or `skipped`).
7. It requires exactly one coordinator outcome for every submitted EvidenceRecord and requires both projections to be terminal.
8. It checks `status_persistence_errors` explicitly before saving the page cursor.
9. The cursor advances only after the page has been processed and status persistence has succeeded.
10. A failure is recorded per thread; later threads continue. A failed checkpoint can resume from its durable cursor.
11. An empty page below high-water is treated as an inconsistency, not success.
12. The configured page-size check protects the runner even if an alternate EvidenceStore implementation ignores the requested page limit.

**Assessment:** B6.4–B6.5 implement the required durable checkpoint and retry behavior. The runner's sequential loop isolates failures between threads; it does not provide a distributed lease or exclusive lock against two independent runner processes targeting the same workspace database. Operationally, run one backfill runner per workspace database at a time. Upsert-based indexing makes replay safe, but concurrent-run coordination is not claimed by this phase.

## F. Test status

The user reports that all tests pass after adding the three additional B6.5 runner tests to `agents/terminal/retrieval/test_backfill_runner.py`.

The added tests cover:

- rejection of a page larger than the configured page size;
- no cursor advancement when a projection outcome is failed;
- retrying a page after a transient indexing failure.

The existing runner tests also cover bounded paging, failed-checkpoint resume, completed-checkpoint skipping, thread isolation, status-persistence failure, empty-page failure, terminal-status skipping, and same-store enforcement. The SQLite store tests cover sequence allocation/migration, page semantics, status joins, high-water enumeration, and checkpoint invariants.

**Validation qualification:** This is a user-reported passing test run, not an independently reproduced run in this review. The focused tests validate the contracts represented by the test doubles and SQLite store. They do not, by themselves, establish production-scale behavior or a full end-to-end run against configured external embedding and vector services.

## G. Non-blocking contract and cleanup notes

These are recorded for clarity; none invalidates the current B4–B6 test result.

1. **Status-store protocol typing.** `EvidenceBackfillRunner` is annotated against `EvidenceStore` but also requires `update_indexing_status()` at runtime. The current `EvidenceStore` protocol does not declare that method; the coordinator has a separate `IndexingStatusStore` protocol. The SQLite implementation satisfies the requirement, while `InMemoryEvidenceStore` intentionally does not. Keep the durable runner on SQLite. A future type-contract cleanup could express the runner's combined store requirement explicitly.
2. **Report success semantics.** `EvidenceIndexingReport.successful` reflects projection outcomes and does not include `status_persistence_errors`. The backfill runner correctly checks the latter separately. Any B7 caller must also inspect status-persistence errors, while still preserving the capability's successful result if indexing/status persistence fails.
3. **Direct indexer empty-projection asymmetry.** The coordinator consistently maps a zero-document Evidence projection to `SKIPPED`. The direct Evidence-based dense and lexical indexer methods do not have identical behavior for a non-empty Evidence batch containing an empty projection. Continue using the coordinator as the agent-facing path so this policy is centralized.
4. **In-memory store boundary.** `InMemoryEvidenceStore` provides process-local pagination and checkpoints but has no durable indexing-status persistence. It is not a supported backfill-runner store.
5. **Minor cleanup.** The in-memory store source contains an unreachable return after `save_backfill_checkpoint()`. It has no effect on behavior and can be removed during a future cleanup-only patch.

## H. B4–B6 status and B7 readiness

| Work item | Audited status | Conclusion |
|---|---|---|
| B4 — Indexing coordinator | Implemented; user reports focused tests pass | Validated for the covered contracts |
| B5 — Durable indexing status | Implemented in SQLite; user reports focused tests pass | Validated for the covered contracts |
| B6.1 — Sequence migration/allocation | Implemented; SQLite tests reported passing | Validated for the covered contracts |
| B6.2 — Bounded page API | Implemented; pagination/filter/status-join tests reported passing | Validated for the covered contracts |
| B6.3 — Thread enumeration/high-water capture | Implemented; high-water tests reported passing | Validated for the covered contracts |
| B6.4 — Durable checkpoints | Implemented; checkpoint tests reported passing | Validated for the covered contracts |
| B6.5 — Resumable backfill runner | Implemented; runner tests reported passing | Validated for the covered contracts |
| B7 — Runtime indexing integration | Not implemented | Next phase; keep deferred until its integration contract is reviewed |

**Audit conclusion:** B4, B5, and B6.1–B6.5 have passed the reported focused test suite and the source audit found no blocking defect in their intended single-runner execution model. The EvidenceStore remains authoritative; dense and lexical indexes remain rebuildable projections. B7 may now be planned at the shared post-persistence capability boundary. Indexing and status-persistence failures must remain best-effort and must never turn a successfully persisted EvidenceRecord or successful capability execution into a failure.

R1.7 retrieval evaluation and R1.8 retrieval orchestration remain separate later phases. This audit does not implement B7, change runtime architecture, or claim production-backend end-to-end validation.



---

# 84.32 R1.6-B B7 Shared Capability-Flow Indexing Integration — Implementation Audit

**Status:** Implementation and source audit of branch `domain-expansion/knowledge-and-self-improvement-design` — December 14, 2026. B7 is implemented at the shared capability-execution boundary. The user reports that the added B7 tests pass. The current source and test files were inspected for this report update; tests were not independently executed here. This section supersedes the B7 “not implemented / next phase” status in Section 84.31. It does not claim a production-backend end-to-end run against live embedding and vector services.

## A. B7 objective and accepted integration boundary

B7 connects the existing `EvidenceIndexingCoordinator` to normal capability execution so newly persisted Evidence is indexed during live agent operation.

The integration is placed in `execute_selected_capability()` in `agents/terminal/agentic_loop/agentic_loop_operations.py`, immediately after `retain_agentic_loop_evidence()` returns a persisted `EvidenceRecord`. This is the shared capability-execution operation used by the relevant execution paths; B7 does not add a second graph-specific indexing path or restructure the runtime graph.

The ordering is intentional:

1. The capability returns successfully.
2. The original result is retained as Evidence.
3. The returned persisted EvidenceRecord is associated with the ToolResultRecord.
4. The indexing coordinator is invoked for that persisted record.
5. Indexing/reporting failures are isolated from the capability outcome.

If Evidence persistence raises or returns no record, indexing is not invoked. The capability's successful return remains a successful capability return even when Evidence persistence or indexing cannot complete.

## B. Workspace-aware indexing composition

New module: `agents/terminal/agentic_loop/indexing.py`.

The module provides:

- `create_workspace_indexing_coordinator(workspace_root)`, which resolves the workspace and binds the coordinator's status store to that workspace's authoritative EvidenceStore;
- `index_persisted_evidence(...)`, which passes already-persisted EvidenceRecords and explicit thread/workspace scope to `EvidenceIndexingCoordinator`;
- process-cached, workspace-independent composition for the deterministic document builder, Qwen3 embedding provider, dense indexer, and lexical indexer.

Workspace-specific Evidence/status persistence is not shared across coordinators: each workspace coordinator obtains its own workspace EvidenceStore. The dense and lexical indexers are invoked through the coordinator, preserving the centralized projection policy, including empty projections being classified as `SKIPPED`.

The integration inspects both failed projection outcomes and `status_persistence_errors`. This is important because `EvidenceIndexingReport.successful` does not include status-persistence errors in its success calculation. Incomplete indexing is logged; the report does not replace the capability result.

## C. Failure isolation and preserved contracts

The inspected implementation preserves the B7 invariants:

- **Evidence remains authoritative.** Indexing receives the EvidenceRecord returned after persistence; it does not index an unpersisted capability payload.
- **Projection attempts are independent.** Dense and lexical indexing remain coordinated by `EvidenceIndexingCoordinator`; one projection failure does not prevent the other from being attempted.
- **Indexing is best-effort.** An exception raised while composing or invoking the indexing path is caught at the capability boundary and logged.
- **Status persistence is separately observed.** The helper logs status-persistence errors even when projection outcomes themselves are successful.
- **Capability outcome is preserved.** The returned `ToolExecutionOutcome` remains `RETURNED`; the original `raw_result` remains the capability result; the ToolResultRecord retains the persisted Evidence ID when one exists.
- **Evidence persistence failure is distinct.** A persistence exception is recorded as an Evidence-storage error, but does not rewrite a capability that actually returned successfully.
- **No indexing without persisted Evidence.** A missing EvidenceRecord skips the indexing call.
- **No runtime-graph redesign or automatic retrieval policy was introduced.** B7 adds indexing after Evidence persistence; it does not invoke retrieval before reasoning steps.

## D. Files reviewed

- `agents/terminal/agentic_loop/indexing.py` — workspace-aware coordinator composition and best-effort indexing helper.
- `agents/terminal/agentic_loop/agentic_loop_operations.py` — shared post-persistence integration in `execute_selected_capability()`.
- `agents/terminal/retrieval/indexing_coordinator.py` — existing coordinator contract used by the integration.
- `agents/terminal/agentic_loop/test_agentic_loop_indexing.py` — capability-boundary integration tests.
- `agents/terminal/retrieval/test_runtime_indexing_integration.py` — projection independence, status failure, workspace binding, and skipped-projection tests.

## E. B7 test coverage and reported result

The added capability-boundary tests cover:

1. Evidence persistence occurs before indexing, and the exact persisted EvidenceRecord is passed to the indexing helper.
2. An indexing exception does not change the successful capability outcome, Evidence ID, or original raw result.
3. Evidence persistence failure skips indexing and preserves the successful capability result while recording the Evidence-storage error.
4. A missing persisted EvidenceRecord skips indexing without fabricating an Evidence-storage error.

The coordinator/workspace integration tests cover:

1. Dense and lexical projections both succeeding.
2. Dense failing while lexical succeeds.
3. Lexical failing while dense succeeds.
4. Both projections failing.
5. Status-persistence failure being reported separately from projection success.
6. Distinct workspace coordinators binding distinct authoritative Evidence/status stores and routing both indexers to the correct workspace.
7. An empty searchable projection being marked `SKIPPED`, with neither indexer invoked and skipped status persisted.

**Test status:** The user reports that the added B7 tests pass. This report records that as user-reported validation; tests were not independently run during this source audit. The available tests establish the tested integration and failure-isolation contracts, but do not establish a production end-to-end run using live Ollama embedding and configured vector services.

## F. Non-blocking validation notes

1. **Shared component lifecycle and concurrency:** `_shared_indexing_components()` is process-cached and its source docstring describes the embedding client/indexers as safe to reuse concurrently. The reviewed B7 tests verify workspace isolation and routing, not concurrent load or explicit asynchronous client shutdown. Treat those lifecycle/concurrency properties as not independently stress-tested by B7's reported tests; do not infer a production guarantee from the cache or docstring alone.
2. **Projection retry policy:** B7 invokes the coordinator for each newly persisted EvidenceRecord. It does not change B6's conservative backfill checkpoint/retry policy. Deferred improvement F1 remains deferred.
3. **Production backend boundary:** No production-workspace end-to-end execution with live embedding/vector services is claimed here.
4. **R1.4-G qualification:** B7 does not retroactively waive or satisfy the separately recorded R1.4-G lexical end-to-end test gate; that historical gate remains explicitly waived.

## G. Updated R1.6-B status

| Work item | Current status | Conclusion |
|---|---|---|
| B4 — Indexing coordinator | Implemented; focused tests user-reported passing | Complete for the covered contracts |
| B5 — Durable indexing status | Implemented in SQLite; focused tests user-reported passing | Complete for the covered contracts |
| B6.1–B6.3 — Sequence, bounded pagination, and high-water capture | Implemented; focused tests user-reported passing | Complete for the covered contracts |
| B6.4–B6.5 — Durable checkpoints and resumable backfill | Implemented; focused tests user-reported passing | Complete for the covered contracts |
| B7 — Shared capability-flow indexing integration | Implemented; added tests user-reported passing | Complete for the covered integration contracts; production-backend E2E not claimed |

**B7 conclusion:** The shared capability-flow integration is implemented and the user reports its added tests pass. Newly persisted Evidence is handed to the existing coordinator after persistence, with workspace-specific status storage, independent dense/lexical projection handling, separate observation of status-persistence errors, and best-effort failure isolation. The original successful capability outcome and result remain authoritative. B7 is closed for its defined code and test contracts, subject to the validation qualifications above.

**Next boundary:** Continue the remaining R1.6 agent-facing retrieval service/capability work as a separate work item. R1.7 evaluation and R1.8 retrieval-trigger/orchestration remain later, separate phases. Deferred improvement F1 remains deferred. The healthy runtime graph is unchanged.


---

# 84.33 Post-B7 Discussion — Closure Correction and Runtime Context Design

**Status:** Conversation record — December 14, 2026. This section records the discussion after Section 84.32 marked B7 closed. It distinguishes implementation facts, user-approved design direction, assistant proposals, and unresolved questions. No code changes or tests were performed as part of this discussion.

## A. Correction to the B7 closure statement

After Section 84.32 described B7 as “closed for its defined code and test contracts,” the user objected to closing B7. The discussion established an important reporting distinction:

- **Implementation status:** B7's shared capability-flow integration is recorded in Section 84.32 as implemented.
- **Test status:** The user-reported passing tests remain user-reported validation; they were not independently executed during the source audit.
- **Validation boundary:** No production-backend end-to-end run with live embedding and vector services is claimed.
- **Milestone acceptance/closure:** The user's objection means the assistant's declaration of closure must not be treated as user-approved milestone acceptance. Implementation being present and tests being reported as passing do not, by themselves, establish that the user has accepted B7 as closed.

Accordingly, this report retains the implementation and validation facts in Section 84.32 but does not treat B7's milestone closure as confirmed. This correction does not assert that the code was removed or that the implementation itself was rejected. R1.6 remains in progress.

## B. Resuming the previously discussed Runtime Context Schema design

The user asked to continue the Runtime Context Schema design and explicitly corrected an earlier source-path mistake: the current graph entry point is `agents/terminal/runtime_graph.py`, not `agents/terminal/graph.py`. The configured LangGraph export is:

```text
./agents/terminal/runtime_graph.py:runtime_graph
```

The discussion resumed the previously established conceptual separation:

- **`TerminalState`:** evolving task and execution data carried through graph execution.
- **LangGraph runtime context:** dependencies and resources required by graph nodes, supplied through LangGraph's runtime context mechanism.
- **`AgenticLoopContext`:** an existing prompt/LLM-context model; it should not be conflated with or repurposed as the LangGraph runtime context merely because the names are similar.

The proposed LangGraph shape was:

```python
builder = StateGraph(
    TerminalState,
    context_schema=TerminalRuntimeContext,
)
```

Nodes requiring injected dependencies would access them through `Runtime[TerminalRuntimeContext]`. This was discussed as a design direction; no schema implementation was made in this conversation.

## C. Workspace resolution and resource lifetime

A key constraint carried into the discussion is that workspace resolution occurs during task initialization, after graph invocation has begun. Therefore, workspace-specific resources cannot be assumed to be available when the graph is initially invoked. The prior design direction was to resolve/bind workspace resources lazily after task initialization identifies the workspace.

The discussion separated resource lifetimes conceptually:

- **Application-scoped:** workspace-independent dependencies such as the embedding provider and deterministic SearchDocument builder; shared infrastructure may also live at this level, subject to its actual concurrency/lifecycle guarantees.
- **Workspace-scoped:** durable resources associated with a workspace, including authoritative Evidence storage and workspace-specific index namespaces.
- **Invocation-scoped:** mutable operational instances/handles used by one graph invocation, such as an EvidenceStore handle or indexing coordinator, unless their concurrency safety is explicitly established.

This is a lifecycle classification discussed for design. It is not a claim that all corresponding implementation boundaries already exist.

## D. User-approved resource-sharing principle

The user explicitly agreed to the following principle:

> Share durable workspace resources, but isolate mutable execution-scoped resource instances by invocation unless their concurrency safety is explicitly established.

The intended interpretation is:

- Concurrent invocations for the same workspace may access the same durable workspace evidence and index data.
- Mutable operational instances are isolated per invocation by default.
- Sharing an in-memory object is a separate decision from sharing the durable resource it accesses.
- Any move toward shared mutable instances requires explicit evidence of concurrency safety.

This is the design principle accepted in the conversation.

## E. Workspace Resource Provider — proposal, not finalized

The assistant then proposed a Workspace Resource Provider responsible for translating a resolved workspace identity into resources usable by a particular invocation. The proposed responsibilities were:

1. Resolve workspace-associated resource locations/configuration.
2. Obtain access to durable workspace resources.
3. Construct invocation-scoped operational instances.
4. Manage the lifecycle of resources it creates.

A conceptual return bundle was proposed:

```python
@dataclass
class WorkspaceExecutionResources:
    workspace_id: str
    evidence_store: EvidenceStore
    indexing_coordinator: EvidenceIndexingCoordinator
```

An `acquire(workspace, invocation_id)` / `release(resources)` interface was also suggested. These are assistant proposals, not finalized contracts. In particular, the exact resource bundle, method signatures, sync/async behavior, and ownership semantics still require design review.

The assistant recommended that the provider delegate object construction to separate factories rather than combine workspace resolution with subsystem construction. **The user did not decide this question.** The user explicitly chose to hold this point and defer further R1 design until more serious concerns could be discussed.

## F. Current disposition and next discussion boundary

The Runtime Context Schema/resource-provider design is **paused**, not finalized or implemented.

The following are the current recorded positions:

| Topic | Disposition |
|---|---|
| Correct graph entry point | `agents/terminal/runtime_graph.py`; `langgraph.json` exports `runtime_graph` from this module |
| `TerminalState` vs LangGraph runtime context | Existing conceptual separation retained for continued design |
| `AgenticLoopContext` | Keep distinct from LangGraph runtime context |
| Lazy workspace-resource binding after workspace resolution | Existing design direction retained |
| Share durable workspace resources; isolate mutable invocation resources by default | **User-approved principle** |
| Workspace Resource Provider responsibilities | Assistant proposal; not finalized |
| Resource bundle and acquire/release API | Assistant proposal; not finalized |
| Provider delegates construction to factories | Open question; no user decision |
| Further R1 work | **Paused** pending the user's more serious concerns |

No R1.6 retrieval service/capability design, Runtime Context schema implementation, code edits, or tests were undertaken in this discussion. The next step is to hear and account for the user's additional concerns before resuming R1 design. Do not advance the deferred provider/factory question or infer acceptance of the assistant's proposed schema from this record.
