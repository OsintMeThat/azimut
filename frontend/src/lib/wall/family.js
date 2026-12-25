/**
 * A family tree ready to draw: read once from the case (`readKin`), folded for the room there is
 * and laid out (`planFamily`), then a day of it (`familyAt`): who is born, who is dead, who is
 * together.
 *
 * The shape holds through the years, so dragging the days only brings people in where their
 * place already was. Folding somebody takes away their children and all who follow, with the
 * partners nothing else ties here; the rule is the order of battle's own (`orbatFold.js`).
 */
import { turnsOf } from './day.js';
import { layoutFamily } from './familyLayout.js';
import { isHere, isLate, isMade, isOver, livesOf, rangeOf, readFamily, readUnions } from './familyTree.js';
import { foldedOf, foldOrder, zoomIn } from './orbatFold.js';

/** The family around some people: `readFamily`, `readUnions`, `livesOf` and the ties below each. */
export function readKin(facts, roots) {
  const family = readFamily(facts, roots);
  const { unions, others } = readUnions(family);
  const spans = livesOf(family);
  for (const { ghost, a, kids } of unions) {
    if (!ghost) continue;
    const from = kids.map((kid) => spans.get(kid.id).from);
    spans.set(a, { from: from.includes(null) ? null : Math.min(...from), to: null });
  }
  const tree = descent(family, unions);
  return { ...family, unions, others, spans, tree, known: knownFor(facts, family, others) };
}

/**
 * The family as `orbatFold.js` reads a tree: `{ nodes: Map(id → { id, parent, depth, rank, units }) }`,
 * each child once, under the parent whose own parents are here too, or the first of the two.
 */
function descent({ people, parents }, unions) {
  const nodes = new Map([...people].map((id) => [id, { id, parent: null, depth: 0, rank: null, units: [] }]));
  for (const { a, b, kids, ghost } of unions) {
    if (ghost) continue;
    const lead = b && !parents.get(a)?.length && parents.get(b)?.length ? b : a;
    for (const kid of kids) {
      nodes.get(kid.id).parent = lead;
      nodes.get(lead).units.push(nodes.get(kid.id));
    }
  }
  const sink = (node, depth, seen) => {
    if (seen.has(node.id)) return;
    seen.add(node.id);
    node.depth = depth;
    for (const unit of node.units) sink(unit, depth + 1, seen);
  };
  for (const node of nodes.values()) if (!node.parent) sink(node, 0, new Set());
  return { nodes };
}

/** What makes somebody worth keeping in view: `Map(id → { lost, disputed, turns })`, as `readLives` has it. */
function knownFor(facts, { people, parents }, others) {
  const out = new Map([...people].map((id) => [id, { lost: 0, disputed: false, turns: [] }]));
  for (const turn of turnsOf(facts)) {
    for (const id of [turn.subject, turn.target]) if (!turn.ends) out.get(id)?.turns.push(turn.day);
  }
  for (const [child, rows] of parents) if (rows.some((row) => row.disputed)) out.get(child).disputed = true;
  for (const { child } of others) out.get(child).disputed = true;
  return out;
}

/**
 * Who is folded away with some people: their children, all after them, and whoever nothing ties
 * here any more: a partner, the other parent of a child gone, and their own partners with them.
 */
export function hiddenBy({ people, tree, parents, partners, kids, siblings }, folded) {
  const gone = new Set();
  const take = (id) => {
    if (gone.has(id)) return;
    gone.add(id);
    for (const unit of tree.nodes.get(id).units) take(unit.id);
  };
  for (const id of folded) for (const unit of tree.nodes.get(id)?.units ?? []) take(unit.id);
  const after = new Set(gone);
  const kinOf = (id) => [...(kids.get(id) ?? []), ...(siblings.get(id) ?? [])];
  const stands = (id) => folded.has(id) || parents.get(id)?.length || kinOf(id).some((other) => !after.has(other));
  const met = new Set(gone);
  for (const start of people) {
    if (met.has(start)) continue;
    const together = new Set([start]);
    let cut = false;
    for (const id of together) {
      met.add(id);
      cut ||= kinOf(id).length > 0;
      for (const other of partners.get(id)?.keys() ?? []) {
        if (after.has(other)) cut = true;
        else together.add(other);
      }
    }
    if (cut && ![...together].some(stands)) for (const id of together) gone.add(id);
  }
  return gone;
}

const NAMES = new Intl.Collator(undefined, { numeric: true, sensitivity: 'base' });

/**
 * The drawing for the room there is: `layoutFamily`'s, `folded` the people folded and `inside`
 * what each hides, `Map(id → { units, news, disputed })`. `room` null folds only what is folded by hand.
 */
export function planFamily({ kin, spec, opened = new Set(), room = null }) {
  const { people, unions, others, spans, tree, known, facts } = kin;
  const label = (id) => facts.scene.entities[id].label;
  const born = (id) => rangeOf(facts.scene.entities[id].attrs?.born)?.from ?? Infinity;
  const order = (a, b) => (born(a) === born(b) ? NAMES.compare(label(a), label(b)) : born(a) - born(b));
  const draw = (folded) => {
    const away = hiddenBy(kin, folded);
    const nobody = unions.filter(({ ghost, kids }) => ghost && kids.some((kid) => !away.has(kid.id))).map((union) => union.a);
    return layoutFamily({ people: [...[...people].filter((id) => !away.has(id)), ...nobody], unions, others, order });
  };
  const zoom = (folded) => (room ? zoomIn(room, draw(folded).box) : Infinity);
  const folded = foldedOf({ order: room ? foldOrder(tree, known) : [], folds: spec.family.folds, opened, zoom });
  const latest = Math.max(...[...known.values()].flatMap((one) => one.turns), -Infinity);
  const inside = new Map();
  for (const id of folded) {
    const away = [...hiddenBy(kin, new Set([id]))];
    if (!away.length) continue;
    inside.set(id, { units: away.length, lost: 0, disputed: away.some((one) => known.get(one).disputed), news: away.some((one) => known.get(one).turns.some((day) => day === latest)) });
  }
  return { ...draw(folded), folded, inside, spans };
}

/** Who and what a day holds of a plan: `{ here: Set, late: Set, couples: [union], lines }`. */
export function familyAt(plan, day) {
  const here = new Set([...plan.cards.keys()].filter((id) => isHere(plan.spans.get(id), day)));
  const late = new Set([...here].filter((id) => isLate(plan.spans.get(id), day)));
  const made = new Map(plan.unions.map((union) => [union.id, isMade(union, plan.spans, day)]));
  const both = ({ a, b }) => here.has(a) && (!b || here.has(b));
  return {
    here,
    late,
    couples: plan.unions.filter((union) => both(union) && made.get(union.id)).map((union) => ({ ...union, over: isOver(union, day), kids: union.kids.filter((kid) => here.has(kid.id)) })),
    lines: plan.lines.filter((line) => here.has(line.from) && here.has(line.to) && (!line.union || line.kind === 'child' || made.get(line.union))),
  };
}

/** What programs proposed between people, by person: `Map(id → [{ kind, id, other, text }])`, `other` who it brings. */
export function kinOffers(facts) {
  const { entities } = facts.scene;
  const out = new Map();
  const add = (person, offer) => out.set(person, [...(out.get(person) ?? []), offer]);
  const rows = [
    ...facts.waiting.links.map((link) => ({ kind: 'link', id: link.id, states: link.type, from: link.from, to: link.to })),
    ...facts.waiting.statements.map((claim) => ({ kind: 'statement', id: claim.id, states: claim.states, from: claim.about, to: claim.joins })),
  ];
  for (const { kind, id, states, from, to } of rows) {
    if (!entities[from] || !entities[to] || (states !== 'parent-of' && states !== 'partner-of')) continue;
    const say = states === 'parent-of' ? ['Parent of', 'Child of'] : ['Partner of', 'Partner of'];
    add(from, { kind, id, other: to, text: `${say[0]} ${entities[to].label}` });
    add(to, { kind, id, other: from, text: `${say[1]} ${entities[from].label}` });
  }
  return out;
}
