/**
 * What a photo shows, as the analyst clicks or draws it, turned into what Landmarks searches with.
 *
 * A clue is one thing the photo shows (a road, a church, a wood), given one of three ways (`how`):
 *
 * - **click**: a point clicked on the photo gives a bearing through the lens, rectilinear as Find reads
 *   a click (`lib/horizon/find.js` `photoOffset`), relative to the photo's centre line and positive to
 *   the right. The lens is rarely known, so the bearing is read at both ends of the lens the zoom words
 *   leave and the clue is searched across that spread (`slack`); how far it stands is a band (near, mid,
 *   far) or a measured distance. A thing off the frame gives a side instead (left, behind, right).
 * - **photo** and **plan**: a shape drawn on the photo or on the plan, anywhere round the eye. Those are
 *   `lib/landmarks/draw.js`'s, over the sketch geometry (`lib/landmarks/sketch/`), which reads this
 *   module's constants: this one never imports them back.
 *
 * A panorama Azimut stitched is read as Find reads one: the same degrees per pixel all along, across
 * the span its stitch says, give or take a fifth (`lib/horizon/hints.js` `STITCHED_GIVE`).
 *
 * The plan's frame is the engine's: the eye at (0, 0), +y ahead along the centre line, +x right, metres.
 */
import { formatDistance } from '../measure.js';
import { photoOffset } from '../horizon/find.js';
import { STITCHED_GIVE, ZOOMS, zoomWithin } from '../horizon/hints.js';

const RAD = Math.PI / 180;

/**
 * The eight things a clue can be, in the picker's order: what is linear, then what covers ground, then
 * what stands alone. Each has a colour, the same on the photo, the plan and the map (lib/landmarks/laid.js),
 * and a glyph (24×24 strokes). A vehicle comes after them, traced from above only (`above`): its size
 * gives the scale, and the map is never asked for one. Nothing here comes last, traced from above only: an
 * outline where the frame shows no building, no road, or neither, never a thing to find.
 */
export const KINDS = [
  {
    id: 'road',
    label: 'Road',
    title: 'A road or a track',
    colour: '#f4f1ea',
    glyph: 'M7.5 21 10.2 3M16.5 21 13.8 3M12 4.5v2.2M12 10v2.6M12 16v3.2',
  },
  {
    id: 'rail',
    label: 'Rail',
    title: 'A railway line',
    colour: '#a9b4c8',
    glyph: 'M9.2 3 7.4 21M14.8 3l1.8 18M8.4 6.5h7.2M8 11h8M7.6 15.5h8.8M7.2 20h9.6',
  },
  {
    id: 'water',
    label: 'Water',
    title: 'A river, a lake or the sea',
    colour: '#4dd6ff',
    glyph: 'M3 8.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0 3-1.2 4.5 0 3 1.2 4.5 0M3 13.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0 3-1.2 4.5 0 3 1.2 4.5 0M3 18.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0 3-1.2 4.5 0 3 1.2 4.5 0',
  },
  {
    id: 'buildings',
    label: 'Buildings',
    title: 'A building or a group of them',
    colour: '#ff9e7a',
    glyph: 'M3 21h18M5 21V10l5-3v14M10 21V4.5L17 8v13M17 21v-8l3 1.6V21M12.5 9.5h2M12.5 13h2M12.5 16.5h2',
  },
  {
    id: 'trees',
    label: 'Trees',
    title: 'A wood or a line of trees',
    colour: '#7bd88f',
    glyph: 'M8 3.5 3.5 11h2.6L3 16.5h10L9.9 11h2.6L8 3.5ZM8 16.5V21M16.5 7a3.5 3.5 0 0 0-3.4 4.4 3.5 3.5 0 0 0 .9 6.6h5a3.5 3.5 0 0 0 .9-6.6A3.5 3.5 0 0 0 16.5 7ZM16.5 18v3',
  },
  {
    id: 'field',
    label: 'Field',
    title: 'Farmland or open fields',
    colour: '#e3c770',
    glyph: 'M2.5 19 7 7h14.5L17 19H2.5ZM6.6 19l3.9-12M10.8 19l3.9-12M14.9 19l3.9-12',
  },
  {
    id: 'worship',
    label: 'Worship',
    title: 'A church, a mosque or a temple',
    colour: '#ff7ad9',
    glyph: 'M12 2.5V6M10.4 4h3.2M6.5 21v-8.5a5.5 5.5 0 0 1 11 0V21M4 21h16M10 21v-3.5a2 2 0 0 1 4 0V21',
  },
  {
    id: 'tower',
    label: 'Tower',
    title: 'A mast, a pylon or a tower',
    colour: '#ffb547',
    glyph: 'M12 2.5 7 21.5M12 2.5l5 19M5.5 7h13M9.5 7l2.5 3.5L14.5 7M8.6 13h6.8M7.7 17.5h8.6',
  },
  {
    id: 'vehicle',
    label: 'Vehicle',
    title: 'A car, a pickup or a lorry: gives the scale only',
    colour: '#9d8cff',
    glyph: 'M3 16h2M9 16h6M19 16h2M21 16v-3l-3-1-2.5-4h-7L6 12l-3 1v3M6 12h12M12 8v4M7 18a2 2 0 1 0 0-4 2 2 0 0 0 0 4ZM17 18a2 2 0 1 0 0-4 2 2 0 0 0 0 4Z',
    above: true,
  },
  {
    id: 'empty',
    label: 'Nothing here',
    title: 'A patch the frame shows empty: no building, no road, or neither',
    colour: '#c9ced6',
    glyph: 'M4 4h3M10 4h4M17 4h3v3M20 10v4M20 17v3h-3M14 20h-4M7 20H4v-3M4 14v-4M4 7V4M8 16l8-8M8 11l3-3M13 16l3-3',
    above: true,
  },
];

/** What an outline traced from above as empty (`empty`) rules out, its `none`: the map kinds each reads. */
export const NONE_OF = [
  { id: 'buildings', label: 'No building here', short: 'No building', title: 'No building stands in it', what: 'building', kinds: ['buildings'] },
  { id: 'roads', label: 'No road here', short: 'No road', title: 'No road or track crosses it', what: 'road', kinds: ['road'] },
  { id: 'both', label: 'Nothing here', short: 'Neither', title: 'No building and no road', what: 'building or road', kinds: ['buildings', 'road'] },
];
/** What an empty outline rules out, by its `none` (no building when unsaid). */
export const noneOf = (id) => NONE_OF.find((one) => one.id === id) ?? NONE_OF[0];

/** The kinds a clue from the ground or a pattern's thing can be: the eight, the map holding each. */
export const GROUND_KINDS = KINDS.filter((kind) => !kind.above);

const BY_ID = new Map(KINDS.map((kind) => [kind.id, kind]));

/** A kind by its id, or null. */
export const kindOf = (id) => BY_ID.get(id) ?? null;

/** Kinds the map is near complete for, the only ones a clue said *sure* may rule places out on (grid.py `COMPLETE_KINDS`). */
export const SURE_KINDS = new Set(['water']);
export const canBeSure = (kind) => SURE_KINDS.has(kind);

/**
 * How far a thing stands, as the analyst picks it: metres from the eye (grid.py `BANDS`). The plan
 * draws each band the same depth, so a ring is a boundary, not a scale.
 */
export const BANDS = [
  { id: 'near', label: 'Near', range: [0, 300], title: 'Under 300 m' },
  { id: 'mid', label: 'Mid', range: [300, 2000], title: '300 m to 2 km' },
  { id: 'far', label: 'Far', range: [2000, 8000], title: '2 to 8 km' },
  { id: 'any', label: 'Any', range: [30, 15000], title: 'How far is not known: anywhere along its bearing' },
];

/** Where a thing off the frame stands, relative to the centre line, degrees clockwise (grid.py `SIDES`). */
export const SIDES = [
  { id: 'left', label: 'Left', wedge: [-135, -45], at: -90 },
  { id: 'behind', label: 'Behind', wedge: [135, 225], at: 180 },
  { id: 'right', label: 'Right', wedge: [45, 135], at: 90 },
];
const SIDE_BY_ID = new Map(SIDES.map((side) => [side.id, side]));
export const sideOf = (id) => SIDE_BY_ID.get(id) ?? null;

/** The slack a thing off the frame is sent with: its side's wedge is what the engine reads. */
export const SIDE_SLACK = 3;
/** Degrees added to the lens's own spread: a click is never exactly on the thing. */
export const CLICK_SLACK = 1;
/** A lens the file says is held this share either way: a crop or a stabilised frame moves it a little. */
export const FILE_LENS_GIVE = 0.02;
/**
 * A lens the search read and the analyst took is held this share either way: it was read among lenses tried
 * 15° apart (`LENS_TRIES`), so half a step either way, a true 78° read as 70° still inside.
 */
export const READ_LENS_GIVE = 0.11;
/**
 * What the search tries while the lens or the eye's height is unsaid, degrees across and metres
 * (engine/landmarks/score.py `LENS_TRIES`, `HEIGHT_TRIES`): a copy, pinned to the shared fixture
 * tests/fixtures/landmarks_lens_tries.json by a test, as score.py is by pytest.
 */
export const LENS_TRIES = [55, 70, 85, 100];
export const HEIGHT_TRIES = [1.6, 2.5, 8];
/** A lens's degrees as Find's zoom word says it, "×1", the word whose range's middle lies nearest. */
export function zoomWord(degrees) {
  const holding = ZOOMS.filter((zoom) => degrees >= zoom.within[0] && degrees <= zoom.within[1]);
  const middle = (zoom) => Math.abs(degrees - (zoom.within[0] + zoom.within[1]) / 2);
  const best = (holding.length ? holding : ZOOMS).reduce((a, b) => (middle(b) < middle(a) ? b : a));
  return best.label;
}

/** The lenses a search may read, degrees across. */
export const READ_LENS = [1, 179];
/** The most clues a search takes (api/landmarks.py caps it). */
export const MAX_CLUES = 30;
/** The most points a drawn shape keeps (api/landmarks.py caps it). */
export const MAX_SHAPE_POINTS = 200;
/** The farthest a measured distance may be, metres (grid.py `REACH_MAX_M`). */
export const MEASURED_MAX = 15_000;
/** How far from the eye a drawn shape may reach either way, metres (api/landmarks.py `SHAPE_REACH_M`). */
export const SHAPE_REACH = 20_000;
/** The most slack a clue is sent with, degrees (api/landmarks.py `SLACK_MAX`). */
export const SLACK_MAX = 45;

const round = (value, places = 1) => {
  const k = 10 ** places;
  return Math.round(value * k) / k;
};

/**
 * What the file says of the lens: a stitched panorama's span (`facts.panorama.degrees`, which wins), or
 * a 35 mm focal turned into degrees across the picture (`fileFov`); null when it says neither.
 */
export function fileLens(facts, fileFov = null) {
  const degrees = Number(facts?.panorama?.degrees);
  if (degrees > 0) return { projection: 'panorama', fov: Math.min(360, degrees) };
  return fileFov > 0 ? { projection: 'camera', fov: fileFov } : null;
}

/**
 * The lenses the photo may have been taken with, as degrees across its width, and how it maps them:
 * what the file says (`file`, from `fileLens`) when the analyst keeps it, else the lens the search read
 * and the analyst took (`read`, degrees), else what the zoom words ticked leave (any lens when none is,
 * the lens unknown), through a rectilinear lens.
 */
export function fovRange({ zoom = [], file = false, read = null } = {}, { aspect = 16 / 9, file: said = null } = {}) {
  if (file && said?.projection === 'panorama') {
    return { min: round(said.fov * (1 - STITCHED_GIVE), 2), max: round(Math.min(360, said.fov * (1 + STITCHED_GIVE)), 2), projection: 'panorama' };
  }
  if (file && said?.fov > 0) return { min: round(said.fov * (1 - FILE_LENS_GIVE), 2), max: round(said.fov * (1 + FILE_LENS_GIVE), 2), projection: 'camera' };
  if (!file && read > 0) return { min: round(read * (1 - READ_LENS_GIVE), 2), max: round(Math.min(READ_LENS[1], read * (1 + READ_LENS_GIVE)), 2), projection: 'camera' };
  const [min, max] = zoomWithin(zoom, aspect);
  return { min, max, projection: 'camera' };
}

/**
 * The bearing of a point `u` across the photo (0 left, 1 right) through a lens `fov` degrees wide, as
 * Find reads it (`photoOffset`): rectilinear for a photo, linear for a panorama.
 */
export function bearingOf(u, fov, projection = 'camera') {
  if (!(fov > 0)) return 0;
  return photoOffset({ u: 0.5, v: 0 }, { u, v: 0 }, { fov: projection === 'panorama' ? fov : Math.min(fov, 179), projection }) ?? 0;
}

/**
 * A click's bearing and slack through a lens known only within `fov` (`{ min, max, projection }`): the
 * bearing read halfway between the two ends, the slack half their spread plus a degree for the click.
 */
export function clueAngles(u, fov) {
  const a = bearingOf(u, fov.min, fov.projection);
  const b = bearingOf(u, fov.max, fov.projection);
  return { bearing: (a + b) / 2, slack: Math.min(SLACK_MAX, Math.abs(b - a) / 2 + CLICK_SLACK) };
}

/** Where a clue points on the plan, degrees clockwise from ahead: its bearing, or the middle of its side. */
export function clueDirection(clue, fov) {
  if (clue.side) return sideOf(clue.side)?.at ?? 0;
  return clueAngles(clue.click?.u ?? 0.5, fov).bearing;
}

/** A bearing as words: "12° left", "ahead". */
export function bearingText(bearing) {
  const whole = Math.round(Math.abs(bearing));
  if (whole === 0) return 'ahead';
  return `${whole}° ${bearing < 0 ? 'left' : 'right'}`;
}

/** Where a clicked clue stands, as words: "12° left ±4°", "off the frame, behind". */
export function whereText(clue, fov) {
  if (clue.side) return `off the frame, ${clue.side}`;
  const { bearing, slack } = clueAngles(clue.click?.u ?? 0.5, fov);
  return `${bearingText(bearing)} ±${Math.round(slack)}°`;
}

/** A distance as the plan says it, rough on purpose: "≈ 640 m", "≈ 1.2 km". */
export function roughDistance(metres, units = 'metric') {
  if (!Number.isFinite(metres)) return '';
  if (units !== 'metric') return `≈ ${formatDistance(metres, units)}`;
  if (metres < 1000) return `≈ ${Math.round(metres / 10) * 10} m`;
  if (metres < 10_000) return `≈ ${(Math.round(metres / 100) / 10).toFixed(1)} km`;
  return `≈ ${Math.round(metres / 1000)} km`;
}

// -- distances -----------------------------------------------------------------------------------

/** Where a clicked clue's dot rests in its band, metres: the band's middle as the plan once drew it. */
export const BAND_METRES = { near: 150, mid: 1150, far: 5000, any: 1150 };

/** The band a distance falls in. */
export function bandAt(metres) {
  if (metres < BANDS[0].range[1]) return 'near';
  if (metres < BANDS[1].range[1]) return 'mid';
  return 'far';
}

/** How far out a clicked clue stands: its measured distance, else the middle of its band. */
export function clueMetres(clue) {
  if (Number.isFinite(clue.distance_m) && clue.distance_m > 0) return clue.distance_m;
  return BAND_METRES[clue.band] ?? BAND_METRES.mid;
}

/** A point of the plan from a direction (degrees clockwise from ahead) and a distance. */
export function pointAt(direction, metres) {
  return { x: metres * Math.sin(direction * RAD), y: metres * Math.cos(direction * RAD) };
}

/** The least and the most a clicked clue's dot slides along its ray, metres. */
export const RAY_FLOOR = 5;
export const RAY_REACH = MEASURED_MAX;

/** How far along a ray (degrees clockwise from ahead) a point of the plan lies, held to the ray. */
export function alongRay(point, direction) {
  const t = point.x * Math.sin(direction * RAD) + point.y * Math.cos(direction * RAD);
  return Math.min(RAY_REACH, Math.max(RAY_FLOOR, t));
}

/** A dot let go at a distance: the band it snaps to, its measured distance dropped. */
export const snapped = (metres) => ({ band: bandAt(metres), distance_m: null });

/** Where a clicked clue's dot rests on the plan, metres. */
function anchorOf(clue, fov) {
  return pointAt(clueDirection(clue, fov), clueMetres(clue));
}

/**
 * A clicked clue's outline follows its dot when the dot moves: the outline a search kept about it is
 * moved by as much. A line stays where it was drawn.
 */
export function followDot(before, after, fov) {
  if (after.how !== 'click' || after.shape?.kind !== 'polygon') return after;
  const a = anchorOf(before, fov);
  const b = anchorOf(after, fov);
  if (Math.abs(a.x - b.x) < 1e-9 && Math.abs(a.y - b.y) < 1e-9) return after;
  return { ...after, shape: { ...after.shape, points: after.shape.points.map(([x, y]) => [held(x + b.x - a.x), held(y + b.y - a.y)]) } };
}

// -- shapes ----------------------------------------------------------------------------------

/** The fewest points each form of shape needs. */
const LEAST = { point: 1, line: 2, polygon: 3 };

/** Whether a shape is whole: a point of one, a line of two, an outline of three. */
function shapeDrawn(shape) {
  const least = LEAST[shape?.kind] ?? Infinity;
  return (shape?.points?.length ?? 0) >= least;
}

/** A coordinate of a shape held within the reach the API takes, to a decimetre. */
const held = (metres) => round(Math.max(-SHAPE_REACH, Math.min(SHAPE_REACH, metres)));

/** A shape as the API takes it, or null: its points finite, held within reach, capped. */
function cleanShape(shape, kinds = ['point', 'line', 'polygon']) {
  if (!kinds.includes(shape?.kind) || !Array.isArray(shape.points)) return null;
  const points = shape.points
    .filter((p) => Array.isArray(p) && Number.isFinite(Number(p[0])) && Number.isFinite(Number(p[1])))
    .slice(0, shape.kind === 'point' ? 1 : MAX_SHAPE_POINTS)
    .map(([x, y]) => [held(Number(x)), held(Number(y))]);
  return shapeDrawn({ kind: shape.kind, points }) ? { kind: shape.kind, points } : null;
}

// -- clues ----------------------------------------------------------------------------------

/** Whether a clue was drawn (on the photo or the plan) rather than clicked. */
export const isDrawn = (clue) => clue?.how === 'photo' || clue?.how === 'plan';

/** A fresh id among the clues: c1, c2… one past the highest. */
export function nextClueId(clues) {
  const most = Math.max(0, ...clues.map((clue) => Number(String(clue.id).replace(/^c/, '')) || 0));
  return `c${most + 1}`;
}

/** How loosely a clue is held unless said (grid.py `Give`): what a clicked clue is sent with. */
export const GIVE_SENT = Object.freeze({ distance: 2, angle: 8, metres: 15 });
/** Whether a miss on the map may count against a place, as the analyst says it. */
export const MAPPED_IDS = ['auto', 'maybe', 'surely'];
export const cleanMapped = (id) => (MAPPED_IDS.includes(id) ? id : 'auto');

/** A new clue of `kind` clicked at `click` (`{ u, v }`), or off the frame on a `side`. */
export function newClue(clues, kind, { click = null, side = null } = {}) {
  return {
    id: nextClueId(clues),
    kind,
    how: 'click',
    click: side ? null : { u: round(click?.u ?? 0.5, 4), v: round(click?.v ?? 0.5, 4) },
    side: side ?? null,
    band: 'mid',
    distance_m: null,
    seen: true,
    sure: false,
    shape: null,
    mapped: 'auto',
  };
}

/** The kinds the clues name, in the picker's order; every kind while there is none yet. */
export function neededKinds(clues) {
  const named = new Set(clues.map((clue) => clue.kind));
  // a vehicle is never looked for on the map, and an empty outline only rules out: nothing of either is loaded here
  const kinds = GROUND_KINDS.filter((kind) => named.has(kind.id)).map((kind) => kind.id);
  return kinds.length ? kinds : GROUND_KINDS.map((kind) => kind.id);
}

/**
 * A clicked clue as the API takes it (the Clue JSON V2, `how` "click"), its bearing and slack read
 * through the lens. A drawn clue's is `lib/landmarks/draw.js` `clueJson`.
 */
export function clueJson(clue, fov) {
  const side = clue.side ?? null;
  const angles = side ? { bearing: null, slack: SIDE_SLACK } : clueAngles(clue.click?.u ?? 0.5, fov);
  const distance = Number(clue.distance_m);
  const measured = clue.distance_m !== null && clue.distance_m !== '' && Number.isFinite(distance) && distance > 0;
  return {
    id: clue.id,
    kind: clue.kind,
    how: 'click',
    bearing: angles.bearing === null ? null : round(angles.bearing, 2),
    slack: round(angles.slack, 2),
    side,
    band: measured ? bandAt(distance) : (clue.band ?? 'mid'),
    distance_m: measured ? Math.round(Math.min(distance, MEASURED_MAX)) : null,
    seen: clue.seen !== false,
    sure: canBeSure(clue.kind) && Boolean(clue.sure),
    shape: cleanShape(clue.shape, ['line', 'polygon']),
    give: { ...GIVE_SENT },
    on_eye: false,
    mapped: cleanMapped(clue.mapped),
    click: side ? null : { u: clue.click?.u ?? 0.5, v: clue.click?.v ?? 0.5 },
    trace: null,
  };
}

/**
 * A clicked clue the API or a saved search gave back, as the photo and the plan edit it; null when it
 * is not one (a drawn clue is `lib/landmarks/draw.js`'s). A search kept before clues were drawn has
 * clicks only, and reads here whole.
 */
export function clueFromJson(json) {
  if (!json || !kindOf(json.kind) || kindOf(json.kind).above || isDrawn(json)) return null;
  const side = sideOf(json.side) ? json.side : null;
  if (!side && !(json.click && Number.isFinite(json.click.u))) return null;
  const distance = Number(json.distance_m);
  return {
    id: String(json.id ?? ''),
    kind: json.kind,
    how: 'click',
    click: side ? null : { u: Number(json.click.u), v: Number.isFinite(json.click.v) ? Number(json.click.v) : 0.5 },
    side,
    band: BAND_METRES[json.band] !== undefined ? json.band : 'mid',
    distance_m: json.distance_m !== null && Number.isFinite(distance) && distance > 0 ? distance : null,
    seen: json.seen !== false,
    sure: canBeSure(json.kind) && Boolean(json.sure),
    shape: cleanShape(json.shape, ['line', 'polygon']),
    mapped: cleanMapped(json.mapped),
  };
}

/** What a set of clues says, in a line: "3 clues · 2 drawn · 1 off the frame". */
export function cluesText(clues) {
  if (!clues.length) return '';
  const drawn = clues.filter(isDrawn).length;
  const off = clues.filter((clue) => clue.side).length;
  const none = clues.filter((clue) => clue.seen === false).length;
  return [
    `${clues.length} clue${clues.length === 1 ? '' : 's'}`,
    drawn ? `${drawn} drawn` : '',
    off ? `${off} off the frame` : '',
    none ? `${none} none that way` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}
