from __future__ import annotations

from agents.terminal.agentic_loop.events.event_models import (
    InvestigationStartedEvent,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
    InvestigationQuestion,
    InvestigationStatus,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InitialInvestigationQuestionsProposal,
)


def create_initial_investigation(
    *,
    started_event: InvestigationStartedEvent,
    proposal: InitialInvestigationQuestionsProposal,
) -> Investigation:
    """Construct an authoritative Investigation from validated inputs.

    The start event owns invocation identity and original objective.
    The proposal supplies only the initial Question content.

    All domain identifiers, statuses, and relationships are created
    and validated by the deterministic domain layer.
    """

    if not isinstance(started_event, InvestigationStartedEvent):
        raise TypeError(
            "started_event must be an InvestigationStartedEvent."
        )

    if not isinstance(proposal, InitialInvestigationQuestionsProposal):
        raise TypeError(
            "proposal must be an InitialInvestigationQuestionsProposal."
        )

    questions = [
        InvestigationQuestion(content=question)
        for question in proposal.questions
    ]

    return Investigation(
        investigation_id=started_event.investigation_id,
        thread_id=started_event.thread_id,
        objective=started_event.objective,
        status=InvestigationStatus.ACTIVE,
        questions=questions,
        findings=[],
    )