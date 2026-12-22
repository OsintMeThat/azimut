"""Landmarks from above, read where the analyst says: the frame read where a click on the heat lands
(`above.read_at`), and outlines traced where the frame shows nothing (`above.EMPTY`), read against a place
as everything said traced is (above_match.Matcher).

The map is tests/test_landmarks_above.py's, drawn by hand: a village and, 1.6 km away, its twin. Where the
frame shows an empty patch beside the village, the twin holds three houses (or a road): only an outline
traced as empty there tells the two apart.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from azimut.engine.landmarks import above, above_match
from azimut.engine.landmarks import grid as g

from test_landmarks_above import (
    DECOY,
    FRAME,
    JUNCTION,
    World,
    house,
    metres,
    to_frame,
    traced,
    turn_off,
    village_world,
)

TURN, K = 75.0, 0.26
#: The patch the frame shows empty beside the village (about its junction), metres east and north.
PATCH = np.array([[120.0, 30.0], [180.0, 30.0], [180.0, 90.0], [120.0, 90.0]])


def _centre(at: tuple[float, float]) -> tuple[float, float]:
    return at[0] + 20.0, at[1] + 10.0


def _pattern(world: World, *, none: str | None = None, seed: int = 2) -> above.Pattern:
    """The village as traced at JUNCTION, and with `none` the patch traced empty (ruling that out)."""
    cam = above.Camera(*FRAME, 2800.0)
    elements = traced(cam, _centre(JUNCTION), TURN, K, np.random.default_rng(seed))
    if none is not None:
        uv = to_frame(cam, _centre(JUNCTION), TURN, K, PATCH + JUNCTION)
        elements.append(above.Element("z0", above.EMPTY, "polygon", tuple(map(tuple, uv)), none=none))  # type: ignore[arg-type]
    return above.Pattern(*FRAME, tuple(elements))


def _pattern_centre(world: World, pattern: above.Pattern, centre: tuple[float, float]) -> tuple[float, float]:
    """Where the pattern's centre (a spot's place, a heat cell's) falls for a frame centred on `centre`."""
    mapped = tuple(e for e in pattern.elements if e.kind != above.EMPTY)
    anchor = above.trace(above.Pattern(*FRAME, mapped), above.camera(pattern)).anchor
    shift = g.to_world(np.asarray(anchor)[None] * K, TURN)[0]
    return centre[0] + float(shift[0]), centre[1] + float(shift[1])


def _latlon(world: World, x: float, y: float) -> tuple[float, float]:
    lat, lon = world.grid.latlon(np.array(x), np.array(y))
    return float(lat), float(lon)


def _near(world: World, spot: dict, at: tuple[float, float], within: float) -> bool:
    return math.hypot(*np.subtract(metres(world, spot["frame_centre"]), at)) < within


@pytest.fixture(scope="module")
def world() -> World:
    return village_world()


@pytest.fixture(scope="module")
def twins() -> World:
    """Two whole villages alike, the twin holding three houses where the frame shows the patch empty."""
    world = World(seed=11)
    world.noise()
    world.village(JUNCTION)
    world.village(DECOY)
    for x, y in ((140.0, 50.0), (160.0, 72.0), (152.0, 44.0)):
        world.outline("buildings", house(DECOY[0] + x, DECOY[1] + y, 12.0, 15.0))
    world.done()
    return world


@pytest.fixture()
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(above, "SHORTLIST", 60)
    monkeypatch.setattr(above, "CLOSER", 20)


# -- read where the analyst clicked -----------------------------------------------------------------------


def test_a_click_on_the_heat_lays_the_frame_where_it_fits(world: World) -> None:
    pattern = _pattern(world)
    truth = _pattern_centre(world, pattern, _centre(JUNCTION))
    clicked = _latlon(world, truth[0] + 9.0, truth[1] - 7.0)
    spot = above.read_at(world.stack, world.area, pattern, *clicked)
    # one spot shaped as the search's, said read where clicked
    assert {"lat", "lon", "turn", "metres_per_px", "frame", "frame_uv", "ground", "elements", "found", "against",
            "of", "evidence", "junctions", "against_more"} <= set(spot)
    assert spot["here"] == {"lat": round(clicked[0], 7), "lon": round(clicked[1], 7)}
    assert _near(world, spot, _centre(JUNCTION), 25.0), spot["frame_centre"]
    assert turn_off(spot["turn"], TURN) <= 3.0 and abs(spot["metres_per_px"] / K - 1) < 0.08
    assert spot["against"] == 0 and spot["found"] >= spot["of"] - 1
    # its pattern centre stays within about a heat cell of the click
    ready = above._ready(world.stack, world.area, pattern, {})
    corners = tuple((float(a), float(o)) for a, o in world.area)
    res = above._lattice(world.stack, corners, ready.traced, ready.scale, above.Cache()).win.res
    x, y = metres(world, [spot["lat"], spot["lon"]])
    assert math.hypot(x - truth[0] - 9.0, y - truth[1] + 7.0) <= 1.5 * above.HERE_CELLS * res


def test_a_click_elsewhere_reads_the_frame_there(world: World) -> None:
    pattern = _pattern(world)
    # the decoy lacks the road to the south east: read there, it says so
    at = _pattern_centre(world, pattern, _centre(DECOY))
    spot = above.read_at(world.stack, world.area, pattern, *_latlon(world, *at))
    assert _near(world, spot, _centre(DECOY), 40.0)
    assert spot["against"] >= 1
    assert next(e for e in spot["elements"] if e["id"] == "r1")["state"] == "against"


def test_a_click_outside_the_area_is_refused(world: World) -> None:
    pattern = _pattern(world)
    with pytest.raises(ValueError, match="outside the area"):
        above.read_at(world.stack, world.area, pattern, *_latlon(world, 9000.0, 0.0))
    with pytest.raises(ValueError):
        above.read_at(world.stack, world.area, pattern, float("nan"), 43.8)


def test_a_look_at_the_imagery_settles_the_place_read(world: World) -> None:
    pattern = _pattern(world)
    at = _latlon(world, *_pattern_centre(world, pattern, _centre(JUNCTION)))
    far = _latlon(world, *_pattern_centre(world, pattern, _centre(DECOY)))
    spot = above.read_at(world.stack, world.area, pattern, *at,
                         checks=[g.Check(*at, above.FRAME_CLUE, "no"), g.Check(*far, above.FRAME_CLUE, "yes")])
    # the look here rules it out; the yes elsewhere is the search's to read, not this one's
    assert spot["verdict"] == "no"
    assert all(e["state"] == "against" for e in spot["elements"])


# -- nothing here ------------------------------------------------------------------------------------------


def test_an_empty_outline_tells_a_village_from_its_twin(twins: World, quick: None) -> None:
    plain = above.search(twins.stack, twins.area, _pattern(twins))
    twin = next(s for s in plain["spots"] if _near(twins, s, _centre(DECOY), 60.0))
    assert twin["against"] == 0 and twin["against_more"] == 0  # alike, as traced
    said = above.search(twins.stack, twins.area, _pattern(twins, none="buildings"))
    best = said["spots"][0]
    assert _near(twins, best, _centre(JUNCTION), 30.0)
    assert best["empty"] == [{"id": "z0", "state": "clear", "buildings": 0, "roads_m": 0.0}]
    twin = next(s for s in said["spots"] if _near(twins, s, _centre(DECOY), 60.0))
    assert twin["empty"][0]["state"] == "against" and twin["empty"][0]["buildings"] == 3
    assert twin["against_more"] >= 1
    # an outline is no thing to find: the things counted, the scale and the junctions are the trace's alone
    assert said["of"] == plain["of"] and said["scale"] == plain["scale"]
    assert all(e["id"] != "z0" for e in best["elements"])
    assert said["junctions"] == plain["junctions"]


def test_a_stray_footprint_never_sinks_the_true_place(twins: World) -> None:
    pattern = _pattern(twins, none="buildings")
    at = _latlon(twins, *_pattern_centre(twins, pattern, _centre(JUNCTION)))
    stack = twins.stack
    kept = list(stack.footprints)
    try:
        # a shed (20 m²) in the middle, and a house half out of it at its edge: neither counts
        middle = PATCH.mean(axis=0) + JUNCTION
        stack.footprints.append(house(middle[0], middle[1], 5.0, 0.0))
        stack.footprints.append(house(JUNCTION[0] + 120.0, JUNCTION[1] + 60.0, 12.0, 0.0))
        spot = above.read_at(stack, twins.area, pattern, *at)
        assert spot["empty"][0]["state"] == "clear" and spot["against_more"] == 0
        # one house well inside: said, too few to count against
        stack.footprints.append(house(middle[0] + 8.0, middle[1] - 6.0, 12.0, 0.0))
        spot = above.read_at(stack, twins.area, pattern, *at)
        assert spot["empty"][0] == {"id": "z0", "state": "unknown", "buildings": 1, "roads_m": 0.0}
        assert spot["against_more"] == 0 and spot["against"] == 0
    finally:
        stack.footprints[:] = kept


def test_an_outline_with_no_road_reads_the_map_s_roads() -> None:
    world = World(seed=11)
    world.noise()
    world.village(JUNCTION)
    world.village(DECOY)
    # the twin's patch is crossed by a track, the true one's is not
    track = [(DECOY[0] + 100.0, DECOY[1] + 60.0), (DECOY[0] + 200.0, DECOY[1] + 62.0)]
    world.road(track, width=4.0)
    world.stack.lines["road"] = [np.asarray(line, dtype=np.float64) for line in _village_roads(JUNCTION)
                                 + _village_roads(DECOY) + [track]]
    world.done()
    pattern = _pattern(world, none="roads")
    truth = above.read_at(world.stack, world.area, pattern,
                          *_latlon(world, *_pattern_centre(world, pattern, _centre(JUNCTION))))
    assert truth["empty"][0]["state"] == "clear" and truth["empty"][0]["roads_m"] == 0.0
    twin = above.read_at(world.stack, world.area, pattern,
                         *_latlon(world, *_pattern_centre(world, pattern, _centre(DECOY))))
    assert twin["empty"][0]["state"] == "against" and twin["empty"][0]["roads_m"] >= 40.0
    assert twin["against_more"] >= 1 and twin["empty"][0]["buildings"] == 0  # roads only were ruled out


def _village_roads(at: tuple[float, float]) -> list[list[tuple[float, float]]]:
    from test_landmarks_above import ROADS, toward

    return [[at, toward(at, azimuth, length)] for azimuth, length in ROADS]


def test_an_empty_outline_alone_searches_nothing(world: World) -> None:
    cam = above.Camera(*FRAME, 2800.0)
    uv = to_frame(cam, _centre(JUNCTION), TURN, K, PATCH + JUNCTION)
    alone = above.Pattern(*FRAME, (above.Element("z0", above.EMPTY, "polygon", tuple(map(tuple, uv))),),
                          scale=(0.2, 0.3))
    with pytest.raises(ValueError, match="only rules places out"):
        above.search(world.stack, world.area, alone)


def test_an_empty_outline_past_the_horizon_is_said_dropped(world: World, quick: None) -> None:
    pattern = _pattern(world)
    sky = above.Element("z9", above.EMPTY, "polygon", ((0.1, 0.01), (0.3, 0.01), (0.3, 0.03), (0.1, 0.03)))
    tilted = above.Pattern(*FRAME, pattern.elements + (sky,), view="oblique", horizon=(0.02, 0.0),
                           lens=above.Lens(hfov_deg=70.0), height_m=(100.0, 400.0))
    laid = above._ready(world.stack, world.area, tilted, {})
    assert "z9" in laid.traced.dropped and laid.zones == []


def test_the_matcher_reads_an_outline_s_middles_and_road_past_their_slack() -> None:
    ring = np.array([[0.0, 0.0], [40.0, 0.0], [40.0, 40.0], [0.0, 40.0]])
    points = np.array([[20.0, 20.0], [1.0, 20.0], [20.0, 39.5], [60.0, 20.0]])
    gaps = above_match._edge_gaps(points, ring)
    assert np.allclose(gaps, [20.0, 1.0, 0.5, 20.0])
    middles = above_match.middles([house(20.0, 20.0, 12.0, 0.0), house(20.0, 20.0, 4.0, 0.0)])
    assert middles.area[0] == pytest.approx(12 * 9.6) and middles.area[1] < above_match.EMPTY_AREA_M2
