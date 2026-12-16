"""A road sweep: every piece of road in a province read against what a scene shows, the best few listed.

A program holding a video's scene (a winding dirt road, a few roofs, forested hills, a ridge) and no place yet
asks where in a very large area such a stretch of road runs. Every road OpenStreetMap draws there is cut into
pieces `SPACING_M` apart, each `length_m` long, and each piece is read against the scene:

| Asked | Read from | Can count against a place |
|---|---|---|
| `road.surface` | the road's `surface` or `tracktype`; else its class | when the map says it |
| `road.shape` | the piece's bends: its length over its chord, how far it turns | when the map draws it finely |
| `relief.kind`, `relief.on` | the terrain (Copernicus GLO-30), the ground round the piece | yes; flat ground is no ridge, slope nor valley, only unknown |
| `trees` | ESA WorldCover 2021, round the piece | yes |
| `buildings` | OpenStreetMap's buildings, then Overture's for the best places | only too many |
| `water`, `things` | OpenStreetMap's water and tagged things | never |

**A thing the map lacks never rules a place out.** A house nobody drew, a stream nobody traced, a mast nobody
tagged is said `unknown`, never `against`, and an unknown neither lowers a place nor breaks a tie against it:
only what the map holds, or what the terrain and the land cover measure everywhere, can contradict the scene.

**Ranked as Landmarks ranks.** The fewest things against first, then the most for: `score` is the share of
what was asked that fits (a near fit counted half) less two for each thing against, so one contradiction always
ranks a place under every place with none. A rank, not a probability. Neighbours on the same bend do not fill
the list: places are kept `APART_M` apart at least.

**Bounded.** The country packs are read once into road books (`roadbook.py`); the area is then read a chunk of
`CHUNK_DEG` at a time, each chunk's rasters let go before the next, and only its best places kept. Nothing
reaches the network unless the caller says so (`Download`): the terrain, WorldCover and Overture on `fetch`,
a pack only when the caller names the packs the estimate named, or allows them a weight.
"""

from __future__ import annotations

import math
import time
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from .. import cog, terrain, tiles
from . import data, pack, roadbook
from . import grid as g

#: The largest area swept, km², and its widest span, km: measured on three regions (docs/PROGRAMS.md).
AREA_MAX_KM2 = 120_000.0
SPAN_MAX_KM = 700.0
AREA_MIN_KM2 = 1.0
#: An area is measured as it is swept: on a raster of this many cells a side, a ring crossing itself counted
#: by the even-odd rule, as `finder.inside` reads it.
AREA_CELLS = 512
#: The area is read a chunk this many degrees a side at a time.
CHUNK_DEG = 0.25
#: A place every this many metres along a road, its road resampled every STEP_M.
SPACING_M = 100.0
STEP_M = 25.0
LENGTH_M = 300.0
#: A piece of road is said by this many points at most.
PIECE_POINTS = 13
#: Places listed stand this far apart at least, metres; each chunk keeps this many times the limit.
APART_M = 1_000.0
KEEP_PER_CHUNK = 3
#: The rasters a chunk is read on, metres a cell.
CELL_M = 25.0
RELIEF_CELL_M = 50.0
#: The ground round a place its relief is read over (radius), and its position on it (ridge, valley).
RELIEF_RADIUS_M = 1_500.0
POSITION_RADIUS_M = 400.0
#: How far past a chunk its terrain and its land cover are read.
RELIEF_MARGIN_M = RELIEF_RADIUS_M + 2 * RELIEF_CELL_M
TREES_MARGIN_M = 2 * 150.0
#: Ground rising less than this within POSITION_RADIUS_M is flat: no ridge, slope nor valley.
POSITION_FLAT_M = 8.0
#: Relief within RELIEF_RADIUS_M that each kind reaches, metres: flat below the first, mountains past the last.
RELIEF_KINDS = ("flat", "rolling", "hills", "mountains")
RELIEF_STEPS = (25.0, 100.0, 400.0)
#: The trees round a place are read this far about its middle, and their share says none, some or dense.
TREES_RADIUS_M = 150.0
TREES_KINDS = ("none", "some", "dense")
TREES_STEPS = (0.10, 0.50)
#: Buildings are counted this far about a place unless the scene says.
BUILDINGS_WITHIN_M = 150.0
#: A piece's shape: straight under the first sinuosity, winding past the second or past WINDING_TURN degrees
#: of turns a 100 m; bends between. A piece drawn with fewer than DRAWN_PER_KM nodes a km is too coarse to say
#: it is straight.
STRAIGHT_UNDER = 1.03
WINDING_OVER = 1.15
WINDING_TURN = 45.0
DRAWN_PER_KM = 10.0
#: WorldCover is read at its overview this many pixels to one (about 37 m), and Overture for the best places
#: this many times the limit, PARALLEL tiles at a time.
WC_FACTOR = 4
OVERTURE_SHARE = 2
PARALLEL = 4
#: What a download is said to weigh before it is read, MB (measured: a z12 terrain tile weighs 85 KB).
TERRAIN_TILE_MB = 0.085
WC_BLOCK_MB = 0.13
OVERTURE_TILE_MB = 0.3
#: The hosts a download reaches.
HOSTS = {
    "packs": pack.HOST, "terrain": "tiles.mapterhorn.com", "terrain_fallback": "s3.amazonaws.com",
    "trees": "esa-worldcover.s3.eu-central-1.amazonaws.com", "buildings": "tiles.overturemaps.org",
    "buildings_catalog": "stac.overturemaps.org",
}
#: Seconds the work takes, said before it runs (measured on one machine, docs/PROGRAMS.md): reading a pack
#: into its road book and its things a MB of pack, a chunk swept from the disk, a terrain tile or a WorldCover
#: block fetched, an Overture tile read with PARALLEL others.
BOOK_S_PER_MB = 0.2
THINGS_S_PER_MB = 0.06
CHUNK_S = 0.35
FETCH_S = 0.12
OVERTURE_S = 0.1
#: A region covering this share of the ground left is worth downloading.
SHARE_LEFT = 0.01


class Refused(Exception):
    """A sweep that cannot run as asked, and why (said as is)."""


# -- the scene ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Scene:
    surface: str = "any"
    shape: str = "any"
    length_m: float = LENGTH_M
    relief: str = "any"
    on: str = "any"
    buildings: tuple[int, int] | None = None
    buildings_within_m: float = BUILDINGS_WITHIN_M
    trees: str = "any"
    water_m: float | None = None
    things: tuple[tuple[str, float], ...] = ()

    @classmethod
    def of(cls, said: dict[str, Any]) -> Scene:
        road, relief, built = said.get("road") or {}, said.get("relief") or {}, said.get("buildings")
        water = said.get("water")
        return cls(
            surface=road.get("surface") or "any", shape=road.get("shape") or "any",
            length_m=float(road.get("length_m") or LENGTH_M),
            relief=relief.get("kind") or "any", on=relief.get("on") or "any",
            buildings=None if not built else (int(built.get("min") or 0), int(built["max"]) if built.get("max") is not None else 10**6),
            buildings_within_m=float((built or {}).get("within_m") or BUILDINGS_WITHIN_M),
            trees=said.get("trees") or "any",
            water_m=None if not water else float(water.get("within_m") or 200.0),
            things=tuple((str(one["tag"]), float(one.get("within_m") or 200.0)) for one in said.get("things") or ()),
        )

    def asked(self) -> int:
        """How many things the scene asks."""
        return sum([self.surface != "any", self.shape != "any", self.relief != "any", self.on != "any",
                    self.buildings is not None, self.trees != "any", self.water_m is not None]) + len(self.things)

    def reach(self) -> float:
        """The farthest past a place the scene looks, metres."""
        return max([RELIEF_RADIUS_M, self.buildings_within_m, self.water_m or 0.0, TREES_RADIUS_M,
                    *(within for _tag, within in self.things)])


@dataclass(frozen=True)
class Download:
    """What a sweep may fetch. `fetch`: the terrain, WorldCover and Overture's buildings. A pack only when
    `packs` names it (the ids the estimate gave, the choice made again before anything downloads and refused if
    it changed), or when the packs the area needs weigh `max_mb` at most."""

    fetch: bool = False
    packs: tuple[str, ...] | None = None
    max_mb: float | None = None

    @classmethod
    def of(cls, said: Any) -> Download:
        if isinstance(said, Download):
            return said
        if isinstance(said, dict):
            packs = said.get("packs")
            return cls(True, None if packs is None else tuple(str(one) for one in packs),
                       None if said.get("max_mb") is None else float(said["max_mb"]))
        return cls(bool(said))

    @property
    def packs_allowed(self) -> bool:
        return self.packs is not None or self.max_mb is not None


# -- the area -------------------------------------------------------------------------------


Box = tuple[float, float, float, float]


def _box(area: Sequence[tuple[float, float]]) -> Box:
    return (min(p[0] for p in area), min(p[1] for p in area), max(p[0] for p in area), max(p[1] for p in area))


def area_km2(area: Sequence[tuple[float, float]]) -> float:
    """The ground the sweep reads, km²: the area laid on a raster, a ring crossing itself filled by the
    even-odd rule as the sweep reads it (a bow tie is both its lobes)."""
    lats = np.array([p[0] for p in area])
    lons = np.array([p[1] for p in area])
    x, y = g.local(float(lats.mean()), float(lons.mean()), lats, lons)
    width, height = float(np.ptp(x)), float(np.ptp(y))
    if width <= 0 or height <= 0:
        return 0.0
    cells = np.zeros((AREA_CELLS, AREA_CELLS), dtype=np.uint8)
    ring = np.stack([(x - x.min()) / width * AREA_CELLS, (y.max() - y) / height * AREA_CELLS], axis=1)
    cv2.fillPoly(cells, [np.round(ring * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
    return float(cells.sum()) * width * height / AREA_CELLS**2 / 1e6


def check_area(area: Sequence[tuple[float, float]]) -> None:
    """Refuse an area too large or too small to sweep, or one across the antimeridian."""
    south, west, north, east = _box(area)
    if east - west > 180:
        raise Refused("An area across the antimeridian is swept as two.")
    size = area_km2(area)
    if size < AREA_MIN_KM2:
        raise Refused("The area is too small to sweep: draw one of a square kilometre at least.")
    if size > AREA_MAX_KM2:
        raise Refused(f"The area is {size:,.0f} km²: a sweep covers {AREA_MAX_KM2:,.0f} km² at the most.")
    middle = (south + north) / 2
    wide = max((north - south) * 111.32, (east - west) * 111.32 * math.cos(math.radians(middle)))
    if wide > SPAN_MAX_KM:
        raise Refused(f"The area spans {wide:,.0f} km: a sweep spans {SPAN_MAX_KM:,.0f} km at the most.")


def chunks(area: Sequence[tuple[float, float]]) -> list[Box]:
    """The chunks an area is read in, each meeting it."""
    from .. import finder

    south, west, north, east = _box(area)
    out = []
    for lat in np.arange(math.floor(south / CHUNK_DEG) * CHUNK_DEG, north, CHUNK_DEG):
        for lon in np.arange(math.floor(west / CHUNK_DEG) * CHUNK_DEG, east, CHUNK_DEG):
            box = (float(lat), float(lon), float(lat + CHUNK_DEG), float(lon + CHUNK_DEG))
            a, o = np.meshgrid(np.linspace(box[0], box[2], 6), np.linspace(box[1], box[3], 6))
            corners_in = any(box[0] <= p[0] <= box[2] and box[1] <= p[1] <= box[3] for p in area)
            if corners_in or finder.inside(area, a.ravel(), o.ravel()).any():
                out.append(box)
    return out


def _widen(box: Box, metres: float) -> Box:
    dlat = metres / 111_320.0
    dlon = metres / (111_320.0 * max(math.cos(math.radians((box[0] + box[2]) / 2)), 0.05))
    return box[0] - dlat, box[1] - dlon, box[2] + dlat, box[3] + dlon


# -- what is on the disk, and what a download would bring --------------------------------------------


def _terrain_keys(box: Box) -> list[tuple[int, int, int]]:
    z = terrain.PLANET_ZOOM
    x0, y0 = tiles.project(box[2], box[1], z)
    x1, y1 = tiles.project(box[0], box[3], z)
    return [(z, x, y) for x in range(int(x0), int(x1) + 1) for y in range(int(y0), int(y1) + 1)]


def _terrain_kept(key: tuple[int, int, int]) -> bool:
    return not isinstance(terrain._cached(*key), terrain._Miss)


WC_PER_DEGREE = data.WORLDCOVER_PER_DEGREE // WC_FACTOR
WC_SIDE = data.WORLDCOVER_DEGREES * WC_PER_DEGREE
WC_BLOCKS = -(-WC_SIDE // data.WORLDCOVER_BLOCK)


def _wc_keys(box: Box) -> list[tuple[str, int, int]]:
    """WorldCover's blocks at its overview over a box: (file, row, column)."""
    south, west, north, east = box
    side, per, block = data.WORLDCOVER_DEGREES, WC_PER_DEGREE, data.WORLDCOVER_BLOCK
    out = []
    for lat_sw in range(math.floor(south / side) * side, math.floor(north / side) * side + 1, side):
        for lon_sw in range(math.floor(west / side) * side, math.floor(east / side) * side + 1, side):
            top = lat_sw + side
            r0, r1 = (top - min(north, top)) * per, (top - max(south, lat_sw)) * per
            c0, c1 = (max(west, lon_sw) - lon_sw) * per, (min(east, lon_sw + side) - lon_sw) * per
            if r1 <= r0 or c1 <= c0:
                continue
            name = data.worldcover_name(lat_sw, lon_sw)
            for row in range(math.floor(r0 / block), min(math.ceil(r1 / block), WC_BLOCKS)):
                for column in range(math.floor(c0 / block), min(math.ceil(c1 / block), WC_BLOCKS)):
                    out.append((name, row, column))
    return out


def _wc_path(name: str, row: int, column: int) -> Any:
    return data.cache_dir() / "worldcover-overview" / name.removesuffix(".tif") / str(WC_FACTOR) / f"{row}_{column}.npz"


def _wc_kept(key: tuple[str, int, int]) -> bool:
    return data._absent_path(key[0]).exists() or _wc_path(*key).is_file()


# -- the packs ------------------------------------------------------------------------------


def _outlined(polygons: Any, box: Box) -> np.ndarray:
    """Where outlines (polygons of (lon, lat) rings) fall over a box, on `pack.SHARE_CELLS` cells a side."""
    covered = np.zeros((pack.SHARE_CELLS, pack.SHARE_CELLS), dtype=bool)
    for polygon in polygons or ():
        try:
            covered |= pack._mask([np.asarray(ring, dtype=np.float64).reshape(-1, 2) for ring in polygon], box)
        except (TypeError, ValueError):
            continue
    return covered


def _area_mask(area: Sequence[tuple[float, float]], box: Box) -> np.ndarray:
    return pack._mask([np.array([(lon, lat) for lat, lon in area], dtype=np.float64)], box)


def area_packs(area: Sequence[tuple[float, float]]) -> list[dict[str, Any]]:
    """The packs on the disk whose outline meets the area itself, not only its box: no road book is made for a
    country the area only skirts."""
    box = pack._area_box(area)
    inside = _area_mask(area, box)
    return [meta for meta in pack._area_packs(_box(area)) if (_outlined(meta.get("outline"), box) & inside).any()]


@dataclass
class Choice:
    """The packs the area still needs: `packs` [{id, name, megabytes, too_big}] to download, the deepest and
    smallest first; `unknown` the regions covering ground left whose size was never read (no choice is made
    then); `left` whether ground stays uncovered once they are in (a pack too big, or none listed)."""

    packs: list[dict[str, Any]] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    left: bool = False

    def ids(self) -> list[str]:
        return sorted(one["id"] for one in self.packs if not one["too_big"])

    def megabytes(self) -> float:
        return round(sum(float(one["megabytes"] or 0) for one in self.packs if not one["too_big"]), 1)


def _family(region: Any, regions: dict[str, Any]) -> set[str]:
    """A region's ancestors and itself; its descendants are found by theirs."""
    out, up = {region.id}, region.parent
    while up is not None and up in regions and up not in out:
        out.add(up)
        up = regions[up].parent
    return out


def wanted(area: Sequence[tuple[float, float]], kept: Sequence[dict[str, Any]]) -> Choice:
    """The packs for the ground no pack kept covers, from Geofabrik's list and the sizes on the disk. Single
    countries and their regions before an extract spanning several (Alps, DACH): a region whose part of that
    ground two others share between them, each holding some the other lacks, spans several. Then the deepest
    first, then the smallest. Each is taken only while it covers ground none taken before it does. No choice is
    made while a region covering that ground has no size read: one cannot weigh what is not said."""
    regions = pack.regions() or {}
    box = pack._area_box(area)
    left = _area_mask(area, box)
    whole = max(int(left.sum()), 1)
    for meta in kept:
        left &= ~_outlined(meta.get("outline"), box)
    if left.sum() < SHARE_LEFT * whole:
        return Choice()
    if not regions:
        return Choice(left=True)
    sizes = pack._sizes()
    taken = {str(meta.get("id")) for meta in kept}
    found = [regions[ident] for ident in pack.shares(area, regions)
             if regions[ident].depth >= 1 and ident not in taken]
    masks = {region.id: _outlined(region.polygons, box) & left for region in found}
    found = [region for region in found if masks[region.id].sum() >= SHARE_LEFT * whole]
    families = {region.id: _family(region, regions) for region in found}

    def spans_several(region: Any) -> bool:
        own = masks[region.id]
        others = [masks[o.id] & own for o in found
                  if o.id != region.id and o.id not in families[region.id] and region.id not in families[o.id]]
        return any(((a & ~b).sum() >= SHARE_LEFT * whole) and ((b & ~a).sum() >= SHARE_LEFT * whole)
                   for i, a in enumerate(others) for b in others[i + 1:])

    unknown = [region.name for region in found if region.id not in sizes]
    if unknown:
        return Choice(unknown=sorted(unknown), left=True)
    # weighed before the sort: a list being sorted reads as empty to the key that looks at it
    several = {region.id: spans_several(region) for region in found}
    found.sort(key=lambda region: (several[region.id], -region.depth, sizes[region.id]["bytes"]))
    out = []
    for region in found:
        size = sizes[region.id]["bytes"]
        if size > pack.PACK_MAX_BYTES or (left & masks[region.id]).sum() < SHARE_LEFT * whole:
            continue
        out.append({"id": region.id, "name": region.name, "megabytes": round(size / 1e6, 1), "too_big": False})
        left &= ~masks[region.id]
    return Choice(out, [], bool(left.sum() >= SHARE_LEFT * whole))


def read_sizes(area: Sequence[tuple[float, float]]) -> None:
    """On the caller's ask: Geofabrik's list read again when it is older than `pack.LIST_DAYS`, and the size of
    every region the area's ground may need read (one HEAD each). `Refused` when Geofabrik cannot be read."""
    try:
        with pack._client() as client:
            age = pack._age_days(pack._list_path())
            if pack.regions() is None or age is None or age > pack.LIST_DAYS:
                pack.refresh_list(client)
            regions = pack.regions() or {}
            asked = [ident for ident in pack.shares(area, regions) if regions[ident].depth >= 1]
            pack._measure(client, asked, regions)
    except pack.Unavailable as exc:
        raise Refused(str(exc)) from exc
    except OSError as exc:
        raise Refused("Geofabrik's list could not be kept on the disk.") from exc


def _pack_refusal(choice: Choice, download: Download, kept: Sequence[dict[str, Any]], checked: bool) -> str | None:
    """Why the packs as they stand stop a sweep, or None."""
    if choice.unknown:
        if checked:
            return f"Geofabrik did not say the size of {', '.join(choice.unknown)}: try again."
        return (f"The size of {', '.join(choice.unknown)} is not known yet: estimate with check to read Geofabrik's "
                "list and sizes.")
    if download.packs is not None and sorted(download.packs) != choice.ids():
        return (f"The packs this area needs are {', '.join(choice.ids()) or 'none'}, not "
                f"{', '.join(sorted(download.packs)) or 'none'}: estimate again.")
    if download.max_mb is not None and choice.megabytes() > download.max_mb:
        return (f"The packs this area needs weigh {choice.megabytes():,.0f} MB "
                f"({', '.join(one['name'] for one in choice.packs)}), past the {download.max_mb:,.0f} MB allowed.")
    if not kept and not (download.packs_allowed and choice.packs):
        if choice.packs:
            return (f"No OpenStreetMap pack of this area is on the disk: sweep with download "
                    f"{{\"packs\": {choice.ids()}}} to fetch {choice.megabytes():,.0f} MB.")
        return "No OpenStreetMap pack of this area is on the disk, and Geofabrik's list names none to fetch."
    return None


def _ranked_here(p: Pieces, box: Box, area: Sequence[tuple[float, float]], scene: Scene) -> np.ndarray:
    """The pieces a chunk ranks: those whose place lies in the chunk and in the area, only paved ones when the
    scene asks a paved road."""
    from .. import finder

    inside = (p.lat >= box[0]) & (p.lat < box[2]) & (p.lon >= box[1]) & (p.lon < box[3])
    inside &= finder.inside(area, p.lat, p.lon)
    if scene.surface == "paved":
        inside &= roadbook.PAVING[p.surface.astype(np.int64)] >= 0
    return np.asarray(inside)


def _chunks_read(area: Sequence[tuple[float, float]], scene: Scene, kept: list[dict[str, Any]],
                 boxes: list[Box]) -> list[Box]:
    """The chunks whose relief and trees a sweep reads: those holding a piece it ranks (`run`). Told from the books
    when every pack's is on the disk, else every chunk. A chunk with none (desert, sea, bare mountain) is never
    read, so its terrain is no download: counted, the estimate never came down to nothing after a sweep that
    fetched all it needed. Only a chunk with something missing is looked at, which keeps the estimate quick."""
    books = [roadbook.opened(meta) for meta in kept]
    if not kept or any(one is None for one in books):
        return boxes
    held = [one for one in books if one is not None]
    out = []
    for box in boxes:
        widened = _widen(box, RELIEF_MARGIN_M)
        if all(_terrain_kept(key) for key in _terrain_keys(widened)) and (
                scene.trees == "any" and scene.water_m is None
                or all(_wc_kept(key) for key in _wc_keys(_widen(box, TREES_MARGIN_M)))):
            out.append(box)
            continue
        roads = roadbook.roads_in(held, _widen(box, scene.length_m))
        if not len(roads):
            continue
        grid = _grid_for(_widen(box, scene.reach()))
        if _ranked_here(pieces(roads, grid.lat0, grid.lon0, scene.length_m), box, area, scene).any():
            out.append(box)
    return out


def estimate(area: Sequence[tuple[float, float]], scene: Scene, limit: int, download: Any = False,
             check: bool = False) -> dict[str, Any]:
    """What a sweep of the area needs: what is on the disk, what a download would bring (MB, hosts), about how
    long, and `refused` with the reason when it cannot run as asked. From the disk alone, unless `check` asks
    Geofabrik's list and the packs' sizes to be read."""
    check_area(area)
    asked = Download.of(download)
    if check:
        read_sizes(area)
    kept = area_packs(area)
    choice = wanted(area, kept)
    packs_out = [{"id": meta["id"], "name": meta.get("name"), "on_disk": True, "read": roadbook.is_read(meta),
                  "megabytes": round(float(meta.get("bytes", 0)) / 1e6, 1)} for meta in kept]
    packs_out += [{**one, "on_disk": False, "read": False} for one in choice.packs]
    boxes = chunks(area)
    read = _chunks_read(area, scene, kept, boxes)
    terrain_keys = sorted({key for box in read for key in _terrain_keys(_widen(box, RELIEF_MARGIN_M))})
    terrain_kept = sum(_terrain_kept(key) for key in terrain_keys)
    wc_keys = sorted({key for box in read for key in _wc_keys(_widen(box, TREES_MARGIN_M))}) \
        if scene.trees != "any" or scene.water_m is not None else []
    wc_kept = sum(_wc_kept(key) for key in wc_keys)
    overture = OVERTURE_SHARE * limit if scene.buildings is not None else 0
    fetch_mb = (len(terrain_keys) - terrain_kept) * TERRAIN_TILE_MB + (len(wc_keys) - wc_kept) * WC_BLOCK_MB \
        + overture * OVERTURE_TILE_MB
    unread_mb = sum(float(one["megabytes"] or 0) for one in packs_out if not one["read"])
    tags = [tag for tag, _within in scene.things]
    things_mb = sum(float(one["megabytes"] or 0) for one in packs_out) if tags else 0.0
    fetched = (len(terrain_keys) - terrain_kept) + (len(wc_keys) - wc_kept)
    seconds = unread_mb * BOOK_S_PER_MB + things_mb * THINGS_S_PER_MB + len(boxes) * CHUNK_S + fetched * FETCH_S \
        + overture * OVERTURE_S
    return {
        "area_km2": round(area_km2(area), 1),
        "chunks": len(boxes),
        "packs": packs_out,
        "packs_to_download": choice.ids(),
        "packs_unknown_size": choice.unknown,
        "ground_without_pack": choice.left,
        "list_kept": pack.regions() is not None,
        "terrain": {"tiles": len(terrain_keys), "on_disk": terrain_kept},
        "trees": {"blocks": len(wc_keys), "on_disk": wc_kept},
        "buildings": {"overture_tiles_at_most": overture},
        "download_mb": round(choice.megabytes() + fetch_mb, 1),
        "hosts": sorted({HOSTS["packs"], HOSTS["terrain"], HOSTS["terrain_fallback"]}
                        | ({HOSTS["trees"]} if wc_keys else set())
                        | ({HOSTS["buildings"], HOSTS["buildings_catalog"]} if overture else set())),
        "seconds": round(seconds),
        "refused": _pack_refusal(choice, asked, kept, check),
    }


# -- reading what is needed -------------------------------------------------------------------


Told = Callable[[str, float], None]
Stopping = Callable[[], bool]


def _packs(area: Sequence[tuple[float, float]], download: Download, told: Told,
           stopping: Stopping) -> tuple[list[dict[str, Any]], Choice]:
    """The packs covering the area on the disk, those it lacks downloaded first when the caller allows them; and
    what it still lacks."""
    kept = area_packs(area)
    if download.packs_allowed:
        told("Reading Geofabrik's list and the packs' sizes", 0.0)
        read_sizes(area)
        choice = wanted(area, kept)
        refused = _pack_refusal(choice, download, kept, True)
        if refused is not None:
            raise Refused(refused)
        for one in choice.packs:
            _download(one, told, stopping)
        kept = area_packs(area)
    choice = wanted(area, kept)
    if not kept:
        raise Refused(_pack_refusal(choice, download, kept, False)
                      or "No OpenStreetMap pack of this area is on the disk.")
    return kept, choice


def _download(one: dict[str, Any], told: Told, stopping: Stopping) -> None:
    told(f"Downloading the {one['name']} pack ({one['megabytes']} MB)", 0.0)
    try:
        pack.start(one["id"])
    except pack.Refused as exc:
        raise Refused(f"The {one['name']} pack could not be downloaded: {exc}") from exc
    while True:
        state = pack.pack_state(one["id"])
        if state["state"] != "downloading":
            break
        if stopping():
            pack.cancel(one["id"])
            raise InterruptedError("cancelled")
        progress = state.get("progress") or {}
        told(f"Downloading the {one['name']} pack", progress.get("bytes", 0) / max(progress.get("total", 1), 1))
        time.sleep(0.2)
    if state["state"] != "kept":
        raise Refused(f"The {one['name']} pack could not be downloaded: {state.get('reason') or 'try again'}")


def _wc_block(key: tuple[str, int, int], download: bool, files: dict[str, Any], counted: list[int]) -> np.ndarray | None:
    """One WorldCover block at the overview, from the disk or, downloading, from the bucket; None when not had."""
    name, row, column = key
    if data._absent_path(name).exists():
        return np.zeros((0, 0), dtype=np.uint8)
    path = _wc_path(*key)
    if path.is_file():
        try:
            with np.load(path) as kept:
                return np.asarray(kept["c"])
        except (OSError, ValueError, KeyError):
            path.unlink(missing_ok=True)
    if not download:
        return None
    if name not in files:
        reading = data._Reading(lambda size: counted.__setitem__(0, counted[0] + size))
        try:
            files[name] = cog.GeoTiff(data._range_reader(name, reading), pixel=WC_FACTOR / data.WORLDCOVER_PER_DEGREE)
        except data._Absent:
            data._write(data._absent_path(name), b"")
            files[name] = None
        except (OSError, ValueError):
            files[name] = None
    tiff = files[name]
    if tiff is None:
        return None if not data._absent_path(name).exists() else np.zeros((0, 0), dtype=np.uint8)
    block = data.WORLDCOVER_BLOCK
    x0, y0 = column * block, row * block
    try:
        found = tiff.window(0, x0, y0, min(x0 + block, tiff.width), min(y0 + block, tiff.height))
    except (OSError, ValueError):
        return None
    with tiff._lock:
        tiff._cache.clear()
    data._keep_npz(path, c=found)
    return np.asarray(found)


def _worldcover(box: Box, download: bool, files: dict[str, Any], counted: list[int]) -> tuple[np.ndarray, int, int, int]:
    """WorldCover's classes over a box at the overview, as one raster (0 where not had), its first global row and
    column, and how many blocks were not had."""
    per = WC_PER_DEGREE
    r0, r1 = math.floor((90 - box[2]) * per), math.ceil((90 - box[0]) * per)
    c0, c1 = math.floor((box[1] + 180) * per), math.ceil((box[3] + 180) * per)
    out = np.zeros((r1 - r0, c1 - c0), dtype=np.uint8)
    missing = 0
    block = data.WORLDCOVER_BLOCK
    for key in _wc_keys(box):
        found = _wc_block(key, download, files, counted)
        if found is None:
            missing += 1
            continue
        if not found.size:
            continue
        lat_sw, lon_sw = data._corner(key[0])
        gr = round((90 - lat_sw - data.WORLDCOVER_DEGREES) * per) + key[1] * block
        gc = round((lon_sw + 180) * per) + key[2] * block
        a0, a1 = max(gr, r0), min(gr + found.shape[0], r1)
        b0, b1 = max(gc, c0), min(gc + found.shape[1], c1)
        if a1 > a0 and b1 > b0:
            out[a0 - r0:a1 - r0, b0 - c0:b1 - c0] = found[a0 - gr:a1 - gr, b0 - gc:b1 - gc]
    return out, r0, c0, missing


# -- one chunk ----------------------------------------------------------------------------------


@dataclass
class Pieces:
    """The places along the roads of a chunk: where each stands, which way its road runs, how it bends."""

    lat: np.ndarray
    lon: np.ndarray
    x: np.ndarray
    y: np.ndarray
    bearing: np.ndarray
    sinuosity: np.ndarray
    turning: np.ndarray  # degrees a 100 m
    drawn: np.ndarray  # nodes a km
    kind: np.ndarray
    surface: np.ndarray
    lo: np.ndarray  # the piece's resampled points, from lo to hi
    hi: np.ndarray
    samples: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))

    def take(self, rows: np.ndarray) -> Pieces:
        """These places only; the resampled roads they index stay whole."""
        return Pieces(self.lat[rows], self.lon[rows], self.x[rows], self.y[rows], self.bearing[rows],
                      self.sinuosity[rows], self.turning[rows], self.drawn[rows], self.kind[rows], self.surface[rows],
                      self.lo[rows], self.hi[rows], self.samples)


def pieces(roads: roadbook.Roads, lat0: float, lon0: float, length_m: float) -> Pieces:
    """Every road cut into places SPACING_M apart, each read over `length_m` of its road (vectorised: the roads
    laid end to end with a gap between them, resampled every STEP_M)."""
    pts = roads.points.astype(np.float64) * 1e-7
    x, y = g.local(lat0, lon0, pts[:, 0], pts[:, 1])
    start = roads.start
    counts = np.diff(start)
    road_of = np.repeat(np.arange(len(roads)), counts)
    seg = np.hypot(np.diff(x), np.diff(y))
    seg[np.diff(road_of) != 0] = 0.0
    along = np.concatenate([[0.0], np.cumsum(seg)])
    length = along[start[1:] - 1] - along[start[:-1]] if len(roads) else np.zeros(0)
    # each road's own arc, laid after the ones before with a gap so that no sample falls between two roads
    gap = 1_000.0
    offset = np.concatenate([[0.0], np.cumsum(length + gap)])[:-1]
    global_along = along - along[start[:-1]][road_of] + offset[road_of] if len(roads) else along
    steps = np.floor(length / STEP_M).astype(np.int64) + 1
    sample_road = np.repeat(np.arange(len(roads)), steps)
    first = np.concatenate([[0], np.cumsum(steps)])[:-1]
    k = np.arange(int(steps.sum())) - np.repeat(first, steps)
    at = offset[sample_road] + k * STEP_M
    sx, sy = np.interp(at, global_along, x), np.interp(at, global_along, y)
    heading = np.arctan2(np.diff(sx), np.diff(sy))
    turn = np.abs((np.diff(heading) + math.pi) % (2 * math.pi) - math.pi)
    turn[(sample_road[1:-1] != sample_road[:-2]) | (sample_road[1:-1] != sample_road[2:])] = 0.0
    turned = np.concatenate([[0.0, 0.0], np.cumsum(turn)])
    half = max(1, int(round(length_m / 2 / STEP_M)))
    every = max(1, int(round(SPACING_M / STEP_M)))
    centre = np.flatnonzero((k % every == 0) & (steps[sample_road] >= 3))
    road = sample_road[centre]
    lo = np.maximum(centre - half, first[road])
    hi = np.minimum(centre + half, first[road] + steps[road] - 1)
    arc = (hi - lo) * STEP_M
    chord = np.hypot(sx[hi] - sx[lo], sy[hi] - sy[lo])
    sinuosity = arc / np.maximum(chord, 1e-6)
    turning = (turned[hi] - turned[np.minimum(lo + 1, hi)]) * 180 / math.pi / np.maximum(arc / 100.0, 1e-6)
    ahead = np.minimum(centre + 1, hi)
    behind = np.maximum(centre - 1, lo)
    bearing = np.degrees(np.arctan2(sx[ahead] - sx[behind], sy[ahead] - sy[behind])) % 180.0
    node_at = np.searchsorted(global_along, [offset[road] + (lo - first[road]) * STEP_M,
                                             offset[road] + (hi - first[road]) * STEP_M])
    drawn = (node_at[1] - node_at[0] + 1) / np.maximum(arc / 1000.0, 1e-6)
    lat, lon = g.from_local(lat0, lon0, sx[centre], sy[centre])
    return Pieces(np.asarray(lat), np.asarray(lon), sx[centre], sy[centre], bearing, sinuosity, turning, drawn,
                  roads.kind[road], roads.surface[road], lo, hi, np.stack([sx, sy], axis=1))


@dataclass
class Rasters:
    """What a chunk's places are read against, on one grid of CELL_M about its middle."""

    lat0: float
    lon0: float
    x0: float
    y0: float
    shape: tuple[int, int]

    def cell(self, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        col = np.clip(((x - self.x0) / CELL_M).astype(np.int64), 0, self.shape[1] - 1)
        row = np.clip(((self.y0 - y) / CELL_M).astype(np.int64), 0, self.shape[0] - 1)
        return row, col


def _grid_for(box: Box) -> Rasters:
    lat0, lon0 = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
    xs, ys = g.local(lat0, lon0, np.array([box[0], box[2]]), np.array([box[1], box[3]]))
    x0, x1, y0, y1 = float(xs.min()), float(xs.max()), float(ys.min()), float(ys.max())
    return Rasters(lat0, lon0, x0, y1, (int((y1 - y0) / CELL_M) + 1, int((x1 - x0) / CELL_M) + 1))


def _count_within(points: np.ndarray, grid: Rasters, radius: float, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """How many of the points (lat, lon in 1e-7 degrees) stand within `radius` of each place: counted on the
    grid in a square of the disc's area."""
    counts = np.zeros(grid.shape, dtype=np.int32)
    if len(points):
        px, py = g.local(grid.lat0, grid.lon0, points[:, 0] * 1e-7, points[:, 1] * 1e-7)
        row, col = grid.cell(np.asarray(px), np.asarray(py))
        np.add.at(counts, (row, col), 1)
    total = np.pad(counts.cumsum(axis=0, dtype=np.int64).cumsum(axis=1), ((1, 0), (1, 0)))
    half = max(1, int(round(radius * math.sqrt(math.pi) / 2 / CELL_M)))
    row, col = grid.cell(x, y)
    r0, r1 = np.clip(row - half, 0, grid.shape[0]), np.clip(row + half + 1, 0, grid.shape[0])
    c0, c1 = np.clip(col - half, 0, grid.shape[1]), np.clip(col + half + 1, 0, grid.shape[1])
    return np.asarray(total[r1, c1] - total[r0, c1] - total[r1, c0] + total[r0, c0])


def _distance_to(lines: Sequence[np.ndarray], outlines: Sequence[np.ndarray], spots: np.ndarray, grid: Rasters,
                 x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """How far each place stands from the nearest of the things drawn, metres (on the grid; inf for none)."""
    mask = np.full(grid.shape, 255, dtype=np.uint8)

    def laid(points: np.ndarray) -> np.ndarray:
        px, py = g.local(grid.lat0, grid.lon0, points[:, 0] * 1e-7, points[:, 1] * 1e-7)
        return np.stack([(np.asarray(px) - grid.x0) / CELL_M, (grid.y0 - np.asarray(py)) / CELL_M], axis=1)

    drawn = False
    for line in lines:
        if len(line) >= 2:
            cv2.polylines(mask, [np.round(laid(line) * 8).astype(np.int32)], False, 0, 1, cv2.LINE_8, 3)
            drawn = True
    for ring in outlines:
        if len(ring) >= 3:
            cv2.fillPoly(mask, [np.round(laid(ring) * 8).astype(np.int32)], 0, cv2.LINE_8, 3)
            drawn = True
    if len(spots):
        at = np.round(laid(spots)).astype(np.int64)
        inside = (at[:, 0] >= 0) & (at[:, 0] < grid.shape[1]) & (at[:, 1] >= 0) & (at[:, 1] < grid.shape[0])
        mask[at[inside, 1], at[inside, 0]] = 0
        drawn = drawn or bool(inside.any())
    if not drawn or mask.min() > 0:  # nothing, or nothing that falls on the grid
        return np.full(len(x), np.inf)
    distance = cv2.distanceTransform(mask, cv2.DIST_L2, 5) * CELL_M
    row, col = grid.cell(x, y)
    return np.asarray(distance[row, col])


def _relief(box: Box, x: np.ndarray, y: np.ndarray, lat0: float, lon0: float, download: bool,
            missing: set[tuple[int, int, int]]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The relief within RELIEF_RADIUS_M of each place (metres), its share of the way up the ground within
    POSITION_RADIUS_M, the ground's height there, and whether the terrain was had."""

    def fetch(z: int, tx: int, ty: int) -> terrain.Fetched | None:
        cached = terrain._cached(z, tx, ty)
        if not isinstance(cached, terrain._Miss):
            return cached
        if download:
            try:
                return terrain.tile(z, tx, ty)
            except terrain.TerrainUnavailable:
                pass  # not to be had just now: read as missing, said in the coverage
        missing.add((z, tx, ty))
        return None

    sampler = terrain.Sampler(fetch=fetch, keep=64, plates=True)
    xs, ys = g.local(lat0, lon0, np.array([box[0], box[2]]), np.array([box[1], box[3]]))
    gx = np.arange(float(xs.min()), float(xs.max()) + RELIEF_CELL_M, RELIEF_CELL_M)
    gy = np.arange(float(ys.max()), float(ys.min()) - RELIEF_CELL_M, -RELIEF_CELL_M)
    mx, my = np.meshgrid(gx, gy)
    lats, lons = g.from_local(lat0, lon0, mx, my)
    heights = np.asarray(sampler.heights(lats, lons, terrain.PLANET_ZOOM), dtype=np.float32)
    held = np.ones(heights.shape, dtype=bool)
    if missing:
        px, py = terrain._pixels(np.asarray(lats), np.asarray(lons), terrain.PLANET_ZOOM)
        keys = (px.astype(np.int64) >> 9, py.astype(np.int64) >> 9)
        for _z, tx, ty in missing:
            held &= ~((keys[0] == tx) & (keys[1] == ty))

    def window(radius: float) -> np.ndarray:
        side = 2 * int(round(radius / RELIEF_CELL_M)) + 1
        return cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (side, side))

    wide = window(RELIEF_RADIUS_M)
    near = window(POSITION_RADIUS_M)
    relief = cv2.dilate(heights, wide) - cv2.erode(heights, wide)
    low, high = cv2.erode(heights, near), cv2.dilate(heights, near)
    span = high - low
    share = np.where(span >= POSITION_FLAT_M, (heights - low) / np.maximum(span, 1e-6), np.nan)
    col = np.clip(np.round((x - gx[0]) / RELIEF_CELL_M).astype(np.int64), 0, len(gx) - 1)
    row = np.clip(np.round((gy[0] - y) / RELIEF_CELL_M).astype(np.int64), 0, len(gy) - 1)
    # a place is read only where the terrain was had all round it
    whole = cv2.erode(held.astype(np.uint8), wide).astype(bool)
    return relief[row, col], share[row, col], heights[row, col], whole[row, col]


def _trees(raster: np.ndarray, r0: int, c0: int, lat: np.ndarray,
           lon: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """The share of trees, of built-up land and of water within TREES_RADIUS_M of each place, and whether
    WorldCover was had there."""
    per = WC_PER_DEGREE
    middle = float(np.mean(lat)) if len(lat) else 0.0
    ky = max(1, int(round(2 * TREES_RADIUS_M / (111_320.0 / per))))
    kx = max(1, int(round(2 * TREES_RADIUS_M / (111_320.0 * math.cos(math.radians(middle)) / per))))
    had = (raster > 0).astype(np.float32)
    count = np.maximum(cv2.blur(had, (kx, ky)), 1e-6)
    row = np.clip(((90 - lat) * per).astype(np.int64) - r0, 0, raster.shape[0] - 1)
    col = np.clip(((lon + 180) * per).astype(np.int64) - c0, 0, raster.shape[1] - 1)

    def share(*classes: int) -> np.ndarray:
        found = np.isin(raster, classes).astype(np.float32)
        return np.asarray((cv2.blur(found, (kx, ky)) / count)[row, col])

    return share(10, 95), share(50), share(80), np.asarray(count[row, col] > 0.5)


# -- reading a place against the scene ---------------------------------------------------------------

FOR, HALF, AGAINST, UNKNOWN = 2, 1, -1, 0
#: Where a place stands on the ground round it: the position read, or flat ground.
RIDGE, SLOPE, VALLEY, FLAT = 0, 1, 2, 3


def _ordinal(value: np.ndarray, steps: Sequence[float]) -> np.ndarray:
    return np.searchsorted(np.asarray(steps), value, side="right")


def position_of(share: np.ndarray) -> np.ndarray:
    """A ridge in the top quarter of the ground round, a valley in the bottom one, a slope between; flat ground
    (no share: it rises less than `POSITION_FLAT_M`) is none of them."""
    return np.where(np.isnan(share), FLAT, np.where(share >= 0.75, RIDGE, np.where(share <= 0.25, VALLEY, SLOPE)))


def _states(scene: Scene, p: Pieces, n: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    count = len(p.lat)
    out: dict[str, np.ndarray] = {}
    if scene.surface != "any":
        paving = roadbook.PAVING[p.surface.astype(np.int64)]
        by_class = np.where(np.isin(p.kind, [roadbook.CLASSES.index(c) for c in ("motorway", "trunk", "primary")]), 1,
                            np.where(p.kind == roadbook.TRACK, -1, 0))
        want = 1 if scene.surface == "paved" else -1
        out["surface"] = np.where(paving == want, FOR, np.where(paving == -want, AGAINST,
                                  np.where(by_class == want, HALF, UNKNOWN)))
    if scene.shape != "any":
        winding = (p.sinuosity >= WINDING_OVER) | (p.turning >= WINDING_TURN)
        straight = (p.sinuosity < STRAIGHT_UNDER) & (p.turning < WINDING_TURN / 3)
        fine = p.drawn >= DRAWN_PER_KM
        if scene.shape == "straight":
            state = np.where(straight & fine, FOR, np.where(winding, AGAINST, np.where(straight, UNKNOWN, HALF)))
        elif scene.shape == "winding":
            state = np.where(winding, FOR, np.where(straight & fine, AGAINST, np.where(fine, HALF, UNKNOWN)))
        else:
            state = np.where(~winding & ~straight, FOR, np.where(winding, HALF, np.where(fine, AGAINST, UNKNOWN)))
        out["shape"] = state
    had = n["relief_had"]
    if scene.relief != "any":
        kind = _ordinal(n["relief_m"], RELIEF_STEPS)
        apart = np.abs(kind - RELIEF_KINDS.index(scene.relief))
        out["relief"] = np.where(~had, UNKNOWN, np.where(apart == 0, FOR, np.where(apart == 1, HALF, AGAINST)))
    if scene.on != "any":
        place = position_of(n["position"])
        apart = np.abs(place - ("ridge", "slope", "valley").index(scene.on))
        out["on"] = np.where(~had | (place == FLAT), UNKNOWN, np.where(apart == 0, FOR, np.where(apart == 1, HALF, AGAINST)))
    if scene.trees != "any":
        kind = _ordinal(n["trees"], TREES_STEPS)
        apart = np.abs(kind - TREES_KINDS.index(scene.trees))
        out["trees"] = np.where(~n["trees_had"], UNKNOWN, np.where(apart == 0, FOR, np.where(apart == 1, HALF, AGAINST)))
    if scene.buildings is not None:
        out["buildings"] = buildings_state(n["buildings"], scene.buildings)
    if scene.water_m is not None:
        near = (n["water_m"] <= scene.water_m) | (n["water_share"] > 0)
        out["water"] = np.where(near, FOR, UNKNOWN)
    for k, (_tag, within) in enumerate(scene.things):
        out[f"thing{k}"] = np.where(n[f"thing{k}"] <= within, FOR, UNKNOWN)
    for key in list(out):
        out[key] = np.asarray(out[key], dtype=np.int8).reshape(count)
    return out


def buildings_state(houses: np.ndarray, asked: tuple[int, int]) -> np.ndarray:
    """More buildings mapped than asked counts against; as many as asked for, one at least; fewer, none
    included, is unknown: the map may lack them."""
    low, high = asked
    houses = np.asarray(houses)
    return np.where(houses > high, AGAINST, np.where((houses >= max(low, 1)), FOR, UNKNOWN))


def score_of(states: dict[str, np.ndarray], asked: int) -> np.ndarray:
    """The share of what is asked that fits (a near fit counted half), less two for each thing against: fewer
    contradictions always come first, then more that fits. Unknowns count nothing."""
    if not states:
        return np.zeros(0)
    stack = np.stack(list(states.values()))
    good = (stack == FOR).sum(axis=0) + 0.5 * (stack == HALF).sum(axis=0)
    bad = (stack == AGAINST).sum(axis=0)
    return good / max(asked, 1) - 2.0 * bad


_KIND_NAMES = {i: name for i, name in enumerate(roadbook.CLASSES)}
_POSITIONS = {RIDGE: "a ridge", SLOPE: "a slope", VALLEY: "a valley"}


def _words(key: str, state: int, scene: Scene, n: dict[str, Any], i: int) -> str:
    """One state said in words, with the number it was read from."""
    if key == "surface":
        said = roadbook.SURFACES[int(n["surface"][i])]
        road = _KIND_NAMES[int(n["kind"][i])]
        if said:
            return f"surface: {said.split('=')[1]} on the map ({road}), asked {scene.surface}"
        return f"surface: not said on the map, a {road}" + (f" is mostly {scene.surface}" if state == HALF else "")
    if key == "shape":
        return (f"shape: {scene.shape} asked; the map draws it {n['sinuosity'][i]:.2f} times its chord, turning "
                f"{n['turning'][i]:.0f}° a 100 m" + (" with few nodes" if n["drawn"][i] < DRAWN_PER_KM else ""))
    if key == "relief":
        kind = RELIEF_KINDS[int(_ordinal(np.array([n["relief_m"][i]]), RELIEF_STEPS)[0])]
        return (f"relief: {kind}, {n['relief_m'][i]:.0f} m within {RELIEF_RADIUS_M / 1000:g} km, asked {scene.relief}"
                if bool(n["relief_had"][i]) else "relief: the terrain was not read here")
    if key == "on":
        if not bool(n["relief_had"][i]):
            return "position: the terrain was not read here"
        place = int(position_of(np.array([n["position"][i]]))[0])
        if place == FLAT:
            return (f"on flat ground: it rises less than {POSITION_FLAT_M:g} m within {POSITION_RADIUS_M:g} m, "
                    f"asked {scene.on}")
        return f"on {_POSITIONS[place]}, asked {scene.on}"
    if key == "trees":
        return (f"trees: {n['trees'][i]:.0%} within {TREES_RADIUS_M:.0f} m (ESA WorldCover), asked {scene.trees}"
                if bool(n["trees_had"][i]) else "trees: WorldCover was not read here")
    if key == "buildings":
        low, high = scene.buildings or (0, 0)
        source = "Overture" if bool(n["buildings_overture"][i]) else "OpenStreetMap"
        asked = f"{low} to {high}" if high < 10**6 else f"{low} or more"
        base = f"buildings: {int(n['buildings'][i])} mapped within {scene.buildings_within_m:.0f} m ({source}), asked {asked}"
        return base + (": the map may lack some" if state == UNKNOWN else "")
    if key == "water":
        metres = n["water_m"][i]
        if state == FOR:
            return f"water: {metres:.0f} m away" if np.isfinite(metres) else "water: WorldCover shows some within reach"
        return f"water: none mapped within {scene.water_m:.0f} m, which may lack streams"
    k = int(key.removeprefix("thing"))
    tag, within = scene.things[k]
    metres = n[key][i]
    return f"{tag}: {metres:.0f} m away" if state == FOR else f"{tag}: none mapped within {within:.0f} m"


def spread(order: np.ndarray, x: np.ndarray, y: np.ndarray, most: int, apart: float) -> list[int]:
    """The best places (`order` best first) standing `apart` from each other, at most `most`: each looked for
    only in the cells `apart` wide round it, so the cost grows with the places, not with the places kept."""
    cells: dict[tuple[int, int], list[int]] = {}
    kept: list[int] = []
    for i in order.tolist():
        cx, cy = math.floor(x[i] / apart), math.floor(y[i] / apart)
        if any(math.hypot(x[i] - x[j], y[i] - y[j]) < apart
               for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in cells.get((cx + dx, cy + dy), ())):
            continue
        cells.setdefault((cx, cy), []).append(i)
        kept.append(i)
        if len(kept) >= most:
            break
    return kept


def _metres(lat: np.ndarray, lon: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Places laid flat for spreading them apart, metres east and north (good to a few per cent over an area)."""
    return np.asarray(lon) * 111_320.0 * np.cos(np.radians(np.asarray(lat))), np.asarray(lat) * 111_320.0


# -- the sweep -----------------------------------------------------------------------------


#: What is kept of each chunk's best places until the final choice: arrays, one row a place.
Rows = dict[str, np.ndarray]


def run(area: Sequence[tuple[float, float]], scene: Scene, limit: int, download: Any,
        set_progress: Callable[[dict[str, Any]], None], stopping: Stopping) -> dict[str, Any]:
    """Sweep the area (see the module): `{candidates, ties, coverage, seconds}`."""
    check_area(area)
    if not scene.asked():
        raise Refused("The scene asks nothing: say one thing at least (a road's shape, the relief, the trees...).")
    tags = [tag for tag, _within in scene.things]
    broad = [tag for tag in tags if tag.endswith("=*")]
    if broad:
        raise Refused(f"Name a thing by its value, not by a key alone: {', '.join(broad)}.")
    asked = Download.of(download)
    started = time.monotonic()

    def told(what: str, share: float) -> None:
        set_progress({"stage": what, "share": round(share, 3), "chunks": [0, 0]})

    metas, choice = _packs(area, asked, told, stopping)
    books = []
    for meta in metas:
        if stopping():
            raise InterruptedError("cancelled")
        name = meta.get("name") or meta["id"]
        try:
            books.append(roadbook.book(meta, lambda share, name=name: told(f"Reading the {name} pack's roads", share),  # type: ignore[misc]
                                       stopping))
        except roadbook.Unreadable as exc:
            raise Refused(str(exc)) from exc
    things_by_tag: dict[str, list[roadbook.Kept]] = {tag: [] for tag in tags}
    if tags:
        for meta in metas:
            found = roadbook.things(meta, tags, lambda share: told("Reading the things asked", share), stopping)
            for tag in tags:
                things_by_tag[tag].append(found[tag])
    boxes = chunks(area)
    reach = scene.reach()
    from .. import finder

    kept: list[Rows] = []
    scores: list[np.ndarray] = []
    terrain_missing: set[tuple[int, int, int]] = set()
    wc_files: dict[str, Any] = {}
    wc_bytes = [0]
    wc_missing_total = 0
    coverage_rows: list[dict[str, Any]] = []
    total_pieces = 0
    roads_km = 0.0
    apart = max(APART_M, scene.length_m)
    for done, box in enumerate(boxes):
        if stopping():
            raise InterruptedError("cancelled")
        set_progress({"stage": "Sweeping the roads", "share": round(done / len(boxes), 3), "chunks": [done, len(boxes)]})
        grid = _grid_for(_widen(box, reach))
        roads = roadbook.roads_in(books, _widen(box, scene.length_m))
        if not len(roads):
            continue
        p = pieces(roads, grid.lat0, grid.lon0, scene.length_m)
        # the road read here: the resampled points inside this chunk and the area, each one step of road
        slat, slon = g.from_local(grid.lat0, grid.lon0, p.samples[:, 0], p.samples[:, 1])
        slat, slon = np.asarray(slat), np.asarray(slon)
        here = (slat >= box[0]) & (slat < box[2]) & (slon >= box[1]) & (slon < box[3])
        roads_km += float(finder.inside(area, slat[here], slon[here]).sum()) * STEP_M / 1000
        rows = np.flatnonzero(_ranked_here(p, box, area, scene))
        if not len(rows):
            continue
        total_pieces += len(rows)
        sub = p.take(rows)
        n: dict[str, Any] = {"sinuosity": sub.sinuosity, "turning": sub.turning, "drawn": sub.drawn,
                             "kind": sub.kind, "surface": sub.surface}
        missing_before = len(terrain_missing)
        n["relief_m"], n["position"], n["elevation"], n["relief_had"] = _relief(
            _widen(box, RELIEF_MARGIN_M), sub.x, sub.y, grid.lat0, grid.lon0, asked.fetch, terrain_missing)
        trees, built = np.zeros(len(rows)), np.zeros(len(rows))
        wet, wc_had = np.zeros(len(rows)), np.zeros(len(rows), bool)
        wc_missing = 0
        if scene.trees != "any" or scene.water_m is not None:
            raster, r0, c0, wc_missing = _worldcover(_widen(box, TREES_MARGIN_M), asked.fetch, wc_files, wc_bytes)
            trees, built, wet, wc_had = _trees(raster, r0, c0, sub.lat, sub.lon)
            wc_missing_total += wc_missing
        n.update(trees=trees, trees_had=wc_had, water_share=wet)
        around = _widen(box, reach)
        houses_here = np.concatenate([np.asarray(part["houses"])[roadbook.points_in(np.asarray(part["houses"]), around)]
                                      for kept_book in books for part in kept_book.parts])
        if scene.buildings is not None:
            n["buildings"] = _count_within(houses_here, grid, scene.buildings_within_m, sub.x, sub.y)
            n["buildings_overture"] = np.zeros(len(rows), dtype=bool)
        if scene.water_m is not None:
            lines: list[np.ndarray] = []
            outlines: list[np.ndarray] = []
            for kept_book in books:
                for part in kept_book.parts:
                    starts, points, flags = np.asarray(part["water_start"]), part["water_points"], np.asarray(part["water"])
                    for i in roadbook.lines_in(np.asarray(points), starts, around):
                        piece = np.asarray(points[starts[i]:starts[i + 1]])
                        (outlines if flags[i] & roadbook.OUTLINE else lines).append(piece)
            n["water_m"] = _distance_to(lines, outlines, np.zeros((0, 2)), grid, sub.x, sub.y)
        for k, tag in enumerate(tags):
            spots: list[np.ndarray] = []
            lines = []
            for kept_things in things_by_tag[tag]:
                part = kept_things.parts[0]
                starts, points = np.asarray(part["start"]), np.asarray(part["points"])
                for i in roadbook.lines_in(points, starts, around):
                    piece = points[starts[i]:starts[i + 1]]
                    (spots if len(piece) == 1 else lines).append(piece)
            n[f"thing{k}"] = _distance_to(lines, [], np.concatenate(spots) if spots else np.zeros((0, 2)), grid, sub.x, sub.y)
        states = _states(scene, sub, n)
        score = score_of(states, scene.asked())
        scores.append(score)
        best = np.array(spread(np.argsort(-score, kind="stable"), sub.x, sub.y, KEEP_PER_CHUNK * limit, apart),
                        dtype=np.int64)
        kept.append({
            **{f"n.{key}": np.asarray(value)[best] for key, value in n.items()},
            **{f"s.{key}": value[best] for key, value in states.items()},
            "score": score[best], "lat": sub.lat[best], "lon": sub.lon[best], "bearing": sub.bearing[best],
            "piece": _pieces_of(sub.samples, sub.lo[best], sub.hi[best], grid),
        })
        built_km2 = float(np.mean(built)) * len(rows) * SPACING_M * 2 * TREES_RADIUS_M / 1e6
        coverage_rows.append({"box": [round(v, 4) for v in box], "pieces": len(rows), "houses": int(len(houses_here)),
                              "built_km2": built_km2, "terrain_missing": len(terrain_missing) > missing_before,
                              "trees_missing": wc_missing})
    every = np.concatenate(scores) if scores else np.zeros(0)
    rows_kept: Rows = {key: np.concatenate([one[key] for one in kept]) for key in kept[0]} if kept else {}
    candidates: list[dict[str, Any]] = []
    overture = {"tiles": 0, "missing": 0, "read": False}
    if rows_kept:
        x, y = _metres(rows_kept["lat"], rows_kept["lon"])
        first = OVERTURE_SHARE * limit if scene.buildings is not None else limit
        chosen = spread(np.argsort(-rows_kept["score"], kind="stable"), x, y, first, apart)
        if scene.buildings is not None and chosen:
            set_progress({"stage": "Counting Overture's buildings at the best places", "share": 0.0,
                          "chunks": [len(boxes), len(boxes)]})
            _overture_refine(rows_kept, chosen, scene, asked.fetch, overture, stopping)
            chosen = sorted(chosen, key=lambda j: -float(rows_kept["score"][j]))[:limit]
        candidates = [_candidate(rows_kept, j, scene) for j in chosen]
    things_said = [{"tag": tag, "things": sum(len(kept_things.parts[0]["start"]) - 1 for kept_things in things_by_tag[tag]),
                    "cut": any(kept_things.about.get("cut") for kept_things in things_by_tag[tag])} for tag in tags]
    return {
        "candidates": candidates,
        # how many places read score as well as the first, Overture's count aside: what the scene leaves tied
        "ties": int(np.isclose(every, every.max()).sum()) if every.size else 0,
        "coverage": _coverage(metas, choice, coverage_rows, terrain_missing, wc_bytes[0], wc_missing_total, overture,
                              total_pieces, roads_km, scene, things_said),
        "seconds": round(time.monotonic() - started, 1),
    }


def _pieces_of(samples: np.ndarray, lo: np.ndarray, hi: np.ndarray, grid: Rasters) -> np.ndarray:
    """Each piece of road as `PIECE_POINTS` points at most, (lat, lon), NaN past its own."""
    out = np.full((len(lo), PIECE_POINTS, 2), np.nan)
    for k, (a, b) in enumerate(zip(lo.tolist(), hi.tolist())):
        at = np.unique(np.round(np.linspace(a, b, min(PIECE_POINTS, b - a + 1))).astype(np.int64))
        lat, lon = g.from_local(grid.lat0, grid.lon0, samples[at, 0], samples[at, 1])
        out[k, :len(at), 0], out[k, :len(at), 1] = lat, lon
    return out


def _overture_refine(rows: Rows, chosen: list[int], scene: Scene, fetch: bool, said: dict[str, Any],
                     stopping: Stopping) -> None:
    """Overture's buildings (OpenStreetMap's and those traced off imagery by machine) counted at the best places,
    `PARALLEL` tiles read at a time: a count over OpenStreetMap's replaces it, and the place is scored again."""
    reading = data._Reading(lambda size: None, disk_only=not fetch)
    radius = scene.buildings_within_m
    boxes = {j: _widen((float(rows["lat"][j]), float(rows["lon"][j])) * 2, radius) for j in chosen}  # type: ignore[arg-type]
    keys = sorted({key for box in boxes.values() for key in data._keys(box, data.DETAIL_ZOOM)})

    def one(key: tuple[int, int, int]) -> tuple[tuple[int, int, int], np.ndarray | None]:
        if stopping():
            return key, None
        got = data._read_job(data._Job("overture", key, 0.0), reading)
        if got.error is not None:
            return key, None
        points, sizes, per, _tall = got.value
        ring_starts = np.concatenate([[0], np.cumsum(sizes)])
        firsts = np.concatenate([[0], np.cumsum(per)])[:-1]
        # a building's middle: the mean of its outer ring
        middles = [points[ring_starts[f]:ring_starts[f + 1]].mean(axis=0) for f in firsts if f < len(sizes)]
        return key, np.array(middles).reshape(-1, 2)

    with ThreadPoolExecutor(max_workers=PARALLEL) as pool:
        held = dict(pool.map(one, keys))
    if stopping():
        raise InterruptedError("cancelled")
    said["tiles"] = len(keys)
    said["missing"] = sum(value is None for value in held.values())
    states = [key for key in rows if key.startswith("s.")]
    for j in chosen:
        found = [held[key] for key in data._keys(boxes[j], data.DETAIL_ZOOM)]
        if any(value is None for value in found):
            continue
        said["read"] = True
        middles = np.concatenate([value for value in found if value is not None])
        lat, lon = float(rows["lat"][j]), float(rows["lon"][j])
        x, y = g.local(lat, lon, middles[:, 1], middles[:, 0]) if len(middles) else (np.zeros(0), np.zeros(0))
        count = int((np.hypot(x, y) <= radius).sum())
        if count >= int(rows["n.buildings"][j]):
            rows["n.buildings"][j] = count
            rows["n.buildings_overture"][j] = True
            rows["s.buildings"][j] = buildings_state(np.array([count]), scene.buildings or (0, 0))[0]
            rows["score"][j] = score_of({key: rows[key][j:j + 1] for key in states}, scene.asked())[0]


def _candidate(rows: Rows, j: int, scene: Scene) -> dict[str, Any]:
    n = {key[2:]: rows[key][j:j + 1] for key in rows if key.startswith("n.")}
    lists: dict[str, list[str]] = {"for": [], "against": [], "unknown": []}
    for key in (key for key in rows if key.startswith("s.")):
        state = int(rows[key][j])
        words = _words(key[2:], state, scene, n, 0)
        lists["for" if state in (FOR, HALF) else "against" if state == AGAINST else "unknown"].append(
            words + (" (near)" if state == HALF else ""))
    piece = rows["piece"][j]
    out = {"lat": round(float(rows["lat"][j]), 6), "lon": round(float(rows["lon"][j]), 6),
           "road_bearing_deg": round(float(rows["bearing"][j]), 1),
           "road": [[round(float(a), 6), round(float(o), 6)] for a, o in piece if np.isfinite(a)],
           "score": round(float(rows["score"][j]), 3), **lists, "road_class": roadbook.CLASSES[int(n["kind"][0])]}
    if bool(n["relief_had"][0]):
        out["elevation_m"] = round(float(n["elevation"][0]))
        out["relief_m"] = round(float(n["relief_m"][0]))
    return out


def _coverage(metas: Sequence[dict[str, Any]], choice: Choice, rows: Sequence[dict[str, Any]],
              terrain_missing: set[tuple[int, int, int]], wc_bytes: int, wc_missing: int, overture: dict[str, Any],
              pieces_count: int, roads_km: float, scene: Scene, things: list[dict[str, Any]]) -> dict[str, Any]:
    """What the sweep read, and where it was thin."""
    thin = []
    for row in rows:
        reasons = []
        if row["built_km2"] > 0.05 and row["houses"] < 300 * row["built_km2"]:
            reasons.append("few buildings mapped for the built-up land WorldCover sees")
        if row["terrain_missing"]:
            reasons.append("terrain not on the disk")
        if row["trees_missing"]:
            reasons.append("WorldCover not on the disk")
        if reasons:
            thin.append({"box": row["box"], "why": reasons})
    return {
        "roads": {"source": "OpenStreetMap", "packs": [{"id": m["id"], "name": m.get("name"),
                                                         "data_date": _day(m.get("data_date"))} for m in metas],
                  "km": round(roads_km), "places_read": pieces_count,
                  "note": "Roads only as OpenStreetMap draws them: unmapped tracks are not swept."},
        "packs_lacking": [one["name"] for one in choice.packs] + choice.unknown,
        "ground_without_pack": choice.left,
        "terrain": {"source": "Copernicus GLO-30 (Mapterhorn)", "tiles_missing": len(terrain_missing)},
        "trees": {"source": "ESA WorldCover 2021", "pixel_m": round(111_320.0 / WC_PER_DEGREE),
                  "downloaded_mb": round(wc_bytes / 1e6, 1), "blocks_missing": wc_missing}
        if scene.trees != "any" or scene.water_m else None,
        "buildings": {"source": "OpenStreetMap, then Overture at the best places", "overture": overture}
        if scene.buildings is not None else None,
        "things": things,
        "chunks": len(rows),
        "thin": thin[:200],
        "thin_count": len(thin),
    }


def _day(stamp: Any) -> str | None:
    return time.strftime("%Y-%m-%d", time.gmtime(stamp)) if isinstance(stamp, (int, float)) else None
