"""The map stack for an area: what OpenStreetMap, Overture and ESA WorldCover hold, laid on one grid.

Nothing is read until the analyst presses to load an area's data (`prepare`); `estimate` says first how
much that is, from the disk alone.

**The grid.** Cells `RES_M` (25 m) wide, over the area and `FAR_MARGIN_M` (the farthest a clue is looked
for, `grid.REACH_MAX_M`) round it: the camera may stand at the area's edge and look out. A 20×20 km area
is a 50 km square, 2,000 cells a side, and its stack about 290 MB (each kind a float32 share, a float32
trust and a byte of origin per cell). The largest area is `MAX_CELLS` cells, about 30×30 km.

**Two rings.** Near and mid clues are read in full detail: OpenFreeMap's zoom 14 tiles out to
`DETAIL_MARGIN_M` (4 km) past the area, the farthest a mid clue reaches. Past it the far ring is read at
zoom 12, a sixteenth of the tiles, which keeps the roads (down to the minor ones), rail, rivers, lakes and
land cover a far clue names. Buildings, places of worship and towers are not read there (zoom 12 holds
none) and their `known` is 0, so a far minaret scores nothing rather than against.

**The sources.**
- OpenFreeMap's OpenMapTiles (OpenStreetMap): `transportation` (roads by class, rail and transit as rail,
  tunnels left out, paths left out), `waterway` lines and `water` polygons (swimming pools and
  intermittent water left out: a dry wadi is not water in a photo), `building`, `landcover` (wood and
  orchards are trees, farmland and vineyards fields; OpenMapTiles' `landuse` holds neither) and `poi`
  (places of worship). Lines are drawn as wide as the thing (`ROAD_WIDTH_M`), so a road holds a small
  share of a cell. Tiles are kept raw for `TTL_DAYS["osm"]` (OpenFreeMap rebuilds weekly). A tile the
  build lacks (open sea, mostly) says nothing, so nothing there is trusted unless WorldCover reads it.
  OpenStreetMap's building outlines are kept over the whole detail ring, Overture's in its stead where read.
- Overture's buildings (`buildings/overture.py`), over the area and `OVERTURE_MARGIN_M` (1 km) round it:
  a zoom 14 tile weighs up to a few MB. They give the footprints and fill the buildings OpenStreetMap
  lacks. They are kept packed in this cache, under its budget rather than the buildings' one, so the
  buildings' sweep never takes an area's tiles; a tile Horizon read already is taken from its file.
- Overture's base theme `infrastructure`, which it holds at zoom 13 only, over the detail ring: power,
  communication, mobile phone and water towers, watchtowers, observation, cooling, defensive and radar
  towers are towers; minarets and bell towers are worship. Its other landmarks (silos, substations, wind
  turbines) and lines (power lines, walls, pipelines) are kept by class beside them, for the tags a clue may
  ask (`tags.py`). A city tile can weigh 17 MB of lamp posts and benches, so one past `BASE_TILE_MAX` is
  left out and said.
- ESA WorldCover 2021 v200, 10 m, over the whole grid: trees (and mangroves), cropland as field, built-up
  land for `coverage`, permanent water. Its COGs are deflated, unpredicted bytes, which `cog.py` reads;
  each 1,024 px block is kept for good (the dataset is frozen), a file the bucket lacks (open sea) as such.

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
from . import coverage
from . import grid as g

logger = logging.getLogger(__name__)

#: Metres a cell is wide.
RES_M = 25.0
#: The most cells a stack holds: a 50 km square at 25 m, an area of about 30×30 km with its margin.
MAX_CELLS = 6_250_000
DETAIL_ZOOM = 14
FAR_ZOOM = 12
BASE_ZOOM = 13
#: Full detail out to here past the area: a mid clue reaches 4 km (`grid.BANDS` with its slack).
DETAIL_MARGIN_M = 4_000.0
#: The far ring, read at `FAR_ZOOM`, out to the farthest a clue is looked for.
FAR_MARGIN_M = g.REACH_MAX_M
#: Overture's footprints, heavy tiles, over the area and this much round it.
OVERTURE_MARGIN_M = 1_000.0
#: Each cell is drawn as this many pixels a side, then averaged into its share.
SUPERSAMPLE = {DETAIL_ZOOM: 5, FAR_ZOOM: 2}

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
TILE_MB = {"osm": 0.2, "osm-far": 0.3, "overture": 1.0, "base": 0.5, "worldcover": 0.15}
#: The most tiles one area reads from each source.
MAX_TILES = {"osm": 900, "osm-far": 400, "overture": 600, "base": 300, "worldcover": 400}
TTL_DAYS = {"osm": 30, "overture": 30, "base": 30, "worldcover": 3650}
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

OSM, OVERTURE, WORLDCOVER_ORIGIN = (g.ORIGINS.index(name) for name in ("OpenStreetMap", "Overture", "ESA WorldCover"))
CREDITS = {
    "osm": "OpenFreeMap © OpenMapTiles · Data © OpenStreetMap contributors",
    "overture": overture.CREDIT,
    "worldcover": "© ESA WorldCover project 2021 / Contains modified Copernicus Sentinel data (2021) "
                  "processed by ESA WorldCover consortium",
}
LABELS = {"osm": "OpenStreetMap", "osm-far": "OpenStreetMap", "overture": "Overture buildings",
          "base": "Overture towers and minarets", "worldcover": "ESA WorldCover"}
# the order sources are read in, at the same distance
SOURCES = ("osm", "overture", "base", "worldcover", "osm-far")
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


def _sources(kinds: tuple[str, ...]) -> frozenset[str]:
    """OpenStreetMap and WorldCover always (the coverage needs them); Overture when a kind needs it."""
    asked = set(kinds)
    sources = {"osm", "osm-far", "worldcover"}
    if asked & {"buildings", "road", "rail", "worship", "tower"}:
        sources.add("overture")  # its buildings say how complete OpenStreetMap is
    if asked & {"worship", "tower"}:
        sources.add("base")
    return frozenset(sources)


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


def _plan(area: Sequence[Sequence[float]], kinds: Sequence[str]) -> _Plan:
    """What an area needs from each source, nearest first; `reason` says when it is too big. No network."""
    points = _area(area)
    asked = _kinds(kinds)
    grid = g.Grid.around(points, RES_M, FAR_MARGIN_M)
    detail_box = _widen(grid, points, DETAIL_MARGIN_M)
    plan = _Plan(points, asked, grid, detail_box, [], frozenset())
    if grid.width * grid.height > MAX_CELLS:
        plan.reason = "This area is too big for one search: draw one under about 30 by 30 km."
        return plan
    sources = _sources(asked)
    far_box = grid.bounds()
    overture_box = _widen(grid, points, OVERTURE_MARGIN_M)
    boxes = {"osm": (detail_box, DETAIL_ZOOM), "osm-far": (far_box, FAR_ZOOM),
             "overture": (overture_box, DETAIL_ZOOM), "base": (detail_box, BASE_ZOOM)}
    counts = {source: _count(*boxes[source]) for source in boxes if source in sources}
    blocks = _worldcover_blocks(far_box)
    counts["worldcover"] = len(blocks)
    plan.tiles = sum(counts.values())
    for source, count in counts.items():
        if count > MAX_TILES[source]:
            plan.reason = (f"This area needs {count} tiles of {LABELS[source]}, more than "
                           f"{MAX_TILES[source]}: draw a smaller one.")
            return plan
    # the detail ring's own tiles, so the far ring leaves them out
    detail_keys = _keys(detail_box, DETAIL_ZOOM)
    union = _tile_box(detail_keys[0])
    for key in detail_keys:
        box = _tile_box(key)
        union = (min(union[0], box[0]), min(union[1], box[1]), max(union[2], box[2]), max(union[3], box[3]))
    plan.detail_box = union
    jobs = []
    for source, (box, zoom) in boxes.items():
        if source not in sources:
            continue
        for key in _keys(box, zoom):
            if source == "osm-far" and _inside(_tile_box(key), union):
                continue
            jobs.append(_Job(source, key, _distance(grid, _tile_box(key))))
    for name, row, column, block in blocks:
        jobs.append(_Job("worldcover", (name, row, column), _distance(grid, block)))
    jobs.sort(key=lambda job: (job.distance, SOURCES.index(job.source)))
    plan.jobs = jobs
    plan.tiles = len(jobs)
    if "overture" in sources:
        plan.overture_keys = frozenset(_keys(overture_box, DETAIL_ZOOM))
    return plan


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
    """What one build shares with the threads reading its tiles: the bytes read, and WorldCover's files."""

    def __init__(self, counted: Any) -> None:
        self.counted = counted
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
    body, _template = peaks.fetch_vector_tile(*key)
    reading.count(len(body or b""))
    _write(path, gzip.compress(body, 6) if body else b"")
    return body


#: Overture's footprints in one tile, packed: (lon, lat) points, each ring's size, each building's rings.
Packed = tuple[np.ndarray, np.ndarray, np.ndarray]


def _pack(found: list[buildings_model.Building]) -> Packed:
    rings = [ring for building in found for ring in building.rings]
    points = np.array([point for ring in rings for point in ring], dtype=np.float64).reshape(-1, 2)
    sizes = np.array([len(ring) for ring in rings], dtype=np.int32)
    return points, sizes, np.array([len(building.rings) for building in found], dtype=np.int32)


def _load_packed(path: Path) -> Packed | None:
    """A kept tile of footprints; None (and the file dropped) when it does not read."""
    try:
        with np.load(path) as kept:
            points, sizes, per = (np.asarray(kept[name]) for name in ("p", "r", "b"))
        if points.ndim != 2 or points.shape[1] != 2 or sizes.sum() != len(points) or per.sum() != len(sizes):
            raise ValueError("a footprint tile that does not add up")
    except _UNREADABLE:
        _drop(path)
        return None
    return points.astype(np.float64), sizes.astype(np.int32), per.astype(np.int32)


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
            packed = _pack(found)
            _keep_npz(path, p=packed[0], r=packed[1], b=packed[2])
            return packed
    packed = _pack(overture.fetch_tile(*key))
    _keep_npz(path, p=packed[0], r=packed[1], b=packed[2])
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


def _read_job(job: _Job, reading: _Reading) -> _Got:
    """One job's tile, from the disk or the network; a failure is said, never raised."""
    try:
        if job.source in ("osm", "osm-far"):
            return _Got(job, _read_openfreemap(job.key, reading))
        if job.source == "overture":
            return _Got(job, _read_overture(job.key, reading))
        if job.source == "base":
            return _Got(job, _read_base(job.key, reading))
        return _Got(job, _read_worldcover(job.key, reading))
    except Exception as exc:  # any failure is the same "not this tile" for the build
        logger.info("landmarks: %s tile %s: %s", job.source, job.key, exc)
        return _Got(job, error=str(exc) or type(exc).__name__)


# -- laying the tiles on the grid --------------------------------------------------------------


class Painter:
    """Lines and outlines in a tile's own fractions, or in degrees, drawn on a grid's cells: each cell
    `SUPERSAMPLE` pixels a side on a patch round the tile, then averaged into the share it holds. The stack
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

    def __init__(self, plan: _Plan, record: _Record, generation: int, cancel: threading.Event) -> None:
        super().__init__(plan.grid, plan.detail_box)
        self.plan, self.record, self.generation, self.cancel = plan, record, generation, cancel
        grid = self.grid
        shape = grid.shape
        self.kinds = set(plan.kinds)
        self.presence = {kind: np.zeros(shape, dtype=np.float32) for kind in plan.kinds}
        self.origin = {kind: np.zeros(shape, dtype=np.uint8) for kind in plan.kinds}
        self.osm_read = np.zeros(shape, dtype=bool)
        self.base_read = np.zeros(shape, dtype=bool)
        self.counts = np.zeros((5, *shape), dtype=np.uint16)  # WorldCover pixels, all then by class
        self.covers = {
            job.key: coverage.TileCover(job.key, _tile_box(job.key), self.cells(_tile_box(job.key)),
                                        near=job.key in plan.overture_keys)
            for job in plan.jobs if job.source == "osm"
        }
        self.points: dict[str, list[tuple[float, float, int]]] = {kind: [] for kind in g.POINT_KINDS}
        self.footprints: list[np.ndarray] = []
        self.osm_footprints: dict[Key, list[np.ndarray]] = {}
        self.overture_read: set[Key] = set()
        self.parcels: list[np.ndarray] = []
        self.credits: list[str] = []
        self.ok: Counter[str] = Counter()
        self.failed: Counter[str] = Counter()
        self.streak: Counter[str] = Counter()
        self.given_up: set[str] = set()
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
        ss = SUPERSAMPLE[key[0]]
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
        if not far:
            for rings, properties in mvt.read_polygons(body, "building"):
                if properties.get("hide_3d") in (True, 1):
                    continue
                clipped = osm_buildings.clip_rings(rings)
                if clipped:
                    buildings.append(clipped)

        canvases: dict[str, np.ndarray] = {}

        def canvas(kind: str) -> np.ndarray:
            if kind not in canvases:
                canvases[kind] = np.zeros(((rect[1] - rect[0]) * ss, (rect[3] - rect[2]) * ss), dtype=np.uint8)
            return canvases[kind]

        for (kind, thickness), lines in strokes.items():
            pixels, _ = self.split(lines, key, rect, ss)
            cv2.polylines(canvas(kind), pixels, False, 255, thickness, cv2.LINE_8, _SHIFT)
        for kind, polygons in fills.items():
            if kind in self.kinds:
                self.fill(canvas(kind), polygons, key, rect, ss)
        if buildings:
            count = self._osm_buildings(key, buildings, rect, ss,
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
                       rect: tuple[int, int, int, int], ss: int, target: np.ndarray | None) -> int:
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
        for outline in outlines:
            area = _area_m2(outline)
            if area < buildings_model.MIN_AREA:
                continue
            count += 1
            if keep and area >= FOOTPRINT_MIN_M2:
                if aside:
                    self.osm_footprints.setdefault(key, []).append(outline.astype(np.float32))
                elif len(self.footprints) < MAX_FOOTPRINTS:
                    self.footprints.append(outline.astype(np.float32))
        return count

    # -- Overture and WorldCover

    def _overture(self, key: Key, packed: Packed) -> None:
        points, sizes, per = packed
        cover = self.covers.get(key)
        if cover is not None:
            cover.all = len(per)
        self.overture_read.add(key)
        self.osm_footprints.pop(key, None)
        if "buildings" not in self.kinds or not len(per):
            return
        rect = self.patch(_tile_box(key))
        if rect is None:
            return
        ss = SUPERSAMPLE[DETAIL_ZOOM]
        canvas = np.zeros(((rect[1] - rect[0]) * ss, (rect[3] - rect[2]) * ss), dtype=np.uint8)
        pixels, metres = self.on_patch(points[:, 1], points[:, 0], rect, ss)
        cuts = np.cumsum(sizes)[:-1]
        rings_px, rings_m = np.split(pixels, cuts), np.split(metres, cuts)
        at = 0
        for count in per.tolist():
            cv2.fillPoly(canvas, rings_px[at:at + count], 255, cv2.LINE_8, _SHIFT)
            outline = rings_m[at]
            if len(self.footprints) < MAX_FOOTPRINTS and _area_m2(outline) >= FOOTPRINT_MIN_M2:
                self.footprints.append(outline.astype(np.float32))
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
        if CREDITS[credit] not in self.credits and (job.source != "worldcover" or got.value is not None):
            self.credits.append(CREDITS[credit])
        self._progress(1)

    def missing(self) -> list[str]:
        """The sources that could not be read, whole or in part, as the analyst is told."""
        part = {label: self.ok[label] > 0 for label in self.failed}
        if self.dense:
            part[LABELS["base"]] = True
        return [f"{label} (part of the area)" if some else label for label, some in part.items()]

    def run(self, pool: ThreadPoolExecutor, reading: _Reading) -> g.MapStack:
        """Read every tile, `WINDOW` ahead of the one being laid, in the plan's order; then finish."""
        pending: deque[Future[_Got]] = deque()
        try:
            for job in self.plan.jobs:
                if self.cancel.is_set():
                    raise _Cancelled()
                if LABELS[job.source] in self.given_up:
                    self._progress(1)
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

        for key, outlines in self.osm_footprints.items():
            if key not in self.overture_read:
                self.footprints.extend(outlines[:max(0, MAX_FOOTPRINTS - len(self.footprints))])

        reads = coverage.Reads(osm=self.osm_read, worldcover=worldcover, base=self.base_read, detail=self.detail)
        known = coverage.known_layers(shape, self.plan.kinds, list(self.covers.values()), reads)
        zeros = np.zeros(shape, dtype=np.float32)
        nothing = np.zeros(shape, dtype=np.uint8)
        presence, origin = dict(self.presence), dict(self.origin)
        for kind in g.KINDS:
            if kind not in self.kinds:
                presence[kind], known[kind], origin[kind] = zeros, zeros, nothing
        for layers in (presence, known, origin):
            for array in layers.values():
                array.setflags(write=False)
        return g.MapStack(
            grid=grid, presence=presence, known=known, origin=origin, points=points,
            footprints=self.footprints, parcels=self.parcels, credits=list(self.credits), missing=self.missing(),
        )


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
    generation: int = 0
    cancel: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None
    build: _Build | None = None


_lock = threading.Lock()
_records: OrderedDict[str, _Record] = OrderedDict()
# one area is laid at a time: a stack is hundreds of MB while it is made
_build_lock = threading.Lock()
_pool: ThreadPoolExecutor | None = None


def estimate(area: Sequence[tuple[float, float]], kinds: Sequence[str]) -> dict[str, Any]:
    """How much an area's map is, before any of it is read: the tiles, how many are on the disk already,
    and about how many MB the rest weigh. Reads the disk only. Raises ValueError on a malformed area."""
    plan = _plan(area, kinds)
    if plan.reason is not None:
        return {"tiles": plan.tiles, "cached": 0, "megabytes": 0.0, "too_big": True, "reason": plan.reason}
    cached = 0
    megabytes = 0.0
    for job in plan.jobs:
        if _cached(job):
            cached += 1
        else:
            megabytes += TILE_MB[job.source]
    return {"tiles": len(plan.jobs), "cached": cached, "megabytes": round(megabytes, 1), "too_big": False,
            "reason": None}


def _area_key(plan: _Plan) -> tuple[Any, ...]:
    return tuple((round(lat, 7), round(lon, 7)) for lat, lon in plan.area), plan.kinds


def prepare(area: Sequence[tuple[float, float]], kinds: Sequence[str]) -> str:
    """Start reading an area's map in the background; its id. The same area and kinds give the same id,
    read again only when its stack has left memory, failed or was cancelled (afresh each time). Raises
    ValueError on a malformed area or one too big (the reason `estimate` gives)."""
    plan = _plan(area, kinds)
    if plan.reason is not None:
        raise ValueError(plan.reason)
    key = _area_key(plan)
    with _lock:
        record = next((r for r in _records.values() if r.key == key), None)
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
        record.stack, record.covers, record.says = None, [], []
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
        _make_room()
        if _pool is None:
            _pool = ThreadPoolExecutor(max_workers=PARALLEL, thread_name_prefix="landmarks")
        pool = _pool
        plan = record.plan
    build = _Build(plan, record, generation, cancel)
    with _lock:
        if record.generation == generation:
            record.build = build
    stack = build.run(pool, _Reading(_counter(record, generation)))
    far = [kind for kind in plan.kinds if kind in coverage.FAR_NAMES]
    says = coverage.say(list(build.covers.values()), overture_asked=bool(plan.overture_keys),
                        far_kinds=far, far_km=DETAIL_MARGIN_M / 1000)
    coverage.remember(stack, says)
    with _lock:
        if record.generation != generation or cancel.is_set():
            return
        record.covers, record.says, record.missing = list(build.covers.values()), says, stack.missing
        if build.read_anything():
            record.state, record.stack = "done", stack
        else:
            record.state, record.reason = "failed", NOTHING_READ
        _records.move_to_end(record.id)
        _trim()


def _make_room() -> None:
    """Called with the lock held, before a build: what memory keeps, with the stack being made, stays
    within `STACKS_KEPT`."""
    kept = [r for r in _records.values() if r.stack is not None]
    for record in kept[:max(0, len(kept) - (STACKS_KEPT - 1))]:
        record.stack = None


def _trim() -> None:
    """Called with the lock held: the oldest stacks leave memory, then the oldest records."""
    kept = [r for r in _records.values() if r.stack is not None]
    for record in kept[:max(0, len(kept) - STACKS_KEPT)]:
        record.stack = None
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
        return {
            "id": record.id, "state": record.state, "tiles": len(record.plan.jobs), "done": record.done,
            "megabytes": round(record.received / 1e6, 1), "missing": list(record.missing),
            "reason": record.reason,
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
    and the tiles of each ring, OpenFreeMap's at zoom 14 then 12, Overture's infrastructure at 13.
    `generation` changes each time the area is read again."""

    grid: g.Grid
    detail_box: Box
    osm: tuple[Key, ...]
    far: tuple[Key, ...]
    base: tuple[Key, ...]
    generation: int


def area_tiles(prepared_id: str) -> AreaTiles | None:
    """The tiles a read area was laid from; None while it is read, or for an id unknown or failed."""
    with _lock:
        record = _records.get(prepared_id)
        if record is None or record.state != "done":
            return None
        plan, generation = record.plan, record.generation

    def keys(source: str) -> tuple[Key, ...]:
        return tuple(job.key for job in plan.jobs if job.source == source)

    return AreaTiles(plan.grid, plan.detail_box, keys("osm"), keys("osm-far"), keys("base"), generation)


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
    with _base_lock:
        _base_archive = None
