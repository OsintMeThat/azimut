/**
 * A stroke as the hand drew it, read for what it means and tidied the way the thing is built: a tap is a
 * point, a stroke that comes back to its start an outline, anything else a line; a road runs smooth and has
 * a width, a building has right angles, a field or a lake keeps its outline with the wobble taken out.
 *
 * Every smart answer keeps the stroke it came from (`raw`), so the analyst can take the tidying back.
 *
 * `readStroke` works in the units the hand drew in, screen pixels, and its tolerances are pixels. The
 * tidying (`smartShape` and the rest) works on the plan, in metres (the engine's frame: the eye at (0, 0),
 * +y ahead, +x right), where right angles and widths are true ones.
 */
import { smoothed } from '../../plate/contours.js';
import {
  boxOf,
  centreOf,
  cleanPoints,
  dist,
  insideRing,
  median,
  nearestOnPath,
  pathLength,
  ringArea,
  simplifyLine,
  simplifyRing,
} from './plane.js';

/** A stroke that stays within this many pixels of where it started is a tap. */
const TAP = 6;
/** A stroke that ends within this many pixels of its start is an outline... */
const CLOSE = 20;
/** ...or within this share of its length, for a large one. */
const CLOSE_SHARE = 0.15;
/** An outline encloses at least this share of a square of the same length, else it is a line drawn back. */
const ROUND_ENOUGH = 0.1;
/** Pixels a point may stand off the stroke's line before it is kept. */
const EPSILON = 1.5;

/** The width of a road as the analyst says it, metres: a track, a road, a highway. */
export const ROAD_WIDTHS = [
  { id: 'track', label: 'Track', metres: 4 },
  { id: 'road', label: 'Road', metres: 7 },
  { id: 'highway', label: 'Highway', metres: 20 },
];
/** A drawn thing's kind until the analyst says another: a line a road, an outline a building. */
export const KIND_FOR_FORM = { line: 'road', polygon: 'buildings', point: 'tower' };

/** Cells across a building's box when its outline is read for a rectangle or an L. */
const GRID = 40;
/** An L is kept over a rectangle when it fits the outline better by this much (intersection over union). */
const L_GAIN = 0.06;
/** An L's notch takes between these shares of each side. */
const NOTCH = [0.2, 0.8];
/** A building's sides are given to this many metres. */
const SIDE_STEP = 0.5;
/** The least tolerance a shape is tidied with, metres. */
const LEAST_TOLERANCE = 0.5;


/** A road's width class for a measured width, metres: the nearest of `ROAD_WIDTHS`, as ratios go. */
export function roadClass(width) {
  if (!(width > 0)) return 'road';
  let best = ROAD_WIDTHS[0];
  for (const one of ROAD_WIDTHS) {
    if (Math.abs(Math.log(width / one.metres)) < Math.abs(Math.log(width / best.metres))) best = one;
  }
  return best.id;
}

/** A width class's metres; a road's when the class is not one. */
export function roadWidth(id) {
  return (ROAD_WIDTHS.find((one) => one.id === id) ?? ROAD_WIDTHS[1]).metres;
}

/** A tidied shape may stand off the drawn one by this share of its distance from the eye (about 0.6°). */
const RANGE_SHARE = 0.01;

/**
 * How far a tidied shape may stand off the drawn one at a point of the plan, metres: a share of its
 * distance from the eye, half a metre at least, as a drawing is as sure near the eye as far out (a photo's
 * pixel, a plan zoomed about the eye).
 */
export const rangeTolerance = ([x, y]) => Math.max(LEAST_TOLERANCE, RANGE_SHARE * Math.hypot(x, y));

const openRing = (points) => (points.length > 3 && dist(points[0], points.at(-1)) < 1e-9 ? points.slice(0, -1) : points);

/**
 * What a stroke of pointer points (`[[x, y], ...]`, pixels) is: `{ kind, points, raw }`, `kind` 'point'
 * (a tap: the middle of the stroke), 'polygon' (it comes back near its start and encloses ground, its
 * closing point dropped) or 'line', `points` simplified by `epsilon` pixels, `raw` the stroke as drawn.
 * Null when it holds no point. Tolerances in pixels: `tap` 6, `close` 20 (or 15% of its length), `epsilon` 1.5.
 */
export function readStroke(points, { tap = TAP, close = CLOSE, epsilon = EPSILON } = {}) {
  const raw = cleanPoints(points);
  if (!raw.length) return null;
  const reach = Math.max(...raw.map((p) => dist(p, raw[0])));
  if (reach <= tap) return { kind: 'point', points: [centreOf(raw)], raw };
  const length = pathLength(raw);
  const gap = dist(raw[0], raw.at(-1));
  if (raw.length >= 4 && gap <= Math.max(close, CLOSE_SHARE * length)) {
    const ring = openRing(raw);
    if (Math.abs(ringArea(ring)) >= ROUND_ENOUGH * (length / 4) ** 2) {
      const outline = simplifyRing(ring, epsilon);
      if (outline.length >= 3) return { kind: 'polygon', points: outline, raw };
    }
  }
  return { kind: 'line', points: simplifyLine(raw, epsilon), raw };
}

/**
 * A road drawn by hand, smooth: its wobble thinned out (`tolerance` metres or a function of the point,
 * `rangeTolerance` by default), its corners rounded (Chaikin, lib/plate/contours.js `smoothed`), its two
 * ends kept. Null when it has fewer than two points.
 */
export function smoothRoad(points, { tolerance = rangeTolerance, rounds = 2 } = {}) {
  const raw = cleanPoints(points);
  if (raw.length < 2) return null;
  const tol = typeof tolerance === 'function' ? tolerance : () => tolerance;
  const kept = simplifyLine(raw, tol);
  return { kind: 'line', points: simplifyLine(smoothed(kept, rounds), (p) => tol(p) / 20), raw };
}

/**
 * A field's, a wood's or a lake's outline with the wobble taken out (`tolerance` metres or a function of
 * the point, `rangeTolerance` by default); null when it encloses nothing.
 */
export function simplifyArea(points, { tolerance = rangeTolerance } = {}) {
  const raw = cleanPoints(points);
  const ring = openRing(raw);
  if (ring.length < 3) return null;
  let outline = simplifyRing(ring, tolerance);
  if (outline.length < 3) outline = ring;
  if (Math.abs(ringArea(outline)) < 1e-6) return null;
  return { kind: 'polygon', points: outline, raw };
}

const spin = ([x, y], angle, [cx, cy]) => {
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  return [cx + (x - cx) * c - (y - cy) * s, cy + (x - cx) * s + (y - cy) * c];
};

/** The direction a ring's sides mostly run in, radians within a quarter turn: each side weighs its length. */
function mainDirection(ring) {
  let c = 0;
  let s = 0;
  for (let i = 0; i < ring.length; i += 1) {
    const a = ring[i];
    const b = ring[(i + 1) % ring.length];
    const length = dist(a, b);
    const angle = Math.atan2(b[1] - a[1], b[0] - a[0]);
    c += length * Math.cos(4 * angle);
    s += length * Math.sin(4 * angle);
  }
  const quarter = Math.PI / 2;
  return (((Math.atan2(s, c) / 4) % quarter) + quarter) % quarter;
}

/** The ring's cells inside it, laid on a `GRID`-square raster of its box, summed for any block. */
function cellsOf(ring, box) {
  const cw = (box.maxX - box.minX) / GRID;
  const ch = (box.maxY - box.minY) / GRID;
  const sums = new Float64Array((GRID + 1) * (GRID + 1));
  for (let j = 0; j < GRID; j += 1) {
    for (let i = 0; i < GRID; i += 1) {
      const inside = insideRing([box.minX + (i + 0.5) * cw, box.minY + (j + 0.5) * ch], ring) ? 1 : 0;
      sums[(j + 1) * (GRID + 1) + i + 1] = inside + sums[j * (GRID + 1) + i + 1] + sums[(j + 1) * (GRID + 1) + i] - sums[j * (GRID + 1) + i];
    }
  }
  return (i0, i1, j0, j1) =>
    sums[j1 * (GRID + 1) + i1] - sums[j0 * (GRID + 1) + i1] - sums[j1 * (GRID + 1) + i0] + sums[j0 * (GRID + 1) + i0];
}

/** The best L the box holds: the corner notched, and where the notch's inner corner stands (cells). */
function bestL(block) {
  const total = block(0, GRID, 0, GRID);
  let best = null;
  const [least, most] = NOTCH.map((share) => Math.round(share * GRID));
  for (const right of [false, true]) {
    for (const top of [false, true]) {
      for (let i = 1; i < GRID; i += 1) {
        const wide = right ? GRID - i : i;
        if (wide < least || wide > most) continue;
        for (let j = 1; j < GRID; j += 1) {
          const tall = top ? GRID - j : j;
          if (tall < least || tall > most) continue;
          const inBlock = right ? (top ? block(i, GRID, j, GRID) : block(i, GRID, 0, j)) : top ? block(0, i, j, GRID) : block(0, i, 0, j);
          const fit = (total - inBlock) / (GRID * GRID - wide * tall + inBlock);
          if (!best || fit > best.fit) best = { fit, right, top, i, j };
        }
      }
    }
  }
  return best;
}

const snap = (metres) => (metres >= 2 * SIDE_STEP ? Math.max(SIDE_STEP, Math.round(metres / SIDE_STEP) * SIDE_STEP) : metres);

/** The corners of a rectangle, anticlockwise from the bottom left, as the sides they stand on. */
const BOX = [['x0', 'y0'], ['x1', 'y0'], ['x1', 'y1'], ['x0', 'y1']];

/**
 * A squared outline's corners as the sides they stand on: the box's four, or an L's six where the corner
 * `at` (a `BOX` index) is notched back to the sides `xn` and `yn`. Each side between two corners is the one
 * they share.
 */
function cornersOf(at) {
  if (at === null) return BOX;
  const [cx, cy] = BOX[at];
  // reached along the bottom or the top side (anticlockwise: bottom, right, top, left)
  const across = at === 1 || at === 3;
  const notch = across ? [['xn', cy], ['xn', 'yn'], [cx, 'yn']] : [[cx, 'yn'], ['xn', 'yn'], ['xn', cy]];
  return [...BOX.slice(0, at), ...notch, ...BOX.slice(at + 1)];
}

const sidesOf = (corners) => corners.map((a, i) => {
  const b = corners[(i + 1) % corners.length];
  return a[0] === b[0] ? a[0] : a[1];
});

const laidOut = (corners, lines) => corners.map(([x, y]) => [lines[x], lines[y]]);

const inOrder = (lines, notched) =>
  lines.x1 - lines.x0 > 1e-6 && lines.y1 - lines.y0 > 1e-6 &&
  (!notched || (lines.x0 < lines.xn && lines.xn < lines.x1 && lines.y0 < lines.yn && lines.yn < lines.y1));

/** Points every equal step round a ring. */
function roundRing(ring, count) {
  const closed = [...ring, ring[0]];
  const steps = [0];
  for (let i = 1; i < closed.length; i += 1) steps.push(steps[i - 1] + dist(closed[i - 1], closed[i]));
  const out = [];
  let i = 1;
  for (let k = 0; k < count; k += 1) {
    const at = (steps.at(-1) * k) / count;
    while (i < closed.length - 1 && steps[i] < at) i += 1;
    const span = steps[i] - steps[i - 1];
    const t = span > 0 ? (at - steps[i - 1]) / span : 0;
    out.push([closed[i - 1][0] + t * (closed[i][0] - closed[i - 1][0]), closed[i - 1][1] + t * (closed[i][1] - closed[i - 1][1])]);
  }
  return out;
}

/**
 * Each side moved to where the drawn outline runs along it: the median of the outline's points nearest to
 * that side, so a hand's wobble either way cancels where the box would take its outermost reach. Returns
 * the sides and how far the outline stands from them on average (metres).
 */
function settle(lines, corners, samples) {
  const sides = sidesOf(corners);
  let now = lines;
  for (let pass = 0; pass < 3; pass += 1) {
    const polygon = laidOut(corners, now);
    const said = {};
    for (const p of samples) {
      const side = sides[nearestOnPath(p, polygon, true).index];
      (said[side] ??= []).push(side.startsWith('x') ? p[0] : p[1]);
    }
    const next = { ...now };
    for (const [side, values] of Object.entries(said)) if (values.length >= 2) next[side] = median(values);
    if (!inOrder(next, corners.length > 4)) break;
    now = next;
  }
  const polygon = laidOut(corners, now);
  const off = samples.reduce((sum, p) => sum + nearestOnPath(p, polygon, true).distance, 0) / samples.length;
  return { lines: now, off };
}

/** Degrees either way, and the step, a building is turned by to find where its outline fits it best. */
const TURNS = { most: 2, step: 0.25 };

/**
 * A building's outline drawn by hand (`[[x, y], ...]` metres) squared: turned to the way its sides mostly
 * run, read on a raster of its box for a rectangle or, when it fits clearly better (`L_GAIN`), an L, each
 * side then set where the outline runs along it, the turn trimmed to where the outline hugs it best, and
 * its lengths given to `SIDE_STEP` metres. `as` forces 'rect' or 'L'. Returns `{ kind: 'polygon', points,
 * form: 'rect' | 'L', size: { long, short }, raw }`, every corner a right angle; null when the outline
 * encloses nothing.
 */
export function squareBuilding(points, { as = 'auto' } = {}) {
  const raw = cleanPoints(points);
  const ring = openRing(raw);
  if (ring.length < 3 || Math.abs(ringArea(ring)) < 1e-6) return null;
  const tidy = simplifyRing(ring, Math.max(1e-6, 0.05 * boxOf(ring).diagonal));
  const first = mainDirection(tidy.length >= 3 ? tidy : ring);
  const centre = centreOf(ring, true);
  const samples = roundRing(ring, 240);
  const flat = ring.map((p) => spin(p, -first, centre));
  const box = boxOf(flat);
  if (box.maxX - box.minX < 1e-6 || box.maxY - box.minY < 1e-6) return null;
  const block = cellsOf(flat, box);
  const filled = block(0, GRID, 0, GRID) / (GRID * GRID);
  const notch = as === 'rect' ? null : bestL(block);
  const asL = Boolean(notch) && (as === 'L' || notch.fit > filled + L_GAIN);
  const corners = cornersOf(asL ? (notch.right ? (notch.top ? 2 : 1) : notch.top ? 3 : 0) : null);
  // the box and the notch at each turn tried, where the outline's points then fall
  let best = null;
  for (let turn = -TURNS.most; turn <= TURNS.most + 1e-9; turn += TURNS.step) {
    const angle = first + turn * (Math.PI / 180);
    const there = samples.map((p) => spin(p, -angle, centre));
    const at = boxOf(ring.map((p) => spin(p, -angle, centre)));
    const rough = { x0: at.minX, x1: at.maxX, y0: at.minY, y1: at.maxY };
    if (asL) {
      rough.xn = at.minX + (notch.i / GRID) * (at.maxX - at.minX);
      rough.yn = at.minY + (notch.j / GRID) * (at.maxY - at.minY);
    }
    const fit = settle(rough, corners, there);
    if (!best || fit.off < best.off - 1e-12) best = { ...fit, angle };
  }
  const { lines, angle } = best;
  // the sides given to whole steps about the middle, the notch from the box's bottom left
  const mx = (lines.x0 + lines.x1) / 2;
  const my = (lines.y0 + lines.y1) / 2;
  const w = snap(lines.x1 - lines.x0);
  const h = snap(lines.y1 - lines.y0);
  const fixed = { x0: mx - w / 2, x1: mx + w / 2, y0: my - h / 2, y1: my + h / 2 };
  if (asL) Object.assign(fixed, { xn: fixed.x0 + snap(lines.xn - lines.x0), yn: fixed.y0 + snap(lines.yn - lines.y0) });
  const squared = inOrder(fixed, asL) ? fixed : lines;
  return {
    kind: 'polygon',
    points: laidOut(corners, squared).map((p) => spin(p, angle, centre)),
    form: asL ? 'L' : 'rect',
    size: { long: Math.max(w, h), short: Math.min(w, h) },
    raw,
  };
}

/**
 * A stroke on the plan (`{ kind, points }` metres, as `readStroke` read it and the caller scaled it) tidied
 * for what it is: a road smoothed and given its width class's metres (`road`, a `ROAD_WIDTHS` id), a rail
 * or a river smoothed, a building's outline squared (`as`), any other outline simplified, any other line
 * thinned. Returns `{ kind, points, raw, ... }` (a road's `width`, a building's `form` and `size`), or null.
 */
export function smartShape(kind, stroke, { road = null, as = 'auto' } = {}) {
  const points = cleanPoints(stroke?.points);
  if (!points.length) return null;
  if (stroke.kind === 'point') return { kind: 'point', points: [points[0]], raw: points };
  if (stroke.kind === 'polygon') {
    if (kind === 'buildings') return squareBuilding(points, { as }) ?? simplifyArea(points);
    return simplifyArea(points);
  }
  if (points.length < 2) return null;
  if (kind === 'road') {
    const line = smoothRoad(points);
    return { ...line, width: roadWidth(road) };
  }
  if (kind === 'rail' || kind === 'water') return smoothRoad(points);
  return { kind: 'line', points: simplifyLine(points, rangeTolerance), raw: points };
}
