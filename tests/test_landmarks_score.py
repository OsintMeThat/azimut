"""The Landmarks search on maps built by hand (engine/landmarks/score.py).

Each map is a small area with a camera planted in it: the things a photo would show are laid where its
heading and their bearings put them, among look-alikes scattered over the rest of the map.
"""

from __future__ import annotations

import base64
import math
import os
import time

import cv2
import numpy as np
import pytest

from azimut.engine import terrain
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import score as sc

K = math.radians(1) * terrain.EARTH_RADIUS
LAT0, LON0 = 45.0, 5.0
RES = 25.0
# the camera planted in every map, metres east and north of the area's centre, and where it faces
EYE = (600.0, -400.0)
HEADING = 212.0
# CI's shared machines are up to three times slower than the desk these budgets are set for
PATIENCE = 3 if os.environ.get("CI") else 1


def square(size_m: float, lat0: float = LAT0, lon0: float = LON0) -> list[tuple[float, float]]:
    dlat = size_m / 2 / K
    dlon = size_m / 2 / (K * math.cos(math.radians(lat0)))
    return [(lat0 - dlat, lon0 - dlon), (lat0 - dlat, lon0 + dlon), (lat0 + dlat, lon0 + dlon),
            (lat0 + dlat, lon0 - dlon)]


class Map:
    """A map stack drawn by hand: blobs, lines, points and outlines in metres about the area's centre."""

    def __init__(self, size_m: float = 4000.0, margin_m: float = 4500.0, res: float = RES,
                 known: float = 1.0) -> None:
        self.area = square(size_m)
        self.grid = g.Grid.around(self.area, res, margin_m=margin_m)
        self.stack = g.MapStack(self.grid)
        for kind in ("road", "rail", "water", "buildings", "trees", "field"):
            self.stack.presence[kind] = np.zeros(self.grid.shape, np.float32)
            self.stack.known[kind] = np.full(self.grid.shape, known, np.float32)
            self.stack.origin[kind] = np.ones(self.grid.shape, np.uint8)
        self.stack.points["worship"] = np.zeros((0, 2))
        self.stack.points["tower"] = np.zeros((0, 2))
        self.stack.credits = ["© OpenStreetMap contributors"]

    def cell(self, x: float, y: float) -> tuple[int, int]:
        c, r = self.grid.cell(np.array([x]), np.array([y]))
        return int(c[0]), int(r[0])

    def blob(self, kind: str, x: float, y: float, radius: float) -> None:
        cv2.circle(self.stack.presence[kind], self.cell(x, y), max(1, int(radius / self.grid.res_m)), 1.0, -1)

    def line(self, kind: str, p: tuple[float, float], q: tuple[float, float], share: float = 0.25) -> None:
        cv2.line(self.stack.presence[kind], self.cell(*p), self.cell(*q), share, 1)

    def point(self, kind: str, x: float, y: float) -> None:
        self.stack.points[kind] = np.vstack([self.stack.points[kind], [[x, y]]])

    def footprint(self, outline: np.ndarray) -> None:
        self.stack.footprints.append(np.asarray(outline, dtype=np.float64))
        pts = np.array([self.cell(x, y) for x, y in outline], np.int32)
        cv2.fillPoly(self.stack.presence["buildings"], [pts], 1.0)

    def noise(self, seed: int = 3, trees: int = 40, roads: int = 10, points: int = 6, rails: int = 2) -> None:
        """Look-alikes over the whole map."""
        rng = np.random.default_rng(seed)
        span = (self.grid.width * self.grid.res_m) / 2 - 500
        for _ in range(trees):
            self.blob("trees", rng.uniform(-span, span), rng.uniform(-span, span), rng.uniform(30, 120))
        for kind, count in (("road", roads), ("rail", rails)):
            for _ in range(count):
                self.line(kind, (rng.uniform(-span, span), rng.uniform(-span, span)),
                          (rng.uniform(-span, span), rng.uniform(-span, span)))
        for kind in ("worship", "tower"):
            for _ in range(points):
                self.point(kind, rng.uniform(-span, span), rng.uniform(-span, span))


def toward(eye: tuple[float, float], azimuth: float, metres: float) -> tuple[float, float]:
    return eye[0] + metres * math.sin(math.radians(azimuth)), eye[1] + metres * math.cos(math.radians(azimuth))


def metres_from(m: Map, place: dict, eye: tuple[float, float] = EYE) -> float:
    x, y = m.grid.xy(np.array(place["lat"]), np.array(place["lon"]))
    return math.hypot(float(x) - eye[0], float(y) - eye[1])


def turn(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


def heat_at(m: Map, result: dict, at: tuple[float, float]) -> int:
    """The heat's matched count at a point (metres)."""
    heat = result["heat"]
    south, west, north, east = heat["bounds"]
    lat, lon = (float(v) for v in m.grid.latlon(np.array(at[0]), np.array(at[1])))
    col = int((lon - west) / (east - west) * heat["width"])
    row = int((north - lat) / (north - south) * heat["height"])
    matched = np.frombuffer(base64.b64decode(heat["matched"]), np.uint8).reshape(heat["height"], heat["width"])
    return int(matched[row, col])


def planted(m: Map, eye: tuple[float, float] = EYE, heading: float = HEADING) -> list[g.Clue]:
    """Five things a photo shows from the planted camera, laid on the map, and the clues saying them."""
    m.point("worship", *toward(eye, heading - 20, 1200))
    m.point("tower", *toward(eye, heading + 15, 2500))
    m.blob("trees", *toward(eye, heading + 40, 250), 40)
    m.line("road", toward(eye, heading - 60, 500), toward(eye, heading - 90, 500))
    m.line("rail", toward(eye, heading + 60, 900), toward(eye, heading + 90, 900), share=0.3)
    return [
        g.Clue("c1", "worship", bearing=-20, band="mid"),
        g.Clue("c2", "tower", bearing=15, band="far"),
        g.Clue("c3", "trees", bearing=40, band="near"),
        g.Clue("c4", "road", bearing=-70, slack=5, band="mid"),
        g.Clue("c5", "rail", bearing=75, slack=5, band="mid"),
    ]


def is_truth(m: Map, place: dict, heading: float = HEADING, eye: tuple[float, float] = EYE) -> bool:
    return metres_from(m, place, eye) <= 80 and turn(place["heading"], heading) <= 4


@pytest.fixture(scope="module")
def scene() -> tuple[Map, list[g.Clue], dict]:
    m = Map()
    m.noise()
    clues = planted(m)
    return m, clues, sc.score(m.stack, m.area, clues)


def test_a_planted_truth_comes_first(scene):
    m, clues, result = scene
    first = result["spots"][0]
    assert first["matched"] == first["of"] == 5
    assert is_truth(m, first), (metres_from(m, first), first["heading"])
    assert all(c["ok"] for c in first["clues"])
    worship = first["clues"][0]
    assert worship["distance_m"] == pytest.approx(1200, abs=40)
    assert turn(worship["azimuth"], HEADING - 20) <= 1
    assert worship["why"].startswith("A place of worship 1.2 km away at ")
    road = first["clues"][3]
    assert road["origin"] == "OpenStreetMap" and road["why"].startswith("A road ")


def test_the_result_holds_the_plan_s_keys_and_types(scene):
    m, clues, result = scene
    assert list(result) == ["of", "heat", "levels", "tied", "unread", "spots", "all_but_one", "mirror", "thin",
                            "ruled_out", "weak", "worth", "unloaded", "checks_used", "credits", "missing", "dropped",
                            "took_s"]
    # every place that could rank as high read closely, or how many were not (`unread`)
    assert result["unread"] is None or set(result["unread"]) == {"places", "says"}
    assert result["dropped"] == []
    assert result["of"] == 5
    heat = result["heat"]
    assert set(heat) == {"bounds", "width", "height", "matched", "against", "heading"}
    south, west, north, east = heat["bounds"]
    assert south < LAT0 < north and west < LON0 < east
    matched = np.frombuffer(base64.b64decode(heat["matched"]), np.uint8).reshape(heat["height"], heat["width"])
    against = np.frombuffer(base64.b64decode(heat["against"]), np.uint8).reshape(matched.shape)
    heading = np.frombuffer(base64.b64decode(heat["heading"]), np.uint8).reshape(matched.shape)
    inside = matched != 255
    assert inside.mean() > 0.9 and matched[inside].max() == 5
    assert ((against == 255) == ~inside).all()
    # a clue is found, against or unknown: only trees, road and rail have a `known` here, so only they may
    # count against a place, and each place is read at its heading with the fewest against
    assert (matched[inside] + against[inside] <= 5).all() and 0 < against[inside].max() <= 3
    assert (heading[inside & (matched > 0)] < 180).all() and (heading[~inside] == 255).all()
    levels = result["levels"]
    assert all({"against", "matched", "places"} <= set(level) <= {"against", "matched", "places", "unread"}
               and level["places"] > 0 for level in levels)
    pairs = [(level["against"], level["matched"]) for level in levels]
    assert pairs[0] == (0, 5) and pairs == sorted(pairs, key=lambda p: (p[0], -p[1])) and len(set(pairs)) == len(pairs)
    assert sum(level["places"] for level in levels) <= int(inside.sum())
    assert levels[0]["places"] == int((matched == 5).sum())
    spot = result["spots"][0]
    assert set(spot) == {"lat", "lon", "heading", "matched", "against", "of", "clues", "holds"}
    assert spot["against"] == 0
    assert isinstance(spot["heading"], int) and 0 <= spot["heading"] < 360
    for clue in spot["clues"]:
        assert set(clue) == {"id", "ok", "state", "at", "distance_m", "azimuth", "origin", "why"}
        assert clue["state"] == "found"
        assert isinstance(clue["ok"], bool) and isinstance(clue["why"], str) and clue["why"]
        assert "%" not in clue["why"] and "—" not in clue["why"]
    assert [w["id"] for w in result["worth"]] == ["c1", "c2", "c3", "c4", "c5"]
    for worth in result["worth"]:
        assert set(worth) == {"id", "share", "says"} and 0 <= worth["share"] <= 1
        assert (worth["says"] != "") == (worth["share"] > sc.COACH_SHARE)
    assert result["checks_used"] == 0
    assert [h["id"] for h in spot["holds"]] == ["c1", "c2", "c3", "c4", "c5"]
    assert all(isinstance(h["rank_without"], int) and h["rank_without"] >= 1 for h in spot["holds"])
    assert set(result["mirror"]) == {"levels", "says"}
    assert result["thin"] == [] and result["ruled_out"] == [] and result["missing"] == []
    assert result["unloaded"] == []
    for weak in result["weak"]:
        assert set(weak) == {"id", "share", "says"} and 0.8 < weak["share"] <= 1
        assert weak["says"].endswith("little.") and "%" in weak["says"]
    assert result["credits"] == ["© OpenStreetMap contributors"]
    assert isinstance(result["took_s"], float)
    spots = result["spots"]
    assert len(spots) <= sc.SPOTS_MAX
    for a in range(len(spots)):
        for b in range(a):
            assert metres_from(m, spots[a], tuple(float(v) for v in m.grid.xy(
                np.array(spots[b]["lat"]), np.array(spots[b]["lon"])))) >= sc.SPREAD_M - 1


def test_distances_said_twice_too_short_still_find_it():
    m = Map()
    m.noise(seed=5)
    m.point("worship", *toward(EYE, HEADING - 20, 3600))  # said mid (to 2 km): 3.6 km
    m.point("tower", *toward(EYE, HEADING + 15, 2500))
    m.blob("trees", *toward(EYE, HEADING + 40, 560), 40)  # said near (to 300 m): 560 m
    m.line("road", toward(EYE, HEADING - 60, 500), toward(EYE, HEADING - 90, 500))
    m.line("rail", toward(EYE, HEADING + 60, 900), toward(EYE, HEADING + 90, 900), share=0.3)
    clues = [
        g.Clue("c1", "worship", bearing=-20, band="mid"),
        g.Clue("c2", "tower", bearing=15, band="far"),
        g.Clue("c3", "trees", bearing=40, band="near"),
        g.Clue("c4", "road", bearing=-70, slack=5, band="mid"),
        g.Clue("c5", "rail", bearing=75, slack=5, band="mid"),
    ]
    first = sc.score(m.stack, m.area, clues)["spots"][0]
    # the same things seen from a cell a little off fit as well: the place is the truth's, within a spread
    assert first["matched"] == 5 and metres_from(m, first) < sc.SPREAD_M and turn(first["heading"], HEADING) <= 5


def test_one_wrong_clue_leaves_the_truth_among_all_but_one():
    m = Map()
    m.noise(seed=7)
    clues = planted(m) + [g.Clue("c6", "water", bearing=-5, band="near")]  # no water anywhere near
    # a few lakes elsewhere, so other places match the wrong clue
    rng = np.random.default_rng(1)
    for _ in range(8):
        m.blob("water", rng.uniform(-6000, 6000), rng.uniform(-6000, 6000), 150)
    result = sc.score(m.stack, m.area, clues)
    near = [p for p in result["all_but_one"] if metres_from(m, p) <= 80]
    assert near and near[0]["missing"] == "c6" and turn(near[0]["heading"], HEADING) <= 4
    truth = [s for s in result["spots"] if metres_from(m, s) <= 80][0]
    assert truth["matched"] == 5
    assert next(c for c in truth["clues"] if c["id"] == "c6")["why"].startswith("No water on the map that way")


def test_a_thing_missing_from_the_map_scores_nothing_and_never_counts_against(scene):
    m, clues, _ = scene
    stack = g.MapStack(m.grid, dict(m.stack.presence), dict(m.stack.known), dict(m.stack.origin),
                       dict(m.stack.points), credits=list(m.stack.credits), missing=["Overture"])
    del stack.presence["trees"]
    result = sc.score(stack, m.area, clues)
    assert result["levels"][0]["against"] == 0 and result["levels"][0]["matched"] == 4
    assert result["spots"][0]["matched"] == 4 and result["spots"][0]["against"] == 0
    assert heat_at(m, result, EYE) == 4  # the truth keeps every other clue: nothing counts against it
    first = result["spots"][0]["clues"][2]
    assert not first["ok"] and first["at"] is None and first["state"] == "unknown"
    assert first["why"] == "No trees on the map that way, within 620 m: the map may lack it"
    assert result["missing"] == ["Overture"]


def around(m: Map, at: tuple[float, float], metres: float = 20.0) -> list[tuple[float, float]]:
    """A tiny area round a point: the search then reads that place alone."""
    lat, lon = (float(v) for v in m.grid.latlon(np.array(at[0]), np.array(at[1])))
    d = metres / K
    return [(lat - d, lon - d), (lat - d, lon + d), (lat + d, lon + d), (lat + d, lon - d)]


def test_none_that_way_counts_against_only_where_the_map_is_complete():
    def run(known: float) -> dict:
        m = Map(known=known)
        m.noise(seed=11)
        clues = planted(m)
        # water behind, where the photo says there is none
        m.blob("water", *toward(EYE, HEADING + 180, 700), 150)
        clues.append(g.Clue("c6", "water", side="behind", band="mid", seen=False))
        return sc.score(m.stack, around(m, EYE), clues)["spots"][0]

    full, thin = run(1.0), run(0.2)
    assert full["matched"] == 5 and full["against"] == 1 and not full["clues"][5]["ok"]
    assert full["clues"][5]["state"] == "against"
    assert full["clues"][5]["why"].endswith("where the photo shows none")
    assert thin["matched"] == 5 and thin["against"] == 0 and not thin["clues"][5]["ok"]
    assert thin["clues"][5]["state"] == "unknown"
    assert thin["clues"][5]["why"].endswith("but the map is thin here")


def test_sure_water_rules_places_out_and_nothing_else_does():
    m = Map()
    m.noise(seed=13)
    clues = planted(m)
    m.blob("water", *toward(EYE, HEADING, 200), 60)
    sure = clues + [g.Clue("c6", "water", bearing=0, slack=4, band="near", sure=True)]
    result = sc.score(m.stack, m.area, sure)
    assert result["ruled_out"][0]["id"] == "c6" and result["ruled_out"][0]["places"] > 1000
    assert is_truth(m, result["spots"][0]) and result["spots"][0]["matched"] == 6
    matched = np.frombuffer(base64.b64decode(result["heat"]["matched"]), np.uint8)
    loose = sc.score(m.stack, m.area, clues + [g.Clue("c6", "water", bearing=0, slack=4, band="near")])
    loose_matched = np.frombuffer(base64.b64decode(loose["heat"]["matched"]), np.uint8)
    inside = matched != 255
    assert (matched[inside] == 0).sum() > (loose_matched[inside] == 0).sum()
    assert loose["ruled_out"] == []
    # sure on a kind the map may miss rules nothing out
    trees = sc.score(m.stack, m.area, clues[:2] + [g.Clue("c3", "trees", bearing=40, band="near", sure=True)])
    assert trees["spots"][0]["matched"] == 3
    assert trees["ruled_out"] == []
    # nor where the map is not complete
    m.stack.known["water"][:] = 0.1
    assert sc.score(m.stack, m.area, sure)["ruled_out"][0]["places"] == 0


def test_facing_narrows_the_headings(scene):
    m, clues, _ = scene
    towards = sc.score(m.stack, m.area, clues, facing=["s", "sw"])
    assert is_truth(m, towards["spots"][0])
    # headings are whole degrees: the degree holding a sector's edge (157.5°) is in it
    assert all(157 <= s["heading"] <= 247 for s in towards["spots"])
    away = sc.score(m.stack, m.area, clues, facing=["n"])
    assert away["spots"] and all(turn(s["heading"], 0) <= 23 for s in away["spots"])
    assert not any(is_truth(m, s) for s in away["spots"])
    heading = np.frombuffer(base64.b64decode(away["heat"]["heading"]), np.uint8)
    turned = heading[heading != 255].astype(float) * 2
    assert np.all((turned <= 25) | (turned >= 335))


def test_a_mirrored_decoy_says_whether_the_clues_tell_places_apart(scene):
    m, clues, result = scene
    assert "tell places apart" in result["mirror"]["says"] or "against" in result["mirror"]["says"]
    # the mirror is read on the coarse eyes, which only rule places out: it reaches no better level than the
    # photo's own drawing does
    mirrored, top = result["mirror"]["levels"][0], result["levels"][0]
    assert sc.level(mirrored["matched"], mirrored["against"]) <= sc.level(top["matched"], top["against"])
    # a road dead ahead and another dead behind: the same set in a mirror
    symmetric = [g.Clue("a", "road", bearing=0, slack=5, band="mid"), g.Clue("b", "road", side="behind")]
    says = sc.score(m.stack, m.area, symmetric)["mirror"]["says"]
    assert says.startswith("Mirrored, ") and says.endswith("these landmarks don't tell places apart.")


def test_the_angle_between_two_points_reranks():
    m = Map()
    clues = [g.Clue("w", "worship", bearing=0, band="mid"), g.Clue("t", "tower", bearing=30, band="mid"),
             g.Clue("f", "trees", bearing=60, slack=3, distance_m=200)]
    right, wrong = (-1000.0, 0.0), (1000.0, 0.0)
    # at the right place they stand 30° apart, as in the photo; at the wrong one 36°, which each slack
    # allows. Every eye on the arc through two points sees them at one angle, whatever the heading, so
    # trees measured 200 m off pin each place down.
    for eye, tower in ((right, 130), (wrong, 136)):
        m.point("worship", *toward(eye, 100, 1000))
        m.point("tower", *toward(eye, tower, 1500))
        m.blob("trees", *toward(eye, 160, 200), 20)
    result = sc.score(m.stack, m.area, clues)
    first = result["spots"][0]
    assert first["matched"] == 3 and metres_from(m, first, right) <= 60
    assert "30° from the place of worship as in the photo" in first["clues"][1]["why"]
    assert any(s["matched"] == 3 and metres_from(m, s, wrong) <= 150 for s in result["spots"][1:])


def l_shape(cx: float, cy: float) -> np.ndarray:
    return np.array([(0, 0), (30, 0), (30, 10), (10, 10), (10, 25), (0, 25)], float) + (cx - 12, cy - 9)


def rectangle(cx: float, cy: float, w: float = 30, h: float = 12) -> np.ndarray:
    return np.array([(0, 0), (w, 0), (w, h), (0, h)], float) + (cx - w / 2, cy - h / 2)


def test_a_drawn_outline_picks_the_l_shaped_footprint_over_rectangles():
    m = Map()
    m.noise(seed=17, trees=0, roads=0, points=0)
    eyes = [(-1200.0, 800.0), (1000.0, -900.0), (200.0, 1300.0)]
    for k, eye in enumerate(eyes):
        x, y = toward(eye, HEADING + 10, 220)
        m.footprint(l_shape(x, y) if k == 1 else rectangle(x, y))
        m.point("worship", *toward(eye, HEADING - 20, 1200))
    drawn = g.Shape("polygon", ((-5.0, 210.0), (25.0, 210.0), (25.0, 220.0), (5.0, 220.0), (5.0, 235.0),
                                (-5.0, 235.0)))
    clues = [g.Clue("b", "buildings", bearing=10, band="near", shape=drawn),
             g.Clue("w", "worship", bearing=-20, band="mid")]
    result = sc.score(m.stack, m.area, clues)
    # the L can be seen at that bearing from other eyes too; the rectangles' places never match both. The two
    # bearings leave a line of places seeing both where the photo has them: the one fitting best may stand a
    # few fine eyes off the camera
    truth = [s for s in result["spots"] if metres_from(m, s, eyes[1]) <= 100]
    assert truth and truth[0]["matched"] == 2
    assert truth[0]["clues"][0]["why"].startswith("A building of that outline")
    assert all(s["matched"] < 2 for s in result["spots"] if min(metres_from(m, s, eyes[0]), metres_from(m, s, eyes[2])) <= 60)
    assert all(s["clues"][0]["ok"] is False or s["clues"][0]["why"].startswith("A building of that outline")
               for s in result["spots"])
    # the same L traced by a machine as two rectangles still fits
    m.stack.footprints[1:2] = [rectangle(0, 0)]
    split = toward(eyes[1], HEADING + 10, 220)
    m.stack.footprints[1] = np.array([(0, 0), (30, 0), (30, 10), (0, 10)], float) + (split[0] - 12, split[1] - 9)
    m.stack.footprints.append(np.array([(0, 10), (10, 10), (10, 25), (0, 25)], float) + (split[0] - 12, split[1] - 9))
    again = sc.score(m.stack, m.area, clues)["spots"]
    assert any(s["matched"] == 2 and metres_from(m, s, eyes[1]) <= 100 for s in again)


def test_a_drawn_road_line_reranks_where_the_road_runs_that_way():
    m = Map()
    along, across = (-1000.0, 600.0), (1000.0, -600.0)
    # the photo's road runs from 400 m ahead-left to 600 m ahead-right
    drawn = g.Shape("line", ((-200.0, 400.0), (0.0, 500.0), (250.0, 600.0)))
    world = g.to_world(np.array(drawn.points), HEADING)
    m.line("road", (along[0] + world[0, 0], along[1] + world[0, 1]), (along[0] + world[-1, 0], along[1] + world[-1, 1]))
    # elsewhere a road crosses the same wedge square to the way the photo has it
    mid = toward(across, HEADING, 500)
    m.line("road", toward(mid, HEADING + 90 + 60, 300), toward(mid, HEADING - 30, 300))
    for eye in (along, across):
        m.point("tower", *toward(eye, HEADING + 25, 1500))
    clues = [g.Clue("r", "road", bearing=0, slack=20, band="mid", shape=drawn),
             g.Clue("t", "tower", bearing=25, band="mid")]
    result = sc.score(m.stack, m.area, clues)
    first = result["spots"][0]
    assert first["matched"] == 2 and metres_from(m, first, along) < sc.SPREAD_M
    assert first["clues"][0]["why"].startswith("A road along the drawn line")


def test_holds_says_which_clue_holds_a_place(scene):
    m, clues, result = scene
    holds = {h["id"]: h["rank_without"] for h in result["spots"][0]["holds"]}
    # without the tower or the place of worship, many places match as many clues
    assert holds["c1"] > 1 and holds["c2"] > 1


def test_the_cache_makes_a_rescore_fast():
    m = Map()
    m.noise(seed=19)
    clues = planted(m)
    cache = sc.Cache()
    t0 = time.perf_counter()
    first = sc.score(m.stack, m.area, clues, cache=cache)
    cold = time.perf_counter() - t0
    turned = [*clues[:3], g.Clue("c4", "road", bearing=-65, slack=5, band="mid"), clues[4]]
    t0 = time.perf_counter()
    again = sc.score(m.stack, m.area, turned, cache=cache)
    warm = time.perf_counter() - t0
    assert cache.hits > 0 and cache.nbytes > 0
    assert warm < cold * 0.75, (cold, warm)
    assert first["spots"][0]["matched"] == again["spots"][0]["matched"] == 5
    # a fresh cache gives the same answer
    fresh = sc.score(m.stack, m.area, turned)
    assert fresh["levels"] == again["levels"] and fresh["spots"][0] == again["spots"][0]
    # another map drops what the cache held
    sc.score(Map().stack, m.area, clues[:1], cache=cache)
    assert cache.nbytes < 50 * 2**20


def test_a_small_area_scores_within_its_time_budget():
    m = Map()
    m.noise(seed=23)
    clues = planted(m) + [g.Clue("c6", "buildings", side="left", band="near"),
                          g.Clue("c7", "field", bearing=-30, band="far")]
    t0 = time.perf_counter()
    sc.score(m.stack, m.area, clues)
    assert time.perf_counter() - t0 < 15 * PATIENCE


def test_no_clue_and_an_area_off_the_map_give_an_empty_result():
    m = Map()
    empty = sc.score(m.stack, m.area, [])
    assert empty["of"] == 0 and empty["spots"] == [] and empty["levels"] == []
    assert empty["mirror"] == {"levels": [], "says": ""}
    off = sc.score(m.stack, square(1000, lat0=10.0), [g.Clue("a", "road")])
    assert off["heat"]["width"] * off["heat"]["height"] == 0 and off["spots"] == []
    with pytest.raises(ValueError):
        sc.score(m.stack, m.area[:2], [])
    with pytest.raises(ValueError):
        sc.score(m.stack, m.area, [g.Clue("a", "lighthouse")])


def test_the_wedges_add_up_to_the_ring_and_point_the_right_way():
    ring = sc.kernels(100.0, 1000.0, 25.0, weighted=False)
    assert ring.shape[0] == sc.AZIMUTH_BINS
    half = ring.shape[1] // 2
    area = ring.sum() * 25.0**2
    assert area == pytest.approx(math.pi * (1000.0**2 - 100.0**2), rel=0.01)
    north = ring[:, half - 20, half]  # 500 m north of the eye
    east = ring[:, half, half + 20]
    assert north.argmax() in (0, sc.AZIMUTH_BINS - 1) and east.argmax() in (17, 18)


@pytest.mark.parametrize("lo,hi", [(-2, 0), (-1, 1), (70, 72), (-27, -9), (5, 5), (60, 80)])
def test_a_wedge_reads_its_bins_round_the_turn(lo, hi):
    holds = np.random.default_rng(lo + 100).random((sc.AZIMUTH_BINS, 7)).astype(np.float16)
    got = sc._wedge(holds, lo, hi)
    for t in range(sc.AZIMUTH_BINS):
        want = sum(holds[(t + k) % sc.AZIMUTH_BINS].astype(np.float32) for k in range(lo, hi + 1))
        assert got[t] == pytest.approx(want, rel=1e-5)


def test_the_cache_keeps_to_its_budget():
    cache = sc.Cache(budget=3_000)
    for k in range(5):
        cache.get(k, lambda: np.zeros(1000, np.uint8))
    assert cache.nbytes <= 3_000 and cache.get(4, lambda: None) is not None
    assert cache.get(0, lambda: "made again") == "made again"


def test_a_read_only_map_with_points_drawn_only_as_presence_still_scores():
    m = Map()
    clues = planted(m)
    # the tower given as a presence cell only, as a source without coordinates would give it
    col, row = m.cell(*toward(EYE, HEADING + 15, 2500))
    m.stack.presence["tower"] = np.zeros(m.grid.shape, np.float32)
    m.stack.presence["tower"][row, col] = 1.0
    del m.stack.points["tower"]
    for layers in (m.stack.presence, m.stack.known, m.stack.origin):
        for array in layers.values():
            array.setflags(write=False)
    m.stack.thin = ["OpenStreetMap has 15% of the buildings Overture holds here."]  # type: ignore[attr-defined]
    result = sc.score(m.stack, m.area, clues)
    assert is_truth(m, result["spots"][0]) and result["spots"][0]["matched"] == 5
    assert result["thin"] == []  # the API fills it from the map's coverage, not the search


def test_a_clue_holds_only_for_the_first_thing_of_its_kind_along_the_ray():
    m = Map()
    clear, blocked = (-1000.0, 0.0), (1000.0, 0.0)
    for eye in (clear, blocked):
        # a road across the view 800 m ahead, and a tower to fix the heading
        mid = toward(eye, 0, 800)
        m.line("road", (mid[0] - 300, mid[1]), (mid[0] + 300, mid[1]))
        m.point("tower", *toward(eye, 30, 400))
    # in front of one of them, another road 50 m ahead: the photo would show that one first
    m.line("road", (blocked[0] - 100, blocked[1] + 50), (blocked[0] + 100, blocked[1] + 50))
    clues = [g.Clue("r", "road", bearing=0, band="mid"), g.Clue("t", "tower", bearing=30, band="near")]
    seen = {}
    for name, eye in (("clear", clear), ("blocked", blocked)):
        lat, lon = (float(v) for v in m.grid.latlon(np.array(eye[0]), np.array(eye[1])))
        d = 20 / K  # the eye's own cells: the near road stands 30 m ahead of any of them at least
        tiny = [(lat - d, lon - d), (lat - d, lon + d), (lat + d, lon + d), (lat + d, lon - d)]
        seen[name] = sc.score(m.stack, tiny, clues)["spots"][0]
    assert seen["clear"]["matched"] == 2 and seen["clear"]["clues"][0]["distance_m"] == pytest.approx(800, abs=40)
    assert seen["blocked"]["matched"] == 1


def road_grid(m: Map, spacing: float, clear: tuple[float, float] | None = None, radius: float = 0.0) -> None:
    """Roads every `spacing` metres both ways, none within `radius` of `clear`."""
    span = m.grid.width * m.grid.res_m / 2
    for at in np.arange(-span, span, spacing):
        for p, q in (((at, -span), (at, span)), ((-span, at), (span, at))):
            pts = np.linspace(p, q, 400)
            if clear is not None:
                pts = pts[np.hypot(pts[:, 0] - clear[0], pts[:, 1] - clear[1]) > radius]
            for a, b in zip(pts[:-1], pts[1:]):
                if math.hypot(*(b - a)) < 2 * spacing:
                    m.line("road", tuple(a), tuple(b))


def test_within_a_count_the_rarer_clue_ranks_first():
    m = Map()
    tower = (-600.0, 300.0)
    m.point("tower", *tower)  # the one tower, in a clearing with no road for 1.5 km round it
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)  # both maps trusted: a miss is against
    road_grid(m, 150.0, clear=tower, radius=1500.0)
    clues = [g.Clue("t", "tower", bearing=0, band="near"), g.Clue("r", "road", bearing=90, band="near")]
    result = sc.score(m.stack, m.area, clues)
    assert result["levels"][0]["against"] == 1 and result["levels"][0]["matched"] == 1
    first = result["spots"][0]
    assert first["matched"] == 1 and first["clues"][0]["ok"] and not first["clues"][1]["ok"]
    assert first["clues"][1]["state"] == "against"


def test_a_clue_lining_up_from_most_views_is_said_to_tell_little():
    m = Map()
    road_grid(m, 150.0)
    m.point("tower", *toward(EYE, HEADING, 1200))
    clues = [g.Clue("t", "tower", bearing=0, band="mid"), g.Clue("r", "road", bearing=90, band="near")]
    weak = {w["id"]: w for w in sc.score(m.stack, m.area, clues)["weak"]}
    assert list(weak) == ["r"] and weak["r"]["share"] > sc.WEAK_SHARE
    assert weak["r"]["says"] == f"The road lines up in {round(100 * weak['r']['share'])}% of the views here: it tells little."


@pytest.mark.parametrize("size", [12_000.0, 14_900.0, 15_100.0, 20_000.0])
def test_eyes_stay_within_their_target_whatever_the_area_s_size(size):
    m = Map(size_m=size, margin_m=500.0)
    eyes = sc._eyes(m.stack, m.area)
    assert sc.EYES_TARGET / 4.5 <= eyes.count <= sc.EYES_TARGET


def test_an_area_just_under_15_km_scores_within_its_time_budget():
    m = Map(size_m=14_900.0)
    m.noise(seed=37, trees=150, roads=40, points=30)
    clues = planted(m)
    cache = sc.Cache()
    t0 = time.perf_counter()
    first = sc.score(m.stack, m.area, clues, cache=cache)
    cold = time.perf_counter() - t0
    inside = np.frombuffer(base64.b64decode(first["heat"]["matched"]), np.uint8) != 255
    assert inside.sum() <= sc.EYES_TARGET
    t0 = time.perf_counter()
    sc.score(m.stack, m.area, [*clues[:3], g.Clue("c4", "road", bearing=-65, slack=5, band="mid"), clues[4]],
             cache=cache)
    warm = time.perf_counter() - t0
    # the readings fit the cache: an edit re-reads the edited clue only
    assert cold < 30 * PATIENCE and warm < 6 * PATIENCE and warm < cold / 2, (cold, warm)


def test_the_quick_pass_leaves_out_the_ground_under_the_camera_as_the_closer_check_does():
    m = Map()
    col, row = m.cell(0.0, 0.0)
    eye = (m.grid.x0 + (col + 0.5) * RES, m.grid.top - (row + 0.5) * RES)
    # a pond under the camera, filling its own cell: the wedges read it on the diagonals (45° and so on)
    m.stack.presence["water"][row, col] = 1.0
    m.blob("water", *toward(eye, 47.5, 1500), 150)  # the lake the photo shows, 1.5 km off at 47.5°
    cache = sc.Cache()
    eyes = sc._eyes(m.stack, m.area)
    at = int(np.argmin(np.hypot(eyes.x - eye[0], eyes.y - eye[1])))
    read = sc._read(m.stack, eyes, g.Clue("w", "water", bearing=0, band="mid"), cache)
    assert read.entry is not None
    shows = np.unpackbits(read.entry.open[:, at])[:sc.AZIMUTH_BINS].astype(bool)
    assert shows[int(47.5 // sc.BIN_DEG)]  # the quick pass: the lake shows first that way
    rays = sc._rays(read, m.stack, eyes.x[[at]], eyes.y[[at]], np.array([[47.0]]))
    assert rays[0, 0]  # and the closer check agrees


def test_a_clue_whose_kind_was_not_loaded_is_said_so_and_left_out_of_the_count():
    m = Map()
    m.noise(seed=31)
    clues = planted(m)
    # towers not asked for: data.py lays one blank layer the map trusts nowhere, and no points
    blank = np.zeros(m.grid.shape, np.float32)
    m.stack.points["tower"] = np.zeros((0, 2))
    m.stack.presence["tower"] = blank
    m.stack.known["tower"] = blank
    result = sc.score(m.stack, m.area, clues)
    says = "Towers weren't loaded for this area: load the map data again."
    assert result["of"] == 4 and result["unloaded"] == [{"id": "c2", "says": says}]
    assert result["levels"][0] == {"against": 0, "matched": 4, "places": result["levels"][0]["places"]}
    assert all(level["matched"] <= 4 and level["against"] <= 4 for level in result["levels"])
    first = result["spots"][0]
    assert first["matched"] == 4 and first["of"] == 4
    assert [line["id"] for line in first["clues"]] == ["c1", "c2", "c3", "c4", "c5"]
    assert first["clues"][1]["ok"] is False and first["clues"][1]["why"] == says
    assert first["clues"][1]["state"] == "unknown"
    assert [hold["id"] for hold in first["holds"]] == ["c1", "c3", "c4", "c5"]
    assert all(place["missing"] != "c2" for place in result["all_but_one"])
    # a kind read and found absent is still searched: it scores nothing there, and stays in the count
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    again = sc.score(m.stack, m.area, clues)
    assert again["of"] == 5 and again["unloaded"] == []


def test_a_thing_seen_with_no_idea_how_far_is_looked_for_all_along_its_ray():
    def seen(*waters: tuple[float, float], band: str = "any") -> dict:
        m = Map(margin_m=8000.0)
        m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
        m.point("tower", *toward(EYE, HEADING, 1200))  # fixes the heading
        for metres, radius in waters:
            m.blob("water", *toward(EYE, HEADING - 20, metres), radius)
        clues = [g.Clue("t", "tower", bearing=0, band="mid"), g.Clue("w", "water", bearing=-20, slack=3, band=band)]
        lat, lon = (float(v) for v in m.grid.latlon(np.array(EYE[0]), np.array(EYE[1])))
        d = 20 / K
        tiny = [(lat - d, lon - d), (lat - d, lon + d), (lat + d, lon + d), (lat + d, lon - d)]
        return next(c for c in sc.score(m.stack, tiny, clues)["spots"][0]["clues"] if c["id"] == "w")

    near, far = seen((300.0, 60.0)), seen((6000.0, 250.0))
    assert near["state"] == far["state"] == "found"
    assert near["distance_m"] == pytest.approx(300, abs=80) and far["distance_m"] == pytest.approx(6000, rel=0.1)
    # still the first of its kind that way: a nearer one in front is the one the photo shows, and read
    hidden = seen((100.0, 30.0), (6000.0, 250.0))
    assert hidden["state"] == "found" and hidden["distance_m"] == pytest.approx(100, abs=60)
    # said far, the nearer one in front stands against it
    assert seen((100.0, 30.0), (6000.0, 250.0), band="far")["state"] == "against"
    assert g.Clue("w", "water", band="any").reach() == (g.ANY_NEAR_M, g.REACH_MAX_M)
