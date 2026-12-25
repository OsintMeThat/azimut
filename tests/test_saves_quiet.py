"""What Azimut writes in a case by itself is not work to save (`engine/saves/changes.py`).

It counts for nothing on the button and holds back no `get`, and it still travels with the next save.
What somebody decided always counts.
"""

from __future__ import annotations

import json

import pytest

from azimut import layout
from azimut.engine import enrich, notelinks, satellite
from azimut.engine.saves import format as fmt, link, saving
from azimut.workspace import Case

import analysts
import fullcase
from analysts import Analyst, alike, second

HERE = {"state": "ok", "country": "Freedonia", "country_code": "fr"}


def due(who: Analyst) -> dict:
    """What the button would say is to save."""
    who.rests()
    found = saving.unsaved(who.case, link.read(who.case))
    assert found is not None
    said = {ident: how for (_, ident), how in found.things.items()}
    return {**said, **({"links": found.links} if found.links else {}), **({"other": True} if found.other else {})}


def suggestions(who: Analyst) -> list[dict]:
    return [one for one in who.case.list_links() if one["provenance"]["status"] == "suggested"]


@pytest.fixture()
def one(client, tmp_path, monkeypatch):
    """A case saved right after a picture was added, before anything was read in it."""
    analysts.apart(monkeypatch)
    one = analysts.small_case(client, analysts.drive(tmp_path))
    one.rests()
    with monkeypatch.context() as patched:
        patched.setattr(enrich, "on_register", lambda *_: False)
        one.late = one.upload("late.png", fullcase._png((82, 61)))
        one.save()
    return one


def read_late(who: Analyst) -> None:
    """The background reads the picture, and suggests it shows what another one does."""
    assert who.call("POST", "media/enrich", json={})["queued"] == 1
    who.rests()
    item = next(item for item in who.case.list_media_items() if item["entity_id"] == who.late)
    assert item["dhash"] and suggestions(who)


def test_what_azimut_writes_by_itself_is_not_to_save(client, one):
    assert due(one) == {}
    read_late(one)
    satellite.set_geo(one.case, one.quay, HERE)
    one.call("POST", "proposals")
    one.case.set_setting(notelinks.RESTATED, None)
    one.call("GET", "")
    assert one.entity(one.quay)["attrs"]["geo"] == HERE and one.case.get_setting(notelinks.RESTATED) == "1"
    assert due(one) == {}
    with pytest.raises(fmt.SaveError, match="saved already"):
        one.save()


def test_what_somebody_decided_is_to_save(one):
    read_late(one)
    same = suggestions(one)[0]["id"]
    acts = {
        "a date typed over the one read": (
            lambda: one.edit(one.photo, attrs={"date": "2026-01-02"}),
            {one.photo: "changed"},
        ),
        "a point moved, its country with it": (
            lambda: one.edit(one.quay, attrs={"lat": 1.5, "geo": {**HERE, "country": "Sylvania"}}),
            {one.quay: "changed"},
        ),
        "a source given": (
            lambda: one.call(
                "PATCH",
                "media",
                json={"path": one.path(one.photo), "source_url": "https://example.org/quay"},
            ),
            {one.photo: "changed"},
        ),
        "a suggestion accepted": (
            lambda: one.call("PATCH", f"links/{same}", json={"status": "confirmed"}),
            {"links": 1},
        ),
    }
    for said, (act, expected) in acts.items():
        act()
        assert due(one) == expected, said
        one.save()
        assert due(one) == {}, said
    # one that was saved while it waited, then turned down
    with_late = one.upload("again.png", fullcase._png((83, 61)))
    one.save()
    waiting = [link_["id"] for link_ in suggestions(one) if with_late in (link_["from"], link_["to"])]
    assert waiting and due(one) == {}
    one.call("DELETE", f"links/{waiting[0]}")
    assert due(one) == {"links": 1}


def test_a_joining_keeps_what_only_one_side_worked_out(client, one, tmp_path):
    place = link.read(one.case).place
    two = second(client, place, one, "Heron")
    two.late = one.late
    # each worked something out, and only one of them did anything
    read_late(two)
    satellite.set_geo(one.case, one.quay, HERE)
    two.edit(one.ship, label="Marigold II")
    two.save()
    one.get()
    assert due(one) == {}, "what came in is saved, and what was worked out here is nobody's work"
    item = next(item for item in one.case.list_media_items() if item["entity_id"] == one.late)
    assert item["dhash"] and item["enrich_version"] and one.entity(one.quay)["attrs"]["geo"] == HERE
    assert suggestions(one) == suggestions(two)

    # a suggestion accepted by one and another turned down go to the other, with the rest
    third = two.upload("again.png", fullcase._png((83, 61)))
    two.save()
    one.get()
    waiting = [one_["id"] for one_ in suggestions(one) if third in (one_["from"], one_["to"])]
    assert len(waiting) >= 2
    one.call("PATCH", f"links/{waiting[0]}", json={"status": "confirmed"})
    one.call("DELETE", f"links/{waiting[1]}")
    one.save()
    two.edit(one.ship, attrs={"notes": "blue hull"})
    two.save()
    assert two.join()["choices"] == []
    held = {one_["id"]: one_["provenance"]["status"] for one_ in two.case.list_links()}
    assert held[waiting[0]] == "confirmed" and waiting[1] not in held
    assert two.entity(one.quay)["attrs"]["geo"] == HERE
    two.save()
    one.get()
    alike(one.case, two.case)


def test_a_name_another_case_has_stays_on_this_computer(client, tmp_path, monkeypatch):
    analysts.apart(monkeypatch, one_name=False)
    place = analysts.drive(tmp_path)
    one = analysts.small_case(client, place)
    two = second(client, place, one, "Heron")
    names = lambda: (one.case.read()["name"], two.case.read()["name"])  # noqa: E731
    assert names() == ("Saltmere", "Saltmere 2") and due(two) == {}

    two.edit(one.ship, label="Marigold II")
    two.save()
    one.get()
    assert names() == ("Saltmere", "Saltmere 2") and due(two) == due(one) == {}

    # named by hand it counts and travels, though it was only "Saltmere 2" here
    client.patch(f"/api/cases/{two.id}", json={"name": "Dune"})
    assert due(two) == {"other": True}
    two.save()
    # and where another case has that name, this one keeps its own
    one.get()
    assert names() == ("Saltmere", "Dune") and due(one) == {}
    one.edit(one.ship, label="Marigold III")
    one.save()
    two.get()
    assert names() == ("Saltmere", "Dune") and due(two) == {}

    client.patch(f"/api/cases/{one.id}", json={"name": "Reef"})
    assert due(one) == {"other": True}
    one.save()
    # another computer would have no case of that name
    monkeypatch.setattr(Case, "name_taken", classmethod(lambda cls, name, **_: False))
    two.get()
    assert names() == ("Reef", "Reef") and due(two) == {}


def test_a_search_under_way_is_saved_as_stopped(client, one):
    finds = one.case.tool_root / layout.HORIZON_DIR / layout.HORIZON_FINDS_DIR
    finds.mkdir(parents=True, exist_ok=True)
    record = finds / "ridge.json"
    record.write_text(json.dumps({"status": "running", "found": None}), encoding="utf-8")
    one.save()
    two = second(client, link.read(one.case).place, one, "Heron")
    theirs = two.case.path / record.relative_to(one.case.path)
    assert json.loads(theirs.read_text(encoding="utf-8"))["status"] == "cancelled" and due(two) == {}
    assert json.loads(record.read_text(encoding="utf-8"))["status"] == "running", "it goes on where it runs"
