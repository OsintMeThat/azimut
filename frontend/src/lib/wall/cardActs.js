/**
 * What the wall's card does to the case, each press one step of Undo.
 *
 * The case keeps a tie two ways: a relation, which carries no date and no source, or a
 * statement, which carries both. The card never asks which. Giving an undated tie its first
 * date or its first source files the statement in its place (`change`), and everything here
 * takes the tie as `lib/wall/cardFacts.js` reads it, whichever of the two it is. A statement's
 * sentence is the case's own, made from what it states and kept in step with it.
 *
 * What is asked of one tie is done one act after the other (`onTie`), each on the tie as the last
 * left it: a date then a source given quickly to an undated one are of the same statement. None of
 * these acts asks for another on the same tie, which would wait for itself.
 */
import { api } from '../api.js';
import { isTimed, withClock, writesOwnClock } from '../clock.js';
import { pointOf, zoneAt } from '../localZone.js';
import { endsOnly, LEVELS, pairLink, tieOf } from './cardFacts.js';
import { STATES } from './day.js';
import { afterLast } from './inTurn.js';

const wordOf = (value) => LEVELS.find((level) => level.value === value)?.word ?? null;
/** The fields only a statement holds. */
const STATEMENT_ONLY = ['when', 'ends', 'cites', 'verbatim', 'method', 'count', 'condition'];

/** The other end, and the tie's own words, by the names the claim routes give them. */
function keptAs(states, target, value) {
  const kept = STATES[states].target;
  return kept === 'value' ? { value } : { [kept]: target, ...(value ? { value } : {}) };
}
const wordsIn = (tie) => (STATES[tie.states]?.target === 'value' ? tie.value : tie.nature);

/** The verb and the two ends of the undated relation saying what a statement does. */
export function linkOf(states, subject, target) {
  const rule = STATES[states];
  return rule.subject === 'to' ? { type: rule.link, from: target, to: subject } : { type: rule.link, from: subject, to: target };
}

/** A tie restated as a claim, the parts of `patch` over what it already says. */
const restated = (tie, patch = {}) => ({
  states: tie.states, about: tie.subject, ...keptAs(tie.states, tie.target, wordsIn(tie)),
  confidence: wordOf('confidence' in patch ? patch.confidence : tie.confidence),
  ...Object.fromEntries(STATEMENT_ONLY.filter((key) => key in patch).map((key) => [key, patch[key]])),
});

/** The undated tie each statement was filed in place of, while the wall is open. */
const became = new Map();
/** What a tie is told apart by from one act to the next: dated, it is the same tie on its card. */
export const tieKey = (id) => became.get(id) ?? id;
/** Shut the card of a tie that is gone, unless another was opened meanwhile. */
export function shutCard(wall, tie) {
  if (tieKey(wall.state.sel?.id) === tieKey(tie.id)) wall.pick(null);
}

/** The tie filed in place of each one taken away, wall by wall. */
const inPlace = new WeakMap();
function follow(wall, tie, kind, id) {
  if (!inPlace.has(wall.state)) inPlace.set(wall.state, new Map());
  inPlace.get(wall.state).set(tie.id, { kind, id });
}
/** The tie as it is now: a card asks with the one it was drawn with. */
function nowOf(wall, tie) {
  const after = inPlace.get(wall.state);
  let { kind, id } = tie;
  while (after?.has(id)) ({ kind, id } = after.get(id));
  return tieOf(wall.facts, kind, id) ?? { ...tie, kind, id };
}
/** An act on a tie, done once what was asked of that tie before is, on the tie as it is by then. */
const onTie = (go) => (wall, tie, ...given) => afterLast(tieKey(tie.id), () => go(wall, nowOf(wall, tie), ...given));

/** File the statement an undated tie becomes, read as `next` when it is, and follow it with what is picked. Answers its id. */
async function state(wall, tie, patch = {}, next = null) {
  const said = next ? { ...tie, states: next.states, subject: next.subject, target: next.target, nature: next.value ?? null } : tie;
  const filed = await wall.say(restated(said, patch));
  became.set(filed.id, tie.id);
  await wall.untie(tie.id);
  follow(wall, tie, 'statement', filed.id);
  const { sel } = wall.state;
  // the scene holds the statement a moment later: until then its card reads as the tie it was
  if (sel?.kind === 'link' && sel.id === tie.id) wall.state.sel = { kind: 'statement', id: filed.id, was: tie };
  return filed.id;
}

/**
 * A time said of a place is on that place's clock: `{ when, when_zone }`. A day, or a time that
 * writes its own, stays as it was typed, and so does one at a place nobody has put on the map.
 */
export async function onItsClock(wall, when, place) {
  if (!isTimed(when) || writesOwnClock(when)) return { when };
  const known = wall.entity(place?.id) ?? place;
  const point = known?.point ?? pointOf(known);
  const zone = point ? await zoneAt(point) : '';
  if (!zone) return { when };
  const { raw, zone: stated } = withClock(when, zone);
  return { when: raw, when_zone: stated };
}

/**
 * Change what a tie says: `{ when, ends, cites, confidence, verbatim, method, count, condition,
 * nature }`, `confidence` the number or null, `when` a stored date or null, `ends` true when that
 * is the day it stopped, `nature` the tie's own words.
 */
export const change = onTie(amend);
function amend(wall, tie, patch) {
  const { nature, ...said } = patch;
  // said only where it is or was one, so that every other date is kept as it was
  if (said.ends === false && !endsOnly(tie.when)) delete said.ends;
  if (tie.kind === 'statement') {
    const body = { ...said };
    if ('confidence' in body) body.confidence = wordOf(body.confidence);
    if (nature !== undefined) body.value = nature?.trim() || null;
    if (!body.when || STATES[tie.states]?.target !== 'at') return wall.patchClaim(tie.id, body);
    return wall.together('Edited a statement', async (wall) => wall.patchClaim(tie.id, { ...body, ...(await onItsClock(wall, body.when, { id: tie.target })) }));
  }
  if (!STATEMENT_ONLY.some((key) => key in said)) return wall.patchTie(tie.id, nature === undefined ? said : { ...said, nature: nature?.trim() || null });
  return wall.together('cites' in said ? 'Added a source' : 'Dated a tie', (wall) => state(wall, tie, said));
}

/** An undated tie as the case holds it: `{ type, from, to }`. */
const edgeOf = (tie) => (tie.states ? linkOf(tie.states, tie.subject, tie.target) : { type: tie.type, from: tie.subject, to: tie.target });

/**
 * File an undated tie in place of another. The case holds one of a kind between two and no loop of
 * command or descent, so one that is only turned round gives way to itself (`turnTie`).
 */
async function replace(wall, tie, link) {
  const now = edgeOf(tie);
  const turned = link.type === now.type && link.from === now.to && link.to === now.from;
  const filed = await (turned ? wall.turnTie(tie.id, link) : wall.tie(link));
  if (filed.id === tie.id) return filed;
  if (!turned) await wall.untie(tie.id);
  follow(wall, tie, 'link', filed.id);
  return filed;
}

/**
 * Another reading of the same two: "is a member of" for "leads", its own words, or the same turned
 * round. The days, the sources and how sure stay, the day it stopped among them: a verb that does
 * not stop is refused by the case rather than given that day as its first. `next` is `{ states, subject, target, value }`,
 * or `{ type, from, to, nature }` for a verb the case dates nothing by.
 */
export const reread = onTie((wall, tie, next) => wall.together('Corrected a tie', async (wall) => {
  if (tie.kind === 'statement') {
    const { target: kept } = STATES[next.states];
    await wall.patchClaim(tie.id, { states: next.states, about: [next.subject], joins: [], at: [], [kept]: [next.target], value: next.value ?? null, ...(endsOnly(tie.when) ? { ends: true } : {}) });
    return tie.id;
  }
  // what happened on a day is only a statement: it has no undated tie to be
  if (next.states && !STATES[next.states].link) return state(wall, tie, {}, next);
  const link = next.type ? next : { ...linkOf(next.states, next.subject, next.target), nature: next.value };
  const now = edgeOf(tie);
  if (link.type === now.type && link.from === now.from && link.to === now.to) return wall.patchTie(tie.id, { nature: link.nature ?? null });
  const { sel } = wall.state;
  const filed = await replace(wall, tie, { ...link, confidence: tie.confidence });
  // unless another card was opened meanwhile
  if (wall.state.sel === sel) wall.pick('link', filed.id);
  return filed;
}));

/** One more source under a tie, or one fewer. */
export const addSource = onTie((wall, tie, id) => (tie.cites.includes(id) ? undefined : amend(wall, tie, { cites: [...tie.cites, id] })));
export const dropSource = onTie((wall, tie, id) => amend(wall, tie, { cites: tie.cites.filter((one) => one !== id) }));

/** Whether a source that says otherwise names another subject rather than another end. */
export const otherIsSubject = (states) => ['parent-of', 'owns', 'uses', 'equipped-with'].includes(states);

/**
 * A source that says otherwise: the opposing statement, filed over the same days, and the
 * contradiction between the two. `says` is `{ other }` for somebody or somewhere else,
 * `{ value }` for another name, `{ none: true }` when it says there is none, and
 * `{ denies: true }` when it only says this is wrong.
 */
export const addContrary = onTie((wall, tie, { source = null, says }) => wall.together('Added what says otherwise', async (wall) => {
  const against = tie.kind === 'statement' ? tie.id : await state(wall, tie);
  const other = says.other ? await entityOf(wall, says.other) : null;
  const swap = other && otherIsSubject(tie.states);
  // a home answers a home: which kind of place it is stays, the words of a tie are its own
  const kind = STATES[tie.states].several ? tie.nature : null;
  const end = says.denies ? keptAs(tie.states, tie.target, wordsIn(tie))
    : says.none ? keptAs(tie.states, null, kind)
      : keptAs(tie.states, swap ? tie.target : other?.id ?? null, says.value ?? kind);
  return wall.say({
    states: tie.states, about: swap ? other.id : tie.subject, ...end, when: tie.when?.raw ?? null, ...(endsOnly(tie.when) ? { ends: true } : {}),
    cites: source ? [source] : [], confidence: says.denies ? 'refuted' : null, contradicts: [against],
    ...(tie.states === 'equipped-with' ? { count: tie.count, condition: tie.condition } : {}),
    ...(swap ? { aboutLabel: other.label } : other ? { targetLabel: other.label } : {}),
  });
}));

/** Take a tie out of the case, with the undated one it stands in for. */
export const remove = onTie((wall, tie) => {
  if (tie.kind === 'link') return wall.untie(tie.id);
  const beside = pairLink(wall.facts, tie.states, tie.subject, tie.target);
  return wall.together('Removed a tie', async (wall) => {
    await wall.drop(tie.id, 'Removed a tie');
    if (beside) await wall.untie(beside.id);
  });
});

/** Keep what a program proposed, or send it away. */
export const keep = onTie((wall, tie) => (tie.kind === 'link' ? wall.patchTie(tie.id, { status: 'confirmed' }) : wall.patchClaim(tie.id, { status: 'confirmed' })));
export const refuse = onTie((wall, tie) => (tie.kind === 'link' ? wall.untie(tie.id) : wall.drop(tie.id, 'Dropped a proposal')));

/** File what was just typed when it is not in the case yet: `{ id, label }` passes through. */
async function entityOf(wall, other) {
  if (!other || other.id) return other;
  const made = await wall.addEntity({ type: other.type, label: other.label, attrs: other.attrs ?? {} });
  return { id: made.id, label: other.label, type: other.type };
}

/**
 * Tie the thing picked to another: `{ states, way, id, other, when, ends, value, cites }`, `other`
 * an entity or `{ type, label }` to file first, `value` the tie's own words. `way` 'in' makes the
 * other the subject, as when a person's card says which unit they lead. A tie with no date and no
 * source is a plain relation.
 */
export function join(wall, { states, way = 'out', id, other, when = null, ends = false, value = null, cites = [] }) {
  const label = wall.nameOf(id);
  return wall.together(other ? `Tied ${label} to ${other.label}` : `Changed ${label}`, async (wall) => {
    const end = await entityOf(wall, other);
    const subject = way === 'in' ? end : { id, label };
    const target = way === 'in' ? { id, label } : end;
    if (!when && !cites.length && target && STATES[states].link) return wall.tie({ ...linkOf(states, subject.id, target.id), nature: value });
    const on = STATES[states].target === 'at' ? await onItsClock(wall, when, way === 'in' ? target : { ...other, id: target?.id }) : { when };
    return wall.say({
      states, about: subject.id, ...keptAs(states, target?.id ?? null, value), ...on, ...(ends ? { ends: true } : {}), cites,
      aboutLabel: subject.label, targetLabel: target?.label,
    });
  });
}

/** Put right a tie that named the wrong one: the same dates and sources, another end. */
export const correct = onTie((wall, tie, other) => wall.together('Corrected a tie', async (wall) => {
  const end = await entityOf(wall, other);
  if (tie.kind === 'link') return replace(wall, tie, { ...linkOf(tie.states, tie.subject, end.id), nature: tie.nature, confidence: tie.confidence });
  return wall.patchClaim(tie.id, { [STATES[tie.states].target]: [end.id] });
}));

/** A new name from a day on. */
export const rename = (wall, id, { value, when, cites = [] }) => wall.say({ states: 'named', about: id, value, when, cites });

/** A unit or a company that is no more from a day: destroyed, merged `into` another, or only over. */
export function endUnit(wall, id, { destroyed = false, into = null, when = null, cites = [] }) {
  return wall.together(`Ended ${wall.nameOf(id)}`, async (wall) => {
    const other = await entityOf(wall, into);
    return wall.say({ states: 'ended', about: id, joins: other?.id ?? null, targetLabel: other?.label, condition: destroyed ? 'destroyed' : null, when, cites });
  });
}

/** Equipment seen or lost: `{ model, count, condition, when, cites }`, the model filed if it is new. */
export function countKit(wall, unit, { model, count = null, condition = null, when = null, cites = [] }) {
  return wall.together(condition ? 'Counted a loss' : 'Counted equipment', async (wall) => {
    const type = await entityOf(wall, model);
    return wall.say({ states: 'equipped-with', about: unit, joins: type.id, count, condition, when, cites, targetLabel: type.label });
  });
}

/** Give a statement about equipment another count or state. */
export const recount = onTie((wall, tie, patch) => wall.patchClaim(tie.id, patch));

/**
 * Of two sightings too far apart, the one that holds: it contradicts the other, which is rated
 * under it. Neither is taken out of the case.
 */
export function holdOne(wall, one, other) {
  return wall.together('Chose between two sightings', async (wall) => {
    const sure = Math.max(one.confidence ?? 0, 2);
    if (sure !== one.confidence) await wall.patchClaim(one.id, { confidence: wordOf(sure) });
    if (other.confidence !== 1) await wall.patchClaim(other.id, { confidence: wordOf(1) });
    if (!one.against.includes(other.id)) await wall.tie({ type: 'contradicts', from: one.id, to: other.id });
  });
}

// -- pictures --------------------------------------------------------------------------------

const imagesAt = (at, id) => `${at.case}/entities/${encodeURIComponent(id)}/images`;
export const readPictures = (wall, id) => api.get(`${imagesAt({ case: `/api/cases/${encodeURIComponent(wall.state.caseId)}` }, id)}`).then((body) => body.images ?? []);

/** Add pictures to a card, from the case (`media`, ids) or from the computer (`files`). */
export function addPictures(wall, id, { media = [], files = [] }) {
  return wall.act('Added a picture', async (at) => {
    const base = imagesAt(at, id);
    const had = new Set((await api.get(base)).images.map((image) => image.id));
    let made = [];
    const go = async () => {
      let images = null;
      if (media.length) images = (await api.post(base, { media_ids: media })).images;
      for (const file of files) {
        const form = new FormData();
        form.append('file', file);
        images = (await api.post(`${base}/upload`, form)).images;
      }
      made = (images ?? []).map((image) => image.id).filter((image) => !had.has(image));
      return images ?? [];
    };
    const value = await go();
    return { value, undo: async () => { for (const image of made) await api.del(`${base}/${image}`); }, redo: go };
  });
}

/** Make a picture the one its card shows. */
export function facePicture(wall, id, image, before) {
  return wall.act('Changed the picture', async (at) => {
    const put = (one) => api.put(`${imagesAt(at, id)}/${one}/primary`);
    return { value: await put(image), undo: () => (before ? put(before) : Promise.resolve()), redo: () => put(image) };
  });
}

/** Take a picture of the case off a card; its file stays in the case. */
export function dropPicture(wall, id, image) {
  return wall.act('Took a picture off', async (at) => {
    let held = image.id;
    const drop = () => api.del(`${imagesAt(at, id)}/${held}`);
    const value = await drop();
    return {
      value, redo: drop,
      undo: async () => {
        const { images } = await api.post(imagesAt(at, id), { media_ids: [image.media_id] });
        held = images.find((one) => one.media_id === image.media_id)?.id ?? held;
        if (image.primary) await api.put(`${imagesAt(at, id)}/${held}/primary`);
      },
    };
  });
}
