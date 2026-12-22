/**
 * Plain geometry on the plan and on the photo, for the smart drawing of Landmarks.
 *
 * A point is `[x, y]`. On the plan that is the engine's frame (engine/landmarks/grid.py): metres, the eye
 * at (0, 0), +y ahead along the photo's centre line, +x right. A bearing is degrees clockwise from ahead,
 * in (-180, 180], positive to the right. The same helpers serve screen pixels, where only the units differ.
 */
import { MAX_SHAPE_POINTS } from '../clues.js';

const RAD = Math.PI / 180;

/** Degrees folded into (-180, 180]. */
export function fold(degrees) {
  const d = ((((degrees + 180) % 360) + 360) % 360) - 180;
  return d === -180 ? 180 : d;
}

/** The bearing of a point seen from the eye, degrees clockwise from ahead; 0 at the eye itself. */
export const bearingTo = ([x, y]) => (x === 0 && y === 0 ? 0 : fold(Math.atan2(x, y) / RAD));

/** The point `metres` from the eye along `bearing` degrees. */
export const pointAt = (bearing, metres) => [metres * Math.sin(bearing * RAD), metres * Math.cos(bearing * RAD)];

export const dist = (a, b) => Math.hypot(b[0] - a[0], b[1] - a[1]);

/** Whether a value is a point with two finite coordinates. */
const isPoint = (p) => Array.isArray(p) && p.length >= 2 && Number.isFinite(p[0]) && Number.isFinite(p[1]);

/** Points with the unreadable and the repeated ones left out, as fresh `[x, y]` pairs. */
export function cleanPoints(points) {
  const out = [];
  for (const p of points ?? []) {
    if (!isPoint(p)) continue;
    const last = out.at(-1);
    if (last && last[0] === p[0] && last[1] === p[1]) continue;
    out.push([Number(p[0]), Number(p[1])]);
  }
  return out;
}

/** The length of a line through the points; a ring adds its closing side. */
export function pathLength(points, ring = false) {
  let total = 0;
  for (let i = 1; i < points.length; i += 1) total += dist(points[i - 1], points[i]);
  if (ring && points.length > 2) total += dist(points.at(-1), points[0]);
  return total;
}

/** The signed area of a ring (positive when it turns counter-clockwise with +y up). */
export function ringArea(points) {
  let sum = 0;
  for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
    sum += points[j][0] * points[i][1] - points[i][0] * points[j][1];
  }
  return sum / 2;
}

/** The middle of a shape: a ring's centre of area, else the mean of its points. */
export function centreOf(points, ring = false) {
  if (ring && points.length >= 3) {
    const area = ringArea(points);
    if (Math.abs(area) > 1e-9) {
      let cx = 0;
      let cy = 0;
      for (let i = 0, j = points.length - 1; i < points.length; j = i, i += 1) {
        const cross = points[j][0] * points[i][1] - points[i][0] * points[j][1];
        cx += (points[j][0] + points[i][0]) * cross;
        cy += (points[j][1] + points[i][1]) * cross;
      }
      return [cx / (6 * area), cy / (6 * area)];
    }
  }
  const n = points.length || 1;
  return [points.reduce((s, p) => s + p[0], 0) / n, points.reduce((s, p) => s + p[1], 0) / n];
}

/** Whether a point lies inside a ring (ray casting). */
export function insideRing([x, y], ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const [xi, yi] = ring[i];
    const [xj, yj] = ring[j];
    if (yi > y !== yj > y && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi) inside = !inside;
  }
  return inside;
}

/** The point of segment a–b nearest to `p`, with where along it (`t`, 0 at a, 1 at b). */
export function nearestOnSegment(p, a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const length2 = dx * dx + dy * dy;
  const t = length2 > 0 ? Math.max(0, Math.min(1, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length2)) : 0;
  const at = [a[0] + t * dx, a[1] + t * dy];
  return { point: at, t, distance: dist(p, at) };
}

/** The point of a line (or a ring's outline) nearest to `p`, with the side it lies on (`index`) and `t`. */
export function nearestOnPath(p, points, ring = false) {
  let best = { point: points[0], t: 0, index: 0, distance: points.length ? dist(p, points[0]) : Infinity };
  const sides = ring ? points.length : points.length - 1;
  for (let i = 0; i < sides; i += 1) {
    const hit = nearestOnSegment(p, points[i], points[(i + 1) % points.length]);
    if (hit.distance < best.distance) best = { ...hit, index: i };
  }
  return best;
}

/** A point turned `degrees` clockwise about `about` (the plan's +y ahead, +x right). */
export function turned([x, y], degrees, about = [0, 0]) {
  const a = degrees * RAD;
  const c = Math.cos(a);
  const s = Math.sin(a);
  const dx = x - about[0];
  const dy = y - about[1];
  return [about[0] + dx * c + dy * s, about[1] - dx * s + dy * c];
}

/** The box about the points: `{ minX, minY, maxX, maxY, diagonal }`. */
export function boxOf(points) {
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const box = { minX: Math.min(...xs), minY: Math.min(...ys), maxX: Math.max(...xs), maxY: Math.max(...ys) };
  return { ...box, diagonal: Math.hypot(box.maxX - box.minX, box.maxY - box.minY) };
}

/** The median of a list of numbers; NaN when it is empty. */
export function median(values) {
  if (!values.length) return NaN;
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/**
 * A line with the points that change its shape by less than `tolerance` dropped (Douglas-Peucker, each
 * point measured to the side it would be dropped onto), thinned further until it holds `most` points at
 * most. `tolerance` is a distance, or a function of the point when it varies along the line.
 */
export function simplifyLine(points, tolerance, most = MAX_SHAPE_POINTS) {
  const base = typeof tolerance === 'function' ? tolerance : () => tolerance;
  let wider = 1;
  let line = thin(points, base);
  while (line.length > most) {
    wider *= 1.5;
    const k = wider;
    line = thin(points, (p) => Math.max(base(p), 1e-6) * k);
  }
  return line;
}

function thin(points, tolerance) {
  if (points.length < 3) return points.slice();
  const keep = new Uint8Array(points.length);
  keep[0] = 1;
  keep[points.length - 1] = 1;
  const stack = [[0, points.length - 1]];
  while (stack.length) {
    const [first, last] = stack.pop();
    let far = -1;
    let most = 0;
    for (let i = first + 1; i < last; i += 1) {
      const over = nearestOnSegment(points[i], points[first], points[last]).distance - tolerance(points[i]);
      if (over > most) {
        most = over;
        far = i;
      }
    }
    if (far >= 0) {
      keep[far] = 1;
      stack.push([first, far], [far, last]);
    }
  }
  return points.filter((_, i) => keep[i]);
}

/**
 * A ring simplified the same way, without its closing point: the start of the stroke is dropped as well
 * when it lies on a straight side, so a ring has no corner where the hand happened to begin.
 */
export function simplifyRing(points, tolerance, most = MAX_SHAPE_POINTS) {
  if (points.length < 4) return points.slice();
  const closed = [...points, points[0]];
  let ring = simplifyLine(closed, tolerance, most + 1).slice(0, -1);
  if (ring.length > 3) {
    const off = nearestOnSegment(ring[0], ring.at(-1), ring[1]).distance;
    if (off <= (typeof tolerance === 'function' ? tolerance(ring[0]) : tolerance)) ring = ring.slice(1);
  }
  return ring;
}
