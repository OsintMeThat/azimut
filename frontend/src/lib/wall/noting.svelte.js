/**
 * The notes of a drawn reading as they are written: a new one is drawn where it will stand from its
 * first word, and is only filed once it has some.
 *
 *   const noting = createNoting(wall, 'orbat');
 *   noting.list(wall.state.spec.orbat.notes, entities)   what to draw, the one being written included
 *   noting.start({ on: id })                             a new one, ready to be typed in
 */
import { toast } from '../state.svelte.js';
import { addNote, dropNote, moveNote, notesOf, writeNote } from './notes.js';

/** The id of the one that has no words yet. */
export const DRAFT = 'new note';

export function createNoting(wall, part) {
  let draft = $state.raw(null);
  let writing = $state.raw(null);
  const doing = (act) => act.catch((error) => toast(error.message, 'danger'));

  return {
    /** The note being typed in, by id, or null. */
    get writing() { return writing; },
    list: (notes, entities) => notesOf(draft ? [...notes, draft] : notes, entities),
    /** Begin one: `{ on, x?, y? }`. */
    start(at) {
      draft = { on: null, ...at, id: DRAFT, text: '' };
      writing = DRAFT;
    },
    write(id) { writing = id; },
    /** The words are done with; null when they were given up. */
    async done(id, text) {
      if (writing === id) writing = null;
      if (id !== DRAFT) return void (text !== null && await writeNote(wall, part, id, text));
      const { id: _, ...note } = draft ?? {};
      draft = null;
      if (text) await addNote(wall, part, { ...note, text });
    },
    move: (id, at) => moveNote(wall, part, id, at),
    drop: (id) => dropNote(wall, part, id),
    /** The menu of one: `about` names who it is on, `free` is where it stands once it is on nobody. */
    items: ({ id, on }, { about = '', free = {} } = {}) => [
      { label: 'Write in it', icon: 'edit', run: () => { writing = id; } },
      on && { label: `Not about ${about}`, icon: 'unlink', title: 'It stands on its own', run: () => doing(moveNote(wall, part, id, { on: null, ...free })) },
      { label: 'Delete this note', icon: 'trash', keys: 'Del', danger: true, run: () => doing(dropNote(wall, part, id)) },
    ].filter(Boolean),
  };
}
