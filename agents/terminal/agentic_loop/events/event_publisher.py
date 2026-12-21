from __future__ import annotations

from collections.abc import Sequence

from agents.terminal.agentic_loop.events.event_models import InvestigationEvent

def next_event_sequence(events: Sequence[InvestigationEvent]) -> int:
    """Return the next sequence number for one investigation event log."""

    if not events:
        return 1

    return events[-1].event_sequence + 1


def append_investigation_event(
    events: Sequence[InvestigationEvent],
    event: InvestigationEvent,
) -> list[InvestigationEvent]:
    """Append one event while preserving the invocation-scoped event log.

    The LangGraph Main Agent is currently the only publisher.

    This function enforces:
    - One investigation per event log.
    - Unique event IDs.
    - Contiguous event sequence allocation.
    """

    current = list(events)

    if current:
        investigation_id = current[0].investigation_id

        if event.investigation_id != investigation_id:
            raise ValueError(
                "An Investigation event log cannot contain "
                "multiple investigations."
            )

        if any(
            existing.event_id == event.event_id
            for existing in current
        ):
            raise ValueError(
                "event_id must be unique within an investigation event log."
            )

    expected_sequence = next_event_sequence(current)

    if event.event_sequence != expected_sequence:
        raise ValueError(
            "event_sequence must be contiguous within the Main Agent "
            "event log; "
            f"expected {expected_sequence}, got {event.event_sequence}."
        )

    return [*current, event]