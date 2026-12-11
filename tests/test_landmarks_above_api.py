"""Landmarks from above's routes (api/landmarks_above.py): the search over a loaded area, a DJI
original's metadata, and what the edge refuses.

The map data module is replaced by a fake holding one map laid by hand (tests/test_landmarks_above.py's
village), so nothing reaches the network; the search runs for real once, and is replaced by a recorder
where only the edge is tested.
"""

from __future__ import annotations

import io
import math

import pytest
from PIL import Image

from azimut.api import landmarks as landmarks_api
from azimut.api import landmarks_above as api
from azimut.engine.landmarks import above

from test_landmarks_above import DJI_XMP, FRAME, JUNCTION, World, _frame_pattern, metres, village_world


class FakeData:
    STACKS_KEPT = 2

    def __init__(self, world: World) -> None:
        self.world = world
        self.loaded = {"p1": world.stack}

    def stack(self, ident):
        return self.loaded.get(ident)

    def area_of(self, ident):
        return list(self.world.area) if ident in self.loaded else None


@pytest.fixture(scope="module")
def world() -> World:
    return village_world(decoy=False, seed=3)


@pytest.fixture()
def engine(monkeypatch, world):
    fake = FakeData(world)
    monkeypatch.setattr(landmarks_api, "data", fake)
    monkeypatch.setattr(api, "data", fake)
    landmarks_api._HELD.clear()
    api._held = None
    yield fake
    landmarks_api._HELD.clear()
    api._held = None


@pytest.fixture()
def recorder(monkeypatch):
    class Calls(list):
        """The patterns the engine was asked, and the checks of the last ask."""

        checks: list = []

    calls = Calls()

    def search(stack, area, pattern, cache=None, checks=(), views=None):
        calls.append(pattern)
        calls.checks = list(checks)
        return {"of": len(pattern.elements), "spots": [], "thin": []}


    monkeypatch.setattr(api.above, "search", search)
    return calls


def _element(element: above.Element) -> dict:
    return {"id": element.id, "kind": element.kind, "shape": {"kind": element.shape, "points": element.points}}


def _body(world: World, pattern: above.Pattern, **over) -> dict:
    body = {"prepared": "p1", "area": [list(c) for c in world.area],
            "pattern": {"view": "nadir", "frame": {"width": FRAME[0], "height": FRAME[1]},
                        "elements": [_element(e) for e in pattern.elements]}}
    body["pattern"].update(over)
    return body


def test_the_village_is_found_through_the_route(client, engine, world, monkeypatch):
    monkeypatch.setattr(above, "SHORTLIST", 60)
    monkeypatch.setattr(above, "CLOSER", 20)
    centre = (JUNCTION[0] + 25.0, JUNCTION[1] - 15.0)
    pattern = _frame_pattern(centre, 128.0, 0.27)
    answer = client.post("/api/landmarks/above", json=_body(world, pattern))
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert result["view"] == "nadir" and result["of"] == len(pattern.elements)
    assert result["scale"]["source"] == "sizes"
    best = result["spots"][0]
    x, y = metres(world, best["frame_centre"])
    assert math.hypot(x - centre[0], y - centre[1]) < 25
    assert abs((best["turn"] - 128.0 + 180) % 360 - 180) <= 3
    assert {"lat", "lon", "turn", "metres_per_px", "frame", "frame_uv", "ground", "elements"} <= set(best)
    assert {"bounds", "width", "height", "score", "turn", "scale"} <= set(result["heat"])
    assert result["thin"] == []  # a map laid by hand: the coverage module was never told of it


def test_the_pattern_reaches_the_engine_as_said(client, engine, recorder, world):
    pattern = _frame_pattern(JUNCTION, 10.0, 0.25)
    body = _body(world, pattern, view="oblique", horizon={"v": -0.2, "roll": 3.0}, lens={"focal35_mm": 24},
                 height_m=[80, 120], turn={"deg": -30, "give_deg": 12})
    body["pattern"]["elements"][0].update(width=0.004, width_m=6)
    answer = client.post("/api/landmarks/above", json=body)
    assert answer.status_code == 200, answer.text
    (got,) = recorder
    assert got.view == "oblique" and got.horizon == (-0.2, 3.0) and got.lens == above.Lens(None, 24.0)
    assert got.height_m == (80.0, 120.0) and got.turn == (330.0, 12.0)
    assert got.elements[0].width == 0.004
    assert got.elements[0].width_m == pytest.approx((6 / api.WIDTH_GIVE, 6 * api.WIDTH_GIVE))


def test_the_analyst_s_checks_reach_the_engine(client, engine, recorder, world):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25))
    body["checks"] = [{"lat": 13.17, "lon": 43.8, "clue": "frame", "verdict": "yes"},
                      {"lat": 13.171, "lon": 43.801, "clue": "frame", "verdict": "no"}]
    answer = client.post("/api/landmarks/above", json=body)
    assert answer.status_code == 200, answer.text
    assert recorder.checks == [above.g.Check(13.17, 43.8, "frame", "yes"),
                               above.g.Check(13.171, 43.801, "frame", "no")]


@pytest.mark.parametrize("checks", [
    [{"lat": 13.17, "lon": 43.8, "clue": "frame", "verdict": "maybe"}],
    [{"lat": 95.0, "lon": 43.8, "clue": "frame", "verdict": "yes"}],
    [{"lat": 13.17, "lon": 43.8, "clue": "../frame", "verdict": "yes"}],
    [{"lat": 13.17, "lon": 43.8, "clue": "frame", "verdict": "yes"}] * 201,
])
def test_checks_out_of_bounds_are_refused(client, engine, recorder, world, checks):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25)) | {"checks": checks}
    assert client.post("/api/landmarks/above", json=body).status_code == 422
    assert recorder == []


def _bad(world, mutate):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25))
    mutate(body["pattern"])
    return body


@pytest.mark.parametrize("mutate", [
    lambda p: p["elements"].clear(),
    lambda p: p["elements"].extend([p["elements"][0] | {"id": f"x{i}"} for i in range(api.ELEMENTS_MAX)]),
    lambda p: p["elements"][0]["shape"].update(points=[[0.1, 0.1]] * (api.POINTS_MAX + 1)),
    lambda p: p["elements"][0]["shape"].update(points=[[0.1, 0.1], [3.0, 0.5]]),
    lambda p: p["elements"][0].update(kind="castle"),
    lambda p: p["elements"][0].update(kind="buildings"),  # a line of buildings
    lambda p: p["elements"][0].update(id="../x"),
    lambda p: p["elements"].append(p["elements"][0]),  # two share an id
    lambda p: p["elements"][0].update(width=0.9),
    lambda p: p["elements"][0].update(width_m=[9, 3]),
    lambda p: p.update(view="sideways"),
    lambda p: p.update(view="oblique"),  # no tilt, no horizon
    lambda p: p.update(tilt_deg=85),
    lambda p: p.update(frame={"width": 4, "height": 3000}),
    lambda p: p.update(lens={"hfov_deg": 70, "focal35_mm": 24}),
    lambda p: p.update(lens={"hfov_deg": 400}),
    lambda p: p.update(scale={"metres_per_px_min": 2, "metres_per_px_max": 1}),
    lambda p: p.update(scale={"metres_per_px_min": 0, "metres_per_px_max": 1}),
    lambda p: p.update(height_m=[100, 1e9]),
    lambda p: p.update(horizon={"v": 0.2, "roll": 80}),
])
def test_the_edge_refuses_a_pattern_out_of_bounds(client, engine, recorder, world, mutate):
    refused = client.post("/api/landmarks/above", json=_bad(world, mutate))
    assert refused.status_code == 422, refused.text
    assert recorder == []


def test_a_number_that_is_not_one_is_refused(client, engine, recorder, world):
    body = '{"prepared": "p1", "area": %s, "pattern": {"frame": {"width": 4000, "height": 3000}, "elements": [' \
           '{"id": "r", "kind": "road", "shape": {"kind": "line", "points": [[0.1, NaN], [0.5, 0.5]]}}]}}' % (
               [list(c) for c in world.area])
    for word in ("NaN", "Infinity", "1e400"):
        said = body.replace("NaN", word)
        refused = client.post("/api/landmarks/above", content=said, headers={"Content-Type": "application/json"})
        assert refused.status_code == 422, word
    assert recorder == []


def test_an_area_not_loaded_or_changed_is_refused(client, engine, recorder, world):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25))
    assert client.post("/api/landmarks/above", json=body | {"prepared": "p9"}).status_code == 409
    moved = [[lat + 0.001, lon] for lat, lon in body["area"]]
    assert client.post("/api/landmarks/above", json=body | {"area": moved}).status_code == 409
    assert client.post("/api/landmarks/above", json=body | {"prepared": "../etc"}).status_code == 422
    assert recorder == []


def test_the_held_cache_goes_when_the_map_does(client, engine, recorder, world):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25))
    assert client.post("/api/landmarks/above", json=body).status_code == 200
    assert api._held is not None and api._held[0] == "p1"
    # the data module lets the map go: the next search, of any area, lets its cache go too
    engine.loaded.pop("p1")
    engine.loaded["p2"] = world.stack
    assert client.post("/api/landmarks/above", json=body | {"prepared": "p2"}).status_code == 200
    assert api._held is not None and api._held[0] == "p2"
    engine.loaded.pop("p2")
    assert client.post("/api/landmarks/above", json=body | {"prepared": "p2"}).status_code == 409
    assert api._held is None


def test_a_cache_whose_map_went_is_dropped_before_another_search(client, engine, recorder, world):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25))
    assert client.post("/api/landmarks/above", json=body).status_code == 200
    engine.loaded.pop("p1")
    assert client.post("/api/landmarks/above", json=body | {"prepared": "p9"}).status_code == 409
    assert api._held is None


def test_a_pattern_without_a_scale_says_so(client, engine, world):
    body = _body(world, _frame_pattern(JUNCTION, 10.0, 0.25))
    body["pattern"]["elements"] = [e for e in body["pattern"]["elements"] if e["kind"] == "road"]
    answer = client.post("/api/landmarks/above", json=body)
    assert answer.status_code == 422
    assert "needs a scale" in answer.json()["detail"]


def _upload(client, name: str, data: bytes) -> tuple[str, str]:
    case_id = client.post("/api/cases", json={"name": "From above"}).json()["id"]
    item = client.post(f"/api/cases/{case_id}/media/upload",
                       files={"file": (name, io.BytesIO(data), "application/octet-stream")}).json()["item"]
    return case_id, item["path"]


def test_a_dji_original_says_its_gimbal_and_height(client):
    out = io.BytesIO()
    Image.new("RGB", (400, 300), (90, 120, 90)).save(out, "JPEG", xmp=DJI_XMP)
    case_id, path = _upload(client, "DJI_0042.JPG", out.getvalue())
    answer = client.get("/api/landmarks/above/meta", params={"case": case_id, "picture": path})
    assert answer.status_code == 200, answer.text
    meta = answer.json()
    assert meta["dji"] is True and meta["gimbal"]["yaw"] == -32.4
    assert meta["suggest"]["view"] == "nadir" and meta["suggest"]["height_m"] == [102.1, 138.1]
    assert (meta["width"], meta["height"]) == (400, 300)


def test_a_picture_that_says_nothing_or_is_not_there(client):
    out = io.BytesIO()
    Image.new("RGB", (40, 30)).save(out, "JPEG")
    case_id, path = _upload(client, "plain.jpg", out.getvalue())
    assert client.get("/api/landmarks/above/meta", params={"case": case_id, "picture": path}).json() == {}
    missing = client.get("/api/landmarks/above/meta", params={"case": case_id, "picture": "media/none.jpg"})
    assert missing.status_code == 404
    outside = client.get("/api/landmarks/above/meta", params={"case": case_id, "picture": "../../etc/passwd"})
    assert outside.status_code in (403, 404)
