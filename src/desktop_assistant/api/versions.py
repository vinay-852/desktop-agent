"""The version registry and the plan for retiring an old API shape."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ApiVersion:
    """One supported API shape."""

    name: str
    status: str
    notes: str = ""
    sunset: str | None = None


#: v1 is current. A future v2 ships alongside v1 for at least one release; v1 then
#: moves to "deprecated" with a Sunset header, and is removed only after that date.
VERSIONS: tuple[ApiVersion, ...] = (
    ApiVersion("v1", "current", "the first stable shape, served under /api/v1"),
)

CURRENT = "v1"


def supported() -> tuple[str, ...]:
    """Return the version names a caller can use today."""
    return tuple(version.name for version in VERSIONS if version.status != "retired")
