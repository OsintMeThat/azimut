/**
 * What a search from above found, as the results and the map say it.
 *
 * A frame seen from a drone is a map whose place, turn and scale are unknown: the engine
 * (engine/landmarks/above.py) lays the layout traced on it over the area and says, for every place of
 * its centre, how well it fits there (`heat.score`, the area's best 254, 255 outside), at which turn
 * (`heat.turn`, halved) and scale (`heat.scale`, an index into `scales`). Then its best spots, each
 * traced element found, against or unknown there. The heat reads in levels of fit against the best place
 * here, never a probability. A spot reads by its turn, the metres a pixel spans and the height that
 * gives (or the heights and lenses it may be, when the lens was not said), and how many elements it finds. Its layout is laid back on the map through the spot's `ground`
 * matrix (`above/pattern.js` `layAt`), each element in its kind's colour and marked by its state, with
 * the frame's footprint and, for an oblique frame, the camera. An outline traced where the frame shows
 * nothing (`EMPTY`) is no thing found: a spot says what the map holds in it (`spot.empty`), clear or
 * against, and it is laid hatched.
 */
import { EMPTY, layAt, SCALE_ONLY } from './above/pattern.js';
import { noneOf } from './clues.js';
import { fromLocal, local } from '../horizon/find.js';
import { bytesOf, heatGrid, LOOKS, lookBytes, OUTSIDE, paintCells } from './heat.js';
import { againstLine, capital, distanceWords, stateOf } from './explain.js';
import { kindColour, shapeMiddle, STATE_COLOURS } from './laid.js';
import { facingLabel } from '../map/turnRing.js';
import { rangeText } from './sketch/edit.js';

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
  vehicle: 'vehicle',
  empty: 'empty patch',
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
  // a building is judged on the one footprint under it as itself: how alike the two are
  if (said && Number.isFinite(said.alike)) {
    const alike = Math.round(Math.min(1, Math.max(0, said.alike)) * 100);
    if (state === 'found') return `On one of the map’s buildings, ${alike}% alike`;
    return alike > 0 ? `No building of its shape on the map here, the nearest ${alike}% alike` : 'No building of its shape on the map here';
  }
  if (said && Number.isFinite(said.covered)) {
    return `${Math.round(Math.min(1, Math.max(0, said.covered)) * 100)}% of it on the map’s ${HELD[kind] ?? noun}`;
  }
  return state === 'found' ? 'Found there' : state === 'against' ? 'The map holds none there' : 'Not on the map here';
}

/** What the map holds in an empty patch at a spot, in words: "3 buildings", "40 m of road"; '' for nothing. */
export function heldWords(zone, units = 'metric') {
  const homes = Math.round(Number(zone?.buildings) || 0);
  const metres = Number(zone?.roads_m) || 0;
  return [homes > 0 ? `${homes.toLocaleString('en-US')} ${homes === 1 ? 'building' : 'buildings'}` : '', metres >= 1 ? `${nearWords(metres, units)} of road` : '']
    .filter(Boolean)
    .join(' and ');
}

/** Why an empty patch is what it is at a spot, from what the map holds in it (`spot.empty`'s) and what it rules out. */
export function emptyWhy(zone, none, units = 'metric') {
  const what = noneOf(none).what;
  const held = heldWords(zone, units);
  if (zone?.state === 'checked') return 'Checked on the imagery';
  if (zone?.state === 'against') return held ? `The map has ${held} here` : 'Ruled out on the imagery';
  if (zone?.state === 'clear') return `No ${what} on the map here`;
  return held ? `The map has ${held} here: too little to count against` : `No ${what} on the map, which is thin here: tells little`;
}

/**
 * A spot's elements one by one, in the order traced: `{ id, kind, name, state, ok, why, origin }`. A
 * vehicle only gives the scale (`state` "scale"); an empty patch is clear, against or unknown by what the
 * map holds in it (`spot.empty`). An
 * element the spot says nothing of was not read (`state` "out"): past the horizon (`dropped`), of a kind
 * not loaded (`unloaded`), or named by a tag, a filter or a query that holds nothing here (`unmatched`,
 * `{ id, says }`, in the engine's words), said so.
 */
export function elementLines(spot, elements = [], { units = 'metric', dropped = [], unloaded = [], unmatched = [] } = {}) {
  const said = new Map((spot?.elements ?? []).map((one) => [one.id, one]));
  const zones = new Map((spot?.empty ?? []).filter((one) => one?.id).map((one) => [one.id, one]));
  const list = (elements ?? []).length ? elements : (spot?.elements ?? []);
  return list.map(({ id, kind, none }) => {
    const one = said.get(id);
    const name = capital(elementName(id, list));
    const zone = kind === EMPTY ? zones.get(id) : null;
    if (zone) {
      const state = ['clear', 'against', 'checked'].includes(zone.state) ? zone.state : 'unknown';
      return { id, kind, name, state, ok: state === 'clear' || state === 'checked', why: emptyWhy(zone, none, units), origin: '' };
    }
    if (!one) {
      // a vehicle is traced for its size alone: never looked for on the map
      if (SCALE_ONLY.includes(kind)) return { id, kind, name, state: 'scale', ok: false, why: 'Gives the scale', origin: '' };
      const named = (unmatched ?? []).find((left) => left?.id === id && typeof left.says === 'string' && left.says.trim());
      const why = (dropped ?? []).includes(id)
        ? 'Past the horizon: left out'
        : named
          ? named.says.trim()
          : (unloaded ?? []).includes(kind)
            ? 'Not loaded for this area'
            : 'Not read';
      return { id, kind, name, state: 'out', ok: false, why, origin: '' };
    }
    const state = stateOf(one);
    const origin = typeof one.origin === 'string' ? one.origin.trim() : '';
    // the engine's own sentence when it says one (a traced line read against the map's roads), else read here
    const own = typeof one.why === 'string' && one.why.trim() ? one.why.trim() : '';
    return { id, kind: one.kind ?? kind, name, state, ok: state === 'found' || state === 'checked', why: own || elementWhy(one, one.kind ?? kind, units), origin };
  });
}

/**
 * What the map holds against a spot from above: "Nothing against", "Against: the second building", and
 * what is held against it past its elements (`against_more`): what the map draws there untraced, with
 * everything said traced, and a junction said to meet that the map lacks there.
 */
export function aboveAgainst(spot, elements = []) {
  const line = againstLine(spot, elements, { said: spot?.elements, name: (id) => elementName(id, elements) });
  if (!(Number(spot?.against_more) > 0)) return line;
  const untraced = spot.untraced && (Number(spot.untraced.roads_m) >= 1 || Number(spot.untraced.buildings) > 0);
  const missed = (spot.junctions?.each ?? []).some((one) => one?.state === 'missing');
  // an empty patch the map fills, by name
  const filled = (spot.empty ?? []).filter((one) => one?.state === 'against' && heldWords(one)).map((one) => elementName(one.id, elements));
  const more = [untraced ? 'what the map draws untraced' : '', missed && !untraced && !filled.length ? 'a junction it lacks' : '', ...filled].filter(Boolean);
  const said = more.length ? more.join(', ') : 'more than what was traced';
  return Number(spot?.against) > 0 ? `${line}, ${said}` : `Against: ${said}`;
}

/** A pair of positive numbers, low first, or null. */
function pairOf(value) {
  const [a, b] = Array.isArray(value) ? value.map(Number) : [];
  return a > 0 && b > 0 ? [Math.min(a, b), Math.max(a, b)] : null;
}

/**
 * How high the camera stood at a spot, as its heading says it: one height when the lens was said ("≈ 120 m
 * high"), else the heights the lenses tried give at its scale, with the lenses a typed height leaves
 * ("200–300 m high, lens 61–85°"); '' when the spot says neither.
 */
export function heightWords(spot, units = 'metric') {
  if (Number(spot?.height_m) > 0) return `≈ ${distanceWords(spot.height_m, units)} high`;
  const heights = pairOf(spot?.height_range_m);
  if (!heights) return '';
  const lens = pairOf(spot?.lens_range_deg);
  const degrees = lens ? (Math.round(lens[0]) === Math.round(lens[1]) ? `${Math.round(lens[0])}°` : `${Math.round(lens[0])}–${Math.round(lens[1])}°`) : '';
  return `${rangeText(heights[0], heights[1], units)} high${degrees ? `, lens ${degrees}` : ''}`;
}

/**
 * A spot's heading line, in the ground's words where it can: "Top faces 212° SW · 1.4 m/px (≈ 180 m high)
 * · 9 of 10 found · 1 of 2 junctions found", as a spot from the ground says "Facing 212° SW · 9 of 10 found". A
 * lens not said gives a height only as a range.
 */
export function aboveTitle(spot, units = 'metric') {
  const parts = [];
  if (Number.isFinite(spot?.turn)) parts.push(`Top faces ${facingLabel(Math.round(spot.turn) % 360)}`);
  const pixel = pixelWords(spot?.metres_per_px, units);
  const high = heightWords(spot, units);
  if (pixel) parts.push(`${pixel}/px${high ? ` (${high})` : ''}`);
  parts.push(`${spot?.found ?? 0} of ${spot?.of ?? 0} found`);
  // the traced junctions the map has there too, when some were traced
  const junctions = spot?.junctions;
  if (Number(junctions?.of) > 0) parts.push(`${Math.round(Number(junctions.found) || 0)} of ${Math.round(junctions.of)} ${junctions.of === 1 ? 'junction' : 'junctions'} found`);
  return parts.join(' · ');
}

/**
 * What the map draws under the frame at a spot that nothing traced holds, when everything in the frame was
 * said traced and it counts against the spot (`against_more`): "Untraced on the map here: 120 m of road,
 * 14 buildings"; '' when nothing more is held against it.
 */
export function untracedLine(spot, units = 'metric') {
  const untraced = spot?.untraced;
  if (!(Number(spot?.against_more) > 0) || !untraced) return '';
  const metres = Number(untraced.roads_m);
  const houses = Math.round(Number(untraced.buildings) || 0);
  const parts = [metres >= 1 ? `${distanceWords(metres, units)} of road` : '', houses > 0 ? `${houses.toLocaleString('en-US')} ${houses === 1 ? 'building' : 'buildings'}` : ''].filter(Boolean);
  return parts.length ? `Untraced on the map here: ${parts.join(', ')}` : '';
}

/** A junction named as a kind of meeting. */
const JUNCTION_WORDS = { T: 'T junction', Y: 'Y junction', cross: 'crossroads' };

/**
 * A spot's junctions one by one, after its elements: `{ id, kind, name, state, ok, why, origin }` as an
 * element's line, `name` the meeting and the lines meeting there ("T junction of the road and the second
 * road"). One the map lacks there counts against the spot only when the analyst said the lines meet.
 */
export function junctionLines(spot, junctions = [], elements = []) {
  const each = new Map((spot?.junctions?.each ?? []).filter((one) => one?.id).map((one) => [one.id, one.state]));
  const keys = uniqueKeys();
  return (junctions ?? [])
    .filter((one) => one?.id && Array.isArray(one.elements))
    .map((one) => {
      const names = one.elements.map((id) => elementName(id, elements));
      const joined = names.length > 1 ? `${names.slice(0, -1).join(', ')} and ${names.at(-1)}` : (names[0] ?? 'the lines');
      const said = each.get(one.id);
      const state = said === 'found' ? 'found' : said === 'missing' ? (one.said ? 'against' : 'unknown') : 'out';
      const why =
        state === 'found'
          ? 'The map has a junction with those arms here'
          : state === 'against'
            ? 'The map has those lines here but they do not meet, and you said they do'
            : state === 'unknown'
              ? 'The map has no junction with those arms here'
              : 'Not read here';
      const kind = elements.find((element) => element?.id === one.elements[0])?.kind ?? 'road';
      return { id: keys(`junction:${one.id}`), kind, name: capital(`${JUNCTION_WORDS[one.kind] ?? 'junction'} of ${joined}`), state, ok: state === 'found', why, origin: '' };
    });
}

/**
 * Keys made unique as they are asked: a second `k` is `k#2`. A search names its junctions itself, and a list
 * or the map keys each, so two of one name never break them.
 */
function uniqueKeys() {
  const seen = new Map();
  return (key) => {
    const n = (seen.get(key) ?? 0) + 1;
    seen.set(key, n);
    return n === 1 ? key : `${key}#${n}`;
  };
}

/** The junctions laid at a spot as dots on the map: found filled, missing hollow in the against colour. */
export function junctionShapes(spot, junctions = []) {
  if (!Array.isArray(spot?.ground)) return [];
  const each = new Map((spot?.junctions?.each ?? []).filter((one) => one?.id).map((one) => [one.id, one.state]));
  const keys = uniqueKeys();
  const out = [];
  for (const one of junctions ?? []) {
    if (!one?.id || !Array.isArray(one.at)) continue;
    const at = layAt(spot, one.at);
    if (!at) continue;
    const state = each.get(one.id);
    const found = state === 'found';
    const colour = found ? STATE_COLOURS.found : state === 'missing' ? STATE_COLOURS.against : STATE_COLOURS.plain;
    out.push({
      id: keys(`junction-${one.id}`),
      kind: 'dot',
      at,
      style: { stroke: found ? CASING : colour, strokeWidth: found ? 1.5 : 2.5, strokeOpacity: 1, fill: found ? colour : CASING, fillOpacity: found ? 1 : 0.55, radius: 6 },
      tip: `${capital(JUNCTION_WORDS[one.kind] ?? 'junction')}: ${found ? 'found on the map here' : state === 'missing' ? 'the map has none here' : 'not read here'}`,
      interactive: false,
    });
  }
  return out;
}

/** What a named element holding nothing here says, each once: "Masts aren't in the map tiles: …". */
export function unmatchedLines(unmatched) {
  return [...new Set((unmatched ?? []).map((one) => (typeof one?.says === 'string' ? one.says.trim() : '')).filter(Boolean))];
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
 * faint, and the trace's junctions found or missing there. `{ shapes, tags }`, `tags` `{ id, at, state,
 * label }` to name each with its state.
 */
export function layoutShapes(spot, elements = [], junctions = []) {
  if (!Array.isArray(spot?.ground) || !Number.isFinite(spot.lat) || !Number.isFinite(spot.lon)) return { shapes: [], tags: [] };
  const said = new Map((spot.elements ?? []).map((one) => [one.id, one]));
  const zones = new Map((spot.empty ?? []).filter((one) => one?.id).map((one) => [one.id, one]));
  const list = (elements ?? []).length ? elements : (spot.elements ?? []);
  const shapes = [];
  const tags = [];
  for (const element of list) {
    const uv = (element?.shape?.points ?? []).filter((p) => Array.isArray(p) && Number.isFinite(p[0]) && Number.isFinite(p[1]));
    if (!uv.length) continue;
    if (element.kind === EMPTY) {
      const laidOut = emptyShapes(spot, element, zones.get(element.id), list);
      shapes.push(...laidOut.shapes);
      if (laidOut.tag) tags.push(laidOut.tag);
      continue;
    }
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
  // where the traced lines meet, found or missing at this spot, over the lines
  shapes.push(...junctionShapes(spot, junctions));
  return { shapes, tags };
}

/** The state an empty patch's tag is coloured and marked in: clear as found, never said found. */
const ZONE_TAG = { clear: 'found', against: 'against', checked: 'checked', unknown: 'unknown' };

/**
 * An empty patch laid at a spot: its outline dashed and hatched (in the against colour when the map fills it,
 * haloed so), never filled as a thing, and its tag saying what the map holds there: "clear", "holds 3
 * buildings". `{ shapes, tag }`.
 */
function emptyShapes(spot, element, zone, list) {
  const ring = element.shape.points.map((point) => layAt(spot, point)).filter(Boolean);
  if (ring.length < 3) return { shapes: [], tag: null };
  const state = zone ? (ZONE_TAG[zone.state] ?? 'unknown') : 'plain';
  const colour = state === 'against' ? STATE_COLOURS.against : kindColour(EMPTY);
  const halo = state === 'against' ? { stroke: STATE_COLOURS.against, strokeWidth: 7, strokeOpacity: 0.45 } : { stroke: CASING, strokeWidth: 4, strokeOpacity: 0.35 };
  const shapes = [
    { id: `l-case-${element.id}`, kind: 'polygon', points: ring, style: halo, interactive: false },
    { id: `l-${element.id}`, kind: 'polygon', points: ring, style: { stroke: colour, strokeWidth: 2, strokeOpacity: 0.9, dash: [6, 4], fill: colour, fillOpacity: state === 'against' ? 0.1 : 0 }, interactive: false },
    ...hatchLines(ring).map((points, index) => ({ id: `l-hatch-${element.id}-${index}`, kind: 'line', points, style: { stroke: colour, strokeWidth: 1.25, strokeOpacity: 0.65 }, interactive: false })),
  ];
  const held = heldWords(zone);
  const label = !zone ? elementName(element.id, list).replace(/^the /, '') : zone.state === 'clear' ? 'clear' : held ? `holds ${held}` : zone.state === 'checked' ? 'checked' : 'empty patch';
  return { shapes, tag: { id: element.id, at: shapeMiddle({ kind: 'polygon', points: ring }), state, label } };
}

/** Lines hatching an outline (`{ lat, lon }` corners), `count` of them across it at 45°: each `[from, to]` where it lies inside. */
export function hatchLines(ring, count = 6) {
  if (!Array.isArray(ring) || ring.length < 3) return [];
  const origin = ring[0];
  // turned 45°: each line holds w = (y - x) / √2, and runs along u = (x + y) / √2
  const turned = ring.map((point) => {
    const { x, y } = local(origin, point);
    return { u: (x + y) / Math.SQRT2, w: (y - x) / Math.SQRT2 };
  });
  const ws = turned.map((p) => p.w);
  const [low, high] = [Math.min(...ws), Math.max(...ws)];
  const step = (high - low) / (count + 1);
  if (!(step > 0)) return [];
  const back = (u, w) => fromLocal(origin, { x: (u - w) / Math.SQRT2, y: (u + w) / Math.SQRT2 });
  const out = [];
  for (let k = 1; k <= count; k += 1) {
    const w = low + k * step;
    const cuts = [];
    for (let i = 0; i < turned.length; i += 1) {
      const [a, b] = [turned[i], turned[(i + 1) % turned.length]];
      if (a.w > w !== b.w > w) cuts.push(a.u + ((w - a.w) / (b.w - a.w)) * (b.u - a.u));
    }
    cuts.sort((p, q) => p - q);
    for (let j = 0; j + 1 < cuts.length; j += 2) out.push([back(cuts[j], w), back(cuts[j + 1], w)]);
  }
  return out;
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
