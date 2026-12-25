/**
 * What the wall's card says of the thing picked, at the day read: its ties from either end,
 * its history as dated lines, its equipment, and where each of them comes from.
 *
 * `lib/wall/day.js` answers for a day; this only turns those answers round (who a person leads,
 * what stands on a base) and puts them in the order and the words a card reads in. Nothing here
 * writes: `lib/wall/cardActs.js` does.
 */
import { formatTemporalValue } from '../timeline.js';
import { dayAt, dayOf, heldAll, heldAt, historyOf, isoOf, placesAt, sightingsOf, STATES, sureness } from './day.js';

/** How sure, on both of the case's scales: a tie takes the number, a statement the word. */
export const LEVELS = Object.freeze([
  { value: 3, word: 'certain', label: 'Certain' },
  { value: 2, word: 'probable', label: 'Probable' },
  { value: 1, word: 'possible', label: 'Possible' },
  { value: -1, word: 'refuted', label: 'Ruled out' },
]);

/** What comes before the other name, read from the subject and from the other end. */
const LEADS_IN = {
  'part-of': ['Part of', 'Holds'],
  'led-by': ['Led by', 'Leads'],
  'based-at': ['Based at', 'Base of'],
  'member-of': ['Member of', 'Has as member'],
  'parent-of': ['Parent of', 'Child of'],
  'partner-of': ['Partner of', 'Partner of'],
  'associated-with': ['Tied to', 'Tied to'],
  owns: ['Owns', 'Owned by'],
  uses: ['Uses', 'Used by'],
  'equipped-with': ['Equipped with', 'Seen with'],
  ended: ['Merged into', 'Took in'],
  'seen-at': ['Seen at', 'Seen here'],
};
/** What a place is to who is tied to it (`placeWays`), in place of "Based at". */
const PLACE_LEADS = { home: ['Lives at', 'Home of'], work: ['Works at', 'Workplace of'], site: ['Has a site at', 'Site of'] };
/** Said when the case answers that there is none. */
const NONE = { 'part-of': 'Under no known unit', 'led-by': 'No known leader', 'based-at': 'No known base' };

const LINK_STATES = new Map(Object.entries(STATES).filter(([, rule]) => rule.link).map(([states, rule]) => [rule.link, states]));
/** What a tie of the case states when it is dated, or null when no statement says that. */
export const statesOf = (linkType) => LINK_STATES.get(linkType) ?? null;

/** Words ending so already lead to the other name: "brother of", "seen with". */
const OPEN_ENDED = /\s(of|to|with|by|for|at|in|from|near)$/i;
const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

/**
 * What to write before the other name, and after it when the tie has words of its own:
 * "brother of" leads, "cousins" follows.
 */
export function leadOf({ states, way, nature }) {
  const words = String(nature ?? '').trim();
  if (states === 'based-at' && PLACE_LEADS[words]) return { lead: PLACE_LEADS[words][way === 'in' ? 1 : 0], after: '' };
  if (words && way !== 'in' && OPEN_ENDED.test(words)) return { lead: capital(words), after: '' };
  const lead = LEADS_IN[states]?.[way === 'in' ? 1 : 0] ?? '';
  return { lead, after: words };
}
export const noneOf = (states, nature = null) => (states === 'based-at' && nature === 'home' ? 'No known home' : NONE[states] ?? 'None known');

/** A line of history in words: `{ lead, other, name, after }`, the name between the two. */
export function lineOf(line, attrs = {}) {
  if (line.states === 'named') return { lead: 'Called', name: line.value };
  if (line.states === 'ended' && line.way === 'out') return { lead: endWords({ condition: line.condition, target: line.other, attrs }), other: line.other };
  if (!line.other) return { lead: noneOf(line.states, line.nature) };
  const { lead, after } = leadOf(line);
  return { lead, other: line.other, after };
}

// -- one tie, by its id ----------------------------------------------------------------------

/**
 * A tie or a statement as the card edits it, whichever of the two the case keeps it as:
 * `{ kind, id, type, states, subject, target, value, when, confidence, nature, count, condition,
 * cites, against, verbatim, method, status, by }`. `nature` is its own words ("brother of",
 * "home"), whichever of the two keeps them; `value` is a name. `confidence` is the number, null
 * when nobody rated it. `against` is the statements that contradict it, on either side.
 */
export function tieOf(facts, kind, id) {
  const scene = facts?.scene;
  if (kind === 'link') {
    const link = scene?.links?.find((row) => row.id === id);
    if (!link) return null;
    const states = statesOf(link.type);
    const subject = states && STATES[states].subject === 'to' ? 'to' : 'from';
    return {
      kind, id, type: link.type, states, subject: link[subject], target: link[subject === 'to' ? 'from' : 'to'], value: null,
      when: null, confidence: link.confidence ?? null, nature: link.nature ?? null, count: null, condition: null,
      cites: [], against: [], verbatim: null, method: null, status: link.status, by: link.by ?? null,
    };
  }
  const claim = scene?.statements?.find((row) => row.id === id);
  if (!claim) return null;
  const rule = STATES[claim.states];
  const target = rule && rule.target !== 'value' ? claim[rule.target] ?? null : null;
  return {
    kind: 'statement', id, type: null, states: claim.states, subject: claim.about, target, value: rule?.target === 'value' ? claim.value ?? null : null,
    when: claim.when ?? null, confidence: claim.confidence ? sureness(claim.confidence) : null,
    nature: rule?.target === 'value' ? null : claim.value ?? null, count: claim.count ?? null, condition: claim.condition ?? null,
    cites: claim.cites ?? [], against: contraryTo(scene, claim), verbatim: claim.verbatim ?? null, method: claim.method ?? null,
    status: claim.status, by: claim.by ?? null, label: claim.label,
  };
}

function contraryTo(scene, claim) {
  const named = new Set(claim.contradicts ?? []);
  for (const other of scene.statements) if ((other.contradicts ?? []).includes(claim.id)) named.add(other.id);
  return [...named].filter((id) => scene.statements.some((row) => row.id === id && row.status !== 'suggested'));
}

/** The undated tie saying the same of the same two, when the case holds it beside a statement. */
export function pairLink(facts, states, subject, target) {
  const rule = STATES[states];
  if (!rule?.link || !target) return null;
  const from = rule.subject === 'to' ? target : subject;
  const to = rule.subject === 'to' ? subject : target;
  return facts.scene.links.find((link) => link.type === rule.link && link.status !== 'suggested'
    && ((link.from === from && link.to === to) || (rule.both && link.from === to && link.to === from))) ?? null;
}

// -- the ties of one thing, at a day ---------------------------------------------------------

const facing = new WeakMap();
/** For each statement and target, what may point at it: who a person ever led, who a base ever held. */
function facingOf(facts) {
  const known = facing.get(facts);
  if (known) return known;
  const index = new Map();
  for (const map of [facts.base, facts.said]) {
    for (const [key, entries] of map) {
      const cut = key.indexOf(' ');
      const states = key.slice(0, cut);
      if (STATES[states]?.both) continue; // read from either end already
      for (const { target } of entries) {
        if (!target) continue;
        const face = `${states} ${target}`;
        if (!index.has(face)) index.set(face, new Set());
        index.get(face).add(key.slice(cut + 1));
      }
    }
  }
  facing.set(facts, index);
  return index;
}
const facers = (facts, states, id) => facingOf(facts).get(`${states} ${id}`) ?? [];

/**
 * Every tie of a thing that day, from both ends: `[{ key, kind, id, states, type, way, other,
 * nature, since, until, confidence, disputed, rivals }]`. `way` is 'out' when the thing is the
 * subject. A tie a thing has one of keeps its row when the case says there is none (`other` null).
 * Where it was seen is no tie of that day: `seenOf` has it.
 */
export function rowsOf(facts, id, day) {
  const rows = [];
  const put = (states, way, other, held) => {
    const kind = held.statement ? 'statement' : 'link';
    rows.push({
      key: `${states}:${way}:${other ?? ''}`, kind, id: held.statement ?? held.link,
      states, type: STATES[states].link, way, other, nature: held.value ?? null,
      since: held.since, until: held.until, confidence: held.confidence, disputed: held.disputed, rivals: held.rivals,
    });
  };
  for (const [states, rule] of Object.entries(STATES)) {
    // a name, an end, a count and a sighting each have their own place on the card
    if (['named', 'ended', 'equipped-with', 'seen-at'].includes(states)) continue;
    const several = rule.several ? placesAt : rule.one ? null : (all, one, on) => heldAll(all, states, one, on);
    const of = (one) => several?.(facts, one, day) ?? [];
    const held = rule.one ? heldAt(facts, states, id, day) : null;
    if (several) for (const one of of(id)) put(states, 'out', one.target, one);
    if (held && (!several || !held.target)) put(states, 'out', held.target, held);
    if (rule.both) continue;
    for (const subject of facers(facts, states, id)) {
      for (const one of several ? of(subject) : [heldAt(facts, states, subject, day)]) if (one?.target === id) put(states, 'in', subject, one);
    }
  }
  for (const link of facts.scene?.links ?? []) {
    if (statesOf(link.type) || link.status === 'suggested' || link.confidence === -1) continue;
    if (link.from !== id && link.to !== id) continue;
    const way = link.from === id ? 'out' : 'in';
    rows.push({
      key: link.id, kind: 'link', id: link.id, states: null, type: link.type, way, other: way === 'out' ? link.to : link.from,
      nature: link.nature ?? null, since: null, until: null, confidence: sureness(link.confidence), disputed: false, rivals: [],
    });
  }
  return rows;
}

/**
 * Where a thing was seen, or, for a place, who was seen there, the last first: `[{ key, id, who,
 * place, when, confidence, disputed }]`, `when` the date as it was filed.
 */
export function seenOf(facts, id) {
  const of = (who) => sightingsOf(facts, who).map(({ statement, target, raw, day, confidence, disputed }) => ({ key: statement, id: statement, who, place: target, when: raw, day, confidence, disputed }));
  const there = [...facers(facts, 'seen-at', id)].flatMap((who) => of(who).filter((row) => row.place === id));
  return [...of(id), ...there].sort((a, b) => (b.day ?? -Infinity) - (a.day ?? -Infinity));
}

/**
 * The same with what the proofs add: one with a place and a day in which the thing is seen says it
 * was there, unless a sighting rests on it already. `proofs` as `…/entities/{id}/proofs` lists them.
 */
export function sightRows(facts, id, proofs = []) {
  const said = seenOf(facts, id);
  const resting = new Set(said.flatMap((row) => tieOf(facts, 'statement', row.id).cites));
  // the same place on the same day is said already
  const known = new Set(said.map((row) => `${row.place} ${row.day}`));
  const read = proofs.filter((proof) => proof.seen && proof.when && !resting.has(proof.id)).flatMap((proof) => proof.places
    .map((place) => ({ key: `${proof.id} ${place.id}`, proof, who: id, place: place.id, label: place.label, when: proof.when, day: dayOf(proof.when) ?? spanOf(proof.when)?.[0] ?? null })))
    .filter((row) => !known.has(`${row.place} ${row.day}`));
  return [...said, ...read].sort((a, b) => (b.day ?? -Infinity) - (a.day ?? -Infinity));
}

/**
 * How a unit or a company ended, once it has: `{ words, target, statement, since, on }`, or null.
 * The words lead to the name of what it merged into when there is one, `on` is the day in words.
 */
export function endOf(facts, id, day) {
  const held = STATES.ended && heldAt(facts, 'ended', id, day);
  if (!held) return null;
  const condition = facts.claims.get(held.statement)?.condition ?? null;
  const words = endWords({ condition, target: held.target, attrs: facts.scene.entities[id]?.attrs });
  // what it merged into may not be on the wall
  const known = !held.target || Boolean(facts.scene.entities[held.target]);
  return {
    words: known ? words : `${words} another`, target: known ? held.target : null, statement: held.statement,
    since: held.since, on: held.since === null ? '' : startWords(facts, held.since, [held.statement]),
  };
}
/** "Merged into", "Destroyed", "Disbanded" for a unit, "Closed" for a company. */
export function endWords({ condition = null, target = null, attrs = {} }) {
  if (target) return 'Merged into';
  if (condition === 'destroyed') return 'Destroyed';
  return attrs?.echelon || attrs?.arm ? 'Disbanded' : 'Closed';
}

/** What the case holds against a tie of this thing, or once held: ruled out, and shown apart. */
export function ruledOutOf(facts, id) {
  const touches = (tie) => tie && (tie.subject === id || tie.target === id);
  const links = (facts.scene?.links ?? []).filter((link) => link.confidence === -1 && link.status !== 'suggested').map((link) => tieOf(facts, 'link', link.id));
  const claims = (facts.scene?.statements ?? []).filter((claim) => claim.confidence === 'refuted' && claim.status !== 'suggested').map((claim) => tieOf(facts, 'statement', claim.id));
  return [...links, ...claims].filter(touches);
}

/** What a program proposed about this thing and nobody kept yet. */
export function waitingOf(facts, id) {
  const touches = (tie) => tie && (tie.subject === id || tie.target === id);
  return [
    ...facts.waiting.links.map((link) => tieOf(facts, 'link', link.id)),
    ...facts.waiting.statements.map((claim) => tieOf(facts, 'statement', claim.id)),
  ].filter(touches);
}

/** Whose side a unit is on that day, as this wall says it of the force it stands under. */
export function sideOf(facts, spec, id, day) {
  const { sides = {} } = spec?.orbat ?? {};
  return sides[commandsOf(facts, id, day).find((unit) => sides[unit])] ?? 'unknown';
}

/** A unit and every command over it that day, the nearest first. */
export function commandsOf(facts, id, day) {
  const seen = new Set();
  for (let unit = id; unit && !seen.has(unit); unit = heldAt(facts, 'part-of', unit, day)?.target) seen.add(unit);
  return [...seen];
}

/**
 * What already answers for a tie a thing has one of, or null: `{ held }`, the one
 * of that day, null when the case only says it of others. A new one then needs a day of its own.
 * `value` tells a home from a base; several workplaces never stand in each other's way.
 */
export function standsFor(facts, states, subject, day, value = null) {
  const rule = STATES[states];
  if (!rule.one || !subject || (rule.several ?? '').split(' ').includes(value ?? '-')) return null;
  const kind = (entry) => !rule.several || (entry.value ?? null) === value;
  const held = rule.several ? placesAt(facts, subject, day).find(kind) ?? null : heldAt(facts, states, subject, day);
  const known = [facts.said, facts.base].flatMap((map) => map.get(`${states} ${subject}`) ?? []).some((entry) => entry.confidence !== -1 && kind(entry));
  return known ? { held } : null;
}

// -- its history -----------------------------------------------------------------------------

/**
 * What changed for a thing, in order: `[{ key, day, on, from, to, until, states, way, other, value,
 * nature, statement }]`. Only dated lines: what always held is in its ties, and what was only seen
 * once is in `seenOf`. `from` is null for a tie of which only the end is known; its `day` is that
 * end. `on` and `until` are the two in words.
 */
export function historyOfThing(facts, id) {
  const lines = [];
  const add = (states, way, subject, part, next) => {
    const day = part.from ?? (part.statement ? part.to : null) ?? null;
    if (day === null || (way === 'in' && part.target !== id)) return;
    const value = STATES[states].target === 'value';
    const said = [part.statement, next?.statement].filter(Boolean);
    const until = (part.to ?? null) === null ? '' : endsWords(facts, part.to, said);
    lines.push({
      key: `${states}:${way}:${subject}:${part.statement ?? part.link}:${day}`, day, from: part.from, to: part.to ?? null, states, way,
      on: part.from === null ? until : startWords(facts, day, said), until,
      other: way === 'in' ? subject : value ? null : part.target, value: value ? part.target : null, nature: value ? null : part.value ?? null,
      statement: part.statement ?? null, link: part.link ?? null,
      condition: part.statement ? facts.claims.get(part.statement)?.condition ?? null : null,
    });
  };
  /** One at a time through the days, or each statement by its own dates. */
  const partsOf = (states, rule, subject) => {
    const several = (part) => !rule.one || (rule.several ?? '').split(' ').includes(part.value ?? '-');
    const dated = (facts.said.get(`${states} ${subject}`) ?? []).filter((entry) => entry.confidence !== -1 && several(entry));
    if (!rule.one) return dated.map((part) => [part]);
    const through = historyOf(facts, states, subject);
    return [...through.map((part, i) => [part, through[i + 1]]).filter(([part]) => !part.nothing), ...dated.map((part) => [part])];
  };
  for (const [states, rule] of Object.entries(STATES)) {
    if (states === 'equipped-with' || rule.moment) continue;
    for (const [part, next] of partsOf(states, rule, id)) add(states, 'out', id, part, next);
    if (rule.both) continue;
    for (const subject of facers(facts, states, id)) for (const [part, next] of partsOf(states, rule, subject)) add(states, 'in', subject, part, next);
  }
  return lines.sort((a, b) => a.day - b.day || (a.to ?? Infinity) - (b.to ?? Infinity));
}

// -- its equipment ---------------------------------------------------------------------------

export const CONDITIONS = Object.freeze([
  { id: null, label: 'Seen', done: 'seen' },
  { id: 'destroyed', label: 'Destroyed', done: 'destroyed' },
  { id: 'damaged', label: 'Damaged', done: 'damaged' },
  { id: 'abandoned', label: 'Abandoned', done: 'abandoned' },
]);
const LOST = new Set(['destroyed', 'damaged', 'abandoned']);
export const conditionWord = (condition) => (LOST.has(condition) ? condition : 'seen');

/** The statements that count a unit's equipment of one model, the oldest first, dated or not. */
export function countsOf(facts, unit, type) {
  return (facts.said.get(`equipped-with ${unit}`) ?? [])
    .filter((entry) => entry.target === type)
    .sort((a, b) => (a.from ?? -Infinity) - (b.from ?? -Infinity))
    .map((entry) => tieOf(facts, 'statement', entry.statement));
}

/** A loss in a few words: "3 × T-90M destroyed, 22 May 2026", `when` its stored date. */
export const lossWords = ({ count = null, condition, when = null }, model) =>
  `${count ?? 'Some'} × ${model} ${conditionWord(condition)}, ${when ? dateText(when, { once: true }).replace(/^on /, '') : 'no date'}`;

/** How far apart two reports of one loss may be. */
const SAME_LOSS = 7;
/**
 * The losses of that model the unit already counts within a week of `when`, the nearest first: what
 * a new one is asked about before it is counted twice. Two that nobody dated are as near as any.
 */
export function sameLosses(facts, unit, type, condition, when) {
  if (!LOST.has(condition)) return [];
  const mine = spanOf(when);
  const apart = (tie) => {
    const other = spanOf(tie.when?.raw);
    if (!mine || !other) return mine || other ? Infinity : 0;
    return Math.max(0, other[0] - mine[1], mine[0] - other[1]);
  };
  return countsOf(facts, unit, type).filter((tie) => LOST.has(tie.condition) && tie.confidence !== -1)
    .map((tie) => ({ tie, far: apart(tie) })).filter(({ far }) => far <= SAME_LOSS).sort((a, b) => a.far - b.far).map(({ tie }) => tie);
}

// -- where it comes from ---------------------------------------------------------------------

/** The sources a tie cites, as the scene describes them; one since deleted is left out. */
export const sourcesOf = (facts, tie) => (tie?.cites ?? []).map((id) => facts.scene.sources?.[id]).filter(Boolean);

/** Whose hand a source comes from: who signs it, and for a witness, themselves. */
export const byOf = (source) => source.by || (source.type === 'person' ? source.label : null);
const hand = (name) => String(name ?? '').normalize('NFKC').trim().replace(/^@/, '').toLocaleLowerCase();

/**
 * How many origins stand behind these sources: two by the same hand are one. `shared` names
 * each hand that signs more than one, `unsigned` how many name no author, which nothing can
 * tell apart or together.
 */
export function handsOf(sources) {
  const signed = new Map();
  let unsigned = 0;
  for (const source of sources) {
    const key = hand(byOf(source));
    if (!key) unsigned += 1;
    else signed.set(key, { by: signed.get(key)?.by ?? byOf(source), count: (signed.get(key)?.count ?? 0) + 1 });
  }
  return { count: sources.length, hands: signed.size, unsigned, shared: [...signed.values()].filter((row) => row.count > 1) };
}

/** The same in one line, empty when there is nothing to compare. */
export function handsText(sources) {
  const { count, hands, unsigned, shared } = handsOf(sources);
  if (count < 2) return '';
  if (hands === 1 && !unsigned) return count === 2 ? `Both from ${shared[0].by}, counted once` : `All ${count} from ${shared[0].by}, counted once`;
  const twice = shared.map((row) => `${row.count} from ${row.by} counted once`);
  if (!hands) return `${count} sources, no author given`;
  if (unsigned) return [`${count} sources, ${unsigned === 1 ? 'one' : unsigned} with no author`, ...twice].join(', ');
  return [`${hands} different origins`, ...twice].join(', ');
}

// -- days in words ---------------------------------------------------------------------------

const WORDS = new Intl.DateTimeFormat('en-GB', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' });
/** A day number as "14 Mar 2026". */
export const dayText = (day) => WORDS.format(new Date(`${isoOf(day)}T00:00:00Z`)).replace('Sept', 'Sep');

/** "since 14 Mar 2026", "14 Mar 2026 to 5 Jun 2026", '' when it always held. */
export function spanText(from, to) {
  if (from === null || from === undefined) return to === null || to === undefined ? '' : `until ${dayText(to)}`;
  if (to === null || to === undefined) return `since ${dayText(from)}`;
  return from === to ? `on ${dayText(from)}` : `${dayText(from)} to ${dayText(to)}`;
}
const stamp = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:\d{2})?$/;
/** One end of a stored date: "14 Mar 2026", "Mar 2026", "14 Mar 2026, 09:20 UTC". */
function endWord(raw) {
  const plain = raw.replace(/[~?%]/g, '');
  const at = stamp.exec(plain);
  if (!at) return formatTemporalValue(plain).label;
  return `${formatTemporalValue(at[1]).label}, ${at[2]}${at[3] ? ` UTC${at[3] === 'Z' ? '' : at[3]}` : ''}`;
}
/** The first and the last day a stored date may mean, as numbers: a month is all its days. */
export function spanOf(raw) {
  if (!raw) return null;
  const [first, last = first] = raw.replace(/[~?%]/g, '').split('/');
  const [year, month] = [Number(last.slice(0, 4)), Number(last.slice(5, 7)) || 12];
  return [dayOf(`${first}-01-01`.slice(0, 10)), last.length >= 10 ? dayOf(last) : dayAt(year, month, 0)];
}
/** Whether a stored date says a month or a year and no day. */
export const isCoarse = (raw) => /^\d{4}(-\d{2})?[~?%]?$/.test(String(raw ?? ''));

/**
 * The first day of a stored date, or its last with `ends`, as closely as the case knows it: "14 Mar
 * 2026", but "Mar 2026" and "2012" where nobody said a day. `day` is that day as a number.
 */
export function dayWords(raw, day, { ends = false } = {}) {
  const parts = String(raw ?? '').split('/');
  const own = ends ? parts.at(-1) : parts[0];
  return `${/[~?%]/.test(own) ? 'about ' : ''}${isCoarse(own) ? endWord(own) : dayText(day)}`;
}
const whenOf = (facts, id) => facts.claims.get(id)?.when ?? null;
/** The day something began, in the words of whichever of these statements gives it. */
export function startWords(facts, day, statements) {
  const own = statements.map((id) => whenOf(facts, id)).find((when) => dayOf(when?.start) === day);
  return own ? dayWords(own.raw, day) : dayText(day);
}
/** The day something stopped, the same way: what gave way to something else in 2012 held "until 2012". */
function endsWords(facts, day, statements) {
  const said = statements.map((id) => whenOf(facts, id));
  const own = said.find((when) => dayOf(when?.end) === day);
  if (own) return dayWords(own.raw, day, { ends: true });
  const next = said.find((when) => dayOf(when?.start) === day + 1 && isCoarse(String(when.raw ?? '').split('/')[0]));
  return next ? dayWords(next.raw, day) : dayText(day);
}
/** The days of a tie on its line: "since 2012", "Mar 2009 to 14 Mar 2026". */
export function spanWords(when) {
  const [from, to] = [dayOf(when?.start), dayOf(when?.end)];
  if (from === null) return to === null ? '' : `until ${dayWords(when.raw, to, { ends: true })}`;
  const first = dayWords(when.raw, from);
  if (to === null) return `since ${first}`;
  const last = dayWords(when.raw, to, { ends: true });
  return first === last ? `${isCoarse(String(when.raw).split('/')[0]) ? 'in' : 'on'} ${first}` : `${first} to ${last}`;
}

/**
 * A stored date as a line reads it: "since 14 Mar 2026", "until 3 May 2026" when it only says it
 * `ends`, "since some time in Mar 2026", "14 Mar 2026 to 3 May 2026". `once` is for what happened
 * on its day alone: "on 14 Mar 2026", "in Mar 2026", "between … and …".
 */
export function dateText(raw, { ends = false, once = false } = {}) {
  if (!raw) return '';
  const about = /[~?%]/.test(raw) ? 'about ' : '';
  const [first, last] = raw.split('/').map(endWord);
  if (last) return once ? `between ${first} and ${last}` : `${about}${first} to ${last}`;
  if (once) return about ? `${about}${first}` : `${isCoarse(raw) ? 'in' : 'on'} ${first}`;
  const some = isCoarse(raw) ? 'some time in ' : about;
  return `${ends ? 'until' : 'since'} ${some}${first}`;
}

/** The same for a statement's own date; `on` when the statement is of one day. */
export function whenText(when, { on = false } = {}) {
  if (!when) return '';
  if (when.raw) return dateText(when.raw, { ends: endsOnly(when), once: on });
  const said = spanText(dayOf(when.start), dayOf(when.end));
  return on ? said.replace(/^since /, 'on ') : said;
}
/** Whether a statement only says when a tie stopped: when it began is not known. */
export const endsOnly = (when) => Boolean(when) && when.start === null && when.end !== null;

/** The past day a wall is read at, a form's first answer; '' on Today, where no day is assumed. */
export const dayRead = (wall) => wall.state.spec.day ?? '';

/** How many of something: "3 sources", "1 source". */
export const many = (count, one, more = `${one}s`) => `${count} ${count === 1 ? one : more}`;
