"""What is said to agents, and what they say, in the form that is needed."""

from agenteller.agents.agent import Request

LONGEST_SAID = 300  # characters of the agent's own words in a problem


def prompt_for(request: Request, is_new: bool) -> str:
    """The message, with what the agent doesn't know yet."""
    if is_new and request.history:
        said = "\n\n".join(f"{'User' if turn.sender == 'user' else 'You'}: {turn.text}" for turn in request.history)
        return f"This chat began earlier. What was said until now:\n\n{said}\n\n---\n\nMy new message:\n\n{request.text}"
    if request.is_retry and not is_new:
        return f"Please answer this message again. Your new answer replaces the last one:\n\n{request.text}"
    return request.text


def as_dict(value) -> dict:
    return value if isinstance(value, dict) else {}


def shortened(text: str) -> str:
    text = " ".join(text.split())
    return text if len(text) <= LONGEST_SAID else text[:LONGEST_SAID] + "…"
