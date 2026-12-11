"""Landmarks from end to end: a photo's clues, read off a made-up world, find the eye they were taken from.

Every lot together, through the routes the tab calls: the area's map data loaded (engine/landmarks/data.py
over tests/landmarksworld.py, with no network), its coverage, then the search (engine/landmarks/score.py).
The clues are laid as a photo would give them from a chosen eye and heading, with the distances only said
as bands, and the search is expected to put that eye first, facing that way.
"""

from __future__ import annotations

import base64
import math

import numpy as np
import pytest

import landmarksworld as world
from azimut.engine.landmarks import data
from azimut.engine.landmarks import grid as g

EYE = (13.6025, 44.0060)
HEADING = 30.0


def _bearing_and_band(lat: float, lon: float) -> tuple[float, str]:
    x, y = g.local(EYE[0], EYE[1], np.array(lat), np.array(lon))
    azimuth = float(g.azimuth(x, y))
    bearing = (azimuth - HEADING + 180.0) % 360.0 - 180.0
    distance = math.hypot(float(x), float(y))
    band = next(name for name, (low, high) in g.BANDS.items() if low <= distance < high)
    return bearing, band


def _clue(ident: str, kind: str, lat: float, lon: float) -> dict:
    bearing, band = _bearing_and_band(lat, lon)
    return {"id": ident, "kind": kind, "bearing": round(bearing, 1), "slack": 3.0, "side": None, "band": band,
            "distance_m": None, "seen": True, "sure": False, "shape": None, "click": None}


@pytest.fixture()
def world_served(client, monkeypatch):
    data.forget()
    for name, value in world.MARGINS.items():
        monkeypatch.setattr(data, name, value)
    world.serve(monkeypatch)
    yield client
    data.forget()


def _loaded(client, kinds: list[str]) -> str:
    area = [list(corner) for corner in world.AREA]
    estimate = client.post("/api/landmarks/estimate", json={"area": area, "kinds": kinds})
    assert estimate.status_code == 200, estimate.text
    assert not estimate.json()["too_big"]
    started = client.post("/api/landmarks/prepare", json={"area": area, "kinds": kinds})
    assert started.status_code == 200, started.text
    ident = started.json()["id"]
    assert data.wait_idle()
    status = client.get(f"/api/landmarks/prepare/{ident}").json()
    assert status["state"] == "done", status
    return ident


def test_the_clues_a_photo_gives_find_the_eye_it_was_taken_from(world_served):
    client = world_served
    clues = [
        _clue("mosque", "worship", *world.MOSQUE),
        _clue("tower", "tower", *world.TOWER),
        _clue("lake", "water", (world.LAKE[0] + world.LAKE[2]) / 2, (world.LAKE[1] + world.LAKE[3]) / 2),
        _clue("road", "road", EYE[0], world.ROAD[0][1]),
        _clue("river", "water", world.RIVER[0][0], EYE[1]),
    ]
    kinds = sorted({clue["kind"] for clue in clues})
    ident = _loaded(client, kinds)

    coverage = client.get(f"/api/landmarks/coverage/{ident}")
    assert coverage.status_code == 200, coverage.text

    area = [list(corner) for corner in world.AREA]
    scored = client.post("/api/landmarks/score", json={"prepared": ident, "area": area, "clues": clues})
    assert scored.status_code == 200, scored.text
    result = scored.json()
    assert result["of"] == len(clues)
    assert result["levels"][0]["matched"] == len(clues) and result["levels"][0]["places"] >= 1

    best = result["spots"][0]
    x, y = g.local(EYE[0], EYE[1], np.array(best["lat"]), np.array(best["lon"]))
    assert math.hypot(float(x), float(y)) < 150.0, best
    assert abs((best["heading"] - HEADING + 180.0) % 360.0 - 180.0) <= 10.0, best
    assert best["matched"] == len(clues)
    assert all(line["ok"] and line["why"] for line in best["clues"]), best["clues"]


def test_a_clue_said_wrong_leaves_the_eye_one_short_with_that_clue_named(world_served):
    client = world_served
    wrong_tower = _clue("tower", "tower", *world.TOWER)
    wrong_tower["bearing"] = round((wrong_tower["bearing"] + 120.0 + 180.0) % 360.0 - 180.0, 1)  # clicked on the wrong thing
    clues = [
        _clue("mosque", "worship", *world.MOSQUE),
        wrong_tower,
        _clue("lake", "water", (world.LAKE[0] + world.LAKE[2]) / 2, (world.LAKE[1] + world.LAKE[3]) / 2),
        _clue("road", "road", EYE[0], world.ROAD[0][1]),
        _clue("river", "water", world.RIVER[0][0], EYE[1]),
    ]
    ident = _loaded(client, sorted({clue["kind"] for clue in clues}))
    area = [list(corner) for corner in world.AREA]
    result = client.post("/api/landmarks/score", json={"prepared": ident, "area": area, "clues": clues}).json()

    def near_eye(place: dict) -> bool:
        # with the tower wrong, one point and the wedges leave a stretch of places seeing them as the photo
        # does: the one fitting best may stand a little off the camera
        x, y = g.local(EYE[0], EYE[1], np.array(place["lat"]), np.array(place["lon"]))
        return math.hypot(float(x), float(y)) < 200.0

    short = [place for place in result["all_but_one"] if near_eye(place)]
    spotted = [spot for spot in result["spots"] if near_eye(spot)]
    assert short or spotted, (result["all_but_one"][:5], result["spots"][:5])
    if short:
        assert short[0]["missing"] == "tower"
    else:
        lines = {line["id"]: line["ok"] for line in spotted[0]["clues"]}
        assert lines["tower"] is False and all(ok for ident_, ok in lines.items() if ident_ != "tower")


# -- drawn clues and checks (V2) ---------------------------------------------------------------

ON_ROAD = (13.6045, world.ROAD[0][1])  # an eye standing on the north-south road, facing north


def _plan(lat: float, lon: float) -> list[float]:
    """Where a thing stands in the eye's frame, the eye on the road facing north: metres east and north."""
    x, y = g.local(ON_ROAD[0], ON_ROAD[1], np.array(lat), np.array(lon))
    return [round(float(x), 1), round(float(y), 1)]


def _drawn(ident: str, kind: str, shape: dict, **over) -> dict:
    return {"id": ident, "kind": kind, "how": "plan", "shape": shape, **over}


def _near_road_eye(place: dict) -> float:
    x, y = g.local(ON_ROAD[0], ON_ROAD[1], np.array(place["lat"]), np.array(place["lon"]))
    return math.hypot(float(x), float(y))


def test_a_drawing_of_what_stands_round_the_eye_finds_it_behind_included(world_served):
    client = world_served
    lake = _plan((world.LAKE[0] + world.LAKE[2]) / 2, (world.LAKE[1] + world.LAKE[3]) / 2)
    clues = [
        _drawn("road", "road", {"kind": "line", "points": [[0, -150], [0, 0], [0, 400]], "width": 7}, on_eye=True),
        _drawn("mosque", "worship", {"kind": "point", "points": [_plan(*world.MOSQUE)]}),
        _drawn("tower", "tower", {"kind": "point", "points": [_plan(*world.TOWER)]}, how="photo",
               trace={"photo": [[0.4, 0.3]]}),
        # the lake stands behind the eye, to its left
        _drawn("lake", "water", {"kind": "polygon", "points": [[lake[0] - 40, lake[1] - 40], [lake[0] + 40, lake[1] - 40],
                                                                [lake[0] + 40, lake[1] + 40], [lake[0] - 40, lake[1] + 40]]}),
    ]
    assert lake[1] < 0  # behind
    ident = _loaded(client, ["road", "tower", "water", "worship"])
    area = [list(corner) for corner in world.AREA]
    scored = client.post("/api/landmarks/score", json={"prepared": ident, "area": area, "clues": clues})
    assert scored.status_code == 200, scored.text
    result = scored.json()
    best = result["spots"][0]
    assert _near_road_eye(best) < 150.0, best
    assert abs((best["heading"] + 180.0) % 360.0 - 180.0) <= 15.0, best
    assert (best["matched"], best["against"]) == (4, 0), best["clues"]
    assert [line["state"] for line in best["clues"]] == ["found"] * 4
    assert best["clues"][0]["why"].startswith("A road under the eye")
    assert result["levels"][0]["against"] == 0 and result["levels"][0]["matched"] == 4
    assert [w["id"] for w in result["worth"]] == ["road", "mosque", "tower", "lake"]
    assert result["checks_used"] == 0


def test_a_thing_the_map_lacks_is_unknown_until_the_analyst_checks_it(world_served):
    client = world_served
    clues = [
        _drawn("road", "road", {"kind": "line", "points": [[0, -150], [0, 0], [0, 400]]}, on_eye=True),
        _drawn("mosque", "worship", {"kind": "point", "points": [_plan(*world.MOSQUE)]}),
        # a water tower nobody mapped, ahead and to the right
        _drawn("tank", "tower", {"kind": "point", "points": [[250, 300]]}),
    ]
    ident = _loaded(client, ["road", "tower", "worship"])
    area = [list(corner) for corner in world.AREA]
    first = client.post("/api/landmarks/score", json={"prepared": ident, "area": area, "clues": clues}).json()
    best = first["spots"][0]
    assert _near_road_eye(best) < 150.0 and (best["matched"], best["against"]) == (2, 0), best
    tank = best["clues"][2]
    assert tank["state"] == "unknown" and tank["why"].endswith(": the map may lack it")

    seen = {"lat": best["lat"], "lon": best["lon"], "clue": "tank", "verdict": "yes"}
    checked = client.post("/api/landmarks/score",
                          json={"prepared": ident, "area": area, "clues": clues, "checks": [seen]}).json()
    again = checked["spots"][0]
    assert checked["checks_used"] == 1
    assert (again["lat"], again["lon"]) == (best["lat"], best["lon"]) and (again["matched"], again["against"]) == (3, 0)
    assert again["clues"][2]["state"] == "checked" and again["clues"][2]["origin"] == "Imagery, checked"

    refused = client.post("/api/landmarks/score", json={"prepared": ident, "area": area, "clues": clues,
                                                         "checks": [{**seen, "verdict": "no"}]}).json()
    assert refused["checks_used"] == 1
    assert all(_near_road_eye(s) > 60 or s["against"] == 1 for s in refused["spots"])
    # the heat holds the tank against the place itself, where it found nothing against before
    assert _heat_at(first, best, "against") == 0 and _heat_at(refused, best, "against") == 1


def _heat_at(result: dict, place: dict, layer: str) -> int:
    """A heat layer's value at a place."""
    heat = result["heat"]
    south, west, north, east = heat["bounds"]
    col = int((place["lon"] - west) / (east - west) * heat["width"])
    row = int((north - place["lat"]) / (north - south) * heat["height"])
    values = np.frombuffer(base64.b64decode(heat[layer]), np.uint8).reshape(heat["height"], heat["width"])
    return int(values[row, col])


def test_the_tiles_centrelines_reach_the_search_and_tell_its_junctions(world_served):
    from azimut.engine.landmarks import score as sc

    ident = _loaded(world_served, ["road"])
    stack = data.stack(ident)
    assert stack is not None and stack.lines.get("road")
    assert all(part.ndim == 2 and part.shape[1] == 2 and len(part) >= 2 for part in stack.lines["road"])
    # the roads the tiles hold lie on the cells they paint
    sg = stack.grid
    for part in stack.lines["road"][:20]:
        col, row = sg.cell(part[:, 0].astype(np.float64), part[:, 1].astype(np.float64))
        inside = (col >= 0) & (col < sg.width) & (row >= 0) & (row < sg.height)
        cells = stack.presence["road"][row[inside].astype(int), col[inside].astype(int)]
        assert (cells > 0).mean() > 0.8
    # junctions told where they meet, a few metres at the most off them
    assert sc._crossings(stack, "road").blur == sc.NODE_SNAP_M


def test_past_the_most_centreline_points_kept_none_are_and_junctions_are_told_on_the_cells(world_served,
                                                                                          monkeypatch):
    from azimut.engine.landmarks import score as sc

    # so few points kept that the first tile's lines cross the most: the next tiles' would be missing
    monkeypatch.setattr(data, "MAX_LINE_POINTS", 3)
    ident = _loaded(world_served, ["road"])
    stack = data.stack(ident)
    assert stack is not None and not stack.lines.get("road")
    assert sc._crossings(stack, "road").blur == sc.JUNCTION_RING_M
