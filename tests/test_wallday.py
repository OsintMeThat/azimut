"""A case read at a day, by the fixture the front reads it with (`lib/wall/day.fixture.json`)."""

from __future__ import annotations

import json
import os
import random
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest

from azimut.engine import statements, wallday, wallscene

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


# -- whole readings, each written once and read by both --------------------------------

#: The keys an answer writes a day under. A kit row's `since` holds losses, and stays.
_DAY_KEYS = {"since", "until", "from", "to", "day", "seenOn"}


def _plain(value: Any, key: str = "") -> Any:
    """An answer as the fixture writes it: every key, its days in words."""
    if isinstance(value, Mapping):
        return {name: _plain(held, name) for name, held in value.items()}
    if isinstance(value, (list, tuple)):
        return [_plain(held) for held in value]
    return _iso(value) if key in _DAY_KEYS and isinstance(value, int) else value


def _read(facts: wallday.Facts, ask: list) -> Any:
    """One question of the fixture, `[what, …of whom, day]`, by the name the front gives it."""
    what, *of = ask
    if what in ("turnsOf", "sightingsOf", "historyOf"):
        return _plain({"turnsOf": wallday.turns_of, "sightingsOf": wallday.sightings_of,
                       "historyOf": wallday.history_of}[what](facts, *of))
    if what == "treeAt":
        parent, children = wallday.tree_at(facts, _day(of[0]))
        return {"parent": _plain(parent), "children": children}
    if what == "heldAll":
        states, subject, day, *kind = of
        return _plain(wallday.held_all(facts, states, subject, _day(day), *kind))
    *who, day = of
    reading = {"heldAt": wallday.held_at, "placesAt": wallday.places_at, "endAt": wallday.end_at,
               "kitAt": wallday.kit_at, "nameAt": wallday.name_at}[what]
    return _plain(reading(facts, *who, _day(day)))


@pytest.mark.parametrize(("written", "day"), FIXTURE["days"], ids=str)
def test_which_days_are_read(written, day):
    assert _iso(wallday.day_of(written)) == day


@pytest.mark.parametrize("case", FIXTURE["cases"], ids=lambda case: case["why"])
def test_each_answer_is_whole(case):
    facts = wallday.read_facts(case["scene"])
    for *ask, answer in case["reads"]:
        assert _read(facts, ask) == answer, ask


# -- cases nobody thought of: drawn at random once, read by both ever since -----------


def _drawn(rng: random.Random) -> dict:
    """A small case about four things, thick with ties that contradict and replace each other."""
    things = [f"e{index}" for index in range(4)]

    def when(rule: statements.StatementType) -> dict | None:
        day = f"2024-{rng.randint(1, 3):02d}-{rng.randint(1, 4):02d}"
        raw = rng.choice([day] * 5 + [day[:7], "2024", f"{day}T1{rng.randint(0, 2)}:00", f"{day}/2024-0{rng.randint(3, 5)}-02", None])
        ends = bool(rule.stopped and raw and "/" not in raw) and rng.random() < 0.2
        found = wallscene.when_of(raw, ends=ends, moment=rule.moment) if raw else None
        # a wall that is given its sightings by hand writes their day once
        return {**found, "end": None} if found and found["end"] == found["start"] and rng.random() < 0.5 else found

    linked = sorted({rule.link for rule in wallday.STATES.values() if rule.link})
    links = []
    for index in range(rng.randint(0, 3)):
        start, end = rng.sample(things, 2)
        links.append({
            "id": f"l{index}", "type": rng.choice(linked), "from": start, "to": end,
            "confidence": rng.choice([None, None, 1, 2, 3, -1]), "nature": rng.choice([None, "home", "work", "site", "x"]),
            "status": rng.choice(["confirmed"] * 5 + ["suggested"]),
        })
    # two kinds of statement to a case, or none of them would ever meet
    asked, count = rng.sample(sorted(wallday.STATES), 2), rng.randint(2, 6)
    said = []
    for index in range(count):
        rule = wallday.STATES[rng.choice(asked)]
        about, other = rng.sample(things, 2) if rng.random() < 0.4 else ("e0", rng.choice(things[1:]))
        nothing = rule.one and rule.target != "value" and rng.random() < 0.15
        claim = {
            "id": f"s{index}", "states": rule.states, "about": about, "when": when(rule),
            "confidence": rng.choice([None, None, "certain", "probable", "possible", "refuted"]),
            "contradicts": [f"s{at}" for at in range(count) if at != index and rng.random() < 0.25],
            "status": rng.choice(["confirmed"] * 6 + ["suggested"]),
        }
        if rule.target == "value":
            claim["value"] = rng.choice(["Alpha", "Beta"])
        elif not nothing:
            claim[rule.target] = other
        if rule.kinds and not nothing:
            claim["value"] = rng.choice([None, "home", "work", "site", "x"])
        if rule.states == "equipped-with":
            claim |= {"count": rng.choice([None, 0, 1, 5]), "condition": rng.choice([None, "destroyed", "damaged", "abandoned", "intact"])}
        said.append(claim)
    return {"entities": {thing: {"label": thing.upper()} for thing in things}, "links": links, "statements": said}


def _short(at: Mapping[str, Any] | None) -> str:
    """An answer in a few words, so that forty cases fit a file somebody may still read."""
    if at is None:
        return ""
    words = [at["target"] or "none", at["statement"] or at["link"], at["since"], at["until"], at["confidence"], at["value"]]
    rivals = [f"!{one['subject']} {one['target']} {one['statement'] or one['link']} {one['confidence']}" for one in at["rivals"]]
    return " ".join(["-" if word is None else str(word) for word in words] + rivals)


def _all_of(scene: Mapping[str, Any]) -> dict[str, Any]:
    """Every answer a drawn case gives, over the days on which one may change. `day.test.js`
    asks the same, in the same order."""
    facts = wallday.read_facts(scene)
    turns = {turn["day"] for turn in wallday.turns_of(facts)}
    days = sorted({19700, *turns, *(day - 1 for day in turns), *(day + 1 for day in turns)})
    asked = sorted({claim["states"] for claim in scene["statements"]} | {
        rule.states for rule in wallday.STATES.values() for link in scene["links"] if rule.link == link["type"]
    })
    out: dict[str, Any] = {"units": " ".join(facts.units), "turns": [
        f"{turn['day']} {turn['statement']} {turn['states']} {turn['subject']} {turn['target'] or 'none'} {'ends' if turn['ends'] else 'starts'}"
        for turn in wallday.turns_of(facts)
    ]}

    def through(key: str, answers: list[str]) -> None:
        # only the days on which the answer is another: the first says from when it is read
        kept = [f"{day}: {said}" for at, (day, said) in enumerate(zip(days, answers, strict=True)) if said != (answers[at - 1] if at else "")]
        if kept:
            out[key] = kept

    for thing in scene["entities"]:
        for states in asked:
            if wallday.STATES[states].one:
                through(f"{states} {thing}", [_short(wallday.held_at(facts, states, thing, day)) for day in days])
                spans = [f"{one['from']} {one['to']} {_short(one)}" for one in wallday.history_of(facts, states, thing)]
                if spans:
                    out[f"history {states} {thing}"] = spans
            through(f"every {states} {thing}", [", ".join(map(_short, wallday.held_all(facts, states, thing, day))) for day in days])
        seen = [f"{one['day']} {one['raw']} {_short(one)}" for one in wallday.sightings_of(facts, thing)]
        if seen:
            out[f"sightings {thing}"] = seen
        through(f"places {thing}", [", ".join(map(_short, wallday.places_at(facts, thing, day))) for day in days])
        through(f"name {thing}", [wallday.name_at(facts, thing, day) for day in days])
        through(f"end {thing}", [(wallday.end_at(facts, thing, day) or {}).get("how", "") for day in days])
        through(f"kit {thing}", [", ".join(
            " ".join(str(word) for word in (
                row["type"], row["seen"], row["seenOn"], *(row[key] for key in _LOST), *(row["since"][key] for key in _LOST), *row["statements"],
            )) for row in wallday.kit_at(facts, thing, day)
        ) for day in days])

    def chain(day: int) -> str:
        parent, children = wallday.tree_at(facts, day)
        return ", ".join([*(f"{unit} {at['target'] or 'none'}{' loop' if at.get('loop') else ''}" for unit, at in parent.items()),
                          *(f"{unit}: {' '.join(held)}" for unit, held in children.items())])

    through("chain", [chain(day) for day in days])
    return out


_LOST = ("destroyed", "damaged", "abandoned", "lost")
SCENES = ROOT / "frontend/src/lib/wall/day.scenes.json"


def test_cases_drawn_at_random_are_read_as_they_were():
    """What the hand-written ones above do not think of. A rule that changes on purpose changes
    these too: record them again with ``AZIMUT_WRITE_GOLDEN=1``, and the front has to agree."""
    if os.environ.get("AZIMUT_WRITE_GOLDEN"):
        rng = random.Random(20260314)
        rows = [{"scene": scene, "reads": _all_of(scene)} for scene in (_drawn(rng) for _ in range(40))]
        SCENES.write_text("[\n" + ",\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n]\n", encoding="utf-8")
    rows = json.loads(SCENES.read_text(encoding="utf-8"))
    assert len(rows) == 40
    for at, row in enumerate(rows):
        assert _all_of(row["scene"]) == row["reads"], f"case {at}"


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
