"""People at work on one case, each at their own computer, for the tests that put their work together.

Two copies of a case stand side by side here as they would on two computers. Each is worked on through
the app's own routes, saves, and brings the other's save in.
"""

from __future__ import annotations

import base64
import json
import sqlite3
from contextlib import closing

from azimut.engine import workqueue
from azimut.engine.saves import applying, bringing, format as fmt, joining, link, places, runs, saving, scan
from azimut.engine.saves.stores import Place
from azimut.workspace import Case

import fullcase

PASSWORD = "a harbour at dusk"


def apart(monkeypatch, *, one_name: bool = True) -> None:
    """Two copies on this computer behave as they would on two."""
    monkeypatch.setattr(fmt, "SCRYPT_LOG_N", 10)
    monkeypatch.setattr(places, "my_name", places.my_name)  # put back at the end
    # the second copy follows the same saves, and goes by the same name
    monkeypatch.setattr(bringing, "followed", lambda vault: [])
    if one_name:
        monkeypatch.setattr(Case, "name_taken", classmethod(lambda cls, name, **_: False))


def drive(tmp_path) -> Place:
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
        answer = self.client.request(method, f"/api/cases/{self.id}/{path}".rstrip("/"), **more)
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


def small_case(client, place: Place, name: str = "Kestrel") -> Analyst:
    """One of each thing the scenarios below work on, saved."""
    made = client.post("/api/cases", json={"name": "Saltmere"}).json()["id"]
    one = Analyst(client, made, name)
    one.photo = one.upload("quay.png", fullcase._png())
    one.quay = one.add("place", "Quay", lat=1.0, lon=2.0)
    one.ship = one.add("vessel", "Marigold")
    one.note_ = one.note(
        "Witness", "# Witness\n\nThe first passage.\n\nThe second passage.\n\nThe third passage.\n"
    )
    one.harbour = one.proof("Harbour", one.path(one.photo))
    one.harbour_id = next(each["id"] for each in one.case.list_entities() if each["type"] == "proof")
    (one.case.path / "list.txt").write_text("one\n", encoding="utf-8")
    one.save(place, PASSWORD)
    return one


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
    apart = {path: [(case.path / path).read_bytes()[:1500] if path in held else None
                    for case, held in zip((one, other), files, strict=True)]
             for path in {*files[0], *files[1]} if files[0].get(path) != files[1].get(path)}  # fmt: skip
    assert not apart, apart
    for table in (
        "entities",
        "links",
        "folders",
        "graph_pins",
        "entity_images",
        "analysis_views",
        "temporal_items",
    ):
        here, there = ([_read(row) for row in table_of(case, table)] for case in (one, other))
        assert [row for row in here if row not in there] == [row for row in there if row not in here], table
    assert scan.manifest(one) == scan.manifest(other)


def _read(row: tuple) -> tuple:
    """A row whose JSON is read, since two copies may write one record's fields in another order."""
    return tuple(json.loads(one) if isinstance(one, str) and one[:1] == "{" else one for one in row)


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
