"""Outlines and lines for Landmarks: a drawn building or field against the map's, a drawn road against its line.

**Outlines.** An outline is compared by its Hu moments, which turn and scale leave alone: the analyst draws
a building from a photo, so its turn on the plan is a guess and its size rides on a guessed distance. The
size is held apart, within `SIZE_SLACK` either way. `cv2.matchShapes` reads the same moments but skips
those a symmetric shape zeroes, so it rates a slim rectangle nearer an L than another L (0.42 against 1.35
measured); the first four are compared here on a log scale with floors instead, h1 counting twice as much
as the others (`DESCRIPTOR_WEIGHTS`). Measured against an L 30 by 25 m: other Ls, hand-drawn or jittered by
1 m, 0.1 to 1.1; rectangles of any shape 2.1 or more; a T or a U 1.5. An outline fits under `OUTLINE_FIT`.

**Split outlines.** A machine-traced L often comes as two rectangles side by side. The moments of two shapes
that only touch add up, so every pair of outlines whose boxes touch is compared as one shape too, and a pair
that fits is then checked to really touch, edge to edge within `TOUCH_M`.

**Lines.** A drawn road or stream is laid at a place and a heading and read against the distance to the
map's nearest line (`chamfer`), at a few scales since its distance was guessed.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

import cv2
import numpy as np

# Hu moments h1..h4, floored before their logarithm: a symmetric shape has h3 = h4 = 0, a square h2 = 0.
DESCRIPTOR_FLOORS = np.array([1e-12, 1e-3, 1e-4, 1e-5])
DESCRIPTOR_WEIGHTS = np.array([1.0, 0.5, 0.5, 0.5])
# An outline fits under this distance between descriptors, and within this ratio of size either way.
OUTLINE_FIT = 1.2
SIZE_SLACK = 1.5
# Two outlines this close (metres) touch, and are tried as one.
TOUCH_M = 1.0
# The buckets touching outlines are paired in, metres.
PAIR_BUCKET_M = 64.0


@dataclass
class Outlines:
    """The map's outlines of one kind, read once per map: each one, then each pair whose boxes touch.

    `area`, `x` and `y` give the area and centroid (metres) of each outline and then of each pair,
    `descriptors` their shapes (float32), `pairs` the two outlines of each pair.
    """

    polygons: Sequence[np.ndarray]
    area: np.ndarray
    x: np.ndarray
    y: np.ndarray
    descriptors: np.ndarray
    pairs: np.ndarray

    @property
    def count(self) -> int:
        return len(self.polygons)


def moments(polygons: Sequence[np.ndarray]) -> np.ndarray:
    """(N, 10): area, centroid and central moments to the third order of each polygon (metres).

    Green's theorem over the edges, every polygon taken about its first corner so far coordinates keep
    their precision. A polygon with under three corners or no area gives a row of zeros.
    """
    out = np.zeros((len(polygons), 10), dtype=np.float64)
    if not polygons:
        return out
    sizes = np.array([len(p) for p in polygons])
    usable = sizes >= 3
    if not usable.any():
        return out
    lengths = sizes[usable]
    starts = np.concatenate([[0], np.cumsum(lengths)[:-1]])
    pts = np.concatenate([np.reshape(p, (-1, 2)) for p, ok in zip(polygons, usable) if ok]).astype(np.float64)
    origin = np.repeat(pts[starts], lengths, axis=0)
    local = pts - origin
    # each corner's next one, wrapping inside its own polygon
    nxt = np.arange(len(pts)) + 1
    nxt[starts + lengths - 1] = starts
    x0, y0 = local[:, 0], local[:, 1]
    x1, y1 = local[nxt, 0], local[nxt, 1]
    a = x0 * y1 - x1 * y0
    terms = np.stack([
        a / 2,
        a * (x0 + x1) / 6,
        a * (y0 + y1) / 6,
        a * (x0 * x0 + x0 * x1 + x1 * x1) / 12,
        a * (x0 * y1 + 2 * x0 * y0 + 2 * x1 * y1 + x1 * y0) / 24,
        a * (y0 * y0 + y0 * y1 + y1 * y1) / 12,
        a * (x0 ** 3 + x0 * x0 * x1 + x0 * x1 * x1 + x1 ** 3) / 20,
        a * (x0 * x0 * (3 * y0 + y1) + 2 * x0 * x1 * (y0 + y1) + x1 * x1 * (y0 + 3 * y1)) / 60,
        a * (y0 * y0 * (3 * x0 + x1) + 2 * y0 * y1 * (x0 + x1) + y1 * y1 * (x0 + 3 * x1)) / 60,
        a * (y0 ** 3 + y0 * y0 * y1 + y0 * y1 * y1 + y1 ** 3) / 20,
    ], axis=1)
    raw = np.add.reduceat(terms, starts, axis=0)
    raw *= np.where(raw[:, :1] < 0, -1.0, 1.0)  # a clockwise ring gives the same shape
    m00, m10, m01, m20, m11, m02, m30, m21, m12, m03 = raw.T
    good = m00 > 1e-9
    area = np.where(good, m00, 1.0)
    cx, cy = m10 / area, m01 / area
    rows = np.stack([
        np.where(good, m00, 0.0),
        cx + origin[starts, 0],
        cy + origin[starts, 1],
        m20 - cx * m10,
        m11 - cx * m01,
        m02 - cy * m01,
        m30 - 3 * cx * m20 + 2 * cx * cx * m10,
        m21 - 2 * cx * m11 - cy * m20 + 2 * cx * cx * m01,
        m12 - 2 * cy * m11 - cx * m02 + 2 * cy * cy * m10,
        m03 - 3 * cy * m02 + 2 * cy * cy * m01,
    ], axis=1)
    rows[~good] = 0.0
    out[usable] = rows
    return out


def combine(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    """The moments of two shapes that do not overlap, taken as one (rows as `moments` gives them)."""
    ma, mb = a[:, 0], b[:, 0]
    m = ma + mb
    safe = np.where(m > 0, m, 1.0)
    cx = (ma * a[:, 1] + mb * b[:, 1]) / safe
    cy = (ma * a[:, 2] + mb * b[:, 2]) / safe
    out = np.zeros_like(a)
    out[:, 0], out[:, 1], out[:, 2] = m, cx, cy
    for part in (a, b):
        n = part[:, 0]
        dx, dy = part[:, 1] - cx, part[:, 2] - cy
        mu20, mu11, mu02, mu30, mu21, mu12, mu03 = part[:, 3:].T
        out[:, 3] += mu20 + n * dx * dx
        out[:, 4] += mu11 + n * dx * dy
        out[:, 5] += mu02 + n * dy * dy
        out[:, 6] += mu30 + 3 * dx * mu20 + n * dx ** 3
        out[:, 7] += mu21 + dy * mu20 + 2 * dx * mu11 + n * dx * dx * dy
        out[:, 8] += mu12 + dx * mu02 + 2 * dy * mu11 + n * dx * dy * dy
        out[:, 9] += mu03 + 3 * dy * mu02 + n * dy ** 3
    return out


def hu(rows: np.ndarray) -> np.ndarray:
    """(N, 4): the first four Hu moments of each row of `moments`, as OpenCV gives them."""
    m = np.where(rows[:, 0] > 0, rows[:, 0], 1.0)
    n20, n11, n02 = (rows[:, 3:6].T) / m ** 2
    n30, n21, n12, n03 = (rows[:, 6:10].T) / m ** 2.5
    return np.stack([
        n20 + n02,
        (n20 - n02) ** 2 + 4 * n11 ** 2,
        (n30 - 3 * n12) ** 2 + (3 * n21 - n03) ** 2,
        (n30 + n12) ** 2 + (n21 + n03) ** 2,
    ], axis=1)


def descriptor(rows: np.ndarray) -> np.ndarray:
    """(N, 4): what is compared of a shape, its first four Hu moments on a floored log scale."""
    return np.log10(np.maximum(np.abs(hu(rows)), DESCRIPTOR_FLOORS))


def apart(desc: np.ndarray, drawn: np.ndarray) -> np.ndarray:
    """How far each descriptor stands from the drawn one's (0 the same shape)."""
    return np.sum(np.abs(desc - drawn[None, :]) * DESCRIPTOR_WEIGHTS, axis=1)


def _boxes(polygons: Sequence[np.ndarray]) -> np.ndarray:
    """(N, 4): west, south, east, north of each polygon (zeros for an empty one)."""
    out = np.zeros((len(polygons), 4))
    lengths = np.array([len(p) for p in polygons], dtype=np.int64)
    some = lengths > 0
    if not some.any():
        return out
    pts = np.concatenate([p for p in polygons if len(p)])
    starts = np.concatenate([[0], np.cumsum(lengths[some])[:-1]])
    out[some, :2] = np.minimum.reduceat(pts, starts, axis=0)
    out[some, 2:] = np.maximum.reduceat(pts, starts, axis=0)
    return out


def _box_pairs(boxes: np.ndarray, gap: float) -> np.ndarray:
    """(M, 2) index pairs, i < j, whose boxes widened by `gap` overlap."""
    if len(boxes) < 2:
        return np.zeros((0, 2), dtype=np.int64)
    cell = PAIR_BUCKET_M
    lo = np.floor((boxes[:, :2] - gap) / cell).astype(np.int64)
    hi = np.floor((boxes[:, 2:] + gap) / cell).astype(np.int64)
    span = hi - lo + 1
    owners: list[np.ndarray] = []
    cells: list[np.ndarray] = []
    for ox in range(int(span[:, 0].max())):
        for oy in range(int(span[:, 1].max())):
            hit = np.flatnonzero((span[:, 0] > ox) & (span[:, 1] > oy))
            owners.append(hit)
            cells.append((lo[hit, 0] + ox) * 4_000_037 + (lo[hit, 1] + oy))
    owner = np.concatenate(owners)
    bucket = np.concatenate(cells)
    order = np.lexsort((owner, bucket))
    owner, bucket = owner[order], bucket[order]
    found: list[np.ndarray] = []
    step = 1
    while step < len(owner):
        same = bucket[step:] == bucket[:-step]
        if not same.any():
            break
        found.append(np.stack([owner[:-step][same], owner[step:][same]], axis=1))
        step += 1
    if not found:
        return np.zeros((0, 2), dtype=np.int64)
    pairs = np.unique(np.sort(np.concatenate(found), axis=1), axis=0)
    pairs = pairs[pairs[:, 0] != pairs[:, 1]]
    a, b = boxes[pairs[:, 0]], boxes[pairs[:, 1]]
    overlap = (
        (a[:, 0] - gap <= b[:, 2]) & (b[:, 0] - gap <= a[:, 2])
        & (a[:, 1] - gap <= b[:, 3]) & (b[:, 1] - gap <= a[:, 3])
    )
    return pairs[overlap]


def outlines(polygons: Sequence[np.ndarray]) -> Outlines:
    """The map's outlines read for comparing: their moments, and those of each pair whose boxes touch."""
    rows = moments(polygons)
    pairs = _box_pairs(_boxes(polygons), TOUCH_M)
    pairs = pairs[(rows[pairs[:, 0], 0] > 0) & (rows[pairs[:, 1], 0] > 0)] if len(pairs) else pairs
    joined = combine(rows[pairs[:, 0]], rows[pairs[:, 1]]) if len(pairs) else np.zeros((0, 10))
    allrows = np.concatenate([rows, joined])
    desc = descriptor(allrows).astype(np.float32) if len(allrows) else np.zeros((0, 4), dtype=np.float32)
    return Outlines(polygons, allrows[:, 0].copy(), allrows[:, 1].copy(), allrows[:, 2].copy(), desc, pairs)


def _padded(polygons: Sequence[np.ndarray], corners: int) -> np.ndarray:
    """(N, corners, 2): each polygon, its last corner repeated to the length (a closed ring stays closed)."""
    out = np.zeros((len(polygons), corners, 2))
    for i, p in enumerate(polygons):
        pts = np.asarray(p, dtype=np.float64).reshape(-1, 2)
        out[i, :len(pts)] = pts
        out[i, len(pts):] = pts[-1]
    return out


def _corner_gap(p: np.ndarray, q: np.ndarray) -> np.ndarray:
    """(N,): the shortest distance from a corner of each `p` to an edge of its `q` (both N × V × 2)."""
    s0, d = q, np.roll(q, -1, axis=1) - q
    length = np.maximum(np.sum(d * d, axis=2), 1e-12)
    rel = p[:, :, None, :] - s0[:, None, :, :]
    t = np.clip(np.sum(rel * d[:, None], axis=3) / length[:, None], 0.0, 1.0)
    off = rel - t[..., None] * d[:, None]
    return np.sqrt(np.min(np.sum(off * off, axis=3), axis=(1, 2)))


def touching(polygons: Sequence[np.ndarray], pairs: np.ndarray, gap: float = TOUCH_M) -> np.ndarray:
    """Whether each pair of polygons comes within `gap` metres, edge to edge (batched by corner count)."""
    out = np.zeros(len(pairs), dtype=bool)
    if not len(pairs):
        return out
    sizes = np.array([max(len(polygons[a]), len(polygons[b])) for a, b in pairs])
    order = np.argsort(sizes, kind="stable")
    at = 0
    while at < len(order):
        corners = int(sizes[order[at]])
        batch = order[at:at + max(1, 2**18 // (corners * corners))]
        corners = int(sizes[batch].max())
        a = _padded([polygons[i] for i in pairs[batch, 0]], corners)
        b = _padded([polygons[i] for i in pairs[batch, 1]], corners)
        out[batch] = np.minimum(_corner_gap(a, b), _corner_gap(b, a)) <= gap
        at += len(batch)
    return out


@dataclass
class Fits:
    """The outlines that fit a drawn one: where each stands (metres), and how well it fits (1 the same
    shape, 0 at the limit)."""

    x: np.ndarray
    y: np.ndarray
    fit: np.ndarray


def fits(found: Outlines, drawn: Sequence[tuple[float, float]]) -> Fits:
    """The map's outlines, single or a touching pair, that fit a drawn outline in shape and size."""
    pts = np.asarray(drawn, dtype=np.float64).reshape(-1, 2)
    row = moments([pts])
    if row[0, 0] <= 0 or not len(found.area):
        return Fits(np.zeros(0), np.zeros(0), np.zeros(0))
    gap = apart(found.descriptors.astype(np.float64), descriptor(row)[0])
    ratio = np.sqrt(np.maximum(found.area, 0.0) / row[0, 0])
    ok = (gap < OUTLINE_FIT) & (ratio >= 1 / SIZE_SLACK) & (ratio <= SIZE_SLACK) & (found.area > 0)
    # a pair fits only if its two outlines really touch
    pairs = np.flatnonzero(ok[found.count:])
    ok[found.count + pairs] = touching(found.polygons, found.pairs[pairs])
    idx = np.flatnonzero(ok)
    return Fits(found.x[idx], found.y[idx], 1.0 - gap[idx] / OUTLINE_FIT)


def resample(points: Sequence[tuple[float, float]], most: int = 32) -> np.ndarray:
    """At most `most` points spread evenly along a drawn line (metres)."""
    pts = np.asarray(points, dtype=np.float64).reshape(-1, 2)
    if len(pts) < 2:
        return pts
    step = np.hypot(*np.diff(pts, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(step)])
    if along[-1] <= 0:
        return pts[:1]
    at = np.linspace(0.0, along[-1], most)
    return np.stack([np.interp(at, along, pts[:, 0]), np.interp(at, along, pts[:, 1])], axis=1)


def distance_field(mask: np.ndarray, res_m: float) -> np.ndarray:
    """Metres from each cell to the nearest cell `mask` holds (large where it holds none)."""
    if not mask.any():
        return np.full(mask.shape, 1e9, dtype=np.float32)
    free = np.where(mask, 0, 255).astype(np.uint8)
    return cv2.distanceTransform(free, cv2.DIST_L2, 5).astype(np.float32) * float(res_m)
