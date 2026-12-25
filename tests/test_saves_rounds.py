"""Two people and more at work on one case, round after round (`engine/saves/joining.py`).

The scenarios of `test_saves_joining.py` say what each rule does. Here nobody chose what happens: random
work on two copies, random answers, and what must hold whatever came of it.
"""

from __future__ import annotations

import os
import random

import pytest

from azimut.engine.saves import joining

import analysts
from analysts import alike, second
from hands import Hands, bring_together, ticking, whole

#: More of them, or others, are run by hand: AZIMUT_SEEDS=40-90 pytest tests/test_saves_rounds.py -k whatever
SEEDS = os.environ.get("AZIMUT_SEEDS", "1-4")


@pytest.fixture(autouse=True)
def on_two_computers(monkeypatch):
    analysts.apart(monkeypatch)
    ticking(monkeypatch)


def seeds() -> range:
    first, _, last = SEEDS.partition("-")
    return range(int(first), int(last or first) + 1)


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
