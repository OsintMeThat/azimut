"""Landmarks from above, the scale and what the answer says of itself (engine/landmarks/above.py): a vehicle
traced for its size, a height said through zoomed lenses too, a typed scale held through every pass, and
places that fit as well as the best said as a tie, a minimum.

Searches run over tests/test_landmarks_above.py's village, made by hand.
"""

from __future__ import annotations

import math

import numpy as np
import pytest

from azimut.engine.landmarks import above
from azimut.engine.landmarks import grid as g
from test_landmarks_above import FRAME, JUNCTION, World, _frame_pattern, metres, to_frame, village_world
from test_landmarks_above_named import TWIN

PICKUP_M = (5.2, 1.9)


@pytest.fixture(scope="module")
def world() -> World:
    return village_world(seed=5)


@pytest.fixture(scope="module")
def twins() -> World:
    """Two whole villages alike: nothing traced tells them apart."""
    world = World(seed=11)
    world.noise()
    world.village(JUNCTION)
    world.village(TWIN)
    world.done()
    return world


@pytest.fixture()
def quick(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(above, "SHORTLIST", 60)
    monkeypatch.setattr(above, "CLOSER", 20)


def _pickup(cam: above.Camera, centre: tuple[float, float], turn: float, k: float, at: tuple[float, float],
            heading: float) -> above.Element:
    """A pickup parked at `at` (metres), its long side toward `heading`, as traced on the frame."""
    c, s = math.cos(math.radians(heading)), math.sin(math.radians(heading))
    half_long, half_wide = PICKUP_M[0] / 2, PICKUP_M[1] / 2
    corners = np.array([[x * s + y * c, x * c - y * s] for x, y in
                        ((half_long, half_wide), (half_long, -half_wide), (-half_long, -half_wide),
                         (-half_long, half_wide))]) + at
    uv = to_frame(cam, centre, turn, k, corners)
    return above.Element("v0", "vehicle", "polygon", tuple(map(tuple, uv)))


# -- a vehicle gives the scale ------------------------------------------------------------------------


def test_an_outline_s_length_is_read_along_its_long_axis() -> None:
    turn = math.radians(33.0)
    c, s = math.cos(turn), math.sin(turn)
    box = np.array([[0, 0], [5, 0], [5, 2], [0, 2]], dtype=np.float64) @ np.array([[c, s], [-s, c]])
    assert above._length_rho(box) == pytest.approx(5.0)
    assert above._length_rho(box * 3.0 + (100.0, -40.0)) == pytest.approx(15.0)


def test_a_vehicle_gives_the_scale_and_is_never_looked_for(world: World, quick: None) -> None:
    """A pickup traced on a frame whose roads give no width: its length gives the scale, the truth's within
    it, and it is never matched against the map (it is not counted, nor read at any place)."""
    centre = (JUNCTION[0] + 10.0, JUNCTION[1] - 15.0)
    k = 0.12
    cam = above.Camera(*FRAME, above._focal_for(above.DEFAULT_HFOV_DEG, FRAME[0]))
    roads = [e for e in _frame_pattern(centre, 30.0, k).elements if e.kind == "road"]
    pickup = _pickup(cam, centre, 30.0, k, (JUNCTION[0] + 12.0, JUNCTION[1] + 4.0), 20.0)
    pattern = above.Pattern(*FRAME, (*roads, pickup))
    scale = above.scale_range(pattern, above.trace(pattern, above.camera(pattern)))
    assert scale.source == "sizes" and scale.low < k < scale.high
    assert scale.says == (f"Scale from the vehicles: {above.VEHICLE_LONG_M[0]:g} to {above.VEHICLE_LONG_M[1]:g} m long.",)
    result = above.search(world.stack, world.area, pattern)
    assert result["of"] == len(roads) and result["scale"]["source"] == "sizes"
    assert all(e["id"] != "v0" for spot in result["spots"] for e in spot["elements"])
    # roads alone slide along themselves: the village is found, its frame within a few tens of metres
    assert math.hypot(*np.subtract(metres(world, result["spots"][0]["frame_centre"]), centre)) < 80.0
    with pytest.raises(ValueError, match="only gives the scale"):
        above.search(world.stack, world.area, above.Pattern(*FRAME, (pickup,)))


# -- a height with no lens: zoomed lenses too ----------------------------------------------------------


def test_a_height_with_no_lens_reaches_a_zoomed_lens() -> None:
    """The owner's frame: 1920 pixels wide, 200 to 300 m up, the lens unsaid. Its truth, 0.10 to 0.13 m a
    pixel, is a zoomed lens's (about 26° to 44°): it lies within the range searched."""
    road = above.Element("r", "road", "line", ((0.1, 0.6), (0.9, 0.55)))
    pattern = above.Pattern(1920, 1080, (road,), view="oblique", tilt_deg=40.0, height_m=(200.0, 300.0))
    scale = above.scale_range(pattern, above.trace(pattern, above.camera(pattern)))
    assert scale.source == "height" and scale.said
    assert scale.low <= 0.10 and 0.13 <= scale.high
    assert scale.high / scale.low <= above.LENS_RATIO_MAX * (1 + 1e-9)
    assert any("zoomed" in line for line in scale.says)
    # a pickup traced narrows it to what its length allows
    cam = above.camera(pattern)
    pickup = _pickup(cam, (0.0, 0.0), 0.0, 0.115, (5.0, 3.0), 70.0)
    narrowed = above.Pattern(1920, 1080, (road, pickup), view="oblique", tilt_deg=40.0, height_m=(200.0, 300.0))
    tight = above.scale_range(narrowed, above.trace(narrowed, cam))
    assert tight.source == "height" and tight.low <= 0.115 <= tight.high
    assert tight.high / tight.low < 2.5 and "The buildings and vehicles traced narrow it." in tight.says
    # a building narrows it as any building would be (6 to 40 m across): a farm in Holland 30 m across, seen at
    # 0.12 m a pixel, keeps the truth, which a Yemeni house's 7 to 16 m would leave out
    across_px = 30.0 / 0.12
    farm = above.Element("h", "buildings", "polygon", tuple(
        (0.5 + du * across_px / 1920 / 2, 0.75 + dv * across_px / 1080 / 2) for du, dv in ((-1, -1), (1, -1), (1, 1), (-1, 1))))
    straight = above.Pattern(1920, 1080, (road, farm), height_m=(200.0, 300.0))
    built = above.scale_range(straight, above.trace(straight, above.camera(straight)))
    assert built.low <= 0.12 <= built.high and built.high / built.low < 10
    assert "The buildings and vehicles traced narrow it." in built.says


# -- a scale said is held ------------------------------------------------------------------------------


@pytest.mark.parametrize("said", ["typed", "height"])
def test_a_scale_said_holds_every_place_with_roads_alone(world: World, quick: None, said: str) -> None:
    """The owner's typed 0.10 to 0.14 m a pixel, the frame taken at 0.12, its roads alone traced: no place
    comes back under 0.10 or over 0.14 (each came back at 0.81 of the floor before), typed or as a height
    through a lens said."""
    centre = (JUNCTION[0] - 10.0, JUNCTION[1] + 5.0)
    roads = tuple(e for e in _frame_pattern(centre, 75.0, 0.12).elements if e.kind == "road")
    lens = above.Lens(hfov_deg=70.0)
    f = above.focal_px(lens, *FRAME)
    assert f is not None
    kw: dict[str, object] = ({"scale": (0.10, 0.14)} if said == "typed"
                             else {"height_m": (0.10 * f, 0.14 * f), "lens": lens})
    result = above.search(world.stack, world.area, above.Pattern(*FRAME, roads, **kw))  # type: ignore[arg-type]
    assert result["spots"]
    assert all(0.10 - 1e-4 <= spot["metres_per_px"] <= 0.14 + 1e-4 for spot in result["spots"])


# -- a tie said as one ---------------------------------------------------------------------------------


def test_places_that_fit_as_well_as_the_best_are_said_a_tie(twins: World, quick: None) -> None:
    centre = (TWIN[0] + 15.0, TWIN[1] - 10.0)
    result = above.search(twins.stack, twins.area, _frame_pattern(centre, 40.0, 0.26, at=TWIN))
    tied = result["tied"]
    assert tied is not None and tied["places"] >= 2
    assert tied["against"] == 0 and tied["found"] == tied["of"] == result["of"]
    assert tied["says"] == f"At least {tied['places']} places fit everything traced: the frame does not single one out."
    at_top = [s for s in result["spots"] if s["against"] == 0 and s["found"] == s["of"]]
    assert tied["places"] >= len(at_top) >= 2
    # a place the analyst confirmed on the imagery settles it
    best = result["spots"][0]
    checked = above.search(twins.stack, twins.area, _frame_pattern(centre, 40.0, 0.26, at=TWIN),
                           checks=[g.Check(best["lat"], best["lon"], above.FRAME_CLUE, "yes")])
    assert checked["tied"] is None


def test_a_place_alone_at_the_top_is_no_tie() -> None:
    order = [0, 1]
    checked = [(above._Pose(0.0, 0.0, 0.0, 0.2, 0.9, 1.0), [{"state": "found"}, {"state": "found"}]),
               (above._Pose(500.0, 0.0, 0.0, 0.2, 0.8, 1.0), [{"state": "found"}, {"state": "against"}])]
    xs, ys = np.array([0.0, 500.0]), np.array([0.0, 0.0])
    assert above._tied(checked, order, xs, ys, 60.0, 2) is None
    # two readings of one place, a turn apart, are one place
    same = [checked[0], (above._Pose(10.0, 0.0, 90.0, 0.2, 0.85, 1.0), [{"state": "found"}, {"state": "found"}])]
    assert above._tied(same, order, np.array([0.0, 10.0]), ys, 60.0, 2) is None
    apart = [checked[0], (above._Pose(500.0, 0.0, 90.0, 0.2, 0.85, 1.0), [{"state": "found"}, {"state": "unknown"}])]
    partial = above._tied([apart[1], (above._Pose(900.0, 0.0, 0.0, 0.2, 0.8, 1.0),
                                      [{"state": "found"}, {"state": "unknown"}])], order, np.array([500.0, 900.0]),
                          ys, 60.0, 2)
    assert partial is not None and partial["places"] == 2 and partial["found"] == 1
    assert partial["says"].startswith("At least 2 places fit as well as any, 1 of 2 found and 0 against")


def test_the_route_takes_a_vehicle_as_an_outline_that_names_nothing(client) -> None:
    from azimut.api.landmarks import LoadIn

    outline = {"kind": "polygon", "points": [[0.5, 0.5], [0.55, 0.5], [0.55, 0.52], [0.5, 0.52]]}
    road = {"id": "r", "kind": "road", "shape": {"kind": "line", "points": [[0.1, 0.5], [0.9, 0.5]]}}
    area = [[13.60, 44.00], [13.60, 44.01], [13.61, 44.01], [13.61, 44.00]]

    def above_with(vehicle: dict) -> dict:
        return {"prepared": "p1", "area": area,
                "pattern": {"frame": {"width": 1000, "height": 800}, "elements": [road, vehicle]}}

    for vehicle, said in (({"id": "v", "kind": "vehicle", "shape": {"kind": "line", "points": [[0.1, 0.1], [0.2, 0.1]]}},
                           "a vehicle is traced as an outline"),
                          ({"id": "v", "kind": "vehicle", "shape": outline, "tag": "highway=primary"},
                           "a vehicle gives the scale alone")):
        refused = client.post("/api/landmarks/above", json=above_with(vehicle))
        assert refused.status_code == 422 and said in refused.text
    # a load reads nothing of a vehicle off the map
    asked = LoadIn.model_validate({"area": area, "elements": [road, {"id": "v", "kind": "vehicle", "shape": outline}]})
    assert asked.needs()["kinds"] == ["road"]
