from contextlib import contextmanager

import pytest

from agents.terminal.agentic_loop import agentic_loop_operations
from agents.terminal.agentic_loop.agentic_loop_models import (
    AgenticLoopAction,
    AgenticLoopDecision,
)
from agents.terminal.observer.agentic_loop_observation_models import (
    ToolExecutionOutcome,
)


class FakeCapability:
    name = "fake_capability"

    def __init__(self, result=None, error=None, calls=None):
        self.result = result
        self.error = error
        self.calls = calls if calls is not None else []

    async def ainvoke(self, arguments):
        self.calls.append("executed")

        if self.error is not None:
            raise self.error

        return self.result


def _decision():
    return AgenticLoopDecision(
        action=AgenticLoopAction.CAPABILITY,
        rationale="Test capability execution.",
        capability_name="fake_capability",
        arguments={},
    )


def _patch_persistence(monkeypatch):
    monkeypatch.setattr(
        agentic_loop_operations.artifact_store,
        "save_tool_result",
        lambda **kwargs: "artifact-123",
    )

    monkeypatch.setattr(
        agentic_loop_operations.artifact_store,
        "get",
        lambda artifact_id: object(),
    )

    async def no_evidence(**kwargs):
        return None

    monkeypatch.setattr(
        agentic_loop_operations,
        "retain_agentic_loop_evidence",
        no_evidence,
    )

    @contextmanager
    def workspace_scope(_workspace):
        yield

    monkeypatch.setattr(
        agentic_loop_operations,
        "workspace_scope",
        workspace_scope,
    )


@pytest.mark.asyncio
async def test_attempt_callback_runs_immediately_before_capability_execution(
    monkeypatch,
):
    _patch_persistence(monkeypatch)

    order = []

    capability = FakeCapability(
        result={"success": True},
        calls=order,
    )

    def on_attempt_started():
        order.append("attempt_started")

    step = await agentic_loop_operations.execute_selected_capability(
        _decision(),
        capabilities=[capability],
        sequence=1,
        on_attempt_started=on_attempt_started,
    )

    assert order == ["attempt_started", "executed"]

    assert step.tool_result.outcome == ToolExecutionOutcome.RETURNED


@pytest.mark.asyncio
async def test_unknown_capability_does_not_start_attempt():
    started = []

    step = await agentic_loop_operations.execute_selected_capability(
        _decision(),
        capabilities=[],
        sequence=1,
        on_attempt_started=lambda: started.append(True),
    )

    assert started == []

    assert step.tool_result.outcome == ToolExecutionOutcome.NOT_ATTEMPTED


@pytest.mark.asyncio
async def test_execution_exception_occurs_after_attempt_started(
    monkeypatch,
):
    _patch_persistence(monkeypatch)

    started = []

    capability = FakeCapability(
        error=RuntimeError("Capability execution failed.")
    )

    step = await agentic_loop_operations.execute_selected_capability(
        _decision(),
        capabilities=[capability],
        sequence=1,
        on_attempt_started=lambda: started.append(True),
    )

    assert started == [True]

    assert step.tool_result.outcome == ToolExecutionOutcome.RAISED_EXCEPTION


@pytest.mark.asyncio
async def test_workspace_preparation_failure_does_not_start_attempt(
    monkeypatch,
):
    started = []

    @contextmanager
    def failing_workspace_scope(_workspace):
        raise RuntimeError("Workspace preparation failed.")
        yield

    monkeypatch.setattr(
        agentic_loop_operations,
        "workspace_scope",
        failing_workspace_scope,
    )

    capability = FakeCapability(result={"success": True})

    step = await agentic_loop_operations.execute_selected_capability(
        _decision(),
        capabilities=[capability],
        sequence=1,
        on_attempt_started=lambda: started.append(True),
    )

    assert started == []

    assert step.tool_result.outcome == ToolExecutionOutcome.NOT_ATTEMPTED