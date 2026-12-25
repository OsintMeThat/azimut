/**
 * What a typed name offers on a wall: what is already on it, what the case holds, or a new card.
 *
 * The first row is what Enter does. A name the wall or the case knows comes before a new one, so
 * the same person is not filed twice for having been typed twice.
 */
import { fetchAllEntities } from '../catalog.js';
import { fold } from './echelon.js';
import { linesIn, whyNoList } from './lines.js';
import { entityFor, guessType, MADE, MADE_MORE } from './peopleCards.js';

const flat = (text) => String(text ?? '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().trim().replace(/\s+/g, ' ');
const HERE = 5;
/** How much a note of the wall holds, as the server keeps it. */
const NOTE = 2000;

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

/** Why what was typed or pasted is no list, nor a note where notes are taken: a sentence, or '' when nothing stands in its way. */
export function whyNone(query, { notes = false } = {}) {
  const typed = String(query ?? '').trim();
  const list = typed.includes('\n') ? whyNoList(query) : '';
  const long = notes && typed.length > NOTE && (list || !typed.includes('\n'));
  return [list, long && `A note has 2,000 characters at most, this one would have ${typed.length.toLocaleString('en')}.`].filter(Boolean).join(' ');
}

/**
 * The rows under the field: `[{ key, kind: 'here' | 'case' | 'new' | 'many' | 'note', … }]`.
 * `here` are the entities on the wall, `found` what the case answered, `takes` the types this
 * reading of the wall holds. Somebody unknown is a `new` row marked `unknown`. A list pasted is one
 * row, `lines` being what each of them is (`lines.js`); other text of several lines names nobody,
 * and is a note or nothing (`whyNone`).
 */
export function offers({ query, here = [], found = [], takes = [], notes = false }) {
  const typed = String(query ?? '').trim();
  const onWall = new Set(here.map((entity) => entity.id));
  const rows = [];
  const lines = linesIn(query, takes.filter((type) => type !== 'note'));
  if (lines) return [{ key: 'many', kind: 'many', lines }];
  const note = notes && typed.length <= NOTE ? [{ key: 'note', kind: 'note', text: typed }] : [];
  if (typed.includes('\n')) return note;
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
  if (guess === 'note') rows.push(...note);
  if (made.length) {
    const type = made.includes(guess) ? guess : made[0];
    rows.push({ key: 'new', kind: 'new', ...entityFor(typed, type), others: made.filter((one) => one !== type) });
  }
  if (guess !== 'note') rows.push(...note);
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
