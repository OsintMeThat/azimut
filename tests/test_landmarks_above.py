"""Landmarks from above (engine/landmarks/above.py): a frame seen from a drone, found on a map made by hand.

The map holds a village (a Y junction of three roads, houses along them, a field), the same village again
1.6 km away without one of its roads (the decoy), and look-alikes everywhere: roads crossing the map,
houses scattered alone and in clusters, fields. A frame is made by looking at the village from a camera
at a known place, turn and scale, and its layout traced as an analyst would, a little off.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from azimut.engine import terrain
from azimut.engine.landmarks import above, above_match
from azimut.engine.landmarks import grid as g

K = math.radians(1) * terrain.EARTH_RADIUS
LAT0, LON0 = 13.17, 43.80
RES = 25.0
SS = 5  # the map's layers are drawn this much finer, then averaged into shares
FRAME = (4000, 3000)
CASES = Path(__file__).resolve().parents[1] / "frontend/src/lib/landmarks/above/rectify.cases.json"

JUNCTION = (300.0, -200.0)
DECOY = (-1300.0, 900.0)
# the village about its junction: three roads (azimuth, length), houses (x, y, across, turn), a field
ROADS = [(20.0, 380.0), (140.0, 320.0), (262.0, 420.0)]
HOUSES = [(-40, 25, 12, 10), (-28, 60, 11, 15), (30, 70, 13, 20), (55, 120, 12, 20), (20, 150, 10, 25),
          (80, 210, 14, 20), (40, -45, 12, 50), (85, -95, 11, 45), (150, -140, 13, 50), (-55, -35, 12, 80),
          (-120, -10, 10, 85), (-180, -60, 13, 80), (-240, -15, 12, 85), (-95, 80, 11, 0)]
FIELD = [(-260, 40), (-150, 40), (-150, 120), (-260, 120)]


def square(size_m: float) -> list[tuple[float, float]]:
    dlat = size_m / 2 / K
    dlon = size_m / 2 / (K * math.cos(math.radians(LAT0)))
    return [(LAT0 - dlat, LON0 - dlon), (LAT0 - dlat, LON0 + dlon), (LAT0 + dlat, LON0 + dlon),
            (LAT0 + dlat, LON0 - dlon)]


def toward(at: tuple[float, float], azimuth: float, metres: float) -> tuple[float, float]:
    return at[0] + metres * math.sin(math.radians(azimuth)), at[1] + metres * math.cos(math.radians(azimuth))


def house(x: float, y: float, across: float, turn: float) -> np.ndarray:
    c, s = math.cos(math.radians(turn)), math.sin(math.radians(turn))
    half = across / 2
    corners = np.array([[-half, -half * 0.8], [half, -half * 0.8], [half, half * 0.8], [-half, half * 0.8]])
    return corners @ np.array([[c, -s], [s, c]]).T + (x, y)


class World:
    """A map stack drawn by hand, its layers drawn SS times finer and averaged into shares."""

    def __init__(self, size_m: float = 4000.0, margin_m: float = 1500.0, seed: int = 5) -> None:
        self.area = square(size_m)
        self.grid = g.Grid.around(self.area, RES, margin_m=margin_m)
        self.stack = g.MapStack(self.grid)
        self.canvas = {kind: np.zeros((self.grid.height * SS, self.grid.width * SS), np.float32)
                       for kind in ("road", "rail", "water", "buildings", "trees", "field")}
        for kind in self.canvas:
            self.stack.known[kind] = np.ones(self.grid.shape, np.float32)
            self.stack.origin[kind] = np.ones(self.grid.shape, np.uint8)
        self.stack.credits = ["© OpenStreetMap contributors"]
        self.rng = np.random.default_rng(seed)

    def px(self, pts: np.ndarray) -> np.ndarray:
        c, r = self.grid.cell(pts[:, 0], pts[:, 1])
        return np.round(np.stack([c, r], axis=1) * SS * 8).astype(np.int32)

    def road(self, pts: list[tuple[float, float]], width: float = 6.0, kind: str = "road") -> None:
        line = self.px(np.asarray(pts, dtype=np.float64))
        thick = max(1, int(round(width / RES * SS)))
        cv2.polylines(self.canvas[kind], [line.reshape(-1, 1, 2)], False, 1.0, thick, cv2.LINE_8, shift=3)

    def outline(self, kind: str, ring: np.ndarray) -> None:
        cv2.fillPoly(self.canvas[kind], [self.px(ring).reshape(-1, 1, 2)], 1.0, cv2.LINE_8, shift=3)
        if kind == "buildings":
            self.stack.footprints.append(np.asarray(ring, dtype=np.float64))

    def village(self, at: tuple[float, float], roads: list[int] | None = None) -> None:
        for i, (azimuth, length) in enumerate(ROADS):
            if roads is None or i in roads:
                self.road([at, toward(at, azimuth, length)])
        for x, y, across, turn in HOUSES:
            self.outline("buildings", house(at[0] + x, at[1] + y, across, turn))
        self.outline("field", np.asarray(FIELD, dtype=np.float64) + at)

    def noise(self, roads: int = 14, houses: int = 260, clusters: int = 10, fields: int = 12) -> None:
        span = self.grid.width * RES / 2 - 300
        rng = self.rng
        for _ in range(roads):
            start = (rng.uniform(-span, span), rng.uniform(-span, span))
            self.road([start, toward(start, rng.uniform(0, 360), rng.uniform(800, 3000))])
        for _ in range(houses):
            self.outline("buildings", house(rng.uniform(-span, span), rng.uniform(-span, span),
                                            rng.uniform(9, 15), rng.uniform(0, 90)))
        for _ in range(clusters):
            cx, cy = rng.uniform(-span, span), rng.uniform(-span, span)
            for _ in range(15):
                self.outline("buildings", house(cx + rng.normal(0, 70), cy + rng.normal(0, 70),
                                                rng.uniform(9, 15), rng.uniform(0, 90)))
        for _ in range(fields):
            cx, cy = rng.uniform(-span, span), rng.uniform(-span, span)
            w, h = rng.uniform(60, 200), rng.uniform(60, 200)
            self.outline("field", np.array([[cx, cy], [cx + w, cy], [cx + w, cy + h], [cx, cy + h]]))

    def done(self) -> g.MapStack:
        for kind, canvas in self.canvas.items():
            share = canvas.reshape(self.grid.height, SS, self.grid.width, SS).mean(axis=(1, 3))
            self.stack.presence[kind] = np.ascontiguousarray(share, dtype=np.float32)
        self.stack.points = {"worship": np.zeros((0, 2)), "tower": np.zeros((0, 2))}
        return self.stack


def village_world(decoy: bool = True, seed: int = 5) -> World:
    world = World(seed=seed)
    world.noise()
    world.village(JUNCTION)
    if decoy:
        world.village(DECOY, roads=[0, 2])  # the decoy lacks the road to the south east
    world.done()
    return world


def to_frame(cam: above.Camera, centre: tuple[float, float], turn: float, k: float,
             pts: np.ndarray) -> np.ndarray:
    """World metres to frame shares, through a camera whose frame centre lies on `centre` (metres), its
    top toward `turn`, `k` metres per ρ."""
    d = np.asarray(pts, dtype=np.float64).reshape(-1, 2) - centre
    t = math.radians(turn)
    x = d[:, 0] * math.cos(t) - d[:, 1] * math.sin(t)
    y = d[:, 0] * math.sin(t) + d[:, 1] * math.cos(t)
    return cam.unrectify(np.stack([x, y], axis=1) / k)


def traced(cam: above.Camera, centre: tuple[float, float], turn: float, k: float, rng: np.random.Generator,
           at: tuple[float, float] = JUNCTION, houses: int = 10, field: bool = True,
           jitter_m: float = 1.5) -> list[above.Element]:
    """The village as an analyst traces it on the frame: its roads, the houses nearest the junction, the
    field; each point a little off. What falls outside the frame is left out."""
    def frame(pts: np.ndarray) -> np.ndarray:
        noisy = np.asarray(pts, dtype=np.float64) + rng.normal(0, jitter_m, (len(pts), 2))
        return to_frame(cam, centre, turn, k, noisy)

    def inside(uv: np.ndarray) -> bool:
        return bool(np.isfinite(uv).all() and (uv >= 0).all() and (uv <= 1).all())

    out: list[above.Element] = []
    for i, (azimuth, length) in enumerate(ROADS):
        pts = np.array([toward(at, azimuth, d) for d in np.linspace(0, length, 6)])
        uv = frame(pts)
        ok = np.isfinite(uv).all(axis=1) & (uv >= 0).all(axis=1) & (uv <= 1).all(axis=1)
        if ok.sum() >= 2:
            out.append(above.Element(f"r{i}", "road", "line", tuple(map(tuple, uv[ok]))))
    by_distance = sorted(HOUSES, key=lambda h: math.hypot(h[0], h[1]))
    for j, (x, y, across, turn_h) in enumerate(by_distance[:houses]):
        uv = frame(house(at[0] + x, at[1] + y, across, turn_h))
        if inside(uv):
            out.append(above.Element(f"h{j}", "buildings", "polygon", tuple(map(tuple, uv))))
    if field:
        uv = frame(np.asarray(FIELD, dtype=np.float64) + at)
        if inside(uv):
            out.append(above.Element("f0", "field", "polygon", tuple(map(tuple, uv))))
    return out


def metres(world: World, latlon: list[float]) -> tuple[float, float]:
    x, y = world.grid.xy(np.array(latlon[0]), np.array(latlon[1]))
    return float(x), float(y)


def turn_off(a: float, b: float) -> float:
    return abs((a - b + 180.0) % 360.0 - 180.0)


@pytest.fixture(scope="module")
def world() -> World:
    return village_world()


@pytest.fixture()
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fewer places looked at closer, for tests of what a result says rather than how it ranks."""
    monkeypatch.setattr(above, "SHORTLIST", 60)
    monkeypatch.setattr(above, "CLOSER", 20)


# -- the rectification ---------------------------------------------------------------------------------


def test_straight_down_is_a_similarity() -> None:
    cam = above.Camera(4000, 3000, 2800.0)
    rho = cam.rectify(np.array([[0.5, 0.5], [1.0, 0.5], [0.5, 0.0], [0.0, 1.0]]))
    assert np.allclose(rho, [[0, 0], [2000, 0], [0, 1500], [-2000, -1500]])
    assert np.allclose(cam.unrectify(rho), [[0.5, 0.5], [1.0, 0.5], [0.5, 0.0], [0.0, 1.0]])


def test_oblique_lays_the_ground_flat() -> None:
    """A square on the ground seen tilted is a trapezoid on the frame; laid flat it is a square again."""
    cam = above.Camera(4000, 3000, 2800.0, tilt=math.radians(50))
    ground = np.array([[-300.0, -300.0], [300.0, -300.0], [300.0, 300.0], [-300.0, 300.0]])
    uv = cam.unrectify(ground)
    width_near = abs(uv[1, 0] - uv[0, 0])
    width_far = abs(uv[2, 0] - uv[3, 0])
    assert width_far < width_near * 0.9  # farther, smaller
    assert np.allclose(cam.rectify(uv), ground, atol=1e-6)
    # one ρ at the centre is one pixel across
    step = cam.rectify(np.array([[0.5, 0.5], [0.5 + 1 / 4000, 0.5]]))
    assert math.isclose(float(np.hypot(*(step[1] - step[0]))), 1.0, rel_tol=1e-6)


def test_horizon_gives_the_tilt_and_the_roll() -> None:
    lens = above.Lens(hfov_deg=70.0)
    flat = above.Pattern(4000, 3000, (), view="oblique", horizon=(0.1, 0.0), lens=lens)
    cam = above.camera(flat)
    f = 2000 / math.tan(math.radians(35))
    assert math.isclose(cam.tilt, math.atan2(f, 0.4 * 3000))
    # rising to the right, as the sketch's horizon says it
    rolled = above.camera(above.Pattern(4000, 3000, (), view="oblique", horizon=(0.1, 6.0), lens=lens))
    assert math.isclose(math.degrees(rolled.roll), -6.0)
    assert math.isclose(rolled.tilt, math.atan2(f, 0.4 * 3000 * math.cos(math.radians(6))))
    # the horizon's own points lie past the cut; a point well under it is on the ground
    on_line = 0.1 - math.tan(math.radians(6)) * 4000 / 3000 * 0.4  # its height at u = 0.9
    on = rolled.rectify(np.array([[0.9, on_line], [0.5, 0.8]]))
    assert np.isnan(on[0]).all() and np.isfinite(on[1]).all()
    # the horizon rises to the right: a height under it on the right is above it on the left
    sides = rolled.rectify(np.array([[0.9, 0.12], [0.1, 0.12]]))
    assert np.isfinite(sides[0]).all() and np.isnan(sides[1]).all()
    with pytest.raises(ValueError, match="from the ground"):
        above.camera(above.Pattern(4000, 3000, (), view="oblique", horizon=(0.7, 0.0), lens=lens))
    with pytest.raises(ValueError, match="tilts more"):
        above.camera(above.Pattern(4000, 3000, (), view="oblique", tilt_deg=85.0, lens=lens))


def test_ground_quad_cuts_at_the_horizon() -> None:
    cam = above.Camera(4000, 3000, 2800.0, tilt=math.radians(70))
    quad, uv = cam.ground_quad()
    assert np.isfinite(quad).all()
    assert uv[0, 1] > 0 and uv[1, 1] > 0 and uv[2, 1] == 1.0  # the top moved down to the cut
    nadir, whole = above.Camera(4000, 3000, 2800.0).ground_quad()
    assert np.allclose(whole, [[0, 0], [1, 0], [1, 1], [0, 1]])


def test_trace_drops_what_lies_past_the_horizon() -> None:
    pattern = above.Pattern(4000, 3000, (
        above.Element("sky", "road", "line", ((0.2, 0.05), (0.8, 0.06))),
        above.Element("near", "road", "line", ((0.2, 0.9), (0.8, 0.7))),
        above.Element("cut", "road", "line", ((0.5, 0.05), (0.5, 0.9))),
    ), view="oblique", horizon=(0.12, 0.0), lens=above.Lens(hfov_deg=70.0))
    laid = above.trace(pattern, above.camera(pattern))
    assert laid.dropped == ["sky"]
    assert [e.id for e in laid.elements] == ["near", "cut"]
    assert np.isfinite(laid.pieces[1][0]).all() and len(laid.pieces[1][0]) == 2


def test_rectification_matches_the_front() -> None:
    """The cases rectify.test.js holds the front to, held here to the engine."""
    cases = json.loads(CASES.read_text())
    assert len(cases) >= 4
    for case in cases:
        lens = above.Lens(**case["lens"]) if case.get("lens") else None
        horizon = tuple(case["horizon"]) if case.get("horizon") else None
        pattern = above.Pattern(case["width"], case["height"], (), view=case["view"], tilt_deg=case.get("tilt_deg"),
                                horizon=horizon, lens=lens)  # type: ignore[arg-type]
        cam = above.camera(pattern)
        assert math.isclose(cam.f, case["f"], rel_tol=1e-9)
        assert math.isclose(math.degrees(cam.tilt), case["tilt_deg_out"], abs_tol=1e-9)
        got = cam.rectify(np.array(case["uv"], dtype=np.float64))
        want = np.array([[np.nan if v is None else v for v in p] for p in case["rho"]], dtype=np.float64)
        assert np.allclose(got, want, rtol=1e-9, atol=1e-6, equal_nan=True)
        assert np.allclose(np.array(cam.homography()), np.array(case["homography"]), rtol=1e-9, atol=1e-9)
        quad, uv = cam.ground_quad()
        assert np.allclose(uv, case["quad_uv"], atol=1e-9)
        assert np.allclose(quad, case["quad"], rtol=1e-9, atol=1e-6)


# -- the scale --------------------------------------------------------------------------------------


def _house_pattern(k: float) -> above.Pattern:
    cam = above.Camera(4000, 3000, 2800.0)
    rng = np.random.default_rng(1)
    return above.Pattern(4000, 3000, tuple(traced(cam, JUNCTION, 30.0, k, rng)))


def test_scale_from_the_houses() -> None:
    pattern = _house_pattern(0.3)
    laid = above.trace(pattern, above.camera(pattern))
    scale = above.scale_range(pattern, laid)
    assert scale.source == "sizes"
    assert scale.low < 0.3 < scale.high
    assert scale.high / scale.low <= above.SCALE_RATIO_MAX + 1e-9


def test_scale_from_a_road_width_and_the_height() -> None:
    road = above.Element("r", "road", "line", ((0.1, 0.5), (0.9, 0.5)), width=0.005, width_m=(5.0, 7.0))
    pattern = above.Pattern(4000, 3000, (road,))
    laid = above.trace(pattern, above.camera(pattern))
    scale = above.scale_range(pattern, laid)
    assert math.isclose(scale.low, 5.0 / 20) and math.isclose(scale.high, 7.0 / 20)
    high = above.Pattern(4000, 3000, (road,), height_m=(100.0, 120.0), lens=above.Lens(hfov_deg=90.0))
    scale = above.scale_range(high, above.trace(high, above.camera(high)))
    assert scale.source == "height"
    assert math.isclose(scale.low, 100 / 2000) and math.isclose(scale.high, 120 / 2000)
    unsaid = above.scale_range(above.Pattern(4000, 3000, (road,), height_m=(100.0, 120.0)), laid)
    assert unsaid.low < 100 / 2000 * 1.01 and unsaid.says
    typed = above.scale_range(above.Pattern(4000, 3000, (road,), scale=(0.01, 1.0)), laid)
    assert math.isclose(typed.high / typed.low, above.SCALE_RATIO_MAX) and typed.says


def test_scale_matches_the_front() -> None:
    """The cases pattern.test.js holds the front's scaleRange to, held here to the engine (through the
    route's own model, as the front's request reaches it)."""
    from azimut.api.landmarks_above import PatternIn

    cases = json.loads((CASES.parent / "pattern.cases.json").read_text())
    assert len(cases) >= 6
    for case in cases:
        pattern = PatternIn.model_validate(case["pattern"]).to_pattern()
        laid = above.trace(pattern, above.camera(pattern))
        if "error" in case:
            with pytest.raises(ValueError, match=case["error"]):
                above.scale_range(pattern, laid)
            continue
        scale = above.scale_range(pattern, laid)
        assert scale.source == case["source"], case["name"]
        assert math.isclose(scale.low, case["low"], rel_tol=1e-9) and math.isclose(scale.high, case["high"], rel_tol=1e-9)
        assert len(scale.says) == case["says"]


def test_no_scale_is_said() -> None:
    pattern = above.Pattern(4000, 3000, (above.Element("r", "road", "line", ((0.1, 0.5), (0.9, 0.5))),))
    with pytest.raises(ValueError, match="needs a scale"):
        above.scale_range(pattern, above.trace(pattern, above.camera(pattern)))


def test_a_scale_said_is_never_left_closer_one_read_off_sizes_is() -> None:
    """The passes closer try a scale read off the houses or the roads a little wider than its range, and
    step past it; one the analyst typed or gave the height of, never."""
    steps = np.array([0.2, 0.25, 0.3, 0.35, 0.45])
    for source in ("typed", "height"):
        said = above.Scale(0.25, 0.4, source)  # type: ignore[arg-type]
        assert said.said and said.widened() == (0.25, 0.4)
        assert said.held(steps).tolist() == [0.25, 0.3, 0.35, 0.4]
    sizes = above.Scale(0.25, 0.4, "sizes")
    assert not sizes.said
    assert sizes.widened() == pytest.approx((0.25 / above.FINE_SCALE_SLACK, 0.4 * above.FINE_SCALE_SLACK))
    assert sizes.held(steps) is steps


@pytest.mark.parametrize("said", ["typed", "height"])
def test_the_best_places_keep_to_the_scale_said(world: World, quick: None, said: str) -> None:
    """The frame was taken at 0.25 m a pixel, and the analyst said 0.27 to 0.40 (as typed, or as a height
    through the lens said): every place given stays within what was said, the slack the sizes get refused."""
    centre = (JUNCTION[0] + 10.0, JUNCTION[1] - 5.0)
    plain = _frame_pattern(centre, 50.0, 0.25)
    lens = above.Lens(hfov_deg=70.0)
    f = above.focal_px(lens, *FRAME)
    assert f is not None
    kw: dict[str, object] = ({"scale": (0.27, 0.40)} if said == "typed"
                             else {"height_m": (0.27 * f, 0.40 * f), "lens": lens})
    pattern = above.Pattern(*FRAME, plain.elements, **kw)  # type: ignore[arg-type]
    result = above.search(world.stack, world.area, pattern)
    assert result["scale"]["source"] == said
    low, high = result["scale"]["metres_per_px"]
    assert low == pytest.approx(0.27, abs=1e-4) and high == pytest.approx(0.40, abs=1e-4)
    assert all(low - 1e-4 <= spot["metres_per_px"] <= high + 1e-4 for spot in result["spots"])
    assert _near_centre(world, result["spots"][0], centre, 40.0)


def _near_centre(world: World, spot: dict, at: tuple[float, float], within: float) -> bool:
    return math.hypot(*np.subtract(metres(world, spot["frame_centre"]), at)) < within


# -- how high the camera flew --------------------------------------------------------------------------


def test_a_height_needs_the_lens_said() -> None:
    """Straight down, 0.1 m a pixel across a frame 4000 pixels wide: one height through a lens said; through
    the lenses left unsaid, the heights they give, within the height said, and the lenses that implies."""
    said = above.camera(above.Pattern(*FRAME, (), lens=above.Lens(hfov_deg=70.0)))
    assert above.heights(said, 0.1, None) == {"height_m": round(0.1 * said.f, 1), "height_range_m": None,
                                              "lens_range_deg": None}
    unsaid = above.camera(above.Pattern(*FRAME, ()))
    assert not unsaid.lens_said
    narrow, wide = (2000 / math.tan(math.radians(fov) / 2) for fov in above.HFOV_UNSAID)
    alone = above.heights(unsaid, 0.1, None)
    assert alone["height_m"] is None and alone["lens_range_deg"] is None
    assert alone["height_range_m"] == [round(0.1 * wide, 1), round(0.1 * narrow, 1)]
    within = above.heights(unsaid, 0.1, (250.0, 300.0))
    assert within["height_range_m"] == [250.0, 300.0]
    lens = [math.degrees(2 * math.atan(2000 / (h / 0.1))) for h in (300.0, 250.0)]
    assert within["lens_range_deg"] == [round(lens[0], 1), round(lens[1], 1)]
    assert above.HFOV_UNSAID[0] <= within["lens_range_deg"][0] <= within["lens_range_deg"][1] <= above.HFOV_UNSAID[1]
    # a height said that overlaps the lenses' only in part is narrowed to it
    part = above.heights(unsaid, 0.1, (100.0, 260.0))
    assert part["height_range_m"] == [round(0.1 * wide, 1), 260.0]
    assert part["lens_range_deg"][1] == pytest.approx(above.HFOV_UNSAID[1], abs=0.1)
    # one no unsaid lens reconciles: the height said, and the lens it would take
    apart = above.heights(unsaid, 0.1, (40.0, 60.0))
    assert apart["height_range_m"] == [40.0, 60.0] and apart["lens_range_deg"][0] > above.HFOV_UNSAID[1]
    # tilted, the scale at the frame's centre is read along the ray: the height is the cosine of it
    tilted = above.camera(above.Pattern(*FRAME, (), view="oblique", tilt_deg=60.0))
    assert above.heights(tilted, 0.1, None)["height_range_m"] == [round(0.1 * wide * 0.5, 1),
                                                                  round(0.1 * narrow * 0.5, 1)]


def test_a_place_says_the_heights_and_lenses_the_height_said_allows(world: World, quick: None) -> None:
    """The owner's case: a height said, 400 to 510 m, and no lens. No place reads as one height through the
    lens assumed; each says the heights within what was said and the lenses those take at its scale."""
    centre = (JUNCTION[0] - 5.0, JUNCTION[1] + 10.0)
    plain = _frame_pattern(centre, 140.0, 0.25)
    pattern = above.Pattern(*FRAME, plain.elements, height_m=(400.0, 510.0))
    result = above.search(world.stack, world.area, pattern)
    assert result["spots"]
    for spot in result["spots"]:
        assert spot["height_m"] is None and "height_said" not in spot
        low, high = spot["height_range_m"]
        assert 400.0 - 0.05 <= low <= high <= 510.0 + 0.05
        lens_low, lens_high = spot["lens_range_deg"]
        assert above.HFOV_UNSAID[0] - 0.05 <= lens_low <= lens_high <= above.HFOV_UNSAID[1] + 0.05


# -- the search -------------------------------------------------------------------------------------


def _frame_pattern(centre: tuple[float, float], turn: float, k: float, seed: int = 2, **kw: object) -> above.Pattern:
    cam = above.Camera(*FRAME, 2800.0)
    rng = np.random.default_rng(seed)
    return above.Pattern(*FRAME, tuple(traced(cam, centre, turn, k, rng, **kw)))  # type: ignore[arg-type]


@pytest.mark.parametrize(("turn", "k", "offset"), [(37.0, 0.30, (40.0, -30.0)), (200.0, 0.21, (-60.0, 20.0))])
def test_village_found_across_turn_and_scale(world: World, turn: float, k: float,
                                             offset: tuple[float, float]) -> None:
    centre = (JUNCTION[0] + offset[0], JUNCTION[1] + offset[1])
    pattern = _frame_pattern(centre, turn, k)
    result = above.search(world.stack, world.area, pattern)
    best = result["spots"][0]
    x, y = metres(world, best["frame_centre"])
    assert math.hypot(x - centre[0], y - centre[1]) < 25.0, best
    assert turn_off(best["turn"], turn) <= 3.0
    assert abs(best["metres_per_px"] / k - 1) < 0.08
    assert best["against"] == 0 and best["found"] >= best["of"] - 1
    # the frame laid on the ground: its centre's corners round the true centre
    corners = np.array([metres(world, c) for c in best["frame"]])
    assert np.allclose(corners.mean(axis=0), centre, atol=30.0)
    # the ground matrix lays the frame's centre on the spot's frame centre
    ground = np.array(best["ground"])
    at = ground @ [0.5, 0.5, 1.0]
    sx, sy = metres(world, [best["lat"], best["lon"]])
    assert np.allclose((sx + at[0] / at[2], sy + at[1] / at[2]), (x, y), atol=0.5)


@pytest.fixture(scope="module")
def decoy_run(world: World) -> tuple[above.Pattern, above.Cache, dict, tuple[float, float]]:
    """The village and its decoy searched once, the cache kept for the runs the analyst's checks settle."""
    centre = (JUNCTION[0] + 20.0, JUNCTION[1] + 10.0)
    pattern = _frame_pattern(centre, 75.0, 0.26)
    cache = above.Cache()
    return pattern, cache, above.search(world.stack, world.area, pattern, cache=cache), centre


def _near(world: World, spot: dict, at: tuple[float, float], metres_: float) -> bool:
    return math.hypot(*np.subtract(metres(world, spot["frame_centre"]), at)) < metres_


DECOY_CENTRE = (DECOY[0] + 20.0, DECOY[1] + 10.0)


def test_decoy_without_one_road_ranks_lower(world: World, decoy_run) -> None:
    _, _, result, centre = decoy_run
    assert result["checks_used"] == 0
    spots = result["spots"]
    near_truth = [i for i, s in enumerate(spots) if math.hypot(*np.subtract(metres(world, s["frame_centre"]),
                                                                              centre)) < 40]
    decoy_centre = (DECOY[0] + 20.0, DECOY[1] + 10.0)
    near_decoy = [i for i, s in enumerate(spots) if math.hypot(*np.subtract(metres(world, s["frame_centre"]),
                                                                              decoy_centre)) < 60]
    assert near_truth and near_truth[0] == 0
    assert near_decoy, "the decoy is a look-alike and should be among the places"
    decoy = spots[near_decoy[0]]
    assert decoy["against"] >= 1
    missing = next(e for e in decoy["elements"] if e["id"] == "r1")
    assert missing["state"] == "against"


def test_a_yes_on_the_imagery_puts_its_place_first(world: World, decoy_run) -> None:
    pattern, cache, result, centre = decoy_run
    decoy = next(s for s in result["spots"] if _near(world, s, DECOY_CENTRE, 60))
    checks = [g.Check(decoy["lat"], decoy["lon"], "frame", "yes"),
              g.Check(decoy["lat"], decoy["lon"], "r0", "no")]  # a ground clue's check: not this search's
    got = above.search(world.stack, world.area, pattern, cache=cache, checks=checks)
    best = got["spots"][0]
    assert _near(world, best, DECOY_CENTRE, 60) and best["verdict"] == "yes"
    assert all(e["state"] == "checked" and e["origin"] == "Imagery, checked" for e in best["elements"])
    assert best["checked"] == best["of"] and best["against"] == 0 and best["found"] == 0
    assert got["checks_used"] == 1
    assert any("confirmed" in line for line in got["says"])
    assert all(s["verdict"] is None for s in got["spots"][1:])


def test_a_no_on_the_imagery_drops_its_place(world: World, decoy_run) -> None:
    pattern, cache, result, centre = decoy_run
    truth = result["spots"][0]
    assert _near(world, truth, centre, 40)
    # the check names where the frame's centre fell, the place's other point
    got = above.search(world.stack, world.area, pattern, cache=cache,
                       checks=[g.Check(*truth["frame_centre"], "frame", "no")])
    assert got["checks_used"] == 1
    assert any("ruled the frame out" in line for line in got["says"])
    assert not _near(world, got["spots"][0], centre, 60)
    assert _near(world, got["spots"][0], DECOY_CENTRE, 60)  # the decoy is the best left
    verdicts = [s["verdict"] for s in got["spots"]]
    ruled = [i for i, v in enumerate(verdicts) if v == "no"]
    assert ruled and all(v == "no" for v in verdicts[ruled[0]:])  # put last
    out = got["spots"][ruled[0]]
    assert all(e["state"] == "against" and e["origin"] == "Imagery, checked" for e in out["elements"])


def test_a_yes_where_no_place_was_read_is_read_there(world: World, decoy_run,
                                                      monkeypatch: pytest.MonkeyPatch) -> None:
    pattern, _, result, _ = decoy_run
    decoy = next(s for s in result["spots"] if _near(world, s, DECOY_CENTRE, 60))
    monkeypatch.setattr(above, "SHORTLIST", 2)
    monkeypatch.setattr(above, "CLOSER", 1)
    # the frame's houses laid on the map's would find it on their own: none laid here
    monkeypatch.setattr(above_match, "SEED_BUILDINGS", 0)
    alone = above.search(world.stack, world.area, pattern)
    assert not any(_near(world, s, DECOY_CENTRE, 60) for s in alone["spots"])
    got = above.search(world.stack, world.area, pattern, checks=[g.Check(decoy["lat"], decoy["lon"], "frame", "yes")])
    best = got["spots"][0]
    assert best["verdict"] == "yes" and _near(world, best, DECOY_CENTRE, 40)
    assert turn_off(best["turn"], 75.0) <= 3.0
    assert got["checks_used"] == 1


def _long(x: float, y: float, length: float, width: float, along: float) -> np.ndarray:
    """A long building, its length toward `along` degrees counter-clockwise from east."""
    c, s = math.cos(math.radians(along)), math.sin(math.radians(along))
    corners = np.array([[-length / 2, -width / 2], [length / 2, -width / 2], [length / 2, width / 2],
                        [-length / 2, width / 2]])
    return corners @ np.array([[c, -s], [s, c]]).T + (x, y)


def _row(at: tuple[float, float], along: float, apart: float) -> list[np.ndarray]:
    """Three long buildings side by side, `apart` metres between their middles."""
    side = np.array([-math.sin(math.radians(along)), math.cos(math.radians(along))])
    return [_long(*(np.asarray(at) + i * apart * side), 60.0, 14.0, along) for i in range(3)]


def test_a_frame_of_buildings_alone_is_found_by_their_shapes() -> None:
    """A frame showing no road, only a row of three long buildings and a fourth beside it, over a map of
    small houses in clusters (where any outline laid small stands near some wall) and a look-alike row whose
    fourth building is turned the other way. Laid by its largest building on the map's of its shape, each
    building judged on the one footprint under it, the frame is found first, its four buildings found."""
    world = World(seed=11)
    world.noise(roads=0)
    truth, decoy = (-900.0, 700.0), (1100.0, -900.0)
    for ring in _row(truth, 30.0, 24.0) + [_long(truth[0] + 80.0, truth[1] - 55.0, 90.0, 12.0, 25.0)]:
        world.outline("buildings", ring)
    for ring in _row(decoy, 30.0, 24.0) + [_long(decoy[0] + 80.0, decoy[1] - 55.0, 90.0, 12.0, 115.0)]:
        world.outline("buildings", ring)
    world.done()
    cam = above.Camera(*FRAME, 2800.0)
    centre, turn, k = (truth[0] + 30.0, truth[1] - 25.0), 50.0, 0.065
    rng = np.random.default_rng(3)
    rings = _row(truth, 30.0, 24.0) + [_long(truth[0] + 80.0, truth[1] - 55.0, 90.0, 12.0, 25.0)]
    elements = []
    for i, ring in enumerate(rings, 1):
        uv = to_frame(cam, centre, turn, k, ring + rng.normal(0, 1.0, ring.shape))  # a hand's outline
        elements.append(above.Element(f"b{i}", "buildings", "polygon", tuple(map(tuple, uv))))
    pattern = above.Pattern(*FRAME, tuple(elements), scale=(k * 0.5, k * 1.6))  # type: ignore[arg-type]
    result = above.search(world.stack, world.area, pattern)
    best = result["spots"][0]
    assert math.hypot(*np.subtract(metres(world, best["frame_centre"]), centre)) < 15.0, best
    assert (best["found"], best["against"]) == (4, 0)
    assert all(e.get("alike", 0) >= above_match.HOUSE_FOUND for e in best["elements"])
    assert any("buildings of the shape" in line for line in result["says"])
    # the look-alike row, its fourth building turned away: that one is held against it
    look_alike = [s for s in result["spots"] if _near(world, s, (decoy[0] + 30.0, decoy[1] - 25.0), 40)]
    assert all(s["against"] >= 1 for s in look_alike)


def test_oblique_frame_rectified_then_found(world: World) -> None:
    lens = above.Lens(hfov_deg=70.0)
    shape = above.Pattern(*FRAME, (), view="oblique", tilt_deg=40.0, lens=lens)
    cam = above.camera(shape)
    height = 260.0
    k = height / (cam.f * math.cos(cam.tilt))
    centre = (JUNCTION[0] + 30.0, JUNCTION[1] - 20.0)
    rng = np.random.default_rng(4)
    elements = tuple(traced(cam, centre, 115.0, k, rng))
    assert len(elements) >= 8
    pattern = above.Pattern(*FRAME, elements, view="oblique", tilt_deg=40.0, lens=lens, height_m=(220.0, 300.0))
    result = above.search(world.stack, world.area, pattern)
    best = result["spots"][0]
    x, y = metres(world, best["frame_centre"])
    assert math.hypot(x - centre[0], y - centre[1]) < 30.0, best
    assert turn_off(best["turn"], 115.0) <= 3.0
    assert abs(best["height_m"] / height - 1) < 0.1
    # the camera stands back from the frame's centre, opposite the way the frame's top faces
    cx, cy = metres(world, best["camera_at"])
    back = height * math.tan(cam.tilt)
    assert math.hypot(cx - x, cy - y) == pytest.approx(back, rel=0.1)
    assert turn_off(math.degrees(math.atan2(x - cx, y - cy)) % 360, 115.0) < 5


def test_an_element_the_map_lacks_stays_unknown() -> None:
    world = World(seed=8)
    world.noise()
    world.village(JUNCTION)
    for _ in range(10):  # trees elsewhere: the kind was read, only thin round the village
        world.outline("trees", house(*world.rng.uniform(-2500, 2500, 2), 60.0, 0.0))
    world.done()
    jx, jy = world.grid.cell(np.array([JUNCTION[0]]), np.array([JUNCTION[1]]))
    r0, c0 = int(jy[0]), int(jx[0])
    world.stack.known["trees"][r0 - 30:r0 + 30, c0 - 30:c0 + 30] = 0.2
    centre = (JUNCTION[0] + 10.0, JUNCTION[1] + 15.0)
    cam = above.Camera(*FRAME, 2800.0)
    grove = to_frame(cam, centre, 300.0, 0.28, house(JUNCTION[0] + 120, JUNCTION[1] + 40, 50.0, 10.0))
    pattern = _frame_pattern(centre, 300.0, 0.28, seed=9)
    pattern = above.Pattern(*FRAME, pattern.elements + (above.Element("t0", "trees", "polygon", tuple(map(tuple, grove))),))
    result = above.search(world.stack, world.area, pattern)
    best = result["spots"][0]
    x, y = metres(world, best["frame_centre"])
    assert math.hypot(x - centre[0], y - centre[1]) < 25.0
    grove_state = next(e for e in best["elements"] if e["id"] == "t0")
    assert grove_state["state"] == "unknown"
    assert best["against"] == 0


def test_a_kind_not_loaded_is_said(world: World, quick: None) -> None:
    stack = g.MapStack(world.grid, dict(world.stack.presence), dict(world.stack.known), dict(world.stack.origin),
                       world.stack.points, world.stack.footprints)
    blank = np.zeros(world.grid.shape, np.float32)
    stack.presence["field"], stack.known["field"] = blank, blank
    result = above.search(stack, world.area, _frame_pattern((JUNCTION[0], JUNCTION[1]), 10.0, 0.25))
    assert result["unloaded"] == ["field"]
    assert all(e["kind"] != "field" for e in result["spots"][0]["elements"])


def test_the_turn_the_file_says_narrows_the_search(world: World, quick: None) -> None:
    centre = (JUNCTION[0] + 15.0, JUNCTION[1] + 15.0)
    plain = _frame_pattern(centre, 150.0, 0.25)
    narrow = above.Pattern(*FRAME, plain.elements, turn=(152.0, 10.0))
    result = above.search(world.stack, world.area, narrow)
    assert result["searched"]["turns"] == 5
    best = result["spots"][0]
    assert turn_off(best["turn"], 150.0) <= 3.0


@pytest.mark.parametrize(("view", "turn", "k"), [
    ("nadir", 0.0, 1.0), ("nadir", 30.0, 1.0),  # an aircraft about 2.9 km up: a metre a pixel
    ("nadir", 0.0, 8.0),
    ("oblique", 0.0, 1.0),  # tilted 75°, the frame's top past the horizon
])
def test_a_pose_from_high_up_is_read_by_look_closer(world: World, view: str, turn: float, k: float) -> None:
    """The spot's ground matrix stays within what look closer takes, and lays the frame where the spot
    says (api/landmarks_closer.PoseIn, engine/landmarks/closer.laid, the front's layAt read the same)."""
    from azimut.api.landmarks_closer import GROUND_MAX, PoseIn
    from azimut.engine.landmarks import closer

    road = above.Element("r", "road", "line", ((0.1, 0.9), (0.9, 0.6)))
    pattern = above.Pattern(4000, 3000, (road,), view=view, tilt_deg=75.0 if view == "oblique" else None)
    laid = above.trace(pattern, above.camera(pattern))
    spot = above._spot(world.stack, laid, above._Pose(100.0, -50.0, turn, k, 0.9, 1.0), [], None)
    ground = np.array(spot["ground"])
    assert np.abs(ground).max() <= GROUND_MAX
    pose = PoseIn.model_validate({"lat": spot["lat"], "lon": spot["lon"], "ground": spot["ground"],
                                  "frame_uv": spot["frame_uv"]}).to_pose()
    corners = closer.laid(pose.ground, pose.frame_uv)
    lat, lon = g.from_local(spot["lat"], spot["lon"], corners[:, 0], corners[:, 1])
    assert np.allclose(np.stack([lat, lon], axis=1), spot["frame"], atol=2e-6)
    # the frame's centre weighs 1 and lies on the spot's frame centre
    centre = ground @ [0.5, 0.5, 1.0]
    assert centre[2] == pytest.approx(1.0)
    x, y = g.from_local(spot["lat"], spot["lon"], np.array(centre[0]), np.array(centre[1]))
    assert np.allclose([float(x), float(y)], spot["frame_centre"], atol=2e-6)


def test_the_cache_lets_go_with_its_map() -> None:
    """What a search read off a map goes when the map does: the cache holds it weakly."""
    import gc

    stack = g.MapStack(g.Grid(13.0, 43.0, 25.0, 0.0, 0.0, 4, 4))
    cache = above.Cache()
    cache.bind(stack)
    cache.get("layer", lambda: np.zeros((512, 512), np.float32))
    assert cache.nbytes == 512 * 512 * 4
    del stack
    gc.collect()
    assert cache.nbytes == 0 and cache.get("layer", lambda: None) is None


def test_heat_says_where_the_pattern_centre_fits(world: World, quick: None) -> None:
    centre = (JUNCTION[0], JUNCTION[1])
    result = above.search(world.stack, world.area, _frame_pattern(centre, 60.0, 0.25))
    heat = result["heat"]
    import base64

    score = np.frombuffer(base64.b64decode(heat["score"]), np.uint8).reshape(heat["height"], heat["width"])
    turn = np.frombuffer(base64.b64decode(heat["turn"]), np.uint8).reshape(heat["height"], heat["width"])
    inside = score < 255
    assert inside.mean() > 0.9
    row, col = np.unravel_index(int(np.argmax(np.where(inside, score, 0))), score.shape)
    south, west, north, east = heat["bounds"]
    lat = north - (row + 0.5) / heat["height"] * (north - south)
    lon = west + (col + 0.5) / heat["width"] * (east - west)
    sx, sy = metres(world, [result["spots"][0]["lat"], result["spots"][0]["lon"]])
    hx, hy = metres(world, [lat, lon])
    assert math.hypot(hx - sx, hy - sy) < 60
    assert turn_off(int(turn[row, col]) * 2, 60.0) <= 5


# -- the verifier -----------------------------------------------------------------------------------


def _texture(seed: int, size: int = 640) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((size, size), 120, np.uint8)
    for _ in range(260):
        x, y = (int(v) for v in rng.integers(0, size, 2))
        w, h = (int(v) for v in rng.integers(6, 40, 2))
        cv2.rectangle(img, (x, y), (x + w, y + h), int(rng.integers(0, 255)), -1)
    for _ in range(40):
        p, q = rng.integers(0, size, 2), rng.integers(0, size, 2)
        cv2.line(img, (int(p[0]), int(p[1])), (int(q[0]), int(q[1])), int(rng.integers(0, 255)), 3)
    return cv2.GaussianBlur(img, (3, 3), 0)


def test_verifier_refines_a_pose_that_fits() -> None:
    imagery = _texture(1)
    turn = cv2.getRotationMatrix2D((320, 320), 25, 1.3)
    truth = np.vstack([turn, [0, 0, 1]])  # imagery px to frame px
    frame = cv2.warpPerspective(imagery, truth, (640, 640))[120:520, 100:560]
    crop = np.array([[1, 0, 100], [0, 1, 120], [0, 0, 1]], dtype=np.float64)
    to_imagery = np.linalg.inv(truth) @ crop  # frame px to imagery px
    off = np.array([[math.cos(0.05), -math.sin(0.05), 14], [math.sin(0.05), math.cos(0.05), -9], [0, 0, 1]])
    got = above.verify(frame, imagery, off @ to_imagery)
    assert got["fits"] and got["inliers"] >= 30
    refined = np.array(got["homography"])
    corners = np.array([[0, 0, 1], [460, 0, 1], [460, 400, 1], [0, 400, 1]], dtype=np.float64).T
    a, b = refined @ corners, to_imagery @ corners
    assert np.abs(a[:2] / a[2] - b[:2] / b[2]).max() < 3.0
    assert got["moved_px"] > 5


def test_verifier_says_a_wrong_place_does_not_fit() -> None:
    frame = _texture(1)[100:500, 100:560]
    other = _texture(2)
    got = above.verify(frame, other, np.array([[1, 0, 90], [0, 1, 110], [0, 0, 1]], dtype=np.float64))
    assert not got["fits"]


# -- a DJI original ---------------------------------------------------------------------------------


DJI_XMP = b"""<x:xmpmeta xmlns:x="adobe:ns:meta/"><rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="DJI Meta Data" xmlns:tiff="http://ns.adobe.com/tiff/1.0/"
 xmlns:drone-dji="http://www.dji.com/drone-dji/1.0/" tiff:Make="DJI" tiff:Model="FC3582"
 drone-dji:GpsLatitude="13.1723" drone-dji:GpsLongtitude="43.8012"
 drone-dji:AbsoluteAltitude="+812.43" drone-dji:RelativeAltitude="+120.10"
 drone-dji:GimbalRollDegree="+0.00" drone-dji:GimbalYawDegree="-32.40" drone-dji:GimbalPitchDegree="-90.00"
 drone-dji:FlightRollDegree="+1.20" drone-dji:FlightYawDegree="-30.10" drone-dji:FlightPitchDegree="+2.30"
 drone-dji:CalibratedFocalLength="2933.33"/>
<rdf:Description><drone-dji:GimbalPitchDegree>-45.0</drone-dji:GimbalPitchDegree></rdf:Description>
</rdf:RDF></x:xmpmeta>"""


def test_dji_xmp_is_read() -> None:
    head = b"\xff\xd8\xff\xe1junk" + b"http://ns.adobe.com/xap/1.0/\x00" + DJI_XMP + b"\xff\xd9"
    facts = above.dji_facts(above.xmp_packet(head) or b"")
    assert facts["dji"] is True and facts["make"] == "DJI"
    assert facts["gimbal"] == {"roll": 0.0, "yaw": -32.4, "pitch": -90.0}
    assert facts["flight"]["yaw"] == -30.1
    assert facts["altitude"] == {"absolute_m": 812.43, "relative_m": 120.1}
    assert facts["gps"] == {"lat": 13.1723, "lon": 43.8012}
    said = above.suggest(facts, width=4000)
    assert said["view"] == "nadir" and "tilt_deg" not in said
    assert said["turn"] == {"deg": 327.6, "give_deg": above.YAW_GIVE_DEG}
    assert said["height_m"] == [102.1, 138.1]
    assert said["lens"]["hfov_deg"] == pytest.approx(68.57, abs=0.01)


def test_dji_xmp_oblique_and_hostile() -> None:
    oblique = above.dji_facts(b'drone-dji:GimbalPitchDegree="-30.0" drone-dji:RelativeAltitude="+5.0"')
    assert above.suggest(oblique) == {"view": "oblique", "tilt_deg": 60.0, "height_m": [1.0, 20.0]}
    hostile = above.dji_facts(b'drone-dji:GimbalPitchDegree="nan" drone-dji:RelativeAltitude="1e400" '
                              b'drone-dji:GpsLatitude="0" drone-dji:GpsLongitude="0" drone-dji:GimbalYawDegree="9999"')
    assert hostile == {}
    assert above.xmp_packet(b"no packet here") is None
    assert above.xmp_packet(b"<x:xmpmeta never closed") is None


def test_picture_meta_reads_a_jpeg(tmp_path: Path) -> None:
    from PIL import Image

    path = tmp_path / "DJI_0001.JPG"
    Image.new("RGB", (64, 48), (90, 120, 90)).save(path, "JPEG", xmp=DJI_XMP)
    meta = above.picture_meta(path)
    assert meta["gimbal"]["pitch"] == -90.0
    assert meta["width"] == 64 and meta["suggest"]["view"] == "nadir"
    plain = tmp_path / "plain.jpg"
    Image.new("RGB", (64, 48)).save(plain, "JPEG")
    assert above.picture_meta(plain) == {}
