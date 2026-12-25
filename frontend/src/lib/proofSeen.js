/**
 * Who or what a proof shows: the composer's list, and what a save does to it.
 *
 * The case answers for the list (`engine/proofseen.py`). A row is
 * `{ key, entity, of, model, count, condition }`, its entities by id: a person or a unit is
 * only seen; a model or a named vehicle may say whose it is, how many and in what state,
 * which files a dated statement resting on the proof. A row the case holds from somewhere
 * else comes back with `mine: false`: it is listed, and never sent. A loss the unit already
 * counts carries that statement's id as `same`: the proof becomes one more source of it.
 */
import { sentence } from './wall/words.js';

const ACTORS = ['person', 'organization'];
export const THINGS = ['vehicle', 'vessel', 'aircraft', 'structure'];
export const MODEL = 'equipment-type';
/** What may be seen, and what a typed name may be filed as. */
export const SEEN_TYPES = [...ACTORS, MODEL, ...THINGS];
export const SEEN_NEW = ['person', 'organization', MODEL, 'vehicle'];
/** The states a thing is seen in: the plain sight first. */
export const SEEN_STATES = Object.freeze([
  { id: '', label: 'Seen' }, { id: 'destroyed', label: 'Destroyed' }, { id: 'damaged', label: 'Damaged' }, { id: 'abandoned', label: 'Abandoned' },
]);

const FIELDS = ['entity', 'of', 'model', 'count', 'condition'];
export const fieldsOf = (row) => ({ entity: row.entity, of: row.of ?? null, model: row.model ?? null, count: row.count ?? null, condition: row.condition || '' });
const alike = (a, b) => FIELDS.every((name) => fieldsOf(a)[name] === fieldsOf(b)[name]);
const joined = (row) => (typeof row.same === 'string' && row.same ? { same: row.same } : {});

/** The rows of a document or an answer that are this proof's own, in one shape. */
export function normalizeSeen(raw) {
  if (!Array.isArray(raw)) return [];
  return raw.filter((row) => row && typeof row.key === 'string' && typeof row.entity === 'string' && row.mine !== false)
    .map((row) => ({ key: row.key, ...fieldsOf(row), ...joined(row) }));
}

/** What the case filed itself or somebody else did, listed under the proof's own. */
export const heldElsewhere = (raw) => (Array.isArray(raw) ? raw.filter((row) => row?.mine === false).map((row) => ({ key: row.key, ...fieldsOf(row) })) : []);

let made = 0;
export const newRow = (entity) => ({ key: `s${Date.now().toString(36)}${(made++).toString(36)}`, entity, of: null, model: null, count: null, condition: '' });

/** What a kind of thing may say of itself, and whose it may be. */
export function asksOf(type) {
  if (type === MODEL) return { owners: ['organization'], count: true, model: false, state: true };
  if (THINGS.includes(type)) return { owners: ['organization', 'person'], count: false, model: type !== 'structure', state: true };
  return null;
}

/** `{ key: fields }`, what each row was last read as. */
export const shownAs = (rows) => Object.fromEntries(rows.map((row) => [row.key, fieldsOf(row)]));

/** The list as a save sends it: each row beside what the analyst was shown, so the case can
 *  tell a change made here from one made meanwhile somewhere else. */
export const askedSeen = (rows, was) => rows.map((row) => ({ key: row.key, ...fieldsOf(row), ...joined(row), ...(was[row.key] ? { was: was[row.key] } : {}) }));

/**
 * The list after the case answered `back`: a row left as it stood in `base` takes what the case
 * says of it, or leaves with it; one changed since stays in hand.
 */
export function settleSeen(rows, base, back) {
  const answers = new Map(normalizeSeen(back).map((row) => [row.key, row]));
  const here = new Set(rows.map((row) => row.key));
  const kept = rows.flatMap((row) => {
    const known = base[row.key];
    if (!known || !alike(row, known)) return [row];
    return answers.has(row.key) ? [answers.get(row.key)] : [];
  });
  return [...kept, ...[...answers.values()].filter((row) => !here.has(row.key) && !base[row.key])];
}

/** The dates the rows' statements take from the proof, by row: `null` for a proof with none. */
export const datesOf = (back) => Object.fromEntries((back ?? []).filter((row) => row.mine !== false && 'dated' in row).map((row) => [row.key, row.dated ?? null]));

/** How many statements the next save moves to another date. */
export const movingDates = (rows, dated, when) => rows.filter((row) => row.key in dated && (dated[row.key] ?? '') !== (when ?? '').trim()).length;

/** Whether a row files a statement, which carries the proof's date. */
export const states = (row, type) => Boolean(asksOf(type) && (row.of || row.count || row.condition));

/** What a row says a unit lost, `{ unit, model }`, or null: what may be counted already. */
export function lossOf(row, type) {
  const model = type === MODEL ? row.entity : row.model;
  return row.of && model && row.condition ? { unit: row.of, model } : null;
}

/** A row in words, as its statement reads: "41st Brigade lost 3 × T-90M". */
export function seenWords(row, cards) {
  const thing = cards[row.entity];
  if (!thing) return '';
  const owner = row.of ? cards[row.of]?.label : null;
  if (thing.type === MODEL && owner) return sentence('equipped-with', owner, thing.label, row);
  const name = row.count ? `${row.count} × ${thing.label}` : thing.label;
  const said = owner ? `${owner} uses ${name}` : name;
  return row.condition ? `${said}, ${row.condition}` : said;
}

const several = (n) => (n === 1 ? '1 statement' : `${n} statements`);

/** What a save did to the list, one line each: `done` from the server, `left` the names it let go of. */
export function seenSaid(done, left = []) {
  const lines = [];
  if (left.length) lines.push(`${left.join(', ')}: taken off this proof somewhere else, so not filed again.`);
  if (done?.dated) lines.push(`${several(done.dated)} moved to the proof's date.`);
  if (done?.trashed) lines.push(`${several(done.trashed)} moved to the Trash.`);
  return lines;
}
