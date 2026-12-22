"""Landmarks by pattern (engine/landmarks/pattern.py) on a map built by hand.

One place, `TRUTH`, holds everything the pattern names within 500 m: a mosque, a pond, a primary road, four
houses and a water tower. Look-alikes everywhere hold all of it but one thing: mosques with no pond, ponds
with no road, roads and mosques with two houses, and one place, `TWIN`, with all of it but the tower, its
mosque standing far from the road.
"""

from __future__ import annotations

import base64
import math

import cv2
import numpy as np
import pytest

from azimut.engine import terrain
from azimut.engine.landmarks import grid as g
from azimut.engine.landmarks import pattern as pt
from azimut.engine.landmarks import tags

K = math.radians(1) * terrain.EARTH_RADIUS
LAT0, LON0 = 15.35, 44.20
RES = 25.0
SS = 5
TRUTH = (900.0, -700.0)
TWIN = (-1600.0, 1500.0)
RADIUS = 500.0


def square(size_m: float) -> list[tuple[float, float]]:
    dlat = size_m / 2 / K
    dlon = size_m / 2 / (K * math.cos(math.radians(LAT0)))
    return [(LAT0 - dlat, LON0 - dlon), (LAT0 - dlat, LON0 + dlon), (LAT0 + dlat, LON0 + dlon),
            (LAT0 + dlat, LON0 - dlon)]


class World:
    """A map stack drawn by hand: its layers drawn SS times finer and averaged into shares."""

    def __init__(self, size_m: float = 6000.0, margin_m: float = 1000.0) -> None:
        self.area = square(size_m)
        self.grid = g.Grid.around(self.area, RES, margin_m=margin_m)
        self.stack = g.MapStack(self.grid)
        self.canvas = {kind: np.zeros((self.grid.height * SS, self.grid.width * SS), np.float32)
                       for kind in ("road", "rail", "water", "buildings", "trees", "field")}
        for kind in g.KINDS:
            self.stack.known[kind] = np.ones(self.grid.shape, np.float32)
            self.stack.origin[kind] = np.ones(self.grid.shape, np.uint8)
        self.stack.points = {"worship": np.zeros((0, 2)), "tower": np.zeros((0, 2))}
        self.stack.credits = ["© OpenStreetMap contributors"]

    def px(self, pts: np.ndarray) -> np.ndarray:
        c, r = self.grid.cell(pts[:, 0], pts[:, 1])
        return np.round(np.stack([c, r], axis=1) * SS * 8).astype(np.int32)

    def road(self, a: tuple[float, float], b: tuple[float, float], width: float = 12.0) -> None:
        line = self.px(np.array([a, b], dtype=np.float64))
        thick = max(1, int(round(width / RES * SS)))
        cv2.polylines(self.canvas["road"], [line.reshape(-1, 1, 2)], False, 1.0, thick, cv2.LINE_8, shift=3)

    def pond(self, at: tuple[float, float], radius: float = 40.0) -> None:
        c, r = self.grid.cell(np.array([at[0]]), np.array([at[1]]))
        cv2.circle(self.canvas["water"], (int(c[0] * SS), int(r[0] * SS)), int(radius / RES * SS), 1.0, -1)

    def point(self, kind: str, at: tuple[float, float]) -> None:
        self.stack.points[kind] = np.vstack([self.stack.points[kind], [at]])

    def house(self, at: tuple[float, float], across: float = 12.0) -> None:
        h = across / 2
        ring = np.array([[-h, -h], [h, -h], [h, h], [-h, h]]) + at
        cv2.fillPoly(self.canvas["buildings"], [self.px(ring).reshape(-1, 1, 2)], 1.0, cv2.LINE_8, shift=3)
        self.stack.footprints.append(ring)

    def houses(self, at: tuple[float, float], count: int) -> None:
        for i in range(count):
            self.house((at[0] + 30.0 * i, at[1] + 20.0 * (i % 2)))

    def done(self) -> g.MapStack:
        for kind, canvas in self.canvas.items():
            share = canvas.reshape(self.grid.height, SS, self.grid.width, SS).mean(axis=(1, 3))
            self.stack.presence[kind] = np.ascontiguousarray(share, dtype=np.float32)
        return self.stack


def offset(at: tuple[float, float], dx: float, dy: float) -> tuple[float, float]:
    return at[0] + dx, at[1] + dy


def village(world: World, at: tuple[float, float], *, mosque: tuple[float, float] | None = (120, 80),
            pond: bool = True, road: bool = True, houses: int = 4) -> None:
    if mosque is not None:
        world.point("worship", offset(at, *mosque))
    if pond:
        world.pond(offset(at, -200, 150))
    if road:
        world.road(offset(at, -400, -60), offset(at, 400, -60))
    if houses:
        world.houses(offset(at, 40, -150), houses)


def built() -> World:
    world = World()
    village(world, TRUTH)
    village(world, TWIN, mosque=(380, 380))  # all of it, the mosque far from the road
    village(world, (-1800, -1700), pond=False)
    village(world, (1700, 1800), road=False)
    village(world, (-200, 2300), houses=2)
    village(world, (2200, -2200), mosque=None)
    for at in ((-2500, 0), (0, -2400), (2500, 500)):  # lone mosques
        world.point("worship", at)
    for x in (-2000.0, 500.0, 2400.0):  # trees everywhere
        for y in (-2500.0, -500.0, 1500.0):
            c, r = world.grid.cell(np.array([x]), np.array([y]))
            cv2.circle(world.canvas["trees"], (int(c[0] * SS), int(r[0] * SS)), int(1400 / RES * SS), 1.0, -1)
    world.point("tower", offset(TRUTH, -150, -300))
    world.point("tower", (-2600.0, 2600.0))
    rail = world.px(np.array([[-2700.0, -2700.0], [-2700.0, 2700.0]]))  # a railway far west: rail was read
    cv2.polylines(world.canvas["rail"], [rail.reshape(-1, 1, 2)], False, 1.0, 1, cv2.LINE_8, shift=3)
    world.done()
    return world


ITEMS = [pt.Item("mosque", "worship"), pt.Item("pond", "water"), pt.Item("road", "road"),
         pt.Item("houses", "buildings", at_least=3)]
TOWER = pt.Item("tower", "tower")


@pytest.fixture(scope="module")
def world() -> World:
    return built()


def metres(world: World, lat: float, lon: float) -> tuple[float, float]:
    x, y = world.grid.xy(np.array(lat), np.array(lon))
    return float(x), float(y)


def apart(world: World, spot: dict, at: tuple[float, float]) -> float:
    return math.hypot(*np.subtract(metres(world, spot["lat"], spot["lon"]), at))


def heat(result: dict, name: str) -> np.ndarray:
    h = result["heat"]
    return np.frombuffer(base64.b64decode(h[name]), np.uint8).reshape(h["height"], h["width"])


def cell(result: dict, name: str, world: World, at: tuple[float, float]) -> int:
    """The heat's value at a point (metres)."""
    h = result["heat"]
    south, west, north, east = h["bounds"]
    lat, lon = (float(v) for v in world.grid.latlon(np.array(at[0]), np.array(at[1])))
    col = int((lon - west) / (east - west) * h["width"])
    row = int((north - lat) / (north - south) * h["height"])
    return int(heat(result, name)[row, col])


def test_only_one_place_holds_the_whole_pattern(world: World) -> None:
    result = pt.search(world.stack, world.area, [*ITEMS, TOWER], RADIUS)
    assert result["of"] == 5
    best = result["spots"][0]
    assert best["matched"] == 5 and best["against"] == 0 and best["of"] == 5
    assert apart(world, best, TRUTH) < RADIUS
    assert [line["id"] for line in best["items"]] == ["mosque", "pond", "road", "houses", "tower"]
    assert all(line["state"] == "found" and line["at"] and line["distance_m"] <= RADIUS for line in best["items"])
    mosque = best["items"][0]
    assert math.hypot(*np.subtract(metres(world, *mosque["at"]), offset(TRUTH, 120, 80))) < 1
    assert mosque["origin"] == "OpenStreetMap"
    assert best["items"][3]["count"] >= 3 and best["items"][3]["why"].startswith("4 buildings within")
    assert best["items"][0]["count"] == 1 and best["items"][2]["count"] is None  # a road is not counted
    # every place holding the whole pattern stands round the truth
    matched, against = heat(result, "matched"), heat(result, "against")
    whole = (matched == 5) & (against == 0)
    h = result["heat"]
    south, west, north, east = h["bounds"]
    rows, cols = np.nonzero(whole)
    lat = north - (rows + 0.5) / h["height"] * (north - south)
    lon = west + (cols + 0.5) / h["width"] * (east - west)
    for a, o in zip(lat, lon):
        at = metres(world, float(a), float(o))
        assert math.dist(at, TRUTH) < RADIUS + 400
    assert result["levels"][0]["against"] == 0 and result["levels"][0]["matched"] == 5
    assert result["levels"][0]["places"] == int(whole.sum())
    # the look-alikes lack one thing each, where the map is trusted: all but one, and against
    assert result["all_but_one"] and all(spot["against"] >= 1 for spot in result["all_but_one"])
    assert "tower" in {spot["missing"] for spot in result["all_but_one"]}
    twin = next(s for s in result["all_but_one"] if math.dist(metres(world, s["lat"], s["lon"]), TWIN) < RADIUS)
    assert twin["missing"] == "tower"


def test_a_thing_the_map_lacks_where_it_is_thin_stays_unknown(world: World) -> None:
    stack = g.MapStack(world.grid, dict(world.stack.presence), dict(world.stack.known), dict(world.stack.origin),
                       world.stack.points, world.stack.footprints, credits=world.stack.credits)
    known = np.ones(world.grid.shape, np.float32)
    c, r = world.grid.cell(np.array([TRUTH[0]]), np.array([TRUTH[1]]))
    known[int(r[0]) - 40:int(r[0]) + 40, int(c[0]) - 40:int(c[0]) + 40] = 0.2  # rail thin round the truth
    stack.known["rail"] = known
    items = [*ITEMS, TOWER, pt.Item("rail", "rail")]
    result = pt.search(stack, world.area, items, RADIUS)
    best = result["spots"][0]
    assert apart(world, best, TRUTH) < RADIUS
    assert best["against"] == 0 and best["matched"] == 5 and best["of"] == 6
    rail = next(line for line in best["items"] if line["id"] == "rail")
    assert rail["state"] == "unknown" and "the map may lack it" in rail["why"]
    # where the map is trusted, the same miss counts against a place
    assert cell(result, "against", world, TWIN) >= 2  # no tower, no rail
    # surely mapped, it counts against the truth too
    sure = pt.search(stack, world.area, [*ITEMS, TOWER, pt.Item("rail", "rail", mapped="surely")], RADIUS)
    assert all(s["against"] >= 1 for s in sure["spots"])


def test_a_pair_tells_the_twin_apart(world: World) -> None:
    loose = pt.search(world.stack, world.area, ITEMS, RADIUS)
    top = [s for s in loose["spots"] if s["against"] == 0 and s["matched"] == 4]
    assert any(apart(world, s, TWIN) < RADIUS for s in top)
    pair = pt.Pair("mosque", "road", within_m=200.0)
    result = pt.search(world.stack, world.area, ITEMS, RADIUS, pairs=[pair])
    assert result["of"] == 5
    best = result["spots"][0]
    assert apart(world, best, TRUTH) < RADIUS
    assert best["matched"] == 5 and best["against"] == 0
    (line,) = best["pairs"]
    assert line["state"] == "found" and line["distance_m"] <= 200
    twin = next(s for s in result["spots"] if apart(world, s, TWIN) < RADIUS)
    (said,) = twin["pairs"]
    assert said["state"] == "against" and said["distance_m"] > 200 and "not within" in said["why"]
    assert twin["against"] == 1
    # beyond: the twin's mosque stands about 600 m from its pond, the truth's about 330 m
    far = pt.search(world.stack, world.area, ITEMS, RADIUS, pairs=[pt.Pair("mosque", "pond", beyond_m=450.0)])
    best = far["spots"][0]
    assert apart(world, best, TWIN) < RADIUS and best["pairs"][0]["state"] == "found"
    truth = next(s for s in far["spots"] if apart(world, s, TRUTH) < RADIUS)
    assert truth["pairs"][0]["state"] == "against" and truth["pairs"][0]["distance_m"] < 450


def test_at_least_counts_the_houses(world: World) -> None:
    two = offset((-200, 2300), 55, -140)  # where the village with two houses has them
    three = pt.search(world.stack, world.area, [pt.Item("houses", "buildings", at_least=3)], RADIUS)
    assert cell(three, "matched", world, two) == 0 and cell(three, "against", world, two) == 1
    assert not any(apart(world, s, two) < RADIUS for s in three["spots"])
    assert cell(three, "matched", world, offset(TRUTH, 85, -140)) == 1
    pair = pt.search(world.stack, world.area, [pt.Item("houses", "buildings", at_least=2)], RADIUS)
    assert cell(pair, "matched", world, two) == 1
    assert any(apart(world, s, two) < RADIUS for s in pair["spots"])
    many = pt.search(world.stack, world.area, [pt.Item("houses", "buildings", at_least=5)], RADIUS)
    assert many["spots"] == [] and many["levels"][0]["matched"] == 0
    said = pt.missing_why(pt.Item("houses", "buildings", at_least=3), 2, RADIUS)
    assert said == "2 buildings within 500 m, fewer than 3"


def test_what_tells_little_is_said(world: World) -> None:
    result = pt.search(world.stack, world.area, [*ITEMS, pt.Item("wood", "trees")], RADIUS)
    worth = {w["id"]: w for w in result["worth"]}
    assert set(worth) == {"mosque", "pond", "road", "houses", "wood"}
    assert worth["wood"]["share"] > 0.8 and worth["pond"]["share"] < 0.2
    assert [w["id"] for w in result["weak"]] == ["wood"]
    assert "tells little" in result["weak"][0]["says"]


def test_a_kind_not_loaded_is_said_and_left_out(world: World) -> None:
    stack = g.MapStack(world.grid, dict(world.stack.presence), dict(world.stack.known), dict(world.stack.origin),
                       {"worship": world.stack.points["worship"], "tower": np.zeros((0, 2))},
                       world.stack.footprints)
    blank = np.zeros(world.grid.shape, np.float32)
    stack.presence["rail"], stack.known["rail"] = blank, blank
    result = pt.search(stack, world.area, [*ITEMS, pt.Item("rail", "rail")], RADIUS)
    assert result["of"] == 4
    assert [u["id"] for u in result["unloaded"]] == ["rail"]
    assert all(line["id"] != "rail" for line in result["spots"][0]["items"])


def test_the_analyst_s_checks_settle_an_item_there(world: World) -> None:
    items = [*ITEMS, TOWER]
    best = pt.search(world.stack, world.area, items, RADIUS)["spots"][0]
    dry = (-1800.0, -1700.0)  # a look-alike with no pond, and no tower
    lat, lon = (float(v) for v in world.grid.latlon(np.array(dry[0]), np.array(dry[1])))
    checks = [g.Check(best["lat"], best["lon"], "mosque", "no"), g.Check(lat, lon, "pond", "yes"),
              g.Check(lat, lon, "tower", "yes"), g.Check(lat, lon, "nothing", "yes")]
    result = pt.search(world.stack, world.area, items, RADIUS, checks=checks)
    assert result["checks_used"] == 3
    at_best = metres(world, best["lat"], best["lon"])
    assert cell(result, "against", world, at_best) == 1 and cell(result, "matched", world, at_best) == 4
    # the look-alike the analyst saw a pond and a tower at now holds everything, as the truth does
    seen = next(s for s in result["spots"] if math.dist(metres(world, s["lat"], s["lon"]), dry) <= 60)
    states = {line["id"]: line for line in seen["items"]}
    assert states["pond"]["state"] == "checked" and states["pond"]["origin"] == "Imagery, checked"
    assert seen["matched"] == 5 and seen["against"] == 0
    assert result["spots"][0]["matched"] == 5 and result["spots"][0]["against"] == 0


def test_a_tag_reads_its_own_things(world: World) -> None:
    """A tagged item reads the stack its view holds: here a mosque only at the truth."""
    view_stack = g.MapStack(world.grid, {"worship": np.zeros(world.grid.shape, np.float32)},
                            {"worship": world.stack.known["worship"]}, {"worship": world.stack.origin["worship"]},
                            {"worship": np.array([offset(TRUTH, 120, 80)])})
    views = {("religion=muslim", "worship"): tags.View(view_stack)}
    items = [pt.Item("mosque", "worship", tag="religion=muslim"), *ITEMS[1:]]
    result = pt.search(world.stack, world.area, items, RADIUS, views=views)
    best = result["spots"][0]
    assert apart(world, best, TRUTH) < RADIUS and best["matched"] == 4
    assert best["items"][0]["why"].startswith("A mosque")
    twin = next((s for s in result["spots"] if apart(world, s, TWIN) < RADIUS), None)
    assert twin is None or twin["items"][0]["state"] == "against"
    with pytest.raises(ValueError, match="no map was read"):
        pt.search(world.stack, world.area, items, RADIUS)


def test_a_pack_read_since_is_read_afresh(world: World) -> None:
    """A pack tag searched while its pack is still being read says it is unloaded; once the pack is read
    (its view's `version` changes) the same cache reads it, rather than keeping the empty reading."""
    tag = "man_made=mast"
    shape = world.grid.shape
    empty = g.MapStack(world.grid, {"tower": np.zeros(shape, np.float32)}, {"tower": np.zeros(shape, np.float32)},
                       {"tower": np.zeros(shape, np.uint8)}, {"tower": np.zeros((0, 2))})
    ready = g.MapStack(world.grid, {"tower": np.zeros(shape, np.float32)}, {"tower": np.ones(shape, np.float32)},
                       {"tower": np.ones(shape, np.uint8)}, {"tower": np.array([offset(TRUTH, 60, 40)])})
    items = [*ITEMS, pt.Item("mast", "tower", tag=tag)]
    cache = pt.Cache()
    reading = pt.search(world.stack, world.area, items, RADIUS, cache=cache,
                        views={(tag, "tower"): tags.View(empty, unread="The pack is still being read.")})
    assert [u["id"] for u in reading["unloaded"]] == ["mast"] and reading["of"] == 4
    read = pt.search(world.stack, world.area, items, RADIUS, cache=cache,
                     views={(tag, "tower"): tags.View(ready, version="pack-1")})
    assert read["unloaded"] == [] and read["of"] == 5
    best = read["spots"][0]
    assert apart(world, best, TRUTH) < RADIUS and best["matched"] == 5
    assert next(line for line in best["items"] if line["id"] == "mast")["state"] == "found"


def test_editing_a_count_reads_nothing_again(world: World) -> None:
    cache = pt.Cache()
    pt.search(world.stack, world.area, ITEMS, RADIUS, cache=cache)
    kept = cache.nbytes
    changed = [*ITEMS[:3], pt.Item("houses", "buildings", at_least=2, mapped="maybe")]
    again = pt.search(world.stack, world.area, changed, RADIUS, cache=cache)
    assert cache.nbytes == kept
    assert again["spots"][0]["matched"] == 4


def edge_of(world: World, spot: dict) -> float:
    """How far a spot stands inside the area's square, metres."""
    x, y = metres(world, spot["lat"], spot["lon"])
    half = 3000.0
    return min(half - abs(x), half - abs(y))


def test_tied_places_go_to_the_one_nearest_the_things() -> None:
    """One mosque near the area's north edge: the hundreds of places within 500 m of it all hold it. The
    first spot is the place nearest it, not the first of them in the raster (its north-west corner)."""
    world = World()
    mosque = (-400.0, 2900.0)
    world.point("worship", mosque)
    world.done()
    result = pt.search(world.stack, world.area, [pt.Item("mosque", "worship")], RADIUS)
    assert result["levels"][0]["places"] > 300
    best = result["spots"][0]
    assert math.dist(metres(world, best["lat"], best["lon"]), mosque) <= 40
    assert best["items"][0]["distance_m"] <= 40 and best["hold"] >= 0.9


def test_spots_sit_in_the_hearts_of_tied_zones() -> None:
    """A field over all the map holds every place alike: the spots are the deepest places of the area, not
    its first rows."""
    world = World()
    world.canvas["field"][:] = 1.0
    world.done()
    result = pt.search(world.stack, world.area, [pt.Item("field", "field")], RADIUS)
    spots = result["spots"]
    assert len(spots) == pt.SPOTS_MAX and all(s["hold"] == 1.0 for s in spots)
    assert math.dist(metres(world, spots[0]["lat"], spots[0]["lon"]), (0.0, 0.0)) <= 50
    assert spots[0]["depth_m"] >= 2900
    depths = [s["depth_m"] for s in spots]
    assert depths == sorted(depths, reverse=True)
    assert sum(edge_of(world, s) < 100 for s in spots) == 0
    # a field over the south half: the first spot stands on that half's middle line, 1.5 km from its edges
    half = World()
    rows = half.canvas["field"].shape[0]
    half.canvas["field"][rows // 2:] = 1.0
    half.done()
    result = pt.search(half.stack, half.area, [pt.Item("field", "field")], RADIUS)
    first = result["spots"][0]
    x, y = metres(half, first["lat"], first["lon"])
    assert -1600 <= y <= -1400 and abs(x) <= 1500 and first["depth_m"] >= 1400


def test_the_heat_is_not_thinner_at_the_area_s_edge() -> None:
    """Mosques every 200 m over the area and its margin: a place at the area's edge counts those past the
    edge within its disk, as one in the middle does."""
    world = World()
    for x in np.arange(-3900.0, 3901.0, 200.0):
        for y in np.arange(-3900.0, 3901.0, 200.0):
            world.point("worship", (float(x), float(y)))
    world.done()
    result = pt.search(world.stack, world.area, [pt.Item("mosques", "worship", at_least=4)], 300.0)
    matched = heat(result, "matched")
    inside = matched < 255
    assert inside.sum() > 1000 and (matched[inside] == 1).all()  # the edge rows included
    assert result["levels"] == [{"against": 0, "matched": 1, "places": int(inside.sum())}]


def test_the_disk_reads_what_stands_within_it() -> None:
    """A thing counted at the disk's edge, and the disk's own cells: what the convolution reads."""
    disk = pt._disk(4.0)
    assert disk.shape == (11, 11)
    assert disk[5, 5] == 1.0 and disk[5, 9] > 0.4 and disk[5, 10] == 0.0
    assert disk.sum() == pytest.approx(math.pi * 16, rel=0.03)


def test_reach_of_a_pattern_is_its_radius_and_its_widest_pair() -> None:
    assert pt.reach_of(500.0) == 500.0
    pairs = [pt.Pair("a", "b", within_m=300.0), pt.Pair("a", "c", beyond_m=800.0), pt.Pair("b", "c")]
    assert pt.reach_of(500.0, pairs) == 1300.0
    assert pt.reach_of(14_000.0, [pt.Pair("a", "b", within_m=5000.0)]) == g.REACH_MAX_M
