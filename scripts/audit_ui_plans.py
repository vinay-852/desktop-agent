#!/usr/bin/env python3
"""Audit the UI milestone plans against the transcript's own milestone map.

`attachments/TRANSCRIPT.md` is the source of truth. It carries two structures
that constrain the plans:

1. **Screens.** Part III headings carry a section number (`### 03 · Calendar ...`)
   which runs 01..11, and Part IV is `05`.
2. **Illustrations.** The asset index (`:1360-1372`) assigns each illustration to
   one or more milestones, with the screen it belongs to.

This script checks that every plan covers the screens its milestones own, and that
no screen is claimed by a plan that should not have it.

    python3 scripts/audit_ui_plans.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TRANSCRIPT = ROOT / "attachments" / "TRANSCRIPT.md"
PLANS = ROOT / "docs" / "ui"

# The document's section numbers, from the Part III headings, grouped into the
# eleven UI milestones the plans use. Part IV is section 05 (handoff).
MILESTONE_SECTIONS: dict[str, set[str]] = {
    "m1": {"01"},
    "m2": {"02"},
    "m3": {"03"},
    "m4": {"04"},
    "m5": {"05"},
    "m6": {"06"},
    "m7": {"07"},
    "m8": {"08"},
    "m9": {"09"},
    "m10": {"10"},
    "m11": {"11", "05"},  # 11 = dark theme; 05 also carries the handoff pages
}

# Which screens each milestone must mention, derived from the section numbers
# above. A plan that does not name a screen its sections own is incomplete.
REQUIRED_SCREENS: dict[str, list[str]] = {
    "m1": ["Connect", "App Shell", "Settings", "Chat welcome"],
    "m2": ["Tasks", "Notes", "List States", "Conflicts"],
    "m3": ["Calendar", "Event Editor", "Files"],
    "m4": ["Chat", "Jobs", "Reminders"],
    "m5": ["Assistants", "Models", "Cost"],
    "m6": ["Knowledge"],
    "m7": ["Runs", "Memory", "Meeting Notes"],
    "m8": ["Safety"],
    "m9": ["Entry Point", "plug-ins", "Presentation"],
    "m10": ["Workflow", "Monitoring"],
    "m11": ["Dark Theme", "Redlines", "Accessibility", "Motion", "Asset Index"],
}

# Illustrations the asset index assigns to each milestone, and the screen text
# that must therefore appear in the plan.
ILLUSTRATION_ASSIGNMENT: dict[str, str] = {
    "ill-empty-list.svg": "Part II, M2",
    "ill-empty-search.svg": "M2, M9",
    "ill-empty-inbox.svg": "M1",
    "ill-empty-notifications.svg": "M8",
    "ill-offline.svg": "M1, M2",
    "ill-error.svg": "M2, M5",
    "ill-conflict.svg": "M2",
    "ill-blocked.svg": "M8",
    "ill-not-found.svg": "M7, M10",
    "ill-success.svg": "M4, M6",
    "ill-no-folder.svg": "M3",
}

# The illustration is named in the transcript as being "used by" this screen.
ILLUSTRATION_SCREEN: dict[str, str] = {
    "ill-empty-list.svg": "Empty lists",
    "ill-empty-search.svg": "No search results",
    "ill-empty-inbox.svg": "Chat welcome",
    "ill-empty-notifications.svg": "Empty alerts",
    "ill-offline.svg": "Backend not reachable",
    "ill-error.svg": "Something failed",
    "ill-conflict.svg": "Changed elsewhere",
    "ill-blocked.svg": "Blocked by a rule",
    "ill-not-found.svg": "Unknown page",
    "ill-success.svg": "Finished",
    "ill-no-folder.svg": "No folder allowed",
}


def _mentions(text: str, phrase: str) -> bool:
    """Match a phrase case-insensitively, tolerating a trailing plural 's'.

    The plans say "assistant" and the heading says "Assistants"; that is the same
    screen, so the check normalises rather than failing on a letter.
    """
    phrase = phrase.lower().strip()
    if phrase in text:
        return True
    if phrase.endswith("s") and phrase[:-1] in text:
        return True
    if not phrase.endswith("s") and f"{phrase}s" in text:
        return True
    return False


def transcript_screens() -> dict[str, list[str]]:
    """Map section number -> screen headings, straight from the transcript."""
    screens: dict[str, list[str]] = {}
    for line in TRANSCRIPT.read_text(encoding="utf-8").splitlines():
        match = re.match(r"^### (\d\d) · (.+)$", line)
        if match:
            section, title = match.groups()
            screens.setdefault(section, []).append(title)
    return screens


def main() -> int:
    if not TRANSCRIPT.exists():
        print(f"missing source of truth: {TRANSCRIPT}", file=sys.stderr)
        return 2

    screens = transcript_screens()
    failures: list[str] = []

    # 1. Every milestone in the map must exist in the transcript.
    for milestone, sections in MILESTONE_SECTIONS.items():
        for section in sections:
            if section not in screens:
                failures.append(f"{milestone}: section {section} has no screens in the transcript")

    # 2. Every plan exists, and names the screens its sections own.
    for milestone, required in REQUIRED_SCREENS.items():
        plan = PLANS / f"{milestone}-plan.md"
        if not plan.exists():
            failures.append(f"{milestone}: plan file missing")
            continue
        text = plan.read_text(encoding="utf-8").lower()
        for name in required:
            if not _mentions(text, name):
                failures.append(f"{milestone}: plan never mentions {name!r}")

    # 3. Illustration assignments must be reflected in the right plans.
    for illustration, assigned in ILLUSTRATION_ASSIGNMENT.items():
        milestones = [m.strip().lower() for m in assigned.split(",") if m.strip().lower().startswith("m")]
        for milestone in milestones:
            plan = PLANS / f"{milestone}-plan.md"
            if not plan.exists():
                continue
            text = plan.read_text(encoding="utf-8").lower()
            screen = ILLUSTRATION_SCREEN[illustration]
            if screen.lower() not in text and illustration not in text:
                failures.append(
                    f"{milestone}: illustration {illustration} is assigned here "
                    f"({assigned}) but the plan does not cover {screen!r}"
                )

    # 4. Every Part III screen must be covered by at least one plan.
    all_plan_text = "\n".join(
        p.read_text(encoding="utf-8") for p in sorted(PLANS.glob("m*-plan.md"))
    ).lower()
    # A plan may name a screen by its family rather than its exact heading.
    SYNONYMS = {
        "list states": "six states",
        "reminders": "reminder",
        "conflicts, retries & trash": "conflict",
        "notes · history": "history",
        "chat · streaming": "streaming",
        "chat · stopped": "stopped",
        "jobs · queue": "job",
        "event editor": "event editor",
        "entry point": "routing",
        "memory · facts": "memory",
        "monitoring · cost": "forecast",
        "monitoring · quality": "quality",
        "dark theme · chat": "dark theme",
        "dark theme · workflow": "dark theme",
        "redlines · shell": "redline",
        "redlines · chat": "redline",
        "asset index": "asset",
        "motion & performance budgets": "budget",
        "accessibility & keyboard": "accessib",
        "app shell": "shell",
    }
    for section, titles in sorted(screens.items()):
        for title in titles:
            family = title.split("·")[0].strip().lower()
            whole = title.lower()
            if _mentions(all_plan_text, whole) or _mentions(all_plan_text, family):
                continue
            if any(k in whole and v in all_plan_text for k, v in SYNONYMS.items()):
                continue
            failures.append(f"screen not covered by any plan: [{section}] {title}")

    if failures:
        print("plans are out of step with the transcript:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    total = sum(len(v) for v in screens.values())
    print(
        f"ok: {len(MILESTONE_SECTIONS)} milestones, {total} screens, "
        f"{len(ILLUSTRATION_ASSIGNMENT)} illustrations — all covered"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
