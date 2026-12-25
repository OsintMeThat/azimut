/**
 * Taking a card off the wall, which is the wall's own and never the case's.
 *
 * People keeps the cards it was given; a unit that follows its command into the order of battle
 * is left out of it instead; a family tree only gives up the person it starts from. A tie is
 * People's to leave out: the other readings draw what holds.
 */
import { isOn } from './known.js';

/** Where a card stands on the reading on screen: 'card' | 'root' | 'inside' | null when it cannot be taken off. */
function placeOf(wall, id) {
  const { spec } = wall.state;
  if (spec.view === 'people') return spec.people.cards[id] ? 'card' : null;
  if (spec.view === 'family') return spec.family.roots.includes(id) ? 'root' : null;
  if (spec.orbat.roots.includes(id) || spec.orbat.loose.includes(id)) return 'root';
  return wall.facts.units.has(id) && !spec.orbat.hidden.includes(id) ? 'inside' : null;
}

export const takeOffWords = (wall, id) => (placeOf(wall, id) ? 'Take off this wall' : '');

export function takeOff(wall, id) {
  const place = placeOf(wall, id);
  if (!place) return Promise.resolve();
  wall.pick(null);
  return wall.edit(`Took ${wall.entity(id)?.label ?? 'a card'} off`, (spec) => {
    if (spec.view === 'people') {
      delete spec.people.cards[id];
      spec.people.lines = spec.people.lines.filter((line) => line.from !== id && line.to !== id);
      spec.people.groups = spec.people.groups.map((group) => ({ ...group, of: group.of.filter((one) => one !== id) })).filter((group) => group.of.length);
    } else if (spec.view === 'family') {
      spec.family.roots = spec.family.roots.filter((one) => one !== id);
    } else {
      spec.orbat.roots = spec.orbat.roots.filter((one) => one !== id);
      spec.orbat.loose = spec.orbat.loose.filter((one) => one !== id);
      if (place === 'inside') spec.orbat.hidden.push(id);
    }
  });
}

/** Whether a tie is a line People draws, which it can go without. */
export const tieDrawn = (wall, tie) => wall.state.spec.view === 'people' && !wall.state.spec.people.hidden.includes(tie.id)
  && [tie.subject, tie.target].every((id) => id && isOn(wall, id));

/** Leave a tie out of People, and put its card away. */
export function takeTieOff(wall, { id }) {
  wall.pick(null);
  return wall.edit('Left a tie out of the wall', (spec) => { spec.people.hidden.push(id); });
}
