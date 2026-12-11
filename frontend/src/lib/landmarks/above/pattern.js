/**
 * A pattern traced on a frame seen from above: its scale, the request the
 * engine reads (POST /api/landmarks/above), and a found pose laid back on the
 * map. The scale rules are engine/landmarks/above.py's `scale_range`, held to
 * it by shared cases (pattern.cases.json).
 */
import { fromLocal } from '../../horizon/find.js';
import { camera, rectify, trace } from './rectify.js';
import { namedOf } from '../named.js';
import { saidFor } from './junctions.js';

/** What a house measures across (the square root of its area), a road's width unless said, and a car's or a pickup's length. */
export const HOUSE_ACROSS_M = [7, 16];
/** What any building measures across, from a hut to a barn: it narrows a height said with no lens. */
export const BUILDING_ACROSS_M = [6, 40];
export const ROAD_WIDTH_M = [4, 9];
export const VEHICLE_LONG_M = [4, 6];
/** The widest scale range searched (max over min), and the metres per pixel any range stays within. */
export const SCALE_RATIO_MAX = 4;
export const SCALE_MPP = [0.005, 50];
/**
 * The lenses searched when the height is said and the lens is not (a zoom near its narrowest to a wide
 * lens), the widest scale range they are searched over, the most zoomed let go first, and how much wider
 * than the buildings and vehicles traced it may stay when they narrow it.
 */
export const HFOV_UNSAID = [5, 85];
export const LENS_RATIO_MAX = 16;
export const FINE_SCALE_SLACK = 1.1;
/** A single width said on the ground is held this much either way (api/landmarks_above.py). */
export const WIDTH_GIVE = 1.25;
/**
 * Kinds traced only as lines, and only as outlines; water is either. A vehicle is an outline traced for its
 * size alone: never looked for on the map. An empty outline (`EMPTY`) is where the frame shows no building, no
 * road, or neither (its `none`): never a thing to find, it only rules places out (engine/landmarks/above.py).
 */
export const LINE_ONLY = ['road', 'rail'];
export const AREA_ONLY = ['buildings', 'field', 'trees', 'vehicle', 'empty'];
export const SCALE_ONLY = ['vehicle'];
export const EMPTY = 'empty';
/** Kinds never looked for on the map as things, so named by nothing more than their kind: a vehicle, an empty outline. */
export const UNSOUGHT = [...SCALE_ONLY, EMPTY];
const NONE_IDS = ['buildings', 'roads', 'both'];
/** What an empty outline rules out, as kept: no building when unsaid. */
export const cleanNone = (none) => (NONE_IDS.includes(none) ? none : 'buildings');

const RAD = Math.PI / 180;

function areaOf(ring) {
  let sum = 0;
  for (let i = 0; i < ring.length; i += 1) {
    const [x0, y0] = ring[i];
    const [x1, y1] = ring[(i + 1) % ring.length];
    sum += x0 * y1 - x1 * y0;
  }
  return Math.abs(sum) / 2;
}

function median(values) {
  const sorted = [...values].sort((a, b) => a - b);
  const mid = Math.floor(sorted.length / 2);
  return sorted.length % 2 ? sorted[mid] : (sorted[mid - 1] + sorted[mid]) / 2;
}

/** A traced line's width in ρ across its middle segment, null when it has none. */
export function widthRho(cam, element) {
  if (!(element.width > 0)) return null;
  const pts = element.shape.points;
  const i = Math.floor((pts.length - 1) / 2);
  const [p, q] = [pts[i], pts[i + 1]];
  const dx = (q[0] - p[0]) * cam.width;
  const dy = (q[1] - p[1]) * cam.height;
  const length = Math.hypot(dx, dy);
  if (length <= 0) return null;
  const half = [(-dy / length) * element.width * (cam.width / 2), (dx / length) * element.width * (cam.width / 2)];
  const mid = [((p[0] + q[0]) / 2) * cam.width, ((p[1] + q[1]) / 2) * cam.height];
  const a = rectify(cam, [(mid[0] - half[0]) / cam.width, (mid[1] - half[1]) / cam.height]);
  const b = rectify(cam, [(mid[0] + half[0]) / cam.width, (mid[1] + half[1]) / cam.height]);
  if (!a || !b) return null;
  return Math.hypot(b[0] - a[0], b[1] - a[1]);
}

/** A width as the engine reads it: a range, one number held WIDTH_GIVE either way. */
export function widthRange(widthM) {
  if (widthM == null) return null;
  return typeof widthM === 'number' ? [widthM / WIDTH_GIVE, widthM * WIDTH_GIVE] : widthM;
}

function held(low, high, says, most = SCALE_RATIO_MAX) {
  let lo = Math.max(low, SCALE_MPP[0]);
  let hi = Math.min(high, SCALE_MPP[1]);
  if (hi < lo) [lo, hi] = [hi, lo];
  if (hi / lo > most * (1 + 1e-9)) {
    const middle = Math.sqrt(lo * hi);
    lo = middle / Math.sqrt(most);
    hi = middle * Math.sqrt(most);
    says.push(`The scale range was narrowed to ${most} times about its middle.`);
  }
  return [lo, hi];
}

/** How long an outline is along its long axis, in ρ: its corners' spread along their principal axis (the engine's `_length_rho`). */
export function lengthRho(ring) {
  const mx = ring.reduce((sum, [x]) => sum + x, 0) / ring.length;
  const my = ring.reduce((sum, [, y]) => sum + y, 0) / ring.length;
  let sxx = 0;
  let syy = 0;
  let sxy = 0;
  for (const [x, y] of ring) {
    sxx += (x - mx) * (x - mx);
    syy += (y - my) * (y - my);
    sxy += (x - mx) * (y - my);
  }
  const angle = 0.5 * Math.atan2(2 * sxy, sxx - syy);
  const along = ring.map(([x, y]) => (x - mx) * Math.cos(angle) + (y - my) * Math.sin(angle));
  return Math.max(...along) - Math.min(...along);
}

/**
 * What the sizes traced say of the scale (houses, lines' widths, vehicles), `{ low, high, says, from }`, null
 * when nothing traced has a size; `loose`, what holds in every land: the buildings as any building and the
 * vehicles, never a road's width (the engine's `_sizes`).
 */
function sizes(pattern, cam, laid, loose = false) {
  const says = [];
  const ranges = [];
  const houses = laid.elements
    .filter((e) => e.kind === 'buildings' && e.shape === 'polygon')
    .map((e) => Math.sqrt(areaOf(e.pieces[0])))
    .filter((across) => across > 0);
  if (houses.length) {
    const across = median(houses);
    const [lowM, highM] = loose ? BUILDING_ACROSS_M : HOUSE_ACROSS_M;
    ranges.push([lowM / across, highM / across]);
    says.push(`Scale from the ${loose ? 'buildings' : 'houses'}: ${lowM} to ${highM} m across.`);
  }
  const kept = new Set(laid.elements.map((e) => e.id));
  const roads = [];
  for (const element of pattern.elements ?? []) {
    if (loose || element.shape.kind !== 'line' || !kept.has(element.id)) continue;
    const width = widthRho(cam, element);
    if (width == null) continue;
    const [wLow, wHigh] = widthRange(element.width_m) ?? ROAD_WIDTH_M;
    roads.push([wLow / width, wHigh / width]);
  }
  if (roads.length) {
    ranges.push([median(roads.map((r) => r[0])), median(roads.map((r) => r[1]))]);
    says.push("Scale from the lines' widths.");
  }
  const vehicles = laid.elements
    .filter((e) => SCALE_ONLY.includes(e.kind) && e.shape === 'polygon')
    .map((e) => lengthRho(e.pieces[0]))
    .filter((length) => length > 0);
  if (vehicles.length) {
    const length = median(vehicles);
    ranges.push([VEHICLE_LONG_M[0] / length, VEHICLE_LONG_M[1] / length]);
    says.push(`Scale from the vehicles: ${VEHICLE_LONG_M[0]} to ${VEHICLE_LONG_M[1]} m long.`);
  }
  if (!ranges.length) return null;
  let low = Math.max(...ranges.map((r) => r[0]));
  let high = Math.min(...ranges.map((r) => r[1]));
  if (low > high) {
    low = Math.min(...ranges.map((r) => r[0]));
    high = Math.max(...ranges.map((r) => r[1]));
    says.push('The sizes traced disagree on the scale: all of them are searched.');
  }
  const from = [...(houses.length ? ['houses'] : []), ...(roads.length ? ['widths'] : []), ...(vehicles.length ? ['vehicles'] : [])];
  return { low, high, says, from };
}

/**
 * The metres per pixel (at the frame's centre) the engine will search,
 * `{ low, high, source, from, says }`, source "typed", "height" or "sizes",
 * `from` what gave it ("typed", "height", "houses", "widths", "vehicles"). Throws an
 * Error when nothing says a scale, as the engine refuses it.
 */
export function scaleRange(pattern, cam = camera(pattern), laid = trace(pattern, cam)) {
  const says = [];
  if (pattern.scale) {
    const [low, high] = held(pattern.scale.metres_per_px_min, pattern.scale.metres_per_px_max, says);
    return { low, high, source: 'typed', from: ['typed'], says };
  }
  if (pattern.height_m) {
    const [hLow, hHigh] = pattern.height_m;
    const c = Math.cos(cam.tilt);
    if (cam.lensSaid) {
      const [low, high] = held(hLow / (cam.f * c), hHigh / (cam.f * c), says);
      return { low, high, source: 'height', from: ['height'], says };
    }
    const [narrow, wide] = HFOV_UNSAID.map((fov) => cam.width / 2 / Math.tan((fov * RAD) / 2));
    let low = hLow / (narrow * c);
    let high = hHigh / (wide * c);
    says.push(`No lens was said: any from ${HFOV_UNSAID[0]}° (zoomed) to ${HFOV_UNSAID[1]}° wide is searched.`);
    const from = ['height'];
    const sized = sizes(pattern, cam, laid, true);
    if (sized) {
      const sLow = sized.low / FINE_SCALE_SLACK;
      const sHigh = sized.high * FINE_SCALE_SLACK;
      if (Math.max(low, sLow) <= Math.min(high, sHigh)) {
        low = Math.max(low, sLow);
        high = Math.min(high, sHigh);
        says.push('The buildings and vehicles traced narrow it.');
        from.push(...sized.from);
      }
    }
    if (high / low > LENS_RATIO_MAX) {
      low = high / LENS_RATIO_MAX;
      says.push('The most zoomed lenses are left out: say the lens, or trace a vehicle, to search them.');
    }
    [low, high] = held(low, high, says, LENS_RATIO_MAX);
    return { low, high, source: 'height', from, says };
  }
  const sized = sizes(pattern, cam, laid);
  if (!sized) {
    throw new Error(
      "The search needs a scale: say the camera's height or metres per pixel, or trace a house, a vehicle or a road's width.",
    );
  }
  const [low, high] = held(sized.low, sized.high, sized.says);
  return { low, high, source: 'sizes', from: sized.from, says: sized.says };
}

/** The kind a stroke is traced as: a road or rail a line, buildings, fields and trees an outline. */
export function shapeFor(kind, closed) {
  if (LINE_ONLY.includes(kind)) return 'line';
  if (AREA_ONLY.includes(kind)) return 'polygon';
  return closed ? 'polygon' : 'line';
}

/**
 * The pattern as the route reads it: only what the engine uses, numbers kept
 * as said. `pattern`: { view, frame: {width, height}, tilt_deg?, horizon?,
 * lens?, elements, scale?, height_m?, turn? }; an element's tag, filter or
 * query and its `mapped` ride when said, and `complete` when everything in
 * the frame is traced.
 */
export function toRequest(pattern) {
  const out = {
    view: pattern.view ?? 'nadir',
    frame: { width: Math.round(pattern.frame.width), height: Math.round(pattern.frame.height) },
    elements: (pattern.elements ?? []).map((e) => {
      const element = { id: e.id, kind: e.kind, shape: { kind: e.shape.kind, points: e.shape.points }, ...namedOf(e) };
      if (e.shape.kind === 'line' && e.width > 0) element.width = e.width;
      if (e.shape.kind === 'line' && e.width_m != null) element.width_m = e.width_m;
      if (e.mapped === 'maybe') element.mapped = 'maybe';
      if (e.kind === EMPTY) element.none = cleanNone(e.none);
      return element;
    }),
  };
  if (out.view === 'oblique') {
    if (pattern.horizon) out.horizon = { v: pattern.horizon.v, roll: pattern.horizon.roll ?? 0 };
    else if (pattern.tilt_deg != null) out.tilt_deg = pattern.tilt_deg;
  }
  // everything in the frame traced: said only when it is
  if (pattern.complete === true) out.complete = true;
  // the analyst's word on junctions, about lines still traced
  const words = saidFor(pattern.junctions, out.elements);
  if (words.length) out.junctions = words;
  for (const key of ['lens', 'scale', 'height_m', 'turn']) {
    if (pattern[key] != null) out[key] = pattern[key];
  }
  return out;
}

/**
 * A frame point [u, v] laid on the map at a found spot: `{ lat, lon }`. The
 * spot's `ground` matrix takes the frame's shares to metres east and north of
 * the spot (the pattern's centre); null for a point past the horizon's cut.
 */
export function layAt(spot, [u, v]) {
  const g = spot.ground;
  const w = g[2][0] * u + g[2][1] * v + g[2][2];
  if (!(w > 0)) return null;
  const x = (g[0][0] * u + g[0][1] * v + g[0][2]) / w;
  const y = (g[1][0] * u + g[1][1] * v + g[1][2]) / w;
  return fromLocal({ lat: spot.lat, lon: spot.lon }, { x, y });
}

/**
 * How to draw laid-flat pieces in a box for the live preview: `{ scale, x0, y0 }`
 * with screen = (x0 + x × scale, y0 - y × scale), the pieces centred and fitted
 * with `margin` pixels to spare (ρ's y runs up, the screen's down).
 */
export function fitPreview(laid, box, margin = 12) {
  const points = laid.elements.flatMap((e) => e.pieces.flat());
  if (!points.length) return { scale: 1, x0: box.width / 2, y0: box.height / 2 };
  const xs = points.map((p) => p[0]);
  const ys = points.map((p) => p[1]);
  const [minX, maxX, minY, maxY] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const scale = Math.min(
    (box.width - 2 * margin) / Math.max(maxX - minX, 1e-9),
    (box.height - 2 * margin) / Math.max(maxY - minY, 1e-9),
  );
  return {
    scale,
    x0: box.width / 2 - ((minX + maxX) / 2) * scale,
    y0: box.height / 2 + ((minY + maxY) / 2) * scale,
  };
}
