/**
 * The notes of the order of battle and of the family tree: words that are only this wall's.
 *
 * One is `on` a card or a force and goes where that goes, or stands on its own. The order of battle
 * places them by itself (`orbatLayout.js`); in the tree one also has `x` and `y`, from the card it is
 * on or from the start of the drawing. The People wall keeps its own among its free cards.
 */
import { ownId } from './peopleEdits.js';

const change = (wall, part, label, edit) => wall.edit(label, (spec) => { spec[part].notes = edit(spec[part].notes); });

/** File a note, `{ text, on, x?, y? }`. Answers its id. */
export async function addNote(wall, part, { text, on = null, ...at }) {
  const id = ownId('note');
  await change(wall, part, 'Added a note', (notes) => [...notes, { id, text, on, ...at }]);
  return id;
}
/** Write a note again; one left with no words goes. */
export const writeNote = (wall, part, id, text) => (text
  ? change(wall, part, 'Edited a note', (notes) => notes.map((note) => (note.id === id ? { ...note, text } : note)))
  : dropNote(wall, part, id));
/** Put a note elsewhere: `{ on, x?, y? }`. */
export const moveNote = (wall, part, id, at) => change(wall, part, 'Moved a note', (notes) => notes.map((note) => (note.id === id ? { ...note, ...at } : note)));
export const dropNote = (wall, part, id) => change(wall, part, 'Deleted a note', (notes) => notes.filter((note) => note.id !== id));

/** The notes as they are drawn: one about somebody the case no longer has stands on its own. */
export const notesOf = (notes, entities) => notes.map((note) => (note.on && !entities[note.on] ? { ...note, on: null } : note));
