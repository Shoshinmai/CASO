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

    async def ainvoke(self, arguments):
        return {
            "status": "success",
            "message": "Capability completed.",
        }


@pytest.mark.asyncio
async def test_workspace_cleanup_failure_preserves_returned_capability_result(
    monkeypatch,
):
    @contextmanager
    def workspace_scope_with_cleanup_failure(_workspace):
        yield
        raise RuntimeError("Workspace cleanup failed.")

    monkeypatch.setattr(
        agentic_loop_operations,
        "workspace_scope",
        workspace_scope_with_cleanup_failure,
    )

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

    monkeypatch.setattr(
        agentic_loop_operations,
        "format_capability_observation",
        lambda **kwargs: "Capability completed successfully.",
    )

    decision = AgenticLoopDecision(
        action=AgenticLoopAction.CAPABILITY,
        rationale="Test workspace cleanup handling.",
        capability_name="fake_capability",
        arguments={},
    )

    step = await agentic_loop_operations.execute_selected_capability(
        decision,
        capabilities=[FakeCapability()],
        sequence=1,
        workspace_root="/tmp/test-workspace",
    )

    assert step.tool_result.outcome == ToolExecutionOutcome.RETURNED

    assert step.raw_result == {
        "status": "success",
        "message": "Capability completed.",
    }

    assert "Workspace cleanup failed" in step.observation.content

    assert "workspace cleanup failed" in step.action_summary.lower()