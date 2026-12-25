"""A wall as the case keeps it: its layout, its name, its revision, its preview and its delete.

What a wall shows of the case is `tests/test_wallscene.py`'s.
"""

from __future__ import annotations

import io
import json

import pytest
from PIL import Image

from azimut import layout
from azimut.engine import walls
from azimut.server import ProgramWrites
from azimut.workspace import Case


def _png(size=(120, 80), color=(200, 210, 220)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def owner(client):
    return client.post("/api/cases", json={"name": "Orsenia"}).json()["id"]


def entity(client, owner, type_, label, **attrs):
    made = client.post(f"/api/cases/{owner}/entities", json={"type": type_, "label": label, "attrs": attrs})
    assert made.status_code == 200, made.text
    return made.json()["id"]


def save(client, owner, title="Front north", spec=None, **body):
    return client.post(f"/api/cases/{owner}/walls", json={"title": title, "spec": spec or {}, **body})


def load(client, owner, name):
    return client.get(f"/api/cases/{owner}/walls/{name}")


# -- keeping one -------------------------------------------------------------------------


def test_a_wall_keeps_its_layout_and_files_an_entity(client, owner):
    radko = entity(client, owner, "person", "Radko Vescar")
    spec = {
        "view": "people", "day": "2026-03-14",
        "people": {
            "cards": {radko: {"x": 10.5, "y": -4, "auto": True}},
            "groups": [{"id": "g_1", "name": "Family", "of": [radko, "f_1"], "tint": "teal"}],
            "free": [{"id": "f_1", "kind": "theory", "state": "leading", "text": "He was not alone", "x": 0, "y": 90, "w": 220}],
            "lines": [{"id": "l_1", "from": "f_1", "to": radko, "text": "same car", "side": -1}],
            "hidden": ["l_9"],
        },
        "show": {"faces": True, "sure": [3, 2]}, "camera": {"people": {"x": 0, "y": 0, "k": 1.25}},
    }
    saved = save(client, owner, spec=spec)
    assert saved.status_code == 200, saved.text
    assert (saved.json()["name"], saved.json()["revision"], saved.json()["spec_path"]) == ("Front north", 1, ".walls/Front north.json")
    kept = load(client, owner, "Front north").json()
    assert kept["title"] == "Front north" and kept["revision"] == 1
    for part, held in spec["people"].items():
        assert kept["spec"]["people"][part] == held
    assert kept["spec"]["day"] == "2026-03-14" and kept["spec"]["show"] == spec["show"]
    assert kept["spec"]["camera"] == spec["camera"]
    filed = Case.open(owner).find_entity(attr="spec", value=".walls/Front north.json")
    assert (filed["type"], filed["label"]) == ("wall", "Front north")
    listed = client.get(f"/api/cases/{owner}/walls").json()
    assert [(row["name"], row["view"], row["cards"], row["units"], row["thumb"]) for row in listed] == [("Front north", "people", 1, 0, None)]


def test_a_program_files_a_wall_with_no_place_for_its_cards(client, owner):
    radko = entity(client, owner, "person", "Radko Vescar")
    spec = {"view": "people", "people": {"cards": {radko: {}}, "free": [{"id": "f_1", "kind": "theory", "text": "He was not alone"}]}}
    assert save(client, owner, spec=spec).status_code == 200
    kept = load(client, owner, "Front north").json()["spec"]["people"]
    assert kept["cards"] == {radko: {"x": None, "y": None, "auto": False}}
    assert (kept["free"][0]["x"], kept["free"][0]["y"]) == (None, None)
    assert [(row["cards"], row["revision"]) for row in client.get(f"/api/cases/{owner}/walls").json()] == [(1, 1)]
    # half a place is a mistake, not a card to lay out
    assert save(client, owner, spec={"people": {"cards": {radko: {"x": 4}}}}).status_code == 422


def test_notes_stand_on_the_two_drawn_readings_too(client, owner):
    brigade = entity(client, owner, "organization", "12th Brigade")
    spec = {"orbat": {"notes": [{"id": "n_1", "text": "Seen without its tanks", "on": brigade}, {"id": "n_2", "text": "Check the badge"}]},
            "family": {"notes": [{"id": "n_3", "text": "Two weddings?"}]}}
    assert save(client, owner, spec=spec).status_code == 200
    kept = load(client, owner, "Front north").json()["spec"]
    assert kept["orbat"]["notes"] == [{"id": "n_1", "text": "Seen without its tanks", "on": brigade}, {"id": "n_2", "text": "Check the badge", "on": None}]
    assert kept["family"]["notes"] == [{"id": "n_3", "text": "Two weddings?", "on": None, "x": 0.0, "y": 0.0}]
    assert save(client, owner, spec={"orbat": {"notes": [{"id": "n_1", "text": "x" * 2001}]}}).status_code == 422
    assert save(client, owner, spec={"family": {"notes": [{"id": "n_1", "x": 1e9}]}}).status_code == 422


def test_a_field_this_version_does_not_know_is_left_out_and_the_rest_is_kept(client, owner):
    saved = save(client, owner, spec={"view": "orbat", "later": 1, "people": {"cards": {"e_1": {"x": 1, "y": 2, "tilt": 3}}}})
    assert saved.status_code == 200, saved.text
    spec = load(client, owner, "Front north").json()["spec"]
    assert "later" not in spec
    assert spec["people"]["cards"] == {"e_1": {"x": 1.0, "y": 2.0, "auto": False}}


@pytest.mark.parametrize("spec", [
    {"view": "map"},
    {"day": "2026-02-30"},
    {"day": "2026-W01-1"},
    {"people": {"cards": {"e_1": {"x": 1e9, "y": 0}}}},
    {"people": {"cards": {"../e_1": {"x": 0, "y": 0}}}},
    {"people": {"free": [{"id": "f_1", "kind": "note", "text": "x" * (walls.MAX_WORDS + 1), "x": 0, "y": 0}]}},
    {"people": {"free": [{"id": "f_1", "kind": "theory", "state": "proved", "text": "He was not alone", "x": 0, "y": 0}]}},
    {"people": {"lines": [{"id": "l_1", "from": "a", "to": "b", "side": 4}]}},
    {"orbat": {"sides": {"e_1": "red"}}},
    {"orbat": {"roots": [f"e_{n}" for n in range(walls.MAX_ROOTS + 1)]}},
    {"orbat": {"order": {f"p_{n}": [f"e_{k}" for k in range(100)] for n in range(walls.MAX_UNITS // 100 + 1)}}},
    {"show": {"a": "x" * walls.MAX_LOOK_CHARS}},
    {"camera": {"a": {"b": {"c": {"d": {"e": {"f": 1}}}}}}},
])
def test_what_a_wall_never_holds_is_refused(client, owner, spec):
    assert save(client, owner, spec=spec).status_code == 422
    assert client.get(f"/api/cases/{owner}/walls").json() == []


def test_a_body_past_the_bound_is_refused_before_it_is_read(client, owner, monkeypatch):
    monkeypatch.setattr("azimut.api.walls.MAX_WALL_BODY_BYTES", 200)
    assert save(client, owner, spec={"people": {"cards": {f"e_{n}": {"x": n, "y": 0} for n in range(40)}}}).status_code == 413


# -- its name ----------------------------------------------------------------------------


def test_a_new_wall_takes_the_next_free_name_whatever_its_case(client, owner):
    assert save(client, owner, "Front").json()["name"] == "Front"
    assert save(client, owner, "front").json()["name"] == "front 2"
    # what Windows refuses in a file name is replaced, and an empty title still has a name
    assert save(client, owner, "North: day/night?").json()["name"] == "North_ day_night_"
    assert save(client, owner, "   ").json()["name"] == "Wall"
    assert save(client, owner, "con").json()["name"] == "_con"


def test_a_new_title_renames_the_wall_its_preview_and_its_entity(client, owner):
    save(client, owner, "Front")
    thumb = client.put(f"/api/cases/{owner}/walls/Front/thumb", files={"file": ("w.png", _png(), "image/png")})
    assert thumb.json() == {"thumb": ".walls/Front.webp"}
    figure = client.post(f"/api/cases/{owner}/walls/Front/figure", files={"frame": ("w.png", _png(), "image/png")},
                         data={"filename": "Front", "day": "2026-03-14", "view": "orbat"}).json()
    renamed = save(client, owner, "Front south", name="Front", revision=1).json()
    assert (renamed["name"], renamed["revision"]) == ("Front south", 2)
    assert load(client, owner, "Front").status_code == 404
    row = client.get(f"/api/cases/{owner}/walls").json()[0]
    assert (row["name"], row["thumb"]) == ("Front south", ".walls/Front south.webp")
    case = Case.open(owner)
    assert case.find_entity(attr="spec", value=".walls/Front south.json")["label"] == "Front south"
    # the picture filed from it opens it still
    assert case.get_entity(figure["entity"])["attrs"]["wall_spec"] == ".walls/Front south.json"
    # a change of case alone is the same wall
    assert save(client, owner, "front south", name="Front south").json()["name"] == "front south"
    assert len(client.get(f"/api/cases/{owner}/walls").json()) == 1


def test_renaming_it_from_its_details_moves_the_wall(client, owner):
    save(client, owner, "Front")
    ident = Case.open(owner).find_entity(attr="spec", value=".walls/Front.json")["id"]
    assert client.patch(f"/api/cases/{owner}/entities/{ident}", json={"label": "Rear"}).status_code == 200
    assert load(client, owner, "Rear").json()["title"] == "Rear"


def test_a_taken_name_is_refused_and_leaves_both_walls(client, owner):
    save(client, owner, "Front")
    save(client, owner, "Rear")
    taken = save(client, owner, "FRONT", name="Rear")
    assert taken.status_code == 409 and "already uses that name" in taken.json()["detail"]
    client.delete(f"/api/cases/{owner}/walls/Front")
    trashed = save(client, owner, "Front", name="Rear")
    assert trashed.status_code == 409 and "Trash" in trashed.json()["detail"]
    assert save(client, owner, "Front").json()["name"] == "Front 2"


# -- its revision ------------------------------------------------------------------------


def test_a_save_over_a_newer_revision_is_refused(client, owner):
    first = save(client, owner).json()
    second = save(client, owner, spec={"view": "orbat"}, name=first["name"], revision=first["revision"])
    assert second.json()["revision"] == 2
    stale = save(client, owner, spec={"view": "family"}, name=first["name"], revision=first["revision"])
    assert stale.status_code == 409
    assert load(client, owner, first["name"]).json()["spec"]["view"] == "orbat"
    # a stale save that also renames moves nothing
    assert save(client, owner, "Elsewhere", name=first["name"], revision=1).status_code == 409
    assert load(client, owner, first["name"]).status_code == 200
    # naming none writes over whatever is there, as a program that means to does
    assert save(client, owner, spec={"view": "family"}, name=first["name"]).json()["revision"] == 3


def test_saving_a_wall_that_is_gone_is_not_a_new_one(client, owner):
    save(client, owner)
    client.delete(f"/api/cases/{owner}/walls/Front north")
    assert save(client, owner, name="Front north", revision=1).status_code == 404
    assert client.get(f"/api/cases/{owner}/walls").json() == []


# -- copies, the Trash, a delete's preview -----------------------------------------------


def test_a_copy_stands_on_its_own_with_its_preview(client, owner):
    save(client, owner, spec={"view": "family"})
    client.put(f"/api/cases/{owner}/walls/Front north/thumb", files={"file": ("w.png", _png(), "image/png")})
    copied = client.post(f"/api/cases/{owner}/walls/Front north/duplicate").json()
    assert (copied["name"], copied["revision"]) == ("Front north copy", 1)
    save(client, owner, "Front north copy", spec={"view": "orbat"}, name="Front north copy")
    assert load(client, owner, "Front north").json()["spec"]["view"] == "family"
    assert {row["name"]: row["thumb"] for row in client.get(f"/api/cases/{owner}/walls").json()} == {
        "Front north": ".walls/Front north.webp", "Front north copy": ".walls/Front north copy.webp"}
    assert client.post(f"/api/cases/{owner}/walls/Nowhere/duplicate").status_code == 404


def test_a_deleted_wall_comes_back_from_the_trash_and_the_case_keeps_its_people(client, owner):
    radko = entity(client, owner, "person", "Radko Vescar")
    save(client, owner, spec={"people": {"cards": {radko: {"x": 1, "y": 2}}}})
    client.put(f"/api/cases/{owner}/walls/Front north/thumb", files={"file": ("w.png", _png(), "image/png")})
    gone = client.delete(f"/api/cases/{owner}/walls/Front north").json()
    assert gone["trash"]
    assert load(client, owner, "Front north").status_code == 404
    assert client.delete(f"/api/cases/{owner}/walls/Front north").status_code == 404
    assert Case.open(owner).get_entity(radko) is not None
    back = client.post(f"/api/cases/{owner}/trash/{gone['trash']}/restore")
    assert back.status_code == 200, back.text
    assert load(client, owner, "Front north").json()["spec"]["people"]["cards"][radko]["x"] == 1
    assert client.get(f"/api/cases/{owner}/walls").json()[0]["thumb"] == ".walls/Front north.webp"


def test_deleting_what_stands_on_a_wall_says_so(client, owner):
    radko = entity(client, owner, "person", "Radko Vescar")
    brigade = entity(client, owner, "organization", "12th Brigade")
    battalion = entity(client, owner, "organization", "3rd Battalion")
    save(client, owner, spec={
        "people": {"cards": {radko: {"x": 0, "y": 0}}, "groups": [{"id": "g_1", "of": [radko]}]},
        "orbat": {"roots": [brigade], "loose": [battalion], "folds": {radko: True}}, "family": {"roots": [radko]},
    })

    def touched(ident):
        answer = client.post(f"/api/cases/{owner}/delete-impact", json={"ids": [ident]}).json()
        return {row["label"]: row["how"] for row in answer["touched"]}

    assert touched(radko) == {"Front north": ["has a card of it", "draws its family tree"]}
    assert touched(brigade) == touched(battalion) == {"Front north": ["draws it with its units"]}
    # the wall itself, asked by its name, leaves nothing behind
    asked = client.post(f"/api/cases/{owner}/delete-impact", json={"named": [{"tool": "wall", "name": "Front north"}]}).json()
    assert not any(asked["counts"].values())


def test_a_merged_card_is_followed_and_a_deleted_one_keeps_its_place(client, owner):
    radko, vescar, oren = (entity(client, owner, "person", name) for name in ("Radko Vescar", "R. Vescar", "Oren Falk"))
    save(client, owner, spec={"people": {
        "cards": {vescar: {"x": 5, "y": 6}, oren: {"x": 7, "y": 8}},
        "groups": [{"id": "g_1", "of": [vescar, oren]}],
        "lines": [{"id": "l_1", "from": vescar, "to": oren}],
    }, "orbat": {"order": {vescar: [oren, vescar]}, "notes": [{"id": "n_1", "text": "Who feeds them?", "on": vescar}]},
        "family": {"roots": [vescar], "folds": {vescar: True}, "notes": [{"id": "n_2", "text": "Ask the aunt", "on": oren, "x": 4, "y": 9}]}})
    merged = client.post(f"/api/cases/{owner}/entities/{radko}/merge", json={"other": vescar})
    assert merged.status_code == 200, merged.text
    client.delete(f"/api/cases/{owner}/entities/{oren}")
    spec = load(client, owner, "Front north").json()["spec"]
    assert spec["people"]["cards"][radko]["x"] == 5 and vescar not in spec["people"]["cards"]
    assert spec["people"]["cards"][oren]["x"] == 7
    assert spec["people"]["groups"][0]["of"] == [radko, oren]
    assert (spec["people"]["lines"][0]["from"], spec["people"]["lines"][0]["to"]) == (radko, oren)
    assert spec["orbat"]["order"] == {radko: [oren, radko]}
    assert spec["orbat"]["notes"] == [{"id": "n_1", "text": "Who feeds them?", "on": radko}]
    assert spec["family"] == {"roots": [radko], "folds": {radko: True}, "notes": [{"id": "n_2", "text": "Ask the aunt", "on": oren, "x": 4.0, "y": 9.0}]}


# -- its picture -------------------------------------------------------------------------


def test_a_picture_of_a_wall_is_filed_once_per_day_reading_and_key(client, owner):
    save(client, owner)

    def figure(**data):
        return client.post(f"/api/cases/{owner}/walls/Front north/figure", files={"frame": ("w.png", _png(), "image/png")},
                           data={"filename": "Front north", "view": "orbat", "day": "2026-03-14", "key": "light", "reuse": "true", **data})

    first = figure().json()
    assert first["reused"] is False
    assert figure().json() == {"path": first["path"], "entity": first["entity"], "reused": True}
    assert figure(day="2026-03-15").json()["entity"] != first["entity"]
    assert figure(key="dark").json()["entity"] != first["entity"]
    filed = Case.open(owner).get_entity(first["entity"])["attrs"]
    assert (filed["wall_spec"], filed["wall_day"], filed["wall_view"]) == (".walls/Front north.json", "2026-03-14", "orbat")
    sidecar = json.loads(Case.open(owner).resolve_inside(layout.sidecar_rel(first["path"])).read_text(encoding="utf-8"))
    assert (sidecar["source"]["type"], sidecar["source"]["wall"]) == ("wall", ".walls/Front north.json")
    assert figure(day="yesterday").status_code == 422
    assert client.post(f"/api/cases/{owner}/walls/Nowhere/figure", files={"frame": ("w.png", _png(), "image/png")},
                       data={"filename": "x"}).status_code == 404


def test_a_preview_that_is_no_picture_is_refused(client, owner):
    save(client, owner)
    assert client.put(f"/api/cases/{owner}/walls/Front north/thumb", files={"file": ("w.png", b"nope", "image/png")}).status_code == 400
    assert client.put(f"/api/cases/{owner}/walls/Nowhere/thumb", files={"file": ("w.png", _png(), "image/png")}).status_code == 404


def test_a_program_reading_a_scene_is_not_told_as_a_write():
    assert ProgramWrites.only_reads("POST", ["api", "cases", "c", "walls", "scene"])
    assert not ProgramWrites.only_reads("POST", ["api", "cases", "c", "walls"])


def test_a_wall_file_that_is_not_one_is_not_listed(client, owner):
    case = Case.open(owner)
    save(client, owner)
    folder = case.subdir(layout.WALLS_DIR)
    (folder / "broken.json").write_text("{", encoding="utf-8")
    (folder / "other.json").write_text('{"azimut_wall": 99, "spec": {}}', encoding="utf-8")
    (folder / "doctored.json").write_text('{"azimut_wall": 1, "spec": {"people": {"cards": {"e": {"x": "far"}}}}}', encoding="utf-8")
    assert load(client, owner, "broken").status_code == 404
    assert load(client, owner, "other").status_code == 404
    assert load(client, owner, "doctored").status_code == 422
    assert client.get(f"/api/cases/{owner}/walls").status_code == 200
