/**
 * A frame seen from above laid flat on the ground: the front's half of
 * engine/landmarks/above.py, held to it by shared cases (rectify.cases.json).
 *
 * A traced point is (u, v), shares of the frame's width and height, (0, 0) its
 * top left. In pixels about the frame's centre it is (a, b), b down; the roll
 * taken off, (a', b').
 *
 * Straight down the frame is the ground up to a similarity. Oblique, the camera
 * is tilted `tilt` from straight down toward the frame's top, and the ground is
 * laid flat through a pinhole of focal length f (pixels): with (a', b'),
 *   ρ = (a' cos t, -b') × f / (b' sin t + f cos t)
 * x to the right, y toward the frame's top, the frame's centre at 0. One ρ is k
 * metres on the ground (metres per pixel at the frame's centre); the camera then
 * flies k f cos t above it. Rays less than HORIZON_MARGIN_DEG under the horizon
 * are cut: past them a point has no ground (null).
 *
 * The horizon, when the frame shows it, is `{ v, roll }` as the sketch's
 * horizon reads it (lib/landmarks/sketch/ground.js): its height at the frame's
 * middle (a share of the height, above the top when negative) and its roll in
 * degrees, positive when it rises to the right. It gives the roll, and the tilt
 * from how far above the centre it runs (tan t = f / that height). The camera's
 * own `roll` is the horizon's slope on the pixels, y down: the opposite sign.
 */
import { fovFromFocal35 } from '../../horizon/camera.js';

export const TILT_MAX_DEG = 80;
export const HORIZON_MARGIN_DEG = 3;
/** The lens when none is said: a drone's usual wide lens. */
export const DEFAULT_HFOV_DEG = 70;

const RAD = Math.PI / 180;
/** The 35 mm frame's diagonal, which an equivalent focal length is held to. */
const FULL_FRAME_DIAGONAL_MM = Math.hypot(36, 24);

/** The focal length in pixels a lens gives a frame, null when the lens says nothing. */
export function focalPx(lens, width, height) {
  if (!lens) return null;
  if (lens.hfov_deg != null) return width / 2 / Math.tan((lens.hfov_deg * RAD) / 2);
  if (lens.focal35_mm != null) return (Math.hypot(width, height) * lens.focal35_mm) / FULL_FRAME_DIAGONAL_MM;
  return null;
}

/** The horizontal field of view a 35 mm equivalent gives a frame (lib/horizon/camera.js's rule). */
export function hfovOf(lens, width, height) {
  if (!lens) return null;
  if (lens.hfov_deg != null) return lens.hfov_deg;
  return fovFromFocal35(lens.focal35_mm, width / height);
}

/**
 * The camera a pattern says: `{ width, height, f, tilt, roll, lensSaid }`, tilt
 * and roll in radians. Throws an Error in the engine's words on a tilt past the
 * limit, a horizon under the centre, or an oblique frame with neither.
 */
export function camera(pattern) {
  const { width, height } = pattern.frame;
  let f = focalPx(pattern.lens, width, height);
  const lensSaid = f != null;
  if (f == null) f = width / 2 / Math.tan((DEFAULT_HFOV_DEG * RAD) / 2);
  if ((pattern.view ?? 'nadir') === 'nadir') return { width, height, f, tilt: 0, roll: 0, lensSaid };
  let tilt;
  let roll = 0;
  if (pattern.horizon) {
    roll = -(pattern.horizon.roll ?? 0) * RAD;
    const above = -(pattern.horizon.v - 0.5) * height * Math.cos(roll);
    if (above <= 0) throw new Error("the horizon runs under the frame's centre: this is a photo from the ground");
    tilt = Math.atan2(f, above);
  } else if (pattern.tilt_deg != null) {
    tilt = pattern.tilt_deg * RAD;
  } else {
    throw new Error('an oblique frame needs its tilt or its horizon');
  }
  if (tilt / RAD > TILT_MAX_DEG + 1e-9) {
    throw new Error(`the frame tilts more than ${TILT_MAX_DEG}° from straight down: search it from the ground`);
  }
  return { width, height, f, tilt, roll, lensSaid };
}

function multiply(a, b) {
  return a.map((row) => [0, 1, 2].map((j) => row[0] * b[0][j] + row[1] * b[1][j] + row[2] * b[2][j]));
}

function pixels(cam) {
  const c = Math.cos(cam.roll);
  const s = Math.sin(cam.roll);
  const toPx = [[cam.width, 0, -cam.width / 2], [0, cam.height, -cam.height / 2], [0, 0, 1]];
  const unroll = [[c, s, 0], [-s, c, 0], [0, 0, 1]];
  return multiply(unroll, toPx);
}

/** 3×3, rows: frame shares (u, v, 1) to ρ. */
export function homography(cam) {
  const c = Math.cos(cam.tilt);
  const s = Math.sin(cam.tilt);
  const rect = [[cam.f * c, 0, 0], [0, -cam.f, 0], [0, s, cam.f * c]];
  return multiply(rect, pixels(cam));
}

/** The rolled pixel row above which rays are cut. */
export function cutB(cam) {
  return cam.f * Math.tan(cam.tilt - (90 - HORIZON_MARGIN_DEG) * RAD);
}

/** A frame point in rolled pixels about the centre, [a', b']. */
export function rolled(cam, [u, v]) {
  const m = pixels(cam);
  return [m[0][0] * u + m[0][1] * v + m[0][2], m[1][0] * u + m[1][1] * v + m[1][2]];
}

function apply(h, [x, y]) {
  const w = h[2][0] * x + h[2][1] * y + h[2][2];
  return [(h[0][0] * x + h[0][1] * y + h[0][2]) / w, (h[1][0] * x + h[1][1] * y + h[1][2]) / w];
}

/** A frame point [u, v] laid flat, [x, y] in ρ; null past the cut. */
export function rectify(cam, uv) {
  if (rolled(cam, uv)[1] < cutB(cam) - 1e-9) return null;
  return apply(homography(cam), uv);
}

function invert(m) {
  const [[a, b, c], [d, e, f], [g, h, i]] = m;
  const A = e * i - f * h;
  const B = -(d * i - f * g);
  const C = d * h - e * g;
  const det = a * A + b * B + c * C;
  return [
    [A / det, -(b * i - c * h) / det, (b * f - c * e) / det],
    [B / det, (a * i - c * g) / det, -(a * f - c * d) / det],
    [C / det, -(a * h - b * g) / det, (a * e - b * d) / det],
  ];
}

/** A ground point [x, y] in ρ back on the frame, [u, v]; null where no ray of the frame reaches it. */
export function unrectify(cam, [x, y]) {
  if (cam.f + y * Math.sin(cam.tilt) <= 0) return null;
  const uv = apply(invert(homography(cam)), [x, y]);
  if (rolled(cam, uv)[1] < cutB(cam) - 1e-6) return null;
  return uv;
}

/** Metres of height per metre-per-ρ: the camera flies k × this above the ground at scale k. */
export function heightPerRho(cam) {
  return cam.f * Math.cos(cam.tilt);
}

/**
 * The frame's corners on the ground, `{ quad, uv }` (TL, TR, BR, BL): a top
 * corner past the cut moves down its side to it, or along the bottom edge when
 * the whole side is past it.
 */
export function groundQuad(cam) {
  const corners = [[0, 0], [1, 0], [1, 1], [0, 1]];
  const r = corners.map((p) => rolled(cam, p));
  const cut = cutB(cam);
  const uv = corners.map((p) => [...p]);
  for (const [top, bottom, across] of [[0, 3, 2], [1, 2, 3]]) {
    if (r[top][1] >= cut) continue;
    const [start, end] = r[bottom][1] >= cut ? [top, bottom] : [bottom, across];
    const t = Math.min(Math.max((cut - r[start][1]) / Math.max(r[end][1] - r[start][1], 1e-12), 0), 1);
    const point = [
      corners[start][0] + t * (corners[end][0] - corners[start][0]),
      corners[start][1] + t * (corners[end][1] - corners[start][1]),
    ];
    uv[top] = point;
    if (start === bottom) uv[bottom] = [...point];
  }
  const h = homography(cam);
  return { quad: uv.map((p) => apply(h, p)), uv };
}

function clipLine(cam, points) {
  const cut = cutB(cam);
  const keep = points.map((p) => rolled(cam, p)[1] >= cut);
  const pieces = [];
  let current = [];
  for (let i = 0; i < points.length; i += 1) {
    if (i > 0 && keep[i] !== keep[i - 1]) {
      const b0 = rolled(cam, points[i - 1])[1];
      const b1 = rolled(cam, points[i])[1];
      const t = (cut - b0) / (b1 - b0);
      current.push([
        points[i - 1][0] + t * (points[i][0] - points[i - 1][0]),
        points[i - 1][1] + t * (points[i][1] - points[i - 1][1]),
      ]);
      if (!keep[i]) {
        pieces.push(current);
        current = [];
      }
    }
    if (keep[i]) current.push(points[i]);
  }
  if (current.length) pieces.push(current);
  return pieces.filter((p) => p.length >= 2);
}

function clipPolygon(cam, points) {
  const cut = cutB(cam);
  const b = points.map((p) => rolled(cam, p)[1]);
  const out = [];
  for (let i = 0; i < points.length; i += 1) {
    const j = (i + 1) % points.length;
    if (b[i] >= cut) out.push(points[i]);
    if ((b[i] >= cut) !== (b[j] >= cut)) {
      const t = (cut - b[i]) / (b[j] - b[i]);
      out.push([points[i][0] + t * (points[j][0] - points[i][0]), points[i][1] + t * (points[j][1] - points[i][1])]);
    }
  }
  return out.length >= 3 ? out : null;
}

/**
 * Every traced element laid flat, as the engine lays it (above.py `trace`):
 * `{ elements: [{ id, kind, shape, pieces }], dropped }`, each piece a list of
 * [x, y] in ρ. A line past the cut breaks; an outline is cut to it; an element
 * wholly past it is dropped. The live preview draws these.
 */
export function trace(pattern, cam) {
  const elements = [];
  const dropped = [];
  for (const element of pattern.elements ?? []) {
    const points = element.shape.points;
    let parts;
    if (element.shape.kind === 'line') {
      parts = clipLine(cam, points);
    } else {
      const ring = clipPolygon(cam, points);
      parts = ring ? [ring] : [];
    }
    const pieces = parts.map((part) => part.map((p) => apply(homography(cam), p)));
    const finite = pieces.filter((piece) => piece.every(([x, y]) => Number.isFinite(x) && Number.isFinite(y)));
    if (finite.length) elements.push({ id: element.id, kind: element.kind, shape: element.shape.kind, pieces: finite });
    else dropped.push(element.id);
  }
  return { elements, dropped };
}
