"""Two people's work on one case put together (`engine/saves/joining.py`), over a folder.

Two copies of one case stand side by side here as they would on two computers. Each is worked on
through the app's own routes, saves, and brings the other's save in. What is checked is the promise:
nothing either wrote is lost or half written, a question is asked only where both changed one thing,
and once each has the other's save the two cases are the same.
"""

from __future__ import annotations

import base64
import json
import shutil
import sqlite3
from contextlib import closing
from urllib.parse import quote, unquote

import pytest

from azimut.api import events
from azimut.engine import workqueue
from azimut.engine.saves import applying, bringing, format as fmt, joining, link, places, runs, saving, scan
from azimut.engine.saves.stores import Place
from azimut.workspace import Case

import fullcase

PASSWORD = "a harbour at dusk"


@pytest.fixture(autouse=True)
def quick_locks(monkeypatch):
    monkeypatch.setattr(fmt, "SCRYPT_LOG_N", 10)
    # the second copy follows the same saves, though the first is on this computer too
    monkeypatch.setattr(bringing, "followed", lambda vault: [])
    # and goes by the same name, as it does on another computer
    monkeypatch.setattr(Case, "name_taken", classmethod(lambda cls, name, **_: False))


@pytest.fixture()
def place(tmp_path) -> Place:
    folder = tmp_path / "Drive"
    folder.mkdir()
    return Place("folder", path=str(folder))


def run(kind: str = "join") -> runs.Run:
    return runs.Run(kind=kind)


class Analyst:
    """One person at their own computer: a copy of the case, and the app's routes over it."""

    def __init__(self, client, case_id: str, name: str) -> None:
        self.client, self.id, self.name = client, case_id, name

    @property
    def case(self) -> Case:
        return Case.open(self.id)

    def call(self, method: str, path: str, **more):
        answer = self.client.request(method, f"/api/cases/{self.id}/{path}", **more)
        assert answer.status_code < 300, (method, path, answer.status_code, answer.text)
        return answer.json()

    def add(self, type_: str, label: str, **attrs) -> str:
        return self.call("POST", "entities", json={"type": type_, "label": label, "attrs": attrs})["id"]

    def edit(self, ident: str, **fields) -> None:
        self.call("PATCH", f"entities/{ident}", json=fields)

    def tie(self, one: str, verb: str, other: str) -> str:
        return self.call("POST", "links", json={"from_id": one, "to_id": other, "type": verb})["id"]

    def note(self, title: str, text: str) -> str:
        return self.call("POST", "notes", json={"title": title, "content": text})["id"]

    def write(self, note: str, text: str) -> None:
        self.call("PUT", f"notes/{note}", json={"text": text})

    def text(self, note: str) -> str:
        return self.call("GET", f"notes/{note}")["text"]

    def proof(self, title: str, picture: str, colour=(10, 90, 40), shapes=()) -> str:
        spec = {"panels": [{"id": "p0", "src": picture, "natural": [80, 60]}], "shapes": list(shapes)}
        png = base64.b64encode(fullcase._png((90, 60), colour)).decode()
        return self.call("POST", "proofs", json={"title": title, "png_base64": png, "spec": spec})["name"]

    def path(self, ident: str) -> str:
        return self.entity(ident)["attrs"]["path"]

    def drop(self, ident: str) -> None:
        self.call("DELETE", f"entities/{ident}")

    def upload(self, name: str, data: bytes) -> str:
        before = {one["id"] for one in self.case.list_entities()}
        self.call("POST", "media/upload", files={"file": (name, data, "image/png")})
        return next(
            one["id"]
            for one in self.case.list_entities()
            if one["type"] == "media" and one["id"] not in before
        )

    def rests(self) -> None:
        assert workqueue.wait_until_idle(timeout=60)

    def save(self, place: Place | None = None, password: str | None = None) -> str:
        self.rests()
        return saving.save(self.case, run("save"), place=place, password=password, by=self.name)["save"]

    def look(self) -> dict:
        self.rests()
        places.my_name = lambda: self.name
        return joining.prepare(self.case, run())

    def get(self) -> dict:
        self.rests()
        places.my_name = lambda: self.name
        return joining.get(self.case, run("get"))

    def join(self, answers=None) -> dict:
        """Look, answer every question (one way, or by name), and bring it in."""
        seen = self.look()
        chosen = {
            one["id"]: answers.get(one["name"]) if isinstance(answers, dict) else answers
            for one in seen["choices"]
        }
        joining.apply(self.case, run(), seen["plan"], chosen)
        self.rests()
        return seen

    def entity(self, ident: str) -> dict:
        return next(one for one in self.case.list_entities() if one["id"] == ident)

    def named(self, type_: str) -> list[str]:
        return sorted(one["label"] for one in self.case.list_entities() if one["type"] == type_)


@pytest.fixture()
def pair(client, place, monkeypatch):
    """One small case, saved, and on two computers."""
    monkeypatch.setattr(places, "my_name", places.my_name)  # put back at the end
    made = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    one = Analyst(client, made, "Kestrel")
    one.photo = one.upload("quay.png", fullcase._png())
    one.quay = one.add("place", "Quay", lat=1.0, lon=2.0)
    one.ship = one.add("vessel", "Marigold")
    one.note_ = one.note(
        "Witness", "# Witness\n\nThe first passage.\n\nThe second passage.\n\nThe third passage.\n"
    )
    one.harbour = one.proof("Harbour", one.path(one.photo))
    (one.case.path / "list.txt").write_text("one\n", encoding="utf-8")
    one.save(place, PASSWORD)
    two = second(client, place, one, "Heron")
    return one, two


def second(client, place: Place, one: Analyst, name: str) -> Analyst:
    """The case brought back at another computer, from its last save."""
    vault = link.read(one.case).vault
    said = bringing.unlock(place, vault, PASSWORD)
    made = bringing.bring(run("bring"), vault, said["saves"][0]["id"])
    assert workqueue.wait_until_idle(timeout=60)
    return Analyst(client, made["case_id"], name)


def alike(one: Case, other: Case) -> None:
    """The two cases hold the same things, relations, layout and files, byte for byte."""
    files = [{path: found.sha256 for path, found in scan.files(case).items()} for case in (one, other)]
    assert files[0] == files[1]
    for table in (
        "entities",
        "links",
        "folders",
        "graph_pins",
        "entity_images",
        "analysis_views",
        "temporal_items",
    ):
        assert table_of(one, table) == table_of(other, table), table
    assert scan.manifest(one) == scan.manifest(other)


def table_of(case: Case, table: str) -> list[tuple]:
    with closing(sqlite3.connect(case.db_path)) as conn:
        return sorted(conn.execute(f"SELECT * FROM {table}").fetchall(), key=repr)


def sound(case: Case) -> None:
    """The case holds together: its database, every file a thing stands for, and nothing left over."""
    with closing(sqlite3.connect(case.db_path)) as conn:
        assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert conn.execute("PRAGMA foreign_key_check").fetchall() == []
        assert not conn.execute("SELECT 1 FROM meta WHERE key = 'joining'").fetchall()
    assert not applying.home(case).exists()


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
