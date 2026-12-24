from __future__ import annotations

from agents.terminal.agentic_loop.events.event_models import (
    InvestigationStartedEvent,
)

from agents.terminal.agentic_loop.investigator.investigation_factory import (
    create_initial_investigation,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InitialInvestigationQuestionsProposal,
)

from agents.terminal.prompts.investigation_agent_prompt import (
    INVESTIGATION_INITIAL_QUESTIONS_PROMPT,
)

from llm.llmclient import call_nvidia


async def handle_investigation_started(
    event: InvestigationStartedEvent,
    *,
    model: str,
) -> Investigation:
    """Handle INVESTIGATION_STARTED and construct the initial Investigation.

    The LLM proposes initial Question content.

    The deterministic factory constructs and validates the
    authoritative Investigation aggregate.
    """

    if not isinstance(event, InvestigationStartedEvent):
        raise TypeError(
            "event must be an InvestigationStartedEvent."
        )

    if not isinstance(model, str) or not model.strip():
        raise ValueError(
            "A non-empty Investigation Agent model must be supplied."
        )

    prompt = INVESTIGATION_INITIAL_QUESTIONS_PROMPT.format(
        objective=event.objective,
    )

    proposal = await call_nvidia(
        prompt=prompt,
        model=model,
        subagent=True,
        state_model=InitialInvestigationQuestionsProposal,
    )

    if not isinstance(proposal, InitialInvestigationQuestionsProposal):
        raise TypeError(
            "The LLM client returned an unexpected proposal type: "
            f"{type(proposal).__name__}."
        )

    return create_initial_investigation(
        started_event=event,
        proposal=proposal,
    )