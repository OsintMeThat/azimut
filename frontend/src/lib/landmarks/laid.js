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
 * A clue drawn rather than clicked (`how` "photo" or "plan") is a shape in that
 * frame, a line, an outline or a point, anywhere round the eye, behind included:
 * it stands where it is drawn, with no ray and no wedge.
 *
 * The ghost is the same sketch laid at a place the search found, at its heading,
 * each clue in the colour of what the map says of it there: found, against, or
 * unknown (dashed), so the analyst reads it over the imagery.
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
  vehicle: '#9d8cff',
  empty: '#c9ced6',
};

/** Distance bands, metres from the eye, as the analyst picks them (grid.py `BANDS`). */
export const BANDS = { near: [0, 300], mid: [300, 2000], far: [2000, 8000], any: [30, 15000] };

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

/** Whether a clue was drawn (on the photo or on the plan) rather than clicked: it stands where it is drawn. */
export const isDrawn = (clue) => clue?.how === 'photo' || clue?.how === 'plan';

/** How loosely a plan found is looked at closer: it was laid as the map has it, so it is held close. */
const FOUND_GIVE = Object.freeze({ distance: 1.15, angle: 4, metres: 10 });

/**
 * The clues of a plan drawn from memory as a place the search found lays them: how the drawing was off
 * there (`drawn`, the engine's `{ factor, slope }`, natural logs of the distances' factor at 50 m and its
 * change with distance) taken back. A house keeps its size and moves; the clues as they are without one.
 */
export function laidAs(clues, drawn) {
  if (!Number.isFinite(drawn?.factor)) return clues;
  const stretch = ([x, y]) => {
    const k = Math.exp(drawn.factor + (Number(drawn.slope) || 0) * Math.log(Math.max(0.5, Math.hypot(x, y)) / 50));
    return [x * k, y * k];
  };
  return (clues ?? []).map((clue) => {
    const points = clue?.shape?.points;
    if (!isDrawn(clue) || !points?.length) return clue;
    let moved = points.map(stretch);
    if (clue.kind === 'buildings' && points.length > 2) {
      const middle = points.reduce(([sx, sy], [x, y]) => [sx + x / points.length, sy + y / points.length], [0, 0]);
      const [mx, my] = stretch(middle);
      moved = points.map(([x, y]) => [x - middle[0] + mx, y - middle[1] + my]);
    }
    return { ...clue, shape: { ...clue.shape, points: moved }, give: FOUND_GIVE };
  });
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

/** The fewest points each kind of shape holds. */
const LEAST = { polygon: 3, line: 2, point: 1 };

/** A clue's shape, in the eye's frame, laid on the ground: `{ kind, points }` in lat/lon, or null. A point keeps its first. */
export function shapeOnGround(shape, eye, heading) {
  const points = (shape?.points ?? []).filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
  const least = LEAST[shape?.kind];
  if (!least || points.length < least) return null;
  const kept = shape.kind === 'point' ? points.slice(0, 1) : points;
  return { kind: shape.kind, points: kept.map((p) => fromLocal(eye, toWorld(p, heading))) };
}

/** Where a shape on the ground is named: a line half way along it, an outline at its middle, a point on it. */
export function shapeMiddle(shape) {
  const points = shape?.points ?? [];
  if (!points.length) return null;
  if (shape.kind === 'polygon') {
    return { lat: points.reduce((sum, p) => sum + p.lat, 0) / points.length, lon: points.reduce((sum, p) => sum + p.lon, 0) / points.length };
  }
  if (shape.kind !== 'line' || points.length < 2) return points[0];
  const legs = points.slice(1).map((p, i) => metresTo(points[i], p));
  let left = legs.reduce((sum, leg) => sum + leg, 0) / 2;
  for (const [i, leg] of legs.entries()) {
    if (left <= leg && leg > 0) return along(points[i], azimuthTo(points[i], points[i + 1]), left);
    left -= leg;
  }
  return points.at(-1);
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
    if (isDrawn(clue)) return layDrawn(clue, eye, facing);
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

/**
 * A drawn clue laid from `eye`: its shape where it is drawn (a point as `dot`), no wedge and no ray, its
 * name past the point of it farthest from the eye. Fields as `layClues`.
 */
function layDrawn(clue, eye, facing) {
  const shape = shapeOnGround(clue.shape, eye, facing);
  const points = shape?.points ?? [];
  const far = points.reduce((most, p) => (metresTo(eye, p) > metresTo(eye, most) ? p : most), points[0] ?? eye);
  const reach = metresTo(eye, far);
  const azimuth = reach > 0 ? azimuthTo(eye, far) : wrap(facing);
  return {
    id: clue.id,
    kind: clue.kind,
    colour: kindColour(clue.kind),
    none: clue.seen === false,
    sure: Boolean(clue.sure),
    side: null,
    azimuth,
    wedge: null,
    ray: null,
    dot: shape?.kind === 'point' ? points[0] : null,
    shape: shape && shape.kind !== 'point' ? shape : null,
    label: along(eye, azimuth, reach + 30),
  };
}

/** How far the plan reaches from its eye, metres: the farthest any clue is said to stand. */
export function planReach(clues) {
  const ends = (clues ?? []).filter(Boolean).map((clue) => {
    const shape = (clue.shape?.points ?? []).reduce((most, p) => Math.max(most, Math.hypot(p[0] ?? 0, p[1] ?? 0)), 0);
    // a drawn clue reaches as far as it is drawn, its band said nothing
    if (isDrawn(clue) && shape > 0) return shape;
    const [, far] = reachOf(clue);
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
  return { ...laid, lat: at.lat, lon: at.lon, heading: wrap(Number(laid?.heading) || 0) };
}

/** A plan turned to a heading, its point kept, rounded to a tenth of a degree. */
export function turnedTo(laid, heading) {
  return { ...laid, heading: Math.round(wrap(heading) * 10) / 10 };
}

// -- the ghost -----------------------------------------------------------------------

/** What a clue can be at a place, and how the ghost draws each: found, against, unknown, checked, or plain (not said). */
export const STATE_COLOURS = {
  found: '#74e08f',
  checked: '#74e08f',
  against: '#ff6f61',
  unknown: '#dfe6ee',
  plain: '#e8eef7',
};

/** The mark a state is named with on the map and in the lists. */
export const STATE_MARKS = { found: '✓', checked: '✓', against: '✗', unknown: '?', plain: '' };

/** What casts the ghost's lines off the imagery under them. */
const GHOST_CASING = '#0b0d10';

/** How a state's lines and fills are drawn: semi-transparent, an unknown one dashed and fainter. */
function ghostLook(state) {
  const colour = STATE_COLOURS[state] ?? STATE_COLOURS.plain;
  if (state === 'unknown') return { colour, width: 1.75, opacity: 0.8, fill: 0.06, casing: 0.3, dash: [5, 4] };
  if (state === 'plain') return { colour, width: 1.75, opacity: 0.7, fill: 0.08, casing: 0.3, dash: null };
  return { colour, width: 2.5, opacity: 0.9, fill: 0.16, casing: 0.4, dash: null };
}

/**
 * The sketch laid at `place` (`{ lat, lon, heading }`) as surface shapes, each clue in the colour of its
 * state there (`states`, a map or an object of id to state; a clue not in it is plain): `{ shapes, tags }`,
 * `tags` the places to name each clue, `{ id, at, state }`. `found` holds, by id, where the map has a clue
 * found there (`{ lat, lon }`): a clicked clue found is drawn as a ray to it, any clue found gets a small
 * ring there. A clicked clue not found is its band along its bearing, one off the frame its side's wedge;
 * a drawn one is its shape where it is drawn.
 */
export function ghostShapes(clues, place, states = {}, found = {}) {
  const heading = place?.heading === null || place?.heading === undefined ? Number.NaN : Number(place.heading);
  if (!place || !Number.isFinite(heading) || !Number.isFinite(place.lat) || !Number.isFinite(place.lon)) return { shapes: [], tags: [] };
  const eye = { lat: place.lat, lon: place.lon };
  const read = (table, id) => (table instanceof Map ? table.get(id) : table?.[id]);
  const shapes = [];
  const tags = [];
  for (const clue of (clues ?? []).filter(Boolean)) {
    const state = read(states, clue.id) ?? 'plain';
    const look = ghostLook(state);
    const at = read(found, clue.id) ?? null;
    const line = (id, points, extra = {}) => {
      shapes.push({ id: `g-case-${id}`, kind: extra.closed ? 'polygon' : 'line', points, style: { stroke: GHOST_CASING, strokeWidth: look.width + 2, strokeOpacity: look.casing }, interactive: false });
      shapes.push({
        id: `g-${id}`,
        kind: extra.closed ? 'polygon' : 'line',
        points,
        style: {
          stroke: look.colour,
          strokeWidth: extra.width ?? look.width,
          strokeOpacity: look.opacity,
          ...(look.dash || extra.dash ? { dash: look.dash ?? extra.dash } : {}),
          ...(extra.closed ? { fill: look.colour, fillOpacity: extra.fill ?? look.fill } : {}),
        },
        interactive: false,
      });
    };
    let tag = null;
    if (isDrawn(clue)) {
      const shape = shapeOnGround(clue.shape, eye, heading);
      if (!shape) continue;
      if (shape.kind === 'point') {
        shapes.push({
          id: `g-${clue.id}`,
          kind: 'dot',
          at: shape.points[0],
          style: { stroke: GHOST_CASING, strokeWidth: 1.5, strokeOpacity: 0.8, fill: look.colour, fillOpacity: look.opacity, radius: 5 },
          interactive: false,
        });
      } else line(clue.id, shape.points, { closed: shape.kind === 'polygon' });
      tag = shapeMiddle(shape);
    } else {
      const [near, far] = reachOf(clue);
      const [start, end] = spanOf(clue);
      if (clue.side && SIDES[clue.side]) {
        line(clue.id, sector(eye, heading + start, heading + end, near, far), { closed: true, fill: look.fill / 2, width: 1.25 });
        tag = along(eye, heading + (start + end) / 2, (near + far) / 2);
      } else {
        const azimuth = heading + (Number.isFinite(clue.bearing) ? clue.bearing : 0);
        if (at) line(clue.id, [eye, at]);
        else line(clue.id, [along(eye, azimuth, Math.max(near, 20)), along(eye, azimuth, far)]);
        tag = at ?? along(eye, azimuth, (Math.max(near, 20) + far) / 2);
      }
      const outline = shapeOnGround(clue.shape, eye, heading);
      if (outline && outline.kind !== 'point') line(`${clue.id}-shape`, outline.points, { closed: outline.kind === 'polygon' });
    }
    if (at) {
      shapes.push({ id: `g-at-${clue.id}`, kind: 'dot', at, style: { stroke: look.colour, strokeWidth: 2, strokeOpacity: 0.95, fill: GHOST_CASING, fillOpacity: 0.55, radius: 4 }, interactive: false });
    }
    if (tag) tags.push({ id: clue.id, at: tag, state });
  }
  return { shapes, tags };
}
