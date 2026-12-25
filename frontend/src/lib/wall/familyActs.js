/**
 * What the family tree adds to the case, each press one step of Undo: a parent, a partner, a
 * child, a brother or a sister, by plain ties a date or a source can be given later.
 */
import { settleFamily } from './seeds.js';

/** The person a form answered: one the case holds, or one to file first. */
async function filed(wall, person) {
  if (person.id) return person.id;
  return (await wall.addEntity({ type: 'person', label: person.label, attrs: person.attrs ?? {} })).id;
}

/** Whether the case already ties the two so. */
const tied = (wall, type, from, to) => wall.known.scene.links.some((link) => link.type === type && link.status !== 'suggested'
  && ((link.from === from && link.to === to) || (type === 'partner-of' && link.from === to && link.to === from)));

/** What a brother or a sister is called where no parent of theirs is known (`siblingWords` reads it back). */
const SIBLING = 'brother or sister of';

/**
 * Add somebody related: `rel` 'parent' of everybody in `of`, 'child' of them, 'partner' of the
 * first, or 'sibling' of the first by words alone, when nobody knows their parents. Answers their id.
 */
export function addKin(wall, person, { rel, of }) {
  return wall.together(`Added ${person.label}`, async (wall) => {
    const id = await filed(wall, person);
    // whoever is added comes with the family: one drawn from the wall's cards becomes its own first
    await wall.edit(`Added ${person.label}`, (spec) => {
      settleFamily(wall.facts, spec);
      // words alone bring nobody with a family: a brother is on the wall by his own name
      if (rel === 'sibling' && !spec.family.roots.includes(id)) spec.family.roots.push(id);
    });
    if (rel === 'sibling') {
      if (id !== of[0]) await wall.tie({ type: 'associated-with', from: id, to: of[0], nature: SIBLING });
      return id;
    }
    for (const other of rel === 'partner' ? of.slice(0, 1) : of) {
      const [type, from, to] = rel === 'partner' ? ['partner-of', id, other] : rel === 'parent' ? ['parent-of', id, other] : ['parent-of', other, id];
      if (from !== to && !tied(wall, type, from, to)) await wall.tie({ type, from, to });
    }
    return id;
  });
}

/** Start a family on this wall from somebody, of the case or new. Answers their id. */
export function addFamily(wall, person) {
  return wall.together(`Added ${person.label}`, async (wall) => {
    const id = await filed(wall, person);
    await wall.edit(`Added ${person.label}`, (spec) => {
      settleFamily(wall.facts, spec);
      if (!spec.family.roots.includes(id)) spec.family.roots.push(id);
    });
    return id;
  });
}

/** Take a family off this wall, whoever of it the tree starts from; the case keeps them. */
export const leaveFamily = (wall, id, family) => wall.edit(`Took the family of ${wall.nameOf(id)} off this wall`, (spec) => {
  settleFamily(wall.facts, spec);
  spec.family.roots = spec.family.roots.filter((root) => !family.has(root));
});
