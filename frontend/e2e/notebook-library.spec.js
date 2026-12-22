import { test, expect } from '@playwright/test';
import { CASE_ID, installAppFixture } from './app.fixture.js';

/**
 * The Notebook read: the cards cross to Read, Folders draws the case's folders as shelves,
 * a note reads as its page with its library beside it, steps to the next, crosses to Write
 * and back; a library is made from the folders, a folder dragged onto New shelf follows it,
 * a note dragged between two of a shelf stays there, and each change is saved whole. The
 * server is stood in for; nothing reaches past it.
 */

// wide enough that every shelf is on screen: a drag that has to scroll the cover lands somewhere else
test.use({ viewport: { width: 1600, height: 1000 } });

const at = '2026-12-16T10:00:00Z';
const NOTES = [
  { id: 'syn', title: 'Synthesis', folder: '', created_at: '2026-12-09T10:00:00Z', text: '# Synthesis\n\nWhat is known.\n\n## The flight\n\nHe left.\n' },
  { id: 'f01', title: '01. Identity', folder: 'Sheets', created_at: at, text: '# Identity\n\nBorn in 1972.\n' },
  { id: 'f02', title: '02. Who is who', folder: 'Sheets', created_at: at, text: '# Who is who\n\nThe family.\n' },
  { id: 'l1', title: 'Lead: Belgium', folder: 'Leads', created_at: at, text: '# Lead: Belgium\n\nA safe.\n' },
];

const page = (note) => `<!doctype html><html><body><article>${note.text.split('\n').map((line, index) => {
  if (line.startsWith('## ')) return `<h2 data-line="${index}">${line.slice(3)}</h2>`;
  if (line.startsWith('# ')) return `<h1 data-line="${index}">${line.slice(2)}</h1>`;
  return line ? `<p data-line="${index}">${line}</p>` : '';
}).join('')}</article></body></html>`;

async function notebook(browserPage) {
  const catalog = NOTES.map((note) => ({ id: note.id, type: 'note', label: note.title,
    attrs: { path: `notes/${note.id}.md`, folder: note.folder }, provenance: { by: 'user', at, status: 'confirmed' } }));
  await installAppFixture(browserPage, { catalog });
  await browserPage.addInitScript(() => localStorage.setItem('azimut.noteMode', 'drawn'));
  const state = { libraries: [], saves: [], outside: [] };
  browserPage.on('request', (request) => {
    const url = new URL(request.url());
    if (url.hostname !== '127.0.0.1' && url.hostname !== 'localhost' && url.protocol.startsWith('http')) state.outside.push(url.href);
  });
  await browserPage.route(`**/api/cases/${CASE_ID}/catalog/entities**`, (route) =>
    route.fulfill({ json: { items: catalog, next_cursor: null, total: catalog.length } }));
  await browserPage.route(`**/api/cases/${CASE_ID}/entities/redirects`, (route) => route.fulfill({ json: { redirects: {} } }));
  await browserPage.route((url) => url.pathname.startsWith(`/api/cases/${CASE_ID}/libraries`), async (route) => {
    const request = route.request();
    const rest = new URL(request.url()).pathname.slice(`/api/cases/${CASE_ID}/libraries`.length);
    if (request.method() === 'GET' && !rest) return route.fulfill({ json: { items: state.libraries } });
    if (request.method() === 'POST' && !rest) {
      const made = { id: `e_lib${state.libraries.length}`, created_at: '2026-12-20T10:00:00Z', updated_at: '2026-12-20T10:00:00Z',
        ...request.postDataJSON() };
      state.libraries.unshift(made);
      return route.fulfill({ json: made });
    }
    if (request.method() === 'PUT') {
      const id = rest.slice(1);
      const at = state.libraries.findIndex((one) => one.id === id);
      const saved = { ...state.libraries[at], ...request.postDataJSON(), updated_at: '2026-12-20T10:05:00Z' };
      state.libraries[at] = saved;
      state.saves.push(saved);
      return route.fulfill({ json: saved });
    }
    return route.fallback();
  });
  await browserPage.route((url) => url.pathname.startsWith(`/api/cases/${CASE_ID}/notes`), async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname.slice(`/api/cases/${CASE_ID}/notes`.length);
    if (path === '' || path === '/case') return route.fulfill({ json: { text: '' } });
    if (path === '/index') {
      return route.fulfill({ json: { items: [
        { id: 'case', title: 'Case notes', folder: '', updated_at: at, excerpt: '', words: 0, tasks: { open: 0, done: 0 }, mentions: 0,
          pictures: 0, look: null, includes: 0, created_at: null, headings: [], cites: [], cover: '' },
        ...NOTES.map((note) => ({ id: note.id, title: note.title, folder: note.folder, updated_at: at, excerpt: '', words: 300,
          tasks: { open: 0, done: 0 }, mentions: 0, pictures: 0, look: null, includes: 0, created_at: note.created_at,
          headings: [], cites: note.id === 'l1' ? ['syn'] : [], cover: '' })),
      ] } });
    }
    if (path === '/html/preview') {
      const asked = request.postDataJSON();
      const note = NOTES.find((one) => one.id === asked.note) ?? NOTES[0];
      return route.fulfill({ body: page(note), headers: { 'Content-Type': 'text/html' } });
    }
    if (/^\/[\w-]+\/look$/.test(path)) return route.fulfill({ json: { look: null } });
    const note = NOTES.find((one) => `/${one.id}` === path);
    if (note) return route.fulfill({ json: { text: note.text } });
    return route.fallback();
  });
  await browserPage.goto('/#notebook');
  return state;
}

test('the cards cross to Read, a note reads as its page in its library, and Write opens where it was read', async ({ page: browser }) => {
  const state = await notebook(browser);
  await browser.locator('[data-guide="notebook.read-home"]').click();
  // Folders: the top level first, then a shelf per folder
  await expect(browser.locator('.shelf-name')).toHaveText(['Top level', 'Leads', 'Sheets']);
  await browser.getByRole('button', { name: 'Start reading' }).click();
  // the case notes come first; the next note is the synthesis, read as its page
  await browser.getByRole('button', { name: 'Next note' }).click();
  await expect(browser.frameLocator('.read-page iframe.shown').locator('h1')).toHaveText('Synthesis');
  await expect(browser.locator('.library-tree .leaf.on')).toHaveText('Synthesis');
  await expect(browser.locator('.read-aside .contents')).toContainText('The flight');
  // a note of a shelf, from the tree
  await browser.locator('.library-tree .shelf', { hasText: 'Sheets' }).click();
  await browser.locator('.library-tree .leaf', { hasText: 'Who is who' }).click();
  await expect(browser.frameLocator('.read-page iframe.shown').locator('h1')).toHaveText('Who is who');
  await expect(browser.locator('.read-aside .spot')).toContainText('2 of 2');
  // Write, then Read again
  await browser.getByRole('button', { name: 'Write', exact: true }).click();
  await expect(browser.locator('.cm-content')).toContainText('The family.');
  // Ctrl+F finds through the whole text, accents and case aside
  await browser.locator('.cm-content').click();
  await browser.keyboard.press('Control+f');
  await browser.locator('.find-bar input').fill('FAMILY');
  await expect(browser.locator('.find-bar .said')).toHaveText('1 of 1');
  await browser.keyboard.press('Escape');
  await expect(browser.locator('.find-bar')).toHaveCount(0);
  await browser.locator('[data-guide="notebook.read"]').click();
  await expect(browser.frameLocator('.read-page iframe.shown').locator('p')).toHaveText('The family.');
  expect(state.outside).toEqual([]);
});

test('a library made from the folders is arranged by dragging, and saved whole', async ({ page: browser }) => {
  const state = await notebook(browser);
  await browser.locator('[data-guide="notebook.read-home"]').click();
  await browser.getByRole('button', { name: 'Make a library from them' }).click();
  await browser.locator('.new-library input.input').fill('For the lawyer');
  await browser.getByRole('button', { name: 'Create' }).click();
  // made, and open to arrange
  await expect(browser.locator('.drawer')).toContainText('Case notes');
  expect(state.libraries[0]).toMatchObject({ title: 'For the lawyer' });
  expect(state.libraries[0].shelves.map((one) => [one.name, one.follows])).toEqual([['Top level', null], ['Leads', 'Leads'], ['Sheets', 'Sheets']]);
  // a note dragged between the two of Sheets stays there
  const sheets = browser.locator('.shelves .shelf', { hasText: 'Sheets' });
  await browser.locator('.drawer .filter input').fill('belgium');
  await browser.locator('.drawer .drawer-note', { hasText: 'Lead: Belgium' }).first().dragTo(sheets.locator('.row').nth(1), { targetPosition: { x: 40, y: 2 } });
  await expect(sheets.locator('.row-title')).toHaveText(['01. Identity', 'Lead: Belgium', '02. Who is who']);
  // the Leads shelf dragged before Top level
  await browser.locator('.shelves .shelf', { hasText: 'Leads' }).locator('.shelf-top').dragTo(browser.locator('.shelves .shelf').first(), { targetPosition: { x: 10, y: 60 } });
  await expect(browser.locator('.shelf-name')).toHaveText(['Leads', 'Top level', 'Sheets']);
  await expect.poll(() => state.saves.at(-1)?.shelves.map((one) => one.name)).toEqual(['Leads', 'Top level', 'Sheets']);
  const saved = state.saves.at(-1).shelves.find((one) => one.name === 'Sheets');
  expect(saved.notes).toEqual(['f01', 'l1', 'f02']);
  await browser.getByRole('button', { name: 'Done' }).click();
  await expect(browser.locator('.drawer')).toHaveCount(0);
  expect(state.outside).toEqual([]);
});
