/**
 * What a typed name offers on a wall: what is already on it, what the case holds, or a new card,
 * which the box that creates then asks about.
 *
 * The first row is what Enter does. A name the wall or the case knows comes before a new one, so
 * the same person is not filed twice for having been typed twice.
 */
import { fetchAllEntities } from '../catalog.js';
import { fold } from './echelon.js';
import { linesIn } from './lines.js';
import { unknownName } from './peopleFace.js';

const flat = (text) => String(text ?? '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim().replace(/\s+/g, ' ');
const HERE = 5;

/** How well a name answers what was typed: 0 whole, 1 its start, 2 a word of it, 3 inside it; null when not. */
export function matched(entity, query) {
  const asked = flat(query);
  if (!asked) return null;
  let best = null;
  const names = [entity.label, entity.attrs?.aliases, entity.attrs?.plate, entity.attrs?.handle].filter((name) => typeof name === 'string');
  for (const name of names.map(flat)) {
    const rank = name === asked ? 0
      : name.startsWith(asked) ? 1
        : asked.split(' ').every((word) => name.split(/[\s@_.,-]+/).some((part) => part.startsWith(word))) ? 2
          : name.includes(asked) ? 3 : null;
    if (rank !== null && (best === null || rank < best)) best = rank;
  }
  return best;
}

const SAID_UNKNOWN = ['unknown', 'unidentified', 'unnamed', 'somebody', 'someone'];
const asksUnknown = (typed) => /^\?+$/.test(typed) || (typed.length > 2 && SAID_UNKNOWN.some((word) => word.startsWith(typed.toLowerCase())));

/**
 * The rows under the field: `[{ key, kind: 'here' | 'case' | 'new' | 'many', … }]`. `here` are the
 * entities on the wall, `found` what the case answered, `takes` the types this reading of the wall
 * holds. "?" and "unknown" name somebody seen and not named yet, each told apart. A list pasted is
 * one row, `lines` being what each of them is (`lines.js`); other text of several lines names nobody.
 */
export function offers({ query, here = [], found = [], takes = [] }) {
  const typed = String(query ?? '').trim();
  const onWall = new Set(here.map((entity) => entity.id));
  const rows = [];
  const lines = linesIn(query, takes.filter((type) => type !== 'note'));
  if (lines) return [{ key: 'many', kind: 'many', lines }];
  if (typed.includes('\n')) return [];
  if (typed) {
    here.map((entity) => ({ entity, rank: matched(entity, typed) })).filter((row) => row.rank !== null)
      .sort((a, b) => a.rank - b.rank || a.entity.label.localeCompare(b.entity.label)).slice(0, HERE)
      .forEach(({ entity }) => rows.push({ key: `here ${entity.id}`, kind: 'here', entity }));
  }
  const ranked = found.filter((entity) => !onWall.has(entity.id));
  if (typed) ranked.sort((a, b) => (matched(a, typed) ?? 9) - (matched(b, typed) ?? 9));
  for (const entity of ranked) rows.push({ key: `case ${entity.id}`, kind: 'case', entity });
  if (!typed) return rows;
  if (takes.includes('person') && asksUnknown(typed)) return [...rows, { key: 'new', kind: 'new', label: unknownName([...here, ...found]) }];
  // a name known whole leads, wherever it stands
  const whole = (row) => matched(row.entity, typed) === 0;
  rows.sort((a, b) => Number(whole(b)) - Number(whole(a)));
  rows.push({ key: 'new', kind: 'new', label: typed.slice(0, 300) });
  return rows;
}

/**
 * What the case already holds of a list, line by line, or null: the one thing of that kind by that
 * name. Two of a name are not told apart here, so neither is taken for the one meant.
 */
export async function heldOf(caseId, lines, { read = fetchAllEntities } = {}) {
  const key = ({ type, label }) => `${type} ${fold(label)}`;
  const named = new Map();
  for (const entity of await read(caseId, { types: [...new Set(lines.map((line) => line.type))] })) {
    if (entity.status !== 'suggested') named.set(key(entity), [...(named.get(key(entity)) ?? []), entity]);
  }
  return lines.map((line) => { const known = named.get(key(line)) ?? []; return known.length === 1 ? known[0] : null; });
}
