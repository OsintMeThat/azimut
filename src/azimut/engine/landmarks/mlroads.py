"""Roads seen from space: what Meta's and Microsoft's detectors drew from imagery, where OpenStreetMap is thin.

In Yemen, Sudan or the Sahel the map lacks the track a photo shows, and the true place loses. Two companies
ran road detectors over imagery they license and published what they found: the AI roads Rapid shows its
editors. They join the map an area is read with (`data.py`), read against OpenStreetMap first
(`conflate.py`), so a road is counted once and what the map holds already goes.

**Meta's ML roads** (MIT; their `source` names the imagery, `digitalglobe` over Yemen, Maxar's former
name): one global PMTiles archive (`ARCHIVE`, about 17 GB, zoom 14 only, layer `ml_roads`, each road's
guessed tags in `way_tags`), read a tile at a time over the area's detail ring through `pmtiles.py`, as
Rapid reads it. The roads were already filtered against OpenStreetMap at each country's export (2019 to
2020) and have not been run again since: nothing built after about 2020 is there. Worldwide three quarters
of their length are tracks; over Taiz, an eighth. About half the features are exact copies: each is read
once (`meta_roads`), a two-point fragment under `FRAGMENT_M` is left out, a road is cut at its tile's edges
(the archive repeats a stretch past them), and a tile gives `TILE_ROADS_MAX` roads at most (a tile cut so is
said). No read asks more than `READ_MAX`. Tiles are kept raw under `cache/landmarks/mlroads/` (`data.py`),
for `TTL_DAYS`: the archive does not change.

**Microsoft's Road Detections** (ODbL, from Bing imagery, the 2025-04-28 drop). Not shipped yet: nothing in
the app makes the folders this reads. A country has to be converted outside the app, by a converter the repo
does not hold yet, into `road-detections/<ISO3>/` (`microsoft_root`): a `pack.json`
(`{country, bbox, source, sha256, rows, made}`) and one `12/<x>/<y>.npz` per zoom 12 tile (`ids`, `sizes`,
`lonlat` in 1e-7 degrees), a road filed under every tile its box meets. Nothing is fetched for it. The app
can't read the published files itself: the per-country GeoParquet is zstd-compressed, and Microsoft's own
files are one zipped TSV per world region (756 MB for Western Asia). Which of the two a shipped converter
reads is the owner's choice; it would then download a country on a press like a Geofabrik pack (`pack.py`).

**On the map.** A kept road is drawn on its cells `DETECTED_WIDTH_M` wide times its `WEIGHT`, under what
OpenStreetMap draws there (`origin` "Meta" or "Microsoft", the lowest code winning as ever), so a stretch
only one detector saw must run longer to fill a threshold than a mapped one: a hint, where two detectors
agreeing are a stronger fill. `known` is left as the map says it: a road a detector missed (about one in five)
never counts against a place. `MapStack.mapped` keeps the road layer as OpenStreetMap drew it, which the
search reads where a road would count against a place (a nearer one in front, or none that way).
"""

from __future__ import annotations

import json
import logging
import math
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from ... import config
from .. import mvt, pmtiles, tiles
from . import conflate
from . import grid as g

logger = logging.getLogger(__name__)

ARCHIVE = "https://rapideditor.org/country_exports/global_ml_roads.pmtiles"
#: The most one read of the archive may ask: its tiles were built under 3 MiB each, its leaf directories
#: weigh tens of KB. A directory naming more is not believed (`TooBig`), and that tile is not read.
READ_MAX = 4 * 2**20
LAYER = "ml_roads"
ZOOM = 14
TTL_DAYS = 365
#: A road of two points shorter than this is a fragment, metres.
FRAGMENT_M = 40.0
#: The most roads one tile gives (one Mongolian tile holds about 50,000 fragments).
TILE_ROADS_MAX = 3_000
#: The zoom Microsoft's converted country files are filed at, and their degrees' scale.
MICROSOFT_ZOOM = 12
DEGREES_SCALE = 1e7
#: A kept road's width on the cells, metres, times its weight: one detector a hint, both a stronger fill.
DETECTED_WIDTH_M = 4.0
WEIGHT = {conflate.META: 0.5, conflate.MICROSOFT: 0.5, conflate.BOTH: 0.75}
#: The most detected road points one area keeps (16 bytes each, with conflation's working copies).
MAX_POINTS = 1_500_000

META, MICROSOFT, BOTH = conflate.META, conflate.MICROSOFT, conflate.BOTH
CREDITS = {
    META: "Roads detected by Meta from Maxar imagery (MIT)",
    MICROSOFT: "Road detections © Microsoft (ODbL)",
}
#: How a place's explanation says a road only a detector saw, and how the map's eye names who saw one.
SAID = {META: "seen from space (Meta, about 2020)", MICROSOFT: "seen from space (Microsoft, 2025)"}
WHO = {META: "Seen from space by Meta, about 2020", MICROSOFT: "Seen from space by Microsoft, 2025",
       BOTH: "Seen from space by Meta and Microsoft"}

Key = tuple[int, int, int]


# -- Meta ---------------------------------------------------------------------------------------

_archive_lock = threading.Lock()
_archive: pmtiles.Archive | None = None


class TooBig(pmtiles.PMTilesUnavailable):
    """A read of Meta's archive past `READ_MAX`."""


def _capped_read(url: str, offset: int, length: int) -> bytes:
    if length > READ_MAX:
        raise TooBig(f"a read of {length:,} bytes, past what one of its tiles may weigh")
    return pmtiles._http_read(url, offset, length)


def fetch_meta(z: int, x: int, y: int) -> bytes | None:
    """One tile of Meta's archive, raw MVT; None where it holds none. Raises `PMTilesUnavailable` (`TooBig`
    past `READ_MAX`), or `ValueError` on bytes that are not an archive."""
    global _archive
    with _archive_lock:
        if _archive is None:
            _archive = pmtiles.Archive(ARCHIVE, read=_capped_read)
        archive = _archive
    return archive.tile(z, x, y)


def forget() -> None:
    """Let the archive's directories go. For tests."""
    global _archive
    with _archive_lock:
        _archive = None


def _highway(properties: dict[str, mvt.Value]) -> str:
    raw = properties.get("way_tags")
    if not isinstance(raw, str):
        return ""
    try:
        found = json.loads(raw)
    except ValueError:
        return ""
    value = found.get("highway") if isinstance(found, dict) else None
    return value if isinstance(value, str) else ""


def _clip(pts: np.ndarray) -> list[np.ndarray]:
    """A line in a tile's fractions cut to the tile itself, [0, 1] each way: its parts inside."""
    if pts.min() >= 0.0 and pts.max() <= 1.0:
        return [pts]
    parts: list[np.ndarray] = []
    current: list[np.ndarray] = []
    for a, b in zip(pts[:-1], pts[1:]):
        # Liang-Barsky: the share t0..t1 of the segment inside the square
        t0, t1 = 0.0, 1.0
        d = b - a
        inside = True
        for p, q in ((-d[0], a[0]), (d[0], 1.0 - a[0]), (-d[1], a[1]), (d[1], 1.0 - a[1])):
            if p == 0.0:
                if q < 0.0:
                    inside = False
                    break
                continue
            r = q / p
            if p < 0.0:
                t0 = max(t0, r)
            else:
                t1 = min(t1, r)
            if t0 > t1:
                inside = False
                break
        if not inside:
            if len(current) >= 2:
                parts.append(np.array(current))
            current = []
            continue
        start, end = a + t0 * d, a + t1 * d
        if not current:
            current = [start]
        current.append(end)
        if t1 < 1.0:  # leaves the square here
            if len(current) >= 2:
                parts.append(np.array(current))
            current = []
    if len(current) >= 2:
        parts.append(np.array(current))
    return parts


def _degrees(key: Key, pts: np.ndarray) -> np.ndarray:
    """Points in a tile's fractions as (lon, lat) rows."""
    z, x, y = key
    n = 1 << z
    lon = (x + pts[:, 0]) / n * 360.0 - 180.0
    lat = np.degrees(np.arctan(np.sinh(np.pi * (1.0 - 2.0 * (y + pts[:, 1]) / n))))
    return np.stack([lon, lat], axis=1)


def meta_roads(body: bytes, key: Key) -> tuple[list[tuple[np.ndarray, bool]], bool]:
    """Meta's roads in one tile, each (N, 2) (lon, lat) with whether Meta calls it a track: an exact copy
    read once, a two-point fragment under `FRAGMENT_M` left out, each cut at the tile's edges,
    `TILE_ROADS_MAX` at most; and whether the tile held more (said in the stack's `missing`). Raises
    `ValueError` on a tile that is not one."""
    z, x, y = key
    lat = tiles.unproject(x + 0.5, y + 0.5, z)[0]
    tile_m = 2 * math.pi * 6378137.0 * math.cos(math.radians(lat)) / (1 << z)
    seen: set[bytes] = set()
    out: list[tuple[np.ndarray, bool]] = []
    lines = mvt.read_lines(body, LAYER)
    for at, (points, properties) in enumerate(lines):
        pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
        if len(pts) < 2:
            continue
        ident = np.rint(pts * mvt.EXTENT).astype(np.int32).tobytes()
        if ident in seen:
            continue
        seen.add(ident)
        if len(pts) == 2 and float(np.hypot(*(pts[1] - pts[0]))) * tile_m < FRAGMENT_M:
            continue
        track = _highway(properties) == "track"
        for part in _clip(pts):
            if float(np.hypot(*np.diff(part, axis=0).T).sum()) > 0:
                out.append((_degrees(key, part), track))
        if len(out) >= TILE_ROADS_MAX:
            return out, at + 1 < len(lines)
    return out, False


# -- Microsoft ----------------------------------------------------------------------------------


def microsoft_root() -> Path:
    """Where Microsoft's converted country files live: beside the country packs, out of Landmarks' tile
    sweep."""
    return config.internal_dir() / "cache" / "road-detections"


@dataclass(frozen=True)
class MicrosoftPack:
    country: str
    folder: Path
    bbox: tuple[float, float, float, float]  # west, south, east, north


_packs_lock = threading.Lock()
_packs: tuple[float, list[MicrosoftPack]] | None = None


def microsoft_packs() -> list[MicrosoftPack]:
    """The countries converted on the disk, read again when the folder changes."""
    global _packs
    root = microsoft_root()
    try:
        stamp = root.stat().st_mtime
    except OSError:
        return []
    with _packs_lock:
        if _packs is not None and _packs[0] == stamp:
            return _packs[1]
    found: list[MicrosoftPack] = []
    for folder in sorted(root.iterdir()) if root.is_dir() else []:
        try:
            said = json.loads((folder / "pack.json").read_text(encoding="utf-8"))
            west, south, east, north = (float(v) for v in said["bbox"])
            found.append(MicrosoftPack(str(said.get("country") or folder.name), folder, (west, south, east, north)))
        except (OSError, ValueError, KeyError, TypeError):
            continue
    with _packs_lock:
        _packs = (stamp, found)
    return found


def _tile_box(key: Key) -> tuple[float, float, float, float]:
    """(south, west, north, east) of a tile."""
    z, x, y = key
    north, west = tiles.unproject(x, y, z)
    south, east = tiles.unproject(x + 1, y + 1, z)
    return south, west, north, east


def microsoft_keys(box: tuple[float, float, float, float]) -> list[Key]:
    """The zoom 12 tiles of a box (south, west, north, east) that a country on the disk meets."""
    packs = microsoft_packs()
    if not packs:
        return []
    south, west, north, east = box
    x0, y0 = tiles.project(north, west, MICROSOFT_ZOOM)
    x1, y1 = tiles.project(south, east, MICROSOFT_ZOOM)
    keys = []
    for x in range(math.floor(x0), math.floor(x1) + 1):
        for y in range(math.floor(y0), math.floor(y1) + 1):
            ts, tw, tn, te = _tile_box((MICROSOFT_ZOOM, x, y))
            if any(tw < pe and pw < te and ts < pn and ps < tn for pw, ps, pe, pn in (p.bbox for p in packs)):
                keys.append((MICROSOFT_ZOOM, x, y))
    return keys


def read_microsoft(key: Key) -> list[tuple[str, int, np.ndarray]]:
    """Microsoft's roads filed under one zoom 12 tile, from every country on the disk: (country, id,
    (N, 2) lon/lat). A road meeting several tiles is filed under each: its id tells it apart. Raises
    `OSError` or `ValueError` on a file that does not read."""
    z, x, y = key
    out: list[tuple[str, int, np.ndarray]] = []
    for found in microsoft_packs():
        path = found.folder / str(z) / str(x) / f"{y}.npz"
        if not path.is_file():
            continue
        with np.load(path, allow_pickle=False) as kept:
            ids, sizes, lonlat = kept["ids"], kept["sizes"], kept["lonlat"]
        if len(ids) != len(sizes) or int(sizes.sum()) != len(lonlat):
            raise ValueError(f"{path.name} does not hold what it says")
        parts = np.split(lonlat.astype(np.float64) / DEGREES_SCALE, np.cumsum(sizes)[:-1])
        out.extend((found.country, int(i), part) for i, part in zip(ids.tolist(), parts) if len(part) >= 2)
    return out


# -- on the grid --------------------------------------------------------------------------------


@dataclass
class Laid:
    """What the detections added to an area: the roads kept in metres, who saw each, whether each is a
    track (Meta's word), metres read and kept by detector, and whether the area held more roads than
    `MAX_POINTS` (`capped`: the rest left out, said in the stack's `missing`)."""

    lines: list[np.ndarray] = field(default_factory=list)
    origins: list[str] = field(default_factory=list)
    tracks: list[bool] = field(default_factory=list)
    read_m: dict[str, float] = field(default_factory=dict)
    kept_m: dict[str, float] = field(default_factory=dict)
    capped: bool = False

    @property
    def any_read(self) -> bool:
        return any(value > 0 for value in self.read_m.values())


def _metres(grid: g.Grid, lonlat: np.ndarray) -> np.ndarray:
    x, y = grid.xy(lonlat[:, 1], lonlat[:, 0])
    return np.stack([x, y], axis=1)


def _mapped_raster(grid: g.Grid, presence: np.ndarray) -> conflate.Raster:
    return conflate.Raster(grid, presence > 0)


def lay(grid: g.Grid, presence: np.ndarray, origin: np.ndarray, mapped: Sequence[np.ndarray] | None,
        meta: Sequence[tuple[np.ndarray, bool]], microsoft: dict[tuple[str, int], np.ndarray],
        codes: dict[str, int]) -> Laid:
    """The detected roads (lon/lat) read against the mapped ones (`mapped`, metres; None when the map kept
    no centrelines, then its road cells stand in) and painted on the road layer (`presence`, `origin`, both
    written in place) under what the map draws there, `codes` naming each detector's origin."""
    laid = Laid()
    points = 0
    meta_m: list[tuple[np.ndarray, bool]] = []
    for lonlat, track in meta:
        if points + len(lonlat) > MAX_POINTS:
            laid.capped = True
            break
        meta_m.append((_metres(grid, lonlat), track))
        points += len(lonlat)
    micro_m: list[np.ndarray] = []
    for lonlat in microsoft.values():
        if points + len(lonlat) > MAX_POINTS:
            laid.capped = True
            break
        micro_m.append(_metres(grid, lonlat))
        points += len(lonlat)
    if not meta_m and not micro_m:
        laid.read_m = {META: 0.0, MICROSOFT: 0.0}
        return laid
    cells = _mapped_raster(grid, presence)
    result = conflate.conflate(mapped if mapped is not None else cells, meta_m, micro_m, cells=cells)
    laid.read_m, laid.kept_m = result.read_m, result.kept_m
    # Microsoft's lines (and those both saw) first: where Meta's cross them, the lower code is Meta's
    for road in sorted(result.roads, key=lambda r: r.origin == META):
        laid.lines.append(road.points.astype(np.float32))
        laid.origins.append(road.origin)
        laid.tracks.append(road.track)
        code = codes[META if road.origin in (META, BOTH) else MICROSOFT]
        _paint(grid, presence, origin, road.points, DETECTED_WIDTH_M * WEIGHT[road.origin], code)
    return laid


def repaint(grid: g.Grid, presence: np.ndarray, origin: np.ndarray, kept: Laid, codes: dict[str, int]) -> Laid:
    """Roads an area kept (in its frame's metres) painted again on a window of it laid on the same frame: those
    that meet the window, nothing read or conflated again."""
    west, south = grid.x0, grid.y0
    east, north = grid.x0 + grid.width * grid.res_m, grid.top
    laid = Laid()
    for line, said, track in zip(kept.lines, kept.origins, kept.tracks):
        pts = np.asarray(line, dtype=np.float64)
        if pts[:, 0].max() < west or pts[:, 0].min() > east or pts[:, 1].max() < south or pts[:, 1].min() > north:
            continue
        laid.lines.append(np.asarray(line, dtype=np.float32))
        laid.origins.append(said)
        laid.tracks.append(track)
        _paint(grid, presence, origin, pts, DETECTED_WIDTH_M * WEIGHT[said],
               codes[META if said in (META, BOTH) else MICROSOFT])
    return laid


def _paint(grid: g.Grid, presence: np.ndarray, origin: np.ndarray, pts: np.ndarray, width: float,
           code: int) -> None:
    """A road `width` metres wide laid on the cells it crosses: each cell's share the road's length in it
    times its width over the cell's area, never more than whole, under what the layer holds already."""
    pts = np.asarray(pts, dtype=np.float64)
    step = grid.res_m / 8.0
    seg = np.hypot(*np.diff(pts, axis=0).T)
    cuts = np.maximum(np.ceil(seg / step), 1).astype(np.int64)
    t = (np.arange(int(cuts.sum())) + 0.5 - np.repeat(np.cumsum(cuts) - cuts, cuts)) / np.repeat(cuts, cuts)
    start = np.repeat(pts[:-1], cuts, axis=0)
    delta = np.repeat(np.diff(pts, axis=0), cuts, axis=0)
    mid = start + delta * t[:, None]
    piece = np.repeat(seg / cuts, cuts)
    cols, rows = grid.cell(mid[:, 0], mid[:, 1])
    c, r = np.floor(cols).astype(np.int64), np.floor(rows).astype(np.int64)
    height, width_cells = presence.shape
    inside = (c >= 0) & (c < width_cells) & (r >= 0) & (r < height)
    if not inside.any():
        return
    flat = r[inside] * width_cells + c[inside]
    cells, at = np.unique(flat, return_inverse=True)
    share = np.bincount(at, weights=piece[inside] * width / grid.res_m**2).astype(np.float32)
    rr, cc = np.divmod(cells, width_cells)
    share = np.minimum(share, np.float32(1.0))
    held = presence[rr, cc]
    np.maximum(held, share, out=held)
    presence[rr, cc] = held
    codes = origin[rr, cc]
    take = (codes == 0) | (codes > code)
    origin[rr[take], cc[take]] = code


def said(laid: Laid) -> str:
    """What the detections added, for the analyst: one line, '' when none were read."""
    if not laid.any_read:
        return ""
    kept_km = sum(laid.kept_m.values()) / 1000.0
    who = []
    if laid.read_m.get(META, 0) > 0:
        who.append("Meta about 2020")
    if laid.read_m.get(MICROSOFT, 0) > 0:
        who.append("Microsoft 2025")
    if kept_km < 0.05:
        return f"Roads seen from space: none that OpenStreetMap lacks ({', '.join(who)})."
    figure = f"{kept_km:,.0f}" if kept_km >= 10 else f"{kept_km:.1f}"
    return f"Roads seen from space: +{figure} km that OpenStreetMap lacks ({', '.join(who)})."


def geojson(grid: g.Grid, lines: Sequence[np.ndarray], origins: Sequence[str], tracks: Sequence[bool],
            most: int, points_most: int,
            order: Callable[[Sequence[np.ndarray]], list[int]] | None = None) -> dict[str, Any]:
    """The kept roads as a GeoJSON FeatureCollection, the nearest the area's middle first, `most` of them and
    `points_most` coordinates at most (`truncated` past either), each with who saw it and whether it is a
    track. `order` gives the lines to show instead, nearest first, by index (those meeting the map's view,
    `features.Near.lines`), `in_view` then counting them."""
    viewed = order is not None
    chosen = order(lines) if order is not None else sorted(
        range(len(lines)), key=lambda i: float(np.min(np.hypot(*np.asarray(lines[i], dtype=np.float64).T))))
    features = []
    points = 0
    for i in chosen[:most]:
        pts = np.asarray(lines[i], dtype=np.float64)
        if points + len(pts) > points_most:
            break
        points += len(pts)
        lat, lon = grid.latlon(pts[:, 0], pts[:, 1])
        coords = [[round(float(a), 6), round(float(b), 6)] for a, b in zip(lon, lat)]
        features.append({"type": "Feature", "geometry": {"type": "LineString", "coordinates": coords},
                         "properties": {"origin": origins[i], "track": bool(tracks[i])}})
    return {"type": "FeatureCollection", "features": features, "count": len(lines),
            "truncated": len(features) < len(chosen), **({"in_view": len(chosen)} if viewed else {})}
