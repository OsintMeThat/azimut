"""What a drawn line's shape says, and where drawn lines meet: the engine's side of the drawing pane's
`frontend/src/lib/landmarks/sketch/line.js` (`lineShape`, `findJunctions`), kept in step with it.

Points are (x, y) in the eye's frame (engine/landmarks/grid.py): metres, the eye at (0, 0), +y ahead, +x
right; bearings are degrees clockwise from ahead, and a turn to the right is positive. Both ports read the
same cases the same way (tests/fixtures/landmarks_line_shapes.json, checked by pytest and vitest alike).

- `line_shape` reads a line on its points as they are: its length, chord, straightness, its `bends` (where
  it turns at least `BEND_MIN` degrees, turns of one way close together read as one) and the `parts`
  between them with their bearings.
- `find_junctions` finds where lines meet (a T, a Y, a crossing, two ends joined) and the bearings of the
  arms leaving each meeting.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

# The descriptor names a bend from this many degrees (line.js BEND_MIN).
BEND_MIN = 5.0
# Turns of one way closer together than this share of the line's length are one bend.
JOIN_SHARE = 0.2
# A vertex turning less than this, degrees, is not read as part of a bend.
TURN_FLOOR = 0.1
# Two lines meet within this many metres at least, or this share of the distance from the eye (a hand's
# slip on the photo spans more ground the farther it stands), never more than REACH_MOST nor a quarter of
# the shorter line. A long line is not given more: the road under the feet runs kilometres, and a side road
# meeting it 20 m out still leaves it an arm back to the eye.
REACH_FLOOR = 2.0
REACH_RANGE = 0.03
REACH_MOST = 50.0
# A line running past a junction by less than this share of its distance from the eye (its reach at the
# least) overshoots it: no arm (line.js STUB_SHARE).
STUB_SHARE = 0.2
# An end beside another line, running within this many degrees of it, runs alongside it rather than into it.
ALONGSIDE = 20.0
# Arms this close to opposite run straight through; a third arm this far from both others leaves a T.
THROUGH = 150.0
TEE = 60.0

Point = tuple[float, float]


def fold(degrees: float) -> float:
    """An angle in (-180, 180]."""
    d = ((degrees + 180.0) % 360.0) - 180.0
    return 180.0 if d == -180.0 else d


def bearing_to(x: float, y: float) -> float:
    """The bearing of a point seen from the eye, degrees clockwise from ahead; 0 at the eye itself."""
    return 0.0 if x == 0 and y == 0 else fold(math.degrees(math.atan2(x, y)))


def heading(a: Point, b: Point) -> float:
    return bearing_to(b[0] - a[0], b[1] - a[1])


def between(x: float, y: float) -> float:
    """The smallest angle between two directions, degrees, 0 to 180."""
    return abs(fold(x - y))


def clean_points(points: Sequence[Sequence[float]]) -> list[Point]:
    """Points with the unreadable and the repeated ones left out."""
    out: list[Point] = []
    for p in points or ():
        if len(p) < 2 or not (math.isfinite(p[0]) and math.isfinite(p[1])):
            continue
        q = (float(p[0]), float(p[1]))
        if out and out[-1] == q:
            continue
        out.append(q)
    return out


def _along(points: Sequence[Point]) -> list[float]:
    out = [0.0]
    for a, b in zip(points, points[1:]):
        out.append(out[-1] + math.dist(a, b))
    return out


def _lerp(a: Point, b: Point, t: float) -> Point:
    return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t


def point_along(points: Sequence[Point], along: Sequence[float], s: float) -> Point:
    """The point `s` metres along a line whose points stand `along` from its start."""
    if s <= 0:
        return points[0]
    if s >= along[-1]:
        return points[-1]
    i = 1
    while along[i] < s:
        i += 1
    span = along[i] - along[i - 1]
    return _lerp(points[i - 1], points[i], (s - along[i - 1]) / span) if span > 0 else points[i]


@dataclass(frozen=True)
class Bend:
    """Where a line turns: `at` metres from its start, `angle` signed degrees (+ right), `start` and `stop`
    where it begins and ends turning (`from`/`to` in line.js), `span` the metres between and `radius`
    the curve's (0 at a corner)."""

    at: float
    point: Point
    angle: float
    start: float
    stop: float
    span: float
    radius: float

    @property
    def turn(self) -> str:
        return "right" if self.angle > 0 else "left"


@dataclass(frozen=True)
class Part:
    """A stretch between bends: from `start` to `stop` metres along, its `bearing` start to end."""

    start: float
    stop: float
    bearing: float

    @property
    def length(self) -> float:
        return self.stop - self.start


@dataclass(frozen=True)
class LineShape:
    length: float
    chord: float
    ends: tuple[Point, Point]
    bends: tuple[Bend, ...]
    parts: tuple[Part, ...]

    @property
    def straightness(self) -> float:
        return self.chord / self.length


def line_shape(points: Sequence[Sequence[float]]) -> LineShape | None:
    """What a line's shape says (line.js `lineShape`); None under two points or for no length."""
    line = clean_points(points)
    if len(line) < 2:
        return None
    along = _along(line)
    length = along[-1]
    if not length > 0:
        return None
    groups: list[dict[str, float]] = []
    for i in range(1, len(line) - 1):
        turn = fold(heading(line[i], line[i + 1]) - heading(line[i - 1], line[i]))
        if abs(turn) < TURN_FLOOR:
            continue
        last = groups[-1] if groups else None
        if last and math.copysign(1, last["angle"]) == math.copysign(1, turn) \
                and along[i] - last["to"] <= JOIN_SHARE * length:
            last["angle"] += turn
            last["to"] = along[i]
            last["weighed"] += abs(turn) * along[i]
            last["weight"] += abs(turn)
        else:
            groups.append({"from": along[i], "to": along[i], "angle": turn, "weighed": abs(turn) * along[i],
                           "weight": abs(turn)})
    bends = []
    for group in groups:
        if abs(group["angle"]) < BEND_MIN:
            continue
        at = group["weighed"] / group["weight"]
        span = group["to"] - group["from"]
        radius = span / math.radians(abs(group["angle"])) if span > 0 else 0.0
        bends.append(Bend(at, point_along(line, along, at), group["angle"], group["from"], group["to"], span, radius))
    marks = [0.0, *(m for bend in bends for m in (bend.start, bend.stop)), length]
    parts = []
    for k in range(0, len(marks), 2):
        start, stop = marks[k], marks[k + 1]
        if stop - start <= 1e-9:
            continue
        parts.append(Part(start, stop, heading(point_along(line, along, start), point_along(line, along, stop))))
    return LineShape(length, math.dist(line[0], line[-1]), (line[0], line[-1]), tuple(bends), tuple(parts))


# -- where lines meet --------------------------------------------------------------------------------


@dataclass
class _Line:
    points: list[Point]
    along: list[float]

    @property
    def length(self) -> float:
        return self.along[-1] if self.along else 0.0


def _crossing(a: Point, b: Point, c: Point, d: Point) -> tuple[Point, float, float] | None:
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-12:
        return None
    q = (c[0] - a[0], c[1] - a[1])
    t = (q[0] * s[1] - q[1] * s[0]) / den
    u = (q[0] * r[1] - q[1] * r[0]) / den
    if t < 0 or t > 1 or u < 0 or u > 1:
        return None
    return (a[0] + t * r[0], a[1] + t * r[1]), t, u


def _nearest_on_segment(p: Point, a: Point, b: Point) -> tuple[Point, float, float]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length2 = dx * dx + dy * dy
    t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2)) if length2 > 0 else 0.0
    at = (a[0] + t * dx, a[1] + t * dy)
    return at, t, math.dist(p, at)


def _nearest_on_path(p: Point, points: Sequence[Point]) -> tuple[Point, float, int, float]:
    """(point, t, index of its side, distance)."""
    best = (points[0], 0.0, 0, math.dist(p, points[0]))
    for i in range(len(points) - 1):
        at, t, d = _nearest_on_segment(p, points[i], points[i + 1])
        if d < best[3]:
            best = (at, t, i, d)
    return best


def _reach_at(point: Point, shorter: float, said: float | None) -> float:
    if said is not None and said > 0:
        return said
    return max(REACH_FLOOR, min(REACH_RANGE * math.hypot(*point), shorter / 4, REACH_MOST))


def _meetings(a: _Line, b: _Line, said: float | None) -> list[tuple[Point, float, float]]:
    """Where two lines meet: (point, metres along a, metres along b)."""
    shorter = min(a.length, b.length)
    out = []
    for i in range(1, len(a.points)):
        for j in range(1, len(b.points)):
            hit = _crossing(a.points[i - 1], a.points[i], b.points[j - 1], b.points[j])
            if hit is None:
                continue
            at, t, u = hit
            out.append((at, a.along[i - 1] + t * (a.along[i] - a.along[i - 1]),
                        b.along[j - 1] + u * (b.along[j] - b.along[j - 1])))
    for one, other, flip in ((a, b, False), (b, a, True)):
        for s in (0.0, one.length):
            end = point_along(one.points, one.along, s)
            near, t, index, distance = _nearest_on_path(end, other.points)
            if distance > _reach_at(end, shorter, said):
                continue
            so = other.along[index] + t * (other.along[index + 1] - other.along[index])
            # an end beside the other line, running along it, is a line alongside rather than one meeting it
            if distance > REACH_FLOOR:
                own = heading(one.points[1], one.points[0]) if s == 0 else heading(one.points[-2], one.points[-1])
                inside = 1e-9 < so < other.length - 1e-9
                if inside:
                    off = between(own, heading(other.points[index], other.points[index + 1]))
                    if min(off, 180 - off) < ALONGSIDE:
                        continue
                else:
                    theirs = heading(other.points[1], other.points[0]) if so <= 1e-9 \
                        else heading(other.points[-2], other.points[-1])
                    if between(own, theirs) < ALONGSIDE:
                        continue
            out.append((near, so, s) if flip else (near, s, so))
    return out


def _arms(at: Point, members: Sequence[tuple[int, float]], lines: Sequence[_Line], said: float | None) -> list[float]:
    arms = []
    for index, s in members:
        one = lines[index]
        reach = _reach_at(at, one.length, said)
        reach_out = min(one.length / 4, max(3 * reach, 10.0))
        # a line running a little past the junction is the hand overshooting, not an arm
        stub = reach if said is not None and said > 0 else max(reach, STUB_SHARE * math.hypot(*at))
        back = s > stub
        ahead = s < one.length - stub
        if back or not ahead:
            arms.append(heading(at, point_along(one.points, one.along, max(0.0, s - reach_out))))
        if ahead or not back:
            arms.append(heading(at, point_along(one.points, one.along, min(one.length, s + reach_out))))
    return sorted(arms)


def _kind_of(arms: Sequence[float]) -> str:
    if len(arms) >= 4:
        return "cross"
    if len(arms) == 2:
        return "end"
    for i in range(3):
        x, y, z = arms[i], arms[(i + 1) % 3], arms[(i + 2) % 3]
        if between(x, y) >= THROUGH and between(z, x) >= TEE and between(z, y) >= TEE:
            return "T"
    return "Y"


@dataclass(frozen=True)
class Junction:
    """Where drawn lines meet: `kind` 'T', 'Y', 'cross' or 'end', `at` its point, `lines` the indices of
    the lines meeting there, `arms` the bearings its arms leave it in, in order, `angle` the narrowest."""

    kind: str
    at: Point
    lines: tuple[int, ...]
    arms: tuple[float, ...]
    angle: float


@dataclass
class _Node:
    at: Point
    members: list[tuple[int, float]] = field(default_factory=list)


def find_junctions(lines: Sequence[Sequence[Sequence[float]]], reach: float | None = None) -> list[Junction]:
    """Where drawn lines meet (line.js `findJunctions`, its junctions without the lines made to meet)."""
    read = []
    for points in lines:
        clean = clean_points(points)
        read.append(_Line(clean, _along(clean) if clean else []))
    usable = [i for i, one in enumerate(read) if len(one.points) >= 2 and one.length > 0]
    nodes: list[_Node] = []
    # the nodes by square, a reach wide: a meeting joins the first node within reach, as line.js's search
    # through every node finds it, without that search (two scribbles cross each other thousands of times)
    square = reach if reach is not None and reach > 0 else REACH_MOST
    by_square: dict[tuple[int, int], list[int]] = {}
    for x in range(len(usable)):
        for y in range(x + 1, len(usable)):
            i, j = usable[x], usable[y]
            shorter = min(read[i].length, read[j].length)
            for at, sa, sb in _meetings(read[i], read[j], reach):
                near = _reach_at(at, shorter, reach)
                kx, ky = math.floor(at[0] / square), math.floor(at[1] / square)
                close = [k for dx in (-1, 0, 1) for dy in (-1, 0, 1) for k in by_square.get((kx + dx, ky + dy), ())
                         if math.dist(nodes[k].at, at) <= near]
                node = nodes[min(close)] if close else None
                members = [(i, sa), (j, sb)]
                if node is None:
                    by_square.setdefault((kx, ky), []).append(len(nodes))
                    nodes.append(_Node(at, members))
                    continue
                for member in members:
                    if not any(line == member[0] for line, _ in node.members):
                        node.members.append(member)
    out = []
    for node in nodes:
        arms = _arms(node.at, node.members, read, reach)
        if len(arms) < 2:
            continue
        angle = min((between(arms[a], arms[b]) for a in range(len(arms)) for b in range(a + 1, len(arms))),
                    default=180.0)
        out.append(Junction(_kind_of(arms), node.at, tuple(sorted(line for line, _ in node.members)), tuple(arms),
                            min(angle, 180.0)))
    return out


def as_json(value: Any) -> Any:
    """A shape or junctions as line.js gives them, for the cross-check: plain lists and dicts."""
    if isinstance(value, LineShape):
        return {"length": value.length, "chord": value.chord, "straightness": value.straightness,
                "ends": [list(p) for p in value.ends],
                "bends": [{"at": b.at, "point": list(b.point), "angle": b.angle, "turn": b.turn, "span": b.span,
                           "radius": b.radius, "from": b.start, "to": b.stop} for b in value.bends],
                "parts": [{"from": p.start, "to": p.stop, "length": p.length, "bearing": p.bearing}
                          for p in value.parts]}
    if isinstance(value, list):
        return [as_json(v) for v in value]
    if isinstance(value, Junction):
        return {"kind": value.kind, "at": list(value.at), "lines": list(value.lines), "arms": list(value.arms),
                "angle": value.angle}
    return value
