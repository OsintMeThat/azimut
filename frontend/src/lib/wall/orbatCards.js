/**
 * What each unit's card says on a day, and the proposals waiting on it.
 *
 * `lib/wall/day.js` answers, this puts the answers in a card's few lines. A thing the case does
 * not say is left out rather than filled in: no leader stated is not "no leader".
 */
import { endOf, endWords, many, whenText } from './cardFacts.js';
import { heldAt, nameAt, STATES } from './day.js';
import { readEchelon } from './echelon.js';
import { disputedAt, isNews, strengthAt } from './orbatTree.js';
import { armLabel, unitKind } from './symbols.js';

/** Whose side a unit is on: what this wall says of it, or of the nearest command above that it says. */
export function sideOf(forest, sides, id) {
  for (let node = forest.nodes.get(id); node; node = forest.nodes.get(node.parent)) if (sides[node.id]) return sides[node.id];
  return null;
}

/** What a unit is by its size and its kind, read once: the words of a size are many, the days more. */
const known = new WeakMap();
function whatOf(entity) {
  if (!entity) return { isUnit: false, kind: '' };
  if (!known.has(entity)) {
    const { arm, echelon } = entity.attrs ?? {};
    known.set(entity, { isUnit: Boolean(armLabel(arm) || readEchelon(echelon)), kind: unitKind(arm, echelon) });
  }
  return known.get(entity);
}

/**
 * A unit's card: `{ id, name, arm, echelon, isUnit, kind, sure, gone, ended, leader, leaderless,
 * base, seen, lost, confidence, disputed, news, loop }`. `isUnit` is whether anything says it has
 * a symbol to draw; `leader` and `base` are entities; `leaderless` is a stated absence.
 */
export function cardOf(facts, lives, node, day) {
  const { isUnit, kind } = whatOf(facts.scene.entities[node.id]);
  const { entities } = facts.scene;
  const { id } = node;
  const entity = entities[id];
  const attrs = entity?.attrs ?? {};
  const command = heldAt(facts, 'part-of', id, day);
  const led = heldAt(facts, 'led-by', id, day);
  const based = heldAt(facts, 'based-at', id, day);
  const ended = node.gone ? endOf(facts, id, day) : null;
  const strength = strengthAt(facts, id, day);
  return {
    id, entity,
    name: nameAt(facts, id, day) || node.label,
    arm: attrs.arm ?? null,
    echelon: attrs.echelon ?? null,
    isUnit,
    kind,
    sure: !command || command.confidence !== 1,
    gone: Boolean(ended),
    ended: ended && [ended.words, ended.target && entities[ended.target]?.label, ended.on].filter(Boolean).join(' '),
    leader: led?.target ? entities[led.target] ?? null : null,
    leaderless: Boolean(led && !led.target),
    base: based?.target ? entities[based.target] ?? null : null,
    seen: strength.seen,
    lost: strength.lost,
    confidence: command?.confidence ?? null,
    disputed: disputedAt(facts, id, day),
    news: isNews(lives, id, day),
    loop: node.loop,
  };
}

/** Equipment in few words: "96 seen · 25 lost", or nothing when nobody counted. */
export const strengthWords = ({ seen, lost }) => [seen !== null && `${seen} seen`, lost > 0 && `${lost} lost`].filter(Boolean).join(' · ');

/** What a force holds in all, "13 units · 179 seen · 19 lost", or what the units under no command are (`all` null). */
export const sumOf = (all, kit = true) => (all
  ? [all.units > 0 && many(all.units, 'unit'), kit && strengthWords(all)].filter(Boolean).join(' · ')
  : 'Under nothing known that day');

/** A card read aloud: "41st Brigade, mechanized infantry brigade, led by Radko Vescar, 70 seen, 20 lost, 5 units folded". */
export function readAloud(card, inside = null) {
  const out = [card.name];
  if (card.kind) out.push(card.kind.toLowerCase());
  if (card.ended) out.push(card.ended.toLowerCase());
  if (card.leader) out.push(`led by ${card.leader.label}`);
  if (card.leaderless) out.push('no known leader');
  if (card.base) out.push(`based at ${card.base.label}`);
  if (card.seen !== null) out.push(`${card.seen} seen`);
  if (card.lost) out.push(`${card.lost} lost`);
  if (card.confidence === 1) out.push('not confirmed');
  if (card.disputed.length) out.push('disputed');
  if (inside?.units) out.push(`${many(inside.units, 'unit')} folded`);
  return out.join(', ');
}

/** What each disputed answer says, and what it is said to be instead. */
export function disputes(facts, id, day) {
  const { entities } = facts.scene;
  const name = (target) => (target ? entities[target]?.label ?? 'another, not on this wall' : 'nobody');
  const WORDS = { 'part-of': 'under', 'led-by': 'led by', 'based-at': 'based at', named: 'called', ended: 'ended, into' };
  return disputedAt(facts, id, day).map((states) => {
    const at = heldAt(facts, states, id, day);
    const others = at.rivals.map((rival) => (rival.subject === id ? name(rival.target) : `${name(rival.subject)}, not this one`));
    return `Also said to be ${WORDS[states]} ${[...new Set(others)].join(' or ')}`;
  });
}

// -- proposals --------------------------------------------------------------------------------

const PROPOSED = new Set(['part-of', 'led-by', 'based-at', 'named', 'ended', 'equipped-with']);
const LINKED = { 'part-of': ['part-of', 'from', 'to'], leads: ['led-by', 'to', 'from'], 'based-at': ['based-at', 'from', 'to'] };

/** What programs proposed about units, by unit: `Map(unit → [{ kind, id, states, target, value, when, text }])`. */
export function proposalsOf(facts) {
  const { entities } = facts.scene;
  const out = new Map();
  const add = (unit, proposal) => {
    if (!out.has(unit)) out.set(unit, []);
    out.get(unit).push({ ...proposal, text: words(entities, unit, proposal) });
  };
  for (const link of facts.waiting.links) {
    const read = LINKED[link.type];
    if (read) add(link[read[1]], { kind: 'link', id: link.id, states: read[0], target: link[read[2]], value: null, when: null });
  }
  for (const claim of facts.waiting.statements) {
    if (!claim.about || !PROPOSED.has(claim.states)) continue;
    add(claim.about, { kind: 'statement', id: claim.id, states: claim.states, target: (STATES[claim.states].target === 'at' ? claim.at : claim.joins) ?? null, value: claim.value ?? null, when: claim.when, count: claim.count, condition: claim.condition });
  }
  return out;
}

function words(entities, unit, { states, target, value, when, count, condition }) {
  const other = value ?? entities[target]?.label ?? '';
  const said = {
    'part-of': other ? `Under ${other}` : 'Under nobody',
    'led-by': other ? `Led by ${other}` : 'No known leader',
    'based-at': other ? `Based at ${other}` : 'No known base',
    named: `Called ${other}`,
    ended: [endWords({ condition, target, attrs: entities[unit]?.attrs }), other].filter(Boolean).join(' '),
    'equipped-with': `${count ? `${count} × ` : ''}${other}${condition ? ` ${condition}` : ''}`,
  }[states];
  const date = whenText(when);
  return date ? `${said}, ${date}` : said;
}
