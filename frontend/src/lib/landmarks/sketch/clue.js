/**
 * A drawn clue, as the store keeps it and as the API takes it (the Clue JSON V2 of the Landmarks V2 plan).
 *
 * A clue drawn rather than clicked holds its `shape` in the plan's frame (metres, the eye at (0, 0), +y
 * ahead, +x right), anywhere round the eye, behind included. `how` says where it was drawn: on the photo
 * and laid on the ground through the horizon ("photo", its `trace` kept to draw it again) or straight on
 * the plan ("plan"). `give` is how loosely it is held, `on_eye` that the eye stands on it (a road under
 * the feet), `mapped` whether a miss on the map may count against a place. A clue clicked as before (V1,
 * `how` "click") stays lib/landmarks/clues.js's.
 */
import { bandAt, canBeSure, kindOf, nextClueId } from '../clues.js';
import { cleanGive, holdShape } from './edit.js';
import { cleanPoints, median, nearestOnPath, simplifyLine } from './plane.js';

/** Where a drawn clue was drawn. */
const HOWS = ['photo', 'plan'];
/** Whether a miss on the map may count against a place: as its completeness says, never, always. */
export const MAPPED = ['auto', 'maybe', 'surely'];
/** A line passing within this many metres of the eye (or half its width, when wider) is stood on. */
export const ON_EYE_M = 6;
/** The slack a drawn clue is sent with: the shape and its give are what the engine reads. */
const DRAWN_SLACK = 3;
/** The most points a photo trace keeps. */
const TRACE_POINTS = 200;

const round = (value, places) => Math.round(value * 10 ** places) / 10 ** places;

/** Whether the eye stands on a line: it passes within `within` metres of it, or half its width. */
export function onEye(shape, within = ON_EYE_M) {
  if (shape?.kind !== 'line') return false;
  const points = cleanPoints(shape.points);
  if (points.length < 2) return false;
  const reach = Math.max(within, (Number(shape.width) || 0) / 2);
  return nearestOnPath([0, 0], points).distance <= reach;
}

function photoPoints(points) {
  let out = cleanPoints(cleanPoints(points).map(([u, v]) => [round(u, 4), round(v, 4)]));
  if (out.length > TRACE_POINTS) out = simplifyLine(out, 0.0005, TRACE_POINTS);
  return out.length ? out : null;
}

/** A photo trace kept to draw a clue again: `{ photo, edge? }` (`edge`, a road's second edge), or null. */
export function cleanTrace(trace) {
  const photo = photoPoints(trace?.photo);
  if (!photo) return null;
  const edge = photoPoints(trace.edge);
  return edge ? { photo, edge } : { photo };
}

/**
 * A new drawn clue of `kind`, its id one past the highest among `clues`: `on_eye` set when its line passes
 * under the eye, which the analyst may untick.
 */
export function newSketch(clues, { kind, how = 'photo', shape, give = null, trace = null }) {
  return {
    id: nextClueId(clues),
    kind,
    how: HOWS.includes(how) ? how : 'photo',
    shape,
    give: cleanGive(give),
    on_eye: onEye(shape),
    mapped: 'auto',
    seen: true,
    sure: false,
    trace: how === 'plan' ? null : cleanTrace(trace),
  };
}

/** The band a drawn shape mostly stands in: the median of its points' distances. */
const bandOf = (shape) => bandAt(median(shape.points.map(([x, y]) => Math.hypot(x, y))));

/**
 * A drawn clue as the API takes it (Clue JSON V2): its shape held where the API takes it (`holdShape`), its
 * give within bounds, no bearing (the shape is where it stands), the band its shape mostly stands in, the
 * click null, and the photo trace kept to draw it again. Null when it is not a drawn clue.
 */
export function sketchJson(clue) {
  if (!kindOf(clue?.kind)) return null;
  const shape = holdShape(clue.shape);
  if (!shape) return null;
  const how = clue.how === 'plan' ? 'plan' : 'photo';
  return {
    id: String(clue.id),
    kind: clue.kind,
    how,
    bearing: null,
    slack: DRAWN_SLACK,
    side: null,
    band: bandOf(shape),
    distance_m: null,
    shape,
    give: cleanGive(clue.give),
    on_eye: shape.kind === 'line' && Boolean(clue.on_eye),
    mapped: MAPPED.includes(clue.mapped) ? clue.mapped : 'auto',
    seen: clue.seen !== false,
    sure: canBeSure(clue.kind) && Boolean(clue.sure),
    click: null,
    trace: how === 'photo' ? cleanTrace(clue.trace) : null,
  };
}

/**
 * A drawn clue the API or a saved search gave back, as the store keeps it; null for a clue clicked as
 * before (clues.js `clueFromJson` reads those) or anything that is not a clue.
 */
export function sketchFromJson(json) {
  if (!json || !HOWS.includes(json.how) || !kindOf(json.kind)) return null;
  const shape = holdShape(json.shape);
  if (!shape) return null;
  return {
    id: String(json.id ?? ''),
    kind: json.kind,
    how: json.how,
    shape,
    give: cleanGive(json.give),
    on_eye: shape.kind === 'line' && Boolean(json.on_eye),
    mapped: MAPPED.includes(json.mapped) ? json.mapped : 'auto',
    seen: json.seen !== false,
    sure: canBeSure(json.kind) && Boolean(json.sure),
    trace: json.how === 'photo' ? cleanTrace(json.trace) : null,
  };
}
