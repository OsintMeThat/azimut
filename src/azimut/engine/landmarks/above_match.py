"""A drone frame's traced lines read on the map's own lines at a place, as geometry rather than cells.

The search from above (above.py) finds where a traced frame could lie by correlating it with the map laid
on cells, and keeps the best places. Each is then read here closer, the way an analyst compares the two:

- **Each traced line on the map's lines.** Points every `STEP_M` along it are matched to the nearest map
  line running the same way (within `ANGLE_DEG`), `REACH_M` away at most. A map drawn from other imagery
  puts its roads a few metres off the frame's, and the same way all along a road: each line's own offset
  (the median, `OFFSET_M` at most) is taken off, and a point fits when it then lies within `fit_m` of the
  map's line (`FIT_M`, or `FIT_SHARE` of the frame's width on the ground when that is more: a hand's
  slip). A line is found when `FOUND_SHARE` of it fits. Running the same way is what tells a road from
  the roads it crosses: a road traced over a village crosses many, and follows only its own.
- **Seen from space.** Roads machine-traced from imagery (`MapStack.detected`: Meta's and Microsoft's,
  only what OpenStreetMap lacks) are read the same way, and support a place at `DETECTED_WEIGHT` of a
  mapped road. Their absence never counts.
- **Where the lines meet.** The trace's junctions (`lines.find_junctions`: a T, a Y, a crossing) are
  looked for among the map's (`score._line_crossings`) where the place lays them, the offset of the
  lines meeting there taken off: within `JUNCTION_M`, each traced arm within `ARM_DEG` of one of the map's.
  The order of the junctions along a road, the lengths between them and their angles all hold at once, so
  a partial trace holding a junction or two is told from the many places where two roads merely pass.
  Lines the analyst says meet are a junction where the hand left a gap, and one the map holds both lines
  of without their meeting counts against a place; lines said to pass (a bridge) are never one.
- **A road the map lacks.** Not found, a traced line counts against a place only where the map is
  trusted to hold it: its `known` (coverage.py) high, the map drawing round the place about as much road
  per km² as the frame shows (`dense_trust`), and no roads seen from space round it saying the map lacks
  them (`DETECTED_THIN`). Where the frame shows tracks the map does not draw, a track it lacks says nothing.
- **By chance.** A line fits easily where the map holds many lines running its way: each line's fit is
  weighed by ln(1 / its chance of fitting there anyway) (`strength`), each junction's likewise, so the same
  lines found in a street grid are worth little and in open country much.
- **Everything traced** (`Matcher.complete`, the analyst's word): what the map draws under the frame that
  nothing traced holds counts against a place.
- **Nothing here** (`Matcher.zones`, outlines the analyst traced where the frame shows no building, no road,
  or neither): what the map holds inside one counts against a place, read as everything traced is, with a
  little slack at its edges; one that holds nothing adds a little, as far as the map is trusted there.

What a place is worth (`evidence`): each element's strength (a line's; an outline's or an area's fit as the
cells read it), each line weighed by the square root of its length, each junction found `JUNCTION_WEIGHT`,
their weighed mean. Places rank by fewest against, then this. Before it is judged a place is moved to
where its lines sit best on the map's (`refine`, when the lines weigh most of the pattern).
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

import cv2
import numpy as np

from . import grid as g
from . import lines as lines_mod

#: A traced line is read at points this far apart on the ground at most, LINE_POINTS_MAX along it at most,
#: CHUNK at a time.
STEP_M = 4.0
LINE_POINTS_MAX = 400
CHUNK = 48
#: The map's line nearest a point counts within this many metres, running within ANGLE_DEG of the trace.
REACH_M = 30.0
ANGLE_DEG = 30.0
#: The map may stand this far off the frame, by one offset for the whole frame (its imagery and the map's
#: registered apart), each traced line LINE_SLACK_M (or LINE_SLACK_SHARE of the frame's width on the ground,
#: the more) further at most (a hand's slip); once that is taken off, a point fits within FIT_M (or
#: FIT_SHARE of the frame's width on the ground, the more).
OFFSET_M = 15.0
LINE_SLACK_M = 4.0
LINE_SLACK_SHARE = 0.02
FIT_M = 6.0
FIT_SHARE = 0.015
#: A line is found when this share of it fits.
FOUND_SHARE = 0.5
#: A traced junction is found when the map's lies within this many metres, each arm within ARM_DEG.
JUNCTION_M = 20.0
ARM_DEG = 25.0
#: `refine` pairs the points of lines this share of which fits, moves a place this far and turns it this
#: much at most, its scale this share either way, in this many steps.
REFINE_SHARE = 0.3
REFINE_MOVE_M = 40.0
REFINE_TURN_DEG = 6.0
REFINE_SCALE = 0.08
REFINE_STEPS = 3
#: ... and only when the lines it reads weigh this share of the pattern at least.
LEAD_SHARE = 0.6
#: "Everything in the frame is traced" (`Matcher.complete`): what the map draws under the frame that no
#: traced element holds counts against a place. The frame is read EDGE_SHARE in from its edges (a thing
#: at the edge may be cut off unseen). A road piece is untraced farther than UNTRACED_GAP_M (or
#: UNTRACED_GAP_SHARE of the frame's width) from every traced line, the line's own offset taken off; a
#: footprint whose middle lies farther than BUILDING_GAP_M from every traced outline. Untraced road as long as UNTRACED_ROAD_SHARE of
#: the frame's width on the ground (a road seen from space at DETECTED_WEIGHT), or UNTRACED_BUILDINGS
#: footprints, is one thing against each. A thin map draws less, so holds less against a place by itself.
EDGE_SHARE = 0.05
UNTRACED_GAP_M = 8.0
UNTRACED_GAP_SHARE = 0.03
BUILDING_GAP_M = 8.0
UNTRACED_ROAD_SHARE = 0.25
UNTRACED_BUILDINGS = 3
#: An outline the analyst traced where the frame shows nothing (no building, no road, or neither) is read as
#: everything traced is: what the map holds inside it, its offset taken off, counts against a place. A
#: footprint counts whose middle lies inside it farther than EMPTY_EDGE_M from its edge and that covers
#: EMPTY_AREA_M2 at least (a hand's slip at the edge, a shed, a stray machine-traced square say nothing); road
#: farther than EMPTY_ROAD_EDGE_M inside (a road beside the outline, the map's few metres off, says nothing),
#: seen from space at DETECTED_WEIGHT, read every EMPTY_ROAD_STEP_M. EMPTY_BUILDINGS footprints, or road as
#: long as EMPTY_ROAD_SHARE of the outline's breadth (EMPTY_ROAD_MIN_M at least), are one thing against the
#: place, less lessening its evidence a little as untraced things do. An outline holding nothing adds
#: EMPTY_CLEAR times how far the map is trusted to hold what it rules out there (coverage.py's `known`, the
#: least of its kinds): absence is weak evidence, and none where the map is thin.
EMPTY_EDGE_M = 2.0
EMPTY_AREA_M2 = 30.0
EMPTY_ROAD_EDGE_M = 4.0
EMPTY_ROAD_STEP_M = 2.0
EMPTY_BUILDINGS = 2
EMPTY_ROAD_SHARE = 0.25
EMPTY_ROAD_MIN_M = 10.0
EMPTY_CLEAR = 0.05
#: What each answer an empty outline may give rules out: the map kinds it reads.
EMPTY_KINDS = {"buildings": ("buildings",), "roads": ("road",), "both": ("buildings", "road")}
#: A junction's weight, an element's being above.WEIGHTS (a line 1).
JUNCTION_WEIGHT = 0.5
#: Two traced lines meet within this share of the frame's width (lines.find_junctions' reach): an end that
#: near another line is a T the analyst meant. Lines said to meet gather the meetings within MEET_GATHER
#: times that into one junction (the front's maybe dots, lib/landmarks/above/junctions.js, gather alike).
MEET_SHARE = 0.02
MEET_GATHER = 4.0
#: A road seen from space only (not on the map) weighs this much of a mapped one.
DETECTED_WEIGHT = 0.7
#: How far the map is trusted for how much road it draws round a place against the frame's (per km²): not
#: at all at DENSE_RANGE's first share or under, fully at its second or over (an analyst traces some of
#: what a frame shows, so a complete map draws as much or more). A share this large of the roads round
#: seen from space only says the map is thin there.
DENSE_RANGE = (0.4, 0.9)
DETECTED_THIN = 0.3
#: A line fits by chance where the map holds many lines running its way: the chance a point of it fits is
#: how much of the map's line length round the place runs within ANGLE_DEG of it, per m², times the
#: width a point fits in (2 fit_m), held within CHANCE_RANGE, directions read in DIRECTION_BINS. What a
#: found line is worth, its strength, is its fit times ln(1 / chance), CHANCE_REF's worth 1, STRENGTH_MAX
#: at most: a road found in open country says much, one found in a street grid little. A junction's
#: chance is how many the map holds round the place, each JUNCTION_M wide.
CHANCE_RANGE = (0.02, 0.98)
CHANCE_REF = 0.15
STRENGTH_MAX = 2.0
DIRECTION_BINS = 18
#: Seeds: places laid from the trace's own geometry, for a frame too small for the search's first cells
#: to tell (a 150 m frame over a district is a few of them). Each traced junction is laid on every
#: junction of the map's lines of its kind whose arms take its own at one turn (each within ARM_DEG);
#: with none traced, the trace's longest line is laid on the map's lines at each piece's middle, both ways.
#: Each at SEED_SCALES scales across the range; SEEDS_MAX at most, spread evenly, said when cut.
SEED_SCALES = 5
SEEDS_MAX = 300_000
#: A frame that traces buildings is also laid by them: its largest buildings (SEED_BUILDINGS of them, the
#: second finding the place where the map lacks the first) each on every footprint of the map of its shape,
#: its length over its width within SHAPE_RATIO of the footprint's either way (a hand's outline and one
#: traced by machine differ that much), the scale their sizes give within the search's. Both ways along the
#: footprint, and a quarter turned too for an outline about square (under SQUARE long for its width).
SEED_BUILDINGS = 2
SHAPE_RATIO = 1.7
SQUARE = 1.3
#: How the seeds laid by buildings are told apart (`alike_boxes`): each traced building on a footprint whose
#: middle stands within BOX_REACH of its length of where it falls (BOX_NEAR_M at least), turned within
#: BOX_TURN_DEG, as long and as wide within BOX_LENGTH and BOX_WIDTH times (a hand's width is rougher).
BOX_REACH = 0.35
BOX_NEAR_M = 6.0
BOX_TURN_DEG = 20.0
BOX_LENGTH = 1.5
BOX_WIDTH = 1.8
#: A traced building is found where one footprint of the map lies under it as itself: their shared area over
#: their joined area (IoU) HOUSE_FOUND at least, HOUSE_FULL counting in full. A long building laid over a row
#: of small houses shares a fifth of its area with each, and is not found; one the map splits in two, or
#: draws joined to its neighbour, still shares half. Read on a grid HOUSE_CELLS across.
HOUSE_FOUND = 0.3
HOUSE_FULL = 0.6
HOUSE_CELLS = 96
#: The map's lines are cut into pieces this long at most, filed by squares as wide.
PIECE_M = 32.0
#: Where each piece came from: the map itself, or a detector (`MapStack.detected_origin`).
SOURCES = ("OpenStreetMap", "Meta", "Microsoft", "both")
_STRIDE = 1 << 21
_SHIFT = 1 << 20


@dataclass
class Network:
    """The map's lines of one kind, cut into pieces `PIECE_M` long and filed by squares that wide: each
    piece's ends (metres), its source (`SOURCES` index), and the map's junctions with their arms (compass
    degrees, NaN padded)."""

    a: np.ndarray
    b: np.ndarray
    source: np.ndarray
    keys: np.ndarray
    order: np.ndarray
    junctions: np.ndarray
    arms: np.ndarray

    def near(self, west: float, south: float, east: float, north: float) -> np.ndarray:
        """The pieces filed in the squares a box touches (each piece lies within half a square of its own)."""
        c0, c1 = math.floor(west / PIECE_M) - 1, math.floor(east / PIECE_M) + 1
        r0, r1 = math.floor(south / PIECE_M) - 1, math.floor(north / PIECE_M) + 1
        found: list[np.ndarray] = []
        for c in range(c0, c1 + 1):
            lo = np.searchsorted(self.keys, (c + _SHIFT) * _STRIDE + r0 + _SHIFT, "left")
            hi = np.searchsorted(self.keys, (c + _SHIFT) * _STRIDE + r1 + _SHIFT, "right")
            if hi > lo:
                found.append(self.order[lo:hi])
        return np.concatenate(found) if found else np.zeros(0, np.int64)


def _source(name: str) -> int:
    return SOURCES.index(name) if name in SOURCES else 1


def network(stack: g.MapStack, kind: str) -> Network | None:
    """The map's lines of `kind` (its centrelines, and the roads seen from space it lacks), None when the
    map kept none (past what it keeps, or a kind it draws on cells only)."""
    mapped = list(stack.lines.get(kind) or [])
    detected = list((getattr(stack, "detected", None) or {}).get(kind) or [])
    origins = list((getattr(stack, "detected_origin", None) or {}).get(kind) or [])
    if not mapped:
        return None
    parts = [np.asarray(p, dtype=np.float64).reshape(-1, 2) for p in mapped + detected]
    codes = [0] * len(mapped) + [_source(origins[i]) if i < len(origins) else 1 for i in range(len(detected))]
    starts, ends, sources = [], [], []
    for part, code in zip(parts, codes):
        if len(part) < 2:
            continue
        a, b = part[:-1], part[1:]
        length = np.hypot(*(b - a).T)
        cuts = np.maximum(1, np.ceil(length / PIECE_M)).astype(np.int64)
        seg = np.repeat(np.arange(len(a)), cuts)
        step = np.arange(len(seg)) - np.repeat(np.cumsum(cuts) - cuts, cuts)
        t0 = (step / cuts[seg])[:, None]
        t1 = ((step + 1) / cuts[seg])[:, None]
        d = (b - a)[seg]
        starts.append(a[seg] + t0 * d)
        ends.append(a[seg] + t1 * d)
        sources.append(np.full(len(seg), code, np.uint8))
    if not starts:
        return None
    a, b = np.concatenate(starts), np.concatenate(ends)
    middle = (a + b) / 2
    keys = ((np.floor(middle[:, 0] / PIECE_M).astype(np.int64) + _SHIFT) * _STRIDE
            + np.floor(middle[:, 1] / PIECE_M).astype(np.int64) + _SHIFT)
    order = np.argsort(keys, kind="stable")
    from .score import _line_crossings  # score reads above's neighbours: imported when first needed

    crossings = _line_crossings(parts)
    junctions = np.stack([crossings.x, crossings.y], axis=1).astype(np.float64)
    return Network(a, b, np.concatenate(sources), keys[order], order, junctions,
                   np.asarray(crossings.arms, dtype=np.float32))


# -- the trace ----------------------------------------------------------------------------------------


@dataclass
class Trace:
    """What a traced pattern holds for the closer read, in ρ about its centre (above.Traced's anchor):
    each line element's pieces and kind, its junctions (lines.find_junctions, among lines of one kind) as
    (point, arms as bearings from the frame's top, the elements meeting there, their kind), the traced
    length of each kind, and the area the traced lines spread over (ρ², a quarter of the frame at the
    least: how dense the frame's roads are)."""

    lines: dict[int, list[np.ndarray]]
    kinds: dict[int, str]
    junctions: list[tuple[np.ndarray, np.ndarray, tuple[int, ...], str]]
    length: dict[str, float]
    spread: float
    frame_width: float
    #: Each line element's weight among the lines: the square root of its length over their mean (a long
    #: line fitting is less likely by chance than a short one, a road across the frame not four times so).
    reach: dict[int, float] = field(default_factory=dict)
    #: Whether the analyst said each junction's lines meet (parallel to `junctions`).
    said: list[bool] = field(default_factory=list)


def _area(points: np.ndarray) -> float:
    if len(points) < 3:
        return 0.0
    hull = cv2.convexHull(points.astype(np.float32))
    return float(cv2.contourArea(hull))


def _closest(a: list[np.ndarray], b: list[np.ndarray]) -> np.ndarray | None:
    """Where two traced lines come nearest: the end of one nearest the other line (an end meeting an end,
    or a line, as a hand leaves a T or a road going on as a track)."""
    best: tuple[float, np.ndarray] | None = None
    for one, other in ((a, b), (b, a)):
        for part in one:
            for end in (part[0], part[-1]):
                for piece in other:
                    pts = lines_mod.clean_points(piece.tolist())
                    if len(pts) < 2:
                        continue
                    near, _t, _i, d = lines_mod._nearest_on_path((float(end[0]), float(end[1])), pts)
                    if best is None or d < best[0]:
                        best = (d, np.array(near))
    return None if best is None else best[1]


def _arms_at(at: np.ndarray, lines: Sequence[list[np.ndarray]], stub: float) -> list[float]:
    """The ways out of a point along each line (bearings from the frame's top): each way a line runs on
    past `stub` (a quarter of the line at most) from where it passes nearest the point."""
    point = (float(at[0]), float(at[1]))
    arms: list[float] = []
    for line in lines:
        for part in line:
            pts = lines_mod.clean_points(part.tolist())
            if len(pts) < 2:
                continue
            along = lines_mod._along(pts)
            _near, t, i, _d = lines_mod._nearest_on_path(point, pts)
            s = along[i] + t * (along[i + 1] - along[i])
            reach = max(min(stub, along[-1] / 4), 1e-6)
            if s > reach:
                arms.append(lines_mod.heading(point, lines_mod.point_along(pts, along, max(0.0, s - reach))))
            if along[-1] - s > reach:
                arms.append(lines_mod.heading(point, lines_mod.point_along(pts, along, min(along[-1], s + reach))))
    return sorted(arms)


def trace_of(elements: Sequence[Any], pieces: Sequence[Sequence[np.ndarray]], anchor: np.ndarray,
             frame_quad: np.ndarray, only: Any = None, said: Sequence[tuple[str, str, str]] = ()) -> Trace:
    """The trace read once per search: `elements` and their `pieces` in ρ (above.Traced), `frame_quad` the
    frame's corners on the ground in ρ (Camera.ground_quad); its lines only, those in `only` when given.
    `said` is the analyst's word on pairs of lines (their ids, "meet" or "pass"): lines said to meet are a
    junction even where the hand left a gap, lines said to pass (a bridge) never one."""
    lines: dict[int, list[np.ndarray]] = {}
    kinds: dict[int, str] = {}
    by_kind: dict[str, tuple[list[np.ndarray], list[int]]] = {}
    length: dict[str, float] = {}
    for i, (element, parts) in enumerate(zip(elements, pieces)):
        if element.shape != "line" or (only is not None and i not in only):
            continue
        laid = [np.asarray(p, dtype=np.float64) - anchor for p in parts]
        lines[i] = laid
        kinds[i] = element.kind
        flat, owner = by_kind.setdefault(element.kind, ([], []))
        for part in laid:
            flat.append(part)
            owner.append(i)
            length[element.kind] = length.get(element.kind, 0.0) + float(np.hypot(*np.diff(part, axis=0).T).sum())
    quad = np.asarray(frame_quad, dtype=np.float64) - anchor
    frame_area = _area(quad)
    width = float(np.hypot(*(quad[1] - quad[0]))) if len(quad) >= 2 else 1.0
    every = np.concatenate([p for parts in lines.values() for p in parts]) if lines else np.zeros((0, 2))
    spread = max(_area(every), 0.25 * frame_area, 1.0)
    junctions: list[tuple[np.ndarray, np.ndarray, tuple[int, ...], str]] = []
    meet = max(MEET_SHARE * width, 1e-6)
    index = {getattr(e, "id", str(i)): i for i, e in enumerate(elements)}
    word = {frozenset((index[x], index[y])): how for x, y, how in said
            if x in index and y in index and x != y and index[x] in lines and index[y] in lines}
    # meetings: the detector's junctions (three ways out or more), its ends meeting (two), and where lines
    # said to meet come nearest; each (point, members, kind, arms or None, said)
    found: list[tuple[np.ndarray, set[int], str, np.ndarray | None, bool]] = []
    for kind, (flat, owner) in by_kind.items():
        if len(flat) < 2:
            continue
        for junction in lines_mod.find_junctions([p.tolist() for p in flat], reach=meet):
            members = {owner[j] for j in junction.lines}
            if len(members) < 2 or any(word.get(frozenset(pair)) == "pass" for pair in _pairs(sorted(members))):
                continue
            arms = np.array(junction.arms, dtype=np.float64) if len(junction.arms) >= 3 else None
            found.append((np.array(junction.at, dtype=np.float64), members, kind, arms, False))
    for pair, how in word.items():
        x, y = sorted(pair)
        if how != "meet" or kinds[x] != kinds[y]:
            continue
        at = _closest(lines[x], lines[y])
        if at is not None:
            found.append((at, {x, y}, kinds[x], None, True))
    # what the analyst said meets gathers the meetings within MEET_GATHER of it into one node (a lane going
    # on as a track with a track leaving it: three ends, one T); ends meeting gather within the detector's
    # reach; a node keeps the detector's own arms when it is one junction alone, else reads them anew
    group = list(range(len(found)))

    def root(i: int) -> int:
        while group[i] != i:
            group[i] = group[group[i]]
            i = group[i]
        return i

    for i in range(len(found)):
        for j in range(i + 1, len(found)):
            a, b = found[i], found[j]
            if a[2] != b[2]:
                continue
            gap = float(np.hypot(*(a[0] - b[0])))
            said_one = a[4] or b[4]
            ends = a[3] is None and b[3] is None
            if (said_one and gap <= MEET_GATHER * meet) or (ends and gap <= meet):
                group[root(i)] = root(j)
    nodes: dict[int, list[int]] = {}
    for i in range(len(found)):
        nodes.setdefault(root(i), []).append(i)
    confirmed: list[bool] = []
    for gathered in nodes.values():
        meeting = sorted(set().union(*(found[i][1] for i in gathered)))
        kind = found[gathered[0]][2]
        said_meet = any(word.get(frozenset(pair)) == "meet" for pair in _pairs(meeting))
        own = found[gathered[0]][3]
        if len(gathered) == 1 and own is not None:
            at, arms = found[gathered[0]][0], own
        else:
            at = np.mean([found[i][0] for i in gathered], axis=0)
            arms = np.array(_arms_at(at, [lines[m] for m in meeting], 2 * meet))
        if len(arms) >= 3 and len(meeting) >= 2:
            junctions.append((at, arms, tuple(meeting), kind))
            confirmed.append(said_meet)
    sizes = {i: sum(float(np.hypot(*np.diff(p, axis=0).T).sum()) for p in parts) for i, parts in lines.items()}
    mean = sum(sizes.values()) / len(sizes) if sizes else 1.0
    reach = {i: math.sqrt(size / mean) if mean > 0 else 1.0 for i, size in sizes.items()}
    return Trace(lines, kinds, junctions, length, spread, max(width, 1e-6), reach, confirmed)


def _pairs(members: Sequence[int]) -> list[tuple[int, int]]:
    return [(members[a], members[b]) for a in range(len(members)) for b in range(a + 1, len(members))]


# -- one place --------------------------------------------------------------------------------------


@dataclass
class LineFit:
    """How one traced line sits on the map's at a place: the share of it that fits, the share fitting on
    roads seen from space only, the map's offset taken off (metres east, north), how far the fitting
    points stand from the map's line once it is (mean, metres), and who drew what it fits on."""

    share: float
    detected: float
    offset: tuple[float, float]
    off_m: float | None
    source: str
    #: The fitting points and where the map's line holds each (n × 4: x, y, then the map's x, y), for
    #: `refine`.
    pairs: np.ndarray = field(default_factory=lambda: np.zeros((0, 4)))


@dataclass
class Place:
    """A place read closer: each line element's fit, trust and chance of fitting there anyway, each traced
    junction found or not and the chance of finding one, how dense the map is round it against the
    frame (1 as dense or more) and the share of its roads seen from space only."""

    lines: dict[int, LineFit] = field(default_factory=dict)
    trust: dict[int, float] = field(default_factory=dict)
    chance: dict[int, float] = field(default_factory=dict)
    junctions: list[bool] = field(default_factory=list)
    junction_chance: float = CHANCE_RANGE[1]
    dense: float = 1.0
    thin_seen: float = 0.0


def _laid(points: np.ndarray, x: float, y: float, turn: float, k: float) -> np.ndarray:
    return g.to_world(points * k, turn) + (x, y)


def _even(part: np.ndarray, step: float) -> tuple[np.ndarray, np.ndarray]:
    """Points along a piece `step` apart at most, and the way the piece runs at each (radians, mod π)."""
    seg = np.hypot(*np.diff(part, axis=0).T)
    along = np.concatenate([[0.0], np.cumsum(seg)])
    total = float(along[-1])
    if total <= 0:
        return np.zeros((0, 2)), np.zeros(0)
    count = min(LINE_POINTS_MAX, max(2, int(math.ceil(total / step)) + 1))
    at = np.linspace(0.0, total, count)
    pts = np.stack([np.interp(at, along, part[:, 0]), np.interp(at, along, part[:, 1])], axis=1)
    index = np.clip(np.searchsorted(along, at, "right") - 1, 0, len(seg) - 1)
    d = part[index + 1] - part[index]
    return pts, np.arctan2(d[:, 1], d[:, 0]) % math.pi


def _near_pieces(net: Network, pts: np.ndarray, way: np.ndarray) -> list[tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """For each run of `CHUNK` points, the map's pieces near them: their indices, the step from each point to
    each piece's nearest point (points × pieces × 2) and whether that piece may hold the point (near enough,
    running the same way). Read by runs so a long line over a town holds a few pieces at a time."""
    out = []
    for start in range(0, len(pts), CHUNK):
        p, w = pts[start:start + CHUNK], way[start:start + CHUNK]
        lo, hi = p.min(axis=0) - REACH_M, p.max(axis=0) + REACH_M
        pieces = net.near(float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
        a, b = net.a[pieces], net.b[pieces]
        ab = b - a
        span = np.maximum((ab**2).sum(axis=1), 1e-12)
        t = np.clip((((p[:, None, :] - a[None]) * ab[None]).sum(axis=2)) / span[None], 0.0, 1.0)
        v = a[None] + t[..., None] * ab[None] - p[:, None, :]
        phi = np.arctan2(ab[:, 1], ab[:, 0]) % math.pi
        turn = np.abs((w[:, None] - phi[None] + math.pi / 2) % math.pi - math.pi / 2)
        ok = (turn <= math.radians(ANGLE_DEG)) & (np.hypot(v[..., 0], v[..., 1]) <= REACH_M)
        out.append((pieces, v, ok))
    return out


def _fit_lines(net: Network, laid: dict[int, tuple[np.ndarray, np.ndarray]], fit_m: float,
               slack_m: float) -> dict[int, LineFit]:
    """Traced lines of one kind (each its points in metres and the way it runs there) on the map's lines
    near them. The map stands off the frame by one offset for the whole frame (every line's held points
    together, their median, `OFFSET_M` at most), and each line by `slack_m` more at most (a hand's slip):
    two traced lines cannot each find the one road between them by each moving to it. And one stretch of
    the map's line serves one traced line: a piece held by the fitting points of two goes to the nearer."""
    runs = {i: _near_pieces(net, pts, way) for i, (pts, way) in laid.items() if len(pts)}

    def held(i: int, offset: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Each point's step to the piece holding it best, that piece, and whether one holds it."""
        steps, which, some = [], [], []
        for pieces, v, ok in runs[i]:
            if not len(pieces):
                steps.append(np.zeros((len(v), 2)))
                which.append(np.full(len(v), -1, np.int64))
                some.append(np.zeros(len(v), bool))
                continue
            left = np.hypot(v[..., 0] - offset[0], v[..., 1] - offset[1])
            best = np.argmin(np.where(ok, left, np.inf), axis=1)
            rows = np.arange(len(v))
            steps.append(v[rows, best])
            which.append(pieces[best])
            some.append(ok[rows, best])
        return np.concatenate(steps), np.concatenate(which), np.concatenate(some)

    def held_within(step: np.ndarray, some: np.ndarray, most: float) -> np.ndarray | None:
        if some.sum() < 3:
            return None
        offset = np.median(step[some], axis=0)
        size = float(np.hypot(*offset))
        return offset * (most / size) if size > most else offset

    frame = np.zeros(2)
    for _ in range(2):
        pooled = [held(i, frame) for i in runs]
        steps = np.concatenate([st for st, _, _ in pooled]) if pooled else np.zeros((0, 2))
        somes = np.concatenate([so for _, _, so in pooled]) if pooled else np.zeros(0, bool)
        moved = held_within(steps, somes, OFFSET_M)
        if moved is None:
            break
        frame = moved
    read: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for i in runs:
        step, piece, some = held(i, frame)
        own = frame
        extra = held_within(step - frame, some, slack_m)
        if extra is not None:
            own = frame + extra
            step, piece, some = held(i, own)
        residual = np.where(some, np.hypot(step[:, 0] - own[0], step[:, 1] - own[1]), np.inf)
        read[i] = (own, step, piece, residual <= fit_m, residual)
    # one stretch of the map's line serves one traced line, the one lying nearer it
    claims: dict[int, list[tuple[float, int]]] = {}
    for i, (_own, _step, piece, fits, residual) in read.items():
        for p in np.unique(piece[fits]):
            at = fits & (piece == p)
            claims.setdefault(int(p), []).append((float(residual[at].mean()), i))
    for p, who in claims.items():
        if len(who) > 1:
            keep = min(who)[1]
            for _d, i in who:
                if i != keep:
                    read[i][3][read[i][2] == p] = False
    out: dict[int, LineFit] = {}
    for i, (pts, _way) in laid.items():
        if i not in read:
            out[i] = LineFit(0.0, 0.0, (0.0, 0.0), None, "")
            continue
        own, step, piece, fits, residual = read[i]
        source = ""
        if fits.any():
            codes = net.source[piece[fits]]
            source = SOURCES[int(np.bincount(codes, minlength=len(SOURCES)).argmax())]
        from_space = np.zeros(len(fits), bool)
        from_space[piece >= 0] = net.source[piece[piece >= 0]] > 0
        out[i] = LineFit(float(fits.mean()), float((fits & from_space).mean()), (float(own[0]), float(own[1])),
                         float(residual[fits].mean()) if fits.any() else None, source,
                         np.concatenate([pts[fits], pts[fits] + step[fits]], axis=1))
    return out


def _junction_found(net: Network, at: np.ndarray, arms: np.ndarray) -> bool:
    if not len(net.junctions):
        return False
    d = np.hypot(*(net.junctions - at).T)
    near = np.flatnonzero(d <= JUNCTION_M)
    for j in near:
        theirs = net.arms[j]
        theirs = theirs[np.isfinite(theirs)]
        if len(theirs) < len(arms):
            continue
        apart = np.abs((arms[:, None] - theirs[None, :] + 180.0) % 360.0 - 180.0)
        if (apart.min(axis=1) <= ARM_DEG).all():
            return True
    return False


def _known(stack: g.MapStack, kind: str, pts: np.ndarray) -> float:
    """How far the map is trusted to hold `kind` under points (metres), on average (coverage.py's)."""
    layer = stack.known.get(kind)
    if layer is None or not len(pts):
        return 0.0
    sg = stack.grid
    col = np.floor((pts[:, 0] - sg.x0) / sg.res_m).astype(np.int64)
    row = np.floor((sg.top - pts[:, 1]) / sg.res_m).astype(np.int64)
    inside = (col >= 0) & (col < sg.width) & (row >= 0) & (row < sg.height)
    got = np.zeros(len(pts), np.float32)
    got[inside] = layer[row[inside], col[inside]]
    return float(got.mean())


def read(nets: dict[str, Network], trace: Trace, stack: g.MapStack, x: float, y: float, turn: float,
         k: float) -> Place:
    """A place (the pattern's centre at `x`, `y` metres, its top toward `turn`, `k` metres per ρ) read
    closer: each line element's fit on the map's lines of its kind (`nets`; a kind with none is left to
    the cells), how far the map is trusted to hold it there (coverage.py's `known`, times how dense the
    map's lines of its kind are round the place against the frame's, less where roads seen from space say
    the map lacks them), and each traced junction found or not."""
    out = Place()
    fit_m = max(FIT_M, FIT_SHARE * trace.frame_width * k)
    radius = math.sqrt(trace.spread * k * k / math.pi) + 50.0
    disc = math.pi * radius * radius
    dense: dict[str, tuple[float, float]] = {}
    ways: dict[str, np.ndarray] = {}
    junction_chance: dict[str, float] = {}
    for kind, net in nets.items():
        round_ = net.near(x - radius, y - radius, x + radius, y + radius)
        mapped = seen = 0.0
        ways[kind] = np.zeros(DIRECTION_BINS)
        if len(round_):
            ab = net.b[round_] - net.a[round_]
            middle = net.a[round_] + ab / 2
            inside = np.hypot(middle[:, 0] - x, middle[:, 1] - y) <= radius
            length = np.hypot(ab[:, 0], ab[:, 1])
            mapped = float(length[inside & (net.source[round_] == 0)].sum())
            seen = float(length[inside & (net.source[round_] > 0)].sum())
            way = np.arctan2(ab[:, 1], ab[:, 0]) % math.pi
            bins = np.minimum((way / math.pi * DIRECTION_BINS).astype(np.int64), DIRECTION_BINS - 1)
            ways[kind] = np.bincount(bins[inside], weights=length[inside], minlength=DIRECTION_BINS)
        shown = trace.length.get(kind, 0.0) * k / max(trace.spread * k * k, 1.0)
        held = mapped / disc
        thin_seen = seen / (seen + mapped) if seen + mapped > 0 else 0.0
        dense[kind] = (float(dense_trust(held / max(shown, 1e-12))), thin_seen)
        meets = int((np.hypot(*(net.junctions - (x, y)).T) <= radius).sum()) if len(net.junctions) else 0
        junction_chance[kind] = min(max(meets * JUNCTION_M**2 / radius**2, CHANCE_RANGE[0]), CHANCE_RANGE[1])
    slack_m = max(LINE_SLACK_M, LINE_SLACK_SHARE * trace.frame_width * k)
    laid: dict[str, dict[int, tuple[np.ndarray, np.ndarray]]] = {}
    for i, parts in trace.lines.items():
        if trace.kinds[i] not in nets:
            continue
        runs = [_even(_laid(part, x, y, turn, k), STEP_M) for part in parts]
        laid.setdefault(trace.kinds[i], {})[i] = (np.concatenate([p for p, _ in runs]),
                                                   np.concatenate([w for _, w in runs]))
    for kind, lines_of in laid.items():
        out.lines.update(_fit_lines(nets[kind], lines_of, fit_m, slack_m))
    for i, parts in trace.lines.items():
        if i not in out.lines:
            continue
        pts, way = laid[trace.kinds[i]][i]
        out.chance[i] = _chance(ways[trace.kinds[i]], way, fit_m / disc)
        level, thin_seen = dense[trace.kinds[i]]
        lacks = min(1.0, thin_seen / DETECTED_THIN)
        out.trust[i] = _known(stack, trace.kinds[i], pts) * level * (1.0 - lacks)
        out.dense = min(out.dense, level)
        out.thin_seen = max(out.thin_seen, thin_seen)
    for at, arms, members, kind in trace.junctions:
        own = nets.get(kind)
        if own is None:
            continue
        out.junction_chance = min(out.junction_chance, junction_chance[kind])
        shifts = [out.lines[m].offset for m in members if m in out.lines and out.lines[m].share >= FOUND_SHARE]
        shift = np.mean(np.array(shifts), axis=0) if shifts else np.zeros(2)
        where = _laid(at[None], x, y, turn, k)[0] + shift
        out.junctions.append(_junction_found(own, where, (arms + turn) % 360.0))
    return out


def dense_trust(share: float | np.ndarray) -> Any:
    """How far the map is trusted for drawing `share` of the road per km² the frame shows (0 to 1)."""
    low, high = DENSE_RANGE
    return np.clip((share - low) / (high - low), 0.0, 1.0)


def _chance(ways: np.ndarray, way: np.ndarray, per_metre: float) -> float:
    """The chance a line's points (running `way`, radians) fit the map by chance round a place whose lines
    run `ways` (metres in each direction bin), `per_metre` the share of the disc a metre of line covers."""
    if not len(way):
        return CHANCE_RANGE[1]
    centres = (np.arange(DIRECTION_BINS) + 0.5) * math.pi / DIRECTION_BINS
    apart = np.abs((way[:, None] - centres[None] + math.pi / 2) % math.pi - math.pi / 2)
    along = (apart <= math.radians(ANGLE_DEG)) @ ways
    return float(np.clip(np.mean(along) * 2 * per_metre, *CHANCE_RANGE))


def strength(value: float, chance: float) -> float:
    """What a fit is worth where it had `chance` of fitting anyway (`CHANCE_REF`'s full fit is worth 1)."""
    return min(STRENGTH_MAX, value * math.log(1 / chance) / math.log(1 / CHANCE_REF))


def _worth(place: Place) -> float:
    """How well a place's lines sit, for `refine` to tell a better pose: their shares and junctions found."""
    return sum(fit.share for fit in place.lines.values()) + JUNCTION_WEIGHT * sum(place.junctions)


def _similarity(pairs: np.ndarray, scaled: bool) -> tuple[float, float, np.ndarray]:
    """The turn (radians, counter-clockwise), scale and shift that best carry the points onto the map's
    (Umeyama's least squares), the scale 1 unless `scaled`."""
    src, dst = pairs[:, :2], pairs[:, 2:]
    mu_s, mu_d = src.mean(axis=0), dst.mean(axis=0)
    a, b = src - mu_s, dst - mu_d
    cov = b.T @ a / len(pairs)
    u, d, vt = np.linalg.svd(cov)
    fix = np.diag([1.0, 1.0 if np.linalg.det(u @ vt) >= 0 else -1.0])
    rot = u @ fix @ vt
    spread = float((a**2).sum(axis=1).mean())
    size = float(np.trace(np.diag(d) @ fix)) / spread if scaled and spread > 0 else 1.0
    angle = math.atan2(rot[1, 0], rot[0, 0])
    return angle, size, mu_d - size * (rot @ mu_s)


def refine(nets: dict[str, Network], trace: Trace, stack: g.MapStack, x: float, y: float, turn: float,
           k: float, scale: tuple[float, float]) -> tuple[float, float, float, float, Place]:
    """A place moved to where its lines sit best on the map's (an ICP: each fitting point paired with the
    map's line under it, the pose that carries them there fitted, `REFINE_STEPS` times at most), kept only
    when that fits better. The cells the search reads place a pattern by every element, a line the map
    lacks pulling it off; this reads only what fits. The scale is fitted when two lines fit or more, kept
    within `scale` (metres per ρ); the pose moves `REFINE_MOVE_M` and turns `REFINE_TURN_DEG` at most."""
    place = read(nets, trace, stack, x, y, turn, k)
    best = _worth(place)
    start = (x, y, turn, k)
    for _ in range(REFINE_STEPS):
        held = [fit.pairs for fit in place.lines.values() if fit.share >= REFINE_SHARE and len(fit.pairs)]
        if not held or sum(len(p) for p in held) < 6:
            break
        angle, size, shift = _similarity(np.concatenate(held), scaled=len(held) >= 2)
        if abs(math.degrees(angle)) > REFINE_TURN_DEG:
            angle = math.copysign(math.radians(REFINE_TURN_DEG), angle)
        size = min(max(size, 1 - REFINE_SCALE, scale[0] / k), 1 + REFINE_SCALE, scale[1] / k)
        c, s = math.cos(angle), math.sin(angle)
        nx = size * (c * x - s * y) + shift[0]
        ny = size * (s * x + c * y) + shift[1]
        nt, nk = (turn - math.degrees(angle)) % 360.0, k * size
        if math.hypot(nx - start[0], ny - start[1]) > REFINE_MOVE_M or \
                abs((nt - start[2] + 180.0) % 360.0 - 180.0) > REFINE_TURN_DEG:
            break
        moved = read(nets, trace, stack, nx, ny, nt, nk)
        if _worth(moved) <= best + 1e-6:
            break
        x, y, turn, k, place, best = nx, ny, nt, nk, moved, _worth(moved)
    return x, y, turn, k, place


def line_state(fit: LineFit, trust: float, known_high: float) -> tuple[str, float]:
    """A traced line's state at a place and its fit (0 to 1): found when `FOUND_SHARE` of it fits, against
    when it does not where the map is trusted to hold it (`known_high`), unknown otherwise."""
    value = (fit.share - fit.detected) + DETECTED_WEIGHT * fit.detected
    if fit.share >= FOUND_SHARE:
        return "found", value
    return ("against" if trust >= known_high else "unknown"), value


def why(state: str, fit: LineFit, reading: Place, maybe: bool = False) -> str:
    """A line's state in words, as the spot card says it (`maybe`: the analyst said the map may lack it)."""
    seen = fit.source in SOURCES[1:]
    shift = math.hypot(*fit.offset)
    if state == "found":
        where = f"a road seen from space ({fit.source}), not on the map" if seen else "the map's road"
        moved = f", the map's {shift:.0f} m off" if shift >= 3.0 else ""
        return f"Lies on {where}{moved}."
    if state == "against":
        return "The map draws the roads round here, and none runs there."
    if maybe:
        return "Not on the map, which may lack it: not counted against."
    if reading.thin_seen * 1.0 >= DETECTED_THIN:
        return "Not on the map, which lacks many of the roads seen from space here: not counted against."
    if reading.dense < 1.0:
        return "Not on the map, which draws fewer roads here than the frame shows: not counted against."
    return "Not on the map, which is thin here: not counted against."


def evidence(weights: dict[int, float], worth: dict[int, float], junctions: Sequence[float]) -> float:
    """A place's worth: its elements' (`worth` per element, a line's `strength`, another's fit) weighed by
    `weights`, each traced junction's (its strength when found, else 0) by `JUNCTION_WEIGHT`."""
    total = sum(weights.values()) + JUNCTION_WEIGHT * len(junctions)
    if total <= 0:
        return 0.0
    got = sum(weights[i] * worth.get(i, 0.0) for i in weights) + JUNCTION_WEIGHT * sum(junctions)
    return got / total


@dataclass
class Worth:
    """What the closer read says of a place for its rank and its card: its evidence, the trace's junctions
    found there of those traced, and with `Matcher.complete` what the map draws under the frame untraced
    (road metres, footprints) and how many things that holds against the place."""

    evidence: float
    junctions: tuple[int, int]
    untraced: tuple[float, int] = (0.0, 0)
    against: int = 0
    #: Each traced junction found here or not (parallel to `Matcher.junctions`).
    each: list[bool] = field(default_factory=list)
    #: What each empty outline holds here: `{ id, state, buildings, roads_m }`, state "against", "clear" (the
    #: map trusted there holds none of it) or "unknown" (it holds too little to count, or the map is thin).
    empty: list[dict[str, Any]] = field(default_factory=list)


@dataclass
class Middles:
    """Points filed by squares `PIECE_M` wide (the footprints' middles), to find those in a box, and each
    footprint's area (m²) and box (its least and greatest x and y, `low` and `high`)."""

    xy: np.ndarray
    keys: np.ndarray
    order: np.ndarray
    area: np.ndarray = field(default_factory=lambda: np.zeros(0))
    low: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))
    high: np.ndarray = field(default_factory=lambda: np.zeros((0, 2)))

    def near(self, west: float, south: float, east: float, north: float) -> np.ndarray:
        c0, c1 = math.floor(west / PIECE_M), math.floor(east / PIECE_M)
        r0, r1 = math.floor(south / PIECE_M), math.floor(north / PIECE_M)
        found: list[np.ndarray] = []
        for c in range(c0, c1 + 1):
            lo = np.searchsorted(self.keys, (c + _SHIFT) * _STRIDE + r0 + _SHIFT, "left")
            hi = np.searchsorted(self.keys, (c + _SHIFT) * _STRIDE + r1 + _SHIFT, "right")
            if hi > lo:
                found.append(self.order[lo:hi])
        return np.concatenate(found) if found else np.zeros(0, np.int64)


def _ring_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))) / 2 if len(ring) >= 3 else 0.0


def _middles_and_areas(rings: Sequence[np.ndarray]) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Each ring's middle (the mean of its points; inf for an empty one), area (shoelace; 0 under three
    points) and box (least and greatest x and y; inf and -inf for an empty one), read for every ring at once:
    a city's hundred thousand footprints are a few arrays."""
    counts = np.array([len(ring) for ring in rings], dtype=np.int64)
    xy = np.full((len(rings), 2), np.inf)
    area = np.zeros(len(rings))
    low, high = np.full((len(rings), 2), np.inf), np.full((len(rings), 2), -np.inf)
    have = counts > 0
    if not have.any():
        return xy, area, low, high
    pts = np.concatenate([ring for ring in rings if len(ring)])
    starts = np.concatenate([[0], np.cumsum(counts[have])[:-1]])
    xy[have] = np.add.reduceat(pts, starts, axis=0) / counts[have][:, None]
    nxt = np.arange(1, len(pts) + 1)
    nxt[np.cumsum(counts[have]) - 1] = starts  # each ring's last point joins its first
    cross = pts[:, 0] * pts[nxt, 1] - pts[:, 1] * pts[nxt, 0]
    area[have] = np.abs(np.add.reduceat(cross, starts)) / 2
    area[counts < 3] = 0.0
    low[have] = np.minimum.reduceat(pts, starts, axis=0)
    high[have] = np.maximum.reduceat(pts, starts, axis=0)
    return xy, area, low, high


def middles(footprints: Sequence[np.ndarray]) -> Middles:
    """The footprints' middles (the mean of each outline's points) and areas, filed."""
    rings = [np.asarray(f, dtype=np.float64).reshape(-1, 2) for f in footprints]
    xy, area, low, high = _middles_and_areas(rings)
    good = np.isfinite(xy).all(axis=1)
    safe = np.where(good[:, None], xy, 0.0)
    keys = ((np.floor(safe[:, 0] / PIECE_M).astype(np.int64) + _SHIFT) * _STRIDE
            + np.floor(safe[:, 1] / PIECE_M).astype(np.int64) + _SHIFT)
    keys[~good] = np.iinfo(np.int64).max
    order = np.argsort(keys, kind="stable")
    return Middles(xy, keys[order], order, area, low, high)


def _inside(pts: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """Which points lie inside a ring (even-odd)."""
    hit = np.zeros(len(pts), dtype=bool)
    for i in range(len(ring)):
        (x1, y1), (x2, y2) = ring[i], ring[(i + 1) % len(ring)]
        crosses = (y1 > pts[:, 1]) != (y2 > pts[:, 1])
        with np.errstate(divide="ignore", invalid="ignore"):
            at = (x2 - x1) * (pts[:, 1] - y1) / (y2 - y1) + x1
        hit ^= crosses & (pts[:, 0] < at)
    return hit


def _gaps(points: np.ndarray, near: np.ndarray) -> np.ndarray:
    """How far each point stands from the nearest of `near` (metres), by chunks."""
    if not len(near):
        return np.full(len(points), np.inf)
    out = np.empty(len(points))
    for start in range(0, len(points), 256):
        part = points[start:start + 256]
        d = np.hypot(part[:, None, 0] - near[None, :, 0], part[:, None, 1] - near[None, :, 1])
        out[start:start + 256] = d.min(axis=1)
    return out


@dataclass
class Seeds:
    """Places laid from the trace's geometry (the pattern's centre in metres, the turn in degrees, metres
    per ρ), how they were laid ("junctions", "lines", "buildings" or ""), and how many there were before
    SEEDS_MAX."""

    x: np.ndarray
    y: np.ndarray
    turn: np.ndarray
    k: np.ndarray
    how: str = ""
    tried: int = 0


def _seed_scales(scale: tuple[float, float], count: int) -> np.ndarray:
    low, high = scale
    return np.exp(np.linspace(math.log(low), math.log(high), count)) if high > low * 1.001 else np.array([low])


def _laid_at(target: np.ndarray, at: np.ndarray, turn: np.ndarray, k: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Where the pattern's centre stands for its point `at` (ρ) to fall on `target` (metres) at each turn
    and scale (all broadcast together)."""
    t = np.radians(turn)
    c, s = np.cos(t), np.sin(t)
    ax, ay = at[0] * k, at[1] * k
    return target[..., 0] - (ax * c + ay * s), target[..., 1] - (-ax * s + ay * c)


def seeds(trace: Trace, nets: dict[str, Network], area: np.ndarray, scale: tuple[float, float],
          most: int = SEEDS_MAX) -> Seeds:
    """Places to read the trace at, laid from its own geometry on the map's (see SEED_SCALES): `area` the
    search's polygon in metres (a place's pattern centre must stand in it), `scale` the metres per ρ."""
    lo, hi = area.min(axis=0), area.max(axis=0)
    reach = math.sqrt(trace.spread / math.pi) * scale[1] * 2
    ks = _seed_scales(scale, SEED_SCALES)
    xs: list[np.ndarray] = []
    ys: list[np.ndarray] = []
    ts: list[np.ndarray] = []
    kk: list[np.ndarray] = []
    how = ""
    for at, arms, _members, kind in trace.junctions:
        net = nets.get(kind)
        if net is None or not len(net.junctions):
            continue
        near = np.flatnonzero(((net.junctions >= lo - reach) & (net.junctions <= hi + reach)).all(axis=1))
        if not len(near):
            continue
        theirs = net.arms[near].astype(np.float64)  # (J, A), NaN padded
        # each of the map's arms taking the first traced arm gives a turn; it holds when every traced arm
        # then has one of the map's within ARM_DEG
        turn = (theirs - arms[0]) % 360.0  # (J, A)
        laid = (arms[None, None, :] + turn[..., None]) % 360.0  # (J, A, T)
        apart = np.abs((laid[..., None] - theirs[:, None, None, :] + 180.0) % 360.0 - 180.0)  # (J, A, T, A)
        held = (np.nanmin(np.where(np.isnan(apart), np.inf, apart), axis=3) <= ARM_DEG).all(axis=2)
        held &= np.isfinite(turn)
        j, a = np.nonzero(held)
        if not len(j):
            continue
        how = "junctions"
        target = net.junctions[near[j]]
        x, y = _laid_at(target[:, None, :], at, turn[j, a][:, None], ks[None, :])
        xs.append(x.ravel())
        ys.append(y.ravel())
        ts.append(np.repeat(turn[j, a], len(ks)))
        kk.append(np.tile(ks, len(j)))
    if not xs and trace.lines:
        # no junction traced (or none the map holds): the longest line laid on the map's lines, both ways
        i = max(trace.lines, key=lambda m: trace.reach.get(m, 0.0))
        net = nets.get(trace.kinds[i])
        part = max(trace.lines[i], key=lambda p: float(np.hypot(*np.diff(p, axis=0).T).sum()))
        if net is not None and len(part) >= 2:
            pts = lines_mod.clean_points(part.tolist())
            along = lines_mod._along(pts)
            middle = np.array(lines_mod.point_along(pts, along, along[-1] / 2))
            ahead = lines_mod.point_along(pts, along, min(along[-1], along[-1] / 2 + along[-1] / 8))
            bearing = lines_mod.heading((float(middle[0]), float(middle[1])), ahead)
            mid = (net.a + net.b) / 2
            inside = np.flatnonzero(((mid >= lo - reach) & (mid <= hi + reach)).all(axis=1))
            d = net.b[inside] - net.a[inside]
            way = np.degrees(np.arctan2(d[:, 0], d[:, 1]))
            turns = np.concatenate([way - bearing, way + 180.0 - bearing]) % 360.0
            target = np.concatenate([mid[inside], mid[inside]])
            line_ks = _seed_scales(scale, max(2, SEED_SCALES - 2))
            x, y = _laid_at(target[:, None, :], middle, turns[:, None], line_ks[None, :])
            xs.append(x.ravel())
            ys.append(y.ravel())
            ts.append(np.repeat(turns, len(line_ks)))
            kk.append(np.tile(line_ks, len(turns)))
            how = "lines"
    if not xs:
        return Seeds(np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0))
    x, y, t, k = (np.concatenate(v) for v in (xs, ys, ts, kk))
    keep = _inside(np.stack([x, y], axis=1), area)
    x, y, t, k = x[keep], y[keep], t[keep], k[keep]
    tried = len(x)
    if tried > most:
        pick = np.round(np.linspace(0, tried - 1, most)).astype(np.int64)
        x, y, t, k = x[pick], y[pick], t[pick], k[pick]
    return Seeds(x, y, t % 360.0, k, how, tried)


def overlap(ring: np.ndarray, others: Sequence[np.ndarray], within: np.ndarray | None = None) -> np.ndarray:
    """Each of `others` laid on `ring` (all in metres): their shared area over their joined area (IoU), each
    pair read on a grid HOUSE_CELLS across the two; with `within` (the frame's footprint), only what lies in
    it, so a building the frame's edge cuts is held to the part of it the frame shows."""
    out = np.zeros(len(others))
    clip = within is not None and len(within) >= 3
    for j, other in enumerate(others):
        both = np.concatenate([ring, other])
        lo, hi = both.min(axis=0), both.max(axis=0)
        step = max(float((hi - lo).max()) / HOUSE_CELLS, 1e-6)
        size = (int(math.ceil((hi[1] - lo[1]) / step)) + 2, int(math.ceil((hi[0] - lo[0]) / step)) + 2)

        def mask(points: np.ndarray, lo: np.ndarray = lo, step: float = step,
                 size: tuple[int, int] = size) -> np.ndarray:
            canvas = np.zeros(size, np.uint8)
            cv2.fillPoly(canvas, [np.round((points - lo) / step * 16).astype(np.int32)], 1, cv2.LINE_8, 4)
            return canvas.astype(bool)

        own, theirs = mask(ring), mask(other)
        if clip:
            assert within is not None
            seen = mask(within)
            own, theirs = own & seen, theirs & seen
        joined_area = np.count_nonzero(own | theirs)
        out[j] = np.count_nonzero(own & theirs) / joined_area if joined_area else 0.0
    return out


def alike_in_frame(laid: np.ndarray, footprints: Sequence[np.ndarray], frame: np.ndarray | None) -> float:
    """How alike a traced building laid on the ground (`laid`, metres) is to the most alike of the map's
    `footprints` (`overlap`), each held to the part the frame (`frame`, its footprint on the ground) shows
    where the frame's edge cuts it: the traced building lies in the frame, the map's may run out of it."""
    if not len(footprints):
        return 0.0
    cut = frame is not None and any(not _inside(f, frame).all() for f in footprints)
    return float(overlap(laid, footprints, frame if cut else None).max(initial=0.0))


def rects(outlines: Sequence[np.ndarray]) -> np.ndarray:
    """Each outline's box along its own long axis, one row each: its centre x and y, its length and width
    (length the longer), and the length's direction in degrees counter-clockwise from the x axis, 0 to 180.
    The axis is the outline's points' principal one, which a rectangle's is; every outline is read at once,
    a city's hundred thousand footprints a few arrays. A row of NaN for an outline of fewer than three points."""
    rings = [np.asarray(ring, dtype=np.float64).reshape(-1, 2) for ring in outlines]
    counts = np.array([len(ring) for ring in rings], dtype=np.int64)
    out = np.full((len(rings), 5), np.nan)
    have = (counts >= 3) & np.array([bool(np.isfinite(ring).all()) for ring in rings], dtype=bool)
    if not have.any():
        return out
    pts = np.concatenate([ring for ring, ok in zip(rings, have) if ok])
    sizes = counts[have]
    starts = np.concatenate([[0], np.cumsum(sizes)[:-1]])
    owner = np.repeat(np.arange(len(sizes)), sizes)
    mean = np.add.reduceat(pts, starts, axis=0) / sizes[:, None]
    d = pts - mean[owner]
    sxx = np.add.reduceat(d[:, 0] ** 2, starts)
    syy = np.add.reduceat(d[:, 1] ** 2, starts)
    sxy = np.add.reduceat(d[:, 0] * d[:, 1], starts)
    angle = 0.5 * np.arctan2(2 * sxy, sxx - syy)
    c, s = np.cos(angle)[owner], np.sin(angle)[owner]
    u = d[:, 0] * c + d[:, 1] * s
    v = -d[:, 0] * s + d[:, 1] * c
    u_lo, u_hi = np.minimum.reduceat(u, starts), np.maximum.reduceat(u, starts)
    v_lo, v_hi = np.minimum.reduceat(v, starts), np.maximum.reduceat(v, starts)
    along, across = u_hi - u_lo, v_hi - v_lo
    um, vm = (u_hi + u_lo) / 2, (v_hi + v_lo) / 2
    ca, sa = np.cos(angle), np.sin(angle)
    centre = mean + np.stack([um * ca - vm * sa, um * sa + vm * ca], axis=1)
    longer = along >= across
    length, width = np.where(longer, along, across), np.where(longer, across, along)
    heading = np.degrees(np.where(longer, angle, angle + math.pi / 2)) % 180.0
    out[have] = np.stack([centre[:, 0], centre[:, 1], length, width, heading], axis=1)
    return out


def building_seeds(outlines: Sequence[np.ndarray], footprints: np.ndarray, area: np.ndarray,
                   scale: tuple[float, float], most: int = SEEDS_MAX) -> Seeds:
    """Places laid by the traced buildings (`outlines`, rings in ρ about the pattern's centre) on the map's
    footprints of their shape (`footprints`, their `rects` in metres): see SEED_BUILDINGS. `area` the
    search's polygon in metres, `scale` the metres per ρ a place may take."""
    traced = rects(outlines)
    traced = traced[np.isfinite(traced).all(axis=1) & (traced[:, 3] > 0)]
    maps = footprints[np.isfinite(footprints).all(axis=1) & (footprints[:, 3] > 0)] if len(footprints) else footprints
    if not len(traced) or not len(maps):
        return Seeds(np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0))
    lo, hi = scale
    xs, ys, ts, kk = [], [], [], []
    for cx, cy, length, width, along in traced[np.argsort(-traced[:, 2] * traced[:, 3])][:SEED_BUILDINGS]:
        # the scale the sizes give, and the shape: as long for its width, within SHAPE_RATIO either way
        k = np.sqrt(maps[:, 2] * maps[:, 3] / (length * width))
        alike = np.abs(np.log((maps[:, 2] / maps[:, 3]) / (length / width))) <= math.log(SHAPE_RATIO)
        fit = maps[alike & (k >= lo) & (k <= hi)]
        k = k[alike & (k >= lo) & (k <= hi)]
        if not len(fit):
            continue
        # the traced length laid along the footprint's, both ways; an outline about square a quarter turned too
        quarter = length / width < SQUARE
        for extra in (0.0, 180.0) + ((90.0, 270.0) if quarter else ()):
            turn = (along - fit[:, 4] + extra) % 360.0
            x, y = _laid_at(fit[:, :2], np.array([cx, cy]), turn, k)
            xs.append(x)
            ys.append(y)
            ts.append(turn)
            kk.append(k)
    if not xs:
        return Seeds(np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0))
    x, y, t, k = (np.concatenate(v) for v in (xs, ys, ts, kk))
    keep = _inside(np.stack([x, y], axis=1), area)
    x, y, t, k = x[keep], y[keep], t[keep], k[keep]
    tried = len(x)
    if tried > most:
        pick = np.round(np.linspace(0, tried - 1, most)).astype(np.int64)
        x, y, t, k = x[pick], y[pick], t[pick], k[pick]
    return Seeds(x, y, t, k, "buildings", tried)


def alike_boxes(seeds: Seeds, houses: np.ndarray, footprints: np.ndarray, homes: Middles,
                chunk: int = 20_000) -> np.ndarray:
    """How well each seed lays the traced buildings (`houses`, their `rects` in ρ about the pattern's centre)
    on the map's (`footprints`, their `rects` in metres, `homes` their middles filed), 0 to 1: each building
    on the footprint nearest where it falls that stands there as itself, its middle within BOX_REACH of its
    length (BOX_NEAR_M at least, a filing square at most), its direction within BOX_TURN_DEG (any for one
    about square), its length and width within BOX_LENGTH and BOX_WIDTH times; the buildings' mean. A seed is
    read closer by this rather than by how near its outlines' points stand to the map's (`above._try`): in a
    dense town every point stands near some wall, and a row of long buildings laid small over its houses
    would fit as well as the place. Read `chunk` buildings laid at a time, every footprint near each at once."""
    out = np.zeros(len(seeds.x))
    if not len(houses) or not len(seeds.x) or not len(footprints):
        return out
    t = np.radians(seeds.turn)
    c, s = np.cos(t), np.sin(t)
    for cx, cy, length, width, along in houses:
        x = seeds.x + seeds.k * (cx * c + cy * s)
        y = seeds.y + seeds.k * (-cx * s + cy * c)
        lengths, widths = length * seeds.k, width * seeds.k
        heading = (along - seeds.turn) % 180.0
        reach = np.clip(BOX_REACH * lengths, BOX_NEAR_M, PIECE_M)
        square = length / max(width, 1e-9) < SQUARE
        for at in range(0, len(x), chunk):
            part = slice(at, at + chunk)
            q, f = _near_pairs(homes, x[part], y[part])
            if not len(q):
                continue
            box = footprints[f]
            j = q + at
            off = np.hypot(box[:, 0] - x[j], box[:, 1] - y[j]) / reach[j]
            turned = (np.zeros(len(q)) if square
                      else np.abs((box[:, 4] - heading[j] + 90.0) % 180.0 - 90.0) / BOX_TURN_DEG)
            with np.errstate(divide="ignore", invalid="ignore"):
                sized = np.maximum(np.abs(np.log(box[:, 2] / lengths[j])) / math.log(BOX_LENGTH),
                                   np.abs(np.log(box[:, 3] / widths[j])) / math.log(BOX_WIDTH))
            score = np.clip(1.0 - np.maximum(np.maximum(off, turned), sized), 0.0, 1.0)
            score[~np.isfinite(score)] = 0.0
            best = np.zeros(len(x[part]))
            np.maximum.at(best, q, score)
            out[part] += best
    return out / len(houses)


def _near_pairs(homes: Middles, x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each point with every footprint filed in its square or one beside it: (point index, footprint index)
    pairs, read for every point at once."""
    cols = np.floor(x / PIECE_M).astype(np.int64)
    rows = np.floor(y / PIECE_M).astype(np.int64)
    points, found = [], []
    for dc in (-1, 0, 1):
        for dr in (-1, 0, 1):
            key = (cols + dc + _SHIFT) * _STRIDE + rows + dr + _SHIFT
            lo = np.searchsorted(homes.keys, key, "left")
            count = np.searchsorted(homes.keys, key, "right") - lo
            total = int(count.sum())
            if not total:
                continue
            first = np.repeat(np.cumsum(count) - count, count)
            points.append(np.repeat(np.arange(len(x)), count))
            found.append(homes.order[np.repeat(lo, count) + np.arange(total) - first])
    if not points:
        return np.zeros(0, np.int64), np.zeros(0, np.int64)
    return np.concatenate(points), np.concatenate(found)


class Matcher:
    """The closer read of one search from above: the map's lines of each kind traced (read once per map,
    kept in the search's cache), the trace read once, and each place the search keeps moved to where its
    lines sit best (`refine`) and judged (`judge`).

    `traced` is above.Traced, `cache` its Cache, `scale` the metres per ρ a place may take (low, high),
    `lines` the line elements read here (their index) and whether a miss of each may count against a place
    (False for one the analyst says the map may lack): a line named more closely (a tag, a filter) is read
    on what its naming holds, by the cells alone. `weights` is each element's weight (above.WEIGHTS).
    `zones` are the outlines traced where the frame shows nothing: each its id, its ring in ρ about the
    pattern's centre, and what it rules out (`EMPTY_KINDS`)."""

    def __init__(self, stack: g.MapStack, traced: Any, cache: Any, scale: tuple[float, float],
                 lines: dict[int, bool], weights: dict[int, float], complete: bool = False,
                 said: Sequence[tuple[str, str, str]] = (),
                 zones: Sequence[tuple[str, np.ndarray, str]] = ()) -> None:
        self.stack = stack
        self.scale = scale
        self.trusted = dict(lines)
        self.weights = dict(weights)
        self.complete = complete
        self.zones = [(ident, np.asarray(ring, dtype=np.float64), none) for ident, ring, none in zones]
        self.quad = np.asarray(traced.camera.ground_quad()[0], dtype=np.float64) - traced.anchor
        # the traced outlines (ρ about the pattern's centre), for what the frame holds untraced
        self.outlines = [np.asarray(parts[0], dtype=np.float64) - traced.anchor
                         for e, parts in zip(traced.elements, traced.pieces) if e.shape == "polygon" and len(parts)]
        self.road = None
        self.homes = None
        # the buildings traced by their outline alone (named ones are read on what their naming holds), each
        # judged on the one footprint of the map that lies under it as itself (`_houses`)
        self.houses = {i: np.asarray(parts[0], dtype=np.float64) - traced.anchor
                       for i, (e, parts) in enumerate(zip(traced.elements, traced.pieces))
                       if e.kind == "buildings" and e.shape == "polygon" and not e.named and parts
                       and len(parts[0]) >= 3}
        ruled = {kind for _ident, _ring, none in self.zones for kind in EMPTY_KINDS.get(none, ())}
        if complete or "road" in ruled:
            self.road = cache.get(("above-network", "road"), lambda: network(stack, "road"))
        if (complete or "buildings" in ruled or self.houses) and stack.footprints:
            self.homes = cache.get(("above-middles",), lambda: middles(stack.footprints))
        self.nets: dict[str, Network] = {}
        for kind in sorted({traced.elements[i].kind for i in lines}):
            net = cache.get(("above-network", kind), lambda kind=kind: network(stack, kind))
            if net is not None:
                self.nets[kind] = net
        self.traced = traced
        self.trace = trace_of(traced.elements, traced.pieces, traced.anchor, traced.camera.ground_quad()[0],
                              {i for i in lines if traced.elements[i].kind in self.nets}, said)
        # a pose is moved by the lines read here only when they weigh most of the pattern: houses, fields and
        # named lines are read on the cells, which a move made for the lines alone would throw off
        total = sum(self.weights.values())
        read_here = sum(self.weights.get(i, 0.0) for i in self.trace.lines)
        self.leads = total > 0 and read_here >= LEAD_SHARE * total

    def refine(self, pose: Any, start: Any = None) -> None:
        """Move a place (above._Pose: x, y, turn, k) to where its traced lines sit best on the map's, from
        where the cells left it and from `start` (the coarse reading it came from, before the cells pulled
        it toward the lines the map lacks), the better kept."""
        if not self.leads:
            return
        tries = [(pose.x, pose.y, pose.turn, pose.k)]
        if start is not None:
            tries.append((start.x, start.y, start.turn, min(max(start.k, self.scale[0]), self.scale[1])))
        best = None
        for x, y, turn, k in tries:
            got = refine(self.nets, self.trace, self.stack, x, y, turn, k, self.scale)
            if best is None or _worth(got[4]) > _worth(best[4]) + 1e-6:
                best = got
        assert best is not None
        pose.x, pose.y, pose.turn, pose.k = best[:4]

    def judge(self, pose: Any, states: list[dict[str, Any]], known_high: float) -> Worth:
        """A place's worth, its line elements' states (above._states' dicts) rewritten where the map kept
        that kind's lines: state, fit, why, how far off the fitting points stand (`off_m`) and the map's
        road (`shift_m`), and who drew what it lies on (`origin`)."""
        place = read(self.nets, self.trace, self.stack, pose.x, pose.y, pose.turn, pose.k)
        worth = {i: float(state.get("fit", 0.0)) for i, state in enumerate(states)}
        for i, fit in place.lines.items():
            trust = place.trust.get(i, 0.0) if self.trusted.get(i, True) else 0.0
            state, value = line_state(fit, trust, known_high)
            states[i].update(state=state, fit=round(value, 2), why=why(state, fit, place, not self.trusted.get(i, True)),
                             off_m=None if fit.off_m is None else round(fit.off_m, 1),
                             shift_m=round(math.hypot(*fit.offset), 1))
            states[i]["origin"] = fit.source if state == "found" else ""
            worth[i] = strength(value, place.chance[i])
        met = [strength(1.0, place.junction_chance) if found else 0.0 for found in place.junctions]
        weighed = {i: w * self.trace.reach.get(i, 1.0) for i, w in self.weights.items()}
        worth_ = Worth(evidence(weighed, worth, met), (sum(place.junctions), len(place.junctions)),
                       each=list(place.junctions))
        # a junction the analyst said, its lines on the map here and not meeting: the map says otherwise
        for found, said, (_at, _arms, members, _kind) in zip(place.junctions, self.trace.said, self.trace.junctions):
            if said and not found and all(states[m]["state"] == "found" for m in members):
                worth_.against += 1
        if self.houses and self.homes is not None:
            self._houses(pose, states, worth, known_high)
            worth_.evidence = evidence(weighed, worth, met)
        if self.complete:
            self._untraced(pose, place, worth_)
        if self.zones:
            self._empty(pose, place, worth_, known_high)
        return worth_

    def _houses(self, pose: Any, states: list[dict[str, Any]], worth: dict[int, float], known_high: float) -> None:
        """Each traced building's state at a place, rewritten from the one footprint lying under it as itself
        (HOUSE_FOUND): found, or against where the map is trusted to hold its buildings (one the analyst says
        the map may lack is never against), unknown otherwise; its fit, and the share it has with that
        footprint (`alike`)."""
        assert self.homes is not None
        t = math.radians(pose.turn)
        c, s = math.cos(t), math.sin(t)
        known = self.stack.known.get("buildings")

        def lay(ring: np.ndarray) -> np.ndarray:
            return np.stack([pose.x + pose.k * (ring[:, 0] * c + ring[:, 1] * s),
                             pose.y + pose.k * (-ring[:, 0] * s + ring[:, 1] * c)], axis=1)

        frame = lay(self.quad) if len(self.quad) >= 3 and np.isfinite(self.quad).all() else None
        for i, ring in self.houses.items():
            if i >= len(states):
                continue
            laid = lay(ring)
            lo, hi = laid.min(axis=0), laid.max(axis=0)
            grow = max(float((hi - lo).max()) / 2, PIECE_M / 2)
            near = self.homes.near(float(lo[0] - grow), float(lo[1] - grow), float(hi[0] + grow), float(hi[1] + grow))
            # only those whose box meets the building laid can share any of it
            near = near[(self.homes.low[near] <= hi).all(axis=1) & (self.homes.high[near] >= lo).all(axis=1)]
            footprints = [f for f in (np.asarray(self.stack.footprints[int(j)], dtype=np.float64).reshape(-1, 2)
                                      for j in near) if len(f) >= 3]
            alike = alike_in_frame(laid, footprints, frame)
            if alike >= HOUSE_FOUND:
                state = "found"
            else:
                trust = 0.0
                if known is not None:
                    col, row = self.stack.grid.cell(laid[:, 0], laid[:, 1])
                    rows = np.clip(np.floor(row).astype(np.int64), 0, known.shape[0] - 1)
                    cols = np.clip(np.floor(col).astype(np.int64), 0, known.shape[1] - 1)
                    trust = float(np.mean(known[rows, cols]))
                maybe = getattr(self.traced.elements[i], "mapped", "auto") == "maybe"
                state = "against" if trust >= known_high and not maybe else "unknown"
            fit = min(1.0, alike / HOUSE_FULL)
            states[i].update(state=state, fit=round(fit, 2), alike=round(alike, 2),
                             why=("Lies on a building of the map of its shape." if state == "found"
                                  else "The map holds no building of this shape here."))
            if state != "found":
                states[i]["origin"] = ""
            worth[i] = fit

    def best(self, poses: Sequence[Any], most: int) -> list[Any]:
        """Of places read roughly, the `most` whose lines sit best on the map's, weighed by how likely each
        fit was by chance there (the evidence `judge` gives, its lines and junctions alone)."""
        if not self.nets or not self.trace.lines or len(poses) <= most:
            return list(poses)
        worth = []
        for pose in poses:
            place = read(self.nets, self.trace, self.stack, pose.x, pose.y, pose.turn, pose.k)
            strengths = {i: strength(f.share - f.detected + DETECTED_WEIGHT * f.detected, place.chance[i])
                         for i, f in place.lines.items()}
            met = [strength(1.0, place.junction_chance) if found else 0.0 for found in place.junctions]
            weights = {i: self.trace.reach.get(i, 1.0) for i in place.lines}
            worth.append(evidence(weights, strengths, met))
        order = np.argsort(-np.array(worth), kind="stable")[:most]
        return [poses[int(i)] for i in order]

    def junctions(self) -> list[dict[str, Any]]:
        """The trace's junctions as scored (one each, in the order a place's `Worth.each` gives them), for
        the answer: an id unique in it (the element ids meeting there, sorted, joined by '+'; where the same
        lines meet again, a winding road crossing another twice, '~2', '~3' after it, in the order the
        meetings come along the first of them), its kind, where it stands on the frame (u, v shares), the
        elements, and whether the analyst said they meet."""
        out: list[dict[str, Any]] = []
        cam, anchor = self.traced.camera, self.traced.anchor
        along: list[float] = []
        for (at, arms, members, _kind), said in zip(self.trace.junctions, self.trace.said):
            ids = sorted(self.traced.elements[m].id for m in members)
            uv = np.clip(np.nan_to_num(cam.unrectify(np.array([at + anchor]))[0], nan=0.5), 0.0, 1.0)
            first = next(m for m in members if self.traced.elements[m].id == ids[0])
            pts = lines_mod.clean_points(np.concatenate(self.trace.lines[first]).tolist())
            _near, t, i, _d = lines_mod._nearest_on_path((float(at[0]), float(at[1])), pts)
            spans = lines_mod._along(pts)
            along.append(spans[i] + t * (spans[i + 1] - spans[i]))
            out.append({"id": "+".join(ids), "kind": lines_mod._kind_of([float(a) for a in arms]),
                        "at": [round(float(uv[0]), 4), round(float(uv[1]), 4)], "elements": ids, "said": said})
        seen: dict[str, int] = {}
        for j in sorted(range(len(out)), key=lambda j: (out[j]["id"], along[j])):
            base = out[j]["id"]
            seen[base] = seen.get(base, 0) + 1
            if seen[base] > 1:
                out[j]["id"] = f"{base}~{seen[base]}"
        return out

    def _untraced(self, pose: Any, place: Place, worth: Worth) -> None:
        """What the map draws under the frame at a place that nothing traced holds: road metres (seen from
        space at DETECTED_WEIGHT) and footprints, each past its share one thing against the place, the
        evidence lessened by as much."""
        x, y, turn, k = pose.x, pose.y, pose.turn, pose.k
        quad = _laid(self.quad, x, y, turn, k)
        middle = quad.mean(axis=0)
        inner = middle + (1 - 2 * EDGE_SHARE) * (quad - middle)
        width = float(np.hypot(*(quad[1] - quad[0])))
        lo, hi = inner.min(axis=0), inner.max(axis=0)
        traced: list[np.ndarray] = []
        for i, parts in self.trace.lines.items():
            shift = np.array(place.lines[i].offset) if i in place.lines else np.zeros(2)
            traced += [_even(_laid(part, x, y, turn, k), STEP_M)[0] + shift for part in parts]
        lines = np.concatenate(traced) if traced else np.zeros((0, 2))
        roads = 0.0
        if self.road is not None:
            pieces = self.road.near(float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
            if len(pieces):
                a, b = self.road.a[pieces], self.road.b[pieces]
                mid = (a + b) / 2
                held = _inside(mid, inner)
                gap = _gaps(mid[held], lines) > max(UNTRACED_GAP_M, UNTRACED_GAP_SHARE * width)
                length = np.hypot(*(b - a)[held].T)
                seen = self.road.source[pieces][held] > 0
                roads = float((length * np.where(seen, DETECTED_WEIGHT, 1.0))[gap].sum())
        homes = 0
        if self.homes is not None:
            near = self.homes.near(float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
            if len(near):
                mid = self.homes.xy[near]
                mid = mid[_inside(mid, inner)]
                rings = [_laid(ring, x, y, turn, k) for ring in self.outlines]
                drawn = np.concatenate([_even(np.vstack([r, r[:1]]), 2.0)[0] for r in rings]) if rings \
                    else np.zeros((0, 2))
                inside = np.zeros(len(mid), dtype=bool)
                for ring in rings:
                    inside |= _inside(mid, ring)
                homes = int(((_gaps(mid, drawn) > BUILDING_GAP_M) & ~inside).sum())
        worth.untraced = (roads, homes)
        worth.against += int(roads >= UNTRACED_ROAD_SHARE * width) + int(homes >= UNTRACED_BUILDINGS)
        worth.evidence -= 0.5 * min(1.0, roads / max(width, 1.0)) + 0.5 * min(1.0, homes / 10)

    def _empty(self, pose: Any, place: Place, worth: Worth, known_high: float) -> None:
        """What the map holds at a place inside each outline traced where the frame shows nothing, the frame's
        offset taken off (the lines found here, as their junctions are): footprints by their middles, road by
        its length, each past its slack. Past its share an outline is one thing against the place, less
        lessening its evidence as untraced things do; one holding nothing adds a little where the map is
        trusted to hold what it rules out, and is clear where it is trusted past `known_high`."""
        x, y, turn, k = pose.x, pose.y, pose.turn, pose.k
        shifts = [fit.offset for fit in place.lines.values() if fit.share >= FOUND_SHARE]
        shift = np.mean(np.array(shifts), axis=0) if shifts else np.zeros(2)
        for ident, ring_rho, none in self.zones:
            kinds = EMPTY_KINDS.get(none, ("buildings",))
            ring = _laid(ring_rho, x, y, turn, k) + shift
            lo, hi = ring.min(axis=0), ring.max(axis=0)
            breadth = math.sqrt(max(_ring_area(ring), 1.0))
            homes = self._homes_in(ring, lo, hi) if "buildings" in kinds else 0
            roads = self._road_in(ring, lo, hi) if "road" in kinds else 0.0
            against = homes >= EMPTY_BUILDINGS or roads >= max(EMPTY_ROAD_MIN_M, EMPTY_ROAD_SHARE * breadth)
            inner = np.vstack([ring, ring.mean(axis=0)[None]])
            trusted = min(_known(self.stack, kind, inner) for kind in kinds)
            if against:
                state = "against"
                worth.against += 1
            else:
                state = "clear" if homes == 0 and roads < 1.0 and trusted >= known_high else "unknown"
            worth.evidence -= 0.5 * min(1.0, roads / breadth) + 0.5 * min(1.0, homes / 10)
            if homes == 0 and roads < 1.0:
                worth.evidence += EMPTY_CLEAR * trusted
            worth.empty.append({"id": ident, "state": state, "buildings": homes, "roads_m": round(roads, 1)})

    def _homes_in(self, ring: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> int:
        """The footprints an outline holds: their middles inside it past EMPTY_EDGE_M, EMPTY_AREA_M2 or more."""
        if self.homes is None:
            return 0
        near = self.homes.near(float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
        if not len(near):
            return 0
        near = near[self.homes.area[near] >= EMPTY_AREA_M2] if len(self.homes.area) else near
        mid = self.homes.xy[near]
        held = _inside(mid, ring) & (_edge_gaps(mid, ring) > EMPTY_EDGE_M)
        return int(held.sum())

    def _road_in(self, ring: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> float:
        """The metres of road an outline holds past EMPTY_ROAD_EDGE_M inside its edge, seen from space at
        DETECTED_WEIGHT."""
        if self.road is None:
            return 0.0
        pieces = self.road.near(float(lo[0]) - PIECE_M, float(lo[1]) - PIECE_M, float(hi[0]) + PIECE_M,
                                float(hi[1]) + PIECE_M)
        if not len(pieces):
            return 0.0
        a, b = self.road.a[pieces], self.road.b[pieces]
        length = np.hypot(*(b - a).T)
        count = np.maximum(1, np.ceil(length / EMPTY_ROAD_STEP_M)).astype(np.int64)
        which = np.repeat(np.arange(len(pieces)), count)
        t = (np.arange(len(which)) - np.repeat(np.cumsum(count) - count, count) + 0.5) / count[which]
        pts = a[which] + t[:, None] * (b - a)[which]
        held = _inside(pts, ring) & (_edge_gaps(pts, ring) > EMPTY_ROAD_EDGE_M)
        weight = np.where(self.road.source[pieces] > 0, DETECTED_WEIGHT, 1.0)
        return float(((length / count) * weight)[which][held].sum())


def _edge_gaps(points: np.ndarray, ring: np.ndarray) -> np.ndarray:
    """How far each point stands from a closed ring's edge (metres)."""
    if not len(points):
        return np.zeros(0)
    a = ring
    b = np.roll(ring, -1, axis=0)
    ab = b - a
    span = np.maximum((ab**2).sum(axis=1), 1e-12)
    out = np.full(len(points), np.inf)
    for start in range(0, len(points), 512):
        p = points[start:start + 512]
        t = np.clip((((p[:, None, :] - a[None]) * ab[None]).sum(axis=2)) / span[None], 0.0, 1.0)
        d = a[None] + t[..., None] * ab[None] - p[:, None, :]
        out[start:start + 512] = np.hypot(d[..., 0], d[..., 1]).min(axis=1)
    return out
