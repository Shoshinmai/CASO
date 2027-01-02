from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel, Field

from agents.terminal.tools import TOOLS
from agents.terminal.utils.tool_prompt_builder import (
    get_capability_metadata,
    get_capability_schema,
)

# Investigation context limits.
MAX_INVESTIGATION_QUESTIONS = 6
MAX_INVESTIGATION_FINDINGS = 6
MAX_INVESTIGATION_TEXT_LENGTH = 500
MAX_RELATIONSHIP_IDS = 6

class AgenticLoopContext(BaseModel):
    """Context for one agentic-loop decision."""

    goal: str = Field(
        min_length=1,
        description="Original user objective.",
    )
    loop_context: str = Field(
        min_length=1,
        description="Summary of the current task situation.",
    )
    available_capabilities: str = Field(
        min_length=1,
        description="Capability descriptions and input schemas.",
    )
    observations: str = Field(
        min_length=1,
        description="History of observed action results.",
    )


def build_agentic_loop_context(
    state: Mapping[str, Any],
    observations: Sequence[str] | None = None,
    capabilities: Sequence[Any] | None = None,
    *,
    goal: str | None = None,
) -> AgenticLoopContext:
    """Build context matching the agentic-loop prompt placeholders.

    This function formats existing information only. It does not execute
    capabilities, select actions, infer goal completion, or mutate state.

    The original goal can be supplied explicitly or resolved from
    state["task"].goal or the legacy state["goal"] field.
    """
    resolved_goal = _resolve_goal(state, goal)

    return AgenticLoopContext(
        goal=resolved_goal,
        loop_context=_build_loop_context(state),
        available_capabilities=_build_capabilities(
            TOOLS if capabilities is None else capabilities,
        ),
        observations=_build_observations(observations or ()),
    )


def _resolve_goal(
    state: Mapping[str, Any],
    explicit_goal: str | None,
) -> str:
    """Resolve the original goal without inventing a fallback."""
    if isinstance(explicit_goal, str) and explicit_goal.strip():
        return explicit_goal.strip()

    task = state.get("task")
    task_goal = (
        task.get("goal") if isinstance(task, Mapping) else getattr(task, "goal", None)
    )

    if isinstance(task_goal, str) and task_goal.strip():
        return task_goal.strip()

    state_goal = state.get("goal")
    if isinstance(state_goal, str) and state_goal.strip():
        return state_goal.strip()

    raise ValueError("Cannot build AgenticLoopContext without an original task goal.")


def _build_loop_context(state: Mapping[str, Any]) -> str:
    """Format Agentic Loop-owned state without serializing the entire state."""
    sections: list[str] = []

    workspace = state.get("workspace")
    if isinstance(workspace, str) and workspace.strip():
        sections.extend(["## Workspace", workspace.strip()])

    recent_actions = state.get("agentic_loop_recent_actions") or []
    if recent_actions:
        sections.extend(
            [
                "",
                "## Recent Actions Already Attempted",
                *[
                    f"{index}. {action}"
                    for index, action in enumerate(recent_actions, start=1)
                ],
                (
                    "Avoid repeating an action that has already produced "
                    "sufficient evidence. Repeat it only when there is a "
                    "specific reason to expect a different or missing result."
                ),
            ]
        )

    investigation = state.get("agentic_loop_investigation")
    investigation_text = _format_investigation(investigation)

    if investigation_text is not None:
        sections.extend(
            [
                "",
                "## Investigation",
                investigation_text,
            ]
        )

    runtime_state = state.get("runtime_state")
    if runtime_state is not None:
        runtime_lines: list[str] = []

        last_event = getattr(runtime_state, "last_event", None)
        if last_event is not None:
            runtime_lines.append(
                "Last runtime event: " f"{getattr(last_event, 'value', last_event)}"
            )

        iteration = getattr(runtime_state, "iteration", None)
        if iteration is not None:
            runtime_lines.append(f"Runtime iteration: {iteration}")

        if runtime_lines:
            sections.extend(["", "## Runtime Situation", *runtime_lines])

    context = "\n".join(sections).strip()
    if not context:
        context = "No additional task context is available."

    return context


def _format_investigation(investigation: Any) -> str | None:
    """Render a bounded projection of the current Investigation aggregate.

    The lifecycle ledger and idempotency registry are deliberately excluded.
    Invalid or absent optional state produces no Investigation section.
    """
    if investigation is None:
        return None

    try:
        objective = _bounded_text(investigation.objective)
        status = _enum_value(investigation.status)
        revision = investigation.revision
        questions = investigation.questions
        findings = investigation.findings
    except (AttributeError, TypeError, ValueError):
        return None

    if (
        objective is None
        or status is None
        or not isinstance(revision, int)
        or revision < 0
        or not isinstance(questions, (list, tuple))
        or not isinstance(findings, (list, tuple))
    ):
        return None

    sections = [
        f"Objective: {objective}",
        f"Status: {status}",
        f"Revision: {revision}",
    ]

    if questions:
        sections.append("")
        sections.append("Questions:")

        for question in questions[:MAX_INVESTIGATION_QUESTIONS]:
            content = _bounded_text(getattr(question, "content", None))
            question_status = _enum_value(getattr(question, "status", None))

            if content is None or question_status is None:
                continue

            sections.append(f"- [{question_status}] {content}")

        omitted = len(questions) - MAX_INVESTIGATION_QUESTIONS
        if omitted > 0:
            sections.append(f"- {omitted} additional question(s) omitted.")

    if findings:
        sections.append("")
        sections.append("Findings:")

        for finding in findings[:MAX_INVESTIGATION_FINDINGS]:
            content = _bounded_text(getattr(finding, "content", None))
            finding_status = _enum_value(getattr(finding, "status", None))

            if content is None or finding_status is None:
                continue

            sections.append(f"- [{finding_status}] {content}")

            question_ids = _bounded_ids(getattr(finding, "question_ids", None))
            related_finding_ids = _bounded_ids(
                getattr(finding, "related_finding_ids", None)
            )

            if question_ids:
                sections.append(f"  Related question IDs: {', '.join(question_ids)}")

            if related_finding_ids:
                sections.append(
                    "  Related finding IDs: " f"{', '.join(related_finding_ids)}"
                )

        omitted = len(findings) - MAX_INVESTIGATION_FINDINGS
        if omitted > 0:
            sections.append(f"- {omitted} additional finding(s) omitted.")

    return "\n".join(sections)


def _bounded_text(value: Any) -> str | None:
    if not isinstance(value, str):
        return None

    rendered = value.strip()
    if not rendered:
        return None

    if len(rendered) > MAX_INVESTIGATION_TEXT_LENGTH:
        rendered = rendered[:MAX_INVESTIGATION_TEXT_LENGTH].rstrip() + "..."

    return rendered


def _enum_value(value: Any) -> str | None:
    if value is None:
        return None

    rendered = getattr(value, "value", value)
    if not isinstance(rendered, str) or not rendered.strip():
        return None

    return rendered.strip()


def _bounded_ids(value: Any) -> list[str]:
    if not isinstance(value, (list, tuple)):
        return []

    result: list[str] = []

    for item in value[:MAX_RELATIONSHIP_IDS]:
        if isinstance(item, str) and item.strip():
            result.append(item.strip())

    return result


def _build_capabilities(capabilities: Sequence[Any]) -> str:
    """Render complete capability entries."""
    entries: list[str] = []

    for capability in capabilities:
        metadata = get_capability_metadata(capability)
        name = metadata["name"]
        if not name:
            continue

        description = metadata["description"]
        schema = get_capability_schema(capability)

        entry_lines = [
            f"Name: {name}",
            f"Description: {description or 'No description provided.'}",
        ]

        if metadata["category"]:
            entry_lines.append(f"Category: {metadata['category']}")

        entry_lines.extend(
            [
                "Input schema:",
                json.dumps(schema, ensure_ascii=False, indent=2),
            ]
        )

        if metadata["return_description"]:
            entry_lines.append(f"Returns: {metadata['return_description']}")

        if metadata["usage_notes"]:
            entry_lines.append(f"Usage notes: {metadata['usage_notes']}")

        entries.append("\n".join(entry_lines))

    if not entries:
        return "No capabilities are available."

    return "\n\n".join(entries)


def _build_observations(observations: Sequence[str]) -> str:
    """Render observations in chronological order."""
    if not observations:
        return "No previous action observations."

    selected: list[str] = []

    for index, observation in enumerate(observations, start=1):
        rendered = (
            observation if isinstance(observation, str) else str(observation)
        ).strip()
        line = f"{index}. {rendered or '(empty observation)'}"
        selected.append(line)

    return "\n".join(selected) or "No previous action observations."