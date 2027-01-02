"""What the user decides about an agent on a computer: how long it stays open, and how much of it."""

from pydantic import BaseModel, Field

MINUTE = 60  # seconds


class Options(BaseModel):
    """Saved with the agent's other settings. The values here are only for an agent whose user hasn't chosen yet."""

    close_after: int = Field(default=10, ge=0, le=7 * 24 * 60)
    """Minutes without a reply until it's closed. 0 is never."""
    most_open: int = Field(default=3, ge=1, le=50)
    """Chats that stay open at the same time, because each can take a lot of memory."""
    waits_for_tasks: bool = True
    """Whether it stays open while something it started in the background is running. Only Claude Code says so."""

    @classmethod
    def of(cls, settings: dict) -> "Options":
        return cls.model_validate({name: settings[name] for name in cls.model_fields if name in settings})
