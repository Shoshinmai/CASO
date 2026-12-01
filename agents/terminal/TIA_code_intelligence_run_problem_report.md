# TIA Agentic Loop — Problems Observed During the `code_intelligence` Investigation Run

## 1. Scope

This report records the problems observed in the TIA standalone agentic-loop run whose objective was to trace how the `code_intelligence` capability is registered, exposed to the agent, invoked, and supplied with workspace context.

The report is limited to observed symptoms and weaknesses in that run and its associated prompt/runtime inspection. It intentionally does **not** propose fixes, solutions, or a target architecture.

## 2. Run outcome

The agent ultimately produced a correct answer covering the requested trace:

1. Capability registration in `tools/__init__.py`.
2. Capability description and input schema in `tools/code_intelligence.py`.
3. Invocation through `execute_selected_capability`.
4. Workspace propagation from the runner into `workspace_scope`.
5. Workspace retrieval by `code_intelligence` through `get_workspace_root()`.

However, reaching the correct answer required **16 decisions**. The run therefore demonstrated a gap between answer correctness and investigation efficiency: the agent completed the task, but its investigation included repeated and broader-than-necessary retrieval.

The run did not consult the critic.

## 3. Problems observed in the run

### 3.1 Repeated inspection of the same source

The agent inspected `tools/__init__.py` more than once.

- It first inspected the file to identify how `code_intelligence` was registered.
- It then inspected the same file again while also intending to trace invocation.
- It subsequently attempted a read without the required arguments.
- It retried with a line range and obtained the relevant content.

The initial failed read and its corrected retry were understandable, but the repeated inspection of the same file after its registration had already been identified was redundant.

### 3.2 Broad searches after relevant files had already been discovered

After locating and inspecting `tools/code_intelligence.py` and `utils/location_resolver.py`, the agent performed a broad search for `agent`.

The search was used to locate runtime-related files, but its scope was wider than the remaining questions required. The investigation had already identified the relevant capability and workspace-resolution modules; the remaining task was to trace specific registration, invocation, and propagation points.

This added exploration without a clearly bounded question tied to each result.

### 3.3 Re-reading larger source regions than the question required

The agent used broad inspection/read operations on source files even after earlier observations had identified the relevant functions and relationships.

Examples included:

- Inspecting `tools/code_intelligence.py` and later reading its full source.
- Inspecting `runtime/agentic_loop_runner.py` and later reading a large line range covering lines 34–227.
- Reading a broader section of `runtime/agentic_loop_operations.py` after the relevant invocation function had already been identified.

Some additional source was needed to establish the complete call chain, particularly where `workspace_root` originated. The problem was not that every follow-up read was unnecessary; it was that the amount of source retrieved was sometimes broader than the specific unresolved detail.

### 3.4 The objective and accumulated observations were repeatedly restated

Across successive decisions, the model repeatedly reconstructed and restated:

- The original five-part objective.
- The list of observations gathered so far.
- Which parts of the objective remained unresolved.
- The intention to inspect the same runtime or tools files.

These repeated summaries consumed context and appeared in multiple decision prompts. They did not consistently translate into a concise, explicit record of which investigation questions were already established and which exact question the next action needed to resolve.

### 3.5 Previously established information did not reliably prevent rediscovery

The agent had already established several facts early in the run:

- `code_intelligence` was implemented in `tools/code_intelligence.py`.
- It used `get_workspace_root()` from `utils.location_resolver`.
- The workspace root was held in a `ContextVar`.
- The capability was imported by the tools package.

Despite these observations, later decisions revisited related files and repeated parts of the same investigation.

The run therefore showed that retaining prior observations did not, by itself, reliably prevent the agent from repeating retrieval or reconsidering already established parts of the objective.

### 3.6 The agent's progress was represented mainly as chronological observations

The prompt and run trace showed a growing list of observations, repeatedly summarized in chronological order.

The agent could refer to statements such as “Observation 6” or “Observation 12,” but the investigation did not have an explicit per-question progress representation showing, in one place:

- Which of the five requested relationships were established.
- Which were only partially established.
- Which still needed evidence.
- What uncertainty remained for each relationship.

As a result, the model repeatedly reconstructed the investigation state from the objective and observation history.

### 3.7 Raw capability results could enter the prompt without specialized analysis

The run's observations included messages stating:

> Specialized analysis could not be applied. Reason: No analyzer family is registered for this capability.

For `code_intelligence`, the raw tool result was therefore included in the observation rather than being represented through a capability-specific analysis format.

The run trace contains large structured results, including source contents and symbol/import data. It also contains a substantial source result for `runtime/agentic_loop_operations.py`.

This made the prompt carry detailed raw output alongside the agent's repeated objective and progress summaries. The raw results remained available as artifacts, but the prompt representation was not consistently reduced to only the details needed for the current decision.

### 3.8 Action history and investigation progress were not equivalent

The runner maintained a local `recent_actions` list, while the context builder looked for `agentic_loop_recent_actions` in the state passed to it.

In the inspected runner path, the local list was appended to but was not copied into that state key before the main-agent decision call.

This exposed a mismatch between action history maintained by the runner and action history expected by the main-agent context builder. The prompt dump for the run also showed that the main agent's usable context was dominated by observations and repeated summaries rather than a clearly structured account of completed investigation work.

## 4. Overall problem pattern

The run did not fail to find the answer. It found the relevant files, traced the execution path, and returned a correct explanation.

The problem was how the agent managed the investigation between its first discovery and its final answer:

- It repeated retrieval after related facts had already been found.
- It performed broad searches and source reads where narrower inspection would have sufficed.
- It repeatedly reconstructed progress from the objective and chronological observations.
- It carried large raw tool outputs into its context.
- Its action history was not consistently available through the context path expected by the main agent.
- It did not maintain a clear per-question account of what was established and what remained unresolved.

In short, the observed weakness was not simply that information disappeared. The run retained substantial information, but that information did not consistently function as accumulated investigation progress that constrained and informed subsequent decisions.

## 5. Observed impact

| Area | Observed impact |
|---|---|
| Correctness | The final answer was correct and covered all five requested relationships. |
| Efficiency | The task required 16 decisions and included redundant retrieval. |
| Context usage | Repeated objective summaries and large raw capability outputs expanded the prompt. |
| Investigation continuity | Previously established facts did not consistently prevent repeated inspection. |
| Progress visibility | Progress was mainly reconstructed from chronological observations rather than represented per question. |
| Decision traceability | The runner maintained action summaries, but the main-agent context path did not reliably receive them. |
| Critic usage | No critic consultation occurred during this run. |

## 6. Evidence boundary

This report describes the observed `code_intelligence` investigation run and the associated runner/context behavior inspected during the subsequent discussion. It does not claim that every listed symptom occurs in every TIA run, nor that the run's correct final answer proves the investigation process was efficient.

No implementation changes or test results are implied by this report.
