"""Landmarks V2 on maps built by hand (engine/landmarks/score.py): what the map holds against a place,
clues drawn where they stand (behind the eye included), a line under the eye, the analyst's checks, and
what each clue is worth.

The maps and helpers are test_landmarks_score's: a small area with a camera planted in it.
"""

from __future__ import annotations

import base64
import math
import time

import cv2
import numpy as np
import pytest
from test_landmarks_score import EYE, HEADING, PATIENCE, K, Map, around, metres_from, toward, turn

from azimut.engine.landmarks import explain
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import score as sc


def plan(azimuth: float, metres: float, heading: float = HEADING) -> tuple[float, float]:
    """Where a thing at compass `azimuth`, `metres` from the eye, stands in the eye's frame (+y ahead)."""
    rel = math.radians(azimuth - heading)
    return metres * math.sin(rel), metres * math.cos(rel)


def drawn(ident: str, kind: str, *points: tuple[float, float], line: bool = False, **over) -> g.Clue:
    shape = g.Shape("line" if line or len(points) == 1 else "polygon", tuple(points))
    return g.Clue(ident, kind, how="plan", shape=shape, **over)


def states(spot: dict) -> dict[str, str]:
    return {clue["id"]: clue["state"] for clue in spot["clues"]}


def at_eye(m: Map, clues: list[g.Clue], eye: tuple[float, float] = EYE, **kw) -> dict:
    """The place `eye` alone, read at its best heading."""
    return sc.score(m.stack, around(m, eye), clues, **kw)["spots"][0]


def towers_trusted(m: Map) -> Map:
    """The map's towers trusted, so the tower clue that fixes the heading counts against the others."""
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    return m


def found_bins(m: Map, clue: g.Clue, eye: tuple[float, float]) -> np.ndarray:
    """The heading bins (their first degree) a raster or drawn clue is found at from `eye`."""
    eyes = sc._eyes(m.stack, m.area)
    read = sc._read(m.stack, eyes, clue, sc.Cache())
    at = int(np.argmin(np.hypot(eyes.x - eye[0], eyes.y - eye[1])))
    return np.flatnonzero(sc._said_at(read, np.array([at]))[:, 0]) * sc.BIN_DEG


# -- found, against, unknown -----------------------------------------------------------------


def test_a_miss_is_against_where_the_map_is_trusted_and_unknown_where_it_is_thin():
    m = Map()
    m.point("tower", *toward(EYE, HEADING, 1200))
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    clues = [g.Clue("t", "tower", bearing=0, band="mid"), g.Clue("r", "road", bearing=30, band="near")]
    full = at_eye(m, clues)  # no road anywhere: the road map, trusted, says no
    assert (full["matched"], full["against"]) == (1, 1) and states(full) == {"t": "found", "r": "against"}
    assert full["clues"][1]["why"] == "No road on the map that way, within 620 m"
    m.stack.known["road"][:] = 0.2  # a thin road map: a road it lacks may simply not be traced
    thin = at_eye(m, clues)
    assert (thin["matched"], thin["against"]) == (1, 0) and states(thin)["r"] == "unknown"
    assert thin["clues"][1]["why"] == "No road on the map that way, within 620 m: the map may lack it"
    # said surely mapped, a miss is against however thin the map; said maybe, never
    surely = at_eye(m, [clues[0], g.Clue("r", "road", bearing=30, band="near", mapped="surely")])
    assert states(surely)["r"] == "against" and surely["against"] == 1
    m.stack.known["road"][:] = 1.0
    maybe = at_eye(m, [clues[0], g.Clue("r", "road", bearing=30, band="near", mapped="maybe")])
    assert states(maybe)["r"] == "unknown" and maybe["against"] == 0


def test_a_nearer_one_in_front_is_against_a_clicked_clue():
    m = Map()
    m.point("tower", *toward(EYE, HEADING, 1200))
    mid = toward(EYE, HEADING, 800)
    m.line("road", toward(mid, HEADING - 90, 300), toward(mid, HEADING + 90, 300))
    near = toward(EYE, HEADING, 60)
    # drawn three cells thick: a diagonal line one cell thick has gaps a ray slips through
    cv2.line(m.stack.presence["road"], m.cell(*toward(near, HEADING - 90, 100)), m.cell(*toward(near, HEADING + 90, 100)),
             0.25, 3)
    spot = at_eye(m, [g.Clue("t", "tower", bearing=0, band="mid"), g.Clue("r", "road", bearing=0, band="mid")])
    assert states(spot)["r"] == "against"
    assert spot["clues"][1]["why"] == "Another road stands nearer on the map, in front of it"


def test_places_rank_by_fewest_against_then_most_found():
    m = Map()
    m.stack.known["tower"] = np.full(m.grid.shape, 0.2, np.float32)  # towers are mapped late: thin
    # the truth: a road ahead, trees left, and an antenna nobody mapped
    m.line("road", toward(EYE, HEADING - 5, 300), toward(EYE, HEADING + 5, 300))
    m.blob("trees", *toward(EYE, HEADING - 40, 200), 40)
    # a decoy: a mapped tower lines up, the road too, but where the trees should be the map (trusted) has none
    decoy = (-1200.0, 900.0)
    m.line("road", toward(decoy, HEADING - 5, 300), toward(decoy, HEADING + 5, 300))
    m.point("tower", *toward(decoy, HEADING + 10, 700))
    clues = [g.Clue("r", "road", bearing=0, slack=5, band="mid"), g.Clue("w", "trees", bearing=-40, band="near"),
             g.Clue("t", "tower", bearing=10, band="mid")]
    result = sc.score(m.stack, m.area, clues)
    first = result["spots"][0]
    # the place round the truth comes first, nothing against it (a fine eye there may even see the decoy's
    # tower lined up as well)
    assert metres_from(m, first) < sc.SPREAD_M and first["against"] == 0 and first["matched"] >= 2
    truth = at_eye(m, clues)
    assert (truth["matched"], truth["against"]) == (2, 0)
    assert states(truth) == {"r": "found", "w": "found", "t": "unknown"}
    # the heat's levels are the sweep's counts, read by bin: a spot read ray by ray may fall under its cell's
    assert result["levels"][0]["against"] == 0
    lured = at_eye(m, clues, eye=decoy)
    assert (lured["matched"], lured["against"]) == (2, 1) and states(lured) == {"r": "found", "w": "against", "t": "found"}
    assert sc.level(2, 0) > sc.level(lured["matched"], lured["against"]) > sc.level(1, 1)
    # the heat says how many clues the map holds against each place
    heat = result["heat"]
    against = np.frombuffer(base64.b64decode(heat["against"]), np.uint8)
    matched = np.frombuffer(base64.b64decode(heat["matched"]), np.uint8)
    assert ((against == 255) == (matched == 255)).all() and against[against != 255].max() <= 2
    # one short: the missing clue is named with what the map says of it
    short = [p for p in result["all_but_one"] if metres_from(m, p) < sc.SPREAD_M]
    assert short and short[0]["missing"] == "t" and short[0]["state"] == "unknown"


# -- drawn clues ------------------------------------------------------------------------------


def test_a_road_drawn_under_the_eye_binds_the_heading_to_the_way_it_runs():
    m = Map()
    # the road runs 340° through the eye; another crosses it 400 m on, and a third runs north-south 600 m east
    m.line("road", toward(EYE, 160, 2000), toward(EYE, 340, 2000))
    cross = toward(EYE, 340, 400)
    m.line("road", toward(cross, 70, 800), toward(cross, 250, 800))
    off = (EYE[0] + 600.0, EYE[1])
    m.line("road", toward(off, 0, 900), toward(off, 180, 900))
    road = drawn("r", "road", (0.0, -120.0), (0.0, 0.0), (0.0, 400.0), line=True, on_eye=True)
    bins = found_bins(m, road, EYE)
    ways = np.minimum(np.abs((bins + 2.5 - 340 + 180) % 360 - 180), np.abs((bins + 2.5 - 160 + 180) % 360 - 180))
    assert len(bins) and ways.max() <= 25, bins
    assert any(abs((b - 340 + 180) % 360 - 180) <= 10 for b in bins)
    # 300 m from any road, never: the eye does not stand on one
    assert len(found_bins(m, road, (EYE[0] - 300.0, EYE[1] + 50.0))) == 0
    spot = at_eye(m, [road])
    assert spot["clues"][0]["state"] == "found"
    assert min(turn(spot["heading"], 340), turn(spot["heading"], 160)) <= 25
    assert spot["clues"][0]["why"].startswith("A road under the eye, running ")
    assert sc.score(m.stack, around(m, (EYE[0] - 300.0, EYE[1] + 50.0)), [road])["spots"] == []


def test_a_drawn_thing_stands_where_it_is_drawn_behind_the_eye_included():
    m = towers_trusted(Map())
    m.point("tower", *toward(EYE, HEADING, 1200))
    m.blob("buildings", *toward(EYE, HEADING + 180, 150), 15)  # behind, 150 m
    m.blob("buildings", *toward(EYE, HEADING + 180, 45), 10)  # and a nearer one on the same line
    tower = g.Clue("t", "tower", bearing=0, band="mid")
    behind = drawn("b", "buildings", (0.0, -150.0))
    spot = at_eye(m, [tower, behind])
    assert spot["matched"] == 2 and turn(spot["heading"], HEADING) <= 3
    line = spot["clues"][1]
    assert line["state"] == "found" and line["distance_m"] == pytest.approx(150, abs=40)
    assert turn(line["azimuth"], HEADING + 180) <= 20
    # clicked behind at that distance instead, the nearer building would stand in front of it
    clicked = at_eye(m, [tower, g.Clue("b", "buildings", bearing=180, slack=3, distance_m=150)])
    assert states(clicked)["b"] == "against"
    # drawn ahead rather than behind, it is not there
    ahead = at_eye(m, [tower, drawn("b", "buildings", (0.0, 150.0))])
    assert states(ahead)["b"] == "against"


def test_a_drawn_wood_is_read_over_its_area_and_its_give_widens_it():
    m = towers_trusted(Map())
    m.point("tower", *toward(EYE, HEADING, 1200))
    m.blob("trees", *toward(EYE, HEADING - 45, 400), 80)
    tower = g.Clue("t", "tower", bearing=0, band="mid")
    cx, cy = plan(HEADING - 45, 400)
    wood = drawn("w", "trees", (cx - 60, cy - 60), (cx + 60, cy - 60), (cx + 60, cy + 60), (cx - 60, cy + 60))
    assert states(at_eye(m, [tower, wood])) == {"t": "found", "w": "found"}
    # the same wood drawn 50° off, to the right: not there
    rx, ry = plan(HEADING + 45, 400)
    right = drawn("w", "trees", (rx - 60, ry - 60), (rx + 60, ry - 60), (rx + 60, ry + 60), (rx - 60, ry + 60))
    assert states(at_eye(m, [tower, right]))["w"] == "against"
    # drawn 30° off it is out of its give's angle, and found once that is widened
    sx, sy = plan(HEADING - 15, 400)
    off = [(sx - 30, sy - 30), (sx + 30, sy - 30), (sx + 30, sy + 30), (sx - 30, sy + 30)]
    assert states(at_eye(m, [tower, drawn("w", "trees", *off)]))["w"] == "against"
    assert states(at_eye(m, [tower, drawn("w", "trees", *off, give=g.Give(angle=35.0))]))["w"] == "found"


def test_a_drawn_tower_is_a_point_and_a_drawn_building_an_outline():
    m = towers_trusted(Map())
    m.point("tower", *toward(EYE, HEADING + 20, 900))
    l_shape = np.array([(0, 0), (30, 0), (30, 10), (10, 10), (10, 25), (0, 25)], float)
    cx, cy = toward(EYE, HEADING - 30, 250)
    m.footprint(l_shape + (cx - 12, cy - 9))
    other = toward(EYE, HEADING - 30, 600)
    m.footprint(np.array([(0, 0), (30, 0), (30, 12), (0, 12)], float) + other)  # a rectangle, farther on
    tower = drawn("t", "tower", plan(HEADING + 20, 800))
    px, py = plan(HEADING - 30, 250)
    house = drawn("b", "buildings", (px - 12, py - 9), (px + 18, py - 9), (px + 18, py + 1), (px - 2, py + 1),
                  (px - 2, py + 16), (px - 12, py + 16))
    spot = at_eye(m, [tower, house])
    assert spot["matched"] == 2 and turn(spot["heading"], HEADING) <= 8
    assert spot["clues"][0]["distance_m"] == pytest.approx(900, abs=30)
    assert spot["clues"][1]["why"].startswith("A building of that outline")


def test_a_drawn_line_is_read_against_the_map_s_line():
    m = towers_trusted(Map())
    m.point("tower", *toward(EYE, HEADING, 1200))
    a, b = toward(EYE, HEADING - 30, 500), toward(EYE, HEADING + 30, 500)
    m.line("road", a, b)
    road = drawn("r", "road", plan(HEADING - 30, 500), plan(HEADING, 430), plan(HEADING + 30, 500), line=True)
    spot = at_eye(m, [g.Clue("t", "tower", bearing=0, band="mid"), road])
    assert spot["clues"][1]["state"] == "found"
    assert spot["clues"][1]["why"].startswith("A road along the drawn line")


def test_a_drawn_clue_said_none_there_counts_against_where_the_map_has_it():
    m = towers_trusted(Map())
    m.point("tower", *toward(EYE, HEADING, 1200))
    m.blob("water", *toward(EYE, HEADING + 90, 300), 60)
    tower = g.Clue("t", "tower", bearing=0, band="mid")
    right = drawn("w", "water", plan(HEADING + 90, 300), seen=False)
    left = drawn("w", "water", plan(HEADING - 90, 300), seen=False)
    assert states(at_eye(m, [tower, right]))["w"] == "against"
    assert states(at_eye(m, [tower, left]))["w"] == "found"


def test_a_drawn_clue_s_mirror_is_drawn_mirrored():
    clue = drawn("r", "road", (-50.0, 100.0), (20.0, 300.0), line=True, give=g.Give(1.5, 5.0, 10.0))
    sketch, _, _ = sc._sketch_of(clue, 25.0)
    mirror, _, _ = sc._sketch_of(clue.mirrored(), 25.0)
    assert [(-x, y) for x, y in sketch.points] == pytest.approx(list(mirror.points))
    assert sketch.need == mirror.need and len(sketch.samples) == len(mirror.samples)


def test_samples_keep_off_the_ground_under_the_eye_and_stay_few():
    long = drawn("r", "road", (0.0, 30.0), (0.0, 9000.0), line=True)
    sketch, near, far = sc._sketch_of(long, 25.0)
    assert 1 <= len(sketch.samples) <= sc.SKETCH_SAMPLES
    assert all(sample[0] >= 1 for sample in sketch.samples)  # never the first ring, the ground under the camera
    # one straight stretch: one part, read the way the line runs (radially here: 0 against the ray)
    assert sketch.need == (math.ceil(sc.SKETCH_MOST * len(sketch.samples)),)
    assert {way for _, _, _, _, way, _ in sketch.samples} == {0}
    assert near <= 30 and far >= 9000


# -- checks ------------------------------------------------------------------------------------


def test_a_check_settles_a_clue_near_where_it_was_made():
    m = Map()
    m.stack.known["tower"] = np.full(m.grid.shape, 0.2, np.float32)
    m.line("road", toward(EYE, HEADING - 5, 300), toward(EYE, HEADING + 5, 300))
    m.blob("trees", *toward(EYE, HEADING - 40, 200), 40)
    clues = [g.Clue("r", "road", bearing=0, slack=5, band="mid"), g.Clue("w", "trees", bearing=-40, band="near"),
             g.Clue("t", "tower", bearing=10, band="mid")]  # the antenna nobody mapped
    lat, lon = (float(v) for v in m.grid.latlon(np.array(EYE[0]), np.array(EYE[1])))
    area = around(m, EYE, 30.0)
    plain = sc.score(m.stack, area, clues)
    assert states(plain["spots"][0])["t"] == "unknown" and plain["checks_used"] == 0
    yes = sc.score(m.stack, area, clues, checks=[g.Check(lat, lon, "t", "yes")])
    spot = yes["spots"][0]
    tower = spot["clues"][2]
    assert yes["checks_used"] == 1 and (spot["matched"], spot["against"]) == (3, 0)
    assert tower["state"] == "checked" and tower["ok"] and tower["origin"] == sc.CHECKED == "Imagery, checked"
    assert tower["why"] == "A tower on the imagery, as checked"
    no = sc.score(m.stack, area, clues, checks=[g.Check(lat, lon, "t", "no")])["spots"][0]
    assert (no["matched"], no["against"]) == (2, 1) and no["clues"][2]["state"] == "against"
    assert no["clues"][2]["why"] == "No tower on the imagery, as checked"
    # the nearest check wins; one farther than CHECK_M from every eye, or naming no clue, settles nothing
    both = sc.score(m.stack, area, clues, checks=[g.Check(lat, lon, "t", "yes"),
                                                   g.Check(lat + 30 / K, lon, "t", "no")])
    assert states(both["spots"][0])["t"] == "checked"
    far = sc.score(m.stack, area, clues, checks=[g.Check(lat + 0.01, lon, "t", "yes"), g.Check(lat, lon, "x", "no")])
    assert far["checks_used"] == 0 and states(far["spots"][0])["t"] == "unknown"
    # checks never reach what the cache keeps: the same score without them is the plain one
    assert sc.score(m.stack, area, clues)["spots"][0] == plain["spots"][0]


def test_a_check_said_of_a_clue_said_none_there_reads_as_said():
    m = Map()
    m.point("tower", *toward(EYE, HEADING, 1200))
    lat, lon = (float(v) for v in m.grid.latlon(np.array(EYE[0]), np.array(EYE[1])))
    clues = [g.Clue("t", "tower", bearing=0, band="mid"), g.Clue("w", "water", bearing=40, band="near", seen=False)]
    spot = at_eye(m, clues, checks=[g.Check(lat, lon, "w", "yes")])
    assert spot["clues"][1]["state"] == "checked" and spot["clues"][1]["why"] == "No water on the imagery, as checked"


# -- worth ------------------------------------------------------------------------------------


def test_every_clue_says_what_it_is_worth_and_the_common_ones_are_coached():
    m = Map()
    span = m.grid.width * m.grid.res_m / 2
    for at in np.arange(-span, span, 150.0):
        m.line("road", (at, -span), (at, span))
        m.line("road", (-span, at), (span, at))
    m.point("tower", *toward(EYE, HEADING, 1200))
    clues = [g.Clue("t", "tower", bearing=0, band="mid"), g.Clue("r", "road", bearing=90, band="near")]
    worth = {w["id"]: w for w in sc.score(m.stack, m.area, clues)["worth"]}
    assert list(worth) == ["t", "r"]
    assert worth["t"]["share"] < 0.05 and worth["t"]["says"] == ""
    assert worth["r"]["share"] > sc.COACH_SHARE
    assert worth["r"]["says"] == explain.worth("road", worth["r"]["share"])
    assert worth["r"]["says"] == (f"The road is found in {round(100 * worth['r']['share'])}% of the views: "
                                  "draw its bend or a junction to say more.")


def test_the_new_words_stay_plain():
    assert explain.worth("buildings", 0.913) == "The buildings are found in 91% of the views: draw one's outline to say more."
    assert explain.unknown("No tower on the map that way, 250 m to 1 km") == (
        "No tower on the map that way, 250 m to 1 km: the map may lack it")
    assert explain.none_drawn("road", 200, 800) == "No road on the map where it is drawn, 200 m to 800 m"
    assert explain.underfoot("road", 340) == "A road under the eye, running 340°"
    assert explain.not_underfoot("rail") == "No railway under the eye on the map"
    assert explain.checked("worship", True) == "A place of worship on the imagery, as checked"
    assert explain.in_front("trees") == "Another wood stands nearer on the map, in front of it"
    for kind in g.KINDS:
        for text in (explain.worth(kind, 0.7), explain.in_front(kind), explain.checked(kind, False)):
            assert "%" not in text.replace("% of the views", "") and "—" not in text


# -- the time budget ------------------------------------------------------------------------------


def test_drawn_clues_keep_the_time_budget_and_an_edit_reads_no_map_again():
    m = Map(size_m=14_900.0)
    m.noise(seed=41, trees=150, roads=40, points=30)
    m.line("road", toward(EYE, HEADING + 180, 2000), toward(EYE, HEADING, 2000))
    clues = [
        drawn("r", "road", (0.0, -150.0), (0.0, 0.0), (0.0, 600.0), line=True, on_eye=True),
        drawn("w", "trees", (-300.0, 200.0), (-200.0, 200.0), (-200.0, 320.0), (-300.0, 320.0)),
        drawn("b", "buildings", (20.0, -90.0)),
        drawn("t", "tower", (-90.0, 700.0)),
        g.Clue("c", "worship", bearing=25, band="mid"),
    ]
    cache = sc.Cache()
    t0 = time.perf_counter()
    sc.score(m.stack, m.area, clues, cache=cache)
    cold = time.perf_counter() - t0
    # the wood dragged 40 m: the same rings, read again for that clue alone
    moved = [*clues[:1], drawn("w", "trees", (-340.0, 200.0), (-240.0, 200.0), (-240.0, 320.0), (-340.0, 320.0)),
             *clues[2:]]
    t0 = time.perf_counter()
    sc.score(m.stack, m.area, moved, cache=cache)
    warm = time.perf_counter() - t0
    assert cold < 30 * PATIENCE and warm < 6 * PATIENCE and warm < cold / 2, (cold, warm)
    assert cache.nbytes <= sc.CACHE_BYTES


def test_a_drawn_area_as_wide_as_the_api_allows_costs_no_more_than_a_small_one():
    m = towers_trusted(Map())
    m.blob("trees", *toward(EYE, HEADING - 40, 600), 200)
    reach = 20_000.0  # the API's farthest, and no metres of give: one sample a few metres apart, were it unbounded
    wood = drawn("w", "trees", (-reach, -reach), (reach, -reach), (reach, reach), (-reach, reach), give=g.Give(metres=0.0))
    t0 = time.perf_counter()
    sketch, near, far = sc._sketch_of(wood, 25.0)
    assert time.perf_counter() - t0 < 0.5 * PATIENCE
    assert 1 <= len(sketch.samples) <= sc.SKETCH_SAMPLES and near == 0 and far >= g.REACH_MAX_M
    clues = [g.Clue("t", "tower", bearing=0, band="mid"), wood]
    m.point("tower", *toward(EYE, HEADING, 1200))
    t0 = time.perf_counter()
    result = sc.score(m.stack, m.area, clues)
    assert time.perf_counter() - t0 < 15 * PATIENCE
    assert result["spots"] and result["of"] == 2
    # a big area is still read where it is: its samples spread over all of it
    pts = np.asarray(sketch.points)
    assert pts[:, 0].min() < -reach / 2 < reach / 2 < pts[:, 0].max()


def test_the_mirror_reads_the_map_alone_whatever_the_analyst_checked():
    m = Map()
    m.noise(seed=3, points=0)
    m.stack.known["tower"] = np.full(m.grid.shape, 0.2, np.float32)  # towers read, and mapped thinly
    # a road ahead and one behind say the same thing mirrored; the antenna nobody mapped says nothing
    clues = [g.Clue("a", "road", bearing=0, slack=5, band="mid"), g.Clue("b", "road", side="behind"),
             g.Clue("t", "tower", bearing=20, band="mid")]
    plain = sc.score(m.stack, m.area, clues)
    assert plain["mirror"]["says"].endswith("these landmarks don't tell places apart.")
    # the analyst sees the antenna from the best place: that place now matches all three, the mirror none,
    # but it is the analyst's look that tells it apart, not the landmarks
    best = plain["spots"][0]
    checked = sc.score(m.stack, m.area, clues, checks=[g.Check(best["lat"], best["lon"], "t", "yes")])
    assert checked["checks_used"] == 1 and checked["levels"][0]["matched"] == 3
    assert checked["mirror"] == plain["mirror"]


def test_where_a_loosely_drawn_thing_stands_is_looked_for_outward_and_not_over_the_whole_map(monkeypatch):
    m = towers_trusted(Map())
    m.blob("trees", *toward(EYE, HEADING - 45, 700), 60)
    m.blob("trees", *toward(EYE, HEADING + 120, 3000), 60)  # another wood, far off
    wood = drawn("w", "trees", plan(HEADING - 45, 500), give=g.Give(distance=10.0))
    eyes = sc._eyes(m.stack, around(m, EYE))
    read = sc._read(m.stack, eyes, wood, sc.Cache())
    reaches: list[float] = []
    real = sc._cells_near

    def spy(stack, kind, x, y, within):
        reaches.append(float(np.max(within)))
        return real(stack, kind, x, y, within)

    monkeypatch.setattr(sc, "_cells_near", spy)
    at = sc._locate_drawn(read, m.stack, EYE[0], EYE[1], int(HEADING))
    assert at is not None and reaches and reaches[0] <= 200 and max(reaches) <= sc.LOCATE_MAX_M
    assert reaches == sorted(reaches)
    # the same cell the whole give would have found: the nearest one to the drawing
    pts = np.asarray(read.sketch.points)
    world = g.to_world(pts, float(HEADING))
    whole = real(m.stack, "trees", EYE[0] + world[:, 0], EYE[1] + world[:, 1], np.full(len(pts), 4500.0))
    pick = int(np.argmin(whole[2]))
    assert at == pytest.approx((float(whole[0][pick]), float(whole[1][pick])))


def test_a_building_traced_on_the_photo_is_found_where_buildings_stand_whatever_its_shape():
    m = towers_trusted(Map())
    m.point("tower", *toward(EYE, HEADING, 1200))
    # a house 140 m off at 20° right, as the map traces it: 14 by 11 m
    cx, cy = toward(EYE, HEADING + 20, 140)
    m.footprint(np.array([(-7.0, -5.5), (7.0, -5.5), (7.0, 5.5), (-7.0, 5.5)]) + (cx, cy))
    # its front traced on the photo and laid on the ground: a sliver 16 m long and a metre deep, askew
    px, py = plan(HEADING + 20, 140)
    sliver = ((px - 8, py - 3), (px + 8, py - 1), (px + 8, py), (px - 8, py - 2))
    tower = g.Clue("t", "tower", bearing=0, band="mid")
    photo = g.Clue("b", "buildings", how="photo", shape=g.Shape("polygon", sliver))
    assert states(at_eye(m, [tower, photo])) == {"t": "found", "b": "found"}
    # drawn on the plan, the same sliver is an outline the map's footprint does not fit
    on_plan = g.Clue("b", "buildings", how="plan", shape=g.Shape("polygon", sliver))
    assert states(at_eye(m, [tower, on_plan]))["b"] == "against"
    # and traced where no building stands, it is against
    qx, qy = plan(HEADING - 60, 140)
    elsewhere = g.Clue("b", "buildings", how="photo", shape=g.Shape("polygon", tuple((x - px + qx, y - py + qy) for x, y in sliver)))
    assert states(at_eye(m, [tower, elsewhere]))["b"] == "against"
