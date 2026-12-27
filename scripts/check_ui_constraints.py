#!/usr/bin/env python3
"""Check that every constraint quoted in docs/ui/constraints.md still exists.

`attachments/TRANSCRIPT.md` is the source of truth for the UI. The constraints
register cites it by line number; this script fails if a quote has moved or
changed, so the register cannot silently drift from the design document.

    python3 scripts/check_ui_constraints.py
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTER = ROOT / "docs" / "ui" / "constraints.md"
TRANSCRIPT = ROOT / "attachments" / "TRANSCRIPT.md"

# Quote -> the line it must be on. Kept explicit rather than parsed out of the
# markdown so the check is readable and a failure names the constraint.
EXPECTED: dict[str, int] = {
    # A1 - no network
    "Requests to other hosts": 1332,
    "ill-offline.svg": 1366,
    # A2 - accessibility gate
    "All text meets 4.5:1": 1302,
    "Focus ring: 2 px teal, 3:1 against its surroundings, never removed": 1303,
    "Targets at least 32 × 32 px (44 on touch screens)": 1304,
    "Information never by colour alone (icon + word)": 1305,
    "Respect \"reduce motion\"": 1306,
    "Page works at 200% zoom": 1307,
    "Every image has alt text or is marked decorative": 1308,
    # A4 - performance budgets
    "under 2.5 s": 1323,
    "after 150 ms, visible at least 400 ms": 1324,
    "within 100 ms": 1325,
    "at most every 50 ms": 1326,
    "windowed once a list can pass 200 rows": 1327,
    "350 KB gzip or less": 1328,
    "CLS 0.1 or less": 1329,
    "200 ms or less while three things run": 1330,
    "Accessibility 95+": 1331,
    # A5 - layout and motion
    "instant | 80 ms": 110,
    "shimmer | 1.4 s loop": 114,
    "cursor | 1 s blink": 115,
    "Ease-out for things appearing, ease-in for leaving": 118,
    "never animated per letter": 119,
    "the cursor does not blink": 120,
    "218 px": 71,
    "54 px": 72,
    # A6 - shared states
    "Every list screen uses the same six states": 534,
    "nothing jumps when data arrives": 534,
    "Retrying 2 of 3": 568,
    "Not saved": 569,
    "Would do\", never \"Done": 985,
}

# Constraints whose exact wording varies; checked by substring only, any line.
ANY_LINE: list[str] = [
    "same request, no duplicate",
    "This pattern is not valid",
    "opens on the safe action",
    "links are listed in a table",
    "Ctrl K",
    "Shift+Enter",
    "Ctrl Shift Z",
    "Show this shortcut list",
    "Would do",
    "reduce motion",
]


def main() -> int:
    if not TRANSCRIPT.exists():
        print(f"missing source of truth: {TRANSCRIPT}", file=sys.stderr)
        return 2
    if not REGISTER.exists():
        print(f"missing register: {REGISTER}", file=sys.stderr)
        return 2

    lines = TRANSCRIPT.read_text(encoding="utf-8").splitlines()
    failures: list[str] = []

    for quote, line_no in EXPECTED.items():
        if line_no > len(lines):
            failures.append(f"{quote!r}: transcript has only {len(lines)} lines")
            continue
        if quote not in lines[line_no - 1]:
            found = next(
                (i + 1 for i, text in enumerate(lines) if quote in text), None
            )
            where = f"found on line {found}" if found else "not found anywhere"
            failures.append(f"{quote!r}: expected line {line_no}, {where}")

    for quote in ANY_LINE:
        if not any(quote in text for text in lines):
            failures.append(f"{quote!r}: not found in the transcript")

    # The register quotes in markdown, so escape the characters markdown escapes
    # before looking for the quote. A table row also splits on "|", so compare
    # against the first cell only.
    register_text = REGISTER.read_text(encoding="utf-8")
    for quote in EXPECTED:
        needle = quote.split("|")[0].strip()
        if not needle:
            continue
        escaped = needle.replace('"', '\\"')
        if needle not in register_text and escaped not in register_text:
            failures.append(f"{needle!r}: quoted here but missing from the register")

    if failures:
        print("UI constraints drifted from the transcript:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1

    print(
        f"ok: {len(EXPECTED)} pinned quotes on the expected lines, "
        f"{len(ANY_LINE)} substring checks, register in sync"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
