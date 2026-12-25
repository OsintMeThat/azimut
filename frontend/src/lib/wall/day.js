/**
 * Who stood where on one day, worked out from what the case says.
 *
 * The wall draws a case at a date: which brigade a battalion was under, who led it, where it
 * was based, what it had lost. None of that is stored as a state. The case holds ties, which
 * carry no date, and dated statements (a Claim whose `states` names the tie); this module reads
 * both and answers for a day. `engine/wallday.py` answers the same for the server's exports,
 * and `day.fixture.json` with `day.scenes.json` hold the two to one reading.
 *
 * The rules, for a tie a thing has one of at a time (its parent, its leader, its base, its name):
 *
 *   - a statement dated by one day holds from that day on; one dated by an interval holds
 *     between its two ends; one with no date holds always;
 *   - among those holding, the one that started last wins, so an attachment of two months
 *     gives way again to what was true before it;
 *   - a statement another holding one contradicts, with more confidence, does not count,
 *     whoever either is about; of two as sure and of one day, the one filed against the other
 *     gives way to it, so that saying something says otherwise moves nobody;
 *   - nothing stated for that day leaves the undated tie, when there is one and no statement
 *     rules it out or says only when it stopped;
 *   - what is ruled out never holds, and a proposal waits: neither moves anything.
 *
 * A tie a thing has several of (its partners, its children) holds by its own statement, one line
 * to a pair however many say it, and a statement that rules it out takes the undated tie with it.
 *
 * Two answers neither of which wins leave the tie `disputed`: the first is drawn, the other named.
 * So does a rated answer that takes the place of a surer one: the last word is drawn, and its
 * reader is told that it is the weaker.
 *
 * Where a thing is has two readings. A home and a base are one at a time, each on its own;
 * workplaces and sites are several (`placesAt`). A sighting holds on its day alone
 * (`sightingsOf`), so one nobody dated holds on none, and contradicts nothing there.
 *
 * Days are whole numbers, UTC days since 1970.
 */

const DAY_MS = 86400000;

/** A day of the calendar as a number, the month from 0 and running over as `Date` has it. `Date.UTC` takes a year under 100 for one of the 1900s. */
export const dayAt = (year, month, date = 1) => Math.round(new Date(0).setUTCFullYear(year, month, date) / DAY_MS);

/** A `YYYY-MM-DD` day as a number, null for anything else, a day no calendar has included. */
export function dayOf(iso) {
  const at = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(iso ?? ''));
  if (!at) return null;
  const [year, month, date] = at.slice(1).map(Number);
  const day = dayAt(year, month - 1, date);
  const read = new Date(day * DAY_MS);
  return year && read.getUTCMonth() === month - 1 && read.getUTCDate() === date ? day : null;
}

/** A day number as `YYYY-MM-DD`. */
export function isoOf(day) {
  return new Date(day * DAY_MS).toISOString().slice(0, 10);
}

/** Today, as the analyst's own clock has it. */
export function today(now = new Date()) {
  return Math.round(Date.UTC(now.getFullYear(), now.getMonth(), now.getDate()) / DAY_MS);
}

/**
 * What a statement may say (`engine/statements.py` holds the same list, and `day.test.js`
 * reads the fixture's copy of it).
 *
 *   target   where the other end is kept: the `joins` or `at` connector, or `value`
 *   one      a thing has one of these at a time, so a later one replaces it
 *   link     the undated tie saying the same, and which of its ends the subject is
 *   both     the tie reads the same from either end
 *   several  the kinds of it, by the statement's `value`, a thing may have more than one of
 *   moment   it happened, and holds on its own day alone
 */
export const STATES = Object.freeze({
  'part-of': { target: 'joins', one: true, link: 'part-of', subject: 'from' },
  'led-by': { target: 'joins', one: true, link: 'leads', subject: 'to' },
  'based-at': { target: 'at', one: true, link: 'based-at', subject: 'from', several: 'work site' },
  'seen-at': { target: 'at', one: false, link: null, subject: null, moment: true },
  named: { target: 'value', one: true, link: null, subject: null },
  ended: { target: 'joins', one: true, link: null, subject: null },
  'member-of': { target: 'joins', one: false, link: 'member-of', subject: 'from' },
  'parent-of': { target: 'joins', one: false, link: 'parent-of', subject: 'from' },
  'partner-of': { target: 'joins', one: false, link: 'partner-of', subject: 'from', both: true },
  'associated-with': { target: 'joins', one: false, link: 'associated-with', subject: 'from', both: true },
  owns: { target: 'joins', one: false, link: 'owns', subject: 'from' },
  uses: { target: 'joins', one: false, link: 'uses', subject: 'from' },
  'equipped-with': { target: 'joins', one: false, link: null, subject: null },
});

const RATED = { certain: 3, probable: 2, possible: 1, refuted: -1 };
/** A confidence as one number, whichever of the case's two spellings it came in. */
export function sureness(confidence) {
  if (typeof confidence === 'number') return confidence;
  return RATED[confidence] ?? 0;
}

const LOSSES = new Set(['destroyed', 'damaged', 'abandoned']);
const RULED_OUT = -1;
const HOME = 'home';
const SEVERAL = new Set(STATES['based-at'].several.split(' '));
/** The words a tie carries, or what kind of place it names: null for a base. */
const wordsOf = (states, value) => (states === 'named' || (states === 'based-at' && value !== HOME && !SEVERAL.has(value)) ? null : value || null);
const keyOf = (states, subject) => `${states} ${subject}`;

function pushTo(map, key, value) {
  const list = map.get(key);
  if (list) list.push(value);
  else map.set(key, [value]);
}

/** The wall's rows with those from beyond it, each in its turn. One of the wall's given again takes its own place. */
function threaded(own = [], far = []) {
  if (!far.length) return own;
  const ids = new Set(own.map((row) => row.id));
  const again = new Map(far.filter((row) => ids.has(row.id)).map((row) => [row.id, row]));
  const rest = far.filter((row) => !ids.has(row.id)).sort((a, b) => a.after - b.after);
  const out = [];
  let next = 0;
  own.forEach((row, at) => {
    while (rest[next]?.after <= at) out.push(rest[next++]);
    out.push(again.get(row.id) ?? row);
  });
  return [...out, ...rest.slice(next)];
}

/**
 * The scene (`POST /walls/scene`) read once, ready to answer for any day.
 *
 * What it holds of things that are not on the wall (`beyond`) decides like the rest, for what is
 * said of a thing on it: somebody with no card may have taken a unit over since. It adds nothing to
 * draw: `scene`, `units` and `waiting` are the wall's own, and an answer may name a target the
 * scene does not hold. `readKnown` has the names.
 *
 * `waiting` keeps what a program proposed and nobody confirmed; it is never part of an answer.
 * `claims` finds a statement by its id.
 */
export function readFacts(scene) {
  const { links = [], statements = [], beyond } = scene ?? {};
  if (!beyond?.links.length && !beyond?.statements.length) return indexed(scene, links, statements);
  const own = new Set([...links, ...statements].map((row) => row.id));
  return indexed(scene, threaded(links, beyond.links), threaded(statements, beyond.statements), own);
}

/** The same with what is beyond the wall read as if it were on it, names and all: for a card and the gaps, which draw nothing. */
export function readKnown(facts) {
  const { beyond, ...scene } = facts.scene ?? {};
  if (!beyond?.links.length && !beyond?.statements.length) return facts;
  const whole = {
    ...scene,
    entities: { ...beyond.entities, ...scene.entities },
    sources: { ...beyond.sources, ...scene.sources },
    links: threaded(scene.links, beyond.links),
    statements: threaded(scene.statements, beyond.statements),
  };
  return indexed(whole, whole.links, whole.statements);
}

/** `own` the ids of the wall's own rows, null when they all are. */
function indexed(scene, links, statements, own = null) {
  const base = new Map();
  const said = new Map();
  const byId = new Map();
  const units = new Set();
  const waiting = { links: [], statements: [] };
  const ties = Object.entries(STATES).filter(([, rule]) => rule.link);
  const isOwn = (row) => !own || own.has(row.id);
  const drawn = (id, row) => isOwn(row) || Boolean(scene.entities[id]);
  for (const link of links) {
    if (link.status === 'suggested') {
      if (isOwn(link)) waiting.links.push(link);
      continue;
    }
    for (const [states, rule] of ties) {
      if (rule.link !== link.type) continue;
      const other = rule.subject === 'from' ? 'to' : 'from';
      const entry = { target: link[other], from: null, to: null, confidence: sureness(link.confidence), link: link.id, statement: null, value: wordsOf(states, link.nature) };
      if (drawn(link[rule.subject], link)) pushTo(base, keyOf(states, link[rule.subject]), entry);
      if (rule.both && drawn(link[other], link)) pushTo(base, keyOf(states, link[other]), { ...entry, target: link[rule.subject] });
      if (states === 'part-of' && isOwn(link)) units.add(link.from);
    }
  }
  for (const claim of statements) {
    const rule = STATES[claim.states];
    if (!rule || !claim.about) continue;
    if (claim.status === 'suggested') {
      if (isOwn(claim)) waiting.statements.push(claim);
      continue;
    }
    const entry = {
      target: claim[rule.target] || null,
      from: dayOf(claim.when?.start),
      to: dayOf(claim.when?.end),
      confidence: sureness(claim.confidence),
      link: null,
      statement: claim.id,
      value: wordsOf(claim.states, claim.value),
      moment: Boolean(rule.moment),
      claim,
    };
    byId.set(claim.id, entry);
    if (drawn(claim.about, claim)) pushTo(said, keyOf(claim.states, claim.about), entry);
    if (rule.both && entry.target && drawn(entry.target, claim)) pushTo(said, keyOf(claim.states, entry.target), { ...entry, target: claim.about });
    if (claim.states === 'part-of' && isOwn(claim)) units.add(claim.about);
  }
  const against = new Map();
  for (const entry of byId.values()) {
    for (const id of entry.claim.contradicts ?? []) {
      const other = byId.get(id);
      if (!other || against.get(entry.statement)?.includes(other)) continue; // each filed against the other is one quarrel
      pushTo(against, entry.statement, other);
      pushTo(against, id, entry);
    }
  }
  const claims = new Map([...byId].map(([id, entry]) => [id, entry.claim]));
  return { scene, base, said, against, claims, units, waiting };
}

/** The last day of an entry, null for one that lasts: a sighting is over with its own. */
const lastDay = (entry) => entry.to ?? (entry.moment ? entry.from : null);
/** Whether it had begun by that day. With no date it always had, but for a sighting, which is then of no day. */
const begun = (entry, day) => (entry.from === null ? !entry.moment : entry.from <= day);
const holds = (entry, day) => entry.confidence !== RULED_OUT && begun(entry, day) && (lastDay(entry) === null || day <= lastDay(entry));
/** What contradicts a statement, whichever of the two said so. */
const clashing = (facts, entry) => (entry.statement && facts.against.get(entry.statement)) || [];
const clash = (facts, a, b) => clashing(facts, a).some((other) => other.statement === b.statement);
/** The latest start first, then the surer, then the one filed last. */
const startsLast = (a, b) => (b.from ?? -Infinity) - (a.from ?? -Infinity) || b.confidence - a.confidence;

function standing(facts, entries, day) {
  return entries.filter((entry) => holds(entry, day) && !clashing(facts, entry).some((other) => holds(other, day) && other.confidence > entry.confidence));
}

/** The statements about something else that contradict this one, and that it does not outweigh. */
function rivalsElsewhere(facts, entry, day) {
  return clashing(facts, entry)
    .filter((other) => other.claim.about !== entry.claim.about && holds(other, day) && other.confidence >= entry.confidence)
    .map(rival);
}
const rival = ({ target, statement, link, confidence, claim }) => ({ subject: claim?.about ?? null, target, statement, link, confidence });

const answer = (entry, rivals) => {
  const { target, from, to, confidence, statement, link, value } = entry;
  return { target, since: from, until: to, confidence, statement, link, value, disputed: rivals.length > 0, rivals };
};
/** Whether a statement takes the undated tie of the same two with it: it rules it out, or says only when it stopped. */
const silences = (entry) => entry.confidence === RULED_OUT || (entry.from === null && entry.to !== null);

/** The one drawn among those holding, the last to start: what was filed against another as sure, of its own day, comes after it. */
function foremost(claims) {
  const passed = new Set();
  let first;
  let next = claims[0];
  while (next && !passed.has(next)) {
    first = next;
    passed.add(first);
    next = claims.find((entry) => entry.from === first.from && entry.confidence === first.confidence && first.claim.contradicts?.includes(entry.statement));
  }
  return first;
}

/** `heldAt` among the entries `of` takes: a home and a base are read apart. */
function oneOf(facts, states, subject, day, of = () => true) {
  const key = keyOf(states, subject);
  const said = (facts.said.get(key) ?? []).filter(of);
  const out = new Set(said.filter(silences).map((entry) => entry.target));
  const claims = standing(facts, said, day).reverse().sort(startsLast);
  const undated = (facts.base.get(key) ?? []).filter((entry) => of(entry) && entry.confidence !== RULED_OUT && !out.has(entry.target)).sort((a, b) => b.confidence - a.confidence);
  const first = foremost(claims) ?? undated[0];
  if (!first) return null;
  const rest = [...claims, ...undated].filter((entry) => entry !== first);
  // two of one day, two that contradict each other, or a surer one the last word took the place of
  const against = (entry) => clash(facts, entry, first) || (entry.from === first.from && Boolean(entry.link) === Boolean(first.link))
    || (first.confidence > 0 && entry.confidence > first.confidence);
  const rivals = rest
    .filter((entry) => entry.target !== first.target && against(entry))
    .map((entry) => ({ ...rival(entry), subject }))
    .concat(rivalsElsewhere(facts, first, day));
  return answer(first, rivals);
}
const isHome = (entry) => entry.value === HOME;
const isBase = (entry) => entry.value === null;

/**
 * The one answer for a tie a thing has one of: `{ target, since, until, confidence, statement,
 * link, value, disputed, rivals }`, or null when the case says nothing. A null `target` is an
 * answer too: the case says there is none from that day. `value` is the tie's own words, when it
 * has some. A rival is `{ subject, target, statement, link, confidence }`, its `subject` another
 * when the two statements are not about one thing.
 *
 * Asked where a thing is based, it answers with its home or its base, whichever it took up last,
 * never with where it works: `placesAt` has them all.
 */
export function heldAt(facts, states, subject, day) {
  if (!STATES[states]?.several) return oneOf(facts, states, subject, day);
  const home = oneOf(facts, states, subject, day, isHome);
  const base = oneOf(facts, states, subject, day, isBase);
  if (!home || !base) return home ?? base;
  return (base.since ?? -Infinity) > (home.since ?? -Infinity) ? base : home;
}

/**
 * Where a thing is on a day: its home, its base, then where it works or has a site, those as
 * many as the case says. `[{ …heldAt }]`, `value` 'home', 'work', 'site', or null for a base.
 */
export function placesAt(facts, id, day) {
  const own = [isHome, isBase].map((of) => oneOf(facts, 'based-at', id, day, of)).filter((at) => at?.target);
  return [...own, ...[...SEVERAL].flatMap((kind) => heldAll(facts, 'based-at', id, day, kind))];
}

/**
 * Every time a thing was seen somewhere, the last first (within an hour, the last filed), what
 * nobody dated at the end:
 * `[{ …heldAll, day, raw }]`, `raw` the date as it was filed, its hour included.
 */
export function sightingsOf(facts, id) {
  const hour = (entry) => /T(\d{2}:\d{2}(?::\d{2})?)/.exec(entry.claim.when?.raw ?? '')?.[1] ?? '';
  return (facts.said.get(keyOf('seen-at', id)) ?? [])
    .filter((entry) => entry.target && entry.confidence !== RULED_OUT && !clashing(facts, entry).some((other) => other.confidence > entry.confidence))
    .reverse()
    .sort((a, b) => (b.from ?? -Infinity) - (a.from ?? -Infinity) || (hour(a) < hour(b) ? 1 : hour(a) > hour(b) ? -1 : 0))
    .map((entry) => ({ ...answer(entry, clashing(facts, entry).filter((other) => other.confidence === entry.confidence).map(rival)), day: entry.from, raw: entry.claim.when?.raw ?? '' }));
}

/**
 * Every tie of a kind a thing may have several of, on that day. A pair the case dates answers
 * by its dates; one it only ties holds always. `kind` asks one kind of place alone.
 */
export function heldAll(facts, states, subject, day, kind = null) {
  const key = keyOf(states, subject);
  const of = (entry) => kind === null || entry.value === kind;
  const claims = (facts.said.get(key) ?? []).filter(of);
  const dated = new Set(claims.map((entry) => entry.target));
  const out = new Map();
  for (const entry of standing(facts, claims, day).sort(startsLast)) if (!out.has(entry.target)) out.set(entry.target, entry);
  for (const entry of (facts.base.get(key) ?? []).filter(of)) {
    if (entry.confidence !== RULED_OUT && !dated.has(entry.target) && !out.has(entry.target)) out.set(entry.target, entry);
  }
  return [...out.values()].map((entry) => answer(entry, clashing(facts, entry).filter((other) => holds(other, day) && other.confidence >= entry.confidence).map(rival)));
}

/**
 * How a unit or a company ended by that day, or null while it lasts: `{ how, into, since,
 * statement, … }`, `how` 'destroyed', 'merged' (into `into`) or 'disbanded', and the rest `heldAt`'s.
 */
export function endAt(facts, id, day) {
  const at = heldAt(facts, 'ended', id, day);
  if (!at) return null;
  const destroyed = facts.claims.get(at.statement)?.condition === 'destroyed';
  return { ...at, how: destroyed ? 'destroyed' : at.target ? 'merged' : 'disbanded', into: at.target };
}

/** The days on which a tie's answer may change, in order: its own, and those of what contradicts it. */
function turns(facts, entries) {
  const days = new Set();
  for (const entry of entries.flatMap((own) => [own, ...clashing(facts, own)])) {
    if (entry.confidence === RULED_OUT) continue;
    if (entry.from !== null) days.add(entry.from);
    if (lastDay(entry) !== null) days.add(lastDay(entry) + 1);
  }
  return [...days].sort((a, b) => a - b);
}

/** A one-at-a-time tie through time: `[{ from, to, ...heldAt }]`, `from` null before any date. */
export function historyOf(facts, states, subject) {
  const days = turns(facts, facts.said.get(keyOf(states, subject)) ?? []);
  const out = [];
  const add = (from, at) => {
    const last = out.at(-1);
    if (last && last.target === (at?.target ?? null) && last.statement === (at?.statement ?? null) && last.link === (at?.link ?? null)) return;
    if (last) last.to = from - 1;
    out.push({ target: null, since: null, until: null, value: null, statement: null, link: null, confidence: 0, disputed: false, rivals: [], ...at, nothing: !at, from, to: null });
  };
  add(null, heldAt(facts, states, subject, days.length ? days[0] - 1 : 0));
  for (const day of days) add(day, heldAt(facts, states, subject, day));
  return out.length > 1 && out[0].nothing ? out.slice(1) : out.filter((entry) => !entry.nothing || out.length > 1);
}

/** What a thing was called that day: its label, unless a dated name says otherwise. Nothing for one that is not on the wall. */
export function nameAt(facts, id, day) {
  const entity = facts.scene?.entities?.[id];
  return entity ? heldAt(facts, 'named', id, day)?.target || entity.label || '' : '';
}

/**
 * The chain of command that day: `{ parent: Map(unit → heldAt), children: Map(parent → [unit]) }`.
 * A unit that would end up above itself is left without a parent and marked `loop`.
 */
export function treeAt(facts, day) {
  const parent = new Map();
  for (const unit of facts.units) {
    const at = heldAt(facts, 'part-of', unit, day);
    if (at) parent.set(unit, at);
  }
  for (const unit of parent.keys()) {
    const seen = new Set([unit]);
    let up = parent.get(unit)?.target;
    while (up && !seen.has(up)) {
      seen.add(up);
      up = parent.get(up)?.target;
    }
    if (up === unit) parent.set(unit, { ...parent.get(unit), target: null, loop: true });
  }
  const children = new Map();
  for (const [unit, at] of parent) if (at.target) pushTo(children, at.target, unit);
  return { parent, children };
}

const noLoss = () => ({ destroyed: 0, damaged: 0, abandoned: 0, lost: 0 });

/**
 * A unit's own equipment that day, by model: what was last seen, what was lost since the start.
 * A count is a floor: a loss nobody counted adds one. `[{ type, seen, seenOn, destroyed, damaged,
 * abandoned, lost, since, statements }]`, `seen` null when no statement counts it. `since` holds
 * the same four for the losses that came after that count (`seenOn`): what was counted after a
 * loss was not among the lost.
 */
export function kitAt(facts, unit, day) {
  const rows = new Map();
  const isLoss = (entry) => LOSSES.has(entry.claim.condition);
  const counted = (facts.said.get(keyOf('equipped-with', unit)) ?? [])
    .filter((entry) => entry.target && begun(entry, day) && entry.confidence !== RULED_OUT && !clashing(facts, entry).some((other) => begun(other, day) && other.confidence > entry.confidence))
    // of one day, the count is what stood that morning
    .sort((a, b) => (a.from ?? -Infinity) - (b.from ?? -Infinity) || Number(isLoss(a)) - Number(isLoss(b)));
  for (const entry of counted) {
    const row = rows.get(entry.target) ?? { type: entry.target, seen: null, seenOn: null, ...noLoss(), since: noLoss(), statements: [] };
    const { condition, count } = entry.claim;
    if (isLoss(entry)) {
      for (const tally of [row, row.since]) {
        tally[condition] += count ?? 1;
        if (condition !== 'damaged') tally.lost += count ?? 1;
      }
    } else if (count !== null && count !== undefined) {
      Object.assign(row, { seen: count, seenOn: entry.from, since: noLoss() });
    }
    row.statements.push(entry.statement);
    rows.set(entry.target, row);
  }
  return [...rows.values()];
}

/** Every dated turn the scene holds, in order: `[{ day, statement, states, subject, target, ends }]`. */
export function turnsOf(facts, only = null) {
  const out = [];
  for (const claim of facts.scene?.statements ?? []) {
    if (claim.status === 'suggested' || sureness(claim.confidence) === RULED_OUT) continue;
    if (!STATES[claim.states] || (only && !only.has(claim.about))) continue;
    const row = { statement: claim.id, states: claim.states, subject: claim.about, target: claim[STATES[claim.states].target] || null };
    const from = dayOf(claim.when?.start);
    const to = dayOf(claim.when?.end);
    if (from !== null) out.push({ day: from, ...row, ends: false });
    if (to !== null && to !== from && !STATES[claim.states].moment) out.push({ day: to + 1, ...row, ends: true });
  }
  return out.sort((a, b) => a.day - b.day);
}
