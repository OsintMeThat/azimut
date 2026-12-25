/**
 * What a tie drawn between two cards may say: the readings offered, and what typed words mean.
 *
 * The case's own vocabulary decides (`relations.svelte.js`): a person and a unit are offered
 * "is a member of" or "leads", never a verb's slug. Words of one's own are read for a verb the
 * case knows and kept on it ("works for" is a member who works for it); between two people or
 * groups the rest is kept as the tie's own words, and between anything else as a line of this
 * wall alone.
 *
 * A place is asked which it is (`cardOffers.placeWays`): where somebody lives, where they work, or
 * where they were seen once, which holds on its day alone and so is never filed without one.
 */
import { relationOptions, relationReading, statementType } from '../relations.svelte.js';
import { placeWays } from './cardOffers.js';
import { STATES } from './day.js';
import { statedAs } from './peopleTies.js';

/** The likeliest reading first, for the pairs an analyst draws all day. */
const FIRST = ['member-of', 'leads', 'part-of', 'uses', 'owns', 'based-at', 'parent-of', 'partner-of', 'appears-in', 'posted', 'located-at', 'depicts', 'sited-at', 'instance-of'];
/** Ties between two people the registry holds as one verb and its own words. */
const BETWEEN_PEOPLE = ['brother or sister of', 'works with', 'friend of'];
const TIED = 'associated-with';

const clean = (text) => String(text ?? '').trim().toLowerCase().replace(/[.…]+$/, '')
  .replace(/^(?:is|was|are|were)\s+(?=\S+\s\S|by\b|part\b)/, '').replace(/^(?:a|an|the|his|her|their)\s+/, '').replace(/\s+/g, ' ');

/** Words people write, and the verb they mean, from the first card to the second. */
const SAID = [
  [/^(mother|father|parent|mum|mom|dad)( of)?$/, 'parent-of', 'out'],
  [/^(son|daughter|child)( of)?$/, 'parent-of', 'in'],
  [/^(married|wife|husband|spouse)( to| of)?$/, 'partner-of', 'both', 'married'],
  [/^(engaged)( to)?$/, 'partner-of', 'both', 'engaged'],
  [/^(partner|lives with)( of)?$/, 'partner-of', 'both'],
  [/^acting (commander|head|director|chief|leader) of$/, 'leads', 'out', 'acting'],
  [/^(leads|commands|runs|heads|directs|chairs|commander of|head of|director of|chief of|in charge of|manages)$/, 'leads', 'out'],
  [/^(led|commanded|run|headed|directed) by$/, 'leads', 'in'],
  [/^(member of|(?:works|worked|working) (?:for|at|in)|(?:serves|served) (?:in|with|at|under)|belongs to|employed by|employee of|(?:soldier|officer|driver|accountant|agent|spokesman|spokeswoman) (?:in|of|for|at)|staff of|in)$/, 'member-of', 'out'],
  [/^(employs|has member|counts)$/, 'member-of', 'in'],
  [/^(part of|under|subordinate to|attached to|subsidiary of|branch of|belongs to)$/, 'part-of', 'out'],
  [/^(above|over|commands|parent of|contains)$/, 'part-of', 'in'],
  [/^(owns|owner of)$/, 'owns', 'out'],
  [/^(owned by|property of|belongs to|registered to)$/, 'owns', 'in'],
  [/^(uses|user of)$/, 'uses', 'out'],
  [/^(drives|flies|carries|sails|rides|runs|rents|writes as|calls from)$/, 'uses', 'out'],
  [/^(used|driven|flown|run|carried) by$/, 'uses', 'in'],
  [/^(base of|home of)$/, 'based-at', 'in'],
  [/^(seen in|appears in|visible in|shown in|filmed in)$/, 'appears-in', 'out'],
  [/^(shows|has)$/, 'appears-in', 'in'],
  [/^(posted|published|uploaded)$/, 'posted', 'out'],
  [/^(posted|published|uploaded) by$/, 'posted', 'in'],
  [/^(filmed at|recorded at|taken at|shot at|photographed at)$/, 'located-at', 'out'],
  [/^(shows|depicts)$/, 'depicts', 'out'],
  [/^(is a|kind of|type of|model)$/, 'instance-of', 'out'],
];

/** The verbs that keep the words they were typed with, from the first card to the second. */
const KEEPS = new Set(['member-of', 'leads', 'owns', 'uses']);
/** Words that say no more than the verb itself. */
const PLAIN = new Set(['in', 'member of', 'leads', 'owns', 'owner of', 'uses', 'user of', 'belongs to']);

/** What people write of a place, and which of its ways they mean, likeliest first. */
const SAID_OF_PLACES = [
  [/^(works|office|employed|has offices?)( at| in| from)?$/, ['work', 'site', 'base']],
  [/^(lives|home|resides|staying|sleeps|born and lives)( at| in)?$/, ['home', 'base', 'kept']],
  [/^(based|stationed|garrisoned|headquartered|hq|barracks|at)( at| in)?$/, ['base', 'home', 'kept']],
  [/^(has )?(a )?(site|branch|depot|plant)( at| in)?$/, ['site', 'base']],
  [/^(kept|parked|moored|stored|registered)( at| in)?$/, ['kept', 'base']],
  [/^(seen|last seen|spotted|sighted|filmed|photographed|met|arrested|stopped|passed|visited|went|been|present)( at| in| near| by| through| to)?$/, ['seen']],
];

/** The ways a thing may be at a place: the kinds of tie the case takes of it, none when neither end is a place. */
function ofPlaces(from, to, open) {
  if (to?.type !== 'place' || !from?.type || from.type === 'place') return [];
  const may = (states) => (states === 'based-at' ? open.some((option) => option.type === 'based-at') : statementType(states)?.about?.includes(from.type));
  return placeWays(from.type).filter((way) => may(way.states))
    .map(({ id, label, states, value }) => ({ id: `place ${id}`, way: id, words: label.toLowerCase(), type: STATES[states].link ?? states, states, direction: 'out', nature: value, dated: true, moment: Boolean(STATES[states].moment) }));
}

/** The readings offered between two entities: `[{ id, words, type, direction, nature, dated, moment? }]`. */
export function readings(from, to) {
  if (!from || !to) return [];
  const rank = (type) => {
    const at = FIRST.indexOf(type);
    return at < 0 ? FIRST.length : at;
  };
  const open = relationOptions(from, to, 'relation');
  const places = ofPlaces(from, to, open);
  const out = open
    .filter((option) => option.type !== TIED && !(places.length && option.type === 'based-at'))
    .sort((a, b) => rank(a.type) - rank(b.type) || (a.direction === b.direction ? 0 : a.direction === 'out' ? -1 : 1))
    .map(({ type, direction, label }) => ({ id: `${type} ${direction}`, words: label, type, direction, nature: null, dated: Boolean(statedAs(type)) }));
  out.unshift(...places);
  if (open.some((option) => option.type === TIED)) {
    const own = (words, nature) => ({ id: `${TIED} ${words}`, words, type: TIED, direction: 'out', nature, dated: true });
    if (from.type === 'person' && to.type === 'person') out.push(...BETWEEN_PEOPLE.map((words) => own(words, words)));
    out.push(own('is tied to', null));
  }
  return out;
}

/**
 * What typed words make of a tie: one of the case's verbs when they mean one, else the case's tie
 * with these words, else a line of this wall. `{ kind: 'case' | 'wall', type, direction, nature, words, meant }`,
 * `meant` when the words are one of the case's verbs, whatever they say beside it.
 */
export function readWords(text, from, to) {
  const words = String(text ?? '').trim().slice(0, 200);
  if (!words) return null;
  const said = clean(words);
  const open = from && to ? relationOptions(from, to, 'relation') : [];
  const exact = open.find((option) => option.type !== TIED && (clean(option.label) === said || clean(relationReading(option.type, option.direction)) === said));
  if (exact) return { kind: 'case', type: exact.type, direction: exact.direction, nature: null, words, meant: true };
  const places = ofPlaces(from, to, open);
  for (const [form, ways] of places.length ? SAID_OF_PLACES : []) {
    if (!form.test(said)) continue;
    const place = ways.map((way) => places.find((one) => one.way === way)).find(Boolean);
    if (place) return { ...place, kind: 'case', words, meant: true };
  }
  for (const [form, type, way, nature = null] of SAID) {
    if (!form.test(said)) continue;
    const option = open.find((one) => one.type === type && (way === 'both' || one.direction === way));
    if (!option) continue;
    // turned round, they would read from the wrong end
    const kept = KEEPS.has(type) && option.direction === 'out' && !PLAIN.has(said) ? said : null;
    return { kind: 'case', type, direction: option.direction, nature: nature ?? kept, words, meant: true };
  }
  if (open.some((option) => option.type === TIED)) return { kind: 'case', type: TIED, direction: 'out', nature: words, words };
  return { kind: 'wall', type: null, direction: 'out', nature: null, words };
}

/** The statement a reading makes once dated: `{ states, about, other, value }`, or null when none can. */
export function statedBy({ type, states = null, direction = 'out', nature = null }, from, to) {
  const said = states ? { states, rule: STATES[states] } : statedAs(type);
  if (!said) return null;
  const [a, b] = direction === 'in' ? [to, from] : [from, to];
  const [about, other] = said.rule.subject === 'to' ? [b, a] : [a, b];
  return { states: said.states, target: said.rule.target, about, other, value: nature };
}

/**
 * Why a reading has to be given a day, or '' when it can go without: 'seen' for a sighting,
 * 'dated' where the case dates what it would replace, which an undated tie would leave standing.
 */
export function dayNeeded(reading, from, to, facts) {
  if (reading.moment) return 'seen';
  const said = statedBy(reading, from, to);
  if (!said) return '';
  const rule = STATES[said.states];
  const kind = (entry) => (rule.several ? (entry.value ?? null) === (said.value ?? null) : true);
  const one = rule.one && !(rule.several ?? '').split(' ').includes(said.value);
  const stands = (facts.said.get(`${said.states} ${said.about.id}`) ?? [])
    .some((entry) => (entry.from !== null || entry.to !== null) && kind(entry) && (one || entry.target === said.other.id));
  return stands ? 'dated' : '';
}

/** What a reading files: `{ link }` with no day, or the dated `{ statement }` once one is given. */
export function filed(reading, from, to, when = null) {
  const { type, direction = 'out', nature = null, confidence = null } = reading;
  const said = when ? statedBy(reading, from, to) : null;
  if (!said) {
    const [a, b] = direction === 'in' ? [to, from] : [from, to];
    return { link: { type, from: a.id, to: b.id, ...(nature ? { nature } : {}), ...(confidence === null ? {} : { confidence }) } };
  }
  const { states, target, about, other, value } = said;
  return {
    statement: {
      states, about: about.id, [target]: other.id, when, aboutLabel: about.label, targetLabel: other.label,
      ...(value ? { value } : {}), ...(confidence === null ? {} : { confidence: WORD[confidence] }),
    },
  };
}
const WORD = { 3: 'certain', 2: 'probable', 1: 'possible', [-1]: 'refuted' };
