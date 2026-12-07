"""The Landmarks search: where in an area a camera could stand, and which way it faced, from the things a
photo shows.

**Eyes.** The places tried are cells over the area, `EYES_TARGET` of them at most and never finer than
`EYE_RES_MIN_M` (or the map's own cells): every 25 m up to an area of 10 by 10 km, every 50 m from there to
20 by 20 km, the spacing rounded up to whole map cells so no area gets more. A cell is tried when its centre
lies inside the area's polygon.

**Wedges.** A clue is a kind of thing at a bearing (with its slack, or a side) and a reach (`Clue.reach`,
widened for the analyst's error). For each raster kind (road, rail, water, buildings, trees, field) and
reach the map is read once in `AZIMUTH_BINS` wedges of absolute azimuth, a convolution of the kind's layer
by each wedge's kernel, sampled at every eye. A heading then reads the bins at heading + bearing: turning
the camera is a cyclic shift of the bins, so every heading is tried for the cost of a sum. Headings are
tried by bin, so a clue reads the bins its span can reach from any heading inside its bin. Near reaches are
read on the map's own cells, far ones on cells up to `KERNEL_HALF` times coarser than the reach
(`Grid.coarser`), so no kernel is more than about 130 cells wide.

**The first thing along the ray.** What a photo shows at a bearing is the nearest thing of that kind that
way: a nearer one would stand in front of it. So a raster clue holds where its wedge holds the kind within
reach, in a bin with nothing of it nearer (past `FRONT_FROM_M`, the ground under the camera): a road said
to stand at mid distance fails where another road crosses 50 m ahead. Points (places of worship, towers)
and the outlines that fit a drawn one are read degree by degree off the map's own coordinates, all of them
at one degree inside each heading bin, so two points the photo shows must stand at their angle from each
other wherever the ranking is decided.

**A clue matches** at an eye and a heading when that holds. A place scores the number of clues it matches,
k of n, at its best heading: a count, never a probability. A thing the map lacks scores nothing and never
counts against. A clue whose kind the map data was not loaded for (a blank layer the map trusts nowhere)
is said so (`unloaded`) and left out of the count. Nothing is weighted by how complete the map is
(`known`), except two things: a clue said
"none that way" (nothing of its kind within reach in its wedge) counts against a place only where the map is
complete there (`KNOWN_HIGH`), and a clue said *sure* rules a place out, only on a kind the map holds near
completely (`grid.COMPLETE_KINDS`, water) and only where it is complete. Each test is a necessary condition,
never a score (as engine/ruleout.py): in doubt a place stays.

**What a clue is worth here.** A clue lining up from almost every view (an eye and a heading) tells nothing:
a road in a town. Each clue weighs -ln of the share of the views it lines up from, capped (`WEIGHT_MAX`),
and places matching as many clues rank by the weight of those they match. A clue lining up from more than
`WEAK_SHARE` of the views is said to tell little (`weak`). What each clue says at every eye and heading is
kept (`Cache`), so editing one clue re-reads that clue only.

**The best places** are checked closer: up to `POOL_PER_LEVEL` places of the top two levels, one per
block two eyes wide, then every eye round the best `POLISH_PLACES` of them, so a place is judged at its best
cell. Each is read at every degree; its best few headings are then read ray by ray, a raster clue holding
where the first thing of its kind along a ray within its slack stands within reach. The points' offsets,
less the turn they share, say how well every point agrees with one heading; a drawn line is read against
the map's lines (`shapes`); a point or outline within the distance said counts a little more (`IN_BAND`).
These order places that match as many clues. The heat and its levels are the sweep's own counts; a spot's
count, read ray by ray, can fall under its cell's.

**Found, against, unknown.** Each clue at each place and heading is found (the map holds it where the photo
puts it), against (the map is trusted there and says no: nothing there, or for a click a nearer one in front)
or unknown (nothing found where the map is thin, `known` under `KNOWN_HIGH`, or the clue said maybe not
mapped). A clue said surely mapped makes every miss against. Places rank by the fewest clues against, then
the most found, then the worth of those found: a thing the map lacks (an antenna nobody traced) leaves the
true place among the best rather than one short of them. The analyst's own look at the imagery (`checks`)
settles a clue at every eye within `CHECK_M` of where it was made, at every heading of those eyes (a check
says nothing of which way the camera faced; the other clues still choose it): yes is found, no is against.
The mirrored run reads the map alone, so it is set against the real run read without the checks: what the
analyst saw is never taken for the landmarks telling places apart.

**Tagged clues.** A clue naming a tag (a mosque, a water tower, an unpaved road: `tags.py`) reads a stack
holding that tag alone under the kind it reads as (`tags.View`), its readings kept apart from the kind's in
the cache, and is said by the tag's name; everything else about it is as above.

**Drawn clues.** A clue drawn on the photo or on the plan (`how`) is a shape in the eye's frame, behind the
eye included, held where it is drawn rather than as the first thing along a ray, loosened by its `give`
(distances times `give.distance` each way, plus or minus `give.angle` about the eye, `give.metres` sideways
at least). An area of a raster kind is read as samples, each a sector of the map read in fixed rings
(`RING_EDGES`, shared by every drawn clue of a kind), and holds where `SKETCH_MOST` of them do; a drawn
tower or place of worship is a point, a building or field outlined on the plan an outline (`shapes`). An
outline traced on the photo is a front seen in perspective, a sliver once laid flat: it is read as an area,
the kind present where it is drawn. A drawn line is read
for its shape (`lines.line_shape`): each sample reads only the map's line running the way the drawing runs
there (the map's grain against the ray from the eye, which turning the camera leaves alone), so a road
crossing the drawing counts for nothing; each stretch and each bend must hold on its own, so a bend must be
on the map; and where two drawn lines meet (`lines.find_junctions`), the map must have a junction there
whose arms leave the way the drawn ones do (`_crossings`). A line drawn under the eye (`on_eye`) also needs
its kind under the eye, and the way the map's lines run there binds the heading to the way it is drawn.

**Measured** on a synthetic 20 by 20 km area as the data lot lays it (a 25 m map with a 15 km margin, 2000
cells a side, 40 000 footprints, 3 400 points; 160 000 eyes every 50 m; 8 clues of 8 kinds over 3 reaches,
one a side, one "none that way", one drawn outline) on the owner's workstation, two threads at most (the
mirrored run beside the real one): 19.5 s the first time, 2.1 s when one clue turns, 3.4 s when one clue
changes its reach (one new reading). The cache held 257 MB, and the process peaked at 690 MB with the
270 MB map in it. Over real 3 by 3 km areas (Taiz, and farmland near Zabid) a search takes 1 to 2 s.
With three drawn clues added (a road under the eye, a wood, a building behind; 11 clues): 29 s the first
time, 12 s for the three drawn and one click alone, 2.5 to 3.2 s when a drawn clue is dragged, pushed
three times farther or turned. The wedge readings' `holds` are kept apart in the cache and read only to
say a clue again, so the 320 MB budget holds the rings too (317 MB, the process at 860 MB).
"""

from __future__ import annotations

import base64
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields, is_dataclass, replace
from typing import Any

import cv2
import numpy as np

from .. import finder
from . import explain, lines, shapes
from . import grid as g
from . import tags as tag_views

# Azimuth bins a full turn is read in; headings are tried at their centres.
AZIMUTH_BINS = 72
BIN_DEG = 360.0 / AZIMUTH_BINS
# How many eyes an area gets at most, and their finest spacing (metres).
EYES_TARGET = 160_000
EYE_RES_MIN_M = 25.0
# A wedge kernel spans at most this many read cells from the eye, the read cells at least half an eye.
KERNEL_HALF = 64
# A clue's wedge holds enough of its kind past this (square metres; a cell's share is weighted by
# NEAR_FULL_M over its distance past NEAR_FULL_M). Points and fitting outlines count one each.
NEAR_FULL_M = 100.0
THRESHOLDS: dict[str, float] = {
    "road": 25.0, "rail": 25.0, "water": 25.0, "buildings": 30.0, "trees": 100.0, "field": 300.0,
    "worship": 25.0, "tower": 25.0,
}
# A bin shows its kind when it holds this share of a threshold, and nothing of it stands nearer, past
# FRONT_FROM_M (the eye's own cell is under the camera, out of the photo). The best places read each ray
# degree by degree: a cell blocks it holding a threshold of the kind, and the reach holds it in a read cell
# holding RAY_HELD of one; RAY_CHUNK places at a time.
OPEN_SHARE = 0.25
FRONT_FROM_M = 20.0
RAY_HELD = 0.5
RAY_CHUNK = 512
# The map is complete enough to hold a "none that way" or a sure clue against a place past this share.
KNOWN_HIGH = 0.7
# Kinds read as points, as outlines when one is drawn, as lines when one is drawn.
OUTLINE_KINDS = {"buildings": "footprints", "field": "parcels"}
LINE_KINDS = frozenset({"road", "rail", "water"})
# A drawn line is laid at these scales of its guessed distance, fits within this share of that distance
# (this many metres at the least), and a map cell this far from any line reads as this far.
LINE_SCALES = (0.5, 0.71, 1.0, 1.41, 2.0)
LINE_FIT_SHARE = 0.2
LINE_FIT_MIN_M = 40.0
LINE_FAR_M = 2000.0
# The map's lines are read for a drawn line on cells no more than this many to a side.
FIELD_CELLS_MAX = 2048
# Points and outlines are read at the degree, FINE_STEP degrees to a heading bin; eyes are read for them
# SIGHT_CHUNK at a time.
FINE_DEG = 1.0
FINE_STEP = int(round(BIN_DEG / FINE_DEG))
SIGHT_CHUNK = 256
# What a clue tells weighs -ln of the share of the views (an eye and a heading) it lines up from, read on
# SHARE_EYES eyes at most, this much at the most (a clue lining up from 1 view in 100). A clue lining up
# from more than WEAK_SHARE of them is said to tell little. Counts weigh RANK_SCALE, past any weight sum.
SHARE_EYES = 20_000
WEIGHT_MAX = math.log(100.0)
WEAK_SHARE = 0.8
# The exact clues' keys keep their count above this many bits, their rarity below (uint16, up to 31 clues).
EXACT_SHIFT = 11
RANK_SCALE = 1024.0
NO_HEADING = -1
# A point or outline standing within the distance said (the band itself, or within MEASURED_NEAR of a
# measured distance) adds this much to its clue's fit: places matching as many clues, as closely, are
# ordered by it. It never removes a place: the analyst is often wrong about distances.
IN_BAND = 0.5
MEASURED_NEAR = 1.1
FINE_BINS = int(round(360.0 / FINE_DEG))
# The best places checked closer: this many per level, one per block POOL_BLOCK eyes wide, each at this
# many headings, CHECK_CHUNK eyes at a time.
POOL_PER_LEVEL = 2000
POOL_BLOCK = 2
HEADS_PER_EYE = 3
CHECK_CHUNK = 1024
# Then every eye within a block of the best places this many apart is checked too, so a place is judged at
# its best cell rather than its block's (40 m off turns a thing 250 m away by 9°).
POLISH_PLACES = 40
# Places given stand this far apart, this many at most; a rank without a clue is counted this far at most.
SPREAD_M = 300.0
SPOTS_MAX = 20
RANK_CAP = 100
# What a wedge holds is kept in thresholds, capped here (float16 tops out at 65504).
HOLD_MAX = 30_000.0
# Eyes swept at once, eyes per row of a remap, and the bytes a cache keeps before it drops the oldest reading.
CHUNK_EYES = 8192
REMAP_ROW = 1024
CACHE_BYTES = 320 * 2**20
# Reaches are rounded outward to steps of this ratio, so a measured distance nudged reuses its reading.
REACH_STEP = 2 ** (1 / 8)
REACH_BASE_M = 25.0
# A clue counts against a place at most this many times (5 bits of a key), CLUES_MAX in the API below it.
AGAINST_MAX = 31
# Drawn clues are read in these rings (metres from the eye), what each azimuth bin of a ring holds kept in
# 1/HOLD_Q of a threshold (uint8). A drawn shape is resampled to SKETCH_DENSE points, thinned to one per
# sideways give and SKETCH_SAMPLES at most; it holds where SKETCH_MOST of its samples hold.
RING_EDGES = (0.0, 25.0, 50.0, 100.0, 200.0, 400.0, 800.0, 1600.0, 3200.0, 6400.0, 12800.0, g.REACH_MAX_M)
HOLD_Q = 16
SKETCH_DENSE = 96
SKETCH_SAMPLES = 16
SKETCH_MOST = 0.6
SKETCH_GAP_MIN_M = 10.0
# A line drawn under the eye holds its kind within this many metres of the eye, plus its give and half an
# eye's cell. Its way binds the heading: the map's own grain round the eye (the way its lines run, read over
# GRAIN_M) must run the way the line is drawn within its give's angle plus GRAIN_SLACK, where the grain is
# clear (GRAIN_CLEAR; a junction or a square has none). Its samples nearer than ON_EYE_NEAR_M are left to it.
ON_EYE_M = 15.0
GRAIN_M = 40.0
GRAIN_SLACK = 10.0
GRAIN_CLEAR = 0.5
ON_EYE_NEAR_M = 100.0
# A drawn line holds where the map's line of its kind runs along it, not across it: each sample of a line
# reads only the map's cells whose grain runs the drawn way there, within DIRECTION_GIVE degrees. That way is
# read against the ray from the eye (turning the camera leaves it alone), in DIRECTIONS steps of
# DIRECTION_STEP. A line holds where SKETCH_MOST of the samples of each of its parts and bends hold, so a
# bend must be on the map too. Where two drawn lines meet, each also needs a junction of the map's (`_crossings`:
# a cell of its kind whose ring JUNCTION_RING_M round is crossed three times or more, ARM_STEP degrees apart
# at least) where the drawing puts it, every drawn arm within the give's angle plus ARM_SLACK of one of its.
DIRECTION_STEP = 10.0
DIRECTIONS = int(round(180.0 / DIRECTION_STEP))
DIRECTION_GIVE = 10.0
# The way is read over a few fixed spans of rings, shared by every drawn line of a kind so an edit reads no map
# again: a sample reads the span round its own distance, as bits (a bin holding DIRECTION_HOLD of a threshold
# of the kind running that way), on the map's own cells near the eye (coarser ones merge close roads into a
# block whose edge reads as a road). Where it stands is read as before, on the plain rings. The way is read
# on the map's own cells, then pooled onto cells a span's far edge over DIRECTION_KERNEL wide at least.
DIRECTION_SPANS = ((1, 3), (3, 5), (5, 7), (7, 10))
DIRECTION_HOLD = 0.25
DIRECTION_KERNEL = 16.0
JUNCTION_RING_M = 100.0
ARM_STEP = 10.0
ARM_SLACK = 12.0
# The map's junctions are read against each drawn one on cells its far reach over JOINT_CELLS wide (half an
# eye's cell at least).
JOINT_CELLS = 16.0
# A drawn line is held to JOINTS_MOST junctions at most, the clearest (their narrowest angle the widest,
# then the nearest the eye), JOINTS_APART_M apart at least: two scribbles crossing each other a thousand
# times are read as a few junctions, not a thousand.
JOINTS_MOST = 4
JOINTS_APART_M = 30.0
# A check settles its clue at the eyes within this many metres of where it was made.
CHECK_M = 60.0
# Where a drawn thing stands is looked for from this many metres round the drawing, twice as far each time
# nothing is met, this far at most: the nearest is the one said, so the first reach holding one gives it.
LOCATE_FROM_M = 100.0
LOCATE_MAX_M = 4000.0
CHECKED = "Imagery, checked"
# A clue found in more than this share of the views is coached on what would tell more.
COACH_SHARE = 0.5


# -- the cache -------------------------------------------------------------------


def _size(obj: Any) -> int:
    if isinstance(obj, np.ndarray):
        return int(obj.nbytes)
    if is_dataclass(obj) and not isinstance(obj, type):
        return sum(_size(getattr(obj, f.name)) for f in fields(obj)) + 64
    if isinstance(obj, (list, tuple)):
        return sum(_size(v) for v in obj) + 64
    return 64


class Cache:
    """What one prepared area's searches share: the wedges read off its map, kept while clues change.

    Cheap to make; keep one per prepared area and pass it to every `score` over it. It holds at most
    `budget` bytes, dropping the readings used longest ago, and forgets everything when handed another map.
    A score reads its clues and their mirrors in two threads: a reading one asks for while the other makes
    it is waited for, never made twice.
    """

    def __init__(self, budget: int = CACHE_BYTES) -> None:
        self.budget = budget
        self.lock = threading.Lock()
        self.hits = 0
        self._stack: g.MapStack | None = None
        self._items: OrderedDict[Hashable, tuple[Any, int]] = OrderedDict()
        self._bytes = 0
        self._guard = threading.Lock()
        self._making: dict[Hashable, threading.Event] = {}

    @property
    def nbytes(self) -> int:
        return self._bytes

    def bind(self, stack: g.MapStack) -> None:
        if self._stack is not stack:
            self._items.clear()
            self._bytes = 0
            self._stack = stack

    def get(self, key: Hashable, make: Callable[[], Any]) -> Any:
        while True:
            with self._guard:
                found = self._items.get(key)
                if found is not None:
                    self._items.move_to_end(key)
                    self.hits += 1
                    return found[0]
                made = self._making.get(key)
                if made is None:
                    self._making[key] = threading.Event()
                    break
            made.wait()  # the other thread is making it: taken from the cache once made
        try:
            value = make()
            size = _size(value)
            with self._guard:
                self._items[key] = (value, size)
                self._bytes += size
                while self._bytes > self.budget and len(self._items) > 1:
                    _, (_, dropped) = self._items.popitem(last=False)
                    self._bytes -= dropped
        finally:
            with self._guard:
                self._making.pop(key).set()
        return value

    def scoped(self, scope: Hashable) -> Cache:
        """This cache as a tagged clue reads it: its keys kept apart from the kinds' own, the budget shared."""
        return _Scoped(self, scope)


class _Scoped(Cache):
    """A cache's readings for one tag (`Cache.scoped`); it keeps nothing of its own."""

    def __init__(self, inner: Cache, scope: Hashable) -> None:  # the inner cache holds everything
        self._inner, self._scope = inner, scope

    def get(self, key: Hashable, make: Callable[[], Any]) -> Any:
        return self._inner.get(("tag", self._scope, key), make)


# -- where the eyes stand ---------------------------------------------------------


@dataclass
class _Eyes:
    """The cells tried over the area: a window of the map's grid, coarser, the cells of it inside the area
    (`flat`, row by row) and where each stands (metres, degrees)."""

    key: Hashable
    grid: g.Grid
    flat: np.ndarray
    x: np.ndarray
    y: np.ndarray
    lat: np.ndarray
    lon: np.ndarray

    @property
    def count(self) -> int:
        return len(self.flat)


def _window(grid: g.Grid, col: int, row: int, width: int, height: int) -> g.Grid:
    """The part of a grid `width` by `height` cells from cell (`col`, `row`)."""
    top = grid.top - row * grid.res_m
    return g.Grid(grid.lat0, grid.lon0, grid.res_m, grid.x0 + col * grid.res_m, top - height * grid.res_m,
                  max(0, width), max(0, height))


def _cells_over(grid: g.Grid, west: float, south: float, east: float, north: float) -> tuple[int, int, int, int]:
    """(col0, row0, col1, row1) of the cells covering a box in metres, clipped to the grid."""
    c0 = max(0, math.floor((west - grid.x0) / grid.res_m))
    c1 = min(grid.width, math.ceil((east - grid.x0) / grid.res_m))
    r0 = max(0, math.floor((grid.top - north) / grid.res_m))
    r1 = min(grid.height, math.ceil((grid.top - south) / grid.res_m))
    return c0, r0, max(c0, c1), max(r0, r1)


def _eyes(stack: g.MapStack, area: Sequence[tuple[float, float]]) -> _Eyes:
    sg = stack.grid
    corners = np.asarray(area, dtype=np.float64).reshape(-1, 2)
    ax, ay = sg.xy(corners[:, 0], corners[:, 1])
    area_m2 = abs(float(np.dot(ax, np.roll(ay, -1)) - np.dot(ay, np.roll(ax, -1)))) / 2
    res = max(EYE_RES_MIN_M, sg.res_m, math.sqrt(area_m2 / EYES_TARGET))
    # rounded up: an area just under a step would otherwise get twice EYES_TARGET eyes
    coarse = sg.coarser(max(1, math.ceil(res / sg.res_m - 1e-9)))
    c0, r0, c1, r1 = _cells_over(coarse, float(ax.min()), float(ay.min()), float(ax.max()), float(ay.max()))
    win = _window(coarse, c0, r0, c1 - c0, r1 - r0)
    xs, ys = win.centres()
    lat, lon = win.latlon(xs, ys)
    inside = np.zeros(win.shape, dtype=bool)
    if win.width and win.height:
        inside = finder.inside([(float(a), float(o)) for a, o in corners], lat, lon)
    flat = np.flatnonzero(inside)
    key = tuple((round(float(a), 7), round(float(o), 7)) for a, o in corners)
    return _Eyes(key, win, flat, xs.ravel()[flat], ys.ravel()[flat], lat.ravel()[flat], lon.ravel()[flat])


# -- reading the map in wedges ------------------------------------------------------


def _ladder(metres: float, up: bool) -> float:
    """A reach rounded outward onto steps of REACH_STEP."""
    if metres <= REACH_BASE_M:
        return 0.0 if not up else REACH_BASE_M
    k = math.log(metres / REACH_BASE_M, REACH_STEP)
    k = math.ceil(k - 1e-9) if up else math.floor(k + 1e-9)
    return round(REACH_BASE_M * REACH_STEP ** k, 3)


def _reach(clue: g.Clue) -> tuple[float, float]:
    near, far = clue.reach()
    return _ladder(near, up=False), min(_ladder(far, up=True), g.REACH_MAX_M * REACH_STEP)


def _read_factor(res_m: float, far: float, eye_res: float) -> int:
    target = max(far / KERNEL_HALF, eye_res / 2)
    return max(1, math.ceil(target / res_m - 1e-9))


def kernels(near: float, far: float, res_m: float, weighted: bool) -> np.ndarray:
    """(AZIMUTH_BINS, K, K): each azimuth bin's wedge between `near` and `far` metres, cell by cell.

    A cell weighs the share of it inside the wedge (4 or 8 samples a side), times NEAR_FULL_M over its
    distance past that when `weighted`. Row 0 is north, the eye at the centre; the bins add up to the ring.
    """
    half = int(math.ceil(far / res_m)) + 1
    size = 2 * half + 1
    sub = 4 if size > 48 else 8
    off = (np.arange(size * sub) + 0.5) / sub - 0.5 - half
    dx = off[None, :] * res_m
    dy = -off[:, None] * res_m
    dist = np.hypot(dx, dy)
    weight = np.where((dist >= near) & (dist <= far), 1.0 / sub**2, 0.0)
    if weighted:
        weight = weight * np.minimum(1.0, NEAR_FULL_M / np.maximum(dist, 1e-6))
    bins = (np.degrees(np.arctan2(dx, dy)) % 360.0 // BIN_DEG).astype(np.int64) % AZIMUTH_BINS
    cell = np.arange(size * sub) // sub
    index = bins * size * size + cell[:, None] * size + cell[None, :]
    out = np.bincount(index.ravel(), weights=weight.ravel(), minlength=AZIMUTH_BINS * size * size)
    return out.reshape(AZIMUTH_BINS, size, size).astype(np.float32)


@dataclass
class _Plane:
    """A map layer read on coarser cells over the window every eye's wedges reach."""

    factor: int
    grid: g.Grid
    rows: tuple[int, int]
    cols: tuple[int, int]


def _plane(stack: g.MapStack, eyes: _Eyes, far: float, at_least: float = 0.0) -> _Plane:
    """The plane a reach to `far` is read on; its cells `at_least` metres wide, in whole map cells."""
    factor = max(_read_factor(stack.grid.res_m, far, eyes.grid.res_m), int(at_least // stack.grid.res_m))
    coarse = stack.grid.coarser(factor)
    pad = far + 2 * coarse.res_m
    c0, r0, c1, r1 = _cells_over(coarse, float(eyes.x.min()) - pad, float(eyes.y.min()) - pad,
                                 float(eyes.x.max()) + pad, float(eyes.y.max()) + pad)
    return _Plane(factor, _window(coarse, c0, r0, c1 - c0, r1 - r0), (r0, r1), (c0, c1))


def _window_of(stack: g.MapStack, layer: np.ndarray, plane: _Plane, dtype: Any = np.float32) -> np.ndarray:
    """`layer` on the map's own cells over the plane's window, zero past the map: (rows × factor, columns ×
    factor). As `Grid.coarser`, the coarse cells line up with the map's south and west edges."""
    f = plane.factor
    height, width = layer.shape
    pad_top = stack.grid.coarser(f).height * f - height
    (r0, r1), (c0, c1) = plane.rows, plane.cols
    fr0, fr1, fc0, fc1 = r0 * f - pad_top, r1 * f - pad_top, c0 * f, c1 * f
    out = np.zeros(((r1 - r0) * f, (c1 - c0) * f), dtype=dtype)
    a0, a1, b0, b1 = max(fr0, 0), min(fr1, height), max(fc0, 0), min(fc1, width)
    if a1 > a0 and b1 > b0:
        out[a0 - fr0:a1 - fr0, b0 - fc0:b1 - fc0] = layer[a0:a1, b0:b1]
    return out


def _pooled(stack: g.MapStack, layer: np.ndarray, plane: _Plane, mean: bool = False) -> np.ndarray:
    """`layer` summed (or averaged) onto the plane's cells, zero past the map."""
    f = plane.factor
    out = _window_of(stack, layer, plane)
    if f > 1:
        out = out.reshape(plane.grid.height, f, plane.grid.width, f).sum(axis=(1, 3))
    return out / (f * f) if mean else out


def _at_eyes(plane: _Plane, eyes: _Eyes) -> tuple[np.ndarray, np.ndarray]:
    """The maps cv2.remap reads a plane's raster with at every eye, in rows of REMAP_ROW (it takes no side
    over 32767): the first `eyes.count` values read back in order."""
    r = plane.grid.res_m
    rows = max(1, -(-eyes.count // REMAP_ROW))
    mx = np.full(rows * REMAP_ROW, -1.0, dtype=np.float32)
    my = np.full(rows * REMAP_ROW, -1.0, dtype=np.float32)
    mx[:eyes.count] = (eyes.x - plane.grid.x0) / r - 0.5
    my[:eyes.count] = (plane.grid.top - eyes.y) / r - 0.5
    return mx.reshape(rows, REMAP_ROW), my.reshape(rows, REMAP_ROW)


@dataclass
class _Entry:
    """A raster kind read over a reach: what each azimuth bin holds of it at every eye, in thresholds
    (`holds`, float16, BINS × eyes), and the bins that show it first along the ray (`open`: it stands within
    reach there, and nothing of it nearer; bits packed by bin). The cache keeps `holds` apart (`_wedges`):
    it is read only to say a clue again, so the readings a score uses each time stay few."""

    holds: np.ndarray | None
    open: np.ndarray
    raster: np.ndarray
    plane: _Plane


def _binned(raster: np.ndarray, plane: _Plane, eyes: _Eyes, near: float, far: float) -> np.ndarray:
    """(BINS, eyes) float16: what each azimuth bin between `near` and `far` holds at every eye."""
    kern = kernels(near, far, plane.grid.res_m, weighted=True)
    mx, my = _at_eyes(plane, eyes)
    out = np.empty((AZIMUTH_BINS, eyes.count), dtype=np.float16)
    for j in range(AZIMUTH_BINS):
        conv = cv2.filter2D(raster, cv2.CV_32F, kern[j], borderType=cv2.BORDER_CONSTANT)
        at = cv2.remap(conv, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        out[j] = np.minimum(at.ravel()[:eyes.count], HOLD_MAX)
    return out


def _entry(stack: g.MapStack, eyes: _Eyes, kind: str, near: float, far: float) -> _Entry:
    scale = stack.grid.res_m**2 / THRESHOLDS[kind]
    plane = _plane(stack, eyes, far)
    raster = _pooled(stack, stack.presence[kind], plane) * scale
    with ThreadPoolExecutor(max_workers=1) as beside:
        before = None
        if near > FRONT_FROM_M:
            # the first thing along the ray: a bin with the kind nearer than the reach (past the ground under
            # the camera, as the rays read it) shows that one instead
            front = _plane(stack, eyes, near)
            before = beside.submit(_binned, _pooled(stack, stack.presence[kind], front) * scale, front, eyes,
                                   FRONT_FROM_M, near)
        holds = _binned(raster, plane, eyes, near, far)
        shows = holds >= OPEN_SHARE
        if before is not None:
            shows &= before.result() < 1.0
    return _Entry(holds, np.packbits(shows, axis=0), raster, plane)


def _wedges(stack: g.MapStack, eyes: _Eyes, kind: str, near: float, far: float,
            cache: Cache) -> tuple[_Entry, Callable[[], np.ndarray]]:
    """A raster kind read over a reach, as the cache keeps it: the entry without its `holds`, and how to get
    them (kept apart, read again from the entry's raster if the cache let them go)."""
    key = (eyes.key, kind, near, far)
    made: dict[str, np.ndarray] = {}

    def make() -> _Entry:
        entry = _entry(stack, eyes, kind, near, far)
        assert entry.holds is not None
        made["holds"] = entry.holds
        return replace(entry, holds=None)

    light = cache.get(("wedges", *key), make)
    if made:
        cache.get(("holds", *key), lambda: made["holds"])

    def holds() -> np.ndarray:
        return cache.get(("holds", *key), lambda: _binned(light.raster, light.plane, eyes, near, far))

    return light, holds


def _sample(raster: np.ndarray, grid: g.Grid, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """The raster's cell under each point (0 off it)."""
    col, row = grid.cell(x, y)
    col, row = np.floor(col).astype(np.int64), np.floor(row).astype(np.int64)
    inside = (col >= 0) & (col < raster.shape[1]) & (row >= 0) & (row < raster.shape[0])
    out = np.zeros(x.shape, dtype=np.float32)
    out[inside] = raster[row[inside], col[inside]]
    return out


def _rays(read: _Read, stack: g.MapStack, ex: np.ndarray, ey: np.ndarray, azimuths: np.ndarray) -> np.ndarray:
    """(places, rays): whether the first thing of a raster clue's kind along each ray (azimuths in degrees,
    one row a place) stands within its reach: held in reach, and nothing of it nearer past FRONT_FROM_M."""
    assert read.entry is not None
    out = np.zeros(azimuths.shape, dtype=bool)
    plane = read.entry.plane
    layer = stack.presence[read.clue.kind]
    sg = stack.grid
    scale = sg.res_m**2 / THRESHOLDS[read.clue.kind]
    front = np.arange(FRONT_FROM_M, read.near, sg.res_m / 2)
    reach = np.arange(read.near, read.far + plane.grid.res_m / 2, plane.grid.res_m / 2)
    for a in range(0, len(ex), RAY_CHUNK):
        rad = np.radians(azimuths[a:a + RAY_CHUNK] + FINE_DEG / 2)[..., None]
        sx, sy = np.sin(rad), np.cos(rad)
        x0, y0 = ex[a:a + RAY_CHUNK, None, None], ey[a:a + RAY_CHUNK, None, None]
        held = (_sample(read.entry.raster, plane.grid, x0 + reach * sx, y0 + reach * sy) >= RAY_HELD).any(axis=-1)
        if len(front):
            held &= ~((_sample(layer, sg, x0 + front * sx, y0 + front * sy) * scale) >= 1.0).any(axis=-1)
        out[a:a + RAY_CHUNK] = held
    return out


def _known_high(stack: g.MapStack, eyes: _Eyes, kind: str, near: float, far: float) -> np.ndarray:
    """Whether the map is complete for `kind` over each eye's reach (the ring's mean `known`)."""
    layer = stack.known.get(kind)
    if layer is None or not eyes.count:
        return np.zeros(eyes.count, dtype=bool)
    plane = _plane(stack, eyes, far)
    raster = _pooled(stack, layer, plane, mean=True)
    ring = kernels(near, far, plane.grid.res_m, weighted=True).sum(axis=0)
    ring /= max(float(ring.sum()), 1e-12)
    out = cv2.filter2D(raster, cv2.CV_32F, ring, borderType=cv2.BORDER_CONSTANT)
    mx, my = _at_eyes(plane, eyes)
    mean = cv2.remap(out, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT).ravel()[:eyes.count]
    return mean >= KNOWN_HIGH


def _ring(stack: g.MapStack, eyes: _Eyes, kind: str, k: int) -> np.ndarray:
    """(BINS, eyes) uint8: what each azimuth bin of ring `k` (`RING_EDGES`) holds of `kind` at every eye, in
    1/HOLD_Q of a threshold. Rings add up, so any sector a drawn clue reads is a sum of them."""
    near, far = RING_EDGES[k], RING_EDGES[k + 1]
    # read on cells no finer than a bin is wide at the ring's near edge: a far ring needs no metre detail
    plane = _plane(stack, eyes, far, at_least=near * math.radians(BIN_DEG))
    raster = _pooled(stack, stack.presence[kind], plane) * (stack.grid.res_m**2 / THRESHOLDS[kind])
    holds = _binned(raster, plane, eyes, near, far).astype(np.float32)
    return np.minimum(np.rint(holds * HOLD_Q), 255).astype(np.uint8)


def _underfoot(stack: g.MapStack, eyes: _Eyes, kind: str, radius: float) -> np.ndarray:
    """Whether each eye holds a threshold of `kind` within `radius` metres: a line drawn under the eye."""
    layer = stack.presence.get(kind)
    if layer is None or not eyes.count:
        return np.zeros(eyes.count, dtype=bool)
    plane = _plane(stack, eyes, radius)
    raster = _pooled(stack, layer, plane) * (stack.grid.res_m**2 / THRESHOLDS[kind])
    disc = kernels(0.0, radius, plane.grid.res_m, weighted=False).sum(axis=0)
    out = cv2.filter2D(raster, cv2.CV_32F, disc, borderType=cv2.BORDER_CONSTANT)
    mx, my = _at_eyes(plane, eyes)
    return cv2.remap(out, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT).ravel()[:eyes.count] >= 1.0


# -- one clue as the search reads it ------------------------------------------------


@dataclass
class _Things:
    """Things read at the degree: points, or the outlines that fit a drawn one (with how well)."""

    x: np.ndarray
    y: np.ndarray
    fit: np.ndarray


@dataclass
class _Sight:
    """Points or fitting outlines from every eye, degree by degree of azimuth: whether one stands within
    reach (`seen`) and within the distance said (`said`), bits packed by eye (eyes × FINE_BINS / 8)."""

    seen: np.ndarray
    said: np.ndarray


def _sight(things: _Things, eyes: _Eyes, near: float, far: float, said: tuple[float, float]) -> _Sight:
    seen = np.zeros((eyes.count, FINE_BINS // 8), dtype=np.uint8)
    told = np.zeros_like(seen)
    if not len(things.x) or not eyes.count:
        return _Sight(seen, told)
    order = np.argsort(things.x)
    tx, ty = things.x[order], things.y[order]
    occ = np.zeros((SIGHT_CHUNK, FINE_BINS), dtype=bool)
    for a in range(0, eyes.count, SIGHT_CHUNK):
        ex, ey = eyes.x[a:a + SIGHT_CHUNK], eyes.y[a:a + SIGHT_CHUNK]
        lo = np.searchsorted(tx, ex.min() - far)
        hi = np.searchsorted(tx, ex.max() + far, side="right")
        sx, sy = tx[lo:hi], ty[lo:hi]
        keep = (sy >= ey.min() - far) & (sy <= ey.max() + far)
        sx, sy = sx[keep], sy[keep]
        if not len(sx):
            continue
        dx, dy = sx[None, :] - ex[:, None], sy[None, :] - ey[:, None]
        d2 = dx * dx + dy * dy
        ii, jj = np.nonzero((d2 >= near * near) & (d2 <= far * far))
        if not len(ii):
            continue
        b = (np.degrees(np.arctan2(dx[ii, jj], dy[ii, jj])) % 360.0 / FINE_DEG).astype(np.int64) % FINE_BINS
        rows = len(ex)
        occ[:rows] = False
        occ[ii, b] = True
        seen[a:a + rows] = np.packbits(occ[:rows], axis=1)
        within = (d2[ii, jj] >= said[0] ** 2) & (d2[ii, jj] <= said[1] ** 2)
        occ[:rows] = False
        occ[ii[within], b[within]] = True
        told[a:a + rows] = np.packbits(occ[:rows], axis=1)
    return _Sight(seen, told)


@dataclass(frozen=True)
class _Sketch:
    """A drawn clue read as samples, each a sector (first ring, last ring, first bin, last bin after a
    heading's own), the way the map's line must run there (a `DIRECTIONS` step against the ray, -1 for any)
    and the part of the drawing it reads (a stretch, a bend, a junction's arm). It is found where each part
    has `need[part]` of its samples holding its kind. `points` are the samples in the eye's frame (metres,
    +y ahead), `under` the metres the eye holds the kind within for a line drawn under it, `runs` the way
    that line runs (degrees from the centre line, 0 to 180) and `turn` how far the map's may turn from it,
    each way."""

    samples: tuple[tuple[int, int, int, int, int, int], ...]
    points: tuple[tuple[float, float], ...]
    need: tuple[int, ...]
    under: float | None
    runs: float | None = None
    turn: float = 0.0

    def rings(self) -> set[tuple[int, int, int]]:
        """What its samples read: (ring, ring, -1) for each plain ring where they stand, shared by every
        drawn clue of the kind, and (-1, span, way) for each fixed span (`DIRECTION_SPANS`) read a way."""
        out = set()
        for k0, k1, _, _, way, _ in self.samples:
            out |= {(k, k, -1) for k in range(k0, k1 + 1)}
            if way >= 0:
                out.add((-1, _span_of(k0, k1), way))
        return out


@dataclass
class _Read:
    clue: g.Clue
    start: float
    end: float
    near: float
    far: float
    lo: int
    hi: int
    entry: _Entry | None
    sight: _Sight | None
    trusted: np.ndarray
    things: _Things | None
    outline: bool
    line: np.ndarray | None
    rules: bool
    told: tuple[float, float]
    sketch: _Sketch | None = None
    underfoot: np.ndarray | None = None
    grain: tuple[np.ndarray, np.ndarray] | None = None
    #: Where a drawn line meets another: whether the map has that junction at each eye and heading (bits).
    joint: np.ndarray | None = None
    #: A raster clue's wedges (`_Entry.holds`), set only while its says are read.
    holds: np.ndarray | None = None
    share: float = 1.0
    weight: float = 0.0
    bits: np.ndarray | None = None
    #: The analyst's checks at each eye (1 yes, -1 no, 0 none), set per score, never kept.
    verdict: np.ndarray | None = None
    #: The stack a tagged clue reads (its tag alone, `tags.View`); None for the area's own. `version` is that
    #: reading's (`tags.View.version`): a pack read again gives another.
    view: g.MapStack | None = None
    version: str = ""

    @property
    def exact(self) -> bool:
        """Read degree by degree off points or fitting outlines, rather than in wedges off a raster."""
        return self.things is not None

    @property
    def first(self) -> int:
        """The first degree read after a heading's own, and how many (`width`)."""
        return math.floor(self.start / FINE_DEG)

    @property
    def width(self) -> int:
        return min(FINE_BINS, math.floor(self.end / FINE_DEG) - self.first + 1)

    @property
    def said(self) -> tuple[float, float]:
        return self.told

    @property
    def point(self) -> bool:
        """Read at the degree off points, with a bearing to read the angle between two by."""
        return self.things is not None and not self.outline and self.clue.side is None and self.clue.seen

    @property
    def drawn(self) -> bool:
        return _drawn(self.clue)


def _named(clue: g.Clue) -> str:
    """What a clue is said as: its tag, else its kind (`explain` names either)."""
    return clue.tag or clue.kind


def _said(clue: g.Clue) -> tuple[float, float]:
    """The distances the analyst said, without the slack."""
    if clue.distance_m is not None:
        return clue.distance_m / MEASURED_NEAR, clue.distance_m * MEASURED_NEAR
    return g.BANDS[clue.band]


def _bins(start: float, end: float) -> tuple[int, int]:
    """The bins, after a heading's own, a span can reach from any heading inside that bin."""
    lo, hi = math.floor(start / BIN_DEG), math.ceil(end / BIN_DEG)
    if hi - lo + 1 >= AZIMUTH_BINS:
        return 0, AZIMUTH_BINS - 1
    return lo, hi


def _points_of(stack: g.MapStack, kind: str) -> _Things | None:
    pts = stack.points.get(kind)
    if pts is not None and len(pts):
        arr = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        return _Things(arr[:, 0], arr[:, 1], np.ones(len(arr)))
    layer = stack.presence.get(kind)
    if layer is None:
        return None
    rows, cols = np.nonzero(layer > 0)
    sg = stack.grid
    return _Things(sg.x0 + (cols + 0.5) * sg.res_m, sg.top - (rows + 0.5) * sg.res_m, np.ones(len(rows)))


# -- drawn clues -----------------------------------------------------------------------------


def _drawn(clue: g.Clue) -> bool:
    """A clue drawn on the photo or the plan, held where it is drawn."""
    return clue.how != "click" and clue.shape is not None and len(clue.shape.points) > 0


def _side(give: g.Give, metres: float) -> float:
    """The degrees a thing drawn `metres` from the eye may turn about it, each way."""
    return max(give.angle, math.degrees(math.atan2(give.metres, max(metres, 1e-6))))


def _loose(give: g.Give, metres: float) -> tuple[float, float]:
    """The distances a thing drawn `metres` from the eye is looked for at."""
    near = max(0.0, min(metres / give.distance, metres - give.metres))
    far = max(metres * give.distance, metres + give.metres)
    return near, min(far, g.REACH_MAX_M)


def _centre(shape: g.Shape) -> tuple[float, float]:
    """Where a drawn shape stands, in the eye's frame: an outline's centroid, else its points' mean."""
    pts = np.asarray(shape.points, dtype=np.float64).reshape(-1, 2)
    if shape.kind == "polygon" and len(pts) >= 3:
        row = shapes.moments([pts])[0]
        if row[0] > 0:
            return float(row[1]), float(row[2])
    return float(pts[:, 0].mean()), float(pts[:, 1].mean())


def _inside(poly: np.ndarray, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """Whether each point lies inside a polygon (even-odd)."""
    out = np.zeros(x.shape, dtype=bool)
    px, py = poly[:, 0], poly[:, 1]
    qx, qy = np.roll(px, -1), np.roll(py, -1)
    for ax, ay, bx, by in zip(px, py, qx, qy):
        if ay == by:
            continue
        crosses = (ay > y) != (by > y)
        at = ax + (y - ay) * (bx - ax) / (by - ay)
        out ^= crosses & (x < at)
    return out


def _gap(give: g.Give, metres: float) -> float:
    """The sideways give at a distance: samples of a drawn shape closer than it say the same thing."""
    return max(SKETCH_GAP_MIN_M, give.metres, metres * math.tan(math.radians(give.angle)))


def _sample_points(clue: g.Clue) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Points a drawn shape is read at, in the eye's frame, with the way the drawing runs at each (degrees
    from the centre line, NaN where it says none) and the part of it each reads. Along a line one per
    sideways give in each stretch and each bend (`lines.line_shape`), its local way kept; over an outline a
    grid as fine (SKETCH_DENSE a side at most, however wide it is drawn) and its centroid, any way."""
    assert clue.shape is not None
    pts = np.asarray(clue.shape.points, dtype=np.float64).reshape(-1, 2)
    give = clue.give
    if clue.shape.kind == "polygon" and len(pts) >= 3:
        cx, cy = _centre(clue.shape)
        extent = float(np.ptp(pts, axis=0).max())
        step = max(_gap(give, math.hypot(cx, cy)), extent / SKETCH_DENSE)
        xs = np.arange(pts[:, 0].min() + step / 2, pts[:, 0].max(), step)
        ys = np.arange(pts[:, 1].min() + step / 2, pts[:, 1].max(), step)
        gx, gy = (a.ravel() for a in np.meshgrid(xs, ys))
        keep = _inside(pts, gx, gy)
        out = np.concatenate([[[cx, cy]], np.stack([gx[keep], gy[keep]], axis=1)])
        return out, np.full(len(out), np.nan), np.zeros(len(out), dtype=np.int64)
    shape = lines.line_shape(clue.shape.points) if len(pts) >= 2 else None
    if shape is None:
        return pts[:1], np.full(1, np.nan), np.zeros(1, dtype=np.int64)
    dense = shapes.resample(clue.shape.points, SKETCH_DENSE)
    along = np.concatenate([[0.0], np.cumsum(np.hypot(*np.diff(dense, axis=0).T))])
    # the way the line runs at each point: its neighbours' chord, a turn of the line read where it is
    ahead = np.vstack([dense[1:], dense[-1:]]) - np.vstack([dense[:1], dense[:-1]])
    way = np.degrees(np.arctan2(ahead[:, 0], ahead[:, 1]))
    # its stretches and bends in order, each a part the map must hold: a bend is where the drawing turns
    marks = [0.0, *(m for bend in shape.bends for m in (bend.start, bend.stop)), shape.length]
    part = np.searchsorted(np.asarray(marks[1:-1]), along, side="right")
    kept: list[int] = []
    for q in np.unique(part):
        last: np.ndarray | None = None
        for i in np.flatnonzero(part == q):
            if last is None or math.dist(dense[i], last) >= _gap(give, float(np.hypot(*dense[i]))):
                kept.append(int(i))
                last = dense[i]
    order = np.asarray(sorted(set(kept)), dtype=np.int64)
    return dense[order], way[order], np.unique(part[order], return_inverse=True)[1].astype(np.int64)


def _rings_of(metres: np.ndarray, up: bool) -> np.ndarray:
    """The ring each distance falls in (`RING_EDGES`); `up` takes the ring it ends, for a far edge."""
    found = np.searchsorted(np.asarray(RING_EDGES), metres, side="left" if up else "right") - 1
    return np.clip(found, 0, len(RING_EDGES) - 2)


def _sketch_of(clue: g.Clue, eye_res: float) -> tuple[_Sketch, float, float]:
    """A drawn raster clue's samples, and the nearest and farthest it is looked for (metres)."""
    give = clue.give
    pts, way, part = _sample_points(clue)
    under = runs = None
    if clue.on_eye and clue.shape is not None and clue.shape.kind == "line":
        under = ON_EYE_M + give.metres + eye_res * math.sqrt(2) / 2
        if clue.kind in LINE_KINDS:
            runs = _runs(clue.shape)
        far_enough = np.hypot(pts[:, 0], pts[:, 1]) > (ON_EYE_NEAR_M if runs is not None else ON_EYE_M + give.metres)
        pts, way, part = pts[far_enough], way[far_enough], part[far_enough]
    # every point at once, as `_side`, `_loose` and `_bins` read one
    d = np.hypot(pts[:, 0], pts[:, 1])
    bearing = np.degrees(np.arctan2(pts[:, 0], pts[:, 1]))
    side = np.maximum(give.angle, np.degrees(np.arctan2(give.metres, np.maximum(d, 1e-6))))
    nears = np.maximum(0.0, np.minimum(d / give.distance, d - give.metres))
    fars = np.minimum(np.maximum(d * give.distance, d + give.metres), g.REACH_MAX_M)
    lo = np.floor((bearing - side) / BIN_DEG).astype(np.int64)
    hi = np.ceil((bearing + side) / BIN_DEG).astype(np.int64)
    round_ = hi - lo + 1 >= AZIMUTH_BINS
    lo[round_], hi[round_] = 0, AZIMUTH_BINS - 1
    # the ground under the camera (the first ring) has every way in it: read only for a thing drawn on it
    first = _rings_of(nears, up=False)
    first = np.where(d < RING_EDGES[1], first, np.maximum(1, first))
    # the way a drawn line runs, against the ray to it: the same whichever way the camera turned
    against_ray = np.mod(way - bearing, 180.0)
    steps = np.where(np.isfinite(against_ray) & (d >= RING_EDGES[1]),
                     np.round(np.nan_to_num(against_ray) / DIRECTION_STEP).astype(np.int64) % DIRECTIONS, -1)
    rows = np.stack([first, np.maximum(first, _rings_of(fars, up=True)), lo, hi, steps, part], axis=1)
    # points reading the same sectors the same way say the same thing: the first of each, in the order drawn
    keep = np.sort(np.unique(rows, axis=0, return_index=True)[1]) if len(rows) else np.zeros(0, dtype=np.int64)
    if len(keep) > SKETCH_SAMPLES:
        # evenly within each part, every part keeping one at least
        parts = rows[keep, 5]
        picked = []
        for q in np.unique(parts):
            mine = keep[parts == q]
            most = max(1, round(SKETCH_SAMPLES * len(mine) / len(keep)))
            picked.append(mine[np.unique(np.linspace(0, len(mine) - 1, min(most, len(mine))).round().astype(int))])
        keep = np.sort(np.concatenate(picked))
    rows = rows[keep]
    # the parts numbered in order, each needing most of its samples
    rows[:, 5] = np.unique(rows[:, 5], return_inverse=True)[1].reshape(-1) if len(rows) else rows[:, 5]
    samples = tuple((int(a), int(b), int(c), int(e), int(f), int(q)) for a, b, c, e, f, q in rows)
    counts = np.bincount(rows[:, 5]) if len(rows) else np.zeros(0, dtype=np.int64)
    need = tuple(max(1, math.ceil(SKETCH_MOST * int(n))) for n in counts)
    points = tuple((float(x), float(y)) for x, y in pts[keep])
    near = _ladder(float(nears[keep].min()), up=False) if len(keep) else 0.0
    far = _ladder(float(fars[keep].max()), up=True) if len(keep) else _ladder(under or REACH_BASE_M, up=True)
    sketch = _Sketch(samples, points, need, under, runs, give.angle + GRAIN_SLACK)
    return sketch, near, min(far, g.REACH_MAX_M * REACH_STEP)


#: A junction drawn on the plan: where (x, y, metres in the eye's frame) and the bearings its arms leave it in.
Joint = tuple[float, float, tuple[float, ...]]


def _joints_of(clues: Sequence[g.Clue]) -> dict[str, tuple[Joint, ...]]:
    """Where drawn lines of one kind meet (`lines.find_junctions`), for each line the junctions it is in."""
    out: dict[str, list[Joint]] = {}
    drawn_lines = [c for c in clues if _drawn(c) and c.seen and c.shape is not None and c.shape.kind == "line"
                   and len(c.shape.points) >= 2]
    for kind, tag in {(c.kind, c.tag) for c in drawn_lines}:
        same = [c for c in drawn_lines if c.kind == kind and c.tag == tag]
        if len(same) < 2:
            continue
        meets = [m for m in lines.find_junctions([c.shape.points for c in same if c.shape is not None])
                 if m.kind != "end"]  # two lines joined end to end are one line bending, read as such
        meets.sort(key=lambda m: (-m.angle, math.hypot(*m.at)))
        for meet in meets:
            for index in meet.lines:
                kept = out.setdefault(same[index].id, [])
                if len(kept) >= JOINTS_MOST or any(math.dist(meet.at, j[:2]) < JOINTS_APART_M for j in kept):
                    continue
                kept.append((round(meet.at[0], 1), round(meet.at[1], 1), tuple(round(a, 1) for a in meet.arms)))
    return {ident: tuple(joints) for ident, joints in out.items() if joints}


@dataclass
class _Crossings:
    """The map's junctions of one kind: where (metres) and the bearings their arms leave in, padded with NaN."""

    x: np.ndarray
    y: np.ndarray
    arms: np.ndarray


def _crossings(stack: g.MapStack, kind: str) -> _Crossings:
    """The map's junctions of `kind`: cells of it whose ring JUNCTION_RING_M round is crossed by three runs
    of it or more, each joined to the cell along the way it leaves (a straight road or a bend crosses the
    ring twice, an end once, an area all round, a road running alongside never joins it). Each run is an
    arm at its middle; neighbouring junction cells are one junction, where they stand on average."""
    layer = stack.presence.get(kind)
    sg = stack.grid
    empty = _Crossings(np.zeros(0), np.zeros(0), np.zeros((0, 1)))
    if layer is None or not np.any(layer):
        return empty
    # a line of cells touching at their corners leaves gaps a ring slips through: closed, widening it little
    cross = np.array([[0, 1, 0], [1, 1, 1], [0, 1, 0]], np.uint8)
    held = cv2.dilate((layer > 0).astype(np.uint8), cross) > 0
    rows, cols = np.nonzero(layer > 0)
    turns = np.arange(0.0, 360.0, ARM_STEP)
    reach = JUNCTION_RING_M / sg.res_m

    def at(r: np.ndarray, c: np.ndarray) -> np.ndarray:
        inside = (r >= 0) & (r < sg.height) & (c >= 0) & (c < sg.width)
        out = np.zeros(r.shape, dtype=bool)
        out[inside] = held[r[inside], c[inside]]
        return out

    def ring_of(r0: np.ndarray, c0: np.ndarray, share: float) -> np.ndarray:
        dr = np.rint(-share * reach * np.cos(np.radians(turns))).astype(np.int64)
        dc = np.rint(share * reach * np.sin(np.radians(turns))).astype(np.int64)
        return at(r0[:, None] + dr[None, :], c0[:, None] + dc[None, :])

    found: list[tuple[np.ndarray, np.ndarray, np.ndarray]] = []
    for a in range(0, len(rows), 100_000):
        r0, c0 = rows[a:a + 100_000], cols[a:a + 100_000]
        ring = ring_of(r0, c0, 1.0)
        # a run of the ring is an arm when the way to it is held all along: a third and two thirds out
        joined = ring & ring_of(r0, c0, 1 / 3) & ring_of(r0, c0, 2 / 3)
        many = _arms_count(ring, joined) >= 3
        if many.any():
            found.append((r0[many], c0[many], _joined_runs(ring[many], joined[many])))
    if not found:
        return empty
    jr = np.concatenate([f[0] for f in found])
    jc = np.concatenate([f[1] for f in found])
    rings = np.concatenate([f[2] for f in found])
    mask = np.zeros(layer.shape, dtype=np.uint8)
    mask[jr, jc] = 1
    count, labels = cv2.connectedComponents(mask, connectivity=8)
    group = labels[jr, jc]
    sums = np.bincount(group, minlength=count)
    mean_r = np.bincount(group, weights=jr, minlength=count) / np.maximum(sums, 1)
    mean_c = np.bincount(group, weights=jc, minlength=count) / np.maximum(sums, 1)
    # each junction's arms read at its cell nearest where its cells stand on average
    off = np.hypot(jr - mean_r[group], jc - mean_c[group])
    order = np.lexsort((off, group))
    first = order[np.r_[True, group[order][1:] != group[order][:-1]]]
    middles = [_run_middles(rings[i], turns) for i in first]
    arms_out = np.full((len(first), max(len(m) for m in middles)), np.nan, dtype=np.float32)
    for k, middle in enumerate(middles):
        arms_out[k, :len(middle)] = middle
    x = sg.x0 + (mean_c[group[first]] + 0.5) * sg.res_m
    y = sg.top - (mean_r[group[first]] + 0.5) * sg.res_m
    return _Crossings(x, y, arms_out)


def _joined_runs(ring: np.ndarray, joined: np.ndarray) -> np.ndarray:
    """(n, steps): the runs of each ring that hold a step joined to the centre, whole; the others dropped."""
    n, steps = ring.shape
    label = np.cumsum(ring & ~np.roll(ring, 1, axis=1), axis=1)
    # a run crossing the ring's start is one with the last run
    wraps = ring[:, 0] & ring[:, -1]
    label = np.where(wraps[:, None] & (label == label[:, -1:]), 0, label)
    label = np.where(ring, label, -1)
    keep = np.zeros((n, steps + 1), dtype=bool)
    rows = np.repeat(np.arange(n), steps)
    flat = label.ravel()
    good = joined.ravel() & (flat >= 0)
    keep[rows[good], flat[good]] = True
    return ring & keep[np.arange(n)[:, None], np.where(label >= 0, label, steps)]


def _arms_count(ring: np.ndarray, joined: np.ndarray) -> np.ndarray:
    """How many runs of each ring are joined to its centre, an area's ring (held all round) none."""
    kept = _joined_runs(ring, joined)
    runs = (kept & ~np.roll(kept, 1, axis=1)).sum(axis=1)
    return np.where(ring.all(axis=1), 0, runs)


def _run_middles(ring: np.ndarray, turns: np.ndarray) -> np.ndarray:
    """The middle bearing of each run of a ring, round the turn."""
    begin = np.flatnonzero(ring & ~np.roll(ring, 1))
    end = np.flatnonzero(ring & ~np.roll(ring, -1))
    if not len(begin):
        return np.zeros(0)
    span = (end[np.searchsorted(end, begin) % len(end)] - begin) % len(turns)
    return (turns[begin] + span * (turns[1] - turns[0]) / 2) % 360.0


def _joints(stack: g.MapStack, eyes: _Eyes, clue: g.Clue, joints: Sequence[Joint], cache: Cache) -> np.ndarray | None:
    """Whether the map has every junction a drawn line is in, at each eye and heading bin (bits)."""
    if not eyes.count:
        return None
    found = cache.get(("crossings", clue.kind), lambda: _crossings(stack, clue.kind))
    out: np.ndarray | None = None
    for joint in joints:
        bits = cache.get(("joint", eyes.key, clue.kind, joint, clue.give), lambda: _joint_ok(found, eyes, joint, clue.give))
        out = bits if out is None else out & bits
    return out


def _joint_ok(found: _Crossings, eyes: _Eyes, joint: Joint, give: g.Give) -> np.ndarray:
    """(BINS / 8, eyes) bits: whether, at each eye and heading bin, a junction of the map's stands where the
    drawn one does (its bearing within the give's angle, its distance within the give's distances) with
    every drawn arm, turned with the heading, within the give's angle plus ARM_SLACK of one of its arms."""
    nb = AZIMUTH_BINS
    out = np.zeros((nb, eyes.count), dtype=bool)
    x, y, drawn_arms = joint
    metres = math.hypot(x, y)
    bearing = math.degrees(math.atan2(x, y))
    side = _side(give, metres)
    near, far = _loose(give, metres)
    if not len(found.x) or not eyes.count or not drawn_arms:
        return np.packbits(out, axis=0)
    # for each heading bin, the junctions fitting there laid on cells (JOINT_CELLS to the far reach), and the
    # sector the drawn one may stand in from each eye read as a convolution: a junction counts where one of
    # them stands at the drawn bearing (give or take the side, the bin's own width included), in reach.
    # Only the junctions within reach of some eye are read at all.
    res = max(eyes.grid.res_m / 2, far / JOINT_CELLS)
    pad = far + 2 * res
    west, east = float(eyes.x.min()) - pad, float(eyes.x.max()) + pad
    south, north = float(eyes.y.min()) - pad, float(eyes.y.max()) + pad
    width, height = math.ceil((east - west) / res), math.ceil((north - south) / res)
    jc = np.floor((found.x - west) / res).astype(np.int64)
    jr = np.floor((north - found.y) / res).astype(np.int64)
    inside = np.flatnonzero((jc >= 0) & (jc < width) & (jr >= 0) & (jr < height))
    if not len(inside):
        return np.packbits(out, axis=0)
    jc, jr, arms = jc[inside], jr[inside], found.arms[inside]
    # the heading bins at which each of them has every drawn arm
    heads = (np.arange(nb) + 0.5) * BIN_DEG
    turned = np.asarray(drawn_arms)[None, :] + heads[:, None]  # (bins, drawn arms)
    gap = np.abs((turned.astype(np.float32)[None, :, :, None] - arms[:, None, None, :] + 180.0) % 360.0 - 180.0)
    reach = give.angle + ARM_SLACK + BIN_DEG / 2
    fits = (np.nan_to_num(gap, nan=360.0).min(axis=3) <= reach).all(axis=2)  # (junctions, bins)
    mx = ((eyes.x - west) / res - 0.5).astype(np.float32)
    my = ((north - eyes.y) / res - 0.5).astype(np.float32)
    rows = max(1, -(-eyes.count // REMAP_ROW))
    gx = np.full(rows * REMAP_ROW, -1.0, dtype=np.float32)
    gy = np.full(rows * REMAP_ROW, -1.0, dtype=np.float32)
    gx[:eyes.count], gy[:eyes.count] = mx, my
    map_x, map_y = gx.reshape(rows, REMAP_ROW), gy.reshape(rows, REMAP_ROW)
    for t in range(nb):
        here = fits[:, t]
        if not here.any():
            continue
        points = np.zeros((height, width), dtype=np.float32)
        np.add.at(points, (jr[here], jc[here]), 1.0)
        kern = _sector(near, far, t * BIN_DEG + bearing - side, (t + 1) * BIN_DEG + bearing + side, res)
        conv = cv2.filter2D(points, cv2.CV_32F, kern, borderType=cv2.BORDER_CONSTANT)
        at = cv2.remap(conv, map_x, map_y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT).ravel()[:eyes.count]
        out[t] = at > 1e-3
    return np.packbits(out, axis=0)


def _sector(near: float, far: float, start: float, end: float, res_m: float) -> np.ndarray:
    """A kernel holding the cells (`res_m` wide) whose share lies between `near` and `far` metres from the
    centre and between compass azimuths `start` and `end`, clockwise; row 0 north, the centre in the middle."""
    half = int(math.ceil(far / res_m)) + 1
    size = 2 * half + 1
    sub = 4
    off = (np.arange(size * sub) + 0.5) / sub - 0.5 - half
    dx = off[None, :] * res_m
    dy = -off[:, None] * res_m
    dist = np.hypot(dx, dy)
    az = (np.degrees(np.arctan2(dx, dy)) - start) % 360.0
    keep = (dist >= near) & (dist <= far)
    if end - start < 360.0:
        keep &= az <= end - start
    return keep.reshape(size, sub, size, sub).mean(axis=(1, 3)).astype(np.float32)


def _runs(shape: g.Shape) -> float | None:
    """The way a line drawn under the eye runs near it, degrees from the centre line (0 to 180): the main
    axis of its points within ON_EYE_NEAR_M twice over."""
    pts = shapes.resample(shape.points, SKETCH_DENSE)
    near = pts[np.hypot(pts[:, 0], pts[:, 1]) <= 2 * ON_EYE_NEAR_M]
    if len(near) < 2:
        near = pts
    if len(near) < 2:
        return None
    centred = near - near.mean(axis=0)
    _, _, axes = np.linalg.svd(centred, full_matrices=False)
    dx, dy = axes[0]
    if math.hypot(dx, dy) == 0 or float(np.ptp(centred @ axes[0])) == 0:
        return None
    return math.degrees(math.atan2(dx, dy)) % 180.0


def _tensor(raster: np.ndarray, res_m: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A layer's structure tensor over GRAIN_M, cell by cell: (east², north², east × north) of its slope."""
    east = cv2.Sobel(raster, cv2.CV_32F, 1, 0, ksize=3)
    north = -cv2.Sobel(raster, cv2.CV_32F, 0, 1, ksize=3)  # rows run south
    sigma = max(0.5, GRAIN_M / res_m)
    size = 2 * int(math.ceil(3 * sigma)) + 1

    def smooth(values: np.ndarray) -> np.ndarray:
        return cv2.GaussianBlur(values, (size, size), sigma, borderType=cv2.BORDER_CONSTANT)

    return smooth(east * east), smooth(north * north), smooth(east * north)


def _way(jee: np.ndarray, jnn: np.ndarray, jen: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The way a layer's lines run, compass degrees 0 to 180, and how clearly (0 to 1), from its tensor.
    A road gives one way; a junction or an area none clear."""
    across = np.degrees(0.5 * np.arctan2(2 * jen, jnn - jee))  # the way the layer changes most
    clear = np.hypot(jnn - jee, 2 * jen) / np.maximum(jee + jnn, 1e-12)
    return ((across + 90.0) % 180.0).astype(np.float32), clear.astype(np.float32)


def _grain(stack: g.MapStack, eyes: _Eyes, kind: str) -> tuple[np.ndarray, np.ndarray]:
    """The way the map's `kind` runs round each eye, compass degrees 0 to 180, and how clearly (0 to 1)."""
    layer = stack.presence.get(kind)
    if layer is None or not eyes.count:
        return np.zeros(eyes.count, dtype=np.float32), np.zeros(eyes.count, dtype=np.float32)
    plane = _plane(stack, eyes, 4 * GRAIN_M)
    mx, my = _at_eyes(plane, eyes)

    def at_eyes(values: np.ndarray) -> np.ndarray:
        return cv2.remap(values, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT).ravel()[:eyes.count]

    jee, jnn, jen = (at_eyes(v) for v in _tensor(_pooled(stack, layer, plane, mean=True), plane.grid.res_m))
    return _way(jee, jnn, jen)


def _span_of(k0: int, k1: int) -> int:
    """The fixed span (`DIRECTION_SPANS`) a sample reading rings k0 to k1 reads its way over: the one whose
    middle stands nearest its own."""
    middle = (k0 + k1) / 2
    return min(range(len(DIRECTION_SPANS)), key=lambda i: abs(sum(DIRECTION_SPANS[i]) / 2 - middle))


def _native_way(stack: g.MapStack, kind: str) -> tuple[np.ndarray, np.ndarray]:
    """The way the map's `kind` runs at each of its own cells (whole degrees, 0 to 179) and whether that way
    is clear, read once per map (a junction, a road's end or an area has none)."""
    way, clear = _way(*_tensor(np.asarray(stack.presence[kind], dtype=np.float32), stack.grid.res_m))
    return (np.rint(way).astype(np.int64) % 180).astype(np.uint8), clear >= GRAIN_CLEAR


def _ring_way(stack: g.MapStack, eyes: _Eyes, kind: str, span: int, step: int,
              native: tuple[np.ndarray, np.ndarray]) -> np.ndarray:
    """(BINS / 8, eyes) bits: whether each azimuth bin of a fixed span (`DIRECTION_SPANS`) holds
    DIRECTION_HOLD of a threshold of `kind` running `step` DIRECTION_STEPs from the ray to it (within
    DIRECTION_GIVE; a cell with no clear way counts for none): a drawn line's samples read the map's lines
    running along it, never those crossing it. `native` is `_native_way`: the way is told on the map's own
    cells, so a coarse plane never merges two roads into one."""
    k0, k1 = DIRECTION_SPANS[span]
    near, far = RING_EDGES[k0], RING_EDGES[k1 + 1]
    plane = _plane(stack, eyes, far, at_least=max(near * math.radians(BIN_DEG), far / DIRECTION_KERNEL))
    f, h, w = plane.factor, plane.grid.height, plane.grid.width
    way, clear = native
    raster = _window_of(stack, stack.presence[kind], plane) * (stack.grid.res_m**2 / THRESHOLDS[kind])
    raster *= _window_of(stack, clear, plane, bool)
    half = AZIMUTH_BINS // 2
    # each cell's way in bins as wide as the azimuth's (half of them span 180°), and how many either side of a
    # class's own its give takes in
    ways = ((_window_of(stack, way, plane, np.uint8).astype(np.int64) * half) // 180).astype(np.uint8)
    reach = int(round(DIRECTION_GIVE / BIN_DEG))
    if f > 1:
        # what each plane cell holds running each way, in one pass over the map's own cells
        index = (np.arange(h * f) // f)[:, None] * w + (np.arange(w * f) // f)[None, :]
        index = index * half + ways
        held = np.bincount(index.ravel(), weights=raster.ravel(), minlength=h * w * half)
        by_way = np.ascontiguousarray(held.reshape(h, w, half).transpose(2, 0, 1), dtype=np.float32)
        del held, index
    kern = kernels(near, far, plane.grid.res_m, weighted=True)
    mx, my = _at_eyes(plane, eyes)
    out = np.empty((AZIMUTH_BINS, eyes.count), dtype=bool)
    shift = int(round(step * DIRECTION_STEP / BIN_DEG))
    # a way class a bin wide: bins j and j + half read the same one, `shift` bins on from their own ray's
    for c in range(half):
        near_ways = [(c + d) % half for d in range(-reach, reach + 1)]
        masked: np.ndarray
        if f > 1:
            masked = by_way[near_ways[0]].copy()
            for k in near_ways[1:]:
                masked += by_way[k]
        else:
            keep = np.zeros(half, dtype=np.float32)
            keep[near_ways] = 1.0
            masked = raster * keep[ways]
        for j in ((c - shift) % half, (c - shift) % half + half):
            conv = cv2.filter2D(masked, cv2.CV_32F, kern[j], borderType=cv2.BORDER_CONSTANT)
            at = cv2.remap(conv, mx, my, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT).ravel()[:eyes.count]
            out[j] = at >= DIRECTION_HOLD
    return np.packbits(out, axis=0)


def _sketch_rings(stack: g.MapStack, eyes: _Eyes, kind: str, sketch: _Sketch,
                  cache: Cache) -> dict[tuple[int, int, int], np.ndarray]:
    """What a drawn clue's samples read (`_Sketch.rings`): plain rings, and fixed spans read a way."""

    def read(k0: int, k1: int, way: int) -> np.ndarray:
        if way < 0:
            return cache.get(("ring", eyes.key, kind, k0), lambda: _ring(stack, eyes, kind, k0))
        native = cache.get(("nativeway", kind), lambda: _native_way(stack, kind))
        return cache.get(("ringway", eyes.key, kind, k1, way),
                         lambda: _ring_way(stack, eyes, kind, k1, way, native))

    return {key: read(*key) for key in sorted(sketch.rings())}


def _sketch_ok(read: _Read, rings: dict[tuple[int, int, int], np.ndarray], cols: slice | np.ndarray,
               m: int) -> np.ndarray:
    """(BINS, m): whether a drawn raster clue holds at every heading bin for the eyes `cols`: most of the
    samples of each of its parts hold their kind, the way it is drawn (none of them, said none), and a line
    drawn under the eye has it there."""
    sketch = read.sketch
    assert sketch is not None
    nb = AZIMUTH_BINS
    held = np.zeros((len(sketch.need), nb, m), dtype=np.uint8)
    hit = np.empty((nb, m), dtype=bool)
    # per ring set, what the bins hold summed three times round the turn: any run of bins after any heading
    # is then the difference of two blocks of rows. A bin holding a whole threshold holds every run it is
    # in, so each is capped there and the sums stay small.
    sums: dict[tuple[int, int], np.ndarray] = {}
    ways: dict[tuple[int, int], np.ndarray] = {}
    for k0, k1, lo, hi, way, part in sketch.samples:
        cum = sums.get((k0, k1))
        if cum is None:
            total = rings[(k0, k0, -1)][:, cols].astype(np.int16)
            for k in range(k0 + 1, k1 + 1):
                total += rings[(k, k, -1)][:, cols]
            np.minimum(total, HOLD_Q, out=total)
            cum = np.empty((3 * nb + 1, m), dtype=np.int16)
            cum[0] = 0
            for i in range(3 * nb):  # row by row: numpy's cumsum down the rows is many times slower
                np.add(cum[i], total[i % nb], out=cum[i + 1])
            sums[(k0, k1)] = cum
        width = min(hi - lo + 1, nb)
        start = lo % nb
        np.greater_equal(cum[start + width:start + width + nb] - cum[start:start + nb], HOLD_Q, out=hit)
        if way >= 0:
            # and somewhere in the sector, about that distance, the map's line runs the drawn way: its bits
            # laid three times round the turn once a chunk, so any run of bins is a few slices of them
            span = _span_of(k0, k1)
            runs = ways.get((span, way))
            if runs is None:
                bits = np.unpackbits(rings[(-1, span, way)][:, cols], axis=0)[:nb].view(bool)
                runs = ways[(span, way)] = np.concatenate([bits, bits, bits])
            along = runs[start:start + nb].copy()
            for k in range(1, width):
                along |= runs[start + k:start + k + nb]
            hit &= along
        held[part] += hit
    if not read.clue.seen:
        return ~held.any(axis=0)
    ok = np.ones((nb, m), dtype=bool)
    for part, need in enumerate(sketch.need):
        ok &= held[part] >= need
    if read.joint is not None:
        ok &= np.unpackbits(read.joint[:, cols], axis=0)[:nb].view(bool)
    if read.underfoot is not None:
        ok &= read.underfoot[cols][None, :]
    if read.grain is not None and sketch.runs is not None:
        runs, clear = read.grain[0][cols], read.grain[1][cols]
        heads = (np.arange(AZIMUTH_BINS) + 0.5) * BIN_DEG
        off = np.abs((heads[:, None] + sketch.runs - runs[None, :] + 90.0) % 180.0 - 90.0)
        ok &= (off <= sketch.turn + BIN_DEG / 2) | (clear < GRAIN_CLEAR)[None, :]
    return ok


def _trusted(stack: g.MapStack, eyes: _Eyes, clue: g.Clue, near: float, far: float, cache: Cache) -> np.ndarray:
    """Whether the map is trusted to hold the clue's kind round each eye, so a miss counts against it: as
    said (`mapped`), else where its `known` is high over the clue's reach. A kind with no layer at all is
    trusted nowhere."""
    kind = clue.kind
    nothing = stack.presence.get(kind) is None and not len(stack.points.get(kind, ()))
    if clue.mapped == "maybe" or nothing:
        return np.zeros(eyes.count, dtype=bool)
    if clue.mapped == "surely":
        return np.ones(eyes.count, dtype=bool)
    return cache.get(("known", eyes.key, kind, near, far), lambda: _known_high(stack, eyes, kind, near, far))


def _read(stack: g.MapStack, eyes: _Eyes, clue: g.Clue, cache: Cache,
          joints: Sequence[Joint] = ()) -> _Read:
    kind = clue.kind
    shape = clue.shape
    drawn = _drawn(clue)
    told = _said(clue)
    if drawn:
        assert shape is not None
        cx, cy = _centre(shape)
        metres = math.hypot(cx, cy)
        bearing = math.degrees(math.atan2(cx, cy))
        side = _side(clue.give, metres)
        start, end = bearing - side, bearing + side
        near, far = _loose(clue.give, metres)
        near, far = _ladder(near, up=False), min(_ladder(far, up=True), g.REACH_MAX_M * REACH_STEP)
        told = (metres / MEASURED_NEAR, metres * MEASURED_NEAR)
    else:
        start, end = clue.span()
        near, far = _reach(clue)
    lo, hi = _bins(start, end)
    things: _Things | None = None
    outline = False
    sketch: _Sketch | None = None
    source: Hashable = kind
    polygons = getattr(stack, OUTLINE_KINDS[kind]) if kind in OUTLINE_KINDS else []
    # an outline traced on the photo is a front seen in perspective, laid flat a sliver: only one drawn on the
    # plan (or clicked with one) is compared with the map's outlines; a photo's is the kind present there
    if shape is not None and shape.kind == "polygon" and len(shape.points) >= 3 and polygons \
            and clue.how != "photo":
        drawn_moments = shapes.moments([np.asarray(shape.points, dtype=np.float64)])
        if drawn_moments[0, 0] > 0:
            found = cache.get(("outlines", kind), lambda: shapes.outlines(polygons))
            # turning or mirroring the drawing changes nothing compared, so they share a reading
            source = ("outline", kind, tuple(np.round(shapes.descriptor(drawn_moments)[0], 4)),
                      round(float(drawn_moments[0, 0]), 1))
            outline_points = shape.points

            def fitting() -> _Things:
                fit = shapes.fits(found, outline_points)
                return _Things(fit.x, fit.y, fit.fit)

            things = cache.get(("fits", source), fitting)
            outline = True
    if things is None and kind in g.POINT_KINDS:
        things = cache.get(("points", kind), lambda: _points_of(stack, kind))
        source = ("points", kind)
    if things is None and drawn:
        sketch, near, far = _sketch_of(clue, eyes.grid.res_m)
    rules = clue.sure and kind in g.COMPLETE_KINDS
    line = None
    if shape is not None and shape.kind == "line" and kind in LINE_KINDS and len(shape.points) >= 2:
        pts = np.asarray(shape.points, dtype=np.float64)
        if float(np.hypot(*np.diff(pts, axis=0).T).sum()) > 0:
            line = shapes.resample(shape.points)
    entry: _Entry | None = None
    get_holds: Callable[[], np.ndarray] | None = None
    sight: _Sight | None = None
    underfoot = grain = joint = None
    if things is not None:
        seen_things = things
        if eyes.count and len(things.x):
            sight = cache.get(("sight", eyes.key, source, near, far, told),
                              lambda: _sight(seen_things, eyes, near, far, told))
    elif sketch is not None:
        under = sketch.under
        if under is not None and eyes.count:
            underfoot = cache.get(("under", eyes.key, kind, round(under, 1)),
                                  lambda: _underfoot(stack, eyes, kind, under))
        if sketch.runs is not None and eyes.count:
            grain = cache.get(("grain", eyes.key, kind), lambda: _grain(stack, eyes, kind))
        joint = _joints(stack, eyes, clue, joints, cache) if joints and clue.seen else None
    else:
        layer = stack.presence.get(kind)
        if eyes.count and layer is not None and cache.get(("any", kind), lambda: bool(np.any(layer))):
            entry, get_holds = _wedges(stack, eyes, kind, near, far, cache)
    trusted = _trusted(stack, eyes, clue, near, far, cache)
    read = _Read(clue, start, end, near, far, lo, hi, entry, sight, trusted, things, outline, line, rules, told,
                 sketch, underfoot, grain)
    read.joint = joint
    # what the clue says at every eye and heading depends on these alone: kept, so editing one clue
    # re-reads that clue only
    signature: tuple[Any, ...]
    if read.exact:
        signature = (source, near, far, read.first, read.width)
    elif sketch is not None:
        signature = ("sketch", kind, sketch.samples, sketch.need, sketch.under, sketch.runs, sketch.turn,
                     tuple(joints) if joint is not None else (), clue.give)
    else:
        signature = (source, near, far, lo, hi)

    def says() -> np.ndarray:
        rings: dict[tuple[int, int, int], np.ndarray] | None = None
        present = stack.presence.get(kind)
        if sketch is not None and eyes.count and present is not None \
                and cache.get(("any", kind), lambda: bool(np.any(present))):
            rings = _sketch_rings(stack, eyes, kind, sketch, cache)
        read.holds = get_holds() if get_holds is not None else None
        try:
            return _says(read, eyes, rings)
        finally:
            read.holds = None

    read.bits = cache.get(("says", eyes.key, signature, clue.seen), says)
    # the share a clue lines up from is the same whichever way it points: only its width counts
    shared = signature if sketch is not None else (source, near, far, read.width if read.exact else hi - lo)
    read.share = cache.get(("share", eyes.key, shared, clue.seen), lambda: _share(read, eyes))
    read.weight = min(-math.log(max(read.share, 1e-9)), WEIGHT_MAX)
    return read


def _says(read: _Read, eyes: _Eyes, rings: dict[tuple[int, int, int], np.ndarray] | None = None) -> np.ndarray:
    """Whether a clue is found at every eye and heading, bits packed: (BINS / 8, eyes) for a raster or drawn
    clue, (eyes, FINE_BINS / 8) degree by degree for a point or outline clue."""
    if read.exact:
        out = np.zeros((eyes.count, FINE_BINS // 8), dtype=np.uint8)
        for a in range(0, eyes.count, CHUNK_EYES):
            b = min(eyes.count, a + CHUNK_EYES)
            out[a:b] = np.packbits(_exact_ok(read, slice(a, b), b - a), axis=1)
        return out
    out = np.zeros((AZIMUTH_BINS // 8, eyes.count), dtype=np.uint8)
    for a in range(0, eyes.count, CHUNK_EYES):
        b = min(eyes.count, a + CHUNK_EYES)
        if read.sketch is not None:
            ok = (_sketch_ok(read, rings, slice(a, b), b - a) if rings is not None
                  else np.full((AZIMUTH_BINS, b - a), not read.clue.seen))
        else:
            ok = _raster_ok(read, slice(a, b), b - a)
        out[:, a:b] = np.packbits(ok, axis=0)
    return out


def _said_at(read: _Read, cols: slice | np.ndarray) -> np.ndarray:
    """The kept says of a clue for the eyes `cols`: (BINS, m) for a raster clue, (m, FINE_BINS) for an exact one."""
    assert read.bits is not None
    if read.exact:
        return np.unpackbits(read.bits[cols], axis=1)[:, :FINE_BINS].view(bool)
    return np.unpackbits(read.bits[:, cols], axis=0)[:AZIMUTH_BINS].view(bool)


def _share(read: _Read, eyes: _Eyes) -> float:
    """The share of the views (an eye and a heading) a clue lines up from, read on eyes spread over the area."""
    if not eyes.count:
        return 1.0
    cols = np.arange(0, eyes.count, max(1, eyes.count // SHARE_EYES))
    return float(_said_at(read, cols).mean())


def _settle(read: _Read, cols: slice | np.ndarray, ok: np.ndarray, axis: int) -> tuple[np.ndarray, np.ndarray]:
    """A clue's found and against at the eyes `cols` (along `axis` of `ok`), the analyst's checks there
    settling it: yes is found, no against."""
    trust = read.trusted[cols]
    if read.verdict is not None:
        verdict = read.verdict[cols]
        yes, no = verdict > 0, verdict < 0
        shape = (1, -1) if axis == 1 else (-1, 1)
        if yes.any() or no.any():
            ok = (ok | yes.reshape(shape)) & ~no.reshape(shape)
            trust = trust | no
    return ok, ~ok & trust.reshape((1, -1) if axis == 1 else (-1, 1))


# -- every eye, every heading ---------------------------------------------------------


def _wedge(holds: np.ndarray, lo: int, hi: int) -> np.ndarray:
    """(BINS, m): what a clue's wedge holds at each heading bin, bins lo..hi after the heading's own."""
    nb = holds.shape[0]
    width = hi - lo + 1
    start = lo % nb
    # the bins from the first one read, round the turn and a window over, so every window is a run of rows
    ext = np.concatenate([holds[start:], holds, holds[:width]]).astype(np.float32)
    out = ext[:nb].copy()
    for k in range(1, width):
        out += ext[k:k + nb]
    return out


def _wedge_any(shows: np.ndarray, lo: int, hi: int) -> np.ndarray:
    """(BINS, m): whether any of the bins lo..hi after each heading's own shows the kind."""
    nb = shows.shape[0]
    width = hi - lo + 1
    start = lo % nb
    ext = np.concatenate([shows[start:], shows, shows[:width]])
    out = ext[:nb].copy()
    for k in range(1, width):
        out |= ext[k:k + nb]
    return out


def _run(values: np.ndarray, first: int, width: int) -> np.ndarray:
    """(rows, bins): the most of `width` bins from bin i + `first` on, round the turn (any, for booleans)."""
    out: np.ndarray | None = None
    cur, size, offset = values, 1, first
    while width > 0:
        if width & 1:
            part = np.roll(cur, -offset, axis=1)
            out = part if out is None else np.maximum(out, part)
            offset += size
        width >>= 1
        if width:
            cur = np.maximum(cur, np.roll(cur, -size, axis=1))
            size *= 2
    assert out is not None
    return out


def _raster_ok(read: _Read, cols: slice | np.ndarray, m: int) -> np.ndarray:
    """(BINS, m): whether a raster clue is found at every heading bin for the eyes `cols`. Seen: its kind
    stands within reach in its wedge, first along the ray in one of its bins. Said none: nothing of it
    within reach there."""
    if read.entry is None:
        held = np.zeros((AZIMUTH_BINS, m), dtype=bool)
        shows = held
    else:
        assert read.holds is not None
        held = _wedge(read.holds[:, cols], read.lo, read.hi) >= 1.0
        opened = np.unpackbits(read.entry.open[:, cols], axis=0)[:AZIMUTH_BINS].view(bool)
        shows = _wedge_any(opened, read.lo, read.hi)
    if read.clue.seen:
        return held & shows
    return ~held


def _exact_ok(read: _Read, cols: slice | np.ndarray, m: int) -> np.ndarray:
    """(m, FINE_BINS): whether a point or outline clue is found at every heading degree for the eyes `cols`."""
    if read.sight is None:
        hit = np.zeros((m, FINE_BINS), dtype=bool)
    else:
        occupied = np.unpackbits(read.sight.seen[cols], axis=1)[:, :FINE_BINS].view(bool)
        hit = _run(occupied, read.first, read.width)
    return hit if read.clue.seen else ~hit


@dataclass
class _Judged:
    """Every clue at every heading bin for some eyes: how many are found (`count`) and against (`against`),
    how rare those found are (`weight`), the degree inside each bin the exact clues are read at (`fine`, 0
    to FINE_STEP - 1), each clue found and against there (`oks`, `nos`), the exact clues degree by degree
    (`exact`, `exact_no`, when asked), what sure clues rule out (`excluded`)."""

    count: np.ndarray
    against: np.ndarray
    weight: np.ndarray
    fine: np.ndarray
    oks: list[np.ndarray]
    nos: list[np.ndarray]
    exact: dict[int, np.ndarray]
    exact_no: dict[int, np.ndarray]
    excluded: np.ndarray


# The exact clues' keys, degree by degree: fewer against above EXACT_AGAINST, more found above EXACT_FOUND,
# how rare those found are below (uint32, up to 31 clues).
EXACT_AGAINST = 21
EXACT_FOUND = 16


def _judge(reads: Sequence[_Read], cols: slice | np.ndarray, m: int, allowed: np.ndarray, degrees: np.ndarray,
           ruled: np.ndarray | None = None, keep: bool = False) -> _Judged:
    nb = AZIMUTH_BINS
    count = np.zeros((nb, m), dtype=np.uint8)
    against = np.zeros((nb, m), dtype=np.uint8)
    weight = np.zeros((nb, m), dtype=np.float32)
    excluded = np.zeros((nb, m), dtype=bool)
    oks: list[np.ndarray] = [excluded] * len(reads)
    nos: list[np.ndarray] = [excluded] * len(reads)
    for i, read in enumerate(reads):
        if read.exact:
            continue
        ok, no = _settle(read, cols, _said_at(read, cols), axis=1)
        count += ok
        against += no
        np.add(weight, np.float32(read.weight), out=weight, where=ok)
        if read.rules:
            excluded |= no
            if ruled is not None:
                ruled[i] += int((no | ~allowed[:, None]).all(axis=0).sum())
        oks[i], nos[i] = ok, no
    # with no exact clue, a bin is read at the degree nearest its centre that the facing words leave
    nearest = np.abs(np.arange(FINE_STEP) - FINE_STEP // 2) + np.where(degrees.reshape(nb, FINE_STEP), 0, FINE_BINS)
    fine = np.broadcast_to(nearest.argmin(axis=1)[:, None], (nb, m))
    exact = [i for i, read in enumerate(reads) if read.exact]
    held: dict[int, np.ndarray] = {}
    held_no: dict[int, np.ndarray] = {}
    if exact:
        # the exact clues are read together at one degree inside each bin: two points the photo shows
        # must stand at their angle from each other, whichever way the camera turned
        total = sum(reads[i].weight for i in exact) + 1e-6
        rare = 1 << EXACT_FOUND
        steps = {i: int(reads[i].weight / total * (rare // len(exact) - 1)) for i in exact}
        key = np.full((m, FINE_BINS), AGAINST_MAX << EXACT_AGAINST, dtype=np.uint32)
        for i in exact:
            okf, nof = _settle(reads[i], cols, _said_at(reads[i], cols), axis=0)
            np.add(key, np.uint32((1 << EXACT_FOUND) + steps[i]), out=key, where=okf)
            np.subtract(key, np.uint32(1 << EXACT_AGAINST), out=key, where=nof)
            held[i], held_no[i] = okf, nof
        # a degree the facing words leave wins over one they don't, whatever holds
        key[:, ~degrees] = 0
        key[:, degrees] += np.uint32(1)
        sel = key.reshape(m, nb, FINE_STEP).argmax(axis=2)
        rows = np.arange(m)[:, None]
        heads = np.arange(nb)[None, :] * FINE_STEP + sel
        picked = (key[rows, heads].T - degrees[heads].T).astype(np.int64)
        count += ((picked >> EXACT_FOUND) & AGAINST_MAX).astype(np.uint8)
        against += np.where(allowed[:, None], AGAINST_MAX - (picked >> EXACT_AGAINST), 0).astype(np.uint8)
        weight += (picked & (rare - 1)) * np.float32(total / (rare - 1))
        for i in held:
            oks[i] = held[i][rows, heads].T
            nos[i] = held_no[i][rows, heads].T
            if reads[i].rules:
                excluded |= nos[i]
                if ruled is not None:
                    ruled[i] += int((nos[i] | ~allowed[:, None]).all(axis=0).sum())
        fine = sel.T
    return _Judged(count, against, weight, fine, oks, nos, held if keep else {}, held_no if keep else {}, excluded)


def level(matched: np.ndarray | int, against: np.ndarray | int) -> np.ndarray:
    """One number per place that orders places as the search does: fewer against first, then more found."""
    return ((AGAINST_MAX - np.asarray(against, dtype=np.int64)) << 5) | np.asarray(matched, dtype=np.int64)


@dataclass
class _Swept:
    matched: np.ndarray
    against: np.ndarray
    heading: np.ndarray
    strength: np.ndarray
    without: np.ndarray | None
    ruled: np.ndarray

    @property
    def level(self) -> np.ndarray:
        return level(self.matched, self.against)


def _sweep(reads: Sequence[_Read], count_eyes: int, allowed: np.ndarray, degrees: np.ndarray,
           holds: bool) -> _Swept:
    """Every eye at every heading: at its best (the fewest clues against, then the most found), how many
    clues are found and against, which heading (degrees, NO_HEADING for none), how rare the clues found are,
    and (`holds`) the best level it reaches without each clue."""
    n = len(reads)
    total = sum(read.weight for read in reads) + 1e-6
    matched = np.zeros(count_eyes, dtype=np.uint8)
    against = np.zeros(count_eyes, dtype=np.uint8)
    heading = np.full(count_eyes, NO_HEADING, dtype=np.int16)
    strength = np.zeros(count_eyes, dtype=np.float32)
    without = np.zeros((n, count_eyes), dtype=np.uint16) if holds else None
    ruled = np.zeros(n, dtype=np.int64)
    for a in range(0, count_eyes, CHUNK_EYES):
        b = min(count_eyes, a + CHUNK_EYES)
        cols = slice(a, b)
        m = b - a
        judged = _judge(reads, cols, m, allowed, degrees, ruled)
        valid = allowed[:, None] & ~judged.excluded
        top = _keys(judged.count, judged.against, judged.weight, total, valid).max(axis=0)
        some = top >= 0
        at_top = np.where(some, (top >> 19) & AGAINST_MAX, 0)
        best = top & 127
        matched[cols] = at_top
        against[cols] = np.where(some, AGAINST_MAX - (top >> 24), 0)
        fine = judged.fine[np.where(some, best, 0), np.arange(m)]
        heading[cols] = np.where(some & (at_top > 0), best * FINE_STEP + fine, NO_HEADING)
        strength[cols] = np.where(some, (top >> 7) & 4095, 0) * (total / 4095.0)
        if without is not None:
            count = judged.count.astype(np.int16)
            bad = judged.against.astype(np.int16)
            for i, (ok, no) in enumerate(zip(judged.oks, judged.nos)):
                less = np.where(valid, ((AGAINST_MAX - (bad - no)) << 5) | (count - ok), -1)
                without[i, cols] = np.clip(less.max(axis=0), 0, None)
    return _Swept(matched, against, heading, strength, without, ruled)


def _keys(count: np.ndarray, against: np.ndarray, weight: np.ndarray, total: float, valid: np.ndarray) -> np.ndarray:
    """(BINS, m) int32 keys a max reads every eye's best heading from: the fewest clues against, then the
    most found, then how rare those are (12 bits of `total`), then the bin itself (7 bits); -1 where the
    heading is left out."""
    steps = np.minimum(weight * np.float32(4095.0 / total), 4095.0).astype(np.int32)
    key = (((AGAINST_MAX - against.astype(np.int32)) << 24) | (count.astype(np.int32) << 19) | (steps << 7)
           | np.arange(AZIMUTH_BINS, dtype=np.int32)[:, None])
    key[~valid] = -1
    return key


# -- the best places, checked closer -----------------------------------------------------


def _thin(x: np.ndarray, y: np.ndarray, order: np.ndarray, block: float) -> np.ndarray:
    """`order` keeping the first eye of each block `block` metres wide."""
    if not len(order):
        return order
    bx = np.floor(x[order] / block).astype(np.int64)
    by = np.floor(y[order] / block).astype(np.int64)
    _, first = np.unique(bx * 2_000_003 + by, return_index=True)
    return order[np.sort(first)]


def _spread(x: np.ndarray, y: np.ndarray, order: np.ndarray, apart: float, most: int) -> list[int]:
    """Eyes from `order`, best first, standing `apart` metres from each other, `most` at most."""
    kept: list[int] = []
    kx = np.empty(most)
    ky = np.empty(most)
    gap = apart * apart
    for i in _thin(x, y, order, apart / 2):
        k = len(kept)
        if k and float(np.min((kx[:k] - x[i]) ** 2 + (ky[:k] - y[i]) ** 2)) < gap:
            continue
        kx[k], ky[k] = x[i], y[i]
        kept.append(int(i))
        if len(kept) == most:
            break
    return kept


def _occupancy(things: _Things, ex: np.ndarray, ey: np.ndarray, near: float,
               far: float) -> tuple[np.ndarray, np.ndarray]:
    """(eyes, FINE_BINS) twice: the best fit (1 for a point) of the things within reach by the degree of
    azimuth from each eye, and that thing's own azimuth."""
    out = np.zeros((len(ex), FINE_BINS), dtype=np.float32)
    azimuth = np.zeros((len(ex), FINE_BINS), dtype=np.float32)
    if not len(things.x) or not len(ex):
        return out, azimuth
    order = np.argsort(things.x)
    tx, ty, tf = things.x[order], things.y[order], things.fit[order]
    eyes = np.argsort(ex)
    for a in range(0, len(eyes), 128):
        idx = eyes[a:a + 128]
        lo = np.searchsorted(tx, ex[idx].min() - far)
        hi = np.searchsorted(tx, ex[idx].max() + far, side="right")
        if hi <= lo:
            continue
        dx = tx[None, lo:hi] - ex[idx, None]
        dy = ty[None, lo:hi] - ey[idx, None]
        d2 = dx * dx + dy * dy
        ii, jj = np.nonzero((d2 >= near * near) & (d2 <= far * far))
        if not len(ii):
            continue
        az = np.degrees(np.arctan2(dx[ii, jj], dy[ii, jj])) % 360.0
        b = (az / FINE_DEG).astype(np.int64) % FINE_BINS
        fit = tf[lo:hi][jj]
        up = np.argsort(fit, kind="stable")  # the best fit written last
        out[idx[ii[up]], b[up]] = fit[up]
        azimuth[idx[ii[up]], b[up]] = az[up]
    return out, azimuth


def _offsets(occupied: np.ndarray, azimuth: np.ndarray, shift: float, most: int) -> np.ndarray:
    """(eyes, FINE_BINS): signed degrees from each heading's aim (the heading plus `shift`) to the nearest
    thing within `most` degrees of it, from the things' own azimuths (inf when none)."""
    out = np.full(occupied.shape, np.inf, dtype=np.float32)
    aim = np.arange(FINE_BINS) + shift
    base = math.floor(shift)
    for d in range(-most - 1, most + 2):
        step = base + d
        off = (np.roll(azimuth, -step, axis=1) - aim + 180.0) % 360.0 - 180.0
        better = np.roll(occupied, -step, axis=1) & (np.abs(off) < np.abs(out))
        out[better] = off[better]
    return out


@dataclass
class _Field:
    """Metres to the map's nearest line of a kind, on cells no finer than FIELD_CELLS_MAX to a side."""

    grid: g.Grid
    metres: np.ndarray


def _field(stack: g.MapStack, kind: str) -> _Field:
    sg = stack.grid
    factor = max(1, math.ceil(max(sg.width, sg.height) / FIELD_CELLS_MAX))
    coarse = sg.coarser(factor)
    plane = _Plane(factor, coarse, (0, coarse.height), (0, coarse.width))
    layer = stack.presence.get(kind)
    mask = _pooled(stack, layer, plane) > 0 if layer is not None else np.zeros(coarse.shape, dtype=bool)
    return _Field(coarse, shapes.distance_field(mask, coarse.res_m))


def _scales(read: _Read) -> tuple[float, ...]:
    """The scales a drawn line is laid at: its give's distance each way when drawn, else LINE_SCALES."""
    if not read.drawn:
        return LINE_SCALES
    give = read.clue.give.distance
    return tuple(float(v) for v in np.geomspace(1 / give, give, len(LINE_SCALES))) if give > 1 else (1.0,)


def _chamfer(field: _Field, ex: np.ndarray, ey: np.ndarray, heads: np.ndarray,
             line: np.ndarray, scales: Sequence[float] = LINE_SCALES) -> tuple[np.ndarray, np.ndarray]:
    """(fit, metres off) of a drawn line laid at each eye and heading (eyes × headings), best of its scales."""
    radius = float(np.mean(np.hypot(line[:, 0], line[:, 1])))
    best_ratio = np.full(heads.shape, np.inf)
    best_off = np.full(heads.shape, np.inf)
    gd = field.grid
    for heading in np.unique(heads):
        rows, cols = np.nonzero(heads == heading)
        turned = g.to_world(line, float(heading))
        for scale in scales:
            wx = ex[rows, None] + turned[None, :, 0] * scale
            wy = ey[rows, None] + turned[None, :, 1] * scale
            col = np.floor((wx - gd.x0) / gd.res_m).astype(np.int64)
            row = np.floor((gd.top - wy) / gd.res_m).astype(np.int64)
            inside = (col >= 0) & (col < gd.width) & (row >= 0) & (row < gd.height)
            off = np.full(wx.shape, LINE_FAR_M, dtype=np.float64)
            off[inside] = np.minimum(field.metres[row[inside], col[inside]], LINE_FAR_M)
            mean = off.mean(axis=-1)
            ratio = mean / max(LINE_FIT_MIN_M, LINE_FIT_SHARE * radius * scale)
            better = ratio < best_ratio[rows, cols]
            best_ratio[rows[better], cols[better]] = ratio[better]
            best_off[rows[better], cols[better]] = mean[better]
    return np.clip(1.0 - best_ratio, 0.0, 1.0), best_off


@dataclass
class _Checked:
    """The best places, checked closer: per pool eye how many clues are found and against, its rank (how rare
    and how close the clues found are), heading (degrees) and each clue found (`ok`) and against (`no`)."""

    eyes: np.ndarray
    matched: np.ndarray
    against: np.ndarray
    fit: np.ndarray
    heading: np.ndarray
    bin: np.ndarray
    ok: np.ndarray
    no: np.ndarray
    clue_fit: np.ndarray
    off_m: np.ndarray

    @property
    def level(self) -> np.ndarray:
        return level(self.matched, self.against)


def _pool(swept: _Swept, eyes: _Eyes) -> np.ndarray:
    values = swept.level
    levels = sorted({int(v) for v in np.unique(values[swept.matched > 0])}, reverse=True)[:2]
    picked: list[np.ndarray] = []
    for value in levels:
        at = np.flatnonzero((values == value) & (swept.matched > 0))
        at = at[np.argsort(-swept.strength[at], kind="stable")]
        picked.append(_thin(eyes.x, eyes.y, at, POOL_BLOCK * eyes.grid.res_m)[:POOL_PER_LEVEL])
    return np.concatenate(picked) if picked else np.zeros(0, dtype=np.int64)


def _around(eyes: _Eyes, centres: np.ndarray, radius: float, keep: np.ndarray) -> np.ndarray:
    """The eyes within `radius` metres (a square) of the eyes `centres`, those `keep` holds."""
    win = eyes.grid
    index = np.full(win.width * win.height, -1, dtype=np.int64)
    index[eyes.flat] = np.arange(eyes.count)
    reach = int(radius // win.res_m)
    rows, cols = np.divmod(eyes.flat[centres], win.width)
    dr, dc = np.mgrid[-reach:reach + 1, -reach:reach + 1]
    rr, cc = rows[:, None] + dr.ravel(), cols[:, None] + dc.ravel()
    inside = (rr >= 0) & (rr < win.height) & (cc >= 0) & (cc < win.width)
    found = index[(rr * win.width + cc)[inside]]
    found = np.unique(found[found >= 0])
    return found[keep[found]]


def _merged(a: _Checked, b: _Checked) -> _Checked:
    return _Checked(*(np.concatenate([getattr(a, f.name), getattr(b, f.name)]) for f in fields(_Checked)))


def _order(checked: _Checked, swept: _Swept) -> np.ndarray:
    """The checked eyes, best first: the fewest clues against, the most found, then how rare and close they
    are, then the sweep's rarity."""
    return np.lexsort((-swept.strength[checked.eyes], -checked.fit, -checked.matched, checked.against))


def _checked(reads: Sequence[_Read], eyes: _Eyes, swept: _Swept, allowed: np.ndarray, degrees: np.ndarray,
             stack: g.MapStack, cache: Cache) -> _Checked | None:
    """The best places checked closer: the pool, then every eye round the best of it."""
    pool = _pool(swept, eyes)
    if not len(pool):
        return None

    def check(at: np.ndarray) -> _Checked:
        parts = [_check(reads, eyes, at[a:a + CHECK_CHUNK], allowed, degrees, stack, cache)
                 for a in range(0, len(at), CHECK_CHUNK)]
        out = parts[0]
        for part in parts[1:]:
            out = _merged(out, part)
        return out

    checked = check(pool)
    rank = _order(checked, swept)
    best = _spread(eyes.x[checked.eyes], eyes.y[checked.eyes], rank[checked.matched[rank] > 0],
                   SPREAD_M, POLISH_PLACES)
    if best:
        values = swept.level
        keep = (values >= values[pool].min()) & (swept.matched > 0)
        keep[pool] = False
        near = _around(eyes, checked.eyes[best], POOL_BLOCK * eyes.grid.res_m, keep)
        if len(near):
            checked = _merged(checked, check(near))
    return checked


def _check(reads: Sequence[_Read], eyes: _Eyes, pool: np.ndarray, allowed: np.ndarray, degrees: np.ndarray,
           stack: g.MapStack, cache: Cache) -> _Checked:
    """The pool's eyes degree by degree: every heading at the best level (the fewest clues against, the
    most found), ranked by how rare and how closely the points and outlines line up there; the best few of
    each eye then read ray by ray."""
    n = len(reads)
    m = len(pool)
    judged = _judge(reads, pool, m, allowed, degrees, keep=True)
    ex, ey = eyes.x[pool], eyes.y[pool]
    turns = np.arange(FINE_BINS)
    in_bin = turns // FINE_STEP
    # every clue at every degree: the raster ones as their bin says, the exact ones degree by degree
    ok = np.zeros((n, m, FINE_BINS), dtype=bool)
    no = np.zeros((n, m, FINE_BINS), dtype=bool)
    for i, read in enumerate(reads):
        if read.exact:
            ok[i], no[i] = judged.exact[i], judged.exact_no[i]
        else:
            ok[i], no[i] = judged.oks[i][in_bin].T, judged.nos[i][in_bin].T
    count = level(ok.sum(axis=0), no.sum(axis=0))
    count[:, ~degrees] = -1
    count[judged.excluded[in_bin].T] = -1
    best = count.max(axis=1, keepdims=True)
    fit = np.zeros((n, m, FINE_BINS), dtype=np.float32)
    band = np.zeros((n, m, FINE_BINS), dtype=bool)
    signed = np.full((n, m, FINE_BINS), np.inf, dtype=np.float32)
    for i, read in enumerate(reads):
        if not (read.exact and read.clue.seen and read.things is not None):
            continue
        values, azimuth = _occupancy(read.things, ex, ey, read.near, read.far)
        if read.sight is not None:
            said = np.unpackbits(read.sight.said[pool], axis=1)[:, :FINE_BINS].view(bool)
            band[i] = _run(said, read.first, read.width)
        if read.outline:
            fit[i] = _run(values, read.first, read.width)
        elif read.clue.side is None:
            half = (read.end - read.start) / 2
            signed[i] = _offsets(values > 0, azimuth, read.start + half, int(half) + 1)
        else:
            fit[i] = 1.0
    # the points read together: their offsets less the turn they share, so places are told apart by how
    # well every point the photo shows agrees with one heading (the angle between any two of them)
    points = [i for i, r in enumerate(reads) if r.point]
    turn = np.zeros((m, FINE_BINS))
    if points:
        held = ok[points] & np.isfinite(signed[points])
        many = held.sum(axis=0)
        turn = np.where(many >= 2, np.where(held, signed[points], 0.0).sum(axis=0) / np.maximum(many, 1), 0.0)
        for i in points:
            half = (reads[i].end - reads[i].start) / 2
            rest = np.abs(signed[i] - turn)
            fit[i] = np.where(np.isfinite(rest), np.clip(1.0 - rest / (half + FINE_DEG), 0.0, 1.0), 0.0)
    weights = np.array([read.weight for read in reads])[:, None, None]
    first_rank = (weights * ok * (0.5 + 0.5 * fit + 0.5 * IN_BAND * (band & ok))).sum(axis=0)
    first_rank = np.where(count == best, first_rank, -1.0)
    # each eye's best few headings, then the raster clues ray by ray there
    heads_of = np.argsort(-first_rank, axis=1, kind="stable")[:, :HEADS_PER_EYE]
    pp = np.repeat(np.arange(m), HEADS_PER_EYE)
    hh = heads_of.ravel()
    keep = first_rank[pp, hh] >= 0
    pp, hh = pp[keep], hh[keep]
    okp = ok[:, pp, hh]
    nop = no[:, pp, hh]
    fitp = fit[:, pp, hh]
    bandp = band[:, pp, hh]
    offp = np.full((n, len(pp)), np.nan)
    for i, read in enumerate(reads):
        if read.entry is not None and read.clue.seen and read.clue.side is None:
            azimuths = (hh[:, None] + read.first + np.arange(read.width)[None, :]) % FINE_BINS
            shows = _rays(read, read.view or stack, ex[pp], ey[pp], azimuths.astype(np.float64))
            settled, refused = _settle(read, pool[pp], shows.any(axis=1)[None, :], axis=1)
            okp[i], nop[i] = settled[0], refused[0]
            # degrees from the clicked bearing to each ray's own degree (0 inside it)
            off = np.maximum(np.abs(read.first + np.arange(read.width) + FINE_DEG / 2
                                    - (read.start + read.end) / 2) - FINE_DEG / 2, 0.0)
            off = np.where(shows, off[None, :], np.inf).min(axis=1)
            fitp[i] = np.clip(1.0 - off / ((read.end - read.start) / 2 + FINE_DEG), 0.0, 1.0)
        elif not read.exact and read.clue.seen:
            fitp[i] = 1.0
        if read.line is not None and read.clue.seen:
            own = read.view or stack
            field = cache.get(("field", read.clue.kind, read.clue.tag, read.version), lambda: _field(own, read.clue.kind))
            line_fit, line_off = _chamfer(field, ex[pp], ey[pp], hh[:, None].astype(np.float64), read.line,
                                          _scales(read))
            fitp[i], offp[i] = line_fit[:, 0], line_off[:, 0]
    fitp *= okp
    matched = okp.sum(axis=0)
    against = nop.sum(axis=0)
    rank = (weights[:, :, 0] * okp * (0.5 + 0.5 * fitp + 0.5 * IN_BAND * (bandp & okp))).sum(axis=0)
    score = level(matched, against) * RANK_SCALE + rank
    # each eye's best heading
    order = np.lexsort((-score, pp))
    leading = np.ones(len(order), dtype=bool)
    leading[1:] = pp[order][1:] != pp[order][:-1]
    chosen = order[leading]
    turned = np.rint(hh[chosen] + turn[pp[chosen], hh[chosen]]).astype(np.int64) % FINE_BINS
    heading = np.where(degrees[turned], turned, hh[chosen])
    return _Checked(
        eyes=pool[pp[chosen]],
        matched=matched[chosen].astype(np.int64),
        against=against[chosen].astype(np.int64),
        fit=rank[chosen],
        heading=heading,
        bin=hh[chosen] // FINE_STEP,
        ok=okp[:, chosen].T,
        no=nop[:, chosen].T,
        clue_fit=fitp[:, chosen].T,
        off_m=offp[:, chosen].T,
    )


# -- what a place shows, in words ---------------------------------------------------------


def _origin(stack: g.MapStack, kind: str, x: float, y: float) -> str:
    layer = stack.origin.get(kind)
    if layer is None:
        return ""
    col, row = stack.grid.cell(np.array([x]), np.array([y]))
    c, r = int(math.floor(col[0])), int(math.floor(row[0]))
    if not (0 <= r < layer.shape[0] and 0 <= c < layer.shape[1]):
        return ""
    code = int(layer[r, c])
    return g.ORIGINS[code] if 0 < code < len(g.ORIGINS) else ""


def _off(a: np.ndarray | float, b: float) -> np.ndarray:
    return np.abs((np.asarray(a) - b + 180.0) % 360.0 - 180.0)


def _cells_near(stack: g.MapStack, kind: str, x: np.ndarray, y: np.ndarray,
                within: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """The map's cells holding `kind` within `within[i]` metres of any point (x[i], y[i]): their centres
    (metres) and how far each is from the nearest point."""
    layer = stack.presence.get(kind)
    if layer is None or not len(x):
        return None
    sg = stack.grid
    reach = float(within.max())
    c0, r0, c1, r1 = _cells_over(sg, float(x.min()) - reach, float(y.min()) - reach,
                                 float(x.max()) + reach, float(y.max()) + reach)
    rows, cols = np.nonzero(layer[r0:r1, c0:c1] > 0)
    if not len(rows):
        return None
    cx = sg.x0 + (cols + c0 + 0.5) * sg.res_m
    cy = sg.top - (rows + r0 + 0.5) * sg.res_m
    gap = np.full(len(cx), np.inf)
    for a in range(0, len(x)):
        d = np.hypot(cx - x[a], cy - y[a])
        gap = np.minimum(gap, np.where(d <= within[a], d, np.inf))
    keep = np.isfinite(gap)
    return (cx[keep], cy[keep], gap[keep]) if keep.any() else None


def _locate_drawn(read: _Read, stack: g.MapStack, ex: float, ey: float, heading: int) -> tuple[float, float] | None:
    """Where the thing a drawn clue found stands: under the eye for a line drawn under it, else the map's
    cell of its kind nearest the shape laid at the heading, within its give."""
    sketch = read.sketch
    assert sketch is not None
    if sketch.under is not None:
        near = _cells_near(stack, read.clue.kind, np.array([ex]), np.array([ey]), np.array([sketch.under]))
        if near is not None:
            pick = int(np.argmin(near[2]))
            return float(near[0][pick]), float(near[1][pick])
    if not sketch.points:
        return None
    pts = np.asarray(sketch.points, dtype=np.float64)
    world = g.to_world(pts, float(heading))
    metres = np.hypot(pts[:, 0], pts[:, 1])
    give = read.clue.give
    within = np.minimum([max(_gap(give, d), d * (give.distance - 1)) for d in metres], LOCATE_MAX_M)
    reach = LOCATE_FROM_M
    while True:
        near = _cells_near(stack, read.clue.kind, ex + world[:, 0], ey + world[:, 1], np.minimum(within, reach))
        if near is not None or reach >= float(within.max()):
            break
        reach *= 2
    if near is None:
        return None
    pick = int(np.argmin(near[2]))
    return float(near[0][pick]), float(near[1][pick])


def _locate(read: _Read, stack: g.MapStack, eye: int, ex: float, ey: float, heading: int,
            t: int) -> tuple[float, float] | None:
    """Where the thing a clue matched stands: the one nearest its clicked bearing, then nearest the eye; for
    a raster clue seen, in a bin that shows it first along the ray."""
    if read.sketch is not None:
        return _locate_drawn(read, stack, ex, ey, heading)
    aim = (heading + (read.start + read.end) / 2) % 360.0
    half = (read.end - read.start) / 2
    if read.things is not None and len(read.things.x):
        dx, dy = read.things.x - ex, read.things.y - ey
        dist = np.hypot(dx, dy)
        off = _off(g.azimuth(dx, dy), aim)
        keep = (dist >= read.near) & (dist <= read.far) & (off <= half + FINE_DEG)
        if not keep.any():
            return None
        idx = np.flatnonzero(keep)
        if read.outline:  # the best fit, then nearest the bearing, then nearest the eye
            pick = idx[np.lexsort((dist[idx], np.round(off[idx]), -read.things.fit[idx]))[0]]
        else:
            pick = idx[np.lexsort((dist[idx], np.round(off[idx])))[0]]
        return float(read.things.x[pick]), float(read.things.y[pick])
    cells = _wedge_cells(read, eye, ex, ey, t, shown=read.clue.seen, least=0.0)
    if cells is None:
        return None
    cx, cy, dist, az = cells
    assert read.entry is not None
    spread = np.degrees(np.arctan2(read.entry.plane.grid.res_m * 0.71, np.maximum(dist, 1e-6)))
    beyond = np.maximum(_off(az, aim) - half - spread, 0.0)
    pick = np.lexsort((dist, np.round(beyond)))[0]
    return _densest(stack, read.clue.kind, float(cx[pick]), float(cy[pick]), read.entry.plane.factor)


def _wedge_cells(read: _Read, eye: int, ex: float, ey: float, t: int, shown: bool,
                 least: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray] | None:
    """The read cells of a raster clue's wedge at heading bin `t` holding more than `least` of its kind within
    reach (in bins that show it first, when `shown`): their centres, distance and azimuth from the eye."""
    if read.entry is None:
        return None
    gd = read.entry.plane.grid
    raster = read.entry.raster
    col, row = gd.cell(np.array([ex]), np.array([ey]))
    reach = int(math.ceil(read.far / gd.res_m)) + 1
    c0, c1 = max(0, int(col[0]) - reach), min(gd.width, int(col[0]) + reach + 1)
    r0, r1 = max(0, int(row[0]) - reach), min(gd.height, int(row[0]) + reach + 1)
    if c1 <= c0 or r1 <= r0:
        return None
    rr, cc = np.mgrid[r0:r1, c0:c1]
    cx = gd.x0 + (cc + 0.5) * gd.res_m
    cy = gd.top - (rr + 0.5) * gd.res_m
    dx, dy = cx - ex, cy - ey
    dist = np.hypot(dx, dy)
    az = g.azimuth(dx, dy)
    # the bins the sweep read at this heading's bin
    first = (t + read.lo) * BIN_DEG
    width = (read.hi - read.lo + 1) * BIN_DEG
    # a read cell spans more than a bin near the eye on a coarse plane (a reach of any distance): its bearing
    # is held as loosely as the cell is wide, and the map's own cell picked inside it (`_densest`)
    spread = np.degrees(np.arctan2(gd.res_m * 0.71, np.maximum(dist, 1e-6)))
    within = ((az - first + spread) % 360.0) < width + 2 * spread
    if shown:
        shows = np.unpackbits(read.entry.open[:, eye])[:AZIMUTH_BINS].view(bool)
        near_bins = [((az + k * spread) // BIN_DEG).astype(np.int64) % AZIMUTH_BINS for k in (-1, 0, 1)]
        within &= shows[near_bins[0]] | shows[near_bins[1]] | shows[near_bins[2]]
    keep = (raster[r0:r1, c0:c1] > least) & within & (dist >= read.near - gd.res_m) & (dist <= read.far + gd.res_m)
    if not keep.any():
        return None
    return cx[keep], cy[keep], dist[keep], az[keep]


def _densest(stack: g.MapStack, kind: str, x: float, y: float, factor: int) -> tuple[float, float]:
    """The map's own cell holding the most of `kind` inside a read cell `factor` cells wide."""
    layer = stack.presence.get(kind)
    if layer is None or factor <= 1:
        return x, y
    sg = stack.grid
    col, row = sg.cell(np.array([x]), np.array([y]))
    half = factor / 2
    c0, c1 = max(0, int(col[0] - half)), min(sg.width, int(math.ceil(col[0] + half)))
    r0, r1 = max(0, int(row[0] - half)), min(sg.height, int(math.ceil(row[0] + half)))
    if c1 <= c0 or r1 <= r0:
        return x, y
    block = layer[r0:r1, c0:c1]
    r, c = np.unravel_index(int(np.argmax(block)), block.shape)
    return sg.x0 + (c0 + c + 0.5) * sg.res_m, sg.top - (r0 + r + 0.5) * sg.res_m


def _state(ok: bool, no: bool, verdict: int) -> str:
    if verdict > 0:
        return "checked"
    if verdict < 0 or no:
        return "against"
    return "found" if ok else "unknown"


def _in_front(read: _Read, eye: int, ex: float, ey: float, t: int) -> bool:
    """Whether a clicked raster clue's wedge holds its kind at heading bin `t`, a nearer one hiding it."""
    if read.entry is None or read.drawn or read.clue.side is not None:
        return False
    return _wedge_cells(read, eye, ex, ey, t, shown=False, least=RAY_HELD) is not None


def _report(read: _Read, stack: g.MapStack, eye: int, ex: float, ey: float, heading: int, t: int, ok: bool,
            no: bool, fit: float, off_m: float) -> dict[str, Any]:
    clue = read.clue
    stack = read.view or stack
    name = _named(clue)
    verdict = int(read.verdict[eye]) if read.verdict is not None else 0
    state = _state(ok, no, verdict)
    aim = (heading + (read.start + read.end) / 2) % 360.0
    where = _locate(read, stack, eye, ex, ey, heading, t)
    out: dict[str, Any] = {"id": clue.id, "ok": bool(ok), "state": state, "at": None, "distance_m": None,
                           "azimuth": int(round(aim)) % 360, "origin": "", "why": ""}
    if where is not None and (ok or not clue.seen):
        lat, lon = stack.grid.latlon(np.array(where[0]), np.array(where[1]))
        dist = math.hypot(where[0] - ex, where[1] - ey)
        az = float(g.azimuth(np.array(where[0] - ex), np.array(where[1] - ey)))
        out.update(at=[round(float(lat), 6), round(float(lon), 6)], distance_m=int(round(dist)),
                   azimuth=int(round(az)) % 360, origin=_origin(stack, clue.kind, *where))
    sketch = read.sketch
    if verdict:
        out["origin"] = CHECKED
        out["why"] = explain.checked(name, (verdict > 0) == clue.seen)
    elif not clue.seen:
        if out["at"] is None:
            out["why"] = explain.none_as_said(name)
        else:
            out["why"] = explain.against(name, out["distance_m"], out["azimuth"], thin=not no)
    elif not ok:
        if sketch is not None and sketch.under is not None and read.underfoot is not None \
                and not read.underfoot[eye]:
            why = explain.not_underfoot(name)
        elif read.joint is not None and not np.unpackbits(read.joint[:, eye])[t % AZIMUTH_BINS]:
            why = explain.no_junction(name)
        elif read.drawn and not read.exact:
            line = clue.shape is not None and clue.shape.kind == "line" and len(clue.shape.points) > 1
            shape = lines.line_shape(clue.shape.points) if line and clue.shape is not None else None
            why = explain.none_drawn(name, read.near, read.far, line=line,
                                     bends=len(shape.bends) if shape is not None else 0)
        elif no and _in_front(read, eye, ex, ey, t):
            why = explain.in_front(name)
        else:
            outlines = bool(getattr(stack, OUTLINE_KINDS[clue.kind])) if clue.kind in OUTLINE_KINDS else False
            why = explain.none_there(name, read.near, read.far, outline=read.outline or (
                clue.shape is not None and clue.shape.kind == "polygon"), outlines=outlines)
        out["why"] = why if no else explain.unknown(why)
    elif out["at"] is None:
        out["why"] = explain.found(name, (read.near + read.far) / 2, aim)
    elif sketch is not None and sketch.under is not None and out["distance_m"] <= sketch.under:
        out["why"] = explain.underfoot(name, _running(read, heading))
    elif read.line is not None and math.isfinite(off_m):
        out["why"] = explain.along(name, out["distance_m"], out["azimuth"], off_m, fit >= 0.5)
    else:
        out["why"] = explain.found(name, out["distance_m"], out["azimuth"], outline=read.outline)
    return out


def _running(read: _Read, heading: int) -> float:
    """The compass way a line drawn under the eye runs, from its first point to its last."""
    assert read.clue.shape is not None
    pts = np.asarray(read.clue.shape.points, dtype=np.float64).reshape(-1, 2)
    dx, dy = pts[-1] - pts[0]
    return (heading + math.degrees(math.atan2(dx, dy))) % 360.0


def _angles(reads: Sequence[_Read], reports: list[dict[str, Any]]) -> None:
    """Add to a point the angle between it and the point clicked before it, as the map has it."""
    points = [i for i, r in enumerate(reads) if r.point]
    for k, j in enumerate(points[1:], start=1):
        i = points[k - 1]
        a, b = reports[i], reports[j]
        if not (a["ok"] and b["ok"] and a["at"] and b["at"]) or "checked" in (a["state"], b["state"]):
            continue
        seen = float(_off(float(b["azimuth"]), float(a["azimuth"])))
        photo = float(_off((reads[j].start + reads[j].end) / 2, (reads[i].start + reads[i].end) / 2))
        slack = (reads[i].end - reads[i].start + reads[j].end - reads[j].start) / 2
        fits = abs(seen - photo) <= slack + FINE_DEG
        b["why"] = explain.angle(b["why"], _named(reads[i].clue), seen, photo, fits)


# -- the result ----------------------------------------------------------------------


def _levels(swept: _Swept) -> list[dict[str, int]]:
    """The places at each level, best first: the fewest clues against, then the most found. Levels with no
    place, or with nothing found, are left out."""
    some = swept.matched > 0
    values, counts = np.unique(swept.level[some], return_counts=True)
    return [{"against": AGAINST_MAX - int(v >> 5), "matched": int(v & 31), "places": int(c)}
            for v, c in zip(values[::-1], counts[::-1])]


def _heat(eyes: _Eyes, swept: _Swept) -> dict[str, Any]:
    shape = eyes.grid.shape
    matched = np.full(shape, 255, dtype=np.uint8)
    against = np.full(shape, 255, dtype=np.uint8)
    heading = np.full(shape, 255, dtype=np.uint8)
    matched.ravel()[eyes.flat] = swept.matched
    against.ravel()[eyes.flat] = swept.against
    heading.ravel()[eyes.flat] = np.where(swept.heading == NO_HEADING, 255, swept.heading // 2).astype(np.uint8)
    south, west, north, east = eyes.grid.bounds() if eyes.grid.width and eyes.grid.height else (0.0,) * 4
    return {
        "bounds": [south, west, north, east], "width": int(shape[1]), "height": int(shape[0]),
        "matched": base64.b64encode(matched.tobytes()).decode("ascii"),
        "against": base64.b64encode(against.tobytes()).decode("ascii"),
        "heading": base64.b64encode(heading.tobytes()).decode("ascii"),
    }


def _allowed(facing: Sequence[str] | None) -> tuple[np.ndarray, np.ndarray]:
    """The headings the facing words leave, by degree and by bin (a bin stays when any degree of it does)."""
    degrees = finder.heading_mask(finder.facing_sectors(facing))
    return degrees, degrees.reshape(AZIMUTH_BINS, -1).any(axis=1)


def _ranks_without(swept: _Swept, eyes: _Eyes, clue: int, spots: list[tuple[int, int]]) -> list[int]:
    """Each spot's rank among the places spread apart, were clue `clue` left out: one more than the places
    at its level or better without it (RANK_CAP at the most). Spots and places are given as `level`s."""
    assert swept.without is not None
    values = swept.without[clue]
    order = np.flatnonzero((values & 31) > 0)
    order = order[np.lexsort((-swept.strength[order], -values[order].astype(np.int64)))]
    kept = np.array(_spread(eyes.x, eyes.y, order, SPREAD_M, RANK_CAP + 1), dtype=np.int64)
    out = []
    for eye, value in spots:
        if not len(kept):
            out.append(1)
            continue
        far = np.hypot(eyes.x[kept] - eyes.x[eye], eyes.y[kept] - eyes.y[eye]) >= SPREAD_M
        out.append(min(RANK_CAP, 1 + int(((values[kept] >= value) & far).sum())))
    return out


def _loaded(stack: g.MapStack, kind: str) -> bool:
    """Whether the map data was read for `kind`. One not asked for is a blank layer the map trusts nowhere
    (data.py shares one zero array for it), with no points: a kind read and found absent is trusted somewhere."""
    points = stack.points.get(kind)
    if points is not None and len(points):
        return True
    return any(layer is not None and bool(np.any(layer)) for layer in (stack.known.get(kind), stack.presence.get(kind)))


def _unloaded_says(clue: g.Clue, views: Mapping[tuple[str, str], tag_views.View]) -> str:
    """Why a clue whose map was not loaded tells nothing: its tag's own line when it has one."""
    view = views.get((clue.tag, clue.kind)) if clue.tag is not None else None
    return view.unread if view is not None and view.unread else explain.unloaded(_named(clue))


def _in_order(clues: Sequence[g.Clue], reports: list[dict[str, Any]], unloaded: Sequence[g.Clue],
              heading: int, views: Mapping[tuple[str, str], tag_views.View]) -> list[dict[str, Any]]:
    """A spot's clue lines in the clues' own order (`reports` hold the scored ones in theirs), those whose
    kind was not loaded said so."""
    scored = iter(reports)
    out = []
    for clue in clues:
        if any(clue is left for left in unloaded):
            aim = heading + sum(clue.span()) / 2
            out.append({"id": clue.id, "ok": False, "state": "unknown", "at": None, "distance_m": None,
                        "azimuth": int(round(aim)) % 360, "origin": "", "why": _unloaded_says(clue, views)})
        else:
            out.append(next(scored))
    return out


def _settled(checks: Sequence[g.Check], eyes: _Eyes, reads: Sequence[_Read]) -> int:
    """Set each read's `verdict` from the analyst's checks: at the eyes within CHECK_M of a check, its clue
    is settled, the nearest check winning. Returns how many checks settled something."""
    ids = {read.clue.id: i for i, read in enumerate(reads)}
    win = eyes.grid
    if not eyes.count or not checks:
        return 0
    index = np.full(win.width * win.height, -1, dtype=np.int64)
    index[eyes.flat] = np.arange(eyes.count)
    reach = int(math.ceil(CHECK_M / win.res_m))
    nearest: dict[int, np.ndarray] = {}
    used = 0
    for check in checks:
        i = ids.get(check.clue)
        if i is None:
            continue
        x, y = win.xy(np.array(check.lat), np.array(check.lon))
        col, row = win.cell(x, y)
        c, r = int(math.floor(float(col))), int(math.floor(float(row)))
        dr, dc = np.mgrid[-reach:reach + 1, -reach:reach + 1]
        rr, cc = (r + dr).ravel(), (c + dc).ravel()
        inside = (rr >= 0) & (rr < win.height) & (cc >= 0) & (cc < win.width)
        found = index[(rr * win.width + cc)[inside]]
        found = found[found >= 0]
        gap = np.hypot(eyes.x[found] - float(x), eyes.y[found] - float(y))
        found, gap = found[gap <= CHECK_M], gap[gap <= CHECK_M]
        if not len(found):
            continue
        used += 1
        read = reads[i]
        if read.verdict is None:
            read.verdict = np.zeros(eyes.count, dtype=np.int8)
            nearest[i] = np.full(eyes.count, np.inf)
        closer = gap < nearest[i][found]
        read.verdict[found[closer]] = 1 if check.verdict == "yes" else -1
        nearest[i][found[closer]] = gap[closer]
    return used


def _worth(reads: Sequence[_Read]) -> list[dict[str, Any]]:
    """Each clue's share of the views it is found in, and what would tell more when it tells little: a line
    drawn bending, or meeting another, tells more than a straight one, and is told what is left."""
    out = []
    for r in reads:
        says = ""
        if r.share > COACH_SHARE:
            shape = r.clue.shape
            bent = r.drawn and shape is not None and shape.kind == "line" and len(shape.points) > 2 and bool(
                (found := lines.line_shape(shape.points)) and found.bends)
            says = explain.worth(_named(r.clue), r.share, bent=bent, joined=r.joint is not None)
        out.append({"id": r.clue.id, "share": round(r.share, 3), "says": says})
    return out


def score(stack: g.MapStack, area: Sequence[tuple[float, float]], clues: Sequence[g.Clue], *,
          facing: Sequence[str] | None = None, cache: Cache | None = None,
          checks: Sequence[g.Check] = (), tags: Mapping[tuple[str, str], tag_views.View] | None = None,
          ) -> dict[str, Any]:
    """Rank the places in `area` by how few `clues` the map holds against them, then how many it shows
    where the photo puts them.

    `area` is a polygon of (lat, lon) corners, `facing` Find's compass words (n, ne, ...) the camera may
    have faced, `cache` the readings kept for this map (`Cache`), `checks` the analyst's own looks at the
    imagery, `tags` what each tag a clue names reads, by tag and kind (`tags.view`). Returns the Result JSON
    of the plan.
    """
    started = time.monotonic()
    if len(area) < 3:
        raise ValueError("an area needs three corners at least")
    cache = cache if cache is not None else Cache()
    with cache.lock:
        cache.bind(stack)
        return _score(stack, area, clues, facing, checks, cache, started, tags or {})


def _score(stack: g.MapStack, area: Sequence[tuple[float, float]], clues: Sequence[g.Clue],
           facing: Sequence[str] | None, checks: Sequence[g.Check], cache: Cache, started: float,
           views: Mapping[tuple[str, str], tag_views.View]) -> dict[str, Any]:
    unknown = [clue.kind for clue in clues if clue.kind not in g.KINDS]
    if unknown:
        raise ValueError(f"unknown kind {unknown[0]!r}")
    untold = [clue.tag for clue in clues if clue.tag is not None and (clue.tag, clue.kind) not in views]
    if untold:
        raise ValueError(f"no map was read for the tag {untold[0]!r}")
    eyes = cache.get(("eyes", tuple((float(a), float(o)) for a, o in area)), lambda: _eyes(stack, area))
    degrees, allowed = _allowed(facing)

    def own(clue: g.Clue) -> tuple[g.MapStack, Cache]:
        """The stack a clue reads and the cache its readings are kept in: a tagged one's apart."""
        if clue.tag is None:
            return stack, cache
        view = views[(clue.tag, clue.kind)]
        return view.stack, cache.scoped((clue.tag, clue.kind, view.version))

    # a clue whose kind the map data was not loaded for can tell nothing: said so, and left out of the count
    def loads(clue: g.Clue) -> bool:
        version = views[(clue.tag, clue.kind)].version if clue.tag is not None else ""
        return bool(cache.get(("loaded", clue.kind, clue.tag, version), lambda: _loaded(own(clue)[0], clue.kind)))

    loaded = {(clue.kind, clue.tag): loads(clue) for clue in clues}
    scored = [clue for clue in clues if loaded[(clue.kind, clue.tag)]]
    unloaded = [clue for clue in clues if not loaded[(clue.kind, clue.tag)]]

    def read(clue: g.Clue, meets: Mapping[str, Sequence[Joint]]) -> _Read:
        where, kept = own(clue)
        found = _read(where, eyes, clue, kept, meets.get(clue.id, ()))
        if clue.tag is not None:
            found.view = where
            found.version = views[(clue.tag, clue.kind)].version
        return found

    # the clues read in this thread, their mirrors beside it (two threads, as the sweeps below), clue by clue
    # in step, so what both read off the map is made once and still in the cache; where drawn lines meet,
    # each with the junction (`_joints_of`), its mirror with the mirrored one
    meets, mirror_meets = _joints_of(scored), _joints_of([clue.mirrored() for clue in scored])
    with ThreadPoolExecutor(max_workers=1) as beside:
        mirror_reads = beside.submit(lambda: [read(clue.mirrored(), mirror_meets) for clue in scored])
        reads = [read(clue, meets) for clue in scored]
        mirrored = mirror_reads.result()
    n = len(reads)
    used = _settled(checks, eyes, reads)
    # the mirrored run sweeps beside the real one (two threads, as Find runs; it reads no cache). It knows
    # nothing of the analyst's checks, so it is set against the real run read without them too: what the
    # analyst saw on the imagery is not the landmarks telling places apart
    with ThreadPoolExecutor(max_workers=1) as beside:
        mirror_run = beside.submit(_sweep, mirrored, eyes.count, allowed, degrees, False)
        plain_run = beside.submit(_sweep, [replace(read, verdict=None) for read in reads], eyes.count, allowed,
                                  degrees, False) if used else None
        swept = _sweep(reads, eyes.count, allowed, degrees, holds=True)
        checked = _checked(reads, eyes, swept, allowed, degrees, stack, cache) if n else None
        mirror_swept = mirror_run.result()
        plain = plain_run.result() if plain_run is not None else swept

    spots: list[dict[str, Any]] = []
    all_but_one: list[dict[str, Any]] = []
    if checked is not None:
        rank = _order(checked, swept)
        x, y = eyes.x[checked.eyes], eyes.y[checked.eyes]
        best = _spread(x, y, rank[checked.matched[rank] > 0], SPREAD_M, SPOTS_MAX)
        holds = [
            _ranks_without(swept, eyes, c, [
                (int(checked.eyes[i]), int(level(int(checked.matched[i]) - int(checked.ok[i, c]),
                                                 int(checked.against[i]) - int(checked.no[i, c]))))
                for i in best
            ])
            for c in range(n)
        ]
        for k, i in enumerate(best):
            eye = int(checked.eyes[i])
            ex, ey = float(eyes.x[eye]), float(eyes.y[eye])
            heading = int(checked.heading[i])
            reports = [
                _report(read, stack, eye, ex, ey, heading, int(checked.bin[i]), bool(checked.ok[i, c]),
                        bool(checked.no[i, c]), float(checked.clue_fit[i, c]), float(checked.off_m[i, c]))
                for c, read in enumerate(reads)
            ]
            _angles(reads, reports)
            reports = _in_order(clues, reports, unloaded, heading, views)
            spots.append({
                "lat": round(float(eyes.lat[eye]), 6), "lon": round(float(eyes.lon[eye]), 6),
                "heading": heading, "matched": int(checked.matched[i]), "against": int(checked.against[i]),
                "of": n, "clues": reports,
                "holds": [{"id": reads[c].clue.id, "rank_without": holds[c][k]} for c in range(n)],
            })
        if n >= 2:
            near_all = rank[checked.matched[rank] == n - 1]
            for i in _spread(x, y, near_all, SPREAD_M, SPOTS_MAX):
                eye = int(checked.eyes[i])
                missing = int(np.flatnonzero(~checked.ok[i])[0])
                all_but_one.append({
                    "lat": round(float(eyes.lat[eye]), 6), "lon": round(float(eyes.lon[eye]), 6),
                    "heading": int(checked.heading[i]), "missing": reads[missing].clue.id,
                    "state": "against" if checked.no[i, missing] else "unknown",
                })

    levels = _levels(swept)
    mirror_levels = _levels(mirror_swept)
    says = ""
    plain_levels = _levels(plain) if plain is not swept else levels
    if plain_levels:
        top = plain_levels[0]
        line = level(top["matched"], top["against"])
        mirror_places = int(((mirror_swept.level >= line) & (mirror_swept.matched > 0)).sum())
        says = explain.mirror(n, top["matched"], top["places"], mirror_places)
    return {
        "of": n,
        "heat": _heat(eyes, swept),
        "levels": levels,
        "spots": spots,
        "all_but_one": all_but_one,
        "mirror": {"levels": mirror_levels, "says": says},
        "thin": [],  # the API fills it from the map's coverage (coverage.thin_lines)
        "ruled_out": [{"id": r.clue.id, "places": int(swept.ruled[i])} for i, r in enumerate(reads) if r.rules],
        "weak": [{"id": r.clue.id, "share": round(r.share, 2), "says": explain.weak(_named(r.clue), r.share)}
                 for r in reads if r.share > WEAK_SHARE],
        "worth": _worth(reads),
        "unloaded": [{"id": clue.id, "says": _unloaded_says(clue, views)} for clue in unloaded],
        "checks_used": used,
        "credits": list(stack.credits),
        "missing": list(stack.missing),
        "took_s": round(time.monotonic() - started, 2),
    }
