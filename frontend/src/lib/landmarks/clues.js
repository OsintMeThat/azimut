/**
 * What a photo shows, as the analyst clicks it, turned into what Landmarks searches with.
 *
 * A clue is one thing the photo shows (a road, a church, a wood). Clicked on the photo it gives a
 * bearing through the lens: rectilinear, as Find reads a click (`lib/horizon/find.js` `photoOffset`),
 * relative to the photo's centre line and positive to the right. The lens is rarely known, so the
 * bearing is read at both ends of the lens the zoom words leave and the clue is searched across that
 * spread (`slack`). A thing off the frame gives a side instead (left, right, behind).
 *
 * A panorama Azimut stitched is read as Find reads one: the same degrees per pixel all along, across
 * the span its stitch says, give or take a fifth (`lib/horizon/hints.js` `STITCHED_GIVE`).
 *
 * How far each one stands is said on the plan under the photo: a top-down sketch with the eye at the
 * bottom, where the dot slides along its own ray only. Its rings are evenly spaced bands (near, mid,
 * far), not a scale, since the analyst is often wrong about distances and the engine searches each
 * band twice as wide anyway (engine/landmarks/grid.py `BAND_SLACK`). A building or a field can get an
 * outline drawn about its dot, a road or water a line across the plan.
 *
 * The plan's own frame is the engine's: the eye at (0, 0), +y ahead along the centre line, +x right.
 * Plan units put the far ring at 1; metres come out of `planMetres`.
 */
import { formatDistance } from '../measure.js';
import { photoOffset } from '../horizon/find.js';
import { STITCHED_GIVE, zoomWithin } from '../horizon/hints.js';

const RAD = Math.PI / 180;

/**
 * The eight things a clue can be, in the picker's order: what is linear, then what covers ground, then
 * what stands alone. Each has a colour, the same on the photo, the plan and the map (lib/landmarks/laid.js),
 * and a glyph (24×24 strokes).
 * `shape` is what can be drawn for it on the plan: an outline about its dot, or a line across.
 */
export const KINDS = [
  {
    id: 'road',
    label: 'Road',
    title: 'A road or a track',
    colour: '#f4f1ea',
    shape: 'line',
    glyph: 'M7.5 21 10.2 3M16.5 21 13.8 3M12 4.5v2.2M12 10v2.6M12 16v3.2',
  },
  {
    id: 'rail',
    label: 'Rail',
    title: 'A railway line',
    colour: '#a9b4c8',
    shape: null,
    glyph: 'M9.2 3 7.4 21M14.8 3l1.8 18M8.4 6.5h7.2M8 11h8M7.6 15.5h8.8M7.2 20h9.6',
  },
  {
    id: 'water',
    label: 'Water',
    title: 'A river, a lake or the sea',
    colour: '#4dd6ff',
    shape: 'line',
    glyph: 'M3 8.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0 3-1.2 4.5 0 3 1.2 4.5 0M3 13.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0 3-1.2 4.5 0 3 1.2 4.5 0M3 18.5c1.5-1.2 3-1.2 4.5 0s3 1.2 4.5 0 3-1.2 4.5 0 3 1.2 4.5 0',
  },
  {
    id: 'buildings',
    label: 'Buildings',
    title: 'A building or a group of them',
    colour: '#ff9e7a',
    shape: 'polygon',
    glyph: 'M3 21h18M5 21V10l5-3v14M10 21V4.5L17 8v13M17 21v-8l3 1.6V21M12.5 9.5h2M12.5 13h2M12.5 16.5h2',
  },
  {
    id: 'trees',
    label: 'Trees',
    title: 'A wood or a line of trees',
    colour: '#7bd88f',
    shape: null,
    glyph: 'M8 3.5 3.5 11h2.6L3 16.5h10L9.9 11h2.6L8 3.5ZM8 16.5V21M16.5 7a3.5 3.5 0 0 0-3.4 4.4 3.5 3.5 0 0 0 .9 6.6h5a3.5 3.5 0 0 0 .9-6.6A3.5 3.5 0 0 0 16.5 7ZM16.5 18v3',
  },
  {
    id: 'field',
    label: 'Field',
    title: 'Farmland or open fields',
    colour: '#e3c770',
    shape: 'polygon',
    glyph: 'M2.5 19 7 7h14.5L17 19H2.5ZM6.6 19l3.9-12M10.8 19l3.9-12M14.9 19l3.9-12',
  },
  {
    id: 'worship',
    label: 'Worship',
    title: 'A church, a mosque or a temple',
    colour: '#ff7ad9',
    shape: null,
    glyph: 'M12 2.5V6M10.4 4h3.2M6.5 21v-8.5a5.5 5.5 0 0 1 11 0V21M4 21h16M10 21v-3.5a2 2 0 0 1 4 0V21',
  },
  {
    id: 'tower',
    label: 'Tower',
    title: 'A mast, a pylon or a tower',
    colour: '#ffb547',
    shape: null,
    glyph: 'M12 2.5 7 21.5M12 2.5l5 19M5.5 7h13M9.5 7l2.5 3.5L14.5 7M8.6 13h6.8M7.7 17.5h8.6',
  },
];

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
 * what the file says (`file`, from `fileLens`) when the analyst keeps it, else what the zoom words
 * ticked leave (any lens when none is), through a rectilinear lens.
 */
export function fovRange({ zoom = [], file = false } = {}, { aspect = 16 / 9, file: said = null } = {}) {
  if (file && said?.projection === 'panorama') {
    return { min: round(said.fov * (1 - STITCHED_GIVE), 2), max: round(Math.min(360, said.fov * (1 + STITCHED_GIVE)), 2), projection: 'panorama' };
  }
  if (file && said?.fov > 0) return { min: round(said.fov * (1 - FILE_LENS_GIVE), 2), max: round(said.fov * (1 + FILE_LENS_GIVE), 2), projection: 'camera' };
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

/** Where a clue stands, as words: "12° left ±4°", "off the frame, behind". */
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

// -- the plan ------------------------------------------------------------------------------------

/**
 * The plan's rings: radius (the far ring at 1) against metres. Each band takes a third, so the near
 * ground is as roomy as the far; past 8 km the plan runs on to the engine's reach.
 */
export const PLAN_KNOTS = [
  [0, 0],
  [1 / 3, 300],
  [2 / 3, 2000],
  [1, 8000],
  [1.25, MEASURED_MAX],
];
/** The rings drawn, with what they say. */
export const RINGS = [
  { radius: 1 / 3, metres: 300 },
  { radius: 2 / 3, metres: 2000 },
  { radius: 1, metres: 8000 },
];
/** The most a dot slides out, plan units: a little past the far ring. */
export const PLAN_REACH = 1.12;
/** The least, so a dot never hides under the eye. */
export const PLAN_FLOOR = 0.04;

function along(knots, value, from, to) {
  if (!(value > 0)) return 0;
  for (let i = 1; i < knots.length; i += 1) {
    const [r0, m0] = [knots[i - 1][from], knots[i - 1][to]];
    const [r1, m1] = [knots[i][from], knots[i][to]];
    if (value <= r1 || i === knots.length - 1) return m0 + ((Math.min(value, r1) - r0) / (r1 - r0)) * (m1 - m0);
  }
  return 0;
}

/** Metres at a radius of the plan. */
export const planMetres = (radius) => along(PLAN_KNOTS, radius, 0, 1);
/** The radius of the plan a distance stands at. */
export const planRadius = (metres) => along(PLAN_KNOTS, metres, 1, 0);

/** Metres per plan unit about a radius: how an outline drawn there is sized. */
export function localScale(radius) {
  const r = Math.min(Math.max(radius, 0), PLAN_KNOTS.at(-1)[0]);
  for (let i = 1; i < PLAN_KNOTS.length; i += 1) {
    if (r <= PLAN_KNOTS[i][0]) return (PLAN_KNOTS[i][1] - PLAN_KNOTS[i - 1][1]) / (PLAN_KNOTS[i][0] - PLAN_KNOTS[i - 1][0]);
  }
  return 0;
}

/** The band a distance falls in. */
export function bandAt(metres) {
  if (metres < BANDS[0].range[1]) return 'near';
  if (metres < BANDS[1].range[1]) return 'mid';
  return 'far';
}

/** Where a band's dot rests on the plan: the middle of its third. */
export const BAND_RADIUS = { near: 1 / 6, mid: 1 / 2, far: 5 / 6 };

/**
 * How far out a clue stands on the plan: its measured distance, else the middle of its band. Past
 * `PLAN_REACH` the plan draws the dot at its edge, and the clue is still sent where it was measured.
 */
export function clueRadius(clue) {
  if (Number.isFinite(clue.distance_m)) return planRadius(clue.distance_m);
  return BAND_RADIUS[clue.band] ?? BAND_RADIUS.mid;
}

/** A point of the plan from a direction (degrees clockwise from ahead) and a radius. */
export function planPoint(direction, radius) {
  return { x: radius * Math.sin(direction * RAD), y: radius * Math.cos(direction * RAD) };
}

/** How far along a ray (degrees clockwise from ahead) a point of the plan lies, held to the plan. */
export function alongRay(point, direction) {
  const t = point.x * Math.sin(direction * RAD) + point.y * Math.cos(direction * RAD);
  return Math.min(PLAN_REACH, Math.max(PLAN_FLOOR, t));
}

/** A dot let go at a radius: the band it snaps to, its measured distance dropped. */
export function snapped(radius) {
  return { band: bandAt(planMetres(radius)), distance_m: null };
}

// -- shapes ----------------------------------------------------------------------------------

/** Whether a shape is whole: an outline of three points at least, a line of two. */
export function shapeDrawn(shape) {
  const least = shape?.kind === 'polygon' ? 3 : shape?.kind === 'line' ? 2 : Infinity;
  return (shape?.points?.length ?? 0) >= least;
}

/**
 * A shape drawn on the plan, in metres in the eye's frame (the Clue JSON's). An outline is kept as
 * drawn about its dot and sized by the plan's scale there, so it moves with the dot; a line is read
 * point by point through the rings.
 */
export function shapeMetres(shape, anchor) {
  if (!shapeDrawn(shape)) return null;
  if (shape.kind === 'polygon') {
    const k = localScale(anchor.radius);
    const centre = planPoint(anchor.direction, 1);
    const metres = planMetres(anchor.radius);
    return {
      kind: 'polygon',
      points: shape.points.map(([dx, dy]) => [held(centre.x * metres + dx * k), held(centre.y * metres + dy * k)]),
    };
  }
  return {
    kind: 'line',
    points: shape.points.map(([x, y]) => {
      const radius = Math.hypot(x, y);
      const metres = planMetres(radius);
      return radius > 0 ? [held((x / radius) * metres), held((y / radius) * metres)] : [0, 0];
    }),
  };
}

/** A coordinate of a shape held within the reach the API takes, to a decimetre. */
const held = (metres) => round(Math.max(-SHAPE_REACH, Math.min(SHAPE_REACH, metres)));

/** A shape in metres (the Clue JSON's) back on the plan, about its dot: `shapeMetres` undone. */
export function shapeOnPlan(shape, anchor) {
  if (!shape?.points?.length) return null;
  if (shape.kind === 'polygon') {
    const k = localScale(anchor.radius) || 1;
    const centre = planPoint(anchor.direction, 1);
    const metres = planMetres(anchor.radius);
    return { kind: 'polygon', points: shape.points.map(([x, y]) => [(x - centre.x * metres) / k, (y - centre.y * metres) / k]) };
  }
  return {
    kind: 'line',
    points: shape.points.map(([x, y]) => {
      const metres = Math.hypot(x, y);
      const radius = planRadius(metres);
      return metres > 0 ? [(x / metres) * radius, (y / metres) * radius] : [0, 0];
    }),
  };
}

/** The anchor a clue's shape is drawn about. */
export const anchorOf = (clue, fov) => ({ direction: clueDirection(clue, fov), radius: clueRadius(clue) });

// -- clues ----------------------------------------------------------------------------------

/** A fresh id among the clues: c1, c2… one past the highest. */
export function nextClueId(clues) {
  const most = Math.max(0, ...clues.map((clue) => Number(String(clue.id).replace(/^c/, '')) || 0));
  return `c${most + 1}`;
}

/** A new clue of `kind` clicked at `click` (`{ u, v }`), or off the frame on a `side`. */
export function newClue(clues, kind, { click = null, side = null } = {}) {
  return {
    id: nextClueId(clues),
    kind,
    click: side ? null : { u: round(click?.u ?? 0.5, 4), v: round(click?.v ?? 0.5, 4) },
    side: side ?? null,
    band: 'mid',
    distance_m: null,
    seen: true,
    sure: false,
    shape: null,
  };
}

/** The kinds the clues name, in the picker's order; every kind while there is none yet. */
export function neededKinds(clues) {
  const named = new Set(clues.map((clue) => clue.kind));
  const kinds = KINDS.filter((kind) => named.has(kind.id)).map((kind) => kind.id);
  return kinds.length ? kinds : KINDS.map((kind) => kind.id);
}

/** A clue as the API takes it (the plan's Clue JSON), its bearing and slack read through the lens. */
export function clueJson(clue, fov) {
  const side = clue.side ?? null;
  const angles = side ? { bearing: null, slack: SIDE_SLACK } : clueAngles(clue.click?.u ?? 0.5, fov);
  const distance = Number(clue.distance_m);
  const measured = clue.distance_m !== null && clue.distance_m !== '' && Number.isFinite(distance) && distance > 0;
  return {
    id: clue.id,
    kind: clue.kind,
    bearing: angles.bearing === null ? null : round(angles.bearing, 2),
    slack: round(angles.slack, 2),
    side,
    band: measured ? bandAt(distance) : (clue.band ?? 'mid'),
    distance_m: measured ? Math.round(Math.min(distance, MEASURED_MAX)) : null,
    seen: clue.seen !== false,
    sure: canBeSure(clue.kind) && Boolean(clue.sure),
    shape: shapeMetres(clue.shape, anchorOf(clue, fov)),
    click: side ? null : { u: clue.click?.u ?? 0.5, v: clue.click?.v ?? 0.5 },
  };
}

/** A clue the API or a saved search gave back, as the photo and the plan edit it. Null when it is not one. */
export function clueFromJson(json, fov) {
  if (!json || !kindOf(json.kind)) return null;
  const side = sideOf(json.side) ? json.side : null;
  if (!side && !(json.click && Number.isFinite(json.click.u))) return null;
  const distance = Number(json.distance_m);
  const clue = {
    id: String(json.id ?? ''),
    kind: json.kind,
    click: side ? null : { u: Number(json.click.u), v: Number.isFinite(json.click.v) ? Number(json.click.v) : 0.5 },
    side,
    band: BAND_RADIUS[json.band] !== undefined ? json.band : 'mid',
    distance_m: json.distance_m !== null && Number.isFinite(distance) && distance > 0 ? distance : null,
    seen: json.seen !== false,
    sure: canBeSure(json.kind) && Boolean(json.sure),
    shape: null,
  };
  const kind = json.shape?.kind;
  if ((kind === 'polygon' || kind === 'line') && Array.isArray(json.shape.points)) {
    clue.shape = shapeOnPlan({ kind, points: json.shape.points }, anchorOf(clue, fov));
  }
  return clue;
}

/** Clues read back, each with an id of its own. */
export function cluesFromJson(list, fov) {
  const out = [];
  for (const json of list ?? []) {
    const clue = clueFromJson(json, fov);
    if (!clue) continue;
    if (!clue.id || out.some((one) => one.id === clue.id)) clue.id = nextClueId(out);
    out.push(clue);
  }
  return out.slice(0, MAX_CLUES);
}

/** What a set of clues says, in a line: "3 clues · 1 off the frame". */
export function cluesText(clues) {
  if (!clues.length) return '';
  const off = clues.filter((clue) => clue.side).length;
  const none = clues.filter((clue) => clue.seen === false).length;
  return [
    `${clues.length} clue${clues.length === 1 ? '' : 's'}`,
    off ? `${off} off the frame` : '',
    none ? `${none} none that way` : '',
  ]
    .filter(Boolean)
    .join(' · ');
}
