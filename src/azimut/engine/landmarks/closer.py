"""Look closer: where on the imagery each clue should stand from a place, for the analyst's own eye.

The imagery shows what the map lacks (an antenna in neither OpenStreetMap nor Overture). So for the best
places the engine says where each clue should stand from there, the analyst looks at the imagery on that
ground and answers yes or no, and the answer comes back to the score as a `grid.Check`. Nothing here reads
the map: it is geometry about a place and a heading, said as a card per place and clue.

**Where a clue should stand**, from a place facing `heading`:

- *clicked* (`how` "click", or a side): its wedge (`Clue.span`) turned to the heading, between the
  distances it is looked for at (`Clue.reach`, the analyst's slack included), as the score reads it.
- *drawn* (`how` "photo" or "plan"): its shape laid at the heading (`grid.to_world`), each point of it
  loosened by its `give`: its distance `give.distance` times nearer or farther, turned `give.angle` either
  way about the eye, and never less than `give.metres` round it. A line is read as points along it and
  the ground between them, an outline with its inside.

The outline is the ground the clue says, never cut inside it: an arc is traced a hair out, and the union
of the loosened points is drawn on a small raster and traced (`_union`), grown by a cell or two. It is not
the score's own reading to the metre: the score reads in 5° bins and rounds its rings outward, so it can
count a thing a little outside the outline. The box is the outline's own, never cropped.

**As small as honest.** A card is the ground a clue may stand on and no more, at the zoom that fits its
box in `CARD_PX` pixels, so a far band gets a coarser one. A box wider than `SPAN_MAX_M` either way is
not offered, since nobody reads that much ground in one look, and is said in `left_out` with why.
At most `CARDS_MAX` cards, in the order asked: the places as given, best first, and each place's clues
in the order asked (unknown ones first, as the sheet asks them).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from .. import terrain, tiles
from . import grid as g

#: The most cards one look takes: a sheet answered in a minute or two.
CARDS_MAX = 60
#: The most places one look is asked about.
SPOTS_MAX = 30
#: The widest box a card may cover either way, metres: past it, a look reads nothing.
SPAN_MAX_M = 16_000.0
#: The most pixels a card's box spans at its zoom, on its longer side (half that at least).
CARD_PX = 256
#: The zooms a card is read at: coarse enough for a far band, no deeper than the free imagery goes.
ZOOM_MIN, ZOOM_MAX = 10, 18
#: An arc is traced every this many degrees.
ARC_STEP_DEG = 2.0
#: The points a drawn line is read at, along its length.
LINE_SAMPLES = 48
#: The cells across the raster a drawn clue's outline is traced on.
UNION_CELLS = 256
#: How far the traced outline is grown, cells, so it still holds what it simplified away.
UNION_GROW = 2
#: How far the traced outline may be simplified, cells.
UNION_EPS = 1.5
#: The points an outline is said in, at most.
OUTLINE_POINTS_MAX = 160
#: Where a heading of none is said: a place facing any way has no wedge to look in.
NO_HEADING = "This place has no heading to look from."
TOO_WIDE = "Too much ground to read in one look: give it a nearer band, a measured distance or less give."
NOT_SEEN = "Said none that way: there is nothing to look for."
NOT_PLACED = "This clue says no way to look."


@dataclass(frozen=True)
class Spot:
    """A place to look from: where the camera stands, the way it faced, and the clues asked there."""

    lat: float
    lon: float
    heading: float | None
    ids: tuple[str, ...] | None = None


@dataclass(frozen=True)
class Region:
    """Where a clue should stand from a place: an outline in metres east and north of the place."""

    outline: np.ndarray
    #: (west, south, east, north) metres, of everything the outline was made of.
    box: tuple[float, float, float, float]
    #: The distances from the eye it spans, metres.
    reach: tuple[float, float]
    #: The compass way from the eye to its middle (the drawing's own middle for a drawn clue), degrees.
    azimuth: float
    #: The drawn shape laid on the ground, metres, or None for a click.
    laid: np.ndarray | None = None
    laid_kind: str | None = None


# -- the ground a clue stands on ---------------------------------------------------------


def _sector(start: float, end: float, near: float, far: float) -> np.ndarray:
    """An annular sector about the eye, clockwise from compass `start` to `end`: (N, 2) metres east, north."""
    steps = max(2, math.ceil(abs(end - start) / ARC_STEP_DEG) + 1)
    az = np.radians(np.linspace(start, end, steps))
    # the outer arc traced a hair out, so its chords still hold the arc
    out = far / math.cos(math.radians(abs(end - start) / (steps - 1)) / 2)
    outer = np.stack([out * np.sin(az), out * np.cos(az)], axis=1)
    if near <= 0:
        return np.concatenate([outer, np.zeros((1, 2))])
    inner = np.stack([near * np.sin(az[::-1]), near * np.cos(az[::-1])], axis=1)
    return np.concatenate([outer, inner])


def _loosened(x: float, y: float, give: g.Give) -> np.ndarray:
    """The ground a drawn point may stand on: its distance `give.distance` times either way, turned
    `give.angle` either way about the eye, and at least `give.metres` round it."""
    r = math.hypot(x, y)
    metres = max(give.metres, 0.0)
    factor = max(give.distance, 1.0)
    if r <= metres:  # the eye is inside its room: a disc round the eye holds it
        return _sector(0.0, 360.0, 0.0, r * factor + metres)
    az = math.degrees(math.atan2(x, y))
    half = max(give.angle, math.degrees(math.asin(min(1.0, metres / r))))
    near = max(0.0, min(r / factor, r - metres))
    far = max(r * factor, r + metres)
    if half >= 180.0:
        return _sector(0.0, 360.0, 0.0, far)
    return _sector(az - half, az + half, near, far)


def _samples(shape: g.Shape, points: np.ndarray) -> list[np.ndarray]:
    """The runs of points a shape is read along, laid on the ground: a line along its length, an
    outline round its edge (closed), a lone point by itself."""
    if len(points) < 2:
        return [points]
    if shape.kind == "polygon":
        points = np.concatenate([points, points[:1]])
    step = np.hypot(*np.diff(points, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(step)])
    if along[-1] <= 0:
        return [points[:1]]
    at = np.linspace(0.0, along[-1], LINE_SAMPLES)
    return [np.stack([np.interp(at, along, points[:, 0]), np.interp(at, along, points[:, 1])], axis=1)]


def _union(pieces: Sequence[np.ndarray], filled: Sequence[np.ndarray]) -> np.ndarray:
    """One outline round every piece, in metres: drawn on a raster `UNION_CELLS` across, holes filled,
    traced, grown by `UNION_GROW` cells so it still holds them once simplified."""
    everything = np.concatenate([*pieces, *filled])
    west, south = everything.min(axis=0)
    east, north = everything.max(axis=0)
    cell = max(east - west, north - south, 1.0) / UNION_CELLS
    pad = UNION_GROW + 2
    width = int(math.ceil((east - west) / cell)) + 2 * pad + 1
    height = int(math.ceil((north - south) / cell)) + 2 * pad + 1
    mask = np.zeros((height, width), np.uint8)

    def pixels(poly: np.ndarray) -> np.ndarray:
        col = (poly[:, 0] - west) / cell + pad
        row = (north - poly[:, 1]) / cell + pad
        return np.round(np.stack([col, row], axis=1) * 16).astype(np.int32)

    for poly in [*pieces, *filled]:
        if len(poly) >= 3:
            cv2.fillPoly(mask, [pixels(poly)], 1, lineType=cv2.LINE_8, shift=4)
    grown = cv2.dilate(mask, np.ones((3, 3), np.uint8), iterations=UNION_GROW)
    contours, _ = cv2.findContours(grown, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    if len(contours) == 1:
        traced = contours[0]
    else:  # pieces that do not touch: one outline round them all
        traced = cv2.convexHull(np.concatenate(contours))
    eps = UNION_EPS
    simple = cv2.approxPolyDP(traced, eps, True)
    while len(simple) > OUTLINE_POINTS_MAX:
        eps *= 1.5
        simple = cv2.approxPolyDP(traced, eps, True)
    px = simple.reshape(-1, 2).astype(np.float64)
    return np.stack([(px[:, 0] - pad) * cell + west, north - (px[:, 1] - pad) * cell], axis=1)


def _box(polys: Sequence[np.ndarray]) -> tuple[float, float, float, float]:
    every = np.concatenate(polys)
    west, south = every.min(axis=0)
    east, north = every.max(axis=0)
    return float(west), float(south), float(east), float(north)


def _reach_of(outline: np.ndarray) -> tuple[float, float]:
    """The nearest and farthest an outline stands from the eye, none nearer when it holds the eye."""
    dist = np.hypot(outline[:, 0], outline[:, 1])
    holds = cv2.pointPolygonTest(outline.astype(np.float32).reshape(-1, 1, 2), (0.0, 0.0), False) >= 0
    return 0.0 if holds else float(dist.min()), float(dist.max())


def region(clue: g.Clue, heading: float) -> Region | None:
    """Where `clue` should stand from a place facing `heading`, or None when it says no way to look.

    A drawn clue (`how` "photo" or "plan") with a shape is its shape laid and loosened by its give;
    anything else is its wedge between the distances it is looked for at.
    """
    heading = heading % 360.0
    shape = clue.shape
    if clue.how != "click" and shape is not None and len(shape.points):
        laid = g.to_world(np.asarray(shape.points, dtype=np.float64), heading)
        pieces: list[np.ndarray] = []
        for run in _samples(shape, laid):
            sectors = [_loosened(float(x), float(y), clue.give) for x, y in run]
            pieces.extend(sectors)
            # the ground between two points along the run
            pieces.extend(cv2.convexHull(np.concatenate([a, b]).astype(np.float32)).reshape(-1, 2).astype(np.float64)
                          for a, b in zip(sectors, sectors[1:]))
        filled = [laid] if shape.kind == "polygon" and len(laid) >= 3 else []
        outline = _union(pieces, filled)
        middle = laid.mean(axis=0)
        azimuth = float(g.azimuth(np.array(middle[0]), np.array(middle[1])))
        return Region(outline, _box([*pieces, outline]), _reach_of(outline), azimuth, laid, shape.kind)
    if clue.bearing is None and clue.side is None:
        return None
    start, end = clue.span()
    near, far = clue.reach()
    outline = _sector(heading + start, heading + end, near, far)
    return Region(outline, _box([outline]), (near, far), (heading + (start + end) / 2) % 360.0)


# -- the cards -----------------------------------------------------------------------------


def zoom_for(lat: float, width_m: float, height_m: float) -> int:
    """The deepest whole zoom at which a box this wide and high fits `CARD_PX` pixels on its longer side."""
    span = max(width_m, height_m, 1.0)
    want = math.log2(tiles.meters_per_pixel(lat, 0) * CARD_PX / span)
    return int(min(ZOOM_MAX, max(ZOOM_MIN, math.floor(want))))


def _latlon(spot: Spot, points: np.ndarray) -> list[list[float]]:
    lat, lon = g.from_local(spot.lat, spot.lon, points[:, 0], points[:, 1])
    return [[round(float(a), 6), round(float(b), 6)] for a, b in zip(lat, lon)]


def card(spot: Spot, index: int, clue: g.Clue, area: Region) -> dict[str, Any]:
    """One card: the place's index, the clue's id, the outline and the box in degrees, and the zoom."""
    west, south, east, north = area.box
    (s, n), (w, e) = g.from_local(spot.lat, spot.lon, np.array([west, east]), np.array([south, north]))
    centre = ((float(s) + float(n)) / 2, (float(w) + float(e)) / 2)
    out: dict[str, Any] = {
        "spot": index,
        "clue": clue.id,
        "polygon": _latlon(spot, area.outline),
        "centre": [round(centre[0], 6), round(centre[1], 6)],
        "bbox": [round(float(s), 6), round(float(w), 6), round(float(n), 6), round(float(e), 6)],
        "zoom": zoom_for(centre[0], east - west, north - south),
        "reach_m": [int(round(area.reach[0])), int(round(area.reach[1]))],
        "azimuth": int(round(area.azimuth)) % 360,
        "shape": None,
    }
    if area.laid is not None:
        out["shape"] = {"kind": area.laid_kind, "points": _latlon(spot, area.laid)}
    return out


def cards(clues: Sequence[g.Clue], spots: Sequence[Spot], ids: Sequence[str] | None = None) -> dict[str, Any]:
    """The cards for these places, best first as given, each with its clues as asked (the place's own
    `ids`, else `ids`, else every clue said seen), at most `CARDS_MAX`.

    `{cards, left_out: [{spot, clue, why}], more}`: `left_out` the clues asked that offer no ground to
    look at there and why, `more` the clues asked past the cap, not looked at (no ground is worked out
    for them).
    """
    by_id = {clue.id: clue for clue in clues}
    out: list[dict[str, Any]] = []
    left_out: list[dict[str, Any]] = []
    more = 0
    for index, spot in enumerate(spots[:SPOTS_MAX]):
        asked = spot.ids if spot.ids is not None else ids
        chosen = [by_id[i] for i in dict.fromkeys(asked) if i in by_id] if asked is not None else [
            clue for clue in clues if clue.seen
        ]
        for clue in chosen:
            if len(out) >= CARDS_MAX:
                more += 1
                continue
            why = ""
            area: Region | None = None
            if not clue.seen:
                why = NOT_SEEN
            elif spot.heading is None or not math.isfinite(spot.heading):
                why = NO_HEADING
            else:
                area = region(clue, spot.heading)
                if area is None:
                    why = NOT_PLACED
                elif max(area.box[2] - area.box[0], area.box[3] - area.box[1]) > SPAN_MAX_M:
                    why = TOO_WIDE
            if why or area is None:
                left_out.append({"spot": index, "clue": clue.id, "why": why or NOT_PLACED})
            else:
                out.append(card(spot, index, clue, area))
    return {"cards": out, "left_out": left_out, "more": more}


# -- a frame seen from above, matched against the imagery ----------------------------------------
#
# From above a card is the frame itself, laid on the imagery at the place's pose (`above._spot`: its
# `ground` matrix takes the frame's shares (u, v) to metres east and north of the place). The analyst
# judges it by eye; on a press the frame is also matched against the imagery there (`above.verify`):
# the imagery's tiles round the laid frame are stitched (`Window`), the frame's pixels are taken to the
# imagery's by `to_imagery`, and the refined homography comes back as a refined pose.

#: The imagery a frame is matched on: free, so a match spends no quota.
MATCH_PROVIDER = "esri-world-imagery"
#: Room left round the laid frame, a share of its size each way, so a pose a little off still overlaps.
MATCH_MARGIN = 0.25
#: The stitched imagery's box spans at most this many pixels on its longer side (whole tiles round it
#: keep it within `above.VERIFY_SIDE_MAX`), read no coarser or finer than these zooms.
MATCH_PX = 1536
MATCH_ZOOM = (12, 18)
#: The most tiles one match asks: a box of `MATCH_PX` straddles at most this many.
MATCH_TILES_MAX = (MATCH_PX // 256 + 2) ** 2
#: The widest laid frame matched, metres either way: past it the tiles are too many for one look.
MATCH_SPAN_MAX_M = 6000.0
#: The frame's longer side once read, pixels: the features need no more.
FRAME_SIDE_MAX = 2048
NOT_LAID = "This place's pose does not lay the frame on the ground."
TOO_WIDE_TO_MATCH = "The frame covers too much ground here to match it against the imagery."


@dataclass(frozen=True)
class Pose:
    """A place found from above: where its pattern's centre stands, the 3×3 `ground` matrix from the
    frame's shares (u, v, 1) to metres east and north of it, and the frame's laid corners in shares."""

    lat: float
    lon: float
    ground: np.ndarray
    frame_uv: np.ndarray


@dataclass(frozen=True)
class Window:
    """The imagery stitched round a laid frame: whole tiles `cols` × `rows` at `zoom` from tile
    (`tx`, `ty`), its top left at world pixel (`tx` × 256, `ty` × 256)."""

    zoom: int
    tx: int
    ty: int
    cols: int
    rows: int

    @property
    def width(self) -> int:
        return self.cols * tiles.TILE_SIZE

    @property
    def height(self) -> int:
        return self.rows * tiles.TILE_SIZE

    def tiles(self) -> list[tuple[int, int]]:
        """Each tile (x, y), x wrapped round the antimeridian, row by row."""
        count = 1 << self.zoom
        return [((self.tx + c) % count, self.ty + r) for r in range(self.rows) for c in range(self.cols)]


def laid(ground: np.ndarray, uv: np.ndarray) -> np.ndarray:
    """Frame shares (N, 2) laid on the ground, metres east and north of the place: ValueError for a
    point the matrix sends past the horizon."""
    pts = np.asarray(uv, dtype=np.float64).reshape(-1, 2)
    h = np.asarray(ground, dtype=np.float64) @ np.vstack([pts.T, np.ones(len(pts))])
    if not np.all(np.isfinite(h)) or np.any(h[2] <= 1e-12):
        raise ValueError(NOT_LAID)
    return (h[:2] / h[2]).T


def _scale(lat: float, zoom: int) -> float:
    """Imagery pixels a metre at `zoom`, on the ground as `grid.local` lays it (Mercator is conformal)."""
    return float(tiles.TILE_SIZE * (1 << zoom) / (2 * math.pi * terrain.EARTH_RADIUS * math.cos(math.radians(lat))))


def window(pose: Pose) -> Window:
    """The tiles round the frame laid at a pose, `MATCH_MARGIN` to spare, at the deepest zoom that keeps
    them within `MATCH_PX` (`MATCH_TILES_MAX` tiles at most): ValueError when the frame does not lie on the
    ground, covers too much, or no zoom keeps it that small (near the poles), before any tile is asked."""
    corners = laid(pose.ground, pose.frame_uv)
    west, south = corners.min(axis=0)
    east, north = corners.max(axis=0)
    span = max(east - west, north - south)
    if span > MATCH_SPAN_MAX_M:
        raise ValueError(TOO_WIDE_TO_MATCH)
    pad = max(span, 1.0) * MATCH_MARGIN
    lat, lon = g.from_local(pose.lat, pose.lon, np.array([west - pad, east + pad]), np.array([north + pad, south - pad]))
    zoom = None
    for z in range(MATCH_ZOOM[1], MATCH_ZOOM[0] - 1, -1):
        x0, y0 = tiles.project(float(lat[0]), float(lon[0]), z)
        x1, y1 = tiles.project(float(lat[1]), float(lon[1]), z)
        if max(x1 - x0, y1 - y0) * tiles.TILE_SIZE <= MATCH_PX:
            zoom = z
            break
    if zoom is None:  # near the poles the map stretches past any zoom worth reading
        raise ValueError(TOO_WIDE_TO_MATCH)
    x0, y0 = tiles.project(float(lat[0]), float(lon[0]), zoom)
    x1, y1 = tiles.project(float(lat[1]), float(lon[1]), zoom)
    tx, ty = math.floor(x0), max(0, math.floor(y0))
    last = (1 << zoom) - 1
    win = Window(zoom, tx, ty, math.floor(x1) - tx + 1, min(last, math.floor(y1)) - ty + 1)
    if win.cols * win.rows > MATCH_TILES_MAX or win.rows < 1:
        raise ValueError(TOO_WIDE_TO_MATCH)
    return win


def metres_to_imagery(pose: Pose, win: Window) -> np.ndarray:
    """3×3: metres east and north of the place to pixels of the stitched imagery."""
    s = _scale(pose.lat, win.zoom)
    x, y = tiles.project(pose.lat, pose.lon, win.zoom)
    cx = (x - win.tx) * tiles.TILE_SIZE
    cy = (y - win.ty) * tiles.TILE_SIZE
    return np.array([[s, 0.0, cx], [0.0, -s, cy], [0.0, 0.0, 1.0]])


def to_imagery(pose: Pose, win: Window, width: int, height: int) -> np.ndarray:
    """3×3: the frame's pixels (a frame `width` × `height`) to the stitched imagery's, at the pose."""
    shares = np.diag([1.0 / width, 1.0 / height, 1.0])
    return metres_to_imagery(pose, win) @ np.asarray(pose.ground, dtype=np.float64) @ shares


def matched(frame: np.ndarray, imagery: np.ndarray, pose: Pose, win: Window) -> dict[str, Any]:
    """Whether the frame (grey, any size) fits the stitched imagery at the pose (`above.verify`), and the
    pose it fits best: `{fits, inliers, matches, share, moved_m, ground, frame}`, `ground` the refined
    3×3 and `frame` its laid corners `[lat, lon]` (both None unless it fits)."""
    from . import above  # the search from above is heavy to import, and only a match needs it

    height, width = frame.shape[:2]
    h0 = to_imagery(pose, win, width, height)
    found = above.verify(frame, imagery, h0)
    s = _scale(pose.lat, win.zoom)
    moved = found.get("moved_px")
    out: dict[str, Any] = {
        "fits": bool(found["fits"]), "inliers": int(found["inliers"]), "matches": int(found["matches"]),
        "share": float(found["share"]), "moved_m": None if moved is None else round(float(moved) / s, 1),
        "ground": None, "frame": None, "zoom": win.zoom, "provider": MATCH_PROVIDER,
    }
    if not out["fits"]:
        return out
    shares_inv = np.diag([float(width), float(height), 1.0])
    refined = np.linalg.inv(metres_to_imagery(pose, win)) @ np.asarray(found["homography"], dtype=np.float64) @ shares_inv
    # weighed at the frame's centre, as the search weighs its own (`above.ground_matrix`): its corner entry
    # is the top left corner's weight, negative when that corner lies past the horizon, and dividing by it
    # would turn every weight negative and lay nothing
    weight = float(refined[2] @ np.array([0.5, 0.5, 1.0]))
    if abs(weight) <= 1e-12:
        return out
    refined = refined / weight
    try:
        corners = laid(refined, pose.frame_uv)
    except ValueError:
        return out
    lat, lon = g.from_local(pose.lat, pose.lon, corners[:, 0], corners[:, 1])
    out["ground"] = [[round(float(v), 9) for v in row] for row in refined]
    out["frame"] = [[round(float(a), 7), round(float(b), 7)] for a, b in zip(lat, lon)]
    return out
