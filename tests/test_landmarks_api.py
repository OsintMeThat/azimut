"""Landmarks' routes: the map data for an area, the score, and what the edge refuses.

The engine (`engine/landmarks/data`, `coverage`, `score`) is replaced by fakes here, so these
tests reach no network and read no map: they hold the routes to their contract. The search
itself is tested in its own modules; the last test here runs it for real over a map laid by hand.
"""

from __future__ import annotations

import gc
import weakref
from types import SimpleNamespace

import pytest

from azimut.api import landmarks as api
from azimut.engine.landmarks import data as real_data
from azimut.engine.landmarks import grid
from azimut.engine.landmarks import score as real_score

AREA = [[48.85, 2.29], [48.85, 2.31], [48.87, 2.31], [48.87, 2.29]]
CORNERS = [tuple(corner) for corner in AREA]


class Map:
    """A map read for an area, as small as a test needs it."""

    def __init__(self, name: str) -> None:
        self.name = name


class FakeData:
    """The map data's surface, with what a real load would say, keeping in memory the maps the
    real one keeps: the last `STACKS_KEPT` read or used."""

    STACKS_KEPT = real_data.STACKS_KEPT

    def __init__(self) -> None:
        self.loads: dict[str, dict] = {}
        self.stacks: dict[str, object] = {}
        self.too_big = False
        self.estimated: list[tuple] = []
        self.prepared: list[tuple] = []

    def estimate(self, area, kinds=(), reach_m=None, tags=(), prepared=None, **clues):
        self.estimated.append((area, kinds))
        return {"tiles": 4, "cached": 1, "megabytes": 2.5, "too_big": self.too_big,
                "reason": "This area needs 900 MB of map data: draw a smaller one." if self.too_big else ""}

    def prepare(self, area, kinds=(), reach_m=None, tags=(), **clues):
        if self.too_big:
            raise ValueError("This area needs 900 MB of map data: draw a smaller one.")
        ident = f"p{len(self.loads) + 1}"
        self.prepared.append((area, kinds))
        self.loads[ident] = {"area": list(area), "state": "running"}
        return ident

    def status(self, ident):
        if ident not in self.loads:
            raise KeyError(ident)
        return {"state": self.loads[ident]["state"], "tiles": 4, "done": 2, "megabytes": 2.5, "missing": []}

    def cancel(self, ident):
        if ident in self.loads:
            self.loads[ident]["state"] = "cancelled"

    def stack(self, ident):
        found = self.stacks.pop(ident, None)
        if found is not None:
            self.stacks[ident] = found  # used last, so let go of last
        return found

    def area_of(self, ident):
        return self.loads[ident]["area"] if ident in self.loads else None

    def ready(self, ident: str) -> object:
        """The load finished: its stack is in memory, and the oldest past the few kept is not."""
        self.loads[ident]["state"] = "done"
        self.stacks[ident] = Map(ident)
        while len(self.stacks) > self.STACKS_KEPT:
            del self.stacks[next(iter(self.stacks))]
        return self.stacks[ident]


class FakeScore:
    def __init__(self) -> None:
        self.calls: list[dict] = []
        self.caches: list[object] = []
        self.fail: str | None = None
        outer = self

        class Cache:
            def __init__(self) -> None:
                outer.caches.append(self)

        self.Cache = Cache

    def score(self, stack, area, clues, facing=None, cache=None, checks=(), tags=None, camera=None, window=None):
        if self.fail:
            raise ValueError(self.fail)
        if isinstance(cache, real_score.Cache):
            cache.bind(stack)  # as the real search binds it
        self.calls.append({"stack": stack, "area": area, "clues": clues, "facing": facing, "cache": cache,
                           "checks": checks, "tags": tags, "camera": camera})
        return {"of": len(clues), "levels": [], "spots": [], "thin": ["left for the API to fill"], "took_s": 0.1}


class FakeCoverage:
    def __init__(self, data: FakeData) -> None:
        self.data = data
        self.read: list[object] = []

    def tiles(self, ident):
        if ident not in self.data.loads:
            raise KeyError(ident)
        return {"tiles": [{"bounds": [48.85, 2.29, 48.87, 2.31], "osm": 10, "all": 40, "share": 0.25,
                           "built_up": 0.3}], "says": ["Thin here."]}

    def thin_lines(self, stack):
        self.read.append(stack)
        return ["OpenStreetMap has 25% of the buildings Overture holds here."]


@pytest.fixture()
def engine(monkeypatch):
    data = FakeData()
    fakes = SimpleNamespace(data=data, score=FakeScore(), coverage=FakeCoverage(data))
    for name in ("data", "score", "coverage"):
        monkeypatch.setattr(api, name, getattr(fakes, name))
    api._HELD.clear()
    yield fakes
    api._HELD.clear()


def clue(**over):
    return {"id": "c1", "kind": "worship", "bearing": -12.5, "slack": 3.0, "side": None, "band": "mid",
            "distance_m": None, "seen": True, "sure": False, "shape": None, "click": {"u": 0.42, "v": 0.71}, **over}


def _loaded(client, engine) -> str:
    started = client.post("/api/landmarks/prepare", json={"area": AREA, "kinds": ["road", "worship"]})
    assert started.status_code == 200, started.text
    ident = started.json()["id"]
    engine.data.ready(ident)
    return ident


# -- the map data -----------------------------------------------------------------------


def test_the_estimate_says_the_cost_and_takes_corners_either_way(client, engine):
    as_pairs = client.post("/api/landmarks/estimate", json={"area": AREA, "kinds": ["road", "road", "water"]})
    assert as_pairs.status_code == 200, as_pairs.text
    assert as_pairs.json() == {"tiles": 4, "cached": 1, "megabytes": 2.5, "too_big": False, "reason": ""}
    as_points = client.post("/api/landmarks/estimate", json={"area": [{"lat": a, "lon": b} for a, b in AREA]})
    assert as_points.status_code == 200, as_points.text
    (area, kinds), (_, every) = engine.data.estimated
    assert area == CORNERS and kinds == ["road", "water"]
    assert every == []  # none said and no clues: the data reads every kind


@pytest.mark.parametrize("area, said", [
    (AREA[:2], "at least 3"),
    ([[48.85 + i * 1e-4, 2.29 + (i % 2) * 1e-3] for i in range(101)], "too many"),
    ([[95.0, 2.29], [48.85, 2.31], [48.87, 2.31]], "at most"),
    ([[48.85, 2.29], [48.85, 2.29], [48.85, 2.29]], "too small"),
    ([[48.0, 1.0], [48.0, 3.0], [48.5, 3.0]], "too wide"),
    ([[48.85, 179.9], [48.85, -179.9], [48.86, -179.9]], "too wide"),
])
def test_an_area_out_of_bounds_is_refused_before_the_data_hears_of_it(client, engine, area, said):
    refused = client.post("/api/landmarks/estimate", json={"area": area})
    assert refused.status_code == 422
    assert said in refused.json()["detail"]
    assert engine.data.estimated == []


def test_a_corner_that_is_not_a_number_is_refused(client, engine):
    body = '{"area": [[48.85, NaN], [48.85, 2.31], [48.87, 2.31]]}'
    refused = client.post("/api/landmarks/estimate", content=body, headers={"Content-Type": "application/json"})
    assert refused.status_code == 422
    unknown = client.post("/api/landmarks/estimate", json={"area": AREA, "kinds": ["castle"]})
    assert unknown.status_code == 422
    assert engine.data.estimated == []


def test_loading_starts_is_followed_and_stops(client, engine):
    started = client.post("/api/landmarks/prepare", json={"area": AREA, "kinds": ["road"]})
    assert started.status_code == 200, started.text
    assert started.json() == {"id": "p1", "state": "running", "tiles": 4, "done": 2, "megabytes": 2.5, "missing": []}
    assert engine.data.prepared == [(CORNERS, ["road"])]

    assert client.get("/api/landmarks/prepare/p1").json()["state"] == "running"
    stopped = client.post("/api/landmarks/prepare/p1/cancel")
    assert stopped.status_code == 200, stopped.text
    assert stopped.json()["state"] == "cancelled"


def test_an_area_too_big_to_load_is_refused_with_the_data_s_reason(client, engine):
    engine.data.too_big = True
    refused = client.post("/api/landmarks/prepare", json={"area": AREA})
    assert refused.status_code == 422
    assert refused.json()["detail"] == "This area needs 900 MB of map data: draw a smaller one."
    assert engine.data.prepared == []


@pytest.mark.parametrize("ident", ["nope", "a" * 65, "a.b", "..", "a%2Fb"])
def test_a_load_is_found_by_its_exact_id_only(client, engine, ident):
    _loaded(client, engine)
    for answer in (client.get(f"/api/landmarks/prepare/{ident}"),
                   client.post(f"/api/landmarks/prepare/{ident}/cancel"),
                   client.get(f"/api/landmarks/coverage/{ident}")):
        assert answer.status_code in (404, 409, 422), answer.text


def test_the_coverage_answers_as_the_area_loads(client, engine):
    started = client.post("/api/landmarks/prepare", json={"area": AREA}).json()["id"]
    loading = client.get(f"/api/landmarks/coverage/{started}")
    assert loading.status_code == 200, loading.text
    assert loading.json()["tiles"][0]["share"] == 0.25
    assert client.get("/api/landmarks/coverage/never").status_code == 404


# -- the score ----------------------------------------------------------------------------


def test_the_score_reads_the_clues_as_the_engine_s_own(client, engine):
    ident = _loaded(client, engine)
    clues = [
        clue(),
        clue(id="c2", kind="buildings", bearing=None, side="left", band="near", distance_m=80.0, sure=True,
             shape={"kind": "polygon", "points": [[-10, 40], [10, 40], [10, 60]]}, click=None),
    ]
    scored = client.post("/api/landmarks/score",
                         json={"prepared": ident, "area": AREA, "clues": clues, "facing": ["sw", "w", "sw"]})
    assert scored.status_code == 200, scored.text
    assert scored.json()["thin"] == ["OpenStreetMap has 25% of the buildings Overture holds here."]
    [call] = engine.score.calls
    assert call["stack"] is engine.data.stacks[ident]
    assert call["area"] == CORNERS
    assert call["facing"] == ["sw", "w"]
    assert call["clues"] == [
        grid.Clue("c1", "worship", -12.5, 3.0, None, "mid", None, True, False, None),
        grid.Clue("c2", "buildings", None, 3.0, "left", "near", 80.0, True, True,
                  grid.Shape("polygon", ((-10.0, 40.0), (10.0, 40.0), (10.0, 60.0)))),
    ]


def drawn(**over):
    """A clue drawn on the plan, as the drawing pane sends it."""
    return {"id": "d1", "kind": "road", "how": "plan", "bearing": None, "side": None, "slack": 3.0, "band": "mid",
            "distance_m": None, "seen": True, "sure": False,
            "shape": {"kind": "line", "points": [[0, -100], [0, 0], [12.5, 400]], "width": 7},
            "give": {"distance": 1.5, "angle": 6.0, "metres": 20.0}, "on_eye": True, "mapped": "auto",
            "click": None, "trace": {"photo": [[0.5, 0.98], [0.52, 0.6]], "edge": [[0.7, 0.98], [0.55, 0.6]]},
            **over}


def test_drawn_clues_and_checks_reach_the_engine_as_its_own(client, engine):
    ident = _loaded(client, engine)
    clues = [
        drawn(),
        drawn(id="d2", kind="tower", how="photo", on_eye=False, mapped="maybe", give={"distance": 2},
              shape={"kind": "point", "points": [[-87, 492]]}, trace=None),
        drawn(id="d3", kind="buildings", on_eye=False, mapped="surely", give={"distance": 10},
              shape={"kind": "polygon", "points": [[-10, -50], [10, -50], [10, -70], [-10, -70]]}),
        clue(),  # a V1 click alongside
    ]
    checks = [{"lat": 48.86, "lon": 2.30, "clue": "d2", "verdict": "yes"},
              {"lat": 48.861, "lon": 2.301, "clue": "c1", "verdict": "no"}]
    scored = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": clues,
                                                        "checks": checks})
    assert scored.status_code == 200, scored.text
    [call] = engine.score.calls
    road, tower, house, click = call["clues"]
    assert road == grid.Clue("d1", "road", None, 3.0, None, "mid", None, True, False,
                             grid.Shape("line", ((0.0, -100.0), (0.0, 0.0), (12.5, 400.0))), how="plan",
                             give=grid.Give(1.5, 6.0, 20.0), on_eye=True, mapped="auto")
    # a drawn point is a line of one point to the engine: where it stands, nothing of its way
    assert tower.shape == grid.Shape("line", ((-87.0, 492.0),)) and tower.how == "photo" and tower.mapped == "maybe"
    assert tower.give == grid.Give(2.0, grid.Give.angle, grid.Give.metres)
    assert house.shape is not None and house.shape.kind == "polygon" and house.mapped == "surely"
    assert house.give.distance == 10  # a photo trace with no lens chosen reaches the cap, and is kept
    # a highway is looked for half its width aside at least
    wide = drawn(shape={"kind": "line", "points": [[0, 0], [0, 400]], "width": 60})
    assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [wide]}).status_code == 200
    assert engine.score.calls[-1]["clues"][0].give == grid.Give(1.5, 6.0, 30.0)
    assert click.how == "click" and click.give == grid.Give() and not click.on_eye and click.mapped == "auto"
    assert call["checks"] == [grid.Check(48.86, 2.30, "d2", "yes"), grid.Check(48.861, 2.301, "c1", "no")]


def test_a_plan_is_searched_whole_by_its_own_engine(client, engine, monkeypatch):
    """The plan's clues, switched on, reach planned.py with the facing and the checks; the score is not asked."""
    asked: list[dict] = []

    def search(stack, area, clues, **more):
        asked.append({"stack": stack, "area": area, "clues": clues, **more})
        return {"plan": True, "of": len(clues), "spots": []}

    monkeypatch.setattr(api.planned, "search", search)
    ident = _loaded(client, engine)
    body = {"prepared": ident, "area": AREA, "clues": [drawn(), drawn(id="d2", off=True)], "facing": ["n", "n"],
            "checks": [{"lat": 48.86, "lon": 2.30, "clue": "d1", "verdict": "yes"}]}
    answer = client.post("/api/landmarks/plan", json=body)
    assert answer.status_code == 200, answer.text
    assert answer.json() == {"plan": True, "of": 1, "spots": [], "said": [], "reading": False,
                             "thin": ["OpenStreetMap has 25% of the buildings Overture holds here."]}
    [call] = asked
    assert call["stack"] is engine.data.stacks[ident] and call["area"] == CORNERS and call["facing"] == ["n"]
    assert [one.id for one in call["clues"]] == ["d1"] and call["checks"] == [grid.Check(48.86, 2.30, "d1", "yes")]
    assert engine.score.calls == []
    # refused as a score is: an area not loaded, one changed since, words the engine gives
    assert client.post("/api/landmarks/plan", json={**body, "prepared": "0" * len(ident)}).status_code in (409, 422)
    moved = [[lat + 0.01, lon] for lat, lon in AREA]
    assert client.post("/api/landmarks/plan", json={**body, "area": moved}).status_code == 409
    monkeypatch.setattr(api.planned, "search", lambda *a, **k: (_ for _ in ()).throw(ValueError("no such kind")))
    refused = client.post("/api/landmarks/plan", json=body)
    assert (refused.status_code, refused.json()["detail"]) == (422, "no such kind")


def test_how_the_drawing_was_laid_reaches_the_engine_for_it_to_search_the_lens_and_height(client, engine):
    ident = _loaded(client, engine)
    laid = {"fov_deg": 60.75, "eye_height_m": 1.6, "search_lens": True, "search_height": True}
    scored = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [drawn()],
                                                        "laid_with": laid})
    assert scored.status_code == 200, scored.text
    assert engine.score.calls[0]["camera"] == real_score.Camera(60.75, 1.6, "camera", "standing", True, True)
    assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA,
                                                      "clues": [drawn()]}).status_code == 200
    assert engine.score.calls[1]["camera"] is None
    for bad in ({**laid, "fov_deg": 0}, {**laid, "eye_height_m": -1}, {**laid, "projection": "fisheye"},
                {**laid, "eye": "kite"}):
        assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [drawn()],
                                                          "laid_with": bad}).status_code == 422


def test_a_building_s_storeys_and_height_reach_the_engine_and_are_bounded(client, engine):
    ident = _loaded(client, engine)
    tall = clue(kind="buildings", floors=[7, 9], height_m=[20, 30])
    assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [tall]}).status_code == 200
    sent = engine.score.calls[0]["clues"][0]
    assert sent.floors == (7, 9) and sent.height_m == (20.0, 30.0)
    for bad in (clue(floors=[7, 9]), clue(kind="buildings", floors=[9, 7]), clue(kind="buildings", floors=[0, 2]),
                clue(kind="buildings", floors=[3]), clue(kind="buildings", height_m=[30, 20])):
        assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA,
                                                          "clues": [bad]}).status_code == 422, bad


def test_a_clue_seen_at_no_known_distance_reaches_the_engine_as_such(client, engine):
    ident = _loaded(client, engine)
    scored = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [clue(band="any")]})
    assert scored.status_code == 200, scored.text
    assert engine.score.calls[0]["clues"][0].band == "any"


def test_a_score_with_no_checks_says_none(client, engine):
    ident = _loaded(client, engine)
    assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [drawn()]}).status_code == 200
    assert engine.score.calls[0]["checks"] == []


@pytest.mark.parametrize("bad", [
    drawn(shape=None),
    drawn(how="sketch"),
    drawn(mapped="never"),
    drawn(on_eye=True, shape={"kind": "point", "points": [[0, 10]]}),
    drawn(on_eye=True, shape={"kind": "polygon", "points": [[0, 10], [5, 10], [5, 20]]}),
    clue(on_eye=True, shape={"kind": "line", "points": [[0, 0], [0, 100]]}),
    clue(shape={"kind": "point", "points": [[0, 100]]}),
    drawn(shape={"kind": "point", "points": [[0, 100], [0, 200]]}),
    drawn(shape={"kind": "line", "points": [[0, 100]]}),
    drawn(shape={"kind": "point", "points": []}),
    drawn(shape={"kind": "line", "points": [[0, i] for i in range(api.SHAPE_POINTS_MAX + 1)]}),
    drawn(shape={"kind": "point", "points": [[0, 20_001]]}),
    drawn(give={"distance": 0.5}),
    drawn(give={"distance": 10.5}),
    drawn(give={"angle": -1}),
    drawn(give={"angle": 46}),
    drawn(give={"metres": 501}),
    drawn(trace={"photo": [[0.5, 3.0]]}),
    drawn(trace={"photo": [[0.5, 0.5]], "edge": [[-1.5, 0.5]]}),
    drawn(shape={"kind": "line", "points": [[0, 0], [0, 100]], "width": 0}),
    drawn(shape={"kind": "line", "points": [[0, 0], [0, 100]], "width": 101}),
    drawn(trace={"photo": [[0.5, 0.5]] * (api.SHAPE_POINTS_MAX + 1)}),
])
def test_drawn_clues_out_of_bounds_are_refused_before_the_score(client, engine, bad):
    ident = _loaded(client, engine)
    refused = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [bad]})
    assert refused.status_code == 422, refused.text
    assert engine.score.calls == []


@pytest.mark.parametrize("checks", [
    [{"lat": 48.86, "lon": 2.30, "clue": "c1", "verdict": "maybe"}],
    [{"lat": 91, "lon": 2.30, "clue": "c1", "verdict": "yes"}],
    [{"lat": 48.86, "lon": 181, "clue": "c1", "verdict": "yes"}],
    [{"lat": 48.86, "lon": 2.30, "clue": "../c1", "verdict": "yes"}],
    [{"lat": 48.86, "lon": 2.30, "clue": "c1", "verdict": "yes"}] * (api.CHECKS_MAX + 1),
])
def test_checks_out_of_bounds_are_refused_before_the_score(client, engine, checks):
    ident = _loaded(client, engine)
    refused = client.post("/api/landmarks/score",
                          json={"prepared": ident, "area": AREA, "clues": [clue()], "checks": checks})
    assert refused.status_code == 422, refused.text
    assert engine.score.calls == []


def test_a_drawn_number_that_is_not_finite_is_refused(client, engine):
    ident = _loaded(client, engine)
    for part in ('"give": {"distance": NaN}', '"trace": {"photo": [[0.5, Infinity]]}',
                 '"trace": {"photo": [], "edge": [[NaN, 0.5]]}'):
        body = ('{"prepared": "%s", "area": %s, "clues": [{"id": "d1", "kind": "road", "how": "plan",'
                ' "shape": {"kind": "point", "points": [[0, 50]]}, %s}]}') % (ident, AREA, part)
        refused = client.post("/api/landmarks/score", content=body, headers={"Content-Type": "application/json"})
        assert refused.status_code == 422, part
    body = ('{"prepared": "%s", "area": %s, "clues": [{"id": "c1", "kind": "road", "bearing": 1}],'
            ' "checks": [{"lat": NaN, "lon": 2.3, "clue": "c1", "verdict": "yes"}]}') % (ident, AREA)
    assert client.post("/api/landmarks/score", content=body,
                       headers={"Content-Type": "application/json"}).status_code == 422
    assert engine.score.calls == []


def test_a_score_keeps_its_cache_per_loaded_area(client, engine):
    first = _loaded(client, engine)
    body = {"prepared": first, "area": AREA, "clues": [clue()]}
    for bearing in (-12.5, -10.0):
        body["clues"][0]["bearing"] = bearing
        assert client.post("/api/landmarks/score", json=body).status_code == 200
    assert engine.score.calls[0]["cache"] is engine.score.calls[1]["cache"]
    assert engine.score.calls[0]["facing"] is None
    stack = engine.data.stacks[first]
    assert engine.coverage.read == [stack, stack]  # the thin lines of the map scored

    second = _loaded(client, engine)
    assert client.post("/api/landmarks/score", json={**body, "prepared": second}).status_code == 200
    assert list(api._HELD) == [first, second]
    assert client.post("/api/landmarks/score", json=body).status_code == 200
    assert engine.score.calls[-1]["cache"] is engine.score.calls[0]["cache"]


def _dead(refs) -> list[str]:
    gc.collect()
    return sorted(name for name, ref in refs.items() if ref() is None)


def test_a_score_cache_goes_with_the_map_the_data_let_go(client, engine, monkeypatch):
    """A cache holds its area's map and up to hundreds of MB read off it: it never outlives the
    map in the data module, and there are never more caches than the maps the data keeps."""
    monkeypatch.setattr(engine.score, "Cache", real_score.Cache)
    kept = real_data.STACKS_KEPT
    maps: dict[str, weakref.ref] = {}

    def scored(ident: str) -> None:
        answer = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [clue()]})
        assert answer.status_code == 200, answer.text
        engine.score.calls.clear()  # what the fakes saw holds no map past the call
        engine.coverage.read.clear()

    # every area scored as soon as it is loaded: the caches follow the maps
    for _ in range(kept + 2):
        ident = _loaded(client, engine)
        maps[ident] = weakref.ref(engine.data.stacks[ident])
        scored(ident)
        assert len(api._HELD) <= kept
        assert all(engine.data.stack(held) is not None for held in api._HELD)
    assert _dead(maps) == sorted(maps)[:2]

    # areas loaded and followed without a score: the maps the data let go are let go here too
    for _ in range(kept):
        ident = _loaded(client, engine)
        maps[ident] = weakref.ref(engine.data.stacks[ident])
        assert client.get(f"/api/landmarks/prepare/{ident}").status_code == 200
    assert list(api._HELD) == []
    assert len(maps) - len(_dead(maps)) == kept


def test_a_stopped_load_lets_its_cache_go(client, engine):
    ident = _loaded(client, engine)
    assert client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [clue()]}).status_code == 200
    assert ident in api._HELD
    assert client.post(f"/api/landmarks/prepare/{ident}/cancel").status_code == 200
    assert ident not in api._HELD


def test_a_score_needs_the_area_loaded_and_unchanged(client, engine):
    started = client.post("/api/landmarks/prepare", json={"area": AREA}).json()["id"]
    body = {"prepared": started, "area": AREA, "clues": [clue()]}
    waiting = client.post("/api/landmarks/score", json=body)
    assert waiting.status_code == 409
    assert waiting.json()["detail"] == "This area's map data is not loaded yet: load it first."

    engine.data.ready(started)
    moved = [[lat + 0.001, lon] for lat, lon in AREA]
    changed = client.post("/api/landmarks/score", json={**body, "area": moved})
    assert changed.status_code == 409
    assert changed.json()["detail"] == "The area changed since its map data was loaded: load it again."

    unknown = client.post("/api/landmarks/score", json={**body, "prepared": "never"})
    assert unknown.status_code == 409
    assert engine.score.calls == []


def test_a_score_the_engine_refuses_says_why(client, engine):
    ident = _loaded(client, engine)
    engine.score.fail = "Every clue is off the map here."
    refused = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": [clue()]})
    assert refused.status_code == 422
    assert refused.json()["detail"] == "Every clue is off the map here."


@pytest.mark.parametrize("clues", [
    [],
    [clue(id=f"c{i}") for i in range(api.CLUES_MAX + 1)],
    [clue(), clue()],
    [clue(kind="castle")],
    [clue(band="beyond")],
    [clue(side="above")],
    [clue(slack=46)],
    [clue(slack=-1)],
    [clue(bearing=180.5)],
    [clue(bearing=None)],
    [clue(distance_m=0.5)],
    [clue(distance_m=20_001)],
    [clue(id="../c1")],
    [clue(click={"u": 1.5, "v": 0.5})],
    [clue(shape={"kind": "polygon", "points": [[0, 1], [1, 2]]})],
    [clue(shape={"kind": "line", "points": [[0, i] for i in range(api.SHAPE_POINTS_MAX + 1)]})],
    [clue(shape={"kind": "line", "points": [[0, 0], [0, 20_001]]})],
])
def test_clues_out_of_bounds_are_refused_before_the_score(client, engine, clues):
    ident = _loaded(client, engine)
    refused = client.post("/api/landmarks/score", json={"prepared": ident, "area": AREA, "clues": clues})
    assert refused.status_code == 422, refused.text
    assert engine.score.calls == []


def test_a_drawn_shape_that_is_not_a_number_is_refused(client, engine):
    ident = _loaded(client, engine)
    body = ('{"prepared": "%s", "area": %s, "clues": [{"id": "c1", "kind": "road", "bearing": 1,'
            ' "shape": {"kind": "line", "points": [[0, 0], [Infinity, 5]]}}]}') % (ident, AREA)
    refused = client.post("/api/landmarks/score", content=body, headers={"Content-Type": "application/json"})
    assert refused.status_code == 422
    assert engine.score.calls == []


def test_the_shape_reach_matches_the_engine_s_farthest_look():
    """An outline may reach past where a clue is looked for, never past what a measured
    distance may say."""
    assert api.SHAPE_REACH_M >= grid.REACH_MAX_M
    assert api.DISTANCE_M[1] == api.SHAPE_REACH_M


# -- the real search, over a map laid by hand ------------------------------------------------


def test_a_score_runs_the_real_search_over_a_map_laid_by_hand(client, monkeypatch):
    """The route and the engine together, no network: the stack is laid here, with one mosque
    600 m north of the area's middle, and `data` is asked for nothing else."""
    import numpy as np

    from azimut.engine.landmarks import data

    area = [(48.86, 2.30), (48.86, 2.305), (48.863, 2.305), (48.863, 2.30)]
    stack = grid.MapStack(
        grid.Grid.around(area, res_m=25.0, margin_m=1500.0),
        points={"worship": np.array([[0.0, 600.0]])}, credits=["© OpenStreetMap contributors"],
    )
    monkeypatch.setattr(data, "stack", lambda ident: stack if ident == "byhand" else None)
    monkeypatch.setattr(data, "area_of", lambda ident: list(area) if ident == "byhand" else None)
    api._HELD.clear()
    body = {"prepared": "byhand", "area": [list(corner) for corner in area],
            "clues": [{"id": "c1", "kind": "worship", "bearing": 0, "slack": 5, "band": "mid"}]}
    try:
        first = client.post("/api/landmarks/score", json=body)
        assert first.status_code == 200, first.text
        result = first.json()
        assert result["of"] == 1 and result["thin"] == []
        assert result["levels"][0]["matched"] == 1
        assert result["spots"][0]["matched"] == 1
        assert result["spots"][0]["clues"][0]["id"] == "c1"

        cache = api._HELD["byhand"]
        before = cache.hits
        body["clues"][0]["slack"] = 6  # a clue edited: read again from the same map
        again = client.post("/api/landmarks/score", json=body)
        assert again.status_code == 200, again.text
        assert api._HELD["byhand"] is cache and cache.hits > before
    finally:
        api._HELD.clear()
