"""One case holding a thing from every tool, on two computers (`tests/fullcase.py`).

Built once for the three promises: a case brought back has nothing to save until somebody works in it,
opening and reading it is not work, and what two people then do in every tool ends in one case.
"""

from __future__ import annotations

import random
import re
from pathlib import PurePosixPath

from azimut.engine import artifacts
from azimut.engine.saves import joining, link, saving
from azimut.engine.saves.carrying import TITLED, Name, carried
from azimut.engine.saves.sides import Blobs, Side, main_of

import analysts
import fullcase
from analysts import Analyst, alike, second
from hands import Hands, bring_together, whole


def opened(who: Analyst, *, each: bool = False) -> int:
    """Everything a page may read of a case, and of one thing of each type when ``each``, then whatever
    that started in the background. How much of it was there to read."""
    things = {row["type"]: row for row in who.case.list_entities()}
    kinds = {type_: kind.path_attr for type_, kind in artifacts.KINDS.items()}
    names = {
        PurePosixPath(str(row["attrs"].get(kinds.get(type_, ""), ""))).stem for type_, row in things.items()
    }
    read = 0
    for path, methods in who.client.app.openapi()["paths"].items():
        rest = path.removeprefix("/api/cases/{case_id}")
        if "get" not in methods or rest == path or rest.count("{") > each:
            continue
        said = [""] if "{" not in rest else names if "{name}" in rest else [row["id"] for row in things.values()]
        for one in said:
            answer = who.client.get(f"/api/cases/{who.id}{re.sub('{.*?}', one, rest)}")
            assert answer.status_code < 500, (path, one, answer.text)
            read += answer.status_code == 200
    who.rests()
    return read


def test_a_full_case_goes_round(client, tmp_path, monkeypatch):
    analysts.apart(monkeypatch)
    full = fullcase.build_full_case(client)
    one = Analyst(client, full.case_id, "Kestrel")
    one.save(analysts.drive(tmp_path), analysts.PASSWORD)
    two = second(client, link.read(one.case).place, one, "Heron")
    alike(one.case, two.case)
    for who, each in ((one, False), (two, True), (two, False)):  # and once more, now that it was opened once
        assert opened(who, each=each) > 40
        found = saving.unsaved(who.case, link.read(who.case))
        assert found is not None and not found, (who.name, found)

    # each works on what every tool left, on the same things and on others
    held: dict[str, list[str]] = {}
    for row in sorted(one.case.list_entities(), key=lambda row: row["id"]):
        held.setdefault(row["type"], []).append(row["id"])
    rng = random.Random(1)
    his, hers = Hands(one, rng), Hands(two, rng)
    for type_, idents in held.items():
        hers.ask("PATCH", f"entities/{idents[0]}", json={"label": f"{type_} of Heron"})
        his.ask("PATCH", f"entities/{idents[0]}", json={"attrs": {"notes": "seen by Kestrel"}})
        his.ask("PATCH", f"entities/{idents[-1]}", json={"attrs": {"folder": "Sorted"}})
        if len(idents) > 2:
            hers.ask("DELETE", f"entities/{idents[1]}")
            his.ask("DELETE", f"entities/{idents[2]}")
    his.work(25)
    hers.work(25)
    bring_together(one, two, rng, "full")
    for who in (one, two):
        opened(who)
        whole(who.case)
        assert not saving.unsaved(who.case, link.read(who.case)), who.name


def test_a_joining_follows_a_name_wherever_the_app_does(client, tmp_path):
    """A joining says one state in the other's names without touching the case. Whatever a rename in the
    app reaches, that has to reach too, or a new reference would hang after somebody else's rename."""
    full = fullcase.build_full_case(client)
    one, blobs = Analyst(client, full.case_id, "Kestrel"), Blobs()

    def state(step: str) -> Side:
        one.rests()
        folder = tmp_path / step
        folder.mkdir()
        side = joining._read_here(one.case, folder, blobs).side
        for held in side.files().values():
            blobs.text(held)  # read now: the next rename moves it
        return side

    before = state("before")
    asked = {row["type"]: ident for ident, row in before.entities.items() if main_of(row)}
    for type_, ident in asked.items():
        one.edit(ident, label=f"{type_} under a new name")
    for path in (full.photo, full.social_picture):  # a file goes by its own route
        one.call("PATCH", "media", json={"path": path, "title": f"{PurePosixPath(path).stem} under a new name"})
    after = state("after")
    names = {ident: Name(row["label"], main_of(row)) for ident, row in after.entities.items() if main_of(row)}
    moved = {before.entities[one]["type"] for one, name in names.items() if name.main != main_of(before.entities[one])}
    assert moved >= {"media", "note", "sheet", "wall", *TITLED}

    def told(side: Side) -> dict[str, object]:
        """Every file by what it says: a record's fields may be written in another order."""
        said = {path: blobs.record(held) or blobs.text(held) or held.sha for path, held in side.files().items()}
        return said | {name: getattr(side, name) for name in ("entities", "links", "images", "views", "settings")}

    ours, theirs = told(carried(before, names, {}, blobs)), told(after)
    assert ours.keys() == theirs.keys()
    assert not [name for name in ours if ours[name] != theirs[name]]
