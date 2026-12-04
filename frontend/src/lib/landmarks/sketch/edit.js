/**
 * A drawn shape kept malleable: pushed farther or nearer along its rays, turned about the eye, grown or
 * shrunk about its own middle, a corner or the whole moved, and its give widened or tightened. Every
 * operation returns a new shape and leaves the one it was given alone.
 *
 * Shapes are the Clue JSON's (`{ kind: 'point' | 'line' | 'polygon', points: [[x, y], ...], width? }`) in the
 * engine's plan frame: metres, the eye at (0, 0), +y ahead along the photo's centre line, +x right. Every
 * operation holds the shape where the API takes it: each coordinate within `SHAPE_REACH` of the eye.
 */
import { formatDistance } from '../../measure.js';
import { MAX_SHAPE_POINTS, SHAPE_REACH, SLACK_MAX } from '../clues.js';
import {
  bearingTo,
  boxOf,
  centreOf,
  cleanPoints,
  fold,
  insideRing,
  nearestOnPath,
  simplifyLine,
  simplifyRing,
  turned,
} from './plane.js';

/** How loosely a drawn clue is held unless the analyst says otherwise (engine/landmarks/grid.py `Give`). */
export const GIVE = Object.freeze({ distance: 2, angle: 8, metres: 15 });
/** The least and the most each part of a give may be: a distance factor, ± degrees, sideways metres. */
export const GIVE_BOUNDS = Object.freeze({ distance: [1, 10], angle: [0, SLACK_MAX], metres: [0, 500] });
/** The forms a shape takes. */
const SHAPE_KINDS = ['point', 'line', 'polygon'];
/** How many points each form needs at least. */
const LEAST = { point: 1, line: 2, polygon: 3 };
/** The narrowest and widest a line's width may be, metres. */
const WIDTH_BOUNDS = [1, 100];
/** A shape is never made smaller than this across, metres, nor its farthest point nearer than it. */
const SMALLEST = 1;

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const round = (value, places = 1) => Math.round(value * 10 ** places) / 10 ** places;
const held = (metres) => clamp(metres, -SHAPE_REACH, SHAPE_REACH);
const ring = (shape) => shape.kind === 'polygon';
const remade = (shape, points) => ({ ...shape, points });

/** A give with every part read and held within `GIVE_BOUNDS`; `GIVE`'s part where one is missing. */
export function cleanGive(give) {
  const out = {};
  for (const part of ['distance', 'angle', 'metres']) {
    const value = Number(give?.[part]);
    out[part] = round(clamp(Number.isFinite(value) && give?.[part] !== null ? value : GIVE[part], ...GIVE_BOUNDS[part]), 2);
  }
  return out;
}

/**
 * A give widened (`factor` above 1) or tightened (below 1) all at once, as the halo is dragged: the
 * distance factor's room past 1, the angle and the metres each times `factor`, held within bounds.
 */
export function scaleGive(give, factor) {
  const g = cleanGive(give);
  const k = Number(factor) > 0 ? Number(factor) : 1;
  return cleanGive({ distance: 1 + (g.distance - 1) * k, angle: g.angle * k, metres: g.metres * k });
}

/** The farthest any coordinate stands from the eye, metres. */
const reachOf = (points) => Math.max(0, ...points.flatMap(([x, y]) => [Math.abs(x), Math.abs(y)]));

/** The most a shape may be scaled by about `centre` with every coordinate kept within reach. */
function mostScale(points, [cx, cy]) {
  let most = Infinity;
  for (const [x, y] of points) {
    for (const [c, d] of [[cx, x - cx], [cy, y - cy]]) {
      if (d > 1e-12) most = Math.min(most, (SHAPE_REACH - c) / d);
      else if (d < -1e-12) most = Math.min(most, (SHAPE_REACH + c) / -d);
    }
  }
  return most;
}

/**
 * The shape pushed farther (`factor` above 1) or nearer (below 1) along its rays: every distance from the
 * eye times `factor`, every bearing kept. Held so it stays within reach and its farthest point at least a
 * metre out.
 */
export function pushShape(shape, factor) {
  const points = cleanPoints(shape?.points);
  const far = Math.max(0, ...points.map((p) => Math.hypot(p[0], p[1])));
  let k = Number(factor);
  if (!points.length || !(k > 0) || !(far > 0)) return remade(shape, points);
  k = Math.min(k, SHAPE_REACH / reachOf(points));
  if (far > SMALLEST) k = Math.max(k, SMALLEST / far);
  return remade(shape, points.map(([x, y]) => [x * k, y * k]));
}

/** The shape turned `degrees` about the eye, clockwise (to the right) when positive; distances kept. */
export function turnShape(shape, degrees) {
  const a = Number(degrees) || 0;
  return remade(shape, cleanPoints(shape?.points).map((p) => turned(p, a).map(held)));
}

/** The shape grown (`factor` above 1) or shrunk about its own middle, held within reach and a metre across. */
export function scaleShape(shape, factor) {
  const points = cleanPoints(shape?.points);
  let k = Number(factor);
  if (points.length < 2 || !(k > 0)) return remade(shape, points);
  const centre = centreOf(points, ring(shape));
  k = Math.min(k, mostScale(points, centre));
  const across = boxOf(points).diagonal;
  if (across > SMALLEST) k = Math.max(k, SMALLEST / across);
  return remade(shape, points.map(([x, y]) => [centre[0] + (x - centre[0]) * k, centre[1] + (y - centre[1]) * k]));
}

/** The shape with its corner `index` moved to `point`, held within reach. */
export function moveVertex(shape, index, point) {
  const points = cleanPoints(shape?.points);
  if (!(index >= 0 && index < points.length) || !Number.isFinite(point?.[0]) || !Number.isFinite(point?.[1])) return remade(shape, points);
  points[index] = [held(point[0]), held(point[1])];
  return remade(shape, points);
}

/** The whole shape moved by `[dx, dy]` metres, the move cut short where it would leave the reach. */
export function moveShape(shape, [dx, dy] = [0, 0]) {
  const points = cleanPoints(shape?.points);
  if (!points.length) return remade(shape, points);
  const box = boxOf(points);
  const mx = clamp(Number(dx) || 0, -SHAPE_REACH - box.minX, SHAPE_REACH - box.maxX);
  const my = clamp(Number(dy) || 0, -SHAPE_REACH - box.minY, SHAPE_REACH - box.maxY);
  return remade(shape, points.map(([x, y]) => [x + mx, y + my]));
}

/**
 * A shape as the API takes it (`{ kind, points, width? }`): its points finite, to a decimetre, within
 * reach, repeated ones dropped, `MAX_SHAPE_POINTS` at most (thinned when more), a line's width held within
 * `WIDTH_BOUNDS`. Null when it is not a shape or has too few points left for its form.
 */
export function holdShape(shape) {
  const kind = SHAPE_KINDS.includes(shape?.kind) ? shape.kind : null;
  if (!kind) return null;
  const tidy = (points) => cleanPoints(points.map(([x, y]) => [round(held(x)), round(held(y))]));
  let points = tidy(cleanPoints(shape.points));
  if (kind === 'polygon' && points.length > 3 && points[0][0] === points.at(-1)[0] && points[0][1] === points.at(-1)[1]) points = points.slice(0, -1);
  if (kind === 'point') points = points.slice(0, 1);
  if (points.length > MAX_SHAPE_POINTS) {
    points = tidy(kind === 'polygon' ? simplifyRing(points, 0.1, MAX_SHAPE_POINTS) : simplifyLine(points, 0.1, MAX_SHAPE_POINTS));
  }
  if (points.length < LEAST[kind]) return null;
  const out = { kind, points };
  const width = Number(shape.width);
  if (kind === 'line' && width > 0 && Number.isFinite(width)) out.width = round(clamp(width, ...WIDTH_BOUNDS));
  return out;
}

/**
 * The bearings a shape covers seen from the eye: `{ from, to, width, all }`, degrees from the centre line
 * (+ right), clockwise from `from` to `to` across `width` degrees. Its sides are followed, not just its
 * corners, so a line passing behind the eye covers the back. `all` when an outline holds the eye or the
 * shape goes all round. Null when every point stands on the eye.
 */
export function shapeSpan(shape) {
  const all = { from: -180, to: 180, width: 360, all: true };
  const raw = cleanPoints(shape?.points);
  const points = raw.filter(([x, y]) => Math.hypot(x, y) > 1e-9);
  if (!points.length) return null;
  if (ring(shape) && raw.length >= 3 && insideRing([0, 0], raw)) return all;
  const sides = ring(shape) ? points.length : points.length - 1;
  let at = bearingTo(points[0]);
  let low = at;
  let high = at;
  for (let i = 0; i < sides; i += 1) {
    at += fold(bearingTo(points[(i + 1) % points.length]) - bearingTo(points[i]));
    low = Math.min(low, at);
    high = Math.max(high, at);
  }
  if (high - low >= 360 - 1e-9) return all;
  return { from: fold(low), to: fold(high), width: high - low, all: false };
}

/** How far a shape stands from the eye: `{ near, far }`, metres; `near` is 0 when an outline holds the eye. */
export function shapeReach(shape) {
  const points = cleanPoints(shape?.points);
  if (!points.length) return null;
  const far = Math.max(...points.map(([x, y]) => Math.hypot(x, y)));
  if (points.length === 1) return { near: far, far };
  if (ring(shape) && points.length >= 3 && insideRing([0, 0], points)) return { near: 0, far };
  return { near: nearestOnPath([0, 0], points, ring(shape)).distance, far };
}

/** A bearing as words: "ahead", "12° left", "behind". */
export function angleText(bearing) {
  const whole = Math.round(Math.abs(fold(bearing)));
  if (whole === 0) return 'ahead';
  if (whole === 180) return 'behind';
  return `${whole}° ${fold(bearing) < 0 ? 'left' : 'right'}`;
}

const metresText = (m) => (m < 100 ? Math.round(m) : Math.round(m / 10) * 10);
const kmText = (m) => (m / 1000).toFixed(m < 9950 ? 1 : 0);

/** A range of distances as words, rough on purpose: "120–260 m", "0.7–1.4 km", "140 m". */
export function rangeText(near, far, units = 'metric') {
  if (units !== 'metric') {
    const [a, b] = [formatDistance(near, units), formatDistance(far, units)];
    const [na, ua] = [a.slice(0, a.lastIndexOf(' ')), a.slice(a.lastIndexOf(' ') + 1)];
    const [nb, ub] = [b.slice(0, b.lastIndexOf(' ')), b.slice(b.lastIndexOf(' ') + 1)];
    if (ua !== ub) return `${a}–${b}`;
    return na === nb ? a : `${na}–${nb} ${ub}`;
  }
  const [a, b, unit] = far < 1000 ? [metresText(near), metresText(far), 'm'] : [kmText(near), kmText(far), 'km'];
  return String(a) === String(b) ? `${a} ${unit}` : `${a}–${b} ${unit}`;
}

/** Where a shape stands, as words: "10° left to 4° right · 120–260 m", "all round · 0–40 m". */
export function shapeText(shape, units = 'metric') {
  const span = shapeSpan(shape);
  const reach = shapeReach(shape);
  if (!span || !reach) return '';
  let where = 'all round';
  if (!span.all) where = Math.round(span.width) < 1 ? angleText(span.from) : `${angleText(span.from)} to ${angleText(span.to)}`;
  return `${where} · ${rangeText(reach.near, reach.far, units)}`;
}
