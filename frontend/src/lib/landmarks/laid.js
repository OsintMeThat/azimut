/**
 * The clues of a Landmarks search laid on the ground from one point, at one heading.
 *
 * The analyst lays the plan by hand over the imagery, or presses a spot the search
 * found: either way each clue is drawn where it would stand if the photo were
 * taken there, facing that way. Angles as the engine reads them
 * (engine/landmarks/grid.py): the heading is the compass direction of the photo's
 * centre line, a clue's bearing is relative to it and positive to the right, so
 * the thing lies at compass azimuth heading + bearing. A shape drawn under the
 * photo is in the eye's frame: metres, the eye at (0, 0), +y ahead, +x right.
 *
 * Everything here is flat about the eye, as the engine's grid is: over the few
 * kilometres a clue reaches, metres off at most.
 */
import { fromLocal, local } from '../horizon/find.js';

/** The eight kinds of thing a clue can be, as the engine names them. */
export const KINDS = ['road', 'rail', 'water', 'buildings', 'trees', 'field', 'worship', 'tower'];

/**
 * Each kind's colour on the map and in the lists: light enough to read over any
 * imagery, and clear of the heat's ramp where a kind could be mistaken for a level.
 */
export const KIND_COLOURS = {
  road: '#f4f1ea',
  rail: '#a9b4c8',
  water: '#4dd6ff',
  buildings: '#ff9e7a',
  trees: '#7bd88f',
  field: '#e3c770',
  worship: '#ff7ad9',
  tower: '#ffb547',
};

/** Distance bands, metres from the eye, as the analyst picks them (grid.py `BANDS`). */
export const BANDS = { near: [0, 300], mid: [300, 2000], far: [2000, 8000] };

/** The wedge a thing off the frame stands in, relative to the centre line (grid.py `SIDES`). */
export const SIDES = { left: [-135, -45], right: [45, 135], behind: [135, 225] };

/** A said distance is drawn this much either way along its ray, a short tick. */
const MEASURED_TICK = 0.08;
/** The narrowest a clue's wedge is drawn either side, degrees, so a sure click still shows. */
const WEDGE_MIN = 1;
/** Degrees between two points of an arc. */
const ARC_STEP = 2;

const wrap = (degrees) => ((degrees % 360) + 360) % 360;

/** The colour a kind is drawn in. */
export function kindColour(kind) {
  return KIND_COLOURS[kind] ?? '#e8eef7';
}

/** Points in the eye's frame (+y ahead, +x right) turned to `heading`: metres east and north (grid.py `to_world`). */
export function toWorld([x, y], heading) {
  const h = (heading * Math.PI) / 180;
  const c = Math.cos(h);
  const s = Math.sin(h);
  return { x: x * c + y * s, y: -x * s + y * c };
}

/** The point `metres` from `from` toward compass `azimuth`, laid flat about `from`. */
export function along(from, azimuth, metres) {
  const a = (azimuth * Math.PI) / 180;
  return fromLocal(from, { x: metres * Math.sin(a), y: metres * Math.cos(a) });
}

/** The compass direction from `from` to `to`, degrees 0 to 360. */
export function azimuthTo(from, to) {
  const { x, y } = local(from, to);
  return wrap((Math.atan2(x, y) * 180) / Math.PI);
}

/** Metres from `from` to `to`, flat. */
export function metresTo(from, to) {
  const { x, y } = local(from, to);
  return Math.hypot(x, y);
}

/** The distances a clue stands at as said, `[near, far]` metres: its measured distance, else its band. */
export function reachOf(clue) {
  const measured = Number(clue?.distance_m);
  if (Number.isFinite(measured) && measured > 0) return [measured * (1 - MEASURED_TICK), measured * (1 + MEASURED_TICK)];
  return BANDS[clue?.band] ?? BANDS.mid;
}

/** The relative bearings a clue may stand at, `[start, end]` clockwise: its side's wedge, else its click with its slack. */
export function spanOf(clue) {
  if (clue?.side && SIDES[clue.side]) return SIDES[clue.side];
  const bearing = Number.isFinite(clue?.bearing) ? clue.bearing : 0;
  const slack = Math.max(WEDGE_MIN, Number.isFinite(clue?.slack) ? clue.slack : 3);
  return [bearing - slack, bearing + slack];
}

/** The ring of a sector from `eye`: between `near` and `far` metres, from compass `start` to `end` clockwise. */
export function sector(eye, start, end, near, far) {
  const sweep = Math.max(0, end - start);
  const steps = Math.max(2, Math.ceil(sweep / ARC_STEP));
  const outer = [];
  const inner = [];
  for (let i = 0; i <= steps; i += 1) {
    const azimuth = start + (sweep * i) / steps;
    outer.push(along(eye, azimuth, far));
    if (near > 0) inner.push(along(eye, azimuth, near));
  }
  return near > 0 ? [...outer, ...inner.reverse()] : [eye, ...outer];
}

/** A clue's shape, drawn under the photo, laid on the ground: `{ kind, points }` in lat/lon, or null. */
export function shapeOnGround(shape, eye, heading) {
  const points = (shape?.points ?? []).filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
  if (!points.length || (shape.kind !== 'polygon' && shape.kind !== 'line')) return null;
  if (shape.kind === 'polygon' && points.length < 3) return null;
  if (shape.kind === 'line' && points.length < 2) return null;
  return { kind: shape.kind, points: points.map((p) => fromLocal(eye, toWorld(p, heading))) };
}

/**
 * Every clue laid from `eye` (`{ lat, lon }`) facing `heading`, in the order given:
 * `{ id, kind, colour, none, sure, side, azimuth, wedge, ray, dot, shape, label }`.
 *
 * - `wedge`: the ground the clue says it stands on, between its band's edges (or a short tick about a
 *   measured distance), as wide as its click's slack, or its side's whole wedge.
 * - `ray`: the line from the eye through the clue, out to the far edge, for a clue clicked on the photo.
 * - `dot`: where a measured distance puts it.
 * - `shape`: its outline or line, turned to the heading.
 * - `label`: where its name goes, past the wedge's far edge.
 * - `none`: said to be none of its kind that way; `sure`: said for sure.
 */
export function layClues(clues, { lat, lon, heading }) {
  const eye = { lat, lon };
  const facing = Number.isFinite(heading) ? heading : 0;
  return (clues ?? []).filter(Boolean).map((clue) => {
    const [near, far] = reachOf(clue);
    const [start, end] = spanOf(clue);
    const side = clue.side && SIDES[clue.side] ? clue.side : null;
    const bearing = side ? (start + end) / 2 : Number.isFinite(clue.bearing) ? clue.bearing : 0;
    const azimuth = wrap(facing + bearing);
    const measured = Number.isFinite(Number(clue.distance_m)) && Number(clue.distance_m) > 0 ? Number(clue.distance_m) : null;
    return {
      id: clue.id,
      kind: clue.kind,
      colour: kindColour(clue.kind),
      none: clue.seen === false,
      sure: Boolean(clue.sure),
      side,
      azimuth,
      wedge: sector(eye, facing + start, facing + end, near, far),
      ray: side ? null : [eye, along(eye, azimuth, far)],
      dot: measured && !side ? along(eye, azimuth, measured) : null,
      shape: shapeOnGround(clue.shape, eye, facing),
      label: along(eye, azimuth, far * 1.06 + 30),
    };
  });
}

/** How far the plan reaches from its eye, metres: the farthest any clue is said to stand. */
export function planReach(clues) {
  const ends = (clues ?? []).filter(Boolean).map((clue) => {
    const [, far] = reachOf(clue);
    const shape = (clue.shape?.points ?? []).reduce((most, p) => Math.max(most, Math.hypot(p[0] ?? 0, p[1] ?? 0)), 0);
    return Math.max(far, shape);
  });
  return ends.length ? Math.max(...ends) : BANDS.mid[1];
}

/** How wide the photo looks either side of its centre line, degrees: as far out as a clue was clicked, a little past it. */
export function viewHalf(clues) {
  const out = (clues ?? [])
    .filter((clue) => clue && !clue.side && Number.isFinite(clue.bearing))
    .map((clue) => Math.abs(clue.bearing) + (Number.isFinite(clue.slack) ? clue.slack : 3));
  return Math.min(60, Math.max(12, ...out, 0) + 4);
}

/** A plan moved to a point, its heading kept. */
export function movedTo(laid, at) {
  return { lat: at.lat, lon: at.lon, heading: wrap(Number(laid?.heading) || 0) };
}

/** A plan turned to a heading, its point kept, rounded to a tenth of a degree. */
export function turnedTo(laid, heading) {
  return { lat: laid.lat, lon: laid.lon, heading: Math.round(wrap(heading) * 10) / 10 };
}
