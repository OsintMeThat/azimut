"""The Landmarks search: where in an area a camera could stand, and which way it faced, from the things a
photo shows.

**Eyes.** The places tried are cells over the area, `EYES_TARGET` of them at most and never finer than
`EYE_RES_MIN_M` (or the map's own cells): every 25 m up to an area of 10 by 10 km, every 50 m from there to
20 by 20 km, the spacing rounded up to whole map cells so no area gets more. A cell is tried when its centre
lies inside the area's polygon.

**Coarse, then fine.** Those eyes only rule places out (`_coarse`): a drawn clue is read from them with its
sideways give widened by half the cell's diagonal, the way a near drawn line runs and the grain under the eye
left out, so a camera standing anywhere in a cell is never held against by a thing drawn 20 m from it. The
cells they keep, best first, are read again on eyes `FINE_EYE_M` apart at most (`_fine`), every clue as
drawn, and the levels, the heat and the places given are those fine eyes' where they were read. Cells tied
at a level the budget cuts short are taken by how well the drawing fits them (`_coarse_fit`).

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

**The best places** are checked closer, among the fine eyes: up to `POOL_PER_LEVEL` places a level from the
top, two levels at least, one per block two coarse cells wide, then every fine eye within half a coarse cell
of the best `POLISH_PLACES` of them, so a place is judged at its best eye. Each is read at every degree; its
best few headings (those its drawn shapes fit best) are then read ray by ray, a raster clue holding where the
first thing of its kind along a ray within its slack stands within reach. How well each clue fits orders
places that match as many clues, every clue alike: the points' and outlines' offsets from their bearings,
less the turn the points share; a drawn line laid on the map's lines (`shapes`) a degree or two either side;
the share of a drawn shape's samples holding; a drawn junction's distance to the map's; a point or outline
within the distance said counts a little more (`IN_BAND`). The heat and its levels are the sweeps' own
counts; a spot's count, read ray by ray, can fall under its cell's. When the best level holds more places
than are given, the result says how many (`tied`).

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
import hashlib
import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable, Hashable, Iterator, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, fields, is_dataclass, replace
from typing import Any

import cv2
import numpy as np

from .. import finder
from ..buildings import osm as osm_buildings
from . import explain, lines, mlroads, shapes
from . import grid as g
from . import tags as tag_views

# Azimuth bins a full turn is read in; headings are tried at their centres.
AZIMUTH_BINS = 72
BIN_DEG = 360.0 / AZIMUTH_BINS
# How many eyes an area gets at most, and their finest spacing (metres).
EYES_TARGET = 160_000
EYE_RES_MIN_M = 25.0
# The coarse pass only rules places out (`_coarse`); the cells it keeps, best first, are read again on eyes
# FINE_EYE_M apart at most (half the map's cell), FINE_EYES_MAX of them over a search (each read through every
# lens and height tried), in FINE_ROUNDS rounds at most: a round adds the cells whose coarse level could still
# reach the best fine one. A fine eye takes
# its coarse eye's reading of a ring or a reach starting farther than its offset turns a bin
# (`_inherits`), and reads the nearer ones itself, cell by cell (`_filtered`).
FINE_EYE_M = 18.75
# With lenses or heights tried, each checks this many places a level at least, POOL_PER_LEVEL among them.
POOL_FIT_MOST = 200
FINE_EYES_MAX = 40_000
FINE_ROUNDS = 3
# A fine eye takes its coarse eye's reading of what stands far enough that its offset turns it this many bins
# at most: a drawn sample's sector is the give's angle wide each way, wider than a bin.
INHERIT_BINS = 1.5
# A clicked thing is read from a coarse eye as standing this far at the nearest when its bearing is widened for
# the cell (`_read`).
CLICK_NEAR_M = 150.0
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
# The places checked closer lay a drawn line this many degrees either side of the heading tried.
LINE_TURN = 2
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
# A drawn bend turning this many degrees or more needs a bend of the map's where it is drawn, its two arms
# each within BEND_SLACK of the drawn ones: its angle and its sense held whatever the give.
CORNER_MIN = 25.0
BEND_SLACK = 15.0
# The map's bends are told on a ring this wide: a zigzag's corners stand closer than its junctions do.
CORNER_RING_M = 60.0
# A drawn bend's arms are read this far back and on from where it turns, a quarter of the line at most; a
# line holds BENDS_MOST of them at most, the sharpest.
BEND_ARM_M = 60.0
BENDS_MOST = 3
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
    if isinstance(obj, _Cells):
        return obj.nbytes + 64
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

    def resized(self, key: Hashable) -> None:
        """Measure again a reading kept that grows in place (`_Cells`), dropping the oldest past the budget."""
        with self._guard:
            found = self._items.get(key)
            if found is None:
                return
            self._items.move_to_end(key)
            size = _size(found[0])
            self._items[key] = (found[0], size)
            self._bytes += size - found[1]
            while self._bytes > self.budget and len(self._items) > 1:
                _, (_, dropped) = self._items.popitem(last=False)
                self._bytes -= dropped

    def scoped(self, scope: Hashable) -> Cache:
        """This cache as a tagged clue reads it: its keys kept apart from the kinds' own, the budget shared."""
        return _Scoped(self, scope)


class _Scoped(Cache):
    """A cache's readings for one tag (`Cache.scoped`); it keeps nothing of its own."""

    def __init__(self, inner: Cache, scope: Hashable) -> None:  # the inner cache holds everything
        self._inner, self._scope = inner, scope

    def get(self, key: Hashable, make: Callable[[], Any]) -> Any:
        return self._inner.get(("tag", self._scope, key), make)

    def resized(self, key: Hashable) -> None:
        self._inner.resized(("tag", self._scope, key))


class _Layered(Cache):
    """A cache as one score's fine eyes read it: what they read themselves (a key naming `ident`, their eyes'
    key) kept for this score alone, everything else (their coarse eyes' readings, the map's) in `inner`. The
    fine eyes change with every edit: kept, their readings would push the coarse pass's out."""

    def __init__(self, inner: Cache, ident: Hashable) -> None:  # the inner cache holds the rest
        self._inner, self._ident = inner, ident
        self._own: dict[Hashable, Any] = {}

    def get(self, key: Hashable, make: Callable[[], Any]) -> Any:
        if not _names(key, self._ident):
            return self._inner.get(key, make)
        if key not in self._own:
            self._own[key] = make()
        return self._own[key]

    def resized(self, key: Hashable) -> None:
        if not _names(key, self._ident):
            self._inner.resized(key)


def _names(key: Hashable, ident: Hashable) -> bool:
    """Whether a cache key holds `ident`, as itself or one level down (a tag's scope wraps the key)."""
    if not isinstance(key, tuple):
        return False
    return any(part == ident or (isinstance(part, tuple) and ident in part) for part in key)


# -- where the eyes stand ---------------------------------------------------------


@dataclass
class _Eyes:
    """The cells tried over the area: a window of the map's grid, coarser, the cells of it inside the area
    (`flat`, row by row) and where each stands (metres, degrees).

    The coarse eyes cover the whole area and only rule places out: a drawn clue is read from them with its
    sideways give widened by `slack` metres (half the cell's diagonal), so a camera standing anywhere in the
    cell is never held against. The fine eyes (`_fine_eyes`) stand inside the cells the coarse pass kept,
    `parent` the coarse eyes and `up` the coarse eye each one stands in; they read every clue as drawn."""

    key: Hashable
    grid: g.Grid
    flat: np.ndarray
    x: np.ndarray
    y: np.ndarray
    lat: np.ndarray
    lon: np.ndarray
    slack: float = 0.0
    parent: _Eyes | None = None
    up: np.ndarray | None = None
    #: Coarse eyes reading shapes the search lays through several lenses and heights: a drawn clue holds
    #: where any of its samples does (its parts and bends move apart from one laying to the next).
    any_part: bool = False

    @property
    def count(self) -> int:
        return len(self.flat)

    @property
    def half(self) -> float:
        """Half a cell's diagonal: the farthest a camera in a cell stands from its eye."""
        return self.grid.res_m * math.sqrt(2) / 2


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


def _coarse(eyes: _Eyes, stack: g.MapStack, any_part: bool = False) -> _Eyes:
    """The eyes as the coarse pass reads them: every clue widened to hold what a camera anywhere in the eye's
    cell would see, half its diagonal off, and half the map cell's past `EYE_RES_MIN_M` (a coarser map lays
    a thing anywhere in its cell): a thing's bearing turned by asin(slack / its distance), thing by thing for
    points (`_sight`), cell by cell for junctions (`_sector`), sample by sample for a drawing (`_sketch_of`);
    a clicked raster kind as said, the fine eyes taking their coarse eye's wedges. `any_part` when lenses and
    heights are tried."""
    blur = stack.grid.res_m * math.sqrt(2) / 2 if stack.grid.res_m > EYE_RES_MIN_M else 0.0
    return replace(eyes, key=("coarse", eyes.key), slack=round(eyes.half + blur, 1), any_part=any_part)


def _coarse_reach(side: float, near: float, far: float, slack: float) -> tuple[float, float, float]:
    """What a thing seen `side` degrees either way of its bearing, `near` to `far` metres off, is from an eye
    `slack` metres from the camera: its bearing turned by asin(slack / distance) at the most (all round when
    it may stand within `slack`), its distance `slack` nearer or farther. Read so, the coarse pass holds
    every place a camera in the cell would."""
    if slack <= 0:
        return side, near, far
    turn = 180.0 if near <= slack else math.degrees(math.asin(slack / near))
    return side + turn, max(0.0, near - slack), far + slack


def _split(coarse: _Eyes) -> int:
    """How many fine eyes a coarse cell's side holds: `FINE_EYE_M` apart at most, an odd count so its own
    eye is one of them (a place is never read worse than the coarse eye read it as drawn)."""
    k = max(1, math.ceil(coarse.grid.res_m / FINE_EYE_M - 1e-9))
    return k if k % 2 else k + 1


def _fine_eyes(coarse: _Eyes, cells: np.ndarray, corners: Sequence[tuple[float, float]]) -> _Eyes:
    """Eyes `FINE_EYE_M` apart at most inside the coarse eyes `cells` (indices into `coarse`), those inside
    the area's polygon: the places the coarse pass kept, read again as drawn."""
    k = _split(coarse)
    win = coarse.grid
    fine = g.Grid(win.lat0, win.lon0, win.res_m / k, win.x0, win.y0, win.width * k, win.height * k)
    rows, cols = np.divmod(coarse.flat[cells], win.width)
    dr, dc = np.divmod(np.arange(k * k), k)
    fr = (rows[:, None] * k + dr[None, :]).ravel()
    fc = (cols[:, None] * k + dc[None, :]).ravel()
    up = np.repeat(cells, k * k)
    x = fine.x0 + (fc + 0.5) * fine.res_m
    y = fine.top - (fr + 0.5) * fine.res_m
    lat, lon = fine.latlon(x, y)
    inside = np.ones(len(x), dtype=bool)
    if k > 1 and len(x):
        inside = finder.inside([(float(a), float(o)) for a, o in corners], lat, lon)
    order = np.argsort(fr[inside] * fine.width + fc[inside], kind="stable")
    flat = (fr[inside] * fine.width + fc[inside])[order]
    pick = np.flatnonzero(inside)[order]
    digest = hashlib.blake2b(np.ascontiguousarray(cells, dtype=np.int64).tobytes(), digest_size=12).hexdigest()
    return _Eyes(("fine", coarse.key, k, digest), fine, flat, x[pick], y[pick], lat[pick], lon[pick],
                 parent=coarse, up=up[pick])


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


def reach_of(clues: Sequence[g.Clue], scale: float = 1.0) -> float:
    """The farthest any of `clues` is looked for from the eye, metres (`REACH_MAX_M` at most): what the map
    must hold past the area. A clicked clue reaches its band with its slack; a drawn one its farthest point
    loosened by its give (`scale` times farther when the search tries the eye higher or the lens longer),
    plus the ring a junction is told by. The data reads this one rule, so loading and scoring never drift."""
    far = 0.0
    for clue in clues:
        if _drawn(clue):
            assert clue.shape is not None
            metres = scale * max(math.hypot(x, y) for x, y in clue.shape.points)
            reach = max(metres * clue.give.distance, metres + clue.give.metres) + JUNCTION_RING_M
        else:
            reach = clue.reach()[1]
        far = max(far, reach)
    return min(far, g.REACH_MAX_M)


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
    """The maps cv2.remap reads a plane's raster with at every eye (`_maps`)."""
    return _maps(plane.grid, eyes)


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
    return np.minimum(_filtered(raster, kern, plane.grid, eyes), HOLD_MAX).astype(np.float16)


#: Patches gathered at once when a raster is read cell by cell, in floats.
PATCH_FLOATS = 4_000_000


def _filtered(raster: np.ndarray, kerns: np.ndarray, grid: g.Grid, eyes: _Eyes, nearest: bool = False) -> np.ndarray:
    """(B, eyes) float32: `raster` (on `grid`'s cells) correlated with each kernel of `kerns` (B, K, K, K odd)
    as cv2.filter2D does, nothing past its edge, read at every eye as cv2.remap does (bilinear, or the
    nearest cell). The coarse eyes cover the raster: it is filtered whole. Fine eyes stand on a few cells
    of it: only the cells under them are worked out, from the patches round them."""
    count, depth, size = eyes.count, kerns.shape[0], kerns.shape[-1]
    out = np.zeros((depth, count), dtype=np.float32)
    if not count or not raster.size:
        return out
    used, where, weights = _corners(grid, eyes, raster.shape, nearest)
    valid = used >= 0
    if eyes.parent is None or int(valid.sum()) * size * size >= raster.size * min(size * size, 64):
        maps = _maps(grid, eyes)
        for j in range(depth):
            conv = cv2.filter2D(raster, cv2.CV_32F, kerns[j], borderType=cv2.BORDER_CONSTANT)
            at = cv2.remap(conv, *maps, cv2.INTER_NEAREST if nearest else cv2.INTER_LINEAR,
                           borderMode=cv2.BORDER_CONSTANT)
            out[j] = at.ravel()[:count]
        return out
    flat_kern = np.ascontiguousarray(kerns.reshape(depth, size * size).T, dtype=np.float32)
    values = np.zeros((len(used), depth), dtype=np.float32)
    for part, patch in _patches(raster, used, size):
        values[part] = patch @ flat_kern
    return np.einsum("ec,ecb->be", weights, values[where]).astype(np.float32)


def _corners(grid: g.Grid, eyes: _Eyes, shape: tuple[int, int], nearest: bool = False,
             ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The cells cv2.remap reads at every eye (flat, -1 off the raster), each once (`used`), which of them
    each eye reads (`where`, eyes × corners) and how much (`weights`): in 32nds of a cell, the four cells
    round it weighed by the rest, or the nearest one."""
    height, width = shape
    mx = ((eyes.x - grid.x0) / grid.res_m - 0.5).astype(np.float32)
    my = ((grid.top - eyes.y) / grid.res_m - 0.5).astype(np.float32)
    if nearest:
        cols, rows = np.rint(mx).astype(np.int64)[:, None], np.rint(my).astype(np.int64)[:, None]
        weights = np.ones((eyes.count, 1), dtype=np.float32)
    else:
        fx, fy = np.rint(mx * 32).astype(np.int64), np.rint(my * 32).astype(np.int64)
        x0, y0 = fx >> 5, fy >> 5
        ax, ay = (fx & 31).astype(np.float32) / 32, (fy & 31).astype(np.float32) / 32
        cols = np.stack([x0, x0 + 1, x0, x0 + 1], axis=1)
        rows = np.stack([y0, y0, y0 + 1, y0 + 1], axis=1)
        weights = np.stack([(1 - ax) * (1 - ay), ax * (1 - ay), (1 - ax) * ay, ax * ay], axis=1)
    inside = (cols >= 0) & (cols < width) & (rows >= 0) & (rows < height)
    used, where = np.unique(np.where(inside, rows * width + cols, -1), return_inverse=True)
    return used, where.reshape(cols.shape), weights


def _patches(raster: np.ndarray, used: np.ndarray, size: int, dtype: Any = np.float32,
             ) -> Iterator[tuple[np.ndarray, np.ndarray]]:
    """The `size`-wide patches of `raster` round the cells `used` (flat; -1 skipped), a few thousand at a
    time: (where in `used`, patches flattened), nothing past the raster's edge."""
    half = size // 2
    windows = np.lib.stride_tricks.sliding_window_view(np.pad(np.asarray(raster, dtype=dtype), half), (size, size))
    at = np.flatnonzero(used >= 0)
    step = max(1, PATCH_FLOATS // (size * size))
    for a in range(0, len(at), step):
        part = at[a:a + step]
        r, c = np.divmod(used[part], raster.shape[1])
        yield part, windows[r, c].reshape(len(part), size * size)


def _maps(grid: g.Grid, eyes: _Eyes) -> tuple[np.ndarray, np.ndarray]:
    """The maps cv2.remap reads a raster on `grid`'s cells with at every eye, in rows of REMAP_ROW (it takes
    no side over 32767): the first `eyes.count` values read back in order."""
    rows = max(1, -(-eyes.count // REMAP_ROW))
    mx = np.full(rows * REMAP_ROW, -1.0, dtype=np.float32)
    my = np.full(rows * REMAP_ROW, -1.0, dtype=np.float32)
    mx[:eyes.count] = (eyes.x - grid.x0) / grid.res_m - 0.5
    my[:eyes.count] = (grid.top - eyes.y) / grid.res_m - 0.5
    return mx.reshape(rows, REMAP_ROW), my.reshape(rows, REMAP_ROW)


def _as_mapped(stack: g.MapStack, kind: str) -> np.ndarray:
    """A kind's layer as the map drew it, without the roads seen from space (`mlroads.py`): what may count
    against a place, a nearer one in front or one said none that way. A detected road only ever finds."""
    mapped = getattr(stack, "mapped", {}).get(kind)
    return stack.presence[kind] if mapped is None else mapped


def _entry(stack: g.MapStack, eyes: _Eyes, kind: str, near: float, far: float, mapped: bool = False) -> _Entry:
    scale = stack.grid.res_m**2 / THRESHOLDS[kind]
    plane = _plane(stack, eyes, far)
    raster = _pooled(stack, _as_mapped(stack, kind) if mapped else stack.presence[kind], plane) * scale
    with ThreadPoolExecutor(max_workers=1) as beside:
        before = None
        if near > FRONT_FROM_M:
            # the first thing along the ray: a bin with the kind nearer than the reach (past the ground under
            # the camera, as the rays read it) shows that one instead; a road only a detector saw hides none
            front = _plane(stack, eyes, near)
            before = beside.submit(_binned, _pooled(stack, _as_mapped(stack, kind), front) * scale, front, eyes,
                                   FRONT_FROM_M, near)
        holds = _binned(raster, plane, eyes, near, far)
        shows = holds >= OPEN_SHARE
        if before is not None:
            shows &= before.result() < 1.0
    return _Entry(holds, np.packbits(shows, axis=0), raster, plane)


def _wedges(stack: g.MapStack, eyes: _Eyes, kind: str, near: float, far: float,
            cache: Cache, mapped: bool = False) -> tuple[_Entry, Callable[[], np.ndarray]]:
    """A raster kind read over a reach, as the cache keeps it: the entry without its `holds`, and how to get
    them (kept apart, read again from the entry's raster if the cache let them go). `mapped` reads the kind
    as the map drew it, without the roads seen from space (`_as_mapped`), for a clue said none that way."""
    mapped = mapped and kind in getattr(stack, "mapped", {})
    key: tuple[Any, ...] = (eyes.key, kind, near, far, *(("mapped",) if mapped else ()))
    made: dict[str, np.ndarray] = {}

    def make() -> _Entry:
        entry = _entry(stack, eyes, kind, near, far, mapped)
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
    layer = _as_mapped(stack, read.clue.kind)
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


def _mark(occ: np.ndarray, rows: np.ndarray, at: np.ndarray, steps: np.ndarray) -> None:
    """Set degrees `at` of `rows` in `occ` (rows, FINE_BINS), each `steps` either way round the turn."""
    whole = 2 * steps + 1 >= FINE_BINS
    occ[rows[whole]] = True
    rows, at, steps = rows[~whole], at[~whole], steps[~whole]
    occ[rows, at] = True
    for step in range(1, int(steps.max(initial=0)) + 1):
        far = steps >= step
        rows, at, steps = rows[far], at[far], steps[far]
        occ[rows, (at + step) % FINE_BINS] = True
        occ[rows, (at - step) % FINE_BINS] = True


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
    return _filtered(raster, disc[None], plane.grid, eyes)[0] >= 1.0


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


def _sight(things: _Things, eyes: _Eyes, near: float, far: float, said: tuple[float, float],
           slack: float = 0.0) -> _Sight:
    """Which degrees from each eye hold a thing within reach. With `slack`, read from a coarse eye: each thing
    on every degree a camera `slack` metres off the eye could see it at, asin(slack / its distance) either
    way (all round within `slack`)."""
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
        steps = np.zeros(len(ii), dtype=np.int64)
        if slack > 0:
            d = np.sqrt(d2[ii, jj])
            turn = np.where(d > slack, np.degrees(np.arcsin(np.minimum(1.0, slack / np.maximum(d, 1e-9)))), 180.0)
            steps = np.ceil(turn / FINE_DEG).astype(np.int64)
        rows = len(ex)
        occ[:rows] = False
        _mark(occ, ii, b, steps)
        seen[a:a + rows] = np.packbits(occ[:rows], axis=1)
        within = (d2[ii, jj] >= said[0] ** 2) & (d2[ii, jj] <= said[1] ** 2)
        occ[:rows] = False
        _mark(occ, ii[within], b[within], steps[within])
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
    #: Where a drawn line meets another: whether the map has that junction at each eye and heading (bits),
    #: and the junctions it holds (`_junctions`).
    joint: np.ndarray | None = None
    joints: tuple[Joint, ...] = ()
    #: A raster clue's wedges (`_Entry.holds`), set only while its says are read.
    holds: np.ndarray | None = None
    share: float = 1.0
    weight: float = 0.0
    bits: np.ndarray | None = None
    #: The analyst's checks at each eye (1 yes, -1 no, 0 none), set per score, never kept.
    verdict: np.ndarray | None = None
    #: Read from the coarse eyes: only what no camera in the cell could see otherwise holds against it.
    loose: bool = False
    #: Read by fine eyes off a window of the map: the area's own map and cache, their coarse eyes' readings.
    coarse: tuple[g.MapStack, Cache] | None = None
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


def _sketch_of(clue: g.Clue, eye_res: float, slack: float = 0.0,
               any_part: bool = False) -> tuple[_Sketch, float, float]:
    """A drawn raster clue's samples, and the nearest and farthest it is looked for (metres). Read from the
    coarse eyes, each sample's sector is widened to hold it from a camera `slack` metres off the eye
    (`_coarse_reach`), and read any way (the way against the ray turns with the eye); `any_part` holds it
    where any sample holds (the lens and height tried lay its parts apart)."""
    pts, way, part = _sample_points(clue)
    give = clue.give
    under = runs = None
    if clue.on_eye and clue.shape is not None and clue.shape.kind == "line":
        under = ON_EYE_M + give.metres + (slack if slack > 0 else eye_res * math.sqrt(2) / 2)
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
    if slack > 0:
        turn = np.where(nears > slack, np.degrees(np.arcsin(np.minimum(1.0, slack / np.maximum(nears, 1e-6)))), 180.0)
        side, nears, fars = side + turn, np.maximum(0.0, nears - slack), np.minimum(fars + slack, g.REACH_MAX_M)
        if any_part:
            part = np.zeros_like(part)
    lo = np.floor((bearing - side) / BIN_DEG).astype(np.int64)
    hi = np.ceil((bearing + side) / BIN_DEG).astype(np.int64)
    round_ = hi - lo + 1 >= AZIMUTH_BINS
    lo[round_], hi[round_] = 0, AZIMUTH_BINS - 1
    # the ground under the camera (the first ring) has every way in it: read only for a thing drawn on it
    first = _rings_of(nears, up=False)
    first = np.where(d - slack < RING_EDGES[1], first, np.maximum(1, first))
    # the way a drawn line runs, against the ray to it: the same whichever way the camera turned
    against_ray = np.mod(way - bearing, 180.0)
    ways_from = RING_EDGES[1] if slack <= 0 else math.inf
    steps = np.where(np.isfinite(against_ray) & (d >= ways_from),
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
    need = (1,) * len(counts) if any_part else tuple(max(1, math.ceil(SKETCH_MOST * int(n))) for n in counts)
    points = tuple((float(x), float(y)) for x, y in pts[keep])
    near = _ladder(float(nears[keep].min()), up=False) if len(keep) else 0.0
    far = _ladder(float(fars[keep].max()), up=True) if len(keep) else _ladder(under or REACH_BASE_M, up=True)
    sketch = _Sketch(samples, points, need, under, runs, give.angle + GRAIN_SLACK)
    return sketch, near, min(far, g.REACH_MAX_M * REACH_STEP)


#: A junction drawn on the plan: where (x, y, metres in the eye's frame) and the bearings its arms leave it in.
Joint = tuple[float, float, tuple[float, ...]]


def _joints_of(clues: Sequence[g.Clue]) -> dict[str, tuple[Joint, ...]]:
    """Where drawn lines of one kind meet (`lines.find_junctions`), for each line the junctions it holds."""
    return _junctions(clues)[0]


def _junctions(clues: Sequence[g.Clue]) -> tuple[dict[str, tuple[Joint, ...]], frozenset[str]]:
    """Where drawn lines of one kind meet (`lines.find_junctions`): the junctions each line holds, and the
    lines met by another. A junction is one fact the drawing says, so one line holds it, the shortest of those
    meeting there (a side road meeting the main one): a map without it counts once against the drawing, not
    once for every line in it."""
    out: dict[str, list[Joint]] = {}
    met: set[str] = set()
    drawn_lines = [c for c in clues if _drawn(c) and c.seen and c.shape is not None and c.shape.kind == "line"
                   and len(c.shape.points) >= 2]
    for kind, tag in {(c.kind, c.tag) for c in drawn_lines}:
        same = [c for c in drawn_lines if c.kind == kind and c.tag == tag]
        if len(same) < 2:
            continue
        meets = [m for m in lines.find_junctions([c.shape.points for c in same if c.shape is not None])
                 if m.kind != "end"]  # two lines joined end to end are one line bending, read as such
        meets.sort(key=lambda m: (-m.angle, math.hypot(*m.at)))
        length = [sum(math.dist(p, q) for p, q in zip(c.shape.points, c.shape.points[1:])) if c.shape else 0.0
                  for c in same]
        for meet in meets:
            met.update(same[index].id for index in meet.lines)
            holder = min(meet.lines, key=lambda i: (length[i], -i))
            kept = out.setdefault(same[holder].id, [])
            if len(kept) >= JOINTS_MOST or any(math.dist(meet.at, j[:2]) < JOINTS_APART_M for j in kept):
                continue
            kept.append((round(meet.at[0], 1), round(meet.at[1], 1), tuple(round(a, 1) for a in meet.arms)))
    # and each bend of a line, sharp enough to say a corner: a junction of two arms, held to their angle
    for clue in drawn_lines:
        if clue.kind not in LINE_KINDS or clue.shape is None:
            continue
        kept = out.setdefault(clue.id, [])
        for bend in _bends(clue.shape.points):
            if len(kept) < JOINTS_MOST + BENDS_MOST and not any(math.dist(bend[:2], j[:2]) < JOINTS_APART_M
                                                                for j in kept):
                kept.append(bend)
    return {ident: tuple(joints) for ident, joints in out.items() if joints}, frozenset(met)


def _bends(points: Sequence[tuple[float, float]]) -> list[Joint]:
    """The bends of a drawn line turning CORNER_MIN or more, as junctions of two arms: where it turns, and
    the bearings it leaves that point in, back the way it came and on the way it goes (`lines.line_shape`),
    the sharpest first, BENDS_MOST at most."""
    shape = lines.line_shape(points)
    if shape is None:
        return []
    line = lines.clean_points(points)
    out: list[Joint] = []
    along = [0.0]
    for a, b in zip(line, line[1:]):
        along.append(along[-1] + math.dist(a, b))
    for bend in sorted(shape.bends, key=lambda b: -abs(b.angle)):
        if abs(bend.angle) < CORNER_MIN:
            continue
        reach = max(min(shape.length / 4, BEND_ARM_M), 1.0)
        back = lines.point_along(line, along, bend.start - reach)
        ahead = lines.point_along(line, along, bend.stop + reach)
        at = bend.point
        arms = (round(lines.heading(at, back), 1), round(lines.heading(at, ahead), 1))
        out.append((round(at[0], 1), round(at[1], 1), arms))
        if len(out) == BENDS_MOST:
            break
    return out


@dataclass
class _Crossings:
    """The map's junctions of one kind: where (metres) and the bearings their arms leave in, padded with NaN."""

    x: np.ndarray
    y: np.ndarray
    arms: np.ndarray
    #: How far off the crossing itself one may stand: a ring's width for those told on cells, a few metres
    #: for those where centrelines meet.
    blur: float = JUNCTION_RING_M


def _crossings(stack: g.MapStack, kind: str, corners: bool = False) -> _Crossings:
    """The map's junctions of `kind`: cells of it whose ring JUNCTION_RING_M round is crossed by three runs
    of it or more, each joined to the cell along the way it leaves (a straight road or a bend crosses the
    ring twice, an end once, an area all round, a road running alongside never joins it). Each run is an
    arm at its middle; neighbouring junction cells are one junction, where they stand on average. With
    `corners`, its bends instead: cells whose ring two runs cross, turned CORNER_MIN or more off straight.

    Where the tiles gave the kind's centrelines (`MapStack.lines`), its junctions are where they meet
    instead (`_line_crossings`): at the crossing itself, each kept apart from the next, its arms the ways
    the lines leave it."""
    if not corners and getattr(stack, "lines", {}).get(kind):
        # the roads seen from space join the map's own, their ends laid on them (`conflate.py`): one graph
        return _line_crossings([*stack.lines[kind], *getattr(stack, "detected", {}).get(kind, ())])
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
    reach = (CORNER_RING_M if corners else JUNCTION_RING_M) / sg.res_m

    def at(r: np.ndarray, c: np.ndarray) -> np.ndarray:
        inside = (r >= 0) & (r < sg.height) & (c >= 0) & (c < sg.width)
        out = np.zeros(r.shape, dtype=bool)
        out[inside] = held[r[inside], c[inside]]
        return out

    def ring_of(r0: np.ndarray, c0: np.ndarray, share: float) -> np.ndarray:
        dr = np.rint(-share * reach * np.cos(np.radians(turns))).astype(np.int64)
        dc = np.rint(share * reach * np.sin(np.radians(turns))).astype(np.int64)
        return at(r0[:, None] + dr[None, :], c0[:, None] + dc[None, :])

    found: list[tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = []
    for a in range(0, len(rows), 100_000):
        r0, c0 = rows[a:a + 100_000], cols[a:a + 100_000]
        ring = ring_of(r0, c0, 1.0)
        # a run of the ring is an arm when the way to it is held all along: a third and two thirds out
        joined = ring & ring_of(r0, c0, 1 / 3) & ring_of(r0, c0, 2 / 3)
        runs = _arms_count(ring, joined)
        if corners:
            # two runs, and the ring held on one side more than the other: the way through it turns
            kept = _joined_runs(ring, joined)
            pull = np.abs((kept * np.exp(1j * np.radians(turns))[None, :]).sum(axis=1)) / np.maximum(kept.sum(axis=1), 1)
            many = (runs == 2) & (pull >= math.cos(math.radians(90.0 - CORNER_MIN / 2)))
        else:
            many = runs >= 3
            pull = np.zeros(len(r0))
        if many.any():
            found.append((r0[many], c0[many], _joined_runs(ring[many], joined[many]), pull[many]))
    if not found:
        return empty
    jr = np.concatenate([f[0] for f in found])
    jc = np.concatenate([f[1] for f in found])
    rings = np.concatenate([f[2] for f in found])
    pulls = np.concatenate([f[3] for f in found])
    mask = np.zeros(layer.shape, dtype=np.uint8)
    mask[jr, jc] = 1
    count, labels = cv2.connectedComponents(mask, connectivity=8)
    group = labels[jr, jc]
    sums = np.bincount(group, minlength=count)
    mean_r = np.bincount(group, weights=jr, minlength=count) / np.maximum(sums, 1)
    mean_c = np.bincount(group, weights=jc, minlength=count) / np.maximum(sums, 1)
    # each junction's arms read at its cell nearest where its cells stand on average
    off = np.hypot(jr - mean_r[group], jc - mean_c[group])
    # a bend at the cell turning the sharpest (from a cell along an arm it looks straighter), where it stands
    order = np.lexsort((off, -pulls, group)) if corners else np.lexsort((off, group))
    first = order[np.r_[True, group[order][1:] != group[order][:-1]]]
    if corners:
        mean_c[group[first]], mean_r[group[first]] = jc[first], jr[first]
    middles = [_run_middles(rings[i], turns) for i in first]
    arms_out = np.full((len(first), max(len(m) for m in middles)), np.nan, dtype=np.float32)
    for k, middle in enumerate(middles):
        arms_out[k, :len(middle)] = middle
    x = sg.x0 + (mean_c[group[first]] + 0.5) * sg.res_m
    y = sg.top - (mean_r[group[first]] + 0.5) * sg.res_m
    return _Crossings(x, y, arms_out)


# Centreline points this close are one node (a vertex two tiles cut, read twice); an arm's way is read this far
# along its line; arms closer than this many degrees are one (a road two tiles' edges draw twice); junctions
# closer than NODE_APART_M are one, the one with the most arms kept.
NODE_SNAP_M = 3.0
ARM_LOOK_M = 25.0
ARM_APART = 20.0
NODE_APART_M = 6.0
# A drawn junction fits a map's as near as its bearing comes (this share) and as near as their arms run (the
# rest).
JOINT_NEAR_SHARE = 0.3


def _line_crossings(parts: Sequence[np.ndarray]) -> _Crossings:
    """The junctions of a kind's centrelines (each (N, 2) metres): the nodes where three ways or more leave,
    at the node itself, their arms the bearings the lines leave it in, read ARM_LOOK_M along each. Lines the
    tiles cut at their edges, and the stretch two tiles both draw, add no arm: a way out is one however
    many times it is drawn. Read array by array, a few seconds for the most points a map keeps
    (`data.MAX_LINE_POINTS`); read once per map (the cache keeps it)."""
    empty = _Crossings(np.zeros(0), np.zeros(0), np.zeros((0, 1)), NODE_SNAP_M)
    parts = [np.asarray(part, dtype=np.float64).reshape(-1, 2) for part in parts if len(part) >= 2]
    if not parts:
        return empty
    sizes = np.array([len(part) for part in parts])
    pts = np.concatenate(parts)
    del parts
    line = np.repeat(np.arange(len(sizes), dtype=np.int32), sizes)
    starts = np.repeat((np.cumsum(sizes) - sizes).astype(np.int32), sizes)
    index = np.arange(len(pts), dtype=np.int32) - starts
    last = np.repeat((sizes - 1).astype(np.int32), sizes)
    ways = (index > 0).astype(np.int8) + (index < last)
    # how far along its line each vertex stands, every line after the last on one rising scale: a vertex's
    # way out is read at the first vertex ARM_LOOK_M along it, its line's end at the most
    scale = np.r_[0.0, np.hypot(*np.diff(pts, axis=0).T)]
    scale[index == 0] = 0.0
    np.cumsum(scale, out=scale)
    scale -= scale[starts]
    scale += line * (float(scale.max()) + 2 * ARM_LOOK_M + 1.0)

    def ways_at(v: np.ndarray, way: int) -> np.ndarray:
        """The bearing from each vertex `v` to the point ARM_LOOK_M along its line, `way` (+1 or -1) along
        it: NaN at its end."""
        if way > 0:
            k = np.minimum(np.searchsorted(scale, scale[v] + ARM_LOOK_M, "left"), starts[v] + last[v])
        else:
            k = np.maximum(np.searchsorted(scale, scale[v] - ARM_LOOK_M, "right") - 1, starts[v])
        d = pts[k] - pts[v]
        bearing = np.degrees(np.arctan2(d[:, 0], d[:, 1])) % 360.0
        return np.where((k != v) & (np.hypot(d[:, 0], d[:, 1]) > 1e-9), bearing, np.nan)

    xs: list[np.ndarray] = []
    ys: list[np.ndarray] = []
    arms_of: list[np.ndarray] = []
    # vertices a hair apart may fall in two cells: read on four grids half a cell apart, one holds them together
    for dx, dy in ((0.0, 0.0), (0.5, 0.0), (0.0, 0.5), (0.5, 0.5)):
        cell = pts / NODE_SNAP_M
        cell += (dx, dy)
        np.floor(cell, out=cell)
        cell -= cell.min(axis=0)
        key = (cell[:, 0] * (cell[:, 1].max() + 1.0) + cell[:, 1]).astype(np.int64)
        del cell
        # a node holds three ways only with two vertices or more: the cells read twice, and those alone
        order = np.argsort(key)
        twice = np.flatnonzero(key[order[1:]] == key[order[:-1]])
        verts = np.unique(np.r_[order[twice], order[twice + 1]])
        del order, twice
        if not len(verts):
            continue
        nodes, at = np.unique(key[verts], return_inverse=True)  # each vertex's node, among those read twice
        busy = np.bincount(at, weights=ways[verts], minlength=len(nodes)) >= 3
        verts, at = verts[busy[at]], np.cumsum(busy)[at[busy[at]]] - 1
        if not len(verts):
            continue
        count = int(busy.sum())
        arms = _distinct_arms(np.r_[at, at], np.r_[ways_at(verts, -1), ways_at(verts, 1)], count)
        many = np.isfinite(arms).sum(axis=1) >= 3
        if not many.any():
            continue
        members = np.bincount(at, minlength=count)
        xs.append((np.bincount(at, weights=pts[verts, 0], minlength=count) / members)[many])
        ys.append((np.bincount(at, weights=pts[verts, 1], minlength=count) / members)[many])
        arms_of.append(arms[many])
    # and a line ending on another's stretch, with no node of its own there (a T the tiles drew loose)
    tee = _tees(pts, line, index, last, ways_at)
    if tee is not None:
        xs.append(tee[0])
        ys.append(tee[1])
        arms_of.append(tee[2])
    if not xs:
        return empty
    x, y = np.concatenate(xs), np.concatenate(ys)
    width = max(a.shape[1] for a in arms_of)
    arms = np.concatenate([np.pad(a, ((0, 0), (0, width - a.shape[1])), constant_values=np.nan) for a in arms_of])
    # one junction read on two grids, or by two tiles a few metres apart: the one with the most arms kept
    arm_count = np.isfinite(arms).sum(axis=1)
    kept = np.flatnonzero(_kept_apart(x, y, np.lexsort((np.arange(len(x)), -arm_count)), NODE_APART_M))
    width = int(arm_count[kept].max())
    return _Crossings(x[kept], y[kept], arms[kept, :width].astype(np.float32), NODE_SNAP_M)


def _distinct_arms(node: np.ndarray, bearing: np.ndarray, nodes: int) -> np.ndarray:
    """(nodes, arms) bearings, padded with NaN, ascending: the ways out of each node (`node`, per bearing),
    those within ARM_APART of each other round the turn one (a road two tiles draw twice), at their mean."""
    ok = np.isfinite(bearing)
    node, bearing = node[ok], bearing[ok]
    if not len(node):
        return np.full((nodes, 1), np.nan)
    order = np.lexsort((bearing, node))
    node, bearing = node[order], bearing[order]
    first = np.r_[True, node[1:] != node[:-1]]
    final = np.r_[node[1:] != node[:-1], True]
    group = np.cumsum(first | np.r_[True, np.diff(bearing) > ARM_APART]) - 1
    # a node's last run within ARM_APART of its first round the turn: one way
    into = np.arange(int(group[-1]) + 1)
    wrap = (bearing[first] + 360.0 - bearing[final] <= ARM_APART) & (group[final] != group[first])
    into[group[final][wrap]] = group[first][wrap]
    group = into[group]
    turn = np.radians(bearing)
    east = np.bincount(group, weights=np.sin(turn), minlength=len(into))
    north = np.bincount(group, weights=np.cos(turn), minlength=len(into))
    held = np.bincount(group, minlength=len(into)) > 0
    of = np.zeros(len(into), dtype=np.int64)
    of[group] = node
    groups = np.flatnonzero(held)
    mean = np.degrees(np.arctan2(east[groups], north[groups])) % 360.0
    gnode = of[groups]
    order = np.lexsort((mean, gnode))
    gnode, mean = gnode[order], mean[order]
    slot = np.arange(len(gnode)) - np.searchsorted(gnode, gnode, "left")
    out = np.full((nodes, int(slot.max()) + 1), np.nan)
    out[gnode, slot] = mean
    return out


def _ranges(lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Every (row, k) for k in lo[row]..hi[row] - 1, row by row."""
    size = np.maximum(hi - lo, 0)
    rows = np.repeat(np.arange(len(lo)), size)
    return rows, np.arange(int(size.sum())) - np.repeat(np.cumsum(size) - size - lo, size)


def _tees(pts: np.ndarray, line: np.ndarray, index: np.ndarray, last: np.ndarray,
          ways_at: Callable[[np.ndarray, int], np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """The junctions where a line ends on another's stretch, NODE_SNAP_M off it at most, with no node of its
    own there: where it meets it, its arms the stretch both ways and the line's own way out, a third way
    ARM_APART off both (a line running on along the other, as two tiles draw it, adds none). (x, y, arms)."""
    ends = np.flatnonzero((index == 0) | (index == last))
    seg = np.flatnonzero(index < last)  # each segment by its first vertex
    if not len(ends) or not len(seg):
        return None
    square = 50.0
    origin = pts.min(axis=0)
    tall = int((pts[:, 1].max() - origin[1]) // square) + 3
    cells = np.floor((pts[ends] - origin) / square).astype(np.int64)
    end_key = cells[:, 0] * tall + cells[:, 1]
    order = np.argsort(end_key, kind="stable")
    end_key, ends = end_key[order], ends[order]
    found_end: list[np.ndarray] = []
    found_seg: list[np.ndarray] = []
    for a0 in range(0, len(seg), 200_000):
        chunk = seg[a0:a0 + 200_000]
        a, b = pts[chunk], pts[chunk + 1]
        # each segment cut in pieces a square long at most: a piece's box, NODE_SNAP_M wider, touches nine
        # squares at the most, and an end on it stands in one of them
        pieces = np.maximum(1, np.ceil(np.hypot(*(b - a).T) / square).astype(np.int64))
        of, k = _ranges(np.zeros(len(chunk), np.int64), pieces)
        t0, t1 = (k / pieces[of])[:, None], ((k + 1) / pieces[of])[:, None]
        p, q = a[of] + t0 * (b[of] - a[of]), a[of] + t1 * (b[of] - a[of])
        lo = np.floor((np.minimum(p, q) - NODE_SNAP_M - origin) / square).astype(np.int64)
        hi = np.floor((np.maximum(p, q) + NODE_SNAP_M - origin) / square).astype(np.int64)
        for ox in range(3):
            for oy in range(3):
                cx, cy = lo[:, 0] + ox, lo[:, 1] + oy
                inside = (cx <= hi[:, 0]) & (cy <= hi[:, 1]) & (cx >= 0) & (cy >= 0)
                key = cx * tall + cy
                first = np.searchsorted(end_key, key, "left")
                stop = np.where(inside, np.searchsorted(end_key, key, "right"), first)
                rows, at = _ranges(first, stop)
                found_end.append(ends[at])
                found_seg.append(chunk[of[rows]])
    if not found_end:
        return None
    end, j = np.concatenate(found_end), np.concatenate(found_seg)
    keep = line[end] != line[j]  # never its own line
    end, j = end[keep], j[keep]
    a, d = pts[j], pts[j + 1] - pts[j]
    span = np.einsum("ij,ij->i", d, d)
    t = np.einsum("ij,ij->i", pts[end] - a, d) / np.where(span > 0, span, 1.0)
    foot = a + t[:, None] * d
    gap = np.hypot(*(foot - pts[end]).T)
    keep = (span > 0) & (t > 0.0) & (t < 1.0) & (gap <= NODE_SNAP_M)
    if not keep.any():
        return None
    end, foot, d, gap = end[keep], foot[keep], d[keep], gap[keep]
    # each end on the stretch nearest it
    order = np.lexsort((gap, end))
    one = order[np.r_[True, end[order][1:] != end[order][:-1]]]
    end, foot, d = end[one], foot[one], d[one]
    run = np.degrees(np.arctan2(d[:, 0], d[:, 1])) % 360.0
    start = index[end] == 0
    inward = np.where(start, ways_at(end, 1), ways_at(end, -1))
    off = lambda a, b: np.abs((a - b + 180.0) % 360.0 - 180.0)  # noqa: E731
    third = np.isfinite(inward) & (off(inward, run) > ARM_APART) & (off(inward, run + 180.0) > ARM_APART)
    if not third.any():
        return None
    arms = np.sort(np.stack([run, (run + 180.0) % 360.0, inward], axis=1)[third], axis=1)
    return foot[third, 0], foot[third, 1], arms


def _kept_apart(x: np.ndarray, y: np.ndarray, order: np.ndarray, apart: float) -> np.ndarray:
    """Which of the points to keep, best first in `order`, so none kept stands within `apart` metres of a
    better one kept: each kept unless a better one kept is that near (as kept one by one, best first)."""
    n = len(x)
    rank = np.empty(n, dtype=np.int64)
    rank[order] = np.arange(n)
    cx = np.floor(x / apart).astype(np.int64)
    cy = np.floor(y / apart).astype(np.int64)
    cx -= cx.min() - 1
    cy -= cy.min() - 1
    tall = int(cy.max()) + 2
    key = cx * tall + cy
    by = np.argsort(key, kind="stable")
    sorted_key = key[by]
    worse: list[np.ndarray] = []
    better: list[np.ndarray] = []
    for ox in (-1, 0, 1):
        for oy in (-1, 0, 1):
            near = key + ox * tall + oy
            rows, at = _ranges(np.searchsorted(sorted_key, near, "left"), np.searchsorted(sorted_key, near, "right"))
            other = by[at]
            close = (rank[other] < rank[rows]) & (np.hypot(x[rows] - x[other], y[rows] - y[other]) < apart)
            worse.append(rows[close])
            better.append(other[close])
    i, j = np.concatenate(worse), np.concatenate(better)
    kept = np.zeros(n, dtype=bool)
    alive = np.ones(n, dtype=bool)
    # the best alive with no better alive near is kept, and the ones near it are not: as one by one
    while alive.any():
        blocked = np.zeros(n, dtype=bool)
        blocked[i[alive[i] & alive[j]]] = True
        now = alive & ~blocked
        kept |= now
        alive &= ~now
        alive[i[now[j]]] = False
    return kept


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
    """Whether the map has every junction a drawn line holds, at each eye and heading bin (bits), within its
    give (widened for the coarse eyes' cells, `_sector`)."""
    if not eyes.count:
        return None
    held = clue.give
    out: np.ndarray | None = None
    for joint in joints:
        # a junction of two arms is a bend: the map's own bends, their arms held to BEND_SLACK whatever the give
        bend = len(joint[2]) == 2
        found = cache.get(("crossings", clue.kind, bend), lambda: _crossings(stack, clue.kind, corners=bend))
        bits = cache.get(("joint", eyes.key, eyes.slack, clue.kind, joint, held),
                         lambda: _joint_ok(found, eyes, joint, held))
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
    near, far = _loose(give, metres)
    # from a coarse eye, where a camera in its cell would see it (its arms run the same ways from anywhere):
    # `slack` nearer or farther, each cell of the sector turned by its own distance (`_sector`)
    side = _side(give, metres)
    if eyes.slack > 0:
        near, far = max(0.0, near - eyes.slack), far + eyes.slack
    if not len(found.x) or not eyes.count or not drawn_arms:
        return np.packbits(out, axis=0)
    if eyes.parent is not None:
        return _joint_near(found, eyes, joint, give)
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
    fits = _arms_fit(arms, drawn_arms, give)  # (junctions, bins)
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
        kern = _sector(near, far, t * BIN_DEG + bearing - side, (t + 1) * BIN_DEG + bearing + side, res,
                       eyes.slack)
        conv = cv2.filter2D(points, cv2.CV_32F, kern, borderType=cv2.BORDER_CONSTANT)
        at = cv2.remap(conv, map_x, map_y, cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT).ravel()[:eyes.count]
        out[t] = at > 1e-3
    return np.packbits(out, axis=0)


def _arms_fit(arms: np.ndarray, drawn_arms: Sequence[float], give: g.Give) -> np.ndarray:
    """(junctions, BINS): the heading bins at which each junction of the map's has every drawn arm, turned
    with the heading, within the give's angle plus ARM_SLACK of one of its own."""
    heads = (np.arange(AZIMUTH_BINS) + 0.5) * BIN_DEG
    turned = np.asarray(drawn_arms)[None, :] + heads[:, None]  # (bins, drawn arms)
    gap = np.abs((turned.astype(np.float32)[None, :, :, None] - arms[:, None, None, :] + 180.0) % 360.0 - 180.0)
    slack = BEND_SLACK if len(drawn_arms) == 2 else give.angle + ARM_SLACK
    return (np.nan_to_num(gap, nan=360.0).min(axis=3) <= slack + BIN_DEG / 2).all(axis=2)


def _joint_near(found: _Crossings, eyes: _Eyes, joint: Joint, give: g.Give) -> np.ndarray:
    """`_joint_ok` worked out eye by eye, for the fine eyes: a few thousand spread over the area, where
    cells over all of it would be millions. A junction counts at a heading bin when it stands in reach at
    the drawn bearing give or take the side (the bin's own width included) and has the drawn arms there."""
    nb = AZIMUTH_BINS
    out = np.zeros((nb, eyes.count), dtype=bool)
    x, y, drawn_arms = joint
    metres = math.hypot(x, y)
    bearing = math.degrees(math.atan2(x, y))
    side = _side(give, metres)
    near, far = _loose(give, metres)
    keep = np.flatnonzero((found.x >= eyes.x.min() - far) & (found.x <= eyes.x.max() + far)
                          & (found.y >= eyes.y.min() - far) & (found.y <= eyes.y.max() + far))
    if not len(keep):
        return np.packbits(out, axis=0)
    order = keep[np.argsort(found.x[keep])]
    jx, jy = found.x[order], found.y[order]
    fits = _arms_fit(found.arms[order], drawn_arms, give)
    width = int(math.ceil((2 * side) / BIN_DEG)) + 2
    for a in range(0, eyes.count, SIGHT_CHUNK):
        ex, ey = eyes.x[a:a + SIGHT_CHUNK], eyes.y[a:a + SIGHT_CHUNK]
        lo = np.searchsorted(jx, ex.min() - far)
        hi = np.searchsorted(jx, ex.max() + far, side="right")
        if lo >= hi:
            continue
        dx, dy = jx[None, lo:hi] - ex[:, None], jy[None, lo:hi] - ey[:, None]
        d2 = dx * dx + dy * dy
        ii, jj = np.nonzero((d2 >= near * near) & (d2 <= far * far))
        if not len(ii):
            continue
        az = np.degrees(np.arctan2(dx[ii, jj], dy[ii, jj]))
        # the bins t whose sector, t * BIN_DEG + bearing - side to (t + 1) * BIN_DEG + bearing + side, holds it
        first = np.ceil((az - bearing - side) / BIN_DEG - 1.0).astype(np.int64)
        last = np.floor((az - bearing + side) / BIN_DEG).astype(np.int64)
        t = first[:, None] + np.arange(width)[None, :]
        within = t <= last[:, None]
        t = t % nb
        hit = within & fits[(lo + jj)[:, None], t]
        rows, steps = np.nonzero(hit)
        out[t[rows, steps], a + ii[rows]] = True
    return np.packbits(out, axis=0)


def _sector(near: float, far: float, start: float, end: float, res_m: float, slack: float = 0.0) -> np.ndarray:
    """A kernel holding the cells (`res_m` wide) whose share lies between `near` and `far` metres from the
    centre and between compass azimuths `start` and `end`, clockwise; row 0 north, the centre in the middle.
    With `slack`, each cell's azimuths widened asin(slack / its distance) either way (all round within it):
    where a camera `slack` metres off the centre could see it in the sector."""
    half = int(math.ceil(far / res_m)) + 1
    size = 2 * half + 1
    sub = 4
    off = (np.arange(size * sub) + 0.5) / sub - 0.5 - half
    dx = off[None, :] * res_m
    dy = -off[:, None] * res_m
    dist = np.hypot(dx, dy)
    keep = (dist >= near) & (dist <= far)
    if slack > 0:
        turn = np.where(dist > slack, np.degrees(np.arcsin(np.minimum(1.0, slack / np.maximum(dist, 1e-9)))), 180.0)
        az = (np.degrees(np.arctan2(dx, dy)) - start + turn) % 360.0
        keep &= (az <= end - start + 2 * turn) | (end - start + 2 * turn >= 360.0)
    elif end - start < 360.0:
        keep &= (np.degrees(np.arctan2(dx, dy)) - start) % 360.0 <= end - start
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
    shift = int(round(step * DIRECTION_STEP / BIN_DEG))
    if eyes.parent is not None and f == 1:
        return np.packbits(_ways_at(raster, ways, kern, plane.grid, eyes, shift, reach) >= DIRECTION_HOLD, axis=0)
    out = np.empty((AZIMUTH_BINS, eyes.count), dtype=bool)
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
        pair = [(c - shift) % half, (c - shift) % half + half]
        out[pair] = _filtered(masked, kern[pair], plane.grid, eyes) >= DIRECTION_HOLD
    return np.packbits(out, axis=0)


def _ways_at(raster: np.ndarray, ways: np.ndarray, kern: np.ndarray, grid: g.Grid, eyes: _Eyes, shift: int,
             reach: int) -> np.ndarray:
    """(BINS, eyes) float32: `_ring_way` worked out for fine eyes, cell by cell under them: each cell's patch
    of the kind and of its way gathered once, then masked by way class and filtered by the class's two bins."""
    half = AZIMUTH_BINS // 2
    size = kern.shape[-1]
    used, where, weights = _corners(grid, eyes, raster.shape)
    values = np.zeros((len(used), AZIMUTH_BINS), dtype=np.float32)
    flat = kern.reshape(AZIMUTH_BINS, size * size)
    for (part, patch), (_, way) in zip(_patches(raster, used, size), _patches(ways, used, size, np.int16)):
        # only the taps holding the kind count: each class sums its own, so no pass over the empty ones
        rows, taps = np.nonzero(patch)
        held, ways_held = patch[rows, taps], way[rows, taps]
        for c in range(half):
            keep = np.abs((ways_held - c + half // 2) % half - half // 2) <= reach
            if not keep.any():
                continue
            r, t, h = rows[keep], taps[keep], held[keep]
            for j in ((c - shift) % half, (c - shift) % half + half):
                values[part, j] = np.bincount(r, weights=h * flat[j, t], minlength=len(part))
    return np.einsum("ec,ecb->be", weights, values[where]).astype(np.float32)


def _sketch_rings(stack: g.MapStack, eyes: _Eyes, kind: str, sketch: _Sketch, cache: Cache,
                  coarse: tuple[g.MapStack, Cache] | None = None) -> dict[tuple[int, int, int], np.ndarray]:
    """What a drawn clue's samples read (`_Sketch.rings`): plain rings, and fixed spans read a way. Fine eyes
    reading a window of the map (`coarse` the area's own map and cache) take their coarse eyes' readings of
    the far rings off the area's."""
    wide_stack, wide_cache = coarse or (stack, cache)

    def at(on: _Eyes, k0: int, k1: int, way: int, where: g.MapStack, kept: Cache) -> np.ndarray:
        if on.parent is not None:
            # fine eyes: kept cell by cell, so the next score reads only the cells it had not
            return _per_cell(kept, on, (kind, k0, k1, way), lambda sub: at_all(sub, k0, k1, way, where, kept))
        return at_all(on, k0, k1, way, where, kept)

    def at_all(on: _Eyes, k0: int, k1: int, way: int, where: g.MapStack, kept: Cache) -> np.ndarray:
        if way < 0:
            return kept.get(("ring", on.key, kind, k0), lambda: _ring(where, on, kind, k0))
        native = kept.get(("nativeway", kind), lambda: _native_way(where, kind))
        return kept.get(("ringway", on.key, kind, k1, way), lambda: _ring_way(where, on, kind, k1, way, native))

    def read(k0: int, k1: int, way: int) -> np.ndarray:
        first = k0 if way < 0 else DIRECTION_SPANS[k1][0]
        parent, up = eyes.parent, eyes.up
        if parent is not None and up is not None and _inherits(eyes, RING_EDGES[first]):
            # far enough that a fine eye's offset turns nothing by a bin: its coarse eye's reading
            return cache.get(("inherited", eyes.key, kind, k0, k1, way),
                             lambda: at(parent, k0, k1, way, wide_stack, wide_cache)[:, up])
        return at(eyes, k0, k1, way, stack, cache)

    return {key: read(*key) for key in sorted(sketch.rings())}


class _Cells:
    """A map reading of fine eyes kept cell by cell (`_per_cell`): each coarse cell's fine eyes' values, in
    the order the fine eyes stand in it, CELLS_BYTES at most (all dropped past it)."""

    def __init__(self) -> None:
        self.values: dict[int, np.ndarray] = {}
        self.nbytes = 0
        self.lock = threading.Lock()


#: The bytes a reading kept cell by cell holds before it starts again.
CELLS_BYTES = 16 * 2**20


def _per_cell(cache: Cache, eyes: _Eyes, key: Hashable, compute: Callable[[_Eyes], np.ndarray]) -> np.ndarray:
    """A map reading of fine eyes (eyes on the last axis) from what earlier scores read of the same coarse
    cells, `compute` reading only the cells they had not: a fine eye always stands at the same place in
    its cell, whichever cells a score keeps."""
    assert eyes.parent is not None and eyes.up is not None
    kept = ("cells", eyes.parent.key, key)
    cells = cache.get(kept, _Cells)
    # the fine eyes cell by cell, each cell's in the order they stand in it
    order = np.lexsort((eyes.flat, eyes.up))
    up = eyes.up[order]
    starts = np.flatnonzero(np.r_[True, up[1:] != up[:-1]])
    ends = np.r_[starts[1:], len(up)]
    with cells.lock:
        missing = [k for k, cell in enumerate(up[starts]) if int(cell) not in cells.values]
    if missing:
        pick = np.sort(np.concatenate([order[starts[k]:ends[k]] for k in missing]))
        sub = replace(eyes, key=("cells", eyes.key, len(pick)), flat=eyes.flat[pick], x=eyes.x[pick],
                      y=eyes.y[pick], lat=eyes.lat[pick], lon=eyes.lon[pick], up=eyes.up[pick])
        values = compute(sub)
        assert sub.up is not None
        sub_order = np.lexsort((sub.flat, sub.up))
        sub_up = sub.up[sub_order]
        sub_starts = np.flatnonzero(np.r_[True, sub_up[1:] != sub_up[:-1]])
        sub_ends = np.r_[sub_starts[1:], len(sub_up)]
        with cells.lock:
            if cells.nbytes + values.nbytes > CELLS_BYTES:
                cells.values.clear()
                cells.nbytes = 0
            for a, b in zip(sub_starts, sub_ends):
                part = np.ascontiguousarray(values[..., sub_order[a:b]])
                cells.values[int(sub_up[a])] = part
                cells.nbytes += part.nbytes
        cache.resized(kept)  # what it holds now counts in the cache's budget
    with cells.lock:
        parts = [cells.values.get(int(cell)) for cell in up[starts]]
    if any(part is None for part in parts):  # dropped past its bytes while this score read: read them all
        return compute(eyes)
    out = np.empty(parts[0].shape[:-1] + (eyes.count,), dtype=parts[0].dtype)
    out[..., order] = np.concatenate(parts, axis=-1)
    return out


def _inherits(eyes: _Eyes, near: float) -> bool:
    """Whether fine eyes take their coarse eye's reading of a ring or a reach starting `near` metres out:
    half a coarse cell off it (the most a fine eye stands) turns a thing that far by INHERIT_BINS at most."""
    return eyes.parent is not None and near * math.tan(math.radians(INHERIT_BINS * BIN_DEG)) >= eyes.parent.half


def _sketch_ok(read: _Read, rings: dict[tuple[int, int, int], np.ndarray], cols: slice | np.ndarray,
               m: int, held_out: list[np.ndarray] | None = None) -> np.ndarray:
    """(BINS, m): whether a drawn raster clue holds at every heading bin for the eyes `cols`: most of the
    samples of each of its parts hold their kind, the way it is drawn (none of them, said none), and a line
    drawn under the eye has it there. `held_out` is given how many samples hold, part by part."""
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
    if held_out is not None:
        held_out.append(held)
    if not read.clue.seen:
        # from a coarse eye, none that way may still be so from a camera half a cell off it
        return np.ones((nb, m), dtype=bool) if read.loose else ~held.any(axis=0)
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


def _trusted(stack: g.MapStack, eyes: _Eyes, clue: g.Clue, near: float, far: float, cache: Cache,
             coarse: tuple[g.MapStack, Cache] | None = None) -> np.ndarray:
    """Whether the map is trusted to hold the clue's kind round each eye, so a miss counts against it: as
    said (`mapped`), else where its `known` is high over the clue's reach. A kind with no layer at all is
    trusted nowhere."""
    kind = clue.kind
    nothing = stack.presence.get(kind) is None and not len(stack.points.get(kind, ()))
    if clue.mapped == "maybe" or nothing:
        return np.zeros(eyes.count, dtype=bool)
    if clue.mapped == "surely":
        return np.ones(eyes.count, dtype=bool)
    if eyes.parent is not None and eyes.up is not None:
        # how complete the map is changes slowly: a fine eye takes its coarse eye's, off the area's map
        wide_stack, wide_cache = coarse or (stack, cache)
        return _trusted(wide_stack, eyes.parent, clue, near, far, wide_cache)[eyes.up]
    return cache.get(("known", eyes.key, kind, near, far), lambda: _known_high(stack, eyes, kind, near, far))


def _read(stack: g.MapStack, eyes: _Eyes, clue: g.Clue, cache: Cache,
          joints: Sequence[Joint] = (), coarse: tuple[g.MapStack, Cache] | None = None) -> _Read:
    """A clue read at every eye. Fine eyes reading a window of the map take what they inherit from their
    coarse eyes off the area's own map and cache (`coarse`)."""
    kind = clue.kind
    wide_stack, wide_cache = coarse or (stack, cache)
    shape = clue.shape
    drawn = _drawn(clue)
    told = _said(clue)
    give = clue.give
    if drawn:
        assert shape is not None
        cx, cy = _centre(shape)
        metres = math.hypot(cx, cy)
        bearing = math.degrees(math.atan2(cx, cy))
        side = _side(give, metres)
        near, far = _loose(give, metres)
        told = (metres / MEASURED_NEAR, metres * MEASURED_NEAR)
    else:
        start, end = clue.span()
        bearing, side = (start + end) / 2, (end - start) / 2
        near, far = clue.reach()
    # how complete the map is is read over the reach as said, at the coarse eyes as at the fine ones (which
    # take their coarse eye's): a coarse eye never holds a miss against a place its fine eyes would not
    trust_near, trust_far = _ladder(near, up=False), min(_ladder(far, up=True), g.REACH_MAX_M * REACH_STEP)
    if eyes.slack > 0 and drawn:
        # read from a coarse eye, a thing a camera half a cell off it sees stands at another bearing and
        # distance from it: widened to hold every one (`_coarse_reach`)
        side, near, far = _coarse_reach(side, near, far, eyes.slack)
    # a clicked point from a coarse eye: `slack` nearer or farther, its bearing turned by asin(slack / its own
    # distance) at the most, thing by thing (`_sight`). A clicked raster kind is read as said: the fine eyes
    # take their coarse eye's wedges (`_wedges`), so a coarse eye holds what they hold
    turned = eyes.slack if eyes.slack > 0 and not drawn and clue.side is None else 0.0
    start, end = bearing - side, bearing + side
    near, far = _ladder(near, up=False), min(_ladder(far, up=True), g.REACH_MAX_M * REACH_STEP)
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
        sketch, near, far = _sketch_of(clue, eyes.grid.res_m, eyes.slack, eyes.any_part)
        _, trust_near, trust_far = _sketch_of(clue, eyes.grid.res_m)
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
            s_near, s_far = max(0.0, near - turned), far + turned
            sight = cache.get(("sight", eyes.key, source, s_near, s_far, told, turned),
                              lambda: _sight(seen_things, eyes, s_near, s_far, told, turned))
    elif sketch is not None:
        under = sketch.under
        if under is not None and eyes.count:
            underfoot = cache.get(("under", eyes.key, kind, round(under, 1)),
                                  lambda: _underfoot(stack, eyes, kind, under))
        # the way the map runs under a coarse eye is not the way it runs under a camera half a cell off it
        if sketch.runs is not None and eyes.count and eyes.slack == 0:
            grain = cache.get(("grain", eyes.key, kind), lambda: _grain(stack, eyes, kind))
        joint = _joints(stack, eyes, clue, joints, cache) if joints and clue.seen else None
    else:
        layer = stack.presence.get(kind)
        if eyes.count and layer is not None and cache.get(("any", kind), lambda: bool(np.any(layer))):
            if eyes.parent is not None:
                # a clicked clue's wedges are its coarse eye's, as every eye read them before the fine pass:
                # the places checked closer read it ray by ray from where they stand (`_check`)
                assert eyes.up is not None
                wide, coarse_holds = _wedges(wide_stack, eyes.parent, kind, near, far, wide_cache,
                                             mapped=not clue.seen)
                up = eyes.up
                entry = replace(wide, open=wide.open[:, up])

                def get_holds() -> np.ndarray:
                    return coarse_holds()[:, up]
            else:
                entry, get_holds = _wedges(stack, eyes, kind, near, far, cache, mapped=not clue.seen)
    trusted = _trusted(stack, eyes, clue, trust_near, trust_far, cache, coarse)
    read = _Read(clue, start, end, near, far, lo, hi, entry, sight, trusted, things, outline, line, rules, told,
                 sketch, underfoot, grain)
    read.joint = joint
    read.joints = tuple(joints) if joint is not None else ()
    read.loose = eyes.slack > 0
    read.coarse = coarse
    # what the clue says at every eye and heading depends on these alone: kept, so editing one clue
    # re-reads that clue only
    signature: tuple[Any, ...]
    if read.exact:
        signature = (source, near, far, read.first, read.width, turned)
    elif sketch is not None:
        signature = ("sketch", kind, sketch.samples, sketch.need, sketch.under, sketch.runs, sketch.turn,
                     tuple(joints) if joint is not None else (), clue.give)
    else:
        signature = (source, near, far, lo, hi, read.loose)

    def says() -> np.ndarray:
        rings: dict[tuple[int, int, int], np.ndarray] | None = None
        present = stack.presence.get(kind)
        if sketch is not None and eyes.count and present is not None \
                and cache.get(("any", kind), lambda: bool(np.any(present))):
            rings = _sketch_rings(stack, eyes, kind, sketch, cache, coarse)
        read.holds = get_holds() if get_holds is not None else None
        try:
            return _says(read, eyes, rings)
        finally:
            read.holds = None

    read.bits = cache.get(("says", eyes.key, signature, clue.seen), says)
    # the share a clue lines up from is the same whichever way it points: only its width counts
    shared = signature if sketch is not None else (source, near, far, read.width if read.exact else hi - lo,
                                                   read.loose)
    if read.loose:
        # what a clue tells is read as said, at the eyes themselves, not as widened for their cells
        plain = _read(stack, replace(eyes, slack=0.0, any_part=False), clue, cache, joints, coarse)
        read.share, read.weight = plain.share, plain.weight
        return read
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
    step = max(1, eyes.count // SHARE_EYES)
    share = float(_said_at(read, np.arange(0, eyes.count, step)).mean())
    if share > 0.0 or step == 1:
        return share
    # found at none of the eyes read: read every eye, so a share of nothing says the clue is found nowhere
    found = sum(int(_said_at(read, slice(a, min(eyes.count, a + CHUNK_EYES))).sum())
                for a in range(0, eyes.count, CHUNK_EYES))
    views = eyes.count * (FINE_BINS if read.exact else AZIMUTH_BINS)
    return found / views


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
        # from a coarse eye, the first thing along a ray is not the one a camera half a cell off it sees first
        return held if read.loose else held & shows
    # the fine eyes take their coarse eye's wedges (`_read`): a coarse eye says none as they do
    return ~held


def _exact_ok(read: _Read, cols: slice | np.ndarray, m: int) -> np.ndarray:
    """(m, FINE_BINS): whether a point or outline clue is found at every heading degree for the eyes `cols`."""
    if read.sight is None:
        hit = np.zeros((m, FINE_BINS), dtype=bool)
    else:
        occupied = np.unpackbits(read.sight.seen[cols], axis=1)[:, :FINE_BINS].view(bool)
        hit = _run(occupied, read.first, read.width)
    if not read.clue.seen:
        return np.ones_like(hit) if read.loose else ~hit
    return hit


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


def _place_m(eyes: _Eyes) -> float:
    """How wide a place is, metres: an eye's cell, or for fine eyes the coarse cell they stand in (a place
    pooled once, however many fine eyes it holds)."""
    return eyes.parent.grid.res_m if eyes.parent is not None else eyes.grid.res_m


def _pool(swept: _Swept, eyes: _Eyes, most: int = POOL_PER_LEVEL) -> np.ndarray:
    """The places checked closer: from the top level down, POOL_PER_LEVEL a level at most, two levels at
    least and on until POOL_PER_LEVEL are taken, so a top level of a few places still leaves room for the
    next ones (the true place one clue short, a wrong clue's)."""
    values = swept.level
    levels = sorted({int(v) for v in np.unique(values[swept.matched > 0])}, reverse=True)
    picked: list[np.ndarray] = []
    taken = 0
    for k, value in enumerate(levels):
        if k >= 2 and taken >= most:
            break
        at = np.flatnonzero((values == value) & (swept.matched > 0))
        at = at[np.argsort(-swept.strength[at], kind="stable")]
        picked.append(_thin(eyes.x, eyes.y, at, POOL_BLOCK * _place_m(eyes))[:most])
        taken += len(picked[-1])
    return np.concatenate(picked) if picked else np.zeros(0, dtype=np.int64)


def _around(eyes: _Eyes, centres: np.ndarray, radius: float, keep: np.ndarray) -> np.ndarray:
    """The eyes within `radius` metres (a square) of the eyes `centres`, those `keep` holds."""
    win = eyes.grid
    reach = int(radius // win.res_m)
    rows, cols = np.divmod(eyes.flat[centres], win.width)
    dr, dc = np.mgrid[-reach:reach + 1, -reach:reach + 1]
    rr, cc = rows[:, None] + dr.ravel(), cols[:, None] + dc.ravel()
    inside = (rr >= 0) & (rr < win.height) & (cc >= 0) & (cc < win.width)
    found = _lookup(eyes, (rr * win.width + cc)[inside])
    found = np.unique(found[found >= 0])
    return found[keep[found]]


def _lookup(eyes: _Eyes, cells: np.ndarray) -> np.ndarray:
    """The eye standing in each of the cells `cells` (flat, in its grid's window), -1 where none does: its
    cells kept in order, so no index over the whole window (the fine eyes' holds millions of cells)."""
    if not eyes.count:
        return np.full(np.shape(cells), -1, dtype=np.int64)
    at = np.minimum(np.searchsorted(eyes.flat, cells), eyes.count - 1)
    return np.where(eyes.flat[at] == cells, at, -1).astype(np.int64)


def _merged(a: _Checked, b: _Checked) -> _Checked:
    return _Checked(*(np.concatenate([getattr(a, f.name), getattr(b, f.name)]) for f in fields(_Checked)))


def _order(checked: _Checked, swept: _Swept) -> np.ndarray:
    """The checked eyes, best first: the fewest clues against, the most found, then how rare and close they
    are, then the sweep's rarity."""
    return np.lexsort((-swept.strength[checked.eyes], -checked.fit, -checked.matched, checked.against))


def _checked(reads: Sequence[_Read], eyes: _Eyes, swept: _Swept, allowed: np.ndarray, degrees: np.ndarray,
             stack: g.MapStack, cache: Cache, most: int = POOL_PER_LEVEL) -> _Checked | None:
    """The best places checked closer: the pool (`most` a level), then every eye round the best of it."""
    pool = _pool(swept, eyes, most)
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
        # every eye of a block round them, or for fine eyes every fine eye within half a coarse cell
        reach = _place_m(eyes) / 2 if eyes.parent is not None else POOL_BLOCK * eyes.grid.res_m
        near = _around(eyes, checked.eyes[best], reach, keep)
        if len(near):
            checked = _merged(checked, check(near))
    return checked


def _kept_for(read: _Read, cache: Cache) -> Cache:
    """The cache a read's own readings are kept in: a tagged clue's, or one reading a building's storeys,
    apart (`Cache.scoped`)."""
    return cache.scoped((read.clue.tag, read.clue.kind, read.version)) if read.view is not None else cache


def _storeys_version(clue: g.Clue) -> str:
    """What a building clue's storeys and height said make of the map it reads, as a cache knows it."""
    return f"storeys {clue.floors} {clue.height_m}"


def _sketch_share(read: _Read, stack: g.MapStack, eyes: _Eyes, at: np.ndarray, bins: np.ndarray,
                  cache: Cache) -> np.ndarray:
    """The share of a drawn clue's samples holding its kind at the eyes `at` and heading bins `bins`: of
    places where it holds, the one where more of the drawing stands on the map fits it better."""
    sketch = read.sketch
    own = read.view or stack
    if sketch is None or not sketch.samples or own.presence.get(read.clue.kind) is None:
        return np.ones(len(at), dtype=np.float32)
    rings = _sketch_rings(own, eyes, read.clue.kind, sketch, _kept_for(read, cache), read.coarse)
    # each eye read once for every bin, CHUNK_EYES at a time: the places asked hold an eye at several bins,
    # and a ring set's sums cost some kilobytes an eye
    places, back = np.unique(at, return_inverse=True)
    out = np.empty(len(at), dtype=np.float32)
    for a in range(0, len(places), CHUNK_EYES):
        part = places[a:a + CHUNK_EYES]
        held: list[np.ndarray] = []
        _sketch_ok(read, rings, part, len(part), held)
        share = held[0].sum(axis=0) / len(sketch.samples)
        mine = np.flatnonzero((back >= a) & (back < a + len(part)))
        out[mine] = share[bins[mine], back[mine] - a]
    return out


def _joint_closeness(read: _Read, stack: g.MapStack, ex: np.ndarray, ey: np.ndarray, heads: np.ndarray,
                     cache: Cache) -> np.ndarray:
    """How near the bearing of a map's junction comes to the drawn one's from each eye at each heading
    (degrees), and how near its arms run to the drawn ones, 1 on the spot and every arm on its own, 0 at the
    edge of the give: the best junction in reach, the mean over the drawn ones. Its distance within the give
    counts for nothing: a drawing's distances are only as good as the eye height it was laid with, where a
    bearing and the ways a junction's roads leave it hold whatever the height. The arms tell a crossroads
    seen one way from the same crossroads seen from the other side, where its roads leave at other angles."""
    own = read.view or stack
    out = np.zeros(len(ex), dtype=np.float64)
    if not read.joints:
        return out.astype(np.float32)
    give = read.clue.give
    for jx, jy, arms in read.joints:
        bend = len(arms) == 2
        found = _kept_for(read, cache).get(("crossings", read.clue.kind, bend),
                                           lambda: _crossings(own, read.clue.kind, corners=bend))
        if not len(found.x):
            continue
        order = np.argsort(found.x)
        fx, fy, farms = found.x[order], found.y[order], found.arms[order]
        metres = math.hypot(jx, jy)
        drawn = math.degrees(math.atan2(jx, jy))
        side = _side(give, metres) + BIN_DEG / 2
        near, far = _loose(give, metres)
        slack = (BEND_SLACK if bend else give.angle + ARM_SLACK) + BIN_DEG / 2
        lo = np.searchsorted(fx, ex - far - found.blur)
        hi = np.searchsorted(fx, ex + far + found.blur, side="right")
        for k in range(len(ex)):
            if hi[k] <= lo[k]:
                continue
            dx, dy = fx[lo[k]:hi[k]] - ex[k], fy[lo[k]:hi[k]] - ey[k]
            reach = np.hypot(dx, dy)
            off = np.abs((np.degrees(np.arctan2(dx, dy)) - heads[k] - drawn + 180.0) % 360.0 - 180.0)
            held = (reach >= near - found.blur) & (reach <= far + found.blur) & (off <= side)
            if not held.any():
                continue
            # and as near its arms: each drawn arm, turned with the heading, to the nearest of the map's
            turned = np.asarray(arms, dtype=np.float64) + heads[k]
            gap = np.abs((turned[None, :, None] - farms[lo[k]:hi[k], None, :] + 180.0) % 360.0 - 180.0)
            along = np.clip(1.0 - np.nan_to_num(gap, nan=360.0).min(axis=2) / slack, 0.0, 1.0).mean(axis=1)
            aim = 1.0 - off / side
            out[k] += float(np.max(np.where(held, JOINT_NEAR_SHARE * aim + (1.0 - JOINT_NEAR_SHARE) * along, 0.0)))
    return (out / len(read.joints)).astype(np.float32)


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
            # of outlines fitting as well, the one standing where the photo puts it: places otherwise tied
            half = (read.end - read.start) / 2
            aim = _offsets(values > 0, azimuth, read.start + half, int(half) + 1)
            near_aim = np.where(np.isfinite(aim), np.clip(1.0 - np.abs(aim) / (half + FINE_DEG), 0.0, 1.0), 0.0)
            fit[i] = _run(values, read.first, read.width) * (0.5 + 0.5 * near_aim)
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
    for i, read in enumerate(reads):
        # a drawn shape at every bin: the share of its samples holding, so the headings tried are those the
        # drawing fits best rather than the first of a tie
        if read.sketch is not None and read.clue.seen and read.sketch.samples:
            own = read.view or stack
            if own.presence.get(read.clue.kind) is not None:
                rings = _sketch_rings(own, eyes, read.clue.kind, read.sketch, _kept_for(read, cache), read.coarse)
                counted: list[np.ndarray] = []
                _sketch_ok(read, rings, pool, m, counted)
                fit[i] = (counted[0].sum(axis=0) / len(read.sketch.samples))[in_bin].T
    weights = np.array([read.weight for read in reads])[:, None, None]
    first_rank = (weights * ok * (0.5 + 0.5 * fit + 0.5 * IN_BAND * (band & ok))).sum(axis=0)
    # and of degrees tied in a bin, the one nearest its middle
    first_rank -= 1e-6 * np.abs(turns % FINE_STEP - (FINE_STEP - 1) / 2)[None, :]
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
        elif read.sketch is not None and read.clue.seen:
            # a drawn shape fits as well as the share of its samples holding there
            fitp[i] = _sketch_share(read, stack, eyes, pool[pp], hh // FINE_STEP, cache)
        elif not read.exact and read.clue.seen:
            fitp[i] = 1.0
        if read.line is not None and read.clue.seen:
            own = read.view or stack
            field = cache.get(("field", read.clue.kind, read.clue.tag, read.version), lambda: _field(own, read.clue.kind))
            # a long line turns its far end tens of metres a degree: laid at the degrees round the one tried,
            # the best of them, so the heading's own degree does not decide which place fits best
            near_heads = (hh[:, None] + np.arange(-LINE_TURN, LINE_TURN + 1)[None, :]) % FINE_BINS
            line_fit, line_off = _chamfer(field, ex[pp], ey[pp], near_heads.astype(np.float64), read.line,
                                          _scales(read))
            best_turn = np.argmax(line_fit, axis=1)
            rows = np.arange(len(pp))
            fitp[i], offp[i] = line_fit[rows, best_turn], line_off[rows, best_turn]
        if read.joints and read.clue.seen:
            # and its junctions as well as they stand where drawn
            fitp[i] *= 0.5 + 0.5 * _joint_closeness(read, stack, ex[pp], ey[pp], hh.astype(np.float64), cache)
    fitp *= okp
    matched = okp.sum(axis=0)
    against = nop.sum(axis=0)
    # places as many clues found and against are told apart by how well each clue fits, every clue alike:
    # a common road drawn the way the map runs says as much here as a rare tower a degree off (what the
    # clues found are worth orders them next, `_Swept.strength`)
    rank = (okp * (0.5 + 0.5 * fitp + 0.5 * IN_BAND * (bandp & okp))).sum(axis=0) / max(n, 1)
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
    name = g.ORIGINS[code] if 0 < code < len(g.ORIGINS) else ""
    return mlroads.SAID.get(name, name)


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
            why = explain.no_junction(name, meets=any(len(arms) > 2 for _, _, arms in read.joints),
                                      bends=any(len(arms) == 2 for _, _, arms in read.joints))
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
    if ok and where is not None and (clue.floors is not None or clue.height_m is not None):
        said = _storeys_said(stack, *where)
        if said:
            out["why"] += f": {said}"
    return out


# -- a building's storeys --------------------------------------------------------------------------------

#: A storey is this many metres where only a height is known, as OpenMapTiles lays a levels tag as a height
#: (`buildings.osm.LEVEL_M`); a count may be a storey off either way.
STOREY_M = osm_buildings.LEVEL_M
STOREY_GIVE = 1


def _storeys_of(stack: g.MapStack) -> tuple[np.ndarray, np.ndarray]:
    """Each footprint's storeys (counted where its source says, else its height over STOREY_M) and height
    above its foot (said, else its storeys times STOREY_M): NaN where its source says neither."""
    count = len(stack.footprints)

    def column(values: np.ndarray) -> np.ndarray:
        values = np.asarray(values, dtype=np.float64)
        return values if len(values) == count else np.full(count, np.nan)

    floors, height = column(stack.footprint_floors), column(stack.footprint_height_m)
    base = np.nan_to_num(column(stack.footprint_min_height_m), nan=0.0)
    tall = height - base
    return np.where(np.isfinite(floors), floors, tall / STOREY_M), np.where(np.isfinite(tall), tall, floors * STOREY_M)


def _storeys_view(stack: g.MapStack, floors: tuple[int, int] | None, height_m: tuple[float, float] | None,
                  ) -> g.MapStack:
    """The map as a building clue with its storeys or height said reads it: its footprints those whose
    storeys (a storey either way) and height (a storey's metres either way) fit, the buildings laid only
    where they stand; where a footprint's source says neither, the map is not trusted (a miss there is
    unknown, never against), the footprint left out."""
    storeys, tall = _storeys_of(stack)
    fits = np.ones(len(storeys), dtype=bool)
    unsaid = np.zeros(len(storeys), dtype=bool)
    if floors is not None:
        fits &= (storeys >= floors[0] - STOREY_GIVE) & (storeys <= floors[1] + STOREY_GIVE)
        unsaid |= ~np.isfinite(storeys)
    if height_m is not None:
        fits &= (tall >= height_m[0] - STOREY_M) & (tall <= height_m[1] + STOREY_M)
        unsaid |= ~np.isfinite(tall)
    fits &= ~unsaid
    grid = stack.grid

    def laid(which: np.ndarray) -> np.ndarray:
        mask = np.zeros(grid.shape, dtype=np.uint8)
        polys = []
        for i in np.flatnonzero(which):
            pts = np.asarray(stack.footprints[i], dtype=np.float64).reshape(-1, 2)
            col, row = grid.cell(pts[:, 0], pts[:, 1])
            polys.append(np.stack([col, row], axis=1).astype(np.int32))
        if polys:
            cv2.fillPoly(mask, polys, 1)
        return mask.astype(bool)

    presence, known = dict(stack.presence), dict(stack.known)
    if "buildings" in presence:
        presence["buildings"] = np.where(laid(fits), presence["buildings"], 0.0).astype(np.float32)
    if "buildings" in known:
        known["buildings"] = np.where(laid(unsaid), 0.0, known["buildings"]).astype(np.float32)
    kept = np.flatnonzero(fits)

    def picked(values: np.ndarray) -> np.ndarray:
        return np.asarray(values)[kept] if len(values) == len(storeys) else values

    return replace(stack, presence=presence, known=known, footprints=[stack.footprints[i] for i in kept],
                   footprint_height_m=picked(stack.footprint_height_m),
                   footprint_min_height_m=picked(stack.footprint_min_height_m),
                   footprint_floors=picked(stack.footprint_floors))


def _unsaid_near(stack: g.MapStack, eyes: _Eyes, clue: g.Clue, near: float, far: float,
                 unlisted: np.ndarray) -> np.ndarray:
    """Whether each eye has, within `near` to `far` metres, a building nothing says the storeys or the height
    of: a footprint whose source says neither, or a building laid on the map with no footprint kept (past the
    footprints the map keeps, or from a source that gives none: `unlisted`, `_unlisted`)."""
    if not eyes.count:
        return np.zeros(eyes.count, dtype=bool)
    storeys, tall = _storeys_of(stack)
    unsaid = np.zeros(len(storeys), dtype=bool)
    if clue.floors is not None:
        unsaid |= ~np.isfinite(storeys)
    if clue.height_m is not None:
        unsaid |= ~np.isfinite(tall)
    out = np.zeros(eyes.count, dtype=bool)
    if unsaid.any():
        centres = np.array([np.asarray(stack.footprints[i], dtype=np.float64).reshape(-1, 2).mean(axis=0)
                            for i in np.flatnonzero(unsaid)])
        sight = _sight(_Things(centres[:, 0], centres[:, 1], np.ones(len(centres))), eyes, near, far, (near, far))
        out |= sight.seen.any(axis=1)
    if unlisted.any():
        plane = _plane(stack, eyes, far)
        raster = _pooled(stack, unlisted.astype(np.float32), plane)
        ring = kernels(near, far, plane.grid.res_m, weighted=False).sum(axis=0)
        out |= _filtered(raster, ring[None], plane.grid, eyes)[0] > 1e-3
    return out


def _unlisted(stack: g.MapStack) -> np.ndarray:
    """The map's building cells no footprint covers: buildings laid with no outline kept."""
    presence = stack.presence.get("buildings")
    if presence is None:
        return np.zeros((0, 0), dtype=bool)
    listed: np.ndarray = np.zeros(stack.grid.shape, dtype=np.uint8)
    polys = []
    for outline in stack.footprints:
        pts = np.asarray(outline, dtype=np.float64).reshape(-1, 2)
        col, row = stack.grid.cell(pts[:, 0], pts[:, 1])
        polys.append(np.stack([col, row], axis=1).astype(np.int32))
    if polys:
        cv2.fillPoly(listed, polys, 1)
        # a footprint's edge cell is laid as the building, its own fill a cell inside: one cell round each
        listed = cv2.dilate(listed, np.ones((3, 3), np.uint8))
    return (presence > 0) & (listed == 0)


def _storeys_said(stack: g.MapStack, x: float, y: float) -> str:
    """Which source gave the storeys of the footprint nearest (x, y), in a few words."""
    if not stack.footprints:
        return ""
    centres = np.array([np.asarray(p, dtype=np.float64).reshape(-1, 2).mean(axis=0) for p in stack.footprints])
    i = int(np.argmin(np.hypot(centres[:, 0] - x, centres[:, 1] - y)))
    source = _origin(stack, "buildings", float(centres[i, 0]), float(centres[i, 1])) or "the map"
    floors = np.asarray(stack.footprint_floors, dtype=np.float64)
    if len(floors) == len(stack.footprints) and np.isfinite(floors[i]):
        return explain.storeys(int(round(floors[i])), source)
    storeys, tall = _storeys_of(stack)
    return explain.storeys_from_height(float(tall[i]), int(round(storeys[i])), source)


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


def _levels(swept: _Swept, rough: np.ndarray | None = None) -> list[dict[str, int]]:
    """The places at each level, best first: the fewest clues against, then the most found. Levels with no
    place, or with nothing found, are left out. With `rough`, the places read only roughly (`_unread`), each
    level holding some says how many (`unread`)."""
    some = swept.matched > 0
    values, counts = np.unique(swept.level[some], return_counts=True)
    out: list[dict[str, int]] = []
    for v, c in zip(values[::-1], counts[::-1]):
        one = {"against": AGAINST_MAX - int(v >> 5), "matched": int(v & 31), "places": int(c)}
        if rough is not None:
            left = int((rough & some & (swept.level == v)).sum())
            if left:
                one["unread"] = left
        out.append(one)
    return out


def _unread(swept: _Swept, rounds: Sequence[_Round]) -> np.ndarray:
    """The coarse cells no fine round read though their coarse level, a bound on any camera in them, could
    match or beat the best a fine eye read: the fine budget (`FINE_EYES_MAX`, `FINE_ROUNDS`) ran out first.
    Their level is that bound, not a reading."""
    read = np.zeros(len(swept.level), dtype=bool)
    best = -1
    for r in rounds:
        assert r.eyes.up is not None
        read[r.eyes.up] = True
        some = r.swept.matched > 0
        if some.any():
            best = max(best, int(r.swept.level[some].max()))
    if not rounds:
        return read
    left = ~read & (swept.matched > 0)
    return left & (swept.level >= best) if best >= 0 else left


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
    is settled, the nearest check winning. Fine eyes are settled within CHECK_M of their coarse cell, as the
    coarse pass settled it. Returns how many checks settled something."""
    ids = {read.clue.id: i for i, read in enumerate(reads)}
    win = eyes.grid
    if not eyes.count or not checks:
        return 0
    within = CHECK_M + (eyes.parent.half if eyes.parent is not None else 0.0)
    reach = int(math.ceil(within / win.res_m))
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
        found = _lookup(eyes, (rr * win.width + cc)[inside])
        found = found[found >= 0]
        gap = np.hypot(eyes.x[found] - float(x), eyes.y[found] - float(y))
        found, gap = found[gap <= within], gap[gap <= within]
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


def _worth(reads: Sequence[_Read], met: frozenset[str] = frozenset()) -> list[dict[str, Any]]:
    """Each clue's share of the views it is found in, and what would tell more when it tells little: a line
    drawn bending, or meeting another (`met`), tells more than a straight one, and is told what is left."""
    out = []
    for r in reads:
        says = ""
        if r.share > COACH_SHARE:
            shape = r.clue.shape
            bent = r.drawn and shape is not None and shape.kind == "line" and len(shape.points) > 2 and bool(
                (found := lines.line_shape(shape.points)) and found.bends)
            says = explain.worth(_named(r.clue), r.share, bent=bent, joined=r.clue.id in met)
        out.append({"id": r.clue.id, "share": _figures(r.share), "says": says})
    return out


def _figures(share: float) -> float:
    """A share kept to three significant figures: one in a hundred thousand views is not none."""
    return float(f"{share:.3g}")


# -- the lens and the eye's height, searched ------------------------------------------------------------

#: The lenses tried when the analyst said none, degrees across the photo: a phone's main camera to its
#: ultra-wide. A panorama's span is its own: no other is tried.
LENS_TRIES = (55.0, 70.0, 85.0, 100.0)
#: The eye heights tried when the analyst said none, metres: standing, from a vehicle, from a first floor.
#: (A drone's height is always typed: the photo pane offers no unknown one.)
HEIGHT_TRIES = (1.6, 2.5, 8.0)
#: How much farther than drawn the data reads when it is not told the camera (`scale_of`).
SCALE_MOST = 6.0


@dataclass(frozen=True)
class Camera:
    """How the photo's drawn shapes were laid on the ground, for the search to try others: the lens's width
    across the photo they were read through (`fov_deg`, the middle of the range the pane read them with), its
    projection, the eye's height and what it stood on, and whether the analyst left the lens or the height
    unsaid (`search_lens`, `search_height`): the search then tries `LENS_TRIES` or the heights, as it tries
    every heading, and says per place which fitted."""

    fov_deg: float
    eye_height_m: float
    projection: str = "camera"
    eye: str = "standing"
    search_lens: bool = False
    search_height: bool = False


# Of places fitting as well, one read through a lens or height far from how the shapes were drawn loses
# FIT_PRIOR of its fit per unit of its strain (`_Fit.strain`). At one place, the lenses and heights fitting
# within FIT_TIE of its best are said tied, and whether the one given is the nearest how they were drawn
# (`_fit_tie`): the prior only breaks near-equal fits, so a true lens a little better still wins.
FIT_PRIOR = 0.002
FIT_TIE = 0.01


@dataclass(frozen=True)
class _Fit:
    """A lens and an eye height tried, and how they lay a shape drawn on the photo from the one it was drawn
    through: its points `across` times farther sideways and `ahead` times farther ahead. On flat ground a
    point below the horizon stands at height × (x, f) / its drop, so a higher eye moves it out along its ray
    and a longer lens (a larger focal f) moves it farther ahead only."""

    fov_deg: float | None
    eye_height_m: float | None
    across: float = 1.0
    ahead: float = 1.0

    @property
    def said(self) -> bool:
        return self.across == 1.0 and self.ahead == 1.0

    @property
    def strain(self) -> float:
        """How far it lays a shape from where it was drawn: the eye's height and the lens's, in log steps."""
        return abs(math.log(self.across)) + abs(math.log(self.ahead / self.across))


def _fits(camera: Camera | None) -> list[_Fit]:
    """The lenses and eye heights a search tries: the one the shapes were drawn through when the analyst said
    both, else every pair of those tried."""
    if camera is None or not (camera.search_lens or camera.search_height):
        return [_Fit(None, None)]
    panorama = camera.projection != "camera"
    lenses = LENS_TRIES if camera.search_lens and not panorama else (camera.fov_deg,)
    heights = HEIGHT_TRIES if camera.search_height else (camera.eye_height_m,)
    out = []
    for fov in lenses:
        for height in heights:
            across = height / camera.eye_height_m
            if panorama or fov == camera.fov_deg:
                # the lens it was drawn through: the eye's height alone moves a shape, out along its rays (a
                # panorama's span is its own, and no focal reads off its half)
                ahead = across
            else:
                ahead = across * math.tan(math.radians(camera.fov_deg) / 2) / math.tan(math.radians(fov) / 2)
            out.append(_Fit(fov, height, across, ahead))
    return out


def scale_of(camera: Camera | None) -> float:
    """How much farther than drawn the search may lay a shape drawn on the photo through `camera`: 1 when
    the analyst said the lens and the eye's height, else the widest of the lenses and heights it tries;
    without a camera, `SCALE_MOST`. The data reads the map that far (`data._needs`, with `reach_of`)."""
    if camera is None:
        return SCALE_MOST
    return max(max(fit.across, fit.ahead) for fit in _fits(camera))


def _laid(clue: g.Clue, fit: _Fit) -> g.Clue:
    """A clue drawn on the photo laid through another lens and eye height; any other as it is."""
    if fit.said or clue.how != "photo" or clue.shape is None:
        return clue
    points = tuple((x * fit.across, y * fit.ahead) for x, y in clue.shape.points)
    return replace(clue, shape=replace(clue.shape, points=points))


def _widest(clue: g.Clue, fits: Sequence[_Fit]) -> g.Clue:
    """A clue drawn on the photo as the coarse pass reads it when lenses or heights are tried: where it was
    drawn, its give widened to hold it wherever any of them lays it (`GIVE_BOUNDS` at most), so the coarse
    pass rules out no place one of them would keep."""
    if clue.how != "photo" or clue.shape is None or all(fit.said for fit in fits):
        return clue
    pts = np.asarray(clue.shape.points, dtype=np.float64).reshape(-1, 2)
    metres = np.maximum(np.hypot(pts[:, 0], pts[:, 1]), 1e-6)
    bearing = np.degrees(np.arctan2(pts[:, 0], pts[:, 1]))
    ratio, turn = 1.0, 0.0
    for fit in fits:
        x, y = pts[:, 0] * fit.across, pts[:, 1] * fit.ahead
        moved = np.hypot(x, y) / metres
        ratio = max(ratio, float(moved.max()), float((1.0 / np.maximum(moved, 1e-6)).max()))
        turn = max(turn, float(np.abs((np.degrees(np.arctan2(x, y)) - bearing + 180.0) % 360.0 - 180.0).max()))
    give = clue.give
    return replace(clue, give=replace(give, distance=min(GIVE_MOST[0], give.distance * ratio),
                                      angle=min(GIVE_MOST[1], give.angle + turn)))


#: The widest give the coarse pass holds a drawn clue with when lenses or heights are tried: a distance
#: factor and degrees, the routes' own bounds (api/landmarks.py `GiveIn`).
GIVE_MOST = (10.0, 45.0)


# -- the fine rescore ---------------------------------------------------------------------------


@dataclass
class _Round:
    """The cells the coarse pass kept read again on fine eyes: their sweep (each eye at the lens and eye
    height it fits best), and for each of those tried (`_Fit`) the clues read through it and the places
    checked closer that fit it best."""

    eyes: _Eyes
    swept: _Swept
    tried: list[tuple[_Fit, list[_Read], _Checked | None]]


def _fine(swept: _Swept, eyes: _Eyes, area: Sequence[tuple[float, float]], coarse: Sequence[_Read],
          read: Callable[[_Eyes, Cache, _Fit, Laid | None], list[_Read]], fits: Sequence[_Fit],
          checks: Sequence[g.Check], allowed: np.ndarray, degrees: np.ndarray, stack: g.MapStack, cache: Cache,
          lay: Callable[[np.ndarray], list[tuple[np.ndarray, Laid | None]]] | None = None) -> list[_Round]:
    """The coarse cells read again on fine eyes, best first, `FINE_EYES_MAX` fine eyes at most. The first
    round takes whole coarse levels from the top while they fit (the best cells of the top one when it alone
    does not); each next round the cells whose coarse level, never under their fine one, could still reach
    the best fine level, so no place that could beat it is left unread while the budget lasts. `lay` splits
    a round's cells into the clusters read each on its own window of the map (`_windows`), one `_Round` each."""
    k = _split(eyes)
    # as many places read closely whether lenses and heights are tried or not: shared out among them, the
    # place a drawing laid through another lens fits would be left unread
    room = FINE_EYES_MAX // (k * k)
    values = swept.level
    order = np.flatnonzero(swept.matched > 0)
    order = order[np.lexsort((-swept.strength[order], -values[order]))]
    done = np.zeros(eyes.count, dtype=bool)
    best = -1
    rounds: list[_Round] = []
    for _ in range(FINE_ROUNDS):
        todo = order[~done[order]]
        if best >= 0:
            todo = todo[values[todo] >= best]
        if not len(todo) or room <= 0:
            break
        if best < 0:
            levels, counts = np.unique(values[todo], return_counts=True)
            whole = np.cumsum(counts[::-1]) <= room
            take = int(np.cumsum(counts[::-1])[whole][-1]) if whole.any() else room
        else:
            take = room
        if take < len(todo) and values[todo[take - 1]] == values[todo[take]]:
            # a level cut short: its cells taken by how well the drawing fits them, not by where they lie
            cut = values[todo] == values[todo[take - 1]]
            tied = todo[cut]
            ranked = tied[np.argsort(-_coarse_fit(coarse, eyes, tied, allowed, degrees, stack, cache), kind="stable")]
            todo = np.concatenate([todo[:np.flatnonzero(cut)[0]], ranked, todo[np.flatnonzero(cut)[-1] + 1:]])
        cells = todo[:take]
        done[cells] = True
        room -= len(cells)
        for group, laid in (lay(cells) if lay is not None else [(cells, None)]):
            fine = _fine_eyes(eyes, group, area)
            if not fine.count:
                continue
            kept = _Layered(cache, fine.key)
            through: list[tuple[_Fit, list[_Read], _Swept]] = []
            for fit in fits:
                reads = read(fine, kept, fit, laid)
                _settled(checks, fine, reads)
                for one, wide in zip(reads, coarse):
                    # a check that settled a coarse eye settles the fine eyes in its cell the fine eyes' own leave
                    # open: a fine eye never reads better than its cell let it
                    if wide.verdict is not None and fine.up is not None:
                        own = one.verdict if one.verdict is not None else np.zeros(fine.count, dtype=np.int8)
                        one.verdict = np.where(own != 0, own, wide.verdict[fine.up]).astype(np.int8)
                through.append((fit, reads, _sweep(reads, fine.count, allowed, degrees, holds=False)))
            # each eye at the lens and eye height it fits best: the fewest against, the most found, the rarest
            keys = np.stack([fine_swept.level.astype(np.float64) * 1e6 + fine_swept.strength
                             for _, _, fine_swept in through])
            chosen = keys.argmax(axis=0)
            def best_of(name: str) -> np.ndarray:
                return np.choose(chosen, [getattr(one, name) for _, _, one in through])

            fine_swept = _Swept(best_of("matched"), best_of("against"), best_of("heading"), best_of("strength"), None,
                                through[0][2].ruled)
            tried: list[tuple[_Fit, list[_Read], _Checked | None]] = []
            top = keys.max(axis=0)
            for k, (fit, reads, own_swept) in enumerate(through):
                # the places it fits as well as any checked closer through it: how well each clue fits there
                # then tells the lenses and heights apart, as it tells places apart
                mine = replace(own_swept, matched=np.where(keys[k] == top, own_swept.matched, 0))
                checked = _checked(reads, fine, mine, allowed, degrees, stack, kept,
                                   max(POOL_FIT_MOST, POOL_PER_LEVEL // len(through))) if reads else None
                tried.append((fit, reads, checked))
            rounds.append(_Round(fine, fine_swept, tried))
            some = fine_swept.matched > 0
            if some.any():
                best = max(best, int(fine_swept.level[some].max()))
    return rounds


def _coarse_fit(reads: Sequence[_Read], eyes: _Eyes, cells: np.ndarray, allowed: np.ndarray, degrees: np.ndarray,
                stack: g.MapStack, cache: Cache) -> np.ndarray:
    """How well the drawn shapes fit the coarse eyes `cells` at the best of the headings their level holds at,
    a cheap read of what the closer check weighs (`_check`): a drawn line laid on the map's lines, the share of
    a drawn shape's samples holding, each weighed by what its clue tells. Only to choose among tied cells."""
    out = np.zeros(len(cells), dtype=np.float64)
    shaped = [read for read in reads if read.clue.seen and (read.line is not None or read.sketch is not None)]
    if not shaped or not len(cells):
        return out
    judged = _judge(reads, cells, len(cells), allowed, degrees)
    value = np.where(allowed[:, None] & ~judged.excluded, level(judged.count, judged.against), -1)
    bins, rows = np.nonzero(value == value.max(axis=0, keepdims=True))
    at, heads = cells[rows], (bins + 0.5) * BIN_DEG
    total = np.zeros(len(rows), dtype=np.float64)
    for read in shaped:
        if read.line is not None:
            own = read.view or stack
            field = cache.get(("field", read.clue.kind, read.clue.tag, read.version), lambda: _field(own, read.clue.kind))
            fit = _chamfer(field, eyes.x[at], eyes.y[at], heads[:, None], read.line, _scales(read))[0][:, 0]
        else:
            fit = _sketch_share(read, stack, eyes, at, bins, cache)
        total += read.weight * fit
    np.maximum.at(out, rows, total)
    return out


#: The window a fine pass reads round a cluster of the cells it reads again when the area's map is coarser
#: than EYE_RES_MIN_M: this far past them at least (what a fine eye reads itself rather than inherits), and as
#: far as the clues reach, WINDOW_PAD_M at most. Cells about a pad apart share a window, a cluster is cut
#: WINDOW_SIDE_M wide at most, and WINDOWS_MAX clusters a round get one, the best first: the rest are read on
#: the area's own map.
WINDOW_NEAR_M = 1_000.0
WINDOW_PAD_M = 5_000.0
WINDOW_SIDE_M = 20_000.0
WINDOWS_MAX = 6

#: A window of the map laid again at EYE_RES_MIN_M, and the token its readings are kept under (its box).
Laid = tuple[g.MapStack, str]


def _windows(window: Callable[[tuple[float, float, float, float], float], g.MapStack | None] | None,
             stack: g.MapStack, eyes: _Eyes, cells: np.ndarray, pad: float) -> list[tuple[np.ndarray, Laid | None]]:
    """A round's coarse `cells` (best first) in clusters, each with the map laid again at EYE_RES_MIN_M over
    it and `pad` metres round (`data.window`), never the whole area at once: the cells alone, read on the
    area's own map, when it is fine enough or no window is offered; the clusters past WINDOWS_MAX, and those
    whose window cannot be laid (tiles missing, too many cells), together on the area's own map."""
    if window is None or stack.grid.res_m <= EYE_RES_MIN_M or not len(cells):
        return [(cells, None)]
    out: list[tuple[np.ndarray, Laid | None]] = []
    left: list[np.ndarray] = []
    for group in _clusters(eyes, cells, pad):
        laid = _window_over(window, eyes, group, pad) if len(out) < WINDOWS_MAX else None
        if laid is None:
            left.append(group)
        else:
            out.append((group, laid))
    if left:
        out.append((np.concatenate(left), None))
    return out


def _clusters(eyes: _Eyes, cells: np.ndarray, pad: float) -> list[np.ndarray]:
    """The coarse `cells` (best first) in clusters whose windows would overlap: squares `pad` wide touching
    each other one cluster, cut in squares WINDOW_SIDE_M wide; the cluster holding the best cell first, each
    its cells in their order."""
    x, y = eyes.x[cells], eyes.y[cells]
    tile = max(pad, eyes.grid.res_m)
    col = ((x - x.min()) // tile).astype(np.int64)
    row = ((y.max() - y) // tile).astype(np.int64)
    held = np.zeros((int(row.max()) + 1, int(col.max()) + 1), np.uint8)
    held[row, col] = 1
    _, labels = cv2.connectedComponents(held, connectivity=8)
    side = max(1, int(WINDOW_SIDE_M // tile))
    wide = int(col.max()) // side + 1
    key = (labels[row, col].astype(np.int64) * (int(row.max()) // side + 1) + row // side) * wide + col // side
    _, first, inverse = np.unique(key, return_index=True, return_inverse=True)
    return [cells[inverse == k] for k in np.argsort(first)]


def _window_over(window: Callable[[tuple[float, float, float, float], float], g.MapStack | None],
                 eyes: _Eyes, group: np.ndarray, pad: float) -> Laid | None:
    """The map laid again at EYE_RES_MIN_M over the coarse cells `group` and `pad` metres round, and its
    token: None when it cannot be laid."""
    reach = eyes.grid.res_m / 2 + pad
    lat, lon = eyes.lat[group], eyes.lon[group]
    dlat = reach / (math.pi / 180.0 * 6_371_008.8)
    dlon = dlat / max(math.cos(math.radians(float(lat.mean()))), 1e-6)
    box = (round(float(lat.min()) - dlat, 6), round(float(lon.min()) - dlon, 6),
           round(float(lat.max()) + dlat, 6), round(float(lon.max()) + dlon, 6))
    try:
        laid = window(box, EYE_RES_MIN_M)
    except ValueError:
        return None
    return (laid, f"{box} {EYE_RES_MIN_M:g}") if laid is not None else None


def _fit_tie(j: int, x: np.ndarray, y: np.ndarray, matched: np.ndarray, against: np.ndarray, fit_of: np.ndarray,
             strained: np.ndarray, tried: Sequence[tuple[float | None, float | None]]) -> tuple[bool, bool]:
    """Of the places checked closer, whether other lenses or eye heights (`tried`, per row) fit within
    FIT_TIE of the best fit at the place of row `j`, as many found and against, and whether `j`'s is the
    nearest how the shapes were drawn (the least `strained`) of them."""
    here = np.flatnonzero((np.hypot(x - x[j], y - y[j]) < SPREAD_M / 6) & (matched == matched[j])
                          & (against == against[j]))
    near = here[fit_of[here] >= fit_of[here].max() - FIT_TIE]
    tied = len({tried[i] for i in near} | {tried[j]}) > 1
    return tied, bool(strained[j] <= strained[near].min(initial=strained[j]) + 1e-9)


def _settled_cells(swept: _Swept, eyes: _Eyes, rounds: Sequence[_Round]) -> _Swept:
    """The coarse sweep with every cell read again on fine eyes set to its best fine eye: the levels, the heat
    and the ranks say what the fine eyes found, the rest of the area what the coarse pass let stand."""
    matched, against = swept.matched.copy(), swept.against.copy()
    heading, strength = swept.heading.copy(), swept.strength.copy()
    for r in rounds:
        fine = r.swept
        up = r.eyes.up
        assert up is not None
        # the best fine eye of each cell written last
        order = np.lexsort((fine.strength, fine.level))
        cells = up[order]
        matched[cells] = fine.matched[order]
        against[cells] = fine.against[order]
        heading[cells] = fine.heading[order]
        strength[cells] = fine.strength[order]
    return _Swept(matched, against, heading, strength, swept.without, swept.ruled)


def score(stack: g.MapStack, area: Sequence[tuple[float, float]], clues: Sequence[g.Clue], *,
          facing: Sequence[str] | None = None, cache: Cache | None = None,
          checks: Sequence[g.Check] = (), tags: Mapping[tuple[str, str], tag_views.View] | None = None,
          camera: Camera | None = None,
          window: Callable[[tuple[float, float, float, float], float], g.MapStack | None] | None = None,
          ) -> dict[str, Any]:
    """Rank the places in `area` by how few `clues` the map holds against them, then how many it shows
    where the photo puts them.

    `area` is a polygon of (lat, lon) corners, `facing` Find's compass words (n, ne, ...) the camera may
    have faced, `cache` the readings kept for this map (`Cache`), `checks` the analyst's own looks at the
    imagery, `tags` what each tag a clue names reads, by tag and kind (`tags.view`), `camera` how the shapes
    drawn on the photo were laid and whether the lens or the eye's height are to be searched (`Camera`),
    `window` how to lay the map again at 25 m over a box (south, west, north, east) when the area's own is
    coarser (`data.window`). Returns the Result JSON of the plan.
    """
    started = time.monotonic()
    if len(area) < 3:
        raise ValueError("an area needs three corners at least")
    cache = cache if cache is not None else Cache()
    with cache.lock:
        cache.bind(stack)
        return _score(stack, area, clues, facing, checks, cache, started, tags or {}, camera, window)


def _score(stack: g.MapStack, area: Sequence[tuple[float, float]], clues: Sequence[g.Clue],
           facing: Sequence[str] | None, checks: Sequence[g.Check], cache: Cache, started: float,
           views: Mapping[tuple[str, str], tag_views.View], camera: Camera | None = None,
           window: Callable[[tuple[float, float, float, float], float], g.MapStack | None] | None = None,
           ) -> dict[str, Any]:
    unknown = [clue.kind for clue in clues if clue.kind not in g.KINDS]
    if unknown:
        raise ValueError(f"unknown kind {unknown[0]!r}")
    untold = [clue.tag for clue in clues if clue.tag is not None and (clue.tag, clue.kind) not in views]
    if untold:
        raise ValueError(f"no map was read for the tag {untold[0]!r}")
    whole = cache.get(("eyes", tuple((float(a), float(o)) for a, o in area)), lambda: _eyes(stack, area))
    fits = _fits(camera)
    searched = not all(fit.said for fit in fits)
    eyes = _coarse(whole, stack, any_part=searched)
    degrees, allowed = _allowed(facing)

    def own(clue: g.Clue, base: Cache = cache) -> tuple[g.MapStack, Cache]:
        """The stack a clue reads and the cache its readings are kept in: a tagged one's apart, and a
        building's whose storeys or height are said (`_storeys_view`)."""
        if clue.tag is None and (clue.floors is not None or clue.height_m is not None):
            view = cache.get(("storeys", clue.floors, clue.height_m),
                             lambda: _storeys_view(stack, clue.floors, clue.height_m))
            return view, base.scoped((None, clue.kind, _storeys_version(clue)))
        if clue.tag is None:
            return stack, base
        view = views[(clue.tag, clue.kind)]
        return view.stack, base.scoped((clue.tag, clue.kind, view.version))

    # a clue whose kind the map data was not loaded for can tell nothing: said so, and left out of the count
    def loads(clue: g.Clue) -> bool:
        version = views[(clue.tag, clue.kind)].version if clue.tag is not None else ""
        return bool(cache.get(("loaded", clue.kind, clue.tag, version), lambda: _loaded(own(clue)[0], clue.kind)))

    loaded = {(clue.kind, clue.tag): loads(clue) for clue in clues}
    scored = [clue for clue in clues if loaded[(clue.kind, clue.tag)]]
    unloaded = [clue for clue in clues if not loaded[(clue.kind, clue.tag)]]

    def read(clue: g.Clue, meets: Mapping[str, Sequence[Joint]], on: _Eyes | None = None,
             base: Cache = cache, laid: Laid | None = None) -> _Read:
        where, kept = own(clue, base)
        if laid is not None and where is stack:
            # fine eyes over a coarse map: the map laid again at 25 m round them, what they inherit off the
            # area's own; its readings kept under its box, so the next search over it finds them
            window_of, version = laid[0], f"window {laid[1]}"
            found = _read(window_of, on or eyes, clue, base.scoped((None, clue.kind, version)),
                          meets.get(clue.id, ()), coarse=(stack, base))
            found.view, found.version = window_of, version
            return found
        found = _read(where, on or eyes, clue, kept, meets.get(clue.id, ()))
        if clue.tag is not None:
            found.view = where
            found.version = views[(clue.tag, clue.kind)].version
        elif where is not stack:
            found.view = where
            found.version = _storeys_version(clue)
            # a building whose source says neither its storeys nor its height may be the one: within reach
            # of one, a miss is unknown, never against
            unlisted = cache.get(("unlisted",), lambda: _unlisted(stack))
            unsaid = base.get(("unsaid", clue.floors, clue.height_m, (on or eyes).key, found.near, found.far),
                               lambda: _unsaid_near(stack, on or eyes, clue, found.near, found.far, unlisted))
            found.trusted = found.trusted & ~unsaid
        return found

    # the clues read in this thread, their mirrors beside it (two threads, as the sweeps below), clue by clue
    # in step, so what both read off the map is made once and still in the cache; where drawn lines meet,
    # each with the junction (`_joints_of`), its mirror with the mirrored one. With lenses or heights tried,
    # the coarse pass holds a shape drawn on the photo wherever any of them lays it (`_widest`)
    widest = [_widest(clue, fits) for clue in scored]
    (meets, met), mirror_meets = _junctions(widest), _joints_of([clue.mirrored() for clue in widest])
    if searched:
        # the lenses and heights tried turn a drawn junction's arms and bends apart: the fine eyes hold them,
        # each laying its own
        meets, mirror_meets = {}, {}
    with ThreadPoolExecutor(max_workers=1) as beside:
        mirror_reads = beside.submit(lambda: [read(clue.mirrored(), mirror_meets) for clue in widest])
        reads = [read(clue, meets) for clue in widest]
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
        coarse_swept = _sweep(reads, eyes.count, allowed, degrees, holds=True)
        mirror_swept = mirror_run.result()
        plain = plain_run.result() if plain_run is not None else coarse_swept

    # the cells the coarse pass kept, read again on fine eyes: the levels, the heat and the places given are
    # theirs where they were read, the coarse pass's elsewhere
    def read_fine(fine: _Eyes, kept: Cache, fit: _Fit, window_of: Laid | None) -> list[_Read]:
        laid = [_laid(clue, fit) for clue in scored]
        joined = _joints_of(laid) if not fit.said else meets_said
        out = [read(clue, joined, fine, kept, window_of) for clue in laid]
        for one, coarse in zip(out, reads):
            one.share, one.weight = coarse.share, coarse.weight  # what a clue tells is the whole area's
        return out

    meets_said = meets if all(fit.said for fit in fits) else _joints_of(scored)
    pad = min(max(WINDOW_NEAR_M, reach_of(scored)), WINDOW_PAD_M)
    rounds = _fine(coarse_swept, eyes, area, reads, read_fine, fits, checks, allowed, degrees, stack, cache,
                   lambda cells: _windows(window, stack, eyes, cells, pad)) if n else []
    swept = _settled_cells(coarse_swept, eyes, rounds)

    spots: list[dict[str, Any]] = []
    all_but_one: list[dict[str, Any]] = []
    # every place checked closer, of every round, each through the lens and eye height it fits best
    picked = [(r, fit, kept_reads, ch, i) for r in rounds for fit, kept_reads, ch in r.tried if ch is not None
              for i in range(len(ch.eyes))]
    if picked:
        matched = np.array([ch.matched[i] for _, _, _, ch, i in picked])
        against = np.array([ch.against[i] for _, _, _, ch, i in picked])
        fit_of = np.array([ch.fit[i] for _, _, _, ch, i in picked])
        # a lens or a height far from how the shapes were drawn has to fit better than noise to win
        strained = np.array([fit.strain for _, fit, _, _, _ in picked])
        fit_said = fit_of - FIT_PRIOR * strained
        strength = np.array([r.swept.strength[ch.eyes[i]] for r, _, _, ch, i in picked])
        x = np.array([r.eyes.x[ch.eyes[i]] for r, _, _, ch, i in picked])
        y = np.array([r.eyes.y[ch.eyes[i]] for r, _, _, ch, i in picked])
        rank = np.lexsort((-strength, -fit_said, -matched, against))
        best = _spread(x, y, rank[matched[rank] > 0], SPREAD_M, SPOTS_MAX)

        def at(j: int) -> tuple[_Round, _Fit, list[_Read], _Checked, int, int]:
            r, fit, kept_reads, ch, i = picked[j]
            return r, fit, kept_reads, ch, i, int(ch.eyes[i])

        def cell(r: _Round, eye: int) -> int:
            assert r.eyes.up is not None
            return int(r.eyes.up[eye])

        holds = [
            _ranks_without(coarse_swept, eyes, c, [
                (cell(r, eye), int(level(int(ch.matched[i]) - int(ch.ok[i, c]),
                                         int(ch.against[i]) - int(ch.no[i, c]))))
                for r, _, _, ch, i, eye in map(at, best)
            ])
            for c in range(n)
        ]
        for k, j in enumerate(best):
            r, fit, kept_reads, ch, i, eye = at(j)
            ex, ey = float(r.eyes.x[eye]), float(r.eyes.y[eye])
            heading = int(ch.heading[i])
            reports = [
                _report(one, stack, eye, ex, ey, heading, int(ch.bin[i]), bool(ch.ok[i, c]), bool(ch.no[i, c]),
                        float(ch.clue_fit[i, c]), float(ch.off_m[i, c]))
                for c, one in enumerate(kept_reads)
            ]
            _angles(kept_reads, reports)
            reports = _in_order(clues, reports, unloaded, heading, views)
            spot = {
                "lat": round(float(r.eyes.lat[eye]), 6), "lon": round(float(r.eyes.lon[eye]), 6),
                "heading": heading, "matched": int(ch.matched[i]), "against": int(ch.against[i]),
                "of": n, "clues": reports,
                "holds": [{"id": reads[c].clue.id, "rank_without": holds[c][k]} for c in range(n)],
            }
            if fit.fov_deg is not None and fit.eye_height_m is not None:
                # what the search read the lens and the eye's height as, there, and whether others fitted
                # about as well (the one nearest how the shapes were drawn is given then)
                tied_fits, nearest = _fit_tie(j, x, y, matched, against, fit_of, strained,
                                              [(f.fov_deg, f.eye_height_m) for _, f, _, _, _ in picked])
                spot["fitted"] = {"fov_deg": fit.fov_deg, "eye_height_m": fit.eye_height_m, "tied": tied_fits,
                                  "says": explain.fitted(fit.fov_deg, fit.eye_height_m, tied_fits, nearest)}
            spots.append(spot)
        if n >= 2:
            near_all = rank[matched[rank] == n - 1]
            for j in _spread(x, y, near_all, SPREAD_M, SPOTS_MAX):
                r, _, _, ch, i, eye = at(j)
                missing = int(np.flatnonzero(~ch.ok[i])[0])
                all_but_one.append({
                    "lat": round(float(r.eyes.lat[eye]), 6), "lon": round(float(r.eyes.lon[eye]), 6),
                    "heading": int(ch.heading[i]), "missing": reads[missing].clue.id,
                    "state": "against" if ch.no[i, missing] else "unknown",
                })

    # the places the fine rescore had no room left for, though their coarse level could match its best: each
    # level says how many of its places stand at their coarse level alone, a bound and not a reading
    rough = _unread(swept, rounds)
    levels = _levels(swept, rough)
    # the best level may hold more places than are given: how many, and how many of them are shown
    tied: dict[str, Any] | None = None
    if levels:
        top_level = levels[0]
        shown = sum(1 for spot in spots
                    if (spot["matched"], spot["against"]) == (top_level["matched"], top_level["against"]))
        tied = {**top_level, "shown": shown,
                "says": explain.tied(n, top_level["matched"], top_level["against"], top_level["places"], shown,
                                     top_level.get("unread", 0))}
    left = int(rough.sum())
    mirror_levels = _levels(mirror_swept)
    says = ""
    plain_levels = _levels(plain)
    if plain_levels:
        top = plain_levels[0]
        line = level(top["matched"], top["against"])
        mirror_places = int(((mirror_swept.level >= line) & (mirror_swept.matched > 0)).sum())
        says = explain.mirror(n, top["matched"], top["places"], mirror_places)
    return {
        "of": n,
        "heat": _heat(eyes, swept),
        "levels": levels,
        "tied": tied,
        "unread": {"places": left, "says": explain.unread(left)} if left else None,
        "spots": spots,
        "all_but_one": all_but_one,
        "mirror": {"levels": mirror_levels, "says": says},
        "thin": [],  # the API fills it from the map's coverage (coverage.thin_lines)
        "ruled_out": [{"id": r.clue.id, "places": int(swept.ruled[i])} for i, r in enumerate(reads) if r.rules],
        "weak": [{"id": r.clue.id, "share": round(r.share, 2), "says": explain.weak(_named(r.clue), r.share)}
                 for r in reads if r.share > WEAK_SHARE],
        "worth": _worth(reads, met),
        "unloaded": [{"id": clue.id, "says": _unloaded_says(clue, views)} for clue in unloaded],
        "checks_used": used,
        "credits": list(stack.credits),
        "missing": list(stack.missing),
        # the kinds a big area's coarser detail left out round it: unknown there, never against
        "dropped": sorted(getattr(stack, "dropped", ())),
        "took_s": round(time.monotonic() - started, 2),
    }
