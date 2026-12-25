"""A case read at a day, by the fixture the front reads it with (`lib/wall/day.fixture.json`)."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from azimut.engine import statements, wallday

ROOT = Path(__file__).resolve().parents[1]
FIXTURE = json.loads((ROOT / "frontend/src/lib/wall/day.fixture.json").read_text(encoding="utf-8"))
FACTS = wallday.read_facts(FIXTURE["scene"])


def _day(iso: str) -> int:
    day = wallday.day_of(iso)
    assert day is not None
    return day


def _said(row: dict) -> str:
    return " ".join(str(row.get(key, "")) for key in ("states", "kind", "subject", "of", "day"))


def _iso(day: int | None) -> str | None:
    return None if day is None else wallday.iso_of(day)


def test_a_day_is_read_and_written_back():
    assert wallday.iso_of(_day("2026-03-14")) == "2026-03-14"
    assert wallday.day_of("1899-12-31") == -25568
    assert wallday.day_of("2026-03") is None and wallday.day_of(None) is None
    assert [wallday.sureness(one) for one in ("certain", 2, "refuted", None, "maybe")] == [3, 2, -1, 0, 0]


@pytest.mark.parametrize("ask", FIXTURE["held"], ids=_said)
def test_the_one_answer_of_a_day(ask):
    held = wallday.held_at(FACTS, ask["states"], ask["subject"], _day(ask["day"]))
    if "held" in ask:
        assert held is None
        return
    assert held is not None and held["target"] == ask["target"]
    for key in ("link", "statement", "value", "disputed"):
        if key in ask:
            assert held[key] == ask[key]
    if "rivals" in ask:
        assert sorted(rival["statement"] or rival["link"] for rival in held["rivals"]) == sorted(ask["rivals"])


def test_how_a_unit_ended():
    asked = [ask for ask in FIXTURE["held"] if "how" in ask]
    assert {ask["how"] for ask in asked} == {"destroyed", "merged", "disbanded"}
    for ask in asked:
        end = wallday.end_at(FACTS, ask["subject"], _day(ask["day"]))
        assert end is not None and end["how"] == ask["how"], _said(ask)
        assert end["into"] == ask["target"]
    assert wallday.end_at(FACTS, "b12", _day("2026-06-10")) is None


@pytest.mark.parametrize("ask", FIXTURE["all"], ids=_said)
def test_every_answer_of_a_day(ask):
    held = wallday.held_all(FACTS, ask["states"], ask["subject"], _day(ask["day"]), ask.get("kind"))
    assert sorted(row["target"] for row in held) == sorted(ask["targets"])
    if "disputed" in ask:
        assert sorted(row["target"] for row in held if row["disputed"]) == sorted(ask["disputed"])
    if "statements" in ask:
        assert sorted((row["statement"] for row in held), key=str) == sorted(ask["statements"], key=str)
    if "values" in ask:
        assert [row["value"] for row in held] == ask["values"]


@pytest.mark.parametrize("ask", FIXTURE["places"], ids=_said)
def test_every_place_and_what_it_is_to_them(ask):
    rows = wallday.places_at(FACTS, ask["subject"], _day(ask["day"]))
    assert [[row["value"], row["target"], row["disputed"]] for row in rows] == ask["rows"]


@pytest.mark.parametrize("ask", FIXTURE["sightings"], ids=_said)
def test_every_sighting_newest_first(ask):
    rows = wallday.sightings_of(FACTS, ask["subject"])
    assert [
        [row["target"], _iso(row["day"]), _iso(row["until"]), row["raw"], row["disputed"]] for row in rows
    ] == ask["rows"]


@pytest.mark.parametrize("ask", FIXTURE["kit"], ids=_said)
def test_what_a_unit_had_and_lost(ask):
    rows = [{**row, "seenOn": _iso(row["seenOn"])} for row in wallday.kit_at(FACTS, ask["subject"], _day(ask["day"]))]
    assert [{key: row[key] for key in want} for row, want in zip(rows, ask["rows"], strict=True)] == ask["rows"]


@pytest.mark.parametrize("ask", FIXTURE["history"], ids=_said)
def test_a_tie_through_time(ask):
    spans = wallday.history_of(FACTS, ask["states"], ask["subject"])
    assert [[_iso(span["from"]), _iso(span["to"]), span["target"]] for span in spans] == ask["spans"]


@pytest.mark.parametrize("ask", FIXTURE["children"], ids=_said)
def test_what_a_unit_holds(ask):
    _, children = wallday.tree_at(FACTS, _day(ask["day"]))
    assert sorted(children.get(ask["of"], [])) == sorted(ask["units"])


def test_a_name_a_loop_and_the_turns():
    assert wallday.name_at(FACTS, "b12", _day("2026-05-08")) == "12th Brigade"
    assert wallday.name_at(FACTS, "b12", _day("2026-05-09")) == "Guards Brigade"

    loop = wallday.read_facts({"links": [
        {"id": "a", "type": "part-of", "from": "x", "to": "y"},
        {"id": "b", "type": "part-of", "from": "y", "to": "x"},
    ]})
    parent, _ = wallday.tree_at(loop, 0)
    assert [unit for unit in ("x", "y") if parent[unit].get("loop")] == ["x"]

    turns = wallday.turns_of(FACTS, ["b41"])
    assert [(wallday.iso_of(turn["day"]), turn["statement"], turn["ends"]) for turn in turns] == [
        ("2026-06-06", "s3", False), ("2026-07-01", "s4", False), ("2026-08-01", "s4", True),
    ]


def test_proposals_wait_apart():
    assert "l11" in [link["id"] for link in FACTS.waiting["links"]]
    assert "s14" in [claim["id"] for claim in FACTS.waiting["statements"]]


def test_a_day_is_read_by_the_same_list_of_statements_in_both():
    """`day.js` keeps the half of the registry a day is read with. Read out of its source, so
    one added on either side alone fails here."""
    source = (ROOT / "frontend/src/lib/wall/day.js").read_text(encoding="utf-8")
    block = source.split("export const STATES = Object.freeze({", 1)[1].split("});", 1)[0]
    rows = {}
    for line in re.findall(r"^\s*'?([\w-]+)'?: \{(.*)\},$", block, flags=re.MULTILINE):
        fields = dict(re.findall(r"(\w+): ('[^']*'|\w+)", line[1]))
        rows[line[0]] = {key: value.strip("'") for key, value in fields.items()}
    assert rows == {
        entry.states: {
            "target": entry.target, "one": str(entry.one).lower(), "link": entry.link or "null",
            "subject": entry.subject or "null", **({"both": "true"} if entry.both else {}),
            **({"several": " ".join(kind.value for kind in entry.kinds if not kind.one)} if entry.kinds else {}),
            **({"moment": "true"} if entry.moment else {}),
        }
        for entry in statements.STATEMENT_TYPES
    }
