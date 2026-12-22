/**
 * Drawing a Landmarks clue: the tools, and drawn clues as the store keeps them and the API takes them. The
 * geometry is the sketch's (`lib/landmarks/sketch/`): this module is the drawing UI's one door to it, so the
 * sheet, the photo and the store read one way.
 *
 * A drawn clue holds a shape in the plan's frame (metres, the eye at (0, 0), +y ahead, +x right), anywhere
 * round the eye: drawn on the sheet (Plan.svelte), as a ground photo's place is imagined from above.
 */
import { clueJson as clickJson, clueFromJson as clickFromJson, isDrawn, MAX_CLUES, nextClueId } from './clues.js';
import { sketchFromJson, sketchJson, onEye } from './sketch/clue.js';
import { GIVE, holdShape } from './sketch/edit.js';
import { simplifyLine, simplifyRing } from './sketch/plane.js';
import { KIND_FOR_FORM, readStroke, smartShape } from './sketch/stroke.js';
import { namedOf } from './named.js';
import { cleanNone, EMPTY, UNSOUGHT, shapeFor } from './above/pattern.js';
import { cleanSaid } from './above/junctions.js';

const RAD = Math.PI / 180;

/** The tools, in the bar's order. */
export const TOOLS = [
  { id: 'point', label: 'Point', key: 'P', icon: 'crosshair', title: 'Click a thing that stands alone, a minaret or a tower (P)' },
  { id: 'line', label: 'Line', key: 'L', icon: 'line', title: 'Draw along a road, a track or a rail (L)' },
  { id: 'outline', label: 'Outline', key: 'O', icon: 'polygon', title: 'Draw round a building’s foot, a field or a wood (O)' },
  { id: 'horizon', label: 'Horizon', key: 'H', icon: 'horizon', title: 'Drag along the horizon, or along both edges of a straight road (H)' },
];
const TOOL_IDS = new Set(TOOLS.map((tool) => tool.id));
export const cleanTool = (id) => (TOOL_IDS.has(id) ? id : null);
/** The tool a key puts out, or null. */
export const toolForKey = (key) => TOOLS.find((tool) => tool.key === String(key).toUpperCase())?.id ?? null;

/** What each tool says while it is out, in one line. */
export const TOOL_HINTS = {
  point: 'Click a thing that stands alone: a minaret, a tower.',
  line: 'Draw along a road, a track or a rail.',
  outline: 'Draw round a building’s foot, a field or a wood.',
  horizon: 'Drag along the horizon, or along both edges of a straight road.',
};

/** The form a tool draws. */
export const FORM_OF = { point: 'point', line: 'line', outline: 'polygon' };

// -- drawn clues ------------------------------------------------------------------------------------

/** A trace on the frame kept light: tidied, a hand's shiver; as drawn, a pixel's. Shares of the photo. */
function lightTrace(points, form, tidy) {
  const tolerance = tidy ? 0.003 : 0.0008;
  // as many as the routes take (api/landmarks.py), so a long winding trace keeps its curves
  const most = 200;
  const out = form === 'polygon' ? simplifyRing(points, tolerance, most) : simplifyLine(points, tolerance, most);
  // the hand may run a little past the photo's edge, as far as the routes take (api/landmarks.py `TRACE_SPAN`)
  const held = (value) => Math.round(Math.min(2, Math.max(-1, value)) * 1e4) / 1e4;
  return out.map(([u, v]) => [held(u), held(v)]);
}

/** A stroke drawn on the sheet (metres) as the clue keeps it: tidied for what it is, or as drawn. */
function planShape(form, points, kind, tidy, tolerance = null) {
  const stroke = form === 'point' ? { kind: 'point', points: [points[0]] } : { kind: form, points };
  return holdShape((tidy && smartShape(kind, stroke, { tolerance })) || stroke);
}

/**
 * What a stroke is, read for its form: a tap a point, one that comes back to its start an outline,
 * anything else a line (sketch `readStroke`, pixels). `asked` is the tool's form: an outline asked stays
 * an outline, a line asked that closes on itself becomes one.
 */
export function strokeForm(pixels, asked) {
  if (asked === 'point') return 'point';
  const read = readStroke(pixels);
  if (asked === 'polygon') return 'polygon';
  return read?.kind === 'polygon' ? 'polygon' : 'line';
}

/**
 * A new clue drawn on the sheet: `stroke` in metres, tidied for its kind. `kind` is the form's until said; a
 * line under the eye is stood on (sketch `onEye`). `raw` keeps the stroke while the search is open, so the
 * tidying can go.
 */
export function newDrawn(clues, { form, stroke, kind = null, tidy = true, tolerance = null }) {
  const said = kind ?? KIND_FOR_FORM[form] ?? 'tower';
  const smart = tidy && form !== 'point';
  const shape = planShape(form, stroke, said, smart, tolerance);
  if (!shape) return null;
  return { id: nextClueId(clues), kind: said, how: 'plan', form, smart, raw: stroke.map(([a, b]) => [a, b]), give: { ...GIVE }, mapped: 'auto', seen: true, sure: false, trace: null, shape, on_eye: onEye(shape) };
}

/** An element laid on the edges the picture shows (lib/landmarks/trace.js `snapLine`), the snapped stroke then the one it is tidied from. */
export const snappedTo = (element, points) => ({ ...unfound(element), raw: points.map(([u, v]) => [u, v]), trace: { photo: onFrame(lightTrace(points, element.form, element.smart)) } });

/** A drawn clue's shape made again from its raw stroke, tidied or as drawn. */
export const redrawn = (clue, tidy) => (clue.raw ? { ...clue, smart: tidy, shape: planShape(clue.form, clue.raw, clue.kind, tidy) ?? clue.shape } : clue);

/** Any clue as the API takes it (the Clue JSON V2): a clicked one through the lens (`fov`), a drawn one with its shape. */
export const clueJson = (clue, fov) => withFlags(isDrawn(clue) ? sketchJson(clue) : clickJson(clue, fov), clue);

export { cleanTag, TAG_PATTERN } from './named.js';

/**
 * A clue or an element as the routes take it, with what the analyst said beside its kind: the tag, filter
 * or query it is scored on (`named.js`), and that it is left out of the search for now (`off`). Each rides
 * only when said, so a clue that says neither reads as it always did.
 */
function withFlags(json, item) {
  if (!json) return json;
  return { ...json, ...namedOf(item), ...(item?.off ? { off: true } : {}) };
}

/** What a kept clue or element said beside its kind: `{ tag | filter | query, off }`, each only when said. */
function flagsOf(json) {
  return { ...namedOf(json), ...(json?.off === true ? { off: true } : {}) };
}

/** A drawn clue a saved search gave back, held where its shape was kept; null when it is not one. */
export function drawnFromJson(json) {
  const clue = sketchFromJson(json);
  return clue && { ...clue, form: clue.shape.kind, raw: null, smart: true };
}

/** Clues read back, clicked and drawn, each with an id of its own. */
export function cluesFromJson(list) {
  const out = [];
  for (const json of list ?? []) {
    const read = isDrawn(json) ? drawnFromJson(json) : clickFromJson(json);
    if (!read) continue;
    const clue = { ...read, ...flagsOf(json) };
    if (!clue.id || !/^[A-Za-z0-9_-]{1,40}$/.test(clue.id) || out.some((one) => one.id === clue.id)) clue.id = nextClueId(out);
    out.push(clue);
  }
  return out.slice(0, MAX_CLUES);
}

// -- the plan ---------------------------------------------------------------------------------------

/** The middle of a set of points. */
export function centroidOf(points) {
  if (!points.length) return [0, 0];
  const sum = points.reduce(([sx, sy], [x, y]) => [sx + x, sy + y], [0, 0]);
  return [sum[0] / points.length, sum[1] / points.length];
}

/** A bearing, degrees clockwise from ahead, of a plan point. */
export const bearingOfPoint = ([x, y]) => Math.atan2(x, y) / RAD;

/** The angle from one bearing to another, -180..180. */
export const turnBetween = (from, to) => ((((to - from + 180) % 360) + 360) % 360) - 180;

// -- from above --------------------------------------------------------------------------------------

/**
 * A frame seen from above (a drone, an aircraft) is a map with an unknown place, turn and scale: its
 * layout is traced on the frame itself (`lib/landmarks/above/`), each traced thing an element kept here
 * (`how` "frame", its points in `trace.photo`, shares of the frame), drawn and edited on the photo pane, and
 * sent as the route takes it (`elementJson`).
 */

/** The kinds traced from above, and those an element of a form may be (roads and rail lines, buildings,
 * fields and trees outlines, water either, a vehicle an outline traced for its size alone, an empty one where
 * the frame shows nothing). */
export const ABOVE_KINDS = ['road', 'rail', 'water', 'buildings', 'field', 'trees', 'vehicle', 'empty'];
export const kindsFor = (form) => ABOVE_KINDS.filter((kind) => shapeFor(kind, form === 'polygon') === form);

/** How the camera looked down. */
export const VIEWS = [
  { id: 'nadir', label: 'Straight down', title: 'The camera looked straight down' },
  { id: 'oblique', label: 'Oblique', title: 'The camera looked down at a slant' },
];

/** The tilt an oblique frame is read at until one is said or a horizon gives it, degrees, as its slider shows it. */
export const DEFAULT_TILT = 30;

/** Nothing said yet: straight down, no lens, height, scale or turn, nothing traced. */
export const DEFAULT_ABOVE = Object.freeze({ view: 'nadir', tilt_deg: null, horizon: null, lens: null, height_m: null, scale: null, turn: null, complete: false, junctions: [], elements: [] });

/** Where a traced point may stand, a hair past the frame (api/landmarks_above.py `UV_SPAN`), and a line's widest width, a share of the frame's. */
const UV_SPAN = [-0.05, 1.05];
export const WIDTH_SHARE_MAX = 0.5;
const onFrame = (points) => points.map(([u, v]) => [Math.round(Math.min(UV_SPAN[1], Math.max(UV_SPAN[0], u)) * 1e4) / 1e4, Math.round(Math.min(UV_SPAN[1], Math.max(UV_SPAN[0], v)) * 1e4) / 1e4]);

/**
 * A stroke on the frame as an element keeps it. Straight down the frame is a map up to its scale, so a
 * tidied stroke is tidied as on the plan (a building squared, a road smoothed) in the frame's pixels;
 * oblique, only its shiver goes.
 */
function framePoints(stroke, form, kind, tidy, frame, view) {
  if (tidy && view === 'nadir' && frame?.width > 0 && frame?.height > 0) {
    const shape = smartShape(kind, { kind: form, points: stroke.map(([u, v]) => [u * frame.width, v * frame.height]) });
    if (shape?.points?.length >= (form === 'polygon' ? 3 : 2)) return onFrame(shape.points.map(([x, y]) => [x / frame.width, y / frame.height]));
  }
  return onFrame(lightTrace(stroke, form, tidy));
}

/** A fresh element id: e1, e2… one past the highest. */
export function nextElementId(elements) {
  const most = Math.max(0, ...elements.map((one) => Number(String(one.id).replace(/^e/, '')) || 0));
  return `e${most + 1}`;
}

/**
 * A new element traced on the frame: a line taken for a road, an outline for buildings, unless a kind fits;
 * an OpenStreetMap tag, a filter or a query said with it names it more closely (`named.js`).
 */
export function newElement(elements, { form, stroke, kind = null, tidy = true, frame = null, view = 'nadir', tag = null, filter = null, query = null }) {
  const said = kind && kindsFor(form).includes(kind) ? kind : form === 'polygon' ? 'buildings' : 'road';
  const smart = Boolean(tidy);
  return {
    ...namedOf({ tag, filter, query }),
    id: nextElementId(elements),
    kind: said,
    how: 'frame',
    form,
    trace: { photo: framePoints(stroke, form, said, smart, frame, view) },
    width: null,
    width_m: null,
    raw: stroke.map(([u, v]) => [u, v]),
    smart,
  };
}

/** An element made again from its raw stroke, tidied or as drawn. */
export const redrawnElement = (element, tidy, frame, view) =>
  element.raw ? { ...unfound(element), smart: tidy, trace: { photo: framePoints(element.raw, element.form, element.kind, tidy, frame, view) } } : element;

/** An element's trace edited on the frame, held on it. */
export const retraced = (element, points) => ({ ...unfound(element), trace: { photo: onFrame(points) }, raw: null });

/** The most elements a search from above takes (api/landmarks_above.py `ELEMENTS_MAX`). */
export const ELEMENTS_MAX = 60;

/** An element no longer marked as found by the app: the analyst touched it. */
export function unfound(element) {
  if (!element?.found) return element;
  const next = { ...element };
  delete next.found;
  return next;
}

/**
 * What the app found on the frame (`POST /api/landmarks/trace` op `find`: `{ kind, shape, width? }`) added
 * as elements marked `found`, numbered on from those there, as drawn by the app. With `replace`, the ones
 * still marked found go first: the analyst's own, and those they touched, stay. `ELEMENTS_MAX` is held.
 */
export function foundElements(elements, found, { replace = true } = {}) {
  const out = replace ? elements.filter((one) => !one.found) : [...elements];
  for (const one of Array.isArray(found) ? found : []) {
    if (out.length >= ELEMENTS_MAX) break;
    const form = one?.shape?.kind === 'polygon' ? 'polygon' : one?.shape?.kind === 'line' ? 'line' : null;
    if (!form || !kindsFor(form).includes(one.kind) || !Array.isArray(one.shape.points)) continue;
    const points = one.shape.points.filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
    if (points.length < (form === 'polygon' ? 3 : 2)) continue;
    const element = { ...newElement(out, { form, stroke: points, kind: one.kind, tidy: false }), found: true };
    if (form === 'line' && one.width > 0) element.width = Math.min(WIDTH_SHARE_MAX, Number(one.width));
    out.push(element);
  }
  return out;
}

/**
 * An element as the route takes it (`api/landmarks_above.py` `ElementIn`): what names it more closely and
 * that the map may lack it ride only when said, so an element that says neither reads as it always did.
 */
export function elementJson(element) {
  // a vehicle and an empty outline are named by their kind alone: the route refuses a tag on either
  const named = UNSOUGHT.includes(element.kind) ? {} : namedOf(element);
  const out = { id: element.id, kind: element.kind, shape: { kind: element.form, points: element.trace.photo.map(([u, v]) => [u, v]) }, ...named };
  if (element.form === 'line' && element.width > 0) out.width = Math.round(Math.min(WIDTH_SHARE_MAX, element.width) * 1e4) / 1e4;
  if (element.form === 'line' && element.width_m > 0) out.width_m = element.width_m;
  if (element.mapped === 'maybe' && element.kind !== EMPTY) out.mapped = 'maybe';
  if (element.kind === EMPTY) out.none = cleanNone(element.none);
  if (element.off) out.off = true;
  // kept with a saved search, so a reload still says it; the search itself never reads it (pattern.js toRequest)
  if (element.found) out.found = true;
  return out;
}

/**
 * The kind an element of a form takes for a kind said (one a tag reads as, say): that kind when the form
 * takes it, else the one it had, else the form's own. A tag read as a tower names an outline still traced
 * as buildings.
 */
export function aboveKind(kind, form, current = null) {
  const fits = kindsFor(form);
  if (fits.includes(kind)) return kind;
  if (fits.includes(current)) return current;
  return form === 'polygon' ? 'buildings' : 'road';
}

const finite = (value) => (value === null || value === undefined || value === '' ? null : Number.isFinite(Number(value)) ? Number(value) : null);
const pair = (value) => {
  const [a, b] = Array.isArray(value) ? value.map(finite) : [null, null];
  return a > 0 && b > 0 ? [Math.min(a, b), Math.max(a, b)] : null;
};

/** What is said of a frame seen from above, as kept (`elements` the store's), the odd parts left out. */
export function cleanAbove(json) {
  const view = json?.view === 'oblique' ? 'oblique' : 'nadir';
  const tilt = finite(json?.tilt_deg);
  const hv = finite(json?.horizon?.v);
  const hfov = finite(json?.lens?.hfov_deg);
  const focal = finite(json?.lens?.focal35_mm);
  const scale = pair([json?.scale?.metres_per_px_min, json?.scale?.metres_per_px_max]);
  const turn = finite(json?.turn?.deg);
  const elements = [];
  for (const one of Array.isArray(json?.elements) ? json.elements : []) {
    const form = one?.shape?.kind === 'polygon' ? 'polygon' : one?.shape?.kind === 'line' ? 'line' : null;
    if (!form || !kindsFor(form).includes(one.kind) || !Array.isArray(one.shape.points)) continue;
    const points = onFrame(one.shape.points.filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1])));
    if (points.length < (form === 'polygon' ? 3 : 2)) continue;
    const id = /^[A-Za-z0-9_-]{1,40}$/.test(String(one.id ?? '')) && !elements.some((e) => e.id === one.id) ? String(one.id) : nextElementId(elements);
    const width = finite(one.width);
    const range = pair(one.width_m);
    const widthM = finite(one.width_m) ?? (range ? Math.sqrt(range[0] * range[1]) : null);
    elements.push({
      id,
      kind: one.kind,
      how: 'frame',
      form,
      trace: { photo: points },
      width: form === 'line' && width > 0 ? Math.min(WIDTH_SHARE_MAX, width) : null,
      width_m: form === 'line' && widthM > 0 ? Math.round(widthM * 10) / 10 : null,
      raw: null,
      smart: false,
      // an empty outline rules out buildings or roads, and names nothing (a search kept before it read the same)
      ...(one.kind === EMPTY ? { none: cleanNone(one.none) } : namedOf(one)),
      ...(one.mapped === 'maybe' && one.kind !== EMPTY ? { mapped: 'maybe' } : {}),
      ...(one.off === true ? { off: true } : {}),
      ...(one.found === true ? { found: true } : {}),
    });
  }
  const horizon = hv !== null ? { v: Math.min(0.5, Math.max(-3, hv)), roll: Math.min(45, Math.max(-45, finite(json.horizon.roll) ?? 0)) } : null;
  return {
    view,
    // an oblique frame always says its tilt or its horizon: none said, the slider's own
    tilt_deg: tilt !== null ? Math.min(80, Math.max(0, tilt)) : view === 'oblique' && !horizon ? DEFAULT_TILT : null,
    horizon,
    lens: hfov > 0 ? { hfov_deg: hfov } : focal > 0 ? { focal35_mm: focal } : null,
    height_m: pair(json?.height_m),
    scale: scale ? { metres_per_px_min: scale[0], metres_per_px_max: scale[1] } : null,
    turn: turn !== null ? { deg: ((turn % 360) + 360) % 360, give_deg: Math.min(180, Math.max(0, finite(json.turn.give_deg) ?? 10)) } : null,
    // every road and house the frame shows is traced: what the map draws there untraced counts against a place
    complete: json?.complete === true,
    // the analyst's word on where two lines meet or only pass (`above/junctions.js`)
    junctions: cleanSaid(json?.junctions),
    elements: elements.slice(0, 60),
  };
}

/** What a search keeps of a frame seen from above. */
export const aboveJson = (above) => ({ ...above, elements: above.elements.map(elementJson) });

/** What a drone's file suggests (`GET /api/landmarks/above/meta` `suggest`), as a patch of what is said. */
export function fromFile(suggest) {
  const patch = {};
  if (suggest?.view) patch.view = suggest.view === 'oblique' ? 'oblique' : 'nadir';
  if (finite(suggest?.tilt_deg) !== null) patch.tilt_deg = Math.min(80, finite(suggest.tilt_deg));
  if (suggest?.turn) patch.turn = suggest.turn;
  if (suggest?.height_m) patch.height_m = suggest.height_m;
  if (suggest?.lens) patch.lens = suggest.lens;
  return patch;
}

/** What the file said, in a line: "From the file: drone at 120 m, facing 212°". */
export function fromFileText(suggest) {
  const height = pair(suggest?.height_m);
  const parts = [
    height ? `drone at ${Math.round((height[0] + height[1]) / 2)} m` : '',
    suggest?.view === 'oblique' && finite(suggest.tilt_deg) !== null ? `tilted ${Math.round(suggest.tilt_deg)}°` : suggest?.view === 'nadir' ? 'looking straight down' : '',
    finite(suggest?.turn?.deg) !== null ? `facing ${Math.round(suggest.turn.deg)}°` : '',
  ].filter(Boolean);
  return parts.length ? `From the file: ${parts.join(', ')}` : '';
}

/** Where a point of the frame lies, by thirds: "top left", "bottom", "middle". */
function frameSpot([u, v]) {
  const column = u < 1 / 3 ? 'left' : u > 2 / 3 ? 'right' : '';
  const row = v < 1 / 3 ? 'top' : v > 2 / 3 ? 'bottom' : '';
  return [row, column].filter(Boolean).join(' ') || 'middle';
}

/**
 * Where an element lies on the frame, so the list tells three roads apart: a line from where it starts to
 * where it ends ("top right to middle"), an outline where its middle is ("in the bottom left"), a width known
 * after it ("· 6 m wide").
 */
export function frameWhere(element) {
  const points = element?.trace?.photo ?? [];
  if (!points.length) return '';
  let said;
  if (element.form === 'line') {
    const [from, to] = [frameSpot(points[0]), frameSpot(points.at(-1))];
    said = from === to ? `in the ${from}` : `${from} to ${to}`;
  } else {
    const middle = [points.reduce((sum, [u]) => sum + u, 0) / points.length, points.reduce((sum, [, v]) => sum + v, 0) / points.length];
    said = `in the ${frameSpot(middle)}`;
  }
  return element.form === 'line' && element.width_m > 0 ? `${said} · ${element.width_m} m wide` : said;
}

/** Where an element stands, as words: "a line · 6 m wide", "an outline". */
export function elementText(element) {
  const what = element.form === 'line' ? 'a line' : 'an outline';
  return element.form === 'line' && element.width_m > 0 ? `${what} · ${element.width_m} m wide` : `${what}, traced from above`;
}
