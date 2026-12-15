"""Rules, written as settings, that decide what an assistant may do.

The policy is consulted before every tool call and workflow action. It knows the
assistant's allowed tools and workspaces, its daily budget, whether an action needs
approval, and whether the request came from untrusted content.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

MUTATING_ACTIONS = frozenset(
    {
        "create_task",
        "complete_task",
        "create_event",
        "move_event",
        "cancel_event",
        "remember",
        "forget",
    }
)


@dataclass(frozen=True)
class Decision:
    """What the policy decided about one action."""

    allowed: bool
    requires_approval: bool
    reason: str = ""
    preview: dict[str, Any] = field(default_factory=dict)


class Policy:
    """Evaluate an action against the user's settings."""

    def __init__(self, settings_provider: Callable[[], Any]) -> None:
        """Bind the policy to the current settings."""
        self._settings = settings_provider

    def decide(
        self,
        assistant: str,
        action: str,
        args: Mapping[str, Any] | None = None,
        *,
        tainted: bool = False,
        workspace: str | None = None,
        daily_spend: float = 0.0,
        dry_run: bool = False,
    ) -> Decision:
        """Return whether the action may run, needs approval, or is blocked."""
        settings = self._settings()
        if not getattr(settings, "safety_enabled", True):
            return Decision(True, False, "safety is disabled")
        limits = (getattr(settings, "assistant_limits", {}) or {}).get(assistant, {})
        allowed_tools = limits.get("tools")
        if allowed_tools is not None and action not in allowed_tools:
            return Decision(
                False,
                False,
                f"{assistant} may not use {action}",
                {"allowed_tools": list(allowed_tools)},
            )
        allowed_workspaces = limits.get("workspaces")
        if workspace and allowed_workspaces is not None and workspace not in allowed_workspaces:
            return Decision(
                False,
                False,
                f"{assistant} may not touch workspace {workspace}",
                {"allowed_workspaces": list(allowed_workspaces)},
            )
        budget = limits.get("daily_spend_usd")
        if budget is not None and float(daily_spend) >= float(budget):
            return Decision(
                False,
                False,
                f"{assistant} has used its daily budget (${float(budget):.2f})",
                {"daily_spend": round(float(daily_spend), 6), "budget": float(budget)},
            )
        preview = {
            "assistant": assistant,
            "action": action,
            "args": dict(args or {}),
            "workspace": workspace,
            "mutating": action in MUTATING_ACTIONS,
        }
        if action in MUTATING_ACTIONS and tainted:
            return Decision(
                True,
                True,
                "the action was proposed after reading untrusted content",
                preview,
            )
        require = set(getattr(settings, "require_approval", []) or [])
        if action in require:
            return Decision(True, True, f"{action} needs the user's approval", preview)
        return Decision(True, False, "allowed", preview)
