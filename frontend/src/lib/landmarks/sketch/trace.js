/**
 * A trace drawn on the photo laid on the plan as the thing it shows: a road's two edges become its centre
 * line and width, a building's foot (where its walls meet the ground) its front on the plan with a depth
 * the analyst can change, a field's outline the ground it covers, a tap on a tower's foot a point.
 *
 * The photo is read through the horizon on flat ground (`ground.js`): only what stands below the horizon is
 * laid, through the middle of the lens range, and the shape is given the give the photo's doubt asks for.
 * The way back, the plan's drawings on the photo, is `ground.js` `shapeOnPhoto`.
 *
 * Photo points are `[u, v]` (shares of the width and the height, v down); plan points `[x, y]` metres in the
 * engine's frame (the eye at (0, 0), +y ahead, +x right).
 */
import { GIVE, cleanGive } from './edit.js';
import { cleanView, groundGive, groundTrace, toGround } from './ground.js';
import { tidyLine } from './line.js';
import { cleanPoints, dist, median, nearestOnPath, nearestOnSegment, simplifyLine } from './plane.js';
import { roadClass, roadWidth, smartShape } from './stroke.js';

/** A building's depth when only its front is seen, metres: the analyst changes it on the plan. */
export const DEPTH = 10;
/** Points a road's first edge is read at against the second. */
const ROAD_SAMPLES = 48;
/** The hand's shiver on the photo, a share of its height: about three pixels of a 1080-row frame. */
export const PHOTO_SHIVER = 0.003;

/** Why a trace laid nothing on the plan, by code. */
export const TRACE_NOTES = {
  sky: 'Nothing of it stands on the ground below the horizon.',
  far: 'Too near the horizon to say how far: its bearing only.',
  short: 'Too small to read.',
};

const unit = ([x, y]) => {
  const length = Math.hypot(x, y);
  return length > 0 ? [x / length, y / length] : [0, 0];
};
const plus = (a, b, k = 1) => [a[0] + b[0] * k, a[1] + b[1] * k];
const minus = (a, b) => [a[0] - b[0], a[1] - b[1]];

/**
 * The foot of a building outlined on the photo: the lower of the outline's two runs between its leftmost
 * and rightmost points, left to right, with a wall's near-upright end left off.
 */
export function footOf(outline, aspect = 16 / 9) {
  let ring = cleanPoints(outline);
  if (ring.length > 3 && dist(ring[0], ring.at(-1)) < 1e-12) ring = ring.slice(0, -1);
  if (ring.length < 3) return ring;
  const n = ring.length;
  let left = 0;
  let right = 0;
  ring.forEach(([u, v], i) => {
    if (u < ring[left][0] || (u === ring[left][0] && v > ring[left][1])) left = i;
    if (u > ring[right][0] || (u === ring[right][0] && v > ring[right][1])) right = i;
  });
  const run = (step) => {
    const out = [ring[left]];
    for (let i = left; i !== right; ) {
      i = (i + step + n) % n;
      out.push(ring[i]);
    }
    return out;
  };
  const lower = (line) => line.reduce((sum, p) => sum + p[1], 0) / line.length;
  const [a, b] = [run(1), run(-1)];
  let foot = lower(a) >= lower(b) ? a : b;
  const upright = (p, q) => Math.abs(q[1] - p[1]) > Math.abs(q[0] - p[0]) * aspect;
  while (foot.length > 2 && upright(foot[0], foot[1])) foot = foot.slice(1);
  while (foot.length > 2 && upright(foot.at(-2), foot.at(-1))) foot = foot.slice(0, -1);
  return foot;
}

/**
 * A building from its front on the plan (`[[x, y], ...]` metres, its foot laid on the ground): one wall seen
 * gives a rectangle `depth` metres deep, away from the eye; two walls meeting at a corner give the
 * rectangle both stand on, the corner squared. Returns `{ kind: 'polygon', points, form: 'rect', size:
 * { long, short }, front, raw }`, `front` the walls as laid; null when the front is under a metre long.
 */
export function buildingFromFront(points, { depth = DEPTH } = {}) {
  const raw = cleanPoints(points);
  if (raw.length < 2) return null;
  const deep = Number(depth) > 0 ? Number(depth) : DEPTH;
  const a = raw[0];
  const b = raw.at(-1);
  const chord = dist(a, b);
  if (!(chord >= 1)) return null;
  const line = simplifyLine(raw, Math.max(0.5, 0.12 * chord));
  const wall = (p, q) => {
    let normal = unit([q[1] - p[1], p[0] - q[0]]);
    const middle = [(p[0] + q[0]) / 2, (p[1] + q[1]) / 2];
    if (normal[0] * middle[0] + normal[1] * middle[1] < 0) normal = [-normal[0], -normal[1]];
    const length = dist(p, q);
    return {
      kind: 'polygon',
      points: [p, q, plus(q, normal, deep), plus(p, normal, deep)],
      form: 'rect',
      size: { long: Math.max(length, deep), short: Math.min(length, deep) },
      front: [p, q],
      raw,
    };
  };
  if (line.length < 3) return wall(a, b);
  // the corner: the point of the front farthest off the line between its ends
  let corner = line[1];
  for (const p of line.slice(1, -1)) {
    if (nearestOnSegment(p, a, b).distance > nearestOnSegment(corner, a, b).distance) corner = p;
  }
  const toA = minus(a, corner);
  const toB = minus(b, corner);
  const [la, lb] = [Math.hypot(...toA), Math.hypot(...toB)];
  const middle = plus(unit(toA), unit(toB));
  if (Math.hypot(...middle) < 1e-6 || la < 1e-6 || lb < 1e-6) return wall(a, b);
  // the two walls turned each way about their bisector until they meet square
  const w = unit(middle);
  const across = [-w[1], w[0]];
  const side = Math.sign(unit(toA)[0] * across[0] + unit(toA)[1] * across[1]) || 1;
  const armA = [(w[0] + side * across[0]) / Math.SQRT2, (w[1] + side * across[1]) / Math.SQRT2];
  const armB = [(w[0] - side * across[0]) / Math.SQRT2, (w[1] - side * across[1]) / Math.SQRT2];
  const endA = plus(corner, armA, la);
  const endB = plus(corner, armB, lb);
  const back = plus(endA, minus(endB, corner));
  // walls seen from inside their corner (a courtyard) leave the building beyond the longer one
  if (Math.hypot(...back) < Math.hypot(...corner)) return la >= lb ? wall(a, corner) : wall(corner, b);
  return {
    kind: 'polygon',
    points: [endA, corner, endB, back],
    form: 'rect',
    size: { long: Math.max(la, lb), short: Math.min(la, lb) },
    front: [endA, corner, endB],
    raw,
  };
}

/** Points every equal step along a line, both ends included. */
function along(points, count) {
  const steps = [0];
  for (let i = 1; i < points.length; i += 1) steps.push(steps[i - 1] + dist(points[i - 1], points[i]));
  const total = steps.at(-1);
  const out = [];
  for (let k = 0; k < count; k += 1) {
    const at = (total * k) / (count - 1);
    let i = 1;
    while (i < points.length - 1 && steps[i] < at) i += 1;
    const span = steps[i] - steps[i - 1];
    const t = span > 0 ? (at - steps[i - 1]) / span : 0;
    out.push([points[i - 1][0] + t * (points[i][0] - points[i - 1][0]), points[i - 1][1] + t * (points[i][1] - points[i - 1][1])]);
  }
  return out;
}

/**
 * A line drawn on the photo tidied where the hand drew it, before it is laid: its shiver (`PHOTO_SHIVER`)
 * smoothed away, its bends and corners kept (`tidyLine`, read in the photo's own proportions).
 */
export function tidyOnPhoto(points, aspect = 16 / 9) {
  const line = tidyLine(cleanPoints(points).map(([u, v]) => [u * aspect, v]), { tolerance: PHOTO_SHIVER });
  return line ? line.points.map(([x, v]) => [x / aspect, v]) : cleanPoints(points);
}

/** The give a trace asks for: `GIVE` at least, wider where the lens or the horizon leave the photo unsure. */
function giveFor(points, laid) {
  const said = groundGive(points, laid);
  return cleanGive({
    distance: Math.max(GIVE.distance, said?.distance ?? 0),
    angle: Math.max(GIVE.angle, said?.angle ?? 0),
    metres: GIVE.metres,
  });
}

/**
 * A road from its two edges drawn on the photo (strokes of `[u, v]`): each tidied on the photo and laid on
 * the ground, the first read against the second, the middles between them its centre line (tidied, its
 * bends kept), the median gap its measured width, and its class `road` when the analyst chose one, else the
 * nearest to that width. Returns `{ shape: { kind: 'line', points, width }, road, measured, raw: { left,
 * right }, give }`, `raw` the edges laid as drawn; null when an edge has nothing below the horizon.
 */
export function roadFromEdges(left, right, view, { road: chosen = null } = {}) {
  const laid = cleanView(view);
  const [a] = groundTrace(tidyOnPhoto(left, laid.aspect), laid);
  const [b] = groundTrace(tidyOnPhoto(right, laid.aspect), laid);
  if (!a || !b) return null;
  // a point of the first edge past either end of the second has nothing across from it
  const past = (p, from, to) => (p[0] - from[0]) * (to[0] - from[0]) + (p[1] - from[1]) * (to[1] - from[1]) < -1e-9;
  const pairs = along(a, ROAD_SAMPLES).map((p) => {
    const hit = nearestOnPath(p, b);
    const end = past(p, b[0], b[1]) || past(p, b.at(-1), b.at(-2));
    return { middle: [(p[0] + hit.point[0]) / 2, (p[1] + hit.point[1]) / 2], gap: hit.distance, end };
  });
  const facing = pairs.filter((pair) => !pair.end);
  const used = facing.length >= 2 ? facing : pairs;
  const measured = median(used.map((pair) => pair.gap));
  const road = chosen ?? roadClass(measured);
  const centre = tidyLine(used.map((pair) => pair.middle));
  if (!centre) return null;
  return {
    shape: { kind: 'line', points: centre.points, width: roadWidth(road) },
    road,
    measured,
    raw: { left: groundTrace(cleanPoints(left), laid)[0], right: groundTrace(cleanPoints(right), laid)[0] },
    give: giveFor([...cleanPoints(left), ...cleanPoints(right)], laid),
  };
}

/**
 * A trace on the photo (`{ kind: 'point' | 'line' | 'polygon', points: [[u, v], ...] }`, as `readStroke`
 * read it and the caller turned to shares of the photo) laid on the plan as a `kind` of thing:
 *
 * - a tap: on the ground a point; at or above the horizon no shape, its `click` (`{ u, v }`), `bearing` and
 *   `slack` for a clue clicked as before;
 * - a building's foot line, or its outline (whose foot is read, `footOf`): `buildingFromFront`, `depth` deep;
 * - two edges of a road: `roadFromEdges` (with `options.edge`, the second edge's points, and `options.road`);
 * - any other line: tidied on the photo (`tidyOnPhoto`) and laid on the ground, a road given its width
 *   (`options.road`);
 * - any other outline: laid on the ground and tidied by `smartShape` (`options.as`).
 *
 * Returns `{ shape, raw, give, note }`: `shape` the plan shape (`{ kind, points, width? }`, metres), `raw`
 * the trace laid on the ground untidied (a road's two edges as `{ left, right }`), `give` what the photo's
 * doubt asks for, `note` a `TRACE_NOTES` code when nothing was laid. A building adds `form` and `size`, a
 * road from its edges `road` and `measured`.
 */
export function traceToPlan(kind, trace, view, options = {}) {
  const laid = cleanView(view);
  const points = cleanPoints(trace?.points);
  const none = (note, more = {}) => ({ shape: null, raw: null, give: null, note, ...more });
  if (!points.length) return none('short');
  if (trace.kind === 'point') {
    const [u, v] = points[0];
    const at = toGround({ u, v }, laid);
    if (at.at !== 'ground') return none(at.at, { click: { u, v }, bearing: at.bearing, slack: at.slack });
    return { shape: { kind: 'point', points: [at.point] }, raw: [at.point], give: giveFor(points, laid), note: null };
  }
  if (kind === 'road' && options.edge) {
    const road = roadFromEdges(points, options.edge, laid, { road: options.road ?? null });
    return road ? { ...road, note: null } : none('sky');
  }
  if (kind === 'buildings') {
    const foot = trace.kind === 'polygon' ? footOf(points, laid.aspect) : points;
    const [ground] = groundTrace(foot, laid);
    if (!ground) return none('sky');
    const building = buildingFromFront(ground, options);
    if (!building) return none('short');
    return { shape: { kind: 'polygon', points: building.points }, raw: ground, give: giveFor(foot, laid), note: null, form: building.form, size: building.size };
  }
  const closed = trace.kind === 'polygon';
  const [ground] = groundTrace(points, laid, { closed });
  if (!ground) return none('sky');
  if (!closed) {
    const [line] = groundTrace(tidyOnPhoto(points, laid.aspect), laid);
    if (!line) return none('sky');
    const shape = { kind: 'line', points: line };
    if (kind === 'road') shape.width = roadWidth(options.road ?? null);
    return { shape, raw: ground, give: giveFor(points, laid), note: null };
  }
  const smart = smartShape(kind, { kind: trace.kind, points: ground }, options);
  if (!smart) return none('short');
  const shape = { kind: smart.kind, points: smart.points };
  if (smart.width) shape.width = smart.width;
  const extra = smart.form ? { form: smart.form, size: smart.size } : {};
  return { shape, raw: ground, give: giveFor(points, laid), note: null, ...extra };
}
