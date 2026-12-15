"""Three-way merge for text records edited from two places.

Two writers that changed different lines are combined automatically; overlapping
changes are marked with ``<<<<<<< ours`` / ``>>>>>>> theirs`` so a caller can show
them to the user instead of silently losing one side. This is the conflict rule the
data layer offers: no automatic last-write-wins, no hidden data loss.
"""

from __future__ import annotations

from dataclasses import dataclass
from difflib import SequenceMatcher

_OURS = "<<<<<<< ours\n"
_SPLIT = "=======\n"
_THEIRS = ">>>>>>> theirs\n"


@dataclass(frozen=True)
class MergeResult:
    """The merged text and how many conflicting regions it contains."""

    text: str
    conflicts: int

    @property
    def clean(self) -> bool:
        """True when both sides were combined without a conflict."""
        return self.conflicts == 0


def _hunks(base: list[str], other: list[str]) -> list[tuple[int, int, list[str]]]:
    """Return the changed regions of ``other`` relative to ``base``."""
    return [
        (start, end, other[new_start:new_end])
        for tag, start, end, new_start, new_end in SequenceMatcher(
            None, base, other, autojunk=False
        ).get_opcodes()
        if tag != "equal"
    ]


def _touches(left: tuple[int, int], right: tuple[int, int]) -> bool:
    """Return whether two half-open line ranges overlap, treating insertions as points."""
    left_start, left_end = left
    right_start, right_end = right
    if left_start == left_end and right_start == right_end:
        return left_start == right_start
    if left_start == left_end:
        return right_start <= left_start < right_end
    if right_start == right_end:
        return left_start <= right_start < left_end
    return left_start < right_end and right_start < left_end


def three_way_merge(base: str, ours: str, theirs: str) -> MergeResult:
    """Combine ``ours`` and ``theirs`` against their common ``base``."""
    if ours == theirs:
        return MergeResult(ours, 0)
    if base == ours:
        return MergeResult(theirs, 0)
    if base == theirs:
        return MergeResult(ours, 0)

    base_lines = base.splitlines(keepends=True)
    hunks = [
        (start, end, replacement, "ours")
        for start, end, replacement in _hunks(base_lines, ours.splitlines(keepends=True))
    ]
    hunks += [
        (start, end, replacement, "theirs")
        for start, end, replacement in _hunks(base_lines, theirs.splitlines(keepends=True))
    ]
    hunks.sort(key=lambda hunk: (hunk[0], hunk[1]))

    output: list[str] = []
    conflicts = 0
    position = 0
    index = 0
    while index < len(hunks):
        group = [hunks[index]]
        index += 1
        while index < len(hunks) and any(
            _touches((member[0], member[1]), (hunks[index][0], hunks[index][1])) for member in group
        ):
            group.append(hunks[index])
            index += 1

        start = min(member[0] for member in group)
        end = max(member[1] for member in group)
        output.extend(base_lines[position:start])
        position = max(position, end)

        sides = {member[3] for member in group}
        if len(sides) == 1:
            for member in group:
                output.extend(member[2])
            continue

        ours_text = "".join("".join(member[2]) for member in group if member[3] == "ours")
        theirs_text = "".join("".join(member[2]) for member in group if member[3] == "theirs")
        if ours_text == theirs_text:
            output.append(ours_text)
            continue
        conflicts += 1
        output.append(_OURS)
        output.append(ours_text if ours_text.endswith("\n") or not ours_text else f"{ours_text}\n")
        output.append(_SPLIT)
        output.append(
            theirs_text if theirs_text.endswith("\n") or not theirs_text else f"{theirs_text}\n"
        )
        output.append(_THEIRS)

    output.extend(base_lines[position:])
    return MergeResult("".join(output), conflicts)
