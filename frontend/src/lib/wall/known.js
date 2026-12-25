/**
 * The wall as its card reads it: all the case says of what is picked, with the things that are not
 * on the wall by name, and how one press puts one of these on it.
 *
 * Nothing here is drawn: the canvases, the picture and what is sent keep to `wall.facts`.
 */
import { heldAt, nameAt } from './day.js';

/** The same wall, answering from `wall.known`; `drawn` is the wall itself, for a box that changes what is drawn. */
export const knownWall = (wall) => Object.create(wall, {
  drawn: { value: wall },
  facts: { get: () => wall.known },
  entity: { value: (id) => wall.known.scene.entities[id] ?? null },
  nameOf: { value: (id) => nameAt(wall.known, id, wall.day) },
  held: { value: (states, id) => heldAt(wall.known, states, id, wall.day) },
});

/** Whether a thing is on the reading on screen: a card in People, else something it was drawn with. */
export const isOn = (wall, id) => (wall.state.spec.view === 'people' ? Boolean(wall.state.spec.people.cards[id]) : Boolean(wall.state.scene.entities[id]));

/** How to put things on the wall, beside the card they are read from, or null where a reading takes no card of its own. */
export function putter(wall, canvas, by) {
  if (wall.state.spec.view !== 'people' || !canvas?.add) return null;
  return (...ids) => canvas.add(ids.filter((id) => !isOn(wall, id)).map((id) => wall.entity(id) ?? { id }), { by });
}
