// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import LibraryCover from './LibraryCover.svelte';
import LibraryTree from './LibraryTree.svelte';
import LibraryMenu from './LibraryMenu.svelte';
import ReadAside from './ReadAside.svelte';
import NotesHome from './NotesHome.svelte';
import { folderPaths, foldersLibrary, notesByFolder, readingOrder } from '../../lib/notes/libraries.js';

const ROWS = [
  { id: 'case', title: 'Case notes', folder: '', words: 100 },
  { id: 'syn', title: 'Synthesis', folder: '', words: 2300, created_at: '2026-12-09T10:00:00Z', cover: 'media/.thumbs/a.jpg', pictures: 2 },
  { id: 'f01', title: '01. Identity', folder: 'Sheets', words: 400, created_at: '2026-12-16T10:00:00Z' },
  { id: 'f02', title: '02. Who is who', folder: 'Sheets', words: 600, created_at: '2026-12-16T10:00:00Z' },
  { id: 'r1', title: 'Research 18-12: Amsterdam', folder: 'Leads/Research', words: 5000, created_at: '2026-12-18T10:00:00Z' },
  { id: 'r2', title: 'Research 18-12: Belgium', folder: 'Leads/Research', words: 3000, created_at: '2026-12-18T10:00:00Z' },
  { id: 'new', title: 'Discord 21-12', folder: 'Team', words: 300, created_at: '2026-12-21T10:00:00Z' },
];
const folders = notesByFolder(ROWS);
const paths = folderPaths(ROWS);
const known = new Set(ROWS.map((row) => row.id));
const titles = new Map(ROWS.map((row) => [row.id, row.title]));

const LIBRARY = {
  id: 'lib', title: 'For the lawyer', description: 'The facts, the papers, the questions.', edition: 'public',
  created_at: '2026-12-19T00:00:00Z', left_out: [], shelves: [
    { id: 'start', name: 'Read first', colour: '#e8a33d', follows: null, notes: ['syn'], hidden: [], shelves: [] },
    { id: 'sheets', name: 'The sheets', colour: '#3fb6a8', follows: 'Sheets', notes: [], hidden: [], shelves: [
      { id: 'leads', name: 'Leads', colour: '#3fb6a8', follows: 'Leads/Research', notes: [], hidden: [], shelves: [] },
    ] },
  ],
};

let app;
let target;

function put(Component, props) {
  target = document.createElement('div');
  document.body.append(target);
  app = mount(Component, { target, props });
  flushSync();
  return target;
}

afterEach(() => {
  if (app) unmount(app);
  app = null;
  target?.remove();
});

const cover = (props = {}) => put(LibraryCover, {
  caseId: 'c1', library: LIBRARY, rows: ROWS, folders, paths, known, titles, toFile: ['new'], ...props,
});

describe('a library\'s cover', () => {
  it('says who it is for, what it holds and its edition, and lists its shelves in order', () => {
    const shown = cover();
    expect(shown.querySelector('.title').textContent).toBe('For the lawyer');
    expect(shown.textContent).toContain('The facts, the papers, the questions.');
    expect(shown.querySelector('.stats').textContent).toMatch(/2\s*shelves/);
    expect(shown.querySelector('.stats').textContent).toMatch(/5\s*notes/);
    expect(shown.querySelector('.stats').textContent).toContain('Public edition');
    expect([...shown.querySelectorAll('.shelf-name')].map((one) => one.textContent)).toEqual(['Read first', 'The sheets']);
    expect(shown.querySelector('.follows').textContent).toContain('follows Sheets');
  });

  it('opens the first note of the reading order on Start reading, on its shelf', () => {
    const onopen = vi.fn();
    const shown = cover({ onopen });
    [...shown.querySelectorAll('button')].find((one) => one.textContent.includes('Start reading')).click();
    expect(onopen).toHaveBeenCalledWith('syn', 'start');
  });

  it('keeps the notes to file apart, by folder, each one leave-out press away', () => {
    const onchange = vi.fn();
    const shown = cover({ onchange });
    const box = shown.querySelector('.to-file');
    expect(box.textContent).toContain('To file');
    expect(box.textContent).toContain('Discord 21-12');
    expect(box.querySelector('.tag').textContent).toBe('New folder');
    [...box.querySelectorAll('button')].find((one) => one.textContent === 'Leave out').click();
    expect(onchange).toHaveBeenCalledTimes(1);
    expect(onchange.mock.calls[0][0].left_out).toEqual(['new']);
  });

  it('lists a shelf\'s inner shelves folded until asked, and the titles without the start they share', () => {
    const shown = cover();
    const sheets = shown.querySelectorAll('.shelf')[1];
    expect(sheets.querySelector('.inner-name').textContent).toBe('Leads');
    expect(sheets.querySelector('.inner .rows')).toBeNull();
    [...sheets.querySelectorAll('button')].find((one) => one.textContent.startsWith('Show all')).click();
    flushSync();
    expect([...sheets.querySelectorAll('.inner .row-title')].map((one) => one.textContent)).toEqual(['Amsterdam', 'Belgium']);
  });

  it('while arranged, takes a note off its shelf, the note staying in the case, and offers it back', () => {
    const onchange = vi.fn();
    const shown = cover({ onchange, arranging: true });
    expect(shown.querySelector('.drawer').textContent).toContain('Case notes');
    shown.querySelector('.row-off.off').click();
    expect(onchange.mock.calls[0][0].shelves[0].notes).toEqual([]);
  });

  it('puts a note on a shelf from the keyboard: a drawer note pressed lists the shelves, the first one focused', async () => {
    const onchange = vi.fn();
    const shown = cover({ onchange, arranging: true });
    [...shown.querySelectorAll('.drawer .folder-head')].find((one) => one.textContent.includes('Team')).click();
    flushSync();
    [...shown.querySelectorAll('.drawer-note')].find((one) => one.textContent.includes('Discord 21-12')).click();
    flushSync();
    const menu = document.querySelector('.float-menu');
    const items = [...menu.querySelectorAll('[role="menuitem"]')];
    expect(items.map((one) => one.textContent.trim())).toEqual(['Read first', 'The sheets', 'Leads', 'A new shelf']);
    await new Promise((settle) => setTimeout(settle, 0));
    expect(document.activeElement).toBe(items[0]);
    menu.firstElementChild.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true }));
    expect(document.activeElement).toBe(items[3]);
    items[2].click();
    flushSync();
    expect(onchange.mock.calls[0][0].shelves[1].shelves[0].notes).toEqual(['r1', 'r2', 'new']);
    expect(document.querySelector('.float-menu')).toBeNull();
  });

  it('moves a note to another shelf from its row, and makes a folder a shelf from To file', () => {
    const onchange = vi.fn();
    const shown = cover({ onchange, arranging: true });
    shown.querySelector('.row-off:not(.off)').click();
    flushSync();
    const items = [...document.querySelectorAll('.float-menu [role="menuitem"]')];
    expect(items.map((one) => one.textContent.trim())).toEqual(['The sheets', 'Leads', 'A new shelf']);
    items[0].click();
    flushSync();
    const moved = onchange.mock.calls[0][0];
    expect(moved.shelves[0].notes).toEqual([]);
    expect(moved.shelves[1].notes).toContain('syn');
    [...shown.querySelectorAll('.to-file button')].find((one) => one.textContent === 'Make a shelf').click();
    flushSync();
    [...document.querySelectorAll('.float-menu [role="menuitem"]')].find((one) => one.textContent.includes('Its own shelf')).click();
    flushSync();
    expect(onchange.mock.calls[1][0].shelves.at(-1)).toMatchObject({ name: 'Team', follows: 'Team' });
  });

  it('opens a note to file on its press, and offers to read it first while arranged', () => {
    const onopen = vi.fn();
    const shown = cover({ onopen });
    shown.querySelector('.to-file .chip').click();
    expect(onopen).toHaveBeenCalledWith('new', null);
    unmount(app);
    target.remove();
    const arranged = cover({ onopen, arranging: true });
    arranged.querySelector('.to-file .chip').click();
    flushSync();
    const items = [...document.querySelectorAll('.float-menu [role="menuitem"]')];
    expect(items[0].textContent.trim()).toBe('Read it');
    items[0].click();
    expect(onopen).toHaveBeenCalledTimes(2);
  });

  it('makes a new shelf on its press and asks its name at once', async () => {
    let library = LIBRARY;
    const shown = cover({ arranging: true, onchange: (next) => { library = next; } });
    shown.querySelector('.new-shelf').click();
    expect(library.shelves.map((one) => one.name)).toEqual(['Read first', 'The sheets', 'New shelf']);
  });

  it('reads Folders, the case\'s own folders, and offers to make a library from them rather than to arrange them', () => {
    const onfromfolders = vi.fn();
    const shown = cover({ library: foldersLibrary(ROWS), toFile: [], onfromfolders });
    const buttons = [...shown.querySelectorAll('button')].map((one) => one.textContent.trim());
    expect(buttons.some((one) => one.includes('Arrange'))).toBe(false);
    expect(buttons.some((one) => one.includes('Export'))).toBe(false);
    [...shown.querySelectorAll('button')].find((one) => one.textContent.includes('Make a library from them')).click();
    expect(onfromfolders).toHaveBeenCalled();
    expect([...shown.querySelectorAll('.shelf-name')].map((one) => one.textContent)).toEqual(['Top level', 'Leads', 'Sheets', 'Team']);
  });
});

describe('the library beside a note read', () => {
  it('opens the shelves above the note read and marks it, and its shelves\' notes open where they stand', () => {
    const onopen = vi.fn();
    const shown = put(LibraryTree, { library: LIBRARY, folders, titles, known, note: 'r1', shelf: 'leads', toFile: 1, onopen });
    const on = shown.querySelector('.leaf.on');
    expect(on.textContent).toBe('Amsterdam');
    expect(shown.querySelector('.to-file').textContent).toContain('1');
    [...shown.querySelectorAll('.leaf')].find((one) => one.textContent === 'Belgium').click();
    expect(onopen).toHaveBeenCalledWith('r2', 'leads');
  });
});

describe('beside the page read', () => {
  const order = readingOrder(LIBRARY, folders, known);

  it('says where the note stands, steps to the notes before and after, and follows the heading read', () => {
    const onopen = vi.fn();
    const onjump = vi.fn();
    const shown = put(ReadAside, {
      shelf: LIBRARY.shelves[1], position: 2, of: 2, previous: order[1], next: order[3], titles, onopen, onjump,
      headings: [{ level: 1, line: 0, text: 'Who is who' }, { level: 2, line: 4, text: 'The family' }, { level: 2, line: 9, text: 'The friends' }],
      activeLine: 4, cited: ['syn'],
    });
    expect(shown.querySelector('.spot').textContent).toContain('2 of 2');
    // a note headed by its one title lists the headings under it
    expect([...shown.querySelectorAll('.contents button')].map((one) => one.textContent)).toEqual(['The family', 'The friends']);
    expect(shown.querySelector('.contents button.on').textContent).toBe('The family');
    shown.querySelectorAll('.contents button')[1].click();
    expect(onjump).toHaveBeenCalledWith(9);
    [...shown.querySelectorAll('.step')].find((one) => one.textContent.includes('Next')).click();
    expect(onopen).toHaveBeenCalledWith(order[3].id, order[3].shelf.id);
    expect(shown.querySelector('.cites').textContent).toContain('Synthesis');
  });
});

describe('the libraries of a case', () => {
  it('lists Folders and each library, ticks the one read, and confirms a delete with a second press', () => {
    const ondelete = vi.fn();
    const onpick = vi.fn();
    const libraries = [foldersLibrary(ROWS), LIBRARY];
    const shown = put(LibraryMenu, { libraries, current: 'lib', countOf: () => 5, ondelete, onpick });
    shown.querySelector('.switch').click();
    flushSync();
    const menu = document.body;
    const rows = [...menu.querySelectorAll('.row')];
    expect(rows.map((one) => one.querySelector('.title')?.textContent)).toEqual(['Folders', 'For the lawyer']);
    expect(rows[1].classList.contains('on')).toBe(true);
    expect(rows[1].textContent).toContain('public');
    rows[1].querySelector('.icon.danger').click();
    flushSync();
    [...menu.querySelectorAll('button')].find((one) => one.textContent === 'Delete it').click();
    expect(ondelete).toHaveBeenCalledWith(LIBRARY);
  });

  it('counts shelves and notes in good English, and dates a save as the rest of the app does', () => {
    const one = { ...LIBRARY, id: 'one', name: 'One of each', shelves: LIBRARY.shelves.slice(0, 1), updated_at: '2026-07-14T12:00:00Z' };
    const shown = put(LibraryMenu, { libraries: [LIBRARY, one], current: 'one', countOf: (library) => (library.id === 'one' ? 1 : 5) });
    shown.querySelector('.switch').click();
    flushSync();
    const said = [...document.body.querySelectorAll('.row')].map((row) => row.textContent);
    expect(said[0]).toContain('2 shelves · 5 notes');
    expect(said[1]).toContain('1 shelf · 1 note · ');
    expect(said[1]).toContain('saved 14 Jul');
  });
});

describe('the cards', () => {
  it('cross to the libraries with Read', () => {
    const onread = vi.fn();
    const shown = put(NotesHome, { caseId: 'c1', rows: ROWS, loading: false, templates: [], selected: [], onread });
    shown.querySelector('[data-guide="notebook.read-home"]').click();
    expect(onread).toHaveBeenCalled();
  });
});

describe('find in the note open', () => {
  it('says which place shows of how many, steps with Enter and Shift+Enter, and closes on Escape', async () => {
    const { default: FindBar } = await import('./FindBar.svelte');
    const onnext = vi.fn();
    const onprev = vi.fn();
    const onclose = vi.fn();
    const shown = put(FindBar, { query: 'harbour', count: 12, at: 2, onnext, onprev, onclose });
    expect(shown.querySelector('.said').textContent).toBe('3 of 12');
    const field = shown.querySelector('input');
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', shiftKey: true, bubbles: true }));
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    expect([onnext.mock.calls.length, onprev.mock.calls.length, onclose.mock.calls.length]).toEqual([1, 1, 1]);
  });

  it('says None when the words are nowhere', async () => {
    const { default: FindBar } = await import('./FindBar.svelte');
    const shown = put(FindBar, { query: 'nowhere', count: 0, at: -1 });
    expect(shown.querySelector('.said').textContent).toBe('None');
    expect(shown.querySelector('[aria-label="Next match"]').disabled).toBe(true);
  });
});
