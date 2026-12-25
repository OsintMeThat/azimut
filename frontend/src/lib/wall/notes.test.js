import { afterEach, describe, expect, it } from 'vitest';
import { DRAFT, createNoting } from './noting.svelte.js';
import { addNote, dropNote, moveNote, notesOf, writeNote } from './notes.js';

/** A wall that only keeps its spec. */
function anyWall() {
  const spec = { orbat: { notes: [] } };
  const labels = [];
  return { spec, labels, edit: async (label, change) => { labels.push(label); change(spec); } };
}
let wall;
const notes = () => wall.spec.orbat.notes;
afterEach(() => { wall = null; });

describe('the notes of a drawn reading', () => {
  it('are filed, written again, moved and deleted, a step each', async () => {
    wall = anyWall();
    const id = await addNote(wall, 'orbat', { text: 'Seen twice', on: 'b1' });
    expect(notes()).toEqual([{ id, text: 'Seen twice', on: 'b1' }]);
    await writeNote(wall, 'orbat', id, 'Seen three times');
    await moveNote(wall, 'orbat', id, { on: null });
    expect(notes()).toEqual([{ id, text: 'Seen three times', on: null }]);
    await dropNote(wall, 'orbat', id);
    expect(notes()).toEqual([]);
    expect(wall.labels).toEqual(['Added a note', 'Edited a note', 'Moved a note', 'Deleted a note']);
  });

  it('goes when it is left with no words', async () => {
    wall = anyWall();
    const id = await addNote(wall, 'orbat', { text: 'Seen twice' });
    await writeNote(wall, 'orbat', id, '');
    expect(notes()).toEqual([]);
  });

  it('stand on their own once the case has no longer what they were about', () => {
    expect(notesOf([{ id: 'a', on: 'b1' }, { id: 'b', on: 'gone' }], { b1: {} }).map((note) => note.on)).toEqual(['b1', null]);
  });
});

describe('a note as it is written', () => {
  it('is drawn from the start and filed with its first words', async () => {
    wall = anyWall();
    const noting = createNoting(wall, 'orbat');
    noting.start({ on: 'b1' });
    expect(noting.writing).toBe(DRAFT);
    expect(noting.list(notes(), { b1: {} })).toMatchObject([{ id: DRAFT, on: 'b1', text: '' }]);
    expect(notes()).toEqual([]);
    await noting.done(DRAFT, 'Seen twice');
    expect(noting.writing).toBe(null);
    expect(notes()).toMatchObject([{ text: 'Seen twice', on: 'b1' }]);
    expect(notes()[0].id).not.toBe(DRAFT);
    expect(noting.list(notes(), { b1: {} })).toHaveLength(1);
  });

  it('leaves nothing behind when it is given up or left empty', async () => {
    wall = anyWall();
    const noting = createNoting(wall, 'orbat');
    for (const words of [null, '']) {
      noting.start({});
      await noting.done(DRAFT, words);
    }
    expect(noting.list(notes(), {})).toEqual([]);
    expect(wall.labels).toEqual([]);
  });

  it('keeps its words when the change is given up', async () => {
    wall = anyWall();
    const noting = createNoting(wall, 'orbat');
    const id = await addNote(wall, 'orbat', { text: 'Seen twice' });
    noting.write(id);
    await noting.done(id, null);
    expect(notes()[0].text).toBe('Seen twice');
  });
});
