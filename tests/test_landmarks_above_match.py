"""The closer read from above (engine/landmarks/above_match.py): traced lines on the map's own lines.

Small maps drawn by hand in metres: roads as centrelines (`MapStack.lines`), roads seen from space
(`MapStack.detected`), how far the map is trusted (`known`). A frame's lines are given in ρ about the
pattern's centre and laid at a place (x, y, turn, k) as the search lays them.
"""

from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

from azimut.engine.landmarks import above
from azimut.engine.landmarks import above_match as am
from azimut.engine.landmarks import grid as g


def stack_of(roads: list[list[tuple[float, float]]], known: float = 0.9,
             seen: list[list[tuple[float, float]]] | None = None) -> g.MapStack:
    grid = g.Grid(13.5, 44.0, 25.0, -2000.0, -2000.0, 160, 160)
    stack = g.MapStack(grid)
    stack.known["road"] = np.full(grid.shape, known, np.float32)
    stack.presence["road"] = np.zeros(grid.shape, np.float32)
    stack.lines["road"] = [np.asarray(r, dtype=np.float32) for r in roads]
    if seen is not None:
        stack.detected = {"road": [np.asarray(r, dtype=np.float32) for r in seen]}  # type: ignore[attr-defined]
        stack.detected_origin = {"road": ["Meta"] * len(seen)}  # type: ignore[attr-defined]
    return stack


class Line:
    """A traced element as above.Traced holds it: a kind and a shape."""

    def __init__(self, kind: str = "road", shape: str = "line") -> None:
        self.kind, self.shape = kind, shape


def trace(lines: list[list[tuple[float, float]]], frame: float = 400.0) -> am.Trace:
    """Lines in ρ (here metres at k = 1), the frame `frame` wide about the centre."""
    half = frame / 2
    quad = np.array([[-half, half * 0.6], [half, half * 0.6], [half, -half * 0.6], [-half, -half * 0.6]])
    return am.trace_of([Line() for _ in lines], [[np.asarray(p, dtype=np.float64)] for p in lines],
                       np.zeros(2), quad)


def read(stack: g.MapStack, tr: am.Trace, x: float = 0.0, y: float = 0.0, turn: float = 0.0,
         k: float = 1.0) -> am.Place:
    net = am.network(stack, "road")
    assert net is not None
    return am.read({"road": net}, tr, stack, x, y, turn, k)


# a crossroads village: an east-west road, a north-south road meeting it, a bent track off to the north east
EAST_WEST = [(-600.0, 0.0), (600.0, 0.0)]
NORTH_SOUTH = [(0.0, -500.0), (0.0, 0.0)]
TRACK = [(0.0, 0.0), (80.0, 60.0), (120.0, 160.0), (200.0, 220.0)]


def test_the_network_is_cut_into_pieces_and_filed() -> None:
    stack = stack_of([EAST_WEST, NORTH_SOUTH])
    net = am.network(stack, "road")
    assert net is not None
    lengths = np.hypot(*(net.b - net.a).T)
    assert lengths.max() <= am.PIECE_M + 1e-6
    assert lengths.sum() == pytest.approx(1200 + 500, rel=1e-6)
    near = net.near(-10, -10, 10, 10)
    middles = (net.a[near] + net.b[near]) / 2
    assert len(near) and np.abs(middles).max() <= 3 * am.PIECE_M
    # the T where the road from the south meets the east-west road is the map's junction
    assert len(net.junctions) == 1 and np.hypot(*net.junctions[0]) < 5
    assert am.network(g.MapStack(stack.grid), "road") is None


def test_a_line_on_its_road_a_few_metres_off_is_found() -> None:
    stack = stack_of([EAST_WEST])
    # the map's road 9 m north of where the frame shows it, the same way all along
    traced = trace([[(-150.0, -9.0), (150.0, -9.0)]])
    got = read(stack, traced)
    fit = got.lines[0]
    assert fit.share == pytest.approx(1.0)
    assert fit.offset == pytest.approx((0.0, 9.0), abs=0.5)
    assert fit.source == "OpenStreetMap" and fit.detected == 0.0
    assert am.line_state(fit, got.trust[0], 0.7)[0] == "found"


def test_a_line_crossing_roads_is_not_found_on_them() -> None:
    # a grid of north-south streets 20 m apart: a road traced east-west lies within 10 m of one everywhere
    streets = [[(x, -300.0), (x, 300.0)] for x in np.arange(-300.0, 301.0, 20.0)]
    stack = stack_of(streets)
    got = read(stack, trace([[(-150.0, 30.0), (150.0, 30.0)]]))
    assert got.lines[0].share == 0.0


def test_a_bend_is_not_a_straight_road() -> None:
    stack = stack_of([EAST_WEST])
    bent = [(-150.0, 0.0), (0.0, 0.0), (150.0, 90.0)]
    assert read(stack, trace([bent])).lines[0].share < am.FOUND_SHARE


def test_the_junction_is_found_where_the_place_lays_it() -> None:
    stack = stack_of([EAST_WEST, NORTH_SOUTH])
    traced = trace([[(-150.0, 0.0), (150.0, 0.0)], [(0.0, -150.0), (0.0, 0.0)]])
    assert len(traced.junctions) == 1
    assert read(stack, traced).junctions == [True]
    # the same lines laid turned half round: the T points north, the map's south
    assert read(stack, traced, turn=180.0).junctions == [False]
    # two roads passing without meeting hold no junction
    apart = stack_of([EAST_WEST, [(0.0, -500.0), (0.0, -60.0)]])
    assert read(apart, traced).junctions == [False]


def test_a_turned_and_scaled_place_reads_its_lines_there() -> None:
    stack = stack_of([EAST_WEST, NORTH_SOUTH])
    k, turn = 0.5, 90.0
    # the frame's top faces east: the east-west road runs along the frame's height, in ρ metres / k
    traced = trace([[(0.0, -300.0), (0.0, 300.0)], [(300.0, 0.0), (0.0, 0.0)]], frame=800.0)
    got = read(stack, traced, x=0.0, y=0.0, turn=turn, k=k)
    assert got.lines[0].share == pytest.approx(1.0)
    assert got.lines[1].share == pytest.approx(1.0)
    assert got.junctions == [True]


def test_a_track_the_thin_map_lacks_counts_for_nothing() -> None:
    # the frame shows the road and three tracks; the map draws the road alone (and nothing else round)
    stack = stack_of([EAST_WEST])
    tracks = [[(-100.0, 0.0), (-80.0, 120.0)], [(40.0, 0.0), (60.0, -130.0)], [(120.0, 0.0), (170.0, 110.0)]]
    traced = trace([[(-150.0, 0.0), (150.0, 0.0)], *tracks])
    got = read(stack, traced)
    assert got.dense < 1.0
    states = [am.line_state(got.lines[i], got.trust[i], 0.7)[0] for i in range(4)]
    assert states == ["found", "unknown", "unknown", "unknown"]
    reason = am.why("unknown", got.lines[1], got)
    assert "fewer roads here than the frame shows" in reason


def test_a_road_a_dense_map_lacks_counts_against() -> None:
    # a well mapped place: roads everywhere round, but none where the frame shows its second road
    roads = [EAST_WEST, *[[(x, -400.0), (x, 400.0)] for x in (-100.0, 100.0)],
             *[[(-400.0, y), (400.0, y)] for y in (-100.0, -50.0, 50.0, 100.0)]]
    stack = stack_of(roads)
    traced = trace([[(-150.0, 0.0), (150.0, 0.0)], [(10.0, 0.0), (30.0, 140.0)]])
    got = read(stack, traced)
    assert got.dense == pytest.approx(1.0)
    assert am.line_state(got.lines[1], got.trust[1], 0.7)[0] == "against"
    # the same, where the map is not trusted (coverage's known low): unknown
    thin = stack_of(roads, known=0.4)
    got = read(thin, traced)
    assert am.line_state(got.lines[1], got.trust[1], 0.7)[0] == "unknown"


def test_a_road_seen_from_space_supports_less_and_never_counts_against() -> None:
    stack = stack_of([EAST_WEST], seen=[TRACK])
    traced = trace([[(-150.0, 0.0), (150.0, 0.0)], TRACK])
    got = read(stack, traced)
    fit = got.lines[1]
    assert fit.share == pytest.approx(1.0) and fit.detected == pytest.approx(1.0)
    assert fit.source == "Meta"
    state, value = am.line_state(fit, got.trust[1], 0.7)
    assert state == "found" and value == pytest.approx(am.DETECTED_WEIGHT)
    assert "seen from space (Meta)" in am.why(state, fit, got)
    # many roads round seen from space only: the map is thin there, a road it lacks is not against
    # (east-west, so the road traced north does not lie on any of them)
    many = [[(-400.0, y), (400.0, y)] for y in (-80.0, -40.0, 40.0, 80.0)]
    roads = [EAST_WEST, *[[(-400.0, y), (400.0, y)] for y in (-120.0, -240.0, 200.0, 320.0)]]
    lacking = stack_of(roads, seen=many)
    traced = trace([[(-150.0, 0.0), (150.0, 0.0)], [(25.0, 0.0), (45.0, 140.0)]])
    got = read(lacking, traced)
    assert got.thin_seen > am.DETECTED_THIN
    assert am.line_state(got.lines[1], got.trust[1], 0.7)[0] == "unknown"


def test_evidence_weighs_the_elements_and_the_junctions() -> None:
    assert am.evidence({0: 1.0, 1: 1.0}, {0: 1.0, 1: 0.0}, []) == pytest.approx(0.5)
    with_junction = am.evidence({0: 1.0, 1: 1.0}, {0: 1.0, 1: 0.0}, [1.0])
    assert with_junction == pytest.approx((1.0 + am.JUNCTION_WEIGHT) / (2.0 + am.JUNCTION_WEIGHT))
    assert am.evidence({}, {}, []) == 0.0


def test_a_fit_where_lines_run_every_way_is_worth_little() -> None:
    assert am.strength(1.0, am.CHANCE_REF) == pytest.approx(1.0)
    assert am.strength(1.0, 0.9) < 0.1
    assert am.strength(1.0, am.CHANCE_RANGE[0]) == am.STRENGTH_MAX
    # the same road traced: alone in open country, it had little chance of fitting; in a street grid running
    # its way every 20 m, every chance
    alone = read(stack_of([EAST_WEST]), trace([[(-150.0, 0.0), (150.0, 0.0)]]))
    grid = [[(-400.0, y), (400.0, y)] for y in np.arange(-300.0, 301.0, 20.0)]
    busy = read(stack_of(grid), trace([[(-150.0, 0.0), (150.0, 0.0)]]))
    assert alone.lines[0].share == busy.lines[0].share == pytest.approx(1.0)
    assert alone.chance[0] < 0.1 < 0.5 < busy.chance[0]


def test_the_true_place_outranks_a_lookalike_by_its_junctions() -> None:
    """Two places with the same two roads: at one they meet in a T, at the other they pass apart. The
    frame's two lines meet: the T wins, though both lines fit both places."""
    shift = 1500.0
    roads = [EAST_WEST, NORTH_SOUTH,
             [(x + shift, y) for x, y in EAST_WEST], [(shift, -500.0), (shift, -45.0)]]
    stack = stack_of(roads)
    traced = trace([[(-150.0, 0.0), (150.0, 0.0)], [(0.0, -150.0), (0.0, 0.0)]])
    net = am.network(stack, "road")
    assert net is not None
    weights = {0: 1.0, 1: 1.0}

    def worth(x: float) -> float:
        got = am.read({"road": net}, traced, stack, x, 0.0, 0.0, 1.0)
        fits = {i: am.strength(am.line_state(f, got.trust[i], 0.7)[1], got.chance[i]) for i, f in got.lines.items()}
        return am.evidence(weights, fits, [am.strength(1.0, got.junction_chance) * j for j in got.junctions])

    assert worth(0.0) > worth(shift) + 0.1
    assert math.isfinite(worth(shift))


# -- through the search -----------------------------------------------------------------------------

LAT0, LON0 = 13.52, 44.05
RES = 25.0
SS = 5
FRAME = (1920, 1080)
FOCAL = FRAME[0] / 2 / math.tan(math.radians(35.0))


class Map:
    """A map laid by hand for the search: roads drawn as the data module draws them (a share of each cell,
    and their centrelines), trusted everywhere (`known` 0.9, as an open land's roads are)."""

    def __init__(self, size_m: float = 3000.0) -> None:
        k = math.radians(1) * 6_371_008.8
        dlat, dlon = size_m / 2 / k, size_m / 2 / (k * math.cos(math.radians(LAT0)))
        self.area = [(LAT0 - dlat, LON0 - dlon), (LAT0 - dlat, LON0 + dlon), (LAT0 + dlat, LON0 + dlon),
                     (LAT0 + dlat, LON0 - dlon)]
        self.grid = g.Grid.around(self.area, RES, margin_m=600.0)
        self.canvas = np.zeros((self.grid.height * SS, self.grid.width * SS), np.float32)
        self.stack = g.MapStack(self.grid)
        self.stack.known["road"] = np.full(self.grid.shape, 0.9, np.float32)
        self.stack.origin["road"] = np.ones(self.grid.shape, np.uint8)
        self.stack.lines["road"] = []

    def road(self, pts: list[tuple[float, float]], width: float = 5.0) -> None:
        line = np.asarray(pts, dtype=np.float64)
        c, r = self.grid.cell(line[:, 0], line[:, 1])
        px = np.round(np.stack([c, r], axis=1) * SS * 8).astype(np.int32)
        cv2.polylines(self.canvas, [px.reshape(-1, 1, 2)], False, 1.0, max(1, round(width / RES * SS)), cv2.LINE_8, 3)
        self.stack.lines["road"].append(line.astype(np.float32))

    def done(self) -> g.MapStack:
        share = self.canvas.reshape(self.grid.height, SS, self.grid.width, SS).mean(axis=(1, 3))
        self.stack.presence["road"] = np.ascontiguousarray(share, dtype=np.float32)
        return self.stack


def frame_of(lines: list[list[tuple[float, float]]], centre: tuple[float, float], turn: float,
             k: float) -> above.Pattern:
    """A straight-down frame of these map lines (metres), its centre at `centre`, its top toward `turn`,
    each line as a hand traces it."""
    cam = above.Camera(*FRAME, FOCAL)
    rng = np.random.default_rng(3)
    t = math.radians(turn)
    elements = []
    for i, line in enumerate(lines):
        pts = np.asarray(line, dtype=np.float64)
        steps = np.linspace(0, 1, 8)[:, None]
        pts = np.concatenate([a + steps * (b - a) for a, b in zip(pts[:-1], pts[1:])])
        pts = pts + rng.normal(0, 1.0, pts.shape)
        d = pts - centre
        rho = np.stack([d[:, 0] * math.cos(t) - d[:, 1] * math.sin(t), d[:, 0] * math.sin(t) + d[:, 1] * math.cos(t)], axis=1)
        uv = cam.unrectify(rho / k)
        keep = (uv >= 0).all(axis=1) & (uv <= 1).all(axis=1)
        if keep.sum() >= 2:
            elements.append(above.Element(f"r{i}", "road", "line", tuple(map(tuple, uv[keep]))))
    return above.Pattern(*FRAME, tuple(elements), scale=(k * 0.9, k * 1.1))


def found_at(world: Map, result: dict, centre: tuple[float, float], within: float = 30.0) -> list[int]:
    out = []
    for i, spot in enumerate(result["spots"]):
        x, y = world.grid.xy(np.array(spot["frame_centre"][0]), np.array(spot["frame_centre"][1]))
        if math.hypot(float(x) - centre[0], float(y) - centre[1]) <= within:
            out.append(i)
    return out


def test_a_village_whose_tracks_the_map_lacks_is_found_first() -> None:
    """The frame shows a road and four tracks off it; the map draws the road and one track there, and is
    thin round the village (coverage's `known` 0.5). A well mapped town elsewhere, its street grid within
    a few metres of every line one could trace, holds all five. The village ranks first, the tracks the
    map lacks unknown, never against."""
    world = Map()
    at = np.array([300.0, -200.0])
    road = [tuple(at + (-400, -60)), tuple(at + (400, 60))]
    tracks = [[tuple(at + (-150, -22)), tuple(at + (-120, 110)), tuple(at + (-60, 190))],
              [tuple(at + (0, 0)), tuple(at + (40, -120)), tuple(at + (130, -200))],
              [tuple(at + (150, 22)), tuple(at + (190, 140))],
              [tuple(at + (-60, -9)), tuple(at + (-90, -150))]]
    world.road(road)
    world.road(tracks[0], 4.0)
    for x in np.arange(-1400.0, -600.0, 25.0):  # the grid, 800 m across, streets 25 m apart
        world.road([(x, 200.0), (x, 1000.0)])
    for y in np.arange(200.0, 1000.0, 25.0):
        world.road([(-1400.0, y), (-600.0, y)])
    stack = world.done()
    xs, ys = world.grid.centres()
    stack.known["road"][np.hypot(xs - at[0], ys - at[1]) < 900] = 0.5
    pattern = frame_of([road, *tracks], tuple(at), 63.0, 0.3)
    assert len(pattern.elements) == 5
    result = above.search(stack, world.area, pattern)
    truth = found_at(world, result, tuple(at))
    assert truth and truth[0] == 0, result["spots"][:3]
    best = result["spots"][0]
    states = {e["id"]: e["state"] for e in best["elements"]}
    assert states["r0"] == "found" and states["r1"] == "found"
    assert [states[f"r{i}"] for i in (2, 3, 4)] == ["unknown"] * 3
    assert all("why" in e for e in best["elements"])


def test_a_partial_trace_is_told_by_where_its_lines_meet() -> None:
    """A third of a frame traced: two roads meeting in a T. The map holds that T, and the same two roads
    again passing 60 m apart. The T ranks first, its junction found."""
    world = Map()
    at = np.array([-300.0, 100.0])
    other = np.array([700.0, -600.0])
    for place, gap in ((at, 0.0), (other, 60.0)):
        world.road([tuple(place + (-500, 0)), tuple(place + (500, 0))])
        world.road([tuple(place + (0, -gap)), tuple(place + (50, -300)), tuple(place + (40, -600))])
    stack = world.done()
    traced = [[tuple(at + (-120, 0)), tuple(at + (120, 0))], [tuple(at + (0, 0)), tuple(at + (50, -300))]]
    pattern = frame_of(traced, tuple(at + (0, -100)), 20.0, 0.25)
    result = above.search(stack, world.area, pattern)
    truth = found_at(world, result, tuple(at + (0, -100)))
    assert truth and truth[0] == 0, result["spots"][:3]
    assert result["spots"][0]["junctions"]["found"] == result["spots"][0]["junctions"]["of"] == 1


def small_frame_world() -> tuple[Map, np.ndarray, list[list[tuple[float, float]]]]:
    """A track leaving a lane at a right angle in open country, and a town whose 25 m street grid holds
    that T at every corner: the owner's case, a frame 160 m wide traced with two short lines."""
    world = Map(size_m=2500.0)
    at = np.array([400.0, -300.0])
    lane = [tuple(at + (-500, 0)), tuple(at + (500, 0))]
    track = [tuple(at + (0, 0)), tuple(at + (10, -250))]
    world.road(lane)
    world.road(track, 4.0)
    for x in np.arange(-1100.0, -400.0, 25.0):
        world.road([(x, 100.0), (x, 800.0)])
    for y in np.arange(100.0, 800.0, 25.0):
        world.road([(-1100.0, y), (-400.0, y)])
    traced = [[tuple(at + (-90, 0)), tuple(at + (90, 0))], [tuple(at + (0, 0)), tuple(at + (3, -60))]]
    return world, at, traced


def test_a_small_frame_is_not_lost_in_a_street_grid() -> None:
    """Two short lines fit a street grid everywhere: a fit there was always likely, and the place in open
    country, where it was not, ranks first."""
    world, at, traced = small_frame_world()
    stack = world.done()
    pattern = frame_of(traced, tuple(at + (0, -20)), 30.0, 0.08)
    result = above.search(stack, world.area, pattern)
    truth = found_at(world, result, tuple(at + (0, -20)), within=20.0)
    assert truth and truth[0] == 0, result["spots"][:2]
    assert result["spots"][0]["junctions"] == {"found": 1, "of": 1, "each": [{"id": "r0+r1", "state": "found"}]}
    assert "untraced" not in result["spots"][0]


def test_everything_traced_rules_out_what_the_map_draws_untraced() -> None:
    world, at, traced = small_frame_world()
    stack = world.done()
    pattern = frame_of(traced, tuple(at + (0, -20)), 30.0, 0.08)
    complete = above.Pattern(pattern.width, pattern.height, pattern.elements, scale=pattern.scale, complete=True)
    result = above.search(stack, world.area, complete)
    best = result["spots"][0]
    x, y = world.grid.xy(np.array(best["frame_centre"][0]), np.array(best["frame_centre"][1]))
    assert math.hypot(float(x) - at[0], float(y) - at[1] + 20) <= 20.0
    assert best["untraced"] == {"roads_m": 0, "buildings": 0} and best["against_more"] == 0
    in_town = [s for s in result["spots"] if world.grid.xy(np.array(s["frame_centre"][0]),
                                                            np.array(s["frame_centre"][1]))[0] < -300]
    assert in_town and all(s["against_more"] >= 1 and s["untraced"]["roads_m"] > 50 for s in in_town)


def test_the_answer_lists_the_junctions_and_the_analysts_word() -> None:
    world, at, traced = small_frame_world()
    stack = world.done()
    pattern = frame_of(traced, tuple(at + (0, -20)), 30.0, 0.08)
    result = above.search(stack, world.area, pattern)
    assert [(j["id"], j["kind"], j["elements"], j["said"]) for j in result["junctions"]] == \
        [("r0+r1", "T", ["r0", "r1"], False)]
    u, v = result["junctions"][0]["at"]
    assert 0 < u < 1 and 0 < v < 1
    assert result["spots"][0]["junctions"]["each"] == [{"id": "r0+r1", "state": "found"}]
    # said to pass (a bridge): no junction is read
    passing = above.Pattern(pattern.width, pattern.height, pattern.elements, scale=pattern.scale,
                            junctions=(("r1", "r0", "pass"),))
    got = above.search(stack, world.area, passing)
    assert got["junctions"] == [] and got["spots"][0]["junctions"] == {"found": 0, "of": 0, "each": []}
    # the track traced with a gap a hand leaves, too wide to read as meeting: said to meet, it does
    gapped = [traced[0], [tuple(at + (0, -25)), tuple(at + (3, -60))]]
    loose = frame_of(gapped, tuple(at + (0, -20)), 30.0, 0.08)
    assert above.search(stack, world.area, loose)["junctions"] == []
    meeting = above.Pattern(loose.width, loose.height, loose.elements, scale=loose.scale,
                            junctions=(("r0", "r1", "meet"),))
    got = above.search(stack, world.area, meeting)
    assert [(j["id"], j["kind"], j["said"]) for j in got["junctions"]] == [("r0+r1", "T", True)]
    best = got["spots"][0]
    x, y = world.grid.xy(np.array(best["frame_centre"][0]), np.array(best["frame_centre"][1]))
    assert math.hypot(float(x) - at[0], float(y) - at[1] + 20) <= 20.0
    assert best["junctions"]["each"] == [{"id": "r0+r1", "state": "found"}]


def test_a_junction_said_that_the_map_lacks_counts_against() -> None:
    """Two places hold the same lane and track; at one they meet, at the other the track stops 40 m short
    of the lane. Read at each, the frame's lines are on the map at both; said to meet, the second is held
    against, and unsaid it is not."""
    world = Map(size_m=2500.0)
    places = (np.array([400.0, -300.0]), np.array([-500.0, 500.0]))
    for place, gap in zip(places, (0.0, 40.0)):
        world.road([tuple(place + (-500, 0)), tuple(place + (500, 0))])
        world.road([tuple(place + (0, -gap)), tuple(place + (10, -250))], 4.0)
    stack = world.done()
    at, turn, k = places[0], 30.0, 0.15
    traced = [[tuple(at + (-150, 0)), tuple(at + (150, 0))], [tuple(at + (0, 0)), tuple(at + (4, -100))]]
    plain = frame_of(traced, tuple(at + (0, -30)), turn, k)
    laid = above.trace(plain, above.camera(plain))
    t = math.radians(turn)
    ax, ay = laid.anchor * k

    def judged(said: tuple[tuple[str, str, str], ...], place: np.ndarray) -> am.Worth:
        matcher = am.Matcher(stack, laid, above.Cache(), (k * 0.9, k * 1.1), {0: True, 1: True}, {0: 1.0, 1: 1.0},
                             said=said)
        centre = place + (0, -30) + (ax * math.cos(t) + ay * math.sin(t), -ax * math.sin(t) + ay * math.cos(t))

        class Pose:
            x, y = float(centre[0]), float(centre[1])

        Pose.turn, Pose.k = turn, k
        states = [{"fit": 0.0, "state": "unknown"} for _ in laid.elements]
        worth = matcher.judge(Pose, states, 0.7)
        assert [s["state"] for s in states] == ["found", "found"]
        return worth

    assert judged((("r0", "r1", "meet"),), places[0]).against == 0
    lacking = judged((("r0", "r1", "meet"),), places[1])
    assert lacking.each == [False] and lacking.against == 1
    assert judged((), places[1]).against == 0


def test_the_route_takes_everything_traced_and_the_junctions_said() -> None:
    from pydantic import ValidationError

    from azimut.api import landmarks_above as api

    body = {"frame": {"width": 1280, "height": 720}, "complete": True,
            "elements": [{"id": "e1", "kind": "road", "shape": {"kind": "line", "points": [[0.1, 0.5], [0.9, 0.5]]}},
                         {"id": "e2", "kind": "road", "shape": {"kind": "line", "points": [[0.5, 0.5], [0.5, 0.9]]}}],
            "junctions": [{"a": "e1", "b": "e2", "said": "meet"}], "scale": {"metres_per_px_min": 0.1,
                                                                            "metres_per_px_max": 0.2}}
    pattern = api.PatternIn.model_validate(body).to_pattern()
    assert pattern.complete is True and pattern.junctions == (("e1", "e2", "meet"),)
    plain = api.PatternIn.model_validate({**body, "complete": False, "junctions": []}).to_pattern()
    assert plain.complete is False and plain.junctions == ()
    for wrong in ({"a": "e1", "b": "e2", "said": "maybe"}, {"a": "e 1", "b": "e2", "said": "pass"}):
        with pytest.raises(ValidationError):
            api.PatternIn.model_validate({**body, "junctions": [wrong]})


def test_the_route_takes_as_many_junction_words_as_the_frontend_keeps() -> None:
    """A word is said of each pair of a meeting's lines, so the words outnumber the elements: the route takes
    as many as the frontend keeps (`SAID_MAX`, 100), and refuses more."""
    from pydantic import ValidationError

    from azimut.api import landmarks_above as api

    assert api.JUNCTIONS_MAX == 100 > api.ELEMENTS_MAX
    elements = [{"id": f"e{i}", "kind": "road", "shape": {"kind": "line", "points": [[0.01 * i, 0.1], [0.01 * i, 0.9]]}}
                for i in range(1, 16)]
    words = [{"a": f"e{a}", "b": f"e{b}", "said": "pass"} for a in range(1, 16) for b in range(a + 1, 16)][:100]
    body = {"frame": {"width": 1280, "height": 720}, "elements": elements, "junctions": words,
            "scale": {"metres_per_px_min": 0.1, "metres_per_px_max": 0.2}}
    assert len(api.PatternIn.model_validate(body).to_pattern().junctions) == 100
    with pytest.raises(ValidationError):
        api.PatternIn.model_validate({**body, "junctions": [*words, {"a": "e1", "b": "e2", "said": "meet"}]})


def test_poses_that_fit_alike_keep_the_one_looked_at() -> None:
    """Where a dense map fits a pattern everywhere, every pose fits alike: the one nearest the reading looked
    at is kept, not the first of the grid (the smallest scale asked, the westmost place)."""
    k = np.exp(np.linspace(math.log(0.1), math.log(0.2), 9))
    x, y, t = np.zeros(9), np.zeros(9), np.zeros(9)
    start = above._Pose(0.0, 0.0, 0.0, float(k[6]), 0.0, 0.0)
    assert above._best_near(np.ones(9, np.float32), x, y, t, k, start, 10.0) == 6
    # a real difference still wins
    got = np.ones(9, np.float32)
    got[2] = 1.01
    assert above._best_near(got, x, y, t, k, start, 10.0) == 2


def test_a_smaller_pattern_does_not_fit_better_for_being_smaller() -> None:
    """The fine fit's give grows with the scale: a line laid 10% off its road reads alike at any scale, so
    laying it smaller only to shrink its metres off the road gains nothing."""
    world = Map(size_m=1500.0)
    world.road([(-400.0, 0.0), (400.0, 0.0)])
    stack = world.done()
    pattern = frame_of([[(-100.0, 10.0), (100.0, 10.0)]], (0.0, 0.0), 0.0, 0.1)
    laid = above.trace(pattern, above.camera(pattern))
    reads = [above.reading(stack, e, {}) for e in laid.elements]
    samples = above._samples(laid, reads)
    by_key = {r.key: r for r in reads}
    fields = above._fields(stack, by_key, (-600.0, -600.0, 600.0, 600.0), lambda r: above._footprint_index(stack),
                           lambda r: above._line_index(stack.lines["road"]))
    ks = np.array([0.05, 0.1, 0.2])
    # the line laid 100 px off the road whatever the scale: 5, 10 and 20 m on the ground
    xs, ys, turns = np.zeros(3), 100.0 * ks, np.zeros(3)
    fixed = above._try(samples, fields, xs, ys, turns, ks, loose=False)
    relative = above._try(samples, fields, xs, ys, turns, ks, loose=False, k_ref=0.1)
    assert fixed[0] > fixed[1] > fixed[2]  # read in metres, the smaller the better
    assert relative[0] == pytest.approx(relative[1], abs=0.03)
    assert relative[2] == pytest.approx(relative[1], abs=0.03)


def test_one_map_road_is_not_claimed_by_two_traced_lines() -> None:
    """Two roads traced 24 m apart over a map that draws one road between them: each could reach it by its
    own offset, so neither offset is its own; the frame moves as one, and the one road serves one line."""
    stack = stack_of([EAST_WEST])
    got = read(stack, trace([[(-150.0, 12.0), (150.0, 12.0)], [(-150.0, -12.0), (150.0, -12.0)]]))
    found = [am.line_state(got.lines[i], got.trust[i], 0.7)[0] == "found" for i in (0, 1)]
    assert found.count(True) <= 1
    # the map holding both, 9 m off the frame, each sits on its own
    both = read(stack_of([[(-600.0, -3.0), (600.0, -3.0)], [(-600.0, 21.0), (600.0, 21.0)]]),
                trace([[(-150.0, 12.0), (150.0, 12.0)], [(-150.0, -12.0), (150.0, -12.0)]]))
    assert both.lines[0].share == pytest.approx(1.0) and both.lines[1].share == pytest.approx(1.0)
    assert both.lines[0].offset == pytest.approx((0.0, 9.0), abs=1.0)
    assert both.lines[1].offset == pytest.approx((0.0, 9.0), abs=1.0)


class Named(Line):
    def __init__(self, ident: str) -> None:
        super().__init__()
        self.id = ident


def test_lines_said_to_meet_end_to_end_make_one_junction() -> None:
    """The owner's trace: a lane ending short of where a track goes on and another leaves it, three ends a
    hand left apart. Unsaid, no junction is read there; said to meet (pair by pair, as the front sends
    them), one T."""
    lane = np.array([[-300.0, 0.0], [-90.0, 0.0]])
    right = np.array([[0.0, 0.0], [300.0, 10.0]])
    down = np.array([[0.0, -10.0], [20.0, -300.0]])
    quad = np.array([[-640.0, 360.0], [640.0, 360.0], [640.0, -360.0], [-640.0, -360.0]])
    elements = [Named("lane"), Named("right"), Named("down")]
    unsaid = am.trace_of(elements, [[lane], [right], [down]], np.zeros(2), quad)
    assert unsaid.junctions == []
    said = am.trace_of(elements, [[lane], [right], [down]], np.zeros(2), quad,
                       said=(("lane", "right", "meet"), ("down", "right", "meet"), ("lane", "down", "meet")))
    assert len(said.junctions) == 1 and said.said == [True]
    at, arms, members, _kind = said.junctions[0]
    assert members == (0, 1, 2) and len(arms) == 3
    assert lines_kind(arms) == "T"
    assert np.hypot(*at) < 60
    # said to pass, a pair is never gathered
    passing = am.trace_of(elements, [[lane], [right], [down]], np.zeros(2), quad,
                          said=(("down", "right", "pass"),))
    assert passing.junctions == []


def lines_kind(arms: np.ndarray) -> str:
    from azimut.engine.landmarks import lines

    return lines._kind_of([float(a) for a in arms])


def test_a_small_frame_over_a_wide_area_is_found_from_its_junction(monkeypatch: pytest.MonkeyPatch) -> None:
    """A frame 160 m wide traced with a lane and a bending track leaving it, over an area whose first cells
    are 100 m wide (as a district's are for so small a frame) among forty roads crossing at random. The
    cells cannot tell the T from the crossings round it; laid from its junction on the map's, it is found."""
    world = Map(size_m=3000.0)
    rng = np.random.default_rng(4)
    for _ in range(40):
        a, angle = rng.uniform(-1500, 1500, 2), rng.uniform(0, math.pi)
        d = np.array([math.cos(angle), math.sin(angle)]) * 2500
        world.road([tuple(a - d), tuple(a + d)])
    at = np.array([900.0, -1000.0])
    world.road([tuple(at + (-300, 0)), tuple(at + (300, 0))])
    world.road([tuple(at), tuple(at + (10, -50)), tuple(at + (55, -100))], 4.0)
    stack = world.done()
    traced = [[tuple(at + (-75, 0)), tuple(at + (75, 0))], [tuple(at), tuple(at + (10, -50)), tuple(at + (40, -85))]]
    pattern = frame_of(traced, tuple(at + (0, -20)), 30.0, 0.08)
    monkeypatch.setattr(above, "ANCHORS_MAX", 3000)  # the cells pooled as a wide area's are
    monkeypatch.setattr(above, "SHORTLIST", 30)
    monkeypatch.setattr(above, "CLOSER", 10)
    monkeypatch.setattr(above, "SEEDS_CLOSER", 0)
    alone = above.search(stack, world.area, pattern)
    assert alone["searched"]["res_m"] >= 50
    assert not found_at(world, alone, tuple(at + (0, -20)), within=25.0)
    monkeypatch.setattr(above, "SEEDS_CLOSER", 40)
    seeded = above.search(stack, world.area, pattern)
    assert found_at(world, seeded, tuple(at + (0, -20)), within=25.0)[:1] == [0]
    assert seeded["spots"][0]["junctions"]["found"] == 1
    assert any("junctions take the frame's" in line for line in seeded["says"])


def test_seeds_lay_the_trace_on_the_maps_junctions_and_lines() -> None:
    stack = stack_of([EAST_WEST, NORTH_SOUTH])
    net = am.network(stack, "road")
    assert net is not None
    area = np.array([[-1000.0, -1000.0], [1000.0, -1000.0], [1000.0, 1000.0], [-1000.0, 1000.0]])
    # a T, its stem down the frame: laid on the map's T (stem south) the frame's top faces north
    tee = trace([[(-150.0, 0.0), (150.0, 0.0)], [(0.0, -150.0), (0.0, 0.0)]])
    got = am.seeds(tee, {"road": net}, area, (0.9, 1.1))
    assert got.how == "junctions" and len(got.x)
    near = np.hypot(got.x, got.y) < 1.0
    assert near.any() and (np.abs((got.turn[near] + 180.0) % 360.0 - 180.0) < am.ARM_DEG).all()
    # no junction traced: the line laid along the map's roads, both ways
    single = trace([[(-150.0, 0.0), (150.0, 0.0)]])
    lines = am.seeds(single, {"road": net}, area, (0.9, 1.1))
    assert lines.how == "lines" and len(lines.x)
    assert set(np.round(lines.turn[np.abs(lines.y) < 1.0]).astype(int) % 180) <= {0, 180, 179, 1}
    # capped, said how many there were
    few = am.seeds(single, {"road": net}, area, (0.9, 1.1), most=10)
    assert len(few.x) == 10 and few.tried == len(lines.x)


def _box(cx: float, cy: float, length: float, width: float, along: float) -> np.ndarray:
    c, s = math.cos(math.radians(along)), math.sin(math.radians(along))
    corners = np.array([[-length / 2, -width / 2], [length / 2, -width / 2], [length / 2, width / 2],
                        [-length / 2, width / 2]])
    return corners @ np.array([[c, -s], [s, c]]).T + (cx, cy)


def test_a_buildings_least_box_says_its_middle_size_and_direction() -> None:
    got = am.rects([_box(10.0, -4.0, 40.0, 10.0, 30.0), _box(0.0, 0.0, 12.0, 12.0, 0.0), np.zeros((2, 2))])
    assert np.allclose(got[0], [10.0, -4.0, 40.0, 10.0, 30.0], atol=0.05)
    assert np.allclose(got[1, :4], [0.0, 0.0, 12.0, 12.0], atol=0.05)
    assert np.isnan(got[2]).all()


def test_overlap_reads_the_shared_area_and_holds_a_cut_building_to_the_frame() -> None:
    house = _box(0.0, 0.0, 20.0, 10.0, 0.0)
    half_off = _box(10.0, 0.0, 20.0, 10.0, 0.0)
    got = am.overlap(house, [house, half_off, _box(200.0, 0.0, 20.0, 10.0, 0.0)])
    assert got[0] > 0.95 and abs(got[1] - 1 / 3) < 0.05 and got[2] == 0.0
    # the frame's edge cuts a long building: its half the frame shows, traced, is it
    long = _box(0.0, 0.0, 80.0, 10.0, 0.0)
    shown = _box(-20.0, 0.0, 40.0, 10.0, 0.0)
    frame = _box(-50.0, 0.0, 100.0, 100.0, 0.0)
    assert am.overlap(shown, [long])[0] < 0.55
    assert am.overlap(shown, [long], frame)[0] > 0.95


def test_a_building_the_frames_edge_cuts_is_held_to_what_the_frame_shows() -> None:
    """The frame shows half of a long building, traced so: alike to the map's whole one where the frame's
    edge is read, and to an uncut one as it is."""
    frame = _box(-50.0, 0.0, 100.0, 100.0, 0.0)  # its right edge at x = 0
    shown = _box(-20.0, 0.0, 40.0, 10.0, 0.0)
    long = _box(0.0, 0.0, 80.0, 10.0, 0.0)  # runs out of the frame, east of it
    assert am.alike_in_frame(shown, [long], frame) > 0.95
    assert am.alike_in_frame(shown, [long], None) < 0.55
    # a building wholly in the frame is read whole: a smaller one is not taken for it
    small = _box(-30.0, 0.0, 20.0, 10.0, 0.0)
    assert am.alike_in_frame(shown, [small], frame) < 0.55
    assert am.alike_in_frame(shown, [], frame) == 0.0


def test_a_traced_building_is_laid_on_the_maps_of_its_shape() -> None:
    area = np.array([[-2000.0, -2000.0], [2000.0, -2000.0], [2000.0, 2000.0], [-2000.0, 2000.0]])
    traced = [_box(5.0, -3.0, 40.0, 10.0, 30.0)]
    # the map's: one of its shape twice as large, one square, one too large for the scales allowed
    maps = am.rects([_box(500.0, 200.0, 80.0, 20.0, 120.0), _box(-300.0, 0.0, 40.0, 40.0, 0.0),
                     _box(0.0, 900.0, 800.0, 200.0, 0.0)])
    seeds = am.building_seeds(traced, maps, area, (1.5, 3.0))
    assert seeds.how == "buildings" and len(seeds.x) == 2  # both ways along the one footprint of its shape
    assert np.allclose(seeds.k, 2.0, atol=0.01)
    assert sorted(np.round(seeds.turn) % 360) == [90.0, 270.0]
    # each lays the traced building's middle on the footprint's
    t = np.radians(seeds.turn)
    mx = seeds.x + seeds.k * (5.0 * np.cos(t) - 3.0 * np.sin(t))
    my = seeds.y + seeds.k * (-5.0 * np.sin(t) - 3.0 * np.cos(t))
    assert np.allclose(mx, 500.0, atol=0.1) and np.allclose(my, 200.0, atol=0.1)
    assert not len(am.building_seeds(traced, maps, area, (5.0, 9.0)).x)


def test_seeds_by_buildings_are_told_apart_by_how_each_building_lies_on_one() -> None:
    """Two long buildings side by side, laid at the place (twice as large) or laid small over a cluster of
    houses: the place lays each on one footprint as itself, the houses lay them on none."""
    houses = am.rects([_box(0.0, 0.0, 30.0, 7.0, 0.0), _box(0.0, 12.0, 30.0, 7.0, 0.0)])
    town = [_box(x, y, 10.0, 8.0, 0.0) for x in np.arange(-400.0, -300.0, 12.0) for y in np.arange(0.0, 60.0, 12.0)]
    footprints = [_box(100.0, 100.0, 60.0, 14.0, 0.0), _box(100.0, 124.0, 60.0, 14.0, 0.0), *town]
    boxes = am.rects(footprints)
    homes = am.middles(footprints)
    seeds = am.Seeds(np.array([100.0, -350.0]), np.array([100.0, 20.0]), np.array([0.0, 0.0]), np.array([2.0, 0.8]))
    got = am.alike_boxes(seeds, houses, boxes, homes)
    assert got[0] > 0.9 and got[1] < 0.2


def test_lines_meeting_twice_have_junctions_named_apart() -> None:
    """A winding track crossing a road four times: four junctions of the same two lines, each its own id
    (the front keys them), in the order they come along the road, and each place's states in that order."""
    world = Map(size_m=2000.0)
    at = np.array([200.0, -100.0])
    road = [tuple(at + (-300, 0)), tuple(at + (300, 0))]
    track = [tuple(at + (-200, -60)), tuple(at + (-100, 60)), tuple(at + (0, -60)), tuple(at + (100, 60)),
             tuple(at + (200, -60))]
    world.road(road)
    world.road(track, 4.0)
    stack = world.done()
    pattern = frame_of([road, track], tuple(at), 0.0, 0.25)
    result = above.search(stack, world.area, pattern)
    ids = [j["id"] for j in result["junctions"]]
    assert sorted(ids) == ["r0+r1", "r0+r1~2", "r0+r1~3", "r0+r1~4"]
    assert all(j["elements"] == ["r0", "r1"] for j in result["junctions"])
    # along the road from its west end: their places on the frame run the same way
    ordered = sorted(result["junctions"], key=lambda j: (len(j["id"]), j["id"]))
    us = [j["at"][0] for j in ordered]
    assert us == sorted(us)
    assert [e["id"] for e in result["spots"][0]["junctions"]["each"]] == ids
