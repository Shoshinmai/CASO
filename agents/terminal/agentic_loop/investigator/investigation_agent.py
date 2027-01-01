
from __future__ import annotations

from agents.terminal.agentic_loop.events.event_models import (
    InvestigationStartedEvent,
)

from agents.terminal.agentic_loop.investigator.investigation_factory import (
    create_initial_investigation,
)

from agents.terminal.agentic_loop.investigator.investigation_interpretation import (
    InvestigationInterpretationInput,
    InvestigationInterpretationOutcome,
)

from agents.terminal.agentic_loop.investigator.investigation_models import (
    Investigation,
)

from agents.terminal.agentic_loop.investigator.investigation_proposals import (
    InitialInvestigationQuestionsProposal,
)

from agents.terminal.prompts.initial_investigation_agent_prompt import INVESTIGATION_INITIAL_QUESTIONS_PROMPT
from agents.terminal.prompts.investigation_agent_prompt import (
    INVESTIGATION_EVENT_INTERPRETATION_PROMPT,
)

from llm.llmclient import call_nvidia


async def handle_investigation_started(
    event: InvestigationStartedEvent,
    *,
    model: str,
) -> Investigation:
    """Construct the initial authoritative Investigation."""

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


async def interpret_investigation_event(
    context: InvestigationInterpretationInput,
    *,
    model: str,
) -> InvestigationInterpretationOutcome:
    """Interpret one analyzed capability event without mutating domain state."""

    if not isinstance(context, InvestigationInterpretationInput):
        raise TypeError(
            "context must be an InvestigationInterpretationInput."
        )

    if not isinstance(model, str) or not model.strip():
        raise ValueError(
            "A non-empty Investigation Agent model must be supplied."
        )

    prompt = INVESTIGATION_EVENT_INTERPRETATION_PROMPT.format(
        context=context.model_dump_json(indent=2),
    )

    outcome = await call_nvidia(
        prompt=prompt,
        model=model,
        subagent=True,
        state_model=InvestigationInterpretationOutcome,
    )

    if not isinstance(outcome, InvestigationInterpretationOutcome):
        raise TypeError(
            "The LLM client returned an unexpected interpretation outcome type: "
            f"{type(outcome).__name__}."
        )

    return outcome
