/**
 * Who stands under whom on a day, for the forces a wall shows.
 *
 * `readTree` works a case's whole chain of command out once: for each unit, the commands it was
 * under and when. `forcesAt` then cuts the tree of any day out of it, quickly enough to follow a
 * hand dragging the days. The answers are `lib/wall/day.js`'s own (`orbatTree.test.js` holds the
 * two together); this only remembers them.
 *
 * A unit that has ended stays under the command it had, struck out: that is where its reader
 * looks for it.
 */
import { dayOf, heldAt, historyOf, kitAt, turnsOf } from './day.js';
import { rankOf } from './echelon.js';

/** A day after everything the case dates: a unit's kit then counts every loss. */
const EVER = 1e9;

/** How long a change stays news, in days. */
export const NEWS = 30;

/** What something one has at a time was through time: `[{ from, to, target }]`, one span an answer. */
function spansOf(facts, states, subject) {
  const spans = [];
  for (const { from, to, target, nothing } of historyOf(facts, states, subject)) {
    if (nothing) continue;
    const before = spans.at(-1);
    if (before && before.target === target && before.to === from - 1) before.to = to;
    else spans.push({ from, to, target });
  }
  return spans;
}

/** What programs proposed of who stands under whom: `[{ unit, parent, from, kind, id }]`. */
function offersOf({ waiting, said }) {
  const out = [];
  for (const link of waiting.links) {
    if (link.type === 'part-of' && !said.has(`part-of ${link.from}`)) out.push({ unit: link.from, parent: link.to, from: null, kind: 'link', id: link.id });
  }
  for (const claim of waiting.statements) {
    if (claim.states === 'part-of' && claim.joins) out.push({ unit: claim.about, parent: claim.joins, from: dayOf(claim.when?.start), kind: 'statement', id: claim.id });
  }
  return out;
}

/** The most units a command ever had at once. */
function peakOf(entries) {
  const steps = entries.flatMap(({ from, to }) => [[from ?? -Infinity, 1], ...(to === null ? [] : [[to + 1, -1]])]);
  let held = 0;
  let most = 0;
  for (const [, change] of steps.sort((a, b) => a[0] - b[0] || a[1] - b[1])) most = Math.max(most, (held += change));
  return most;
}

/**
 * The chain of command through time: `{ facts, spans: Map(unit → spans), under: Map(command →
 * [{ unit, from, to }]), ended: Map(unit → spans), peak: Map(command → most units at once),
 * lost: Map(unit → what it had lost by each day it changed), offers: what is only proposed,
 * turns: [day] }`.
 */
export function readTree(facts) {
  const spans = new Map();
  const under = new Map();
  const ended = new Map();
  const days = new Set();
  const note = ({ from, to }) => {
    if (from !== null) days.add(from);
    if (to !== null) days.add(to + 1);
  };
  for (const unit of facts.units) {
    const own = spansOf(facts, 'part-of', unit);
    spans.set(unit, own);
    for (const span of own) {
      note(span);
      if (!span.target) continue;
      if (!under.has(span.target)) under.set(span.target, []);
      under.get(span.target).push({ unit, from: span.from, to: span.to });
    }
  }
  for (const key of facts.said.keys()) {
    if (!key.startsWith('ended ')) continue;
    const unit = key.slice('ended '.length);
    ended.set(unit, spansOf(facts, 'ended', unit));
  }
  const lost = new Map();
  for (const key of facts.said.keys()) {
    if (!key.startsWith('equipped-with ')) continue;
    const unit = key.slice('equipped-with '.length);
    const steps = lossesOf(facts, unit);
    if (steps.length) lost.set(unit, steps);
  }
  const peak = new Map([...under].map(([parent, entries]) => [parent, peakOf(entries)]));
  return { facts, spans, under, ended, peak, lost, offers: offersOf(facts), turns: [...days].sort((a, b) => a - b) };
}

/** What a unit itself had lost by each day that count changed: `[{ day, lost }]`, `day` null for what nobody dated. */
function lossesOf(facts, unit) {
  const days = new Set();
  for (const entry of facts.said.get(`equipped-with ${unit}`)) for (const one of [entry, ...(facts.against.get(entry.statement) ?? [])]) days.add(one.from);
  const out = [];
  for (const day of [...days].sort((a, b) => (a ?? -Infinity) - (b ?? -Infinity))) {
    const { lost } = strengthAt(facts, unit, day ?? -Infinity);
    if (lost !== (out.at(-1)?.lost ?? 0)) out.push({ day, lost });
  }
  return out;
}

const spanAt = (spans, day) => spans?.find((span) => (span.from === null || span.from <= day) && (span.to === null || day <= span.to)) ?? null;

/** Biggest first, then who came first, then by name as people count ("2nd" before "10th"). */
const NAMES = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });
const byHabit = (a, b) =>
  (b.rank ?? -1) - (a.rank ?? -1) || (a.since ?? -Infinity) - (b.since ?? -Infinity) || NAMES.compare(a.label, b.label) || (a.id < b.id ? -1 : 1);

/** A parent's units in the order set by hand, those it never set after them in their own. */
function ordered(nodes, byHand) {
  const own = [...nodes].sort(byHabit);
  if (!byHand?.length) return own;
  const place = new Map(byHand.map((id, i) => [id, i]));
  return own.map((node, i) => [node, place.get(node.id) ?? byHand.length + i]).sort((a, b) => a[1] - b[1]).map(([node]) => node);
}

/** The units that end up above themselves, one of each ring: the one the wall starts at, if any does. */
function ringsIn(parents, tops) {
  const cut = new Set();
  const clear = new Set();
  for (const start of parents.keys()) {
    const path = [];
    const at = new Map();
    let up = start;
    while (up && !at.has(up) && !clear.has(up)) {
      at.set(up, path.length);
      path.push(up);
      up = parents.get(up)?.target;
    }
    if (up && at.has(up)) {
      const ring = path.slice(at.get(up));
      cut.add(ring.find((unit) => tops.has(unit)) ?? ring[0]);
    }
    for (const unit of path) clear.add(unit);
  }
  return cut;
}

/**
 * The forces a wall shows on a day: `{ day, forces: [node], loose: [node], nodes: Map(id → node),
 * hidden: Set }`.
 * A node is `{ id, label, parent, force, depth, rank, since, gone, loop, offer, units: [node] }`; a
 * force is a node of depth 0 and its units follow. A force under another one shown that day is
 * drawn there. `loose` are units put on the wall that stand under nothing shown. `offer` is the
 * proposal a unit hangs by when nothing the case holds puts it anywhere.
 */
export function forcesAt(tree, spec, day) {
  const { roots = [], loose = [], hidden = [], order = {} } = spec.orbat;
  const { entities } = tree.facts.scene;
  const out = new Set(hidden);
  const known = (id) => entities[id] && !out.has(id);
  const parents = new Map();
  for (const [unit, spans] of tree.spans) {
    const span = spanAt(spans, day);
    if (span?.target) parents.set(unit, span);
  }
  const tops = new Set(roots);
  const held = new Set([...roots, ...loose]);
  for (const offer of tree.offers) {
    if (!parents.has(offer.unit) && !held.has(offer.unit) && (offer.from === null || offer.from <= day)) parents.set(offer.unit, { target: offer.parent, from: offer.from, offer });
  }
  const cut = ringsIn(parents, tops);
  const kids = new Map();
  for (const [unit, { target }] of parents) {
    if (cut.has(unit) || !known(unit)) continue;
    if (!kids.has(target)) kids.set(target, []);
    kids.get(target).push(unit);
  }
  const parentOf = (id) => (cut.has(id) ? null : parents.get(id)?.target ?? null);

  const nodes = new Map();
  const build = (id, parent, force, depth) => {
    const { label = '', attrs } = entities[id];
    const node = {
      id, label, parent, force, depth, rank: rankOf(attrs?.echelon), since: parents.get(id)?.from ?? null,
      gone: Boolean(spanAt(tree.ended.get(id), day)), loop: cut.has(id),
      offer: cut.has(id) ? null : parents.get(id)?.offer ?? null, units: [],
    };
    nodes.set(id, node);
    node.units = ordered((kids.get(id) ?? []).map((unit) => build(unit, id, force, depth + 1)), order[id]);
    return node;
  };

  /** Whether something that heads a tree of its own here stands above it. */
  const heads = new Set([...roots, ...loose].filter(known));
  const covered = (id) => {
    for (let up = parentOf(id); up && known(up); up = parentOf(up)) if (heads.has(up)) return true;
    return false;
  };
  const free = [...heads].filter((id) => !covered(id));
  const forces = free.filter((id) => tops.has(id)).map((id) => build(id, null, id, 0));
  const apart = free.filter((id) => !tops.has(id)).map((id) => build(id, null, null, 1));
  return { day, forces, loose: ordered(apart, order['']), nodes, hidden: out };
}

/** Everything under a node, itself left out, in the order it is read. */
export function* below(node) {
  for (const unit of node.units) {
    yield unit;
    yield* below(unit);
  }
}

/** At most `most` of a list, its ends kept, evenly spread. */
export function sample(list, most) {
  if (list.length <= most) return list;
  return Array.from({ length: most }, (_, i) => list[Math.round((i * (list.length - 1)) / (most - 1))]);
}

// -- what a unit has, and what happened to it -------------------------------------------------

/**
 * `{ seen, lost, since }` of one unit on a day, over every model: the last count, everything lost,
 * and what was lost since that count, which is what it no longer has of it. `seen` is null when
 * nobody counted.
 */
export function strengthAt(facts, unit, day) {
  const out = { seen: null, lost: 0, since: 0 };
  if (!facts.said.has(`equipped-with ${unit}`)) return out;
  for (const row of kitAt(facts, unit, day)) {
    out.lost += row.lost;
    if (row.seen === null) continue;
    out.seen = (out.seen ?? 0) + row.seen;
    out.since += row.since.lost;
  }
  return out;
}

/**
 * What a command lost up to a day, counting each unit only on the days it was under it: a
 * battalion that changes brigade leaves its losses where it suffered them. Answers
 * `(id, from, to) → number`, for a day read of `day`. What nobody dated goes with where a unit
 * stands on the day read. A command counted whole and by its parts is the larger of the two,
 * never their sum: a count is a floor, and the same vehicle may be in both.
 */
function losing(tree, day, hidden) {
  const by = (steps, at) => { let lost = 0; for (const step of steps) if ((step.day ?? -Infinity) <= at) lost = step.lost; return lost; };
  const known = new Map();
  const own = (id, from, to) => {
    const steps = tree.lost.get(id);
    if (!steps) return 0;
    const undated = steps[0].day === null ? steps[0].lost : 0;
    return by(steps, to) - (from === null ? undated : by(steps, from - 1)) + (to >= day ? undated : 0);
  };
  const under = (id, from, to, above) => {
    let lost = 0;
    for (const span of tree.under.get(id) ?? []) {
      if (hidden.has(span.unit) || above.has(span.unit)) continue;
      const start = Math.max(from ?? -Infinity, span.from ?? -Infinity);
      const end = Math.min(to, span.to ?? Infinity);
      if (start <= end) lost += whole(span.unit, start === -Infinity ? null : start, end, above);
    }
    return lost;
  };
  const whole = (id, from, to, above = new Set()) => {
    const key = `${id} ${from} ${to}`;
    if (!known.has(key)) known.set(key, Math.max(own(id, from, to), under(id, from, to, new Set(above).add(id))));
    return known.get(key);
  };
  return { whole: (id) => whole(id, null, day), under: (id) => under(id, null, day, new Set([id])) };
}

const DISPUTABLE = ['part-of', 'led-by', 'based-at', 'named', 'ended'];
/** Which of a unit's answers that day another one, as sure, says otherwise. */
export const disputedAt = (facts, unit, day) => DISPUTABLE.filter((states) => heldAt(facts, states, unit, day)?.disputed);

/**
 * What each unit is known for, once for the wall: `Map(unit → { lost, disputed, turns: [day] })`.
 * `lost` counts every loss the case dates, `turns` are the days something about it changed, and
 * `disputed` is whether its last known state is.
 */
export function readLives(facts) {
  const lives = new Map();
  const of = (id) => {
    if (!lives.has(id)) lives.set(id, { lost: 0, disputed: false, turns: [] });
    return lives.get(id);
  };
  for (const turn of turnsOf(facts)) if (!turn.ends) of(turn.subject).turns.push(turn.day);
  for (const unit of new Set([...facts.units, ...lives.keys()])) {
    const lost = strengthAt(facts, unit, EVER).lost;
    const disputed = disputedAt(facts, unit, EVER).length > 0;
    if (lost || disputed) Object.assign(of(unit), { lost, disputed });
  }
  return lives;
}

/** Whether something about a unit changed in the month up to a day. */
export const isNews = (lives, unit, day) => Boolean(lives.get(unit)?.turns.some((turn) => turn <= day && turn > day - NEWS));

/**
 * What every unit shown has on a day, itself and all under it: `Map(id → { units, seen, since,
 * lost, news, disputed, inside })`, `inside` the same for what is under it alone, which is what
 * folding it hides. `lost` counts what its units lost while they were under it (`losing`),
 * `since` what the units it has that day no longer have of what was `seen`.
 */
export function readOut(tree, lives, forest, day) {
  const { facts } = tree;
  const losses = losing(tree, day, forest.hidden);
  const out = new Map();
  const read = (node) => {
    const inside = { units: 0, seen: null, since: 0, lost: losses.under(node.id), news: false, disputed: false };
    for (const unit of node.units) {
      const own = read(unit);
      inside.units += 1 + own.units;
      if (own.seen !== null) inside.seen = (inside.seen ?? 0) + own.seen;
      inside.since += own.since;
      inside.news ||= own.news;
      inside.disputed ||= own.disputed;
    }
    const own = strengthAt(facts, node.id, day);
    const { seen, since } = (own.seen ?? -1) >= (inside.seen ?? -1) ? own : inside;
    const all = {
      units: inside.units, seen, since, lost: losses.whole(node.id),
      news: inside.news || isNews(lives, node.id, day), disputed: inside.disputed || node.loop || disputedAt(facts, node.id, day).length > 0, inside,
    };
    out.set(node.id, all);
    return all;
  };
  for (const node of [...forest.forces, ...forest.loose]) read(node);
  return out;
}
