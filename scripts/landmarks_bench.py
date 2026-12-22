"""Bench Landmarks' search from above (engine/landmarks/above.py) on real map data, degraded as reality does.

A drone frame is made from the map itself at a real place: its roads (and, in a village, its houses)
traced as an analyst would, by hand. The map is then made as poor as it is where the owner works: it
lacks a share of the tracks and minor roads the frame shows (`thin`), its roads stand a few metres off
(`offset`), only a third of the frame is traced (`partial`), the roads are traced with a wrong width
(`widths`), the search covers a big area (`big`). The `-empty` variants trace too a patch or two of the
frame where the ground holds no building (and no road, when it holds none either) as Nothing here. Each case
says where the truth ranks, how many places tie above it, how long the search took and how much memory it
took at its peak.

Offline by default: the map is read from the tile cache under `--home` (an AZIMUT_HOME of its own,
never the analyst's workspace), the network refused. `--fetch` lets the app's own readers fill it
first. A saved Landmarks search from above can be replayed too (`--replay FILE --truth LAT,LON`).

    PYTHONPATH=src python scripts/landmarks_bench.py --home "$TMPDIR/bench-home" --json after.json
    PYTHONPATH=src python scripts/landmarks_bench.py --compare before.json after.json

Not part of the suite: one run reads a few hundred MB of map and takes minutes.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import sys
import threading
import time
import zlib
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import numpy as np

#: The file that says a folder is a bench's own home, so the bench never writes into a workspace.
MARKER = ".landmarks-bench"
K = math.radians(1) * 6_371_008.8

#: Real places, each an area read once: centre (lat, lon), size (km east, km north), kinds.
SITES: dict[str, dict[str, Any]] = {
    # the villages V2 was measured on, in the coastal plain west of Taiz
    "v2": {"centre": (13.17, 43.80), "size": (3.0, 3.0), "group": "villages"},
    # the mountains south of Taiz: terraced villages, wadis and tracks, a thin map, Taiz's grid to the north
    "taiz": {"centre": (13.52, 44.05), "size": (26.0, 21.0), "group": "wadis and mountain tracks", "per_kind": 3},
    "taiz-city": {"centre": (13.585, 44.02), "size": (6.0, 6.0), "group": "dense city (Middle East)"},
    "sanaa": {"centre": (15.36, 44.20), "size": (6.0, 6.0), "group": "dense city (Middle East)"},
    "mannheim": {"centre": (49.487, 8.466), "size": (6.0, 6.0), "group": "dense city (Europe), well mapped"},
    "gezira": {"centre": (14.40, 33.52), "size": (6.0, 6.0), "group": "farmland, straight field roads"},
    "steppe": {"centre": (47.55, 35.25), "size": (6.0, 6.0), "group": "farmland, straight field roads"},
    "darfur": {"centre": (13.65, 25.30), "size": (6.0, 6.0), "group": "desert tracks"},
    "landes": {"centre": (44.15, -0.95), "size": (6.0, 6.0), "group": "forest roads, well mapped"},
    "holland": {"centre": (52.05, 5.10), "size": (6.0, 6.0), "group": "well mapped countryside"},
}
KINDS = ("road", "buildings")
#: The classes a thin map lacks first: what mappers trace last.
THIN_CLASSES = frozenset({"track", "minor", "service"})
#: A video frame, and the drone's lens when the analyst does not say it.
FRAME = (1920, 1080)
HFOV_DEG = 70.0
#: The truth is a spot whose frame centre lies this close (and at least TRUTH_MIN_M), its turn this close.
TRUTH_SHARE = 0.12
TRUTH_MIN_M = 30.0
TRUTH_TURN_DEG = 20.0


# -- what the map holds, by class ---------------------------------------------------------------------


@dataclass
class Road:
    """A map road as the detail tiles draw it, cut at its tile's edges: its class and centreline (metres)."""

    kind: str
    points: np.ndarray


def map_roads(data: Any, mvt: Any, prepared: str, stack: Any) -> list[Road]:
    """Every road of the area's detail tiles with its class, each piece kept to its own tile."""
    tiles = data.area_tiles(prepared)
    painter = data.Painter(stack.grid, tiles.detail_box)
    out: list[Road] = []
    for key in tiles.osm:
        body = data.kept_openfreemap(key)
        if body is None:
            continue
        for points, properties in mvt.read_lines(body, "transportation"):
            if properties.get("brunnel") == "tunnel":
                continue
            kind = str(properties.get("class") or "").removesuffix("_construction")
            if kind not in data.ROAD_WIDTH_M:
                continue
            for piece in _in_tile(np.asarray(points, dtype=np.float64)):
                _, metres = painter.split([[tuple(p) for p in piece]], key, (0, 1, 0, 1), 1)
                out.append(Road(kind, metres[0]))
    return out


def _in_tile(points: np.ndarray) -> list[np.ndarray]:
    """A line's runs inside its tile (fractions 0 to 1), so a road in two tiles' buffers is kept once."""
    inside = (points >= 0).all(axis=1) & (points <= 1).all(axis=1)
    runs: list[np.ndarray] = []
    start = None
    for i, ok in enumerate(inside):
        if ok and start is None:
            start = max(i - 1, 0)
        if not ok and start is not None:
            runs.append(points[start:i + 1])
            start = None
    if start is not None:
        runs.append(points[start:])
    return [run for run in runs if len(run) >= 2]


def degraded(data: Any, stack: Any, roads: list[Road], keep: np.ndarray, shift: np.ndarray,
             detected: list[tuple[np.ndarray, str]] | None = None) -> Any:
    """The stack with only the map's roads kept, each moved by its shift, drawn again as the data module
    draws them; `detected` roads (seen from space, with who saw them) added as the data module adds them:
    in their own list, painted into the presence 2 m wide, never in `lines`. Without, the map holds none."""
    grid = stack.grid
    ss = 5
    px_m = grid.res_m / ss
    import cv2

    def draw(lines: list[np.ndarray], widths: list[float]) -> np.ndarray:
        canvas = np.zeros((grid.height * ss, grid.width * ss), np.uint8)
        by_width: dict[int, list[np.ndarray]] = {}
        for line, width in zip(lines, widths):
            col, row = grid.cell(line[:, 0], line[:, 1])
            px = np.round((np.stack([col, row], axis=1) * ss - 0.5) * 8).astype(np.int32)
            by_width.setdefault(max(1, round(width / px_m)), []).append(px.reshape(-1, 1, 2))
        for thickness, group in by_width.items():
            cv2.polylines(canvas, group, False, 255, thickness, cv2.LINE_8, 3)
        share = canvas.reshape(grid.height, ss, grid.width, ss).mean(axis=(1, 3), dtype=np.float32)
        return share / np.float32(255)

    kept = [road.points + shift[i] for i, road in enumerate(roads) if keep[i]]
    widths = [data.ROAD_WIDTH_M[road.kind] for i, road in enumerate(roads) if keep[i]]
    mapped = draw(kept, widths)
    out = replace(stack, presence=dict(stack.presence), origin=dict(stack.origin), lines=dict(stack.lines))
    out.presence["road"] = mapped
    out.lines["road"] = [line.astype(np.float32) for line in kept]
    origin = np.where(mapped > 0, np.uint8(1), np.uint8(0))
    # (set as attributes: a stack from before the roads seen from space holds no such fields)
    out.detected, out.detected_origin, out.mapped = {}, {}, {}
    if detected:
        seen = draw([line for line, _ in detected], [2.0] * len(detected))
        out.presence["road"] = np.maximum(mapped, seen)
        codes = {"Microsoft": 5}
        code = np.uint8(codes.get(detected[0][1], 4))
        origin = np.where(mapped > 0, np.uint8(1), np.where(seen > 0, code, np.uint8(0)))
        out.detected = {"road": [line.astype(np.float32) for line, _ in detected]}
        out.detected_origin = {"road": [who for _, who in detected]}
        out.mapped = {"road": mapped}
    out.origin["road"] = origin.astype(np.uint8)
    return out


# -- frames made from the map ----------------------------------------------------------------------


@dataclass
class Frame:
    """A drone frame laid on the map: where its centre falls, its turn, its camera and its scale."""

    name: str
    kind: str
    centre: np.ndarray
    turn: float
    view: str
    k: float
    tilt: float = 0.0
    houses: int = 0
    site: str = ""


def _sampled(line: np.ndarray, step: float) -> np.ndarray:
    seg = np.hypot(*np.diff(line, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(seg)])
    if along[-1] <= 0:
        return line[:1]
    at = np.linspace(0.0, along[-1], max(2, int(math.ceil(along[-1] / step)) + 1))
    return np.stack([np.interp(at, along, line[:, 0]), np.interp(at, along, line[:, 1])], axis=1)


def _density(roads: list[Road], stack: Any, cell: float) -> tuple[np.ndarray, np.ndarray, tuple[float, float]]:
    """Road metres per cell `cell` wide over the stack's grid, all of them and the thin classes'."""
    grid = stack.grid
    shape = (int(grid.height * grid.res_m // cell) + 1, int(grid.width * grid.res_m // cell) + 1)
    every, thin = np.zeros(shape), np.zeros(shape)
    for road in roads:
        pts = _sampled(road.points, 10.0)
        col = ((pts[:, 0] - grid.x0) // cell).astype(int)
        row = ((grid.top - pts[:, 1]) // cell).astype(int)
        ok = (row >= 0) & (row < shape[0]) & (col >= 0) & (col < shape[1])
        np.add.at(every, (row[ok], col[ok]), 10.0)
        if road.kind in THIN_CLASSES:
            np.add.at(thin, (row[ok], col[ok]), 10.0)
    return every, thin, (grid.x0, grid.top)


def _box_sum(raster: np.ndarray, r: int) -> np.ndarray:
    import cv2

    return cv2.boxFilter(raster.astype(np.float32), -1, (2 * r + 1, 2 * r + 1), normalize=False,
                         borderType=cv2.BORDER_CONSTANT)


def pick_frames(site: str, stack: Any, roads: list[Road], area_xy: np.ndarray, rng: np.random.Generator,
                worth: Any = None) -> tuple[list[Frame], np.ndarray]:
    """Places to make frames at: the V2 villages, or elsewhere a mix of town, village, tracks and roads
    (`per_kind` of each found, one each unless the site says) and a small frame as a zoomed drone sees,
    each a frame `worth` tracing (three roads at least, as long as the frame is wide together); and the
    site's most built place (metres), the decoy a city lays beside the truth."""
    centres = np.array([np.asarray(f, dtype=np.float64).reshape(-1, 2).mean(axis=0) for f in stack.footprints]) \
        if stack.footprints else np.zeros((0, 2))
    lo, hi = area_xy.min(axis=0) + 600, area_xy.max(axis=0) - 600
    frames: list[Frame] = []
    if site == "v2":
        inside = ((centres >= lo) & (centres <= hi)).all(axis=1)
        near = np.array([int((np.hypot(*(centres - c).T) < 120).sum()) for c in centres]) * inside
        picked: list[np.ndarray] = []
        for i in np.argsort(-near):
            if all(np.hypot(*(centres[i] - p)) > 700 for p in picked):
                picked.append(centres[i])
            if len(picked) == 3:
                break
        for v, (village, turn) in enumerate(zip(picked, (37.0, 200.0, 115.0))):
            at = village + (20.0, -15.0)
            frames.append(Frame(f"v2-village{v}-nadir", "village", at, turn, "nadir", 0.12, houses=10, site=site))
            frames.append(Frame(f"v2-village{v}-oblique", "village", at, turn, "oblique", 0.1, 45.0, houses=10,
                                site=site))
        return frames, (picked[0] if picked else (lo + hi) / 2)
    cell = 100.0
    every, thin, (x0, top) = _density(roads, stack, cell)
    roads_near = _box_sum(every, 2)  # within about 250 m
    thin_near = _box_sum(thin, 2)
    homes = np.zeros_like(every)
    if len(centres):
        col = ((centres[:, 0] - x0) // cell).astype(int)
        row = ((top - centres[:, 1]) // cell).astype(int)
        ok = (row >= 0) & (row < homes.shape[0]) & (col >= 0) & (col < homes.shape[1])
        np.add.at(homes, (row[ok], col[ok]), 1.0)
    homes_near = _box_sum(homes, 2)
    rows, cols = np.mgrid[0:every.shape[0], 0:every.shape[1]]
    cx, cy = x0 + (cols + 0.5) * cell, top - (rows + 0.5) * cell
    inside = (cx >= lo[0]) & (cx <= hi[0]) & (cy >= lo[1]) & (cy <= hi[1])
    kinds = {
        # tracks in open country: a frame that is all tracks, a house or two
        "tracks": inside & (roads_near >= 700) & (thin_near >= 0.7 * roads_near) & (homes_near <= 6),
        "village": inside & (roads_near >= 500) & (homes_near >= 25) & (homes_near < 150),
        "roads": inside & (roads_near >= 900),
    }
    if site != "taiz":
        kinds = {"town": inside & (roads_near >= 1500) & (homes_near >= 150), **kinds,
                 "small": inside & (roads_near >= 500)}
    most = int(SITES[site].get("per_kind", 1))
    taken: list[np.ndarray] = []
    focal = FRAME[0] / 2 / math.tan(math.radians(HFOV_DEG) / 2)
    for kind, mask in kinds.items():
        spots = np.flatnonzero(mask.ravel())
        rng.shuffle(spots)
        count = 0
        for s in spots[:400]:
            at = np.array([cx.ravel()[s], cy.ravel()[s]])
            if any(np.hypot(*(at - t)) < 1500 for t in taken):
                continue
            turn = float(rng.uniform(0, 360))
            view = "oblique" if count == 2 else "nadir"
            # a zoomed drone's frame is some 130 m wide, the others 210 to 450 m
            height = float(rng.uniform(90, 110)) if kind == "small" else float(rng.uniform(180, 320))
            tilt = 40.0 if view == "oblique" else 0.0
            k = height / (focal * math.cos(math.radians(tilt)))
            frame = Frame(f"{site}-{kind}{count}-{view}", kind, at, turn, view, k, tilt,
                          houses=10 if kind in ("village", "town") else 0, site=site)
            if worth is not None and not worth(frame):
                continue
            taken.append(at)
            frames.append(frame)
            count += 1
            if count == most:
                break
    densest = int(np.argmax(np.where(inside, homes_near, -1)))
    return frames, np.array([cx.ravel()[densest], cy.ravel()[densest]])


def _to_frame(cam: Any, frame: Frame, pts: np.ndarray) -> np.ndarray:
    d = np.asarray(pts, dtype=np.float64).reshape(-1, 2) - frame.centre
    t = math.radians(frame.turn)
    x = d[:, 0] * math.cos(t) - d[:, 1] * math.sin(t)
    y = d[:, 0] * math.sin(t) + d[:, 1] * math.cos(t)
    return cam.unrectify(np.stack([x, y], axis=1) / frame.k)


def _simplify(pts: np.ndarray, eps: float) -> np.ndarray:
    """Douglas-Peucker: the few points a hand puts down along a road."""
    if len(pts) <= 2:
        return pts
    a, b = pts[0], pts[-1]
    ab = b - a
    n = float(np.hypot(*ab))
    if n == 0:
        d = np.hypot(*(pts - a).T)
    else:
        d = np.abs(ab[0] * (pts[:, 1] - a[1]) - ab[1] * (pts[:, 0] - a[0])) / n
    i = int(np.argmax(d))
    if d[i] <= eps:
        return np.array([a, b])
    return np.concatenate([_simplify(pts[:i + 1], eps)[:-1], _simplify(pts[i:], eps)])


def _hand(uv: np.ndarray, rng: np.random.Generator, jitter: float, wobble: float) -> np.ndarray:
    """Frame shares as a hand traces them: each point a little off, the whole line wandering slowly."""
    n = len(uv)
    slow = np.cumsum(rng.normal(0, 1, (n, 2)), axis=0)
    slow -= np.linspace(slow[0], slow[-1], n)  # a bridge: ends held, the middle wanders
    slow *= wobble / max(float(np.abs(slow).max()), 1e-9)
    aspect = np.array([1.0, FRAME[0] / FRAME[1]])
    return uv + (rng.normal(0, jitter, (n, 2)) + slow) * aspect


def _to_ground(cam: Any, frame: Frame, uv: np.ndarray) -> np.ndarray:
    """Frame shares back to metres on the ground (`_to_frame` undone)."""
    x, y = (cam.rectify(np.asarray(uv, dtype=np.float64).reshape(-1, 2)) * frame.k).T
    t = math.radians(frame.turn)
    return frame.centre + np.stack([x * math.cos(t) + y * math.sin(t), -x * math.sin(t) + y * math.cos(t)], axis=1)


#: A patch traced empty stands this far (metres) from every building and road the ground holds, its sides
#: these shares of the frame's width, at most EMPTY_MOST of them.
EMPTY_CLEAR_M = 8.0
EMPTY_SIDES = (0.22, 0.16, 0.11)
EMPTY_MOST = 2


def empty_patches(above: Any, cam: Any, frame: Frame, roads: list[Road], stack: Any,
                  rng: np.random.Generator) -> list[Any]:
    """Patches of the frame where the ground holds no building (and, where it holds no road either, neither),
    as an analyst traces Nothing here: squares of the frame, the largest first, kept apart, a little off."""
    reach = 2.5 * frame.k * FRAME[0]
    homes = [np.asarray(f, dtype=np.float64).reshape(-1, 2) for f in stack.footprints]
    homes = [h for h in homes if len(h) and np.hypot(*(h.mean(axis=0) - frame.centre)) < reach]
    home_pts = np.concatenate(homes) if homes else np.zeros((0, 2))
    lines = [_sampled(r.points, 4.0) for r in roads if np.hypot(*(r.points - frame.centre).T).min() < reach]
    road_pts = np.concatenate(lines) if lines else np.zeros((0, 2))
    aspect = FRAME[0] / FRAME[1]
    out: list[Any] = []
    taken: list[tuple[float, float, float]] = []
    for side in EMPTY_SIDES:
        half_u, half_v = side / 2, side * aspect / 2
        spots = [(u, v) for u in np.arange(0.12, 0.89, 0.04) for v in np.arange(0.12, 0.89, 0.04)
                 if half_u <= u <= 1 - half_u and half_v <= v <= 1 - half_v]
        rng.shuffle(spots)
        for u, v in spots:
            if len(out) >= EMPTY_MOST:
                return out
            if any(abs(u - tu) < (half_u + th) and abs(v - tv) < (half_v + th * aspect) for tu, tv, th in taken):
                continue
            uv = np.array([[u - half_u, v - half_v], [u + half_u, v - half_v], [u + half_u, v + half_v],
                           [u - half_u, v + half_v]])
            ring = _to_ground(cam, frame, uv)
            if not np.isfinite(ring).all():
                continue

            def near(points: np.ndarray) -> bool:
                if not len(points):
                    return False
                lo, hi = ring.min(axis=0) - EMPTY_CLEAR_M, ring.max(axis=0) + EMPTY_CLEAR_M
                some = points[((points >= lo) & (points <= hi)).all(axis=1)]
                if not len(some):
                    return False
                inside = above.above_match._inside(some, ring)
                return bool(inside.any() or (above.above_match._edge_gaps(some, ring) <= EMPTY_CLEAR_M).any())

            if near(home_pts):
                continue
            none = "buildings" if near(road_pts) else "both"
            traced = uv + rng.normal(0, 0.004, uv.shape)
            out.append(above.Element(id=f"z{len(out)}", kind="empty", shape="polygon",
                                     points=tuple(map(tuple, traced)), none=none))
            taken.append((u, v, half_u))
    return out


def trace(above: Any, cam: Any, frame: Frame, roads: list[Road], stack: Any, rng: np.random.Generator, *,
          hand: tuple[float, float] = (0.003, 0.008), third: bool = False, width_wrong: float | None = None,
          houses: int | None = None, everything: bool = False,
          empty: np.random.Generator | None = None) -> list[Any]:
    """The frame's roads (and houses) as an analyst traces them, from the whole map (the ground shows what
    the map lacks too); with `empty` (its own randomness, so the rest is traced alike), a patch or two where
    the ground holds nothing (`empty_patches`)."""
    def ok(uv: np.ndarray) -> np.ndarray:
        return np.isfinite(uv).all(axis=1) & (uv >= -0.01).all(axis=1) & (uv <= 1.01).all(axis=1)

    keep_box = (0.0, 1.0)
    axis = 0
    runs: list[np.ndarray] = []
    for road in roads:
        if np.hypot(*(road.points - frame.centre).T).min() > 2.5 * frame.k * FRAME[0]:
            continue
        uv = _to_frame(cam, frame, _sampled(road.points, 6.0))
        good = ok(uv)
        run: list[np.ndarray] = []
        for p, inside in zip(uv, good):
            if inside:
                run.append(p)
            elif run:
                runs.append(np.array(run))
                run = []
        if run:
            runs.append(np.array(run))
    runs = [r for r in runs if len(r) >= 2]
    if third and runs:
        # the third of the frame (a strip along its longer side) holding the most road
        axis = 0
        best = max(range(3), key=lambda j: sum(float(((r[:, axis] >= j / 3) & (r[:, axis] <= (j + 1) / 3)).sum())
                                              for r in runs))
        keep_box = (best / 3, (best + 1) / 3)
        cut: list[np.ndarray] = []
        for r in runs:
            inside = (r[:, axis] >= keep_box[0]) & (r[:, axis] <= keep_box[1])
            run = []
            for p, good_ in zip(r, inside):
                if good_:
                    run.append(p)
                elif run:
                    cut.append(np.array(run))
                    run = []
            if run:
                cut.append(np.array(run))
        runs = [r for r in cut if len(r) >= 2]
    length = [float(np.hypot(*(np.diff(r, axis=0) * FRAME).T).sum()) / FRAME[0] for r in runs]
    # an analyst traces the longest few; told the frame is traced whole, every road it shows
    shortest, most = (0.02, 40) if everything else (0.06, 8)
    runs = [r for r, n in sorted(zip(runs, length), key=lambda rn: -rn[1]) if n > shortest][:most]
    out: list[Any] = []
    for i, r in enumerate(runs):
        pts = _simplify(_hand(r, rng, *hand), 0.004)
        width = None
        width_m = None
        if width_wrong is not None:
            # a road about 5 m wide traced `width_wrong` times as wide, its width unsaid (the scale is read
            # from it, as wide as roads are unless said)
            width = 5.0 / frame.k / FRAME[0] * width_wrong
        out.append(above.Element(id=f"r{i}", kind="road", shape="line", points=tuple(map(tuple, pts)),
                                 width=width, width_m=width_m))
    count = frame.houses if houses is None else houses
    if everything:
        count = 10_000
    if count:
        import cv2

        rings = [np.asarray(f, dtype=np.float64).reshape(-1, 2) for f in stack.footprints]
        near = sorted((float(np.hypot(*(ring.mean(axis=0) - frame.centre))), j) for j, ring in enumerate(rings)
                      if len(ring) >= 3 and np.hypot(*(ring.mean(axis=0) - frame.centre)) < 900)
        taken = 0
        for _, j in near:
            if taken >= count:
                break
            rect = cv2.boxPoints(cv2.minAreaRect(rings[j].astype(np.float32))).astype(np.float64)
            rect = rect + rng.normal(0, 1.0, rect.shape)
            uv = _to_frame(cam, frame, rect)
            if not ok(uv).all() or (third and not ((uv[:, axis] >= keep_box[0]) & (uv[:, axis] <= keep_box[1])).all()):
                continue
            out.append(above.Element(id=f"h{taken}", kind="buildings", shape="polygon", points=tuple(map(tuple, uv))))
            taken += 1
    if empty is not None and getattr(above, "EMPTY", None):
        out += empty_patches(above, cam, frame, roads, stack, empty)
    return out


# -- the cases -------------------------------------------------------------------------------------


@dataclass
class Case:
    name: str
    frame: Frame
    #: Map: the share of the thin classes it lacks, how far its roads stand off (metres), and whether the
    #: roads it lacks are seen from space instead.
    thin: float = 0.0
    offset: float = 0.0
    detected: bool = False
    #: The frame shows the roads seen from space too (the ground holds what the map lacks); `detected`
    #: then says whether the map searched holds them.
    ground: bool = False
    #: Trace: only a third of the frame, a width traced this many times too wide, roads only.
    third: bool = False
    widths: float | None = None
    houses: int | None = None
    #: The search's area: "local" (4 by 4 km round the truth) or "big" (the whole site).
    area: str = "local"
    #: Every road and house the frame shows traced, and said so (`Pattern.complete`, where the engine has it).
    complete: bool = False
    #: The drone's lens left unsaid (its height said), as when the file says nothing.
    lens_unsaid: bool = False
    #: The frame was taken zoomed in, this many degrees wide, from as high as that makes it; its height said,
    #: its lens not (straight down frames only: the ground they show is the same).
    zoom_deg: float | None = None
    #: A patch or two traced where the ground holds nothing (Nothing here), where the engine has it.
    empty: bool = False
    notes: list[str] = field(default_factory=list)


VARIANTS: dict[str, dict[str, Any]] = {
    "clean": {},
    "thin30": {"thin": 0.3},
    "thin50": {"thin": 0.5},
    "thin70": {"thin": 0.7},
    "offset5": {"offset": 5.0},
    "offset10": {"offset": 10.0},
    "offset15": {"offset": 15.0},
    "partial": {"third": True},
    "widths": {"widths": 1.6},
    "reality": {"thin": 0.5, "offset": 10.0, "third": True},
    # the tracks the map lacks, four in five seen from space a few metres off (simulated)
    "thin50-seen": {"thin": 0.5, "detected": True},
    "reality-seen": {"thin": 0.5, "offset": 10.0, "third": True, "detected": True},
    # the frame traced from the map and the roads Meta and Microsoft saw that it lacks (real), searched on
    # the map alone, then on the map with them
    "ground": {"ground": True},
    "ground-seen": {"ground": True, "detected": True},
    "ground-partial": {"ground": True, "third": True},
    "ground-partial-seen": {"ground": True, "third": True, "detected": True},
    "lens-unsaid": {"lens_unsaid": True},
    "zoomed": {"zoom_deg": 30.0},
    "complete": {"complete": True},
    # the truth's area widened to the site's most built place: a town's grid beside it
    "decoy": {"area": "decoy"},
    "decoy-complete": {"area": "decoy", "complete": True},
    "thin50-complete": {"thin": 0.5, "complete": True},
    "ground-complete-seen": {"ground": True, "detected": True, "complete": True},
    "big-clean": {"area": "big"},
    "big-thin50": {"thin": 0.5, "area": "big"},
    "big-reality": {"thin": 0.5, "offset": 10.0, "third": True, "area": "big"},
    "big-ground-seen": {"ground": True, "detected": True, "area": "big"},
    # a patch or two of the frame traced as holding nothing, where the ground holds nothing
    "empty": {"empty": True},
    "thin50-empty": {"thin": 0.5, "empty": True},
    "decoy-empty": {"area": "decoy", "empty": True},
}
#: An `-empty` variant is its base variant's case, traced alike over the same area, its patches added.
def base_variant(variant: str) -> str:
    return "clean" if variant == "empty" else variant.removesuffix("-empty")


#: The V2 set: undegraded, each frame with its roads and houses, its houses alone, its roads and four houses.
V2_VARIANTS: dict[str, dict[str, Any]] = {"roads+houses": {}, "houses": {"roads": False}, "roads+4": {"houses": 4}}


class Peak:
    """The process's resident memory sampled every 20 ms while a case runs: its peak, MB."""

    def __init__(self) -> None:
        self.peak = 0.0
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    @staticmethod
    def now() -> float:
        try:
            with open("/proc/self/statm") as handle:
                return int(handle.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / 2**20
        except (OSError, ValueError, IndexError):
            import resource

            return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024

    def _run(self) -> None:
        while not self._stop.wait(0.02):
            self.peak = max(self.peak, self.now())

    def __enter__(self) -> Peak:
        self.peak = self.now()
        self._thread.start()
        return self

    def __exit__(self, *_exc: object) -> None:
        self._stop.set()
        self._thread.join()


def square_round(centre: np.ndarray, size_m: float, grid: Any, rng: np.random.Generator) -> list[tuple[float, float]]:
    """A square area `size_m` wide holding `centre`, not centred on it (the truth is never the middle)."""
    off = rng.uniform(-0.3, 0.3, 2) * size_m
    mid = centre + off
    half = size_m / 2
    xs = np.array([mid[0] - half, mid[0] + half, mid[0] + half, mid[0] - half])
    ys = np.array([mid[1] - half, mid[1] - half, mid[1] + half, mid[1] + half])
    lat, lon = grid.latlon(xs, ys)
    return [(float(a), float(o)) for a, o in zip(lat, lon)]


def box_round(points: list[np.ndarray], margin: float, grid: Any) -> list[tuple[float, float]]:
    """The box holding points (metres), `margin` round them: the truth and a town beside it."""
    pts = np.asarray(points, dtype=np.float64)
    (x0, y0), (x1, y1) = pts.min(axis=0) - margin, pts.max(axis=0) + margin
    lat, lon = grid.latlon(np.array([x0, x1, x1, x0]), np.array([y0, y0, y1, y1]))
    return [(float(a), float(o)) for a, o in zip(lat, lon)]


def site_area(site: dict[str, Any]) -> list[tuple[float, float]]:
    lat0, lon0 = site["centre"]
    w, h = site["size"]
    dlat = h * 500 / K
    dlon = w * 500 / (K * math.cos(math.radians(lat0)))
    return [(lat0 - dlat, lon0 - dlon), (lat0 - dlat, lon0 + dlon), (lat0 + dlat, lon0 + dlon), (lat0 + dlat, lon0 - dlon)]


def judge(stack: Any, result: dict[str, Any], frame: Frame) -> dict[str, Any]:
    """Where the truth ranks among the spots, and how many tie above it (as many against and found)."""
    near = max(TRUTH_MIN_M, TRUTH_SHARE * frame.k * FRAME[0])
    spots = result.get("spots", [])
    truth = None
    for i, spot in enumerate(spots):
        x, y = stack.grid.xy(np.array(spot["frame_centre"][0]), np.array(spot["frame_centre"][1]))
        turn_off = abs((spot["turn"] - frame.turn + 180.0) % 360.0 - 180.0)
        if math.hypot(float(x) - frame.centre[0], float(y) - frame.centre[1]) <= near and turn_off <= TRUTH_TURN_DEG:
            truth = i
            break
    top = spots[0] if spots else {}
    out: dict[str, Any] = {"rank": None if truth is None else truth + 1, "spots": len(spots),
                           "top": {k: top.get(k) for k in ("found", "against", "unknown", "of", "score")}}
    if truth is not None:
        spot = spots[truth]
        x, y = stack.grid.xy(np.array(spot["frame_centre"][0]), np.array(spot["frame_centre"][1]))
        level = (spot["against"], spot["found"])
        out.update({
            "err_m": round(math.hypot(float(x) - frame.centre[0], float(y) - frame.centre[1]), 1),
            "turn_err": round(abs((spot["turn"] - frame.turn + 180.0) % 360.0 - 180.0), 1),
            "scale_err": round(spot["metres_per_px"] / frame.k - 1, 3),
            "truth": {k: spot.get(k) for k in ("found", "against", "unknown", "of", "score", "against_more")},
            "truth_empty": [zone.get("state") for zone in spot.get("empty", [])],
            "ties_above": sum(1 for s in spots[:truth] if (s["against"], s["found"]) == level),
        })
    return out


def camera_for(above: Any, frame: Frame) -> Any:
    """The camera that took a frame: the drone's lens, straight down or tilted."""
    if frame.view == "oblique":
        shape = above.Pattern(FRAME[0], FRAME[1], (), view="oblique", tilt_deg=frame.tilt,
                              lens=above.Lens(hfov_deg=HFOV_DEG))
        return above.camera(shape)
    return above.Camera(FRAME[0], FRAME[1], FRAME[0] / 2 / math.tan(math.radians(HFOV_DEG) / 2))


class Stages:
    """Where the truth is lost: the search's first look closer (`_first`) and its closer read (`_closer`)
    wrapped while a case runs, each place they are given and give kept, to say where the truth stood."""

    def __init__(self, above: Any) -> None:
        self.above = above
        self.given: list[tuple[float, float, float, float]] = []
        self.firsts: list[tuple[float, float, float, float]] = []
        self.closers: list[tuple[float, float, float, float]] = []
        self.saved = {name: getattr(above, name) for name in ("_first", "_closer") if hasattr(above, name)}
        for name, kept in self.saved.items():
            setattr(above, name, self._wrap(name, kept))

    @staticmethod
    def _pose_in(args: tuple[Any, ...]) -> Any:
        return next((a for a in args if hasattr(a, "turn") and hasattr(a, "x") and hasattr(a, "k")), None)

    def _wrap(self, name: str, kept: Any) -> Any:
        def wrapped(*args: Any, **kwargs: Any) -> Any:
            got = kept(*args, **kwargs)
            pose = self._pose_in(args)
            if name == "_first" and pose is not None:
                self.given.append((pose.x, pose.y, pose.turn, pose.odds))
                self.firsts.append((got.x, got.y, got.turn, got.score))
            if name == "_closer":
                self.closers.append((got.x, got.y, got.turn, got.score))
            return got

        return wrapped

    def undo(self) -> None:
        for name, kept in self.saved.items():
            setattr(self.above, name, kept)

    def judge(self, above: Any, pattern: Any, frame: Frame) -> dict[str, Any]:
        """The rank of the first reading near the truth's pattern centre at each stage, by that stage's order."""
        cam = above.camera(pattern)
        anchor = above.trace(pattern, cam).anchor
        t = math.radians(frame.turn)
        ax, ay = anchor * frame.k
        truth = frame.centre + (ax * math.cos(t) + ay * math.sin(t), -ax * math.sin(t) + ay * math.cos(t))
        near = max(TRUTH_MIN_M, TRUTH_SHARE * frame.k * FRAME[0])

        def rank(rows: list[tuple[float, float, float, float]]) -> int | None:
            order = sorted(range(len(rows)), key=lambda i: -rows[i][3])
            for r, i in enumerate(order):
                x, y, turn, _ = rows[i]
                if math.hypot(x - truth[0], y - truth[1]) <= near + 30.0 and \
                        abs((turn - frame.turn + 180.0) % 360.0 - 180.0) <= TRUTH_TURN_DEG:
                    return r + 1
            return None

        return {"coarse": rank(self.given), "first": rank(self.firsts), "closer": rank(self.closers),
                "shortlist": len(self.given)}


def run_case(above: Any, g: Any, stack: Any, area: list[tuple[float, float]], case: Case, elements: list[Any],
             height: float, stages: bool = False, probe: bool = False) -> dict[str, Any]:
    frame = case.frame
    # the lens as a drone's file says it (unsaid only when the case asks), so every engine searches the same
    # scales: what is measured is the matching
    said = frame.view == "oblique" or (frame.site != "v2" and not case.lens_unsaid and case.zoom_deg is None)
    lens = above.Lens(hfov_deg=HFOV_DEG) if said else None
    kw: dict[str, Any] = {}
    if case.zoom_deg is not None and frame.view == "nadir":
        height = frame.k * FRAME[0] / 2 / math.tan(math.radians(case.zoom_deg) / 2)
    if case.widths is None and frame.site != "v2":
        # the drone's height as an analyst guesses it (V2's frames read their scale off the houses, a wrong
        # width's off the roads)
        kw["height_m"] = (round(height * 0.8, 1), round(height * 1.25, 1))
    if case.complete and "complete" in getattr(above.Pattern, "__dataclass_fields__", {}):
        kw["complete"] = True
    pattern = above.Pattern(FRAME[0], FRAME[1], tuple(elements), view=frame.view,
                            tilt_deg=frame.tilt if frame.view == "oblique" else None, lens=lens, **kw)
    row: dict[str, Any] = {"case": case.name, "frame": frame.name, "kind": frame.kind, "view": frame.view,
                           "elements": len(elements), "area": case.area,
                           "empty": [e.none for e in elements if e.kind == "empty"]}
    started = time.monotonic()
    seen = Stages(above) if stages else None
    try:
        with Peak() as peak:
            base = Peak.now()
            result = above.search(stack, area, pattern)
    except ValueError as exc:
        row["error"] = str(exc)
        return row
    finally:
        if seen is not None:
            seen.undo()
    if seen is not None:
        row["stages"] = seen.judge(above, pattern, frame)
    row["took_s"] = round(time.monotonic() - started, 2)
    row["peak_mb"] = round(peak.peak)
    row["peak_over_mb"] = round(peak.peak - base)
    row["searched"] = result.get("searched")
    row["scale"] = result.get("scale")
    row.update(judge(stack, result, frame))
    if probe and row.get("rank") != 1 and case.area != "big":
        # the truth read where it lies (the analyst's yes there), so a lost truth says how well it fits
        lat, lon = stack.grid.latlon(np.array(frame.centre[0]), np.array(frame.centre[1]))
        probed = above.search(stack, area, pattern, checks=[g.Check(float(lat), float(lon), "frame", "yes")])
        held = next((s for s in probed.get("spots", []) if s.get("verdict") == "yes"), None)
        if held is not None:
            row["truth_score"] = held.get("score")
            row["above_truth"] = sum(1 for s in result.get("spots", [])[:(row.get("rank") or 21) - 1]
                                     if (s.get("score") or 0) >= (held.get("score") or 0))
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--home", help="the bench's own AZIMUT_HOME (its tile cache)")
    parser.add_argument("--fetch", action="store_true", help="let the app's readers fill the cache")
    parser.add_argument("--sites", default="v2,taiz")
    parser.add_argument("--variants", default="", help="comma list (default: every one)")
    parser.add_argument("--only", default="", help="a regular expression on the case names")
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--json", help="write the rows here")
    parser.add_argument("--stages", action="store_true", help="say where a lost truth was lost")
    parser.add_argument("--half", default="all", choices=("A", "B", "all"),
                        help="the frames of one half (tune on A, report on B)")
    parser.add_argument("--probe", action="store_true", help="read a lost truth where it lies, for its fit")
    parser.add_argument("--above", help="another above.py to search with (a baseline), the rest of the app as is")
    parser.add_argument("--compare", nargs=2, metavar=("BEFORE", "AFTER"))
    parser.add_argument("--replay", help="a saved Landmarks search from above (.landmarks/*.json)")
    parser.add_argument("--truth", help="LAT,LON of the replayed frame's centre")
    args = parser.parse_args(argv)
    if args.compare:
        return compare(*args.compare)
    if not args.home:
        parser.error("--home is needed: the bench reads and keeps its tiles there")
    home = Path(args.home).resolve()
    if home.exists() and any(home.iterdir()) and not (home / MARKER).exists():
        parser.error(f"{home} is not a bench home (no {MARKER}): never point the bench at a workspace")
    home.mkdir(parents=True, exist_ok=True)
    (home / MARKER).touch()
    os.environ["AZIMUT_HOME"] = str(home)

    from azimut.engine import mvt, peaks
    from azimut.engine.landmarks import data
    from azimut.engine.landmarks import grid as g

    from azimut.engine.landmarks import above as current

    above: Any = current
    if args.above:
        import importlib.util

        other = importlib.util.spec_from_file_location("azimut.engine.landmarks._bench_above", args.above)
        assert other is not None and other.loader is not None
        above = importlib.util.module_from_spec(other)
        sys.modules[other.name] = above
        other.loader.exec_module(above)

    if not args.fetch:
        def refuse(*_a: object, **_k: object) -> Any:
            raise OSError("the bench runs offline: --fetch to read the network")

        peaks.fetch_vector_tile = refuse  # type: ignore[assignment]
        data._overture_fetch = refuse  # type: ignore[assignment]
        data._base_fetch = refuse  # type: ignore[assignment]
        data._worldcover_fetch = refuse  # type: ignore[assignment]
        mlroads = getattr(data, "mlroads", None)
        if mlroads is not None:
            mlroads.fetch_meta = refuse

    if args.replay:
        return replay(above, data, g, args)

    only = re.compile(args.only) if args.only else None
    rows: list[dict[str, Any]] = []
    for site_name in [s for s in args.sites.split(",") if s]:
        site = SITES[site_name]
        area = site_area(site)
        prepared = data.prepare(area, list(KINDS), reach_m=1000.0)
        if not data.wait_idle(1800):
            print(f"[{site_name}] the map did not load in time", flush=True)
            return 1
        stack = data.stack(prepared)
        if stack is None:
            print(f"[{site_name}] no map: {data.status(prepared)}", flush=True)
            return 1
        roads = map_roads(data, mvt, prepared, stack)
        detected = getattr(stack, "detected", None) or {}
        origins = getattr(stack, "detected_origin", None) or {}
        seen = list(zip([np.asarray(line, dtype=np.float64) for line in detected.get("road", [])],
                        origins.get("road", [])))
        rng = np.random.default_rng(args.seed)
        area_xy = np.stack(stack.grid.xy(np.array([p[0] for p in area]), np.array([p[1] for p in area])), axis=1)
        def worth(frame: Frame) -> bool:
            runs = trace(above, camera_for(above, frame), frame, roads, stack, np.random.default_rng(0),
                         hand=(0.0, 0.0), houses=0)
            length = sum(float(np.hypot(*(np.diff(np.asarray(e.points), axis=0) * FRAME).T).sum()) for e in runs)
            return len(runs) >= 3 and length >= FRAME[0]

        frames, densest = pick_frames(site_name, stack, roads, area_xy, rng, worth)
        if args.half in ("A", "B"):
            frames = [f for f in frames if zlib.crc32(f.name.encode()) % 2 == "AB".index(args.half)]
        print(f"[{site_name}] {len(roads)} roads ({sum(r.kind in THIN_CLASSES for r in roads)} thin classes), "
              f"{len(stack.footprints)} footprints, grid {stack.grid.width}x{stack.grid.height} at "
              f"{stack.grid.res_m} m; {len(frames)} frames", flush=True)
        variants: dict[str, dict[str, Any]] = V2_VARIANTS if site_name == "v2" else VARIANTS
        wanted = [v for v in (args.variants.split(",") if args.variants else variants) if v in variants]
        made: dict[tuple[float, float, bool, bool], Any] = {}
        for frame in frames:
            for variant in wanted:
                name = f"{frame.name}/{variant}"
                if only is not None and not only.search(name):
                    continue
                spec = dict(variants[variant])
                roads_traced = spec.pop("roads", True)
                case = Case(name, frame, **spec)
                # an -empty variant is traced and searched as its base, its patches added
                same = f"{frame.name}/{base_variant(variant)}"
                case_rng = np.random.default_rng([args.seed, zlib.crc32(same.encode())])
                empty_rng = np.random.default_rng([args.seed, zlib.crc32(name.encode()), 7]) if case.empty else None
                cam = camera_for(above, frame)
                shown = roads + [Road("track", line) for line, _ in seen] if case.ground else roads
                elements = trace(above, cam, frame, shown if roads_traced else [], stack, case_rng,
                                 third=case.third, width_wrong=case.widths, houses=case.houses,
                                 everything=case.complete, empty=empty_rng)
                height = frame.k * cam.f * math.cos(cam.tilt)
                key = (case.thin, case.offset, case.detected, case.ground)
                if key not in made:
                    made[key] = map_for(data, stack, roads, case, args.seed, seen)
                if len(made) > 6:
                    made.pop(next(iter(made)))
                used = made[key]
                if case.area == "big":
                    search_area = area
                elif case.area == "decoy":
                    search_area = box_round([frame.centre, densest], 1500.0, stack.grid)
                else:
                    search_area = square_round(frame.centre, 4000.0, stack.grid, case_rng)
                row = run_case(above, g, used, search_area, case, elements, height, args.stages, args.probe)
                row["group"] = SITES[site_name]["group"]
                row["site"] = site_name
                row["half"] = "AB"[zlib.crc32(frame.name.encode()) % 2]
                row["map"] = {"thin": case.thin, "offset": case.offset, "seen": case.detected, "ground": case.ground,
                              "seen_roads": len(seen)}
                rows.append(row)
                print(json.dumps(row), flush=True)
    summary(rows)
    if args.json:
        Path(args.json).write_text(json.dumps(rows, indent=1))
    return 0


def map_for(data: Any, stack: Any, roads: list[Road], case: Case, seed: int,
            seen: list[tuple[np.ndarray, str]]) -> Any:
    """The site's map as poor as the case asks: the same roads dropped and moved for every frame; with the
    roads seen from space it lacks (`seen`, real) when the frame shows them and the map holds them."""
    rng = np.random.default_rng([seed, int(case.thin * 100), int(case.offset * 10)])
    n = len(roads)
    keep = np.ones(n, dtype=bool)
    if case.thin:
        thin = np.array([r.kind in THIN_CLASSES for r in roads])
        keep = ~(thin & (rng.random(n) < case.thin))
    shift = np.zeros((n, 2))
    if case.offset:
        angle = rng.uniform(0, 2 * math.pi, n)
        size = rng.uniform(case.offset / 3, case.offset, n)
        shift = np.stack([np.cos(angle) * size, np.sin(angle) * size], axis=1)
        a = rng.uniform(0, 2 * math.pi)
        shift += (math.cos(a) * case.offset / 2, math.sin(a) * case.offset / 2)
    detected: list[tuple[np.ndarray, str]] | None = None
    if case.detected and case.ground:
        detected = seen
    elif case.detected:
        # four in five of the roads the map lacks are seen from space, a few metres off
        lost = np.flatnonzero(~keep)
        found = lost[rng.random(len(lost)) < 0.8]
        detected = []
        for i in found:
            a = rng.uniform(0, 2 * math.pi)
            d = rng.uniform(2.0, 8.0)
            detected.append((roads[i].points + (math.cos(a) * d, math.sin(a) * d), "Meta"))
    return degraded(data, stack, roads, keep, shift, detected)


def _firsts(rows: list[dict[str, Any]]) -> str:
    firsts = sum(1 for r in rows if r.get("rank") == 1)
    top5 = sum(1 for r in rows if r.get("rank") is not None and r["rank"] <= 5)
    return f"{firsts}/{len(rows)} first, {top5} top 5"


def summary(rows: list[dict[str, Any]]) -> None:
    """The truth's ranks by variant, then by group (each group's every variant together), then by half."""
    by: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by.setdefault(row["case"].split("/")[-1], []).append(row)
    print(f"{'variant':<22} {'cases':>5} {'first':>5} {'top5':>5} {'lost':>5} {'ties':>5} {'s mean':>7} {'MB max':>7}")
    for variant, group in by.items():
        firsts = sum(1 for r in group if r.get("rank") == 1)
        top5 = sum(1 for r in group if r.get("rank") is not None and r["rank"] <= 5)
        lost = sum(1 for r in group if r.get("rank") is None)
        ties = sum(r.get("ties_above", 0) for r in group)
        took = [r["took_s"] for r in group if "took_s" in r]
        peak = [r["peak_mb"] for r in group if "peak_mb" in r]
        print(f"{variant:<22} {len(group):>5} {firsts:>5} {top5:>5} {lost:>5} {ties:>5} "
              f"{(sum(took) / len(took) if took else 0):>7.1f} {(max(peak) if peak else 0):>7}")
    groups: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        groups.setdefault(row.get("group", "?"), []).append(row)
    for name, group in groups.items():
        print(f"  {name:<40} {_firsts(group)}")
    for half in ("A", "B"):
        part = [r for r in rows if r.get("half") == half]
        if part:
            print(f"  half {half}: {_firsts(part)}")
    print(f"truth first in {sum(1 for r in rows if r.get('rank') == 1)} of {len(rows)}", flush=True)


def compare(before: str, after: str) -> int:
    a = {r["case"]: r for r in json.loads(Path(before).read_text())}
    b = {r["case"]: r for r in json.loads(Path(after).read_text())}
    print(f"{'case':<48} {'rank':>11} {'ties':>7} {'took s':>13} {'peak MB':>11}")
    for name in sorted(set(a) | set(b)):
        x, y = a.get(name, {}), b.get(name, {})

        def pair(key: str) -> str:
            return f"{x.get(key, '-')!s:>5}->{y.get(key, '-')!s:<5}"

        print(f"{name:<48} {pair('rank'):>11} {pair('ties_above'):>7} {pair('took_s'):>13} {pair('peak_mb'):>11}")
    both = sorted(set(a) & set(b))
    keys = sorted({(a[n].get("group", "?"), n.split("/")[-1]) for n in both})
    print(f"{'group / variant':<62} {'before':>18} {'after':>18}")
    for group, variant in keys:
        names = [n for n in both if a[n].get("group", "?") == group and n.endswith("/" + variant)]
        print(f"{group + ' / ' + variant:<62} {_firsts([a[n] for n in names]):>18} {_firsts([b[n] for n in names]):>18}")
    for group in sorted({k[0] for k in keys}):
        names = [n for n in both if a[n].get("group", "?") == group]
        print(f"{group + ' (all variants)':<62} {_firsts([a[n] for n in names]):>18} {_firsts([b[n] for n in names]):>18}")
    for half in ("A", "B"):
        names = [n for n in both if a[n].get("half") == half]
        if names:
            print(f"{'half ' + half:<62} {_firsts([a[n] for n in names]):>18} {_firsts([b[n] for n in names]):>18}")
    print(f"{'all':<62} {_firsts([a[n] for n in both]):>18} {_firsts([b[n] for n in both]):>18}")
    return 0


def replay(above: Any, data: Any, g: Any, args: argparse.Namespace) -> int:
    """A saved search from above, searched again over its own area, the truth's rank said."""
    saved = json.loads(Path(args.replay).read_text())
    spec = saved.get("above") or {}
    area = [(float(a), float(o)) for a, o in saved["area"]]
    elements = []
    for e in spec.get("elements", []):
        shape = e["shape"]
        elements.append(above.Element(id=e["id"], kind=e["kind"], shape=shape["kind"],
                                      points=tuple(tuple(p) for p in shape["points"]),
                                      width=shape.get("width"), width_m=tuple(shape["width_m"]) if shape.get("width_m") else None))
    frame = spec.get("frame") or {}
    lens = spec.get("lens")
    pattern = above.Pattern(int(frame["width"]), int(frame["height"]), tuple(elements), view=spec.get("view") or "nadir",
                            tilt_deg=spec.get("tilt_deg") if spec.get("view") == "oblique" else None,
                            horizon=tuple(spec["horizon"]) if spec.get("horizon") else None,
                            lens=above.Lens(**lens) if lens else None,
                            scale=tuple(spec["scale"]) if spec.get("scale") else None,
                            height_m=tuple(spec["height_m"]) if spec.get("height_m") else None,
                            turn=tuple(spec["turn"]) if spec.get("turn") else None)
    kinds = sorted({e.kind for e in elements})
    prepared = data.prepare(area, kinds, reach_m=1000.0)
    data.wait_idle(1800)
    stack = data.stack(prepared)
    if stack is None:
        print(f"no map: {data.status(prepared)}")
        return 1
    started = time.monotonic()
    with Peak() as peak:
        result = above.search(stack, area, pattern)
    print(f"took {time.monotonic() - started:.1f} s, peak {peak.peak:.0f} MB, scale {result['scale']}")
    truth = None
    if args.truth:
        lat, lon = (float(v) for v in args.truth.split(","))
        tx, ty = stack.grid.xy(np.array(lat), np.array(lon))
        for i, spot in enumerate(result["spots"]):
            x, y = stack.grid.xy(np.array(spot["frame_centre"][0]), np.array(spot["frame_centre"][1]))
            if math.hypot(float(x - tx), float(y - ty)) <= 120.0:
                truth = i + 1
                break
    for i, spot in enumerate(result["spots"][:10]):
        print(i + 1, spot["frame_centre"], spot["turn"], spot["metres_per_px"],
              f"found {spot['found']} against {spot['against']} unknown {spot['unknown']} of {spot['of']}")
    print(f"truth rank: {truth}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
