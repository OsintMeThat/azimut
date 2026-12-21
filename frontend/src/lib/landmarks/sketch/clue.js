/**
 * A drawn clue, as the store keeps it and as the API takes it (the Clue JSON V2 of the Landmarks V2 plan).
 *
 * A clue drawn rather than clicked holds its `shape` in the plan's frame (metres, the eye at (0, 0), +y
 * ahead, +x right), anywhere round the eye, behind included. `give` is how loosely the search from the ground
 * holds it, `on_eye` that the eye stands on it (a road under the feet), `mapped` whether a miss on the map
 * may count against a place. A clue clicked as before (V1, `how` "click") stays lib/landmarks/clues.js's.
 */
import { bandAt, canBeSure, kindOf } from '../clues.js';
import { cleanGive, holdShape } from './edit.js';
import { cleanPoints, median, nearestOnPath } from './plane.js';

/** Where a drawn clue may say it was drawn: on the sheet, or by a program laying it from a photo. */
const HOWS = ['photo', 'plan'];
/** Whether a miss on the map may count against a place: as its completeness says, never, always. */
export const MAPPED = ['auto', 'maybe', 'surely'];
/** A line passing within this many metres of the eye (or half its width, when wider) is stood on. */
export const ON_EYE_M = 6;
/** The slack a drawn clue is sent with: the shape and its give are what the engine reads. */
const DRAWN_SLACK = 3;

/** Whether the eye stands on a line: it passes within `within` metres of it, or half its width. */
export function onEye(shape, within = ON_EYE_M) {
  if (shape?.kind !== 'line') return false;
  const points = cleanPoints(shape.points);
  if (points.length < 2) return false;
  const reach = Math.max(within, (Number(shape.width) || 0) / 2);
  return nearestOnPath([0, 0], points).distance <= reach;
}

/** The band a drawn shape mostly stands in: the median of its points' distances. */
const bandOf = (shape) => bandAt(median(shape.points.map(([x, y]) => Math.hypot(x, y))));

/**
 * A drawn clue as the API takes it (Clue JSON V2): its shape held where the API takes it (`holdShape`), its
 * give within bounds, no bearing (the shape is where it stands), the band its shape mostly stands in, the
 * click null. Null when it is not a drawn clue.
 */
export function sketchJson(clue) {
  if (!kindOf(clue?.kind)) return null;
  const shape = holdShape(clue.shape);
  if (!shape) return null;
  return {
    id: String(clue.id),
    kind: clue.kind,
    how: 'plan',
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
    trace: null,
  };
}

/**
 * A drawn clue the API or a saved search gave back, as the store keeps it: on the sheet, wherever it was
 * drawn; null for a clue clicked as
 * before (clues.js `clueFromJson` reads those) or anything that is not a clue.
 */
export function sketchFromJson(json) {
  if (!json || !HOWS.includes(json.how) || !kindOf(json.kind)) return null;
  const shape = holdShape(json.shape);
  if (!shape) return null;
  return {
    id: String(json.id ?? ''),
    kind: json.kind,
    how: 'plan',
    shape,
    give: cleanGive(json.give),
    on_eye: shape.kind === 'line' && Boolean(json.on_eye),
    mapped: MAPPED.includes(json.mapped) ? json.mapped : 'auto',
    seen: json.seen !== false,
    sure: canBeSure(json.kind) && Boolean(json.sure),
    trace: null,
  };
}
