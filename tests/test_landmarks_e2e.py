"""Landmarks from end to end: a photo's clues, read off a made-up world, find the eye they were taken from.

Every lot together, through the routes the tab calls: the area's map data loaded (engine/landmarks/data.py
over tests/landmarksworld.py, with no network), its coverage, then the search (engine/landmarks/score.py).
The clues are laid as a photo would give them from a chosen eye and heading, with the distances only said
as bands, and the search is expected to put that eye first, facing that way.
"""

from __future__ import annotations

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
        x, y = g.local(EYE[0], EYE[1], np.array(place["lat"]), np.array(place["lon"]))
        return math.hypot(float(x), float(y)) < 150.0

    short = [place for place in result["all_but_one"] if near_eye(place)]
    spotted = [spot for spot in result["spots"] if near_eye(spot)]
    assert short or spotted, (result["all_but_one"][:5], result["spots"][:5])
    if short:
        assert short[0]["missing"] == "tower"
    else:
        lines = {line["id"]: line["ok"] for line in spotted[0]["clues"]}
        assert lines["tower"] is False and all(ok for ident_, ok in lines.items() if ident_ != "tower")
