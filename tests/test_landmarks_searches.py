"""A Landmarks search kept in the case: saved, listed, reopened, named, trashed and carried.

No map data and no network: a saved search is its clues, its area and what was found, and the
heatmap is scored again when it is reopened.
"""

from __future__ import annotations

import io
import json

import pytest
from PIL import Image

from azimut import layout
from azimut.engine import bundles, renames
from azimut.engine import media as media_engine
from azimut.engine.landmarks import searches
from azimut.workspace import Case

AREA = [[48.85, 2.29], [48.85, 2.31], [48.87, 2.31], [48.87, 2.29]]


def _case(client, name="Landmarks") -> str:
    return client.post("/api/cases", json={"name": name}).json()["id"]


def _photo(client, cid, filename="street.png", colour=(90, 110, 130)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (64, 48), colour).save(buf, "PNG")
    res = client.post(f"/api/cases/{cid}/media/upload", files={"file": (filename, io.BytesIO(buf.getvalue()), "image/png")})
    assert res.status_code == 200, res.text
    return res.json()["item"]["path"]


def _search(photo: str | None, **over) -> dict:
    spots = [{"lat": 48.86 + i * 1e-3, "lon": 2.30, "heading": 200 + i, "matched": 3 - (i > 2), "of": 3,
              "clues": [{"id": "c1", "ok": True}], "holds": []} for i in range(8)]
    return {
        "picture": None if photo is None else {"path": photo, "kind": "image", "title": "Street"},
        "lens": {"zoom": ["normal"], "fov": {"min": 50, "max": 85}},
        "clues": [
            {"id": "c1", "kind": "worship", "bearing": -12.5, "band": "mid", "click": {"u": 0.42, "v": 0.71}},
            {"id": "c2", "kind": "road", "side": "left", "band": "near"},
            {"id": "c3", "kind": "water", "bearing": 20, "seen": False, "sure": True, "distance_m": 900},
        ],
        "area": AREA,
        "laid": {"lat": 48.86, "lon": 2.30, "heading": 212},
        "summary": {"of": 3, "best": 3, "spots": spots},
        **over,
    }


def _clock(monkeypatch):
    """A clock a second further at each save, so newest first is a fact rather than a race."""
    ticks = iter(range(10, 60))
    monkeypatch.setattr(searches, "now", lambda: f"2026-12-03T10:00:{next(ticks):02d}Z")


def test_a_search_is_saved_listed_and_reopened_as_it_was(client, monkeypatch):
    _clock(monkeypatch)
    cid = _case(client)
    photo = _photo(client, cid)
    saved = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(photo))
    assert saved.status_code == 200, saved.text
    assert saved.json() == {
        "name": "Old town", "title": "Old town", "created_at": "2026-12-03T10:00:10Z",
        "updated_at": "2026-12-03T10:00:10Z", "picture": photo, "clues": 3, "of": 3, "best": 3,
        "spot": {"lat": 48.86, "lon": 2.30, "heading": 200, "matched": 3, "against": None, "of": 3},
        "created": True,
    }
    second = client.put(f"/api/cases/{cid}/landmarks/Harbour", json=_search(None, summary=None))
    assert second.status_code == 200, second.text

    listed = client.get(f"/api/cases/{cid}/landmarks").json()
    assert [row["name"] for row in listed] == ["Harbour", "Old town"]
    assert listed[0]["picture"] is None and listed[0]["spot"] is None

    opened = client.get(f"/api/cases/{cid}/landmarks/Old town").json()
    assert opened["name"] == "Old town" and opened["picture_here"] is True
    assert opened["picture"] == {"path": photo, "kind": "image", "time": None, "title": "Street"}
    assert opened["area"] == AREA
    assert opened["laid"] == {"lat": 48.86, "lon": 2.30, "heading": 212}
    assert opened["lens"] == {"zoom": ["normal"], "fov": {"min": 50, "max": 85}}
    assert [clue["id"] for clue in opened["clues"]] == ["c1", "c2", "c3"]
    assert opened["clues"][0]["click"] == {"u": 0.42, "v": 0.71}
    assert opened["clues"][2]["distance_m"] == 900
    # the summary keeps the first places and what each says of itself
    assert len(opened["summary"]["spots"]) == searches.SPOTS_KEPT
    assert set(opened["summary"]["spots"][0]) == set(searches.SPOT_FIELDS)

    case = Case.open(cid)
    rel = layout.landmark_search_rel("Old town")
    entity = case.find_entity(attr="spec", value=rel)
    assert entity["type"] == searches.TYPE and entity["label"] == "Old town"
    on_disk = json.loads(case.resolve_inside(rel).read_text(encoding="utf-8"))
    assert on_disk["azimut_landmarks"] == searches.VERSION


DRAWN = {"id": "d1", "kind": "road", "how": "photo", "on_eye": True, "mapped": "maybe",
         "shape": {"kind": "line", "points": [[0, -50], [0, 0], [10, 300]], "width": 7},
         "give": {"distance": 10, "angle": 6, "metres": 20},
         "trace": {"photo": [[0.5, 0.99], [0.51, 0.62]], "edge": [[0.8, 0.99], [0.56, 0.62]]}}
CAMERA = {"horizon": {"v": 0.42, "roll": -1.5, "give": 0.012}, "eye_height_m": 2.5, "eye": "vehicle"}
CHECKS = [{"lat": 48.861, "lon": 2.301, "clue": "d1", "verdict": "yes"},
          {"lat": 48.862, "lon": 2.302, "clue": "c1", "verdict": "no"}]


def test_a_drawn_search_keeps_its_drawing_camera_and_checks(client, monkeypatch):
    _clock(monkeypatch)
    cid = _case(client)
    body = _search(None, clues=[*_search(None)["clues"], DRAWN, {"id": "d2", "kind": "tower", "how": "plan",
                                                                 "shape": {"kind": "point", "points": [[-87, 492]]}}],
                   camera=CAMERA, checks=CHECKS)
    body["summary"]["spots"][0]["against"] = 1
    saved = client.put(f"/api/cases/{cid}/landmarks/Drawn", json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["clues"] == 5 and saved.json()["spot"]["against"] == 1
    opened = client.get(f"/api/cases/{cid}/landmarks/Drawn").json()
    assert opened["camera"] == CAMERA and opened["checks"] == CHECKS
    road = opened["clues"][3]
    assert road["how"] == "photo" and road["on_eye"] and road["mapped"] == "maybe"
    assert road["shape"] == {"kind": "line", "points": [[0, -50], [0, 0], [10, 300]], "width": 7}
    assert road["give"] == {"distance": 10, "angle": 6, "metres": 20}
    assert road["trace"] == DRAWN["trace"]
    tower = opened["clues"][4]
    assert tower["shape"] == {"kind": "point", "points": [[-87, 492]], "width": None} and tower["trace"] is None
    assert tower["give"] == {"distance": 2.0, "angle": 8.0, "metres": 15.0}
    # a clue clicked as before keeps its V1 fields, given the drawn ones' defaults
    assert opened["clues"][0]["how"] == "click" and opened["clues"][0]["bearing"] == -12.5


PATTERN = {"view": "nadir", "frame": {"width": 1280, "height": 720},
           "elements": [{"id": "e1", "kind": "road", "shape": {"kind": "line", "points": [[0.1, 0.5], [0.9, 0.45]]},
                         "width_m": 7}],
           "turn": {"deg": 30}}


def test_a_search_from_above_keeps_its_pattern_as_it_came(client):
    cid = _case(client)
    saved = client.put(f"/api/cases/{cid}/landmarks/From above", json=_search(None, mode="above", above=PATTERN))
    assert saved.status_code == 200, saved.text
    opened = client.get(f"/api/cases/{cid}/landmarks/From above").json()
    assert opened["mode"] == "above" and opened["above"] == PATTERN  # the width said as one number stays one
    # a pattern still being traced, with no element yet, is kept too
    started = {"view": "nadir", "frame": {"width": 1280, "height": 720}, "elements": []}
    assert client.put(f"/api/cases/{cid}/landmarks/Started", json=_search(None, mode="above", above=started)).status_code == 200
    assert client.get(f"/api/cases/{cid}/landmarks/Started").json()["above"] == started
    ground = client.get(f"/api/cases/{cid}/landmarks/From above").json()
    assert ground["camera"] is None


@pytest.mark.parametrize("over", [
    {"mode": "sky"},
    {"above": ["not", "an", "object"]},
    {"above": {**PATTERN, "elements": [{**PATTERN["elements"][0], "kind": "tower"}]}},
    {"above": {**PATTERN, "frame": {"width": 4, "height": 720}}},
    {"above": {"notes": "x" * 1_000_001}},
])
def test_a_pattern_from_above_is_bounded_and_checked(client, over):
    cid = _case(client)
    refused = client.put(f"/api/cases/{cid}/landmarks/From above", json=_search(None, **over))
    assert refused.status_code in (413, 422), refused.text


def test_a_pattern_from_above_holds_only_finite_numbers(client):
    cid = _case(client)
    body = '{"mode": "above", "above": {"view": "nadir", "frame": {"width": 1280, "height": NaN}, "elements": []}}'
    refused = client.put(f"/api/cases/{cid}/landmarks/From above", content=body,
                         headers={"Content-Type": "application/json"})
    assert refused.status_code == 422, refused.text


def test_a_horizon_keeps_its_give_and_may_stand_far_off_the_frame(client):
    cid = _case(client)
    for horizon in ({"v": -12.5, "roll": 3.0, "give": 0.25}, {"v": 0.5, "roll": 0.0, "give": 0.0}):
        camera = {"horizon": horizon, "eye_height_m": 1.6, "eye": "standing"}
        assert client.put(f"/api/cases/{cid}/landmarks/Tilted", json=_search(None, camera=camera)).status_code == 200
        assert client.get(f"/api/cases/{cid}/landmarks/Tilted").json()["camera"]["horizon"] == horizon
    # a horizon kept with no give reads back with the one the drawing pane gives a drawn horizon
    bare = {"horizon": {"v": 0.45, "roll": 0.0}, "eye_height_m": 1.6, "eye": "standing"}
    client.put(f"/api/cases/{cid}/landmarks/Bare", json=_search(None, camera=bare))
    assert client.get(f"/api/cases/{cid}/landmarks/Bare").json()["camera"]["horizon"]["give"] == 0.003


TOGETHER = {
    "items": [{"id": "m", "tag": "amenity=place_of_worship", "kind": "worship", "at_least": 2, "mapped": "auto", "off": False},
              {"id": "w", "kind": "water", "mapped": "maybe", "off": True},
              {"id": "t", "kind": "tower", "mapped": "surely", "off": False}],
    "radius_m": 400,
    "pairs": [{"a": "m", "b": "t", "within_m": 150}],
}


def test_a_search_by_pattern_is_saved_and_reopened_as_it_was(client):
    cid = _case(client)
    # a pattern's places face nowhere: its spots carry no heading
    summary = {"of": 4, "best": 3, "spots": [{"lat": 48.86, "lon": 2.30, "matched": 3, "against": 0, "of": 4}]}
    saved = client.put(f"/api/cases/{cid}/landmarks/Together", json=_search(None, mode="pattern", pattern=TOGETHER,
                                                                           summary=summary, clues=[]))
    assert saved.status_code == 200, saved.text
    assert saved.json()["spot"] == {"lat": 48.86, "lon": 2.30, "heading": None, "matched": 3, "against": 0, "of": 4}
    opened = client.get(f"/api/cases/{cid}/landmarks/Together").json()
    assert opened["mode"] == "pattern"
    # each item read with its defaults filled in
    items = [{"at_least": 1, **item} for item in TOGETHER["items"]]
    assert opened["pattern"] == {**TOGETHER, "items": items, "radius_m": 400.0}
    # saved again as it came back, it is the same search
    back = {key: opened[key] for key in ("picture", "lens", "clues", "area", "laid", "summary", "camera", "checks", "mode",
                                         "above", "pattern")}
    assert client.put(f"/api/cases/{cid}/landmarks/Together", json=back).status_code == 200
    assert client.get(f"/api/cases/{cid}/landmarks/Together").json()["pattern"] == opened["pattern"]
    # a pattern being made, with nothing in it yet, is kept too
    empty = {"items": [], "radius_m": 500, "pairs": []}
    assert client.put(f"/api/cases/{cid}/landmarks/Empty", json=_search(None, mode="pattern", pattern=empty)).status_code == 200


@pytest.mark.parametrize("pattern", [
    {"items": [{"id": "m", "kind": "castle"}]},
    {"items": [{"id": "m", "kind": "worship"}], "pairs": [{"a": "m", "b": "x", "within_m": 100}]},
    {"items": [{"id": "m", "kind": "worship"}, {"id": "m", "kind": "tower"}]},
    {"items": [{"id": "m", "kind": "water", "at_least": 3}]},
    {"items": [], "radius_m": 1},
    {"items": [{"id": f"i{i}", "kind": "road"} for i in range(31)]},
    ["not", "a", "pattern"],
])
def test_a_pattern_kept_is_read_as_the_pattern_search_reads_it(client, pattern):
    cid = _case(client)
    refused = client.put(f"/api/cases/{cid}/landmarks/Together", json=_search(None, mode="pattern", pattern=pattern))
    assert refused.status_code == 422, refused.text


def test_a_search_kept_before_drawing_reads_back_with_no_camera_and_no_checks(client):
    cid = _case(client)
    case = Case.open(cid)
    rel = layout.landmark_search_rel("Old")
    folder = case.subdir(layout.LANDMARKS_DIR)
    (folder / "Old.json").write_text(json.dumps({
        "azimut_landmarks": searches.VERSION, "title": "Old", "created_at": "2026-12-03T10:00:00Z",
        "updated_at": "2026-12-03T10:00:00Z", "picture": None, "lens": None, "area": AREA, "laid": None,
        "clues": [{"id": "c1", "kind": "worship", "bearing": -12.5, "band": "mid"}],
        "summary": {"of": 1, "best": 1, "spots": [{"lat": 48.86, "lon": 2.3, "heading": 10, "matched": 1, "of": 1}]},
    }), encoding="utf-8")
    case.add_entity(searches.TYPE, "Old", attrs={"spec": rel}, by=searches.PRODUCER)
    opened = client.get(f"/api/cases/{cid}/landmarks/Old")
    assert opened.status_code == 200, opened.text
    assert opened.json()["camera"] is None and opened.json()["checks"] == []
    assert opened.json()["mode"] == "ground" and opened.json()["above"] is None and opened.json()["pattern"] is None
    # and saved again as it came back, it is a search like any other
    back = {key: opened.json()[key] for key in ("picture", "lens", "clues", "area", "laid", "summary", "camera", "checks",
                                                 "mode", "above", "pattern")}
    again = client.put(f"/api/cases/{cid}/landmarks/Old", json=back)
    assert again.status_code == 200, again.text
    assert again.json()["spot"]["against"] is None


def test_saving_again_keeps_the_search_and_the_day_it_was_made(client, monkeypatch):
    _clock(monkeypatch)
    cid = _case(client)
    first = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(None)).json()
    again = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(None, clues=[]))
    assert again.status_code == 200, again.text
    assert again.json()["created"] is False
    assert again.json()["created_at"] == first["created_at"]
    assert again.json()["updated_at"] > first["updated_at"]
    assert again.json()["clues"] == 0
    assert [e["type"] for e in Case.open(cid).list_entities()].count(searches.TYPE) == 1


def test_a_new_search_takes_the_next_free_name(client):
    cid = _case(client)
    photo = _photo(client, cid)
    made = [client.post(f"/api/cases/{cid}/landmarks", json=_search(photo)).json()["name"] for _ in range(2)]
    assert made == ["Street landmarks", "Street landmarks 2"]
    titled = client.post(f"/api/cases/{cid}/landmarks", json={**_search(None), "title": "Bridge"})
    assert titled.json()["name"] == "Bridge"
    plain = client.post(f"/api/cases/{cid}/landmarks", json={})
    assert plain.status_code == 200, plain.text
    assert plain.json()["name"] == searches.FALLBACK


def test_names_answer_to_every_system_and_never_leave_the_folder(client):
    cid = _case(client)
    clean = client.put(f"/api/cases/{cid}/landmarks/Harbour⁩", json=_search(None))
    assert clean.status_code == 200, clean.text
    assert clean.json()["name"] == "Harbour"
    clash = client.put(f"/api/cases/{cid}/landmarks/harbour", json=_search(None))
    assert clash.status_code == 409
    assert clash.json()["detail"] == "Another search already uses that name."

    climbing = client.put(f"/api/cases/{cid}/landmarks/..%5C..%5Cescape", json=_search(None))
    assert climbing.status_code == 200, climbing.text
    case = Case.open(cid)
    folder = case.subdir(layout.LANDMARKS_DIR)
    assert sorted(path.name for path in folder.iterdir()) == ["Harbour.json", f"{climbing.json()['name']}.json"]
    assert not (case.tool_root / "escape.json").exists()


def test_a_picture_must_be_one_of_the_case(client):
    cid = _case(client)
    for path in ("media/nothing.png", "../../outside.png", "/etc/hostname"):
        refused = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(path))
        assert refused.status_code == 422, path
        assert refused.json()["detail"] == "The picture is not in the case."
    photo = _photo(client, cid)
    by_path = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(None, picture=photo))
    assert by_path.status_code == 200, by_path.text
    assert by_path.json()["picture"] == photo


@pytest.mark.parametrize("over", [
    {"lens": {"words": "x" * 5000}},
    {"area": AREA[:2]},
    {"summary": {"of": 2, "best": 3, "spots": []}},
    {"laid": {"lat": 48.86, "lon": 2.3, "heading": float("nan")}},
    {"clues": [{"id": "c1", "kind": "road"}]},
    {"clues": [{"id": "d1", "kind": "road", "how": "plan"}]},
    {"camera": {"eye_height_m": 1001}},
    {"camera": {"eye": "balloon"}},
    {"camera": {"horizon": {"v": 0.4, "roll": 50}}},
    {"camera": {"horizon": {"v": 0.4, "give": -0.01}}},
    {"camera": {"horizon": {"v": 0.4, "give": 0.26}}},
    {"camera": {"horizon": {"v": 51.0}}},
    {"checks": [{"lat": 48.86, "lon": 2.3, "clue": "c1", "verdict": "perhaps"}]},
    {"checks": [{"lat": 48.86, "lon": 2.3, "clue": "c1", "verdict": "yes"}] * 201},
])
def test_what_a_search_keeps_is_bounded_too(client, over):
    cid = _case(client)
    body = json.dumps(_search(None, **over))
    refused = client.put(f"/api/cases/{cid}/landmarks/Old town", content=body,
                         headers={"Content-Type": "application/json"})
    assert refused.status_code == 422, refused.text


def test_a_search_goes_to_the_trash_and_comes_back(client):
    cid = _case(client)
    photo = _photo(client, cid)
    client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(photo))
    deleted = client.delete(f"/api/cases/{cid}/landmarks/Old town")
    assert deleted.status_code == 200, deleted.text
    assert client.get(f"/api/cases/{cid}/landmarks/Old town").status_code == 404
    assert client.get(f"/api/cases/{cid}/landmarks").json() == []
    assert Case.open(cid).resolve_inside(photo).is_file()  # the picture it read stays

    # its name waits for the restore
    taken = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(None))
    assert taken.status_code == 409
    assert taken.json()["detail"] == "A search in the Trash uses that name."
    assert client.post(f"/api/cases/{cid}/landmarks", json={**_search(None), "title": "Old town"}).json()["name"] == "Old town 2"

    [group] = client.get(f"/api/cases/{cid}/trash").json()["groups"]
    restored = client.post(f"/api/cases/{cid}/trash/{group['id']}/restore")
    assert restored.status_code == 200, restored.text
    back = client.get(f"/api/cases/{cid}/landmarks/Old town")
    assert back.status_code == 200 and back.json()["picture"]["path"] == photo
    assert client.delete(f"/api/cases/{cid}/landmarks/Nothing here").status_code == 404


def test_the_picture_a_search_reads_is_a_use_its_delete_warns_about(client):
    cid = _case(client)
    photo = _photo(client, cid)
    spare = _photo(client, cid, "spare.png", (10, 200, 30))
    client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(photo))

    impact = client.post(f"/api/cases/{cid}/delete-impact", json={"paths": [photo]}).json()
    assert {row["label"]: row["how"] for row in impact["touched"]} == {"Old town": ["reads the landmarks it shows"]}
    unused = client.get(f"/api/cases/{cid}/media/page", params={"limit": 50, "unused": "true"}).json()
    assert [item["path"] for item in unused["items"]] == [spare]

    own = client.post(f"/api/cases/{cid}/delete-impact", json={"named": [{"tool": "landmarks", "name": "Old town"}]})
    assert own.status_code == 200, own.text
    assert [row["label"] for row in own.json()["cascade"]] == []
    assert own.json()["touched"] == []


def test_a_renamed_picture_is_followed_by_the_search(client):
    cid = _case(client)
    photo = _photo(client, cid)
    client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(photo))
    renamed = media_engine.update_media(Case.open(cid), photo, {"title": "Market street"})["path"]
    assert renamed != photo
    opened = client.get(f"/api/cases/{cid}/landmarks/Old town").json()
    assert opened["picture"]["path"] == renamed and opened["picture_here"] is True


def test_a_search_travels_in_the_case_s_bundle(client):
    cid = _case(client, "Carried landmarks")
    photo = _photo(client, cid)
    kept = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(photo)).json()
    exported = bundles.export_case(Case.open(cid))
    landed = bundles.import_into(Case.create(bundles.imported_name(cid)), exported)["case_id"]
    opened = client.get(f"/api/cases/{landed}/landmarks/Old town")
    assert opened.status_code == 200, opened.text
    assert opened.json()["picture_here"] is True
    assert client.get(f"/api/cases/{landed}/landmarks").json()[0]["created_at"] == kept["created_at"]
    assert Case.open(landed).find_entity(attr="spec", value=layout.landmark_search_rel("Old town"))["type"] == searches.TYPE


# -- renamed in place ---------------------------------------------------------------------------


def _entity(cid, name):
    return Case.open(cid).find_entity(attr="spec", value=layout.landmark_search_rel(name))


def test_a_search_renamed_there_and_back_stays_one_search(client):
    cid = _case(client)
    photo = _photo(client, cid)
    first = client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(photo)).json()
    ident = _entity(cid, "Old town")["id"]
    note = client.post(f"/api/cases/{cid}/notes", json={"title": "Lead", "content": "The old town search."}).json()["id"]
    linked = client.post(f"/api/cases/{cid}/links", json={"from_id": note, "to_id": ident, "type": "mentions"})
    assert linked.status_code == 200, linked.text

    there = client.put(f"/api/cases/{cid}/landmarks/Market", json={**_search(photo), "old": "Old town"})
    assert there.status_code == 200, there.text
    assert there.json()["name"] == "Market" and there.json()["created"] is False
    assert there.json()["created_at"] == first["created_at"]
    assert client.get(f"/api/cases/{cid}/landmarks/Old town").status_code == 404

    back = client.put(f"/api/cases/{cid}/landmarks/Old town", json={**_search(photo), "old": "Market"})
    assert back.status_code == 200, back.text
    assert [row["name"] for row in client.get(f"/api/cases/{cid}/landmarks").json()] == ["Old town"]
    assert client.get(f"/api/cases/{cid}/trash").json()["groups"] == []

    case = Case.open(cid)
    entity = _entity(cid, "Old town")
    assert entity["id"] == ident and entity["label"] == "Old town"
    assert [e["id"] for e in case.list_entities() if e["type"] == searches.TYPE] == [ident]
    assert any(link["from"] == note and link["type"] == "mentions" for link in case.links_of(ident))
    assert sorted(p.name for p in case.subdir(layout.LANDMARKS_DIR).iterdir()) == ["Old town.json"]
    assert not renames.record_journal(case).exists()


def test_a_change_of_case_alone_is_a_rename(client):
    cid = _case(client)
    client.put(f"/api/cases/{cid}/landmarks/Harbour", json=_search(None))
    ident = _entity(cid, "Harbour")["id"]
    lowered = client.put(f"/api/cases/{cid}/landmarks/harbour", json={**_search(None), "old": "Harbour"})
    assert lowered.status_code == 200, lowered.text
    assert lowered.json()["name"] == "harbour"
    case = Case.open(cid)
    assert sorted(p.name for p in case.subdir(layout.LANDMARKS_DIR).iterdir()) == ["harbour.json"]
    assert _entity(cid, "harbour")["id"] == ident and _entity(cid, "harbour")["label"] == "harbour"


def test_a_rename_never_lands_on_another_search(client):
    cid = _case(client)
    for name in ("Old town", "Market", "Bridge"):
        client.put(f"/api/cases/{cid}/landmarks/{name}", json=_search(None))
    assert client.delete(f"/api/cases/{cid}/landmarks/Bridge").status_code == 200

    for target, said in (("Market", "Another search already uses that name."),
                         ("market", "Another search already uses that name."),
                         ("Bridge", "A search in the Trash uses that name.")):
        refused = client.put(f"/api/cases/{cid}/landmarks/{target}", json={**_search(None), "old": "Old town"})
        assert refused.status_code == 409, target
        assert refused.json()["detail"] == said
    missing = client.put(f"/api/cases/{cid}/landmarks/Quay", json={**_search(None), "old": "Nowhere"})
    assert missing.status_code == 404
    climbing = client.put(f"/api/cases/{cid}/landmarks/Quay", json={**_search(None), "old": "../Market"})
    assert climbing.status_code == 404
    for old in ("", "x" * (layout.MAX_TITLE + 1)):
        assert client.put(f"/api/cases/{cid}/landmarks/Quay", json={**_search(None), "old": old}).status_code == 422
    assert sorted(row["name"] for row in client.get(f"/api/cases/{cid}/landmarks").json()) == ["Market", "Old town"]


def test_a_search_renamed_from_details_moves_its_record(client):
    cid = _case(client)
    client.put(f"/api/cases/{cid}/landmarks/Old town", json=_search(None))
    ident = _entity(cid, "Old town")["id"]
    renamed = client.patch(f"/api/cases/{cid}/entities/{ident}", json={"label": "Market"})
    assert renamed.status_code == 200, renamed.text
    opened = client.get(f"/api/cases/{cid}/landmarks/Market")
    assert opened.status_code == 200 and opened.json()["title"] == "Market"
    assert _entity(cid, "Market")["id"] == ident


# -- the lens, kept as the photo pane writes it --------------------------------------------------


@pytest.mark.parametrize("lens", ['{"fov": NaN}', '{"fov": {"min": 50, "max": Infinity}}', '{"zoom": ["x1", -Infinity]}'])
def test_a_lens_holds_only_finite_numbers(client, lens):
    cid = _case(client)
    for method, url in (("PUT", f"/api/cases/{cid}/landmarks/Old town"), ("POST", f"/api/cases/{cid}/landmarks")):
        refused = client.request(method, url, content='{"lens": %s}' % lens, headers={"Content-Type": "application/json"})
        assert refused.status_code == 422, refused.text
    assert client.get(f"/api/cases/{cid}/landmarks").json() == []


def test_a_search_too_big_to_keep_is_refused_before_it_is_read(client):
    from azimut.api import landmarks as api

    cid = _case(client)
    body = json.dumps({"lens": {"words": "x" * api.MAX_SEARCH_BODY_BYTES}})
    for method, url in (("PUT", f"/api/cases/{cid}/landmarks/Old town"), ("POST", f"/api/cases/{cid}/landmarks")):
        refused = client.request(method, url, content=body, headers={"Content-Type": "application/json"})
        assert refused.status_code == 413, refused.text
    # the largest search the fields allow still passes the limit, every clue and traced element holding a query
    from azimut.engine.landmarks import qlrun

    query = ("node[amenity=place_of_worship];\n" * 300)[:qlrun.THING_TEXT_MAX]
    widest = _search(None, clues=[
        {"id": f"c{i}", "kind": "buildings", "bearing": -179.123456789, "slack": 44.123456789, "distance_m": 19999.123456789,
         "query": query,
         "click": {"u": 0.123456789012, "v": 0.987654321098}, "how": "photo",
         "give": {"distance": 9.123456789, "angle": 44.123456789, "metres": 499.123456789}, "mapped": "surely",
         "trace": {"photo": [[-0.123456789012, 1.987654321098]] * 200, "edge": [[-0.123456789012, 1.987654321098]] * 200},
         "shape": {"kind": "polygon", "points": [[-19999.123456789012, 19999.123456789012]] * 200}}
        for i in range(30)
    ], camera={"horizon": {"v": -0.123456789012, "roll": -44.123456789}, "eye_height_m": 999.123456789, "eye": "drone"},
        checks=[{"lat": -89.123456789012, "lon": -179.123456789012, "clue": "c" * 40, "verdict": "yes"}] * 200,
        mode="above", above={"view": "oblique", "frame": {"width": 20000, "height": 20000}, "tilt_deg": 44.123456789,
                             "horizon": {"v": -2.123456789012, "roll": -44.123456789},
                             "lens": {"hfov_deg": 149.123456789}, "height_m": [1.123456789, 19999.123456789],
                             "scale": {"metres_per_px_min": 0.123456789, "metres_per_px_max": 9.123456789},
                             "turn": {"deg": -359.123456789, "give_deg": 179.123456789},
                             "elements": [{"id": f"{i:040d}", "kind": "water", "width": 0.123456789012,
                                           "width_m": [0.5123456789, 199.123456789], "query": query,
                                           "mapped": "maybe",
                                           "shape": {"kind": "line", "points": [[-0.0412345678901, 1.0412345678901]] * 200}}
                                          for i in range(60)]},
        area=[[48.85 + i * 1e-6, 2.29 + (i % 2) * 0.01 + i * 1e-9] for i in range(100)], lens={"w": "x" * 3900},
        picture={"path": "m" * 1000, "kind": "video", "time": 1234567.123456789, "title": "t" * 300},
        summary={"of": 30, "best": 30, "spots": [
            {"lat": -89.123456789012, "lon": -179.123456789012, "heading": -359.123456789, "matched": 30, "of": 30},
        ] * 100})
    assert len(json.dumps(widest)) < api.MAX_SEARCH_BODY_BYTES
    assert len(json.dumps(widest["above"])) < api.ABOVE_MAX_CHARS


def test_a_search_from_above_keeps_a_summary_of_more_elements_than_clues(client):
    from azimut.api import landmarks as api
    from azimut.api import landmarks_above

    cid = _case(client)
    many = landmarks_above.ELEMENTS_MAX
    assert api.CLUES_MAX < many <= api.COUNT_MAX
    spots = [{"lat": 48.86, "lon": 2.30, "heading": 10, "matched": many - 1, "of": many}]
    summary = {"of": many, "best": many - 1, "spots": spots}
    above = {**PATTERN, "elements": [{**PATTERN["elements"][0], "id": f"e{i}"} for i in range(many)]}
    saved = client.put(f"/api/cases/{cid}/landmarks/Wide", json=_search(None, mode="above", above=above, summary=summary))
    assert saved.status_code == 200, saved.text
    assert saved.json()["of"] == many and saved.json()["spot"]["matched"] == many - 1
    # from the ground a summary still counts no more clues than a search holds
    ground = client.put(f"/api/cases/{cid}/landmarks/Ground", json=_search(None, summary={"of": api.CLUES_MAX + 1, "best": 1}))
    assert ground.status_code == 422, ground.text
    over = client.put(f"/api/cases/{cid}/landmarks/Over", json=_search(None, mode="above", summary={"of": many + 1, "best": 1}))
    assert over.status_code == 422, over.text
