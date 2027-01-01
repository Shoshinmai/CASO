import pytest

from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
    InvestigationStatus,
    InvestigationQuestion,
)
from agents.terminal.nodes import task_initializer


def _initial_state(tmp_path):
    return {
        "goal": "Investigate why database connectivity is failing.",
        "workspace": str(tmp_path),
    }


def _config():
    return {
        "configurable": {
            "thread_id": "thread-123",
        }
    }


def _investigation_from_event(event):
    return Investigation(
        investigation_id=event.investigation_id,
        thread_id=event.thread_id,
        objective=event.objective,
        status=InvestigationStatus.ACTIVE,
        questions=[
            InvestigationQuestion(
                content="Which database is configured?"
            )
        ],
    )


@pytest.mark.asyncio
async def test_initializer_constructs_authoritative_investigation(
    monkeypatch,
    tmp_path,
):
    captured = {}

    async def fake_handle_investigation_started(event, *, model):
        captured["event"] = event
        captured["model"] = model
        return _investigation_from_event(event)

    monkeypatch.setattr(
        task_initializer,
        "handle_investigation_started",
        fake_handle_investigation_started,
    )

    result = await task_initializer.task_initializer_node(
        _initial_state(tmp_path),
        _config(),
    )

    investigation = result["agentic_loop_investigation"]

    assert captured["model"] == task_initializer.DEFAULT_AGENTIC_LOOP_MODEL

    assert investigation.investigation_id == result["agentic_loop_investigation_id"]
    assert investigation.thread_id == "thread-123"
    assert investigation.objective == _initial_state(tmp_path)["goal"]

    assert result["agentic_loop_investigation_ledger"] == []
    assert result["agentic_loop_investigation_idempotency"] == {}

    events = result["agentic_loop_investigation_events"]

    assert len(events) == 1
    assert events[0] == captured["event"]
    assert events[0].event_type == "INVESTIGATION_STARTED"


@pytest.mark.asyncio
async def test_initializer_propagates_investigation_initialization_failure(
    monkeypatch,
    tmp_path,
):
    async def fake_handle_investigation_started(event, *, model):
        raise RuntimeError("Investigation initialization failed.")

    monkeypatch.setattr(
        task_initializer,
        "handle_investigation_started",
        fake_handle_investigation_started,
    )

    with pytest.raises(
        RuntimeError,
        match="Investigation initialization failed",
    ):
        await task_initializer.task_initializer_node(
            _initial_state(tmp_path),
            _config(),
        )


@pytest.mark.asyncio
async def test_initializer_rejects_missing_thread_id(tmp_path):
    with pytest.raises(ValueError, match="thread_id"):
        await task_initializer.task_initializer_node(
            _initial_state(tmp_path),
            {"configurable": {}},
        )
