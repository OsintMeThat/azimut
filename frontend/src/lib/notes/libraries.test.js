import { describe, expect, it } from 'vitest';
import {
  CASE_NOTES, FOLDERS, body, childFolders, citedBy, clone, deepIds, findShelf, fitShelves, folderPaths, folderShelf, foldersLibrary,
  headingsOf, isInside, titleKey, byNoteTitle, moveShelf, notesByFolder, placed, putOn, readingOrder, shelfIds, shelfPath, shelfTitles, takeOff,
  toFile,
} from './libraries.js';

const ROWS = [
  { id: CASE_NOTES, title: 'Case notes', folder: '' },
  { id: 'syn', title: 'Synthesis', folder: '', created_at: '2026-12-09T10:00:00Z' },
  { id: 'f10', title: '10. Fishing', folder: 'Sheets', created_at: '2026-12-16T10:00:00Z' },
  { id: 'f02', title: '02. Who is who', folder: 'Sheets', created_at: '2026-12-16T10:00:00Z' },
  { id: 'f01', title: '01. Identity', folder: 'Sheets', created_at: '2026-12-16T10:00:00Z' },
  { id: 'r1', title: 'Research 18-12 : Amsterdam', folder: 'Leads/Research', created_at: '2026-12-18T10:00:00Z' },
  { id: 'lead', title: 'Lead: Belgium', folder: 'Leads', created_at: '2026-12-19T10:00:00Z', cites: ['f01', 'syn', 'gone'] },
  { id: 'new', title: 'Discord 21-12', folder: 'Team', created_at: '2026-12-21T10:00:00Z', cites: ['f01'] },
];
const folders = notesByFolder(ROWS);

const library = () => ({
  id: 'lib', title: 'Everything', created_at: '2026-12-18T23:00:00Z', left_out: [], shelves: [
    { id: 'start', name: 'Start here', notes: ['syn', 'lead'], hidden: [], shelves: [] },
    { id: 'sheets', name: 'Sheets', follows: 'Sheets', notes: [], hidden: [], shelves: [
      { id: 'inner', name: 'Inside', notes: ['f02', 'r1'], hidden: [], shelves: [] },
    ] },
  ],
});

describe('a library read', () => {
  it('lists each folder by its titles, numbers in their natural order, the case notes apart', () => {
    expect(folders.get('Sheets')).toEqual(['f01', 'f02', 'f10']);
    expect(folders.has('')).toBe(true);
    expect(folders.get('')).toEqual(['syn']);
    expect(folderPaths(ROWS)).toEqual(['Leads', 'Leads/Research', 'Sheets', 'Team']);
    expect(childFolders(folderPaths(ROWS), 'Leads')).toEqual(['Leads/Research']);
    expect(childFolders(folderPaths(ROWS), '')).toEqual(['Leads', 'Sheets', 'Team']);
  });

  it('reads a shelf\'s own notes, then its folder\'s, less the hidden, each once', () => {
    const shelf = { notes: ['f10'], hidden: ['f02'], follows: 'Sheets' };
    expect(shelfIds(shelf, folders)).toEqual(['f10', 'f01']);
    expect(shelfIds({ notes: ['x', 'syn'] }, folders, new Set(['syn']))).toEqual(['syn']);
  });

  it('reads the library shelf by shelf, the shelves inside after, each note where it first stands', () => {
    const order = readingOrder(library(), folders).map(({ id, shelf }) => `${shelf.id}:${id}`);
    expect(order).toEqual(['start:syn', 'start:lead', 'sheets:f01', 'sheets:f02', 'sheets:f10', 'inner:r1']);
    expect(placed(library(), folders).get('f02').id).toBe('sheets');
    expect(deepIds(findShelf(library(), 'sheets').shelf, folders)).toEqual(['f01', 'f02', 'f10', 'r1']);
    expect(shelfPath(library(), 'inner').map((shelf) => shelf.id)).toEqual(['sheets', 'inner']);
  });

  it('offers to file the notes written since it was made, on no shelf and not left out', () => {
    expect(toFile(library(), ROWS, folders)).toEqual(['new']);
    expect(toFile({ ...library(), left_out: ['new'] }, ROWS, folders)).toEqual([]);
    // a note written before the library was made and left off it is a choice, not news
    expect(toFile({ ...library(), shelves: [] }, ROWS, folders)).toEqual(['lead', 'new']);
    expect(toFile(foldersLibrary(ROWS), ROWS, folders)).toEqual([]);
  });

  it('draws Folders from the folders: the top level first, a shelf per folder, inner folders inside', () => {
    const made = foldersLibrary(ROWS);
    expect(made.id).toBe(FOLDERS);
    expect(made.shelves.map((shelf) => shelf.name)).toEqual(['Top level', 'Leads', 'Sheets', 'Team']);
    expect(made.shelves[0].notes).toEqual([CASE_NOTES, 'syn']);
    expect(made.shelves[1].shelves.map((shelf) => [shelf.id, shelf.follows])).toEqual([['f:Leads/Research', 'Leads/Research']]);
    expect(readingOrder(made, folders).map(({ id }) => id)).toEqual([CASE_NOTES, 'syn', 'lead', 'r1', 'f01', 'f02', 'f10', 'new']);
    expect(foldersLibrary(ROWS).shelves[2].id).toBe(made.shelves[2].id);
  });

  it('gives each note the notes that cite it, by title, none it does not know', () => {
    const by = citedBy(ROWS);
    expect(by.get('f01')).toEqual(['new', 'lead']);
    expect(by.get('syn')).toEqual(['lead']);
    expect(by.has('gone')).toBe(false);
  });
});

describe('a library arranged', () => {
  it('puts a note between two of a followed folder\'s and keeps that order', () => {
    const lib = clone(library());
    const shelf = findShelf(lib, 'sheets').shelf;
    putOn(shelf, 'syn', folders, 'f02', false);
    expect(shelfIds(shelf, folders)).toEqual(['f01', 'syn', 'f02', 'f10']);
    putOn(shelf, 'f10', folders, 'f01');
    expect(shelfIds(shelf, folders)).toEqual(['f10', 'f01', 'syn', 'f02']);
    // dropped on itself, nothing moves
    putOn(shelf, 'f10', folders, 'f10');
    expect(shelfIds(shelf, folders)).toEqual(['f10', 'f01', 'syn', 'f02']);
  });

  it('takes a folder\'s note off its shelf for good, and a note put back shows again', () => {
    const lib = clone(library());
    const shelf = findShelf(lib, 'sheets').shelf;
    takeOff(shelf, 'f02', folders);
    expect(shelfIds(shelf, folders)).toEqual(['f01', 'f10']);
    expect(shelf.hidden).toEqual(['f02']);
    putOn(shelf, 'f02', folders);
    expect(shelf.hidden).toEqual([]);
    expect(shelfIds(shelf, folders)).toEqual(['f01', 'f10', 'f02']);
  });

  it('moves shelves before or after another, never inside themselves', () => {
    const lib = clone(library());
    expect(moveShelf(lib, 'sheets', 'start')).toBe(true);
    expect(lib.shelves.map((shelf) => shelf.id)).toEqual(['sheets', 'start']);
    expect(moveShelf(lib, 'inner', 'start', true)).toBe(true);
    expect(lib.shelves.map((shelf) => shelf.id)).toEqual(['sheets', 'start', 'inner']);
    expect(moveShelf(lib, 'sheets', 'sheets')).toBe(false);
    expect(isInside(library(), 'sheets', 'inner')).toBe(true);
    expect(moveShelf(clone(library()), 'sheets', 'inner')).toBe(false);
  });

  it('makes a shelf for a folder with a shelf inside for each folder inside it', () => {
    const shelf = folderShelf('Leads', '#3fb6a8', folderPaths(ROWS));
    expect(shelf.follows).toBe('Leads');
    expect(shelf.shelves.map((inner) => [inner.name, inner.follows])).toEqual([['Research', 'Leads/Research']]);
  });

  it('folds folders nested past four levels onto the fourth shelf, every note kept', () => {
    const rows = [
      { id: 'a', title: 'A', folder: 'One' },
      { id: 'b', title: 'B', folder: 'One/Two/Three/Four' },
      { id: 'c', title: 'C', folder: 'One/Two/Three/Four/Five' },
      { id: 'd', title: 'D', folder: 'One/Two/Three/Four/Five/Six' },
    ];
    const byFolder = notesByFolder(rows);
    const shelves = [folderShelf('One', '#3fb6a8', folderPaths(rows))];
    expect(fitShelves(shelves, byFolder)).toBe(2);
    const four = findShelf({ shelves }, shelves[0].shelves[0].shelves[0].shelves[0].id);
    expect(four.depth).toBe(3);
    expect(four.shelf.shelves).toEqual([]);
    expect(four.shelf.follows).toBe('One/Two/Three/Four');
    expect(shelfIds(four.shelf, byFolder)).toEqual(['b', 'c', 'd']);
    expect(readingOrder({ shelves }, byFolder).map((one) => one.id)).toEqual(['a', 'b', 'c', 'd']);
    expect(body({ shelves }).shelves).toHaveLength(1);
  });

  it('folds the shelves past the room left, shallow ones kept first, under a shelf already deep', () => {
    const rows = [
      { id: 'x', title: 'X', folder: 'Top/In 1' },
      { id: 'y', title: 'Y', folder: 'Top/In 2' },
      { id: 'z', title: 'Z', folder: 'Top/In 2/Deeper' },
      { id: 'w', title: 'W', folder: 'Top' },
    ];
    const byFolder = notesByFolder(rows);
    const shelves = [folderShelf('Top', '#3fb6a8', folderPaths(rows))];
    shelves[0].hidden = ['w'];
    expect(fitShelves(shelves, byFolder, { room: 2 })).toBe(2);
    expect(shelves[0].shelves.map((one) => one.name)).toEqual(['In 1']);
    expect(shelfIds(shelves[0], byFolder)).toEqual(['y', 'z']);
    // a folder dropped three levels down keeps one level of its own
    const deep = [folderShelf('Top', '#3fb6a8', folderPaths(rows))];
    expect(fitShelves(deep, byFolder, { depth: 3 })).toBe(3);
    expect(deep[0].shelves).toEqual([]);
    expect(shelfIds(deep[0], byFolder)).toEqual(['w', 'x', 'y', 'z']);
    // the room left at the top: the shelves past it fold into the last one kept
    const top = [folderShelf('Top/In 1', '#3fb6a8', folderPaths(rows)), folderShelf('Top/In 2', '#3fb6a8', folderPaths(rows))];
    expect(fitShelves(top, byFolder, { room: 1 })).toBe(2);
    expect(top.map((one) => one.name)).toEqual(['In 1']);
    expect(shelfIds(top[0], byFolder)).toEqual(['x', 'y', 'z']);
  });

  it('saves what the server keeps, nothing drawn', () => {
    const saved = body({ ...library(), builtIn: true, id: 'x', created_at: 'y' });
    expect(Object.keys(saved)).toEqual(['title', 'description', 'edition', 'left_out', 'shelves']);
    expect(saved.shelves[1]).toMatchObject({ id: 'sheets', follows: 'Sheets', colour: '#e8a33d' });
    expect(saved.edition).toBe('internal');
  });
});

describe('a note read', () => {
  it('lists its first three levels of headings outside code, said as read', () => {
    const text = '# Synthesis\n\nText\n\n## The **flight** of [[entity:e_1|the Etoile]]\n```\n# code\n```\n#### deep\n### Day one ##\n';
    expect(headingsOf(text)).toEqual([
      { level: 1, line: 0, text: 'Synthesis' },
      { level: 2, line: 4, text: 'The flight of the Etoile' },
      { level: 3, line: 9, text: 'Day one' },
    ]);
  });

  it('drops the start a shelf\'s titles all share, never a whole title', () => {
    expect(shelfTitles(['Research 18-12: Amsterdam', 'Research 18-12: the Belgian lead'])).toEqual(['Amsterdam', 'the Belgian lead']);
    expect(shelfTitles(['Lead - one', 'Lead - two'])).toEqual(['one', 'two']);
    expect(shelfTitles(['Alone: here'])).toEqual(['Alone: here']);
    expect(shelfTitles(['Identity', 'Identity papers'])).toEqual(['Identity', 'Identity papers']);
  });
});

describe('the order of a folder\'s notes', () => {
  it('leaves accents, case and punctuation out, reads numbers as numbers, and goes by id between titles alike', () => {
    const rows = ['10. Pêche', '9. Vins', '« Laci » et « Laci bácsi »', 'Écarts', 'ecarts B', 'Note', 'Note', '1. Identité']
      .map((title, index) => ({ id: `e_${String.fromCharCode(106 - index)}`, title }));
    expect([...rows].sort(byNoteTitle).map((row) => `${row.title}#${row.id}`)).toEqual([
      '1. Identité#e_c', '9. Vins#e_i', '10. Pêche#e_j', 'Écarts#e_g', 'ecarts B#e_f', '« Laci » et « Laci bácsi »#e_h', 'Note#e_d', 'Note#e_e',
    ]);
    expect(titleKey('« Le port », 2 ')).toEqual([[1, 'le port '], [0, 1, '2']]);
    // a number too long for a JavaScript one still orders exactly, and only 0-9 is a number,
    // as on the server (`tests/test_libraries.py` reads the same titles)
    const long = ['Call 12345678901234567891', 'Call 012345678901234567890', 'Call 9', 'Page ٣', 'Page 3']
      .map((title, index) => ({ id: `e_${index}`, title }));
    expect([...long].sort(byNoteTitle).map((row) => row.title)).toEqual([
      'Call 9', 'Call 012345678901234567890', 'Call 12345678901234567891', 'Page 3', 'Page ٣',
    ]);
  });
});
