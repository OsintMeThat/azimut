"""Two versions of one record, text or table put together (`engine/saves/threeway.py`, `records.py`)."""

from __future__ import annotations

import sqlite3
from contextlib import closing

import pytest

from azimut.engine import sheets
from azimut.engine.saves import applying, comparing, records
from azimut.engine.saves.sides import Blobs, Side, _sort_files, main_of
from azimut.engine.saves.threeway import ABSENT, Meet, same
from azimut.sqlite_backend import SqliteCase

NOTE = "One.\n\nTwo.\n\nThree.\n"


def text(mine: str, theirs: str, start: str = NOTE, **how) -> tuple[str, list]:
    meet = Meet(**how)
    return meet.text(start, mine, theirs), meet.clashes


@pytest.mark.parametrize("mine, theirs, merged", [
    ("One!\n\nTwo.\n\nThree.\n", "One.\n\nTwo.\n\nThree!\n", "One!\n\nTwo.\n\nThree!\n"),
    # neighbours, with nothing between them that stayed
    ("One!\nTwo.\n", "One.\nTwo!\n", "One!\nTwo!\n"),
    # both wrote at the end, and at the start: the earlier save's first
    (NOTE + "\nMine.\n", NOTE + "\nTheirs.\n", NOTE + "\nMine.\n\nTheirs.\n"),
    ("Mine.\n\n" + NOTE, "Theirs.\n\n" + NOTE, "Mine.\n\nTheirs.\n\n" + NOTE),
    # one took a passage out, the other wrote elsewhere, and right before it
    ("One.\n\nThree.\n", "One!\n\nTwo.\n\nThree.\n", "One!\n\nThree.\n"),
    ("One.\n\nThree.\n", "One.\n\nNew.\n\nTwo.\n\nThree.\n", "One.\n\nNew.\n\nThree.\n"),
    # the same thing written by both is written once
    ("One!\n\nTwo.\n\nThree.\n", "One!\n\nTwo.\n\nThree!\n", "One!\n\nTwo.\n\nThree!\n"),
    # the last line's own ending is kept
    ("One!\n\nTwo.\n\nThree.", "One.\n\nTwo!\n\nThree.", "One!\n\nTwo!\n\nThree."),
])  # fmt: skip
def test_two_people_in_different_passages_need_no_question(mine, theirs, merged):
    start = "One.\nTwo.\n" if merged.count("\n") == 2 and "\n\n" not in merged else NOTE
    start = start.rstrip("\n") if not merged.endswith("\n") else start
    assert text(mine, theirs, start) == (merged, [])


def test_one_passage_written_twice_is_shown_with_what_is_around_it():
    mine, theirs = NOTE.replace("Two.", "Two, by me."), NOTE.replace("Two.", "Two, by them.")
    merged, clashes = text(mine, theirs)
    assert merged == mine and [one[:4] for one in clashes] == [("", "text", "Two, by me.\n", "Two, by them.\n")]
    assert (clashes[0].before, clashes[0].after) == ("One.\n\n", "\nThree.\n")
    assert text(mine, theirs, answer="theirs")[0] == theirs
    # taken out by one and rewritten by the other is one too
    assert text(NOTE.replace("Two.\n\n", ""), theirs)[1]


def test_a_text_written_twice_from_nothing_is_kept_whole_when_it_is_one_thing():
    assert text("By me.", "By them.", "", fused=True) == ("By me.\n\nBy them.", [])
    assert text("Same.", "Same.", "", fused=True) == ("Same.", [])


def test_values_are_taken_from_whoever_changed_them():
    meet = Meet()
    start = {"a": 1, "b": 1, "c": 1, "gone": 1, "drawn": {"x": 1, "y": 1}}
    mine = {"a": 2, "b": 1, "c": 2, "gone": 1, "drawn": {"x": 2, "y": 1}, "mine": 1}
    theirs = {"a": 1, "b": 2, "c": 2, "drawn": {"x": 1, "y": 2}, "theirs": 1}
    assert meet.fields(start, mine, theirs) == {
        "a": 2, "b": 2, "c": 2, "drawn": {"x": 2, "y": 2}, "mine": 1, "theirs": 1}  # fmt: skip
    assert not meet.clashes
    assert meet.value(1, 2, 3, "a") == 2 and Meet(answer="theirs").value(1, 2, 3, "a") == 3
    assert [one.field for one in meet.clashes] == ["a"]
    # taken out by one and changed by the other
    assert meet.value(1, ABSENT, 2, "b") is ABSENT and meet.clashes[-1].mine is None
    # nobody wants to be asked where a camera stood: the later save's
    assert Meet(later="mine").value(1, 2, 3, "camera", quiet=lambda _: True) == 2
    # one that was not a truth value is not turned into one
    assert not same(1, True) and same(1, 1.0) and not same([1], [1, 2])


def test_lists_of_things_are_read_by_their_id_and_keep_their_order():
    meet = Meet()
    one = [{"id": "a", "v": 1}, {"id": "b", "v": 1}, {"id": "c", "v": 1}]
    mine = [{"id": "a", "v": 2}, {"id": "b", "v": 1}, {"id": "m", "v": 1}, {"id": "c", "v": 1}]
    theirs = [{"id": "c", "v": 1}, {"id": "a", "v": 1}, {"id": "t", "v": 1}]
    merged = meet.value(one, mine, theirs, "")
    assert [each["id"] for each in merged] == ["c", "a", "t", "m"] or [each["id"] for each in merged] == [
        "c", "a", "m", "t"]  # fmt: skip
    assert next(each for each in merged if each["id"] == "a")["v"] == 2 and not meet.clashes
    # one a side took out and the other changed stays
    assert [each["id"] for each in meet.value(one, one[1:], mine, "")][:1] == ["a"]
    assert Meet().value(["x", "y"], ["x", "y", "m"], ["y", "t"], "") in (["y", "t", "m"], ["y", "m", "t"])


def test_a_start_made_of_two_saves_marks_what_it_could_not_settle():
    meet = Meet(virtual=True)
    marked = meet.value("a", "b", "c", "label")
    assert marked not in ("a", "b", "c") and not meet.clashes
    # the same two sides, met again elsewhere, are marked alike
    assert Meet(virtual=True).value("a", "b", "c", "label") == marked


# -- tables ----------------------------------------------------------------------------------------

SHEET = f"{sheets.ID_COLUMN},Subject,Status\nr1,Quay,open\nr2,Pier,open\nr3,Crane,open\n"


def test_a_sheet_is_read_row_by_row_and_cell_by_cell():
    meet = Meet()
    mine = SHEET.replace("r1,Quay,open", "r1,Quay,done") + "r4,Shed,open\n"
    theirs = SHEET.replace("r1,Quay,open", "r1,North quay,open").replace("r2,Pier,open\n", "") + "r5,Mast,open\n"
    merged = records.sheet(meet, SHEET, mine, theirs)
    assert merged is not None and not meet.clashes
    rows = merged.decode().replace("\r\n", "\n").splitlines()
    assert "r1,North quay,done" in rows and not [row for row in rows if row.startswith("r2")]
    assert {"r4,Shed,open", "r5,Mast,open"} < set(rows) and len(rows) == 5

    # one cell written twice, a row changed here and taken out there, a column added by each
    meet = Meet()
    mine = "\n".join(
        [f"{sheets.ID_COLUMN},Subject,Status,Who", "r1,Quay A,open,me", "r2,Pier!,open,", "r3,Crane,open,", ""]
    )
    theirs = "\n".join(
        [f"{sheets.ID_COLUMN},Subject,Status,When", "r1,Quay B,open,noon", "r3,Crane,open,", ""]
    )
    merged = records.sheet(meet, SHEET, mine, theirs)
    assert merged is not None and [(one.mine, one.theirs) for one in meet.clashes] == [("Quay A", "Quay B")]
    assert set(merged.decode().splitlines()[0].split(",")) == {sheets.ID_COLUMN, "Subject", "Status", "Who", "When"}
    assert "Pier!" in merged.decode()


def test_a_wall_keeps_what_each_pinned_on_it():
    def wall(cards, notes=(), **more):
        return {"revision": 3, "title": "Crew", **more, "spec": {
            "view": "people", "people": {"cards": cards, "free": list(notes), "lines": []}}}  # fmt: skip

    start = wall({"e_1": {"x": 0, "y": 0}}, [{"id": "f_1", "kind": "theory", "text": "Who?"}])
    mine = wall({"e_1": {"x": 5, "y": 0}, "e_2": {"x": 1, "y": 1}}, start["spec"]["people"]["free"])
    theirs = wall({"e_1": {"x": 9, "y": 0}, "e_3": {"x": 2, "y": 2}}, [{"id": "f_1", "kind": "theory", "text": "Her."}])
    meet = Meet()
    merged = records.put_together("wall", meet, start, mine, theirs)
    assert merged is not None and not meet.clashes and merged["revision"] == 4
    people = merged["spec"]["people"]
    assert set(people["cards"]) == {"e_1", "e_2", "e_3"} and people["cards"]["e_1"]["x"] == 9
    assert people["free"][0]["text"] == "Her."


def test_what_was_read_of_a_file_is_the_same_whoever_presses():
    start = {"added_at": "10:00", "enrich_version": 1, "width": 40}
    older = {**start, "thumbnail": "media/.thumbs/a.jpg"}
    newer = {**start, "enrich_version": 2, "dhash": "0f"}
    for mine, theirs in ((older, newer), (newer, older)):
        said = records.sidecar(Meet(), start, mine, theirs, "")
        assert said == {**older, **newer}, "a fact one side has stays, and a newer reading wins"
    # one file both imported, a moment apart
    early, late = {"added_at": "10:00", "title": "Quay"}, {"added_at": "10:02", "title": "Quay"}
    one = records.sidecar(Meet(later="theirs", fused=True), {}, early, late, "")
    assert one == records.sidecar(Meet(later="mine", fused=True), {}, late, early, "") == late


# -- three states of a case, made by hand ------------------------------------------------------------


def case_of(blobs: Blobs, *rows: tuple, links=(), redirects=()) -> Side:
    """A state holding ``(id, type, label, attrs)``, a file for each that stands for one."""
    side = Side(manifest={"name": "Saltmere"})
    for ident, type_, label, attrs in rows:
        side.entities[ident] = {"type": type_, "label": label, "prov_by": "user", "prov_at": "2026-01-01T00:00:00Z",
                                "prov_status": "confirmed", "prov_source": None, "attrs": dict(attrs)}  # fmt: skip
    for number, (one, verb, other) in enumerate(links):
        side.links[f"l_{number}"] = {"from_id": one, "to_id": other, "type": verb, "prov_by": "user",
                                     "prov_at": "2026-01-01T00:00:00Z", "prov_status": "confirmed",
                                     "prov_source": None, "confidence": None, "nature": None}  # fmt: skip
    side.redirects = {old: {"new_id": new, "old_label": old, "old_key": None, "at": ""} for old, new in redirects}
    held = {path: blobs.put(path.encode()) for row in side.entities.values() if (path := main_of(row))}
    _sort_files(side, {f"azimut/{path}": one for path, one in held.items()})
    return side


def test_a_file_two_things_stand_for_stays_with_the_one_that_is_left():
    blobs, photo = Blobs(), {"path": "media/quay.png", "sha256": "0", "kind": "image"}
    first, other = ("e_1", "media", "Quay", photo), ("e_2", "capture", "Quay from above", photo)
    both = case_of(blobs, first, other)
    joined = comparing.join(both, both, case_of(blobs, other), blobs, later="theirs")
    assert not joined.choices and set(joined.side.entities) == {"e_2"}
    assert set(joined.side.files()) == {"azimut/media/quay.png"}


def test_two_folded_into_one_stay_while_the_other_side_has_either():
    blobs = Blobs()
    quay, pier = ("e_1", "place", "Quay", {}), ("e_2", "place", "Pier", {})
    start = case_of(blobs, quay, pier)
    mine = case_of(blobs, pier, redirects=[("e_1", "e_2")])
    for left in ((quay,), (pier,), (quay, pier)):
        joined = comparing.join(start, mine, case_of(blobs, *left), blobs, later="theirs")
        assert not joined.choices and "e_1" in joined.side.redirects
        assert [row["label"] for row in joined.side.entities.values()] == ["Pier"], left
    assert not comparing.join(start, mine, case_of(blobs), blobs, later="theirs").side.entities


@pytest.mark.parametrize("pier_too", [True, False])
def test_one_folded_away_that_the_other_side_worked_on_is_asked_about(pier_too):
    blobs = Blobs()
    quay, pier = ("e_1", "place", "Quay", {}), ("e_2", "place", "Pier", {})
    worked = ("e_1", "place", "Quay", {"notes": "Two cranes."})
    start = case_of(blobs, quay, pier)
    mine = case_of(blobs, pier, redirects=[("e_1", "e_2")])
    theirs = case_of(blobs, worked, *([pier] if pier_too else []))
    (asked,) = comparing.join(start, mine, theirs, blobs, later="theirs").choices
    assert (asked.name, asked.show) == ("Quay", {"kind": "removed", "by": "mine"})

    def left(answer: str) -> Side:
        return comparing.join(start, mine, theirs, blobs, later="theirs", answers={asked.id: answer}).side

    assert {row["label"] for row in left("mine").entities.values()} == {"Pier"}
    kept = left("theirs")
    assert kept.entities["e_1"]["attrs"] == {"notes": "Two cranes."} and "e_1" not in kept.redirects
    assert ("e_2" in kept.entities) == pier_too


@pytest.mark.parametrize("worked", [False, True])
def test_one_folded_into_what_was_deleted_since_was_taken_away(worked):
    """Folded into a new one, that one deleted then: nothing of it stands on that side."""
    blobs = Blobs()
    quay = ("e_1", "place", "Quay", {})
    start = case_of(blobs, quay)
    mine = case_of(blobs, redirects=[("e_1", "e_9")])
    theirs = case_of(blobs, ("e_1", "place", "Quay", {"notes": "Two cranes."})) if worked else start
    joined = comparing.join(start, mine, theirs, blobs, later="theirs")
    assert [choice.name for choice in joined.choices] == (["Quay"] if worked else [])
    assert not joined.side.redirects and bool(joined.side.entities) == worked


# -- what a joining writes ---------------------------------------------------------------------------


def test_every_table_is_written_by_a_joining_or_stays_on_this_computer(tmp_path):
    """A new table of the case has to be decided on: its rows travel, are worked out again, or stay."""
    SqliteCase.create(tmp_path / "case.db", name="Saltmere")
    with closing(sqlite3.connect(tmp_path / "case.db")) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
                  if not row[0].startswith("sqlite_")}  # fmt: skip
        keys = {table: tuple(row[1] for row in sorted(conn.execute(f"PRAGMA table_info({table})"), key=lambda row: row[5])
                             if row[5]) for table in applying.TABLES}  # fmt: skip
    here = {"jobs", "trash", "entity_merges", "schema_migrations"}
    assert tables - here == set(applying.TABLES), "say in `applying.TABLES`, or here, what a joining does of it"
    assert {table: set(key) for table, key in applying.TABLES.items()} == {
        table: set(key) or {"path"} for table, key in keys.items()
    }
