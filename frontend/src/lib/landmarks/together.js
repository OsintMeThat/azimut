/**
 * A pattern: things that stand together, with no camera at all (`mode` 'pattern'), as Overpass would be
 * asked "a mosque, two water towers and a junction, all within 500 m". Each thing is one of the eight kinds
 * or an OpenStreetMap tag, at least so many of it; all stand within `radius_m` of one another, and pairs
 * may be held nearer ("the mosque within 200 m of the junction").
 *
 * The store keeps it as `{ items, radius_m, pairs }`; `POST /api/landmarks/pattern` takes the items
 * switched on and the pairs between them, and answers a Result as a score from the ground does.
 */
import { kindOf } from './clues.js';
import { cleanTag } from './draw.js';
import { CARDS_MAX, zoomFor } from './closer.js';

/** How close everything stands, metres: the least and the most a pattern takes, and where it starts. */
export const RADIUS = { min: 20, max: 5000, start: 500 };
/** The most things a pattern holds. */
export const ITEMS_MAX = 20;
/** The most a thing may be asked "at least" of. */
export const AT_LEAST_MAX = 50;
/** The kinds counted one by one, which "at least" says something of (api/landmarks_pattern.py): a road or a wood is not. */
export const COUNTED = new Set(['worship', 'tower', 'buildings']);
/** The steps the radius slider takes, metres: fine near, coarse far. */
export const RADIUS_STEPS = [20, 30, 50, 75, 100, 150, 200, 300, 400, 500, 750, 1000, 1500, 2000, 3000, 4000, 5000];

/** Distances said in words, for the radius and for a pair: one press sets the metres. */
export const DISTANCE_PRESETS = Object.freeze([
  Object.freeze({ label: 'next to', metres: 50 }),
  Object.freeze({ label: 'near', metres: 300 }),
  Object.freeze({ label: 'in sight', metres: 1000 }),
]);

export const DEFAULT_TOGETHER = Object.freeze({ items: [], radius_m: RADIUS.start, pairs: [] });

const clampRadius = (value, fallback = RADIUS.start) => {
  const metres = Number(value);
  return Number.isFinite(metres) ? Math.round(Math.min(RADIUS.max, Math.max(RADIUS.min, metres))) : fallback;
};

/** A fresh thing's id: p1, p2… one past the highest. */
export function nextItemId(items) {
  const most = Math.max(0, ...items.map((one) => Number(String(one.id).replace(/^p/, '')) || 0));
  return `p${most + 1}`;
}

/** A thing as the store keeps it, or null when it is none. */
export function cleanItem(item, taken = []) {
  if (!kindOf(item?.kind)) return null;
  const id = /^[A-Za-z0-9_-]{1,40}$/.test(String(item.id ?? '')) && !taken.some((one) => one.id === item.id) ? String(item.id) : nextItemId(taken);
  const tag = cleanTag(item.tag);
  const atLeast = Number(item.at_least);
  return {
    id,
    kind: item.kind,
    ...(tag ? { tag } : {}),
    ...(COUNTED.has(item.kind) && Number.isInteger(atLeast) && atLeast > 1 ? { at_least: Math.min(AT_LEAST_MAX, atLeast) } : {}),
    mapped: item.mapped === 'maybe' ? 'maybe' : 'auto',
    ...(item.off === true ? { off: true } : {}),
  };
}

/** A pattern as the store keeps it: its things, its radius, the pairs between things it holds. */
export function cleanTogether(json) {
  const items = [];
  for (const one of Array.isArray(json?.items) ? json.items : []) {
    const item = cleanItem(one, items);
    if (item) items.push(item);
  }
  const kept = items.slice(0, ITEMS_MAX);
  const ids = new Set(kept.map((one) => one.id));
  const pairs = (Array.isArray(json?.pairs) ? json.pairs : [])
    .filter((pair) => ids.has(pair?.a) && ids.has(pair?.b) && pair.a !== pair.b)
    .map((pair) => ({ a: pair.a, b: pair.b, within_m: clampRadius(pair.within_m, RADIUS.start) }));
  return { items: kept, radius_m: clampRadius(json?.radius_m), pairs };
}

/** What `POST /api/landmarks/pattern` takes of a pattern: the things switched on, the radius, the pairs between them. */
export function togetherRequest(together) {
  const on = together.items.filter((one) => !one.off);
  const ids = new Set(on.map((one) => one.id));
  return {
    items: on.map(({ off, ...item }) => item),
    radius_m: together.radius_m,
    ...(together.pairs.some((pair) => ids.has(pair.a) && ids.has(pair.b)) ? { pairs: together.pairs.filter((pair) => ids.has(pair.a) && ids.has(pair.b)) } : {}),
  };
}

/**
 * A pattern's answer as the results read a score's: each spot's things said as its clues, and every place
 * named by how close its things stand (`within_m`), since no camera faces any way there.
 */
export function asScored(result) {
  if (!result || !Array.isArray(result.spots)) return result;
  const within = Number(result.radius_m);
  const placed = (place) => (Number.isFinite(within) ? { ...place, within_m: within } : place);
  return {
    ...result,
    spots: result.spots.map((spot) => placed(spot.clues || !spot.items ? spot : { ...spot, clues: spot.items })),
    ...(Array.isArray(result.all_but_one) ? { all_but_one: result.all_but_one.map(placed) } : {}),
  };
}

// -- looking closer at a pattern's place ---------------------------------------------------------

const EARTH_M = 6_371_008.8;
const RAD = Math.PI / 180;
/** The side of the box a thing found is looked at in, metres. */
export const FOUND_BOX_M = 60;

/** A point `east` and `north` metres from another, `[lat, lon]`. */
const moved = ({ lat, lon }, east, north) => [lat + north / EARTH_M / RAD, lon + east / (EARTH_M * Math.cos(lat * RAD)) / RAD];

/**
 * Look closer's cards for a pattern's places (`LookCloser`'s shape, built here with no route): at each
 * place, a thing not found is looked for in a disk of the pattern's radius round it, a thing found in a
 * small box round where the map has it (`at`), the ones not found first, at most `most` in all; a place
 * asked about some things only (`ids`, a place one short) has cards for those alone.
 */
export function togetherCards(spots = [], items = [], { most = CARDS_MAX } = {}) {
  const out = [];
  for (const [index, spot] of (spots ?? []).entries()) {
    if (!Number.isFinite(spot?.lat) || !Number.isFinite(spot?.lon)) continue;
    const said = new Map((spot.clues ?? spot.items ?? []).map((one) => [one?.id, one]));
    const asked = Array.isArray(spot.ids) ? new Set(spot.ids) : null;
    const ordered = (items ?? [])
      .filter((item) => item?.id && !item.off && (!asked || asked.has(item.id)))
      .map((item) => ({ item, one: said.get(item.id) }))
      .sort((a, b) => Number(isFound(a.one)) - Number(isFound(b.one)));
    for (const { item, one } of ordered) {
      if (out.length >= most) return out;
      const found = isFound(one) && Array.isArray(one?.at) && one.at.length === 2;
      const middle = found ? { lat: Number(one.at[0]), lon: Number(one.at[1]) } : { lat: spot.lat, lon: spot.lon };
      const reach = found ? FOUND_BOX_M / 2 : Math.max(20, Number(spot.within_m) || RADIUS.start);
      const polygon = found
        ? [moved(middle, -reach, reach), moved(middle, reach, reach), moved(middle, reach, -reach), moved(middle, -reach, -reach)]
        : Array.from({ length: 36 }, (_, k) => moved(middle, reach * Math.sin(k * 10 * RAD), reach * Math.cos(k * 10 * RAD)));
      const [south, west] = moved(middle, -reach, -reach);
      const [north, east] = moved(middle, reach, reach);
      out.push({
        spot: index,
        at: index,
        key: `pattern:${index}:${item.id}`,
        clue: item.id,
        polygon,
        centre: [middle.lat, middle.lon],
        bbox: [south, west, north, east],
        zoom: zoomFor(middle.lat, 2 * reach, 2 * reach),
        shape: null,
        found,
      });
    }
  }
  return out;
}

const isFound = (one) => one?.state === 'found' || one?.state === 'checked';

/** A radius as the slider shows it: "500 m", "1.5 km". */
export const radiusText = (metres) => (metres < 1000 ? `${Math.round(metres)} m` : `${Math.round(metres / 100) / 10} km`);

/** The slider's step nearest a radius, and the radius a step stands for. */
export const radiusStep = (metres) => RADIUS_STEPS.reduce((best, step, i) => (Math.abs(step - metres) < Math.abs(RADIUS_STEPS[best] - metres) ? i : best), 0);
