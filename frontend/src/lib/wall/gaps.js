/**
 * What the wall does not know at the day read: what disagrees, two sightings too far apart, a
 * unit that ends up under itself, a count nobody dated, a unit with no known leader or base, somebody nobody named, a tie that says
 * nothing of where it comes from.
 *
 * Short sentences, each naming the card to open, in the order they are worth looking at.
 * Never a score: a wall with forty of them may be a very good one.
 */
import { apartWords, tooFarApart } from './apart.js';
import { endOf, handsOf, sourcesOf, startWords, tieOf } from './cardFacts.js';
import { heldAll, heldAt, nameAt, sightingsOf, STATES } from './day.js';
import { rankOf } from './echelon.js';
import { isUnknown } from './peopleFace.js';
import { sentence } from './words.js';

/** The headings the list reads under, in order; `settle` for what asks for a decision, the rest being only what nobody knows. */
export const GAP_KINDS = Object.freeze([
  { kind: 'disputed', label: 'Two answers', settle: true },
  { kind: 'apart', label: 'Too far apart', settle: true },
  { kind: 'ring', label: 'Under itself', settle: true },
  { kind: 'undated', label: 'Counts with no date' },
  { kind: 'unknown', label: 'No known leader or base' },
  { kind: 'unnamed', label: 'Somebody unknown' },
  { kind: 'source', label: 'No source' },
]);

/** Everything said that holds that day, each once: `{ states, subject, target, statement, link, … }`. */
function heldOn(facts, day) {
  const out = [];
  const seen = new Set();
  const keys = new Set([...facts.said.keys(), ...facts.base.keys()]);
  for (const key of keys) {
    const cut = key.indexOf(' ');
    const states = key.slice(0, cut);
    const subject = key.slice(cut + 1);
    if (states === 'equipped-with') continue;
    // a sighting is of its own day and stays known after it
    const held = STATES[states].moment ? sightingsOf(facts, subject).filter((one) => one.day === null || one.day <= day)
      : STATES[states].one ? [heldAt(facts, states, subject, day)] : heldAll(facts, states, subject, day);
    for (const one of held) {
      const id = one && (one.statement ?? one.link);
      if (!id || seen.has(id)) continue;
      seen.add(id);
      out.push({ states, subject, ...one });
    }
  }
  return out;
}

const pickOf = (held) => (held.statement ? { kind: 'statement', id: held.statement } : { kind: 'link', id: held.link });

/**
 * `[{ key, kind, text, pick: { kind, id }, at }]`, the day a number and `at` the card to go to.
 * `facts` is all the case says of the things on the wall (`wall.known`), `on` whether one of them
 * is there: a gap is always about one that is. `whole` is false when not everything was read, and
 * then nobody is said to have no leader and no base. `told` is the sightings somebody already said
 * nobody can tell between (`spec.show.apart`).
 */
export function gapsOf(facts, day, { told = [], on = () => true, whole = true } = {}) {
  const scene = facts?.scene;
  if (!scene) return [];
  const name = (id) => nameAt(facts, id, day) || scene.entities[id]?.label || 'somebody';
  const says = (held) => {
    const claim = held.statement && scene.statements.find((row) => row.id === held.statement);
    return sentence(held.states, name(held.subject), STATES[held.states].target === 'value' ? held.target : held.target ? name(held.target) : '', claim || { value: held.value });
  };
  const found = Object.fromEntries(GAP_KINDS.map(({ kind }) => [kind, []]));
  const held = heldOn(facts, day).filter((one) => on(one.subject));

  const argued = new Set();
  for (const one of held) {
    if (!one.disputed) continue;
    const rivals = one.rivals.filter((rival) => !argued.has(rival.statement ?? rival.link));
    if (!rivals.length) continue;
    for (const id of [one.statement ?? one.link, ...rivals.map((rival) => rival.statement ?? rival.link)]) argued.add(id);
    const others = rivals.map((rival) => says({ ...rival, states: one.states, subject: rival.subject ?? one.subject }));
    found.disputed.push({ text: [says(one), ...others].join(', or '), pick: pickOf(one) });
  }
  // a source denies it and nobody said which of the two to believe
  for (const one of held) {
    if (argued.has(one.statement) || !one.statement || one.confidence) continue;
    const against = tieOf(facts, 'statement', one.statement).against.map((id) => tieOf(facts, 'statement', id));
    if (against.some((tie) => tie.confidence === -1 && tie.cites.length)) found.disputed.push({ text: `${says(one)}, and a source denies it`, pick: pickOf(one) });
  }

  for (const key of facts.said.keys()) {
    if (!key.startsWith('seen-at ')) continue;
    const who = key.slice('seen-at '.length);
    if (!on(who)) continue;
    for (const pair of tooFarApart(facts, who, { until: day, told })) {
      found.apart.push({ text: `${name(who)}, ${apartWords(pair)}`, pick: { kind: 'apart', id: pair.key }, at: who });
    }
  }

  for (const claim of scene.statements) {
    if (claim.states !== 'equipped-with' || !on(claim.about) || claim.status === 'suggested' || claim.confidence === 'refuted') continue;
    const text = sentence(claim.states, name(claim.about), claim.joins ? name(claim.joins) : '', claim);
    const pick = { kind: 'statement', id: claim.id };
    if (!claim.when) found.undated.push({ text, pick });
    if (!claim.cites?.length) found.source.push({ text, pick });
  }

  // who is part of whom, followed up: a unit met again is under itself, and each ring is said once
  const over = new Map(held.filter((one) => one.states === 'part-of' && one.target).map((one) => [one.subject, one]));
  const walked = new Set();
  for (const start of over.keys()) {
    const path = [];
    for (let id = start; over.has(id) && !walked.has(id); id = over.get(id).target) {
      walked.add(id);
      path.push(id);
    }
    const first = path.indexOf(over.get(path.at(-1))?.target);
    if (first < 0) continue;
    const ring = path.slice(first);
    const through = ring.slice(1).map(name);
    const text = through.length ? `${name(ring[0])} ends up under itself, through ${through.join(' and ')}` : `${name(ring[0])} is said to be part of itself`;
    found.ring.push({ text, pick: pickOf(over.get(ring[0])) });
  }

  const above = new Set();
  for (const one of held) if (one.states === 'part-of' && one.target) above.add(one.target);
  const here = Object.entries(scene.entities).filter(([id]) => on(id));
  const units = !whole ? [] : here.map(([id, entity]) => ({ ...entity, id })).filter((entity) => entity.type === 'organization' && entity.status !== 'suggested'
    && (facts.units.has(entity.id) || above.has(entity.id) || entity.attrs?.echelon || entity.attrs?.arm));
  const size = (entity) => rankOf(entity.attrs?.echelon) ?? -1;
  for (const entity of units.sort((a, b) => size(b) - size(a) || a.label.localeCompare(b.label, undefined, { numeric: true }))) {
    if (endOf(facts, entity.id, day)) continue; // it is no more: nobody leads it
    const leader = heldAt(facts, 'led-by', entity.id, day);
    // a whole army has no barracks of its own: only a unit with a size or an arm is asked for one
    const based = entity.attrs?.echelon || entity.attrs?.arm ? heldAt(facts, 'based-at', entity.id, day) : { target: true };
    const missing = [!leader?.target && 'leader', !based?.target && 'base'].filter(Boolean);
    if (!missing.length) continue;
    const { since = null, statement } = (missing.length === 1 && (missing[0] === 'leader' ? leader : based)) || {};
    found.unknown.push({ text: `${name(entity.id)} has no known ${missing.join(' or ')}${since === null ? '' : ` since ${startWords(facts, since, [statement])}`}`, pick: { kind: 'entity', id: entity.id } });
  }

  for (const [id, entity] of here) {
    if (isUnknown(entity) && entity.status !== 'suggested') found.unnamed.push({ text: `Who is ${name(id)}?`, pick: { kind: 'entity', id } });
  }

  for (const one of held) {
    // with something that is not on the wall, it is its card's to say
    if (one.target && STATES[one.states].target !== 'value' && !on(one.target)) continue;
    const tie = tieOf(facts, one.statement ? 'statement' : 'link', one.statement ?? one.link);
    if (tie && !handsOf(sourcesOf(facts, tie)).count) found.source.push({ text: says(one), pick: pickOf(one) });
  }
  return GAP_KINDS.flatMap(({ kind }) => found[kind].map((gap) => ({ at: gap.pick.id, ...gap, kind, key: `${kind}:${gap.pick.id}` })));
}
