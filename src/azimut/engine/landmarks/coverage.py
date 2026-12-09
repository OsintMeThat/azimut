"""How far the map can be trusted over an area, so a blank map never reads as an empty land.

OpenStreetMap is the map Landmarks reads first, and in much of the world it is thin: in a tile of Taiz it
draws 27 buildings where Microsoft's machine tracing finds 7,500. A place where the map has no minaret is
then no evidence that it has none. Two other sources say how thin it is:

- **Overture's buildings** merge OpenStreetMap's footprints with Microsoft's and Google's, which cover
  nearly every built place. OpenStreetMap's share of them, tile by tile (zoom 14, about 2.4 km), is how
  complete it is there: a mapper who drew the buildings drew the roads and the mosques too.
- **ESA WorldCover** says where the land is built up. Built-up land that no map draws a building on is
  thin, and land with neither is open country, where an empty map is likely right.

From these, `known_layers` gives each kind a raster of how far its absence can be trusted (`MapStack.known`):
water near 1 wherever it was read in the detail ring (OpenStreetMap's water and WorldCover's agree almost
everywhere) and lower past it, where the map keeps no streams or ponds; the
kinds WorldCover reads (trees, fields) fairly high wherever it was read, and the kinds only OpenStreetMap
holds (roads, rail, buildings without Overture, places of worship, towers) lower where it holds a small
share of the buildings. A cell no source could read is 0 for every kind. The numbers are rules of thumb,
not measurements; they only have to rank a well-mapped place above a thin one.

`thin_lines` says the same in words for the analyst, and `tiles` gives the per-tile counts for the map's
"thin map here" layer.
"""

from __future__ import annotations

import threading
import weakref
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np

from . import grid as g

#: Built-up share (WorldCover) under which a tile is open country.
OPEN_LAND = 0.02
#: Fewer buildings than this, on both maps together, say nothing about either.
FEW_BUILDINGS = 50
#: OpenStreetMap's share of the buildings at or past which the map is not said to be thin.
THIN_BELOW = 0.8

# How far a kind's absence is trusted, by what was read (see the module's note).
WATER_BOTH = 0.95  # OpenStreetMap's water and WorldCover's both read
WATER_ONE = 0.85  # one of them
# the far ring's zoom 12 drops streams and ponds, and WorldCover's 10 m misses a stream: the sea, the
# lakes and the wide rivers are there, but its absence of water is no ground to rule a place out
WATER_FAR_BOTH = 0.6
WATER_FAR_ONE = 0.5
RAIL = 0.9  # rail is mapped early and well, wherever OpenStreetMap was read
RAIL_FAR = 0.85
BUILDINGS_OVERTURE = 0.9  # Overture's footprints, machine-traced almost everywhere
TREES_WORLDCOVER = 0.85
FIELD_WORLDCOVER = 0.8
# (floor, slope) on OpenStreetMap's completeness, for the kinds it alone holds
ROAD = (0.4, 0.55)
ROAD_FAR = (0.3, 0.4)  # zoom 12 drops the tracks
BUILDINGS_OSM = (0.2, 0.7)
LANDCOVER_OSM = (0.3, 0.5)
WORSHIP = (0.15, 0.65)
TOWER = (0.1, 0.5)  # Overture's towers are OpenStreetMap's, and towers are mapped late

#: What the far ring leaves out, in the words of `thin_lines`.
FAR_NAMES = {"buildings": "buildings", "worship": "places of worship", "tower": "towers"}


@dataclass
class TileCover:
    """One zoom 14 tile of the area's detail ring and how complete the map is there.

    `rect` is the tile's rows and columns on the stack's grid (r0, r1, c0, c1), the cells whose centres it
    holds. `osm` and `all` are the buildings OpenStreetMap and Overture draw in it, None until read (or,
    for Overture, past its reach: `near` is False). `built_up` is WorldCover's share of built-up land.
    """

    key: tuple[int, int, int]
    bounds: tuple[float, float, float, float]  # south, west, north, east
    rect: tuple[int, int, int, int]
    near: bool = False
    osm: int | None = None
    all: int | None = None
    built_up: float | None = None


@dataclass(frozen=True)
class Reads:
    """Where each source could be read, as cells of the stack's grid."""

    osm: np.ndarray  # bool: an OpenStreetMap tile was read over the cell
    worldcover: np.ndarray  # bool: WorldCover has pixels in the cell
    base: np.ndarray  # bool: Overture's towers and minarets were read over the cell
    detail: tuple[int, int, int, int]  # rows and columns of the detail ring (r0, r1, c0, c1)
    overture: np.ndarray | None = None  # bool: Overture's buildings were read over the cell (else: the covers')


def share(cover: TileCover) -> float | None:
    """OpenStreetMap's share of the buildings both maps draw in a tile; None when unknown or none."""
    if cover.osm is None or cover.all is None:
        return None
    total = max(cover.all, cover.osm)
    return None if total == 0 else cover.osm / total


def completeness(cover: TileCover) -> float:
    """How complete OpenStreetMap is in a tile, 0 to 1, from its share of the buildings and the built land."""
    held = share(cover)
    if held is not None:
        return held
    open_land = cover.built_up is not None and cover.built_up <= OPEN_LAND
    if cover.all == 0:
        # neither map has a building: open country, or built land nobody has traced
        if cover.built_up is None or open_land:
            return 0.8
        return 0.3
    # Overture not read here
    if cover.built_up is None:
        return 0.5
    if open_land:
        return 0.7
    return 0.15 if cover.osm == 0 else 0.5


def known_layers(
    shape: tuple[int, int], kinds: Sequence[str], covers: Sequence[TileCover], reads: Reads,
    detail_zoom: int = 14,
) -> dict[str, np.ndarray]:
    """`MapStack.known` for the kinds read: float32 rasters, 0 where nothing could be read.

    `detail_zoom` is the zoom the detail ring was read at (a big area's is coarser, `data.LOST_AT`): at 13
    it holds no places of worship and only the larger buildings, which are then trusted nowhere but where
    Overture's footprints are read; at 12 it is trusted as the far ring is, every kind.
    """
    f32 = np.float32
    level = [completeness(cover) for cover in covers if cover.osm is not None]
    complete = np.full(shape, float(np.median(level)) if level else 0.5, dtype=np.float32)
    overture = np.zeros(shape, dtype=bool) if reads.overture is None else reads.overture
    for cover in covers:
        r0, r1, c0, c1 = cover.rect
        complete[r0:r1, c0:c1] = completeness(cover)
        if cover.all is not None and reads.overture is None:
            overture[r0:r1, c0:c1] = True
    detail = np.zeros(shape, dtype=bool)
    if detail_zoom > 12:
        r0, r1, c0, c1 = reads.detail
        detail[r0:r1, c0:c1] = True
    # what only zoom 14 holds: the small buildings, the places of worship
    fine = detail if detail_zoom >= 14 else np.zeros(shape, dtype=bool)
    osm, worldcover = reads.osm, reads.worldcover

    def held(rule: tuple[float, float], where: np.ndarray) -> np.ndarray:
        floor, slope = rule
        layer = complete * f32(slope)
        layer += f32(floor)
        layer[~where] = 0
        return layer

    def either(both: float, one: float) -> np.ndarray:
        return np.where(osm & worldcover, f32(both), np.where(osm | worldcover, f32(one), f32(0)))

    out: dict[str, np.ndarray] = {}
    for kind in kinds:
        if kind == "water":
            layer = np.where(detail, either(WATER_BOTH, WATER_ONE), either(WATER_FAR_BOTH, WATER_FAR_ONE))
        elif kind == "road":
            layer = np.where(detail, held(ROAD, osm), held(ROAD_FAR, osm))
        elif kind == "rail":
            layer = np.where(osm, np.where(detail, f32(RAIL), f32(RAIL_FAR)), f32(0))
        elif kind == "buildings":
            layer = np.where(detail & overture, f32(BUILDINGS_OVERTURE), held(BUILDINGS_OSM, osm & fine))
        elif kind == "trees":
            layer = np.where(worldcover, f32(TREES_WORLDCOVER), held(LANDCOVER_OSM, osm))
        elif kind == "field":
            layer = np.where(worldcover, f32(FIELD_WORLDCOVER), held(LANDCOVER_OSM, osm))
        elif kind == "worship":
            layer = held(WORSHIP, osm & fine)
        elif kind == "tower":
            layer = held(TOWER, reads.base)
        else:
            raise ValueError(f"{kind} is not a kind Landmarks reads")
        out[kind] = layer.astype(np.float32, copy=False)
    return out


def _listed(names: Sequence[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def say(covers: Sequence[TileCover], *, overture_asked: bool, far_kinds: Sequence[str],
        far_km: float, lost: dict[str, str] | None = None) -> list[str]:
    """What the analyst is told about a thin map over the area, one sentence each. `lost` is what a big
    area's detail ring leaves out (`data.LOST_AT`), `far_kinds` what the far ring does, past `far_km`."""
    lines: list[str] = []
    near = [c for c in covers if c.near and c.osm is not None and c.all is not None]
    osm = sum(c.osm or 0 for c in near)
    total = sum(max(c.all or 0, c.osm or 0) for c in near)
    if total >= FEW_BUILDINGS and osm < THIN_BELOW * total:
        if osm == 0:
            lines.append("OpenStreetMap has none of the buildings Overture holds here.")
        else:
            lines.append(f"OpenStreetMap has {max(1, round(100 * osm / total))}% of the buildings Overture holds here.")
    if any(c.all == 0 and c.built_up is not None and c.built_up > OPEN_LAND for c in near):
        lines.append("Some built-up land here has no building on any map.")
    if overture_asked and not near and not lost:
        lines.append("Without Overture's buildings, how complete OpenStreetMap is here is not known.")
    if lost:
        lines.append(f"Over an area this big, {_listed(list(lost.values()))} are not read.")
    names = [FAR_NAMES[kind] for kind in FAR_NAMES if kind in far_kinds and kind not in (lost or {})]
    if names:
        lines.append(f"Past {far_km:g} km from the area, {_listed(names)} are not read.")
    return lines


# -- the lines kept with each stack --------------------------------------------------

_said_lock = threading.Lock()
_said: dict[int, tuple[weakref.ref[g.MapStack], list[str]]] = {}


def remember(stack: g.MapStack, lines: list[str]) -> None:
    """Keep a stack's thin-map lines for as long as the stack itself lives.

    Held by a weak reference, and the lines of stacks gone since are dropped here rather than from a
    callback, which the collector could run while this very lock is held.
    """
    with _said_lock:
        for key in [key for key, (ref, _lines) in _said.items() if ref() is None]:
            del _said[key]
        _said[id(stack)] = (weakref.ref(stack), list(lines))


def thin_lines(stack: g.MapStack) -> list[str]:
    """What the analyst is told about a thin map under a stack (`data` keeps them as it builds it).

    A stack this module was never told about (one laid by hand in a test) has no counts to compare: [].
    """
    with _said_lock:
        kept = _said.get(id(stack))
    if kept is None or kept[0]() is not stack:
        return []
    return list(kept[1])


def tiles(prepared_id: str) -> dict[str, Any]:
    """The per-tile counts of a prepared area, for the "thin map here" layer, and its lines.

    Only the tiles both maps could be read over are listed; the lines say when there are none. Raises
    KeyError for an id `data.prepare` never gave (or has since forgotten).
    """
    from . import data  # data builds on this module

    covers, lines = data.covers(prepared_id)
    listed = []
    for cover in covers:
        if cover.osm is None or cover.all is None:
            continue
        south, west, north, east = cover.bounds
        held = share(cover)
        listed.append({
            "bounds": [round(south, 6), round(west, 6), round(north, 6), round(east, 6)],
            "osm": cover.osm,
            "all": max(cover.all, cover.osm),
            "share": None if held is None else round(held, 3),
            "built_up": None if cover.built_up is None else round(cover.built_up, 3),
        })
    return {"tiles": listed, "says": lines}
