/**
 * What a card may be tied to, by what it is: "a leader" for a unit, "a parent" for a person, and
 * what a place is to it.
 *
 * The case's vocabulary decides which verbs two types take (`relations.svelte.js`), so a type
 * added there is offered here; only the words of the question are this module's.
 */
import { entityTypes } from '../entityTypes.svelte.js';
import { relationOptions } from '../relations.svelte.js';
import { STATES } from './day.js';

/** `[the menu's words, what is asked]`, from the subject and from the other end. */
const ASKS = {
  'part-of': [['The unit it is under', 'Which unit is it under?'], ['A unit under it', 'Which unit is under it?']],
  'led-by': [['Its leader', 'Who leads it?'], ['A unit they lead', 'What do they lead?']],
  'based-at': [['A place', 'Which place?'], ['Who is here', 'Who or what is here?']],
  'member-of': [['Where they belong', 'What do they belong to?'], ['One of its people', 'Who belongs to it?']],
  'parent-of': [['A child', 'Whose parent are they?'], ['A parent', 'Whose child are they?']],
  'partner-of': [['A partner', 'Who is their partner?']],
  'associated-with': [['Somebody they know', 'Who are they tied to?']],
  uses: [['Something they use', 'What do they use?'], ['Who uses it', 'Who uses it?']],
  owns: [['Something they own', 'What do they own?'], ['Its owner', 'Who owns it?']],
};
const ORDER = {
  person: ['led-by in', 'member-of out', 'partner-of out', 'parent-of in', 'parent-of out', 'associated-with out', 'based-at out', 'uses out', 'owns out'],
  organization: ['part-of out', 'led-by out', 'based-at out', 'part-of in', 'member-of in', 'associated-with out', 'owns out', 'uses out', 'member-of out', 'owns in'],
};

/**
 * What a place is to a person, a unit or a thing, one of which is always asked: a place where
 * somebody was seen once is not their home. `value` is what the tie keeps of it.
 */
const PLACES = {
  person: [['home', 'Lives there', 'based-at', 'home'], ['work', 'Works there', 'based-at', 'work'], ['seen', 'Seen there', 'seen-at', null]],
  organization: [['base', 'Based there', 'based-at', null], ['site', 'Has a site there', 'based-at', 'site'], ['seen', 'Seen there', 'seen-at', null]],
};
const KEPT = [['kept', 'Kept there', 'based-at', null], ['seen', 'Seen there', 'seen-at', null]];
/** `[{ id, label, states, value }]` for the type of what is placed. */
export const placeWays = (type) => (PLACES[type] ?? KEPT).map(([id, label, states, value]) => ({ id, label, states, value }));

/** The kind of place there may be none of, by its id: a home, a base. A van's or a workplace's is not said. */
export const noPlace = (type) => ({ person: 'home', organization: 'base' })[type] ?? null;

/** What to write in the words of a tie, an example of each; none for a tie that takes no words. */
export const WORDS_FOR = Object.freeze({
  'associated-with': 'brother of, works with…', 'partner-of': 'married, engaged…', 'member-of': 'accountant, driver…',
  'led-by': 'acting, deputy…', owns: '60 %, since the sale…', uses: 'drives, rents…',
});

/** The types the other end may be. */
export function endsFor(type, states, way) {
  const { link, subject } = STATES[states];
  if (!link) return [];
  // the relation runs from the statement's subject, or toward it ("leads" is said of the leader)
  const direction = (way === 'out') === (subject === 'from') ? 'out' : 'in';
  return entityTypes().filter((entry) => relationOptions(type, entry.type, 'relation')
    .some((option) => option.type === link && (option.direction === direction || STATES[states].both))).map((entry) => entry.type);
}

/** What replaces a tie one has one of at a time, said before who it is. */
const THEN = { 'led-by': 'Somebody else since…', 'part-of': 'Another unit since…', 'based-at': 'Somewhere else since…' };
/** `{ words, offer }` to say what a tie became from a day on, null for one that others do not end. */
export function nextOf(type, { states, target, nature }) {
  if (!THEN[states] || !target) return null;
  const way = states === 'based-at' ? placeWays(type).find((one) => one.states === states && one.value === (nature ?? null)) : null;
  if (states === 'based-at' && (!way || (STATES[states].several ?? '').split(' ').includes(way.value ?? '-'))) return null;
  const offer = offersFor(type).find((one) => one.id === `${states} out`);
  return offer ? { words: THEN[states], offer: { ...offer, kind: way?.id ?? null } } : null;
}

/** `[{ id, states, way, label, asks, types }]`, the likeliest first. */
export function offersFor(type) {
  const offers = Object.entries(ASKS).flatMap(([states, ways]) => ways.map(([label, asks], i) => {
    const way = i ? 'in' : 'out';
    return { id: `${states} ${way}`, states, way, label, asks, types: endsFor(type, states, way) };
  })).filter((offer) => offer.types.length);
  const order = ORDER[type] ?? [];
  const at = (offer) => (order.includes(offer.id) ? order.indexOf(offer.id) : order.length);
  return offers.sort((a, b) => at(a) - at(b));
}
