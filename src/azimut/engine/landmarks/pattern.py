"""Landmarks by pattern: no camera and no eye, only "these things are together here".

The analyst names what stands round a place (a mosque, a water body, a primary road, at least three houses)
and how far round it to look (`radius_m`), and the area's places rank by how many of those the map holds
within that distance, and by how many it holds against.

**Places.** Cells over the area, the ground score's eyes (`score.EYES_TARGET` at most, never finer than
the map's cells), each read as the middle of a disk `radius_m` wide.

**Items.** One of the eight kinds, or a catalogue tag (`tags.py`), read through `tags.view` as the kind it
reads as. A thing counted one by one (a place of worship, a tower, a point tag, a building's outline) is
counted in the disk, `at_least` of them; anything else holds when the disk holds `score.THRESHOLDS`
square metres of it (a road, water, a wood, a field).

**How it is read.** Each item's layer (its things counted cell by cell, or its share of each cell in square
metres) is summed onto cells no coarser than the radius needs (`KERNEL_HALF` cells to it at most) over the
places and the radius round them, convolved once by the disk (`cv2.filter2D`) and read at every place; the
map's trust in the kind (`known`) is averaged over the same disk. What is read is kept (`above.Cache`,
holding the map weakly), so changing a count or a mapped mode reads nothing again, and an item added reads
only itself; a tag's reading is kept by its view's `version`, so a country pack read since is read afresh.

**Found, against, unknown**, as the ground score has them: an item missing round a place counts against it
only where the map is trusted for its kind (its `known` over the disk, `score.KNOWN_HIGH` at least) or when
the analyst says it is surely mapped; where the map is thin, or it may not be mapped, it is unknown, never
against. The heat holds each place's items found and against; places rank by fewest against, then most
found, then what the found ones are worth.

**Worth.** An item found round most places tells little: each weighs -ln of the share of the places it is
found round (`score.WEIGHT_MAX` at most), and one found round more than `score.WEAK_SHARE` of them is said
weak.

**Ties.** Many places hold as much: a disk 500 m wide round one mosque holds hundreds of cells that all
hold it. Places holding as many items, as few against and as rare ones (`worth`) are told apart by how
closely they hold them (`hold`, 0 to 1): the mean over the items found of how near the nearest of each
stands (1 on it, 0 at the radius), a counted item raised toward 1 by as many more than asked standing round
it, a pair (spots only) by how far within its bound. Places tied on all of that (their holds within the
same `HOLD_STEP`) rank by how deep they stand in their zone of tied places (`depth_m`, a distance transform
of the zone, the area's edge an edge of every zone), so spots sit in the hearts of the good zones rather
than in the raster's first row.

**The area's edge.** A place at the edge reads its whole disk, past the area included: the map is laid
past the area in full detail as far as the clues ask (`AreaTiles.detail_m`, 4 km at most), so up to that
radius the heat is not thinner
at the edge. Two things are read on a narrower ring: Overture's buildings 1 km past the area
(OpenStreetMap's alone past it, where `known` is lower) and, past 4 km, only roads, rail, water and land
cover (no buildings, places of worship or towers, trusted nowhere: unknown, never against).

**Pairs.** "The mosque within 200 m of the junction" is read on the best places only (`SHORTLIST`, spread
apart), from the things themselves round each (points, outlines' middles, the cells a line or an area
holds, the nearest `PAIR_POINTS`): a pair holds when some two of them stand `beyond_m` to `within_m`
apart. It counts as found, or against where both kinds are trusted there; where either item is missing
it is unknown (the item already counts). A spot's counts may so differ from its cell's in the heat, which
holds the items alone.

**No mirror.** The ground score runs its clues mirrored to say whether they tell places apart. A pattern
has no direction to flip, so the worth of each item and the levels say it instead: how many places hold
the whole pattern.

**Checks.** As the score reads them: a check naming an item, within `score.CHECK_M` of a place, settles
that item there, yes checked (counted found), no against.
"""

from __future__ import annotations

import base64
import math
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .. import finder
from . import explain
from . import grid as g
from . import tags as tag_views
from .above import Cache
from .score import CHECK_M, CHECKED, EYE_RES_MIN_M, EYES_TARGET, KNOWN_HIGH, THRESHOLDS, WEAK_SHARE, WEIGHT_MAX

#: Kinds counted one by one: points, and buildings by their outlines.
COUNTED = frozenset(g.POINT_KINDS | {"buildings"})
#: The disk spans at most this many read cells from its middle: past it the map is pooled.
KERNEL_HALF = 64
#: The best places read closer (their things, the pairs), and how far apart; spots given, at most.
SHORTLIST = 300
SPREAD_MIN_M = 100.0
SPREAD_MAX_M = 1000.0
SPOTS_MAX = 20
#: A pair is read on the nearest this many things of each item round a place.
PAIR_POINTS = 400
#: Places read before the shortlist is spread apart.
POOL = 20_000
#: Holds this close count as tied, and are then told apart by depth; the zones of equal places measured
#: for depth, at most.
HOLD_STEP = 0.02
DEPTH_ZONES = 200


@dataclass(frozen=True)
class Item:
    """One thing the place holds round it: a kind (the kind a tag reads as, when it names one), how many of
    it at least (things counted one by one only), and whether a miss may count against a place."""

    id: str
    kind: str
    tag: str | None = None
    at_least: int = 1
    mapped: g.Mapped = "auto"

    @property
    def counted(self) -> bool:
        return self.kind in COUNTED


@dataclass(frozen=True)
class Pair:
    """Two items whose things stand `beyond_m` to `within_m` apart round the place (either bound open)."""

    a: str
    b: str
    within_m: float | None = None
    beyond_m: float | None = None


def reach_of(radius_m: float, pairs: Sequence[Pair] = ()) -> float:
    """The farthest a pattern looks from a place, metres (`REACH_MAX_M` at most): its radius, and past it the
    largest distance a pair names (its upper bound, else its lower one), what the data must hold past the
    area (`score.reach_of` for clues)."""
    apart = max((pair.within_m if pair.within_m is not None else (pair.beyond_m or 0.0) for pair in pairs),
                default=0.0)
    return min(radius_m + apart, g.REACH_MAX_M)


# -- what an item is called --------------------------------------------------------------------


def _names(item: Item) -> tuple[str, str, str]:
    """At the head of a sentence, after "No", and as a whole: A mosque, mosque, Mosques."""
    if item.tag is not None:
        said = tag_views.phrases(item.tag)
        if said is not None:
            return said[0], said[1], tag_views.plural(item.tag)
    head, noun, _ = explain.NAMES.get(item.kind, (item.kind.capitalize(), item.kind, item.kind))
    return head, noun, explain.PLURALS.get(item.kind, item.kind.capitalize())


def found_why(item: Item, count: int, metres: float, azimuth: float, radius_m: float) -> str:
    head, _, many = _names(item)
    if item.counted and count > 1:
        return f"{count} {many.lower()} within {explain.distance(radius_m)}, the nearest {explain.distance(metres)} away"
    return f"{head} {explain.distance(metres)} away at {azimuth:.0f}°"


def missing_why(item: Item, count: int, radius_m: float) -> str:
    _, noun, many = _names(item)
    if item.counted and item.at_least > 1:
        return f"{count} {many.lower()} within {explain.distance(radius_m)}, fewer than {item.at_least}"
    return f"No {noun} within {explain.distance(radius_m)} on the map"


def worth_says(item: Item, share: float) -> str:
    head, _, many = _names(item)
    named = f"{item.at_least} {many.lower()}" if item.counted and item.at_least > 1 else head
    return f"{named} round {round(100 * share)}% of the places: a rarer thing, or more of it, tells more."


def weak_says(item: Item, share: float) -> str:
    head, _, many = _names(item)
    named = f"{item.at_least} {many.lower()}" if item.counted and item.at_least > 1 else head
    return f"{named} round {round(100 * share)}% of the places here: it tells little."


# -- the places ----------------------------------------------------------------------------------


@dataclass
class _Places:
    """The cells tried over the area: a coarse window of the map's grid, the cells of it inside the area
    (`flat`, row by row) and where each stands (metres, degrees)."""

    key: tuple[tuple[float, float], ...]
    grid: g.Grid
    flat: np.ndarray
    x: np.ndarray
    y: np.ndarray
    lat: np.ndarray
    lon: np.ndarray

    @property
    def count(self) -> int:
        return len(self.flat)


def _places(stack: g.MapStack, area: Sequence[tuple[float, float]]) -> _Places:
    sg = stack.grid
    corners = np.asarray(area, dtype=np.float64).reshape(-1, 2)
    ax, ay = sg.xy(corners[:, 0], corners[:, 1])
    area_m2 = abs(float(np.dot(ax, np.roll(ay, -1)) - np.dot(ay, np.roll(ax, -1)))) / 2
    res = max(EYE_RES_MIN_M, sg.res_m, math.sqrt(area_m2 / EYES_TARGET))
    coarse = sg.coarser(max(1, math.ceil(res / sg.res_m - 1e-9)))
    c0 = max(0, math.floor((float(ax.min()) - coarse.x0) / coarse.res_m))
    c1 = min(coarse.width, math.ceil((float(ax.max()) - coarse.x0) / coarse.res_m))
    r0 = max(0, math.floor((coarse.top - float(ay.max())) / coarse.res_m))
    r1 = min(coarse.height, math.ceil((coarse.top - float(ay.min())) / coarse.res_m))
    top = coarse.top - r0 * coarse.res_m
    win = g.Grid(coarse.lat0, coarse.lon0, coarse.res_m, coarse.x0 + c0 * coarse.res_m,
                 top - max(0, r1 - r0) * coarse.res_m, max(0, c1 - c0), max(0, r1 - r0))
    xs, ys = win.centres()
    lat, lon = win.latlon(xs, ys)
    inside = np.zeros(win.shape, dtype=bool)
    if win.width and win.height:
        inside = finder.inside([(float(a), float(o)) for a, o in corners], lat, lon)
    flat = np.flatnonzero(inside)
    key = tuple((round(float(a), 7), round(float(o), 7)) for a, o in corners)
    return _Places(key, win, flat, xs.ravel()[flat], ys.ravel()[flat], lat.ravel()[flat], lon.ravel()[flat])


# -- reading an item round every place ---------------------------------------------------------------


@dataclass
class _Reading:
    """An item round every place: how much of it the disk holds (`value`: things counted, or square metres),
    how far the map is trusted for its kind there (`trust`, 0 to 1) and how far the nearest of it stands
    (`near`, metres, inf with none round)."""

    value: np.ndarray
    trust: np.ndarray
    near: np.ndarray


def _middles(polygons: Sequence[np.ndarray]) -> np.ndarray:
    """(N, 2): the middle of each outline's box, metres."""
    lengths = np.array([len(p) for p in polygons], dtype=np.int64)
    some = np.flatnonzero(lengths > 0)
    if not len(some):
        return np.zeros((0, 2))
    pts = np.concatenate([np.asarray(polygons[int(i)], dtype=np.float64).reshape(-1, 2) for i in some])
    starts = np.concatenate([[0], np.cumsum(lengths[some])[:-1]])
    return (np.minimum.reduceat(pts, starts, axis=0) + np.maximum.reduceat(pts, starts, axis=0)) / 2


def things(stack: g.MapStack, kind: str) -> np.ndarray:
    """(N, 2) the things of a counted kind, metres: its points, or its outlines' middles."""
    if kind in g.POINT_KINDS:
        return np.asarray(stack.points.get(kind, np.zeros((0, 2))), dtype=np.float64).reshape(-1, 2)
    if kind == "buildings":
        return _middles(stack.footprints)
    return np.zeros((0, 2))


def _disk(radius_cells: float) -> np.ndarray:
    """Each cell's share inside a disk `radius_cells` wide about the middle cell's centre (4×4 samples)."""
    half = int(math.ceil(radius_cells)) + 1
    off = (np.arange((2 * half + 1) * 4) + 0.5) / 4 - 0.5 - half
    inside = (off[None, :] ** 2 + off[:, None] ** 2 <= radius_cells**2).astype(np.float32)
    size = 2 * half + 1
    return inside.reshape(size, 4, size, 4).mean(axis=(1, 3)).astype(np.float32)


def _read(stack: g.MapStack, item: Item, places: _Places, radius_m: float) -> _Reading:
    sg = stack.grid
    factor = max(1, math.ceil(radius_m / (KERNEL_HALF * sg.res_m) - 1e-9))
    res = sg.res_m * factor
    pad = radius_m + 2 * res
    west, east = float(places.x.min()) - pad, float(places.x.max()) + pad
    south, north = float(places.y.min()) - pad, float(places.y.max()) + pad
    # a window of the map pooled `factor` times, lined up with its cells
    c0 = math.floor((west - sg.x0) / res)
    r0 = math.floor((sg.top - north) / res)
    width = math.ceil((east - sg.x0) / res) - c0
    height = math.ceil((sg.top - south) / res) - r0
    x0, top = sg.x0 + c0 * res, sg.top - r0 * res

    def pooled(layer: np.ndarray, mean: bool) -> np.ndarray:
        out = np.zeros((height * factor, width * factor), np.float32)
        a0, a1 = max(r0 * factor, 0), min((r0 + height) * factor, sg.height)
        b0, b1 = max(c0 * factor, 0), min((c0 + width) * factor, sg.width)
        if a1 > a0 and b1 > b0:
            out[a0 - r0 * factor:a1 - r0 * factor, b0 - c0 * factor:b1 - c0 * factor] = layer[a0:a1, b0:b1]
        if factor > 1:
            out = out.reshape(height, factor, width, factor).sum(axis=(1, 3))
        return out / (factor * factor) if mean else out

    if item.counted:
        found = things(stack, item.kind)
        raster = np.zeros((height, width), np.float32)
        if len(found):
            col = np.floor((found[:, 0] - x0) / res).astype(np.int64)
            row = np.floor((top - found[:, 1]) / res).astype(np.int64)
            ok = (col >= 0) & (col < width) & (row >= 0) & (row < height)
            np.add.at(raster, (row[ok], col[ok]), 1.0)
    else:
        presence = stack.presence.get(item.kind)
        raster = np.zeros((height, width), np.float32)
        if presence is not None:
            raster = (pooled(presence, False) * np.float32(sg.res_m**2)).astype(np.float32)
    known = stack.known.get(item.kind)
    trust_raster = pooled(known, True) if known is not None else np.zeros((height, width), np.float32)
    disk = _disk(radius_m / res)
    summed = cv2.filter2D(raster, cv2.CV_32F, disk, borderType=cv2.BORDER_CONSTANT)
    trust = cv2.filter2D(trust_raster, cv2.CV_32F, disk / disk.sum(), borderType=cv2.BORDER_CONSTANT)
    col = np.clip(np.floor((places.x - x0) / res).astype(np.int64), 0, width - 1)
    row = np.clip(np.floor((top - places.y) / res).astype(np.int64), 0, height - 1)
    held = raster > 0
    if held.any():
        free = np.where(held, 0, 255).astype(np.uint8)
        near = (cv2.distanceTransform(free, cv2.DIST_L2, 5) * np.float32(res))[row, col]
    else:
        near = np.full(places.count, np.inf, np.float32)
    return _Reading(summed[row, col].astype(np.float32), np.clip(trust[row, col], 0.0, 1.0).astype(np.float32),
                    near.astype(np.float32))


# -- found and against everywhere ---------------------------------------------------------------------


def _need(item: Item) -> float:
    return float(item.at_least) if item.counted else THRESHOLDS[item.kind]


def _trusted(item: Item, trust: np.ndarray) -> np.ndarray:
    if item.mapped == "surely":
        return np.ones(trust.shape, dtype=bool)
    if item.mapped == "maybe":
        return np.zeros(trust.shape, dtype=bool)
    return trust >= KNOWN_HIGH


def _verdicts(checks: Sequence[g.Check], places: _Places, items: Sequence[Item]) -> tuple[np.ndarray, int]:
    """(items × places) int8: the analyst's checks settling each item round the places within CHECK_M of
    one, yes 1, no -1, the nearest check winning; and how many checks settled something."""
    out = np.zeros((len(items), places.count), dtype=np.int8)
    if not checks or not places.count:
        return out, 0
    ids = {item.id: i for i, item in enumerate(items)}
    nearest = np.full(out.shape, np.inf)
    used = 0
    for check in checks:
        i = ids.get(check.clue)
        if i is None:
            continue
        x, y = places.grid.xy(np.array(check.lat), np.array(check.lon))
        gap = np.hypot(places.x - float(x), places.y - float(y))
        near = (gap <= CHECK_M) & (gap < nearest[i])
        if not (gap <= CHECK_M).any():
            continue
        used += 1
        out[i, near] = 1 if check.verdict == "yes" else -1
        nearest[i, near] = gap[near]
    return out, used


@dataclass
class _Held:
    """Every item round every place: found, against, and checked (items × places)."""

    found: np.ndarray
    against: np.ndarray
    verdict: np.ndarray

    @property
    def matched(self) -> np.ndarray:
        return self.found.sum(axis=0).astype(np.int64)

    @property
    def counted_against(self) -> np.ndarray:
        return self.against.sum(axis=0).astype(np.int64)


def _held(items: Sequence[Item], readings: Sequence[_Reading], verdict: np.ndarray) -> _Held:
    found = np.stack([r.value >= _need(item) - 1e-6 for item, r in zip(items, readings)])
    trusted = np.stack([_trusted(item, r.trust) for item, r in zip(items, readings)])
    found = (found | (verdict > 0)) & (verdict >= 0)
    against = (~found & trusted) | (verdict < 0)
    return _Held(found, against, verdict)


# -- telling equal places apart ---------------------------------------------------------------------


def _closeness(near: np.ndarray | float, radius_m: float) -> np.ndarray:
    """1 on the thing, 0 at the radius or past it."""
    return np.clip(1.0 - np.asarray(near, dtype=np.float64) / radius_m, 0.0, 1.0)


def _plenty(item: Item, value: np.ndarray | float) -> np.ndarray:
    """How many more than asked of a counted item stand round: 0 as many as asked, toward 1 for many more."""
    need = _need(item)
    return 1.0 - need / np.maximum(np.asarray(value, dtype=np.float64), need)


def _counted_hold(close: np.ndarray | float, plenty: np.ndarray | float) -> np.ndarray:
    """A counted item's hold: its nearest one's closeness, raised halfway to 1 by as many more than asked."""
    near = np.asarray(close, dtype=np.float64)
    return near + (1.0 - near) * np.asarray(plenty, dtype=np.float64) / 2


def _hold(items: Sequence[Item], readings: Sequence[_Reading], held: _Held, radius_m: float) -> np.ndarray:
    """How closely each place holds the items it holds (0 to 1): the mean, over the items found, of how near
    the nearest of each stands, a counted one also by how many more than asked stand round it."""
    if not items:
        return np.zeros(held.found.shape[1])
    parts = np.zeros(held.found.shape)
    for i, (item, reading) in enumerate(zip(items, readings)):
        close = _closeness(reading.near, radius_m)
        parts[i] = _counted_hold(close, _plenty(item, reading.value)) if item.counted else close
    found = held.found
    count = found.sum(axis=0)
    return np.where(count > 0, (parts * found).sum(axis=0) / np.maximum(count, 1), 0.0)


def _steps(hold: np.ndarray) -> np.ndarray:
    return np.round(hold / HOLD_STEP).astype(np.int64)


def _zones(against: np.ndarray, matched: np.ndarray, worth: np.ndarray, hold: np.ndarray) -> np.ndarray:
    """Each place's zone: the places tied with it on everything but depth (as many items, as few against,
    as rare ones, held as closely to a `HOLD_STEP`)."""
    rare, steps = np.round(worth, 9), _steps(hold)
    order = np.lexsort((steps, rare, matched, against))
    a, m, r, h = against[order], matched[order], rare[order], steps[order]
    starts = np.concatenate([[True], (a[1:] != a[:-1]) | (m[1:] != m[:-1]) | (r[1:] != r[:-1]) | (h[1:] != h[:-1])])
    zone = np.empty(len(order), np.int64)
    zone[order] = np.cumsum(starts) - 1
    return zone


def _depth(places: _Places, zone: np.ndarray, wanted: np.ndarray) -> np.ndarray:
    """How deep each place of the `wanted` zones stands in its zone, metres: the distance to the nearest place
    of another zone or to the area's edge (0 for the zones not wanted)."""
    out = np.zeros(places.count)
    if not places.count:
        return out
    width = places.grid.width
    rows, cols = places.flat // width, places.flat % width
    by_zone = np.argsort(zone, kind="stable")
    bounds = np.searchsorted(zone[by_zone], [wanted, wanted + 1])
    for z, lo, hi in zip(wanted, *bounds):
        mine = by_zone[lo:hi]
        r0, c0 = int(rows[mine].min()), int(cols[mine].min())
        # the zone's box, a cell to spare: what lies past it is another zone or outside the area
        mask = np.zeros((int(rows[mine].max()) - r0 + 3, int(cols[mine].max()) - c0 + 3), np.uint8)
        mask[rows[mine] - r0 + 1, cols[mine] - c0 + 1] = 1
        depth = cv2.distanceTransform(mask, cv2.DIST_L2, 5)
        out[mine] = depth[rows[mine] - r0 + 1, cols[mine] - c0 + 1] * places.grid.res_m
    return out


def _ranked(candidates: np.ndarray, against: np.ndarray, matched: np.ndarray, worth: np.ndarray, hold: np.ndarray,
            depth: np.ndarray) -> np.ndarray:
    """`candidates` best first: fewest against, most found, the rarest, held closest, deepest in their zone."""
    c = candidates
    return c[np.lexsort((-depth[c], -_steps(hold[c]), -worth[c], -matched[c], against[c]))]


def _order(candidates: np.ndarray, places: _Places, against: np.ndarray, matched: np.ndarray, worth: np.ndarray,
           hold: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The best `POOL` of `candidates`, ranked, and every place's depth in its zone (the zones of the best
    `POOL` only, each read whole: a zone cut by the pool keeps its depth)."""
    first = _ranked(candidates, against, matched, worth, hold, np.zeros(places.count))[:POOL]
    zone = _zones(against, matched, worth, hold)
    _, at = np.unique(zone[first], return_index=True)
    wanted = zone[first][np.sort(at)][:DEPTH_ZONES]
    depth = _depth(places, zone, wanted)
    return _ranked(candidates, against, matched, worth, hold, depth)[:POOL], depth


# -- the best places, read closer -----------------------------------------------------------------


def _spread(x: np.ndarray, y: np.ndarray, order: np.ndarray, apart: float, most: int) -> list[int]:
    """The first of `order` standing at least `apart` from every one kept before, `most` at most (the kept
    ones bucketed by cells `apart` wide, so each candidate looks at its nine cells only)."""
    kept: list[int] = []
    buckets: dict[tuple[int, int], list[int]] = {}
    cx = np.floor(x / apart).astype(np.int64)
    cy = np.floor(y / apart).astype(np.int64)
    for i in order.tolist():
        if len(kept) >= most:
            break
        bx, by = int(cx[i]), int(cy[i])
        near = [j for dx in (-1, 0, 1) for dy in (-1, 0, 1) for j in buckets.get((bx + dx, by + dy), ())]
        if near and min(math.hypot(x[j] - x[i], y[j] - y[i]) for j in near) < apart:
            continue
        kept.append(int(i))
        buckets.setdefault((bx, by), []).append(int(i))
    return kept


@dataclass
class _Round:
    """An item's things round one place, nearest first: metres, how far each stands, and how much of the item
    the disk holds (things counted, or square metres)."""

    xy: np.ndarray
    distance: np.ndarray
    count: int
    amount: float


def _round(stack: g.MapStack, item: Item, x: float, y: float, radius_m: float,
           sorted_things: tuple[np.ndarray, np.ndarray] | None) -> _Round:
    """The item's things within the disk about (x, y): its points or outlines' middles, else the map's
    cells holding its kind."""
    if sorted_things is not None:
        pts, xs = sorted_things
        lo, hi = np.searchsorted(xs, [x - radius_m, x + radius_m])
        near = pts[lo:hi]
        d = np.hypot(near[:, 0] - x, near[:, 1] - y)
        keep = d <= radius_m
        near, d = near[keep], d[keep]
        amount = float(len(d))
    else:
        sg = stack.grid
        presence = stack.presence.get(item.kind)
        if presence is None:
            return _Round(np.zeros((0, 2)), np.zeros(0), 0, 0.0)
        c0 = max(0, math.floor((x - radius_m - sg.x0) / sg.res_m))
        c1 = min(sg.width, math.ceil((x + radius_m - sg.x0) / sg.res_m))
        r0 = max(0, math.floor((sg.top - y - radius_m) / sg.res_m))
        r1 = min(sg.height, math.ceil((sg.top - y + radius_m) / sg.res_m))
        window = presence[r0:r1, c0:c1]
        rows, cols = np.nonzero(window > 0)
        near = np.stack([sg.x0 + (cols + c0 + 0.5) * sg.res_m, sg.top - (rows + r0 + 0.5) * sg.res_m], axis=1)
        d = np.hypot(near[:, 0] - x, near[:, 1] - y)
        keep = d <= radius_m
        near, d = near[keep], d[keep]
        amount = float(window[rows[keep], cols[keep]].sum()) * sg.res_m**2
    order = np.argsort(d, kind="stable")
    return _Round(near[order], d[order], len(order), amount)


def _origin(stack: g.MapStack, kind: str, x: float, y: float) -> str:
    origin = stack.origin.get(kind)
    if origin is None:
        return ""
    sg = stack.grid
    col, row = int((x - sg.x0) // sg.res_m), int((sg.top - y) // sg.res_m)
    if not (0 <= col < sg.width and 0 <= row < sg.height):
        return ""
    code = int(origin[row, col])
    return g.ORIGINS[code] if 0 < code < len(g.ORIGINS) else ""


def _pair_distance(a: _Round, b: _Round, pair: Pair) -> float | None:
    """The distance of the two things that best keep the pair's bounds, None when neither item has any."""
    if not a.count or not b.count:
        return None
    pa, pb = a.xy[:PAIR_POINTS], b.xy[:PAIR_POINTS]
    d = np.hypot(pa[:, None, 0] - pb[None, :, 0], pa[:, None, 1] - pb[None, :, 1]).ravel()
    low = pair.beyond_m or 0.0
    high = math.inf if pair.within_m is None else pair.within_m
    ok = d[(d >= low) & (d <= high)]
    if len(ok):
        return float(ok.min())
    # none keeps them: the nearest miss, said
    return float(d.min()) if d.min() > high else float(d.max())


def _pair_holds(pair: Pair, distance: float) -> bool:
    return (pair.beyond_m or 0.0) <= distance <= (math.inf if pair.within_m is None else pair.within_m)


def _pair_why(names: Mapping[str, Item], pair: Pair, distance: float | None, holds: bool) -> str:
    a, b = _names(names[pair.a])[0], _names(names[pair.b])[1]
    if distance is None:
        return f"{a} and the {b} are not both round here"
    said = []
    if pair.beyond_m:
        said.append(f"at least {explain.distance(pair.beyond_m)}")
    if pair.within_m is not None:
        said.append(f"within {explain.distance(pair.within_m)}")
    bound = " and ".join(said)
    if holds:
        return f"{a} {explain.distance(distance)} from the {b}, {bound}"
    return f"{a} {explain.distance(distance)} from the {b}, not {bound}"


# -- the search ----------------------------------------------------------------------------------


def _loaded(stack: g.MapStack, kind: str) -> bool:
    """Whether the map data was read for `kind` (as score.py has it): a blank layer trusted nowhere, with no
    points, was not asked for."""
    points = stack.points.get(kind)
    if points is not None and len(points):
        return True
    return any(layer is not None and bool(np.any(layer)) for layer in (stack.known.get(kind), stack.presence.get(kind)))


def _levels(matched: np.ndarray, against: np.ndarray) -> list[dict[str, int]]:
    side = int(matched.max()) + 1 if len(matched) else 1
    counts = np.bincount(against.astype(np.int64) * side + matched.astype(np.int64))
    rows = sorted(((int(k) // side, int(k) % side, int(counts[k])) for k in np.flatnonzero(counts)),
                  key=lambda r: (r[0], -r[1]))
    return [{"against": a, "matched": m, "places": c} for a, m, c in rows]


def _heat(places: _Places, matched: np.ndarray, against: np.ndarray) -> dict[str, Any]:
    shape = places.grid.shape
    m = np.full(shape, 255, dtype=np.uint8)
    a = np.full(shape, 255, dtype=np.uint8)
    m.ravel()[places.flat] = np.minimum(matched, 254)
    a.ravel()[places.flat] = np.minimum(against, 254)
    south, west, north, east = places.grid.bounds() if places.grid.width and places.grid.height else (0.0,) * 4
    return {"bounds": [south, west, north, east], "width": int(shape[1]), "height": int(shape[0]),
            "matched": base64.b64encode(m.tobytes()).decode("ascii"),
            "against": base64.b64encode(a.tobytes()).decode("ascii")}


def search(stack: g.MapStack, area: Sequence[tuple[float, float]], items: Sequence[Item], radius_m: float, *,
           pairs: Sequence[Pair] = (), checks: Sequence[g.Check] = (), cache: Cache | None = None,
           views: Mapping[tuple[str, str], tag_views.View] | None = None) -> dict[str, Any]:
    """Rank the places of `area` by how many `items` the map holds within `radius_m` of them.

    `views` hold what each tagged item reads, by tag and kind (`tags.view`); `cache` the readings kept for
    this map. Returns the Result JSON (api/landmarks_pattern.py). Raises ValueError on an item whose kind
    is unknown, a tag no view was read for, or a pair naming no item.
    """
    started = time.monotonic()
    if len(area) < 3:
        raise ValueError("an area needs three corners at least")
    views = views or {}
    for item in items:
        if item.kind not in g.KINDS:
            raise ValueError(f"unknown kind {item.kind!r}")
        if item.tag is not None and (item.tag, item.kind) not in views:
            raise ValueError(f"no map was read for the tag {item.tag!r}")
    ids = {item.id for item in items}
    for pair in pairs:
        if pair.a not in ids or pair.b not in ids:
            raise ValueError("a pair names an item that is not searched")
    cache = cache if cache is not None else Cache()
    with cache.lock:
        cache.bind(stack)
        return _search(stack, area, items, radius_m, pairs, checks, cache, views, started)


def _search(stack: g.MapStack, area: Sequence[tuple[float, float]], items: Sequence[Item], radius_m: float,
            pairs: Sequence[Pair], checks: Sequence[g.Check], cache: Cache,
            views: Mapping[tuple[str, str], tag_views.View], started: float) -> dict[str, Any]:
    corners = tuple((float(a), float(o)) for a, o in area)
    places = cache.get(("pattern-places", corners), lambda: _places(stack, corners))

    def own(item: Item) -> g.MapStack:
        return stack if item.tag is None else views[(item.tag, item.kind)].stack

    def version(item: Item) -> str:
        """Which reading of a tag's view: a country pack read since gives another, read afresh (as the score)."""
        return "" if item.tag is None else views[(item.tag, item.kind)].version

    def loaded(item: Item) -> bool:
        key = ("pattern-loaded", item.kind, item.tag, version(item))
        return bool(cache.get(key, lambda: _loaded(own(item), item.kind)))

    def read(item: Item) -> _Reading:
        key = ("pattern-read", item.kind, item.tag, version(item), round(radius_m, 3), places.key)
        reading: _Reading = cache.get(key, lambda: _read(own(item), item, places, radius_m))
        return reading

    def counted(item: Item) -> np.ndarray:
        key = ("pattern-things", item.kind, item.tag, version(item))
        found: np.ndarray = cache.get(key, lambda: things(own(item), item.kind))
        return found

    unloaded = [item for item in items if not loaded(item)]
    scored = [item for item in items if item not in unloaded]
    readings = [read(item) for item in scored]
    verdict, used = _verdicts(checks, places, scored)
    n = len(scored)
    if n:
        held = _held(scored, readings, verdict)
        matched, against = held.matched, held.counted_against
        share = held.found.mean(axis=1) if places.count else np.zeros(n)
    else:
        held = _Held(np.zeros((0, places.count), bool), np.zeros((0, places.count), bool), verdict)
        matched = against = np.zeros(places.count, np.int64)
        share = np.zeros(0)
    weight = np.minimum(-np.log(np.maximum(share, 1e-9)), WEIGHT_MAX)
    worth = (held.found * weight[:, None]).sum(axis=0) if n else np.zeros(places.count)

    hold = _hold(scored, readings, held, radius_m)
    order, depth = _order(np.flatnonzero(matched > 0), places, against, matched, worth, hold)
    apart = min(max(radius_m, SPREAD_MIN_M), SPREAD_MAX_M)
    shortlist = _spread(places.x, places.y, order, apart, SHORTLIST)
    sorted_things: dict[int, tuple[np.ndarray, np.ndarray] | None] = {}
    for i, item in enumerate(scored):
        if item.counted:
            found = counted(item)
            by_x = np.argsort(found[:, 0], kind="stable")
            sorted_things[i] = (found[by_x], found[by_x, 0])
        else:
            sorted_things[i] = None
    by_id = {item.id: i for i, item in enumerate(scored)}
    names = {item.id: item for item in scored}
    spots: list[dict[str, Any]] = []
    for p in shortlist:
        x, y = float(places.x[p]), float(places.y[p])
        rounds = [_round(own(item), item, x, y, radius_m, sorted_things[i]) for i, item in enumerate(scored)]
        lines = [_item_line(own(item), item, rounds[i], held, readings[i], i, p, places, radius_m)
                 for i, item in enumerate(scored)]
        pair_lines = []
        for pair in pairs:
            if pair.a not in by_id or pair.b not in by_id:
                continue  # an item of it was not loaded: it tells nothing
            ia, ib = by_id[pair.a], by_id[pair.b]
            both = all(lines[k]["state"] in ("found", "checked") and rounds[k].count for k in (ia, ib))
            distance = _pair_distance(rounds[ia], rounds[ib], pair) if both else None
            holds = distance is not None and _pair_holds(pair, distance)
            trusted = bool(_trusted(scored[ia], readings[ia].trust[p:p + 1])[0]
                           and _trusted(scored[ib], readings[ib].trust[p:p + 1])[0])
            state = "found" if holds else ("against" if both and trusted else "unknown")
            why = _pair_why(names, pair, distance, holds)
            pair_lines.append({"a": pair.a, "b": pair.b, "state": state,
                               "distance_m": None if distance is None else int(round(distance)),
                               "why": why if state != "unknown" or distance is None else explain.unknown(why)})
        states = [line["state"] for line in lines] + [line["state"] for line in pair_lines]
        spots.append({
            "lat": round(float(places.lat[p]), 6), "lon": round(float(places.lon[p]), 6),
            "matched": sum(s in ("found", "checked") for s in states), "against": states.count("against"),
            "of": len(states), "items": lines, "pairs": pair_lines, "worth": round(float(worth[p]), 3),
            "hold": round(_spot_hold(scored, rounds, lines, pairs, pair_lines, radius_m), 3),
            "depth_m": int(round(float(depth[p]))),
        })
    spots.sort(key=lambda s: (s["against"], -s["matched"], -s["worth"], -round(s["hold"] / HOLD_STEP), -s["depth_m"]))
    spots = spots[:SPOTS_MAX]

    all_but_one: list[dict[str, Any]] = []
    if n >= 2:
        near_all, _ = _order(np.flatnonzero(matched == n - 1), places, against, matched, worth, hold)
        for p in _spread(places.x, places.y, near_all, apart, SPOTS_MAX):
            missing = int(np.flatnonzero(~held.found[:, p])[0])
            all_but_one.append({"lat": round(float(places.lat[p]), 6), "lon": round(float(places.lon[p]), 6),
                                "missing": scored[missing].id, "against": int(against[p])})

    return {
        "of": n + sum(1 for pair in pairs if pair.a in by_id and pair.b in by_id),
        "radius_m": radius_m,
        "heat": _heat(places, matched, against),
        "levels": _levels(matched, against) if places.count else [],
        "spots": spots,
        "all_but_one": all_but_one,
        "worth": [{"id": item.id, "share": round(float(share[i]), 3), "says": worth_says(item, float(share[i]))}
                  for i, item in enumerate(scored)],
        "weak": [{"id": item.id, "share": round(float(share[i]), 2), "says": weak_says(item, float(share[i]))}
                 for i, item in enumerate(scored) if share[i] > WEAK_SHARE],
        "unloaded": [{"id": item.id, "says": _unloaded_says(item, views)} for item in unloaded],
        "thin": [],  # the API fills it from the map's coverage (coverage.thin_lines)
        "credits": list(stack.credits),
        "missing": list(stack.missing),
        "checks_used": used,
        "took_s": round(time.monotonic() - started, 2),
    }


def _spot_hold(items: Sequence[Item], rounds: Sequence[_Round], lines: Sequence[dict[str, Any]], pairs: Sequence[Pair],
               pair_lines: Sequence[dict[str, Any]], radius_m: float) -> float:
    """How closely a spot holds what it holds, read off its things (`_hold`), a pair held within its bound
    counting by how far within."""
    parts: list[float] = []
    for item, found_round, line in zip(items, rounds, lines):
        if line["state"] not in ("found", "checked") or not found_round.count:
            continue
        close = float(_closeness(float(found_round.distance[0]), radius_m))
        parts.append(float(_counted_hold(close, _plenty(item, found_round.amount))) if item.counted else close)
    by_ab = {(pair.a, pair.b): pair for pair in pairs}
    for line in pair_lines:
        pair = by_ab.get((line["a"], line["b"]))
        if line["state"] == "found" and pair is not None and pair.within_m and line["distance_m"] is not None:
            parts.append(max(0.0, 1.0 - line["distance_m"] / pair.within_m))
    return sum(parts) / len(parts) if parts else 0.0


def _unloaded_says(item: Item, views: Mapping[tuple[str, str], tag_views.View]) -> str:
    view = views.get((item.tag, item.kind)) if item.tag is not None else None
    if view is not None and view.unread:
        return view.unread
    return explain.unloaded(item.tag or item.kind)


def _item_line(stack: g.MapStack, item: Item, found_round: _Round, held: _Held, reading: _Reading, i: int, p: int,
               places: _Places, radius_m: float) -> dict[str, Any]:
    """One item round one place: found (with the nearest of it), checked, against or unknown, and why."""
    verdict = int(held.verdict[i, p])
    x, y = float(places.x[p]), float(places.y[p])
    # how many of it stand round the place, for a thing counted one by one (None for a road, water, a wood)
    out: dict[str, Any] = {"id": item.id, "state": "", "at": None, "distance_m": None,
                           "count": found_round.count if item.counted else None, "origin": "", "why": ""}
    if found_round.count:
        nx, ny = (float(v) for v in found_round.xy[0])
        lat, lon = stack.grid.latlon(np.array(nx), np.array(ny))
        out.update(at=[round(float(lat), 6), round(float(lon), 6)],
                   distance_m=int(round(float(found_round.distance[0]))), origin=_origin(stack, item.kind, nx, ny))
    if verdict:
        out["state"] = "checked" if verdict > 0 else "against"
        out["origin"] = CHECKED
        out["why"] = explain.checked(item.tag or item.kind, verdict > 0)
        return out
    # read again from the things themselves: the heat's cells round the disk's edge
    if found_round.amount >= _need(item) - 1e-6 and found_round.count:
        out["state"] = "found"
        azimuth = float(g.azimuth(np.array(found_round.xy[0, 0] - x), np.array(found_round.xy[0, 1] - y)))
        out["why"] = found_why(item, found_round.count, float(found_round.distance[0]), azimuth, radius_m)
        return out
    why = missing_why(item, found_round.count if item.counted else 0, radius_m)
    if _trusted(item, reading.trust[p:p + 1])[0]:
        out["state"] = "against"
        out["why"] = why
    else:
        out["state"] = "unknown"
        out["why"] = explain.unknown(why)
    return out
