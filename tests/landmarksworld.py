"""A small made-up world for Landmarks' map data (engine/landmarks/data.py), served with no network.

A few features are placed by hand in degrees, and every source's reader is replaced by one that draws
them into the tile it is asked for: OpenFreeMap's vector tiles, Overture's buildings and base theme, and
ESA WorldCover's blocks. Meta's archive of roads seen from space holds none here (tests/test_landmarks_mlroads.py
serves its own). `serve` counts what each source was asked, so a test can say nothing was.
"""

from __future__ import annotations

import threading
from collections import Counter
from typing import Any

import numpy as np

from azimut.engine import mvt, peaks, tiles
from azimut.engine.buildings import model
from azimut.engine.landmarks import data, mlroads

AREA = [(13.600, 44.000), (13.600, 44.010), (13.610, 44.010), (13.610, 44.000)]
# margins small enough for a test to lay the whole stack in a moment
MARGINS = {"DETAIL_MARGIN_M": 600.0, "FAR_MARGIN_M": 5_000.0, "OVERTURE_MARGIN_M": 200.0}

ROAD = [(13.590, 44.005), (13.620, 44.005)]  # a primary road, north to south through the area
RIVER = [(13.608, 43.998), (13.608, 44.012)]
LAKE = (13.602, 44.001, 13.604, 44.003)  # south, west, north, east
WOOD = (13.606, 44.006, 13.608, 44.008)
FARM = (13.6005, 44.0065, 13.6025, 44.0095)
HOUSE = (13.6050, 44.0040, 13.6052, 44.0042)  # OpenStreetMap's one building, about 22 m a side
FAR_HOUSE = (13.6300, 44.0050, 13.6302, 44.0052)  # one more, 2.2 km north: past Overture's band
MOSQUE = (13.6045, 44.0085)
DECOY = [(13.600, 44.0030), (13.610, 44.0030)]  # a road only the zoom 12 tiles hold, inside the detail ring
FAR_ROAD = [(13.560, 44.050), (13.650, 44.050)]  # past the detail ring
TOWER = (13.6070, 44.0040)
LAMP = (13.6030, 44.0040)
# Overture's houses: 64 machine-traced squares about 11 m a side, and OpenStreetMap's one
HOUSES = [(13.6060 + 0.0002 * i, 44.0005 + 0.0002 * j, 13.6061 + 0.0002 * i, 44.0006 + 0.0002 * j)
          for i in range(8) for j in range(8)]
WC_TREES = (13.590, 43.990, 13.595, 43.995)  # WorldCover trees where no map draws a wood
WC_BUILT = (13.6055, 44.0000, 13.6080, 44.0025)  # built-up land over Overture's houses

TEMPLATE = "https://tiles.openfreemap.org/planet/20261122_test/{z}/{x}/{y}.pbf"


def _px(lat: float, lon: float, key: tuple[int, int, int]) -> tuple[int, int]:
    z, x, y = key
    fx, fy = tiles.project(lat, lon, z)
    return round((fx - x) * mvt.EXTENT), round((fy - y) * mvt.EXTENT)


def _zigzag(d: int) -> int:
    return (d << 1) ^ (d >> 63)


def line_geometry(points: list[tuple[int, int]]) -> bytes:
    commands = [mvt._command(1, 1), _zigzag(points[0][0]), _zigzag(points[0][1]), mvt._command(2, len(points) - 1)]
    for (ax, ay), (bx, by) in zip(points, points[1:]):
        commands += [_zigzag(bx - ax), _zigzag(by - ay)]
    return b"".join(mvt._varint(c) for c in commands)


def _line(layer: mvt.Layer, points: list[tuple[float, float]], key: tuple[int, int, int], properties: dict) -> None:
    layer.features.append((2, line_geometry([_px(lat, lon, key) for lat, lon in points]), properties))


def _box(layer: mvt.Layer, box: tuple[float, float, float, float], key: tuple[int, int, int],
         properties: dict) -> None:
    south, west, north, east = box
    x0, y0 = _px(north, west, key)
    x1, y1 = _px(south, east, key)
    layer.rectangles(np.array([x0]), np.array([y0]), np.array([x1]), np.array([y1]), properties)


def _point(layer: mvt.Layer, lat: float, lon: float, key: tuple[int, int, int], properties: dict) -> None:
    px, py = _px(lat, lon, key)
    if 0 <= px < mvt.EXTENT and 0 <= py < mvt.EXTENT:
        layer.points(np.array([px]), np.array([py]), properties)


def openfreemap_tile(z: int, x: int, y: int) -> bytes:
    """Every feature in every tile, as far past its edge as it runs: the reader keeps its own."""
    key = (z, x, y)
    roads, waterways = mvt.Layer("transportation"), mvt.Layer("waterway")
    water, landcover = mvt.Layer("water"), mvt.Layer("landcover")
    buildings, poi = mvt.Layer("building"), mvt.Layer("poi")
    _line(roads, ROAD, key, {"class": "primary"})
    _line(roads, FAR_ROAD, key, {"class": "minor"})
    if z == data.FAR_ZOOM:
        _line(roads, DECOY, key, {"class": "secondary"})
    _line(waterways, RIVER, key, {"class": "river"})
    _box(water, LAKE, key, {"class": "lake"})
    _box(landcover, WOOD, key, {"class": "wood", "subclass": "forest"})
    _box(landcover, FARM, key, {"class": "farmland", "subclass": "farmland"})
    if z == data.DETAIL_ZOOM:
        _box(buildings, HOUSE, key, {"render_height": 5})
        _box(buildings, FAR_HOUSE, key, {"render_height": 12, "render_min_height": 3})
        _point(poi, *MOSQUE, key, {"class": "place_of_worship", "subclass": "muslim"})
    return mvt.encode([roads, waterways, water, landcover, buildings, poi])


def broken_tile() -> bytes:
    """A tile whose water layer holds a double three bytes long, which `struct` cannot read."""
    square = mvt.rectangles_geometry(np.array([0]), np.array([0]), np.array([10]), np.array([10]))
    feature = (mvt._field(2, mvt._varint(0) + mvt._varint(0)) + mvt._varint(3 << 3) + mvt._varint(3)
               + mvt._field(4, square))
    layer = (mvt._varint(15 << 3) + mvt._varint(2) + mvt._field(1, b"water") + mvt._field(2, feature)
             + mvt._field(3, b"class") + mvt._field(4, mvt._field(3, b"abc"))
             + mvt._varint(5 << 3) + mvt._varint(mvt.EXTENT))
    return mvt._field(3, layer)


#: The one Overture house whose height and floors are said: 9 m, 3 floors.
TALL = (HOUSES[0], 9.0, 3.0)


def overture_tile(z: int, x: int, y: int) -> list[model.Building]:
    west, south, east, north = model.tile_bounds(z, x, y)
    found = []
    for box in [*HOUSES, HOUSE]:
        s, w, n, e = box
        if south <= (s + n) / 2 < north and west <= (w + e) / 2 < east:
            ring = ((w, s), (e, s), (e, n), (w, n))
            height = TALL[1] if box == TALL[0] else None
            found.append(model.Building(rings=(ring,), height=height, kind="unknown" if height is None
                                        else "measured", source="overture"))
    return found


def overture_rows(z: int, x: int, y: int) -> list[Any]:
    """The same footprints as Landmarks reads them off Overture's archive: rings, height, starting level,
    floors (NaN where not said)."""
    nan = float("nan")
    return [(b.rings, nan if b.height is None else b.height, nan if b.height is None else 0.0,
             TALL[2] if b.height is not None else nan) for b in overture_tile(z, x, y)]


def base_tile(z: int, x: int, y: int) -> bytes:
    key = (z, x, y)
    layer = mvt.Layer(data.BASE_LAYER)
    _point(layer, *TOWER, key, {"subtype": "power", "class": "power_tower"})
    _point(layer, *MOSQUE, key, {"subtype": "tower", "class": "minaret"})
    _point(layer, *LAMP, key, {"subtype": "transportation", "class": "street_lamp"})
    return mvt.encode([layer])


def worldcover_block(name: str, row: int, column: int) -> np.ndarray:
    """Grass, with WorldCover's trees, built-up land and the lake where they are placed."""
    lat_sw, lon_sw = data._corner(name)
    size = data.WORLDCOVER_DEGREES * data.WORLDCOVER_PER_DEGREE
    rows = min(data.WORLDCOVER_BLOCK, size - row * data.WORLDCOVER_BLOCK)
    columns = min(data.WORLDCOVER_BLOCK, size - column * data.WORLDCOVER_BLOCK)
    pixel = 1.0 / data.WORLDCOVER_PER_DEGREE
    lats = lat_sw + data.WORLDCOVER_DEGREES - (row * data.WORLDCOVER_BLOCK + np.arange(rows) + 0.5) * pixel
    lons = lon_sw + (column * data.WORLDCOVER_BLOCK + np.arange(columns) + 0.5) * pixel
    block = np.full((rows, columns), 30, dtype=np.uint8)
    for (south, west, north, east), value in ((WC_TREES, 10), (WC_BUILT, 50), (LAKE, 80)):
        inside_r = (lats >= south) & (lats < north)
        inside_c = (lons >= west) & (lons < east)
        block[np.ix_(inside_r, inside_c)] = value
    return block


def serve(monkeypatch: Any, *, gate: threading.Event | None = None) -> Counter[str]:
    """Answer every source from this world, counting what each was asked. A `gate` holds every
    OpenFreeMap tile until it is set."""
    asked: Counter[str] = Counter()

    def vector_tile(z: int, x: int, y: int) -> tuple[bytes | None, str]:
        if gate is not None:
            gate.wait(10)
        asked["osm"] += 1
        return openfreemap_tile(z, x, y), TEMPLATE

    def buildings(z: int, x: int, y: int) -> list[Any]:
        asked["overture"] += 1
        return overture_rows(z, x, y)

    def base(z: int, x: int, y: int) -> bytes:
        asked["base"] += 1
        return base_tile(z, x, y)

    def worldcover(name: str, row: int, column: int, reading: Any) -> np.ndarray:
        asked["worldcover"] += 1
        return worldcover_block(name, row, column)

    def meta(z: int, x: int, y: int) -> bytes | None:
        asked["meta"] += 1
        return None

    monkeypatch.setattr(peaks, "fetch_vector_tile", vector_tile)
    monkeypatch.setattr(data, "_overture_fetch", buildings)
    monkeypatch.setattr(data, "_base_fetch", base)
    monkeypatch.setattr(data, "_worldcover_fetch", worldcover)
    monkeypatch.setattr(mlroads, "fetch_meta", meta)
    return asked


def offline(monkeypatch: Any) -> None:
    """Every source refuses: a test that must read nothing from the network says so."""

    def refuse(*_args: Any, **_kwargs: Any) -> Any:
        raise AssertionError("the network was asked")

    monkeypatch.setattr(peaks, "fetch_vector_tile", refuse)
    monkeypatch.setattr(data, "_overture_fetch", refuse)
    monkeypatch.setattr(data, "_base_fetch", refuse)
    monkeypatch.setattr(data, "_worldcover_fetch", refuse)
    monkeypatch.setattr(mlroads, "fetch_meta", refuse)


def cell(stack: Any, lat: float, lon: float) -> tuple[int, int]:
    """(row, column) of the cell a point falls in."""
    col, row = stack.grid.cell(*stack.grid.xy(np.array(lat), np.array(lon)))
    return int(np.floor(row)), int(np.floor(col))


def built(kinds: tuple[str, ...] = ()) -> tuple[str, Any]:
    """Prepare the area, wait for it, and give its id and its stack."""
    prepared = data.prepare(AREA, list(kinds))
    assert data.wait_idle()
    return prepared, data.stack(prepared)
