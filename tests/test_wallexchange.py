"""A wall sent to somebody else and brought in by them: what leaves, what a file may bring, the
comparison made before anything is written, and the one press that takes it back
(`engine/wallexchange.py`, `wallexchange_file.py`, `_compare.py`, `_land.py`)."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import re
import sqlite3
import threading
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from azimut.engine import entity_images, wallday, wallexchange, wallexchange_file, wallscene
from azimut.engine import links as link_engine
from azimut.engine import wallexchange_compare as compare
from azimut.engine.wallexchange import ExchangeError, Parcel
from azimut.engine.wallexchange_keep import Keep
from azimut.engine.wallexchange_land import land
from azimut.engine.wallhidden import HIDDEN, Traces
from azimut.workspace import Case


def _jpeg(size=(120, 80), color=(200, 60, 40), exif: Image.Exif | None = None) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "JPEG", **({"exif": exif} if exif else {}))
    return buf.getvalue()


class Desk:
    """One analyst's case, driven through the routes the browser uses."""

    def __init__(self, client, name: str) -> None:
        self.client = client
        self.id = client.post("/api/cases", json={"name": name}).json()["id"]
        self.ids: dict[str, str] = {}

    @property
    def case(self) -> Case:
        return Case.open(self.id)

    def _ok(self, answer):
        assert answer.status_code == 200, answer.text
        return answer.json()

    def post(self, path: str, body: dict | None = None):
        return self._ok(self.client.post(f"/api/cases/{self.id}/{path}", json=body or {}))

    def add(self, type_: str, label: str, **attrs) -> str:
        self.ids[label] = self.post("entities", {"type": type_, "label": label, "attrs": attrs})["id"]
        return self.ids[label]

    def tie(self, start: str, verb: str, end: str, **more) -> str:
        return self.post("links", {"from_id": self.ids[start], "to_id": self.ids[end], "type": verb, **more})["id"]

    def say(self, states: str, about: str, *, joins=None, at=None, cites=(), label="", **attrs) -> str:
        body = {"statement": label, "states": states, "about": [self.ids[about]],
                "joins": [self.ids[joins]] if joins else [], "at": [self.ids[at]] if at else [],
                "cites": [self.ids[one] for one in cites], **attrs}
        return self.post("timeline/claims", body)["entity"]["id"]

    def wall(self, title: str, spec: dict) -> str:
        return self.post("walls", {"title": title, "spec": spec})["name"]

    def send(self, wall: str, **body) -> bytes:
        self.post(f"walls/{wall}/send/preview", body)
        answer = self.post(f"walls/{wall}/send", body)
        return (Path(answer["path"]) / answer["file"]).read_bytes()

    def plan(self, data: bytes, filename="wall.azimut-wall", **asked):
        return self._ok(self.client.post(f"/api/cases/{self.id}/walls/bring/plan", files={"file": (filename, data)},
                                         data={"asked": json.dumps(asked)}))

    def bring(self, data: bytes, plan: dict, filename="wall.azimut-wall", expect=200, **asked):
        answer = self.client.post(f"/api/cases/{self.id}/walls/bring", files={"file": (filename, data)},
                                  data={"asked": json.dumps({"digest": plan["digest"], **asked})})
        assert answer.status_code == expect, answer.text
        return answer.json()

    def scene(self, *, members=(), roots=(), family=()):
        return wallscene.scene(self.case, members, roots, family)

    def labels(self) -> dict[str, list[str]]:
        out: dict[str, list[str]] = {}
        for row in self.case.list_entities():
            out.setdefault(row["type"], []).append(row["label"])
        return {type_: sorted(names) for type_, names in out.items()}


@pytest.fixture
def north(client):
    """The sender's case: a brigade, its battalion, who led it when, and what it rests on."""
    desk = Desk(client, "North desk")
    desk.add("organization", "41st Brigade", echelon="Brigade", arm="mechanized", notes="Heard from a friend")
    desk.add("organization", "12th Brigade", echelon="Brigade")
    desk.add("organization", "3rd Battalion", echelon="Bn", arm="infantry")
    desk.add("person", "Radko Vescar", born="1979-04-02", role="Colonel")
    desk.add("person", "Oren Falk", born="1902", role="Historian")
    desk.add("place", "Merrow barracks", lat=48.1, lon=11.5)
    desk.add("equipment-type", "BMP-2")
    desk.add("bookmark", "The parade, filmed", url="https://example.org/parade", author="@merrow", published_at="2026-03-14", reliability="B")
    desk.say("part-of", "3rd Battalion", joins="41st Brigade", when="2026-03-14", confidence="probable", cites=["The parade, filmed"],
             verbatim="The third marched behind the brigade's flag")
    desk.say("led-by", "3rd Battalion", joins="Radko Vescar", when="2026-02")
    desk.say("based-at", "3rd Battalion", at="Merrow barracks")
    desk.say("equipped-with", "3rd Battalion", joins="BMP-2", when="2026-03-14", count=4, condition="destroyed")
    desk.tie("Radko Vescar", "associated-with", "Oren Falk", nature="cousin")
    desk.name = desk.wall("Front north", {
        "view": "orbat", "day": "2026-03-20",
        "people": {"cards": {desk.ids["Radko Vescar"]: {"x": 10, "y": 20}, desk.ids["Oren Falk"]: {"x": 200, "y": 20}},
                   "free": [{"id": "f_1", "text": "Ask Hedda first", "x": 0, "y": 200}],
                   "lines": [{"id": "l_1", "from": "f_1", "to": desk.ids["Oren Falk"], "text": "knows"}],
                   "groups": [{"id": "g_1", "name": "Family", "of": [desk.ids["Radko Vescar"], desk.ids["Oren Falk"]]}]},
        "orbat": {"roots": [desk.ids["41st Brigade"]], "sides": {desk.ids["41st Brigade"]: "hostile"},
                  "notes": [{"id": "n_1", "text": "Never seen whole", "on": desk.ids["41st Brigade"]}]},
        "family": {"notes": [{"id": "n_2", "text": "Two brothers?", "x": 5, "y": 6}]},
        "camera": {"orbat": {"x": 1, "y": 2, "k": 1}},
    })
    return desk


@pytest.fixture
def south(client):
    return Desk(client, "South desk")


def line(plan: dict, *words: str, **having) -> dict:
    """The one line of a plan holding these words, in its title or its text."""
    found = [one for one in plan["lines"] if all(word in f"{one['title']} {one['text']}" for word in words)
             and all(one[key] == value for key, value in having.items())]
    assert len(found) == 1, [(one["state"], one["title"], one["text"]) for one in plan["lines"]]
    return found[0]


def states(plan: dict) -> dict[str, int]:
    out: dict[str, int] = {}
    for one in plan["lines"]:
        out[one["state"]] = out.get(one["state"], 0) + 1
    return out


# -- what leaves -------------------------------------------------------------------------


def test_what_leaves_is_listed_before_it_does(north):
    told = north.post(f"walls/{north.name}/send/preview", {"format": "wall"})
    assert told["file"] == "Front north.azimut-wall"
    counted = {row["what"]: row["count"] for row in told["inside"]}
    assert counted["people"] == 2 and counted["units and organizations"] == 2 and counted["place"] == 1
    assert {"count": 2, "what": "people", "names": ["Radko Vescar", "Oren Falk"]} in told["inside"]
    left = {row["what"]: row["count"] for row in told["left"]}
    # a birth date of somebody born in 1902 is nobody's living, the other is
    assert left["birth dates of the living"] == 1 and left["private notes"] == 1 and left["notes on the wall"] == 4
    # who stands together is the layout, what the analyst calls them is a note
    assert left["names of groups"] == 1 and counted["group of cards"] == 1
    assert {"count": 1, "what": "group of cards", "names": []} in told["inside"]
    assert (told["title"], told["ended"]) == ("Front north", 0)
    assert not list((north.case.path / "exports").glob("*"))  # a preview writes nothing


def test_the_file_carries_only_what_was_listed(north):
    data = north.send(north.name, keep={"sources": True, "notes": True, "births": True}, sender="North desk")
    words = b"".join(zipfile.ZipFile(io.BytesIO(data)).read(name) for name in ("wall.json", "manifest.json")).decode()
    for kept in ("1979", "Heard from a friend", "Ask Hedda", "Family", "parade", "@merrow", "marched behind", "example.org", str(north.case.path)):
        assert kept not in words, kept
    assert "1902" in words and "Radko Vescar" in words and "North desk" in words


def test_what_is_let_out_leaves(north):
    data = north.send(north.name, keep={"sources": False, "notes": False, "births": False}, word="Read the note first")
    parcel = wallexchange_file.read(data)
    assert parcel.word == "Read the note first"
    assert any(thing["attrs"].get("born") == "1979-04-02" for thing in parcel.things.values())
    assert [one["label"] for one in parcel.sources.values()] == ["The parade, filmed"]
    assert [card["text"] for card in parcel.spec["people"]["free"]] == ["Ask Hedda first"]
    assert parcel.spec["people"]["groups"][0]["name"] == "Family"
    told = north.post(f"walls/{north.name}/send/preview", {"keep": {"notes": False}})
    named = {row["what"]: row["names"] for row in told["inside"]}
    assert named["group of cards"] == ["Family"] and named["line drawn on the wall"] == ["knows"] and named["notes on the wall"] == ["Ask Hedda first", "Never seen whole", "Two brothers?"]
    assert parcel.spec["camera"] == {}  # where the sender's screen stood is the sender's


def test_a_picture_leaves_without_what_its_file_says(north):
    exif = Image.Exif()
    exif[0x010E] = "Filed by the north desk"
    north._ok(north.client.post(f"/api/cases/{north.id}/entities/{north.ids['Radko Vescar']}/images/upload",
                                files={"file": ("face.jpg", _jpeg((3000, 2000), exif=exif), "image/jpeg")}))
    parcel = wallexchange_file.read(north.send(north.name))
    picture = parcel.pictures[north.ids["Radko Vescar"]]
    with Image.open(io.BytesIO(picture)) as opened:
        assert max(opened.size) <= wallexchange.PICTURE_SIDE and not dict(opened.getexif())


def test_a_proposal_nobody_kept_never_leaves(north):
    case = north.case
    made = case.add_entity("person", "Somebody proposed", {}, by="scout", status="suggested")
    case.add_link(made["id"], north.ids["3rd Battalion"], "leads", by="scout", status="suggested")
    parcel = wallexchange.pack(case, north.name, Keep())
    assert "Somebody proposed" not in {thing["label"] for thing in parcel.things.values()}


#: Every shape a wall leaves in.
FORMATS = ("wall", "units", "ties", "gedcom", "ftm")

# -- what is not on the wall: read for the day, and never sent ----------------------------


@pytest.fixture
def crossed(north):
    """A wall of a battalion and who led it, while the case names who does now, where, and on what word."""
    north.add("person", "Ilse Marn", role="Major")
    north.add("place", "Quarry gate", lat=48.4, lon=11.2)
    north.add("organization", "Reserve pool", echelon="Brigade")
    north.add("bookmark", "A roll of names", url="https://example.org/roll", author="@clerk")
    north.say("led-by", "3rd Battalion", joins="Ilse Marn", when="2026-03-10", cites=["A roll of names"], verbatim="Marn signs for it", method="A roll")
    north.say("based-at", "3rd Battalion", at="Quarry gate", when="2026-03-12", cites=["A roll of names"])
    north.say("part-of", "3rd Battalion", joins="Reserve pool", when="2026-03-18")
    north.tie("Radko Vescar", "associated-with", "Ilse Marn", nature="schoolmate")
    cards = {north.ids[one]: {"x": 0, "y": 0} for one in ("3rd Battalion", "Radko Vescar", "41st Brigade", "Merrow barracks")}
    north.crossed = north.wall("Third", {"view": "people", "day": "2026-03-20", "people": {"cards": cards}})
    return north


@pytest.mark.parametrize("format_", FORMATS)
def test_what_has_no_card_on_the_wall_never_leaves_with_it(crossed, format_):
    scene = crossed.scene(members=[crossed.ids[one] for one in ("3rd Battalion", "Radko Vescar", "41st Brigade", "Merrow barracks")])
    far = scene["beyond"]
    assert {row["label"] for row in far["entities"].values()} >= {"Ilse Marn", "Quarry gate", "Reserve pool"} and far["sources"]
    data = crossed.send(crossed.crossed, format=format_, keep={"sources": False, "notes": False, "births": False, "identifiers": False, "homes": False})
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            data = b"\n".join(archive.read(name) for name in archive.namelist() if name.endswith(".json"))
    text = data.decode("utf-8-sig")
    assert "Radko" in text or format_ == "units"
    for kept in ("Marn", "Quarry", "Reserve", "schoolmate", "roll", "@clerk", *far["entities"], *far["sources"], *(row["id"] for row in (*far["links"], *far["statements"]))):
        assert kept not in text, kept


@pytest.fixture
def wedded(north):
    """A couple and their child, each told with where it was: a chapel with no card, and somebody's home."""
    for name, born in (("Anton Reck", "1931"), ("Lena Reck", "1933"), ("Pavel Reck", "1957")):
        north.add("person", name, born=born)
    north.add("place", "Quarry chapel", lat=48.4, lon=11.2)
    north.add("place", "3 Orchard Lane", kind="home", lat=48.5, lon=11.3)
    north.say("partner-of", "Anton Reck", joins="Lena Reck", at="Quarry chapel", value="married", when="1955-04-30", cites=["The parade, filmed"])
    north.tie("Anton Reck", "parent-of", "Pavel Reck")
    north.say("parent-of", "Lena Reck", joins="Pavel Reck", at="3 Orchard Lane")
    north.say("led-by", "41st Brigade", at="Quarry chapel", when="1955-06-01")
    return north


def _family_wall(desk: Desk, *more: str) -> str:
    cards = {desk.ids[one]: {"x": 0, "y": 0} for one in ("41st Brigade", *more)}
    return desk.wall("The Recks", {"view": "family", "people": {"cards": cards}, "family": {"roots": [desk.ids["Anton Reck"]]}})


@pytest.mark.parametrize("on_it", [(), ("Quarry chapel", "3 Orchard Lane")])
def test_a_wedding_leaves_with_its_couple_wherever_it_was(wedded, south, on_it):
    data = wedded.send(_family_wall(wedded, *on_it))
    parcel = wallexchange_file.read(data)
    name = {ident: thing["label"] for ident, thing in parcel.things.items()}
    assert {(one["states"], name[one["about"]], name.get(one["joins"]), one["when"]) for one in parcel.statements} == {
        ("partner-of", "Anton Reck", "Lena Reck", "1955-04-30"), ("parent-of", "Lena Reck", "Pavel Reck", None),
        ("led-by", "41st Brigade", None, "1955-06-01"),  # nobody known: the chapel is not who leads it
    }
    assert [source["label"] for source in parcel.sources.values()] == ["The parade, filmed"]
    # the home stays, on the wall or not, and a place with no card is not named
    told = _words(data)
    assert "orchard" not in told and ("chapel" in told) == bool(on_it)
    plan = south.plan(data)
    south.bring(data, plan)
    theirs = {row["label"]: row["id"] for row in south.case.list_entities()}
    (wed,) = (one for one in south.scene(family=[theirs["Anton Reck"]])["statements"] if one["states"] == "partner-of")
    assert (wed["joins"], wed["when"]["raw"]) == (theirs["Lena Reck"], "1955-04-30")


@pytest.mark.parametrize("version", ["5.5.1", "7.0"])
@pytest.mark.parametrize("on_it", [(), ("Quarry chapel", "3 Orchard Lane")])
def test_a_family_file_dates_a_wedding_wherever_it_was(wedded, version, on_it):
    told = wedded.send(_family_wall(wedded, *on_it), format="gedcom", version=version).decode("utf-8-sig").splitlines()
    wed = told.index("1 MARR")
    assert told[wed + 1] == "2 DATE 30 APR 1955" and told[wed + 2].startswith("2 SOUR @S")
    # one family, the child in it
    assert sum(row.endswith(" FAM") for row in told) == 1 and sum(row.startswith("1 CHIL") for row in told) == 1


def test_a_table_read_as_it_stands_does_not_give_back_who_was_replaced(crossed):
    body = {"format": "units"}
    told = crossed.post(f"walls/{crossed.crossed}/send/preview", body)
    rows = [dict(zip(told["table"]["columns"], row)) for row in told["table"]["rows"]]
    third = next(row for row in rows if row["Name"] == "3rd Battalion")
    # somebody with no card leads it since the 10th, and it left the 41st on the 18th
    assert (third["Leader"], third["Part of"], third["Since"], third["How sure"]) == ("", "", "", "")
    assert told["ended"] == 0  # a table of one day says no end
    # before that day, the wall's own answers hold
    crossed.earlier = crossed.wall("Third before", {"view": "people", "day": "2026-03-05", "people": {"cards": {
        crossed.ids[one]: {"x": 0, "y": 0} for one in ("3rd Battalion", "Radko Vescar", "41st Brigade")}}})
    told = crossed.post(f"walls/{crossed.earlier}/send/preview", body)
    rows = [dict(zip(told["table"]["columns"], row)) for row in told["table"]["rows"]]
    assert next(row for row in rows if row["Name"] == "3rd Battalion")["Leader"] == "Radko Vescar"


def _said_in_file(desk: Desk, wall: str, **keep) -> dict[str, tuple[str | None, bool | None]]:
    """The days each statement of a wall's file gives, by what it states."""
    return {one["states"]: (one["when"], one["ends"]) for one in wallexchange_file.read(desk.send(wall, **keep)).statements}


def test_who_was_replaced_leaves_with_the_day_it_ended_and_no_name(crossed):
    # Marn leads it since the 10th, it is at the gate since the 12th and in the pool since the 18th
    told = _said_in_file(crossed, crossed.crossed)
    assert told == {"led-by": ("2026-02/2026-03-09", None), "based-at": ("2026-03-11", True), "part-of": ("2026-03-14/2026-03-17", None)}
    assert crossed.post(f"walls/{crossed.crossed}/send/preview", {})["ended"] == 3
    ties = crossed.post(f"walls/{crossed.crossed}/send/preview", {"format": "ties"})
    row = next(dict(zip(ties["table"]["columns"], row)) for row in ties["table"]["rows"] if "Radko Vescar" in row)
    assert (row["Since"], row["Until"]) == ("2026-02", "2026-03-09") and ties["ended"] == 3
    # the case's own statements are as they were
    whens = {one["states"]: (one["when"] or {}).get("raw") for one in crossed.scene(members=[crossed.ids["3rd Battalion"], crossed.ids["Radko Vescar"],
             crossed.ids["41st Brigade"], crossed.ids["Merrow barracks"]])["statements"]}
    assert whens == {"led-by": "2026-02", "based-at": None, "part-of": "2026-03-14"}
    # back in the case it left, none of it is news
    assert set(states(crossed.plan(crossed.send(crossed.crossed)))) == {"same"}


def test_an_end_is_said_as_closely_as_what_came_after_is_known(north):
    north.add("person", "Ilse Marn")
    north.add("organization", "7th Battalion", echelon="Battalion")
    north.say("led-by", "3rd Battalion", joins="Ilse Marn", when="2026-04")
    north.tie("7th Battalion", "part-of", "41st Brigade")
    north.say("part-of", "7th Battalion", joins="12th Brigade", when="2026-05-02")
    cards = {north.ids[one]: {"x": 0, "y": 0} for one in ("3rd Battalion", "7th Battalion", "Radko Vescar", "41st Brigade")}
    parcel = wallexchange_file.read(north.send(north.wall("Three", {"people": {"cards": cards}})))
    told = {(one["states"], parcel.things[one["about"]]["label"]): (one["when"], one["ends"]) for one in parcel.statements}
    # Marn since a month, so Vescar to the month before; an undated tie becomes the day it stopped
    assert told[("led-by", "3rd Battalion")] == ("2026-02/2026-03", None)
    assert told[("part-of", "7th Battalion")] == ("2026-05-01", True) and not parcel.ties


def test_who_leads_again_after_a_stand_in_is_given_no_end(north):
    north.add("person", "Ilse Marn")
    north.say("led-by", "3rd Battalion", joins="Ilse Marn", when="2026-03-10/2026-03-12")
    cards = {north.ids[one]: {"x": 0, "y": 0} for one in ("3rd Battalion", "Radko Vescar")}
    wall = north.wall("Stand-in", {"day": "2026-03-11", "people": {"cards": cards}})
    assert _said_in_file(north, wall) == {"led-by": ("2026-02", None)}
    # but the table of a day she led has no leader to name
    row = north.post(f"walls/{wall}/send/preview", {"format": "units"})["table"]["rows"][0]
    assert row[0] == "3rd Battalion" and "Radko Vescar" not in row


def test_an_end_from_a_file_closes_what_the_case_holds_open(crossed, south):
    south.add("organization", "3rd Battalion", echelon="Battalion")
    south.add("person", "Radko Vescar")
    south.add("organization", "41st Brigade", echelon="Brigade")
    south.add("place", "Merrow barracks", lat=48.1, lon=11.5)
    mine = south.say("led-by", "3rd Battalion", joins="Radko Vescar", when="2026-02")
    south.tie("3rd Battalion", "part-of", "41st Brigade")
    south.tie("3rd Battalion", "based-at", "Merrow barracks")
    data, before = crossed.send(crossed.crossed), _state(south)
    plan = south.plan(data)
    assert {one["why"] for one in plan["lines"] if one["kind"] == "fact"} == {"They say when it ended"} and set(states(plan)) == {"new", "same"}
    answer = south.bring(data, plan)
    assert south.case.get_entity(mine)["attrs"]["when"] == "2026-02/2026-03-09"
    facts = wallday.read_facts(south.scene(members=[south.ids[one] for one in ("3rd Battalion", "Radko Vescar", "41st Brigade", "Merrow barracks")]))

    def held(states_: str, day: str):
        return wallday.held_at(facts, states_, south.ids["3rd Battalion"], wallday.day_of(day))

    assert held("led-by", "2026-03-01")["target"] == south.ids["Radko Vescar"] and held("led-by", "2026-04-01") is None
    assert held("part-of", "2026-03-16")["target"] == south.ids["41st Brigade"] and held("part-of", "2026-04-01") is None
    assert held("based-at", "2026-03-01")["target"] == south.ids["Merrow barracks"] and held("based-at", "2026-04-01") is None
    assert set(states(south.plan(data))) == {"same"}
    south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(south) == before


# -- who told it --------------------------------------------------------------------------


@pytest.fixture
def heard(north):
    """A battalion's leader told by somebody of the case with no card, and by somebody on the wall."""
    north.add("person", "Ilen Corin")
    north.say("led-by", "3rd Battalion", joins="Radko Vescar", when="2026-03", cites=["Ilen Corin", "The parade, filmed"], verbatim="Corin, Ilen: I saw him")
    north.say("seen-at", "Radko Vescar", at="Merrow barracks", when="2026-03-15", cites=["Oren Falk"], verbatim="Oren Falk saw him at the gate")
    north.say("seen-at", "Radko Vescar", at="Merrow barracks", when="2026-03-16", cites=["Ilen Corin"], verbatim="At the gate again, says Ilen Corin")
    north.say("seen-at", "Radko Vescar", at="Merrow barracks", when="2026-03-17", cites=["The parade, filmed"], verbatim="Oren Falk walked beside him")
    cards = {north.ids[one]: {"x": 0, "y": 0} for one in ("3rd Battalion", "Radko Vescar", "Oren Falk", "Merrow barracks")}
    north.heard = north.wall("Third", {"people": {"cards": cards}})
    return north


@pytest.mark.parametrize("sources", [True, False])
@pytest.mark.parametrize("format_", FORMATS)
def test_a_witness_stays_unnamed_in_every_format(heard, format_, sources):
    told = _words(heard.send(heard.heard, format=format_, keep={"notes": False, "sources": sources}))
    assert "corin" not in told
    if format_ in ("wall", "ties"):
        assert "witness 1" in told and "witness 2" in told


def test_a_witness_is_numbered_and_a_card_keeps_its_name(heard):
    told = heard.post(f"walls/{heard.heard}/send/preview", {})
    assert {"what": "names of witnesses", "count": 2} in told["left"]
    parcel = wallexchange_file.read(heard.send(heard.heard))
    by_day = {one["when"]: one for one in parcel.statements}

    def cited(when: str) -> list[str]:
        return [parcel.sources[ident]["label"] for ident in by_day[when]["cites"]]

    # one person who told two things is one witness, so a reader counts them right
    (corin,), (falk,) = cited("2026-03-16"), cited("2026-03-15")
    assert {corin, falk} == {"Witness 1", "Witness 2"} and cited("2026-03") == [corin, "The parade, filmed"]
    assert not any(source["who"] for source in parcel.sources.values())
    # who told it is kept out of the words of what they told; elsewhere, somebody with a card is only somebody
    assert [by_day[when]["verbatim"] for when in ("2026-03", "2026-03-15", "2026-03-16", "2026-03-17")] == [None, None, None, "Oren Falk walked beside him"]
    assert "Oren Falk" in {thing["label"] for thing in parcel.things.values()}


def test_witnesses_are_let_out_by_their_own_switch(heard):
    parcel = wallexchange_file.read(heard.send(heard.heard, keep={"witnesses": False, "sources": True}))
    named = {source["label"]: source["who"] for source in parcel.sources.values() if source["witness"]}
    assert named == {"Ilen Corin": "", "Oren Falk": heard.ids["Oren Falk"]}
    assert "" in {source["label"] for source in parcel.sources.values()}  # the page stays home by its own


def test_a_witness_is_cited_as_somebody_of_the_case(heard, south):
    south.add("person", "Ilen Corin")
    data = heard.send(heard.heard, keep={"witnesses": False}, sender="North desk")
    answer = south.bring(data, south.plan(data))
    ids = {row["label"]: row["id"] for row in south.case.list_entities() if row["type"] == "person"}
    assert sorted(ids) == ["Ilen Corin", "Oren Falk", "Radko Vescar"] and ids["Ilen Corin"] == south.ids["Ilen Corin"]
    shown = south.scene(members=list(answer["layout"]["cards"]))
    by_day = {one["when"]["raw"]: one["cites"] for one in shown["statements"] if one["when"]}
    assert ids["Oren Falk"] in by_day["2026-03-15"] and ids["Ilen Corin"] in by_day["2026-03-16"]


def test_an_unnamed_witness_is_somebody_of_that_file(heard, south):
    data = heard.send(heard.heard)
    south.bring(data, south.plan(data))
    people = sorted(row["label"] for row in south.case.list_entities() if row["type"] == "person")
    assert people == ["Oren Falk", "Radko Vescar", "Witness 1 (Third)", "Witness 2 (Third)"]
    assert set(states(south.plan(data))) == {"same"}
    # and the first witness of another file is somebody else
    heard.say("seen-at", "Radko Vescar", at="Merrow barracks", when="2026-03-18", cites=["Ilen Corin"])
    again = heard.send(heard.heard)
    south.bring(again, south.plan(again))
    assert len([row for row in south.case.list_entities() if row["label"].startswith("Witness")]) == 3


def test_the_source_of_what_stays_home_stays_with_it(lived):
    lived.add("bookmark", "Rent book of the street", url="https://example.org/rent")
    lived.add("person", "Ilen Corin")
    lived.say("based-at", "Oona Velt", at="14 Merrow Street", value="home", when="2021", cites=["Rent book of the street", "Ilen Corin"])
    parcel = wallexchange_file.read(lived.send(lived.lived, keep={"notes": False, "witnesses": False}))
    assert not {"Rent book of the street", "Ilen Corin"} & {source["label"] for source in parcel.sources.values()}


def test_a_unit_merged_into_one_off_the_wall_is_in_no_table(crossed):
    crossed.say("ended", "41st Brigade", joins="Reserve pool", when="2026-03-01")
    told = crossed.post(f"walls/{crossed.crossed}/send/preview", {"format": "units"})
    assert [row[0] for row in told["table"]["rows"]] == ["3rd Battalion"]


# -- numbers and homes: a file that has left cannot be called back ------------------------

#: What would lead to somebody: a number, a plate, an account, the street, where it is.
NUMBERS = ("7946", "0958", "ab12", "ab 12", "oona_v")
HOMES = ("merrow street", "48.21", "11.61")


def _words(data: bytes) -> str:
    """Everything a file says, whichever format it is, less the random ids that join its parts."""
    if data[:2] == b"PK":
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            data = b"\n".join(archive.read(name) for name in ("wall.json", "manifest.json"))
    return re.sub(r"\b[a-z]{1,2}_[0-9a-f]{6,}\b|\b[0-9a-f]{32,}\b", "", data.decode("utf-8-sig").casefold())


@pytest.fixture
def lived(north):
    """Somebody with a phone, a car and a home, and every place their words could give one away."""
    north.add("person", "Oona Velt", notes="Lives at 14, Merrow street with her aunt", role="Accountant")
    north.add("person", "Hedda Velt", notes="Plays the cello")
    north.add("phone", "+44 20 7946 0958")
    north.add("account", "@oona_v", platform="telegram")
    north.add("vehicle", "The grey car", plate="AB 12-34", make="Skoda")
    north.add("place", "14 Merrow Street", lat=48.2101, lon=11.6101)
    north.add("place", "The gate", lat=48.2103, lon=11.6102)  # twenty metres from it
    north.add("place", "The quay", lat=48.3, lon=11.7)
    north.add("bookmark", "Gate log, ab1234 in at nine", url="https://example.org/log", author="Port office")
    north.add("bookmark", "A post", url="https://t.me/oona_v/12", author="@oona_v")
    north.tie("Oona Velt", "owns", "The grey car")
    north.tie("Hedda Velt", "parent-of", "Oona Velt")
    north.say("associated-with", "Oona Velt", joins="Radko Vescar", when="2026-02", cites=["Gate log, ab1234 in at nine", "A post"],
              verbatim="Call her on 020 7946 0958 after six", method="A friend's word")
    north.say("led-by", "3rd Battalion", joins="Oona Velt", when="2026-03", label="Oona, on +44 (0)20 7946 0958, now leads it", verbatim="She leads it")
    north.say("based-at", "Oona Velt", at="14 Merrow Street", value="home", when="2020")
    north.say("seen-at", "Oona Velt", at="14 Merrow Street", when="2026-03-14T14:05:00")
    north.say("seen-at", "Oona Velt", at="The quay", when="2026-03-15", verbatim="Seen leaving 14 Merrow Street for the quay")
    cards = {ident: {"x": 0, "y": 0} for ident in north.ids.values()}
    for told in ("The parade, filmed", "Gate log, ab1234 in at nine", "A post", "41st Brigade", "12th Brigade"):
        cards.pop(north.ids[told])
    north.lived = north.wall("Oona and the third", {
        "view": "people",
        "people": {"cards": cards, "free": [{"id": "f_1", "text": "Ring 020 7946 0958", "x": 0, "y": 0}, {"id": "f_2", "text": "Ask her aunt", "x": 0, "y": 0}],
                   "groups": [{"id": "g_1", "name": "14 Merrow Street", "of": [north.ids["Oona Velt"]]}]},
        "orbat": {"roots": [north.ids["3rd Battalion"]]}, "family": {"roots": [north.ids["Hedda Velt"]]},
    })
    return north


@pytest.mark.parametrize("format_", FORMATS)
def test_a_number_or_a_home_stays_in_every_format(lived, format_):
    # everything else is let out, so the notes and the sources are there to give one away
    told = _words(lived.send(lived.lived, format=format_, keep={"notes": False, "births": False}))
    assert [one for one in (*NUMBERS, *HOMES) if one in told] == []
    if format_ != "units":
        assert "oona" in told


@pytest.mark.parametrize(("switch", "out", "back"), [("identifiers", ("7946", "ab 12-34", "oona_v"), HOMES), ("homes", HOMES, NUMBERS)])
def test_each_is_let_out_by_its_own_switch(lived, switch, out, back):
    told = _words(lived.send(lived.lived, keep={"notes": False, switch: False}))
    assert [one for one in out if one not in told] == []
    # the words holding both stay, for the other's sake
    assert [one for one in back if one in told] == []


def test_a_quote_with_a_phone_in_it_is_kept_back_whole(lived):
    parcel = wallexchange_file.read(lived.send(lived.lived, keep={"notes": False}))
    said = {(one["states"], parcel.things[one["about"]]["label"], parcel.things[parcel.end_of(one)]["label"]): one for one in parcel.statements}
    told = said[("associated-with", "Oona Velt", "Radko Vescar")]
    # its day, its sources and how it was judged still leave, never half a number
    assert told["verbatim"] is None and told["method"] == "A friend's word" and told["when"] == "2026-02"
    assert sorted(parcel.sources[ident]["label"] for ident in told["cites"]) == ["", "A post"]
    assert {source["url"] for source in parcel.sources.values()} == {"https://example.org/log", "https://example.org/parade", ""}
    led = said[("led-by", "3rd Battalion", "Oona Velt")]
    assert led["verbatim"] == "She leads it" and not led["label"]
    assert ("seen-at", "Oona Velt", "The quay") in said and said[("seen-at", "Oona Velt", "The quay")]["verbatim"] is None
    # neither the home, nor who was seen there, nor the gate beside it
    assert {thing["label"] for thing in parcel.things.values() if thing["type"] == "place"} == {"The quay", "Merrow barracks"}
    assert not [one for one in parcel.statements if one["states"] == "based-at" and one["about"] == lived.ids["Oona Velt"]]
    grey = next(thing for thing in parcel.things.values() if thing["type"] == "vehicle")
    assert grey == {"type": "vehicle", "label": "The grey car", "attrs": {"make": "Skoda"}}
    notes = {thing["label"]: thing["attrs"].get("notes") for thing in parcel.things.values() if thing["type"] == "person"}
    assert notes["Oona Velt"] is None and notes["Hedda Velt"] == "Plays the cello"
    assert [card["text"] for card in parcel.spec["people"]["free"]] == ["Ask her aunt"] and parcel.spec["people"]["groups"][0]["name"] == ""


def test_the_preview_says_how_many_were_kept_back(lived):
    def left(**keep) -> dict[str, int]:
        told = lived.post(f"walls/{lived.lived}/send/preview", {"keep": {"notes": False, "births": False, **keep}})
        return {row["what"]: row["count"] for row in told["left"]}

    both = left()
    # a phone, an account and a plate; the home, the gate beside it and that she lives there
    assert both["phones, plates and account numbers"] == 3 and both["homes"] == 2
    assert both["words that would give one away"] >= 7
    numbers, homes = left(homes=False), left(identifiers=False)
    assert numbers["phones, plates and account numbers"] == 3 and "homes" not in numbers
    assert homes["homes"] == 2 and "phones, plates and account numbers" not in homes
    # twenty metres apart, the case may already ask whether the two places are one
    assert not set(left(homes=False, identifiers=False)) - {"suggestions nobody kept yet"}


def test_a_name_that_is_a_number_is_not_said_either(north):
    north.add("vehicle", "Skoda AB-12-34")
    north.add("vehicle", "The other", plate="ab1234")  # the case knows it as a plate from here
    north.add("person", "Whoever answers +44 20 7946 0958")
    cards = {north.ids[name]: {"x": 0, "y": 0} for name in ("Skoda AB-12-34", "Whoever answers +44 20 7946 0958")}
    parcel = wallexchange_file.read(north.send(north.wall("AB1234 and its driver", {"people": {"cards": cards}})))
    assert sorted(thing["label"] for thing in parcel.things.values()) == ["Person 1", "Vehicle 1"] and parcel.title == "Wall"


def test_a_photo_that_would_show_one_stays(lived):
    def shot(title: str) -> str:
        made = lived._ok(lived.client.post(f"/api/cases/{lived.id}/media/upload",
                                           files={"file": (f"{title}.jpg", _jpeg(color=(len(title) * 9, 60, 40)), "image/jpeg")}))
        lived.ids[title] = made["entity"]["id"]
        return lived.ids[title]

    cards = {shot(title): {"x": 0, "y": 0} for title in ("front door", "car park", "harbour wall")}
    lived.tie("front door", "located-at", "14 Merrow Street")
    lived.tie("The grey car", "appears-in", "car park")
    lived.tie("harbour wall", "located-at", "The quay")
    for name in ("The grey car", "Oona Velt"):
        lived._ok(lived.client.post(f"/api/cases/{lived.id}/entities/{lived.ids[name]}/images/upload", files={"file": ("a.jpg", _jpeg(), "image/jpeg")}))
        cards[lived.ids[name]] = {"x": 0, "y": 0}
    wall = lived.wall("Photos", {"people": {"cards": cards}})
    kept = wallexchange_file.read(lived.send(wall))
    shown = {kept.things[ident]["label"].removesuffix(".jpg") for ident in kept.pictures}
    assert shown == {"harbour wall", "Oona Velt"} and "The grey car" in {thing["label"] for thing in kept.things.values()}
    assert len(wallexchange_file.read(lived.send(wall, keep={"homes": False, "identifiers": False})).pictures) == 5


def test_a_unit_s_base_is_no_home_and_a_person_s_is_unless_said_otherwise(north):
    for name in ("Oona Velt", "Mila Dorn", "Ivo Dorn"):
        north.add("person", name)
    north.add("place", "Hill farm", lat=47.1, lon=10.1)
    north.add("place", "Mill office", lat=47.5, lon=10.5)
    north.tie("Oona Velt", "based-at", "Hill farm")  # nobody said whether she lives there
    north.tie("Mila Dorn", "based-at", "Merrow barracks")
    north.add("vehicle", "Farm truck")
    north.tie("Farm truck", "based-at", "Hill farm")  # nor does her truck
    north.tie("Ivo Dorn", "based-at", "Mill office", nature="work")
    cards = {ident: {"x": 0, "y": 0} for name, ident in north.ids.items() if name in (
        "Oona Velt", "Mila Dorn", "Ivo Dorn", "Hill farm", "Mill office", "Merrow barracks", "3rd Battalion")}
    parcel = wallexchange_file.read(north.send(north.wall("Bases", {"people": {"cards": cards}})))
    label = {ident: thing["label"] for ident, thing in parcel.things.items()}
    assert "Hill farm" not in label.values()
    # the barracks are a unit's, so only her own tie to them stays
    based = {(label[tie["from"]], label[tie["to"]]) for tie in parcel.ties if tie["type"] == "based-at"}
    based |= {(label[one["about"]], label[one["at"]]) for one in parcel.statements if one["states"] == "based-at"}
    assert based == {("3rd Battalion", "Merrow barracks"), ("Ivo Dorn", "Mill office")}


@pytest.mark.parametrize(("words", "gives"), [
    ("Ring +33 6 12 34 56 78 at noon", True), ("06.12.34.56.78", True), ("(020) 7946 0958", True), ("0033612345678", True),
    ("write to merrow@example.org", True), ("IBAN DE89 3704 0044 0532 0130 00", True),
    ("Filmed on 14/03/2026 at 14:05", False), ("2026-03-14 to 2026-04-02", False), ("https://example.org/video/0612345678", False),
    ("Lost 12 of its 40 vehicles, 300 men", False), ("The 41st, the 12th and the 3rd", False), ("48.30, 11.70", False),
])
def test_what_is_written_like_a_number_is_one_known_here_or_not(words, gives):
    assert Traces(numbers=True).tells(words) is gives
    assert not Traces().tells(words)


#: What `secret` keeps back, as somebody reading the file would look for it.
KEPT = ("marn", "ivo", "dunmere", "2019", "1990", "elm", "low road", "0770", "٠٧٧٠", "ab123cd", "ab-123", "ab 123", "rosak", "48.12", "11.54",
        "48°", "48 07", "480724", "9321483", "235012345", "8 july", "july 8", "family house", "front door")
#: Quotes that each say some of it in a writing of its own. A picture of the wall hides them too.
QUOTES = (
    "Marn saw her", "Kestrel, by phone", "Dunmere told me", "#IvoMarn, twice", "in IvoMarn.jpg", "ivomarn again", "Marn2026", "https://example.org/?q=Ivo%20Marn",
    "٠٧٧٠١٢٣٤٥٦٧", "tel07701234567", "plateAB123CD", "on board IMO9321483", "MMSI235012345", "posted by rosak that night", "by @Rosak",
    "at 48°07'24.4\"N 11°32'35.6\"E", "at 48 07 24.4 N 11 32 35.6 E", "at 480724N 0113236E", "?lat=48.12345&lon=11.54321", "!3d48.12345!4d11.54321",
    "https://maps.example/?q=48.12345%2C11.54321", "near #ElmStreet",
)
#: The birth of a living child, for which a picture has no switch.
BORN = ("the day he was born, 8 July 2019", "July 8th, 2019", "on 08/07/2019, a Monday")


@pytest.fixture
def secret(client):
    """A wall whose title, names, fields, ties and quotes all say something that stays home."""
    desk = Desk(client, "Secret desk")
    desk.add("person", "Ivo Marn", aliases="Kestrel")  # told it, and has no card
    desk.say("named", "Ivo Marn", value="Ivo Dunmere", when="2024")
    desk.add("person", "Rosa Kemper", born="1990-05-12", role="Driver for Ivo Marn", aliases="Friend of Marn", notes="Ring ٠٧٧٠ ١٢٣ ٤٥٦٧")
    desk.add("person", "Milo Kemper")
    desk.add("organization", "9th Company", aliases="Told by I. Dunmere")
    desk.add("organization", "1st Battalion")
    desk.add("place", "12 Elm Street, Merrow", lat=48.12345, lon=11.54321)
    desk.add("place", "Depot", lat=48.5, lon=11.9)
    desk.add("structure", "Family house", kind="house", address="3 Low Road, Merrow")
    desk.add("phone", "0770 123 4567")
    desk.add("vehicle", "White van", plate="AB-123-CD")
    desk.add("account", "@rosak", platform="Telegram", url="https://t.me/rosak")
    desk.add("vessel", "The ferry", imo="9321483", mmsi="235012345")
    desk.tie("Rosa Kemper", "based-at", "12 Elm Street, Merrow", nature="home")
    desk.tie("Rosa Kemper", "owns", "Family house")
    desk.tie("Rosa Kemper", "uses", "White van", nature="AB 123 CD, as Marn wrote")
    desk.tie("Rosa Kemper", "associated-with", "Milo Kemper", nature="Both at Low Road")
    for day, quote in enumerate((*QUOTES, *BORN), 1):
        desk.say("member-of", "Rosa Kemper", joins="9th Company", when=f"2026-01-{day:02d}", cites=["Ivo Marn"], verbatim=quote)
    desk.say("parent-of", "Rosa Kemper", joins="Milo Kemper", when="2019-07-08", label="Milo came on 8 July 2019", verbatim="born 2019-07-08 at noon")
    desk.say("named", "Milo Kemper", value="Milo Dorn", when="2019-07-08")
    desk.home = desk.say("seen-at", "Rosa Kemper", at="12 Elm Street, Merrow", when="2026-02-01")
    desk.quay = desk.say("seen-at", "Rosa Kemper", at="Depot", when="2026-02-01")
    desk.case.add_link(desk.quay, desk.home, "contradicts", by="user")
    cards = {ident: {"x": 0, "y": 0} for name, ident in desk.ids.items() if name != "Ivo Marn"}
    desk.name = desk.wall("What Ivo Marn told me", {
        "people": {"cards": cards, "free": [{"id": "f_1", "text": "Dunmere again", "x": 0, "y": 0}], "groups": [{"id": "g_1", "name": "Round Marn", "of": [desk.ids["Rosa Kemper"]]}]},
        "orbat": {"roots": [desk.ids["9th Company"]]}, "family": {"roots": [desk.ids["Rosa Kemper"]]},
        "show": {"apart": [" ".join(sorted((desk.home, desk.quay)))], "past": True, "level": "less", "note": "Ivo Marn", "names": ["Ivo Marn"]},
    })
    return desk


@pytest.mark.parametrize("notes", [True, False])
@pytest.mark.parametrize("format_", FORMATS)
def test_nothing_kept_back_is_in_a_file_nor_in_its_name(secret, format_, notes):
    body = {"format": format_, "keep": {"notes": notes}}
    told = secret.post(f"walls/{secret.name}/send/preview", body)
    data = secret.send(secret.name, **body)
    said = f"{told['file']}\n{told['title']}\n{_words(data)}".casefold()
    assert [one for one in KEPT if one in said] == []
    raw = zipfile.ZipFile(io.BytesIO(data)).read("wall.json") if format_ == "wall" else data
    kept = ("Ivo Marn", "12 Elm Street, Merrow", "Family house", "0770 123 4567", "@rosak")
    assert [ident for ident in (*(secret.ids[name] for name in kept), secret.home, secret.id) if ident.encode() in raw] == []
    assert ("rosa kemper" in said and "depot" in said) or format_ in ("units", "gedcom")
    assert {"what": "names of witnesses", "count": 1} in told["left"] and {"what": "birth dates of the living", "count": 3} in told["left"]


def test_a_picture_of_the_wall_says_none_of_it_either(secret):
    told = secret.post("walls/hide", {"names": True, "homes": True, "cards": list(secret.ids.values()), "words": [*QUOTES, "What Ivo Marn told me"]})
    assert [(one, said) for said in told["words"] for one in KEPT if one in said.casefold()] == []
    assert all(HIDDEN in said for said in told["words"])


def test_what_is_let_out_of_it_leaves(secret):
    """So that the wall above does say all of it, and only the switches keep it."""
    keep = {"sources": False, "witnesses": False, "notes": False, "births": False, "identifiers": False, "homes": False}
    told = _words(secret.send(secret.name, keep=keep))
    assert [one for one in ("marn", "dunmere", "2019-07-08", "1990-05-12", "elm street", "low road", "٠٧٧٠", "ab-123-cd", "rosak", "48.12345", "family house") if one not in told] == []
    assert [quote for quote in (*QUOTES, *BORN) if json.dumps(quote, ensure_ascii=False)[1:-1].casefold() not in told] == []
    parcel = wallexchange_file.read(secret.send(secret.name, keep=keep))
    assert parcel.spec["show"] == {"apart": [" ".join(sorted((secret.home, secret.quay)))], "past": True, "level": "less", "note": "Ivo Marn"}
    assert [one["contradicts"] for one in parcel.statements if one["id"] == secret.quay] == [[secret.home]]


def _photos(desk: Desk, *titles: str) -> dict[str, dict[str, int]]:
    """Photos of the case, as the cards of a wall."""
    for at, title in enumerate(titles):
        made = desk._ok(desk.client.post(f"/api/cases/{desk.id}/media/upload", files={"file": (f"{title}.jpg", _jpeg(color=(at * 40, 60, 40)), "image/jpeg")}))
        desk.ids[title] = made["entity"]["id"]
    return {desk.ids[title]: {"x": 0, "y": 0} for title in titles}


def test_a_photo_of_what_has_no_card_here_stays(north):
    """An account, a phone, an address and a car in the case, not on the wall, and somebody who told something."""
    north.add("person", "Ilen Corin")
    north.add("account", "@merrow_1")
    north.add("phone", "+44 20 7946 0958")
    north.add("email", "desk@merrow.example")
    north.add("vehicle", "The grey car", plate="AB 12-34")
    # and photos tied to nothing, whose own title says who or what is on them
    cards = _photos(north, "profile", "handset", "letter", "car park", "at the gate", "harbour wall", "Ilen Corin on the pier", "@merrow_1 page")
    for thing, photo in (("@merrow_1", "profile"), ("+44 20 7946 0958", "handset"), ("desk@merrow.example", "letter"), ("The grey car", "car park"), ("Ilen Corin", "at the gate"),
                         ("Radko Vescar", "harbour wall")):
        north.tie(thing, "appears-in", photo)
    north.say("led-by", "3rd Battalion", joins="Radko Vescar", when="2026-03", cites=["Ilen Corin"])
    wall = north.wall("Photos", {"people": {"cards": {**cards, north.ids["3rd Battalion"]: {"x": 0, "y": 0}}}})

    def shown(**keep) -> set[str]:
        parcel = wallexchange_file.read(north.send(wall, keep=keep))
        return {parcel.things[ident]["label"].removesuffix(".jpg") for ident in parcel.pictures}

    assert shown() == {"harbour wall"}
    assert {"what": "photos that would show one", "count": 7} in north.post(f"walls/{wall}/send/preview", {})["left"]
    assert shown(identifiers=False) == {"harbour wall", "profile", "handset", "letter", "car park", "@merrow_1 page"}
    assert shown(witnesses=False) == {"harbour wall", "at the gate", "Ilen Corin on the pier"}


@pytest.mark.parametrize("told", ["of a home", "off the wall", "proposed", "no tie", "ruled out"])
def test_a_witness_of_what_stays_home_is_named_nowhere(client, told):
    desk = Desk(client, "Told")
    desk.add("person", "Ivo Marn")
    desk.add("person", "Rosa Kemper", aliases="Friend of Ivo Marn", role="Told Ivo Marn")
    desk.add("organization", "9th Company")
    desk.add("organization", "7th Company")
    desk.add("place", "12 Elm Lane", lat=48.1, lon=11.4)
    desk.say("member-of", "Rosa Kemper", joins="9th Company", when="2026-01", verbatim="As Marn said")
    if told == "of a home":
        desk.say("based-at", "Rosa Kemper", at="12 Elm Lane", value="home", when="2026-01", cites=["Ivo Marn"])
    elif told == "off the wall":
        desk.say("led-by", "7th Company", joins="Rosa Kemper", when="2026-01", cites=["Ivo Marn"])
    elif told == "proposed":
        desk.say("led-by", "9th Company", joins="Rosa Kemper", when="2026-01", cites=["Ivo Marn"], status="suggested")
    elif told == "no tie":
        desk.say(None, "Rosa Kemper", label="Rosa cooks", cites=["Ivo Marn"])
    else:
        desk.say("led-by", "7th Company", joins="Rosa Kemper", when="2026-01", cites=["Ivo Marn"], confidence="refuted")
    cards = {desk.ids[one]: {"x": 0, "y": 0} for one in ("Rosa Kemper", "9th Company", "12 Elm Lane")}
    wall = desk.wall("What Ivo Marn told me", {"people": {"cards": cards}})
    for format_ in FORMATS:
        shown = desk.post(f"walls/{wall}/send/preview", {"format": format_})
        assert "marn" not in f"{shown['file']} {shown['title']} {_words(desk.send(wall, format=format_))}".casefold(), format_
        # nobody who told something is in the file, so nobody is numbered, and the switch is there to let the name out
        assert "names of witnesses" not in {row["what"] for row in shown["left"]} and shown["heard"]
    assert desk.post(f"walls/{wall}/send/preview", {"keep": {"witnesses": False}})["title"] == "What Ivo Marn told me"


def test_a_handle_that_is_somebody_s_name_leaves_them_theirs(north):
    """Accounts are called after people: only what says it is one is held back."""
    radko = north.ids["Radko Vescar"]
    for label in ("@vescar", "Radko Vescar", "oren_falk", "@quayline"):
        north.add("account", label, platform="Telegram")
    north.ids["Radko Vescar"] = radko
    north.say("member-of", "Radko Vescar", joins="41st Brigade", when="2026-03-01", verbatim="Vescar was there")
    north.say("member-of", "Radko Vescar", joins="41st Brigade", when="2026-03-02", verbatim="posted by @vescar")
    north.say("member-of", "Radko Vescar", joins="41st Brigade", when="2026-03-03", verbatim="posted by quayline")
    cards = {north.ids[one]: {"x": 0, "y": 0} for one in ("41st Brigade", "Oren Falk", "Radko Vescar")}
    parcel = wallexchange_file.read(north.send(north.wall("Round Vescar", {"people": {"cards": cards}})))
    assert {thing["label"] for thing in parcel.things.values()} == {"41st Brigade", "Oren Falk", "Radko Vescar"} and parcel.title == "Round Vescar"
    assert {one["when"]: one["verbatim"] for one in parcel.statements} == {"2026-03-01": "Vescar was there", "2026-03-02": None, "2026-03-03": None}


@pytest.mark.parametrize(("born", "when", "leaves"), [
    ("2019-07-08", "2019-07-08", None), ("2019-07-08", "2019-07", None), ("2019", "2019-09-01", None), ("2019-07-08", "2024-09-01", "2024-09-01"),
    ("1902-07-08", "1902-07-08", "1902-07-08"),
])
def test_what_somebody_was_first_told_by_is_not_dated(north, born, when, leaves):
    north.add("person", "Milo Dorn", born=born)
    north.say("named", "Milo Dorn", value="Milo Falk", when=when)
    north.say("parent-of", "Oren Falk", joins="Milo Dorn", label=f"Milo, born in {born[:4]}", verbatim=f"He came in {born[:4]}", method="His word")
    north.say("seen-at", "Oren Falk", at="Merrow barracks", when=when)  # that day is nobody else's secret
    cards = {north.ids[one]: {"x": 0, "y": 0} for one in ("Milo Dorn", "Oren Falk", "Merrow barracks")}
    said = {one["states"]: one for one in wallexchange_file.read(north.send(north.wall("Falks", {"people": {"cards": cards}}))).statements}
    assert said["named"]["when"] == leaves and said["seen-at"]["when"] == when
    old = born[:4] == "1902"
    assert (said["parent-of"]["verbatim"], said["parent-of"]["label"]) == ((f"He came in {born[:4]}", f"Milo, born in {born[:4]}") if old else (None, ""))
    assert said["parent-of"]["method"] == "His word"


def test_a_photo_leaves_by_no_other_card(lived):
    """The home's photo is the face of who lives there, a cut of it, or what a sighting there rests on; the car's is a proof."""
    def shot(title: str, tint: int) -> str:
        made = lived._ok(lived.client.post(f"/api/cases/{lived.id}/media/upload", files={"file": (f"{title}.jpg", _jpeg(color=(tint, 60, 40)), "image/jpeg")}))
        lived.ids[title] = made["entity"]["id"]
        return lived.ids[title]

    front, crop, seen = (shot(title, tint) for title, tint in (("front", 10), ("crop", 60), ("seen", 110)))
    lived.tie("front", "located-at", "14 Merrow Street")
    lived.case.add_link(crop, front, "derived-from", by="tool")
    lived.say("seen-at", "Hedda Velt", at="14 Merrow Street", when="2026-03-20", cites=["seen"])
    lived.post(f"entities/{lived.ids['Oona Velt']}/images", {"media_ids": [front]})
    png = io.BytesIO()
    Image.new("RGB", (30, 20), (9, 120, 30)).save(png, "PNG")
    lived.post("proofs", {"title": "Car at the gate", "spec": {"panels": [], "seen": [{"key": "r1", "entity": lived.ids["The grey car"]}]},
                          "png_base64": base64.b64encode(png.getvalue()).decode()})
    proof = next(row["id"] for row in lived.case.list_entities() if row["type"] == "proof")
    wall = lived.wall("Photos", {"people": {"cards": {ident: {"x": 0, "y": 0} for ident in (front, crop, seen, proof, lived.ids["Oona Velt"])}}})
    assert not wallexchange_file.read(lived.send(wall)).pictures
    assert {"what": "photos that would show one", "count": 5} in lived.post(f"walls/{wall}/send/preview", {})["left"]
    assert len(wallexchange_file.read(lived.send(wall, keep={"homes": False, "identifiers": False})).pictures) == 5


def test_a_wall_read_from_its_cards_leaves_with_what_it_shows(north):
    """Nobody chose its forces, so the tree on screen starts from the cards and the file holds it whole."""
    cards = {"people": {"cards": {north.ids["41st Brigade"]: {"x": 0, "y": 0}}}}
    held = {view: wallexchange_file.read(north.send(north.wall(view, {"view": view, **cards}))) for view in ("people", "orbat")}
    assert {thing["label"] for thing in held["people"].things.values()} == {"41st Brigade"}
    assert {"41st Brigade", "3rd Battalion", "Radko Vescar", "Merrow barracks", "BMP-2"} <= {thing["label"] for thing in held["orbat"].things.values()}


def test_a_wall_nobody_has_is_a_404(north):
    answer = north.client.post(f"/api/cases/{north.id}/walls/None/send/preview", json={})
    assert answer.status_code == 404


# -- a file is somebody else's -----------------------------------------------------------


def _file(body: dict, *, files: dict[str, bytes] | None = None, manifest: dict | None = None) -> bytes:
    wall = json.dumps(body).encode()
    parts = {"wall.json": wall, **(files or {})}
    said = {"format": "azimut-wall", "version": 1, "files": {
        name: {"bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()} for name, data in parts.items()}, **(manifest or {})}
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("manifest.json", json.dumps(said))
        for name, data in parts.items():
            archive.writestr(name, data)
    return out.getvalue()


@pytest.mark.parametrize(("data", "says"), [
    (b"PK\x03\x04 not a zip at all", "cannot be opened"),
    (_file({}, manifest={"format": "something-else"}), "not a wall made by Azimut"),
    (_file({}, manifest={"version": 2}), "newer Azimut"),
    (_file({}, manifest={"files": {"wall.json": {"sha256": "0" * 64}}}), "damaged"),
    (_file({"a": [[[[[[[[[[[[[[[]]]]]]]]]]]]]]]}), "damaged"),
], ids=["no zip", "another format", "a newer version", "another part", "nested without end"])  # the bytes hold the time they were made
def test_a_file_that_is_not_one_says_so(data, says):
    with pytest.raises(ExchangeError, match=says):
        wallexchange_file.read(data)


def test_a_file_that_would_unpack_without_end_is_refused(monkeypatch):
    monkeypatch.setattr(wallexchange_file, "MAX_UNZIPPED_BYTES", 200_000)
    with pytest.raises(ExchangeError, match="larger than a wall can be"):
        wallexchange_file.read(_file({"word": "a" * 400_000}))


def test_a_part_is_read_by_the_names_a_wall_writes(tmp_path):
    outside = _file({"entities": [{"id": "a", "type": "person", "label": "Oona Velt", "picture": "../../face.webp"}]},
                    files={"../../face.webp": _jpeg(), "/etc/face.webp": _jpeg()})
    parcel = wallexchange_file.read(outside)
    assert parcel.pictures == {} and [thing["label"] for thing in parcel.things.values()] == ["Oona Velt"]


def test_what_a_file_holds_is_cut_to_what_the_case_can():
    parcel = wallexchange_file.read(_file({
        "title": "x" * 900,
        "entities": [
            {"id": "a", "type": "person", "label": "Oona\nVelt\x07", "attrs": {"born": "not a date", "role": "y" * 90_000, "path": "../case.db", "evil": 1}},
            {"id": "b", "type": "claim", "label": "A claim is not a card"}, {"id": "c", "type": "person", "label": "  "}, "not even one"],
        "ties": [{"type": "part-of", "from": "a", "to": "a"}, {"type": "derived-from", "from": "a", "to": "b"}, {"type": "nonsense"}],
        "statements": [{"states": "led-by", "about": "a", "joins": "gone"}, {"states": "part-of", "about": "a", "joins": "a"}],
        "sources": [{"id": "s", "label": "A page", "url": "javascript:alert(1)"}],
        "wall": {"view": "sideways"},
    }))
    assert list(parcel.things) == ["a"]
    held = parcel.things["a"]
    assert held["label"] == "Oona Velt" and set(held["attrs"]) == {"role"} and len(held["attrs"]["role"]) <= wallexchange.MAX_VALUE
    assert not parcel.ties and not parcel.statements and parcel.spec is None and len(parcel.title) == 120
    assert parcel.sources["s"]["url"] == ""


def test_a_file_holds_so_many_things_and_no_more(monkeypatch):
    monkeypatch.setattr(wallexchange, "MAX_THINGS", 2)
    with pytest.raises(ExchangeError, match="more than 2 people and things"):
        wallexchange_file.read(_file({"entities": [{"id": str(n), "type": "person", "label": f"Person {n}"} for n in range(3)]}))


def test_a_picture_that_is_none_is_left_out():
    name = f"pictures/{hashlib.sha256(b'nothing').hexdigest()}.webp"
    parcel = wallexchange_file.read(_file({"entities": [{"id": "a", "type": "person", "label": "Oona Velt", "picture": name}]}, files={name: b"nothing"}))
    assert list(parcel.things) == ["a"] and not parcel.pictures


def _broken(**change) -> bytes:
    body = {"entities": [{"id": "a", "type": "person", "label": "Oona Velt"}, {"id": "b", "type": "organization", "label": "Kessar Group"}],
            "ties": [{"type": "member-of", "from": "a", "to": "b"}],
            "statements": [{"id": "x", "states": "member-of", "about": "a", "joins": "b", "when": "2026"}]}
    for key, values in change.items():
        body[key][0].update(values)
    return _file(body)


@pytest.mark.parametrize(("data", "filename"), [
    (_broken(ties={"confidence": [3]}), "a.azimut-wall"), (_broken(ties={"confidence": {"3": 1}}), "a.azimut-wall"),
    (_broken(statements={"confidence": ["certain"], "condition": {"lost": 1}, "count": [2], "value": [1], "ends": [1], "when": {"a": 1}}), "a.azimut-wall"),
    (_broken(entities={"id": "\ud800"}, ties={"from": "\ud800"}, statements={"about": "\ud800"}), "a.azimut-wall"),
    (b'{"id":"\\ud800","schema":"Person","properties":{"name":["Oona Velt"]}}', "a.ftm.json"),
    (("0 HEAD\n0 @I1@ INDI\n1 NAME Oona /Velt/\n1 BIRT\n2 DATE " + "BET 1900 AND " * 3000 + "1901\n0 TRLR\n").encode(), "a.ged"),
], ids=["a list as how sure", "a table as how sure", "no field as it should be", "half a letter in a wall", "half a letter in FollowTheMoney", "a range in a range"])
def test_a_field_that_is_not_what_it_should_be_loses_nothing_else(south, data, filename):
    plan = south.plan(data, filename=filename)
    assert line(plan, "Oona Velt", kind="thing")["state"] == "new"
    south.bring(data, plan, filename=filename)
    assert south.labels()["person"] == ["Oona Velt"]


def test_a_picture_two_cards_share_is_drawn_once(monkeypatch):
    face = _jpeg()
    name = f"pictures/{hashlib.sha256(face).hexdigest()}.webp"
    drawn = []
    real = wallexchange_file.redrawn
    monkeypatch.setattr(wallexchange_file, "redrawn", lambda data: drawn.append(1) or real(data))
    parcel = wallexchange_file.read(_file({"entities": [{"id": str(n), "type": "person", "label": f"Person {n}", "picture": name} for n in range(40)]}, files={name: face}))
    assert len(parcel.pictures) == 40 and len(drawn) == 1


def test_a_zip_that_lists_files_without_end_is_refused_before_it_is_opened(south, monkeypatch):
    data = b"PK\x03\x04" + b"PK\x01\x02" * 10_001
    monkeypatch.setattr(zipfile, "ZipFile", lambda *args: 1 / 0)
    with pytest.raises(ExchangeError, match="larger than a wall can be"):
        wallexchange_file.read(data)
    answer = south.client.post(f"/api/cases/{south.id}/walls/bring/plan", files={"file": ("a.xlsx", data)}, data={"asked": "{}"})
    assert answer.status_code == 413 and "more parts" in answer.json()["detail"]


def test_a_file_too_large_is_refused_before_it_is_read(south):
    answer = south.client.post(f"/api/cases/{south.id}/walls/bring/plan", files={"file": ("a", b"x")},
                               headers={"content-length": str(500 * 1024 * 1024)})
    assert answer.status_code == 413


# -- comparing ---------------------------------------------------------------------------


def test_a_case_that_holds_none_of_it_is_offered_all_of_it(north, south):
    plan = south.plan(north.send(north.name))
    assert set(states(plan)) == {"new"} and plan["title"] == "Front north" and plan["layout"]
    assert line(plan, "3rd Battalion is part of 41st Brigade")["theirs"] == {
        "text": "41st Brigade", "when": {"raw": "2026-03-14", "start": "2026-03-14", "end": None, "approx": False},
        "confidence": "probable", "sources": ["The parade, filmed"]}
    assert line(plan, "3rd Battalion lost 4 × BMP-2")["pick"] == "add"
    # nothing was written: the comparison reads
    assert south.labels() == {}


def test_what_is_the_same_is_matched_and_says_why(north, south):
    south.add("organization", "41 Bde")  # another writing of it
    south.add("person", "Radko Vescar", born="1979")
    south.add("place", "Barracks of Merrow", lat=48.1001, lon=11.5001)
    south.add("account", "@merrow", platform="telegram")
    south.add("vehicle", "The grey car", plate="AB 12-34")
    north.add("vehicle", "Radko's car", plate="ab1234")
    north.add("account", "https://t.me/merrow")
    data = north.send(north.wall("Cards", {"people": {"cards": {north.ids[name]: {"x": 0, "y": 0} for name in (
        "Radko's car", "https://t.me/merrow", "Merrow barracks", "Radko Vescar", "41st Brigade")}}}),
        keep={"births": False, "identifiers": False})
    plan = south.plan(data)
    why = {one["title"]: (one["ours"]["label"], one["why"], one["unsure"]) for one in plan["lines"] if one["kind"] == "thing"}
    assert why["41st Brigade"] == ("41 Bde", "Same number and size", False)
    assert why["Radko Vescar"] == ("Radko Vescar", "Same name, same year of birth", False)
    assert why["Radko's car"][:2] == ("The grey car", "Same registration")
    assert why["Merrow barracks"][0] == "Barracks of Merrow" and why["Merrow barracks"][1].endswith("m from yours")
    assert why["https://t.me/merrow"][1] == "Same handle"
    # a day is closer than a year, so theirs is added rather than set against
    assert not [one for one in plan["lines"] if one["state"] == "clash"]
    assert next(one for one in plan["lines"] if one["title"] == "Radko Vescar" and one["kind"] == "thing")["adds"]["born"] == "1979-04-02"


def test_a_doubtful_match_is_a_question(north, south):
    south.add("person", "R. Vescar")
    south.add("person", "Oren Falk", born="1955")
    south.add("organization", "3rd Battalion", echelon="Battalion")
    south.add("organization", "7th Brigade", echelon="Brigade")
    south.tie("3rd Battalion", "part-of", "7th Brigade")
    plan = south.plan(north.send(north.name))
    asked = {one["title"]: one["why"] for one in plan["lines"] if one["unsure"]}
    assert asked == {"Radko Vescar": "Same surname, first names that agree", "Oren Falk": "Same name, another year of birth",
                     "3rd Battalion": "Same name, another command"}
    south.bring(north.send(north.name), plan, expect=422)
    # answered by hand, each is settled: this one, that one, or neither
    settled = south.plan(north.send(north.name), matches={
        north.ids["Radko Vescar"]: south.ids["R. Vescar"], north.ids["Oren Falk"]: None, north.ids["3rd Battalion"]: None})
    assert not [one for one in settled["lines"] if one["unsure"]]
    assert line(settled, "Radko Vescar", kind="thing")["why"] == "You chose it"
    assert line(settled, "Oren Falk", kind="thing")["state"] == "new"


def test_a_match_by_hand_keeps_to_its_kind(north, south):
    south.add("place", "Merrow barracks")
    answer = south.client.post(f"/api/cases/{south.id}/walls/bring/plan", files={"file": ("w", north.send(north.name))},
                               data={"asked": json.dumps({"matches": {north.ids["Radko Vescar"]: south.ids["Merrow barracks"]}})})
    assert answer.status_code == 422


def _clashing(south: Desk) -> None:
    south.add("organization", "3rd Battalion", echelon="Battalion")
    south.add("organization", "12th Brigade", echelon="Brigade")
    south.add("person", "Radko Vescar", born="1981")


def test_two_answers_for_one_day_are_a_disagreement(north, south):
    _clashing(south)
    south.say("part-of", "3rd Battalion", joins="12th Brigade", when="2026-01-10", confidence="certain")
    plan = south.plan(north.send(north.name, keep={"births": False}),
                      matches={north.ids["Radko Vescar"]: south.ids["Radko Vescar"], north.ids["3rd Battalion"]: south.ids["3rd Battalion"]})
    clash = line(plan, "Where 3rd Battalion belongs")
    assert clash["state"] == "clash" and clash["choices"] == ["mine", "theirs", "both"] and clash["pick"] is None
    assert clash["yours"] == {"text": "12th Brigade", "when": {"raw": "2026-01-10", "start": "2026-01-10", "end": None, "approx": False},
                              "confidence": "certain", "sources": []}
    assert clash["theirs"]["text"] == "41st Brigade"
    born = line(plan, "When Radko Vescar was born")
    assert (born["yours"]["text"], born["theirs"]["text"]) == ("1981", "1979-04-02")


def test_a_change_the_file_also_tells_is_news(north, south):
    """The file holds what the case does, then says it changed: that is not a disagreement."""
    north.say("part-of", "3rd Battalion", joins="12th Brigade", when="2025-05-01")
    _clashing(south)
    south.say("part-of", "3rd Battalion", joins="12th Brigade", when="2025-05-01")
    plan = south.plan(north.send(north.name), matches={north.ids["3rd Battalion"]: south.ids["3rd Battalion"]})
    assert line(plan, "is part of 41st Brigade")["state"] == "new"
    assert line(plan, "3rd Battalion is part of 12th Brigade")["state"] == "same"


def test_two_counts_of_one_model_on_one_day_are_not_added_up(north, south):
    _clashing(south)
    south.add("equipment-type", "BMP-2")
    south.say("equipped-with", "3rd Battalion", joins="BMP-2", when="2026-03-14", count=6, condition="destroyed")
    plan = south.plan(north.send(north.name), matches={north.ids["3rd Battalion"]: south.ids["3rd Battalion"]})
    clash = line(plan, "How many BMP-2 3rd Battalion lost")
    assert (clash["yours"]["text"], clash["theirs"]["text"]) == ("6", "4")


# -- bringing in -------------------------------------------------------------------------


def test_everything_brought_in_cites_its_sender(north, south):
    data = north.send(north.name, sender="North desk", keep={"births": False})
    answer = south.bring(data, south.plan(data))
    case = south.case
    source = case.get_entity(answer["source"])
    assert (source["type"], source["label"], source["attrs"]["author"]) == ("publication", "Front north", "North desk")
    shown = south.scene(roots=answer["layout"]["roots"], members=list(answer["layout"]["cards"]))
    assert len(shown["statements"]) == 5  # the four stated, and the undated tie said by its sender
    assert all(answer["source"] in one["cites"] for one in shown["statements"])
    # and the source behind it came too
    part = next(one for one in shown["statements"] if one["states"] == "part-of")
    assert {shown["sources"][ident]["label"] for ident in part["cites"]} == {"Front north", "The parade, filmed"}
    assert part["verbatim"] == "The third marched behind the brigade's flag" and part["confidence"] == "probable"
    # what kind of tie it is comes in its words, and no second tie is kept beside it
    assert next(one for one in shown["statements"] if one["states"] == "associated-with")["value"] == "cousin" and not shown["links"]


def test_the_sender_s_arrangement_comes_under_the_case_s_ids(north, south):
    data = north.send(north.name, keep={"notes": False})
    layout = south.bring(data, south.plan(data))["layout"]
    ids = {row["label"]: row["id"] for row in south.case.list_entities() if row["type"] != "claim"}
    assert layout["view"] == "orbat" and layout["day"] == "2026-03-20"
    assert layout["cards"][ids["Radko Vescar"]] == {"x": 10.0, "y": 20.0, "auto": False}
    assert layout["roots"] == [ids["41st Brigade"]] and layout["sides"] == {ids["41st Brigade"]: "hostile"}
    assert layout["groups"][0]["of"] == [ids["Radko Vescar"], ids["Oren Falk"]]
    (note,), (drawn,) = layout["free"], layout["lines"]
    assert note["id"] != "f_1" and drawn["from"] == note["id"] and drawn["to"] == ids["Oren Falk"]
    (pinned,), (beside,) = layout["pinned"], layout["beside"]
    assert pinned["id"] != "n_1" and (pinned["text"], pinned["on"]) == ("Never seen whole", ids["41st Brigade"])
    assert (beside["text"], beside["on"], beside["x"], beside["y"]) == ("Two brothers?", None, 5.0, 6.0)


def test_words_ends_homes_and_sightings_come_without_loss(north, south):
    north.add("place", "14 Merrow Street", lat=48.2, lon=11.6)
    north.add("place", "The quay", lat=48.3, lon=11.7)
    north.add("person", "Oona Velt")
    north.say("based-at", "Oona Velt", at="14 Merrow Street", value="home", when="2020-05")
    north.say("based-at", "Oona Velt", at="Merrow barracks", value="work", when="2024-01", ends=True)
    north.say("seen-at", "Oona Velt", at="The quay", when="2026-03-14T14:05:00", when_zone="Europe/Paris")
    north.say("member-of", "Oona Velt", joins="41st Brigade", value="accountant", when="2023")
    cards = {north.ids[name]: {"x": 0, "y": 0} for name in ("Oona Velt", "14 Merrow Street", "The quay", "Merrow barracks", "41st Brigade")}
    data = north.send(north.wall("Places", {"people": {"cards": cards}}), keep={"homes": False})
    south.add("organization", "41 Bde")
    south.bring(data, south.plan(data))
    claims = {row["label"]: row["attrs"] for row in south.case.list_entities() if row["type"] == "claim"}
    # each sentence is written again, under the name the case has for the brigade
    assert set(claims) == {"Oona Velt lives at 14 Merrow Street", "Oona Velt stopped working at Merrow barracks",
                           "Oona Velt was seen at The quay", "Oona Velt is a member of 41 Bde, accountant"}
    seen = claims["Oona Velt was seen at The quay"]
    assert (seen["when"], seen["when_zone"]) == ("2026-03-14T14:05:00", "Europe/Paris")
    assert claims["Oona Velt stopped working at Merrow barracks"]["ends"] is True
    assert set(states(south.plan(data))) == {"same"}


def test_the_same_tie_told_otherwise_is_news_and_not_a_disagreement(north, south):
    for desk, words, when in ((north, "accountant", "2023-06"), (south, "driver", "2023-06")):
        for label in ("Oona Velt", "Kessar Group"):
            desk.add("person" if label == "Oona Velt" else "organization", label)
        desk.say("member-of", "Oona Velt", joins="Kessar Group", value=words, when=when)
    south.say("led-by", "Kessar Group", joins="Oona Velt", when="2020")
    north.say("led-by", "Kessar Group", joins="Oona Velt", when="2020-02-01")
    data = north.send(north.wall("Two", {"people": {"cards": {north.ids[name]: {"x": 0, "y": 0} for name in ("Oona Velt", "Kessar Group")}}}))
    plan = south.plan(data)
    assert line(plan, "is a member of")["why"] == "You have it as “driver”"
    assert line(plan, "is led by")["why"] == "A closer date than yours"
    assert not [one for one in plan["lines"] if one["state"] == "clash"]


def _companies(client, name: str, *said: tuple[str, str | None, bool]) -> Desk:
    """A company, two battalions, and which it is said to be part of: since when, and whether that is ruled out."""
    desk = Desk(client, name)
    for label in ("9th Company", "1st Battalion", "2nd Battalion"):
        desk.add("organization", label)
    for above, when, out in said:
        if when:
            desk.say("part-of", "9th Company", joins=above, when=when, **({"confidence": "refuted"} if out else {}))
        else:
            link = desk.tie("9th Company", "part-of", above)
            desk.case.update_link(link, {"confidence": -1 if out else 2})
    desk.name = desk.wall("Companies", {"people": {"cards": {ident: {"x": 0, "y": 0} for ident in desk.ids.values()}}})
    return desk


def _over_the_company(desk: Desk) -> str | None:
    """The battalion the case puts it under in the spring."""
    facts = wallday.read_facts(desk.scene(members=list(desk.ids.values())))
    held = wallday.held_at(facts, "part-of", desk.ids["9th Company"], wallday.day_of("2026-04-01"))
    return next((label for label, ident in desk.ids.items() if held and ident == held["target"]), None)


@pytest.mark.parametrize("ours", ["2026-01", None])
@pytest.mark.parametrize("theirs", ["2026-01", None])
def test_what_a_file_rules_out_is_set_against_the_same_tie(client, ours, theirs):
    data = (sender := _companies(client, "Sender", ("1st Battalion", theirs, True))).send(sender.name)
    reader = _companies(client, "Reader", ("1st Battalion", ours, False))
    plan, before = reader.plan(data), _state(reader)
    clash = line(plan, "Whether 9th Company is part of 1st Battalion", state="clash")
    assert (clash["yours"]["text"], clash["theirs"]["text"], clash["choices"]) == ("Yes", "Ruled out", ["mine", "theirs", "both"])
    for pick, over in (("mine", "1st Battalion"), ("both", "1st Battalion"), ("theirs", None)):
        answer = reader.bring(data, reader.plan(data), choices={clash["id"]: pick})
        assert _over_the_company(reader) == over, pick
        reader.post("walls/bring/undo", {"receipt": answer["receipt"]})
        assert _state(reader) == before


@pytest.mark.parametrize("ours", ["2026-01", None])
@pytest.mark.parametrize("theirs", ["2026-01", None])
def test_what_a_file_rules_out_says_nothing_against_another_tie(client, ours, theirs):
    data = (sender := _companies(client, "Sender", ("1st Battalion", theirs, True))).send(sender.name)
    reader = _companies(client, "Reader", ("2nd Battalion", ours, False))
    plan = reader.plan(data)
    told = line(plan, "9th Company is part of 1st Battalion")
    assert (told["state"], told["pick"], told["theirs"]["confidence"]) == ("new", "add", "refuted")
    assert line(plan, "9th Company", kind="thing")["why"] == "Same name"  # nor is it another command
    reader.bring(data, plan)
    assert _over_the_company(reader) == "2nd Battalion"
    assert set(states(reader.plan(data))) == {"same"}  # and ruled out on both sides is one finding


def test_a_change_that_rules_out_what_came_before_is_a_disagreement(client):
    data = (sender := _companies(client, "Sender", ("1st Battalion", "2026-01", True), ("2nd Battalion", "2026-02", False))).send(sender.name)
    reader = _companies(client, "Reader", ("1st Battalion", "2026-01", False))
    same = {"matches": {sender.ids["9th Company"]: reader.ids["9th Company"]}}
    plan, before = reader.plan(data, **same), _state(reader)
    clashes = [one["id"] for one in plan["lines"] if one["state"] == "clash"]
    assert len(clashes) == 2  # they do not say it was under the first and then moved
    answer = reader.bring(data, plan, choices=dict.fromkeys(clashes, "theirs"), **same)
    assert _over_the_company(reader) == "2nd Battalion"
    reader.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(reader) == before


@pytest.mark.parametrize("ours", ["2026-01", None])
def test_what_the_case_ruled_out_is_not_brought_back_unasked(client, ours):
    data = (sender := _companies(client, "Sender", ("1st Battalion", "2026-01", False))).send(sender.name)
    told = line(_companies(client, "Reader", ("1st Battalion", ours, True)).plan(data), "9th Company is part of 1st Battalion")
    assert (told["state"], told["why"], told["pick"]) == ("new", "You ruled this out", "leave")


@pytest.mark.parametrize("out", [True, False])
def test_a_tie_no_statement_says_is_ruled_out_the_same_way(client, out):
    """A vehicle of a model: one side ruled it out, the other holds it."""
    desks = []
    for name, confidence in (("Sender", -1 if out else 3), ("Reader", 2 if out else -1)):
        desk = Desk(client, name)
        desk.add("vehicle", "The grey car", plate="AB-123-CD")
        desk.add("equipment-type", "Lada Niva")
        desk.link = desk.tie("The grey car", "instance-of", "Lada Niva")
        desk.case.update_link(desk.link, {"confidence": confidence})
        desks.append(desk)
    sender, reader = desks
    data = sender.send(sender.wall("Cars", {"people": {"cards": {ident: {"x": 0, "y": 0} for ident in sender.ids.values()}}}), keep={"identifiers": False})
    plan, before = reader.plan(data), _state(reader)
    told = next(one for one in plan["lines"] if one["kind"] == "fact")
    assert (told["state"], told["choices"], told["pick"]) == (("clash", ["mine", "theirs"], None) if out else ("new", ["add", "leave"], "leave"))
    answer = reader.bring(data, plan, choices={told["id"]: "theirs" if out else "add"})
    assert reader.case.get_link(reader.link)["confidence"] == (-1 if out else 3)
    reader.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(reader) == before


def test_a_unit_whose_command_is_ruled_out_stands_by_itself(south):
    data = b"Name,Part of,How sure\n9th Company,1st Battalion,Ruled out\n8th Company,1st Battalion,\n"
    answer = south.bring(data, south.plan(data, filename="a.csv"), filename="a.csv")
    label = {row["id"]: row["label"] for row in south.case.list_entities()}
    assert {label[ident] for ident in answer["layout"]["roots"]} == {"9th Company", "1st Battalion"}


def test_a_line_left_out_takes_its_ties_with_it(north, south):
    data = north.send(north.name)
    plan = south.plan(data)
    answer = south.bring(data, plan, choices={f"thing:{north.ids['Radko Vescar']}": "leave"})
    assert "Radko Vescar" not in south.labels().get("person", [])
    assert {"what": "ties to something left out", "count": 2} in answer["skipped"]


def test_what_is_already_here_is_not_said_twice(north, south):
    data = north.send(north.name, keep={"births": False, "notes": False})
    south.bring(data, south.plan(data))
    before = south.labels()
    again = south.plan(data)
    assert set(states(again)) == {"same"} and not [one for one in again["lines"] if one["pick"]]
    answer = south.bring(data, again)
    assert south.labels() == before and answer["source"] is None and answer["counts"]["things"] == 0


def test_a_file_back_in_the_case_it_left_finds_its_own(north):
    data = north.send(north.name)
    plan = north.plan(data)
    assert {one["why"] for one in plan["lines"] if one["kind"] == "thing"} == {"It came from this case"}
    assert set(states(plan)) == {"same"}


def test_an_undecided_disagreement_writes_nothing(north, south):
    _clashing(south)
    south.say("part-of", "3rd Battalion", joins="12th Brigade", when="2026-01-10")
    matches = {north.ids["3rd Battalion"]: south.ids["3rd Battalion"]}
    data, before = north.send(north.name), south.labels()
    answer = south.bring(data, south.plan(data, matches=matches), matches=matches, expect=422)
    assert "still to be decided" in answer["detail"] and south.labels() == before


def test_a_case_that_changed_meanwhile_is_compared_again(north, south):
    data = north.send(north.name)
    plan = south.plan(data)
    south.add("organization", "41st Brigade", echelon="Brigade")
    south.bring(data, plan, expect=409)


@pytest.mark.parametrize("pick", ["mine", "theirs", "both"])
def test_a_disagreement_ends_as_it_was_decided(north, south, pick):
    _clashing(south)
    mine = south.say("part-of", "3rd Battalion", joins="12th Brigade", when="2026-03-14", confidence="probable")
    matches = {north.ids["3rd Battalion"]: south.ids["3rd Battalion"]}
    data = north.send(north.name)
    plan = south.plan(data, matches=matches)
    clash = line(plan, "Where 3rd Battalion belongs")
    answer = south.bring(data, plan, matches=matches, choices={clash["id"]: pick})
    ids = {row["label"]: row["id"] for row in south.case.list_entities()}
    battalion = south.ids["3rd Battalion"]
    facts = wallday.read_facts(south.scene(members=[battalion, ids["12th Brigade"], ids["41st Brigade"]]))
    held = wallday.held_at(facts, "part-of", battalion, wallday.day_of("2026-04-01"))
    kept = south.case.get_entity(mine)
    if pick == "mine":
        assert held["statement"] == mine and not held["disputed"]
    elif pick == "theirs":
        assert held["target"] == ids["41st Brigade"] and not held["disputed"]
        assert kept["attrs"]["confidence"] == "refuted"  # ruled out, not deleted
    else:
        assert held["disputed"] and kept["attrs"]["confidence"] == "probable"
    south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert south.case.get_entity(mine)["attrs"]["confidence"] == "probable"


def test_an_undated_tie_can_be_set_against_a_file(north, south):
    _clashing(south)
    link = south.tie("3rd Battalion", "part-of", "12th Brigade")
    south._ok(south.client.patch(f"/api/cases/{south.id}/links/{link}", json={"confidence": 2}))
    matches = {north.ids["3rd Battalion"]: south.ids["3rd Battalion"]}
    data = north.send(north.name)
    plan = south.plan(data, matches=matches)
    clash = line(plan, "Where 3rd Battalion belongs")
    south.bring(data, plan, matches=matches, choices={clash["id"]: "both"})
    facts = wallday.read_facts(south.scene(members=[south.ids["3rd Battalion"], south.ids["12th Brigade"]],
                                           roots=[row["id"] for row in south.case.list_entities() if row["label"] == "41st Brigade"]))
    assert wallday.held_at(facts, "part-of", south.ids["3rd Battalion"], wallday.day_of("2026-04-01"))["disputed"]
    assert south.case.get_link(link) is not None


@pytest.mark.parametrize(("pick", "born", "told"), [
    ("mine", "1981", "Born: 1979-04-02 in “One card”, from North desk."), ("theirs", "1979-04-02", "Born: 1981 here, before “One card”.")])
def test_a_birth_that_differs_keeps_the_other_date_in_the_note(north, south, pick, born, told):
    _clashing(south)
    matches = {north.ids["Radko Vescar"]: south.ids["Radko Vescar"]}
    south.case.update_entity(south.ids["Radko Vescar"], {"attrs": {"notes": "Seen twice"}})
    data = north.send(north.wall("One card", {"people": {"cards": {north.ids["Radko Vescar"]: {"x": 0, "y": 0}}}}), keep={"births": False}, sender="North desk")
    plan = south.plan(data, matches=matches)
    clash = line(plan, "was born")
    assert clash["choices"] == ["mine", "theirs"] and clash["text"] == "The other one is kept in the note"
    answer = south.bring(data, plan, matches=matches, choices={clash["id"]: pick})
    radko = south.case.get_entity(south.ids["Radko Vescar"])["attrs"]
    assert radko["born"] == born and radko["role"] == "Colonel"  # what was empty is filled
    assert radko["notes"] == f"Seen twice\n{told}"
    # decided once: the same file asks nothing again
    assert set(states(south.plan(data, matches=matches))) == {"same"}
    south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    back = south.case.get_entity(south.ids["Radko Vescar"])["attrs"]
    assert (back["born"], back["notes"], back.get("role")) == ("1981", "Seen twice", None)


def test_nobody_becomes_their_own_ancestor(south):
    south.add("person", "Ilse Corvane")
    south.add("person", "Oona Velt")
    south.tie("Ilse Corvane", "parent-of", "Oona Velt")
    data = _file({"entities": [{"id": "a", "type": "person", "label": "Oona Velt"}, {"id": "b", "type": "person", "label": "Tilda Velt"},
                               {"id": "c", "type": "person", "label": "Ilse Corvane"}, {"id": "d", "type": "person", "label": "Hedda Merrow"}],
                  "ties": [{"type": "parent-of", "from": "a", "to": "b"}, {"type": "parent-of", "from": "b", "to": "c"},
                           {"type": "parent-of", "from": "d", "to": "c"}]})
    answer = south.bring(data, south.plan(data))
    assert {"what": "ties that would make somebody their own ancestor", "count": 2} in answer["skipped"]
    assert answer["counts"]["facts"] == 1


def test_pictures_come_with_their_cards(north, south):
    north._ok(north.client.post(f"/api/cases/{north.id}/entities/{north.ids['Radko Vescar']}/images/upload",
                                files={"file": ("face.jpg", _jpeg(), "image/jpeg")}))
    data = north.send(north.name)
    answer = south.bring(data, south.plan(data))
    radko = next(row["id"] for row in south.case.list_entities() if row["label"] == "Radko Vescar")
    assert len(south.case.entity_images(radko)) == 1 and answer["skipped"] == []


def test_a_crest_travels_with_no_ground_behind_it(north, south):
    crest = Image.new("RGBA", (60, 60), (0, 0, 0, 0))
    crest.paste((30, 90, 60, 255), (15, 15, 45, 45))
    drawn = io.BytesIO()
    crest.save(drawn, "PNG")
    north._ok(north.client.post(f"/api/cases/{north.id}/entities/{north.ids['41st Brigade']}/images/upload",
                                files={"file": ("crest.png", drawn.getvalue(), "image/png")}))
    data = north.send(north.name)
    south.bring(data, south.plan(data))
    unit = next(row["id"] for row in south.case.list_entities() if row["label"] == "41st Brigade")
    with Image.open(south.case.resolve_inside(south.case.entity_images(unit)[0]["path"])) as came:
        assert came.convert("RGBA").getpixel((2, 2))[3] < 20


def test_a_photo_card_comes_as_a_photo_with_its_ties(north, south):
    photo = north._ok(north.client.post(f"/api/cases/{north.id}/media/upload", files={"file": ("door.jpg", _jpeg(), "image/jpeg")}))
    ident = next(row["id"] for row in north.case.list_entities() if row["type"] == "media")
    assert photo
    north.ids["door"] = ident
    north.tie("Radko Vescar", "appears-in", "door")
    data = north.send(north.wall("With a photo", {"people": {"cards": {ident: {"x": 0, "y": 0}, north.ids["Radko Vescar"]: {"x": 90, "y": 0}}}}))
    answer = south.bring(data, south.plan(data))
    media = [row for row in south.case.list_entities() if row["type"] == "media"]
    assert len(media) == 1 and media[0]["id"] in answer["layout"]["cards"]
    assert [link["type"] for link in south.case.links_of(media[0]["id"])] == ["appears-in"]


# -- one press back ----------------------------------------------------------------------


def _state(desk: Desk) -> tuple:
    case = desk.case
    rows = sorted((row["id"], row["type"], row["label"], json.dumps({key: value for key, value in row["attrs"].items() if value is not None}, sort_keys=True))
                  for row in case.list_entities())
    links = sorted((link["id"], link["type"], link["from"], link["to"], str(link.get("confidence")), str(link.get("nature")))
                   for row in case.list_entities() for link in case.links_of(row["id"]))
    return rows, links


def test_one_press_takes_it_back_and_one_brings_it_again(north, south):
    _clashing(south)
    south.add("person", "Oren Falk")
    south.tie("3rd Battalion", "part-of", "12th Brigade")
    for name in ("Radko Vescar", "Oren Falk"):
        north._ok(north.client.post(f"/api/cases/{north.id}/entities/{north.ids[name]}/images/upload",
                                    files={"file": ("face.jpg", _jpeg(), "image/jpeg")}))
    before = _state(south)
    data = north.send(north.name, keep={"births": False, "notes": False, "sources": False})
    matches = {north.ids[name]: south.ids[name] for name in ("3rd Battalion", "Radko Vescar", "Oren Falk")}
    plan = south.plan(data, matches=matches)
    choices = {one["id"]: "theirs" for one in plan["lines"] if one["state"] == "clash"}
    assert len(choices) == 2
    answer = south.bring(data, plan, matches=matches, choices=choices)
    after = _state(south)
    assert after != before and len(south.case.entity_images(south.ids["Oren Falk"])) == 1

    back = south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(south) == before and back["trash"] and south.case.entity_images(south.ids["Oren Falk"]) == []

    asked = {"receipt": answer["receipt"], "trash": back["trash"], "links": back["links"]}
    again = south._ok(south.client.post(f"/api/cases/{south.id}/walls/bring/redo", files={"file": ("w.azimut-wall", data)},
                                        data={"asked": json.dumps(asked)}))
    assert _state(south) == after and len(south.case.entity_images(south.ids["Oren Falk"])) == 1
    south.post("walls/bring/undo", {"receipt": again["receipt"]})
    assert _state(south) == before


def test_a_file_with_nothing_new_changes_nothing(south):
    for label in ("9th Company", "1st Battalion", "2nd Battalion"):
        south.add("organization", label)
    south.say("part-of", "9th Company", joins="1st Battalion", when="2026-01-01")
    south.say("part-of", "9th Company", joins="2nd Battalion", when="2026-02-01")
    body = {"entities": [{"id": ident, "type": "organization", "label": label} for ident, label in (("u", "9th Company"), ("a", "1st Battalion"), ("b", "2nd Battalion"))],
            "statements": [{"id": "x1", "states": "part-of", "about": "u", "joins": "a", "when": "2026-01-01"},
                           {"id": "x2", "states": "part-of", "about": "u", "joins": "b", "when": "2026-02-01", "contradicts": ["x1"]}]}
    before = _state(south)
    plan = south.plan(_file(body))
    assert set(states(plan)) == {"same"}
    answer = south.bring(_file(body), plan)
    assert _state(south) == before and not answer["receipt"]["made"]
    # with one end of its own the quarrel comes, and goes with it
    body["statements"][1]["when"] = "2026-03-01"
    plan = south.plan(_file(body))
    answer = south.bring(_file(body), plan, choices={one["id"]: "both" for one in plan["lines"] if one["state"] == "clash"})
    assert "contradicts" in {link[1] for link in _state(south)[1]}
    south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(south) == before


def test_a_name_told_with_its_end_stays_a_claim_the_case_can_change(south):
    south.add("organization", "9th Company")
    ours = south.say("named", "9th Company", value="Guards")
    data = _file({"entities": [{"id": "u", "type": "organization", "label": "9th Company"}],
                  "statements": [{"id": "x", "states": "named", "about": "u", "value": "Guards", "when": "2020/2024"}]})
    before = _state(south)
    answer = south.bring(data, south.plan(data))
    held = south.case.get_entity(ours)
    assert held["attrs"]["when"] == "2020/2024" and not held["attrs"].get("ends")
    south._ok(south.client.patch(f"/api/cases/{south.id}/timeline/claims/{ours}", json={
        "statement": held["label"], "states": "named", "about": [south.ids["9th Company"]], "value": "Guards", "when": "2020/2025"}))
    south._ok(south.client.patch(f"/api/cases/{south.id}/timeline/claims/{ours}", json={
        "statement": held["label"], "states": "named", "about": [south.ids["9th Company"]], "value": "Guards", "when": "2020/2024"}))
    south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(south) == before


def _full(*_args, **_more):
    raise sqlite3.OperationalError("database or disk is full")


def test_what_fails_after_the_facts_are_in_still_leaves_an_undo(north, south, monkeypatch):
    photo = north._ok(north.client.post(f"/api/cases/{north.id}/media/upload", files={"file": ("door.jpg", _jpeg(), "image/jpeg")}))["entity"]["id"]
    north.ids["door"] = photo
    north.tie("Radko Vescar", "appears-in", "door")
    for name in ("Radko Vescar", "Oren Falk"):
        north._ok(north.client.post(f"/api/cases/{north.id}/entities/{north.ids[name]}/images/upload", files={"file": ("face.jpg", _jpeg(), "image/jpeg")}))
    cards = {north.ids[name]: {"x": 0, "y": 0} for name in ("Radko Vescar", "Oren Falk", "door")}
    data = north.send(north.wall("With a photo", {"people": {"cards": cards}}))
    before = _state(south)
    with monkeypatch.context() as patch:
        patch.setattr(entity_images, "import_photo", _full)
        patch.setattr(link_engine, "add_relation", lambda case, start, end, type_, **more: _full())
        answer = south.bring(data, south.plan(data))
    assert {(one["what"], one["count"]) for one in answer["skipped"]} == {("pictures that could not be written", 2), ("ties of pictures that could not be written", 1)}
    assert south.labels()["person"] == ["Oren Falk", "Radko Vescar"] and answer["counts"] == {"things": 3, "facts": 1, "matched": 0}
    back = south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert _state(south) == before and back["kept"] == 0


def test_the_case_is_not_held_while_its_pictures_are_drawn(north, south, monkeypatch):
    """1,500 of them took a minute, and nothing else could be read or written meanwhile."""
    south.add("person", "Oren Falk")
    for name in ("Radko Vescar", "Oren Falk"):
        north._ok(north.client.post(f"/api/cases/{north.id}/entities/{north.ids[name]}/images/upload", files={"file": ("face.jpg", _jpeg(), "image/jpeg")}))
    data, lock, free = north.send(north.name), south.case.lock, []
    drawn = entity_images._read_photo

    def draw(source):
        def ask() -> None:
            if lock.acquire(timeout=2):
                lock.release()
                free.append(True)
        other = threading.Thread(target=ask)
        other.start()
        other.join()
        return drawn(source)

    monkeypatch.setattr(entity_images, "_read_photo", draw)
    answer = south.bring(data, south.plan(data))
    assert len(free) == 2 and not answer["skipped"]
    back = south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    south._ok(south.client.post(f"/api/cases/{south.id}/walls/bring/redo", files={"file": ("w.azimut-wall", data)},
                                data={"asked": json.dumps({"receipt": answer["receipt"], "trash": back["trash"], "links": back["links"]})}))
    assert len(free) == 3


def test_taking_it_back_leaves_what_was_changed_since(north, south):
    _clashing(south)
    matches = {north.ids["Radko Vescar"]: south.ids["Radko Vescar"]}
    data = north.send(north.wall("One card", {"people": {"cards": {north.ids["Radko Vescar"]: {"x": 0, "y": 0}}}}), keep={"births": False})
    plan = south.plan(data, matches=matches)
    answer = south.bring(data, plan, matches=matches, choices={line(plan, "was born")["id"]: "theirs"})
    south.case.update_entity(south.ids["Radko Vescar"], {"attrs": {"born": "1980"}})
    back = south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert back["kept"] == 1 and south.case.get_entity(south.ids["Radko Vescar"])["attrs"]["born"] == "1980"


def test_an_undo_deletes_nothing_a_file_did_not_bring(south):
    ours = south.add("person", "Ilse Corvane")
    south.post("walls/bring/undo", {"receipt": {"made": [ours, "e_nowhere"]}})
    assert south.case.get_entity(ours) is not None


# -- a pasted list -----------------------------------------------------------------------


def _list(lines: list[tuple[str, str, int | None]], **more) -> bytes:
    """A list as the browser hands it over: each line's kind, name and the line it stands under."""
    return json.dumps({"format": "azimut-list", "lines": [{"type": type_, "label": label, "under": under, "attrs": {}} for type_, label, under in lines], **more}).encode()


UNITS = [("organization", "41st Brigade", None), ("organization", "1st Battalion", 0), ("organization", "A Company", 1),
         ("organization", "2nd Battalion", 0), ("organization", "A Company", 3)]


def test_a_pasted_list_is_compared_like_a_table(south):
    south.add("organization", "41 Bde", echelon="Brigade")
    plan = south.plan(_list(UNITS), "Pasted list")
    assert (plan["format"], plan["title"], plan["view"], plan["table"]) == ("list", "41st Brigade, pasted list", "orbat", None)
    # "41 Bde" is known, and each battalion has its own A Company
    assert line(plan, "41st Brigade", kind="thing")["ours"]["label"] == "41 Bde"
    assert sorted(one["title"] for one in plan["lines"] if one["kind"] == "fact") == [
        "1st Battalion is part of 41 Bde", "2nd Battalion is part of 41 Bde", "A Company is part of 1st Battalion", "A Company is part of 2nd Battalion"]
    answer = south.bring(_list(UNITS), plan, "Pasted list")
    assert south.labels()["organization"] == ["1st Battalion", "2nd Battalion", "41 Bde", "A Company", "A Company"]
    assert answer["layout"]["roots"] == [south.ids["41 Bde"]] and not answer["layout"]["place"]
    assert set(states(south.plan(_list(UNITS), "Pasted list"))) == {"same"}
    south.post("walls/bring/undo", {"receipt": answer["receipt"]})
    assert south.labels() == {"organization": ["41 Bde"]}


def test_what_stands_under_a_unit_belongs_to_it(south):
    mixed = [("organization", "Kessar Group", None), ("person", "Oona Velt", 0), ("person", "Ilen Corin", 1), ("phone", "+44 20 7946 0958", 1), ("place", "The quay", None)]
    plan = south.plan(_list(mixed), "Pasted list")
    assert plan["title"] == "Pasted list" and plan["view"] == "people"
    assert sorted(one["title"] for one in plan["lines"] if one["kind"] == "fact") == ["Ilen Corin is a member of Kessar Group", "Oona Velt is a member of Kessar Group"]
    assert plan["left"] == [{"what": "indents that say no tie", "count": 1}]
    layout = south.bring(_list(mixed), plan, "Pasted list")["layout"]
    assert len(layout["place"]) == 5


def test_somebody_under_somebody_is_their_child_on_a_family_only(south):
    people = [("person", "Ilse Corvane", None), ("person", "Oona Velt", 0), ("person", "Tilda Velt", 1), ("person", "Mila Dorn", None)]
    plan = south.plan(_list(people), "Pasted list")
    assert plan["view"] == "people" and not [one for one in plan["lines"] if one["kind"] == "fact"]
    plan = south.plan(_list(people, family=True), "Pasted list")
    assert plan["view"] == "family"
    assert sorted(one["title"] for one in plan["lines"] if one["kind"] == "fact") == ["Ilse Corvane is a parent of Oona Velt", "Oona Velt is a parent of Tilda Velt"]
    layout = south.bring(_list(people, family=True), plan, "Pasted list")["layout"]
    assert len(layout["family"]) == 1 and len(layout["place"]) == 4


@pytest.mark.parametrize("data", [b'{"format": "azimut-list"}', b'{"format": "azimut-list", "lines": {}}', b'{"format": "azimut-list", "lines": [',
                                  b'{"format":"azimut-list","lines":[' + b"[" * 100_000])
def test_a_list_that_is_none_says_so(south, data):
    answer = south.client.post(f"/api/cases/{south.id}/walls/bring/plan", files={"file": ("a", data)})
    assert answer.status_code == 422 and answer.json()["detail"].startswith("this list")


def test_a_line_that_is_nothing_loses_no_other(south):
    lines = [7, {"type": "organization", "label": "41st Brigade", "under": True}, {"type": "claim", "label": "No", "under": 1},
             {"type": "organization", "label": "3rd Battalion", "under": 2, "attrs": {"echelon": "Battalion", "notes": 4, "path": "/etc"}},
             {"type": "organization", "label": "5th Battalion", "under": 9}, {"type": "organization", "label": "6th Battalion", "under": -1}]
    plan = south.plan(json.dumps({"format": "azimut-list", "lines": lines}).encode(), "Pasted list")
    # under a line that could not be one, it goes under the next one up
    assert [one["title"] for one in plan["lines"] if one["kind"] == "fact"] == ["3rd Battalion is part of 41st Brigade"]
    assert len([one for one in plan["lines"] if one["kind"] == "thing"]) == 4


def test_a_landing_that_fails_leaves_the_case_as_it_was(north, south, monkeypatch):
    from azimut.engine import wallexchange_land

    data = north.send(north.name)
    plan = south.plan(data)
    monkeypatch.setattr(wallexchange_land._Landing, "disputes", lambda self: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        south.bring(data, plan)
    assert south.labels() == {}


# -- how long it takes -------------------------------------------------------------------


def test_a_large_file_is_compared_in_few_readings(south, monkeypatch):
    """A few reads over all of it, never some per thing: the count does not follow the size."""
    def reads(count: int) -> int:
        parcel = Parcel("wall", title="Front")
        for n in range(count):
            parcel.add_thing(f"u{n}", "organization", f"{n + 1}th Battalion", {"echelon": "Battalion"})
            if n:
                parcel.add_statement("part-of", f"u{n}", f"u{n // 6}", when="2026-03-14")
        case, asked = south.case, []
        real = type(case).links_touching
        monkeypatch.setattr(type(case), "links_touching", lambda self, *args, **more: asked.append(1) or real(self, *args, **more))
        compare.plan(case, parcel, {})
        return len(asked)

    for n in range(40):
        south.case.add_entity("organization", f"{n + 1}th Battalion", {"echelon": "Battalion"}, by="user")
    assert reads(10) == reads(40)


def test_a_source_the_case_has_is_the_one_cited_and_looked_for_once(south, monkeypatch):
    ours = {south.add("bookmark", "The parade", url="https://example.org/parade"), south.add("publication", "Annual report")}
    parcel = Parcel("wall", title="Front")
    parcel.add_source("page", "The parade, filmed", url="https://example.org/parade")
    parcel.add_source("report", "Annual report", by="Staff")
    for n in range(30):
        parcel.add_source(f"s{n}", f"Post {n}", url=f"https://example.org/{n}")
        parcel.add_thing(f"u{n}", "organization", f"{n + 1}th Battalion")
        if n:
            parcel.add_statement("part-of", f"u{n}", "u0", when="2026-03-14", cites=["page", "report", f"s{n}"])
    case, asked = south.case, []
    for name in ("labels_of_type", "find_entity"):
        real = getattr(type(case), name)
        monkeypatch.setattr(type(case), name, lambda self, *args, _name=name, _real=real, **more: asked.append(_name) or _real(self, *args, **more))
    held = compare.plan(case, parcel, {})
    asked.clear()
    land(case, parcel, matches={}, choices={}, digest=held.digest, sha="0" * 64, year="2026")
    assert len(asked) < 10  # not once per page: thirty of them
    assert ours <= {link["to"] for link in case.snapshot()["links"] if link["type"] == "cites"}
    assert len(case.labels_of_type("bookmark")) == 30  # 29 cited pages came, beside the one it had
