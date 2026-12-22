/**
 * The OpenStreetMap tags a clue may name beyond its kind, for those who want Overpass's precision: a
 * water tower rather than any tower, a school rather than any building.
 *
 * The catalogue (`GET /api/landmarks/tags/catalogue`) is every tag the map data can carry, each with its
 * label, its group, the kind it falls under (or none), its geometry, other words for it and its source.
 * Once an area is loaded, `GET /api/landmarks/tags/{prepared}` says how many of each it holds: a tag
 * found a few times there tells far more than one found everywhere, and one found nowhere can only count
 * against every place. Both are read once and kept for the page's life.
 *
 * The eight kinds stay the simple way; a tag is a clue said more precisely, its kind kept for its colour
 * and its glyph.
 */
import { api as http } from '../api.js';
import { TAG_PATTERN } from './named.js';

/** A tag found at most this many times in the area is rare there: it tells the most. */
export const RARE_MAX = 5;
/** The most rows the picker lists for a search typed. */
export const ROWS_MAX = 60;

/** "man_made=water_tower" as words: "Water tower". */
export function humanTag(tag) {
  const value = String(tag ?? '').split('=').pop() ?? '';
  const words = value.replace(/[_:]+/g, ' ').trim();
  return words ? words[0].toUpperCase() + words.slice(1) : String(tag ?? '');
}

/** An entry as the routes give it, the odd fields made safe; null when it is not one. */
export function cleanEntry(entry) {
  const tag = typeof entry?.tag === 'string' ? entry.tag.trim() : '';
  if (!TAG_PATTERN.test(tag)) return null;
  const count = Number(entry.count);
  return {
    tag,
    label: typeof entry.label === 'string' && entry.label.trim() ? entry.label.trim() : humanTag(tag),
    group: typeof entry.group === 'string' && entry.group.trim() ? entry.group.trim() : 'Other',
    kind: typeof entry.kind === 'string' && entry.kind ? entry.kind : null,
    // the kind the engine reads it as, which a clue naming it must carry
    readsAs: typeof entry.reads_as === 'string' && entry.reads_as ? entry.reads_as : null,
    geometry: ['point', 'line', 'area'].includes(entry.geometry) ? entry.geometry : null,
    synonyms: Array.isArray(entry.synonyms) ? entry.synonyms.filter((word) => typeof word === 'string') : [],
    source: typeof entry.source === 'string' ? entry.source : '',
    ...(Number.isFinite(count) && count >= 0 ? { count: Math.round(count) } : {}),
    ...(typeof entry.pack === 'string' && entry.pack ? { pack: entry.pack } : {}),
  };
}

/** A list of entries as a route answered it (`{ tags }` or a bare list), cleaned, each tag once. */
export function cleanEntries(answer) {
  const list = Array.isArray(answer) ? answer : Array.isArray(answer?.tags) ? answer.tags : [];
  const seen = new Set();
  const out = [];
  for (const one of list) {
    const entry = cleanEntry(one);
    if (!entry || seen.has(entry.tag)) continue;
    seen.add(entry.tag);
    out.push(entry);
  }
  return out;
}

/** How telling a tag is in the area: 'none' found there, 'rare' a few, 'common', or null with no count. */
export function rareness(entry) {
  if (!Number.isFinite(entry?.count)) return null;
  if (entry.count === 0) return 'none';
  return entry.count <= RARE_MAX ? 'rare' : 'common';
}

/** A count as the picker says it: "3 here", "none mapped" (the map holds none: not that none stand there), or ''. */
export function countText(entry) {
  if (!Number.isFinite(entry?.count)) return '';
  return entry.count === 0 ? 'none mapped' : `${entry.count.toLocaleString('en-US')} here`;
}

const fold = (text) =>
  String(text ?? '')
    .toLowerCase()
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '');

/**
 * The entries a search typed finds, best first: a label starting with it, then a word of the label or
 * another word for it starting with it, then the tag itself holding it. Empty, every entry. With counts,
 * those the area holds come before those it lacks.
 */
export function searchTags(entries, query = '') {
  const asked = fold(query).trim();
  const scored = [];
  for (const entry of entries) {
    let rank = 0;
    if (asked) {
      const label = fold(entry.label);
      const words = [label, ...entry.synonyms.map(fold)].flatMap((text) => text.split(/[\s/-]+/));
      if (label.startsWith(asked)) rank = 3;
      else if (words.some((word) => word.startsWith(asked)) || entry.synonyms.some((word) => fold(word).startsWith(asked))) rank = 2;
      else if (fold(entry.tag).includes(asked.replace(/\s+/g, '_')) || label.includes(asked)) rank = 1;
      else continue;
    }
    const held = entry.count === undefined ? 0 : entry.count > 0 ? 1 : -1;
    scored.push({ entry, rank, held });
  }
  scored.sort((a, b) => b.rank - a.rank || b.held - a.held || a.entry.label.localeCompare(b.entry.label));
  return scored.map((one) => one.entry);
}

/** Entries by their group, the groups in the order they first come, each group's entries kept in order. */
export function groupTags(entries) {
  const groups = new Map();
  for (const entry of entries) {
    if (!groups.has(entry.group)) groups.set(entry.group, []);
    groups.get(entry.group).push(entry);
  }
  return [...groups].map(([group, list]) => ({ group, entries: list }));
}

/** The geometry a clue's form draws, as the catalogue says it. */
export const GEOMETRY_OF = { point: 'point', line: 'line', polygon: 'area' };

/**
 * The kind a clue takes for a tag: the one the engine reads the tag as (a clue naming a tag of the tiles
 * must carry it), else the tag's family, else the one it had, else the form's.
 */
export function kindForTag(entry, current = null, form = 'point') {
  if (entry?.readsAs) return entry.readsAs;
  if (entry?.kind) return entry.kind;
  if (current) return current;
  return form === 'line' ? 'road' : form === 'polygon' ? 'buildings' : 'tower';
}

// -- read once, kept for the page's life ---------------------------------------------------------

let catalogue = null;
let asking = null;
const counts = new Map();

/** The labels read so far, so a tag kept on a clue reads as words before the picker ever opens. */
const labels = new Map();
const learn = (entries) => {
  for (const entry of entries) labels.set(entry.tag, entry.label);
  return entries;
};

/** A tag as the picker names it: the catalogue's label once read, its words until then. */
export const tagLabel = (tag) => labels.get(tag) ?? humanTag(tag);

/** The catalogue, read once: `[]` while the app offers none. */
export async function readCatalogue(api = http) {
  if (catalogue) return catalogue;
  asking ??= api
    .get('/api/landmarks/tags/catalogue')
    .then((answer) => (catalogue = learn(cleanEntries(answer))))
    .catch(() => [])
    .finally(() => (asking = null));
  return asking;
}

/**
 * What a loaded area holds of each tag: `{ read, entries, note, pack }`, `read` whether the area answered
 * (its entries then the tags it holds, any other held nowhere), `pack` how a country pack stands for it
 * (`{ state, offer }`). Read once per loading, until a pack lands (`forgetCounts`).
 */
export async function readCounts(prepared, api = http) {
  if (!prepared) return { read: false, entries: [], note: '', pack: null };
  if (counts.has(prepared)) return counts.get(prepared);
  try {
    const answer = await api.get(`/api/landmarks/tags/${encodeURIComponent(prepared)}`);
    const pack = answer?.pack && typeof answer.pack === 'object' ? { state: String(answer.pack.state ?? ''), offer: typeof answer.pack.offer === 'string' ? answer.pack.offer : '' } : null;
    const read = { read: true, entries: learn(cleanEntries(answer)), note: typeof answer?.note === 'string' ? answer.note : '', pack };
    // a pack still being read for the area answers again later: not kept
    if (pack?.state !== 'reading') counts.set(prepared, read);
    return read;
  } catch {
    return { read: false, entries: [], note: '', pack: null };
  }
}

/** What an area holds is read again: a pack came in for it. */
export function forgetCounts() {
  counts.clear();
}

/** Lets what was read go: for tests, and nothing else. */
export function forgetTags() {
  catalogue = null;
  asking = null;
  counts.clear();
  labels.clear();
}
