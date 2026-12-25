"""What a wall shows of its case (`engine/wallscene.py`): its people, units, ties, dated
statements and sources, read in one answer with no day applied."""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest
from PIL import Image

from azimut.engine import wallscene
from azimut.workspace import Case

FRONT = Path(__file__).resolve().parent.parent / "frontend" / "src" / "lib" / "wall"


def _png(color=(200, 210, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (120, 80), color).save(buf, "PNG")
    return buf.getvalue()


class World:
    """A case built straight through its repository: what a tie or a claim is, not how it is typed."""

    def __init__(self, case: Case) -> None:
        self.case = case
        self.ids: dict[str, str] = {}

    def add(self, type_: str, *names: str, status: str = "confirmed", **attrs) -> list[str]:
        out = []
        for name in names:
            made = self.case.add_entity(type_, name, dict(attrs), by="user", status=status)
            self.ids[name] = made["id"]
            out.append(made["id"])
        return out

    def tie(self, start: str, verb: str, end: str, *, confidence=None, nature=None, status="confirmed") -> str:
        link = self.case.add_link(self.ids[start], self.ids[end], verb, by="user", status=status)
        patch = {key: value for key, value in (("confidence", confidence), ("nature", nature)) if value is not None}
        if patch:
            self.case.update_link(link["id"], patch)
        return link["id"]

    def say(self, name: str, states: str, about: str, *, joins=None, at=None, cites=(), against=(), status="confirmed", **attrs) -> str:
        claim = self.case.add_entity("claim", name, {"states": states, **attrs}, by="user", status=status)["id"]
        self.ids[name] = claim
        for verb, ends in (("about", [about]), ("joins", [joins]), ("at", [at]), ("cites", cites), ("contradicts", against)):
            for end in ends:
                if end:
                    self.case.add_link(claim, self.ids[end], verb, by="user")
        return claim

    def scene(self, members=(), roots=(), family=(), **more):
        return wallscene.scene(self.case, *([self.ids[name] for name in names] for names in (members, roots, family)), **more)

    def names(self, scene) -> set[str]:
        return {row["label"] for row in scene["entities"].values()}


@pytest.fixture
def world(client):
    return World(Case.open(client.post("/api/cases", json={"name": "Orsenia"}).json()["id"]))


# -- people ------------------------------------------------------------------------------


def test_the_cards_come_with_the_ties_between_them_and_a_count_of_the_rest(world):
    world.add("person", "Radko", "Oren", "Mila", "Ivo")
    world.add("vehicle", "Red van", plate="OR 12")
    world.tie("Radko", "associated-with", "Oren", confidence=2, nature="cousins")
    world.tie("Radko", "owns", "Red van")
    world.tie("Radko", "associated-with", "Mila")
    world.tie("Radko", "associated-with", "Ivo", confidence=-1)  # ruled out: nothing more to see
    scene = world.scene(members=["Radko", "Oren", "Red van"])
    assert world.names(scene) == {"Radko", "Oren", "Red van"}
    assert [(row["type"], row["confidence"], row["nature"]) for row in scene["links"]] == [("associated-with", 2, "cousins"), ("owns", None, None)]
    assert scene["outside"] == {world.ids["Radko"]: 1}
    van = scene["entities"][world.ids["Red van"]]
    assert (van["type"], van["attrs"]["plate"], van["status"], van["by"], van["point"], van["proofs"]) == ("vehicle", "OR 12", "confirmed", "user", None, 0)
    assert scene["truncated"] is False


def test_how_a_file_was_made_is_not_a_tie(world):
    world.add("media", "clip", path="media/clip.mp4")
    world.add("media", "frame", path="media/frame.png")
    world.tie("frame", "derived-from", "clip")
    world.tie("frame", "same-image-as", "clip")
    scene = world.scene(members=["clip", "frame"])
    assert scene["links"] == [] and scene["outside"] == {}


def test_an_entity_that_is_gone_or_was_merged_never_breaks_a_wall(client, world):
    radko, vescar, oren = world.add("person", "Radko", "R. Vescar", "Oren")
    world.tie("R. Vescar", "associated-with", "Oren")
    assert client.post(f"/api/cases/{world.case.id}/entities/{radko}/merge", json={"other": vescar}).status_code == 200
    world.case.remove_entity(oren)
    scene = wallscene.scene(world.case, [vescar, oren, "e_never"], ["e_never"], [vescar])
    assert list(scene["entities"]) == [radko]
    assert scene["moved"] == {vescar: radko}


# -- the order of battle -----------------------------------------------------------------


def test_a_force_brings_its_units_at_any_date_and_what_they_need_to_be_drawn(world):
    world.add("organization", "Army", "12th", "41st", "3rd bn", "5th bn", "Depot", "Other army")
    world.add("person", "Radko", "Falk", "Sorin")
    world.add("place", "Sarne", lat=49.2, lon=31.4)
    world.add("equipment-type", "T-72B3")
    world.tie("12th", "part-of", "Army")
    world.tie("41st", "part-of", "Army")
    world.tie("3rd bn", "part-of", "12th")
    world.tie("Radko", "leads", "41st")
    world.tie("Sorin", "member-of", "3rd bn")
    world.tie("Depot", "part-of", "Army", confidence=-1)  # ruled out: not one of its units
    world.say("moved", "part-of", "5th bn", joins="41st", when="2026-03-14")
    world.say("came from", "part-of", "5th bn", joins="Other army", when="2025-01-01/2026-03-13")
    world.say("based", "based-at", "3rd bn", at="Sarne", when="2026-02")
    world.say("lost two", "equipped-with", "12th", joins="T-72B3", count=2, condition="destroyed", when="2026-04-02")
    world.say("no leader", "led-by", "41st", when="2026-06-06")
    world.say("Falk took over", "led-by", "41st", joins="Falk", when="2026-07-01")
    scene = world.scene(roots=["Army"])
    # the unit it came from is there to say so, its own tree is not
    assert world.names(scene) == {"Army", "12th", "41st", "3rd bn", "5th bn", "Other army", "Radko", "Falk", "Sorin", "Sarne", "T-72B3"}
    said = {row["label"]: row for row in scene["statements"]}
    assert set(said) == {"moved", "came from", "based", "lost two", "no leader", "Falk took over"}
    assert (said["moved"]["about"], said["moved"]["joins"], said["moved"]["at"]) == (world.ids["5th bn"], world.ids["41st"], None)
    assert said["based"]["at"] == world.ids["Sarne"] and said["based"]["joins"] is None
    assert said["based"]["when"] == {"raw": "2026-02", "start": "2026-02-01", "end": None, "approx": True}
    assert (said["lost two"]["count"], said["lost two"]["condition"]) == (2, "destroyed")
    # a missing other end is an answer, kept as one
    assert said["no leader"]["joins"] is None and said["no leader"]["states"] == "led-by"
    assert scene["entities"][world.ids["Sarne"]]["point"] == {"lat": 49.2, "lon": 31.4}


def test_a_statement_says_its_words_and_a_sighting_keeps_its_hour(world):
    world.add("organization", "Army", "12th")
    world.add("person", "Radko")
    world.add("place", "Sarne", "Quay", lat=49.2, lon=31.4)
    world.tie("12th", "part-of", "Army")
    world.tie("Radko", "leads", "12th", nature="acting")
    world.say("left", "part-of", "12th", joins="Army", when="2026-05", ends=True)
    world.say("filmed", "seen-at", "12th", at="Quay", when="2026-03-14T14:05:00", when_zone="Europe/Kyiv")
    world.say("home", "based-at", "Radko", at="Sarne", value="home")
    scene = world.scene(roots=["Army"])
    assert world.names(scene) == {"Army", "12th", "Radko", "Quay"}  # where a unit was seen comes with it
    assert [row["nature"] for row in scene["links"] if row["type"] == "leads"] == ["acting"]
    said = {row["label"]: row for row in world.scene(members=["Radko", "Sarne"], roots=["Army"])["statements"]}
    # the day a tie stopped, with nothing said of when it began
    assert said["left"]["when"] == {"raw": "2026-05", "start": None, "end": "2026-05-31", "approx": True}
    assert said["filmed"]["when"] == {"raw": "2026-03-14T14:05:00", "start": "2026-03-14", "end": None, "approx": False}
    # the clock an hour was stated on, which an Undo gives back with it
    assert (said["filmed"]["when_zone"], said["left"]["when_zone"]) == ("Europe/Kyiv", None)
    assert (said["filmed"]["states"], said["filmed"]["at"]) == ("seen-at", world.ids["Quay"])
    assert (said["home"]["value"], said["left"]["value"]) == ("home", None)


def test_a_loop_in_the_chain_of_command_ends(world):
    world.add("organization", "A", "B", "C")
    world.tie("A", "part-of", "B")
    world.tie("B", "part-of", "C")
    world.say("odd", "part-of", "C", joins="A", when="2026-01-01")
    assert world.names(world.scene(roots=["A"])) == {"A", "B", "C"}


def test_what_a_program_proposed_is_drawn_as_such(world):
    world.add("organization", "Army", "12th")
    world.add("organization", "7th", status="suggested")
    world.tie("12th", "part-of", "Army")
    world.tie("7th", "part-of", "Army", status="suggested")
    scene = world.scene(roots=["Army"])
    assert scene["entities"][world.ids["7th"]]["status"] == "suggested"
    assert {(row["from"], row["status"]) for row in scene["links"]} == {
        (world.ids["12th"], "confirmed"), (world.ids["7th"], "suggested")}


# -- families ----------------------------------------------------------------------------


def test_a_family_is_everyone_reached_by_a_parent_or_a_partner(world):
    world.add("person", "Ana", "Bor", "Cila", "Dan", "Eva", "Friend")
    world.tie("Ana", "parent-of", "Bor")
    world.tie("Bor", "partner-of", "Cila", nature="married")
    world.tie("Cila", "parent-of", "Dan")
    world.tie("Dan", "associated-with", "Friend")
    world.say("met", "partner-of", "Eva", joins="Dan", when="2026-01-01")
    for start in ("Ana", "Eva"):
        assert world.names(world.scene(family=[start])) == {"Ana", "Bor", "Cila", "Dan", "Eva"}
    assert world.scene(family=["Ana"])["outside"] == {world.ids["Dan"]: 1}


def test_a_brother_known_by_the_words_of_a_tie_is_family_too(world):
    world.add("person", "Ana", "Bor", "Cila", "Dan", "Eva")
    world.tie("Ana", "associated-with", "Bor", nature="sister of")
    world.say("said", "associated-with", "Cila", joins="Bor", value="half-brother of")
    world.tie("Ana", "associated-with", "Dan", nature="brother-in-law of")
    world.tie("Ana", "associated-with", "Eva", nature="brother of", confidence=-1)
    for start in ("Ana", "Cila"):
        assert world.names(world.scene(family=[start])) == {"Ana", "Bor", "Cila"}
    assert wallscene.sizes(world.case, {"kin": {"units": [], "family": [world.ids["Ana"]]}})["kin"]["family"] == 3


def test_a_brother_is_told_by_the_same_words_as_in_the_browser():
    source = (FRONT / "familyTree.js").read_text(encoding="utf-8")
    listed = re.search(r"const SIBLINGS = new Set\(`(.*?)`", source, re.S)
    marriage = re.search(r"const BY_MARRIAGE = /(.*?)/;", source)
    assert listed and set(map(wallscene.fold, listed.group(1).split())) == wallscene.SIBLINGS
    assert marriage and marriage.group(1) == wallscene._BY_MARRIAGE.pattern
    for words in ("brother of", "Half-sister of", "frère de", "sœur", "hermana de", "брат", "شقيقة", "twin of"):
        assert wallscene.sibling_words(words), words
    for words in ("brother-in-law of", "beau-frère de", "сводный брат", "cousin of", "accountant", "", None):
        assert not wallscene.sibling_words(words), words


def test_a_parent_stated_by_a_source_is_family_too(world):
    world.add("person", "Ana", "Bor", "Cila")
    world.say("mother", "parent-of", "Ana", joins="Bor")
    world.say("child", "parent-of", "Bor", joins="Cila", when="2001")
    for start in ("Ana", "Cila"):
        assert world.names(world.scene(family=[start])) == {"Ana", "Bor", "Cila"}


# -- sources, pictures, proofs -----------------------------------------------------------


def test_a_statement_carries_its_sources_and_what_it_contradicts(world):
    world.add("organization", "12th", "41st", "3rd bn")
    world.add("bookmark", "Post", url="https://example.org/1", author="@witness", published_at="2026-03-15", reliability="B")
    world.add("proof", "Bridge proof", when="2026-03-14")
    world.say("under 41st", "part-of", "3rd bn", joins="41st", cites=["Post", "Bridge proof"], confidence="probable", method="patches", verbatim="«…»")
    world.say("under 12th", "part-of", "3rd bn", joins="12th", against=["under 41st"], confidence="possible")
    world.say("elsewhere", "part-of", "12th", joins="41st")
    scene = world.scene(members=["3rd bn", "12th", "41st"])
    said = {row["label"]: row for row in scene["statements"]}
    first, second = said["under 41st"], said["under 12th"]
    assert first["cites"] == [world.ids["Post"], world.ids["Bridge proof"]]
    assert (first["confidence"], first["method"], first["verbatim"]) == ("probable", "patches", "«…»")
    assert second["contradicts"] == [world.ids["under 41st"]] and first["contradicts"] == []
    post = scene["sources"][world.ids["Post"]]
    assert (post["type"], post["by"], post["at"], post["reliability"], post["url"]) == ("bookmark", "@witness", "2026-03-15", "B", "https://example.org/1")
    # the proof a statement cites counts for both units it speaks of
    assert [scene["entities"][world.ids[name]]["proofs"] for name in ("3rd bn", "41st", "12th")] == [1, 1, 0]


def test_a_source_that_cites_a_claim_left_out_of_the_answer_is_not_sent(world):
    world.add("organization", "12th", "41st")
    world.add("bookmark", "Post")
    world.say("under 41st", "part-of", "12th", joins="41st", cites=["Post"])
    scene = world.scene(members=["12th"])
    assert scene["statements"] == [] and scene["sources"] == {}
    assert scene["outside"] == {world.ids["12th"]: 1}


def test_a_proof_tied_to_a_unit_counts_once_however_it_is_tied(world):
    world.add("organization", "12th")
    world.add("proof", "Bridge proof", "Second proof")
    world.tie("Bridge proof", "mentions", "12th")
    world.say("seen", "named", "12th", value="Guards", cites=["Bridge proof", "Second proof"])
    scene = world.scene(members=["12th"])
    assert scene["entities"][world.ids["12th"]]["proofs"] == 2
    assert scene["statements"][0]["value"] == "Guards"


def test_pictures_are_the_small_ones(client, world, monkeypatch):
    owner = world.case.id
    radko, bare = world.add("person", "Radko", "Bare")
    client.post(f"/api/cases/{owner}/entities/{radko}/images/upload", files={"file": ("p.png", _png(), "image/png")})
    uploaded = client.post(f"/api/cases/{owner}/media/upload", files={"file": ("a.png", _png((10, 200, 10)), "image/png")}).json()
    photo = uploaded["entity"]["id"]
    scene = wallscene.scene(world.case, [radko, bare, photo])
    assert scene["entities"][radko]["picture"].startswith(".data/entity-images/.thumbs/")
    assert scene["entities"][bare]["picture"] is None
    picture = scene["entities"][photo]["picture"]
    assert picture is None or picture.startswith("media/.thumbs/")
    # a crest taken from the library is the file itself: its preview has a black ground
    client.post(f"/api/cases/{owner}/entities/{bare}/images", json={"media_ids": [photo]})
    assert wallscene.scene(world.case, [bare])["entities"][bare]["picture"] == uploaded["item"]["path"]
    # not a heavy one, which its preview stands for
    monkeypatch.setattr(wallscene, "_CREST_BYTES", 10)
    assert wallscene.scene(world.case, [bare])["entities"][bare]["picture"].startswith("media/.thumbs/")


# -- what the case says of the cards with things that have none ------------------------------


def beyond(scene) -> tuple[set[str], set[str], set[str]]:
    """What is off the wall, by name; the ties by their verb and ends; the statements by their label."""
    far = scene["beyond"]
    names = {ident: row["label"] for ident, row in {**far["entities"], **scene["entities"]}.items()}
    return ({row["label"] for row in far["entities"].values()}, {f"{names.get(row['from'], '?')} {row['type']} {names.get(row['to'], '?')}" for row in far["links"]},
            {row["label"] for row in far["statements"]})


def test_what_is_said_of_a_card_with_things_that_have_none_is_told_apart(world):
    world.add("organization", "12th", "41st", "3rd bn")
    world.add("person", "Radko", "Oren", "Somebody proposed", "Nobody's")
    world.add("place", "Sarne", "Kiln", lat=49.2, lon=31.4)
    world.add("bookmark", "Post", "Other post", author="@witness")
    world.tie("Radko", "leads", "12th")
    world.tie("12th", "part-of", "41st")
    world.tie("Oren", "associated-with", "Nobody's")  # two steps out: not read
    world.say("Oren took over", "led-by", "12th", joins="Oren", when="2026-03-01", cites=["Post"])
    world.say("based", "based-at", "12th", at="Sarne", when="2026-01-01")
    world.say("seen", "seen-at", "Radko", at="Kiln", when="2026-03-02", cites=["Other post"])
    world.say("a guess", "led-by", "12th", joins="Somebody proposed", status="suggested")
    scene = world.scene(members=["12th", "Radko"])
    assert world.names(scene) == {"12th", "Radko"} and scene["statements"] == [] and scene["sources"] == {}
    names, ties, said = beyond(scene)
    assert names == {"Oren", "41st", "Sarne", "Kiln", "Somebody proposed"}
    assert ties == {"12th part-of 41st"}
    assert said == {"Oren took over", "based", "seen", "a guess"}
    assert {row["label"] for row in scene["beyond"]["sources"].values()} == {"Post", "Other post"}
    # nothing is counted on what is not a card, and its place on the map is known: two sightings are compared on it
    far = {row["label"]: row for row in scene["beyond"]["entities"].values()}
    assert far["Oren"]["proofs"] is None and far["Kiln"]["point"] == {"lat": 49.2, "lon": 31.4}
    # what the wall draws is what it was, and says how many things it does not show
    assert scene["outside"] == {world.ids["12th"]: 3, world.ids["Radko"]: 1}


def test_what_is_off_the_wall_is_told_in_its_turn_among_what_is_on_it(world):
    """Of two answers as good, the last filed is read: `after` says how many of the wall's come first."""
    world.add("organization", "12th", "41st", "7th")
    world.add("person", "Radko", "Oren", "Mila")
    world.say("one", "led-by", "12th", joins="Oren")
    world.say("two", "led-by", "12th", joins="Radko")
    world.say("three", "led-by", "12th", joins="Mila")
    world.tie("12th", "part-of", "41st")
    world.tie("12th", "part-of", "7th")
    scene = world.scene(members=["12th", "Radko", "7th"])
    assert [row["label"] for row in scene["statements"]] == ["two"]
    # filed within one second, they are in the order of their ids: the one all three are read in
    whole = world.scene(members=["12th", "Radko", "Oren", "Mila", "7th", "41st"])
    order = [row["label"] for row in whole["statements"]]
    assert [(row["label"], row["after"]) for row in scene["beyond"]["statements"]] == [
        (label, int(order.index(label) > order.index("two"))) for label in order if label != "two"]
    ties = [row["to"] for row in whole["links"]]
    assert [row["after"] for row in scene["beyond"]["links"]] == [ties.index(world.ids["41st"])]


def test_a_statement_of_the_wall_that_denies_one_off_it_says_so_there(world):
    world.add("organization", "12th", "41st", "7th", "3rd bn")
    world.say("under 7th", "part-of", "3rd bn", joins="7th")
    world.say("under 41st", "part-of", "3rd bn", joins="41st", against=["under 7th"])
    scene = world.scene(members=["3rd bn", "41st"])
    (own,) = scene["statements"]
    assert own["contradicts"] == []  # the wall names nothing it does not hold
    again = {row["label"]: row for row in scene["beyond"]["statements"]}
    assert again["under 41st"]["contradicts"] == [world.ids["under 7th"]] and "after" not in again["under 41st"]
    # filed within one second, the two are in the order of their ids
    whole = [row["label"] for row in world.scene(members=["3rd bn", "41st", "7th"])["statements"]]
    assert again["under 7th"]["after"] == int(whole.index("under 7th") > whole.index("under 41st"))


def test_a_unit_off_the_wall_says_whether_what_the_wall_says_of_it_still_holds(world):
    world.add("organization", "7th", "41st", "12th")
    world.add("person", "Radko", "Oren")
    world.add("bookmark", "Post")
    world.say("Radko led it", "led-by", "7th", joins="Radko", when="2026-01-01")
    world.say("then Oren", "led-by", "7th", joins="Oren", when="2026-03-01", cites=["Post"])
    world.say("renamed", "named", "7th", value="7th Guards", when="2026-02-01")
    world.say("moved", "part-of", "7th", joins="12th", when="2026-03-01")  # nothing on the wall says what it is under
    scene = world.scene(members=["Radko"])
    names, _, said = beyond(scene)
    assert said == {"Radko led it", "then Oren", "renamed"}
    # somebody else leads it: who is not this wall's to name
    assert names == {"7th"} and scene["beyond"]["sources"] == {}


def test_who_else_is_at_a_place_is_asked_only_of_a_place_put_on_the_wall(world):
    world.add("organization", "Army", "12th", "Other")
    world.add("place", "Sarne")
    world.add("equipment-type", "T-72B3")
    world.tie("12th", "part-of", "Army")
    world.tie("12th", "based-at", "Sarne")
    world.tie("Other", "based-at", "Sarne")
    world.say("has", "equipped-with", "12th", joins="T-72B3", count=3)
    world.say("so has", "equipped-with", "Other", joins="T-72B3", count=3)
    assert beyond(world.scene(roots=["Army"])) == (set(), set(), set())
    assert beyond(world.scene(members=["Sarne"], roots=["Army"]))[0] == {"Other"}


@pytest.mark.parametrize("members", [(), ("The church",)])
def test_a_tie_is_on_the_wall_with_its_two_ends_wherever_it_happened(world, members):
    """A wedding names where it was, and a birth too: neither is a card the tie waits for."""
    world.add("person", "Radko", "Mila", "Ivo")
    world.add("place", "The church", "The ward")
    world.add("bookmark", "Register")
    world.say("wed", "partner-of", "Radko", joins="Mila", at="The church", value="married", when="1955-04-30", cites=["Register"])
    world.say("born", "parent-of", "Mila", joins="Ivo", at="The ward", when="1957-02-11")
    scene = world.scene(members=members, family=["Radko"])
    assert world.names(scene) == {"Radko", "Mila", "Ivo", *members}
    said = {row["label"]: row for row in scene["statements"]}
    assert set(said) == {"wed", "born"} and beyond(scene) == (set(), set(), set())
    # the place is still said, so that a statement written again keeps it
    assert (said["wed"]["joins"], said["wed"]["at"]) == (world.ids["Mila"], world.ids["The church"])
    assert {row["label"] for row in scene["sources"].values()} == {"Register"}
    # nor is anybody tied to it by that
    assert scene["outside"] == {} and [row["label"] for row in wallscene.around(world.case, world.ids["Radko"])["items"]] == ["Mila"]
    assert wallscene.around(world.case, world.ids["The church"])["items"] == []


def test_a_tie_waits_for_its_other_end_and_for_a_place_only_when_that_is_it(world):
    world.add("person", "Radko", "Mila")
    world.add("organization", "12th")
    world.add("place", "The church", "Sarne")
    world.say("wed", "partner-of", "Radko", joins="Mila", at="The church", when="1955-04-30")
    world.say("seen", "seen-at", "Radko", at="Sarne", when="1955-05-02")
    world.say("nobody leads it", "led-by", "12th", at="The church", when="1955-06-01")
    scene = world.scene(members=["Radko", "12th"])
    assert [row["label"] for row in scene["statements"]] == ["nobody leads it"]
    names, _, said = beyond(scene)
    assert said == {"wed", "seen"} and names == {"Mila", "Sarne"}
    assert scene["outside"] == {world.ids["Radko"]: 2}
    # a place on the wall does not bring in the couple that was married there
    assert beyond(world.scene(members=["The church"])) == (set(), set(), set())


def test_the_bound_is_one_for_what_is_on_the_wall_and_off_it(world):
    world.add("organization", "12th")
    world.add("person", *(f"soldier {n}" for n in range(6)), "Radko")
    for n in range(6):
        world.tie(f"soldier {n}", "member-of", "12th")
    world.tie("Radko", "leads", "12th")
    scene = world.scene(members=["12th"], limit=3)
    # who leads it before who serves in it, whichever was filed first
    assert scene["truncated"] is True and len(scene["beyond"]["entities"]) == 2 and "Radko" in beyond(scene)[0]
    assert world.scene(members=["12th"], limit=8)["truncated"] is False
    full = world.scene(members=["12th"], limit=1)
    assert full["truncated"] is True and full["beyond"]["entities"] == {} and full["beyond"]["links"] == []


# -- bounds, the list, one entity's own ties ----------------------------------------------


def test_a_wall_past_the_bound_says_so_and_keeps_the_units_before_the_people(world):
    world.add("organization", "Army", *(f"unit {n}" for n in range(6)))
    world.add("person", *(f"soldier {n}" for n in range(6)))
    for n in range(6):
        world.tie(f"unit {n}", "part-of", "Army")
        world.tie(f"soldier {n}", "member-of", f"unit {n}")
    scene = world.scene(roots=["Army"], limit=9)
    assert scene["truncated"] is True
    assert len(scene["entities"]) == 9
    assert {f"unit {n}" for n in range(6)} <= world.names(scene)
    assert world.scene(roots=["Army"])["truncated"] is False


def test_the_list_counts_each_wall_s_own_units(client, world):
    world.add("organization", "Army", "12th", "3rd bn", "Alone")
    world.add("person", "Ana", "Bor")
    world.tie("12th", "part-of", "Army")
    world.say("under 12th", "part-of", "3rd bn", joins="12th")
    world.tie("Ana", "parent-of", "Bor")
    for title, spec in (
        ("All", {"view": "orbat", "orbat": {"roots": [world.ids["Army"]], "loose": [world.ids["Alone"]]}}),
        ("Part", {"view": "orbat", "orbat": {"roots": [world.ids["12th"], "e_gone"]}}),
        ("Kin", {"view": "family", "family": {"roots": [world.ids["Bor"]]}}),
    ):
        assert client.post(f"/api/cases/{world.case.id}/walls", json={"title": title, "spec": spec}).status_code == 200
    rows = client.get(f"/api/cases/{world.case.id}/walls").json()
    assert {row["name"]: (row["units"], row["family"]) for row in rows} == {"All": (4, 0), "Part": (2, 0), "Kin": (0, 2)}


def test_a_reading_nobody_chose_the_start_of_starts_from_the_cards(client, world):
    world.add("organization", "12th", "3rd bn")
    world.add("person", "Ana", "Bor")
    world.tie("3rd bn", "part-of", "12th")
    world.tie("Ana", "parent-of", "Bor")
    cards = {world.ids[name]: {"x": 0, "y": 0} for name in ("12th", "Ana")}
    rows = {}
    for view in ("people", "orbat", "family"):
        made = client.post(f"/api/cases/{world.case.id}/walls", json={"title": view, "spec": {"view": view, "people": {"cards": cards}}})
        assert made.status_code == 200, made.text
    for row in client.get(f"/api/cases/{world.case.id}/walls").json():
        rows[row["name"]] = (row["cards"], row["units"], row["family"])
    assert rows == {"people": (2, 0, 0), "orbat": (2, 2, 0), "family": (2, 0, 2)}
    asked = re.search(r"export function sceneAsk.*?\n}", (FRONT / "spec.js").read_text(encoding="utf-8"), re.S)
    assert asked and "view !== 'orbat' ? forces : [...cards]" in asked[0] and "view !== 'family' ?" in asked[0]


def test_what_an_entity_is_tied_to_is_named_by_label(client, world):
    world.add("person", "Radko", "mila", "Oren", "Ivo")
    world.add("organization", "12th", "41st")
    world.tie("Radko", "associated-with", "mila")
    world.tie("Radko", "associated-with", "Oren", status="suggested")
    world.tie("Radko", "associated-with", "Ivo", confidence=-1)
    world.say("leads", "led-by", "41st", joins="Radko")
    world.say("not him", "led-by", "12th", joins="Radko", confidence="refuted")
    base = f"/api/cases/{world.case.id}/walls/around"
    found = client.get(f"{base}/{world.ids['Radko']}").json()
    assert [row["label"] for row in found["items"]] == ["41st", "mila"] and found["truncated"] is False
    assert world.scene(members=["Radko"])["outside"] == {world.ids["Radko"]: 2}
    assert set(found["items"][0]) == set(world.scene(members=["Radko"])["entities"][world.ids["Radko"]])
    assert wallscene.around(world.case, world.ids["Radko"], limit=1)["truncated"] is True
    assert client.get(f"{base}/e_never").status_code == 404


@pytest.mark.parametrize(("raw", "read"), [
    ("2026-03-14", ("2026-03-14", None, False)),
    ("2026-03-14~", ("2026-03-14", None, True)),
    ("2026-02/2026-04", ("2026-02-01", "2026-04-30", True)),
    ("2024/2024-02", ("2024-01-01", "2024-02-29", True)),
    ("2026-02-01/2026-03-13", ("2026-02-01", "2026-03-13", False)),
    ("2026-03-14T23:30:00+03:00", ("2026-03-14", None, False)),
    ("2026-03-14T23:30:00", ("2026-03-14", None, False)),
    ("soon", None),
    (None, None),
])
def test_a_stated_date_is_read_by_its_civil_days(raw, read):
    found = wallscene.when_of(raw)
    assert (found and (found["start"], found["end"], found["approx"])) == read


@pytest.mark.parametrize(("raw", "how", "read"), [
    ("2024-02", {"ends": True}, (None, "2024-02-29")),
    ("2024-02-03", {"ends": True}, (None, "2024-02-03")),
    ("2024-02", {"moment": True}, ("2024-02-01", "2024-02-29")),
    ("2024-02-03T04:05:00", {"moment": True}, ("2024-02-03", "2024-02-03")),
])
def test_an_end_and_a_sighting_read_their_own_way(raw, how, read):
    found = wallscene.when_of(raw, **how)
    assert (found["raw"], found["start"], found["end"]) == (raw, *read)


def test_the_answer_holds_every_field_the_browser_reads(world):
    """`day.fixture.json` is a scene as the browser reads one: the same names, no fewer."""
    fixture = json.loads((FRONT / "day.fixture.json").read_text(encoding="utf-8"))["scene"]
    world.add("organization", "12th", "41st")
    world.tie("12th", "part-of", "41st")
    world.say("under", "part-of", "12th", joins="41st", when="2026-01-01")
    scene = world.scene(members=["12th", "41st"])
    assert set(fixture["links"][0]) <= set(scene["links"][0])
    assert set(fixture["statements"][0]) <= set(scene["statements"][0])
    assert set(next(iter(fixture["entities"].values()))) <= set(next(iter(scene["entities"].values())))
    assert set(fixture["statements"][0]["when"]) == set(scene["statements"][0]["when"])
    assert set(scene) == {"entities", "links", "statements", "sources", "outside", "beyond", "moved", "truncated"}
    far = world.scene(members=["12th"])["beyond"]
    assert set(far) == set(fixture["beyond"]) == {"entities", "links", "statements", "sources"}
    assert set(fixture["beyond"]["links"][0]) <= set(far["links"][0]) and set(fixture["beyond"]["statements"][0]) <= set(far["statements"][0])
    asked = re.search(r"export function sceneAsk.*?return \{(.*?)\};", (FRONT / "spec.js").read_text(encoding="utf-8"), re.S)
    assert asked and set(re.findall(r"(\w+):", asked.group(1))) == {"members", "roots", "family"}
