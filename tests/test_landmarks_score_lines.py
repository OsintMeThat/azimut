"""Drawn lines read for their shape (engine/landmarks/score.py): found where the map's line of their kind runs
along them, not across; each bend on the map too; where two drawn lines meet, a junction of the map's with
their arms. Maps built by hand, as in test_landmarks_score.
"""

from __future__ import annotations

import math
import time
from dataclasses import replace

import numpy as np
import pytest
from test_landmarks_score import HEADING, Map, around, toward

from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import lines
from azimut.engine.landmarks import score as sc

# the heading bin the planted camera faces
FACING = int(HEADING // sc.BIN_DEG)


def at_plan(eye: tuple[float, float], x: float, y: float) -> tuple[float, float]:
    """Where a point of the eye's frame (+y ahead) stands on the map, the camera at `eye` facing HEADING."""
    world = g.to_world(np.array([[x, y]]), HEADING)[0]
    return eye[0] + float(world[0]), eye[1] + float(world[1])


def lay(m: Map, eye: tuple[float, float], points: list[tuple[float, float]], kind: str = "road") -> None:
    """A line of the eye's frame drawn on the map, as the camera at `eye` would see it."""
    for a, b in zip(points, points[1:]):
        m.line(kind, at_plan(eye, *a), at_plan(eye, *b))


def road(ident: str, *points: tuple[float, float], **over) -> g.Clue:
    return g.Clue(ident, "road", how="plan", shape=g.Shape("line", tuple(points)), **over)


def found_at(m: Map, clue: g.Clue, eye: tuple[float, float], joints=()) -> np.ndarray:
    """The heading bins a drawn clue is found at from `eye`."""
    eyes = sc._eyes(m.stack, m.area)
    read = sc._read(m.stack, eyes, clue, sc.Cache(), joints)
    at = int(np.argmin(np.hypot(eyes.x - eye[0], eyes.y - eye[1])))
    return sc._said_at(read, np.array([at]))[:, 0]


def facing(bins: np.ndarray) -> bool:
    """Found at the planted heading, give or take a bin."""
    return bool(bins[[FACING - 1, FACING, (FACING + 1) % sc.AZIMUTH_BINS]].any())


A, B, C, D = (-1400.0, 900.0), (1300.0, 1000.0), (-1300.0, -1200.0), (1300.0, -1300.0)


# -- along, not across ---------------------------------------------------------------------------------


def test_a_drawn_line_holds_where_a_road_runs_along_it_not_where_roads_cross_it():
    m = Map()
    crossing = [(-260.0, 400.0), (260.0, 400.0)]
    lay(m, A, crossing)  # the road the photo shows, across the view 400 m ahead
    # elsewhere a fan of roads running away from the eye, one every 10°, each crossing the drawn line
    for bearing in range(-40, 41, 10):
        rel = math.radians(bearing)
        lay(m, B, [(250 * math.sin(rel), 250 * math.cos(rel)), (900 * math.sin(rel), 900 * math.cos(rel))])
    clue = road("r", *crossing)
    assert facing(found_at(m, clue, A))
    assert not facing(found_at(m, clue, B))
    # read any way, as V2 read it, the fan held every sample: only its way leaves it out
    eyes = sc._eyes(m.stack, m.area)
    cache = sc.Cache()
    read = sc._read(m.stack, eyes, clue, cache)
    assert read.sketch is not None
    anyway = replace(read.sketch, samples=tuple((*s[:4], -1, s[5]) for s in read.sketch.samples))
    at = np.array([int(np.argmin(np.hypot(eyes.x - B[0], eyes.y - B[1])))])
    loose = replace(read, sketch=anyway)
    assert facing(sc._sketch_ok(loose, sc._sketch_rings(m.stack, eyes, "road", anyway, cache), at, 1)[:, 0])


def test_the_way_a_drawn_line_runs_is_read_against_the_ray_so_turning_the_camera_changes_nothing():
    straight = road("r", (-260.0, 400.0), (260.0, 400.0))
    turned = road("r", *(tuple(float(v) for v in p) for p in g.to_world(np.array([[-260.0, 400.0], [260.0, 400.0]]), -50.0)))
    a, _, _ = sc._sketch_of(straight, 25.0)
    b, _, _ = sc._sketch_of(turned, 25.0)
    assert sorted(s[4] for s in a.samples) == sorted(s[4] for s in b.samples)


# -- bends ---------------------------------------------------------------------------------------------


BENT = [(-250.0, 350.0), (0.0, 350.0), (0.0 + 250 * math.sin(math.radians(50)), 350.0 + 250 * math.cos(math.radians(50)))]


def test_a_drawn_bend_must_be_on_the_map():
    m = Map()
    lay(m, A, BENT)  # the road bends 40° there, as drawn
    lay(m, B, [(-250.0, 350.0), (250.0, 350.0)])  # here it runs on straight
    bent = road("r", *BENT)
    assert facing(found_at(m, bent, A))
    assert not facing(found_at(m, bent, B))
    sketch, _, _ = sc._sketch_of(bent, 25.0)
    assert len(sketch.need) >= 2  # a stretch before the bend and one after, each needing its own samples


def test_a_straight_road_against_a_drawn_bend_is_against_where_the_map_is_trusted():
    m = Map()
    lay(m, B, [(-250.0, 350.0), (250.0, 350.0)])
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    m.point("tower", *toward(B, HEADING, 1200))  # fixes the heading
    clues = [g.Clue("t", "tower", bearing=0, band="mid"), road("r", *BENT)]
    spot = sc.score(m.stack, around(m, B), clues)["spots"][0]
    states = {c["id"]: c["state"] for c in spot["clues"]}
    assert states == {"t": "found", "r": "against"}
    assert spot["clues"][1]["why"].startswith("No road on the map along the drawn line and its bend, ")
    straight = sc.score(m.stack, around(m, B), [clues[0], road("r", (-250.0, 350.0), (250.0, 350.0))])["spots"][0]
    assert {c["id"]: c["state"] for c in straight["clues"]}["r"] == "found"


# -- junctions -----------------------------------------------------------------------------------------


CROSSING = [(-250.0, 400.0), (250.0, 400.0)]
STEM = [(0.0, 120.0), (0.0, 400.0)]


def test_the_map_s_junctions_are_found_with_their_arms():
    m = Map()
    lay(m, A, CROSSING)
    lay(m, A, STEM)  # a T
    lay(m, B, CROSSING)
    lay(m, B, [(0.0, 120.0), (0.0, 250.0)])  # the stem stops short: no junction
    lay(m, C, [(-250.0, 300.0), (250.0, 300.0)])
    lay(m, C, [(0.0, 50.0), (0.0, 550.0)])  # a crossroads
    found = sc._crossings(m.stack, "road")
    def near(eye, x, y):
        wx, wy = at_plan(eye, x, y)
        hit = np.hypot(found.x - wx, found.y - wy) <= 50
        return found.arms[hit]
    tee, short, cross = near(A, 0, 400), near(B, 0, 400), near(C, 0, 300)
    assert len(tee) == 1 and np.isfinite(tee[0]).sum() == 3
    assert len(short) == 0
    assert len(cross) == 1 and np.isfinite(cross[0]).sum() == 4
    # a road's straight stretch, its bend or its end is no junction
    assert len(near(A, -150, 400)) == 0 and len(near(B, 0, 120)) == 0


def test_two_drawn_lines_meeting_need_a_junction_of_the_map_s_with_their_arms():
    m = Map()
    lay(m, A, CROSSING)
    lay(m, A, STEM)  # a T, as drawn
    lay(m, B, CROSSING)
    lay(m, B, [(0.0, 120.0), (0.0, 280.0)])  # both roads, but they don't meet
    lay(m, C, CROSSING)
    lay(m, C, [(0.0, 120.0), (0.0, 600.0)])  # a crossroads holds a T's arms too
    lay(m, D, CROSSING)
    lay(m, D, [(0.0, 400.0), (300.0, 120.0)])  # a junction, its third arm 47° off the drawn one
    clues = [road("x", *CROSSING), road("s", *STEM)]
    joints = sc._joints_of(clues)
    assert set(joints) == {"x", "s"} and joints["x"] == joints["s"]
    (x, y, arms), = joints["x"]
    assert (x, y) == pytest.approx((0, 400), abs=1) and len(arms) == 3
    for clue in clues:
        assert facing(found_at(m, clue, A, joints[clue.id]))
        assert facing(found_at(m, clue, C, joints[clue.id]))
        assert not facing(found_at(m, clue, B, joints[clue.id]))
        assert not facing(found_at(m, clue, D, joints[clue.id]))
    # the stem alone, met by nothing, holds at B as before
    assert facing(found_at(m, clues[1], B))
    # scored together at B, each is against there, the junction named as what the map lacks
    m.stack.known["tower"] = np.ones(m.grid.shape, np.float32)
    m.point("tower", *toward(B, HEADING, 1200))
    spot = sc.score(m.stack, around(m, B), [g.Clue("t", "tower", bearing=0, band="mid"), *clues])["spots"][0]
    lines_ = {c["id"]: c for c in spot["clues"]}
    assert lines_["x"]["state"] == lines_["s"]["state"] == "against"
    assert lines_["x"]["why"] == "No junction of roads on the map where the lines are drawn meeting"


def test_lines_joined_end_to_end_or_of_other_kinds_make_no_junction():
    joined = [road("a", (0.0, 0.0), (0.0, 200.0)), road("b", (0.0, 201.0), (150.0, 300.0))]
    assert sc._joints_of(joined) == {}
    rail = [road("x", *CROSSING), g.Clue("s", "rail", how="plan", shape=g.Shape("line", tuple(STEM)))]
    assert sc._joints_of(rail) == {}
    mirrored = sc._joints_of([c.mirrored() for c in [road("x", *CROSSING), road("s", *STEM)]])
    (x, y, arms), = mirrored["x"]
    assert (x, y) == pytest.approx((0, 400), abs=1)
    assert sorted(round(a) % 360 for a in arms) == sorted(round(-a) % 360 for a in sc._joints_of(
        [road("x", *CROSSING), road("s", *STEM)])["x"][0][2])


# -- what a shape is worth -------------------------------------------------------------------------------


def test_a_bend_or_a_junction_tells_more_than_a_straight_road():
    m = Map()
    span = m.grid.width * m.grid.res_m / 2
    rng = np.random.default_rng(5)
    for _ in range(60):  # roads every which way, some bending, some meeting
        x, y = rng.uniform(-span, span, 2)
        pts = [(x, y)]
        bearing = rng.uniform(0, 360)
        for _ in range(int(rng.integers(1, 4))):
            bearing += rng.choice([0.0, 0.0, 45.0, -45.0, 90.0])
            step = rng.uniform(300, 900)
            pts.append((pts[-1][0] + step * math.sin(math.radians(bearing)), pts[-1][1] + step * math.cos(math.radians(bearing))))
        for a, b in zip(pts, pts[1:]):
            m.line("road", a, b)
    straight = [road("r", (-250.0, 350.0), (250.0, 350.0))]
    bent = [road("r", *BENT)]
    tee = [road("r", *CROSSING), road("s", *STEM)]
    share = {}
    for name, clues in (("straight", straight), ("bent", bent), ("tee", tee)):
        worth = sc.score(m.stack, m.area, clues)["worth"]
        share[name] = worth[0]["share"]
    assert share["bent"] < share["straight"] and share["tee"] < share["straight"], share


def test_the_coach_tells_a_bent_or_joined_line_what_is_left_to_draw():
    from azimut.engine.landmarks import explain

    assert explain.worth("road", 0.9) == "The road is found in 90% of the views: draw its bend or a junction to say more."
    assert explain.worth("road", 0.9, bent=True).endswith(": draw a junction or where it ends to say more.")
    assert explain.worth("road", 0.9, joined=True).endswith(": draw another thing the photo shows to say more.")
    m = Map()
    span = m.grid.width * m.grid.res_m / 2
    for at in np.arange(-span, span, 120.0):  # a dense grid of roads: every line drawn tells little here
        m.line("road", (at, -span), (at, span))
        m.line("road", (-span, at), (span, at))
    worth = {w["id"]: w for w in sc.score(m.stack, m.area, [road("r", *BENT), road("x", *CROSSING), road("s", *STEM)])["worth"]}
    coached = {ident: w["says"] for ident, w in worth.items() if w["says"]}
    assert all(says.endswith("draw another thing the photo shows to say more.") for ident, says in coached.items() if ident in "xs")
    assert all(says.endswith("draw a junction or where it ends to say more.") for ident, says in coached.items() if ident == "r")


# -- junctions kept few, read only near the eyes ----------------------------------------------------------


def test_two_scribbles_crossing_a_thousand_times_are_read_as_a_few_junctions():
    # every leg of one zigzag crosses every leg of the other, 50 m apart: some 12,000 crossings
    a = [(-5000.0 + 50.0 * i, 5000.0 if i % 2 else -5000.0) for i in range(200)]
    b = [(5000.0 if i % 2 else -5000.0, -5000.0 + 50.0 * i) for i in range(200)]
    clues = [road("a", *a), road("b", *b)]
    t0 = time.perf_counter()
    joints = sc._joints_of(clues)
    assert time.perf_counter() - t0 < 3.0
    for ident in ("a", "b"):
        kept = joints[ident]
        assert 1 <= len(kept) <= sc.JOINTS_MOST
        assert all(math.dist(p[:2], q[:2]) >= sc.JOINTS_APART_M for i, p in enumerate(kept) for q in kept[:i])
    # the clearest first: a crossing at right angles before any narrower one, the nearest the eye among them
    m = Map()
    m.noise(seed=3)
    t0 = time.perf_counter()
    sc.score(m.stack, m.area, clues)
    assert time.perf_counter() - t0 < 20.0


def test_lines_meet_where_a_search_through_every_node_would_have_them_meet():
    """Merging meetings by square gives what line.js's search through every node gives, first node first."""
    rng = np.random.default_rng(11)

    def every_node(drawn):  # line.js's merge, as it was ported first
        read = [lines._Line(lines.clean_points(d), lines._along(lines.clean_points(d))) for d in drawn]
        nodes = []
        for i in range(len(read)):
            for j in range(i + 1, len(read)):
                shorter = min(read[i].length, read[j].length)
                for at, sa, sb in lines._meetings(read[i], read[j], None):
                    near = lines._reach_at(at, shorter, None)
                    node = next((one for one in nodes if math.dist(one.at, at) <= near), None)
                    if node is None:
                        nodes.append(lines._Node(at, [(i, sa), (j, sb)]))
                    else:
                        node.members.extend(mb for mb in [(i, sa), (j, sb)] if not any(ln == mb[0] for ln, _ in node.members))
        out = []
        for node in nodes:
            arms = lines._arms(node.at, node.members, read, None)
            if len(arms) >= 2:
                out.append((lines._kind_of(arms), node.at, sorted(ln for ln, _ in node.members), arms))
        return out

    meetings = 0
    for _ in range(20):
        drawn = [[tuple(p) for p in rng.uniform(-300, 300, (12, 2))] for _ in range(4)]
        found = [(j.kind, j.at, list(j.lines), list(j.arms)) for j in lines.find_junctions(drawn)]
        assert found == every_node(drawn)
        meetings += len(found)
    assert meetings > 100  # scribbles meeting often, nodes merging


def test_the_map_s_junctions_far_from_every_eye_are_never_read():
    m = Map()
    lay(m, A, CROSSING)
    lay(m, A, STEM)
    eyes = sc._eyes(m.stack, around(m, A))
    found = sc._crossings(m.stack, "road")
    joint = sc._joints_of([road("x", *CROSSING), road("s", *STEM)])["x"][0]
    alone = sc._joint_ok(found, eyes, joint, g.Give())
    # 400,000 more junctions 50 km away: read for nothing, they would cost a gigabyte of arm gaps
    far = 400_000
    crowd = sc._Crossings(np.concatenate([found.x, np.full(far, 50_000.0)]), np.concatenate([found.y, np.full(far, 50_000.0)]),
                          np.concatenate([found.arms, np.tile(found.arms[:1], (far, 1))]))
    t0 = time.perf_counter()
    assert (sc._joint_ok(crowd, eyes, joint, g.Give()) == alone).all()
    assert time.perf_counter() - t0 < 2.0


def test_a_tagged_line_s_field_is_read_again_when_its_pack_is(monkeypatch):
    from azimut.engine.landmarks import tags

    read_on = []
    real = sc._field
    monkeypatch.setattr(sc, "_field", lambda stack, kind: read_on.append(stack) or real(stack, kind))
    first, second = Map(), Map()
    for one in (first, second):
        lay(one, A, CROSSING)
    clue = g.Clue("r", "road", how="plan", shape=g.Shape("line", tuple(CROSSING)), tag="highway=track")
    cache = sc.Cache()
    for view in (tags.View(first.stack, version="1"), tags.View(first.stack, version="1"), tags.View(second.stack, version="2")):
        sc.score(first.stack, first.area, [clue], cache=cache, tags={("highway=track", "road"): view})
    assert read_on == [first.stack, second.stack]
