from __future__ import annotations
from uuid import uuid4

from agents.terminal.agentic_loop.agentic_loop_critic_models import (
    CriticConsultationState,
)
from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopResult,
    AgenticLoopStatus,
)
from agents.terminal.agentic_loop.agentic_loop_operations import (
    DEFAULT_AGENTIC_LOOP_CRITIC_MODEL,
    DEFAULT_AGENTIC_LOOP_MODEL,
    analyze_capability_result,
    consult_critic_once,
    decide_next_action,
    end_critic_consultation,
    execute_selected_capability,
    render_critic_feedback,
    repeated_action_observation,
    should_block_repeated_action,
)
from agents.terminal.agentic_loop.events.event_models import (
    AgentDecisionRecordedEvent,
    AgenticLoopTerminatedEvent,
    CapabilityAttemptAnalyzedEvent,
    CapabilityAttemptStartedEvent,
    DecisionBlockedEvent,
)
from agents.terminal.agentic_loop.events.event_publisher import (
    append_investigation_event,
    next_event_sequence,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ObservationRecord,
    ToolExecutionOutcome,
)
from agents.terminal.output.models import AgentOutput, OutputType
from agents.terminal.state import TerminalState
from agents.terminal.tools import TOOLS


def _observations(state: TerminalState) -> list[ObservationRecord]:
    return list(state.get("agentic_loop_observations") or [])


def _recent_actions(state: TerminalState) -> list[str]:
    return list(state.get("agentic_loop_recent_actions") or [])


def _critic_state(state: TerminalState) -> CriticConsultationState:
    return state.get("agentic_loop_critic_state") or CriticConsultationState()


def _goal(state: TerminalState) -> str:
    task = state.get("task")
    goal = getattr(task, "goal", None)
    if not isinstance(goal, str) or not goal.strip():
        goal = state.get("goal")

    if not isinstance(goal, str) or not goal.strip():
        raise ValueError("Agentic-loop graph node requires the original task goal.")
    return goal.strip()


def _thread_id(state: TerminalState) -> str:
    task = state.get("task")

    if isinstance(task, dict):
        value = task.get("thread_id")
    else:
        value = getattr(task, "thread_id", None)

    if not isinstance(value, str) or not value.strip():
        raise ValueError("Agentic-loop graph node requires the task thread_id.")

    return value.strip()


async def agentic_loop_decision_node(state: TerminalState) -> dict:
    """Choose exactly one action and persist the decision."""

    try:
        decision = await decide_next_action(
            state,
            observations=[record.content for record in _observations(state)],
            capabilities=TOOLS,
            goal=_goal(state),
            critic_feedback=render_critic_feedback(_critic_state(state)),
            model=DEFAULT_AGENTIC_LOOP_MODEL,
        )
    except Exception as exc:
        result = AgenticLoopResult(
            status=AgenticLoopStatus.FAILED,
            decisions_made=state.get("agentic_loop_decisions_made", 0),
            critic_responses_received=state.get(
                "agentic_loop_critic_responses_received", 0
            ),
            observations=[record.content for record in _observations(state)],
            error=(f"Agentic-loop decision failed: " f"{type(exc).__name__}: {exc}"),
        )
        return {"agentic_loop_result": result}

    # ==========================================================
    # RECORD MAIN-AGENT DECISION EVENT
    # ==========================================================

    investigation_id = state.get("agentic_loop_investigation_id")

    if not investigation_id:
        raise ValueError(
            "Agentic-loop decision node requires an initialized " "investigation_id."
        )

    # Each successful Main-Agent decision receives its own identity.
    decision_sequence = state.get("agentic_loop_decisions_made", 0) + 1

    decision_id = str(uuid4())

    # Retrieve the current invocation-scoped event log.
    events = list(state.get("agentic_loop_investigation_events") or [])

    # Construct the decision event.
    decision_event = AgentDecisionRecordedEvent(
        investigation_id=investigation_id,
        event_sequence=next_event_sequence(events),
        decision_id=decision_id,
        decision_sequence=decision_sequence,
        decision=decision,
    )

    # Append the event without mutating the previous event list.
    updated_events = append_investigation_event(
        events=events,
        event=decision_event,
    )

    return {
        "agentic_loop_decision": decision,
        "agentic_loop_decisions_made": decision_sequence,
        "agentic_loop_current_decision_id": decision_id,
        "agentic_loop_current_decision_sequence": decision_sequence,
        "agentic_loop_investigation_events": updated_events,
        "agentic_loop_result": None,
    }


async def agentic_loop_capability_node(state: TerminalState) -> dict:
    """Execute one capability and publish its lifecycle events."""

    decision = state.get("agentic_loop_decision")

    if decision is None or decision.action != AgenticLoopAction.CAPABILITY:
        return {}

    investigation_id = state.get("agentic_loop_investigation_id")
    decision_id = state.get("agentic_loop_current_decision_id")
    decision_sequence = state.get("agentic_loop_current_decision_sequence")

    if not investigation_id or not decision_id or not decision_sequence:
        raise ValueError(
            "Capability execution requires an initialized Investigation "
            "and Main-Agent decision identity."
        )

    observations = _observations(state)

    next_sequence = max((record.sequence for record in observations), default=0) + 1

    events = list(state.get("agentic_loop_investigation_events") or [])

    # ==========================================================
    # PRE-EXECUTION DUPLICATE BLOCK
    # ==========================================================

    if should_block_repeated_action(decision, observations):

        observation = repeated_action_observation(
            decision,
            sequence=next_sequence,
        )

        blocked_event = DecisionBlockedEvent(
            investigation_id=investigation_id,
            event_sequence=next_event_sequence(events),
            decision_id=decision_id,
            decision_sequence=decision_sequence,
            capability_name=decision.capability_name,
            block_reason=(
                "The repeated-action guard blocked a duplicate "
                "capability request before execution."
            ),
            observation_sequence=observation.sequence,
            observation=observation.content,
        )

        events = append_investigation_event(
            events,
            blocked_event,
        )

        updated_actions = [
            *_recent_actions(state),
            f"CAPABILITY blocked as duplicate: {decision.capability_name}",
        ]

        return {
            "agentic_loop_observations": [
                *observations,
                observation,
            ],
            "agentic_loop_recent_actions": updated_actions,
            "agentic_loop_pending_tool_result": None,
            "agentic_loop_pending_tool_result_sequence": None,
            "agentic_loop_pending_decision_id": None,
            "agentic_loop_pending_attempt_id": None,
            "agentic_loop_pending_attempt_sequence": None,
            "agentic_loop_investigation_events": events,
        }

    # ==========================================================
    # PREPARE EXECUTION ATTEMPT
    # ==========================================================

    attempt_id = str(uuid4())

    attempt_sequence = state.get("agentic_loop_attempts_made", 0) + 1

    started_event: CapabilityAttemptStartedEvent | None = None

    def publish_attempt_started() -> None:
        """Create the attempt-start event at the actual execution boundary."""

        nonlocal started_event

        if started_event is not None:
            raise RuntimeError(
                "An execution attempt cannot start more than once "
                "for one Main-Agent decision."
            )

        started_event = CapabilityAttemptStartedEvent(
            investigation_id=investigation_id,
            event_sequence=next_event_sequence(events),
            decision_id=decision_id,
            attempt_id=attempt_id,
            attempt_sequence=attempt_sequence,
            capability_name=decision.capability_name or "unknown",
        )

    # ==========================================================
    # EXECUTE CAPABILITY
    # ==========================================================

    step = await execute_selected_capability(
        decision,
        capabilities=TOOLS,
        sequence=next_sequence,
        thread_id=_thread_id(state),
        goal=_goal(state),
        active_memory=state.get("active_memory"),
        workspace_root=state.get("workspace"),
        on_attempt_started=publish_attempt_started,
    )

    # ==========================================================
    # RECORD EXECUTION START OR PRE-EXECUTION BLOCK
    # ==========================================================

    if started_event is not None:

        if step.tool_result.outcome == ToolExecutionOutcome.NOT_ATTEMPTED:
            raise RuntimeError(
                "The execution operation published an attempt-start event "
                "but returned NOT_ATTEMPTED."
            )

        events = append_investigation_event(
            events,
            started_event,
        )

        updated_attempts_made = attempt_sequence
        pending_decision_id = decision_id
        pending_attempt_id = attempt_id
        pending_attempt_sequence = attempt_sequence

    else:

        if step.tool_result.outcome != ToolExecutionOutcome.NOT_ATTEMPTED:
            raise RuntimeError(
                "The capability returned an execution outcome without "
                "publishing its attempt-start event."
            )

        blocked_event = DecisionBlockedEvent(
            investigation_id=investigation_id,
            event_sequence=next_event_sequence(events),
            decision_id=decision_id,
            decision_sequence=decision_sequence,
            capability_name=decision.capability_name,
            block_reason=step.action_summary,
            observation_sequence=step.observation.sequence,
            observation=step.observation.content,
        )

        events = append_investigation_event(
            events,
            blocked_event,
        )

        updated_attempts_made = state.get("agentic_loop_attempts_made", 0)

        pending_decision_id = None
        pending_attempt_id = None
        pending_attempt_sequence = None

    # ==========================================================
    # UPDATE RUNTIME STATE
    # ==========================================================

    updated_actions = [
        *_recent_actions(state),
        step.action_summary,
    ]

    tool_results = list(state.get("agentic_loop_tool_results") or [])
    tool_results.append(step.tool_result)

    return {
        "agentic_loop_tool_results": tool_results,
        "agentic_loop_observations": [
            *observations,
            step.observation,
        ],
        "agentic_loop_recent_actions": updated_actions,
        "active_memory": step.active_memory,
        "agentic_loop_pending_tool_result": step.raw_result,
        "agentic_loop_pending_tool_result_sequence": step.tool_result.sequence,
        "agentic_loop_attempts_made": updated_attempts_made,
        "agentic_loop_pending_decision_id": pending_decision_id,
        "agentic_loop_pending_attempt_id": pending_attempt_id,
        "agentic_loop_pending_attempt_sequence": pending_attempt_sequence,
        "agentic_loop_investigation_events": events,
    }



async def agentic_loop_tool_analyzer_node(
    state: TerminalState,
) -> dict:
    """Analyze a pending capability result and publish its outcome event."""

    pending_sequence = state.get("agentic_loop_pending_tool_result_sequence")

    if pending_sequence is None:
        return {}

    tool_results = list(state.get("agentic_loop_tool_results") or [])

    tool_result = next(
        (
            record
            for record in reversed(tool_results)
            if record.sequence == pending_sequence
        ),
        None,
    )

    observations = _observations(state)

    # Locate the provisional observation produced by capability execution.
    provisional_index = next(
        (
            index
            for index, record in enumerate(observations)
            if record.tool_result_sequence == pending_sequence
        ),
        None,
    )

    if provisional_index is not None:
        observation_sequence = observations[provisional_index].sequence
    else:
        observation_sequence = (
            max(
                (record.sequence for record in observations),
                default=0,
            )
            + 1
        )

    observation = analyze_capability_result(
        tool_result,
        raw_result=state.get("agentic_loop_pending_tool_result"),
        fallback_sequence=observation_sequence,
    )

    updated_observations = list(observations)

    if provisional_index is not None:
        updated_observations[provisional_index] = observation
    else:
        updated_observations.append(observation)

    events = list(state.get("agentic_loop_investigation_events") or [])

    pending_decision_id = state.get("agentic_loop_pending_decision_id")

    pending_attempt_id = state.get("agentic_loop_pending_attempt_id")

    pending_attempt_sequence = state.get("agentic_loop_pending_attempt_sequence")

    # No analyzed event is pending unless this invocation publishes one.
    pending_analyzed_event_id = None

    # ==========================================================
    # VALIDATE PENDING ATTEMPT METADATA
    # ==========================================================

    if (pending_decision_id is None) != (pending_attempt_id is None):
        raise RuntimeError(
            "Pending decision and attempt identifiers must either "
            "both be present or both be absent."
        )

    if pending_attempt_id is not None:

        if pending_attempt_sequence is None:
            raise RuntimeError("Pending execution attempt is missing its sequence.")

        if tool_result is None:
            raise RuntimeError(
                "Cannot analyze an execution attempt without its "
                "ToolResultRecord."
            )

        if tool_result.outcome == ToolExecutionOutcome.NOT_ATTEMPTED:
            raise RuntimeError(
                "A pre-execution block cannot produce an "
                "analyzed execution-attempt event."
            )

        # ======================================================
        # PUBLISH CAPABILITY_ATTEMPT_ANALYZED
        # ======================================================

        analyzed_event = CapabilityAttemptAnalyzedEvent(
            investigation_id=state["agentic_loop_investigation_id"],
            event_sequence=next_event_sequence(events),
            decision_id=pending_decision_id,
            attempt_id=pending_attempt_id,
            outcome=tool_result.outcome,
            completeness=tool_result.completeness,
            observation_sequence=observation.sequence,
            observation=observation.content,
            artifact_id=tool_result.artifact_id,
            evidence_id=tool_result.evidence_id,
            artifact_storage_error=(
                tool_result.storage_error[:2_000] if tool_result.storage_error else None
            ),
            evidence_storage_error=(
                tool_result.evidence_storage_error[:2_000]
                if tool_result.evidence_storage_error
                else None
            ),
            error_message=(
                tool_result.error_message[:2_000] if tool_result.error_message else None
            ),
        )

        events = append_investigation_event(
            events,
            analyzed_event,
        )

        # Only publish the identity after the event has been appended.
        pending_analyzed_event_id = analyzed_event.event_id

    # ==========================================================
    # CLEAR PENDING EXECUTION STATE
    # ==========================================================

    return {
        "agentic_loop_observations": updated_observations,
        "agentic_loop_pending_tool_result": None,
        "agentic_loop_pending_tool_result_sequence": None,
        "agentic_loop_pending_decision_id": None,
        "agentic_loop_pending_attempt_id": None,
        "agentic_loop_pending_attempt_sequence": None,
        "agentic_loop_pending_analyzed_event_id": pending_analyzed_event_id,
        "agentic_loop_investigation_events": events,
    }

async def agentic_loop_critic_node(state: TerminalState) -> dict:
    """Consult the critic when the main agent selects CONSULT_CRITIC."""

    decision = state.get("agentic_loop_decision")
    if decision is None or decision.action != AgenticLoopAction.CONSULT_CRITIC:
        return {}

    observations = _observations(state)
    critic_state = _critic_state(state)
    recent_actions = [
        *_recent_actions(state),
        f"CONSULT_CRITIC: {decision.critic_question or ''}",
    ]

    step = await consult_critic_once(
        decision,
        goal=_goal(state),
        observations=observations,
        recent_actions=recent_actions,
        consultation_active=state.get("agentic_loop_critic_active"),
        consultation_state=critic_state,
        # policy=CriticInvocationPolicy(),
        critic_model=DEFAULT_AGENTIC_LOOP_CRITIC_MODEL,
    )

    return {
        "agentic_loop_critic_state": step.state,
        "agentic_loop_critic_active": step.consultation_active,
        "agentic_loop_critic_responses_received": state.get(
            "agentic_loop_critic_responses_received", 0
        ),
        "agentic_loop_recent_actions": recent_actions,
    }


def end_agentic_loop_critic_consultation_node(
    state: TerminalState,
) -> dict:
    """Close a consultation when the main agent selects a non-critic action."""
    critic_state, active = end_critic_consultation(
        _critic_state(state),
        consultation_active=state.get("agentic_loop_critic_active", False),
    )
    return {
        "agentic_loop_critic_state": critic_state,
        "agentic_loop_critic_active": active,
    }


def agentic_loop_terminal_node(state: TerminalState) -> dict:
    """Persist the terminal result, publish its event, and produce output.

    This path intentionally does not claim that the runtime's
    authoritative goal-completion gate has verified the goal.
    """

    result = state.get("agentic_loop_result")
    decision = state.get("agentic_loop_decision")
    observations = [record.content for record in _observations(state)]

    # ==========================================================
    # CONSTRUCT FINAL RESULT
    # ==========================================================

    if result is None:

        decisions_made = state.get("agentic_loop_decisions_made", 0)
        critic_responses = state.get(
            "agentic_loop_critic_responses_received",
            0,
        )

        if decision is None:

            result = AgenticLoopResult(
                status=AgenticLoopStatus.FAILED,
                decisions_made=decisions_made,
                critic_responses_received=critic_responses,
                observations=observations,
                error=(
                    "The isolated agentic loop reached its terminal "
                    "node without a decision or a result."
                ),
            )

        elif decision.action == AgenticLoopAction.FINISH:

            result = AgenticLoopResult(
                status=AgenticLoopStatus.FINISHED,
                decisions_made=decisions_made,
                critic_responses_received=critic_responses,
                final_response=decision.final_response,
                rationale=decision.rationale,
                completion_evidence=decision.completion_evidence,
                observations=observations,
            )

        elif decision.action == AgenticLoopAction.CLARIFICATION:

            result = AgenticLoopResult(
                status=AgenticLoopStatus.CLARIFICATION_REQUIRED,
                decisions_made=decisions_made,
                critic_responses_received=critic_responses,
                clarification_question=decision.clarification_question,
                rationale=decision.rationale,
                observations=observations,
            )

        elif decision.action == AgenticLoopAction.COMPLEX_EXECUTION:

            result = AgenticLoopResult(
                status=AgenticLoopStatus.COMPLEX_EXECUTION_REQUESTED,
                decisions_made=decisions_made,
                critic_responses_received=critic_responses,
                rationale=decision.rationale,
                observations=observations,
            )

        else:

            result = AgenticLoopResult(
                status=AgenticLoopStatus.FAILED,
                decisions_made=decisions_made,
                critic_responses_received=critic_responses,
                observations=observations,
                error=(
                    "The isolated agentic loop reached its terminal "
                    f"node with non-terminal action {decision.action!r}."
                ),
            )

    # ==========================================================
    # PUBLISH AGENTIC_LOOP_TERMINATED
    # ==========================================================

    investigation_id = state.get("agentic_loop_investigation_id")

    if not investigation_id:
        raise RuntimeError(
            "Cannot publish AGENTIC_LOOP_TERMINATED without "
            "an initialized Investigation ID."
        )

    events = list(state.get("agentic_loop_investigation_events") or [])

    if not events:
        raise RuntimeError(
            "Cannot publish AGENTIC_LOOP_TERMINATED without "
            "the initialized Investigation event log."
        )

    if (
        events[0].event_type != "INVESTIGATION_STARTED"
        or events[0].investigation_id != investigation_id
    ):
        raise RuntimeError(
            "The Investigation event log does not begin with "
            "the expected INVESTIGATION_STARTED event."
        )

    terminal_payload = {
        "investigation_id": investigation_id,
        "terminal_status": result.status,
        "decisions_made": result.decisions_made,
        "final_response": result.final_response,
        "clarification_question": result.clarification_question,
        "rationale": result.rationale,
        "completion_evidence": list(result.completion_evidence),
        "error": result.error,
    }

    existing_terminal_events = [
        event for event in events if isinstance(event, AgenticLoopTerminatedEvent)
    ]

    if len(existing_terminal_events) > 1:
        raise RuntimeError(
            "The Investigation event log contains multiple "
            "AGENTIC_LOOP_TERMINATED events."
        )

    if existing_terminal_events:

        # The terminal node may be retried or resumed.
        # Reuse the existing event only when its payload matches.
        existing_event = existing_terminal_events[0]

        existing_payload = {
            field: getattr(existing_event, field) for field in terminal_payload
        }

        if existing_payload != terminal_payload:
            raise RuntimeError(
                "An existing AGENTIC_LOOP_TERMINATED event "
                "does not match the current terminal result."
            )

        if events[-1].event_id != existing_event.event_id:
            raise RuntimeError(
                "AGENTIC_LOOP_TERMINATED must be the final "
                "event in the Investigation event log."
            )

    else:

        terminal_event = AgenticLoopTerminatedEvent(
            event_sequence=next_event_sequence(events),
            **terminal_payload,
        )

        events = append_investigation_event(
            events,
            terminal_event,
        )

    # ==========================================================
    # BUILD USER-FACING OUTPUT
    # ==========================================================

    if result.status == AgenticLoopStatus.FINISHED:

        # FINISH is not authoritative goal-completion verification.
        output_type = OutputType.PARTIAL_COMPLETION

        message = (
            "The isolated agentic loop produced the following result. "
            "The existing runtime completion gate was not run, so goal "
            "completion has not been independently verified.\n\n"
            f"{result.final_response}"
        )

    elif result.status == AgenticLoopStatus.CLARIFICATION_REQUIRED:

        output_type = OutputType.BLOCKED

        message = (
            "The agentic loop needs clarification before it can continue:\n\n"
            f"{result.clarification_question}"
        )

    elif result.status == AgenticLoopStatus.COMPLEX_EXECUTION_REQUESTED:

        output_type = OutputType.BLOCKED

        message = (
            "The isolated agentic loop requested complex execution, but "
            "that workflow is intentionally disabled in this test phase.\n\n"
            f"Reason: {result.rationale or 'No reason was provided.'}"
        )

    elif result.status == AgenticLoopStatus.FAILED:

        output_type = OutputType.FAILED

        message = (
            "The isolated agentic loop failed.\n\n"
            f"{result.error or 'No error details are available.'}"
        )

    else:

        output_type = OutputType.FAILED

        message = (
            "The isolated agentic loop failed.\n\n"
            f"{result.error or 'No error details are available.'}"
        )

    return {
        "agentic_loop_result": result,
        "agentic_loop_investigation_events": events,
        "agent_output": AgentOutput(
            output_type=output_type,
            message=message,
        ),
    }
