"""Landmarks' routes for tags, the things shown on the map, country packs and clues switched off
(api/landmarks.py, api/landmarks_above.py), over the made-up world: no network, and what the edge refuses."""

from __future__ import annotations

import pytest

import landmarksworld as world
import test_landmarks_tags as tagged_world
from azimut.api import landmarks as api
from azimut.engine import peaks
from azimut.engine.landmarks import data, features, pack
from azimut.engine.landmarks import tags as t

AREA = [list(corner) for corner in world.AREA]


@pytest.fixture()
def loaded(client, monkeypatch):
    """The made-up world loaded through the routes; the network refused afterwards."""
    data.forget()
    t.forget()
    features.forget()
    pack.forget()
    api._HELD.clear()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    monkeypatch.setattr(peaks, "fetch_vector_tile", lambda z, x, y: (tagged_world.tile(z, x, y), world.TEMPLATE))
    monkeypatch.setattr(data, "_base_fetch", tagged_world.base)
    started = client.post("/api/landmarks/prepare", json={"area": AREA})
    assert started.status_code == 200, started.text
    assert data.wait_idle()
    world.offline(monkeypatch)
    yield started.json()["id"]
    data.forget()
    t.forget()
    features.forget()
    pack.forget()
    api._HELD.clear()


def _clue(**over):
    return {"id": "c1", "kind": "worship", "bearing": 0, "slack": 4, "band": "mid", **over}


def _score(client, prepared, clues):
    return client.post("/api/landmarks/score", json={"prepared": prepared, "area": AREA, "clues": clues})


def test_the_catalogue_lists_the_tiles_tags_and_the_pack_s(client):
    said = client.get("/api/landmarks/tags/catalogue")
    assert said.status_code == 200
    body = said.json()
    by = {row["tag"]: row for row in body["tags"]}
    assert by["religion=muslim"] == {**t.get("religion=muslim").json()}
    assert by["man_made=mast"]["source"] == t.PACK and body["groups"] == list(t.GROUPS)
    assert set(by["power=line"]) == {"tag", "label", "group", "kind", "reads_as", "geometry", "synonyms", "source",
                                     "osm", "trusted"}


def test_an_area_s_tags_are_counted_from_the_disk(client, loaded):
    said = client.get(f"/api/landmarks/tags/{loaded}")
    assert said.status_code == 200, said.text
    body = said.json()
    by = {row["tag"]: row for row in body["tags"]}
    assert by["religion=christian"]["count"] == 1 and by["power=line"]["km"] > 0
    assert body["pack"]["state"] == "none" and body["pack"]["offer"] == "an OpenStreetMap country pack"
    assert body["within_km"] == round(data.DETAIL_MARGIN_M / 1000, 1) and body["note"] == t.NOTE
    assert client.get("/api/landmarks/tags/nowhere").status_code == 409
    assert client.get("/api/landmarks/tags/../x").status_code in (404, 422)


def test_a_tagged_clue_is_scored_on_its_tag(client, loaded):
    mosque = _score(client, loaded, [_clue(tag="religion=muslim")])
    assert mosque.status_code == 200, mosque.text
    assert mosque.json()["spots"][0]["clues"][0]["why"].startswith("A mosque")
    church = _score(client, loaded, [_clue(tag="religion=christian")])
    assert church.json()["spots"][0]["clues"][0]["why"].startswith("A church")
    mast = _score(client, loaded, [_clue(kind="tower", tag="man_made=mast")])
    assert mast.status_code == 200, mast.text
    assert mast.json()["unloaded"] == [
        {"id": "c1", "says": "Masts aren't in the map tiles: an OpenStreetMap country pack has them."}]


@pytest.mark.parametrize(("tag", "kind", "said"), [
    ("religion=muslim", "tower", "is read as worship"),
    ("man made=mast", "tower", "Tag holds characters it cannot take"),
    ("=mast", "tower", "Tag holds characters it cannot take"),
    ("k=" + "v" * 300, "tower", "Tag is too long"),
])
def test_a_tag_that_is_not_one_is_refused_before_the_score(client, loaded, tag, kind, said):
    refused = _score(client, loaded, [_clue(kind=kind, tag=tag)])
    assert refused.status_code == 422
    assert said in refused.text


def test_a_clue_switched_off_is_kept_and_left_out(client, loaded):
    both = _score(client, loaded, [_clue(off=True), _clue(id="c2", tag="religion=muslim")])
    assert both.status_code == 200, both.text
    assert both.json()["of"] == 1 and [c["id"] for c in both.json()["spots"][0]["clues"]] == ["c2"]
    none = _score(client, loaded, [_clue(off=True)])
    assert none.status_code == 422 and none.json()["detail"] == api.ALL_OFF
    closer = client.post("/api/landmarks/closer", json={"clues": [_clue(off=True)],
                                                        "spots": [{"lat": 13.605, "lon": 44.005, "heading": 0}]})
    assert closer.status_code == 422 and closer.json()["detail"] == api.ALL_OFF
    case = client.post("/api/cases", json={"name": "Off"}).json()["id"]
    saved = client.post(f"/api/cases/{case}/landmarks",
                        json={"title": "Kept", "clues": [_clue(off=True, tag="religion=muslim")]})
    assert saved.status_code == 200, saved.text
    opened = client.get(f"/api/cases/{case}/landmarks/{saved.json()['name']}").json()
    assert opened["clues"][0]["off"] is True and opened["clues"][0]["tag"] == "religion=muslim"


def test_a_traced_element_switched_off_is_left_out_of_the_search_from_above(client, loaded):
    def element(ident: str, off: bool) -> dict:
        return {"id": ident, "kind": "road", "shape": {"kind": "line", "points": [[0.1, 0.5], [0.9, 0.5]]},
                "off": off}

    body = {"prepared": loaded, "area": AREA,
            "pattern": {"frame": {"width": 1000, "height": 800}, "elements": [element("e1", True)],
                        "scale": {"metres_per_px_min": 0.5, "metres_per_px_max": 1.0}}}
    refused = client.post("/api/landmarks/above", json=body)
    assert refused.status_code == 422 and "switched off" in refused.json()["detail"]
    from azimut.api import landmarks_above

    pattern = landmarks_above.PatternIn.model_validate({**body["pattern"], "elements": [element("e1", True),
                                                                                       element("e2", False)]})
    assert [e.id for e in pattern.to_pattern().elements] == ["e2"]


def test_the_map_shows_a_kind_or_a_tag(client, loaded):
    roads = client.get(f"/api/landmarks/features/{loaded}", params={"kind": "road"})
    assert roads.status_code == 200, roads.text
    assert roads.json()["type"] == "FeatureCollection" and roads.json()["count"] >= 2
    mosque = client.get(f"/api/landmarks/features/{loaded}", params={"tag": "religion=muslim"}).json()
    assert mosque["count"] == 1 and mosque["features"][0]["properties"]["source"] == features.TILES
    for params in ({}, {"kind": "road", "tag": "religion=muslim"}):
        assert client.get(f"/api/landmarks/features/{loaded}", params=params).status_code == 422
    assert client.get(f"/api/landmarks/features/{loaded}", params={"kind": "lamp"}).status_code == 422
    assert client.get(f"/api/landmarks/features/{loaded}", params={"tag": "no tag"}).status_code == 422
    assert client.get("/api/landmarks/features/nowhere", params={"kind": "road"}).status_code == 409


def test_the_map_shows_what_meets_its_view_whole_the_nearest_its_middle_first(client, loaded, monkeypatch):
    url = f"/api/landmarks/features/{loaded}"
    whole = client.get(url, params={"kind": "road"}).json()
    assert "in_view" not in whole and whole["count"] >= 2
    # the whole area in view: every road meeting it, counted apart from those the far ring holds round it
    seen = client.get(url, params={"kind": "road", "view": "13.6,44.0,13.61,44.01"}).json()
    assert 0 < seen["in_view"] == len(seen["features"]) <= seen["count"] == whole["count"]
    assert seen["view"] == [13.6, 44.0, 13.61, 44.01] and not seen["truncated"]
    # far off the area: nothing to draw, all of them still counted
    away = client.get(url, params={"kind": "road", "view": "10.0,40.0,10.01,40.01"}).json()
    assert away["features"] == [] and away["in_view"] == 0 and away["count"] == whole["count"]
    assert not away["truncated"]
    # more in view than may be drawn: the nearest the view's middle, cut and said
    features.forget()
    monkeypatch.setattr(features, "FEATURES_MAX", 1)
    cut = client.get(url, params={"kind": "road", "view": "13.6,44.0,13.61,44.01"}).json()
    assert len(cut["features"]) == 1 and cut["truncated"] and cut["in_view"] == seen["in_view"]
    for view in ("13.6,44.0,13.61", "13.61,44.0,13.6,44.01", "91,0,92,1", "13.6,44.01,13.61,44.0", "a,b,c,d"):
        assert client.get(url, params={"kind": "road", "view": view}).status_code == 422, view
    query = client.post(url, json={"query": "way[highway];", "view": "13.61,44.0,13.6,44.01"})
    assert query.status_code == 422


def test_the_pack_routes_read_nothing_unasked_and_refuse_at_the_edge(client, monkeypatch):
    pack.forget()

    def refuse(*_args, **_kwargs):
        raise AssertionError("the network was asked")

    monkeypatch.setattr(pack, "_client", refuse)
    area = ",".join(f"{lat},{lon}" for lat, lon in world.AREA)
    said = client.get("/api/landmarks/pack", params={"area": area, "tag": "man_made=mast"})
    assert said.status_code == 200, said.text
    assert said.json()["list"]["kept"] is False and said.json()["packs"] == []
    assert said.json()["says"] == "Masts aren't in the map tiles: an OpenStreetMap country pack has them."
    assert client.get("/api/landmarks/pack", params={"area": area, "tag": "religion=muslim"}).json()["says"] == ""
    wide = "0,0,0,5,5,5,5,0"
    for bad in ("1,2,3", wide, "a" * 20):
        assert client.get("/api/landmarks/pack", params={"area": bad}).status_code == 422, bad
    refused = client.post("/api/landmarks/pack", json={"id": "yemen"})
    assert refused.status_code == 409 and "Look the packs up" in refused.json()["detail"]
    for bad_id in ("../etc", "Yemen", "a/../b", ""):
        assert client.post("/api/landmarks/pack", json={"id": bad_id}).status_code == 422, bad_id
    assert client.get("/api/landmarks/pack/state", params={"id": "yemen"}).json()["state"] == "none"
    assert client.get("/api/landmarks/pack/state", params={"id": "a/../b"}).status_code == 422
    assert client.post("/api/landmarks/pack/cancel", json={"id": "yemen"}).json()["state"] == "none"


def test_a_lookup_pressed_and_geofabrik_down_says_so(client, monkeypatch):
    pack.forget()

    def down(*_args, **_kwargs):
        raise pack.Unavailable("Geofabrik could not be reached just now (timeout)")

    monkeypatch.setattr(pack, "check", down)
    area = ",".join(f"{lat},{lon}" for lat, lon in world.AREA)
    said = client.get("/api/landmarks/pack", params={"area": area, "check": "true"})
    assert said.status_code == 502 and "Geofabrik" in said.json()["detail"]


@pytest.fixture()
def fake_geofabrik(client, monkeypatch, tmp_path):
    """Geofabrik served by the pack tests' fake, through the routes."""
    import httpx

    import test_landmarks_tags_pack as packworld

    pack.forget()
    body = packworld.little_world(tmp_path / "pack.osm.pbf").read_bytes()
    fake = packworld.Geofabrik({"testland/west": body, "otherland": body})
    monkeypatch.setattr(pack, "_client", lambda: httpx.Client(transport=httpx.MockTransport(fake.handler),
                                                              follow_redirects=False))
    yield fake
    pack.forget()


def test_a_pack_is_removed_through_its_route(client, fake_geofabrik):
    import threading

    area = ",".join(f"{lat},{lon}" for lat, lon in world.AREA)
    assert client.get("/api/landmarks/pack", params={"area": area, "check": "true"}).status_code == 200
    assert client.post("/api/landmarks/pack", json={"id": "testland/west"}).status_code == 200
    assert pack.wait_idle(10)
    removed = client.delete("/api/landmarks/pack", params={"id": "testland/west"})
    assert removed.status_code == 200, removed.text
    body = removed.json()
    assert body["state"] == "none" and body["id"] == "testland/west" and body["freed_mb"] >= 0
    assert pack.kept("testland/west") is None
    again = client.delete("/api/landmarks/pack", params={"id": "testland/west"})
    assert again.status_code == 200 and again.json()["freed_mb"] == 0.0
    assert client.delete("/api/landmarks/pack", params={"id": "a/../b"}).status_code == 422
    assert client.delete("/api/landmarks/pack", params={"id": "Yemen"}).status_code == 422
    fake_geofabrik.gate = threading.Event()
    assert client.post("/api/landmarks/pack", json={"id": "otherland"}).status_code == 200
    busy = client.delete("/api/landmarks/pack", params={"id": "otherland"})
    assert busy.status_code == 409 and "downloading" in busy.json()["detail"]
    client.post("/api/landmarks/pack/cancel", json={"id": "otherland"})
    fake_geofabrik.gate.set()
    assert pack.wait_idle(10)


def test_a_list_dropping_mid_read_is_a_502_not_a_500(client, fake_geofabrik):
    fake_geofabrik.list_drops = True
    area = ",".join(f"{lat},{lon}" for lat, lon in world.AREA)
    said = client.get("/api/landmarks/pack", params={"area": area, "check": "true"})
    assert said.status_code == 502 and "cut short" in said.json()["detail"]
