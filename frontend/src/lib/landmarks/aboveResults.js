/**
 * What a search from above found, as the results and the map say it.
 *
 * A frame seen from a drone is a map whose place, turn and scale are unknown: the engine
 * (engine/landmarks/above.py) lays the layout traced on it over the area and says, for every place of
 * its centre, how well it fits there (`heat.score`, the area's best 254, 255 outside), at which turn
 * (`heat.turn`, halved) and scale (`heat.scale`, an index into `scales`). Then its best spots, each
 * traced element found, against or unknown there. The heat reads in levels of fit against the best place
 * here, never a probability. A spot reads by its turn, the metres a pixel spans and the height that
 * gives, and how many elements it finds. Its layout is laid back on the map through the spot's `ground`
 * matrix (`above/pattern.js` `layAt`), each element in its kind's colour and marked by its state, with
 * the frame's footprint and, for an oblique frame, the camera.
 */
import { layAt } from './above/pattern.js';
import { bytesOf, heatGrid, LOOKS, lookBytes, OUTSIDE, paintCells } from './heat.js';
import { againstLine, capital, distanceWords, stateOf } from './explain.js';
import { kindColour, shapeMiddle, STATE_COLOURS } from './laid.js';
import { facingLabel } from '../map/turnRing.js';

/** Whether a result is a search from above: its frame was seen straight down or tilted. */
export const isAbove = (result) => result?.view === 'nadir' || result?.view === 'oblique';

/** The area's best place, as the heat scores it. */
export const BEST = 254;

/**
 * The levels of fit the heat is drawn in, from the best down: the least score each holds, its look, and
 * its words in the legend and under the pointer. Under the last, nothing is drawn.
 */
export const FIT_TIERS = [
  { least: 229, look: LOOKS[0], words: 'about as well as the best', cell: 'Fits about as well as the best' },
  { least: 191, look: LOOKS[1], words: 'a little less well', cell: 'Fits a little less well than the best' },
  { least: 152, look: LOOKS[2], words: 'less well', cell: 'Fits less well than the best' },
];

/** The tier a score falls in, its index in `FIT_TIERS`, or -1 under them all (or outside). */
export function fitTier(score) {
  if (!(score >= 0) || score === OUTSIDE) return -1;
  return FIT_TIERS.findIndex((tier) => score >= tier.least);
}

/**
 * The heat as numbers, decoded once per result: `{ width, height, bounds, score, turn, scale }`, the last
 * three bytes per cell. Null for a heat that does not hold together.
 */
export function decodeAboveHeat(heat) {
  const grid = heatGrid(heat);
  if (!grid) return null;
  const cells = grid.width * grid.height;
  const score = bytesOf(heat.score);
  if (score.length !== cells) return null;
  const sized = (bytes) => (bytes.length === cells ? bytes : new Uint8Array(cells).fill(OUTSIDE));
  return { ...grid, score, turn: sized(bytesOf(heat.turn)), scale: sized(bytesOf(heat.scale)) };
}

/** The picture of the heat: RGBA bytes, row 0 north, each place in its tier's look, the rest clear. */
export function aboveHeatPixels(decoded, { mercator = true, top = false } = {}) {
  const looks = Array.from({ length: 256 }, (_, score) => {
    const tier = fitTier(score);
    // the top tier alone, the analyst's default: what fits about as well as the best
    return tier < 0 || (top && tier > 0) ? null : lookBytes(FIT_TIERS[tier].look);
  });
  return { width: decoded.width, height: decoded.height, data: paintCells(decoded, (i) => looks[decoded.score[i]], { mercator }) };
}

/**
 * What the heat says at a point: `{ score, tier, turn, metresPerPx }` (`turn` degrees, `metresPerPx` read
 * off `scales`, each null when the cell has none), or null outside the grid or the area.
 */
export function aboveHeatAt(decoded, { lat, lon }, scales = []) {
  if (!decoded || !Number.isFinite(lat) || !Number.isFinite(lon)) return null;
  const { width, height, bounds } = decoded;
  if (lat < bounds.south || lat > bounds.north || lon < bounds.west || lon > bounds.east) return null;
  const row = Math.min(height - 1, Math.floor(((bounds.north - lat) / (bounds.north - bounds.south)) * height));
  const column = Math.min(width - 1, Math.floor(((lon - bounds.west) / (bounds.east - bounds.west)) * width));
  const index = row * width + column;
  const score = decoded.score[index];
  if (score === OUTSIDE) return null;
  const halved = decoded.turn[index];
  const step = decoded.scale[index];
  const metres = Number(scales?.[step]);
  return {
    score,
    tier: fitTier(score),
    turn: halved === OUTSIDE ? null : (halved * 2) % 360,
    metresPerPx: step !== OUTSIDE && Number.isFinite(metres) ? metres : null,
  };
}

const count = (n) => Math.round(Number(n) || 0).toLocaleString('en-US');

/**
 * The heat's legend, counted off its cells: a line per tier holding places, then the others not drawn,
 * `{ key, text, places, look }`. "18 places fit about as well as the best", "60 fit less well".
 */
export function fitLines(decoded) {
  if (!decoded) return [];
  const tally = new Array(FIT_TIERS.length + 1).fill(0);
  for (const score of decoded.score) {
    if (score === OUTSIDE) continue;
    const tier = fitTier(score);
    tally[tier < 0 ? FIT_TIERS.length : tier] += 1;
  }
  const lines = [];
  for (const [index, tier] of FIT_TIERS.entries()) {
    if (!tally[index]) continue;
    const who = lines.length ? '' : tally[index] === 1 ? ' place' : ' places';
    lines.push({ key: `fit${index}`, places: tally[index], look: tier.look, text: `${count(tally[index])}${who} ${tally[index] === 1 ? 'fits' : 'fit'} ${tier.words}` });
  }
  const rest = tally[FIT_TIERS.length];
  if (rest) lines.push({ key: 'rest', places: rest, look: null, text: `${count(rest)} ${lines.length ? 'others, not drawn' : 'places, none near the best'}` });
  return lines;
}

/**
 * The metres a pixel spans, in the analyst's units: "1.4 m", "0.35 m", "4 cm"; "4.6 ft", "5 in".
 */
export function pixelWords(metres, units = 'metric') {
  const m = Number(metres);
  if (!Number.isFinite(m) || m <= 0) return '';
  if (units === 'imperial') {
    const feet = m * 3.28084;
    if (feet < 1) return `${Math.max(1, Math.round(feet * 12))} in`;
    return feet < 10 ? `${feet.toFixed(1)} ft` : `${Math.round(feet)} ft`;
  }
  if (m < 0.1) return `${Math.max(1, Math.round(m * 100))} cm`;
  if (m < 1) return `${m.toFixed(2)} m`;
  return m < 10 ? `${m.toFixed(1)} m` : `${Math.round(m)} m`;
}

/** A heat cell under the pointer: "Fits about as well as the best · top faces 212° SW · 1.4 m/px". */
export function aboveCellLine(cell, units = 'metric') {
  if (!cell) return '';
  const fit = FIT_TIERS[cell.tier]?.cell ?? 'Fits far behind the best';
  const turn = Number.isFinite(cell.turn) ? ` · top faces ${facingLabel(Math.round(cell.turn) % 360)}` : '';
  const scale = Number.isFinite(cell.metresPerPx) ? ` · ${pixelWords(cell.metresPerPx, units)}/px` : '';
  return `${fit}${turn}${scale}`;
}

/** How each kind traced from above is named, one of it: a house outline is a building. */
const NOUNS = {
  road: 'road',
  rail: 'railway',
  water: 'water',
  buildings: 'building',
  trees: 'trees',
  field: 'field',
  worship: 'place of worship',
  tower: 'tower',
};
/** What the map holds of an area kind, for a share of an outline on it. */
const HELD = { buildings: 'footprints', field: 'fields', trees: 'trees', water: 'water' };
const ORDINALS = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'];

/** An element traced from above by name, "the road", "the second building": its kind, told apart by order. */
export function elementName(id, elements = []) {
  const element = (elements ?? []).find((one) => one?.id === id);
  if (!element) return `element ${id}`;
  const noun = NOUNS[element.kind] ?? element.kind ?? 'element';
  const same = elements.filter((one) => one?.kind === element.kind);
  const index = same.findIndex((one) => one.id === id);
  if (same.length < 2) return `the ${noun}`;
  return index < ORDINALS.length ? `the ${ORDINALS[index]} ${noun}` : `${noun} ${index + 1}`;
}

/** A short distance as an element's fit says it: "3 m", "40 m", "1.2 km"; "10 ft". */
function nearWords(metres, units) {
  const m = Number(metres);
  if (units === 'imperial') {
    const feet = m * 3.28084;
    return feet < 100 ? `${Math.max(1, Math.round(feet))} ft` : distanceWords(m, units);
  }
  return m < 10 ? `${Math.max(1, Math.round(m))} m` : distanceWords(m, units);
}

/** Why an element is what it is at a spot, from how it fits there: a line by how far off, an outline by how much lies on its kind. */
export function elementWhy(said, kind, units = 'metric') {
  const noun = NOUNS[kind] ?? kind;
  const state = stateOf(said);
  if (said && 'off_m' in said) {
    if (said.off_m === null || !Number.isFinite(said.off_m)) return `No ${noun} on the map near it`;
    if (state === 'found') return `On the map’s ${noun}, ${nearWords(said.off_m, units)} off on average`;
    return `${nearWords(said.off_m, units)} from the map’s ${noun} on average`;
  }
  if (said && Number.isFinite(said.covered)) {
    return `${Math.round(Math.min(1, Math.max(0, said.covered)) * 100)}% of it on the map’s ${HELD[kind] ?? noun}`;
  }
  return state === 'found' ? 'Found there' : state === 'against' ? 'The map holds none there' : 'Not on the map here';
}

/**
 * A spot's elements one by one, in the order traced: `{ id, kind, name, state, ok, why, origin }`. An
 * element the spot says nothing of was not read (`state` "out"): past the horizon (`dropped`) or of a
 * kind not loaded (`unloaded`), said so.
 */
export function elementLines(spot, elements = [], { units = 'metric', dropped = [], unloaded = [] } = {}) {
  const said = new Map((spot?.elements ?? []).map((one) => [one.id, one]));
  const list = (elements ?? []).length ? elements : (spot?.elements ?? []);
  return list.map(({ id, kind }) => {
    const one = said.get(id);
    const name = capital(elementName(id, list));
    if (!one) {
      const why = (dropped ?? []).includes(id) ? 'Past the horizon: left out' : (unloaded ?? []).includes(kind) ? 'Not loaded for this area' : 'Not read';
      return { id, kind, name, state: 'out', ok: false, why, origin: '' };
    }
    const state = stateOf(one);
    const origin = typeof one.origin === 'string' ? one.origin.trim() : '';
    return { id, kind: one.kind ?? kind, name, state, ok: state === 'found' || state === 'checked', why: elementWhy(one, one.kind ?? kind, units), origin };
  });
}

/** What the map holds against a spot from above: "Nothing against", "Against: the second building". */
export function aboveAgainst(spot, elements = []) {
  return againstLine(spot, elements, { said: spot?.elements, name: (id) => elementName(id, elements) });
}

/**
 * A spot's heading line, in the ground's words where it can: "Top faces 212° SW · 1.4 m/px (≈ 180 m high)
 * · 9 of 10 found", as a spot from the ground says "Facing 212° SW · 9 of 10 found".
 */
export function aboveTitle(spot, units = 'metric') {
  const parts = [];
  if (Number.isFinite(spot?.turn)) parts.push(`Top faces ${facingLabel(Math.round(spot.turn) % 360)}`);
  const pixel = pixelWords(spot?.metres_per_px, units);
  if (pixel) parts.push(`${pixel}/px${Number(spot?.height_m) > 0 ? ` (≈ ${distanceWords(spot.height_m, units)} high)` : ''}`);
  parts.push(`${spot?.found ?? 0} of ${spot?.of ?? 0} found`);
  return parts.join(' · ');
}

/** The most elements found at a spot with nothing against it, for the spots' tiers (0 for none). */
export function aboveClearBest(spots) {
  return Math.max(0, ...(spots ?? []).filter((spot) => spot && (spot.against ?? 0) === 0).map((spot) => Number(spot.found) || 0));
}

/** The search's scale, in a line: "Searched 1.2 m/px to 2.4 m/px, from the height." */
export function scaleLine(result, units = 'metric') {
  const [low, high] = Array.isArray(result?.scale?.metres_per_px) ? result.scale.metres_per_px : [];
  if (!(low > 0) || !(high > 0)) return '';
  const from = { typed: ', as said', height: ', from the height', sizes: ', from the sizes traced' }[result.scale.source] ?? '';
  const span = Math.abs(high - low) / high < 0.01 ? `${pixelWords(low, units)}/px` : `${pixelWords(low, units)}/px to ${pixelWords(high, units)}/px`;
  return `Searched ${span}${from}.`;
}

/** The elements left out past the horizon, in a sentence: "The road lies past the horizon: left out." */
export function droppedLine(dropped, elements = []) {
  const ids = (dropped ?? []).filter((id) => id != null);
  if (!ids.length) return '';
  const names = ids.map((id) => elementName(id, elements));
  const joined = names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
  return `${capital(joined)} ${ids.length === 1 ? 'lies' : 'lie'} past the horizon: left out.`;
}

/** A kind named as a whole. */
const PLURALS = { road: 'Roads', rail: 'Railways', water: 'Water', buildings: 'Buildings', trees: 'Trees', field: 'Fields', worship: 'Places of worship', tower: 'Towers' };

/** The kinds the area's map data was loaded without, in a sentence: "Roads and fields weren't loaded for this area…". */
export function unloadedKindsLine(kinds) {
  const list = (kinds ?? []).filter((kind) => typeof kind === 'string' && kind);
  if (!list.length) return '';
  const names = list.map((kind, i) => (i ? (PLURALS[kind] ?? kind).toLowerCase() : (PLURALS[kind] ?? capital(kind))));
  const joined = names.length === 1 ? names[0] : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
  const was = list.length === 1 && list[0] === 'water' ? "wasn't" : "weren't";
  return `${joined} ${was} loaded for this area: load the map data again.`;
}

// -- on the map ---------------------------------------------------------------------------

/** What casts a line off the imagery under it, and the frame's own colour. */
const CASING = '#0b0d10';
export const FRAME_COLOUR = '#ffffff';

/** A list of frame points laid on the ground, cut where they pass the horizon: the runs of two or more. */
function runs(points) {
  const out = [];
  let run = [];
  for (const point of points) {
    if (point) run.push(point);
    else {
      if (run.length >= 2) out.push(run);
      run = [];
    }
  }
  if (run.length >= 2) out.push(run);
  return out;
}

/**
 * The traced layout laid at a spot as surface shapes: each element where the spot's `ground` puts it, in
 * its kind's colour, against it haloed in the against colour, unknown dashed, one the spot did not read
 * faint. `{ shapes, tags }`, `tags` `{ id, at, state, label }` to name each with its state.
 */
export function layoutShapes(spot, elements = []) {
  if (!Array.isArray(spot?.ground) || !Number.isFinite(spot.lat) || !Number.isFinite(spot.lon)) return { shapes: [], tags: [] };
  const said = new Map((spot.elements ?? []).map((one) => [one.id, one]));
  const list = (elements ?? []).length ? elements : (spot.elements ?? []);
  const shapes = [];
  const tags = [];
  for (const element of list) {
    const uv = (element?.shape?.points ?? []).filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
    if (!uv.length) continue;
    const state = said.has(element.id) ? stateOf(said.get(element.id)) : 'plain';
    const colour = kindColour(element.kind);
    const width = element.kind === 'road' ? 2.5 : 2;
    const faint = state === 'unknown' || state === 'plain';
    const halo =
      state === 'against'
        ? { stroke: STATE_COLOURS.against, strokeWidth: width + 5, strokeOpacity: 0.55 }
        : { stroke: CASING, strokeWidth: width + 2, strokeOpacity: faint ? 0.3 : 0.45 };
    const style = {
      stroke: colour,
      strokeWidth: width,
      strokeOpacity: state === 'plain' ? 0.5 : faint ? 0.75 : 0.95,
      ...(state === 'unknown' ? { dash: [5, 4] } : state === 'plain' ? { dash: [2, 4] } : {}),
    };
    const laid = uv.map((point) => layAt(spot, point));
    const pieces = [];
    if (element.shape.kind === 'polygon') {
      const ring = laid.filter(Boolean);
      if (ring.length >= 3) {
        pieces.push({ kind: 'polygon', points: ring });
        const fill = state === 'found' || state === 'checked' ? 0.2 : state === 'against' ? 0.14 : 0.06;
        shapes.push({ id: `l-case-${element.id}`, kind: 'polygon', points: ring, style: halo, interactive: false });
        shapes.push({ id: `l-${element.id}`, kind: 'polygon', points: ring, style: { ...style, fill: colour, fillOpacity: fill }, interactive: false });
      }
    } else {
      for (const [index, run] of runs(laid).entries()) {
        const suffix = index ? `-${index}` : '';
        pieces.push({ kind: 'line', points: run });
        shapes.push({ id: `l-case-${element.id}${suffix}`, kind: 'line', points: run, style: halo, interactive: false });
        shapes.push({ id: `l-${element.id}${suffix}`, kind: 'line', points: run, style, interactive: false });
      }
    }
    if (pieces.length) tags.push({ id: element.id, at: shapeMiddle(pieces[0]), state, label: elementName(element.id, list).replace(/^the /, '') });
  }
  return { shapes, tags };
}

/** A `[lat, lon]` pair as a point, or null. */
const pointOf = (pair) => (Array.isArray(pair) && Number.isFinite(pair[0]) && Number.isFinite(pair[1]) ? { lat: pair[0], lon: pair[1] } : null);

/**
 * The frame's footprint at a spot, dashed, its top edge drawn whole so the turn reads; for an oblique
 * frame, the camera where it stood and its line of sight to the frame's centre. `{ shapes, tags }`.
 */
export function frameShapes(spot, view) {
  const shapes = [];
  const tags = [];
  const corners = (spot?.frame ?? []).map(pointOf);
  if (corners.length === 4 && corners.every(Boolean)) {
    shapes.push({
      id: 'frame',
      kind: 'polygon',
      points: corners,
      style: { stroke: FRAME_COLOUR, strokeWidth: 1.5, strokeOpacity: 0.75, dash: [6, 4], fill: FRAME_COLOUR, fillOpacity: 0.04 },
      interactive: false,
    });
    shapes.push({ id: 'frame-top', kind: 'line', points: [corners[0], corners[1]], style: { stroke: FRAME_COLOUR, strokeWidth: 2.5, strokeOpacity: 0.9 }, interactive: false });
  }
  const camera = view === 'oblique' ? pointOf(spot?.camera_at) : null;
  if (camera) {
    const centre = pointOf(spot.frame_centre);
    if (centre) shapes.push({ id: 'sight', kind: 'line', points: [camera, centre], style: { stroke: FRAME_COLOUR, strokeWidth: 1, strokeOpacity: 0.7, dash: [3, 4] }, interactive: false });
    shapes.push({ id: 'camera', kind: 'dot', at: camera, style: { stroke: CASING, strokeWidth: 2, strokeOpacity: 0.9, fill: FRAME_COLOUR, fillOpacity: 1, radius: 5 }, interactive: false });
    tags.push({ id: 'camera', at: camera, state: 'camera', label: 'camera' });
  }
  return { shapes, tags };
}
