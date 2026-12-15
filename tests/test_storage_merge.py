"""Three-way merge: the rule for combining two writers."""

from __future__ import annotations

import pytest

from desktop_assistant.errors import MergeConflictError
from desktop_assistant.storage import Storage
from desktop_assistant.storage.merge import three_way_merge

BASE = "one\ntwo\nthree\n"


def test_identical_writes_merge_to_the_same_text() -> None:
    result = three_way_merge(BASE, "one\nTWO\nthree\n", "one\nTWO\nthree\n")
    assert result.clean
    assert result.text == "one\nTWO\nthree\n"


def test_one_side_unchanged_takes_the_other() -> None:
    assert three_way_merge(BASE, BASE, "one\nTWO\nthree\n").text == "one\nTWO\nthree\n"
    assert three_way_merge(BASE, "one\nTWO\nthree\n", BASE).text == "one\nTWO\nthree\n"


def test_changes_to_different_lines_are_combined() -> None:
    ours = "ONE\ntwo\nthree\n"
    theirs = "one\ntwo\nTHREE\n"
    result = three_way_merge(BASE, ours, theirs)
    assert result.clean
    assert result.text == "ONE\ntwo\nTHREE\n"


def test_changes_to_the_same_line_conflict() -> None:
    result = three_way_merge(BASE, "one\nOURS\nthree\n", "one\nTHEIRS\nthree\n")
    assert result.conflicts == 1
    assert not result.clean
    assert "<<<<<<< ours" in result.text
    assert "OURS" in result.text and "THEIRS" in result.text
    assert ">>>>>>> theirs" in result.text


def test_insertions_at_different_points_are_kept() -> None:
    result = three_way_merge(BASE, "zero\n" + BASE, BASE + "four\n")
    assert result.clean
    assert result.text == "zero\none\ntwo\nthree\nfour\n"


def test_insertions_at_the_same_point_conflict() -> None:
    result = three_way_merge(BASE, "ours\n" + BASE, "theirs\n" + BASE)
    assert result.conflicts == 1
    assert "ours" in result.text and "theirs" in result.text


def test_adding_a_line_next_to_a_changed_line_does_not_conflict() -> None:
    ours = "one\ntwo\nthree\nfour\n"
    theirs = "one\nTWO\nthree\n"
    result = three_way_merge(BASE, ours, theirs)
    assert result.clean
    assert result.text == "one\nTWO\nthree\nfour\n"


def test_empty_base_is_treated_as_two_insertions() -> None:
    assert three_way_merge("", "hello\n", "hello\n").text == "hello\n"
    assert three_way_merge("", "hello\n", "bye\n").conflicts == 1


def test_note_merge_combines_two_writers(storage: Storage) -> None:
    note = storage.notes.create(title="Shared", body="alpha\nbeta\ngamma\n")
    storage.notes.update(note.id, expected_version=1, body="ALPHA\nbeta\ngamma\n")
    merged = storage.notes.update_merged(note.id, base_version=1, body="alpha\nbeta\nGAMMA\n")
    assert merged.body == "ALPHA\nbeta\nGAMMA\n"
    assert merged.version == 3


def test_note_merge_refuses_overlapping_writes(storage: Storage) -> None:
    note = storage.notes.create(body="alpha\nbeta\ngamma\n")
    storage.notes.update(note.id, expected_version=1, body="alpha\nBETA-1\ngamma\n")
    with pytest.raises(MergeConflictError) as caught:
        storage.notes.update_merged(note.id, base_version=1, body="alpha\nBETA-2\ngamma\n")
    assert caught.value.conflicts == 1
    assert "BETA-1" in caught.value.merged_text
    assert "BETA-2" in caught.value.merged_text
    assert storage.notes.require(note.id).body == "alpha\nBETA-1\ngamma\n"


def test_note_merge_of_unknown_note_is_not_found(storage: Storage) -> None:
    from desktop_assistant.errors import NotFoundError

    with pytest.raises(NotFoundError):
        storage.notes.update_merged("note_missing", base_version=1, body="x")
