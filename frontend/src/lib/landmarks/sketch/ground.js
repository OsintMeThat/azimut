/**
 * The ground under a photo, and the photo over the ground: what lets a drawing on the photo be laid on
 * the plan, and the plan's drawings be shown on the photo again.
 *
 * **Flat ground.** A point drawn below the horizon stands on the ground at the distance its dip under the
 * horizon gives, `d = h / tan(dip)` with `h` the eye's height over that ground. The ground is taken flat,
 * level with the foot of the eye, and the earth with no curve: a slope, a hill or a roof between makes the
 * distance wrong. Past a few hundred metres the dip is a few pixels, too little to read, which is why a
 * point within the horizon's `give` of it gives its bearing only, "far".
 *
 * **Coordinates.** On the photo `u` runs 0 (left) to 1 (right) and `v` 0 (top) to 1 (bottom), shares of the
 * width and the height. On the plan, the engine's frame (engine/landmarks/grid.py): metres, the eye at
 * (0, 0), +y ahead along the photo's centre line, +x right. A bearing is degrees from the centre line,
 * positive to the right, as a click reads it (lib/landmarks/clues.js).
 *
 * **The view.** Everything here takes the photo as the analyst can say it:
 * `{ aspect, lens: { min, max, projection }, horizon: { v, roll, give } | null, eyeHeight }`.
 * `aspect` is width over height; `lens` the degrees across the width the photo may span (clues.js `fovRange`:
 * a lens word's range, a file's lens, or a panorama's span), read rectilinear for a photo and linear for a
 * panorama, as lib/horizon/camera.js does; `eyeHeight` metres (`EYES`). The horizon is the row it crosses
 * the photo's centre column at (`v`), its `roll` in degrees, positive when it rises to the right (the camera
 * turned clockwise, camera.js's roll), and how far off it may be drawn (`give`, a share of the height). With
 * no horizon the camera is taken as held level, the horizon across the middle give or take `LEVEL_GIVE`,
 * and every answer says so (`assumed`).
 *
 * A point's position is read through the middle of the lens range; its spread through both ends of it and
 * the horizon moved by its give either way, so an unsure lens or horizon widens the range honestly.
 */
import { basis, focal, rayFor, toScreen, turnBetween } from '../../horizon/camera.js';
import { ANY_WITHIN } from '../../horizon/hints.js';
import { CLICK_SLACK, SHAPE_REACH } from '../clues.js';
import { median, pointAt } from './plane.js';

const RAD = Math.PI / 180;
/** The photo's height in the camera's own units: camera.js reads pixels, any size does. */
const ROWS = 1000;

/** Where the photo was taken from, as the analyst picks it: the eye's height over the ground, metres. */
export const EYES = [
  { id: 'standing', label: 'Standing', metres: 1.6 },
  { id: 'vehicle', label: 'Vehicle', metres: 2.5 },
  { id: 'roof', label: 'Roof', metres: 8 },
  { id: 'drone', label: 'Drone', metres: null },
];
/** A drone's height before one is typed, metres. */
export const DRONE_HEIGHT = 50;
/** The lowest and highest eye a height may be typed at, metres. */
export const EYE_LIMITS = [0.5, 1000];

/** How far a drawn horizon may be off, a share of the photo's height: about three pixels of a 1080-row frame. */
export const HORIZON_GIVE = 0.003;
/** How far the horizon may be off when none is drawn and the camera is taken as held level. */
export const LEVEL_GIVE = 0.08;
/** The most a horizon may be off before it says nothing, a share of the height. */
const MAX_GIVE = 0.25;
/** The steepest a horizon may roll, degrees: past it the line drawn is a slope, not the horizon. */
const STEEPEST = 45;
/** The shortest line a horizon or a road's edge is read from, a share of the height. */
const SHORTEST = 0.02;
/** How far a drawn end may be off, a share of the height: what a road's edges give their meeting point. */
const END_GIVE = 0.003;
/** Ground nearer the lens's own plane than this is not drawn on the photo, metres. */
const NEAR_PLANE = 0.5;
/** The lens tried when the photo says none and no word is ticked (lib/horizon/hints.js `ANY_WITHIN`). */
export const ANY_LENS = Object.freeze({ min: ANY_WITHIN[0], max: ANY_WITHIN[1], projection: 'camera' });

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

/** The eye's height for a chip (`EYES` id), a drone's typed one held within `EYE_LIMITS`. */
export function eyeHeight(eye, typed = null) {
  const chip = EYES.find((one) => one.id === eye);
  if (chip?.metres) return chip.metres;
  const metres = Number(typed);
  if (typed !== null && typed !== '' && Number.isFinite(metres) && metres > 0) return clamp(metres, ...EYE_LIMITS);
  return eye === 'drone' ? DRONE_HEIGHT : EYES[0].metres;
}

/** A horizon as the functions here read it, or null when it is not one. */
export function cleanHorizon(horizon) {
  const v = Number(horizon?.v);
  if (!horizon || !Number.isFinite(v) || Math.abs(v - 0.5) > 50) return null;
  const roll = Number(horizon.roll);
  const give = Number(horizon.give);
  return {
    v,
    roll: Number.isFinite(roll) ? clamp(roll, -STEEPEST, STEEPEST) : 0,
    give: Number.isFinite(give) && give >= 0 ? Math.min(give, MAX_GIVE) : HORIZON_GIVE,
  };
}

/** A lens as the functions here read it: `ANY_LENS` when it says nothing usable. */
export function cleanLens(lens) {
  const projection = lens?.projection === 'panorama' ? 'panorama' : 'camera';
  const widest = projection === 'panorama' ? 360 : 179;
  let min = Number(lens?.min);
  let max = Number(lens?.max);
  if (!(min > 0) && max > 0) min = max;
  if (!(max > 0) && min > 0) max = min;
  if (!(min > 0) || !(max > 0)) return { ...ANY_LENS };
  if (min > max) [min, max] = [max, min];
  return { min: Math.min(min, widest), max: Math.min(max, widest), projection };
}

/**
 * A view with every part read: the horizon drawn, or a level one assumed (`assumed`), and the eye's
 * height held within `EYE_LIMITS`. A view already read stays as it is.
 */
export function cleanView(view = {}) {
  const aspect = Number(view.aspect);
  const horizon = cleanHorizon(view.horizon);
  const height = Number(view.eyeHeight);
  return {
    aspect: aspect > 0 && Number.isFinite(aspect) ? aspect : 16 / 9,
    lens: cleanLens(view.lens),
    horizon: horizon ?? { v: 0.5, roll: 0, give: LEVEL_GIVE },
    assumed: !horizon || view.assumed === true,
    eyeHeight: height > 0 ? clamp(height, ...EYE_LIMITS) : EYES[0].metres,
  };
}

const middleFov = (laid) => (laid.lens.min + laid.lens.max) / 2;

/** The row the horizon crosses the photo at, at `u` across it. */
export function horizonAt(horizon, u, aspect = 16 / 9) {
  return horizon.v - Math.tan(horizon.roll * RAD) * aspect * (u - 0.5);
}

/**
 * A camera.js camera, facing ahead (heading 0), that sees the horizon where it was drawn, moved `shift`
 * down: tilted so the level line falls on that row, turned by the roll. A panorama's strip is turned
 * about the horizon's middle, as camera.js turns a piece laid by hand.
 */
function cameraFor(laid, fov, shift = 0) {
  const width = laid.aspect * ROWS;
  const { roll } = laid.horizon;
  const row = (laid.horizon.v + shift) * ROWS;
  if (laid.lens.projection === 'panorama') {
    const scale = fov / width;
    return {
      heading: 0, tilt: (row - ROWS / 2) * scale, roll, fov, width, height: ROWS, projection: 'panorama',
      pivot: { x: 0, y: (ROWS / 2 - row) / (width / 2) },
    };
  }
  const f = width / 2 / Math.tan((fov * RAD) / 2);
  const tilt = Math.atan(((row - ROWS / 2) * Math.cos(roll * RAD)) / f) / RAD;
  return { heading: 0, tilt, roll, fov, width, height: ROWS, projection: 'camera' };
}

/** What a camera sees at (u, v): the bearing, the elevation, and the flat ground's distance there. */
function sight(camera, u, v, height) {
  const { azimuth, elevation } = rayFor(camera, u * camera.width, v * camera.height);
  // a tall panorama's strip may run past the feet: the ground there is under the eye
  const distance = elevation < 0 ? height / Math.tan(Math.min(90, -elevation) * RAD) : Infinity;
  return { bearing: turnBetween(0, azimuth), elevation, distance };
}

/**
 * Where a point of the photo stands, read on flat ground (see the module's note):
 *
 * - `at: 'ground'`, below the horizon by more than its give: `distance` (metres, through the middle of the
 *   lens range and the horizon as drawn), `near` and `far` (through both ends of the lens range and the
 *   horizon moved by its give either way, `far` held to the plan's reach), and the plan `point` `[x, y]`.
 * - `at: 'far'`, within the horizon's give of it, or farther than the plan reaches: the bearing only, and
 *   `near` when the ground may still be read nearer than the reach.
 * - `at: 'sky'`, above the horizon: the bearing only.
 *
 * `bearing` is degrees from the centre line, + right; `slack` half its spread across the lens range.
 * `assumed` says the horizon was not drawn and a level camera was taken.
 */
export function toGround({ u, v }, view) {
  const laid = cleanView(view);
  const { lens, eyeHeight: height } = laid;
  const give = laid.horizon.give;
  const fovs = [lens.min, (lens.min + lens.max) / 2, lens.max];
  const mid = sight(cameraFor(laid, fovs[1]), u, v, height);
  const slack = Math.max(
    ...[fovs[0], fovs[2]].map((fov) => Math.abs(turnBetween(mid.bearing, sight(cameraFor(laid, fov), u, v, height).bearing)))
  );
  const base = { bearing: mid.bearing, slack, assumed: laid.assumed };
  const blank = { distance: null, near: null, far: null, point: null };
  // a point still above the horizon once it is raised by its give is sky
  if (sight(cameraFor(laid, fovs[1], -give), u, v, height).elevation >= 0) return { ...base, at: 'sky', ...blank };
  const corners = fovs.flatMap((fov) => [-give, 0, give].map((shift) => sight(cameraFor(laid, fov, shift), u, v, height).distance));
  const near = Math.min(...corners);
  const lowered = sight(cameraFor(laid, fovs[1], give), u, v, height);
  if (lowered.elevation >= 0 || !(mid.distance <= SHAPE_REACH)) {
    return { ...base, at: 'far', ...blank, near: near <= SHAPE_REACH ? near : null };
  }
  return {
    ...base,
    at: 'ground',
    distance: mid.distance,
    near,
    far: Math.min(SHAPE_REACH, Math.max(...corners)),
    point: pointAt(mid.bearing, mid.distance),
  };
}

/**
 * Where a point of the plan (`[x, y]` metres, on the ground) falls on the photo, through the middle of the
 * lens range: `{ u, v, visible, inFrame }`. `visible` is false behind a photo's lens (a panorama sees all
 * round); `inFrame` says it lands within the picture.
 */
export function toPhoto([x, y], view) {
  const laid = cleanView(view);
  const camera = cameraFor(laid, middleFov(laid));
  const metres = Math.hypot(x, y);
  const azimuth = metres > 0 ? Math.atan2(x, y) / RAD : 0;
  const elevation = -Math.atan2(laid.eyeHeight, metres) / RAD;
  const at = toScreen(camera, azimuth, elevation);
  if (!at.visible) return { u: NaN, v: NaN, visible: false, inFrame: false };
  const u = at.x / camera.width;
  const v = at.y / camera.height;
  return { u, v, visible: true, inFrame: u >= 0 && u <= 1 && v >= 0 && v <= 1 };
}

// -- the plan's drawings on the photo ------------------------------------------------------------

const dot = (a, b) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];

/** A ground point in a photo camera's own axes: how far ahead of the lens, and where on the picture. */
function lensSpace(camera, axes, f, [x, y], height) {
  const p = [x, y, -height];
  const ahead = dot(p, axes.forward);
  return { ahead, point: [x, y], u: (camera.width / 2 + (f * dot(p, axes.right)) / ahead) / camera.width, v: (ROWS / 2 - (f * dot(p, axes.up)) / ahead) / ROWS };
}

/** Where segment a–b crosses the lens's near plane, as a point of the plan. */
function crossing(a, b) {
  const t = (NEAR_PLANE - a.ahead) / (b.ahead - a.ahead);
  return [a.point[0] + t * (b.point[0] - a.point[0]), a.point[1] + t * (b.point[1] - a.point[1])];
}

/** Steps a side of the plan is cut into on a panorama, where a straight line on the ground bends. */
function stepsFor(a, b) {
  const turn = Math.abs(turnBetween(Math.atan2(a[0], a[1]) / RAD, Math.atan2(b[0], b[1]) / RAD));
  const ra = Math.max(1, Math.hypot(...a));
  const rb = Math.max(1, Math.hypot(...b));
  return Math.min(64, Math.max(1, Math.ceil(turn / 2), Math.ceil(Math.abs(Math.log(rb / ra)) / 0.1)));
}

const inView = (pieces) =>
  pieces.some(({ points }) => {
    const us = points.map((p) => p[0]);
    const vs = points.map((p) => p[1]);
    return Math.max(...us) >= 0 && Math.min(...us) <= 1 && Math.max(...vs) >= 0 && Math.min(...vs) <= 1;
  });

/**
 * A plan shape (`{ kind, points }`, metres) drawn on the photo where it is in view, through the middle of
 * the lens range: `{ pieces: [{ points: [[u, v], ...], closed }], inView }`. A photo's lens cuts what lies
 * behind it (an outline stays closed, a line breaks); a panorama bends straight sides and breaks where a
 * line crosses the seam behind. Pieces may run off the picture: the caller clips to the frame. `inView`
 * says some of it shows.
 */
export function shapeOnPhoto(shape, view) {
  const laid = cleanView(view);
  const points = shape?.points ?? [];
  if (!points.length) return { pieces: [], inView: false };
  if (shape.kind === 'point') {
    const at = toPhoto(points[0], laid);
    const pieces = at.visible ? [{ points: [[at.u, at.v]], closed: false }] : [];
    return { pieces, inView: at.inFrame };
  }
  const ring = shape.kind === 'polygon';
  const pieces = laid.lens.projection === 'panorama' ? onStrip(points, ring, laid) : throughLens(points, ring, laid);
  return { pieces, inView: inView(pieces) };
}

function throughLens(points, ring, laid) {
  const camera = cameraFor(laid, middleFov(laid));
  const axes = basis(camera);
  const f = focal(camera);
  const read = (p) => lensSpace(camera, axes, f, p, laid.eyeHeight);
  const seen = points.map(read);
  const shown = (p) => [p.u, p.v];
  if (ring) {
    // Sutherland–Hodgman against the near plane: an outline cut by the lens stays an outline
    const kept = [];
    for (let i = 0; i < seen.length; i += 1) {
      const a = seen[i];
      const b = seen[(i + 1) % seen.length];
      if (a.ahead >= NEAR_PLANE) kept.push(shown(a));
      if (a.ahead >= NEAR_PLANE !== b.ahead >= NEAR_PLANE) kept.push(shown(read(crossing(a, b))));
    }
    return kept.length >= 3 ? [{ points: kept, closed: true }] : [];
  }
  const pieces = [];
  let piece = [];
  for (let i = 0; i < seen.length; i += 1) {
    const a = seen[i];
    if (a.ahead >= NEAR_PLANE) piece.push(shown(a));
    const b = seen[i + 1];
    if (!b || a.ahead >= NEAR_PLANE === b.ahead >= NEAR_PLANE) continue;
    piece.push(shown(read(crossing(a, b))));
    if (a.ahead >= NEAR_PLANE) {
      pieces.push(piece);
      piece = [];
    }
  }
  if (piece.length) pieces.push(piece);
  return pieces.filter((one) => one.length >= 2).map((one) => ({ points: one, closed: false }));
}

function onStrip(points, ring, laid) {
  const sides = ring ? points.length : points.length - 1;
  const samples = [];
  for (let i = 0; i < sides; i += 1) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    const steps = stepsFor(a, b);
    for (let k = 0; k < steps; k += 1) samples.push([a[0] + ((b[0] - a[0]) * k) / steps, a[1] + ((b[1] - a[1]) * k) / steps]);
  }
  if (!ring) samples.push(points.at(-1));
  const shown = samples.map((p) => toPhoto(p, laid)).map((at) => [at.u, at.v]);
  const pieces = [];
  let piece = [];
  let seam = false;
  for (let i = 0; i < shown.length; i += 1) {
    if (piece.length && Math.abs(shown[i][0] - piece.at(-1)[0]) > 0.5) {
      pieces.push(piece);
      piece = [];
      seam = true;
    }
    piece.push(shown[i]);
  }
  if (ring && !seam) return [{ points: piece, closed: true }];
  if (ring && seam && Math.abs(shown[0][0] - piece.at(-1)[0]) <= 0.5) piece.push(shown[0]);
  pieces.push(piece);
  return pieces.filter((one) => one.length >= 2).map((one) => ({ points: one, closed: false }));
}

// -- a trace on the photo laid on the ground ---------------------------------------------------------

/** Cuts a line of the photo to where `keep` is at least 0, which is straight on the photo: its pieces. */
function cutLine(points, keep) {
  const pieces = [];
  let piece = [];
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i];
    const ka = keep(a);
    if (ka >= 0) piece.push(a);
    const b = points[i + 1];
    if (!b) break;
    const kb = keep(b);
    if (ka >= 0 !== kb >= 0) {
      const t = ka / (ka - kb);
      piece.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]);
      if (ka >= 0) {
        pieces.push(piece);
        piece = [];
      }
    }
  }
  if (piece.length) pieces.push(piece);
  return pieces;
}

/** Cuts a ring of the photo the same way (Sutherland–Hodgman): what is left of it, or nothing. */
function cutRing(points, keep) {
  const kept = [];
  for (let i = 0; i < points.length; i += 1) {
    const a = points[i];
    const b = points[(i + 1) % points.length];
    const ka = keep(a);
    const kb = keep(b);
    if (ka >= 0) kept.push(a);
    if (ka >= 0 !== kb >= 0) {
      const t = ka / (ka - kb);
      kept.push([a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1])]);
    }
  }
  return kept;
}

/**
 * A trace on the photo (`[[u, v], ...]`) laid on the ground, through the middle of the lens range: cut to
 * where it stands below the horizon by more than its give (exact on the photo, where the horizon is a
 * straight line), then each point read as `toGround` reads one, a distance past the plan's reach held to
 * it. A line gives its pieces (`[[[x, y], ...], ...]`, the longest first), a ring (`closed`) one ring or
 * none. Points of the photo only, never more of them than drawn plus the cuts.
 */
export function groundTrace(points, view, { closed = false } = {}) {
  const laid = cleanView(view);
  const { horizon, aspect } = laid;
  const keep = ([u, v]) => v - horizonAt(horizon, u, aspect) - horizon.give;
  const camera = cameraFor(laid, middleFov(laid));
  const lay = ([u, v]) => {
    const seen = sight(camera, u, v, laid.eyeHeight);
    return pointAt(seen.bearing, Math.min(SHAPE_REACH, seen.distance));
  };
  const clean = (points ?? []).filter((p) => Number.isFinite(p?.[0]) && Number.isFinite(p?.[1]));
  if (closed) {
    const ring = cutRing(clean, keep);
    return ring.length >= 3 ? [ring.map(lay)] : [];
  }
  const pieces = cutLine(clean, keep).filter((piece) => piece.length >= 2).map((piece) => piece.map(lay));
  const length = (line) => line.slice(1).reduce((sum, p, i) => sum + Math.hypot(p[0] - line[i][0], p[1] - line[i][1]), 0);
  return pieces.sort((a, b) => length(b) - length(a));
}

/**
 * How loosely a trace laid on the ground should be held, from what the photo leaves unsure: the distance
 * factor that covers the middle point's `near` to `far` (the median over the trace's ground points, so a
 * few points by the horizon do not loosen the whole shape) and the angle that covers the lens's spread of
 * bearings plus a degree for the hand. Null when no point of it stands on the ground.
 */
export function groundGive(points, view) {
  const laid = cleanView(view);
  const read = (points ?? []).map(([u, v]) => toGround({ u, v }, laid)).filter((at) => at.at === 'ground');
  if (!read.length) return null;
  const factors = read.map((at) => Math.max(at.far / at.distance, at.distance / at.near));
  return { distance: median(factors), angle: Math.max(...read.map((at) => at.slack)) + CLICK_SLACK };
}

// -- the horizon -------------------------------------------------------------------------------------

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

/**
 * The horizon from what the analyst drew: a road's two `edges` give its row, a drawn `line` its roll (and
 * its row when there are no edges). When the edges say nothing the line stands, with the edges' note.
 * Neither: `{ horizon: null, note: null }`, and the ground is read from a level camera (`cleanView`).
 */
export function horizonFrom({ line = null, edges = null } = {}, aspect = 16 / 9) {
  const drawn = line?.length >= 2 ? horizonFromLine(line[0], line.at(-1), aspect) : null;
  if (edges?.length >= 2) {
    const met = horizonFromEdges(edges[0], edges[1], aspect, { roll: drawn?.horizon?.roll ?? 0 });
    if (met.horizon || !drawn?.horizon) return met;
    return { ...drawn, note: met.note, vanishing: met.vanishing };
  }
  return drawn ?? { horizon: null, note: null };
}
