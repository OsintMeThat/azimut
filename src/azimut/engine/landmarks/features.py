"""What the engine reads of a kind or a tag over a read area, as GeoJSON the map draws on the analyst's ask:
the roads of the area under a drawn road, the communication towers under a drawn mast.

Read from what is on the disk (the area's tiles, a read country pack) or in memory (the stack), never the
network. Lines come from the tiles as they are, a winding road's bends kept (only points within `SIMPLIFY_M`
of a straight line are left out, about what the tiles round to). The kinds the engine holds as land cover
(trees, fields, and water's lakes and wide rivers) are given as the engine sees them: the outlines of its
own cells holding half a cell or more, OpenStreetMap's and ESA WorldCover's merged, so a field WorldCover
alone saw shows too. Buildings are the stack's own footprints, places of worship and towers its points,
each said with the source of its cell.

At most `FEATURES_MAX` things and `POINTS_MAX` coordinates (about 5 MB) are given, the nearest the
area's middle first; past them `truncated` is said with the `count` of all. Asked for the part of the area
the map shows (`view`), only the things meeting it are given, the nearest its middle first, with `in_view`
their count: a kind too many to draw at once over the whole area is drawn whole where the analyst looks. Things are measured as they are
read and only the nearest are made into GeoJSON, so a city's hundred thousand roads cost their count, not
their features. The last `KEPT` answers are kept per area and ask; a country pack's, per reading of it, and
none while it is not read (the answer would change once it is).
"""

from __future__ import annotations

import heapq
import math
import threading
from collections import OrderedDict
from collections.abc import Callable, Iterator, Sequence
from typing import Any

import cv2
import numpy as np

from . import data, filters, mlroads, pack
from . import grid as g
from . import tags as t

FEATURES_MAX = 20_000
POINTS_MAX = 250_000
#: A line's points within this many metres of the straight line between their neighbours are left out:
#: about what a detail tile rounds a point to (OpenFreeMap's zoom 14 holds 4096 steps a side), so what the
#: eye draws follows the road as the tiles hold it. The caps above keep a dense area light.
SIMPLIFY_M = 1.0
#: A share of a cell from which the engine's cells are outlined.
CELL_SHARE = 0.5
KEPT = 6

TILES = "OpenStreetMap tiles"
CELLS = "OpenStreetMap and ESA WorldCover, as the engine's cells"
SOURCES = {0: "", data.OSM: "OpenStreetMap tiles", data.OVERTURE: "Overture",
           data.WORLDCOVER_ORIGIN: "ESA WorldCover", data.META_ORIGIN: "Meta, seen from space",
           data.MICROSOFT_ORIGIN: "Microsoft, seen from space"}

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
#: Each stack's footprints with their middles, the last two read (`_middles`).
_middles_kept: list[tuple[Any, np.ndarray]] = []
_kept: OrderedDict[tuple[str, int, str, str, tuple[float, ...] | None], dict[str, Any]] = OrderedDict()

#: A thing as it is read: its distance from the area's middle, its coordinates' count, and how to make its
#: GeoJSON feature (made only for the things shown).
Thing = tuple[float, int, Callable[[], dict[str, Any]]]
#: The part of the area the map shows: south, west, north, east, in degrees.
View = tuple[float, float, float, float]


class Near:
    """How far a thing stands from where the analyst looks, in the area grid's metres: from the area's middle,
    or from the middle of the view the map shows when one is given, a thing whose box misses that view being
    out of it (`math.inf`, left out)."""

    def __init__(self, grid: g.Grid, view: View | None = None) -> None:
        self.grid = grid
        self.box: tuple[float, float, float, float] | None = None
        self.at = (0.0, 0.0)
        if view is not None:
            south, west, north, east = view
            xs, ys = grid.xy(np.array([south, south, north, north]), np.array([west, east, west, east]))
            self.box = (float(np.min(xs)), float(np.min(ys)), float(np.max(xs)), float(np.max(ys)))
            self.at = ((self.box[0] + self.box[2]) / 2, (self.box[1] + self.box[3]) / 2)

    def xy(self, x: Any, y: Any) -> float:
        """A thing's distance by its points in metres (east, north of the area's middle)."""
        xs = np.asarray(x, dtype=np.float64).ravel()
        ys = np.asarray(y, dtype=np.float64).ravel()
        if not len(xs):
            return math.inf
        box = self.box
        if box is not None and (xs.max() < box[0] or xs.min() > box[2] or ys.max() < box[1] or ys.min() > box[3]):
            return math.inf
        return float(np.min(np.hypot(xs - self.at[0], ys - self.at[1])))

    def many(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """Each point's distance (things measured by one point each), `math.inf` out of the view."""
        far = np.hypot(np.asarray(x, dtype=np.float64) - self.at[0], np.asarray(y, dtype=np.float64) - self.at[1])
        if self.box is not None:
            box = self.box
            far[(x < box[0]) | (x > box[2]) | (y < box[1]) | (y > box[3])] = math.inf
        return far

    def lonlat(self, lonlat: np.ndarray) -> float:
        """A thing's distance by its points as (lon, lat) rows."""
        if not len(lonlat):
            return math.inf
        x, y = self.grid.xy(lonlat[:, 1], lonlat[:, 0])
        return self.xy(x, y)

    def lines(self, lines: Any) -> list[int]:
        """The lines (points in metres) meeting the view, by index, the nearest first."""
        far = [self.xy(np.asarray(line)[:, 0], np.asarray(line)[:, 1]) for line in lines]
        return sorted((i for i, d in enumerate(far) if d < math.inf), key=lambda i: far[i])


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


def _from_tiles(tiles_of: data.AreaTiles, near: Near, read: t.Read, geometry: t.Geometry,
                properties: dict[str, Any], keep: t.Where | None = None) -> Iterator[Thing]:
    """A tiles' tag or a line kind's things, from the area's kept OpenFreeMap tiles; a filter's, those its
    `keep` keeps."""
    rings = [(key, False) for key in tiles_of.osm] + ([(key, True) for key in tiles_of.far] if read.far else [])
    for key, far in rings:
        body = data.kept_openfreemap(key)
        if body is None:
            continue
        try:
            found = [f for f in t.decode(body, read.layer, geometry)
                     if t.holds(read, f[-1]) and (keep is None or keep(f[-1]))]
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
                yield near.lonlat(where), 1, _point(where[0], props)
            elif geometry == "line":
                pts = _simplify(np.asarray(feature[0], dtype=np.float64), tolerance, False)
                where = _tile_degrees(key, pts)
                if far and _within(tiles_of.detail_box, where):
                    continue  # the detail ring's own tiles hold it
                yield near.lonlat(where), len(where), _line(where, props)
            else:
                polygon = [_tile_degrees(key, _simplify(np.asarray(ring, dtype=np.float64), tolerance, True))
                           for ring in feature[0]]
                polygon = [ring for ring in polygon if len(ring) >= 3]
                if polygon and not (far and _within(tiles_of.detail_box, polygon[0])):
                    yield (near.lonlat(polygon[0]), sum(len(r) + 1 for r in polygon),
                           _polygon(polygon, props))


def _within(box: data.Box, lonlat: np.ndarray) -> bool:
    """Whether every point (lon, lat) lies in a box."""
    return bool(((lonlat[:, 1] >= box[0]) & (lonlat[:, 1] <= box[2]) & (lonlat[:, 0] >= box[1])
                 & (lonlat[:, 0] <= box[3])).all())


def _from_base(tiles_of: data.AreaTiles, near: Near, read: t.Read, geometry: t.Geometry,
               properties: dict[str, Any], where_base: t.WhereBase | None = None) -> Iterator[Thing]:
    """An Overture tag's things, from the area's kept base tiles; a filter's, those its `where_base` keeps."""

    def holds(kept_class: str, sub: str) -> bool:
        return t.base_holds(read, kept_class, sub) and (where_base is None or where_base(kept_class, sub))

    seen: set[tuple[float, float]] = set()
    for key in tiles_of.base:
        found = data.kept_base(key)
        if found is None:
            continue
        if geometry == "point":
            for kept_class, sub, lat, lon in found["points"]:
                if holds(kept_class, sub) and (lat, lon) not in seen:
                    seen.add((lat, lon))
                    where = np.array([[lon, lat]])
                    yield near.lonlat(where), 1, _point(
                        where[0], {**properties, "class": kept_class, "name": None, "source": "Overture"})
            continue
        for kept_class, sub, line in found["lines"]:
            if not holds(kept_class, sub):
                continue
            pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)[:, ::-1]
            where = _simplify(pts, SIMPLIFY_M / 111_000, False)
            yield near.lonlat(where), len(where), _line(
                where, {**properties, "class": kept_class, "name": None, "source": "Overture"})


def _from_cells(stack: g.MapStack, near: Near, kind: str, properties: dict[str, Any]) -> Iterator[Thing]:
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
            yield near.lonlat(rings[0]), sum(len(r) + 1 for r in rings), _polygon(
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


def _from_stack(stack: g.MapStack, near: Near, kind: str, properties: dict[str, Any]) -> Iterator[Thing]:
    """A kind's points (places of worship, towers) or footprints (buildings), as the stack holds them."""
    grid = stack.grid
    if kind in g.POINT_KINDS:
        for x, y in np.asarray(stack.points.get(kind, np.zeros((0, 2)))).reshape(-1, 2):
            lat, lon = grid.latlon(np.array(x), np.array(y))
            yield near.xy(x, y), 1, _point(
                np.array([float(lon), float(lat)]), {**properties, "source": _origin(stack, kind, float(x), float(y))})
        return

    def footprint(i: int, middle: np.ndarray) -> Callable[[], dict[str, Any]]:
        def make() -> dict[str, Any]:
            pts = np.asarray(stack.footprints[i], dtype=np.float64)
            lat, lon = grid.latlon(pts[:, 0], pts[:, 1])
            return _polygon([np.stack([lon, lat], axis=1)],
                            {**properties, "source": _origin(stack, kind, float(middle[0]), float(middle[1]))})()
        return make

    # a city's hundred thousand houses measured at once, by their middles
    middles = _middles(stack)
    far = near.many(middles[:, 0], middles[:, 1]).tolist()
    for i, outline in enumerate(stack.footprints):
        yield far[i], len(outline) + 1, footprint(i, middles[i])


def _middles(stack: g.MapStack) -> np.ndarray:
    """The middle of each footprint (the mean of its points), in metres, read once per stack."""
    footprints = stack.footprints
    with _lock:
        for held, middles in _middles_kept:
            if held is footprints and len(middles) == len(footprints):
                return middles
    middles = np.array([np.asarray(f, dtype=np.float64).reshape(-1, 2).mean(axis=0) for f in footprints],
                       dtype=np.float64).reshape(-1, 2)
    with _lock:
        _middles_kept.append((footprints, middles))
        del _middles_kept[:-2]
    return middles


def _from_detected(stack: g.MapStack, near: Near, kind: str, properties: dict[str, Any]) -> Iterator[Thing]:
    """The roads seen from space that the map lacks (`mlroads.py`), each said by who saw it and marked
    `seen`, so the map draws them apart (dashed)."""
    grid = stack.grid
    lines = getattr(stack, "detected", {}).get(kind, [])
    origins = getattr(stack, "detected_origin", {}).get(kind, [])
    tracks = getattr(stack, "detected_track", {}).get(kind, [])
    for i, line in enumerate(lines):
        pts = np.asarray(line, dtype=np.float64)
        lat, lon = grid.latlon(pts[:, 0], pts[:, 1])
        origin = origins[i] if i < len(origins) else ""
        said = {**properties, "class": "track" if i < len(tracks) and tracks[i] else None, "seen": True,
                "origin": origin, "source": mlroads.WHO.get(origin, origin)}
        yield near.xy(pts[:, 0], pts[:, 1]), len(pts), _line(np.stack([lon, lat], axis=1), said)


def _from_query(stack: g.MapStack, near: Near, given: list[dict[str, Any]], properties: dict[str, Any]) -> Iterator[Thing]:
    """What a query gave (`qlrun.elements_of`), nearest first; a thing with no shape (a count made) is left
    out."""
    from . import qlrun  # it reads this module

    def made(feature: dict[str, Any]) -> Callable[[], dict[str, Any]]:
        return lambda: {**feature, "properties": {**feature["properties"], **properties}}

    for feature in given:
        middle = qlrun._center(feature["geometry"])
        if middle is None:
            continue
        x, y = stack.grid.xy(np.array(middle[0]), np.array(middle[1]))
        yield near.xy(x, y), qlrun._coordinate_count(feature["geometry"]), made(feature)


def _from_footprints(stack: g.MapStack, near: Near, rule: filters.Footprints, properties: dict[str, Any]) -> Iterator[Thing]:
    """The building footprints a filter on heights keeps (`filters.footprints`), nearest first."""
    def made(feature: dict[str, Any]) -> Callable[[], dict[str, Any]]:
        return lambda: feature

    for feature in rule.features(stack, properties):
        ring = np.asarray(feature["geometry"]["coordinates"][0], dtype=np.float64)
        x, y = stack.grid.xy(ring[:, 1], ring[:, 0])
        yield near.xy(np.mean(x), np.mean(y)), len(ring), made(feature)


def _from_pack(found: pack.AreaPack, things: np.ndarray, near: Near, properties: dict[str, Any]) -> Iterator[Thing]:
    """A tag's or a filter's things (`things`, by index) from the country pack read for the area."""
    said = {**properties, "class": None, "name": None, "source": t.PACK}
    for i in things.tolist():
        where = found.points_of(i)[:, ::-1]
        kind = int(found.kind[i])
        if kind == 0:
            yield near.lonlat(where), 1, _point(where[0], said)
        elif kind == 1:
            line = _simplify(where, SIMPLIFY_M / 111_000, False)
            yield near.lonlat(where), len(line), _line(line, said)
        else:
            ring = _simplify(where, SIMPLIFY_M / 111_000, True)
            if len(ring) >= 3:
                yield near.lonlat(where), len(ring) + 1, _polygon([ring], said)


def _collect(things: Iterator[Thing]) -> tuple[list[dict[str, Any]], int, int]:
    """The nearest things first, up to the caps: (features, how many there are, how many meet the view).
    Only the `FEATURES_MAX` nearest are held while reading, and only those shown are made; a thing out of
    the view is counted, never held."""
    nearest: list[tuple[float, int, int, Callable[[], dict[str, Any]]]] = []  # a max-heap on the distance
    count = 0
    in_view = 0
    for distance, size, make in things:
        count += 1
        if distance == math.inf:
            continue
        in_view += 1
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
    return shown, count, in_view


def valid_view(view: Sequence[float]) -> bool:
    """Whether a view reads as a box: four finite degrees, south under north, west of east, on the earth."""
    if len(view) != 4 or not all(math.isfinite(v) for v in view):
        return False
    south, west, north, east = view
    return -90.0 <= south < north <= 90.0 and -180.0 <= west < east <= 180.0


def features(prepared_id: str, stack: g.MapStack, *, kind: str | None = None, tag: str | None = None,
             filter_text: str | None = None, query_text: str | None = None,
             view: View | None = None) -> dict[str, Any]:
    """The things of a kind, holding a tag, matching a filter (`filters.py`) or given by an Overpass query
    (`qlrun.py`) over a read area, as a GeoJSON FeatureCollection with `count` (all of them), `truncated`,
    and a `note` when there is nothing to show and why; within the `view` the map shows when one is given,
    `in_view` counting those meeting it. `NotRead` for an area not read; ValueError for a kind, tag, filter
    or query Landmarks does not read, or a view that is no box."""
    from . import qlrun  # it reads this module

    tiles_of = data.area_tiles(prepared_id)
    if tiles_of is None:
        raise t.NotRead(prepared_id)
    if sum(asked is not None for asked in (kind, tag, filter_text, query_text)) != 1:
        raise ValueError("ask for a kind, a tag, a filter or a query")
    if kind is not None and kind not in g.KINDS:
        raise ValueError(f"not a kind Landmarks reads: {kind}")
    if view is not None and not valid_view(view):
        raise ValueError("a view is south, west, north, east in degrees, south of north and west of east")
    near = Near(tiles_of.grid, view)
    if tag is not None and not t.valid(tag):
        raise ValueError("a tag is written key=value, or key=* for any value")
    filtered = filters.parse(filters.typed(filter_text)) if filter_text is not None else None
    if filtered is not None and filtered.tag is not None:
        tag, filtered = filtered.tag, None  # a filter that is one tag is read as the tag
    script = qlrun.parse_for(prepared_id, query_text) if query_text is not None else None  # QLError: ValueError
    plan, why = filters.tile_plan(filtered) if filtered is not None else (None, "")
    asked = (f"kind:{kind}" if kind is not None else f"tag:{tag}" if tag is not None
             else f"filter:{filtered.text}" if filtered is not None else f"query:{query_text}")
    # a tag or a filter only a country pack holds answers by the reading of the packs, and not at all
    # while unread; a query reads a pack whenever one is read
    entry = t.get(tag) if tag is not None else None
    from_pack = (tag is not None and entry is None) or (filtered is not None and plan is None) or script is not None
    state = pack.area_state(prepared_id, retry=True) if from_pack else None
    found = pack.area_pack(prepared_id) if state is not None and state["state"] == "ready" else None
    settled = state is None or found is not None or (script is not None and state["state"] != "reading")
    key = (prepared_id, tiles_of.generation, asked, found.key if found is not None else "",
           None if view is None else tuple(round(v, 5) for v in view))
    if settled:
        with _lock:
            kept = _kept.get(key)
            if kept is not None:
                _kept.move_to_end(key)
                return kept
    note = ""
    queried: str | None = None  # where a query's things were read from
    heights = False  # read from the building footprints (`filters.footprints`)
    things: Iterator[Thing] = iter(())
    if kind is not None:
        properties: dict[str, Any] = {"kind": kind, "tag": None, "class": None, "name": None}
        parts: list[Iterator[Thing]] = []
        if kind in _KIND_LINES:
            parts.append(_from_tiles(tiles_of, near, _KIND_LINES[kind], "line", {**properties, "source": TILES}))
            parts.append(_from_detected(stack, near, kind, properties))
        if kind in _CELL_KINDS:
            parts.append(_from_cells(stack, near, kind, properties))
        if kind in g.POINT_KINDS or kind == "buildings":
            parts.append(_from_stack(stack, near, kind, properties))
        things = (thing for part in parts for thing in part)
    elif filtered is not None:
        properties = {"kind": None, "tag": None, "filter": filtered.text}
        if plan is not None:
            parts = [_from_base(tiles_of, near, group.entry.read, group.geometry, {**properties}, group.where_base)
                     if group.overture else
                     _from_tiles(tiles_of, near, group.entry.read, group.geometry, {**properties, "source": TILES},
                                 group.where)
                     for group in plan.groups if group.entry.read is not None]
            things = (thing for part in parts for thing in part)
        elif found is not None:
            things = _from_pack(found, filters.select(found, filtered), near, properties)
        elif (rule := filters.footprints(filtered)) is not None and stack.footprints:
            things = _from_footprints(stack, near, rule, properties)
            heights = True
        elif state is not None and state["state"] in ("reading", "failed"):
            note = pack.unready(state, "what it holds comes")
        else:
            note = filters.wanting(filtered, why, data.area_of(prepared_id))
    elif script is not None:
        osm = pack.area_osm(prepared_id) if found is not None else None
        given: list[dict[str, Any]] = []
        try:  # one query at a time, as the routes run them
            given, queried, said = qlrun.elements_of(prepared_id, script, state or {"state": "none"}, osm,
                                                     wait_s=qlrun.ONE_WAIT_S)
            note = said if not given or qlrun.CUT_SAY in said else ""
        except (qlrun.Refused, filters.FilterError) as exc:
            note, settled = f"The query could not run here: {exc}", False
        things = _from_query(stack, near, given, {"kind": None, "tag": None, "query": query_text, "source": queried})
    else:
        assert tag is not None
        properties = {"kind": None, "tag": tag}
        if entry is not None and entry.read is not None:
            if entry.read.overture:
                things = _from_base(tiles_of, near, entry.read, entry.geometry, properties)
            else:
                things = _from_tiles(tiles_of, near, entry.read, entry.geometry, {**properties, "source": TILES})
        elif found is not None:
            things = _from_pack(found, found.holding(tag), near, properties)
        elif state is not None and state["state"] in ("reading", "failed"):
            note = pack.unready(state, "what it holds comes")
        else:
            note = pack.wanting(tag, data.area_of(prepared_id))
    shown, count, in_view = _collect(things)
    truncated = len(shown) < in_view or qlrun.CUT_SAY in note  # a query cut at its own caps
    if not count and not note:
        note = "None on the map here."
    result = {"type": "FeatureCollection", "features": shown, "kind": kind, "tag": tag,
              "filter": filtered.text if filtered is not None else None, "query": query_text, "count": count,
              "truncated": truncated, "note": note, **({} if view is None else {"view": list(view), "in_view": in_view}),
              "source": queried if script is not None else filters.FOOTPRINT_SOURCE if heights
              else t.PACK if from_pack else TILES if filtered is not None or tag is not None else None}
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
        _middles_kept.clear()
