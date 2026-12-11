"""What an area's map data is read for, said by its clues (`POST /api/landmarks/estimate` and `prepare`)."""

from __future__ import annotations

import pytest

import landmarksworld as world
from azimut.engine.landmarks import data

AREA = [{"lat": lat, "lon": lon} for lat, lon in world.AREA]


@pytest.fixture()
def served(client, monkeypatch):
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    yield client
    data.forget()


def test_the_clues_say_what_an_area_is_read_for(served):
    near = {"id": "c1", "kind": "road", "bearing": 5, "band": "near"}
    off = {"id": "c2", "kind": "buildings", "bearing": 5, "band": "far", "off": True}
    said = served.post("/api/landmarks/estimate", json={"area": AREA, "clues": [near, off]}).json()
    # a road clue reads the roads seen from space too; the buildings clue switched off asks nothing
    assert said["reach_m"] < 2_000 and set(said["sources"]) == {"openstreetmap", "worldcover", "meta_roads"}
    assert said["lacks"] is None and said["lost"] == {} and said["res_m"] == data.RES_M
    pattern = {"items": [{"id": "a", "kind": "tower"}], "radius_m": 300}
    said = served.post("/api/landmarks/estimate", json={"area": AREA, "pattern": pattern}).json()
    assert said["reach_m"] == pytest.approx(300) and "overture_base" in said["sources"]
    loaded = served.post("/api/landmarks/prepare", json={"area": AREA, "kinds": ["road"], "reach_m": 500}).json()
    assert loaded["kinds"] == ["road"] and loaded["reach_m"] == 500
    assert data.wait_idle()
    lacks = served.post("/api/landmarks/estimate", json={
        "area": AREA, "kinds": ["road", "water"], "prepared": loaded["id"]}).json()["lacks"]
    assert lacks["kinds"] == ["water"] and lacks["reach_m"] == data.FAR_MARGIN_M and lacks["any"]


def test_a_load_reads_as_far_as_the_lens_and_height_it_is_sent(served):
    drawn = {"id": "d1", "kind": "road", "how": "photo", "shape": {"kind": "line", "points": [[0, 50], [0, 100]]}}
    said = {"fov_deg": 70, "eye_height_m": 1.6}
    near = served.post("/api/landmarks/estimate", json={"area": AREA, "clues": [drawn], "laid_with": said})
    assert near.status_code == 200, near.text
    far = served.post("/api/landmarks/estimate", json={
        "area": AREA, "clues": [drawn], "laid_with": {**said, "search_lens": True, "search_height": True}}).json()
    assert near.json()["reach_m"] < far["reach_m"]


def test_a_load_body_is_checked_at_the_edge(served):
    for body in ({"reach_m": -1}, {"reach_m": 1e9}, {"prepared": "../x"}, {"tags": [""]},
                 {"pattern": {"items": "x"}}, {"kinds": ["volcano"]}):
        assert served.post("/api/landmarks/estimate", json={"area": AREA, **body}).status_code == 422, body
