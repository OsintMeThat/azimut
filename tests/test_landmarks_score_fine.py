"""The Landmarks search, V4 (engine/landmarks/score.py): the reach the data must hold, shares said with
their figures, a coarse pass that only rules places out with a fine rescore round the survivors, ties
broken by fit, and the lens and the eye's height searched like the heading. Maps built by hand, as in
test_landmarks_score.
"""

from __future__ import annotations

import math

import numpy as np
import pytest
from dataclasses import replace

from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import score as sc

# -- the reach the data must hold ----------------------------------------------------------------------


def test_reach_of_takes_the_farthest_clue_clicked_or_drawn():
    near = g.Clue("a", "road", bearing=0.0, band="near")
    assert sc.reach_of([near]) == near.reach()[1]
    far = g.Clue("b", "tower", bearing=10.0, band="far")
    assert sc.reach_of([near, far]) == far.reach()[1]
    # a drawn line reaches its farthest point loosened by its give, plus the ring a junction is told by
    drawn = g.Clue("c", "road", how="plan", shape=g.Shape("line", ((0.0, 5.0), (0.0, 2600.0))),
                   give=g.Give(distance=2.0, angle=8.0, metres=15.0))
    assert sc.reach_of([drawn]) == 2600.0 * 2.0 + sc.JUNCTION_RING_M
    assert sc.reach_of([drawn], scale=1.5) == 2600.0 * 1.5 * 2.0 + sc.JUNCTION_RING_M
    # never past the farthest a clue is looked for at all, and anything seen at any distance reaches it
    assert sc.reach_of([g.Clue("d", "tower", bearing=0.0, band="any")]) == g.REACH_MAX_M
    huge = g.Clue("e", "road", how="plan", shape=g.Shape("line", ((0.0, 0.0), (0.0, 14000.0))),
                  give=g.Give(distance=3.0))
    assert sc.reach_of([huge]) == g.REACH_MAX_M
    assert sc.reach_of([]) == 0.0
    # near clues need little map past the area
    assert sc.reach_of([g.Clue("f", "buildings", how="photo", shape=g.Shape(
        "polygon", ((3.0, 10.0), (8.0, 10.0), (8.0, 18.0), (3.0, 18.0))), give=g.Give(distance=2.0))]) < 200.0
    assert math.isfinite(sc.reach_of([near, far, drawn]))


# -- shares said with their figures --------------------------------------------------------------------


def test_a_rare_clue_keeps_its_share_and_none_means_none(monkeypatch):
    from test_landmarks_score import Map

    m = Map()
    m.point("tower", 0.0, 0.0)
    # one tower, 100 m off and one degree wide: a handful of views of the whole area line it up
    rare = g.Clue("rare", "tower", bearing=0.0, slack=1.0, distance_m=100.0)
    nowhere = g.Clue("nowhere", "tower", bearing=0.0, slack=1.0, distance_m=5000.0)  # past the area
    worth = {w["id"]: w["share"] for w in sc.score(m.stack, m.area, [rare, nowhere])["worth"]}
    assert 0.0 < worth["rare"] < 0.0005  # rounded to three places it read 0.0, "found in no place here"
    assert worth["nowhere"] == 0.0
    # read on a few eyes spread over the area, the rare one may fall between them: it is then read on all
    monkeypatch.setattr(sc, "SHARE_EYES", 50)
    worth = {w["id"]: w["share"] for w in sc.score(m.stack, m.area, [rare, nowhere])["worth"]}
    assert worth["rare"] > 0.0
    assert worth["nowhere"] == 0.0


# -- the eye's own cell: a coarse pass that only rules places out, a fine rescore round the survivors -----


def _street(m, eye, heading, *, side=True, house=True, far_house=False):
    """The owner's Street View, laid on the map: the road the camera stands on running ahead, a side road
    leaving it 41 m ahead, 65° to the left, and a shop 10 to 18 m off to the right; and, `far_house`, a
    barn 90 m off, 40° to the left."""
    from test_landmarks_score import toward

    m.line("road", toward(eye, heading + 180, 300), toward(eye, heading, 2600))
    if side:
        junction = toward(eye, heading, 41)
        m.line("road", junction, toward(junction, heading - 65, 400))
    if far_house:
        x, y = toward(eye, heading - 40, 90)
        m.footprint(np.array([(x - 6, y - 6), (x + 6, y - 6), (x + 6, y + 6), (x - 6, y + 6)]))
    if house:
        x, y = toward(eye, heading + 30, 14)
        m.footprint(np.array([(x - 4, y - 4), (x + 4, y - 4), (x + 4, y + 4), (x - 4, y + 4)]))


def _street_clues(give=None, scale=1.0, far_house=False):
    """The street as the photo draws it, in the eye's frame (metres, +y ahead), every distance `scale` times
    what it is (0.64: a Street View, 2.5 m up, read as a person standing, 1.6 m up)."""
    give = give or g.Give(distance=2.0, angle=8.0, metres=15.0)
    side = (-300.0 * scale * math.sin(math.radians(65)), scale * (41.0 + 300.0 * math.cos(math.radians(65))))
    near, far = 10.0 * scale, 18.0 * scale
    ring = tuple((d * math.sin(math.radians(b)), d * math.cos(math.radians(b)))
                 for b, d in ((23, near), (38, near), (38, far), (23, far)))
    out = [g.Clue("road1", "road", how="photo", shape=g.Shape("line", ((-0.35, 5.0), (0.0, 2600.0))), give=give),
           g.Clue("road2", "road", how="photo", shape=g.Shape("line", ((0.0, 41.0 * scale), side)), give=give),
           g.Clue("house", "buildings", how="photo", shape=g.Shape("polygon", ring), give=give)]
    if far_house:
        barn = tuple((d * scale * math.sin(math.radians(b)), d * scale * math.cos(math.radians(b)))
                     for b, d in ((-44, 84), (-36, 84), (-36, 96), (-44, 96)))
        out.append(g.Clue("barn", "buildings", how="photo", shape=g.Shape("polygon", barn), give=give))
    return out


def test_a_camera_off_its_coarse_eye_is_found_by_the_fine_rescore(monkeypatch):
    from test_landmarks_score import Map, metres_from, turn

    monkeypatch.setattr(sc, "EYE_RES_MIN_M", 75.0)  # the spacing a 750 km² area gets
    m = Map()
    coarse = sc._eyes(m.stack, m.area)
    assert coarse.grid.res_m == 75.0
    # the camera stands at a corner of four coarse cells, 53 m from each of their eyes
    centre = int(np.argmin(np.hypot(coarse.x - 600.0, coarse.y + 400.0)))
    eye = (float(coarse.x[centre]) + 37.5, float(coarse.y[centre]) + 37.5)
    heading = 95.0
    _street(m, eye, heading)
    # look-alikes: the same road elsewhere, without its side road or without its shop
    _street(m, (-1300.0, 1100.0), heading, side=False)
    _street(m, (1200.0, 1300.0), heading, house=False)
    _street(m, (-900.0, -1300.0), 275.0, side=False, house=False)
    # drawn as the owner drew it: the eye read too low, every distance 0.64 of what it is, the lens unsure
    clues = _street_clues(g.Give(distance=2.0, angle=11.0, metres=15.0), scale=0.64)
    assert sc._joints_of(clues)  # the side road meets the road under the eye: a junction
    result = sc.score(m.stack, m.area, clues)
    first = result["spots"][0]
    # found where it stands with nothing against, its junction read from fine eyes: the coarse eyes, 53 m
    # off, see it where the drawing does not have it and only rule nothing out
    assert (first["matched"], first["against"]) == (3, 0), first
    assert metres_from(m, first, eye) < 45.0 and turn(first["heading"], heading) <= 10, first
    assert result["levels"][0] == {"against": 0, "matched": 3, "places": result["levels"][0]["places"]}


# -- ties broken by fit, and said ------------------------------------------------------------------------


def test_many_tied_places_rank_by_how_well_the_drawing_fits_and_say_how_many(monkeypatch):
    from test_landmarks_score import HEADING, Map, metres_from, toward

    m = Map()
    along = (-1000.0, 600.0)
    drawn = g.Shape("line", ((-200.0, 400.0), (0.0, 500.0), (250.0, 600.0)))
    world = g.to_world(np.array(drawn.points), HEADING)
    m.line("road", (along[0] + world[0, 0], along[1] + world[0, 1]), (along[0] + world[-1, 0], along[1] + world[-1, 1]))
    for eye in (along, (1000.0, -600.0)):
        m.point("tower", *toward(eye, HEADING + 25, 1500))
    # bits of road everywhere: a road somewhere in a 40° wedge is found from almost every place, but only
    # the planted one runs as far as the drawing does
    rng = np.random.default_rng(4)
    for x, y, a in zip(rng.uniform(-2400, 2400, 2500), rng.uniform(-2400, 2400, 2500), rng.uniform(0, 180, 2500)):
        m.line("road", (x, y), (x + 40 * math.sin(math.radians(a)), y + 40 * math.cos(math.radians(a))))
    clues = [g.Clue("r", "road", bearing=0, slack=20, band="mid", shape=drawn),
             g.Clue("t", "tower", bearing=25, band="mid")]
    # the fine budget far under the tied places: those read again are the ones the drawing fits best
    monkeypatch.setattr(sc, "FINE_EYES_MAX", 900)
    result = sc.score(m.stack, m.area, clues)
    top = result["levels"][0]
    assert (top["matched"], top["against"]) == (2, 0) and top["places"] > 1000
    first = result["spots"][0]
    assert first["matched"] == 2 and metres_from(m, first, along) < sc.SPREAD_M
    tied = result["tied"]
    assert tied["places"] == top["places"] and 0 < tied["shown"] <= sc.SPOTS_MAX
    # the budget ran out before every tied place was read closely: said, never passed off as read
    rough = top["unread"]
    assert 0 < rough < top["places"] and tied["unread"] == rough
    assert result["unread"]["places"] >= rough
    assert result["unread"]["says"].startswith(f"{result['unread']['places']} places that could rank as high")
    assert tied["says"] == (f"{top['places']} places match all 2 with nothing against, {rough} of them read only "
                            f"roughly: the {tied['shown']} the drawing fits best are shown.")
    # with room for them all, nothing is left unread and nothing says so
    monkeypatch.setattr(sc, "FINE_EYES_MAX", 400_000)
    roomy = sc.score(m.stack, m.area, clues)
    assert roomy["unread"] is None and all("unread" not in one for one in roomy["levels"])


# -- the lens and the eye's height, searched like the heading ------------------------------------------


def _through(clues, camera, fov, height):
    """Clues laid on the ground as `camera` lays them, the photo having been taken through `fov` from
    `height`: the inverse of the search's own laying (`score._laid`)."""
    fit = [f for f in sc._fits(sc.Camera(camera.fov_deg, camera.eye_height_m, search_lens=True,
                                         search_height=True)) if f.fov_deg == fov and f.eye_height_m == height]
    across = height / camera.eye_height_m
    ahead = across * math.tan(math.radians(camera.fov_deg) / 2) / math.tan(math.radians(fov) / 2)
    assert not fit or (fit[0].across, fit[0].ahead) == pytest.approx((across, ahead))
    out = []
    for clue in clues:
        points = tuple((x / across, y / ahead) for x, y in clue.shape.points)
        out.append(g.Clue(clue.id, clue.kind, how="photo", shape=g.Shape(clue.shape.kind, points), give=clue.give))
    return out


def test_the_lens_and_the_eye_height_left_unsaid_are_searched_and_said():
    from test_landmarks_score import Map, metres_from, turn

    m = Map()
    eye, heading = (625.0, -350.0), 95.0
    _street(m, eye, heading, far_house=True)
    _street(m, (-1300.0, 1100.0), heading, side=False, far_house=True)
    _street(m, (1200.0, 1300.0), heading, house=False)
    # a Street View 2.5 m up through a 100° lens, drawn as the pane laid it: no lens ticked (60.75°, the
    # middle of its range), a person standing. The shop 14 m off and the barn 90 m off fix the scale: no
    # step along the road brings both where a wrong height lays them
    laid = sc.Camera(60.75, 1.6)
    tight = g.Give(distance=1.3, angle=6.0, metres=10.0)
    clues = _through(_street_clues(tight, far_house=True), laid, 100.0, 2.5)
    blind = sc.score(m.stack, m.area, clues, camera=laid)
    searched = sc.score(m.stack, m.area, clues, camera=replace(laid, search_lens=True, search_height=True))
    first = searched["spots"][0]
    assert (first["matched"], first["against"]) == (4, 0), first
    assert metres_from(m, first, eye) < 45.0 and turn(first["heading"], heading) <= 10, first
    fitted = first["fitted"]
    assert (fitted["fov_deg"], fitted["eye_height_m"]) == (100.0, 2.5)
    assert fitted["says"].startswith("Read through a lens about 100° wide, the eye about 2.5 m up")
    # laid as drawn, the shapes held tight miss the true place
    near = [s for s in blind["spots"] if metres_from(m, s, eye) < 100.0]
    assert not near or (near[0]["matched"], near[0]["against"]) != (4, 0)
    assert "fitted" not in blind["spots"][0]
    # the data loads as far as the farthest lens and height tried could lay a shape
    assert sc.reach_of(clues, sc.SCALE_MOST) >= max(sc.reach_of(clues) * 2.5 / 1.6, sc.reach_of(clues))


def test_a_lens_search_reads_as_many_places_closely_as_a_search_as_drawn(monkeypatch):
    from test_landmarks_score import Map, metres_from

    m = Map()
    eye, heading = (625.0, -350.0), 95.0
    _street(m, eye, heading, far_house=True)
    _street(m, (-1300.0, 1100.0), heading, side=False, far_house=True)
    _street(m, (1200.0, 1300.0), heading, house=False)
    laid = sc.Camera(60.75, 1.6)
    clues = _through(_street_clues(g.Give(distance=1.3, angle=6.0, metres=10.0), far_house=True), laid, 100.0, 2.5)
    real_fine, real_fit = sc._fine, sc._coarse_fit

    def fine(swept, eyes, *args, **kwargs):
        # room for the top level's cells and no more, as a big area leaves
        some = swept.matched > 0
        top = int((swept.level[some] == swept.level[some].max()).sum())
        monkeypatch.setattr(sc, "FINE_EYES_MAX", top * sc._split(eyes) ** 2)
        return real_fine(swept, eyes, *args, **kwargs)

    def coarse_fit(reads, eyes, cells, *args, **kwargs):
        # the drawing laid as drawn fits the cells round the camera worst: it was drawn through another lens
        out = real_fit(reads, eyes, cells, *args, **kwargs)
        return np.where(np.hypot(eyes.x[cells] - eye[0], eyes.y[cells] - eye[1]) < 150.0, -1.0, out)

    monkeypatch.setattr(sc, "_fine", fine)
    monkeypatch.setattr(sc, "_coarse_fit", coarse_fit)
    searched = sc.score(m.stack, m.area, clues, camera=replace(laid, search_lens=True, search_height=True))
    first = searched["spots"][0]
    assert (first["matched"], first["against"]) == (4, 0) and metres_from(m, first, eye) < 45.0, first
    assert searched["unread"] is None


def test_a_drawing_s_share_at_many_headings_of_each_place_costs_what_the_places_do():
    import tracemalloc

    from test_landmarks_score import Map

    m = Map(size_m=2000.0)
    m.noise(seed=5)
    road = g.Clue("r", "road", how="plan", shape=g.Shape("line", ((-200.0, 400.0), (0.0, 500.0), (250.0, 600.0))))
    cache = sc.Cache()
    cache.bind(m.stack)
    eyes = sc._coarse(sc._eyes(m.stack, m.area), m.stack)
    read = sc._read(m.stack, eyes, road, cache)
    assert read.sketch is not None
    # 400 places tied, each at every heading bin, as a lens search's tie at the top leaves them
    n, nb = 400, sc.AZIMUTH_BINS
    at, bins = np.repeat(np.arange(n), nb), np.tile(np.arange(nb), n)
    # the shares a place reads at each bin, as reading every one of them on its own gives
    rings = sc._sketch_rings(m.stack, eyes, "road", read.sketch, cache, None)
    held: list[np.ndarray] = []
    sc._sketch_ok(read, rings, at[:20 * nb], 20 * nb, held)
    alone = held[0].sum(axis=0)[bins[:20 * nb], np.arange(20 * nb)] / len(read.sketch.samples)
    assert np.allclose(sc._sketch_share(read, m.stack, eyes, at[:20 * nb], bins[:20 * nb], cache), alone)

    def peak(rows: np.ndarray) -> int:
        tracemalloc.start()
        sc._sketch_share(read, m.stack, eyes, at[rows], bins[rows], cache)
        most = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        return most

    one_bin = peak(np.arange(0, n * nb, nb))
    every_bin = peak(np.arange(n * nb))
    # every bin of the same places costs about what one bin does: the places are read, not the rows (a
    # row by row read held each ring set's sums for all 28,800 of them, hundreds of times more)
    assert every_bin < 3 * one_bin + 64 * n * nb, (one_bin, every_bin)


def test_the_lenses_and_heights_tried_are_the_ones_the_photo_pane_says():
    import json
    from pathlib import Path

    # the search button's hover keeps its own copy, pinned to the same file
    said = json.loads((Path(__file__).parent / "fixtures" / "landmarks_lens_tries.json").read_text(encoding="utf-8"))
    assert sc.LENS_TRIES == tuple(float(v) for v in said["lens_tries_deg"])
    assert sc.HEIGHT_TRIES == tuple(float(v) for v in said["height_tries_m"])


# -- a zigzag is not a straight line ---------------------------------------------------------------------


ZIGZAG = ((0.0, 150.0), (120.0, 300.0), (-80.0, 450.0), (60.0, 600.0))


def test_a_zigzag_drawn_with_no_lens_prefers_the_zigzag_road_over_a_straight_one():
    from test_landmarks_score import HEADING, Map, metres_from, toward

    m = Map()
    zig, straight = (-1000.0, 800.0), (1000.0, -800.0)
    for eye, points in ((zig, ZIGZAG), (straight, (ZIGZAG[0], ZIGZAG[-1]))):
        world = g.to_world(np.array(points), HEADING)
        for a, b in zip(world, world[1:]):
            m.line("road", (eye[0] + a[0], eye[1] + a[1]), (eye[0] + b[0], eye[1] + b[1]))
        m.point("tower", *toward(eye, HEADING + 25, 1500))
    # drawn on the photo with no lens ticked: the loose give the pane sends (distance 10, ±45°)
    loose = g.Give(distance=10.0, angle=45.0, metres=15.0)
    drawn = g.Clue("r", "road", how="photo", shape=g.Shape("line", ZIGZAG), give=loose)
    flat = g.Clue("s", "road", how="photo", shape=g.Shape("line", (ZIGZAG[0], ZIGZAG[-1])), give=loose)
    tower = g.Clue("t", "tower", bearing=25, band="mid")
    # its bends are held at their angle and sense whatever the give: the straight road is no zigzag
    assert len(sc._joints_of([drawn])["r"]) == 2 and all(len(j[2]) == 2 for j in sc._joints_of([drawn])["r"])
    result = sc.score(m.stack, m.area, [drawn, tower])
    first = result["spots"][0]
    assert first["matched"] == 2 and metres_from(m, first, zig) < sc.SPREAD_M
    assert all(s["matched"] < 2 or metres_from(m, s, straight) > sc.SPREAD_M for s in result["spots"])
    # and it tells more than the straight line drawn between its ends
    zig_share = {w["id"]: w["share"] for w in result["worth"]}["r"]
    flat_share = {w["id"]: w["share"] for w in sc.score(m.stack, m.area, [flat, tower])["worth"]}["s"]
    assert zig_share < flat_share / 2, (zig_share, flat_share)


# -- a building's storeys --------------------------------------------------------------------------------


def test_a_building_s_storeys_find_only_footprints_that_fit_and_say_where_they_come_from():
    from test_landmarks_score import HEADING, Map, around, toward

    m = Map()
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    tall, low, unsaid, measured = (-1200.0, 900.0), (1000.0, -900.0), (200.0, 1300.0), (-200.0, -1300.0)
    floors, heights = [], []
    for eye, storeys, metres in ((tall, 8.0, np.nan), (low, 2.0, np.nan), (unsaid, np.nan, np.nan),
                                 (measured, np.nan, 25.0)):
        x, y = toward(eye, HEADING + 10, 60)
        m.footprint(np.array([(x - 8, y - 8), (x + 8, y - 8), (x + 8, y + 8), (x - 8, y + 8)]))
        floors.append(storeys)
        heights.append(metres)
        m.point("tower", *toward(eye, HEADING, 1200))  # fixes the heading
    m.stack.footprint_floors = np.array(floors, np.float32)
    m.stack.footprint_height_m = np.array(heights, np.float32)
    m.stack.footprint_min_height_m = np.full(4, np.nan, np.float32)
    building = g.Clue("b", "buildings", bearing=10, slack=4, band="near", floors=(7, 9))
    tower = g.Clue("t", "tower", bearing=0, band="mid")

    def at(eye):
        spot = sc.score(m.stack, around(m, eye), [tower, building])["spots"][0]
        return {c["id"]: c for c in spot["clues"]}["b"]

    found = at(tall)
    assert found["state"] == "found" and found["why"].endswith(": 8 storeys, counted by OpenStreetMap")
    assert at(low)["state"] == "against"  # 2 storeys where the photo counts 7 to 9
    assert at(unsaid)["state"] == "unknown"  # its source says neither: never against
    # a height alone, a storey as the tiles lay a level: 25 m reads as 7
    by_height = at(measured)
    assert by_height["state"] == "found"
    assert by_height["why"].endswith(": 25 m high by OpenStreetMap, about 7 storeys")
    # unsaid, every footprint is a building as before
    plain = sc.score(m.stack, around(m, low), [tower, g.Clue("b", "buildings", bearing=10, slack=4, band="near")])
    assert {c["id"]: c["state"] for c in plain["spots"][0]["clues"]}["b"] == "found"


def test_a_clicked_clue_never_rules_out_a_camera_off_its_coarse_eye(monkeypatch):
    from test_landmarks_score import HEADING, Map, metres_from, toward, turn

    monkeypatch.setattr(sc, "EYE_RES_MIN_M", 75.0)
    m = Map()
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)  # towers trusted: a miss is against
    coarse = sc._eyes(m.stack, m.area)
    centre = int(np.argmin(np.hypot(coarse.x - 600.0, coarse.y + 400.0)))
    eye = (float(coarse.x[centre]) + 37.5, float(coarse.y[centre]) + 37.5)  # 53 m from every coarse eye
    m.point("tower", *toward(eye, HEADING + 90, 150))  # a mast 150 m off to the right: 20° off from a coarse eye
    m.point("worship", *toward(eye, HEADING - 40, 900))
    m.point("worship", *toward(eye, HEADING + 50, 700))  # three bearings: one place sees them so
    # the same seen from a coarse eye itself, elsewhere: read unwidened, only it would reach the top level
    decoy = int(np.argmin(np.hypot(coarse.x + 1200.0, coarse.y - 1200.0)))
    at = (float(coarse.x[decoy]), float(coarse.y[decoy]))
    m.point("tower", *toward(at, HEADING + 90, 150))
    m.point("worship", *toward(at, HEADING - 40, 900))
    m.point("worship", *toward(at, HEADING + 50, 700))
    clues = [g.Clue("t", "tower", bearing=90, slack=4, distance_m=150.0),
             g.Clue("w", "worship", bearing=-40, slack=4, band="mid"),
             g.Clue("v", "worship", bearing=50, slack=4, band="mid")]
    # fine eyes for a few cells only: those of the coarse top level, the truth's among them only if the coarse
    # pass held nothing against it
    monkeypatch.setattr(sc, "FINE_EYES_MAX", 12 * sc._split(coarse) ** 2)
    spots = sc.score(m.stack, m.area, clues)["spots"]
    truth = [s for s in spots if metres_from(m, s, eye) < 30.0]
    assert truth and (truth[0]["matched"], truth[0]["against"]) == (3, 0), spots[:3]
    assert turn(truth[0]["heading"], HEADING) <= 4


# -- a coarse map read again on a window ---------------------------------------------------------------


def _coarser(stack, factor):
    """A map stack laid again on cells `factor` times wider, its presence an area share as data lays it."""
    grid = stack.grid
    coarse = g.Grid(grid.lat0, grid.lon0, grid.res_m * factor, grid.x0, grid.y0, grid.width // factor,
                    grid.height // factor)
    out = g.MapStack(coarse)

    def pooled(layer):
        h, w = coarse.height * factor, coarse.width * factor
        top = layer.shape[0] - h  # coarse cells line up with the south and west edges
        return layer[top:top + h, :w].reshape(coarse.height, factor, coarse.width, factor).mean(axis=(1, 3))

    for kind, layer in stack.presence.items():
        out.presence[kind] = pooled(layer).astype(np.float32)
        out.known[kind] = pooled(stack.known[kind]).astype(np.float32)
        out.origin[kind] = np.ones(coarse.shape, np.uint8)
    out.points, out.footprints, out.credits = stack.points, stack.footprints, stack.credits
    return out


def test_a_coarse_map_s_survivors_are_read_again_on_a_window_of_it(monkeypatch):
    from test_landmarks_score import Map, metres_from, turn

    m = Map()
    eye, heading = (625.0, -350.0), 95.0
    _street(m, eye, heading)
    _street(m, (-1300.0, 1100.0), heading, side=False)
    _street(m, (1200.0, 1300.0), heading, house=False)
    base = _coarser(m.stack, 4)  # 100 m cells, as a big area's map is laid
    asked = []

    def window(box, res):
        asked.append((box, res))
        return m.stack  # the map laid again at 25 m, in the area's own frame

    clues = _street_clues(g.Give(distance=1.5, angle=8.0, metres=15.0))
    windowed = sc.score(base, m.area, clues, window=window)
    assert asked and all(res == sc.EYE_RES_MIN_M for _, res in asked)
    lat, lon = (float(v) for v in m.grid.latlon(np.array(eye[0]), np.array(eye[1])))
    assert any(s <= lat <= n and w <= lon <= e for (s, w, n, e), _ in asked)  # the camera's cluster has one
    first = windowed["spots"][0]
    assert (first["matched"], first["against"]) == (3, 0) and metres_from(m, first, eye) < 50.0
    assert turn(first["heading"], heading) <= 10
    # no window offered, or none laid: the coarse map alone, its 100 m cells blurring the side road's junction
    alone = sc.score(base, m.area, clues, window=lambda box, res: None)
    near = [s for s in alone["spots"] if metres_from(m, s, eye) < 50.0]
    assert not near or (near[0]["matched"], near[0]["against"]) != (3, 0) or turn(near[0]["heading"], heading) > 10


# -- the coarse pass bounds the fine one ------------------------------------------------------------------


def _bound_breaks(monkeypatch, m, area, clues, camera=None):
    """Score with every coarse cell read again on fine eyes; the cells where a fine eye reaches a better
    level (fewer against, then more found) than the coarse eye of its cell: none, or the coarse pass would
    leave a place unread that matched."""
    monkeypatch.setattr(sc, "FINE_EYES_MAX", 10**8)
    real_fine, real_settled = sc._fine, sc._settled_cells
    broken: list[int] = []

    def every_cell(swept, *args, **kw):
        return real_fine(replace(swept, matched=np.maximum(swept.matched, 1)), *args, **kw)

    def compare(swept, eyes, rounds):
        for r in rounds:
            worse = r.swept.level > swept.level[r.eyes.up]
            broken.extend(np.unique(r.eyes.up[worse]).tolist())
        return real_settled(swept, eyes, rounds)

    monkeypatch.setattr(sc, "_fine", every_cell)
    monkeypatch.setattr(sc, "_settled_cells", compare)
    sc.score(m.stack, area, clues, camera=camera)
    monkeypatch.setattr(sc, "_fine", real_fine)
    monkeypatch.setattr(sc, "_settled_cells", real_settled)
    return sorted(set(broken))


def test_the_coarse_pass_never_holds_a_cell_below_any_camera_in_it(monkeypatch):
    from test_landmarks_score import HEADING, Map, toward

    monkeypatch.setattr(sc, "EYE_RES_MIN_M", 75.0)
    m = Map(size_m=2000.0)
    m.noise(seed=12, trees=30, roads=25, points=12)
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)  # towers trusted: a miss is against
    eye = (230.0, -170.0)
    _street(m, eye, HEADING)
    m.point("tower", *toward(eye, HEADING + 60, 150))
    zig = ((0.0, 150.0), (120.0, 300.0), (-80.0, 450.0), (60.0, 600.0))
    world = g.to_world(np.array(zig), HEADING)
    for a, b in zip(world, world[1:]):
        m.line("road", (eye[0] + a[0], eye[1] + a[1]), (eye[0] + b[0], eye[1] + b[1]))
    plan_road = g.Clue("r", "road", how="plan", shape=g.Shape("line", ((-200.0, 400.0), (0.0, 500.0), (250.0, 600.0))),
                       give=g.Give(distance=1.5, angle=6.0, metres=10.0))
    measured = g.Clue("t", "tower", bearing=60, slack=3, distance_m=150.0)
    unseen = g.Clue("w", "water", bearing=-90, slack=20, band="near", seen=False)
    zigzag = g.Clue("z", "road", how="photo", shape=g.Shape("line", zig), give=g.Give(distance=1.3, angle=6.0, metres=10.0))
    house = _street_clues()[2]
    trees_near = g.Clue("tn", "trees", bearing=40, slack=10, band="near")
    road_mid = g.Clue("rm", "road", bearing=-70, slack=5, band="mid")
    tower_near = g.Clue("tw", "tower", bearing=60, slack=5, band="near")
    # a point near and one far: from an eye half a cell off, the near one turns, the far one hardly
    m.point("worship", *toward(eye, HEADING - 30, 1500))
    far_worship = g.Clue("fw", "worship", bearing=-30, slack=2, band="mid")
    for name, clues, camera in (
        ("a drawn road", [plan_road, house], None),
        ("a point measured 150 m off", [measured, house], None),
        ("none that way", [unseen, measured], None),
        ("a raster kind clicked near and mid", [trees_near, road_mid], None),
        ("a point clicked near", [tower_near, house], None),
        ("a point near and one far", [measured, far_worship], None),
        ("two drawn roads meeting", _street_clues()[:2], None),
        ("a zigzag with the lens and height searched", [zigzag, measured],
         sc.Camera(60.75, 1.6, search_lens=True, search_height=True)),
    ):
        assert _bound_breaks(monkeypatch, m, m.area, clues, camera) == [], name


def test_a_panorama_s_span_lays_its_shapes_by_the_eye_s_height_alone():
    for span in (200.0, 360.0):
        camera = sc.Camera(span, 1.6, projection="panorama", search_lens=True, search_height=True)
        fits = sc._fits(camera)
        assert {fit.fov_deg for fit in fits} == {span}  # no other lens tried for a panorama
        assert all(fit.ahead == fit.across > 0 for fit in fits)
        assert all(math.isfinite(fit.strain) for fit in fits)
        assert sc.scale_of(camera) == pytest.approx(8.0 / 1.6)
    # a camera's lens tried as drawn moves nothing ahead more than across
    said = [fit for fit in sc._fits(sc.Camera(70.0, 1.6, search_lens=True, search_height=True)) if fit.fov_deg == 70.0]
    assert all(fit.ahead == fit.across for fit in said)
    assert sc.scale_of(None) == sc.SCALE_MOST and sc.scale_of(sc.Camera(70.0, 1.6)) == 1.0


def test_a_360_panorama_with_its_height_unknown_still_finds_the_place():
    from test_landmarks_score import HEADING, Map, metres_from

    m = Map()
    eye = (625.0, -350.0)
    _street(m, eye, HEADING, far_house=True)
    camera = sc.Camera(360.0, 1.6, projection="panorama", search_height=True)
    clues = [replace(c, how="photo") for c in _street_clues(far_house=True)]
    spots = sc.score(m.stack, m.area, clues, camera=camera)["spots"]
    assert spots and any(metres_from(m, s, eye) < 60.0 for s in spots)


def test_storeys_read_off_a_tile_s_height_as_it_lays_levels_and_unlisted_buildings_stay_unknown():
    from azimut.engine.buildings import osm
    from test_landmarks_score import HEADING, Map, around, toward

    m = Map()
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    five, unlisted = (-1200.0, 900.0), (1000.0, -900.0)
    for eye in (five, unlisted):
        m.point("tower", *toward(eye, HEADING, 1200))
    x, y = toward(five, HEADING + 10, 60)
    m.footprint(np.array([(x - 8, y - 8), (x + 8, y - 8), (x + 8, y + 8), (x - 8, y + 8)]))
    # a five-level building as the tiles give it: ceil(5 * 3.66) metres, no floors
    m.stack.footprint_height_m = np.array([math.ceil(5 * osm.LEVEL_M)], np.float32)
    m.stack.footprint_floors = np.array([np.nan], np.float32)
    m.stack.footprint_min_height_m = np.array([np.nan], np.float32)
    # a building laid on the map with no footprint kept (past the footprints the map keeps)
    m.blob("buildings", *toward(unlisted, HEADING + 10, 60), 10)
    clues = [g.Clue("t", "tower", bearing=0, band="mid"),
             g.Clue("b", "buildings", bearing=10, slack=4, band="near", floors=(5, 5))]

    def state(eye):
        spot = sc.score(m.stack, around(m, eye), clues)["spots"][0]
        return {c["id"]: c["state"] for c in spot["clues"]}["b"]

    assert state(five) == "found"
    assert state(unlisted) == "unknown"


def test_heights_fitting_about_as_well_at_a_place_say_truly_which_is_nearest_the_drawing(monkeypatch):
    from test_landmarks_score import HEADING, Map, around

    m = Map()
    eye = (625.0, -350.0)
    _street(m, eye, HEADING, side=False, house=False)
    # a straight road drawn ahead, the eye's height left unsaid: every height lays it on the road
    camera = sc.Camera(60.75, 1.6, search_height=True)
    clues = [g.Clue("road", "road", how="photo", shape=g.Shape("line", ((0.0, 5.0), (0.0, 400.0))))]
    real = sc._fine

    def given(bonus):
        def fine(*args, **kwargs):
            rounds = real(*args, **kwargs)
            for r in rounds:
                for fit, _, checked in r.tried:
                    if checked is not None:
                        # every height fitting alike, the highest `bonus` better
                        checked.fit = np.full_like(checked.fit, 0.9) + (bonus if fit.eye_height_m == 8.0 else 0.0)
            return rounds

        monkeypatch.setattr(sc, "_fine", fine)
        return sc.score(m.stack, around(m, eye, 60.0), clues, camera=camera)["spots"][0]["fitted"]

    # alike: the prior gives the height drawn, and says so
    alike = given(0.0)
    assert alike["eye_height_m"] == 1.6 and alike["tied"] is True, alike
    assert alike["says"].endswith("others fit about as well here, and this one is nearest how it was drawn.")
    # the highest a hair better, more than its prior and within the tie: given, never called the nearest
    assert sc.FIT_PRIOR * math.log(8.0 / 1.6) < 0.006 < sc.FIT_TIE
    better = given(0.006)
    assert better["eye_height_m"] == 8.0 and better["tied"] is True, better
    assert better["says"].endswith("others fit about as well here, this one a little better.")
    # past the tie, the one fit alone: not tied, so the camera row may offer it
    clear = given(2 * sc.FIT_TIE)
    assert clear["eye_height_m"] == 8.0 and clear["tied"] is False, clear
    assert clear["says"].endswith("the one the drawing fits best here.")


def test_a_reading_kept_cell_by_cell_counts_its_real_bytes_in_the_cache():
    from test_landmarks_score import Map

    m = Map()
    coarse = sc._eyes(m.stack, m.area)
    fine = sc._fine_eyes(coarse, np.arange(200), m.area)
    cache = sc.Cache()
    cache.bind(m.stack)
    values = sc._per_cell(cache, fine, ("test",), lambda eyes: np.ones((64, eyes.count), np.float32))
    assert values.shape == (64, fine.count)
    assert cache.nbytes >= values.nbytes  # never the 64 bytes an empty store weighed when first kept
    # past the budget, the store is dropped like any other reading
    small = sc.Cache(budget=values.nbytes // 2)
    small.bind(m.stack)
    small.get(("other",), lambda: np.zeros(16, np.uint8))
    sc._per_cell(small, fine, ("test",), lambda eyes: np.ones((64, eyes.count), np.float32))
    assert small.nbytes <= values.nbytes + 128


def test_a_big_area_s_survivors_are_read_again_on_windows_round_their_clusters_never_the_whole_area():
    from test_landmarks_score import Map, metres_from, turn

    m = Map(size_m=13_000.0, margin_m=500.0)
    heading = 95.0
    eyes = [(-4500.0, -4500.0), (4500.0, 4500.0)]
    for eye in eyes:
        _street(m, eye, heading)
    base = _coarser(m.stack, 4)  # 100 m cells, as a big area's map is laid
    asked = []

    def window(box, res):
        asked.append(box)
        return m.stack

    clues = _street_clues(g.Give(distance=1.5, angle=8.0, metres=15.0))
    spots = sc.score(base, m.area, clues, window=window)["spots"]
    lats = [a for a, _ in m.area]
    assert len(asked) >= 2
    # each window round its cluster and its reach, far narrower than the area: never the whole of it
    assert all(n - s < 0.7 * (max(lats) - min(lats)) for s, _, n, _ in asked), asked
    for eye in eyes:
        lat, lon = (float(v) for v in m.grid.latlon(np.array(eye[0]), np.array(eye[1])))
        assert any(s <= lat <= n and w <= lon <= e for s, w, n, e in asked)
        here = [s for s in spots if metres_from(m, s, eye) < 50.0]
        assert here and (here[0]["matched"], here[0]["against"]) == (3, 0), spots[:4]
        assert turn(here[0]["heading"], heading) <= 10
    # the same boxes asked again by the next search: its windows' readings are found under their boxes
    again = []
    sc.score(base, m.area, clues, window=lambda box, res: again.append(box) or m.stack)
    assert sorted(again) == sorted(asked)
