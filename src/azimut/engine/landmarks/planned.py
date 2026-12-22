"""A plan drawn from memory, found on the map: a ground photo's scene imagined from above.

The analyst draws, on a sheet with a scale, the ground a photo shows as it would lie seen from above: the
road under the feet, the ones ahead, the houses, the minaret, the camera's place in the middle and the way
it faced up. Such a plan is wrong in a way of its own. Left and right are nearly right; distances are all
too long or too short by one factor of the hand's, the more so far away; and yet things keep their places
beside each other, since a hand draws a crossroads as a crossroads. So the search lays the **whole plan at
once** and asks what the simplest distortion is that brings all of it onto the map, where the search from
the ground (`score`) lets each clue move by itself, and the one from above (`above`) lets nothing move.

**The layers.** Each thing reads the map through layers of its own (`_Layers`): a line kind its
centrelines by the way they run (`DIRS` ways out of a half turn, each with its neighbours), roads also
where they meet (`score._line_crossings`); houses by their middles in three sizes, each with the sizes
beside it, since a size is a guess too; what stands alone (a minaret, a pylon) its points; a wood, a field
or a lake what the map covers with it. A cell of a layer says how many metres off the nearest one lies.

**Coarse.** Every place the camera may have stood (the cells of the area, those on a road when the
analyst stands on one, `EYES_MOST` at the most) is read at every turn (`TURN_DEG`) and at `SCALES` steps
of the hand's factor either way. A thing's closeness falls off with metres (`SIGMAS`, wider with its
distance), and each may stand a step or two nearer or farther than the rest. What each says weighs by how
rare it is over the area, as the search from above does. The best `SHORT` places go on.

**Closer.** Each is then moved a little, from a blurred look to a sharp one (`GRIDS`): the camera by a few
metres, the turn, the factor, and how much more it is off far away than near. A pose is worth what is
still off once laid, in units of what a hand is off (`OFF_M` and `OFF_SHARE` of the distance), and what the
distortion itself took (`SCALE_SD`, `SLOPE_SD`). A thing farther off than `FAR` units is taken for missing
and costs no more; where the map is thin for its kind, or the analyst said it may be missing, much less.

**The answer** has the shape of `score.score`'s, so the map and the cards read it alike, with `plan` true:
the places are ranked by how well the plan lies, never by a count, and `tied` says how many lie about as
well as the best. Each spot says of each thing whether the map has it there, and how the plan was off.

**Measured** with `scripts/landmarks_plan_bench.py`: plans of real places, distorted as a hand does, each
searched over 4 by 4 km. Over 13 places of five kinds of ground nothing was set on (villages near Taiz,
Sana'a, Mannheim, Darfur's tracks, the Landes), a careful hand (distances a tenth off, bearings 3 degrees)
had its place first 5 times and among the first five 7 times, a usual one (a quarter off, 6 degrees) 3 and
4 times; the search from the ground, given the same plans, 0 and 1, then 1 and 1. Dense towns are the
hardest: a few straight streets and houses fit everywhere, and a minaret or a bend tells more. A search of
that size takes 15 s on two threads and 0.5 GB at the most.
"""

from __future__ import annotations

import base64
import math
import time
from collections.abc import Callable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from . import explain, lines
from . import grid as g
from . import tags as tag_views
from .score import (
    CHECK_M,
    CHECKED,
    KNOWN_HIGH,
    SPOTS_MAX,
    _allowed,
    _line_crossings,
    _loaded,
    _named,
    _origin,
    _state,
    _unloaded_says,
)

THREADS = 2
# The ways a line may run, out of a half turn, and the houses' sizes (square metres of their outline).
DIRS = 12
DIR_DEG = 180.0 / DIRS
HOUSE_SIZES = (90.0, 350.0)
# A drawn outline of buildings larger than this is a block of them, read as ground they cover.
BLOCK_M2 = 2500.0
LINE_KINDS = frozenset({"road", "rail", "water"})
# The coarse look: its cell over an area of CELL_KM2 or less (wider in proportion past it, CELL_MOST_M at
# the most), the turns tried, the steps of the hand's factor either way and how much one is, and how many
# steps beside the rest one thing may stand, at what cost a step.
CELL_M, CELL_KM2, CELL_MOST_M = 8.0, 25.0, 32.0
EYES_MOST = 45_000
EYES_AT_ONCE = 6_000
TURN_DEG = 6.0
TURNS = round(360 / TURN_DEG)
STEP = 2**0.25
SCALES = 4
DEVIATES, DEVIATES_LOOSE = 2, 6
DEVIATION_COST = 0.05
SCALE_COST = 0.12
# How far off, metres, a thing still counts, by how far from the eye it is drawn.
SIGMAS = (9.0, 18.0, 36.0, 72.0, 150.0)
SIGMA_TO = np.array([60.0, 160.0, 400.0, 900.0])
# A line is read at this many points along it, one in COARSE_EVERY of them by the coarse look.
SAMPLES = 18
COARSE_EVERY = 2
MISS = 0.25
# The closer look: the places it reads, its cell, and what a hand is off once the plan is laid.
SHORT = 600
FINE_M, FINE_CELLS = 4.0, 150_000_000
OFF_M, OFF_SHARE, FAR = 4.0, 0.09, 3.0
SCALE_SD, SLOPE_SD = 0.30, 0.18
# A clicked thing's distance was picked from a band, not drawn: it is this loose (natural log).
LOOSE_SD = 0.7
LOOSE_TRIES = np.linspace(-1.4, 1.4, 9)
# What a miss costs where the map holds nothing of its kind, and for a thing said maybe not mapped.
THIN_MISS, MAYBE_MISS = 0.45, 0.35
FOUND_Z = 1.6
SPREAD_M = 60.0
# Places whose plan lies within TIED of the best's fit lie about as well; the heat's tiers by how far off.
TIED = 1.0
TIERS = (1.0, 2.5, 5.0)
D = math.radians
# Each round: how blurred it looks, then the moves tried (metres east and north, turn, factor, slope).
GRIDS: tuple[tuple[float, tuple[Sequence[float], ...]], ...] = (
    (3.0, ((-9, 0, 9), (-9, 0, 9), (D(-5), D(-2.5), 0, D(2.5), D(5)), (-0.24, -0.12, 0, 0.12, 0.24), (-0.2, 0, 0.2))),
    (1.6, ((-5, 0, 5), (-5, 0, 5), (D(-2), 0, D(2)), (-0.07, 0, 0.07), (-0.1, 0, 0.1))),
    (1.0, ((-3, 0, 3), (-3, 0, 3), (D(-1), 0, D(1)), (-0.04, 0, 0.04), (-0.05, 0, 0.05))),
    (1.0, ((-2, 0, 2), (-2, 0, 2), (D(-0.7), 0, D(0.7)), (-0.02, 0, 0.02), (0,))),
)


# -- what the plan holds ----------------------------------------------------------------------------------


@dataclass
class _Thing:
    """One thing of the plan as it is looked for: points in the eye's frame, the layer each reads, how much
    it weighs in the coarse look and how many looks it is worth in the closer one."""

    clue: g.Clue | None
    points: np.ndarray
    form: str
    first: int
    weight: float
    looks: float
    #: The way the line runs at each point, degrees, for a line; none for what has no way.
    runs: np.ndarray | None = None
    loose: bool = False
    on_eye: bool = False

    @property
    def middle(self) -> np.ndarray:
        return self.points[len(self.points) // 2]


#: What each form weighs in the coarse look, and how many looks it is worth in the closer one.
WORTH = {"line": (1.0, 3.0), "house": (0.6, 1.0), "point": (0.8, 2.0), "ground": (0.6, 2.0), "joint": (0.8, 1.5)}


def _area(ring: np.ndarray) -> float:
    return 0.5 * abs(float(np.dot(ring[:, 0], np.roll(ring[:, 1], 1)) - np.dot(ring[:, 1], np.roll(ring[:, 0], 1))))


def _size(area: float) -> int:
    return int(np.searchsorted(HOUSE_SIZES, area))


def _sampled(points: np.ndarray, count: int) -> tuple[np.ndarray, np.ndarray]:
    """`count` points evenly along a line, and the way it runs at each, degrees."""
    steps = np.diff(points, axis=0)
    size = np.hypot(steps[:, 0], steps[:, 1])
    along = np.concatenate([[0.0], np.cumsum(size)])
    at = (np.arange(count) + 0.5) * along[-1] / count
    i = np.clip(np.searchsorted(along, at, side="right") - 1, 0, len(size) - 1)
    share = (at - along[i]) / np.maximum(size[i], 1e-9)
    return points[i] + steps[i] * share[:, None], np.degrees(np.arctan2(steps[i, 0], steps[i, 1]))


def _inside(ring: np.ndarray) -> np.ndarray:
    """A few points inside an outline: its middle, and half way to its corners, eight at the most."""
    middle = ring.mean(axis=0)
    corners = ring[np.linspace(0, len(ring) - 1, min(8, len(ring))).astype(int)]
    return np.concatenate([[middle], middle + (corners - middle) * 0.55])


def _things(clues: Sequence[g.Clue], layers: _Layers) -> list[_Thing]:
    out: list[_Thing] = []

    def add(clue: g.Clue | None, points: np.ndarray, form: str, first: int, **more: Any) -> None:
        out.append(_Thing(clue, points, form, first, *WORTH[form], **more))

    for clue in clues:
        shape = clue.shape
        if clue.how == "click" or shape is None:
            # clicked on the photo: its way is known, its distance a band
            start, end = clue.span()
            near, far = clue.reach() if clue.distance_m is None else (clue.distance_m, clue.distance_m)
            metres = clue.distance_m or max(30.0, math.sqrt(max(near, 30.0) * max(far, 30.0)))
            way = math.radians((start + end) / 2)
            points = np.array([[math.sin(way) * metres, math.cos(way) * metres]])
            form, first = layers.standing(clue)
            add(clue, points, form, first, loose=clue.distance_m is None)
            continue
        points = np.asarray(shape.points, dtype=np.float64).reshape(-1, 2)
        if len(points) < 2:
            form, first = layers.standing(clue)
            add(clue, points[:1], form, first)
        elif clue.kind in LINE_KINDS and shape.kind == "line":
            sampled, runs = _sampled(points, SAMPLES)
            add(clue, sampled, "line", layers.lines(clue), runs=runs, on_eye=clue.on_eye)
        elif shape.kind == "line":
            add(clue, _sampled(points, 6)[0], "ground", layers.ground(clue))
        elif clue.kind == "buildings" and _area(points) <= BLOCK_M2:
            add(clue, points.mean(axis=0, keepdims=True), "house", layers.houses(clue) + _size(_area(points)))
        elif clue.kind in g.POINT_KINDS:
            form, first = layers.standing(clue)
            add(clue, points.mean(axis=0, keepdims=True), form, first)
        else:
            add(clue, _inside(points), "ground", layers.ground(clue))
    # where two drawn roads meet the map must have a crossroads: no clue of the analyst's, but it tells most
    for tag in dict.fromkeys(clue.tag for clue in clues if clue.kind == "road"):
        drawn = [clue for clue in clues if clue.kind == "road" and clue.tag == tag and clue.seen and clue.mapped != "maybe"
                 and clue.shape is not None and clue.shape.kind == "line"]
        met = lines.find_junctions([clue.shape.points for clue in drawn if clue.shape is not None]) if len(drawn) > 1 else []
        for junction in met:
            if junction.kind != "end":
                add(None, np.asarray([junction.at], dtype=np.float64), "joint", layers.joints(drawn[0]))
    return out


# -- what the map holds -----------------------------------------------------------------------------------


@dataclass
class _Layers:
    """The layers of the map a plan reads, asked for thing by thing, then painted over a box at a cell."""

    stack: g.MapStack
    views: Mapping[tuple[str, str], tag_views.View]
    made: dict[tuple[str, str, str | None], tuple[int, Callable[[np.ndarray, _Box], None]]] = field(default_factory=dict)
    count: int = 0

    def of(self, clue: g.Clue) -> g.MapStack:
        return self.views[(clue.tag, clue.kind)].stack if clue.tag is not None else self.stack

    def _ask(self, form: str, clue: g.Clue, size: int, paint: Callable[[np.ndarray, _Box], None]) -> int:
        key = (form, clue.kind, clue.tag)
        if key not in self.made:
            self.made[key] = (self.count, paint)
            self.count += size
        return self.made[key][0]

    def lines(self, clue: g.Clue) -> int:
        stack, kind = self.of(clue), clue.kind
        return self._ask("lines", clue, DIRS, lambda out, box: _paint_lines(out, box, _centrelines(stack, kind)))

    def joints(self, clue: g.Clue) -> int:
        stack, kind = self.of(clue), clue.kind

        def paint(out: np.ndarray, box: _Box) -> None:
            found = _line_crossings(_centrelines(stack, kind))
            box.dots(out[0], np.stack([found.x, found.y], axis=1))

        return self._ask("joints", clue, 1, paint)

    def houses(self, clue: g.Clue) -> int:
        prints = self.of(clue).footprints

        def paint(out: np.ndarray, box: _Box) -> None:
            if not prints:
                return
            rings = [np.asarray(ring, dtype=np.float64).reshape(-1, 2) for ring in prints]
            middles = np.array([ring.mean(axis=0) for ring in rings])
            sizes = np.array([_size(_area(ring)) for ring in rings])
            plain = np.zeros_like(out)
            for size in range(3):
                box.dots(plain[size], middles[sizes == size])
            for size in range(3):
                for beside in range(max(0, size - 1), min(3, size + 2)):
                    out[size] |= plain[beside]

        return self._ask("houses", clue, 3, paint)

    def ground(self, clue: g.Clue) -> int:
        stack, kind = self.of(clue), clue.kind

        def paint(out: np.ndarray, box: _Box) -> None:
            layer = stack.presence.get(kind)
            if layer is not None and np.any(layer):
                # a road or a stream covers a small share of the cells it crosses
                box.cells(out[0], np.asarray(layer) >= (0.05 if kind in LINE_KINDS else 0.3), stack.grid)

        return self._ask("ground", clue, 1, paint)

    def standing(self, clue: g.Clue) -> tuple[str, int]:
        """What stands as a point: the map's points of it, a house's middle, else the ground it covers."""
        stack = self.of(clue)
        if clue.kind == "buildings" and stack.footprints:
            return "house", self.houses(clue) + 1
        points = stack.points.get(clue.kind)
        if points is None or not len(points):
            return "ground", self.ground(clue)
        return "point", self._ask("points", clue, 1, lambda out, box: box.dots(out[0], np.asarray(points)))

    def paint(self, box: _Box) -> np.ndarray:
        """Every layer over a box: 1 where the map holds the thing."""
        out = np.zeros((self.count, box.height, box.width), np.uint8)
        starts = sorted(first for first, _ in self.made.values()) + [self.count]
        for first, paint in self.made.values():
            paint(out[first:starts[starts.index(first) + 1]], box)
        return out


@dataclass(frozen=True)
class _Box:
    """The ground read, in square cells: its west and north edges, metres."""

    x0: float
    top: float
    cell: float
    width: int
    height: int

    @classmethod
    def over(cls, x0: float, y0: float, x1: float, y1: float, cell: float) -> _Box:
        return cls(x0, y1, cell, max(1, math.ceil((x1 - x0) / cell)), max(1, math.ceil((y1 - y0) / cell)))

    def dots(self, out: np.ndarray, points: np.ndarray) -> None:
        if not len(points):
            return
        col = np.floor((points[:, 0] - self.x0) / self.cell).astype(np.int64)
        row = np.floor((self.top - points[:, 1]) / self.cell).astype(np.int64)
        ok = (col >= 0) & (col < self.width) & (row >= 0) & (row < self.height)
        out[row[ok], col[ok]] = 1

    def cells(self, out: np.ndarray, mask: np.ndarray, grid: g.Grid) -> None:
        """A mask of the map's own cells, read at this box's."""
        x = self.x0 + (np.arange(self.width) + 0.5) * self.cell
        y = self.top - (np.arange(self.height) + 0.5) * self.cell
        col, _ = grid.cell(x, np.zeros_like(x))
        _, row = grid.cell(np.zeros_like(y), y)
        col, row = np.floor(col).astype(np.int64), np.floor(row).astype(np.int64)
        c, r = (col >= 0) & (col < mask.shape[1]), (row >= 0) & (row < mask.shape[0])
        out[np.ix_(r, c)] = mask[np.ix_(row[r], col[c])]


def _centrelines(stack: g.MapStack, kind: str) -> list[np.ndarray]:
    """A line kind as the map draws it: its centrelines, those seen from space with them, and for water the
    shores of what it covers, which a drawn river bank or beach follows."""
    out = [np.asarray(one, dtype=np.float64).reshape(-1, 2)
           for one in (*stack.lines.get(kind, ()), *stack.detected.get(kind, ())) if len(one) >= 2]
    layer = stack.presence.get(kind)
    if (kind == "water" or not out) and layer is not None and np.any(layer):
        grid = stack.grid
        rings, _ = cv2.findContours((np.asarray(layer) >= 0.5).astype(np.uint8), cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        for ring in rings:
            cells = ring.reshape(-1, 2).astype(np.float64) + 0.5
            if len(cells) >= 4:
                closed = np.concatenate([cells, cells[:1]])
                out.append(np.stack([grid.x0 + closed[:, 0] * grid.res_m, grid.top - closed[:, 1] * grid.res_m], axis=1))
    return out


def _paint_lines(out: np.ndarray, box: _Box, parts: Sequence[np.ndarray]) -> None:
    """Lines by the way they run, each way with the ways beside it."""
    x1, y0 = box.x0 + box.width * box.cell, box.top - box.height * box.cell
    by_way: list[list[np.ndarray]] = [[] for _ in range(DIRS)]
    for line in parts:
        if line[:, 0].max() < box.x0 or line[:, 0].min() > x1 or line[:, 1].max() < y0 or line[:, 1].min() > box.top:
            continue
        at = np.stack([(line[:, 0] - box.x0) / box.cell, (box.top - line[:, 1]) / box.cell], axis=1)
        px = np.round((at - 0.5) * 8).astype(np.int32)
        steps = np.diff(line, axis=0)
        way = (np.degrees(np.arctan2(steps[:, 0], steps[:, 1])) % 180.0 / DIR_DEG).astype(int) % DIRS
        for i, w in enumerate(way):
            by_way[w].append(px[i:i + 2].reshape(-1, 1, 2))
    plain = np.zeros_like(out)
    for w, group in enumerate(by_way):
        if group:
            cv2.polylines(plain[w], group, False, 1, 1, cv2.LINE_8, 3)
    for w in range(DIRS):
        out[w] = plain[w] | plain[(w + 1) % DIRS] | plain[(w - 1) % DIRS]


def _away(masks: np.ndarray, cell: float) -> np.ndarray:
    """Metres from each cell to the nearest one its layer holds, 255 at the most."""
    out = np.full(masks.shape, 255, np.uint8)
    for i, mask in enumerate(masks):
        if mask.any():
            metres = cv2.distanceTransform(1 - mask, cv2.DIST_L2, 5) * cell
            out[i] = np.minimum(metres, 255).astype(np.uint8)
    return out


# -- the coarse look ---------------------------------------------------------------------------------------


@dataclass
class _Short:
    """The places the coarse look keeps: (n, 5) x, y, turn (radians), factor and slope (natural logs)."""

    poses: np.ndarray
    shares: list[float]
    eyes: int
    box: _Box


def _coarse(area: np.ndarray, things: Sequence[_Thing], layers: _Layers, allowed: np.ndarray, reach: float) -> _Short:
    (ax0, ay0), (ax1, ay1) = area.min(axis=0), area.max(axis=0)
    km2 = _area(area) / 1e6
    cell = min(CELL_MOST_M, CELL_M * max(1.0, math.sqrt(km2 / CELL_KM2)))
    margin = min(3000.0, reach * 1.6) + 4 * cell
    box = _Box.over(ax0 - margin, ay0 - margin, ax1 + margin, ay1 + margin, cell)
    masks = layers.paint(box)
    inside = np.zeros((box.height, box.width), np.uint8)
    corners = np.stack([(area[:, 0] - box.x0) / cell, (box.top - area[:, 1]) / cell], axis=1)
    cv2.fillPoly(inside, [np.round(corners).astype(np.int32).reshape(-1, 1, 2)], 1)
    for thing in things:
        if thing.on_eye:
            under = masks[thing.first:thing.first + DIRS].any(axis=0).astype(np.uint8)
            inside = inside & np.asarray(cv2.dilate(under, np.ones((3, 3), np.uint8)), dtype=np.uint8)
    flat = np.flatnonzero(inside)
    flat = flat[::max(1, math.ceil(len(flat) / EYES_MOST))]
    turns = np.array([t for t in range(TURNS) if allowed[round(t * TURN_DEG) % 360]])
    if not len(flat) or not len(turns):
        return _Short(np.zeros((0, 5)), [0.0] * len(things), 0, box)
    away = _away(masks, cell).astype(np.float32)
    del masks
    near = np.stack([np.round(200 * np.exp(-0.5 * (away / max(s, 1.1 * cell)) ** 2)).astype(np.uint8) for s in SIGMAS])
    del away
    near = near.reshape(len(SIGMAS), layers.count, -1)
    row, col = flat // box.width, flat % box.width

    def read(thing: _Thing, r: np.ndarray, c: np.ndarray) -> np.ndarray:
        """How close the map holds a thing, 0 to 1, by the whole plan's factor, the turn and the eye."""
        own = DEVIATES_LOOSE if thing.loose else 0 if thing.on_eye else DEVIATES
        every = slice(COARSE_EVERY // 2, None, COARSE_EVERY) if thing.runs is not None else slice(None)
        drawn, runs = thing.points[every], thing.runs[every] if thing.runs is not None else None
        base = r * box.width + c
        got = np.zeros((2 * (SCALES + own) + 1, TURNS, len(r)), np.uint8)
        beside = [] if thing.on_eye else [(t + d) % TURNS for t in turns for d in (-1, 1)]
        wanted = sorted({*turns.tolist(), *beside})
        for s in range(len(got)):
            points = drawn * STEP ** (s - SCALES - own)
            sigma = np.searchsorted(SIGMA_TO, np.hypot(points[:, 0], points[:, 1]))
            for t in wanted:
                turn = math.radians(t * TURN_DEG)
                x = points[:, 0] * math.cos(turn) + points[:, 1] * math.sin(turn)
                y = points[:, 1] * math.cos(turn) - points[:, 0] * math.sin(turn)
                dc, dr = np.round(x / cell).astype(int), np.round(-y / cell).astype(int)
                way = thing.first + (((runs + t * TURN_DEG) % 180.0 / DIR_DEG).astype(int) % DIRS
                                     if runs is not None else np.zeros(len(points), int))
                total = np.zeros(len(r), np.uint16)
                for j in range(len(points)):
                    rr, cc = r + dr[j], c + dc[j]
                    ok = (rr >= 0) & (rr < box.height) & (cc >= 0) & (cc < box.width) if abs(dr[j] * cell) > margin - cell \
                        or abs(dc[j] * cell) > margin - cell else None
                    if ok is None:
                        total += near[sigma[j], way[j]].take(base + dr[j] * box.width + dc[j])
                    else:
                        total[ok] += near[sigma[j], way[j]].take(rr[ok] * box.width + cc[ok])
                got[s, t] = (total // len(points)).astype(np.uint8)
        if not thing.on_eye:
            # its bearing a step out either way
            got = np.maximum(got, np.maximum(np.roll(got, 1, axis=1), np.roll(got, -1, axis=1)))
        best = np.zeros((2 * SCALES + 1, len(turns), len(r)), np.float32)
        cost = DEVIATION_COST / 2 if thing.loose else DEVIATION_COST
        for s in range(len(best)):
            for off in range(-own, own + 1):
                np.maximum(best[s], got[s + own + off][turns] / np.float32(200) - np.float32(cost * abs(off)), out=best[s])
        return best if thing.clue is None or thing.clue.seen else 1 - best

    # how often each thing is met by chance, on eyes taken all over the area: what it tells is how rare that is
    some = np.linspace(0, len(flat) - 1, min(len(flat), 1500)).astype(int)
    shares = [float(np.clip(read(thing, row[some], col[some]).mean(), 0.02, 0.95)) for thing in things]
    factor = (np.abs(np.arange(-SCALES, SCALES + 1)) * SCALE_COST).astype(np.float32)

    def look(start: int) -> tuple[np.ndarray, np.ndarray]:
        r, c = row[start:start + EYES_AT_ONCE], col[start:start + EYES_AT_ONCE]
        total = np.zeros((2 * SCALES + 1, len(turns), len(r)), np.float32)
        for thing, share in zip(things, shares, strict=True):
            hit, miss = math.log(1 / share), math.log(MISS / (1 - share))
            best = read(thing, r, c)
            total += np.float32(thing.weight) * (best * np.float32(hit - miss) + np.float32(miss))
        total -= factor[:, None, None]
        every = total.reshape(-1, len(r))
        at = every.argmax(axis=0)
        return at, every[at, np.arange(len(r))]

    with ThreadPoolExecutor(max_workers=THREADS) as pool:
        parts = list(pool.map(look, range(0, len(flat), EYES_AT_ONCE)))
    at, worth = np.concatenate([p[0] for p in parts]), np.concatenate([p[1] for p in parts])
    taken = np.zeros((box.height, box.width), bool)
    poses = []
    for i in np.argsort(-worth, kind="stable"):
        r0, c0 = int(row[i]), int(col[i])
        if taken[r0, c0]:
            continue
        s, t = divmod(int(at[i]), len(turns))
        poses.append((box.x0 + (c0 + 0.5) * cell, box.top - (r0 + 0.5) * cell, math.radians(turns[t] * TURN_DEG),
                      (s - SCALES) * math.log(STEP), 0.0))
        taken[max(0, r0 - 2):r0 + 3, max(0, c0 - 2):c0 + 3] = True
        if len(poses) == SHORT:
            break
    return _Short(np.array(poses), shares, len(flat), box)


# -- the closer look ---------------------------------------------------------------------------------------


def _known_at(stack: g.MapStack, kind: str, x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """How far the map is trusted to hold a kind at each point, 0 to 1."""
    layer = stack.known.get(kind)
    if layer is None:
        return np.zeros(len(x))
    col, row = stack.grid.cell(x, y)
    c = np.clip(np.floor(col).astype(np.int64), 0, layer.shape[1] - 1)
    r = np.clip(np.floor(row).astype(np.int64), 0, layer.shape[0] - 1)
    return np.asarray(layer)[r, c].astype(np.float64)


class _Closer:
    """The plan laid at a place and moved until it lies best."""

    def __init__(self, things: Sequence[_Thing], layers: _Layers, box: _Box) -> None:
        self.things, self.layers = things, layers
        cells = box.width * box.height * box.cell**2 * layers.count
        cell = max(FINE_M, math.sqrt(cells / FINE_CELLS))
        self.box = _Box.over(box.x0, box.top - box.height * box.cell, box.x0 + box.width * box.cell, box.top, cell)
        self.away = _away(layers.paint(self.box), cell).reshape(-1)
        points, runs, first, oriented, each, own, starts = [], [], [], [], [], [], []
        count = 0
        for thing in things:
            tries = LOOSE_TRIES if thing.loose else np.zeros(1)
            starts.append(count)
            for off in tries:
                points.append(thing.points * math.exp(off))
                runs.append(thing.runs if thing.runs is not None else np.zeros(len(thing.points)))
                first.append(np.full(len(thing.points), thing.first))
                oriented.append(np.full(len(thing.points), thing.runs is not None))
                each.append(np.full(len(thing.points), 1.0 / len(thing.points)))
                own.append(np.full(len(thing.points), (off / LOOSE_SD) ** 2))
                count += len(thing.points)
        at = np.concatenate(points)
        self.r, self.t = np.maximum(np.hypot(at[:, 0], at[:, 1]), 0.5), np.arctan2(at[:, 0], at[:, 1])
        self.u = np.log(self.r / 50)
        self.runs, self.first, self.oriented = np.concatenate(runs), np.concatenate(first), np.concatenate(oriented)
        self.each, self.own = np.concatenate(each).astype(np.float32), np.concatenate(own).astype(np.float32)
        self.starts = np.array(starts)
        self.looks = np.array([thing.looks for thing in things], dtype=np.float32)
        self.unseen = np.array([thing.clue is not None and not thing.clue.seen for thing in things])

    def off(self, pose: np.ndarray, blur: float, most: np.ndarray) -> np.ndarray:
        """How far off each thing lies once the plan is laid at each pose (…, 5): squared units of what a
        hand is off, `most` (…, things) squared at the most."""
        x, y, turn, factor, slope = (pose[..., i, None] for i in range(5))
        r = self.r * np.exp(factor + slope * self.u)
        way = self.t + turn
        col = ((x + np.sin(way) * r - self.box.x0) / self.box.cell).astype(np.int64)
        row = ((self.box.top - y - np.cos(way) * r) / self.box.cell).astype(np.int64)
        runs = ((self.runs + np.degrees(turn)) % 180.0 / DIR_DEG).astype(np.int64) % DIRS
        layer = self.first + np.where(self.oriented, runs, 0)
        inside = (col >= 0) & (col < self.box.width) & (row >= 0) & (row < self.box.height)
        at = (layer * self.box.height + np.clip(row, 0, self.box.height - 1)) * self.box.width
        metres = np.where(inside, self.away[at + np.clip(col, 0, self.box.width - 1)], 255).astype(np.float32)
        z = np.minimum(metres / ((OFF_M + OFF_SHARE * r) * blur), FAR).astype(np.float32)
        summed = (z * z + self.own) * self.each
        out = np.empty((*summed.shape[:-1], len(self.things)), np.float32)
        for i, thing in enumerate(self.things):
            held = summed[..., self.starts[i]:self.starts[i] + len(thing.points) * (len(LOOSE_TRIES) if thing.loose else 1)]
            out[..., i] = held.reshape(*held.shape[:-1], -1, len(thing.points)).sum(axis=-1).min(axis=-1)
        out = np.where(self.unseen, FAR**2 - np.minimum(out, FAR**2), out)
        return np.minimum(out, most * most)

    def caps(self, x: np.ndarray, y: np.ndarray) -> np.ndarray:
        """The most each thing may cost at each place (units): less where the map is thin for its kind."""
        out = np.full((len(x), len(self.things)), FAR)
        for i, thing in enumerate(self.things):
            clue = thing.clue
            if clue is None:
                continue
            if clue.mapped == "maybe":
                out[:, i] = FAR * MAYBE_MISS
            elif clue.mapped != "surely":
                known = _known_at(self.layers.of(clue), clue.kind, x, y)
                out[:, i] = FAR * (THIN_MISS + (1 - THIN_MISS) * np.clip(known / KNOWN_HIGH, 0, 1))
        return out

    def fit(self, poses: np.ndarray, settled: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Each pose moved until the plan lies best there: the poses, how well (0 the best there is), and
        how far off each thing lies. `settled` (poses, things) holds the analyst's checks: 1 there, -1 not."""
        def step(start: int) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
            pose, checks = poses[start:start + 25], settled[start:start + 25]
            most = self.caps(pose[:, 0], pose[:, 1])
            worth = np.zeros(len(pose))
            for blur, moves in GRIDS:
                grid = np.stack([m.ravel() for m in np.meshgrid(*moves, indexing="ij")], axis=1)
                tried = pose[:, None, :] + grid[None]
                each = self.off(tried, blur, most[:, None, :])
                each = np.where(checks[:, None, :] > 0, 0.0, np.where(checks[:, None, :] < 0, FAR**2, each))
                value = -0.5 * (each * self.looks).sum(axis=-1) - 0.5 * (tried[..., 3] / SCALE_SD) ** 2 \
                    - 0.5 * (tried[..., 4] / SLOPE_SD) ** 2
                best = value.argmax(axis=1)
                at = np.arange(len(pose))
                pose, worth = tried[at, best], value[at, best]
            # what is said of each thing is how far off it lies, whatever a miss was let cost
            return pose, worth, self.off(pose, 1.0, np.full((len(pose), len(self.things)), FAR))

        with ThreadPoolExecutor(max_workers=THREADS) as pool:
            parts = list(pool.map(step, range(0, len(poses), 25)))
        return tuple(np.concatenate([p[i] for p in parts]) for i in range(3))  # type: ignore[return-value]


# -- the answer --------------------------------------------------------------------------------------------


def says_off(factor: float) -> str:
    """How the plan was off at a place, in words: "" when it was near enough."""
    times = math.exp(abs(factor))
    if times < 1.12:
        return ""
    return f"Drawn about {times:.1f} times too {'near' if factor > 0 else 'far'}"


def _laid(thing: _Thing, pose: np.ndarray) -> tuple[float, float]:
    """Where a thing's middle lies on the map at a pose, metres."""
    at = thing.middle
    r = max(0.5, float(np.hypot(*at)))
    r_map = r * math.exp(pose[3] + pose[4] * math.log(r / 50))
    way = math.atan2(at[0], at[1]) + pose[2]
    return float(pose[0] + math.sin(way) * r_map), float(pose[1] + math.cos(way) * r_map)


def search(stack: g.MapStack, area: Sequence[tuple[float, float]], clues: Sequence[g.Clue], *,
           facing: Sequence[str] | None = None, checks: Sequence[g.Check] = (),
           tags: Mapping[tuple[str, str], tag_views.View] | None = None) -> dict[str, Any]:
    """Rank the places of `area` by how well the plan `clues` draw lies on the map there."""
    started = time.monotonic()
    if len(area) < 3:
        raise ValueError("an area needs three corners at least")
    views = tags or {}
    unknown = [clue.kind for clue in clues if clue.kind not in g.KINDS]
    if unknown:
        raise ValueError(f"unknown kind {unknown[0]!r}")
    layers = _Layers(stack, views)
    read = [clue for clue in clues if _loaded(layers.of(clue), clue.kind)]
    left = [clue for clue in clues if clue not in read]
    things = _things(read, layers)
    corners = np.asarray(area, dtype=np.float64).reshape(-1, 2)
    ground = np.stack(stack.grid.xy(corners[:, 0], corners[:, 1]), axis=1)
    degrees, _ = _allowed(facing)
    spots: list[dict[str, Any]] = []
    heat, tied = _no_heat(stack.grid), None
    levels: list[dict[str, int]] = []
    shares = [0.0] * len(things)
    eyes = 0
    if things:
        reach = max(float(np.hypot(thing.points[:, 0], thing.points[:, 1]).max()) for thing in things)
        short = _coarse(ground, things, layers, degrees, reach)
        shares, eyes = short.shares, short.eyes
        if len(short.poses):
            closer = _Closer(things, layers, short.box)
            settled = _settled(stack, things, checks, short.poses)
            poses, worth, off = closer.fit(short.poses, settled)
            allowed = degrees[np.round(np.degrees(poses[:, 2])).astype(int) % 360]
            worth = np.where(allowed, worth, -np.inf)
            order = [int(i) for i in np.argsort(-worth, kind="stable") if np.isfinite(worth[i])]
            kept: list[int] = []
            for i in order:
                if all(math.hypot(*(poses[i, :2] - poses[k, :2])) >= SPREAD_M for k in kept):
                    kept.append(i)
            if kept:
                best = float(worth[kept[0]])
                about = math.log(max(1.0, float(np.median([np.hypot(*thing.middle) for thing in things]))) / 50)
                spots = [_spot(stack, layers, things, clues, left, views, poses[i], float(worth[i]), off[i], settled[i], about)
                         for i in kept[:SPOTS_MAX]]
                heat, levels = _heat(stack.grid, short.box, poses, worth, kept)
                alike = sum(1 for i in kept if worth[i] >= best - TIED)
                tied = {"places": alike, "shown": min(alike, len(spots)), "says": says_tied(alike)}
    share_of = {id(thing.clue): share for thing, share in zip(things, shares, strict=True) if thing.clue is not None}
    return {
        "plan": True, "of": len(read), "heat": heat, "levels": levels, "tied": tied, "unread": None, "spots": spots,
        "all_but_one": [], "mirror": {"levels": [], "says": ""}, "thin": [], "ruled_out": [], "weak": [],
        "worth": [{"id": clue.id, "share": round(share_of[id(clue)], 3), "says": ""} for clue in read if id(clue) in share_of],
        "unloaded": [{"id": clue.id, "says": _unloaded_says(clue, views)} for clue in left],
        "checks_used": len(checks), "credits": list(stack.credits), "missing": list(stack.missing),
        "dropped": sorted(getattr(stack, "dropped", ())), "eyes": eyes, "took_s": round(time.monotonic() - started, 2),
    }


def says_tied(places: int) -> str:
    """How far the plan tells places apart."""
    if places <= 1:
        return "One place fits this plan better than the rest."
    return f"{places} places fit this plan about as well: check each one, or draw one more thing."


def _settled(stack: g.MapStack, things: Sequence[_Thing], checks: Sequence[g.Check], poses: np.ndarray) -> np.ndarray:
    """What the analyst's looks at the imagery settle near each place: 1 the thing is there, -1 it is not."""
    out = np.zeros((len(poses), len(things)))
    for check in checks:
        x, y = stack.grid.xy(np.array(check.lat), np.array(check.lon))
        near = np.hypot(poses[:, 0] - float(x), poses[:, 1] - float(y)) <= CHECK_M
        for i, thing in enumerate(things):
            if thing.clue is not None and thing.clue.id == check.clue:
                out[near, i] = 1 if check.verdict == "yes" else -1
    return out


def _spot(stack: g.MapStack, layers: _Layers, things: Sequence[_Thing], clues: Sequence[g.Clue], left: Sequence[g.Clue],
          views: Mapping[tuple[str, str], tag_views.View], pose: np.ndarray, worth: float, off: np.ndarray,
          settled: np.ndarray, about: float) -> dict[str, Any]:
    x, y = float(pose[0]), float(pose[1])
    # how the plan was off where most of it stands (`about`, the log of that distance)
    factor = float(pose[3] + pose[4] * about)
    said: dict[str, dict[str, Any]] = {}
    for thing, cost, check in zip(things, off, settled, strict=True):
        clue = thing.clue
        if clue is None:
            continue
        of = layers.of(clue)
        px, py = _laid(thing, pose)
        metres = math.hypot(px - x, py - y)
        azimuth = math.degrees(math.atan2(px - x, py - y)) % 360
        ok = bool(cost <= FOUND_Z**2)
        trusted = clue.mapped == "surely" or (
            clue.mapped == "auto" and float(_known_at(of, clue.kind, np.array([px]), np.array([py]))[0]) >= KNOWN_HIGH)
        state = _state(ok, not ok and trusted, int(check))
        lat, lon = stack.grid.latlon(np.array(px), np.array(py))
        name = _named(clue)
        if check:
            why = explain.checked(name, check > 0)
        elif not clue.seen:
            why = explain.none_as_said(name) if ok else explain.against(name, metres, azimuth, thin=not trusted)
        elif ok:
            why = explain.found(name, metres, azimuth)
        else:
            why = explain.none_there(name, metres / 1.5, metres * 1.5)
            why = why if trusted else explain.unknown(why)
        said[clue.id] = {
            "id": clue.id, "ok": ok, "state": state, "at": [round(float(lat), 6), round(float(lon), 6)],
            "distance_m": round(metres), "azimuth": round(azimuth) % 360,
            "origin": CHECKED if check else _origin(of, clue.kind, px, py) if ok else "", "why": why,
        }
    for clue in left:
        said[clue.id] = {"id": clue.id, "ok": False, "state": "unknown", "at": None, "distance_m": None,
                         "azimuth": None, "origin": "", "why": _unloaded_says(clue, views)}
    lat, lon = stack.grid.latlon(np.array(x), np.array(y))
    reports = [said[clue.id] for clue in clues]
    return {
        "lat": round(float(lat), 6), "lon": round(float(lon), 6), "heading": round(math.degrees(pose[2])) % 360,
        "matched": sum(1 for one in reports if one["state"] in ("found", "checked")),
        "against": sum(1 for one in reports if one["state"] == "against"), "of": len(said) - len(left),
        "clues": reports, "holds": [], "fit": round(worth, 2),
        "drawn": {"factor": round(float(pose[3]), 3), "slope": round(float(pose[4]), 3), "says": says_off(factor)},
    }


def _heat(grid: g.Grid, box: _Box, poses: np.ndarray, worth: np.ndarray, kept: Sequence[int],
          ) -> tuple[dict[str, Any], list[dict[str, int]]]:
    """The places read closer, as the heat draws them: tier 4 the best and what fits about as well, down to
    1, and how many places apart from each other (`kept`, the best first) each tier holds. Tiers of fit,
    not counts: `plan` says so to the screen."""
    tier = np.zeros((box.height, box.width), np.uint8)
    heading = np.full((box.height, box.width), 255, np.uint8)

    def tier_of(i: int) -> int:
        return 4 - int(np.searchsorted(TIERS, float(worth[kept[0]] - worth[i])))

    counts = [0, 0, 0, 0, 0]
    for i in kept:
        counts[tier_of(i)] += 1
    for i in np.argsort(worth, kind="stable"):
        if not np.isfinite(worth[i]):
            continue
        level = tier_of(int(i))
        col, row = int((poses[i, 0] - box.x0) / box.cell), int((box.top - poses[i, 1]) / box.cell)
        around = (slice(max(0, row - 1), row + 2), slice(max(0, col - 1), col + 2))
        tier[around], heading[around] = level, round(math.degrees(poses[i, 2])) % 360 // 2
    laid = g.Grid(grid.lat0, grid.lon0, box.cell, box.x0, box.top - box.height * box.cell, box.width, box.height)
    return _heat_of(laid, tier, heading), [
        {"against": 0, "matched": level, "places": counts[level]} for level in (4, 3, 2, 1) if counts[level]]


def _heat_of(grid: g.Grid, tier: np.ndarray, heading: np.ndarray) -> dict[str, Any]:
    against = np.zeros_like(tier)
    return {"bounds": list(grid.bounds()), "width": tier.shape[1], "height": tier.shape[0],
            **{name: base64.b64encode(cells.tobytes()).decode("ascii")
               for name, cells in (("matched", tier), ("against", against), ("heading", heading))}}


def _no_heat(grid: g.Grid) -> dict[str, Any]:
    return _heat_of(g.Grid(grid.lat0, grid.lon0, grid.res_m, grid.x0, grid.y0, 1, 1), np.zeros((1, 1), np.uint8),
                    np.full((1, 1), 255, np.uint8))
