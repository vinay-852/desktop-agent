"""Exception hierarchy shared by the assistant."""

from __future__ import annotations

from collections.abc import Sequence


class AssistantError(Exception):
    """Base class for every error raised by the assistant."""


class ConfigError(AssistantError):
    """A configuration problem, possibly several problems reported together."""

    def __init__(self, problems: Sequence[str]) -> None:
        """Store every problem so callers can report them all at once."""
        self.problems: list[str] = [problems] if isinstance(problems, str) else list(problems)
        super().__init__("; ".join(self.problems))

    def __str__(self) -> str:
        """Return the problems as one semicolon separated line."""
        return "; ".join(self.problems)


class MissingSecretError(AssistantError):
    """A secret required for the requested operation has not been configured."""
