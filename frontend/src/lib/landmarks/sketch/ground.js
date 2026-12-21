/**
 * The horizon of a frame, from what the analyst draws on it.
 *
 * Points are `[u, v]`, shares of the width (0 left to 1 right) and of the height (0 top to 1 bottom). The
 * horizon is the row it crosses the frame's centre column at (`v`), its `roll` in degrees, positive when it
 * rises to the right (the camera turned clockwise, lib/horizon/camera.js's roll), and how far off it may be
 * drawn (`give`, a share of the height).
 */
const RAD = Math.PI / 180;
/** How far a drawn horizon may be off, a share of the photo's height: about three pixels of a 1080-row frame. */
export const HORIZON_GIVE = 0.003;
/** The most a horizon may be off before it says nothing, a share of the height. */
const MAX_GIVE = 0.25;
/** The steepest a horizon may roll, degrees: past it the line drawn is a slope, not the horizon. */
const STEEPEST = 45;
/** The shortest line a horizon or a road's edge is read from, a share of the height. */
const SHORTEST = 0.02;
/** How far a drawn end may be off, a share of the height: what a road's edges give their meeting point. */
const END_GIVE = 0.003;

/** Why a horizon could not be read, or what to know about it, by code. */
export const HORIZON_NOTES = {
  short: 'Draw a longer line.',
  steep: 'Too steep for a horizon.',
  parallel: 'These edges never meet: draw a road that goes away from the camera.',
  below: 'These edges spread as they go up: draw both sides of one road.',
  crossed: 'These edges cross where they are drawn.',
  above: 'The horizon stands above the photo.',
};

const clamp = (value, low, high) => Math.min(high, Math.max(low, value));

/** The row the horizon crosses the photo at, at `u` across it. */
export function horizonAt(horizon, u, aspect = 16 / 9) {
  return horizon.v - Math.tan(horizon.roll * RAD) * aspect * (u - 0.5);
}

/**
 * The horizon from a line drawn along it (two points `[u, v]`, either way round): `{ horizon, note }`,
 * the horizon null with a `HORIZON_NOTES` code when the line is too short or too steep for one.
 */
export function horizonFromLine(a, b, aspect = 16 / 9) {
  let dx = (b[0] - a[0]) * aspect;
  let dy = b[1] - a[1];
  if (!(Math.hypot(dx, dy) >= SHORTEST)) return { horizon: null, note: 'short' };
  if (dx < 0) [dx, dy] = [-dx, -dy];
  const roll = -Math.atan2(dy, dx) / RAD || 0;
  if (Math.abs(roll) > STEEPEST) return { horizon: null, note: 'steep' };
  const v = a[1] + Math.tan(roll * RAD) * aspect * (a[0] - 0.5);
  return { horizon: { v, roll, give: HORIZON_GIVE }, note: null };
}

/** The straight line through a stroke (total least squares), with its ends: the low one is nearer the bottom. */
function fitLine(points, aspect) {
  const pts = (points ?? []).filter((p) => Number.isFinite(p?.[0]) && Number.isFinite(p?.[1])).map(([u, v]) => [u * aspect, v]);
  if (pts.length < 2) return null;
  const n = pts.length;
  const mx = pts.reduce((s, p) => s + p[0], 0) / n;
  const my = pts.reduce((s, p) => s + p[1], 0) / n;
  let sxx = 0;
  let sxy = 0;
  let syy = 0;
  for (const [x, y] of pts) {
    sxx += (x - mx) ** 2;
    sxy += (x - mx) * (y - my);
    syy += (y - my) ** 2;
  }
  const angle = Math.atan2(2 * sxy, sxx - syy) / 2;
  const dir = [Math.cos(angle), Math.sin(angle)];
  const along = pts.map(([x, y]) => (x - mx) * dir[0] + (y - my) * dir[1]);
  const lo = Math.min(...along);
  const hi = Math.max(...along);
  let low = [mx + lo * dir[0], my + lo * dir[1]];
  let high = [mx + hi * dir[0], my + hi * dir[1]];
  if (low[1] < high[1]) [low, high] = [high, low];
  return { centre: [mx, my], dir, low, high, length: hi - lo };
}

/** Where two lines meet, or null when they run parallel (within a third of a degree). */
function meet(a, b) {
  const cross = a.dir[0] * b.dir[1] - a.dir[1] * b.dir[0];
  if (Math.abs(cross) < Math.sin(RAD / 3)) return null;
  const dx = b.centre[0] - a.centre[0];
  const dy = b.centre[1] - a.centre[1];
  const s = (dx * b.dir[1] - dy * b.dir[0]) / cross;
  return [a.centre[0] + s * a.dir[0], a.centre[1] + s * a.dir[1]];
}

/** How far along a drawn line, from its low end (0) to its high end (1), a point lies. */
function along(line, p) {
  const dx = line.high[0] - line.low[0];
  const dy = line.high[1] - line.low[1];
  return ((p[0] - line.low[0]) * dx + (p[1] - line.low[1]) * dy) / (dx * dx + dy * dy);
}

const turnLine = (line, angle) => {
  const c = Math.cos(angle);
  const s = Math.sin(angle);
  return { ...line, dir: [line.dir[0] * c - line.dir[1] * s, line.dir[0] * s + line.dir[1] * c] };
};

/** The horizon row at the centre column through a point of the photo (pixel units, the height 1). */
const rowThrough = ([x, y], roll, aspect) => y + Math.tan(roll * RAD) * (x - aspect / 2);

/**
 * The horizon from a road's two edges drawn on the photo (strokes of `[u, v]`): straight on flat ground,
 * they meet at the road's vanishing point, which stands on the horizon. One road gives the row, not the
 * roll: that comes from a drawn horizon line, else 0. The give is how far the meeting point moves when
 * each edge's ends are `END_GIVE` off, at least `HORIZON_GIVE`.
 *
 * Returns `{ horizon, note, vanishing }`: `vanishing` `{ u, v }` where the edges meet (its bearing is the
 * road's); the horizon null with a note when the edges are too short, parallel, spread going up, or cross
 * where drawn; note `above` when they meet above the photo (the camera looks down), the horizon kept.
 */
export function horizonFromEdges(left, right, aspect = 16 / 9, { roll = 0 } = {}) {
  const a = fitLine(left, aspect);
  const b = fitLine(right, aspect);
  if (!a || !b || a.length < SHORTEST || b.length < SHORTEST) return { horizon: null, note: 'short', vanishing: null };
  const point = meet(a, b);
  if (!point) return { horizon: null, note: 'parallel', vanishing: null };
  const ta = along(a, point);
  const tb = along(b, point);
  const vanishing = { u: point[0] / aspect, v: point[1] };
  if (ta <= 0 && tb <= 0) return { horizon: null, note: 'below', vanishing };
  if (ta < 0.9 || tb < 0.9) return { horizon: null, note: 'crossed', vanishing };
  const tilt = clamp(Number(roll) || 0, -STEEPEST, STEEPEST);
  const v = rowThrough(point, tilt, aspect);
  let give = HORIZON_GIVE;
  for (const sa of [-1, 1]) {
    for (const sb of [-1, 1]) {
      const moved = meet(turnLine(a, (sa * END_GIVE) / a.length), turnLine(b, (sb * END_GIVE) / b.length));
      give = moved ? Math.max(give, Math.abs(rowThrough(moved, tilt, aspect) - v)) : Infinity;
    }
  }
  if (!(give < MAX_GIVE)) return { horizon: null, note: 'parallel', vanishing };
  return { horizon: { v, roll: tilt, give }, note: point[1] < 0 ? 'above' : null, vanishing };
}
