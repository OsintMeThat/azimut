/**
 * The map's own roads under a frame laid at a spot and a little round it, drawn when the analyst picks the
 * spot so the trace and the map's roads can be judged at a glance (their shapes, curves, junctions):
 * OpenStreetMap's solid, those seen from space (`properties.seen`) dashed as `seen.js` draws them. Read
 * from the loaded area's roads (`GET /api/landmarks/features/{prepared}?kind=road`), cut to the frame's
 * footprint grown by a margin.
 */
import { kindColour } from '../laid.js';
import { seenStroke } from '../seen.js';

/** How much the footprint is grown about its middle, a share of its size: the roads just past the frame show. */
export const MARGIN = 0.3;

/** A `[lat, lon]` pair or `{ lat, lon }` as `{ lat, lon }`, or null. */
const pointOf = (p) => {
  const [lat, lon] = Array.isArray(p) ? p : [p?.lat, p?.lon];
  return Number.isFinite(lat) && Number.isFinite(lon) ? { lat, lon } : null;
};

/** The footprint's corners grown about their middle by `margin`: `{ lat, lon }` corners, or [] for none. */
export function grownFootprint(corners, margin = MARGIN) {
  const points = (corners ?? []).map(pointOf).filter(Boolean);
  if (points.length < 3) return [];
  const lat = points.reduce((sum, p) => sum + p.lat, 0) / points.length;
  const lon = points.reduce((sum, p) => sum + p.lon, 0) / points.length;
  return points.map((p) => ({ lat: lat + (p.lat - lat) * (1 + margin), lon: lon + (p.lon - lon) * (1 + margin) }));
}

/** Whether a point stands inside a ring of `{ lat, lon }` corners (even-odd). */
export function insideFootprint({ lat, lon }, ring) {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i, i += 1) {
    const [a, b] = [ring[i], ring[j]];
    if (a.lat > lat !== b.lat > lat && lon < ((b.lon - a.lon) * (lat - a.lat)) / (b.lat - a.lat) + a.lon) inside = !inside;
  }
  return inside;
}

/** Whether two segments cross, `{ lat, lon }` ends. */
function crossing(a, b, c, d) {
  const side = (p, q, r) => (q.lon - p.lon) * (r.lat - p.lat) - (q.lat - p.lat) * (r.lon - p.lon);
  const [d1, d2, d3, d4] = [side(c, d, a), side(c, d, b), side(a, b, c), side(a, b, d)];
  return d1 * d2 < 0 && d3 * d4 < 0;
}

/** Whether a segment crosses the ring's edge: a long side of a country road passing through with no corner inside. */
const throughRing = (a, b, ring) => ring.some((corner, i) => crossing(a, b, corner, ring[(i + 1) % ring.length]));

/**
 * A GeoJSON line's runs of `{ lat, lon }`, each the stretch with a side inside the ring or crossing it,
 * reaching just past it.
 */
function runsInside(coordinates, ring) {
  const points = coordinates.filter((c) => Array.isArray(c) && Number.isFinite(c[0]) && Number.isFinite(c[1])).map(([lon, lat]) => ({ lat, lon }));
  const inside = points.map((p) => insideFootprint(p, ring));
  const runs = [];
  let run = [];
  for (let i = 1; i < points.length; i += 1) {
    if (inside[i - 1] || inside[i] || throughRing(points[i - 1], points[i], ring)) {
      if (!run.length) run.push(points[i - 1]);
      run.push(points[i]);
    } else if (run.length) {
      runs.push(run);
      run = [];
    }
  }
  if (run.length >= 2) runs.push(run);
  return runs;
}

/** A feature's lines, a MultiLineString's each. */
const linesOf = (geometry) => (geometry?.type === 'LineString' ? [geometry.coordinates] : geometry?.type === 'MultiLineString' ? geometry.coordinates : []);

/**
 * The roads under the footprint (its corners, `[lat, lon]` pairs as a spot's `frame`) as surface shapes:
 * the map's solid in the road's colour, those seen from space dashed. Empty with no footprint.
 */
export function roadsUnder(corners, roads = [], margin = MARGIN) {
  const ring = grownFootprint(corners, margin);
  if (!ring.length) return [];
  const out = [];
  for (const [index, feature] of (roads ?? []).entries()) {
    const style = feature?.properties?.seen ? seenStroke(feature.properties.origin) : { stroke: kindColour('road'), strokeWidth: 1.4, strokeOpacity: 0.8 };
    for (const [part, line] of linesOf(feature?.geometry).entries()) {
      for (const [k, run] of runsInside(line ?? [], ring).entries()) out.push({ id: `near-road-${index}-${part}-${k}`, kind: 'line', points: run, style, interactive: false });
    }
  }
  return out;
}
