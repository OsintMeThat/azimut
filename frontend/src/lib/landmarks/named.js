/**
 * What a clue or a pattern's thing is named by, more closely than its kind, one at a time: an
 * OpenStreetMap tag (`tag`, `key=value`), an Overpass tag filter (`filter`, `[shop][name~"^BLA",i]`,
 * engine/landmarks/filters.py), or a whole Overpass query (`query`, the script editor's, run over the loaded
 * area). Whichever is said last stands: naming one lets the other two go.
 */
import { tagLabel } from './tags.js';
import { noneOf } from './clues.js';

/** An OpenStreetMap tag as a clue may name it, `key=value` or `key=*` (engine/landmarks/tags.py), or null. */
export const TAG_PATTERN = /^[A-Za-z0-9_:.-]{1,64}=(\*|[^\x00-\x1f=]{1,128})$/;
export const cleanTag = (tag) => (typeof tag === 'string' && TAG_PATTERN.test(tag.trim()) ? tag.trim() : null);

/** The longest filter and query the routes take (api/landmarks.py: filters `TEXT_MAX`, a query as a thing). */
export const FILTER_MAX = 500;
export const QUERY_MAX = 8000;

/** A filter as kept: trimmed, within its length; null when it is not one. */
export const cleanFilter = (text) => (typeof text === 'string' && text.trim() && text.trim().length <= FILTER_MAX ? text.trim() : null);
/** A query as kept: trimmed, within its length; null when it is not one. */
export const cleanQuery = (text) => (typeof text === 'string' && text.trim() && text.trim().length <= QUERY_MAX ? text.trim() : null);

/** What an item is named by, as the routes take it: `{ tag }`, `{ filter }`, `{ query }`, or nothing. */
export function namedOf(item) {
  const query = cleanQuery(item?.query);
  if (query) return { query };
  const filter = cleanFilter(item?.filter);
  if (filter) return { filter };
  const tag = cleanTag(item?.tag);
  return tag ? { tag } : {};
}

const NAMINGS = ['tag', 'filter', 'query'];

/**
 * A patch naming an item one way lets the other ways go: `{ tag: 'x' }` clears its filter and query, and
 * `{ tag: null }` (a kind picked alone) clears all three. A patch naming none leaves them as they are.
 */
export function namingPatch(patch) {
  if (!patch || !NAMINGS.some((key) => key in patch)) return patch;
  const out = { ...patch };
  for (const key of NAMINGS) if (!patch[key]) out[key] = null;
  return out;
}

// -- a building's storeys and height -----------------------------------------------------------------

/** The most storeys and metres a building may be said to have (api/landmarks.py `FLOORS_MOST`, `HEIGHT_MOST_M`). */
export const FLOORS_MOST = 200;
export const HEIGHT_MOST_M = 1000;

/**
 * A range typed as the analyst says it, "3", "3-4", "3–4" or "10 to 15", as `[least, most]`; whole numbers
 * for storeys (`whole`), up to `most`. Null when it does not read.
 */
export function readRange(text, { whole = false, most = Infinity } = {}) {
  const parts = String(text ?? '').trim().split(/\s*(?:-|–|—|to)\s*/).filter(Boolean).map(Number);
  if (!parts.length || parts.length > 2 || parts.some((n) => !Number.isFinite(n) || n <= 0 || n > most || (whole && !Number.isInteger(n)))) return null;
  const [a, b = a] = parts;
  return [Math.min(a, b), Math.max(a, b)];
}

/** A range as a field shows it: "3", "3–4". */
export const rangeText = (range) => (Array.isArray(range) && range.length === 2 ? (range[0] === range[1] ? `${range[0]}` : `${range[0]}–${range[1]}`) : '');

/** A building's storeys and height as the routes take them, each `[least, most]` when said; nothing for another kind. */
export function storeysOf(item) {
  if (item?.kind !== 'buildings') return {};
  const floors = Array.isArray(item.floors) ? readRange(rangeText(item.floors), { whole: true, most: FLOORS_MOST }) : null;
  const height = Array.isArray(item.height_m) ? readRange(rangeText(item.height_m), { most: HEIGHT_MOST_M }) : null;
  return { ...(floors ? { floors } : {}), ...(height ? { height_m: height } : {}) };
}

/** A filter or a query shortened for a row: its first line, a few dozen characters. */
export function shortText(text, most = 34) {
  const line = String(text ?? '').trim().split('\n').find((one) => one.trim() && !one.trim().startsWith('//') && !one.trim().startsWith('[out')) ?? '';
  const flat = line.trim().replace(/\s+/g, ' ');
  return flat.length > most ? `${flat.slice(0, most - 1)}…` : flat;
}

/** How a row names an item: its tag's label, its filter or script shortened, an empty outline what it rules out, else its kind's label. */
export function itemName(item, kindLabel = '') {
  if (item?.kind === 'empty') return noneOf(item.none).label;
  const named = namedOf(item);
  if (named.query) return `Script: ${shortText(named.query, 26)}`;
  if (named.filter) return shortText(named.filter);
  if (named.tag) return tagLabel(named.tag);
  return kindLabel;
}

/** What an item's hover says it is named by, or ''. */
export function namedTitle(item) {
  const named = namedOf(item);
  return named.query ? 'An Overpass script, run over the loaded area' : named.filter ? `Overpass filter ${named.filter}` : named.tag ?? '';
}
