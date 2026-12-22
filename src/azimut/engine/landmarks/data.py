"""The map stack for an area: what OpenStreetMap, Overture and ESA WorldCover hold, laid on one grid.

Nothing is read until the analyst presses to load an area's data (`prepare`); `estimate` says first how
much that is, source by source, from the disk alone. Both read what to load off the clues themselves (their
kinds, their tags, and how far the search will look: `score.reach_of`, `pattern.reach_of`), so an area is
read for what its search needs and no more. For an area loaded already, `estimate` says what a new clue
lacks (`lacks`) and what reading it costs; the tiles on the disk are never asked again.

**The grid.** Cells `RES_M` (25 m) wide, over the area and the clues' reach round it (at most
`FAR_MARGIN_M`, `grid.REACH_MAX_M`): the camera may stand at the area's edge and look out. A stack takes 9
bytes a cell for each kind read (a float32 share, a float32 trust, a byte of origin); one that would pass
`STACK_BYTES` is laid coarser, `RES_STEP_M` at a time, up to `RES_MAX_M`. A 20×20 km area read for every
kind and 15 km round is a 50 km square at 25 m, about 290 MB; a 100×100 km one read for roads and rail is
laid at 40 to 45 m. A search refines its survivors on `window`s, laid again from the disk at 25 m or finer.

**Two rings.** Near and mid clues are read in full detail: OpenFreeMap's zoom 14 tiles out to the clues'
reach or `DETAIL_MARGIN_M` (4 km), the nearer. An area that would need more than `MAX_TILES["osm"]` of them
is read at zoom 13, then 12, and what that leaves out is said (`LOST_AT`, `MapStack.dropped`) with its
`known` 0. Past the detail ring, when the clues look farther, the far ring is read at zoom 12, a sixteenth
of the tiles, which keeps the roads (down to the minor ones), rail, rivers, lakes and land cover a far clue
names. Buildings, places of worship and towers are not read there (zoom 12 holds none) and their `known` is
0, so a far minaret scores nothing rather than against.

**The sources.**
- OpenFreeMap's OpenMapTiles (OpenStreetMap): `transportation` (roads by class, rail and transit as rail,
  tunnels left out, paths left out), `waterway` lines and `water` polygons (swimming pools and
  intermittent water left out: a dry wadi is not water in a photo), `building`, `landcover` (wood and
  orchards are trees, farmland and vineyards fields; OpenMapTiles' `landuse` holds neither) and `poi`
  (places of worship). Lines are drawn as wide as the thing (`ROAD_WIDTH_M`), so a road holds a small
  share of a cell. Tiles are kept raw for `TTL_DAYS["osm"]` (OpenFreeMap rebuilds weekly). A tile the
  build lacks (open sea, mostly) says nothing, so nothing there is trusted unless WorldCover reads it.
  OpenStreetMap's building outlines are kept over the whole detail ring, Overture's in its stead where read.
- Overture's buildings, only for a buildings clue, over the area and `OVERTURE_MARGIN_M` (1 km) round it:
  a zoom 14 tile weighs up to a few MB. They give the footprints (each with its height, starting level and
  floors, `MapStack.footprint_height_m` and beside it) and fill the buildings OpenStreetMap lacks. They are
  kept packed in this cache, under its budget rather than the buildings' one, so the buildings' sweep never
  takes an area's tiles; a tile Horizon read already is taken from its file (with no floors).
- Overture's base theme `infrastructure`, which it holds at zoom 13 only, over the detail ring, for a
  worship or tower clue or a tag it holds: power,
  communication, mobile phone and water towers, watchtowers, observation, cooling, defensive and radar
  towers are towers; minarets and bell towers are worship. Its other landmarks (silos, substations, wind
  turbines) and lines (power lines, walls, pipelines) are kept by class beside them, for the tags a clue may
  ask (`tags.py`). A city tile can weigh 17 MB of lamp posts and benches, so one past `BASE_TILE_MAX` is
  left out and said.
- ESA WorldCover 2021 v200, 10 m, over the whole grid: trees (and mangroves), cropland as field, built-up
  land for `coverage`, permanent water. Its COGs are deflated, unpredicted bytes, which `cog.py` reads;
  each 1,024 px block is kept for good (the dataset is frozen), a file the bucket lacks (open sea) as such.
- Roads seen from space (`mlroads.py`), for a road clue: Meta's ML roads, unless the analyst switched them
  off (`landmarks_meta_roads`), at zoom 14 over the detail ring
  (each raw tile kept `TTL_DAYS["meta"]`), and Microsoft's road detections for a country converted on the
  disk. Once every tile is in, they are read against OpenStreetMap's centrelines (`conflate.py`), and what
  the map lacks is drawn under it on the road layer, `known` left alone (`MapStack.detected`, `mapped`).

A source that cannot be read goes in `missing` and the search runs without it; `GIVE_UP_AFTER` failures in
a row stop asking it, and a tile that does not decode is one tile missing. Tiles are read `PARALLEL` at a
time, nearest the area's middle first, and laid one at a time. One area is built at a time, and the last
`STACKS_KEPT` stacks stay in memory. A reading that fails (out of memory, most likely) says why in
`status`, and the next `prepare` of the area starts afresh.

Everything is kept under `cache/landmarks/`, held under `CACHE_BUDGET` by `sweep` at startup, the oldest
first. A kept file that does not read is dropped and asked for again.
"""

from __future__ import annotations

import gzip
import json
import logging
import math
import os
import threading
import time
import uuid
import zipfile
import zlib
from collections import Counter, OrderedDict, deque
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import cv2
import httpx
import numpy as np

from ... import config
from .. import cog, mvt, peaks, pmtiles, tiles
from ..buildings import model as buildings_model
from ..buildings import osm as osm_buildings
from ..buildings import overture
from ..buildings import service as buildings_service
from . import coverage, mlroads
from . import grid as g

logger = logging.getLogger(__name__)

#: Metres a cell is wide when the area allows; a bigger one is laid coarser, in `RES_STEP_M` steps, up to
#: `RES_MAX_M`, so that its stack holds within `STACK_BYTES`.
RES_M = 25.0
RES_STEP_M = 5.0
RES_MAX_M = 200.0
#: What one stack may take while it is laid: each kind's share, trust and origin (9 bytes a cell) and what
#: laying it holds besides (WorldCover's counts, the read masks, the trust's working layers, the zeros the
#: kinds not read share: `_CELL_BYTES_LAYING`).
STACK_BYTES = 450_000_000
_CELL_BYTES_KIND = 9
_CELL_BYTES_LAYING = 33
#: The road layer as the map drew it, kept beside the one the roads seen from space joined (`MapStack.mapped`).
_CELL_BYTES_MAPPED = 4
#: What the stacks kept in memory may take together, with the one being laid.
KEPT_BYTES = 800_000_000
DETAIL_ZOOM = 14
FAR_ZOOM = 12
BASE_ZOOM = 13
#: Full detail out to here past the area at most: a mid clue reaches 4 km (`grid.BANDS` with its slack).
#: The clues' own reach, when shorter, is the detail ring's.
DETAIL_MARGIN_M = 4_000.0
#: The farthest a clue is looked for, and so the widest margin; the clues' own reach sets it.
FAR_MARGIN_M = g.REACH_MAX_M
#: The least margin, for clues that all stand near.
REACH_MIN_M = 100.0
#: The zooms the detail ring may be read at, finest first: an area that would need more than
#: `MAX_TILES["osm"]` tiles at one is read at the next (`LOST_AT` says what each leaves out).
DETAIL_ZOOMS = (14, 13, 12)
#: Overture's footprints, heavy tiles, over the area and this much round it (or the clues' reach).
OVERTURE_MARGIN_M = 1_000.0
#: The ground a drawn pixel covers at each zoom, metres: each cell is drawn as `supersample` pixels a side,
#: then averaged into its share.
PIXEL_M = {14: 5.0, 13: 6.25, 12: 12.5}
#: The largest window `window` lays, in cells.
WINDOW_CELLS_MAX = 4_000_000


def supersample(zoom: int, res_m: float) -> int:
    """How many pixels a side a cell `res_m` wide is drawn as, from a tile at `zoom`."""
    return max(1, round(res_m / PIXEL_M[zoom]))


#: The pixels a side of a cell at `RES_M`, by zoom.
SUPERSAMPLE = {zoom: supersample(zoom, RES_M) for zoom in PIXEL_M}
#: What the detail ring leaves out when read at a coarser zoom, kind by kind, as the analyst is told: its
#: `known` is 0 there, so a miss never counts against a place.
LOST_AT: dict[int, dict[str, str]] = {
    13: {"worship": "places of worship", "buildings": "small buildings"},
    12: {"worship": "places of worship", "buildings": "buildings", "road": "tracks", "water": "streams"},
}

BASE_ARCHIVE = "https://tiles.overturemaps.org/{release}/base.pmtiles"
BASE_LAYER = "infrastructure"
BASE_TILE_MAX = 4_000_000
TOWER_CLASSES = frozenset({
    "power_tower", "communication_tower", "mobile_phone_tower", "water_tower", "watchtower",
    "observation", "cooling", "defensive", "radar",
})
WORSHIP_CLASSES = frozenset({"minaret", "bell_tower"})
#: What else is kept of the base theme's infrastructure, for the tags a clue may ask (`tags.py`): things a
#: photo shows as one (a polygon kept as its middle), and lines. The rest (lamps, benches, bus stops) is not.
BASE_THINGS = frozenset({
    *TOWER_CLASSES, *WORSHIP_CLASSES, "silo", "storage_tank", "gasometer", "substation", "plant", "generator",
    "helipad", "artwork", "fountain",
})
BASE_LINES = frozenset({
    "power_line", "minor_line", "pipeline", "city_wall", "wall", "fence", "dam", "weir", "breakwater", "pier",
    "cable_car", "gondola", "chair_lift",
})
#: The OpenStreetMap tag (from Overture's `source_tags`) that tells some classes apart: a wind turbine from
#: solar panels.
BASE_SUBS = {"generator": "generator:source", "plant": "plant:source"}

WORLDCOVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/{name}"
WORLDCOVER_DEGREES = 3
WORLDCOVER_PER_DEGREE = 12_000
WORLDCOVER_BLOCK = 1024
# WorldCover's classes, and the row of the counts each adds to (0 is every pixel read)
WORLDCOVER_CLASSES = {10: 1, 95: 1, 40: 2, 50: 3, 80: 4}
_WC_TREES, _WC_FIELD, _WC_BUILT, _WC_WATER = 1, 2, 3, 4

ROAD_WIDTH_M = {
    "motorway": 20.0, "trunk": 16.0, "primary": 12.0, "secondary": 10.0, "tertiary": 8.0,
    "minor": 6.0, "service": 4.0, "track": 4.0, "busway": 6.0, "raceway": 8.0,
}
RAIL_CLASSES = frozenset({"rail", "transit"})
RAIL_WIDTH_M = 5.0
WATERWAY_WIDTH_M = {"river": 20.0, "canal": 12.0, "stream": 4.0, "drain": 3.0, "ditch": 3.0}
TREE_SUBCLASSES = frozenset({"orchard"})
FIELD_SKIPPED = frozenset({"orchard", "plant_nursery"})

#: What a tile is said to weigh before it is read, MB: the middle of a village's and a city's. Overture's
#: is lighter than Horizon's (a city's middle, `overture.TILE_BYTES`): an area's tiles are mostly outside
#: the city, and Taiz's busiest tile weighs 0.7 MB.
TILE_MB = {"osm": 0.2, "osm-far": 0.3, "overture": 1.0, "base": 0.5, "worldcover": 0.15, "meta": 0.01,
           "microsoft": 0.0}
#: The most tiles one area reads from each source.
MAX_TILES = {"osm": 900, "osm-far": 600, "overture": 600, "base": 700, "worldcover": 600, "meta": 900,
             "microsoft": 400}
#: The sources as `estimate` names them, each with what it is read from.
SOURCE_NAMES = {"osm": "openstreetmap", "osm-far": "openstreetmap", "overture": "overture",
                "base": "overture_base", "worldcover": "worldcover", "meta": "meta_roads",
                "microsoft": "microsoft_roads"}
TTL_DAYS = {"osm": 30, "overture": 30, "base": 30, "worldcover": 3650, "meta": mlroads.TTL_DAYS}
#: What Landmarks' tiles may take on disk (`sweep`): the last few big areas, a few hundred MB each.
CACHE_BUDGET = 1 << 30
PARALLEL = 4
# tiles read ahead of the one being laid: bounds what waits in memory
WINDOW = 8
GIVE_UP_AFTER = 3
STACKS_KEPT = 2
RECORDS_KEPT = 16
FOOTPRINT_MIN_M2 = 30.0
MAX_FOOTPRINTS = 300_000
MAX_PARCELS = 100_000
#: The most centreline points the detail tiles keep, all line kinds together (12 bytes each with the arrays).
#: The junction finder peaks near 156 bytes a point (186 MB at 1.19 million), so 2 million holds it near
#: 310 MB beside the stack; a denser detail ring tells its junctions on the cells instead.
MAX_LINE_POINTS = 2_000_000

OSM, OVERTURE, WORLDCOVER_ORIGIN = (g.ORIGINS.index(name) for name in ("OpenStreetMap", "Overture", "ESA WorldCover"))
META_ORIGIN, MICROSOFT_ORIGIN = g.ORIGINS.index(mlroads.META), g.ORIGINS.index(mlroads.MICROSOFT)
CREDITS = {
    "osm": "OpenFreeMap © OpenMapTiles · Data © OpenStreetMap contributors",
    "overture": overture.CREDIT,
    "worldcover": "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
                  "processed by ESA WorldCover consortium",
    "meta": mlroads.CREDITS[mlroads.META],
    "microsoft": mlroads.CREDITS[mlroads.MICROSOFT],
}
LABELS = {"osm": "OpenStreetMap", "osm-far": "OpenStreetMap", "overture": "Overture buildings",
          "base": "Overture towers and minarets", "worldcover": "ESA WorldCover",
          "meta": "Meta's roads seen from space", "microsoft": "Microsoft's roads seen from space"}
# the order sources are read in, at the same distance
SOURCES = ("osm", "overture", "base", "worldcover", "osm-far", "meta", "microsoft")
_SHIFT = 3  # cv2 draws in eighths of a pixel
_FIX = 1 << _SHIFT

Key = tuple[int, int, int]
Box = tuple[float, float, float, float]  # south, west, north, east


class _Cancelled(Exception):
    pass


class _TooDense(Exception):
    """A base tile heavier than `BASE_TILE_MAX`."""


class _Absent(Exception):
    """A WorldCover file the bucket does not hold."""


class _NotKept(Exception):
    """A tile a reading from the disk alone (`window`) finds missing: it is said, never fetched."""


# -- what an area needs ------------------------------------------------------------------------


@dataclass(frozen=True)
class _Job:
    source: str
    key: tuple[Any, ...]  # (z, x, y), or a WorldCover block's (file name, row, column)
    distance: float  # metres from the area's middle


@dataclass
class _Plan:
    area: tuple[tuple[float, float], ...]
    kinds: tuple[str, ...]
    grid: g.Grid
    detail_box: Box
    jobs: list[_Job]
    overture_keys: frozenset[Key]
    reason: str | None = None
    tiles: int = 0
    reach_m: float = FAR_MARGIN_M
    detail_m: float = DETAIL_MARGIN_M
    detail_zoom: int = DETAIL_ZOOM
    sources: frozenset[str] = frozenset()
    tags: tuple[str, ...] = ()
    #: A source the area is read without, whole or in part, as the analyst is told (`_Build.missing`).
    unread: tuple[str, ...] = ()

    @property
    def lost(self) -> dict[str, str]:
        """What the detail ring leaves out of the kinds read, at the zoom it is read at."""
        gone = LOST_AT.get(self.detail_zoom, {})
        overture = bool(self.overture_keys)
        return {kind: words for kind, words in gone.items()
                if kind in self.kinds and not (kind == "buildings" and overture)}

    @property
    def nbytes(self) -> int:
        """What the stack takes once laid."""
        mapped = _CELL_BYTES_MAPPED if "road" in self.kinds else 0
        return self.grid.width * self.grid.height * (_CELL_BYTES_KIND * (len(self.kinds) + 1) + mapped)


def _kinds(kinds: Sequence[str]) -> tuple[str, ...]:
    asked = set(kinds) or set(g.KINDS)
    unknown = asked - set(g.KINDS)
    if unknown:
        raise ValueError(f"not a kind Landmarks reads: {', '.join(sorted(unknown))}")
    return tuple(kind for kind in g.KINDS if kind in asked)


def _area(area: Sequence[Sequence[float]]) -> tuple[tuple[float, float], ...]:
    points = tuple((float(p[0]), float(p[1])) for p in area)
    if len(points) < 3:
        raise ValueError("an area needs three corners or more")
    for lat, lon in points:
        if not (math.isfinite(lat) and math.isfinite(lon)) or not -85.0 <= lat <= 85.0 or not -180.0 <= lon <= 180.0:
            raise ValueError("an area's corner is off the map")
    return points


def _tag_needs(tag: str) -> str | None:
    """What a tag (or an Overpass filter, or a query) a clue names needs past the tiles every area reads:
    Overture's base theme ("base"), an OpenStreetMap country pack ("pack"), or nothing (None)."""
    from . import filters, qlrun  # both read this module
    from . import tags as tag_catalogue

    if qlrun.is_query(tag):
        return qlrun.needs(tag)
    entry = tag_catalogue.get(tag)
    if entry is not None and entry.read is not None:
        return "base" if entry.read.overture else None
    if filters.is_filter(tag):
        found = filters.parse(tag)
        plan, _why = filters.tile_plan(found)
        if plan is not None:
            return "base" if any(group.overture for group in plan.groups) else None
        if filters.footprints(found) is not None:
            return None  # the building footprints' heights, read with the buildings
    return "pack"


def _sources(kinds: tuple[str, ...], tags: Sequence[str] = ()) -> frozenset[str]:
    """OpenStreetMap and WorldCover always (cheap, and the coverage reads them); Overture's buildings, the
    heaviest tiles, only for a buildings clue; its base theme for worship, towers or a tag it holds."""
    asked = set(kinds)
    sources = {"osm", "osm-far", "worldcover"}
    if "road" in asked:
        # the roads detectors saw from space, where OpenStreetMap lacks them (`mlroads.py`)
        if config.load_settings().get("landmarks_meta_roads", True):
            sources.add("meta")
        if mlroads.microsoft_packs():
            sources.add("microsoft")
    if "buildings" in asked:
        sources.add("overture")
    if asked & {"worship", "tower"} or any(_tag_needs(tag) == "base" for tag in tags):
        sources.add("base")
    return frozenset(sources)


def _reach(reach_m: float | None) -> float:
    """The margin the clues ask, metres: their farthest reach, held to what a clue may ask."""
    if reach_m is None:
        return FAR_MARGIN_M
    if not math.isfinite(reach_m):
        raise ValueError("a reach must be a number of metres")
    return min(max(float(reach_m), REACH_MIN_M), FAR_MARGIN_M)


def _res(area: tuple[tuple[float, float], ...], kinds: tuple[str, ...], margin: float) -> float | None:
    """The finest cell, in `RES_STEP_M` steps from `RES_M`, whose stack holds within `STACK_BYTES`;
    None past `RES_MAX_M`."""
    probe = g.Grid.around(area, RES_M, margin)
    ground = probe.width * probe.height * RES_M**2
    per_cell = _CELL_BYTES_KIND * len(kinds) + _CELL_BYTES_LAYING + (_CELL_BYTES_MAPPED if "road" in kinds else 0)
    res = max(RES_M, math.ceil(math.sqrt(ground * per_cell / STACK_BYTES) / RES_STEP_M) * RES_STEP_M)
    while res <= RES_MAX_M:
        grid = g.Grid.around(area, res, margin)
        if grid.width * grid.height * per_cell <= STACK_BYTES:
            return res
        res += RES_STEP_M
    return None


def _widen(grid: g.Grid, area: tuple[tuple[float, float], ...], metres: float) -> Box:
    """The area's box widened by `metres`, in degrees."""
    x, y = grid.xy(np.array([p[0] for p in area]), np.array([p[1] for p in area]))
    south, west = grid.latlon(np.array(float(x.min()) - metres), np.array(float(y.min()) - metres))
    north, east = grid.latlon(np.array(float(x.max()) + metres), np.array(float(y.max()) + metres))
    return float(south), float(west), float(north), float(east)


def _tile_range(box: Box, z: int) -> tuple[int, int, int, int]:
    south, west, north, east = box
    n = 1 << z
    x0, y0 = tiles.project(north, west, z)
    x1, y1 = tiles.project(south, east, z)

    def clamp(value: float) -> int:
        return min(max(math.floor(value), 0), n - 1)

    return clamp(x0), clamp(x1), clamp(y0), clamp(y1)


def _count(box: Box, z: int) -> int:
    x0, x1, y0, y1 = _tile_range(box, z)
    return (x1 - x0 + 1) * (y1 - y0 + 1)


def _keys(box: Box, z: int) -> list[Key]:
    x0, x1, y0, y1 = _tile_range(box, z)
    return [(z, x, y) for x in range(x0, x1 + 1) for y in range(y0, y1 + 1)]


def _tile_box(key: Key) -> Box:
    west, south, east, north = buildings_model.tile_bounds(*key)
    return south, west, north, east


def _distance(grid: g.Grid, box: Box) -> float:
    """Metres from the grid's middle to the nearest point of a box."""
    south, west, north, east = box
    lat = min(max(grid.lat0, south), north)
    lon = min(max(grid.lon0, west), east)
    x, y = grid.xy(np.array(lat), np.array(lon))
    return float(math.hypot(float(x), float(y)))


def _inside(inner: Box, outer: Box) -> bool:
    return outer[0] <= inner[0] and outer[1] <= inner[1] and inner[2] <= outer[2] and inner[3] <= outer[3]


def worldcover_name(lat_sw: int, lon_sw: int) -> str:
    """The WorldCover file whose south-west corner is at (lat_sw, lon_sw), each a multiple of 3."""
    ns = "N" if lat_sw >= 0 else "S"
    ew = "E" if lon_sw >= 0 else "W"
    return f"ESA_WorldCover_10m_2021_v200_{ns}{abs(lat_sw):02d}{ew}{abs(lon_sw):03d}_Map.tif"


def _corner(name: str) -> tuple[int, int]:
    """(lat, lon) of a WorldCover file's south-west corner, from its name."""
    code = name.split("_")[5]
    lat = int(code[1:3]) * (1 if code[0] == "N" else -1)
    lon = int(code[4:7]) * (1 if code[3] == "E" else -1)
    return lat, lon


def _worldcover_blocks(box: Box) -> list[tuple[str, int, int, Box]]:
    """The 1,024-pixel blocks of WorldCover's files over a box: (file, row, column, block's box)."""
    south, west, north, east = box
    side = WORLDCOVER_DEGREES
    per = WORLDCOVER_PER_DEGREE
    size = side * per
    count = -(-size // WORLDCOVER_BLOCK)
    found = []
    for lat_sw in range(math.floor(south / side) * side, math.floor(north / side) * side + 1, side):
        for lon_sw in range(math.floor(west / side) * side, math.floor(east / side) * side + 1, side):
            top = lat_sw + side
            r_top = (top - min(north, top)) * per
            r_bottom = (top - max(south, lat_sw)) * per
            c_left = (max(west, lon_sw) - lon_sw) * per
            c_right = (min(east, lon_sw + side) - lon_sw) * per
            if r_bottom <= r_top or c_right <= c_left:
                continue
            name = worldcover_name(lat_sw, lon_sw)
            for row in range(math.floor(r_top / WORLDCOVER_BLOCK), min(math.ceil(r_bottom / WORLDCOVER_BLOCK), count)):
                for column in range(math.floor(c_left / WORLDCOVER_BLOCK), min(math.ceil(c_right / WORLDCOVER_BLOCK), count)):
                    block = (
                        top - min((row + 1) * WORLDCOVER_BLOCK, size) / per, lon_sw + column * WORLDCOVER_BLOCK / per,
                        top - row * WORLDCOVER_BLOCK / per, lon_sw + min((column + 1) * WORLDCOVER_BLOCK, size) / per,
                    )
                    found.append((name, row, column, block))
    return found


def _plan(area: Sequence[Sequence[float]], kinds: Sequence[str], reach_m: float | None = None,
          tags: Sequence[str] = ()) -> _Plan:
    """What an area needs from each source, nearest first; `reason` says when it is too big. No network.

    The margin is the clues' farthest reach (`reach_m`, the widest by default), the detail ring the
    nearer of it and `DETAIL_MARGIN_M`, read at the finest zoom whose tiles stay under `MAX_TILES`; the
    zoom 12 ring past it is read only when the clues reach past it.
    """
    points = _area(area)
    asked = _kinds(kinds)
    reach = _reach(reach_m)
    detail_m = min(DETAIL_MARGIN_M, reach)
    res = _res(points, asked, reach)
    grid = g.Grid.around(points, res or RES_MAX_M, reach)
    detail_box = _widen(grid, points, detail_m)
    sources = _sources(asked, tags)
    plan = _Plan(points, asked, grid, detail_box, [], frozenset(), reach_m=reach, detail_m=detail_m,
                 sources=sources, tags=tuple(dict.fromkeys(tags)))
    if res is None:
        plan.reason = "This area is too big for these clues: draw a smaller one, or ask fewer kinds of things."
        return plan
    zoom = next((z for z in DETAIL_ZOOMS if _count(detail_box, z) <= MAX_TILES["osm"]), None)
    if zoom is None:
        plan.reason = (f"This area needs {_count(detail_box, DETAIL_ZOOMS[-1])} tiles of OpenStreetMap, more "
                       f"than {MAX_TILES['osm']}: draw a smaller one.")
        return plan
    plan.detail_zoom = zoom
    far_box = grid.bounds()
    overture_box = _widen(grid, points, min(OVERTURE_MARGIN_M, reach))
    boxes = {"osm": (detail_box, zoom), "osm-far": (far_box, FAR_ZOOM),
             "overture": (overture_box, DETAIL_ZOOM), "base": (detail_box, BASE_ZOOM)}
    if reach <= detail_m or zoom == FAR_ZOOM:
        del boxes["osm-far"]  # the clues look no farther than the detail ring, or it is read at zoom 12
    if "meta" in sources and _count(detail_box, mlroads.ZOOM) <= MAX_TILES["meta"]:
        boxes["meta"] = (detail_box, mlroads.ZOOM)
    elif "meta" in sources:
        plan.unread += (f"{LABELS['meta']} (the area is too big for them)",)
    counts = {source: _count(*boxes[source]) for source in boxes if source in sources}
    blocks = _worldcover_blocks(far_box)
    counts["worldcover"] = len(blocks)
    detected = mlroads.microsoft_keys(detail_box) if "microsoft" in sources else []
    if len(detected) > MAX_TILES["microsoft"]:
        detected = detected[:MAX_TILES["microsoft"]]
        plan.unread += (f"{LABELS['microsoft']} (part of the area)",)
    plan.tiles = sum(counts.values())
    for source, count in counts.items():
        if count > MAX_TILES[source]:
            plan.reason = (f"This area needs {count} tiles of {LABELS[source]}, more than "
                           f"{MAX_TILES[source]}: draw a smaller one, or ask fewer kinds of things.")
            return plan
    # the detail ring's own tiles, so the far ring leaves them out
    detail_keys = _keys(detail_box, zoom)
    union = _tile_box(detail_keys[0])
    for key in detail_keys:
        box = _tile_box(key)
        union = (min(union[0], box[0]), min(union[1], box[1]), max(union[2], box[2]), max(union[3], box[3]))
    plan.detail_box = union
    jobs = []
    for source, (box, z) in boxes.items():
        if source not in sources:
            continue
        for key in _keys(box, z):
            if source == "osm-far" and _inside(_tile_box(key), union):
                continue
            jobs.append(_Job(source, key, _distance(grid, _tile_box(key))))
    for name, row, column, block in blocks:
        jobs.append(_Job("worldcover", (name, row, column), _distance(grid, block)))
    for key in detected:
        jobs.append(_Job("microsoft", key, _distance(grid, _tile_box(key))))
    jobs.sort(key=lambda job: (job.distance, SOURCES.index(job.source)))
    plan.jobs = jobs
    plan.tiles = len(jobs)
    if "overture" in sources:
        plan.overture_keys = frozenset(_keys(overture_box, DETAIL_ZOOM))
    return plan


def _job_box(job: _Job) -> Box:
    if job.source != "worldcover":
        return _tile_box(job.key)
    name, row, column = job.key
    lat_sw, lon_sw = _corner(name)
    per, size, top = WORLDCOVER_PER_DEGREE, WORLDCOVER_DEGREES * WORLDCOVER_PER_DEGREE, lat_sw + WORLDCOVER_DEGREES
    return (top - min((row + 1) * WORLDCOVER_BLOCK, size) / per, lon_sw + column * WORLDCOVER_BLOCK / per,
            top - row * WORLDCOVER_BLOCK / per, lon_sw + min((column + 1) * WORLDCOVER_BLOCK, size) / per)


def _meets(a: Box, b: Box) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


# -- the disk --------------------------------------------------------------------------------


def cache_dir() -> Path:
    return config.internal_dir() / "cache" / "landmarks"


def _osm_path(key: Key) -> Path:
    z, x, y = key
    return cache_dir() / "openfreemap" / str(z) / str(x) / f"{y}.pbf.gz"


def _overture_path(key: Key) -> Path:
    z, x, y = key
    return cache_dir() / "overture" / str(z) / str(x) / f"{y}.npz"


def _base_path(key: Key) -> Path:
    """A base tile's infrastructure, as kept: its class and place, and its lines (the folder before held
    towers and minarets alone, and is swept like any old file)."""
    z, x, y = key
    return cache_dir() / "overture-infrastructure" / str(z) / str(x) / f"{y}.json.gz"


def _meta_path(key: Key) -> Path:
    z, x, y = key
    return cache_dir() / "mlroads" / str(z) / str(x) / f"{y}.pbf.gz"


def _block_path(name: str, row: int, column: int) -> Path:
    return cache_dir() / "worldcover" / name.removesuffix(".tif") / f"{row}_{column}.npz"


def _absent_path(name: str) -> Path:
    return cache_dir() / "worldcover" / f"{name.removesuffix('.tif')}.absent"


def _fresh(path: Path, days: float) -> bool:
    try:
        return time.time() - path.stat().st_mtime <= days * 86400
    except OSError:
        return False


def _write(path: Path, data: bytes) -> None:
    """Written aside then moved in, so a reader never sees half of it (and Windows can rename over it)."""
    part = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.part")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(data)
        os.replace(part, path)
    except OSError:
        logger.info("landmarks: could not keep %s", path)
    finally:
        part.unlink(missing_ok=True)


def _keep_npz(path: Path, **arrays: np.ndarray) -> None:
    part = path.with_name(f"{path.stem}.{os.getpid()}.{threading.get_ident()}.part.npz")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(part, **arrays)  # type: ignore[arg-type]  # numpy types the keywords as allow_pickle
        os.replace(part, path)
    except OSError:
        logger.info("landmarks: could not keep %s", path)
    finally:
        part.unlink(missing_ok=True)


# what a kept file that does not read raises: a short or corrupt gzip, zip or JSON
_UNREADABLE = (OSError, EOFError, ValueError, KeyError, zlib.error, zipfile.BadZipFile)


def _drop(path: Path) -> None:
    """A kept file that does not read is dropped, so the next load asks for it again."""
    logger.info("landmarks: dropping %s, which does not read", path)
    try:
        path.unlink()
    except OSError:
        pass


def _horizon_overture(key: Key) -> Path:
    return buildings_service._tile_path(buildings_service.OVERTURE, key)


def _cached(job: _Job) -> bool:
    if job.source in ("osm", "osm-far"):
        return _fresh(_osm_path(job.key), TTL_DAYS["osm"])
    if job.source == "overture":
        return _fresh(_overture_path(job.key), TTL_DAYS["overture"]) or _fresh(
            _horizon_overture(job.key), buildings_service.TTL_DAYS[buildings_service.OVERTURE])
    if job.source == "base":
        return _fresh(_base_path(job.key), TTL_DAYS["base"])
    if job.source == "meta":
        return _fresh(_meta_path(job.key), TTL_DAYS["meta"])
    if job.source == "microsoft":
        return True  # a country converted on the disk, never fetched
    name, row, column = job.key
    return _absent_path(name).exists() or _fresh(_block_path(name, row, column), TTL_DAYS["worldcover"])


def sweep(budget: int | None = None) -> int:
    """Hold Landmarks' tiles under `CACHE_BUDGET`, down to 80% of it, the oldest written first, as the
    buildings' cache is held. Run at startup, off its path. Returns the bytes freed; never raises: a file
    another process holds is left for next time."""
    budget = CACHE_BUDGET if budget is None else budget
    root = cache_dir()
    files: list[tuple[float, int, Path]] = []
    for folder, _subfolders, names in os.walk(root):
        for name in names:
            path = Path(folder) / name
            try:
                stat = path.stat()
            except OSError:
                continue
            if ".part" in name and stat.st_mtime < time.time() - 3600:
                # a part file a crashed process left behind
                try:
                    path.unlink()
                except OSError:
                    pass
                continue
            files.append((stat.st_mtime, stat.st_size, path))
    total = sum(size for _, size, _ in files)
    freed = 0
    for _stamp, size, path in sorted(files):
        if total <= budget * 0.8:
            break
        try:
            path.unlink()
        except OSError:
            continue
        total -= size
        freed += size
    return freed


# -- reading each source ---------------------------------------------------------------------


class _Reading:
    """What one build shares with the threads reading its tiles: the bytes read, WorldCover's files, and
    whether it reads the disk alone (`window`): then a tile not kept raises `_NotKept`, never fetched."""

    def __init__(self, counted: Any, disk_only: bool = False) -> None:
        self.counted = counted
        self.disk_only = disk_only
        self.lock = threading.Lock()
        self.files: dict[str, cog.GeoTiff | None] = {}
        self.file_locks: dict[str, threading.Lock] = {}

    def count(self, size: int) -> None:
        self.counted(size)


def _read_openfreemap(key: Key, reading: _Reading) -> bytes | None:
    """One OpenFreeMap tile, raw; None when the build has no such tile."""
    path = _osm_path(key)
    if _fresh(path, TTL_DAYS["osm"]):
        try:
            kept = path.read_bytes()
            return gzip.decompress(kept) if kept else None
        except _UNREADABLE:
            _drop(path)
    if reading.disk_only:
        raise _NotKept()
    body, _template = peaks.fetch_vector_tile(*key)
    reading.count(len(body or b""))
    _write(path, gzip.compress(body, 6) if body else b"")
    return body


def _read_meta(key: Key, reading: _Reading) -> tuple[list[tuple[np.ndarray, bool]], bool]:
    """Meta's roads in one tile and whether it held more (`mlroads.meta_roads`), its raw tile from the disk
    or the archive; a tile the archive lacks is kept empty."""
    path = _meta_path(key)
    if _fresh(path, TTL_DAYS["meta"]):
        try:
            kept = path.read_bytes()
            return mlroads.meta_roads(gzip.decompress(kept), key) if kept else ([], False)
        except _UNREADABLE:
            _drop(path)
    if reading.disk_only:
        raise _NotKept()
    body = mlroads.fetch_meta(*key)
    reading.count(len(body or b""))
    _write(path, gzip.compress(body, 6) if body else b"")
    return mlroads.meta_roads(body, key) if body else ([], False)


#: A footprint as read: its rings of (lon, lat), its height, the level it starts at and its floors (NaN where
#: the source does not say).
Footprint = tuple[tuple[tuple[tuple[float, float], ...], ...], float, float, float]
#: Overture's footprints in one tile, packed: (lon, lat) points, each ring's size, each building's rings, and
#: each building's (height, starting level, floors), float32.
Packed = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]
_NAN = float("nan")


def _or_nan(value: float | None) -> float:
    return _NAN if value is None else float(value)


def _pack(rows: list[Footprint]) -> Packed:
    rings = [ring for row in rows for ring in row[0]]
    points = np.array([point for ring in rings for point in ring], dtype=np.float64).reshape(-1, 2)
    sizes = np.array([len(ring) for ring in rings], dtype=np.int32)
    per = np.array([len(row[0]) for row in rows], dtype=np.int32)
    tall = np.array([row[1:] for row in rows], dtype=np.float32).reshape(-1, 3)
    return points, sizes, per, tall


def _rows_of(found: list[buildings_model.Building]) -> list[Footprint]:
    """Buildings as Horizon keeps them: their height and starting level, no floors."""
    return [(b.rings, _or_nan(b.height), _NAN if b.height is None else b.min_height, _NAN) for b in found]


def _overture_fetch(z: int, x: int, y: int) -> list[Footprint]:
    """Overture's footprints in one zoom 14 tile, each clipped to it, with the height, starting level and
    floors its properties give. `buildings/overture.py` reads the same archive for Horizon, without floors."""
    try:
        body = overture._open().tile(z, x, y)
    except pmtiles.PMTilesUnavailable as exc:
        overture._forget_release()  # a release taken down: the next read looks the newest one up again
        raise buildings_model.BuildingsUnavailable(f"Overture's buildings could not be read just now ({exc})") from exc
    if body is None:
        return []
    rows: list[Footprint] = []
    for rings, properties in mvt.read_polygons(body, overture.LAYER):
        if properties.get("is_underground") in (True, 1):
            continue
        clipped = osm_buildings.clip_rings(rings)
        if not clipped:
            continue
        height = buildings_model.clean_height(properties.get("height"))
        low = buildings_model.clean_height(properties.get("min_height"))
        rows.append((
            tuple(osm_buildings.to_lonlat(ring, x, y, z) for ring in clipped), _or_nan(height),
            _NAN if height is None else (low if low is not None and low < height else 0.0),
            _or_nan(buildings_model.clean_height(properties.get("num_floors"))),
        ))
    return rows


def _load_packed(path: Path) -> Packed | None:
    """A kept tile of footprints; None (and the file dropped) when it does not read."""
    try:
        with np.load(path) as kept:
            points, sizes, per, tall = (np.asarray(kept[name]) for name in ("p", "r", "b", "t"))
        if points.ndim != 2 or points.shape[1] != 2 or sizes.sum() != len(points) or per.sum() != len(sizes) \
                or tall.shape != (len(per), 3):
            raise ValueError("a footprint tile that does not add up")
    except _UNREADABLE:
        _drop(path)
        return None
    return points.astype(np.float64), sizes.astype(np.int32), per.astype(np.int32), tall.astype(np.float32)


def _read_overture(key: Key, reading: _Reading) -> Packed:
    """Overture's footprints in one tile, kept in Landmarks' own cache so the buildings' budget never
    sweeps an area's tiles away. A tile Horizon read is taken from its file, never through its memory."""
    path = _overture_path(key)
    if _fresh(path, TTL_DAYS["overture"]):
        kept = _load_packed(path)
        if kept is not None:
            return kept
    horizon = _horizon_overture(key)
    if _fresh(horizon, buildings_service.TTL_DAYS[buildings_service.OVERTURE]):
        try:
            rows = json.loads(gzip.decompress(horizon.read_bytes()))
        except _UNREADABLE:
            rows = None
        found = buildings_model.from_rows(rows.get("rows") if isinstance(rows, dict) else None)
        if found is not None:
            packed = _pack(_rows_of(found))
            if not reading.disk_only:
                _keep_npz(path, p=packed[0], r=packed[1], b=packed[2], t=packed[3])
            return packed
    if reading.disk_only:
        raise _NotKept()
    packed = _pack(_overture_fetch(*key))
    _keep_npz(path, p=packed[0], r=packed[1], b=packed[2], t=packed[3])
    try:
        reading.count(path.stat().st_size)
    except OSError:
        pass
    return packed


_base_lock = threading.Lock()
_base_archive: pmtiles.Archive | None = None
_base_at = 0.0


def _capped_read(url: str, offset: int, length: int) -> bytes:
    if length > BASE_TILE_MAX:
        raise _TooDense()
    return pmtiles._http_read(url, offset, length)


def _base_fetch(z: int, x: int, y: int) -> bytes | None:
    """One tile of Overture's base theme, None when it has none; `_TooDense` past `BASE_TILE_MAX`."""
    global _base_archive, _base_at
    with _base_lock:
        if _base_archive is None or time.monotonic() - _base_at > overture.RELEASE_DAYS * 86400:
            _base_archive = pmtiles.Archive(BASE_ARCHIVE.format(release=overture.latest_release()), read=_capped_read)
            _base_at = time.monotonic()
        archive = _base_archive
    try:
        return archive.tile(z, x, y)
    except pmtiles.PMTilesUnavailable:
        # a release taken down: the next read looks the newest one up again
        with _base_lock:
            _base_archive = None
        raise


def base_kind(kind: object) -> str | None:
    """The kind a base theme's class is read as, None for none of them."""
    if kind in WORSHIP_CLASSES:
        return "worship"
    if kind in TOWER_CLASSES:
        return "tower"
    return None


def _sub(properties: dict[str, mvt.Value]) -> str:
    """The value of the one OpenStreetMap tag that tells a class apart (`BASE_SUBS`), "" for none."""
    key = BASE_SUBS.get(str(properties.get("class")))
    raw = properties.get("source_tags")
    if key is None or not isinstance(raw, str):
        return ""
    try:
        said = json.loads(raw).get(key)
    except (ValueError, AttributeError):
        return ""
    return said[:40] if isinstance(said, str) else ""


#: A base tile as kept: `points` [class, sub, lat, lon] inside it, `lines` [class, sub, [[lat, lon], ...]]
#: as far past its edge as they run.
Infrastructure = dict[str, list[list[Any]]]


def _base_things(body: bytes, key: Key) -> Infrastructure:
    """The infrastructure of one base tile Landmarks keeps (`BASE_THINGS`, `BASE_LINES`)."""
    z, x, y = key

    def degrees(fx: float, fy: float) -> list[float]:
        lat, lon = tiles.unproject(x + fx, y + fy, z)
        return [round(lat, 7), round(lon, 7)]

    spots = [(fx, fy, properties) for fx, fy, properties in mvt.read_points(body, BASE_LAYER)]
    for rings, properties in mvt.read_polygons(body, BASE_LAYER):
        ring = rings[0]
        spots.append((sum(p[0] for p in ring) / len(ring), sum(p[1] for p in ring) / len(ring), properties))
    points = [[str(properties["class"]), _sub(properties), *degrees(fx, fy)]
              for fx, fy, properties in spots
              if properties.get("class") in BASE_THINGS and 0 <= fx < 1 and 0 <= fy < 1]
    lines = [[str(properties["class"]), _sub(properties), [degrees(fx, fy) for fx, fy in part]]
             for part, properties in mvt.read_lines(body, BASE_LAYER) if properties.get("class") in BASE_LINES]
    return {"points": points, "lines": lines}


def _is_infrastructure(kept: Any) -> bool:
    points, lines = kept.get("points"), kept.get("lines")
    return isinstance(points, list) and isinstance(lines, list) and all(
        isinstance(p, list) and len(p) == 4 and isinstance(p[0], str) and isinstance(p[1], str)
        and all(isinstance(v, (int, float)) for v in p[2:]) for p in points
    ) and all(
        isinstance(line, list) and len(line) == 3 and isinstance(line[0], str) and isinstance(line[1], str)
        and isinstance(line[2], list) and all(isinstance(v, list) and len(v) == 2 for v in line[2]) for line in lines
    )


def kept_base(key: Key) -> Infrastructure | None:
    """A base tile's infrastructure from the disk alone (no network); None when it is not kept, too dense
    to have been read, or does not read."""
    path = _base_path(key)
    if not _fresh(path, TTL_DAYS["base"]):
        return None
    try:
        kept = json.loads(gzip.decompress(path.read_bytes()))
    except _UNREADABLE:
        return None
    return kept if isinstance(kept, dict) and not kept.get("dense") and _is_infrastructure(kept) else None


def _read_base(key: Key, reading: _Reading) -> Infrastructure | None:
    """The infrastructure of one base tile; None when the tile is too dense to read."""
    path = _base_path(key)
    if _fresh(path, TTL_DAYS["base"]):
        try:
            kept = json.loads(gzip.decompress(path.read_bytes()))
            if kept.get("dense"):
                return None
            if not _is_infrastructure(kept):
                raise ValueError("a kept tile of infrastructure that is not one")
            return {"points": kept["points"], "lines": kept["lines"]}
        except (*_UNREADABLE, AttributeError, TypeError):
            _drop(path)
    if reading.disk_only:
        raise _NotKept()
    try:
        body = _base_fetch(*key)
    except _TooDense:
        _keep_json(path, {"dense": True})
        return None
    reading.count(len(body or b""))
    found = _base_things(body, key) if body else {"points": [], "lines": []}
    _keep_json(path, found)
    return found


def _keep_json(path: Path, payload: object) -> None:
    try:
        buildings_model.write_json_gz(path, payload)
    except OSError:
        logger.info("landmarks: could not keep %s", path)


_http_lock = threading.Lock()
_http: httpx.Client | None = None


def _range_reader(name: str, reading: _Reading) -> cog.Reader:
    """Bytes of one WorldCover file, over HTTP ranges."""
    url = WORLDCOVER.format(name=name)

    def read(offset: int, length: int) -> bytes:
        global _http
        with _http_lock:
            if _http is None:
                _http = httpx.Client(follow_redirects=True, timeout=tiles.TILE_TIMEOUT,
                                     headers={"User-Agent": tiles.USER_AGENT})
            client = _http
        headers = {"Range": f"bytes={offset}-{offset + length - 1}"}
        for attempt in range(1, tiles.MAX_TILE_TRIES + 1):
            last = attempt == tiles.MAX_TILE_TRIES
            try:
                response = client.get(url, headers=headers)
            except httpx.HTTPError as exc:
                if last:
                    raise OSError(f"ESA WorldCover could not be read just now ({tiles.upstream_failure(exc)})") from exc
                continue
            if response.status_code in tiles.TRANSIENT_STATUSES and not last:
                time.sleep(tiles.RETRY_PAUSE)
                continue
            if response.status_code == 404:
                raise _Absent()
            if response.status_code == 416:
                raise ValueError("a read past the end of the file")
            if response.status_code not in (200, 206):
                raise OSError(f"ESA WorldCover answered {response.status_code}")
            body = response.content if response.status_code == 206 else response.content[offset:offset + length]
            reading.count(len(body))
            return body
        raise AssertionError("unreachable")  # the loop returns or raises on its last turn

    return read


def _worldcover_fetch(name: str, row: int, column: int, reading: _Reading) -> np.ndarray | None:
    """One 1,024-pixel block of a WorldCover file, None when the bucket has no such file."""
    with reading.lock:
        lock = reading.file_locks.setdefault(name, threading.Lock())
    with lock:
        if name not in reading.files:
            try:
                reading.files[name] = cog.GeoTiff(_range_reader(name, reading))
            except _Absent:
                reading.files[name] = None
        tiff = reading.files[name]
    if tiff is None:
        return None
    x0, y0 = column * WORLDCOVER_BLOCK, row * WORLDCOVER_BLOCK
    block = tiff.window(0, x0, y0, min(x0 + WORLDCOVER_BLOCK, tiff.width), min(y0 + WORLDCOVER_BLOCK, tiff.height))
    with tiff._lock:
        tiff._cache.clear()  # each block is read once: its decoded tiles would only fill memory
    return block


def _read_worldcover(key: tuple[Any, ...], reading: _Reading) -> np.ndarray | None:
    name, row, column = key
    if _absent_path(name).exists():
        return None
    path = _block_path(name, row, column)
    if _fresh(path, TTL_DAYS["worldcover"]):
        try:
            with np.load(path) as kept:
                block = np.asarray(kept["c"])
            if block.ndim != 2 or block.dtype != np.uint8:
                raise ValueError("a kept WorldCover block that is not one")
            return block
        except _UNREADABLE:
            _drop(path)
    if reading.disk_only:
        raise _NotKept()
    fetched = _worldcover_fetch(name, row, column, reading)
    if fetched is None:
        _write(_absent_path(name), b"")
        return None
    _keep_npz(path, c=fetched)
    return fetched


@dataclass
class _Got:
    job: _Job
    value: Any = None
    error: str | None = None
    not_kept: bool = False


def _read_job(job: _Job, reading: _Reading) -> _Got:
    """One job's tile, from the disk or the network; a failure is said, never raised."""
    try:
        if job.source in ("osm", "osm-far"):
            return _Got(job, _read_openfreemap(job.key, reading))
        if job.source == "overture":
            return _Got(job, _read_overture(job.key, reading))
        if job.source == "base":
            return _Got(job, _read_base(job.key, reading))
        if job.source == "meta":
            return _Got(job, _read_meta(job.key, reading))
        if job.source == "microsoft":
            return _Got(job, mlroads.read_microsoft(job.key))
        return _Got(job, _read_worldcover(job.key, reading))
    except _NotKept:
        return _Got(job, error="not on the disk", not_kept=True)
    except Exception as exc:  # any failure is the same "not this tile" for the build
        logger.info("landmarks: %s tile %s: %s", job.source, job.key, exc)
        return _Got(job, error=str(exc) or type(exc).__name__)


# -- laying the tiles on the grid --------------------------------------------------------------


class Painter:
    """Lines and outlines in a tile's own fractions, or in degrees, drawn on a grid's cells: each cell
    `supersample` pixels a side on a patch round the tile, then averaged into the share it holds. The stack
    is laid with it, and so is a tag a clue asks for (`tags.py`)."""

    #: cv2 draws the painter's pixels in eighths: what `split` and `on_patch` give are drawn with this shift.
    shift = _SHIFT

    def __init__(self, grid: g.Grid, detail_box: Box) -> None:
        self.grid = grid
        self.detail = self.cells(detail_box)

    def cols_rows(self, lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        return self.grid.cell(*self.grid.xy(lat, lon))

    def cells(self, box: Box) -> tuple[int, int, int, int]:
        """Rows and columns (r0, r1, c0, c1) whose centres lie in a box, clipped to the grid."""
        south, west, north, east = box
        cols, rows = self.cols_rows(np.array([north, south]), np.array([west, east]))
        height, width = self.grid.shape

        def edge(value: float, top: int) -> int:
            return min(max(math.ceil(value - 0.5), 0), top)

        return edge(rows[0], height), edge(rows[1], height), edge(cols[0], width), edge(cols[1], width)

    def patch(self, box: Box) -> tuple[int, int, int, int] | None:
        """The cells a tile touches, one more each way, clipped to the grid; None when off it."""
        south, west, north, east = box
        cols, rows = self.cols_rows(np.array([north, south]), np.array([west, east]))
        height, width = self.grid.shape
        r0, r1 = max(math.floor(rows[0]) - 1, 0), min(math.ceil(rows[1]) + 1, height)
        c0, c1 = max(math.floor(cols[0]) - 1, 0), min(math.ceil(cols[1]) + 1, width)
        return (r0, r1, c0, c1) if r1 > r0 and c1 > c0 else None

    def on_patch(self, lat: np.ndarray, lon: np.ndarray, rect: tuple[int, int, int, int],
                  ss: int) -> tuple[np.ndarray, np.ndarray]:
        """Points as cv2's fixed-point pixels of a patch (N×2 int32), and as metres east and north (N×2)."""
        x, y = self.grid.xy(lat, lon)
        cols, rows = self.grid.cell(x, y)
        r0, _r1, c0, _c1 = rect
        # cv2 puts a pixel's centre on the whole number
        px = np.clip(np.round(((cols - c0) * ss - 0.5) * _FIX), -(1 << 28), 1 << 28)
        py = np.clip(np.round(((rows - r0) * ss - 0.5) * _FIX), -(1 << 28), 1 << 28)
        return np.stack([px, py], axis=1).astype(np.int32), np.stack([x, y], axis=1)

    def split(self, parts: list[list[tuple[float, float]]], key: Key, rect: tuple[int, int, int, int],
               ss: int) -> tuple[list[np.ndarray], list[np.ndarray]]:
        """Many lines or rings at once, in fractions of a tile, to pixels and metres."""
        if not parts:
            return [], []
        flat = np.array([point for part in parts for point in part], dtype=np.float64).reshape(-1, 2)
        z, x, y = key
        n = 1 << z
        lon = (x + flat[:, 0]) / n * 360.0 - 180.0
        lat = np.degrees(np.arctan(np.sinh(np.pi * (1.0 - 2.0 * (y + flat[:, 1]) / n))))
        pixels, metres = self.on_patch(lat, lon, rect, ss)
        cuts = np.cumsum([len(part) for part in parts])[:-1]
        return np.split(pixels, cuts), np.split(metres, cuts)

    def share(self, canvas: np.ndarray, rect: tuple[int, int, int, int], ss: int, far: bool) -> np.ndarray:
        """A drawn patch averaged into each cell's share; a far tile leaves the detail ring's to its own."""
        r0, r1, c0, c1 = rect
        share = canvas.reshape(r1 - r0, ss, c1 - c0, ss).mean(axis=(1, 3), dtype=np.float32) / np.float32(255)
        if far:
            d0, d1, e0, e1 = self.detail
            share[max(d0 - r0, 0):max(d1 - r0, 0), max(e0 - c0, 0):max(e1 - c0, 0)] = 0
        return share

    def fill(self, target: np.ndarray, polygons: list[list[list[tuple[float, float]]]], key: Key,
              rect: tuple[int, int, int, int], ss: int) -> list[np.ndarray]:
        """Each polygon filled on its own (cv2 fills overlapping rings even-odd); the outlines in metres."""
        rings = [ring for polygon in polygons for ring in polygon]
        pixels, metres = self.split(rings, key, rect, ss)
        outlines = []
        at = 0
        for polygon in polygons:
            cv2.fillPoly(target, pixels[at:at + len(polygon)], 255, cv2.LINE_8, _SHIFT)
            outlines.append(metres[at])
            at += len(polygon)
        return outlines


class _Build(Painter):
    """One area's stack, laid tile by tile on the thread that builds it."""

    def __init__(self, plan: _Plan, record: _Record | None, generation: int, cancel: threading.Event) -> None:
        super().__init__(plan.grid, plan.detail_box)
        self.plan, self.record, self.generation, self.cancel = plan, record, generation, cancel
        grid = self.grid
        shape = grid.shape
        self.kinds = set(plan.kinds)
        self.presence = {kind: np.zeros(shape, dtype=np.float32) for kind in plan.kinds}
        self.origin = {kind: np.zeros(shape, dtype=np.uint8) for kind in plan.kinds}
        self.osm_read = np.zeros(shape, dtype=bool)
        self.base_read = np.zeros(shape, dtype=bool)
        self.overture_cells = np.zeros(shape, dtype=bool)
        self.counts = np.zeros((5, *shape), dtype=np.uint16)  # WorldCover pixels, all then by class
        # OpenStreetMap's share of the buildings is counted on zoom 14 tiles only: coarser ones drop the
        # small buildings
        self.covers = {
            job.key: coverage.TileCover(job.key, _tile_box(job.key), self.cells(_tile_box(job.key)),
                                        near=job.key in plan.overture_keys)
            for job in plan.jobs if job.source == "osm" and plan.detail_zoom == DETAIL_ZOOM
        }
        self.points: dict[str, list[tuple[float, float, int]]] = {kind: [] for kind in g.POINT_KINDS}
        self.footprints: list[np.ndarray] = []
        self.tall: list[tuple[float, float, float]] = []  # each footprint's height, starting level, floors
        self.osm_footprints: dict[Key, list[tuple[np.ndarray, tuple[float, float, float]]]] = {}
        self.overture_read: set[Key] = set()
        self.parcels: list[np.ndarray] = []
        self.lines: dict[str, list[np.ndarray]] = {}
        self.line_points = 0
        # the roads detectors saw from space, laid once the map's own are all in (`mlroads.lay`)
        self.meta_roads: list[tuple[np.ndarray, bool]] = []
        self.meta_cut = 0  # Meta's tiles holding more roads than one gives
        self.microsoft_roads: dict[tuple[str, int], np.ndarray] = {}
        self.seen = mlroads.Laid()
        # a window's: the roads its area kept, laid again rather than read and conflated again
        self.premade: mlroads.Laid | None = None
        self.credits: list[str] = []
        self.ok: Counter[str] = Counter()
        self.failed: Counter[str] = Counter()
        self.streak: Counter[str] = Counter()
        self.given_up: set[str] = set()
        self.not_kept: Counter[str] = Counter()
        self.dense = 0

    def _merge(self, kind: str, canvas: np.ndarray, rect: tuple[int, int, int, int], ss: int, code: int,
               far: bool = False) -> None:
        """A drawn patch, averaged into each cell's share, laid over what the kind holds there."""
        r0, r1, c0, c1 = rect
        share = self.share(canvas, rect, ss, far)
        target = self.presence[kind][r0:r1, c0:c1]
        np.maximum(target, share, out=target)
        origin = self.origin[kind][r0:r1, c0:c1]
        origin[(share > 0) & ((origin == 0) | (origin > code))] = code

    def _mark(self, read: np.ndarray, box: Box, far: bool = False) -> None:
        """Cells a tile was read over; a far tile leaves the detail ring's to its own tiles."""
        r0, r1, c0, c1 = self.cells(box)
        if r1 <= r0 or c1 <= c0:
            return
        block = np.ones((r1 - r0, c1 - c0), dtype=bool)
        if far:
            d0, d1, e0, e1 = self.detail
            block[max(d0 - r0, 0):max(d1 - r0, 0), max(e0 - c0, 0):max(e1 - c0, 0)] = False
        read[r0:r1, c0:c1] |= block

    # -- OpenFreeMap

    def _openfreemap(self, key: Key, body: bytes | None, far: bool) -> None:
        if body is None:
            # the build has no such tile, open sea most likely: it says nothing, so nothing there is trusted
            return
        box = _tile_box(key)
        self._mark(self.osm_read, box, far=far)
        cover = self.covers.get(key)
        rect = self.patch(box)
        if rect is None:
            return
        ss = supersample(key[0], self.grid.res_m)
        px_m = self.grid.res_m / ss
        strokes: dict[tuple[str, int], list[list[tuple[float, float]]]] = {}

        def stroke(kind: str, width: float, points: list[tuple[float, float]]) -> None:
            if kind in self.kinds:
                strokes.setdefault((kind, max(1, round(width / px_m))), []).append(points)

        for points, properties in mvt.read_lines(body, "transportation"):
            if properties.get("brunnel") == "tunnel":
                continue
            kind = str(properties.get("class") or "").removesuffix("_construction")
            if kind in ROAD_WIDTH_M:
                stroke("road", ROAD_WIDTH_M[kind], points)
            elif kind in RAIL_CLASSES:
                stroke("rail", RAIL_WIDTH_M, points)
        for points, properties in mvt.read_lines(body, "waterway"):
            kind = str(properties.get("class") or "")
            if kind in WATERWAY_WIDTH_M and properties.get("brunnel") != "tunnel" \
                    and properties.get("intermittent") not in (1, True):
                stroke("water", WATERWAY_WIDTH_M[kind], points)

        fills: dict[str, list[list[list[tuple[float, float]]]]] = {}
        for rings, properties in mvt.read_polygons(body, "water"):
            if properties.get("class") != "swimming_pool" and properties.get("intermittent") not in (1, True):
                fills.setdefault("water", []).append(rings)
        fields: list[list[tuple[float, float]]] = []
        for rings, properties in mvt.read_polygons(body, "landcover"):
            cover_class, sub = properties.get("class"), properties.get("subclass")
            if cover_class == "wood" or sub in TREE_SUBCLASSES:
                fills.setdefault("trees", []).append(rings)
            elif cover_class == "farmland" and sub not in FIELD_SKIPPED:
                fills.setdefault("field", []).append(rings)
                if not far:
                    fields.append(rings[0])
        buildings: list[list[list[tuple[float, float]]]] = []
        tall: list[tuple[float, float, float]] = []
        if not far:
            for rings, properties in mvt.read_polygons(body, "building"):
                if properties.get("hide_3d") in (True, 1):
                    continue
                clipped = osm_buildings.clip_rings(rings)
                if clipped:
                    buildings.append(clipped)
                    tall.append(_osm_tall(properties))

        canvases: dict[str, np.ndarray] = {}

        def canvas(kind: str) -> np.ndarray:
            if kind not in canvases:
                canvases[kind] = np.zeros(((rect[1] - rect[0]) * ss, (rect[3] - rect[2]) * ss), dtype=np.uint8)
            return canvases[kind]

        for (kind, thickness), lines in strokes.items():
            pixels, metres = self.split(lines, key, rect, ss)
            cv2.polylines(canvas(kind), pixels, False, 255, thickness, cv2.LINE_8, _SHIFT)
            if not far and self.line_points < MAX_LINE_POINTS:
                # the centrelines too, where the map's junctions are told (`score._crossings`)
                kept = self.lines.setdefault(kind, [])
                for part in metres:
                    if len(part) >= 2:
                        kept.append(part.astype(np.float32))
                        self.line_points += len(part)
                if self.line_points >= MAX_LINE_POINTS:
                    # past the most kept, the next tiles' lines would be missing: none are kept, so the
                    # junctions are told on the cells everywhere rather than only where lines were kept
                    self.lines.clear()
        for kind, polygons in fills.items():
            if kind in self.kinds:
                self.fill(canvas(kind), polygons, key, rect, ss)
        if buildings:
            count = self._osm_buildings(key, buildings, tall, rect, ss,
                                        canvas("buildings") if "buildings" in self.kinds else None)
            if cover is not None:
                cover.osm = count
        elif cover is not None:
            cover.osm = 0
        for kind, drawn in canvases.items():
            self._merge(kind, drawn, rect, ss, OSM, far=far)
        if fields and "field" in self.kinds:
            clipped_fields = [part for part in (osm_buildings.clip_rings([ring]) for ring in fields) if part]
            _, metres = self.split([part[0] for part in clipped_fields], key, rect, ss)
            for outline in metres:
                if len(self.parcels) < MAX_PARCELS and len(outline) >= 3:
                    self.parcels.append(outline.astype(np.float32))
        if not far and "worship" in self.kinds:
            z, x, y = key
            for fx, fy, properties in mvt.read_points(body, "poi"):
                if properties.get("class") == "place_of_worship" and 0 <= fx < 1 and 0 <= fy < 1:
                    lat, lon = tiles.unproject(x + fx, y + fy, z)
                    px, py = self.grid.xy(np.array(lat), np.array(lon))
                    self.points["worship"].append((float(px), float(py), OSM))

    def _osm_buildings(self, key: Key, buildings: list[list[list[tuple[float, float]]]],
                       tall: list[tuple[float, float, float]], rect: tuple[int, int, int, int], ss: int,
                       target: np.ndarray | None) -> int:
        """OpenStreetMap's buildings in a tile: drawn when the kind is read, counted for `coverage`, and
        their footprints kept aside until Overture's come in (or do not)."""
        if target is not None:
            outlines = self.fill(target, buildings, key, rect, ss)
        else:
            _, outlines = self.split([building[0] for building in buildings], key, rect, ss)
        count = 0
        # Overture's footprints, where it is read, hold OpenStreetMap's: these wait for it there
        aside = key in self.plan.overture_keys
        keep = target is not None and key not in self.overture_read
        for outline, said in zip(outlines, tall):
            area = _area_m2(outline)
            if area < buildings_model.MIN_AREA:
                continue
            count += 1
            if keep and area >= FOOTPRINT_MIN_M2:
                if aside:
                    self.osm_footprints.setdefault(key, []).append((outline.astype(np.float32), said))
                elif len(self.footprints) < MAX_FOOTPRINTS:
                    self.footprints.append(outline.astype(np.float32))
                    self.tall.append(said)
        return count

    # -- Overture and WorldCover

    def _overture(self, key: Key, packed: Packed) -> None:
        points, sizes, per, tall = packed
        cover = self.covers.get(key)
        if cover is not None:
            cover.all = len(per)
        self.overture_read.add(key)
        self._mark(self.overture_cells, _tile_box(key))
        self.osm_footprints.pop(key, None)
        if "buildings" not in self.kinds or not len(per):
            return
        rect = self.patch(_tile_box(key))
        if rect is None:
            return
        ss = supersample(DETAIL_ZOOM, self.grid.res_m)
        canvas = np.zeros(((rect[1] - rect[0]) * ss, (rect[3] - rect[2]) * ss), dtype=np.uint8)
        pixels, metres = self.on_patch(points[:, 1], points[:, 0], rect, ss)
        cuts = np.cumsum(sizes)[:-1]
        rings_px, rings_m = np.split(pixels, cuts), np.split(metres, cuts)
        at = 0
        for i, count in enumerate(per.tolist()):
            cv2.fillPoly(canvas, rings_px[at:at + count], 255, cv2.LINE_8, _SHIFT)
            outline = rings_m[at]
            if len(self.footprints) < MAX_FOOTPRINTS and _area_m2(outline) >= FOOTPRINT_MIN_M2:
                self.footprints.append(outline.astype(np.float32))
                h, low, floors = tall[i].tolist()
                self.tall.append((h, low, floors))
            at += count
        self._merge("buildings", canvas, rect, ss, OVERTURE)

    def _base(self, key: Key, found: Infrastructure | None) -> None:
        if found is None:
            self.dense += 1
            return
        self._mark(self.base_read, _tile_box(key))
        for kept_class, _sub_value, lat, lon in found["points"]:
            kind = base_kind(kept_class)
            if kind is not None and kind in self.kinds:
                x, y = self.grid.xy(np.array(lat), np.array(lon))
                self.points[kind].append((float(x), float(y), OVERTURE))

    def _worldcover(self, key: tuple[Any, ...], block: np.ndarray | None) -> None:
        if block is None:
            return
        name, row, column = key
        lat_sw, lon_sw = _corner(name)
        pixel = 1.0 / WORLDCOVER_PER_DEGREE
        top = lat_sw + WORLDCOVER_DEGREES
        lats = top - (row * WORLDCOVER_BLOCK + np.arange(block.shape[0]) + 0.5) * pixel
        lons = lon_sw + (column * WORLDCOVER_BLOCK + np.arange(block.shape[1]) + 0.5) * pixel
        cols, _ = self.cols_rows(np.full(lons.shape, self.grid.lat0), lons)
        _, rows = self.cols_rows(lats, np.full(lats.shape, self.grid.lon0))
        cols, rows = np.floor(cols).astype(np.int64), np.floor(rows).astype(np.int64)
        height, width = self.grid.shape
        keep_c, keep_r = (cols >= 0) & (cols < width), (rows >= 0) & (rows < height)
        if not keep_c.any() or not keep_r.any():
            return
        values = block[np.ix_(keep_r, keep_c)]
        cols, rows = cols[keep_c], rows[keep_r]
        r0, c0 = int(rows.min()), int(cols.min())
        box_h, box_w = int(rows.max()) - r0 + 1, int(cols.max()) - c0 + 1
        flat = (rows - r0)[:, None] * box_w + (cols - c0)[None, :]
        read = values != 0
        target = self.counts[:, r0:r0 + box_h, c0:c0 + box_w]
        target[0] += np.bincount(flat[read], minlength=box_h * box_w).reshape(box_h, box_w).astype(np.uint16)
        for value, index in WORLDCOVER_CLASSES.items():
            hit = values == value
            if hit.any():
                target[index] += np.bincount(flat[hit], minlength=box_h * box_w).reshape(box_h, box_w).astype(np.uint16)

    # -- the whole area

    def _progress(self, done: int = 0, missing: list[str] | None = None) -> None:
        if self.record is None:  # a window, laid while it is asked
            return
        with _lock:
            if self.record.generation != self.generation:
                return
            self.record.done += done
            if missing is not None:
                self.record.missing = missing

    def _apply(self, got: _Got) -> None:
        job = got.job
        if got.error is None:
            try:
                if job.source in ("osm", "osm-far"):
                    self._openfreemap(job.key, got.value, far=job.source == "osm-far")
                elif job.source == "overture":
                    self._overture(job.key, got.value)
                elif job.source == "base":
                    self._base(job.key, got.value)
                elif job.source == "meta":
                    roads, cut = got.value
                    self.meta_roads.extend(roads)
                    self.meta_cut += cut
                elif job.source == "microsoft":
                    for country, ident, lonlat in got.value:  # a road filed under two tiles is one
                        self.microsoft_roads.setdefault((country, ident), lonlat)
                else:
                    self._worldcover(job.key, got.value)
            except MemoryError:
                raise
            except Exception as exc:  # a tile that does not decode (struct, value, index) is one not read
                logger.info("landmarks: %s tile %s does not decode: %s", job.source, job.key, exc)
                got.error = str(exc) or type(exc).__name__
                if job.source in ("osm", "osm-far"):
                    _drop(_osm_path(job.key))  # read again next time rather than kept broken
        # counted by what the analyst is told: both of OpenStreetMap's rings ask the same host
        label = LABELS[job.source]
        if got.not_kept:
            self.not_kept[label] += 1
            self._progress(1, self.missing())
            return
        if got.error is not None:
            self.failed[label] += 1
            self.streak[label] += 1
            if self.streak[label] >= GIVE_UP_AFTER:
                self.given_up.add(label)
            self._progress(1, self.missing())
            return
        self.streak[label] = 0
        self.ok[label] += 1
        credit = "osm" if job.source == "osm-far" else "overture" if job.source == "base" else job.source
        if CREDITS[credit] not in self.credits and (job.source != "worldcover" or got.value is not None) \
                and (job.source != "meta" or bool(got.value[0])) and (job.source != "microsoft" or bool(got.value)):
            self.credits.append(CREDITS[credit])
        self._progress(1)

    def missing(self) -> list[str]:
        """The sources that could not be read, whole or in part, as the analyst is told."""
        part = {label: self.ok[label] > 0 for label in self.failed}
        if self.dense:
            part[LABELS["base"]] = True
        said = [f"{label} (part of the area)" if some else label for label, some in part.items()]
        if self.meta_cut:
            said.append(f"{LABELS['meta']} (part of the area: too many in a tile)")
        if self.seen.capped:
            said.append("Roads seen from space (part of the area: too many to keep)")
        return said + [f"{label} (not on the disk)" for label in self.not_kept] + list(self.plan.unread)

    def run(self, pool: ThreadPoolExecutor | None, reading: _Reading) -> g.MapStack:
        """Read every tile, `WINDOW` ahead of the one being laid, in the plan's order; then finish. With no
        pool, each is read on this thread (a window: its tiles come off the disk)."""
        pending: deque[Future[_Got]] = deque()
        try:
            for job in self.plan.jobs:
                if self.cancel.is_set():
                    raise _Cancelled()
                if LABELS[job.source] in self.given_up:
                    self._progress(1)
                    continue
                if pool is None:
                    self._apply(_read_job(job, reading))
                    continue
                pending.append(pool.submit(_read_job, job, reading))
                while len(pending) >= WINDOW:
                    self._take(pending.popleft())
            while pending:
                self._take(pending.popleft())
        finally:
            for future in pending:
                future.cancel()
        return self._finish()

    def _take(self, future: Future[_Got]) -> None:
        got = future.result()
        if self.cancel.is_set():
            raise _Cancelled()
        self._apply(got)

    def read_anything(self) -> bool:
        return sum(self.ok.values()) > 0

    def _finish(self) -> g.MapStack:
        grid = self.grid
        shape = grid.shape
        read = self.counts[0]
        worldcover = read > 0
        with np.errstate(divide="ignore", invalid="ignore"):
            for index, kind in ((_WC_TREES, "trees"), (_WC_FIELD, "field"), (_WC_WATER, "water")):
                if kind not in self.kinds:
                    continue
                share = np.where(worldcover, self.counts[index] / np.maximum(read, 1), 0).astype(np.float32)
                self.presence[kind] = np.maximum(self.presence[kind], share)
                held = self.origin[kind]
                held[(share > 0) & (held == 0)] = WORLDCOVER_ORIGIN
        for cover in self.covers.values():
            r0, r1, c0, c1 = cover.rect
            pixels = int(read[r0:r1, c0:c1].sum(dtype=np.int64))
            if pixels:
                cover.built_up = float(self.counts[_WC_BUILT, r0:r1, c0:c1].sum(dtype=np.int64)) / pixels
        del self.counts

        points: dict[str, np.ndarray] = {}
        height, width = shape
        for kind in sorted(g.POINT_KINDS):
            rows = self.points[kind]
            if kind not in self.kinds or not rows:
                points[kind] = np.zeros((0, 2), dtype=np.float64)
                continue
            found = np.array(rows, dtype=np.float64)
            found = found[np.argsort(found[:, 2], kind="stable")]  # OpenStreetMap's first
            cols, rws = grid.cell(found[:, 0], found[:, 1])
            ci, ri = np.floor(cols).astype(np.int64), np.floor(rws).astype(np.int64)
            inside = (ci >= 0) & (ci < width) & (ri >= 0) & (ri < height)
            found, ci, ri = found[inside], ci[inside], ri[inside]
            # one landmark a cell: a mosque and its minaret are one thing seen
            _, first = np.unique(ri * width + ci, return_index=True)
            found, ci, ri = found[first], ci[first], ri[first]
            self.presence[kind][ri, ci] = 1.0
            self.origin[kind][ri, ci] = found[:, 2].astype(np.uint8)
            points[kind] = found[:, :2].copy()

        for key, aside in self.osm_footprints.items():
            if key not in self.overture_read:
                for outline, said in aside[:max(0, MAX_FOOTPRINTS - len(self.footprints))]:
                    self.footprints.append(outline)
                    self.tall.append(said)
        tall = np.array(self.tall, dtype=np.float32).reshape(-1, 3)

        mapped: dict[str, np.ndarray] = {}
        codes = {mlroads.META: META_ORIGIN, mlroads.MICROSOFT: MICROSOFT_ORIGIN}
        if "road" in self.kinds and self.premade is not None and self.premade.lines:
            drawn = self.presence["road"].copy()
            self.seen = mlroads.repaint(grid, self.presence["road"], self.origin["road"], self.premade, codes)
            if self.seen.lines:
                mapped["road"] = drawn
        elif "road" in self.kinds and (self.meta_roads or self.microsoft_roads):
            # read against the map's centrelines, or its road cells where it kept none (too dense)
            drawn = self.presence["road"].copy()
            osm_lines = self.lines.get("road", []) if self.line_points < MAX_LINE_POINTS else None
            self.seen = mlroads.lay(grid, self.presence["road"], self.origin["road"], osm_lines, self.meta_roads,
                                    self.microsoft_roads, codes)
            self.meta_roads, self.microsoft_roads = [], {}
            if self.seen.lines:
                mapped["road"] = drawn
        seen = self.seen
        reads = coverage.Reads(osm=self.osm_read, worldcover=worldcover, base=self.base_read, detail=self.detail,
                               overture=self.overture_cells)
        known = coverage.known_layers(shape, self.plan.kinds, list(self.covers.values()), reads,
                                      detail_zoom=self.plan.detail_zoom)
        zeros = np.zeros(shape, dtype=np.float32)
        nothing = np.zeros(shape, dtype=np.uint8)
        presence, origin = dict(self.presence), dict(self.origin)
        for kind in g.KINDS:
            if kind not in self.kinds:
                presence[kind], known[kind], origin[kind] = zeros, zeros, nothing
        for layers in (presence, known, origin, mapped):
            for array in layers.values():
                array.setflags(write=False)
        return g.MapStack(
            grid=grid, presence=presence, known=known, origin=origin, points=points,
            footprints=self.footprints, parcels=self.parcels, lines=self.lines, credits=list(self.credits),
            missing=self.missing(),
            dropped=frozenset(self.plan.lost),
            footprint_height_m=tall[:, 0].copy(), footprint_min_height_m=tall[:, 1].copy(),
            footprint_floors=tall[:, 2].copy(),
            detected={"road": seen.lines} if seen.lines else {},
            detected_origin={"road": seen.origins} if seen.lines else {},
            detected_track={"road": seen.tracks} if seen.lines else {},
            mapped=mapped,
        )


def _osm_tall(properties: dict[str, mvt.Value]) -> tuple[float, float, float]:
    """A tile building's height and starting level (OpenMapTiles' `render_height`, whose 5 m is its fill
    for a building with no height said: unknown), and no floors (the tiles keep none)."""
    raw = properties.get("render_height")
    height = None if raw is None or raw == osm_buildings.NO_HEIGHT else buildings_model.clean_height(raw)
    if height is None:
        return _NAN, _NAN, _NAN
    low = properties.get("render_min_height")
    start = float(low) if isinstance(low, int | float) and not isinstance(low, bool) and 0 < low < height else 0.0
    return height, start, _NAN


def _area_m2(outline: np.ndarray) -> float:
    x, y = outline[:, 0], outline[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2


# -- prepared areas ---------------------------------------------------------------------------


@dataclass
class _Record:
    id: str
    key: tuple[Any, ...]
    plan: _Plan
    state: str = "running"
    done: int = 0
    received: int = 0
    missing: list[str] = field(default_factory=list)
    reason: str | None = None  # why it failed, as the analyst is told
    stack: g.MapStack | None = None
    covers: list[coverage.TileCover] = field(default_factory=list)
    says: list[str] = field(default_factory=list)
    seen: str = ""  # what the roads seen from space added (`mlroads.said`)
    generation: int = 0
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    build: _Build | None = None


_lock = threading.Lock()
_records: OrderedDict[str, _Record] = OrderedDict()
# one area is laid at a time: a stack is hundreds of MB while it is made
_build_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None


def _needs(kinds: Sequence[str] = (), reach_m: float | None = None, tags: Sequence[str] = (),
           clues: Sequence[g.Clue] = (), items: Sequence[Any] = (), radius_m: float | None = None,
           pairs: Sequence[Any] = (), camera: Any = None) -> tuple[list[str], float | None, list[str]]:
    """The kinds, the reach and the tags a set of clues (or a pattern's items) ask, with any said outright.

    A clue's reach is the search's own rule (`score.reach_of`), a shape drawn on the photo laid as far out
    as the lenses and eye heights the search will try for `camera` (`score.Camera`) take it
    (`score.scale_of`), so the map is read as far as the search will look; a pattern's is its radius and
    widest pair (`pattern.reach_of`). With neither clues nor a reach, the widest margin is read.
    """
    asked = list(dict.fromkeys([*kinds, *(c.kind for c in clues), *(i.kind for i in items)]))
    named = list(dict.fromkeys([*tags, *(c.tag for c in clues if c.tag), *(i.tag for i in items if i.tag)]))
    if reach_m is not None and not math.isfinite(reach_m):
        raise ValueError("a reach must be a number of metres")
    reaches = [] if reach_m is None else [float(reach_m)]
    if clues:
        from . import score  # it reads this module

        reaches.append(score.reach_of(list(clues), scale=score.scale_of(camera)))
    if items:
        from . import pattern  # it reads this module

        reaches.append(pattern.reach_of(FAR_MARGIN_M if radius_m is None else float(radius_m), list(pairs)))
    reaches = [reach for reach in reaches if reach > 0]
    return asked, (max(reaches) if reaches else None), named


def _costs(plan: _Plan) -> tuple[int, float, dict[str, dict[str, Any]]]:
    """The tiles on the disk already, the MB the rest weigh, and both by source as `estimate` names them."""
    cached, megabytes = 0, 0.0
    sources: dict[str, dict[str, Any]] = {}
    for job in plan.jobs:
        name = SOURCE_NAMES[job.source]
        entry = sources.setdefault(name, {"label": LABELS[job.source], "tiles": 0, "cached": 0, "megabytes": 0.0})
        entry["tiles"] += 1
        if _cached(job):
            cached += 1
            entry["cached"] += 1
        else:
            megabytes += TILE_MB[job.source]
            entry["megabytes"] += TILE_MB[job.source]
    for entry in sources.values():
        entry["megabytes"] = round(entry["megabytes"], 1)
    return cached, megabytes, sources


def _covers(loaded: _Plan, wanted: _Plan) -> bool:
    """Whether an area read for `loaded` holds everything `wanted` asks, and none of Meta's roads when a
    road clue asks for an area without them."""
    if "road" in wanted.kinds and "meta" in loaded.sources and "meta" not in wanted.sources:
        return False
    return (set(wanted.kinds) <= set(loaded.kinds) and wanted.reach_m <= loaded.reach_m + 1e-6
            and wanted.sources <= loaded.sources and _area_key(loaded)[0] == _area_key(wanted)[0])


def _lacks(record: _Record, plan: _Plan, megabytes: float) -> dict[str, Any]:
    """What an area loaded for `record` lacks for `plan`: kinds, reach, tags (Overture's base theme, or a
    country pack not on the disk), and the MB that reading them takes."""
    from . import pack  # it reads this module

    loaded = record.plan
    kinds = [kind for kind in plan.kinds if kind not in loaded.kinds]
    reach = plan.reach_m if plan.reach_m > loaded.reach_m + 1e-6 else None
    tags: list[dict[str, Any]] = []
    packs: list[dict[str, Any]] | None = None
    for tag in plan.tags:
        need = _tag_needs(tag)
        if need == "base" and "base" not in loaded.sources:
            tags.append({"tag": tag, "needs": "overture_base"})
        elif need == "pack":
            if packs is None:
                packs = pack.lookup(list(plan.area))["packs"]
            if not any(entry.get("state") == "kept" for entry in packs):
                tags.append({"tag": tag, "needs": "pack", "pack": pack.offer(list(plan.area))})
    more = bool(kinds or reach is not None or any(t["needs"] != "pack" for t in tags))
    return {"kinds": kinds, "reach_m": reach, "tags": tags, "any": bool(more or tags),
            "megabytes": round(megabytes, 1) if more else 0.0}


def estimate(area: Sequence[tuple[float, float]], kinds: Sequence[str] = (), reach_m: float | None = None,
             tags: Sequence[str] = (), prepared: str | None = None, *, clues: Sequence[g.Clue] = (),
             items: Sequence[Any] = (), radius_m: float | None = None, pairs: Sequence[Any] = (),
             camera: Any = None) -> dict[str, Any]:
    """How much an area's map is for these clues, before any of it is read. Reads the disk only.

    `tiles`, `cached` and `megabytes` (what the rest weighs) in all and by source (`sources`); the cell
    (`res_m`), the margin (`reach_m`), the detail ring (`detail_m`, read at `detail_zoom`) and what a big
    area's coarser detail leaves out (`lost`, kind: words). Given the id of an area loaded already,
    `lacks` says what it lacks for these clues and what reading that takes (None for an id unknown, or
    loaded over another area). Raises ValueError on a malformed area, kind or reach.
    """
    asked, reach, named = _needs(kinds, reach_m, tags, clues, items, radius_m, pairs, camera)
    plan = _plan(area, asked, reach, named)
    said: dict[str, Any] = {
        "res_m": plan.grid.res_m, "reach_m": plan.reach_m, "detail_m": plan.detail_m,
        "detail_zoom": plan.detail_zoom, "lost": plan.lost, "lacks": None,
    }
    if plan.reason is not None:
        return {"tiles": plan.tiles, "cached": 0, "megabytes": 0.0, "too_big": True, "reason": plan.reason,
                "sources": {}, **said}
    cached, megabytes, sources = _costs(plan)
    if prepared is not None:
        with _lock:
            record = _records.get(prepared)
        if record is not None and _area_key(record.plan)[0] == _area_key(plan)[0]:
            said["lacks"] = _lacks(record, plan, megabytes)
    return {"tiles": len(plan.jobs), "cached": cached, "megabytes": round(megabytes, 1), "too_big": False,
            "reason": None, "sources": sources, **said}


def _area_key(plan: _Plan) -> tuple[Any, ...]:
    return tuple((round(lat, 7), round(lon, 7)) for lat, lon in plan.area), plan.kinds, round(plan.reach_m), \
        plan.sources


def prepare(area: Sequence[tuple[float, float]], kinds: Sequence[str] = (), reach_m: float | None = None,
            tags: Sequence[str] = (), *, clues: Sequence[g.Clue] = (), items: Sequence[Any] = (),
            radius_m: float | None = None, pairs: Sequence[Any] = (), camera: Any = None) -> str:
    """Start reading an area's map for these clues in the background; its id.

    An area read (or being read) already for everything these clues ask gives its own id back, read again
    only once its stack has left memory, failed or was cancelled (afresh each time). Otherwise the area is
    read for what they ask: the tiles on the disk already are not asked again, so a clue that needs more
    costs only what it adds. Raises ValueError on a malformed area or one too big (`estimate`'s reason).
    """
    asked, reach, named = _needs(kinds, reach_m, tags, clues, items, radius_m, pairs, camera)
    plan = _plan(area, asked, reach, named)
    if plan.reason is not None:
        raise ValueError(plan.reason)
    key = _area_key(plan)
    with _lock:
        record = next((r for r in reversed(_records.values()) if r.key == key), None)
        if record is None:
            # an area read for more holds what these clues ask
            record = next((r for r in reversed(_records.values()) if _covers(r.plan, plan) and (
                r.state == "running" and r.thread is not None and r.thread.is_alive()
                or r.state == "done" and r.stack is not None)), None)
        if record is not None:
            _records.move_to_end(record.id)
            alive = record.thread is not None and record.thread.is_alive()
            if (record.state == "running" and alive) or (record.state == "done" and record.stack is not None):
                return record.id
        else:
            record = _Record(uuid.uuid4().hex[:12], key, plan)
            _records[record.id] = record
        record.plan = plan
        record.generation += 1
        record.state, record.done, record.received, record.missing, record.reason = "running", 0, 0, [], None
        record.stack, record.covers, record.says, record.seen = None, [], [], ""
        record.cancel = threading.Event()
        record.thread = threading.Thread(
            target=_run, args=(record, record.generation, record.cancel), name="landmarks-data", daemon=True,
        )
        _trim()
        record.thread.start()
        return record.id


def _counter(record: _Record, generation: int) -> Any:
    def count(size: int) -> None:
        with _lock:
            if record.generation == generation:
                record.received += size

    return count


#: Why a reading failed, as the analyst is told.
NO_MEMORY = "There was not enough memory to lay this area's map: draw a smaller area."
BROKEN = "The map data could not be laid out: try again."
NOTHING_READ = "None of the map's sources could be read: check the connection and try again."


def _run(record: _Record, generation: int, cancel: threading.Event) -> None:
    """Read and lay one area. Every way out leaves it done, failed or cancelled, never running."""
    try:
        with _build_lock:
            if not cancel.is_set():
                _lay(record, generation, cancel)
    except _Cancelled:
        pass
    except MemoryError:
        logger.warning("landmarks: out of memory laying the map of an area")
        _fail(record, generation, NO_MEMORY)
    except Exception:
        logger.exception("landmarks: reading the map of an area")
        _fail(record, generation, BROKEN)
    finally:
        with _lock:
            if record.generation == generation:
                record.build = None
                if record.state == "running":  # anything the handlers above did not foresee
                    record.state, record.reason = "failed", record.reason or BROKEN


def _fail(record: _Record, generation: int, reason: str) -> None:
    with _lock:
        if record.generation == generation and record.state == "running":
            record.state, record.reason, record.stack = "failed", reason, None


def _lay(record: _Record, generation: int, cancel: threading.Event) -> None:
    global _pool
    with _lock:
        _make_room(record.plan)
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=PARALLEL, thread_name_prefix="landmarks")
        pool = _pool
        plan = record.plan
    build = _Build(plan, record, generation, cancel)
    with _lock:
        if record.generation == generation:
            record.build = build
    stack = build.run(pool, _Reading(_counter(record, generation)))
    says = _says(plan, list(build.covers.values()))
    coverage.remember(stack, says)
    with _lock:
        if record.generation != generation or cancel.is_set():
            return
        record.covers, record.says, record.missing = list(build.covers.values()), says, stack.missing
        record.seen = mlroads.said(build.seen)
        if build.read_anything():
            record.state, record.stack = "done", stack
        else:
            record.state, record.reason = "failed", NOTHING_READ
        _records.move_to_end(record.id)
        _trim()


def _says(plan: _Plan, covers: list[coverage.TileCover]) -> list[str]:
    far = [kind for kind in plan.kinds if kind in coverage.FAR_NAMES] if plan.reach_m > plan.detail_m else []
    return coverage.say(covers, overture_asked=bool(plan.overture_keys), far_kinds=far,
                        far_km=round(plan.detail_m / 1000, 1), lost=plan.lost)


def _let_go(keep: int, room: int) -> None:
    """Called with the lock held: the oldest stacks leave memory until at most `keep` stay and they take
    no more than `room` bytes."""
    kept = [r for r in _records.values() if r.stack is not None]
    total = sum(r.plan.nbytes for r in kept)
    for record in kept:
        if len(kept) <= keep and total <= room:
            break
        record.stack = None
        kept = kept[1:]
        total -= record.plan.nbytes
    if _windows:
        _windows.clear()  # a window holds its area's tiles read again: it goes with the memory it shares


def _make_room(plan: _Plan | None = None) -> None:
    """Called with the lock held, before a build: what memory keeps, with the stack being made, stays
    within `STACKS_KEPT` and `KEPT_BYTES`."""
    _let_go(STACKS_KEPT - 1, KEPT_BYTES - (0 if plan is None else plan.nbytes))


def _trim() -> None:
    """Called with the lock held: the oldest stacks leave memory, then the oldest records."""
    kept = [r for r in _records.values() if r.stack is not None]
    if len(kept) > STACKS_KEPT or sum(r.plan.nbytes for r in kept) > KEPT_BYTES:
        _let_go(STACKS_KEPT, KEPT_BYTES)
    for record in list(_records.values()):
        if len(_records) <= RECORDS_KEPT:
            break
        if record.state != "running":
            del _records[record.id]


def status(prepared_id: str) -> dict[str, Any]:
    """How the reading goes: `megabytes` is what has come over the network so far, `reason` why it failed
    (None otherwise). KeyError on an unknown id."""
    with _lock:
        record = _records[prepared_id]
        plan = record.plan
        return {
            "id": record.id, "state": record.state, "tiles": len(plan.jobs), "done": record.done,
            "megabytes": round(record.received / 1e6, 1), "missing": list(record.missing),
            "reason": record.reason, "kinds": list(plan.kinds), "reach_m": plan.reach_m,
            "res_m": plan.grid.res_m, "detail_zoom": plan.detail_zoom, "lost": plan.lost, "seen": record.seen,
        }


def cancel(prepared_id: str) -> None:
    """Stop reading an area; what came in stays on the disk for the next time."""
    with _lock:
        record = _records.get(prepared_id)
        if record is not None and record.state == "running":
            record.cancel.set()
            record.state = "cancelled"


def stack(prepared_id: str) -> g.MapStack | None:
    """An area's stack once read, None before, or once it has left memory (prepare it again: its tiles are
    on the disk). Its arrays are read-only and shared between the kinds left unread."""
    with _lock:
        record = _records.get(prepared_id)
        if record is None or record.stack is None:
            return None
        _records.move_to_end(prepared_id)
        return record.stack


@dataclass(frozen=True)
class AreaTiles:
    """What a read area was laid from, for the tags a clue asks (`tags.py`): its grid, its detail ring's box
    and the tiles of each ring, OpenFreeMap's at `detail_zoom` (14 unless the area is big) then 12,
    Overture's infrastructure at 13. `detail_m` is how far the detail ring reaches past the area, `reach_m`
    how far the map was read. `generation` changes each time the area is read again."""

    grid: g.Grid
    detail_box: Box
    osm: tuple[Key, ...]
    far: tuple[Key, ...]
    base: tuple[Key, ...]
    generation: int
    detail_m: float = DETAIL_MARGIN_M
    detail_zoom: int = DETAIL_ZOOM
    reach_m: float = FAR_MARGIN_M


def area_tiles(prepared_id: str) -> AreaTiles | None:
    """The tiles a read area was laid from; None while it is read, or for an id unknown or failed."""
    with _lock:
        record = _records.get(prepared_id)
        if record is None or record.state != "done":
            return None
        plan, generation = record.plan, record.generation

    def keys(source: str) -> tuple[Key, ...]:
        return tuple(job.key for job in plan.jobs if job.source == source)

    return AreaTiles(plan.grid, plan.detail_box, keys("osm"), keys("osm-far"), keys("base"), generation,
                     plan.detail_m, plan.detail_zoom, plan.reach_m)


def kept_openfreemap(key: Key) -> bytes | None:
    """An OpenFreeMap tile from the disk alone (no network); None when it is not kept, the build has no such
    tile, or it does not read."""
    path = _osm_path(key)
    if not _fresh(path, TTL_DAYS["osm"]):
        return None
    try:
        kept = path.read_bytes()
        return gzip.decompress(kept) if kept else None
    except _UNREADABLE:
        return None


#: What the windows kept for their identity may take together; they go when a stack leaves memory too.
WINDOWS_BYTES = 250_000_000
_windows: OrderedDict[tuple[Any, ...], tuple[g.MapStack, int]] = OrderedDict()


def window(prepared_id: str, box: Box, res_m: float = RES_M) -> g.MapStack | None:
    """A read area's map over a window (south, west, north, east), laid again from the tiles on the disk
    at `res_m`: for the fine rescore round a coarse search's survivors.

    Never asks the network: None when a tile the window needs is not on the disk (or the id is unknown, or
    not read yet), and the caller reads the area's own stack instead. Its grid is in the area's own frame
    (same middle, metres comparable), snapped to `res_m` and clipped to the area's grid; its kinds,
    `known`, `origin`, points, footprints and `dropped` are laid as `prepare` lays them. The same
    (area, box, res) gives the same stack while it is kept (`WINDOWS_BYTES`). Safe from any thread.
    ValueError for a window past `WINDOW_CELLS_MAX` cells or off the area.
    """
    if not math.isfinite(res_m) or res_m <= 0:
        raise ValueError("a window's cell must be a number of metres")
    with _lock:
        record = _records.get(prepared_id)
        if record is None or record.state != "done":
            return None
        plan, generation, says = record.plan, record.generation, list(record.says)
        parent = record.stack
    key = (prepared_id, generation, tuple(round(v, 7) for v in box), round(float(res_m), 3))
    with _lock:
        kept = _windows.get(key)
        if kept is not None:
            _windows.move_to_end(key)
            return kept[0]
    base = plan.grid
    south, west, north, east = box
    xs, ys = base.xy(np.array([south, north]), np.array([west, east]))
    x0, x1 = max(float(xs.min()), base.x0), min(float(xs.max()), base.x0 + base.width * base.res_m)
    y0, y1 = max(float(ys.min()), base.y0), min(float(ys.max()), base.top)
    if x1 <= x0 or y1 <= y0:
        raise ValueError("the window is off the area's map")
    x0 = base.x0 + math.floor((x0 - base.x0) / res_m) * res_m
    y0 = base.y0 + math.floor((y0 - base.y0) / res_m) * res_m
    width, height = math.ceil((x1 - x0) / res_m - 1e-9), math.ceil((y1 - y0) / res_m - 1e-9)
    if width * height > WINDOW_CELLS_MAX:
        raise ValueError(f"a window holds at most {WINDOW_CELLS_MAX} cells")
    grid = g.Grid(base.lat0, base.lon0, float(res_m), x0, y0, width, height)
    bounds = grid.bounds()
    jobs = [job for job in plan.jobs if _meets(_job_box(job), bounds)]
    if parent is not None:
        # the roads seen from space its area kept are laid again: read and conflated once per area
        jobs = [job for job in jobs if job.source not in ("meta", "microsoft")]
    sub = _Plan(plan.area, plan.kinds, grid, plan.detail_box, jobs, plan.overture_keys, tiles=len(jobs),
                reach_m=plan.reach_m, detail_m=plan.detail_m, detail_zoom=plan.detail_zoom, sources=plan.sources,
                tags=plan.tags)
    build = _Build(sub, None, 0, threading.Event())
    if parent is not None:
        build.premade = mlroads.Laid(lines=parent.detected.get("road", []),
                                     origins=parent.detected_origin.get("road", []),
                                     tracks=parent.detected_track.get("road", []))
    laid = build.run(None, _Reading(lambda _size: None, disk_only=True))
    if build.not_kept:
        return None
    coverage.remember(laid, says)
    size = sum(a.nbytes for layers in (laid.presence, laid.known, laid.origin, laid.mapped)
               for a in {id(a): a for a in layers.values()}.values())
    with _lock:
        _windows[key] = (laid, size)
        while sum(nbytes for _stack, nbytes in _windows.values()) > WINDOWS_BYTES and len(_windows) > 1:
            _windows.popitem(last=False)
    return laid


def area_of(prepared_id: str) -> list[tuple[float, float]] | None:
    with _lock:
        record = _records.get(prepared_id)
        return None if record is None else list(record.plan.area)


def covers(prepared_id: str) -> tuple[list[coverage.TileCover], list[str]]:
    """The detail tiles' counts so far and the thin-map lines (`coverage.tiles`). KeyError on an unknown id."""
    with _lock:
        record = _records[prepared_id]
        build = record.build
        if build is not None:
            return list(build.covers.values()), []
        return list(record.covers), list(record.says)


def wait_idle(timeout: float = 30.0) -> bool:
    """Block until no area is being read. For tests."""
    deadline = time.monotonic() + timeout
    with _lock:
        threads = [r.thread for r in _records.values() if r.thread is not None]
    for thread in threads:
        thread.join(max(0.0, deadline - time.monotonic()))
    return not any(thread.is_alive() for thread in threads)


def forget() -> None:
    """Stop every reading and drop every area and the base archive. For tests."""
    global _base_archive
    with _lock:
        for record in _records.values():
            record.cancel.set()
    wait_idle()
    with _lock:
        _records.clear()
        _windows.clear()
    with _base_lock:
        _base_archive = None
