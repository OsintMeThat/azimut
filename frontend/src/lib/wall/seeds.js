/**
 * What the order of battle and the family tree start from while nobody chose: what is already
 * on the wall. A wall with cards on it never opens an empty reading.
 *
 * Looking writes nothing. The first press that changes which forces or which people a reading
 * starts from makes those shown its own (`settleForces`, `settleFamily`), and from then on it
 * follows what it was given.
 */

/** Every tie of a kind the case states and does not rule out, as `[subject, target]`, whatever its days. */
function pairs(facts, states) {
  const out = [];
  for (const map of [facts.base, facts.said]) {
    for (const [key, entries] of map) {
      if (!key.startsWith(`${states} `)) continue;
      const subject = key.slice(states.length + 1);
      for (const { target, confidence } of entries) if (target && target !== subject && confidence >= 0) out.push([subject, target]);
    }
  }
  return out;
}

/**
 * The forces the units on the wall make: each command nobody commands with something under it, in
 * the order the cards were put. Answers ids, none when no unit of the wall is tied to another.
 */
export function forcesOf(facts, spec) {
  const over = new Map();
  const tied = new Set();
  for (const [unit, command] of pairs(facts, 'part-of')) {
    over.set(unit, [...(over.get(unit) ?? []), command]);
    tied.add(unit).add(command);
  }
  const out = new Set();
  for (const id of Object.keys(spec.people.cards)) {
    if (!tied.has(id)) continue;
    const met = new Set();
    const climb = (unit) => {
      if (met.has(unit)) return;
      met.add(unit);
      const above = over.get(unit) ?? [];
      if (!above.length) out.add(unit);
      above.forEach(climb);
    };
    climb(id);
    // units that command each other in a ring have no top: it is read from the card itself
    if (![...met].some((unit) => out.has(unit))) out.add(id);
  }
  return [...out].filter((id) => facts.scene.entities[id] && !spec.orbat.hidden.includes(id));
}

/** The people on the wall with a parent, a child or a partner on it too, in the order they were put. */
export function kinOf(facts, spec) {
  const tied = new Set([...pairs(facts, 'parent-of'), ...pairs(facts, 'partner-of')].flat());
  return Object.keys(spec.people.cards).filter((id) => tied.has(id) && facts.scene.entities[id]);
}

/** The order of battle as it is drawn: the wall's own forces, or those its cards make. */
export function forcesShown(facts, spec) {
  const { orbat } = spec;
  return orbat.roots.length || orbat.loose.length ? orbat : { ...orbat, roots: forcesOf(facts, spec) };
}
export function familyShown(facts, spec) {
  const { family } = spec;
  return family.roots.length ? family : { ...family, roots: kinOf(facts, spec) };
}

/** Make what is shown the wall's own, inside an edit of its spec. */
export function settleForces(facts, spec) {
  spec.orbat.roots = [...forcesShown(facts, spec).roots];
}
export function settleFamily(facts, spec) {
  spec.family.roots = [...familyShown(facts, spec).roots];
}
