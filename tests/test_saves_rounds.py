"""Two people and more at work on one case, round after round (`engine/saves/joining.py`).

The scenarios of `test_saves_joining.py` say what each rule does. Here nobody chose what happens: random
work on two copies, random answers, and what must hold whatever came of it.
"""

from __future__ import annotations

import hashlib
import os
import random
from typing import Any

import pytest

from azimut import layout
from azimut.engine import links as link_engine
from azimut.engine.saves import comparing, joining, link, saving, scan
from azimut.engine.saves.sides import Blobs, Held, Side, main_of, read
from azimut.workspace import Case

import analysts
from analysts import Analyst, alike, second, sound
from hands import Hands

#: More of them, or others, are run by hand: AZIMUT_SEEDS=40-90 pytest tests/test_saves_rounds.py -k seed
SEEDS = os.environ.get("AZIMUT_SEEDS", "1-4")


@pytest.fixture(autouse=True)
def on_two_computers(monkeypatch):
    analysts.apart(monkeypatch)


def seeds() -> range:
    first, _, last = SEEDS.partition("-")
    return range(int(first), int(last or first) + 1)


def held(case: Case, blobs: Blobs) -> Side:
    """The case as it is now, as a joining reads it."""
    found = scan.files(case)
    for one in found.values():
        blobs.at(one.sha256, one.source)
    return read(case.db_path, {path: Held(one.sha256, one.size) for path, one in found.items()}
                | {scan.MANIFEST: blobs.put(scan.manifest(case))}, blobs)  # fmt: skip


def in_step(who: Analyst) -> bool:
    """Save what is due, if anything is."""
    who.rests()
    due = saving.unsaved(who.case, link.read(who.case))
    if due or len(link.read(who.case).parents) > 1:
        who.save()
        return True
    return False


def whole(case: Case) -> None:
    """Sound, and every file a thing stands for is there and is the one it says."""
    sound(case)
    side = held(case, Blobs())
    for ident, row in side.entities.items():
        main = main_of(row)
        if not main:
            continue
        path = case.tool_root / main
        assert path.is_file(), (row["type"], row["label"], main)
        if row["type"] == "media":
            assert hashlib.sha256(path.read_bytes()).hexdigest() == row["attrs"]["sha256"], main
            assert (case.tool_root / layout.sidecar_rel(main)).is_file(), main


def gone(ident: str, now: Side) -> bool:
    seen = set()
    while ident in now.redirects and ident not in seen:
        seen.add(ident)
        ident = now.redirects[ident]["survivor_id"]
    return ident not in now.entities


def nothing_lost(start: Side, mine: Side, theirs: Side, now: Side, seed: Any) -> None:
    """Whatever is not there any more was taken away by somebody."""
    both = {**mine.entities, **theirs.entities}
    for ident, row in both.items():
        removed = ident in start.entities and not (ident in mine.entities and ident in theirs.entities)
        assert removed or not gone(ident, now), (seed, row["type"], row["label"], ident)

    def stands(ident: str) -> str:
        while ident in now.redirects:
            ident = now.redirects[ident]["survivor_id"]
        return ident

    ties = {(one["from_id"], one["to_id"], one["type"]) for one in now.links.values()}
    for ident, tie in {**mine.links, **theirs.links}.items():
        if ident in now.links or (ident in start.links and not (ident in mine.links and ident in theirs.links)):
            continue
        ends = (stands(tie["from_id"]), stands(tie["to_id"]))
        assert (
            (*ends, tie["type"]) in ties or (*ends[::-1], tie["type"]) in ties
            or ends[0] == ends[1] or any(end not in now.entities for end in ends)
            or tie["type"] in link_engine.CYCLE_TYPES
        ), (seed, tie)  # fmt: skip


def same_both_ways(start: Side, mine: Side, theirs: Side, blobs: Blobs, seed: Any) -> None:
    """Who presses does not change what comes of it, when nobody has anything to choose."""
    one = comparing.join(start, mine, theirs, blobs, later=comparing.THEIRS, who="", me="")
    other = comparing.join(start, theirs, mine, blobs, later=comparing.MINE, who="", me="")
    assert bool(one.choices) == bool(other.choices), seed
    if one.choices or one.renamed or other.renamed:
        return
    for name in ("entities", "links", "images", "pins", "views", "settings", "redirects"):
        assert getattr(one.side, name) == getattr(other.side, name), (seed, name)
    assert sorted(one.side.folders) == sorted(other.side.folders), seed
    assert one.side.files() == other.side.files(), seed


def bring_together(one: Analyst, two: Analyst, rng: random.Random, seed: Any) -> int:
    """One puts both together, the other gets it. How many questions there were."""
    blobs = Blobs()
    saved = in_step(one), in_step(two)
    mine, theirs = held(one.case, blobs), held(two.case, blobs)
    asked = 0
    if saved[1]:
        seen = one.look()
        asked = len(seen["choices"])
        answers = {choice["id"]: rng.choice(choice["options"]) for choice in seen["choices"]}
        shelf = joining._Shelf(one.case)
        start = shelf.start(shelf.prepared()["recipe"], blobs)
        same_both_ways(start, mine, theirs, blobs, seed)
        joining.apply(one.case, analysts.run(), seen["plan"], answers)
        one.rests()
        whole(one.case)
        nothing_lost(start, mine, theirs, held(one.case, blobs), seed)
        in_step(one)
    if link.read(one.case).base != link.read(two.case).base:
        two.get()
    whole(two.case)
    alike(one.case, two.case)
    for who in (one, two):
        assert not saving.unsaved(who.case, link.read(who.case)), seed
    return asked


@pytest.mark.parametrize("seed", seeds())
def test_whatever_two_people_do_nothing_is_lost(client, tmp_path, seed):
    rng = random.Random(seed)
    place = analysts.drive(tmp_path)
    one = analysts.small_case(client, place)
    two = second(client, place, one, "Heron")
    said: list[str] = []
    try:
        for turn in range(3):
            for who in (one, two):
                said += Hands(who, rng).work(rng.randint(4, 24))
            asked = bring_together(one, two, rng, (seed, turn))
            said.append(f"-- together, {asked} asked")
            one, two = two, one
    finally:
        print("\n".join(said))


# -- more than two, and more than once ----------------------------------------------------------------


@pytest.fixture()
def three(client, tmp_path):
    place = analysts.drive(tmp_path)
    one = analysts.small_case(client, place)
    return one, second(client, place, one, "Heron"), second(client, place, one, "Plover")


def test_three_people_end_with_one_case(three):
    one, two, last = three
    made = {}
    for who in three:
        made[who.name] = who.note(who.name, f"By {who.name}.\n")
        who.upload("photo.png", analysts.fullcase._png((30 + len(who.name), 30)))
        who.edit(one.quay, attrs={"notes" if who is one else "country": who.name[:2].lower()})
        who.write(one.note_, who.text(one.note_) + f"\nSigned, {who.name}.\n")
        who.save()
    last.edit(one.ship, label="Marguerite")
    last.drop(one.harbour_id)
    last.save()

    # two brings in what the two others saved, one after the other, and each says whose it is
    two.edit(one.ship, attrs={"notes": "blue hull"})
    two.save()
    named = set()
    for _ in range(2):
        seen = two.look()
        assert [choice["name"] for choice in seen["choices"]] == (["Quay"] if seen["by"] == "Plover" else [])
        joining.apply(two.case, analysts.run(), seen["plan"], {one["id"]: "mine" for one in seen["choices"]})
        named.add(seen["by"])
        whole(two.case)
        two.save()
    assert named == {"Kestrel", "Plover"}
    assert "Harbour" not in two.named("proof") and two.named("note") == ["Heron", "Kestrel", "Plover", "Witness"]
    assert len(two.named("media")) == 4
    assert all(f"Signed, {who.name}." in two.text(one.note_) for who in three)
    quay, ship = two.entity(one.quay)["attrs"], two.entity(one.ship)
    assert (quay["notes"], quay["country"]) == ("ke", "he") and (ship["label"], ship["attrs"]["notes"]) == (
        "Marguerite", "blue hull")  # fmt: skip

    # both others did nothing since, so it all comes in at one press
    for who in (one, last):
        assert who.get()["applied"]
        whole(who.case)
        alike(two.case, who.case)


@pytest.mark.parametrize("agreed", [True, False])
def test_each_brings_in_the_other_at_once(three, agreed):
    """Two joinings of the same two saves, then those two joined: what was answered alike is not
    asked again, and what was not is asked once."""
    one, two, _ = three
    one.edit(one.ship, label="Marigold II")
    one.note("Here", "One.\n")
    two.edit(one.ship, label="Marguerite")
    two.note("There", "Two.\n")
    one.save()
    two.save()
    here, there = one.look(), two.look()
    for who, seen, answer in ((one, here, "theirs"), (two, there, "mine" if agreed else "theirs")):
        assert [choice["name"] for choice in seen["choices"]] == [who.entity(one.ship)["label"]]
        joining.apply(who.case, analysts.run(), seen["plan"], {seen["choices"][0]["id"]: answer})
    one.edit(one.quay, label="North quay")
    two.edit(one.quay, attrs={"notes": "seen at dusk"})
    one.save()
    two.save()

    seen = two.look()
    assert [choice["name"] for choice in seen["choices"]] == ([] if agreed else [two.entity(one.ship)["label"]])
    assert seen["renamed"] == []
    joining.apply(two.case, analysts.run(), seen["plan"], {one["id"]: "mine" for one in seen["choices"]})
    whole(two.case)
    assert two.entity(one.ship)["label"] == ("Marguerite" if agreed else "Marigold II")
    quay = two.entity(one.quay)
    assert (quay["label"], quay["attrs"]["notes"]) == ("North quay", "seen at dusk")
    assert two.named("note") == ["Here", "There", "Witness"]
    two.save()
    one.get()
    alike(one.case, two.case)
