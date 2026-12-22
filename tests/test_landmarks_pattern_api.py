"""Landmarks by pattern's route (api/landmarks_pattern.py): the search over a loaded area, and what the edge
refuses.

The map data module is replaced by a fake holding the map tests/test_landmarks_pattern.py builds, so
nothing reaches the network; the search runs for real once, and is replaced by a recorder where only the
edge is tested.
"""

from __future__ import annotations

import gc
import math

import numpy as np
import pytest

from azimut.api import landmarks as landmarks_api
from azimut.api import landmarks_pattern as api
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import pattern as pt

from test_landmarks_pattern import RADIUS, TRUTH, World, built, metres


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
    return built()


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


class Calls(list):
    """What the engine was asked: (items, radius, pairs, checks, views) of each search."""


@pytest.fixture()
def recorder(monkeypatch):
    calls = Calls()

    def search(stack, area, items, radius_m, pairs=(), checks=(), cache=None, views=None):
        calls.append({"items": list(items), "radius": radius_m, "pairs": list(pairs), "checks": list(checks),
                      "views": dict(views or {})})
        return {"of": len(items), "spots": [], "thin": []}

    monkeypatch.setattr(api.pattern, "search", search)
    return calls


ITEMS = [{"id": "mosque", "kind": "worship"}, {"id": "pond", "kind": "water"}, {"id": "road", "kind": "road"},
         {"id": "houses", "kind": "buildings", "at_least": 3}, {"id": "tower", "kind": "tower"}]


def _body(world: World, **over) -> dict:
    return {"prepared": "p1", "area": [list(c) for c in world.area], "items": [dict(i) for i in ITEMS],
            "radius_m": RADIUS, **over}


def test_the_pattern_is_found_through_the_route(client, engine, world):
    answer = client.post("/api/landmarks/pattern", json=_body(world))
    assert answer.status_code == 200, answer.text
    result = answer.json()
    assert result["of"] == 5 and result["radius_m"] == RADIUS
    assert set(result) >= {"heat", "levels", "spots", "all_but_one", "worth", "weak", "unloaded", "thin",
                           "credits", "missing", "checks_used", "took_s"}
    assert set(result["heat"]) == {"bounds", "width", "height", "matched", "against"}
    best = result["spots"][0]
    assert set(best) == {"lat", "lon", "matched", "against", "of", "items", "pairs", "worth", "hold", "depth_m"}
    assert set(best["items"][0]) == {"id", "state", "at", "distance_m", "count", "origin", "why"}
    assert math.dist(metres(world, best["lat"], best["lon"]), TRUTH) < RADIUS
    assert best["matched"] == 5 and best["against"] == 0
    assert result["thin"] == []  # a map laid by hand: the coverage module was never told of it


def test_the_request_reaches_the_engine_as_said(client, engine, recorder, world, monkeypatch):
    seen: list[tuple] = []

    def view(prepared, stack, tag, kind):
        seen.append((prepared, tag, kind))
        return api.tags.View(stack)

    monkeypatch.setattr(api.tags, "view", view)
    items = [{"id": "m", "tag": "religion=muslim"}, {"id": "r", "kind": "road", "mapped": "surely"},
             {"id": "h", "kind": "buildings", "at_least": 4, "mapped": "maybe"},
             {"id": "x", "kind": "trees", "off": True}]
    body = _body(world, items=items, radius_m=800, pairs=[{"a": "m", "b": "r", "within_m": 200},
                                                          {"a": "m", "b": "x", "beyond_m": 50}],
                 checks=[{"lat": 15.35, "lon": 44.2, "clue": "m", "verdict": "no"}])
    answer = client.post("/api/landmarks/pattern", json=body)
    assert answer.status_code == 200, answer.text
    (call,) = recorder
    assert call["items"] == [pt.Item("m", "worship", "religion=muslim"), pt.Item("r", "road", mapped="surely"),
                             pt.Item("h", "buildings", at_least=4, mapped="maybe")]
    assert call["radius"] == 800
    assert call["pairs"] == [pt.Pair("m", "r", within_m=200)]  # the one naming an item switched off is left
    assert call["checks"] == [g.Check(15.35, 44.2, "m", "no")]
    assert seen == [("p1", "religion=muslim", "worship")]


@pytest.mark.parametrize("change, said", [
    ({"items": []}, "at least 1"),
    ({"items": [{"id": f"i{n}", "kind": "road"} for n in range(31)]}, "30 at most"),
    ({"items": [{"id": "a"}]}, "a kind, a tag, a filter or a query"),
    ({"items": [{"id": "a", "kind": "castle"}]}, "Kind must be one of"),
    ({"items": [{"id": "a", "tag": "religion=muslim", "kind": "road"}]}, "read as worship"),
    ({"items": [{"id": "a", "tag": "man_made=crane"}]}, "say the kind"),
    ({"items": [{"id": "a", "tag": "not a tag"}]}, "cannot take"),
    ({"items": [{"id": "a", "kind": "road", "at_least": 2}]}, "not counted one by one"),
    ({"items": [{"id": "a", "kind": "buildings", "at_least": 0}]}, "must be at least 1"),
    ({"items": [{"id": "a", "kind": "road"}, {"id": "a", "kind": "water"}]}, "share an id"),
    ({"items": [{"id": "../a", "kind": "road"}]}, "cannot take"),
    ({"radius_m": 10}, "must be at least 20"),
    ({"radius_m": 6000}, "must be at most 5000"),
    ({"pairs": [{"a": "mosque", "b": "ghost", "within_m": 100}]}, "not in the pattern"),
    ({"pairs": [{"a": "mosque", "b": "mosque", "within_m": 100}]}, "two items"),
    ({"pairs": [{"a": "mosque", "b": "road"}]}, "how far apart"),
    ({"pairs": [{"a": "mosque", "b": "road", "within_m": 100, "beyond_m": 300}]}, "under its most"),
    ({"pairs": [{"a": "mosque", "b": "road", "within_m": 1e6}]}, "must be at most 10000"),
    ({"checks": [{"lat": 15.3, "lon": 44.2, "clue": "mosque", "verdict": "maybe"}]}, "Verdict must be one of"),
    ({"checks": [{"lat": 15.3, "lon": 44.2, "clue": "mosque", "verdict": "yes"}] * 201}, "200 at most"),
])
def test_the_edge_refuses_a_pattern_out_of_bounds(client, engine, recorder, world, change, said):
    refused = client.post("/api/landmarks/pattern", json=_body(world, **change))
    assert refused.status_code == 422, refused.text
    assert said in refused.text
    assert recorder == []


def test_a_number_that_is_not_one_is_refused(client, engine, recorder, world):
    for word in ("NaN", "Infinity", "1e400"):
        body = ('{"prepared": "p1", "area": %s, "radius_m": %s, "items": [{"id": "r", "kind": "road"}]}'
                % ([list(c) for c in world.area], word))
        refused = client.post("/api/landmarks/pattern", content=body, headers={"Content-Type": "application/json"})
        assert refused.status_code == 422, word
    assert recorder == []


def test_every_item_off_is_said(client, engine, recorder, world):
    body = _body(world, items=[{"id": "r", "kind": "road", "off": True}])
    refused = client.post("/api/landmarks/pattern", json=body)
    assert refused.status_code == 422 and refused.json()["detail"] == api.ALL_OFF
    assert recorder == []


def test_an_area_not_loaded_or_changed_is_refused(client, engine, recorder, world):
    body = _body(world)
    assert client.post("/api/landmarks/pattern", json=body | {"prepared": "p9"}).status_code == 409
    moved = [[lat + 0.001, lon] for lat, lon in body["area"]]
    assert client.post("/api/landmarks/pattern", json=body | {"area": moved}).status_code == 409
    assert recorder == []


def test_the_held_cache_goes_with_its_map(client, engine, recorder, world):
    body = _body(world)
    assert client.post("/api/landmarks/pattern", json=body).status_code == 200
    assert api._held is not None and api._held[0] == "p1"
    engine.loaded.pop("p1")
    engine.loaded["p2"] = world.stack
    assert client.post("/api/landmarks/pattern", json=body | {"prepared": "p2"}).status_code == 200
    assert api._held is not None and api._held[0] == "p2"
    engine.loaded.pop("p2")
    assert client.post("/api/landmarks/pattern", json=body | {"prepared": "p2"}).status_code == 409
    assert api._held is None


def test_the_engine_cache_empties_when_its_map_is_freed():
    stack = g.MapStack(g.Grid(15.0, 44.0, 25.0, 0.0, 0.0, 4, 4))
    cache = pt.Cache()
    cache.bind(stack)
    cache.get("reading", lambda: np.zeros((256, 256), np.float32))
    assert cache.nbytes > 0
    del stack
    gc.collect()
    assert cache.nbytes == 0
