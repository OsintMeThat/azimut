"""Look closer: the ground each clue should stand on from a place (engine/landmarks/closer.py), and its
route (api/landmarks_closer.py). Geometry only: no map is read, nothing reaches the network."""

from __future__ import annotations

import math

import numpy as np
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from azimut.api import landmarks_closer as api
from azimut.engine.landmarks import closer
from azimut.engine.landmarks import grid as g

SPOT = closer.Spot(13.6, 44.0, 212.0)


def at(spot: closer.Spot, azimuth: float, metres: float) -> tuple[float, float]:
    """The point `metres` from the spot toward compass `azimuth`, as (lat, lon)."""
    x, y = metres * math.sin(math.radians(azimuth)), metres * math.cos(math.radians(azimuth))
    lat, lon = g.from_local(spot.lat, spot.lon, np.array(x), np.array(y))
    return float(lat), float(lon)


def planned(spot: closer.Spot, x: float, y: float) -> tuple[float, float]:
    """A point of the plan (+y ahead, +x right) laid at the spot's heading, as (lat, lon)."""
    east, north = g.to_world(np.array([[x, y]]), spot.heading or 0.0)[0]
    lat, lon = g.from_local(spot.lat, spot.lon, np.array(east), np.array(north))
    return float(lat), float(lon)


def inside(polygon: list[list[float]], point: tuple[float, float]) -> bool:
    """Whether (lat, lon) lies inside a ring of [lat, lon] corners (even-odd)."""
    lat, lon = point
    hit = False
    for (a_lat, a_lon), (b_lat, b_lon) in zip(polygon, polygon[1:] + polygon[:1]):
        if (a_lat > lat) != (b_lat > lat):
            cross = a_lon + (lat - a_lat) * (b_lon - a_lon) / (b_lat - a_lat)
            if lon < cross:
                hit = not hit
    return hit


def in_box(card: dict, point: tuple[float, float]) -> bool:
    south, west, north, east = card["bbox"]
    return south <= point[0] <= north and west <= point[1] <= east


def one(clue: g.Clue, spot: closer.Spot = SPOT) -> dict:
    out = closer.cards([clue], [spot])
    assert len(out["cards"]) == 1, out
    return out["cards"][0]


# -- a clicked clue: its wedge between the distances it is looked for at -------------------


def test_a_clicked_tower_is_looked_for_in_its_wedge_and_its_reach():
    tower = g.Clue("t", "tower", bearing=-12.0, slack=2.0, distance_m=900.0)  # 200° from a place facing 212°
    card = one(tower)
    assert card["spot"] == 0 and card["clue"] == "t"
    assert inside(card["polygon"], at(SPOT, 200.0, 900.0))
    assert inside(card["polygon"], at(SPOT, 201.8, 700.0)) and inside(card["polygon"], at(SPOT, 198.2, 1190.0))
    assert not inside(card["polygon"], at(SPOT, 205.0, 900.0))  # out of the slack
    assert not inside(card["polygon"], at(SPOT, 200.0, 1300.0))  # past the reach
    assert not inside(card["polygon"], at(SPOT, 200.0, 500.0))  # short of it
    near, far = tower.reach()
    assert card["reach_m"] == [round(near), round(far)] and card["azimuth"] == 200
    assert all(in_box(card, (lat, lon)) for lat, lon in card["polygon"])
    south, west, north, east = card["bbox"]
    assert card["centre"] == pytest.approx([(south + north) / 2, (west + east) / 2], abs=1e-6)
    assert card["shape"] is None


def test_the_wedge_turns_with_the_place_heading():
    road = g.Clue("r", "road", bearing=10.0, slack=3.0, band="near")
    east = one(road, closer.Spot(13.6, 44.0, 90.0))
    west = one(road, closer.Spot(13.6, 44.0, 270.0))
    assert inside(east["polygon"], at(SPOT, 100.0, 200.0)) and not inside(west["polygon"], at(SPOT, 100.0, 200.0))
    assert inside(west["polygon"], at(SPOT, 280.0, 200.0))
    assert east["bbox"][1] >= 44.0 - 1e-6 and west["bbox"][3] <= 44.0 + 1e-6


def test_a_clue_off_the_frame_is_looked_for_in_its_side_wedge():
    behind = g.Clue("w", "water", side="behind", band="near")
    card = one(behind)
    assert inside(card["polygon"], at(SPOT, 32.0, 300.0))  # 212 + 180
    assert not inside(card["polygon"], at(SPOT, 212.0, 300.0))


def test_the_arc_is_traced_so_its_chords_still_hold_it():
    wide = g.Clue("t", "trees", bearing=0.0, slack=30.0, band="near")
    card = one(wide, closer.Spot(0.0, 0.0, 0.0))
    _, far = wide.reach()
    for azimuth in np.linspace(-29.9, 29.9, 97):
        assert inside(card["polygon"], at(closer.Spot(0.0, 0.0, 0.0), float(azimuth), far * 0.999))


# -- a drawn clue: where it is drawn, loosened by its give --------------------------------------


def test_a_road_drawn_behind_the_eye_is_looked_for_behind_it():
    road = g.Clue("r", "road", how="plan", shape=g.Shape("line", ((-200.0, -300.0), (200.0, -300.0))))
    card = one(road)
    assert inside(card["polygon"], planned(SPOT, 0.0, -300.0))
    assert inside(card["polygon"], planned(SPOT, 150.0, -300.0))
    assert not inside(card["polygon"], planned(SPOT, 0.0, 300.0))  # ahead, where it was not drawn
    assert not inside(card["polygon"], planned(SPOT, 0.0, -900.0))  # past twice its distance
    assert card["shape"]["kind"] == "line"
    assert card["shape"]["points"][0] == pytest.approx(list(planned(SPOT, -200.0, -300.0)), abs=1e-6)
    assert abs((card["azimuth"] - 32 + 180) % 360 - 180) <= 5  # behind a place facing 212°


def test_a_drawn_line_is_followed_rather_than_its_hull():
    bend = g.Clue("r", "road", how="plan", give=g.Give(distance=1.2, angle=2.0, metres=10.0),
                  shape=g.Shape("line", ((-400.0, 400.0), (0.0, 400.0), (0.0, 800.0))))
    card = one(bend, closer.Spot(0.0, 0.0, 0.0))
    spot = closer.Spot(0.0, 0.0, 0.0)
    for x, y in ((-400.0, 400.0), (-200.0, 400.0), (0.0, 400.0), (0.0, 600.0), (0.0, 800.0)):
        assert inside(card["polygon"], planned(spot, x, y))
    assert not inside(card["polygon"], planned(spot, -300.0, 750.0))  # inside the bend's hull, off the road


def test_the_give_is_the_analyst_s_to_widen_or_tighten():
    shape = g.Shape("polygon", ((-20.0, 480.0), (20.0, 480.0), (20.0, 520.0), (-20.0, 520.0)))
    loose = one(g.Clue("b", "buildings", how="photo", shape=shape))
    tight = one(g.Clue("b", "buildings", how="photo", shape=shape, give=g.Give(distance=1.1, angle=2.0, metres=5.0)))
    centre = planned(SPOT, 0.0, 500.0)
    assert inside(loose["polygon"], centre) and inside(tight["polygon"], centre)
    assert inside(loose["polygon"], planned(SPOT, 0.0, 950.0)) and not inside(tight["polygon"], planned(SPOT, 0.0, 950.0))
    assert not inside(loose["polygon"], planned(SPOT, 0.0, 1200.0))
    assert tight["zoom"] >= loose["zoom"]
    assert tight["shape"]["kind"] == "polygon" and len(tight["shape"]["points"]) == 4


def test_a_line_under_the_eye_holds_the_eye():
    underfoot = g.Clue("r", "road", how="plan", on_eye=True, shape=g.Shape("line", ((0.0, -150.0), (0.0, 150.0))))
    card = one(underfoot)
    assert inside(card["polygon"], (SPOT.lat, SPOT.lon))
    assert card["reach_m"][0] == 0


def test_a_clicked_clue_with_a_drawn_outline_is_still_read_by_its_click():
    clicked = g.Clue("b", "buildings", bearing=0.0, slack=2.0, band="near",
                     shape=g.Shape("polygon", ((-5.0, 100.0), (5.0, 100.0), (5.0, 110.0))))
    card = one(clicked)
    assert card["shape"] is None and inside(card["polygon"], at(SPOT, 212.0, 250.0))


# -- what is offered, in what order, and how much -----------------------------------------------


def test_the_places_come_as_given_and_their_clues_as_asked():
    clues = [g.Clue("a", "road", bearing=0.0, band="near"), g.Clue("b", "tower", bearing=5.0, band="near"),
             g.Clue("c", "trees", bearing=-5.0, band="near")]
    spots = [closer.Spot(13.6, 44.0, 10.0, ("c", "a")), closer.Spot(13.61, 44.0, 20.0)]
    out = closer.cards(clues, spots, ids=["b"])
    assert [(card["spot"], card["clue"]) for card in out["cards"]] == [(0, "c"), (0, "a"), (1, "b")]
    every = closer.cards(clues, [closer.Spot(13.6, 44.0, 10.0)])
    assert [card["clue"] for card in every["cards"]] == ["a", "b", "c"]


def test_a_clue_said_none_that_way_is_not_looked_for():
    clues = [g.Clue("a", "road", bearing=0.0, band="near"), g.Clue("n", "water", side="left", seen=False)]
    assert [card["clue"] for card in closer.cards(clues, [SPOT])["cards"]] == ["a"]
    asked = closer.cards(clues, [closer.Spot(13.6, 44.0, 0.0, ("n",))])
    assert asked["cards"] == [] and asked["left_out"] == [{"spot": 0, "clue": "n", "why": closer.NOT_SEEN}]


def test_a_place_facing_any_way_has_no_wedge_to_look_in():
    out = closer.cards([g.Clue("a", "road", bearing=0.0)], [closer.Spot(13.6, 44.0, None)])
    assert out["cards"] == [] and out["left_out"][0]["why"] == closer.NO_HEADING


def test_too_much_ground_is_said_rather_than_cropped():
    out = closer.cards([g.Clue("s", "trees", side="right", band="far")], [SPOT])
    assert out["cards"] == [] and out["left_out"] == [{"spot": 0, "clue": "s", "why": closer.TOO_WIDE}]


def test_the_cards_are_capped_and_the_rest_counted():
    clues = [g.Clue(f"c{i}", "road", bearing=float(i), band="near") for i in range(3)]
    spots = [closer.Spot(13.6 + i * 0.01, 44.0, 0.0) for i in range(closer.SPOTS_MAX)]
    out = closer.cards(clues, spots)
    assert len(out["cards"]) == closer.CARDS_MAX and out["more"] == 3 * closer.SPOTS_MAX - closer.CARDS_MAX
    assert out["cards"][-1]["spot"] == closer.CARDS_MAX // 3 - 1


def test_no_ground_is_worked_out_past_the_cap(monkeypatch):
    clues = [g.Clue(f"c{i}", "road", bearing=float(i), band="near") for i in range(3)]
    spots = [closer.Spot(13.6 + i * 0.01, 44.0, 0.0) for i in range(closer.SPOTS_MAX)]
    worked = []
    real = closer.region
    monkeypatch.setattr(closer, "region", lambda clue, heading: worked.append(clue.id) or real(clue, heading))
    out = closer.cards(clues, spots)
    assert len(out["cards"]) == closer.CARDS_MAX and len(worked) == closer.CARDS_MAX
    assert out["more"] == 3 * closer.SPOTS_MAX - closer.CARDS_MAX


def test_a_far_band_is_read_at_a_coarser_zoom_and_every_zoom_is_bounded():
    near = one(g.Clue("a", "tower", bearing=0.0, band="near"))
    mid = one(g.Clue("a", "tower", bearing=0.0, band="mid"))
    far = one(g.Clue("a", "tower", bearing=0.0, band="far"))
    assert near["zoom"] > mid["zoom"] > far["zoom"] >= closer.ZOOM_MIN
    tiny = one(g.Clue("a", "tower", bearing=0.0, slack=0.0, distance_m=20.0))
    assert tiny["zoom"] == closer.ZOOM_MAX
    assert closer.zoom_for(0.0, 1.0, 1.0) == closer.ZOOM_MAX and closer.zoom_for(0.0, 1e7, 1.0) == closer.ZOOM_MIN


def test_a_box_fits_its_card_at_its_zoom():
    from azimut.engine import tiles

    card = one(g.Clue("a", "road", bearing=30.0, slack=6.0, band="mid"))
    south, west, north, east = card["bbox"]
    x0, y0 = tiles.project(north, west, card["zoom"])
    x1, y1 = tiles.project(south, east, card["zoom"])
    longest = max(x1 - x0, y1 - y0) * tiles.TILE_SIZE
    assert closer.CARD_PX / 2 <= longest <= closer.CARD_PX * 1.01


def test_an_outline_is_said_in_few_points():
    winding = g.Clue("w", "water", how="plan", shape=g.Shape(
        "line", tuple((float(x), 300.0 + 80.0 * math.sin(x / 40.0)) for x in range(-600, 600, 6))))
    card = one(winding)
    assert 4 <= len(card["polygon"]) <= closer.OUTLINE_POINTS_MAX
    assert inside(card["polygon"], planned(SPOT, 0.0, 300.0))


# -- the route ----------------------------------------------------------------------------------


@pytest.fixture
def route() -> TestClient:
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


CLUE = {"id": "t", "kind": "tower", "bearing": -12.0, "slack": 2.0, "distance_m": 900.0}


def test_the_route_answers_cards_for_the_places_asked(route):
    answer = route.post("/api/landmarks/closer", json={
        "clues": [CLUE, {"id": "r", "kind": "road", "bearing": 4.0, "band": "near"}],
        "spots": [{"lat": SPOT.lat, "lon": SPOT.lon, "heading": SPOT.heading, "ids": ["t", "t"]},
                  {"lat": 13.61, "lon": 44.0, "heading": 30.0}],
        # what the score is sent rides along unread
        "prepared": "p1", "area": [[13.5, 43.9], [13.5, 44.1], [13.7, 44.1]],
    })
    assert answer.status_code == 200, answer.text
    body = answer.json()
    assert [(card["spot"], card["clue"]) for card in body["cards"]] == [(0, "t"), (1, "t"), (1, "r")]
    assert inside(body["cards"][0]["polygon"], at(SPOT, 200.0, 900.0))
    assert body["left_out"] == [] and body["more"] == 0


@pytest.mark.parametrize("body", [
    {"clues": [CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0, "ids": ["nope"]}]},
    {"clues": [CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0}], "ids": ["nope"]},
    {"clues": [CLUE], "spots": [{"lat": 91.0, "lon": 44.0, "heading": 0}]},
    {"clues": [CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 1e9}]},
    {"clues": [CLUE], "spots": []},
    {"clues": [], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0}]},
    {"clues": [CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0}] * (closer.SPOTS_MAX + 1)},
    {"clues": [CLUE, CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0}]},
    {"clues": [{**CLUE, "slack": 400}], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0}]},
    {"clues": [CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 0, "ids": ["../x"]}]},
])
def test_the_route_refuses_what_it_cannot_bound(route, body):
    assert route.post("/api/landmarks/closer", json=body).status_code == 422


def test_the_app_mounts_the_route_and_refuses_a_number_that_is_not_finite(client):
    answer = client.post("/api/landmarks/closer", json={"clues": [CLUE], "spots": [{"lat": 13.6, "lon": 44.0, "heading": 212.0}]})
    assert answer.status_code == 200 and len(answer.json()["cards"]) == 1
    raw = ('{"clues": [{"id": "t", "kind": "tower", "bearing": 1}],'
           ' "spots": [{"lat": NaN, "lon": 44, "heading": 0}]}')
    refused = client.post("/api/landmarks/closer", content=raw, headers={"Content-Type": "application/json"})
    assert refused.status_code == 422


# -- a frame seen from above, matched against the imagery ----------------------------------------

import cv2  # noqa: E402

from azimut.api import landmarks_closer as closer_api  # noqa: E402

UV = [[0.0, 0.0], [1.0, 0.0], [1.0, 1.0], [0.0, 1.0]]
FRAME = (400, 300)


def nadir(k: float, turn: float) -> np.ndarray:
    """The ground matrix of a frame looking straight down, `k` metres a pixel, its top facing `turn`."""
    t = math.radians(turn)
    up, right = np.array([math.sin(t), math.cos(t)]), np.array([math.cos(t), -math.sin(t)])
    a, b = k * FRAME[0] * right, -k * FRAME[1] * up
    c = -0.5 * a - 0.5 * b
    return np.array([[a[0], b[0], c[0]], [a[1], b[1], c[1]], [0.0, 0.0, 1.0]])


def texture(seed: int, height: int, width: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    img = np.full((height, width), 120, np.uint8)
    for _ in range(height * width // 1500):
        x, y = (int(v) for v in rng.integers(0, max(height, width), 2))
        a, b = (int(v) for v in rng.integers(6, 40, 2))
        cv2.rectangle(img, (x, y), (x + a, y + b), int(rng.integers(0, 255)), -1)
    return cv2.GaussianBlur(img, (3, 3), 0)


class World:
    """Made-up imagery at one zoom, served tile by tile with no network, counting what was asked."""

    def __init__(self, win: closer.Window, seed: int = 3) -> None:
        self.zoom = win.zoom
        self.pixels = texture(seed, win.height + 1024, win.width + 1024)
        self.ox, self.oy = win.tx - 2, win.ty - 2
        self.asked: list[tuple[int, int, int]] = []

    def tile(self, provider, z: int, x: int, y: int) -> np.ndarray | None:
        self.asked.append((z, x, y))
        r, c = (y - self.oy) * 256, (x - self.ox) * 256
        if z != self.zoom or r < 0 or c < 0 or r + 256 > self.pixels.shape[0] or c + 256 > self.pixels.shape[1]:
            return None
        return self.pixels[r:r + 256, c:c + 256]

    def stitched(self, win: closer.Window) -> np.ndarray:
        out = np.full((win.height, win.width), 40, np.uint8)
        for index, (x, y) in enumerate(win.tiles()):
            tile = self.tile(None, win.zoom, x, y)
            if tile is not None:
                r, c = divmod(index, win.cols)
                out[r * 256:(r + 1) * 256, c * 256:(c + 1) * 256] = tile
        return out


TRUE = closer.Pose(13.6, 44.0, nadir(0.5, 30.0), np.array(UV))
#: The pose the search gave: 15 m east and 8 m south of the truth.
OFF = closer.Pose(13.6, 44.0, np.array([[1, 0, 15.0], [0, 1, -8.0], [0, 0, 1]]) @ TRUE.ground, np.array(UV))


def frame_of(world: World, pose: closer.Pose = TRUE) -> np.ndarray:
    """The frame as the drone saw it: the imagery read back at the true pose."""
    win = closer.window(pose)
    h = closer.to_imagery(pose, win, *FRAME)
    return cv2.warpPerspective(world.stitched(win), np.linalg.inv(h), FRAME)


def corners(pose_ground: np.ndarray) -> np.ndarray:
    laid = closer.laid(pose_ground, np.array(UV))
    lat, lon = g.from_local(TRUE.lat, TRUE.lon, laid[:, 0], laid[:, 1])
    return np.stack([lat, lon], axis=1)


def test_the_imagery_round_a_laid_frame_is_a_few_whole_tiles_at_the_deepest_zoom_that_fits():
    win = closer.window(TRUE)
    assert win.zoom == closer.MATCH_ZOOM[1]
    assert win.width <= 2048 and win.height <= 2048 and len(win.tiles()) == win.cols * win.rows
    m = closer.metres_to_imagery(TRUE, win)
    for lat, lon in corners(TRUE.ground):
        x, y = tiles_project(lat, lon, win)
        east, north = g.local(TRUE.lat, TRUE.lon, np.array(lat), np.array(lon))
        px = m @ np.array([float(east), float(north), 1.0])
        assert px[:2] == pytest.approx([x, y], abs=0.05)
        assert 0 < x < win.width and 0 < y < win.height
    wide = closer.Pose(13.6, 44.0, nadir(12.0, 0.0), np.array(UV))  # 4.8 km across: a coarser zoom
    assert closer.window(wide).zoom < win.zoom
    with pytest.raises(ValueError, match="too much ground"):
        closer.window(closer.Pose(13.6, 44.0, nadir(40.0, 0.0), np.array(UV)))
    past = TRUE.ground.copy()
    past[2] = [0.0, 1.0, -0.5]  # the frame's top half past the horizon
    with pytest.raises(ValueError, match="does not lay"):
        closer.window(closer.Pose(13.6, 44.0, past, np.array(UV)))


def test_near_the_poles_a_frame_no_zoom_keeps_small_is_refused_before_any_tile():
    wide = nadir(12.5, 0.0)  # 5 km across
    assert closer.window(closer.Pose(13.6, 44.0, wide, np.array(UV))).cols * 256 <= 2048
    with pytest.raises(ValueError, match="too much ground"):
        closer.window(closer.Pose(84.0, 44.0, wide, np.array(UV)))
    small = closer.window(closer.Pose(84.0, 44.0, nadir(0.5, 0.0), np.array(UV)))
    assert small.cols * small.rows <= closer.MATCH_TILES_MAX and small.width <= 2048 and small.height <= 2048


def tiles_project(lat: float, lon: float, win: closer.Window) -> tuple[float, float]:
    from azimut.engine import tiles

    x, y = tiles.project(float(lat), float(lon), win.zoom)
    return (x - win.tx) * 256, (y - win.ty) * 256


def test_a_frame_off_by_a_few_metres_fits_and_comes_back_where_it_belongs():
    world = World(closer.window(TRUE))
    frame = frame_of(world)
    win = closer.window(OFF)
    got = closer.matched(frame, world.stitched(win), OFF, win)
    assert got["fits"] and got["inliers"] >= 30
    assert got["moved_m"] == pytest.approx(math.hypot(15, 8), abs=3.0)
    assert np.abs(np.array(got["frame"]) - corners(TRUE.ground)).max() < 3e-5  # about 3 m
    assert got["provider"] == closer.MATCH_PROVIDER and got["zoom"] == win.zoom
    assert np.array(got["ground"]).shape == (3, 3)


def test_a_steep_oblique_frame_whose_top_lies_past_the_horizon_comes_back_laid():
    from azimut.engine.landmarks import above

    pattern = above.Pattern(*FRAME, (above.Element("r", "road", "line", ((0.2, 0.9), (0.8, 0.9))),),
                            view="oblique", tilt_deg=75.0)
    cam = above.camera(pattern)
    ground = above.ground_matrix(above.trace(pattern, cam), 30.0, 0.2)
    _, uv = cam.ground_quad()
    assert ground[2] @ [0.0, 0.0, 1.0] < 0 < uv[0][1]  # the frame's top left corner is past the horizon
    truth = closer.Pose(13.6, 44.0, ground, uv)
    win = closer.window(truth)
    world = World(win)
    frame = cv2.warpPerspective(world.stitched(win), np.linalg.inv(closer.to_imagery(truth, win, *FRAME)), FRAME)
    off = closer.Pose(13.6, 44.0, np.array([[1, 0, 6.0], [0, 1, -4.0], [0, 0, 1]]) @ ground, uv)
    win = closer.window(off)
    got = closer.matched(frame, world.stitched(win), off, win)
    assert got["fits"] and got["frame"] is not None and got["ground"] is not None
    refined = np.array(got["ground"])
    assert refined[2] @ [0.5, 0.5, 1.0] == pytest.approx(1.0)  # weighed at the frame's centre, as the search
    laid = closer.laid(refined, uv)
    lat, lon = g.from_local(13.6, 44.0, laid[:, 0], laid[:, 1])
    truth_laid = closer.laid(ground, uv)
    t_lat, t_lon = g.from_local(13.6, 44.0, truth_laid[:, 0], truth_laid[:, 1])
    assert np.abs(np.c_[lat, lon] - np.c_[t_lat, t_lon]).max() < 5e-5  # about 5 m at the far edge


def test_a_frame_at_the_wrong_place_does_not_fit():
    world = World(closer.window(TRUE))
    elsewhere = World(closer.window(TRUE), seed=9)
    win = closer.window(OFF)
    got = closer.matched(frame_of(world), elsewhere.stitched(win), OFF, win)
    assert not got["fits"] and got["ground"] is None and got["frame"] is None


def _upload(client, name: str, data: bytes) -> tuple[str, str]:
    import io

    case_id = client.post("/api/cases", json={"name": "Look closer"}).json()["id"]
    item = client.post(f"/api/cases/{case_id}/media/upload",
                       files={"file": (name, io.BytesIO(data), "application/octet-stream")}).json()["item"]
    return case_id, item["path"]


def _png(pixels: np.ndarray) -> bytes:
    ok, data = cv2.imencode(".png", pixels)
    assert ok
    return data.tobytes()


def _spot(pose: closer.Pose = OFF) -> dict:
    return {"lat": pose.lat, "lon": pose.lon, "ground": pose.ground.tolist(), "frame_uv": UV}


def test_the_route_matches_a_case_picture_against_tiles_asked_through_the_app(client, monkeypatch):
    world = World(closer.window(TRUE))
    monkeypatch.setattr(closer_api, "_tile", world.tile)
    case_id, path = _upload(client, "drone.png", _png(frame_of(world)))
    world.asked.clear()
    answer = client.post("/api/landmarks/above/verify", json={"case": case_id, "picture": path, "spot": _spot()})
    assert answer.status_code == 200, answer.text
    got = answer.json()
    assert got["fits"] and got["inliers"] >= 30 and got["moved_m"] > 10
    win = closer.window(OFF)
    assert sorted(world.asked) == sorted((win.zoom, x, y) for x, y in win.tiles())


def test_a_picture_turned_by_its_exif_is_read_as_it_shows(client, monkeypatch):
    from io import BytesIO

    from PIL import Image

    world = World(closer.window(TRUE))
    monkeypatch.setattr(closer_api, "_tile", world.tile)
    shown = frame_of(world)
    stored = Image.fromarray(np.ascontiguousarray(np.rot90(shown, k=-1)))  # stored turned, EXIF turns it back
    exif = Image.Exif()
    exif[0x0112] = 8  # rotate 90 clockwise to show
    out = BytesIO()
    stored.save(out, "JPEG", quality=95, exif=exif)
    case_id, path = _upload(client, "turned.jpg", out.getvalue())
    got = client.post("/api/landmarks/above/verify", json={"case": case_id, "picture": path, "spot": _spot()}).json()
    assert got["fits"], got


def test_no_tile_at_all_is_said(client, monkeypatch):
    monkeypatch.setattr(closer_api, "_tile", lambda *args: None)
    case_id, path = _upload(client, "drone.png", _png(np.full((300, 400), 90, np.uint8)))
    answer = client.post("/api/landmarks/above/verify", json={"case": case_id, "picture": path, "spot": _spot()})
    assert answer.status_code == 502


def test_a_tile_is_read_as_the_map_proxy_serves_it(monkeypatch):
    from fastapi import HTTPException, Response

    from azimut.engine import tiles

    png = _png(np.full((512, 512), 200, np.uint8))
    asked = []

    def served(provider, z, x, y, *, climb):
        asked.append(climb)
        return Response(content=png, media_type="image/png")

    monkeypatch.setattr(closer_api, "serve_tile", served)
    provider = tiles.get_provider(closer.MATCH_PROVIDER)
    tile = closer_api._tile(provider, 18, 1, 2)
    assert tile is not None and tile.shape == (256, 256) and int(tile[0, 0]) == 200
    # a gap is filled by its parent magnified, as the map shows it
    assert asked == [True]

    def missing(*args, **kwargs):
        raise HTTPException(status_code=404, detail="no imagery")

    monkeypatch.setattr(closer_api, "serve_tile", missing)
    assert closer_api._tile(provider, 18, 1, 2) is None


@pytest.mark.parametrize("spot, said", [
    ({**_spot(), "ground": [[1, 0, 0], [0, 1, 0]]}, 422),
    ({**_spot(), "ground": [[1, 0], [0, 1], [0, 0]]}, 422),
    ({**_spot(), "ground": [[1e12, 0, 0], [0, 1, 0], [0, 0, 1]]}, 422),
    ({**_spot(), "frame_uv": [[0, 0], [2, 0], [1, 1], [0, 1]]}, 422),
    ({**_spot(), "frame_uv": UV[:3]}, 422),
    ({**_spot(), "lat": 95.0}, 422),
    (_spot(closer.Pose(13.6, 44.0, nadir(40.0, 0.0), np.array(UV))), 422),  # too much ground
    (_spot(closer.Pose(84.0, 44.0, nadir(12.5, 0.0), np.array(UV))), 422),  # no zoom keeps it small up there
])
def test_the_route_refuses_a_pose_it_cannot_bound(client, monkeypatch, spot, said):
    monkeypatch.setattr(closer_api, "_tile", lambda *args: pytest.fail("no tile is asked for a refused pose"))
    answer = client.post("/api/landmarks/above/verify", json={"case": "nope", "picture": "media/x.png", "spot": spot})
    assert answer.status_code == said


def test_the_route_refuses_a_picture_it_cannot_read(client, monkeypatch):
    from azimut.api.cases import get_case

    monkeypatch.setattr(closer_api, "_tile", lambda *args: pytest.fail("no tile is asked for a picture refused"))
    case_id, path = _upload(client, "drone.png", _png(np.full((300, 400), 90, np.uint8)))
    ask = lambda **body: client.post("/api/landmarks/above/verify", json={"case": case_id, "picture": path, "spot": _spot(), **body})  # noqa: E731
    assert ask(case="no-such-case").status_code == 404
    assert ask(picture="../../etc/passwd").status_code == 403
    assert ask(picture="media/none.png").status_code == 404
    case = get_case(case_id)
    clip = case.resolve_inside("media/clip.mp4")
    clip.write_bytes(b"not a video")
    assert ask(picture="media/clip.mp4").status_code == 422  # a video needs its moment
    notes = case.resolve_inside("media/notes.txt")
    notes.write_text("words")
    assert ask(picture="media/notes.txt").status_code == 422
    broken = case.resolve_inside("media/broken.png")
    broken.write_bytes(b"not a picture")
    assert ask(picture="media/broken.png").status_code == 422


def test_a_picture_with_too_many_pixels_is_refused_without_a_tile(client, monkeypatch):
    from PIL import Image

    monkeypatch.setattr(closer_api, "_tile", lambda *args: pytest.fail("no tile is asked for a picture refused"))
    case_id, path = _upload(client, "drone.png", _png(np.full((300, 400), 90, np.uint8)))
    ask = lambda: client.post("/api/landmarks/above/verify", json={"case": case_id, "picture": path, "spot": _spot()})  # noqa: E731
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 100_000)  # 120,000 pixels: Pillow warns, the app refuses
    refused = ask()
    assert refused.status_code == 422 and "too large" in refused.json()["detail"]
    monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", 10_000)  # past twice the cap: Pillow refuses outright
    assert ask().status_code == 422


def test_a_big_jpeg_is_decoded_small_through_its_draft(client, monkeypatch):
    from io import BytesIO

    from PIL import Image, JpegImagePlugin

    out = BytesIO()
    Image.new("RGB", (6000, 4000), (90, 120, 90)).save(out, "JPEG", quality=70)
    case_id, path = _upload(client, "big.jpg", out.getvalue())
    drafts = []
    real = JpegImagePlugin.JpegImageFile.draft

    def spy(self, mode, size, *args, **kwargs):
        drafts.append((mode, size))
        return real(self, mode, size, *args, **kwargs)

    monkeypatch.setattr(JpegImagePlugin.JpegImageFile, "draft", spy)
    pixels = closer_api._frame(case_id, path, None)
    assert drafts and drafts[0][0] == "L" and max(drafts[0][1]) <= closer.FRAME_SIDE_MAX
    assert max(pixels.shape) <= closer.FRAME_SIDE_MAX and pixels.ndim == 2
