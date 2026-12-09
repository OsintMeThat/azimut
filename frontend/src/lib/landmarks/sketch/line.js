/**
 * Lines as the hand drew them: tidied without losing the shape they were given, described for what that
 * shape says (how long, where it bends and which way), met where two of them meet, and widened to the road
 * they are.
 *
 * **Tidying.** A hand shivers; a road bends. The stroke is read at even steps, its sharp turns (a hairpin,
 * the corner of a junction) are found first and kept sharp, the stretches between them are smoothed (a
 * Gaussian a little wider than the shiver, each stretch's ends held where they were drawn), and the result
 * is thinned to the points that keep its shape: never off it by more than half the tolerance, and never a
 * turn of more than `BEND_KEEP` degrees taken away. A wobbly straight road comes out straight, a gentle bend
 * stays a bend, a curve stays a curve and a hairpin a hairpin. The tolerance is the shiver's size: what the
 * caller knows of it (two pixels of the plan or the photo it was drawn on), else a share of the line's own
 * length, so a short stroke keeps its bends wherever it is drawn.
 *
 * Points are `[x, y]`. On the plan that is the engine's frame (engine/landmarks/grid.py): metres, the eye at
 * (0, 0), +y ahead along the photo's centre line, +x right; bearings are degrees clockwise from ahead and a
 * turn to the right is positive. `tidyLine` and `offsetLine` work in any units, a photo's included.
 */
import { MAX_SHAPE_POINTS } from '../clues.js';
import { bearingTo, cleanPoints, dist, fold, nearestOnPath, nearestOnSegment, pathLength, simplifyLine } from './plane.js';

/** A turn this sharp within three tolerances of the line is a corner, kept sharp: a junction's, a hairpin's. */
export const CORNER = 40;
/** Tidying never takes away a turn wider than this, degrees. */
export const BEND_KEEP = 2;
/** The descriptor names a bend from this many degrees. */
export const BEND_MIN = 5;
/** Turns of one way closer together than this share of the line's length are one bend. */
const JOIN_SHARE = 0.2;
/** A vertex turning less than this, degrees, is not read as part of a bend. */
const TURN_FLOOR = 0.1;
/** The default tolerance: this share of the line's length, never under `FLOOR` metres. */
const SIZE_SHARE = 0.01;
const FLOOR = 0.25;
/** The smoothing's width, in tolerances. */
const SMOOTH = 1.5;
/** How far a tidied line may stand off the smoothed one, in tolerances. */
const FINE = 0.5;
/** The most samples a line is read at while tidied. */
const MOST_SAMPLES = 3000;
/** An outer corner of an offset line is mitred while the mitre stays within this many offsets, else rounded. */
const MITRE = 2;
/** Degrees between two points of a rounded corner. */
const ROUND_STEP = 15;
/** Two lines meet when they come within this many metres of each other at least... */
const REACH_FLOOR = 2;
/**
 * ...or this share of the distance from the eye: a slip of the hand spans more ground the farther out it is.
 * A long line gets no more: a side road meeting the road under the feet 20 m out leaves it an arm back.
 */
const REACH_RANGE = 0.03;
/** ...and never more than this, metres, nor a quarter of the shorter line. */
const REACH_MOST = 50;
/** A line running past a junction by less than this share of its distance from the eye overshoots it: no arm. */
const STUB_SHARE = 0.2;
/** An end beside another line, running within this many degrees of it, runs alongside it rather than into it. */
const ALONGSIDE = 20;
/** Arms of a junction this close to opposite (degrees) run straight through it. */
const THROUGH = 150;
/** A third arm this far from both others (degrees) leaves a T; nearer one of them, a Y. */
const TEE = 60;

const heading = (a, b) => bearingTo([b[0] - a[0], b[1] - a[1]]);
/** The smallest angle between two directions, degrees, 0 to 180. */
const between = (x, y) => Math.abs(fold(x - y));
const lerp = (a, b, t) => [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];

/** How far along a line each of its points stands, from its start. */
function alongOf(points) {
  const out = [0];
  for (let i = 1; i < points.length; i += 1) out.push(out[i - 1] + dist(points[i - 1], points[i]));
  return out;
}

/** The point `s` along a line whose points stand `along` from its start. */
function pointAlong(points, along, s) {
  if (s <= 0) return points[0];
  if (s >= along.at(-1)) return points.at(-1);
  let i = 1;
  while (along[i] < s) i += 1;
  const span = along[i] - along[i - 1];
  return span > 0 ? lerp(points[i - 1], points[i], (s - along[i - 1]) / span) : points[i];
}

/**
 * The tolerance a line on the plan is tidied with when the hand's shiver is not known, metres: a
 * hundredth of its length (two pixels of a stroke two hundred long), a quarter metre at least. The plan is drawn to one scale, so the shiver is the
 * same number of metres all along a line.
 */
export function lineTolerance(points) {
  return Math.max(FLOOR, SIZE_SHARE * pathLength(cleanPoints(points)));
}

/** Points every `step` along a line, both ends included. */
function resample(points, step) {
  const out = [points[0]];
  let since = 0;
  for (let i = 1; i < points.length; i += 1) {
    const a = points[i - 1];
    const b = points[i];
    const span = dist(a, b);
    let t = step - since;
    while (t <= span) {
      out.push(lerp(a, b, t / span));
      t += step;
    }
    since = span - (t - step);
  }
  if (dist(out.at(-1), points.at(-1)) > step / 4) out.push(points.at(-1));
  else out[out.length - 1] = points.at(-1);
  return out;
}

/**
 * The samples where the line turns at least `CORNER` degrees within three tolerances, and still does over
 * twice that, each the sharpest about it. Read on the line lightly smoothed, so the shiver makes no corner.
 */
function cornersOf(samples, tol, step) {
  const n = samples.length;
  const soft = smoothStretch(samples, 0, n - 1, (p) => tol(p) / SMOOTH, step);
  const reach = samples.map((p) => Math.max(2, Math.round((3 * tol(p)) / step)));
  const turnOver = (i, k) => Math.abs(fold(heading(soft[i], soft[i + k]) - heading(soft[i - k], soft[i])));
  const turn = new Float64Array(n);
  for (let i = 1; i < n - 1; i += 1) {
    // a corner within reach of an end is the pen landing or lifting, smoothed with the rest
    if (i < reach[i] || n - 1 - i < reach[i]) continue;
    const near = turnOver(i, reach[i]);
    const wide = Math.min(2 * reach[i], i, n - 1 - i);
    turn[i] = near >= CORNER && turnOver(i, wide) >= 0.75 * CORNER ? near : 0;
  }
  const corners = [];
  for (let i = 1; i < n - 1; i += 1) {
    if (turn[i] < CORNER) continue;
    let top = true;
    for (let j = Math.max(1, i - reach[i]); j <= Math.min(n - 2, i + reach[i]) && top; j += 1) {
      if (turn[j] > turn[i] || (turn[j] === turn[i] && j < i)) top = false;
    }
    if (top) corners.push(i);
  }
  return corners;
}

/**
 * The samples `from` to `to` smoothed, those two held: each point the Gaussian mean of its neighbours,
 * `SMOOTH` tolerances wide, the stretch mirrored through its ends so a straight end stays straight.
 */
function smoothStretch(samples, from, to, tol, step) {
  const at = (k) => {
    if (k < from) {
      const m = Math.min(to, 2 * from - k);
      return [2 * samples[from][0] - samples[m][0], 2 * samples[from][1] - samples[m][1]];
    }
    if (k > to) {
      const m = Math.max(from, 2 * to - k);
      return [2 * samples[to][0] - samples[m][0], 2 * samples[to][1] - samples[m][1]];
    }
    return samples[k];
  };
  const out = [samples[from]];
  for (let i = from + 1; i < to; i += 1) {
    const sigma = Math.max(0.5, (SMOOTH * tol(samples[i])) / step);
    const reach = Math.ceil(2.5 * sigma);
    let sx = 0;
    let sy = 0;
    let sw = 0;
    for (let k = i - reach; k <= i + reach; k += 1) {
      const w = Math.exp(-((k - i) ** 2) / (2 * sigma * sigma));
      const p = at(k);
      sx += w * p[0];
      sy += w * p[1];
      sw += w;
    }
    out.push([sx / sw, sy / sw]);
  }
  out.push(samples[to]);
  return out;
}

/**
 * A smooth stretch thinned to the points that keep its shape (Douglas-Peucker): split wherever it stands
 * off its chord by more than `tol`, or where the chords of its two halves turn more than `bend` degrees.
 */
function keepShape(points, tol, bend) {
  const n = points.length;
  if (n < 3) return points.slice();
  const keep = new Uint8Array(n);
  keep[0] = 1;
  keep[n - 1] = 1;
  const stack = [[0, n - 1]];
  while (stack.length) {
    const [first, last] = stack.pop();
    if (last - first < 2) continue;
    let far = -1;
    let farOff = -1;
    let over = -1;
    let overBy = 0;
    for (let i = first + 1; i < last; i += 1) {
      const off = nearestOnSegment(points[i], points[first], points[last]).distance;
      if (off > farOff) {
        farOff = off;
        far = i;
      }
      if (off - tol(points[i]) > overBy) {
        overBy = off - tol(points[i]);
        over = i;
      }
    }
    let split = over;
    if (split < 0 && last - first >= 4) {
      const mid = (first + last) >> 1;
      if (Math.abs(fold(heading(points[mid], points[last]) - heading(points[first], points[mid]))) > bend) split = far;
    }
    if (split < 0) continue;
    keep[split] = 1;
    stack.push([first, split], [split, last]);
  }
  return points.filter((_, i) => keep[i]);
}

/**
 * A line drawn by hand tidied without losing its shape (see the module's note): `{ kind: 'line', points,
 * raw }`, `points` the tidied line (its two ends where they were drawn, `most` points at most), `raw` the
 * stroke as given. `tolerance` is the hand's shiver, in the line's units: a number, a function of the point
 * where it varies along the line, or by default `lineTolerance` (the plan's metres). Null under two points.
 */
export function tidyLine(points, { tolerance = null, most = MAX_SHAPE_POINTS } = {}) {
  const raw = cleanPoints(points);
  if (raw.length < 2) return null;
  const length = pathLength(raw);
  if (!(length > 0)) return null;
  const said = typeof tolerance === 'function' || tolerance > 0 ? tolerance : lineTolerance(raw);
  const tol = typeof said === 'function' ? said : () => said;
  const least = Math.min(...raw.map(tol));
  const step = Math.min(length / 24, Math.max(least / 4, length / MOST_SAMPLES));
  const samples = resample(raw, step);
  const fixed = [0, ...cornersOf(samples, tol, step), samples.length - 1];
  const stretches = fixed.slice(1).map((to, c) => smoothStretch(samples, fixed[c], to, tol, step));
  let wider = 1;
  let out;
  do {
    const k = wider;
    out = [];
    for (const stretch of stretches) out.push(...keepShape(stretch, (p) => FINE * tol(p) * k, BEND_KEEP * k).slice(out.length ? 1 : 0));
    wider *= 1.5;
  } while (out.length > most && wider < 1e4);
  // more corners than points allowed: the corners give way too
  if (out.length > most) out = simplifyLine(out, 0, most);
  return { kind: 'line', points: out, raw };
}

/**
 * What a line's shape says, read on its points as they are (a tidied line reads clean):
 *
 * - `length` along it and `chord` end to end (metres on the plan), `straightness` the one over the other;
 * - `ends`, its first and last points;
 * - `bends`: where it turns at least `BEND_MIN` degrees, turns of one way close together read as one:
 *   `{ at, point, angle, turn, from, to, span, radius }`, `at` metres from the start, `angle` signed degrees
 *   (+ a turn to the right), `turn` 'right' or 'left', `from` and `to` where it starts and stops turning,
 *   `span` the metres between (0 at a corner) and `radius` the curve's (0 at a corner);
 * - `parts`: the stretches between bends, `{ from, to, length, bearing }`, `bearing` degrees clockwise from
 *   ahead, start to end.
 *
 * Null under two points or for a line of no length.
 */
export function lineShape(points) {
  const line = cleanPoints(points);
  if (line.length < 2) return null;
  const along = alongOf(line);
  const length = along.at(-1);
  if (!(length > 0)) return null;
  const groups = [];
  for (let i = 1; i < line.length - 1; i += 1) {
    const turn = fold(heading(line[i], line[i + 1]) - heading(line[i - 1], line[i]));
    if (Math.abs(turn) < TURN_FLOOR) continue;
    const last = groups.at(-1);
    if (last && Math.sign(last.angle) === Math.sign(turn) && along[i] - last.to <= JOIN_SHARE * length) {
      last.angle += turn;
      last.to = along[i];
      last.weighed += Math.abs(turn) * along[i];
      last.weight += Math.abs(turn);
    } else {
      groups.push({ from: along[i], to: along[i], angle: turn, weighed: Math.abs(turn) * along[i], weight: Math.abs(turn) });
    }
  }
  const bends = groups
    .filter((group) => Math.abs(group.angle) >= BEND_MIN)
    .map((group) => {
      const at = group.weighed / group.weight;
      const span = group.to - group.from;
      return {
        at,
        point: pointAlong(line, along, at),
        angle: group.angle,
        turn: group.angle > 0 ? 'right' : 'left',
        span,
        radius: span > 0 ? span / (Math.abs(group.angle) * (Math.PI / 180)) : 0,
        from: group.from,
        to: group.to,
      };
    });
  const marks = [0, ...bends.flatMap((bend) => [bend.from, bend.to]), length];
  const parts = [];
  for (let k = 0; k < marks.length; k += 2) {
    const [from, to] = [marks[k], marks[k + 1]];
    if (to - from <= 1e-9) continue;
    parts.push({ from, to, length: to - from, bearing: heading(pointAlong(line, along, from), pointAlong(line, along, to)) });
  }
  const chord = dist(line[0], line.at(-1));
  return {
    length,
    chord,
    straightness: chord / length,
    ends: [line[0], line.at(-1)],
    bends,
    parts,
  };
}

// -- where lines meet ---------------------------------------------------------------------------------

/** Where segments a–b and c–d cross, with how far along each (0 to 1); null when they do not. */
function crossing(a, b, c, d) {
  const r = [b[0] - a[0], b[1] - a[1]];
  const s = [d[0] - c[0], d[1] - c[1]];
  const den = r[0] * s[1] - r[1] * s[0];
  if (Math.abs(den) < 1e-12) return null;
  const q = [c[0] - a[0], c[1] - a[1]];
  const t = (q[0] * s[1] - q[1] * s[0]) / den;
  const u = (q[0] * r[1] - q[1] * r[0]) / den;
  if (t < 0 || t > 1 || u < 0 || u > 1) return null;
  return { point: [a[0] + t * r[0], a[1] + t * r[1]], t, u };
}

const pointsOf = (line) => cleanPoints(Array.isArray(line) ? line : line?.points);

/** How near two lines must come to meet about a point: a few metres, more the farther it stands from the eye. */
function reachAt(point, shorter, said) {
  if (said > 0) return said;
  return Math.max(REACH_FLOOR, Math.min(REACH_RANGE * Math.hypot(point[0], point[1]), shorter / 4, REACH_MOST));
}

/** Where two lines meet or nearly do: their crossings, and each end that stops short of or runs past the other. */
function meetings(a, b, said) {
  const shorter = Math.min(a.length, b.length);
  const out = [];
  for (let i = 1; i < a.points.length; i += 1) {
    for (let j = 1; j < b.points.length; j += 1) {
      const hit = crossing(a.points[i - 1], a.points[i], b.points[j - 1], b.points[j]);
      if (!hit) continue;
      out.push({ at: hit.point, sa: a.along[i - 1] + hit.t * (a.along[i] - a.along[i - 1]), sb: b.along[j - 1] + hit.u * (b.along[j] - b.along[j - 1]) });
    }
  }
  for (const [one, other, flip] of [[a, b, false], [b, a, true]]) {
    for (const s of [0, one.length]) {
      const end = pointAlong(one.points, one.along, s);
      const near = nearestOnPath(end, other.points);
      if (near.distance > reachAt(end, shorter, said)) continue;
      const so = other.along[near.index] + near.t * (other.along[near.index + 1] - other.along[near.index]);
      // an end beside the other line, running along it, is a line alongside rather than one meeting it:
      // beside its middle the two run the same way or back, beside its end they leave it the same way
      if (near.distance > REACH_FLOOR) {
        const own = s === 0 ? heading(one.points[1], one.points[0]) : heading(one.points.at(-2), one.points.at(-1));
        const inside = so > 1e-9 && so < other.length - 1e-9;
        if (inside) {
          const off = between(own, heading(other.points[near.index], other.points[near.index + 1]));
          if (Math.min(off, 180 - off) < ALONGSIDE) continue;
        } else {
          const theirs = so <= 1e-9 ? heading(other.points[1], other.points[0]) : heading(other.points.at(-2), other.points.at(-1));
          if (between(own, theirs) < ALONGSIDE) continue;
        }
      }
      out.push(flip ? { at: near.point, sa: so, sb: s } : { at: near.point, sa: s, sb: so });
    }
  }
  return out;
}

/** The directions a junction's arms leave it in: along each line away from it, one way at its end, both ways through it. */
function armsOf(node, lines, said) {
  const arms = [];
  for (const { line, s } of node.members) {
    const one = lines[line];
    const reach = reachAt(node.at, one.length, said);
    const reachOut = Math.min(one.length / 4, Math.max(3 * reach, 10));
    // a line running a little past the junction is the hand overshooting, not an arm
    const stub = said > 0 ? reach : Math.max(reach, STUB_SHARE * Math.hypot(node.at[0], node.at[1]));
    const back = s > stub;
    const ahead = s < one.length - stub;
    if (back || !ahead) arms.push(heading(node.at, pointAlong(one.points, one.along, Math.max(0, s - reachOut))));
    if (ahead || !back) arms.push(heading(node.at, pointAlong(one.points, one.along, Math.min(one.length, s + reachOut))));
  }
  return arms.sort((x, y) => x - y);
}

/** What a junction is by its arms: two an end meeting an end, three a T or a Y, four or more a crossing. */
function kindOf(arms) {
  if (arms.length >= 4) return 'cross';
  if (arms.length === 2) return 'end';
  for (let i = 0; i < 3; i += 1) {
    const [x, y, z] = [arms[i], arms[(i + 1) % 3], arms[(i + 2) % 3]];
    if (between(x, y) >= THROUGH && between(z, x) >= TEE && between(z, y) >= TEE) return 'T';
  }
  return 'Y';
}

/** A line made to meet its junctions: an end trimmed or drawn on to the junction, a junction it runs through set on it. */
function snapped(one, edits) {
  let from = 0;
  let to = one.length;
  let head = null;
  let tail = null;
  const through = [];
  for (const edit of edits) {
    if (edit.end === 'start' && edit.s >= from) [from, head] = [edit.s, edit.at];
    else if (edit.end === 'end' && edit.s <= to) [to, tail] = [edit.s, edit.at];
    else if (!edit.end) through.push(edit);
  }
  const marks = [
    ...one.points.map((p, i) => ({ s: one.along[i], p })).filter((mark) => mark.s > from && mark.s < to),
    ...through.filter((edit) => edit.s > from && edit.s < to).map((edit) => ({ s: edit.s, p: edit.at })),
  ].sort((x, y) => x.s - y.s);
  const out = [head ?? one.points[0], ...marks.map((mark) => mark.p), tail ?? one.points.at(-1)];
  return cleanPoints(out);
}

/**
 * Where drawn lines meet (a T, a Y, a crossroads, two ends joined), each meeting one feature the plan can
 * show and the engine can score. `lines` are lines of points or shapes with `points`; two meet where they
 * cross, or where an end stops short of the other or runs a little past it, within `reach` metres (by
 * default a few metres, more far from the eye or for long lines).
 *
 * Returns `{ junctions, lines }`: each junction `{ kind: 'T' | 'Y' | 'cross' | 'end', at, lines, arms,
 * angle }`, `at` its point, `lines` the indices of the lines meeting there, `arms` the bearings its arms
 * leave it in (degrees clockwise from ahead, in order), `angle` the narrowest angle between two arms;
 * `lines` the lines made to meet there (an end that stopped short drawn on, one that ran past trimmed), the
 * lines given left as they were.
 */
export function findJunctions(lines, { reach = null } = {}) {
  const read = (lines ?? []).map((line) => {
    const points = pointsOf(line);
    const along = alongOf(points);
    return { points, along, length: along.at(-1) ?? 0 };
  });
  const usable = read.map((one, i) => (one.points.length >= 2 && one.length > 0 ? i : -1)).filter((i) => i >= 0);
  const nodes = [];
  for (let x = 0; x < usable.length; x += 1) {
    for (let y = x + 1; y < usable.length; y += 1) {
      const [i, j] = [usable[x], usable[y]];
      const shorter = Math.min(read[i].length, read[j].length);
      for (const meet of meetings(read[i], read[j], reach)) {
        const near = reachAt(meet.at, shorter, reach);
        const node = nodes.find((one) => dist(one.at, meet.at) <= near);
        const members = [{ line: i, s: meet.sa }, { line: j, s: meet.sb }];
        if (!node) {
          nodes.push({ at: meet.at, members });
          continue;
        }
        for (const member of members) if (!node.members.some((one) => one.line === member.line)) node.members.push(member);
      }
    }
  }
  const junctions = [];
  const edits = read.map(() => []);
  for (const node of nodes) {
    const arms = armsOf(node, read, reach);
    if (arms.length < 2) continue;
    let angle = 180;
    for (let a = 0; a < arms.length; a += 1) for (let b = a + 1; b < arms.length; b += 1) angle = Math.min(angle, between(arms[a], arms[b]));
    junctions.push({ kind: kindOf(arms), at: node.at, lines: node.members.map((one) => one.line).sort((a, b) => a - b), arms, angle });
    for (const { line, s } of node.members) {
      const one = read[line];
      const near = reachAt(node.at, one.length, reach);
      edits[line].push({ s, at: node.at, end: s <= near ? 'start' : s >= one.length - near ? 'end' : null });
    }
  }
  return { junctions, lines: read.map((one, i) => (edits[i].length ? snapped(one, edits[i]) : one.points)) };
}

// -- a road's width -----------------------------------------------------------------------------------

/** Removes the loops an offset line makes inside a curve tighter than the offset: each cut where it crosses itself. */
function unlooped(points) {
  const out = points.slice();
  for (let i = 0; i < out.length - 3; i += 1) {
    for (let j = out.length - 2; j >= i + 2; j -= 1) {
      const hit = crossing(out[i], out[i + 1], out[j], out[j + 1]);
      if (!hit || (hit.t === 1 && j === i + 1)) continue;
      out.splice(i + 1, j - i, hit.point);
      break;
    }
  }
  return out;
}

/**
 * A line moved `offset` sideways all along, to its right when positive (the plan's +x right, +y ahead):
 * each side moved square to itself, its corners met on the inside of a turn and mitred or rounded on the
 * outside, and the loops a tight curve makes on the inside taken out. Null under two points.
 */
export function offsetLine(points, offset) {
  const line = cleanPoints(points);
  if (line.length < 2 || !Number.isFinite(offset)) return null;
  if (offset === 0) return line;
  const units = [];
  for (let i = 1; i < line.length; i += 1) {
    const length = dist(line[i - 1], line[i]);
    units.push([(line[i][0] - line[i - 1][0]) / length, (line[i][1] - line[i - 1][1]) / length]);
  }
  const right = (u) => [u[1], -u[0]];
  const moved = (p, n, d = offset) => [p[0] + n[0] * d, p[1] + n[1] * d];
  const out = [moved(line[0], right(units[0]))];
  for (let i = 1; i < line.length - 1; i += 1) {
    const [a, b] = [right(units[i - 1]), right(units[i])];
    const cross = units[i - 1][0] * units[i][1] - units[i - 1][1] * units[i][0];
    const meet = 1 + a[0] * b[0] + a[1] * b[1];
    const outer = cross * offset > 0;
    if (Math.abs(cross) < 1e-12 && meet > 1) {
      out.push(moved(line[i], a));
    } else if (!outer && meet > 0.05) {
      out.push([line[i][0] + ((a[0] + b[0]) * offset) / meet, line[i][1] + ((a[1] + b[1]) * offset) / meet]);
    } else if (outer && meet > 2 / (MITRE * MITRE)) {
      out.push([line[i][0] + ((a[0] + b[0]) * offset) / meet, line[i][1] + ((a[1] + b[1]) * offset) / meet]);
    } else if (outer) {
      // rounded about the corner, from one side's normal to the other's
      const start = Math.atan2(a[1], a[0]);
      let sweep = Math.atan2(b[1], b[0]) - start;
      while (sweep > Math.PI) sweep -= 2 * Math.PI;
      while (sweep < -Math.PI) sweep += 2 * Math.PI;
      const steps = Math.max(1, Math.ceil(Math.abs(sweep) / ((ROUND_STEP * Math.PI) / 180)));
      for (let k = 0; k <= steps; k += 1) {
        const angle = start + (sweep * k) / steps;
        out.push(moved(line[i], [Math.cos(angle), Math.sin(angle)]));
      }
    } else {
      out.push(moved(line[i], a), moved(line[i], b));
    }
  }
  out.push(moved(line.at(-1), right(units.at(-1))));
  return unlooped(out);
}

/**
 * A road's surface: its centre line widened `width` either half to each side, following every curve, as an
 * outline `{ kind: 'polygon', points }` (the left edge out, the right edge back) the plan, the photo and
 * the map can fill. Where two stretches of the road pass closer than its width (a hairpin tighter than the
 * road is wide) the surface folds over itself, and is filled whole by the non-zero rule. Null under two
 * points or without a width.
 */
export function roadBand(points, width) {
  if (!(width > 0)) return null;
  const left = offsetLine(points, -width / 2);
  const right = offsetLine(points, width / 2);
  if (!left || !right) return null;
  return { kind: 'polygon', points: [...left, ...right.reverse()] };
}
