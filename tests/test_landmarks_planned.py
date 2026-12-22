"""A plan drawn from memory found on the map (engine/landmarks/planned.py): a small town made here, its
roads, houses, a minaret and a wood, and the plans a hand would draw of it from one place."""

from __future__ import annotations

import base64
import math
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import planned
from azimut.engine.landmarks import tags as tag_views
from test_landmarks_score import Map, metres_from

EYE = (260.0, -180.0)
HEADING = 37.0


def _road(*points: tuple[float, float]) -> np.ndarray:
    return np.asarray(points, dtype=np.float64)


def _house(x: float, y: float, w: float = 10.0, h: float = 12.0) -> np.ndarray:
    return np.array([[x - w / 2, y - h / 2], [x + w / 2, y - h / 2], [x + w / 2, y + h / 2], [x - w / 2, y + h / 2]])


def town(size_m: float = 2000.0, known: float = 1.0) -> Map:
    """Irregular roads and houses, no two crossroads alike, and what stands about the eye."""
    m = Map(size_m=size_m, margin_m=1500.0, known=known)
    rng = np.random.default_rng(11)
    half = size_m / 2 + 400
    m.stack.lines["road"] = []
    for _ in range(26):
        x, y, a = rng.uniform(-half, half), rng.uniform(-half, half), rng.uniform(0, math.pi)
        reach = rng.uniform(200, 900)
        bend = rng.uniform(-0.5, 0.5)
        if math.hypot(x - EYE[0], y - EYE[1]) < 260:
            continue
        m.stack.lines["road"].append(_road(
            (x - math.sin(a) * reach / 2, y - math.cos(a) * reach / 2), (x, y),
            (x + math.sin(a + bend) * reach / 2, y + math.cos(a + bend) * reach / 2)))
    for _ in range(500):
        x, y = rng.uniform(-half, half), rng.uniform(-half, half)
        if math.hypot(x - EYE[0], y - EYE[1]) > 170:
            m.footprint(_house(x, y, rng.uniform(7, 16), rng.uniform(7, 16)))
    for thing in _about():
        if thing[0] == "road":
            m.stack.lines["road"].append(_world(thing[1]))
        elif thing[0] == "buildings":
            m.footprint(_world(thing[1]))
    m.point("worship", *_world(np.array([[70.0, 120.0]]))[0])
    m.point("worship", -500.0, 400.0)
    m.point("tower", 300.0, 700.0)
    return m


def _about() -> list[tuple[str, np.ndarray]]:
    """What stands about the eye, in its own frame: metres, +y ahead."""
    return [
        ("road", _road((-8, -70), (0, 0), (6, 60), (22, 180))),
        ("road", _road((6, 60), (90, 75), (160, 60))),
        ("road", _road((14, 120), (-60, 150), (-140, 140))),
        ("buildings", _house(-22, 35)), ("buildings", _house(28, 40, 20, 14)), ("buildings", _house(-25, 90, 9, 9)),
    ]


def _world(points: np.ndarray) -> np.ndarray:
    t = math.radians(HEADING)
    x = points[:, 0] * math.cos(t) + points[:, 1] * math.sin(t)
    y = points[:, 1] * math.cos(t) - points[:, 0] * math.sin(t)
    return np.stack([x + EYE[0], y + EYE[1]], axis=1)


def drawn(factor: float = 1.0, slope: float = 0.0, turn: float = 0.0) -> list[g.Clue]:
    """The plan a hand draws: every distance off by one factor, the more far away, all of it turned a little."""
    out = []
    for i, (kind, points) in enumerate(_about()):
        base = points if kind == "road" else points.mean(axis=0, keepdims=True)
        r = np.maximum(np.hypot(base[:, 0], base[:, 1]), 0.5)
        way = np.arctan2(base[:, 0], base[:, 1]) + math.radians(turn)
        k = r * factor * np.exp(slope * np.log(r / 50))
        moved = np.stack([np.sin(way) * k, np.cos(way) * k], axis=1) + (points - base)
        out.append(g.Clue(id=f"c{i}", kind=kind, how="plan", on_eye=i == 0,
                          shape=g.Shape("line" if kind == "road" else "polygon", tuple((float(x), float(y)) for x, y in moved))))
    return out


@pytest.fixture(scope="module")
def there() -> Map:
    return town()


def _first(m: Map, clues: list[g.Clue], **more: Any) -> dict[str, Any]:
    found = planned.search(m.stack, m.area, clues, **more)
    assert found["spots"], found
    return found


def _is_there(m: Map, spot: dict[str, Any], within: float = 25.0) -> bool:
    return metres_from(m, spot, EYE) <= within and abs((spot["heading"] - HEADING + 180) % 360 - 180) <= 12


@pytest.mark.parametrize(("factor", "slope", "turn"), [(1.0, 0.0, 0.0), (1.45, 0.0, 0.0), (0.7, 0.0, 4.0), (1.15, 0.15, -4.0)])
def test_a_plan_off_as_a_hand_is_finds_its_place(there: Map, factor: float, slope: float, turn: float) -> None:
    found = _first(there, drawn(factor, slope, turn))
    best = found["spots"][0]
    assert _is_there(there, best), best
    assert best["matched"] == best["of"] == 6 and best["against"] == 0
    # how the plan was off is read back, and said when it is worth saying
    off = best["drawn"]
    if factor in (1.45, 0.7):
        assert off["says"].endswith("too far" if factor > 1 else "too near") and off["says"].startswith("Drawn about 1.")
    elif factor == 1.0:
        assert off["says"] == "" and abs(off["factor"]) < 0.1


def test_the_answer_reads_as_the_other_search_s(there: Map) -> None:
    found = _first(there, drawn(1.2))
    assert found["plan"] is True and found["of"] == 6
    heat = found["heat"]
    cells = {name: np.frombuffer(base64.b64decode(heat[name]), np.uint8) for name in ("matched", "against", "heading")}
    assert all(len(one) == heat["width"] * heat["height"] for one in cells.values())
    assert cells["matched"].max() == 4 and not cells["against"].any()
    south, west, north, east = heat["bounds"]
    best = found["spots"][0]
    assert south < best["lat"] < north and west < best["lon"] < east
    row = int((north - best["lat"]) / (north - south) * heat["height"])
    col = int((best["lon"] - west) / (east - west) * heat["width"])
    assert cells["matched"].reshape(heat["height"], heat["width"])[row, col] == 4, "the best place is the heat's best tier"
    assert [one["matched"] for one in found["levels"]] == sorted((one["matched"] for one in found["levels"]), reverse=True)
    assert sum(one["places"] for one in found["levels"]) >= len(found["spots"])
    assert next(one["places"] for one in found["levels"] if one["matched"] == 4) == found["tied"]["places"], "the best tier is what fits as well"
    fits = [spot["fit"] for spot in found["spots"]]
    assert fits == sorted(fits, reverse=True)
    places = [(spot["lat"], spot["lon"]) for spot in found["spots"]]
    assert len(set(places)) == len(places) <= 20
    for line in best["clues"]:
        assert set(line) == {"id", "ok", "state", "at", "distance_m", "azimuth", "origin", "why"}
    assert found["tied"]["places"] >= 1 and found["tied"]["says"]


def test_a_thing_the_map_lacks_does_not_bury_the_place(there: Map) -> None:
    extra = g.Clue(id="gone", kind="buildings", how="plan", shape=g.Shape("polygon", tuple(map(tuple, _house(60, 20).tolist()))))
    best = _first(there, [*drawn(1.2), extra])["spots"][0]
    assert _is_there(there, best)
    line = next(one for one in best["clues"] if one["id"] == "gone")
    assert line["state"] == "against" and line["why"].startswith("No building")
    maybe = _first(there, [*drawn(1.2), replace(extra, mapped="maybe")])["spots"][0]
    assert next(one for one in maybe["clues"] if one["id"] == "gone")["state"] == "unknown" and maybe["against"] == 0


def test_where_the_map_is_thin_a_miss_is_unknown() -> None:
    m = town(size_m=1200.0, known=0.1)
    extra = g.Clue(id="gone", kind="buildings", how="plan", shape=g.Shape("polygon", tuple(map(tuple, _house(60, 20).tolist()))))
    best = _first(m, [*drawn(1.2), extra])["spots"][0]
    assert _is_there(m, best)
    assert next(one for one in best["clues"] if one["id"] == "gone")["state"] == "unknown"


def test_a_minaret_clicked_on_the_photo_gives_its_way_alone(there: Map) -> None:
    way = math.degrees(math.atan2(70, 120))
    minaret = g.Clue(id="minaret", kind="worship", bearing=way, slack=6.0, band="near")
    best = _first(there, [*drawn(0.8), minaret])["spots"][0]
    assert _is_there(there, best)
    line = next(one for one in best["clues"] if one["id"] == "minaret")
    assert line["state"] == "found" and abs((line["azimuth"] - HEADING - way + 180) % 360 - 180) < 12


def test_a_check_settles_a_thing_where_it_was_made(there: Map) -> None:
    lat, lon = there.grid.latlon(np.array(EYE[0]), np.array(EYE[1]))
    seen = _first(there, drawn(1.2), checks=[g.Check(float(lat), float(lon), "c3", "no")])["spots"]
    truth = next(spot for spot in seen if _is_there(there, spot))
    line = next(one for one in truth["clues"] if one["id"] == "c3")
    assert line["state"] == "against" and line["origin"] == "Imagery, checked" and "as checked" in line["why"]


def test_the_facing_said_is_kept(there: Map) -> None:
    assert _is_there(there, _first(there, drawn(1.2), facing=["ne"])["spots"][0])
    for spot in planned.search(there.stack, there.area, drawn(1.2), facing=["s"])["spots"]:
        assert abs((spot["heading"] - 180 + 180) % 360 - 180) <= 60


def test_a_kind_not_loaded_is_said_and_the_rest_searched(there: Map) -> None:
    lake = g.Clue(id="lake", kind="water", how="plan", shape=g.Shape("polygon", ((0, 200), (60, 200), (60, 260))))
    bare = g.MapStack(there.grid, presence=dict(there.stack.presence), known={**there.stack.known, "water": np.zeros(there.grid.shape, np.float32)},
                      origin=there.stack.origin, points=there.stack.points, footprints=there.stack.footprints, lines=there.stack.lines)
    found = planned.search(bare, there.area, [*drawn(), lake])
    assert found["of"] == 6 and [one["id"] for one in found["unloaded"]] == ["lake"]
    best = found["spots"][0]
    assert _is_there(there, best) and best["clues"][-1] == {
        "id": "lake", "ok": False, "state": "unknown", "at": None, "distance_m": None, "azimuth": None, "origin": "",
        "why": found["unloaded"][0]["says"]}
    alone = planned.search(bare, there.area, [lake])
    assert alone["spots"] == [] and alone["levels"] == [] and alone["tied"] is None and alone["heat"]["width"] == 1


def test_every_kind_of_thing_is_read(there: Map) -> None:
    """A wood, a lake's shore, a railway and a tagged thing each find what the map holds of them."""
    m = town(size_m=1200.0)
    x, y = _world(np.array([[-90.0, 60.0]]))[0]
    m.blob("trees", float(x), float(y), 40)
    lake = _world(np.array([[60.0, -60.0]]))[0]
    m.blob("water", float(lake[0]), float(lake[1]), 45)
    m.stack.lines["rail"] = [_world(_road((-200, 200), (200, 220)))]
    shop = tag_views.View(g.MapStack(m.grid, points={"tower": _world(np.array([[40.0, 90.0]]))}, known={"tower": m.stack.known["road"]}))
    wood = tuple((float(-90 + 38 * math.sin(a)), float(60 + 38 * math.cos(a))) for a in np.linspace(0, 6, 9))
    clues = [
        *drawn(1.1), g.Clue(id="wood", kind="trees", how="plan", shape=g.Shape("polygon", wood)),
        g.Clue(id="rail", kind="rail", how="plan", shape=g.Shape("line", ((-150.0, 205.0), (150.0, 218.0)))),
        g.Clue(id="lake", kind="water", how="plan", shape=g.Shape("polygon", tuple((x + 150, y - 120) for x, y in wood))),
        g.Clue(id="shop", kind="tower", tag="man_made=water_tower", how="plan", shape=g.Shape("point", ((44.0, 99.0),))),
    ]
    best = _first(m, clues, tags={("man_made=water_tower", "tower"): shop})["spots"][0]
    assert _is_there(m, best)
    assert {one["id"]: one["state"] for one in best["clues"] if one["id"] in ("wood", "rail", "lake", "shop")} == {
        "wood": "found", "rail": "found", "lake": "found", "shop": "found"}


def test_a_road_pointed_at_alone_is_read_where_it_stands(there: Map) -> None:
    alone = g.Clue(id="one", kind="road", how="plan", shape=g.Shape("line", ((8.0, 62.0),)))
    best = _first(there, [*drawn(1.1), alone])["spots"][0]
    assert _is_there(there, best) and best["clues"][-1]["id"] == "one"


def test_a_thing_said_absent_counts_where_it_is(there: Map) -> None:
    none = replace(drawn()[4], id="none", seen=False)
    best = next(spot for spot in _first(there, [*drawn()[:3], none])["spots"] if _is_there(there, spot))
    line = next(one for one in best["clues"] if one["id"] == "none")
    assert line["state"] == "against" and "where the photo shows none" in line["why"]


def test_what_a_place_says_of_the_drawing() -> None:
    assert planned.says_off(0.0) == planned.says_off(0.1) == ""
    assert planned.says_off(math.log(1.5)) == "Drawn about 1.5 times too near"
    assert planned.says_off(-math.log(2)) == "Drawn about 2.0 times too far"
    assert planned.says_tied(1).startswith("One place") and planned.says_tied(7).startswith("7 places fit this plan about as well")


def test_an_area_is_three_corners_and_a_kind_is_known(there: Map) -> None:
    with pytest.raises(ValueError, match="three corners"):
        planned.search(there.stack, there.area[:2], drawn())
    with pytest.raises(ValueError, match="unknown kind"):
        planned.search(there.stack, there.area, [replace(drawn()[0], kind="castle")])
