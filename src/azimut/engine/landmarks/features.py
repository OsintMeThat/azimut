"""What the engine reads of a kind or a tag over a read area, as GeoJSON the map draws on the analyst's ask:
the roads of the area under a drawn road, the communication towers under a drawn mast.

Read from what is on the disk (the area's tiles, a read country pack) or in memory (the stack), never the
network. Lines come from the tiles as they are (simplified to `SIMPLIFY_M`, about one cell of the engine's
grid). The kinds the engine holds as land cover (trees, fields, and water's lakes and wide rivers) are
given as the engine sees them: the outlines of its own cells holding half a cell or more, OpenStreetMap's
and ESA WorldCover's merged, so a field WorldCover alone saw shows too. Buildings are the stack's own
footprints, places of worship and towers its points, each said with the source of its cell.

At most `FEATURES_MAX` things and `POINTS_MAX` coordinates (about 5 MB) are given, the nearest the
area's middle first; past them `truncated` is said with the `count` of all. Things are measured as they are
read and only the nearest are made into GeoJSON, so a city's hundred thousand roads cost their count, not
their features. The last `KEPT` answers are kept per area and ask; a country pack's, per reading of it, and
none while it is not read (the answer would change once it is).
"""

from __future__ import annotations

import heapq
import math
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator
from typing import Any

import cv2
import numpy as np

from . import data, pack
from . import grid as g
from . import tags as t

FEATURES_MAX = 20_000
POINTS_MAX = 250_000
SIMPLIFY_M = data.RES_M
#: A share of a cell from which the engine's cells are outlined.
CELL_SHARE = 0.5
KEPT = 6

TILES = "OpenStreetMap tiles"
CELLS = "OpenStreetMap and ESA WorldCover, as the engine's cells"
SOURCES = {0: "", data.OSM: "OpenStreetMap tiles", data.OVERTURE: "Overture",
           data.WORLDCOVER_ORIGIN: "ESA WorldCover"}

#: How each line kind is read off the tiles, as the stack reads it.
_KIND_LINES: dict[str, t.Read] = {
    "road": t.Read("transportation", frozenset(data.ROAD_WIDTH_M), unless=(("brunnel", frozenset({"tunnel"})),),
                   far=True),
    "rail": t.Read("transportation", frozenset(data.RAIL_CLASSES), unless=(("brunnel", frozenset({"tunnel"})),),
                   far=True),
    "water": t.Read("waterway", frozenset(data.WATERWAY_WIDTH_M),
                    unless=(("brunnel", frozenset({"tunnel"})), ("intermittent", frozenset({1}))), far=True),
}
#: The kinds outlined from the engine's own cells.
_CELL_KINDS = frozenset({"trees", "field", "water"})

_lock = threading.Lock()
_kept: OrderedDict[tuple[str, int, str, str], dict[str, Any]] = OrderedDict()

#: A thing as it is read: its distance from the area's middle, its coordinates' count, and how to make its
#: GeoJSON feature (made only for the things shown).
Thing = tuple[float, int, Callable[[], dict[str, Any]]]


def _tile_degrees(key: data.Key, points: np.ndarray) -> np.ndarray:
    """Points in a tile's fractions as (lon, lat) rows."""
    z, x, y = key
    n = 1 << z
    lon = (x + points[:, 0]) / n * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1.0 - 2.0 * (y + points[:, 1]) / n))))
    return np.stack([lon, lat], axis=1)


def _simplify(points: np.ndarray, tolerance: float, closed: bool) -> np.ndarray:
    if len(points) <= 2 or tolerance <= 0:
        return points
    out = cv2.approxPolyDP(points.astype(np.float32).reshape(-1, 1, 2), float(tolerance), closed)
    return out.reshape(-1, 2).astype(np.float64)


def _rounded(points: np.ndarray) -> list[list[float]]:
    return np.round(points, 6).tolist()


def _feature(geometry: dict[str, Any], properties: dict[str, Any]) -> dict[str, Any]:
    return {"type": "Feature", "geometry": geometry, "properties": properties}


def _point(where: np.ndarray, properties: dict[str, Any]) -> Callable[[], dict[str, Any]]:
    return lambda: _feature({"type": "Point", "coordinates": _rounded(where)}, properties)


def _line(where: np.ndarray, properties: dict[str, Any]) -> Callable[[], dict[str, Any]]:
    return lambda: _feature({"type": "LineString", "coordinates": _rounded(where)}, properties)


def _polygon(rings: list[np.ndarray], properties: dict[str, Any]) -> Callable[[], dict[str, Any]]:
    return lambda: _feature({"type": "Polygon", "coordinates": [_rounded(np.vstack([r, r[:1]])) for r in rings]},
                            properties)


def _distance(grid: g.Grid, lonlat: np.ndarray) -> float:
    x, y = grid.xy(lonlat[:, 1], lonlat[:, 0])
    return float(np.min(np.hypot(x, y))) if len(lonlat) else math.inf


def _from_tiles(tiles_of: data.AreaTiles, read: t.Read, geometry: t.Geometry,
                properties: dict[str, Any]) -> Iterator[Thing]:
    """A tiles' tag or a line kind's things, from the area's kept OpenFreeMap tiles."""
    rings = [(key, False) for key in tiles_of.osm] + ([(key, True) for key in tiles_of.far] if read.far else [])
    for key, far in rings:
        body = data.kept_openfreemap(key)
        if body is None:
            continue
        try:
            found = [f for f in t.decode(body, read.layer, geometry) if t.holds(read, f[-1])]
        except ValueError:
            continue
        tolerance = SIMPLIFY_M / t.tile_metres(key)
        for feature in found:
            said = feature[-1]
            props = {**properties, "class": said.get("subclass") or said.get("class"),
                     "name": said.get("name:latin") or said.get("name") or None}
            if geometry == "point":
                fx, fy = feature[0], feature[1]
                if not (0 <= fx < 1 and 0 <= fy < 1):
                    continue
                where = _tile_degrees(key, np.array([[fx, fy]]))
                if far and t.inside(tiles_of.detail_box, float(where[0, 1]), float(where[0, 0])):
                    continue
                yield _distance(tiles_of.grid, where), 1, _point(where[0], props)
            elif geometry == "line":
                pts = _simplify(np.asarray(feature[0], dtype=np.float64), tolerance, False)
                where = _tile_degrees(key, pts)
                if far and _within(tiles_of.detail_box, where):
                    continue  # the detail ring's own tiles hold it
                yield _distance(tiles_of.grid, where), len(where), _line(where, props)
            else:
                polygon = [_tile_degrees(key, _simplify(np.asarray(ring, dtype=np.float64), tolerance, True))
                           for ring in feature[0]]
                polygon = [ring for ring in polygon if len(ring) >= 3]
                if polygon and not (far and _within(tiles_of.detail_box, polygon[0])):
                    yield (_distance(tiles_of.grid, polygon[0]), sum(len(r) + 1 for r in polygon),
                           _polygon(polygon, props))


def _within(box: data.Box, lonlat: np.ndarray) -> bool:
    """Whether every point (lon, lat) lies in a box."""
    return bool(((lonlat[:, 1] >= box[0]) & (lonlat[:, 1] <= box[2]) & (lonlat[:, 0] >= box[1])
                 & (lonlat[:, 0] <= box[3])).all())


def _from_base(tiles_of: data.AreaTiles, read: t.Read, geometry: t.Geometry,
               properties: dict[str, Any]) -> Iterator[Thing]:
    """An Overture tag's things, from the area's kept base tiles."""
    seen: set[tuple[float, float]] = set()
    for key in tiles_of.base:
        found = data.kept_base(key)
        if found is None:
            continue
        if geometry == "point":
            for kept_class, sub, lat, lon in found["points"]:
                if t.base_holds(read, kept_class, sub) and (lat, lon) not in seen:
                    seen.add((lat, lon))
                    where = np.array([[lon, lat]])
                    yield _distance(tiles_of.grid, where), 1, _point(
                        where[0], {**properties, "class": kept_class, "name": None, "source": "Overture"})
            continue
        for kept_class, sub, line in found["lines"]:
            if not t.base_holds(read, kept_class, sub):
                continue
            pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)[:, ::-1]
            where = _simplify(pts, SIMPLIFY_M / 111_000, False)
            yield _distance(tiles_of.grid, where), len(where), _line(
                where, {**properties, "class": kept_class, "name": None, "source": "Overture"})


def _from_cells(stack: g.MapStack, kind: str, properties: dict[str, Any]) -> Iterator[Thing]:
    """The outlines of the engine's cells holding a kind (`CELL_SHARE` of a cell or more)."""
    layer = stack.presence.get(kind)
    if layer is None:
        return
    grid = stack.grid
    mask = (np.asarray(layer) >= CELL_SHARE).astype(np.uint8)
    if not mask.any():
        return
    contours, hierarchy = cv2.findContours(mask, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
    if hierarchy is None:
        return
    links = hierarchy[0]

    def degrees(contour: np.ndarray) -> np.ndarray:
        cells = _simplify(contour.reshape(-1, 2).astype(np.float64), 1.0, True)
        x = grid.x0 + (cells[:, 0] + 0.5) * grid.res_m
        y = grid.top - (cells[:, 1] + 0.5) * grid.res_m
        lat, lon = grid.latlon(x, y)
        return np.stack([lon, lat], axis=1)

    for i, contour in enumerate(contours):
        if links[i][3] != -1 or len(contour) < 3:
            continue  # a hole, read with its outline
        rings = [degrees(contour)]
        child = links[i][2]
        while child != -1:
            if len(contours[child]) >= 3:
                rings.append(degrees(contours[child]))
            child = links[child][0]
        rings = [ring for ring in rings if len(ring) >= 3]
        if rings:
            yield _distance(grid, rings[0]), sum(len(r) + 1 for r in rings), _polygon(
                rings, {**properties, "source": CELLS})


def _origin(stack: g.MapStack, kind: str, x: float, y: float) -> str:
    layer = stack.origin.get(kind)
    if layer is None:
        return ""
    col, row = stack.grid.cell(np.array([x]), np.array([y]))
    c, r = int(math.floor(col[0])), int(math.floor(row[0]))
    if not (0 <= r < layer.shape[0] and 0 <= c < layer.shape[1]):
        return ""
    return SOURCES.get(int(layer[r, c]), "")


def _from_stack(stack: g.MapStack, kind: str, properties: dict[str, Any]) -> Iterator[Thing]:
    """A kind's points (places of worship, towers) or footprints (buildings), as the stack holds them."""
    grid = stack.grid
    if kind in g.POINT_KINDS:
        for x, y in np.asarray(stack.points.get(kind, np.zeros((0, 2)))).reshape(-1, 2):
            lat, lon = grid.latlon(np.array(x), np.array(y))
            yield float(math.hypot(x, y)), 1, _point(
                np.array([float(lon), float(lat)]), {**properties, "source": _origin(stack, kind, float(x), float(y))})
        return

    def footprint(pts: np.ndarray, middle: np.ndarray) -> Callable[[], dict[str, Any]]:
        def make() -> dict[str, Any]:
            lat, lon = grid.latlon(pts[:, 0], pts[:, 1])
            return _polygon([np.stack([lon, lat], axis=1)],
                            {**properties, "source": _origin(stack, kind, float(middle[0]), float(middle[1]))})()
        return make

    for outline in stack.footprints:
        pts = np.asarray(outline, dtype=np.float64)
        middle = pts.mean(axis=0)
        yield float(np.hypot(*middle)), len(pts) + 1, footprint(pts, middle)


def _from_pack(found: pack.AreaPack, tag: str, grid: g.Grid, properties: dict[str, Any]) -> Iterator[Thing]:
    """A tag's things from the country pack read for the area."""
    said = {**properties, "class": None, "name": None, "source": t.PACK}
    for i in found.holding(tag).tolist():
        where = found.points_of(i)[:, ::-1]
        kind = int(found.kind[i])
        if kind == 0:
            yield _distance(grid, where), 1, _point(where[0], said)
        elif kind == 1:
            line = _simplify(where, SIMPLIFY_M / 111_000, False)
            yield _distance(grid, where), len(line), _line(line, said)
        else:
            ring = _simplify(where, SIMPLIFY_M / 111_000, True)
            if len(ring) >= 3:
                yield _distance(grid, where), len(ring) + 1, _polygon([ring], said)


def _collect(things: Iterator[Thing]) -> tuple[list[dict[str, Any]], int, bool]:
    """The nearest things first, up to the caps: (features, how many there are, whether some were left).
    Only the `FEATURES_MAX` nearest are held while reading, and only those shown are made."""
    nearest: list[tuple[float, int, int, Callable[[], dict[str, Any]]]] = []  # a max-heap on the distance
    count = 0
    for distance, size, make in things:
        count += 1
        if len(nearest) < FEATURES_MAX:
            heapq.heappush(nearest, (-distance, -count, size, make))
        elif distance < -nearest[0][0]:
            heapq.heapreplace(nearest, (-distance, -count, size, make))
    shown: list[dict[str, Any]] = []
    points = 0
    for _far, _order, size, make in sorted(nearest, key=lambda item: (-item[0], -item[1])):
        if points + size > POINTS_MAX:
            break
        shown.append(make())
        points += size
    return shown, count, len(shown) < count


def features(prepared_id: str, stack: g.MapStack, *, kind: str | None = None, tag: str | None = None) -> dict[str, Any]:
    """The things of a kind, or holding a tag, over a read area, as a GeoJSON FeatureCollection with
    `count` (all of them), `truncated`, and a `note` when there is nothing to show and why. `NotRead` for an
    area not read; ValueError for a kind or tag Landmarks does not read."""
    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise t.NotRead(prepared_id)
    if (kind is None) == (tag is None):
        raise ValueError("ask for a kind or a tag")
    if kind is not None and kind not in g.KINDS:
        raise ValueError(f"not a kind Landmarks reads: {kind}")
    if tag is not None and not t.valid(tag):
        raise ValueError("a tag is written key=value, or key=* for any value")
    asked = f"kind:{kind}" if kind is not None else f"tag:{tag}"
    # a tag only a country pack holds answers by the reading of the packs, and not at all while unread
    entry = t.get(tag) if tag is not None else None
    state = pack.area_state(prepared_id, retry=True) if tag is not None and entry is None else None
    found = pack.area_pack(prepared_id) if state is not None and state["state"] == "ready" else None
    settled = state is None or found is not None
    key = (prepared_id, tiles_of.generation, asked, found.key if found is not None else "")
    if settled:
        with _lock:
            kept = _kept.get(key)
            if kept is not None:
                _kept.move_to_end(key)
                return kept
    note = ""
    things: Iterator[Thing] = iter(())
    if kind is not None:
        properties: dict[str, Any] = {"kind": kind, "tag": None, "class": None, "name": None}
        parts: list[Iterator[Thing]] = []
        if kind in _KIND_LINES:
            parts.append(_from_tiles(tiles_of, _KIND_LINES[kind], "line", {**properties, "source": TILES}))
        if kind in _CELL_KINDS:
            parts.append(_from_cells(stack, kind, properties))
        if kind in g.POINT_KINDS or kind == "buildings":
            parts.append(_from_stack(stack, kind, properties))
        things = (thing for part in parts for thing in part)
    else:
        assert tag is not None
        properties = {"kind": None, "tag": tag}
        if entry is not None and entry.read is not None:
            if entry.read.overture:
                things = _from_base(tiles_of, entry.read, entry.geometry, properties)
            else:
                things = _from_tiles(tiles_of, entry.read, entry.geometry, {**properties, "source": TILES})
        elif found is not None:
            things = _from_pack(found, tag, tiles_of.grid, properties)
        elif state is not None and state["state"] in ("reading", "failed"):
            note = pack.unready(state, "ask again")
        else:
            note = pack.wanting(tag, data.area_of(prepared_id))
    shown, count, truncated = _collect(things)
    if not count and not note:
        note = "None on the map here."
    result = {"type": "FeatureCollection", "features": shown, "kind": kind, "tag": tag, "count": count,
              "truncated": truncated, "note": note}
    if settled:  # a pack not read yet answers otherwise once it is
        with _lock:
            _kept[key] = result
            while len(_kept) > KEPT:
                _kept.popitem(last=False)
    return result


def forget() -> None:
    """Let every kept answer go. For tests."""
    with _lock:
        _kept.clear()
