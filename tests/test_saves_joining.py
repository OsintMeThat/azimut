"""Two people's work on one case put together (`engine/saves/joining.py`), over a folder.

What is checked is the promise: nothing either wrote is lost or half written, a question is asked only
where both changed one thing, and once each has the other's save the two cases are the same.
"""

from __future__ import annotations

import json
import shutil
import sqlite3
import threading
import time
from contextlib import closing
from urllib.parse import quote, unquote

import pytest

from azimut.api import events
from azimut.engine import bundles, workqueue
from azimut.engine.saves import applying, format as fmt, gate, joining, link, places, runs, saving, scan
from azimut.engine.saves.format import SaveError
from azimut.workspace import Case

import analysts
import fullcase
from analysts import Analyst, alike, run, second, sound, table_of


@pytest.fixture(autouse=True)
def on_two_computers(monkeypatch):
    analysts.apart(monkeypatch)


@pytest.fixture()
def pair(client, tmp_path):
    """One small case, saved, and on two computers."""
    place = analysts.drive(tmp_path)
    one = analysts.small_case(client, place)
    return one, second(client, place, one, "Heron")


# -- one side worked -----------------------------------------------------------------------------


def test_what_the_other_side_saved_comes_in(pair):
    one, two = pair
    pier = two.add("place", "Pier", lat=3.0, lon=4.0)
    photo = two.upload("pier.png", fullcase._png((40, 40)))
    two.save()

    said = one.get()
    assert said["applied"] and {entry["type"]: entry["added"] for entry in said["changes"]["entries"]} == {
        "place": 1,
        "media": 1,
    }
    assert (
        one.entity(pier)["label"] == "Pier"
        and (one.case.tool_root / one.entity(photo)["attrs"]["path"]).is_file()
    )
    one.rests()
    alike(one.case, two.case)
    sound(one.case)
    assert not saving.unsaved(one.case, link.read(one.case)), "what came in is saved already"
    assert link.read(one.case).base == link.read(two.case).base


# -- both worked, and nothing is asked -------------------------------------------------------------


def test_a_second_note_of_one_title_is_filed_the_same_in_both(pair):
    """Its file takes the plain name once the first one is gone, which is no work of the other's."""
    one, two = pair
    first, other = one.note("Quay", "The first."), one.note("Quay", "The second.")
    one.save()
    two.get()
    assert one.path(other).endswith("Quay-2.md")
    one.drop(first)
    one.edit(other, attrs={"notes": "seen twice"})
    assert one.path(other).endswith("Quay.md")
    one.save()
    two.get()
    alike(one.case, two.case)
    assert not saving.unsaved(two.case, link.read(two.case))


def test_two_people_at_different_things_are_asked_nothing(pair):
    one, two = pair
    # the same place in two fields, the same note in two passages
    one.edit(one.quay, attrs={"notes": "seen at dusk"})
    two.edit(one.quay, label="North quay")
    one.write(one.note_, one.text(one.note_).replace("The first passage.", "The first passage, checked."))
    two.write(
        one.note_, two.text(one.note_).replace("The third passage.", "The third passage.\n\nA fourth one.")
    )
    # the case's own tasks and notes
    for who, ident in ((one, "t1"), (two, "t2")):
        who.call(
            "PUT",
            "todos",
            json={
                "revision": 0,
                "lists": [
                    {
                        "id": "all",
                        "name": "Tasks",
                        "tasks": [{"id": ident, "text": f"for {who.name}", "done": False}],
                    }
                ],
            },
        )
        who.call("PUT", "notes", json={"text": f"# Saltmere\n\nBy {who.name}.\n"})
    # two different things under one name, and what names them
    here, there = (
        one.upload("photo.png", fullcase._png((30, 30))),
        two.upload("photo.png", fullcase._png((31, 31))),
    )
    mine = one.note("Untitled", "Mine.\n")
    theirs = two.note("Untitled", f"![photo](/files/{quote(two.id)}/{two.path(there)})\n")
    one.proof("Proof 3", one.path(here))
    two.proof("Proof 3", two.path(there), (90, 10, 40))
    # one picture both imported, each saying something of it
    ours, others = (
        one.upload("same.png", fullcase._png((50, 20))),
        two.upload("twin.png", fullcase._png((50, 20))),
    )
    one.call("POST", f"entities/{one.ship}/images", json={"media_ids": [ours]})
    two.edit(others, attrs={"notes": "from the harbour camera"})
    # files of their own, beside the case
    (one.case.path / "list.txt").write_text("one\ntwo\n", encoding="utf-8")
    (two.case.path / "scans").mkdir()
    (two.case.path / "scans" / "deed.txt").write_text("deed\n", encoding="utf-8")
    one.save()
    two.save()

    seen = one.join()
    assert seen["choices"] == [] and seen["by"] == "Heron" and seen["since"]
    assert sorted((entry["type"], entry["from"], entry["to"]) for entry in seen["renamed"]) == [
        ("media", "photo", "photo (Heron)"),
        ("note", "Untitled", "Untitled (Heron)"),
        ("proof", "Proof 3", "Proof 3 (Heron)"),
    ]
    sound(one.case)

    quay = one.entity(one.quay)
    assert quay["label"] == "North quay" and quay["attrs"]["notes"] == "seen at dusk"
    text = one.text(one.note_)
    assert "The first passage, checked." in text and "A fourth one." in text
    assert sorted(task["text"] for task in one.case.read()["todos"]["lists"][0]["tasks"]) == [
        "for Heron",
        "for Kestrel",
    ]
    said = one.case.notes_path.read_text(encoding="utf-8")
    assert "By Kestrel." in said and "By Heron." in said
    # what was renamed is followed: the note shows their photo, their proof is made of it
    assert one.text(mine) == "Mine.\n" and one.path(there) in unquote(one.text(theirs))
    spec = json.loads(
        (one.case.tool_root / "proofs" / ".meta" / "Proof 3 (Heron).json").read_text(encoding="utf-8")
    )
    assert (
        spec["title"] == "Proof 3 (Heron)"
        and spec["panels"][0]["src"] == one.path(there) == "media/photo (Heron).png"
    )
    side = json.loads(
        (one.case.tool_root / "media" / ".meta" / "photo (Heron).png.json").read_text(encoding="utf-8")
    )
    assert side["filename"] == "photo (Heron).png" and side["title"] == "photo (Heron)"
    # one picture, with the notes of one and the place the other gave it, answering to both ids
    kept = {ours, others} & {entity["id"] for entity in one.case.list_entities()}
    assert len(kept) == 1
    gone, stands = ({ours, others} - kept).pop(), kept.pop()
    assert one.entity(stands)["attrs"]["notes"] == "from the harbour camera"
    assert (
        table_of(one.case, "entity_redirects")
        and one.call("GET", f"entities/{gone}/chain")["entity"]["id"] == stands
    )
    assert [row[2] for row in table_of(one.case, "entity_images")] == [stands]
    assert (one.case.path / "list.txt").read_text(encoding="utf-8") == "one\ntwo\n"
    assert (one.case.path / "scans" / "deed.txt").is_file()

    # put together is not saved yet: it names both saves, and the other then only has to get it
    assert len(link.read(one.case).parents) == 2 and saving.unsaved(one.case, link.read(one.case))
    with pytest.raises(fmt.SaveError, match="nothing new"):
        one.look()
    one.save()
    two.get()
    two.rests()
    alike(one.case, two.case)
    sound(two.case)


# -- both changed one thing --------------------------------------------------------------------------


def disagree(one: Analyst, two: Analyst) -> None:
    one.edit(one.quay, attrs={"lat": 1.001, "lon": 2.0})
    two.edit(one.quay, attrs={"lat": 1.0, "lon": 2.002})
    for who, name in ((one, "Marigold II"), (two, "Marguerite")):
        who.edit(one.ship, label=name)
        who.write(one.note_, who.text(one.note_).replace("The second passage.", f"As {who.name} tells it."))
        (who.case.path / "list.txt").write_text(f"{who.name}\n", encoding="utf-8")
    one.edit(one.photo, attrs={"notes": "keep this one"})
    one.proof("Harbour", one.path(one.photo), (200, 0, 0))
    two.proof("Harbour", one.path(one.photo), (0, 0, 200))
    pier = one.add("place", "Pier", lat=5.0, lon=6.0)
    one.pier = pier
    one.save()
    two.save()


@pytest.mark.parametrize("answer", ["mine", "theirs", "both"])
def test_one_thing_changed_by_both_is_a_question(pair, answer):
    one, two = pair
    disagree(one, two)
    seen = one.look()
    asked = {choice["name"]: choice for choice in seen["choices"]}
    assert set(asked) == {"Quay", "Marigold II", "Witness", "list.txt", "Harbour"}
    assert asked["Quay"]["show"]["kind"] == "position" and 200 < asked["Quay"]["show"]["metres"] < 300
    assert asked["Marigold II"]["show"]["rows"] == [
        {"field": "Vessel name", "mine": "Marigold II", "theirs": "Marguerite"}
    ]
    shown = asked["Witness"]["show"]
    assert (shown["kind"], shown["mine"], shown["theirs"]) == (
        "text",
        "As Kestrel tells it.\n",
        "As Heron tells it.\n",
    )
    assert "The first passage." in shown["before"] and "The third passage." in shown["after"]
    assert asked["Harbour"]["show"] == {"kind": "picture"}
    for name in ("Witness", "list.txt", "Harbour"):
        assert asked[name]["options"] == ["mine", "theirs", "both"], name
    pictures = [
        joining.picture(one.case, seen["plan"], asked["Harbour"]["id"], side)[0].read_bytes()
        for side in ("mine", "theirs")
    ]
    assert pictures == [fullcase._png((90, 60), (200, 0, 0)), fullcase._png((90, 60), (0, 0, 200))]

    before = {path: found.sha256 for path, found in scan.files(one.case).items()}
    chosen = {choice["id"]: answer if answer in choice["options"] else "theirs" for choice in seen["choices"]}
    with pytest.raises(fmt.SaveError, match="one thing is left"):
        joining.apply(one.case, run(), seen["plan"], dict(list(chosen.items())[1:]))
    assert {path: found.sha256 for path, found in scan.files(one.case).items()} == before, (
        "looking changes nothing"
    )
    joining.apply(one.case, run(), seen["plan"], chosen)
    one.rests()
    sound(one.case)

    place = one.entity(one.quay)["attrs"]
    ship = one.entity(one.ship)["label"]
    text = one.text(one.note_)
    drawn = (one.case.tool_root / "proofs" / "Harbour.png").read_bytes()
    if answer == "mine":
        assert (place["lat"], place["lon"], ship) == (1.001, 2.0, "Marigold II")
        assert "As Kestrel tells it." in text and "Heron" not in text and drawn == pictures[0]
        assert (one.case.path / "list.txt").read_text(encoding="utf-8") == "Kestrel\n"
    else:
        assert (place["lat"], place["lon"], ship) == (1.0, 2.002, "Marguerite")
        assert "As Heron tells it." in text and "Kestrel" not in text and drawn == pictures[1]
    if answer == "both":
        assert one.named("note") == ["Witness", "Witness (Kestrel)"] and one.named("proof") == [
            "Harbour",
            "Harbour (Kestrel)",
        ]
        mine = next(note for note in one.case.list_entities() if note["label"] == "Witness (Kestrel)")
        assert "As Kestrel tells it." in one.text(mine["id"])
        assert (one.case.tool_root / "proofs" / "Harbour (Kestrel).png").read_bytes() == pictures[0]
        assert (one.case.path / "list (Heron).txt").read_text(encoding="utf-8") == "Heron\n"
    assert one.entity(one.photo)["attrs"]["notes"] == "keep this one" and one.entity(one.pier)

    one.save()
    two.get()
    two.rests()
    alike(one.case, two.case)


def test_what_nobody_owns_is_asked_by_the_name_the_app_gives_it(pair):
    one, two = pair

    def sweep(who: Analyst, east: float) -> None:
        aoi = {"type": "rect", "bounds": {"south": 48.0, "west": 2.0, "north": 48.02, "east": east}}
        spec = {"azimut_grid": 1, "cell_m": 500, "anchor": {"lat": 48.0, "lon": 2.0}, "statuses": {}}
        spec |= {"lat_step": 0.0045, "lon_step": 0.0067, "aoi": aoi}
        who.call("PUT", "search-grids/g1", json={"title": "Harbour sweep", "spec": spec})

    sweep(one, 2.02)
    one.call("PUT", "notes", json={"text": "# Saltmere\n\nFirst read.\n"})
    one.save()
    two.get()
    for who, east in ((one, 2.03), (two, 2.04)):
        who.call("PUT", "notes", json={"text": f"# Saltmere\n\nRead by {who.name}.\n"})
        sweep(who, east)
        who.save()
    seen = one.join("both")
    assert {choice["name"] for choice in seen["choices"]} == {"Case notes", "Harbour sweep"}
    text = one.call("GET", "notes")["text"]
    assert "Read by Kestrel." in text and "Read by Heron." in text
    assert len(one.call("GET", "search-grids")) == 2
    sound(one.case)


def test_what_one_deleted_and_the_other_changed_or_used(pair):
    one, two = pair
    camera = one.add("place", "Camera", lat=1.0, lon=2.0)
    crane = one.add("place", "Crane", lat=1.0, lon=2.0)
    shed = one.add("place", "Shed", lat=1.0, lon=2.0)
    spare = one.upload("spare.png", fullcase._png((22, 22)))
    unused = one.upload("unused.png", fullcase._png((23, 23)))
    one.save()
    two.get()

    for ident in (camera, crane, shed, spare, unused, one.photo):
        two.drop(ident)
    (two.case.path / "list.txt").unlink()
    one.edit(camera, attrs={"notes": "still filming"})  # changed: asked
    one.tie(one.ship, "based-at", crane)  # a relation rests on it: it stays
    one.call("POST", f"entities/{one.ship}/images", json={"media_ids": [spare]})  # and so does a photo
    one.proof(
        "Harbour", one.path(one.photo), (1, 2, 3)
    )  # their delete of the photo, under a proof redrawn here
    (one.case.path / "list.txt").write_text("changed\n", encoding="utf-8")
    one.save()
    two.save()

    seen = one.look()
    asked = {choice["name"]: choice["show"] for choice in seen["choices"]}
    assert asked["Camera"] == {"kind": "removed", "by": "theirs"} == asked["list.txt"]
    assert set(asked) == {"Camera", "list.txt"}
    joining.apply(
        one.case,
        run(),
        seen["plan"],
        {choice["id"]: "theirs" if choice["name"] == "Camera" else "mine" for choice in seen["choices"]},
    )
    one.rests()
    sound(one.case)
    assert one.named("place") == ["Crane", "Quay"], (
        "one was deleted by both, one was only changed here and given up"
    )
    assert one.named("media") == ["quay", "spare"]
    assert (one.case.path / "list.txt").read_text(encoding="utf-8") == "changed\n"
    assert "Harbour" in one.named("proof")
    one.save()
    two.get()
    two.rests()
    alike(one.case, two.case)
    # the Trash of whoever deleted them is their own, and is still there
    assert len(table_of(two.case, "trash")) >= 6 and not table_of(one.case, "trash")


# -- written whole or not at all -------------------------------------------------------------------


def state(case: Case) -> dict:
    """Everything a case holds, read without opening it, which would finish a cut joining."""
    tables = (
        "entities",
        "links",
        "folders",
        "graph_pins",
        "entity_images",
        "analysis_views",
        "entity_redirects",
        "media_items",
        "temporal_items",
        "trash",
        "entity_merges",
    )
    return {
        "files": {path: found.sha256 for path, found in scan.files(case).items()},
        "manifest": scan.manifest(case),
        **{table: table_of(case, table) for table in tables},
    }


class Cut(BaseException):
    """The computer went off here."""


def steps(monkeypatch, at: int, kind: type[BaseException]) -> list[str]:
    """Stop the apply at its ``at``-th write, and say what the writes are."""
    seen: list[str] = []

    def spy(module, name: str) -> None:
        real = getattr(module, name)

        def step(*args, **more):
            seen.append(name)
            if len(seen) == at:
                raise kind("cut")
            return real(*args, **more)

        monkeypatch.setattr(module, name, step)

    for name in (
        "_replace_with_retry",
        "sync",
        "_put",
        "_drop",
        "write_text_atomic",
        "_stand",
        "_finish",
        "_rows",
    ):
        spy(applying, name)
    for name in ("write_text_atomic", "settle", "expect"):
        spy(link, name)
    return seen


def test_a_cut_at_any_step_ends_before_or_after_never_between(pair, monkeypatch):
    """The process killed at each write in turn, then the case opened again."""
    one, two = pair
    disagree(one, two)
    two_photo = two.upload("late.png", fullcase._png((44, 44)))
    two.drop(one.photo)
    two.save()
    one.drop(one.pier)
    one.save()
    seen = one.look()
    chosen = {choice["id"]: "both" if "both" in choice["options"] else "theirs" for choice in seen["choices"]}
    root = one.case.path
    kept = root.with_name("kept")
    shutil.copytree(root, kept)
    before = state(one.case)
    joining.apply(one.case, run(), seen["plan"], chosen)
    one.rests()
    after = state(one.case)
    assert after != before and any(row[0] == two_photo for row in after["entities"])

    ends = {"before": 0, "after": 0}
    at = 0
    while True:
        at += 1
        shutil.rmtree(root)
        shutil.copytree(kept, root)
        with monkeypatch.context() as patched:
            done = steps(patched, at, Cut)
            patched.setattr(applying, "_put_back", lambda *_: None)  # a dead process puts nothing back
            try:
                joining.apply(Case(root), run(), seen["plan"], chosen)
            except Cut:
                pass
        if len(done) < at:
            break
        opened = Case.open(one.id)
        assert workqueue.wait_until_idle(timeout=60)
        now = state(opened)
        assert now in (before, after), (
            f"cut at write {at}, {done[-1]}: {[key for key in now if now[key] not in (before[key], after[key])]}"
        )
        ends["before" if now == before else "after"] += 1
        held = link.read(opened)
        assert (held.base == link.read(Case(kept)).base) == (now == before)
        if now == after:
            sound(opened)
    assert ends["before"] > 5 and ends["after"] > 20, ends


# -- the routes ----------------------------------------------------------------------------------


def ended(client, answer) -> dict:
    """The run a route started, once it has ended."""
    assert answer.status_code == 200, answer.text
    assert runs.wait(runs.get(answer.json()["id"]), 60)
    return client.get(f"/api/saves/runs/{answer.json()['id']}").json()


def test_the_routes_say_what_comes_in_then_write_it(client, pair, monkeypatch):
    one, two = pair
    disagree(one, two)
    places.my_name = lambda: one.name
    told: list[dict] = []
    monkeypatch.setattr(events, "publish", told.append)
    online = f"/api/cases/{one.id}/online"

    # both worked, so nothing comes in without being looked at
    refused = ended(client, client.post(f"{online}/get"))
    assert refused["state"] == "failed" and "look at what comes in first" in refused["error"]
    seen = ended(client, client.post(f"{online}/join"))
    assert seen["state"] == "done" and seen["kind"] == "join", seen
    plan, choices = seen["result"]["plan"], seen["result"]["choices"]
    drawn = next(choice for choice in choices if choice["show"]["kind"] == "picture")
    picture = client.get(f"{online}/join/{plan}/picture/{drawn['id']}/theirs")
    assert picture.headers["content-type"] == "image/png" and picture.content == fullcase._png(
        (90, 60), (0, 0, 200)
    )
    assert client.get(f"{online}/join/{'0' * 32}/picture/{drawn['id']}/theirs").status_code == 404
    assert client.get(f"{online}/join/{plan}/picture/{one.quay}/theirs").status_code == 404
    assert not [event for event in told if event["type"] == "changed"], "looking changes nothing"

    stale = ended(client, client.post(f"{online}/join/apply", json={"plan": "0" * 32, "choices": {}}))
    assert stale["state"] == "failed" and "look at what comes in again" in stale["error"]
    done = ended(
        client,
        client.post(
            f"{online}/join/apply",
            json={"plan": plan, "choices": {choice["id"]: "theirs" for choice in choices}},
        ),
    )
    assert done["state"] == "done" and done["result"]["applied"] and done["result"]["changes"]["count"]
    assert {"type": "changed", "case_id": one.id} in told
    assert client.get(online).json()["together"] is True


def test_a_program_cannot_bring_a_case_in(client, pair):
    one, _ = pair
    for path in ("get", "join", "join/apply"):
        answer = client.post(
            f"/api/cases/{one.id}/online/{path}",
            json={"plan": "0" * 32},
            headers={"x-azimut-plugin": "scout"},
        )
        assert answer.status_code == 403, path


# -- one thing under two ids ---------------------------------------------------------------------------


def test_a_merge_on_one_side_is_followed_by_what_the_other_wrote(pair):
    one, two = pair
    twin, spare = one.add("vessel", "Marigold (2)"), one.add("vessel", "Marigold (3)")
    one.save()
    two.get()
    for each in (twin, spare):
        one.call("POST", f"entities/{one.ship}/merge", json={"other": each})
    note = two.note("Sighting", f"[[entity:{twin}|Marigold (2)]] at the quay.\n")
    two.tie(twin, "based-at", one.quay)
    two.edit(spare, attrs={"notes": "another hull"})
    one.save()
    two.save()

    # what the other one said of it since is not folded in behind anybody's back
    seen = one.join("mine")
    assert [(one_["name"], one_["show"]) for one_ in seen["choices"]] == [
        ("Marigold (3)", {"kind": "removed", "by": "mine"})
    ]
    sound(one.case)
    assert one.named("vessel") == ["Marigold"]
    ties = {(link_["from"], link_["type"]) for link_ in one.case.list_links() if link_["to"] == one.quay}
    assert (one.ship, "based-at") in ties
    assert {link_["to"] for link_ in one.case.list_links() if link_["from"] == note} == {one.ship}
    one.save()
    two.get()
    alike(one.case, two.case)


def test_what_was_folded_into_a_thing_in_the_trash_is_found_when_that_comes_back(pair):
    """The Trash is this computer's own, with what a restore out of it needs."""
    one, two = pair
    twin, other = one.add("vessel", "Heron's hull"), one.add("vessel", "Marigold (2)")
    one.save()
    two.get()
    one.call("POST", f"entities/{other}/merge", json={"other": twin})
    one.drop(other)
    two.add("place", "Pier")
    one.save()
    two.save()
    assert not one.join()["choices"]
    assert one.named("vessel") == ["Marigold"] and one.named("place") == ["Pier", "Quay"]
    (group,) = (row["id"] for row in one.call("GET", "trash")["groups"])
    one.call("POST", f"trash/{group}/restore")
    assert one.call("POST", "entities/redirects", json={"ids": [twin]})["redirects"][twin]["id"] == other
    sound(one.case)
    one.save()
    two.get()
    alike(one.case, two.case)


def test_two_relations_that_cannot_stand_together_are_a_question(pair):
    one, two = pair
    north, south = one.add("organization", "North"), one.add("organization", "South")
    one.save()
    two.get()
    here, there = one.tie(north, "part-of", south), two.tie(south, "part-of", north)
    one.save()
    two.save()
    seen = one.look()
    assert len(seen["choices"]) == 1 and seen["choices"][0]["options"] == ["mine", "theirs"]
    joining.apply(one.case, run(), seen["plan"], {seen["choices"][0]["id"]: "theirs"})
    held = {link_["id"] for link_ in one.case.list_links()}
    assert there in held and here not in held


# -- what is refused, with nothing changed -------------------------------------------------------------


def refused(who: Analyst, match: str, act) -> None:
    before = state(who.case)
    with pytest.raises(fmt.SaveError, match=match):
        act()
    assert state(who.case) == before and not applying.pending(who.case)


def test_yours_is_saved_first(pair):
    one, two = pair
    two.edit(one.quay, label="North quay")
    two.save()
    one.edit(one.ship, label="Marigold II")
    refused(one, "save your own work first", one.look)
    refused(one, "save your own work first", one.get)
    one.save()
    refused(one, "look at what comes in first", one.get)
    # worked in between the look and the press
    seen = one.look()
    one.edit(one.ship, label="Marigold III")
    refused(one, "the case changed since", lambda: joining.apply(one.case, run(), seen["plan"], {}))
    one.save()
    one.join()
    sound(one.case)
    assert one.named("place") == ["North quay"] and one.named("vessel") == ["Marigold III"]


def test_a_file_held_by_another_program_puts_everything_back(pair, monkeypatch):
    """What Windows answers when a picture being replaced is open somewhere."""
    one, two = pair
    two.proof("Harbour", one.path(one.photo), (0, 0, 200))
    two.edit(one.quay, label="North quay")
    two.save()
    seen = one.look()
    real = applying._replace_with_retry

    def held(source, target):
        if source.name == "Harbour.png":  # the live one, on its way out
            raise PermissionError(13, "in use", str(target))
        real(source, target)

    with monkeypatch.context() as patched:
        patched.setattr(applying, "_replace_with_retry", held)
        refused(one, "Harbour.png", lambda: joining.apply(one.case, run(), seen["plan"], {}))
    joining.apply(one.case, run(), seen["plan"], {})  # closed since: the same press goes through
    one.rests()
    sound(one.case)
    alike(one.case, two.case)


def test_a_file_that_cannot_even_be_put_back_is_finished_at_the_next_opening(pair, monkeypatch):
    """Held from the first rename that fails, or from one of those that put things back: the case is
    as it was, or whole and joined once it is opened again, with no second copy of anything."""
    one, two = pair
    two.edit(one.harbour_id, label="Harbour at dusk")  # its files only change names
    two.proof("Quay", one.path(one.photo), (0, 0, 200))
    two.write(one.note_, "# Witness\n\nRewritten.\n")
    (two.case.path / "list.txt").write_text("two\n", encoding="utf-8")
    two.save()
    before, root = state(one.case), one.case.path
    with monkeypatch.context() as patched:
        patched.setattr(applying, "apply", lambda case: (_ for _ in ()).throw(Cut()))
        with pytest.raises(Cut):
            one.get()
    kept = root.with_name("kept")
    shutil.copytree(root, kept)
    Case.open(one.id)
    one.rests()
    after, real = state(one.case), applying._replace_with_retry
    assert before != after

    def attempt(first: int, back: int) -> tuple[int, str]:
        """Apply with the ``first`` rename refused, then every one after ``back`` more went through."""
        shutil.rmtree(root)
        shutil.copytree(kept, root)
        calls = 0

        def held(source, target):
            nonlocal calls
            calls += 1
            if calls == first or calls > first + back:
                raise PermissionError(13, "in use", str(target))
            real(source, target)

        with monkeypatch.context() as patched:
            patched.setattr(applying, "_replace_with_retry", held)
            try:
                applying.apply(Case(root))
            except SaveError as exc:
                return calls, str(exc)
        return calls, ""

    ends = {"before": 0, "after": 0}
    renames, _ = attempt(10**6, 0)
    assert renames > 8
    for first in range(1, renames + 1):
        for back in {0, 1, (first - 1) // 2, first - 1}:
            _, said = attempt(first, back)
            waits = applying.pending(Case(root))
            assert "is open in another program; close it, then" in said
            assert ("open this case again to finish" in said) == waits, (first, back, said)
            opened = Case.open(one.id)
            assert workqueue.wait_until_idle(timeout=60)
            now = state(opened)
            wanted = after if waits else before
            assert now == wanted, (first, back, [key for key in now if now[key] != wanted[key]])
            ends["after" if waits else "before"] += 1
    assert min(ends.values()) > 5, ends


def test_what_another_program_writes_while_a_joining_is_undone_is_kept(pair, monkeypatch):
    one, two = pair
    (two.case.path / "list.txt").write_text("two\n", encoding="utf-8")
    two.save()
    listed = one.case.path / "list.txt"
    real = applying._place

    def written(case, plan, done):
        listed.write_text("typed in the spreadsheet\n", encoding="utf-8")
        real(case, plan, done)

    with monkeypatch.context() as patched:
        patched.setattr(applying, "_place", written)
        with pytest.raises(SaveError, match="'list.txt' changed"):
            one.get()
    assert not applying.pending(Case(one.case.path))
    assert listed.read_text(encoding="utf-8") == "typed in the spreadsheet\n"
    assert (one.case.path / "list (2).txt").read_text(encoding="utf-8") == "one\n"


def test_a_case_whose_plan_is_damaged_can_still_be_deleted(client, pair, monkeypatch):
    one, two = pair
    two.edit(one.quay, label="North quay")
    two.save()
    root = one.case.path
    with monkeypatch.context() as patched:
        patched.setattr(applying, "apply", lambda case: (_ for _ in ()).throw(Cut()))
        with pytest.raises(Cut):
            one.get()
    for broken in ("{", "[]"):
        (applying._folder(Case(root)) / "plan.json").write_text(broken, encoding="utf-8")
        refused_ = client.get(f"/api/cases/{one.id}")
        assert refused_.status_code == 404 and "bring the case back from its last save" in refused_.text
    assert client.delete(f"/api/cases/{one.id}").status_code == 200 and not root.exists()
    assert client.delete(f"/api/cases/{one.id}").status_code == 404


def test_stop_is_heard_while_the_background_work_is_waited_for(pair, monkeypatch):
    one, _ = pair
    stopped, waits = run("get"), []

    def busy(timeout: float = 5.0) -> bool:
        waits.append(timeout)
        stopped._stop.set()  # pressed while it waits
        return False

    monkeypatch.setattr(workqueue, "wait_until_idle", busy)
    with pytest.raises(runs.Cancelled):
        joining.get(one.case, stopped)
    assert len(waits) == 1 and waits[0] < 1


# -- a page open on the case ---------------------------------------------------------------------


def test_a_write_already_in_is_finished_first_then_the_plan_is_outdated(pair):
    one, two = pair
    two.edit(one.quay, label="North quay")
    two.save()
    seen, coming = one.look(), run()
    said: list[str] = []

    def press() -> None:
        try:
            joining.apply(one.case, coming, seen["plan"], {})
        except SaveError as exc:
            said.append(str(exc))

    assert gate.enter(one.id)
    pressed = threading.Thread(target=press)
    pressed.start()
    until = time.monotonic() + 30
    while gate.enter(one.id):  # until the door is closed behind the write under way
        gate.leave(one.id)
        assert time.monotonic() < until, "the door was never closed"
        time.sleep(0.01)
    one.case.write_note(one.note_, "# Witness\n\nMy own words.\n")
    assert pressed.is_alive() and not said
    gate.leave(one.id)
    pressed.join(60)
    assert said and "look at what comes in again" in said[0]
    assert one.text(one.note_) == "# Witness\n\nMy own words.\n" and one.entity(one.quay)["label"] == "Quay"


def test_a_joining_finished_later_changes_the_stamp_before_a_page_writes(client, pair, monkeypatch):
    """Cut once the plan is ready, then the page left open sends the note it had."""
    one, two = pair
    two.write(one.note_, "# Witness\n\nHeron's words.\n")
    two.save()
    held = client.get(f"/api/cases/{one.id}").json()["stamp"] or gate.NONE

    def write(stamp: str):
        header = {gate.HEADER.decode(): stamp}
        return client.put(f"/api/cases/{one.id}/notes/{one.note_}", json={"text": "Mine.\n"}, headers=header)

    root = one.case.path
    with monkeypatch.context() as patched:
        patched.setattr(applying, "apply", lambda case: (_ for _ in ()).throw(Cut()))
        with pytest.raises(Cut):
            one.get()
    assert applying.pending(Case(root)) and write(held).status_code == 412
    after = client.get(f"/api/cases/{one.id}").json()["stamp"]
    assert after and after != held and not applying.pending(Case(root))
    assert write(held).status_code == 412 and "Heron's words" in one.text(one.note_)
    assert write(after).status_code == 200


def test_a_save_that_cannot_be_trusted_is_not_brought_in(pair, monkeypatch):
    one, two = pair
    two.edit(one.quay, label="North quay")
    clean = bundles._clean_database

    def saved(change: str) -> None:
        """Their next save, its database changed on the way by somebody who knows the password."""

        def tampered(live, target):
            clean(live, target)
            with closing(sqlite3.connect(target)) as conn, conn:
                conn.execute("PRAGMA foreign_keys = OFF")
                conn.execute("PRAGMA writable_schema = ON")
                conn.execute(change)

        with monkeypatch.context() as patched:
            patched.setattr(bundles, "_clean_database", tampered)
            two.save()

    saved("CREATE TRIGGER boo AFTER INSERT ON entities BEGIN DELETE FROM links; END")
    refused(one, "damaged", one.look)
    two.edit(one.quay, label="South quay")
    saved("UPDATE links SET to_id = 'e_nobody' WHERE rowid = (SELECT MIN(rowid) FROM links)")
    refused(one, "damaged", one.look)
    two.edit(one.quay, label="East quay")
    with monkeypatch.context() as patched:
        patched.setattr(saving, "CASE_SCHEMA", saving.CASE_SCHEMA - 1)
        two.save()
    refused(one, "Heron has to update Azimut", one.look)
    two.edit(one.quay, label="West quay")
    two.save()
    one.get()
    assert one.named("place") == ["West quay"]


def test_a_tree_that_names_a_file_outside_the_case_is_refused(pair, monkeypatch):
    one, two = pair
    (two.case.path / "deed.txt").write_text("deed\n", encoding="utf-8")
    dump = fmt.Tree.dump
    monkeypatch.setattr(fmt.Tree, "dump", lambda self: dump(self).replace(b'"deed.txt"', b'"../d.txt"'))
    two.save()
    monkeypatch.setattr(fmt.Tree, "dump", dump)
    refused(one, "outside|name|path", one.look)
    assert not (one.case.path.parent / "d.txt").exists()
