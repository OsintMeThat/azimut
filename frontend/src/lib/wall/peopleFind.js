/**
 * What a typed name offers on a wall: what is already on it, what the case holds, or a new card.
 *
 * The first row is what Enter does. A name the wall or the case knows comes before a new one, so
 * the same person is not filed twice for having been typed twice.
 */
import { entityFor, guessType, linesIn, MADE, MADE_MORE } from './peopleCards.js';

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

/** Somebody nobody named yet, told apart from those already there: "Unknown person 2". */
function unknownRow(known) {
  const names = new Set(known.map((entity) => entity.label));
  let label = 'Unknown person';
  for (let i = 2; names.has(label); i += 1) label = `Unknown person ${i}`;
  return { key: 'unknown', kind: 'new', unknown: true, type: 'person', label, attrs: {}, others: [] };
}

/**
 * The rows under the field: `[{ key, kind: 'here' | 'case' | 'new' | 'many' | 'note', … }]`.
 * `here` are the entities on the wall, `found` what the case answered, `takes` the types this
 * reading of the wall holds. Somebody unknown is a `new` row marked `unknown`.
 */
export function offers({ query, here = [], found = [], takes = [], notes = false }) {
  const typed = String(query ?? '').trim();
  const onWall = new Set(here.map((entity) => entity.id));
  const rows = [];
  const lines = linesIn(query);
  if (lines) {
    const type = takes.includes(guessType(lines[0])) ? guessType(lines[0]) : takes[0];
    return [{ key: 'many', kind: 'many', lines, type }];
  }
  if (typed) {
    here.map((entity) => ({ entity, rank: matched(entity, typed) })).filter((row) => row.rank !== null)
      .sort((a, b) => a.rank - b.rank || a.entity.label.localeCompare(b.entity.label)).slice(0, HERE)
      .forEach(({ entity }) => rows.push({ key: `here ${entity.id}`, kind: 'here', entity }));
  }
  const ranked = found.filter((entity) => !onWall.has(entity.id));
  if (typed) ranked.sort((a, b) => (matched(a, typed) ?? 9) - (matched(b, typed) ?? 9));
  for (const entity of ranked) rows.push({ key: `case ${entity.id}`, kind: 'case', entity });
  const nobody = takes.includes('person') ? unknownRow([...here, ...found]) : null;
  if (!typed) return nobody ? [...rows, nobody] : rows;
  if (nobody && asksUnknown(typed)) return [...rows, nobody];
  const whole = (row) => matched(row.entity, typed) === 0;
  // a name known whole leads, wherever it stands
  rows.sort((a, b) => Number(whole(b)) - Number(whole(a)));
  const guess = guessType(typed);
  const made = [...MADE, ...MADE_MORE].filter((type) => takes.includes(type));
  if (notes && guess === 'note') rows.push({ key: 'note', kind: 'note', text: typed });
  if (made.length) {
    const type = made.includes(guess) ? guess : made[0];
    rows.push({ key: 'new', kind: 'new', ...entityFor(typed, type), others: made.filter((one) => one !== type) });
  }
  if (notes && guess !== 'note') rows.push({ key: 'note', kind: 'note', text: typed });
  return rows;
}
