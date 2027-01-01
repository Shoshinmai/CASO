
from typing import Annotated, Any, Literal, Optional, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages

from agents.terminal.agentic_loop.agentic_loop_critic_models import (
    CriticConsultationState,
)
from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopDecision,
    AgenticLoopResult,
)
from agents.terminal.agentic_loop.events.event_models import InvestigationEvent
from agents.terminal.agentic_loop.investigator.investigation_contracts import (
    InvestigationIdempotencyRecord,
    InvestigationLifecycleRecord,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
)
from agents.terminal.critics.integration import CriticRuntimeEvent
from agents.terminal.critics.models import CriticOutput
from agents.terminal.models import (
    ActiveTaskMemory,
    ArtifactReference,
    EphemeralExecutionState,
    ExecutionMemory,
    ObservationInput,
    PersistentMemory,
    PlanningOutput,
    TaskContext,
    ThreadMemory,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ObservationRecord,
    ToolResultRecord,
)
from agents.terminal.output.models import AgentOutput
from agents.terminal.result_processing.models import RuntimeProcessingResult
from agents.terminal.runtime.models import RuntimeState
from agents.terminal.runtime.plan_execution_outcome import PlanExecutionOutcome
from agents.terminal.task_executor.models import ExecutionWorkflow
from agents.terminal.task_plan.models import TaskPlan


class TerminalState(TypedDict):

    # ==========================================================
    # NEW STRUCTURED STATE
    # ==========================================================

    task: TaskContext

    active_memory: ActiveTaskMemory | None

    execution_memory: ExecutionMemory

    artifact_references: list[ArtifactReference]

    thread_memory: ThreadMemory

    persistent_memory: PersistentMemory

    ephemeral_execution_state: EphemeralExecutionState

    runtime_state: RuntimeState

    # Agentic-loop state is task-scoped. Observations are factual records;
    # critic dialogue/advice remains separate from those observations.
    agentic_loop_decision: AgenticLoopDecision | None
    agentic_loop_observations: list[ObservationRecord]
    agentic_loop_tool_results: list[ToolResultRecord]
    agentic_loop_critic_state: CriticConsultationState
    agentic_loop_pending_tool_result: Any
    agentic_loop_pending_tool_result_sequence: int | None
    agentic_loop_critic_active: bool
    agentic_loop_recent_actions: list[str]
    agentic_loop_decisions_made: int
    agentic_loop_critic_responses_received: int
    agentic_loop_result: AgenticLoopResult | None

    # ==========================================================
    # INVESTIGATION STATE
    # ==========================================================

    # One authoritative Investigation belongs to one Agentic Loop invocation.
    agentic_loop_investigation: Investigation

    # Accepted lifecycle transitions for this Investigation.
    agentic_loop_investigation_ledger: list[InvestigationLifecycleRecord]

    # Invocation-scoped registry of accepted proposals.
    agentic_loop_investigation_idempotency: dict[
        str, InvestigationIdempotencyRecord
    ]

    # ==========================================================
    # INVESTIGATION EVENT STATE
    # ==========================================================

    # One Investigation belongs to one Agentic Loop invocation.
    agentic_loop_investigation_id: str

    # Invocation-scoped event log.
    agentic_loop_investigation_events: list[InvestigationEvent]

    # Identity and sequence of the latest Main-Agent decision.
    agentic_loop_current_decision_id: str | None
    agentic_loop_current_decision_sequence: int

    # ==========================================================
    # CAPABILITY ATTEMPT TRACKING
    # ==========================================================

    # Number of capabilities that actually began executing.
    agentic_loop_attempts_made: int

    # Links the pending analyzer result to its originating decision.
    agentic_loop_pending_decision_id: str | None
    agentic_loop_pending_analyzed_event_id: str | None

    # Identifies the currently pending execution attempt.
    agentic_loop_pending_attempt_id: str | None
    agentic_loop_pending_attempt_sequence: int | None

    concurrent_execution: bool

    task_plan: TaskPlan | None

    plan_execution_outcome: PlanExecutionOutcome | None

    execution_workflow: ExecutionWorkflow | None

    critic_runtime_event: CriticRuntimeEvent | None

    critic_output: CriticOutput | None

    critic_rejection: list[str] | None

    agent_output: AgentOutput | None

    workspace: str | None

    # ==========================================================
    # GRAPH / TOOL PROTOCOL
    # ==========================================================

    messages: Annotated[list[AnyMessage], add_messages]

    # ==========================================================
    # LEGACY EXECUTION FIELDS
    #
    # Temporarily retained while graph nodes are migrated to the
    # new structured state architecture.
    # ==========================================================

    goal: str

    action_type: str

    thought: str

    command: str

    tool_name: str

    tool_input: str

    success: bool

    error: str

    done: bool

    step_count: int

    valid_command: bool

    validation_error: str

    safety_passed: bool

    safety_reason: str

    raw_observation: str

    observation_input: ObservationInput | None

    runtime_processing_result: RuntimeProcessingResult | None

    artifact_ids: list[str]

    artifact_type: Literal[
        "file_listing",
        "package_list",
        "log",
        "git_diff",
        "command_output",
    ]

    planner_output: Optional[PlanningOutput]
