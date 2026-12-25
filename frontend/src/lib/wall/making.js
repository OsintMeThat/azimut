/**
 * What the box that creates knows: the kinds it can make, what a name typed in it says by itself,
 * and which of the case's own look like it.
 */
import { fold, readArm, readEchelon } from './echelon.js';
import { entityFor } from './peopleCards.js';

/** A `force` and a `unit` are organizations of the case; every other kind is an entity type. */
export const typeOf = (kind) => (kind === 'force' || kind === 'unit' ? 'organization' : kind);
export const isUnitKind = (kind) => kind === 'force' || kind === 'unit';

const NAMES = {
  force: 'An army, a militia, a company…', unit: '54th Mechanized Brigade', person: 'A name', organization: 'A company, a club, an office…', place: 'A name, or coordinates',
  account: '@handle', phone: '+44 20 7946 0958', vehicle: 'A name or a plate', email: 'name@example.org', domain: 'example.org', ip: '203.0.113.7',
};
/** What the field of the name shows while it is empty. */
export const namedLike = (kind) => NAMES[kind] ?? 'A name';

/** What a kind asks besides its name, `[{ key, label, like }]`. */
const ASKS = {
  person: [{ key: 'role', label: 'Job or role', like: 'Journalist' }],
  vehicle: [{ key: 'plate', label: 'Plate', like: 'QM 4471' }],
};
export const asksOf = (kind) => ASKS[kind] ?? [];

/** What a name says of itself: a unit's size and kind, a place's coordinates, a vehicle's plate. */
export function readName(name, kind) {
  if (!isUnitKind(kind)) return entityFor(name, kind).attrs;
  const [arm, echelon] = [readArm(name), readEchelon(name)];
  return { ...(arm && { arm }), ...(echelon && { echelon }) };
}

/** How near a name of the case is to what was typed: 3 the same, 2 its start, 1 every word that tells it apart, 0 not. */
function nearness(typed, words, label) {
  const name = fold(label);
  if (name === typed) return 3;
  if (name.startsWith(typed)) return 2;
  return words.length && words.every((word) => ` ${name}`.includes(` ${word}`)) ? 1 : 0;
}
/**
 * The ones of the case a typed name may be, the nearest first. "Brigade" alone looks like none in
 * particular: the words of a size or a kind do not tell a unit apart.
 */
export function likely(rows, name, most = 3) {
  const typed = fold(name);
  if (typed.length < 3) return [];
  const words = typed.split(' ').filter((word) => word.length > 2 && !readEchelon(word) && !readArm(word));
  return rows.map((row) => ({ row, near: nearness(typed, words, row.label) })).filter((one) => one.near)
    .sort((a, b) => b.near - a.near || a.row.label.localeCompare(b.row.label)).slice(0, most).map((one) => one.row);
}
/** The ones of the case whose name holds what was typed, all of them for nothing typed. */
export function holding(rows, name) {
  const words = fold(name).split(' ').filter(Boolean);
  return rows.filter((row) => { const label = fold(row.label); return words.every((word) => label.includes(word)); });
}
