"""Detected roads against the map: what Meta's and Microsoft's detectors saw that OpenStreetMap lacks.

Rapid's rule, as its editor applies it to the AI roads it offers: a detected road is sampled `SAMPLES` times
along its length, its two ends left out (an end meeting a mapped road is not the road itself); a sample is
*near* within `NEAR_M` of a mapped road; a road with more than `NEAR_SHARE` of its samples near is one the
map holds already, and goes. Rapid reads at 5 m, which suits someone editing over fresh imagery; the
detections are offset from OpenStreetMap by 2.5 to 6 m at the median (13 m at the 90th percentile), so they
are read at `NEAR_M` (10 m), measured over Taiz.

Rapid drops such a road whole. Microsoft's lines run long (a track joining a mapped road, then leaving it
for kilometres), so a road that goes is cut instead (`_pieces`): its stretches `RUN_MIN_M` long or more and
away from the map all along are kept, each read again by the same rule. A road away from the map keeps its
shape as drawn.

Both detectors' roads are then read against each other the same way: where Microsoft's line runs with one
of Meta's, the stretch is one road seen by both (`BOTH`), Microsoft's line kept (its imagery is the newer)
and Meta's stretch dropped; a road seen by one says its detector. Each detector's roads are read against
their own too, longest first, so a road two tiles or two passes drew twice is one road.

Last, each kept road's ends within `SNAP_M` of a mapped road (or, for an end where a cut was made, within
`CUT_SNAP_M`) are laid on it, so the junction the detector saw is a junction of the joined map
(`score._line_crossings` reads a line ending on another's stretch as a T).

Everything is in metres on one flat frame (`grid.Grid.xy`). The mapped roads are cut into points `STEP_M`
apart and hashed on square cells as wide as the farthest distance asked, so a sample asks the nine cells
round it. A map too dense to keep its centrelines, or whose centrelines would make more than `DENSE_MAX`
points, is read on its road cells instead (`Raster`).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field

import cv2
import numpy as np

from . import grid as g

#: Samples read along a detected road, its ends left out.
SAMPLES = 20
#: A sample this close to a mapped road is near it, metres.
NEAR_M = 10.0
#: A road with more than this share of its samples near is held already.
NEAR_SHARE = 0.2
#: A stretch kept on its own when a road is cut is at least this long, metres.
RUN_MIN_M = 60.0
#: A road is cut on samples this far apart, metres.
CUT_STEP_M = 5.0
#: The mapped roads are read as points this far apart, metres: a sample's distance is then read at most
#: sqrt(d² + 1.56) - d over its distance d to the line itself, 8 cm at 10 m.
STEP_M = 2.5
#: The most points the mapped roads are read as (`dense_count`, about 15,000 km of road): the conflation
#: then peaks near 0.3 GB (measured, 14,400 km over Taiz's roads laid 13 times, 16 s). A ring holding more is
#: read on its road cells (`Raster`).
DENSE_MAX = 6_000_000
#: An end this close to a mapped road is laid on it; an end where a road was cut, this close.
SNAP_M = 8.0
CUT_SNAP_M = 15.0
#: A Microsoft stretch running with Meta's over this share of its samples is seen by both.
BOTH_SHARE = 0.5

META, MICROSOFT, BOTH = "Meta", "Microsoft", "both"


def length(line: np.ndarray) -> float:
    """A line's length, metres."""
    pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)
    return float(np.hypot(*np.diff(pts, axis=0).T).sum()) if len(pts) >= 2 else 0.0


def _along(pts: np.ndarray) -> np.ndarray:
    return np.r_[0.0, np.cumsum(np.hypot(*np.diff(pts, axis=0).T))]


def _at(pts: np.ndarray, along: np.ndarray, where: np.ndarray) -> np.ndarray:
    """Points at distances `where` along a line."""
    x = np.interp(where, along, pts[:, 0])
    y = np.interp(where, along, pts[:, 1])
    return np.stack([x, y], axis=1)


def samples(line: np.ndarray, count: int = SAMPLES) -> np.ndarray:
    """`count` points spread evenly along a line, its two ends left out."""
    pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)
    along = _along(pts)
    return _at(pts, along, along[-1] * np.arange(1, count + 1) / (count + 1))


class _Lines:
    """Many lines laid end to end on one rising scale, so points along any of them are found at once."""

    def __init__(self, lines: Sequence[np.ndarray]) -> None:
        parts = [np.asarray(line, dtype=np.float64).reshape(-1, 2) for line in lines]
        self.sizes = np.array([len(part) for part in parts], dtype=np.int64)
        self.starts = np.cumsum(self.sizes) - self.sizes
        self.pts = np.concatenate(parts) if parts else np.zeros((0, 2))
        owner = np.repeat(np.arange(len(parts)), self.sizes)
        step = np.r_[0.0, np.hypot(*np.diff(self.pts, axis=0).T)] if len(self.pts) else np.zeros(0)
        step[self.starts[self.sizes > 0]] = 0.0
        along = np.cumsum(step)
        along -= np.repeat(along[self.starts], self.sizes) if len(along) else 0.0
        self.totals = np.zeros(len(parts))
        has = self.sizes > 0
        self.totals[has] = along[(self.starts + self.sizes - 1)[has]]
        self.span = float(self.totals.max(initial=0.0)) + 1.0
        self.scale = along + owner * self.span

    def at(self, line: np.ndarray, where: np.ndarray) -> np.ndarray:
        """Points `where` metres along lines `line` (index arrays of one shape)."""
        target = line * self.span + where
        first = self.starts[line]
        last = first + np.maximum(self.sizes[line] - 2, 0)
        k = np.clip(np.searchsorted(self.scale, target, "right") - 1, first, last)
        nxt = np.minimum(k + 1, first + self.sizes[line] - 1)
        gap = self.scale[nxt] - self.scale[k]
        t = np.where(gap > 0, (target - self.scale[k]) / np.where(gap > 0, gap, 1.0), 0.0)
        t = np.clip(t, 0.0, 1.0)[:, None]
        return self.pts[k] * (1 - t) + self.pts[nxt] * t

    def samples(self, count: int = SAMPLES) -> tuple[np.ndarray, np.ndarray]:
        """`count` points along each line, its ends left out, and the line each belongs to."""
        line = np.repeat(np.arange(len(self.sizes)), count)
        where = self.totals[line] * np.tile(np.arange(1, count + 1) / (count + 1), len(self.sizes))
        return self.at(line, where), line

    def every(self, step: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Points about `step` apart along each line, both ends included: the points, the line each is on,
        and how far along it."""
        counts = np.maximum(2, np.ceil(self.totals / step).astype(np.int64) + 1)
        line = np.repeat(np.arange(len(self.sizes)), counts)
        k = np.arange(int(counts.sum())) - np.repeat(np.cumsum(counts) - counts, counts)
        where = self.totals[line] * k / (counts[line] - 1)
        return self.at(line, where), line, where


def _shares(index: Mapped, lines: Sequence[np.ndarray], within: float) -> np.ndarray:
    """Each line's share of its samples (ends left out) within `within` of the index's lines, all at once."""
    if not len(lines):
        return np.zeros(0)
    if not len(index):
        return np.zeros(len(lines))
    pts, line = _Lines(lines).samples()
    near = index.near(pts, within)
    return np.bincount(line, weights=near, minlength=len(lines)) / SAMPLES


def _flags(index: Mapped, lines: Sequence[np.ndarray], within: float,
           step: float = CUT_STEP_M) -> list[tuple[np.ndarray, np.ndarray]]:
    """Each line read every `step` metres: how far along, and whether each point stands within `within`
    of the index's lines, all at once."""
    if not len(lines):
        return []
    pts, line, where = _Lines(lines).every(step)
    near = index.near(pts, within)
    cuts = np.cumsum(np.bincount(line, minlength=len(lines)))[:-1]
    return list(zip(np.split(where, cuts), np.split(near, cuts)))


def dense_count(lines: Sequence[np.ndarray], step: float = STEP_M) -> int:
    """How many points `_dense` makes of these lines, counted before any is made."""
    total = 0
    for line in lines:
        pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)
        if len(pts):
            total += int(np.maximum(np.ceil(np.hypot(*np.diff(pts, axis=0).T) / step), 1).sum()) + 1
    return total


def _dense(lines: Sequence[np.ndarray], step: float, chunk: int = 50_000) -> tuple[np.ndarray, np.ndarray]:
    """Every line as points at most `step` apart (its vertices kept), float32, and the line each comes from;
    made `chunk` vertices at a time, so the working copies stay small."""
    out_pts: list[np.ndarray] = []
    out_owner: list[np.ndarray] = []
    first = 0
    while first < len(lines):
        last, held = first, 0
        while last < len(lines) and (held == 0 or held + len(lines[last]) <= chunk):
            held += len(lines[last])
            last += 1
        parts = [np.asarray(line, dtype=np.float64).reshape(-1, 2) for line in lines[first:last]]
        sizes = np.array([len(part) for part in parts], dtype=np.int64)
        if sizes.sum():
            pts = np.concatenate([part for part in parts if len(part)])
            owner = np.repeat(np.arange(first, last, dtype=np.int32), sizes)
            # a segment joins two points of one line; each is cut into `cuts` steps from its start
            inner = owner[1:] == owner[:-1]
            seg = np.hypot(*np.diff(pts, axis=0).T)
            cuts = np.where(inner, np.maximum(np.ceil(seg / step), 1), 0).astype(np.int64)
            # every point but a line's last starts the steps of its segment; a line's last point stands alone
            counts = np.r_[cuts, 0]
            counts[np.r_[~inner, True]] = 1
            total = int(counts.sum())
            base = np.repeat(np.arange(len(pts)), counts)
            k = np.arange(total) - np.repeat(np.cumsum(counts) - counts, counts)
            t = k / np.maximum(np.repeat(np.r_[cuts, 0], counts), 1)
            delta = np.zeros_like(pts)
            delta[:-1] = np.diff(pts, axis=0)
            delta[np.r_[~inner, True]] = 0.0
            out_pts.append((pts[base] + delta[base] * t[:, None]).astype(np.float32))
            out_owner.append(owner[base])
        first = last
    if not out_pts:
        return np.zeros((0, 2), dtype=np.float32), np.zeros(0, dtype=np.int32)
    return np.concatenate(out_pts), np.concatenate(out_owner)


_BIAS = 1 << 30


class Index:
    """Lines as points hashed on square cells `cell` metres wide: which of them stand within a distance of
    any point, for distances up to `cell`. About 20 bytes a point (float32 metres, the cell's key, the line),
    `dense_count` of them."""

    def __init__(self, lines: Sequence[np.ndarray], cell: float, step: float = STEP_M) -> None:
        self.cell = float(cell)
        pts, owner = _dense(lines, step)
        keys = self._key(pts)
        order = np.argsort(keys, kind="stable")
        self.keys = keys[order]
        del keys
        self.pts, self.owner = pts[order], owner[order]

    def _key(self, pts: np.ndarray) -> np.ndarray:
        ij = np.floor(pts / self.cell).astype(np.int64) + _BIAS
        return ij[:, 0] * (2 * _BIAS) + ij[:, 1]

    def __len__(self) -> int:
        return len(self.pts)

    def pairs(self, pts: np.ndarray, within: float, chunk: int = 20_000) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Every (point, line point) pair within `within` metres: the point's index, the line point's line,
        and their distance."""
        if within > self.cell + 1e-9:
            raise ValueError("an index answers within its cell's width at most")
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        found_q: list[np.ndarray] = []
        found_o: list[np.ndarray] = []
        found_d: list[np.ndarray] = []
        if not len(self.pts) or not len(pts):
            empty = np.zeros(0, dtype=np.int64)
            return empty, empty, np.zeros(0)
        for a in range(0, len(pts), chunk):
            part = pts[a:a + chunk]
            ij = np.floor(part / self.cell).astype(np.int64) + _BIAS
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    keys = (ij[:, 0] + dx) * (2 * _BIAS) + ij[:, 1] + dy
                    lo = np.searchsorted(self.keys, keys, "left")
                    hi = np.searchsorted(self.keys, keys, "right")
                    counts = hi - lo
                    total = int(counts.sum())
                    if not total:
                        continue
                    query = np.repeat(np.arange(len(part)), counts)
                    first = np.repeat(lo - (np.cumsum(counts) - counts), counts)
                    where = first + np.arange(total)
                    d = np.hypot(*(self.pts[where].astype(np.float64) - part[query]).T)
                    close = d <= within
                    found_q.append(query[close] + a)
                    found_o.append(self.owner[where[close]])
                    found_d.append(d[close])
        if not found_q:
            empty = np.zeros(0, dtype=np.int64)
            return empty, empty, np.zeros(0)
        return np.concatenate(found_q), np.concatenate(found_o), np.concatenate(found_d)

    def near(self, pts: np.ndarray, within: float) -> np.ndarray:
        """Whether each point stands within `within` metres of any line."""
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        query, _owner, _d = self.pairs(pts, within)
        out = np.zeros(len(pts), dtype=bool)
        out[query] = True
        return out

    def distance(self, pts: np.ndarray, within: float) -> np.ndarray:
        """Each point's distance to the nearest line, inf past `within`."""
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        query, _owner, d = self.pairs(pts, within)
        out = np.full(len(pts), np.inf)
        np.minimum.at(out, query, d)
        return out

    def nearest(self, pts: np.ndarray, within: float) -> tuple[np.ndarray, np.ndarray]:
        """The nearest line point to each point (NaN rows where none stands within `within`), and its
        distance (inf there)."""
        if within > self.cell + 1e-9:
            raise ValueError("an index answers within its cell's width at most")
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        out, best = self._closest(pts)
        far = best > within
        out[far], best[far] = np.nan, np.inf
        return out, best

    def _closest(self, pts: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
        """The index's nearest point to each of `pts` and its distance, searched over the nine cells round
        each (NaN and inf where they hold none)."""
        out = np.full((len(pts), 2), np.nan)
        best = np.full(len(pts), np.inf)
        if not len(self.pts) or not len(pts):
            return out, best
        ij = np.floor(pts / self.cell).astype(np.int64) + _BIAS
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                keys = (ij[:, 0] + dx) * (2 * _BIAS) + ij[:, 1] + dy
                lo = np.searchsorted(self.keys, keys, "left")
                hi = np.searchsorted(self.keys, keys, "right")
                counts = hi - lo
                total = int(counts.sum())
                if not total:
                    continue
                query = np.repeat(np.arange(len(pts)), counts)
                where = np.repeat(lo - (np.cumsum(counts) - counts), counts) + np.arange(total)
                d = np.hypot(*(self.pts[where].astype(np.float64) - pts[query]).T)
                order = np.lexsort((d, query))
                first = order[np.r_[True, query[order][1:] != query[order][:-1]]]
                better = d[first] < best[query[first]]
                q = query[first][better]
                best[q] = d[first][better]
                out[q] = self.pts[where[first][better]]
        return out, best


class Raster:
    """The mapped roads as the grid's cells they cross, for a map that kept no centrelines (too dense): a
    point is near when a cell within `within` of its own (one at least) holds a road. Coarser than `Index`,
    so it holds more as the map's, and it lays no end on a road."""

    cell = 0.0

    def __init__(self, grid: g.Grid, held: np.ndarray) -> None:
        self.grid, self.held = grid, held
        self._grown: dict[int, np.ndarray] = {}

    def __len__(self) -> int:
        return int(bool(self.held.any()))

    def near(self, pts: np.ndarray, within: float) -> np.ndarray:
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        steps = max(1, math.ceil(within / self.grid.res_m))
        if steps not in self._grown:
            side = 2 * steps + 1
            self._grown[steps] = cv2.dilate(self.held.astype(np.uint8), np.ones((side, side), np.uint8)) > 0
        grown = self._grown[steps]
        cols, rows = self.grid.cell(pts[:, 0], pts[:, 1])
        c, r = np.floor(cols).astype(np.int64), np.floor(rows).astype(np.int64)
        inside = (c >= 0) & (c < grown.shape[1]) & (r >= 0) & (r < grown.shape[0])
        out = np.zeros(len(pts), dtype=bool)
        out[inside] = grown[r[inside], c[inside]]
        return out

    def nearest(self, pts: np.ndarray, within: float) -> tuple[np.ndarray, np.ndarray]:
        pts = np.asarray(pts, dtype=np.float64).reshape(-1, 2)
        return np.full((len(pts), 2), np.nan), np.full(len(pts), np.inf)


Mapped = Index | Raster


def share_near(index: Mapped, line: np.ndarray, within: float, count: int = SAMPLES) -> float:
    """The share of a line's samples (ends left out) within `within` of the index's lines."""
    if not len(index):
        return 0.0
    return float(index.near(samples(line, count), within).mean())


def _slice(pts: np.ndarray, along: np.ndarray, a: float, b: float) -> np.ndarray:
    """The stretch of a line from `a` to `b` metres along it, its vertices kept."""
    inner = pts[(along > a) & (along < b)]
    ends = _at(pts, along, np.array([a, b]))
    return np.vstack([ends[:1], inner, ends[1:]])


def _pieces(line: np.ndarray, at: np.ndarray, flags: np.ndarray,
            run_min: float = RUN_MIN_M) -> list[tuple[np.ndarray, bool, tuple[bool, bool]]]:
    """A line cut where a flag read along it (at distances `at`, `_flags`) changes, a run shorter than
    `run_min` taking its neighbours' flag: each stretch, its flag, and whether each of its ends is a cut."""
    pts = np.asarray(line, dtype=np.float64).reshape(-1, 2)
    along = _along(pts)
    total = float(along[-1])
    if total <= 0:
        return []
    count = len(at)
    flags = np.asarray(flags, dtype=bool)
    # runs of one flag, as (start index, end index exclusive)
    edges = np.flatnonzero(flags[1:] != flags[:-1]) + 1
    starts = np.r_[0, edges]
    ends = np.r_[edges, count]
    runs = [[int(s), int(e), bool(flags[s])] for s, e in zip(starts, ends)]
    # a short run takes its longer neighbour's flag, the shortest first, until none is short
    while len(runs) > 1:
        lengths = [at[min(e, count - 1)] - at[s] for s, e, _f in runs]
        i = int(np.argmin(lengths))
        if lengths[i] >= run_min:
            break
        left = runs[i - 1] if i > 0 else None
        right = runs[i + 1] if i + 1 < len(runs) else None
        side = left if right is None or (left is not None and lengths[i - 1] >= lengths[i + 1]) else right
        assert side is not None
        runs[i][2] = side[2]
        merged = [runs[0]]
        for run in runs[1:]:
            if run[2] == merged[-1][2]:
                merged[-1][1] = run[1]
            else:
                merged.append(run)
        runs = merged
    out: list[tuple[np.ndarray, bool, tuple[bool, bool]]] = []
    for k, (s, e, flag) in enumerate(runs):
        a = 0.0 if k == 0 else float(at[s])
        b = total if k == len(runs) - 1 else float(at[e])
        out.append((_slice(pts, along, a, b), bool(flag), (k > 0, k < len(runs) - 1)))
    return out


@dataclass
class Road:
    """A detected road as kept: (N, 2) metres, the detector that saw it (`META`, `MICROSOFT` or `BOTH`),
    whether its detector calls it a track, and whether each end is where a longer road was cut."""

    points: np.ndarray
    origin: str
    track: bool = False
    cut: tuple[bool, bool] = (False, False)


@dataclass
class Result:
    """What the conflation keeps and what it read, metres of road by detector."""

    roads: list[Road] = field(default_factory=list)
    read_m: dict[str, float] = field(default_factory=dict)
    kept_m: dict[str, float] = field(default_factory=dict)


def _against(roads: list[Road], index: Mapped, near: float,
             run_min: float = RUN_MIN_M) -> tuple[list[Road], list[Road]]:
    """Roads read against an index by Rapid's rule: (those away from it, those it holds). A road it holds
    is cut, and its stretches `run_min` long or more and away from it kept."""
    away: list[Road] = []
    held: list[Road] = []
    roads = [road for road in roads if length(road.points) > 0]
    if not len(index):
        return roads, []
    shares = _shares(index, [road.points for road in roads], near)
    away = [road for road, share in zip(roads, shares) if share <= NEAR_SHARE]
    cut_up = [road for road, share in zip(roads, shares) if share > NEAR_SHARE]
    maybe: list[Road] = []
    for road, (at, flags) in zip(cut_up, _flags(index, [road.points for road in cut_up], near)):
        for piece, flag, cut in _pieces(road.points, at, flags, run_min=run_min):
            ends = (road.cut[0] or cut[0], road.cut[1] or cut[1])
            kept = Road(piece, road.origin, road.track, ends)
            (held if flag or length(piece) < run_min else maybe).append(kept)
    # each stretch kept is read again by the rule, as a road of its own
    for road, share in zip(maybe, _shares(index, [road.points for road in maybe], near)):
        (away if share <= NEAR_SHARE else held).append(road)
    return away, held


def _self_dedupe(roads: list[Road], near: float) -> list[Road]:
    """One detector's roads read against its own, longest first: a road running with a longer one is it."""
    if len(roads) < 2:
        return roads
    order = sorted(range(len(roads)), key=lambda i: -length(roads[i].points))
    ranked = [roads[i] for i in order]
    index = Index([road.points for road in ranked], near)
    pts, rank = _Lines([road.points for road in ranked]).samples()
    query, owner, _d = index.pairs(pts, near)
    longer = owner < rank[query]
    near_any = np.zeros(len(pts), dtype=bool)
    near_any[query[longer]] = True
    share = np.bincount(rank, weights=near_any, minlength=len(ranked)) / SAMPLES
    return [road for road, s in zip(ranked, share) if s <= NEAR_SHARE]


def _snap(roads: list[Road], index: Mapped) -> None:
    """Each road's ends laid on the nearest mapped road within reach."""
    if not len(index) or not roads:
        return
    ends = np.array([[road.points[0], road.points[-1]] for road in roads], dtype=np.float64).reshape(-1, 2)
    reach = np.array([[CUT_SNAP_M if road.cut[0] else SNAP_M, CUT_SNAP_M if road.cut[1] else SNAP_M]
                      for road in roads]).reshape(-1)
    target, d = index.nearest(ends, min(float(reach.max()), index.cell))
    for k, road in enumerate(roads):
        for side, row in ((0, 2 * k), (1, 2 * k + 1)):
            if d[row] <= reach[row] and np.all(np.isfinite(target[row])):
                pts = np.array(road.points, dtype=np.float64)
                pts[0 if side == 0 else -1] = target[row]
                road.points = pts


def conflate(mapped: Sequence[np.ndarray] | Raster, meta: Sequence[tuple[np.ndarray, bool]] = (),
             microsoft: Sequence[np.ndarray] = (), near: float = NEAR_M, cells: Raster | None = None) -> Result:
    """Detected roads (Meta's with its track flag, Microsoft's), each (N, 2) metres, read against the mapped
    roads `mapped` (their centrelines in metres, or their cells) and each other: what the map lacks, each
    road once, said by who saw it. Centrelines that would make more than `DENSE_MAX` points are read on
    their `cells` instead, when given."""
    result = Result()
    metas = [Road(np.asarray(p, dtype=np.float64).reshape(-1, 2), META, bool(track)) for p, track in meta]
    micros = [Road(np.asarray(p, dtype=np.float64).reshape(-1, 2), MICROSOFT) for p in microsoft]
    metas = [road for road in metas if len(road.points) >= 2 and length(road.points) > 0]
    micros = [road for road in micros if len(road.points) >= 2 and length(road.points) > 0]
    result.read_m = {META: sum(length(r.points) for r in metas), MICROSOFT: sum(length(r.points) for r in micros)}
    if not isinstance(mapped, Raster) and cells is not None and dense_count(mapped) > DENSE_MAX:
        mapped = cells
    # one index answers both questions: near (within `near`) and where an end lies on the map (wider)
    osm: Mapped = mapped if isinstance(mapped, Raster) else Index(list(mapped), max(near, SNAP_M, CUT_SNAP_M))
    metas, _meta_held = _against(metas, osm, near)
    micros, _micro_held = _against(micros, osm, near)
    metas = _self_dedupe(metas, near)
    micros = _self_dedupe(micros, near)
    # Microsoft's stretches running with Meta's are seen by both; Meta's stretches running with Microsoft's go
    seen = Index([road.points for road in metas], near)
    both: list[Road] = []
    shares = _shares(seen, [road.points for road in micros], near)
    partly = [road for road, share in zip(micros, shares) if NEAR_SHARE < share < BOTH_SHARE]
    for road, share in zip(micros, shares):
        if share >= BOTH_SHARE:
            both.append(Road(road.points, BOTH, road.track, road.cut))
        elif share <= NEAR_SHARE:
            both.append(road)
    for road, (at, flags) in zip(partly, _flags(seen, [road.points for road in partly], near)):
        for piece, flag, cut in _pieces(road.points, at, flags):
            ends = (road.cut[0] or cut[0], road.cut[1] or cut[1])
            both.append(Road(piece, BOTH if flag else MICROSOFT, road.track, ends))
    meta_left, _covered = _against(metas, Index([road.points for road in micros], near), near)
    roads = both + meta_left
    _snap(roads, osm)
    result.roads = roads
    kept: dict[str, float] = {META: 0.0, MICROSOFT: 0.0, BOTH: 0.0}
    for road in roads:
        kept[road.origin] += length(road.points)
    result.kept_m = kept
    return result
