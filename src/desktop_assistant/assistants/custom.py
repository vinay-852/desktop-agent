"""Assistants the user builds: a name, instructions, a tool set and an access level.

A custom assistant is not code. It is a row describing which of the registered
tools it may use and what it should do, so the same runner, approvals and audit
that cover the built-in assistants cover these too.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

from desktop_assistant.errors import NotFoundError, ValidationError
from desktop_assistant.observability.events import utc_now_iso
from desktop_assistant.storage.database import Database

ACCESS_LEVELS = ("read", "read_write", "none")
MAX_INSTRUCTIONS = 8000


@dataclass(frozen=True, slots=True)
class CustomAssistant:
    """One assistant the user made."""

    name: str
    description: str
    instructions: str
    tools: list[str]
    access: str
    enabled: bool
    created_at: str
    updated_at: str


def _row(row: Any) -> CustomAssistant:
    return CustomAssistant(
        name=row["name"],
        description=row["description"],
        instructions=row["instructions"],
        tools=json.loads(row["tools"] or "[]"),
        access=row["access"],
        enabled=bool(row["enabled"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )


def _slug(name: Any) -> str:
    import re

    text = str(name or "").strip().lower()
    if not re.fullmatch(r"[a-z0-9_]{1,40}", text):
        raise ValidationError(
            "an assistant name uses lowercase letters, numbers and underscores", field="name"
        )
    return text


class AssistantStore:
    """Saved custom assistants."""

    def __init__(self, db: Database) -> None:
        self._db = db

    def list(self) -> list[CustomAssistant]:
        with self._db.connection() as conn:
            rows = conn.execute("SELECT * FROM assistants ORDER BY created_at").fetchall()
        return [_row(row) for row in rows]

    def get(self, name: str) -> CustomAssistant:
        with self._db.connection() as conn:
            row = conn.execute("SELECT * FROM assistants WHERE name = ?", (name,)).fetchone()
        if row is None:
            raise NotFoundError("assistant", name)
        return _row(row)

    def create(self, body: dict[str, Any], known_tools: set[str]) -> CustomAssistant:
        name = _slug(body.get("name"))
        tools = self._tools(body.get("tools"), known_tools)
        access = str(body.get("access") or "read")
        if access not in ACCESS_LEVELS:
            raise ValidationError(f"access must be one of {', '.join(ACCESS_LEVELS)}", field="access")
        instructions = str(body.get("instructions") or "").strip()
        if not instructions:
            raise ValidationError("instructions are required", field="instructions")
        if len(instructions) > MAX_INSTRUCTIONS:
            raise ValidationError("instructions are too long", field="instructions")
        now = utc_now_iso()
        with self._db.transaction() as conn:
            if conn.execute("SELECT 1 FROM assistants WHERE name = ?", (name,)).fetchone():
                raise ValidationError(f"an assistant named {name!r} already exists", field="name")
            conn.execute(
                "INSERT INTO assistants (name, description, instructions, tools, access, enabled, "
                "created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    name,
                    str(body.get("description") or "")[:200],
                    instructions,
                    json.dumps(tools),
                    access,
                    1 if body.get("enabled", True) else 0,
                    now,
                    now,
                ),
            )
        return self.get(name)

    def update(self, name: str, body: dict[str, Any], known_tools: set[str]) -> CustomAssistant:
        current = self.get(name)
        changes: dict[str, Any] = {}
        if "instructions" in body:
            instructions = str(body["instructions"]).strip()
            if not instructions:
                raise ValidationError("instructions are required", field="instructions")
            changes["instructions"] = instructions[:MAX_INSTRUCTIONS]
        if "description" in body:
            changes["description"] = str(body["description"])[:200]
        if "tools" in body:
            changes["tools"] = json.dumps(self._tools(body["tools"], known_tools))
        if "access" in body:
            if body["access"] not in ACCESS_LEVELS:
                raise ValidationError("unknown access level", field="access")
            changes["access"] = body["access"]
        if "enabled" in body:
            changes["enabled"] = 1 if body["enabled"] else 0
        if not changes:
            return current
        changes["updated_at"] = utc_now_iso()
        assignments = ", ".join(f"{key} = ?" for key in changes)
        with self._db.transaction() as conn:
            conn.execute(
                f"UPDATE assistants SET {assignments} WHERE name = ?",
                (*changes.values(), name),
            )
        return self.get(name)

    def delete(self, name: str) -> None:
        self.get(name)
        with self._db.transaction() as conn:
            conn.execute("DELETE FROM assistants WHERE name = ?", (name,))

    @staticmethod
    def _tools(value: Any, known: set[str]) -> list[str]:
        if value is None:
            return []
        if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
            raise ValidationError("tools must be a list of names", field="tools")
        unknown = [item for item in value if item not in known]
        if unknown:
            raise ValidationError(
                f"unknown tool(s): {', '.join(sorted(unknown))}", field="tools"
            )
        return sorted(set(value))
