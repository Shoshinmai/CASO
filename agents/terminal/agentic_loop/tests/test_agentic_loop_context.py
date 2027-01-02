from types import SimpleNamespace
from uuid import uuid4

from agents.terminal.agentic_loop.agentic_loop_context import (
    MAX_INVESTIGATION_FINDINGS,
    MAX_INVESTIGATION_QUESTIONS,
    MAX_INVESTIGATION_TEXT_LENGTH,
    _build_loop_context,
    build_agentic_loop_context,
)
from agents.terminal.agentic_loop.investigator.investigation_models import (
    FindingStatus,
    Investigation,
    InvestigationFinding,
    InvestigationQuestion,
    InvestigationStatus,
    QuestionStatus,
)


def _investigation():
    question = InvestigationQuestion(
        content="Why is the database unavailable?",
        status=QuestionStatus.IN_PROGRESS,
    )

    finding = InvestigationFinding(
        content="The configured database host is unreachable.",
        status=FindingStatus.SUPPORTED,
        question_ids=[question.question_id],
        related_finding_ids=[],
    )

    return Investigation(
        thread_id="thread-123",
        objective="Investigate database connectivity.",
        status=InvestigationStatus.ACTIVE,
        revision=3,
        questions=[question],
        findings=[finding],
    )


def test_context_excludes_taskplan_and_execution_memory_sections():
    state = {
        "task": {"goal": "Investigate database connectivity."},
        "workspace": "/workspace",
        "active_memory": SimpleNamespace(known_facts=["ACTIVE_MEMORY_SECRET"]),
        "task_plan": SimpleNamespace(
            goal="TASK_PLAN_SECRET",
        ),
        "execution_memory": SimpleNamespace(
            attempts=[
                SimpleNamespace(
                    capability="EXECUTION_MEMORY_SECRET",
                )
            ]
        ),
        "plan_execution_outcome": SimpleNamespace(
            condition="PLAN_OUTCOME_SECRET",
        ),
        "agentic_loop_recent_actions": ["Inspected database configuration."],
        "agentic_loop_investigation": _investigation(),
        "agentic_loop_investigation_ledger": ["LIFECYCLE_LEDGER_SECRET"],
        "agentic_loop_investigation_idempotency": {
            "IDEMPOTENCY_REGISTRY_SECRET": "secret"
        },
    }

    context = _build_loop_context(state)

    assert "## Workspace" in context
    assert "## Recent Actions Already Attempted" in context
    assert "## Investigation" in context

    assert "ACTIVE_MEMORY_SECRET" not in context
    assert "TASK_PLAN_SECRET" not in context
    assert "EXECUTION_MEMORY_SECRET" not in context
    assert "PLAN_OUTCOME_SECRET" not in context

    assert "## Active Task Memory" not in context
    assert "## Current Task Plan" not in context
    assert "## Recent Execution History" not in context
    assert "## Latest Plan Execution Outcome" not in context
    assert "LIFECYCLE_LEDGER_SECRET" not in context
    assert "IDEMPOTENCY_REGISTRY_SECRET" not in context


def test_investigation_projection_contains_domain_state_and_relationships():
    context = _build_loop_context(
        {
            "task": {"goal": "Investigate database connectivity."},
            "agentic_loop_investigation": _investigation(),
        }
    )

    assert "## Investigation" in context
    assert "Objective: Investigate database connectivity." in context
    assert "Status: ACTIVE" in context
    assert "Revision: 3" in context

    assert "[IN_PROGRESS] Why is the database unavailable?" in context
    assert "[SUPPORTED] The configured database host is unreachable." in context
    assert "Related question IDs:" in context


def test_investigation_question_and_finding_counts_are_bounded():
    questions = [
        InvestigationQuestion(content=f"Question {index}")
        for index in range(MAX_INVESTIGATION_QUESTIONS + 2)
    ]

    findings = []
    for index in range(MAX_INVESTIGATION_FINDINGS + 2):
        findings.append(
            InvestigationFinding(
                content=f"Finding {index}",
                question_ids=[questions[0].question_id],
            )
        )

    investigation = Investigation(
        thread_id="thread-123",
        objective="Bounded investigation.",
        questions=questions,
        findings=findings,
    )

    context = _build_loop_context(
        {
            "task": {"goal": "Bounded investigation."},
            "agentic_loop_investigation": investigation,
        }
    )

    assert "Question 5" in context
    assert "Question 6" not in context
    assert "2 additional question(s) omitted." in context

    assert "Finding 5" in context
    assert "Finding 6" not in context
    assert "2 additional finding(s) omitted." in context


def test_investigation_text_is_bounded():
    long_text = "x" * (MAX_INVESTIGATION_TEXT_LENGTH + 100)

    investigation = Investigation(
        thread_id="thread-123",
        objective=long_text,
        questions=[InvestigationQuestion(content=long_text)],
    )

    context = _build_loop_context(
        {
            "task": {"goal": "Test bounded context."},
            "agentic_loop_investigation": investigation,
        }
    )

    assert long_text not in context
    assert "x" * MAX_INVESTIGATION_TEXT_LENGTH in context
    assert "..." in context


def test_missing_or_invalid_investigation_does_not_break_context():
    state = {
        "task": {"goal": "Investigate database connectivity."},
        "agentic_loop_investigation": None,
    }

    context = _build_loop_context(state)

    assert "## Investigation" not in context
    assert "No additional task context is available." in context

    invalid_state = {
        "task": {"goal": "Investigate database connectivity."},
        "agentic_loop_investigation": SimpleNamespace(
            objective=None,
            status=None,
            revision="invalid",
            questions=None,
            findings=None,
        ),
    }

    invalid_context = _build_loop_context(invalid_state)

    assert "## Investigation" not in invalid_context


def test_build_context_preserves_capability_and_observation_sections():
    context = build_agentic_loop_context(
        state={
            "task": {"goal": "Inspect the project."},
            "agentic_loop_investigation": _investigation(),
        },
        observations=["The project directory was inspected."],
        capabilities=[],
    )

    assert context.goal == "Inspect the project."
    assert context.loop_context.startswith("## Investigation")
    assert context.available_capabilities == "No capabilities are available."
    assert "The project directory was inspected." in context.observations
