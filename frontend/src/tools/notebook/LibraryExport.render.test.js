// @vitest-environment happy-dom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';

const mocks = vi.hoisted(() => ({ check: vi.fn(), export: vi.fn(), stop: vi.fn(async () => null), settle: vi.fn(async () => {}) }));
vi.mock('../../lib/notes/libraryExport.js', async (original) => ({
  ...(await original()), checkLibrary: mocks.check, exportLibrary: mocks.export, stopJob: mocks.stop, settleJob: mocks.settle,
}));
vi.mock('../../lib/notesExport.js', () => ({ revealExports: vi.fn(async () => ({})) }));

const { default: LibraryExport } = await import('./LibraryExport.svelte');

const LIBRARY = { id: 'e_lib', title: 'For the lawyer', edition: 'internal', shelves: [] };
const CHECKED = {
  status: 'done', pages: 11, appendix: 2, pictures: { count: 26, screen: 7e6, full: 31e6 }, internal: 3,
  zip_bytes: { screen: 8e6, full: 33e6 }, warnings: { total: 1, notes: [{ note: 'n1', title: 'Synthesis', warnings: [{ text: 'A picture has no credit' }] }] },
  diagrams: [{ key: 'k1', source: 'graph TB' }], left_out: 0,
};

let app;
let target;
afterEach(() => {
  if (app) unmount(app);
  app = null;
  target?.remove();
  document.body.innerHTML = '';
  vi.clearAllMocks();
});

async function settle() {
  for (let i = 0; i < 5; i += 1) { await tick(); await Promise.resolve(); }
  flushSync();
}

describe('a library exported', () => {
  it('checks at once, says what the zip will hold, and checks again for another edition', async () => {
    mocks.check.mockResolvedValue(CHECKED);
    target = document.createElement('div');
    document.body.append(target);
    app = mount(LibraryExport, { target, props: { caseId: 'c1', library: LIBRARY } });
    await settle();
    expect(mocks.check).toHaveBeenCalledWith('c1', 'e_lib', { edition: 'internal', outside: 'text', pictures: 'screen' }, expect.any(Object));
    const shown = document.querySelector('.library-export');
    expect(shown.querySelector('.sum').textContent.replace(/\s+/g, ' ')).toContain('11 pages · 26 pictures · about 8 MB');
    expect(shown.textContent).toContain('3 internal passages kept, in a marked box.');
    expect(shown.textContent).not.toContain('could not be laid out');
    [...shown.querySelectorAll('button')].find((one) => one.textContent === 'Full size').click();
    flushSync();
    expect(shown.querySelector('.sum').textContent).toContain('about 33 MB');
    expect(mocks.check).toHaveBeenCalledTimes(1);
    [...shown.querySelectorAll('button')].find((one) => one.textContent === 'Public').click();
    await settle();
    expect(mocks.check).toHaveBeenLastCalledWith('c1', 'e_lib', { edition: 'public', outside: 'text', pictures: 'full' }, expect.any(Object));
    expect(shown.textContent).toContain('3 internal passages left out.');
  });

  it('exports with the diagrams the check listed, says the file, and keeps the edition chosen', async () => {
    mocks.check.mockResolvedValue(CHECKED);
    mocks.export.mockResolvedValue({ status: 'done', file: 'For the lawyer - 2026-12-20.zip', folder: 'exports', bytes: 7e6 });
    const onedition = vi.fn();
    target = document.createElement('div');
    document.body.append(target);
    app = mount(LibraryExport, { target, props: { caseId: 'c1', library: LIBRARY, onedition } });
    await settle();
    const shown = document.querySelector('.library-export');
    [...shown.querySelectorAll('button')].find((one) => one.textContent === 'As an appendix').click();
    await settle();
    [...shown.querySelectorAll('button')].find((one) => one.textContent.includes('Export')).click();
    await settle();
    expect(mocks.export).toHaveBeenCalledWith('c1', 'e_lib', { edition: 'internal', outside: 'annex', pictures: 'screen' }, CHECKED.diagrams, expect.any(Object));
    expect(shown.querySelector('.done').textContent).toContain("For the lawyer - 2026-12-20.zip, in the case's exports");
    expect(onedition).not.toHaveBeenCalled();
  });

  it('says why a check could not run, and offers it again', async () => {
    mocks.check.mockRejectedValue(new Error('A road sweep is running: wait for it, or stop it.'));
    target = document.createElement('div');
    document.body.append(target);
    app = mount(LibraryExport, { target, props: { caseId: 'c1', library: LIBRARY } });
    await settle();
    const shown = document.querySelector('.library-export');
    expect(shown.textContent).toContain('A road sweep is running');
    expect([...shown.querySelectorAll('button')].some((one) => one.textContent === 'Check again')).toBe(true);
  });
});

describe('notes that could not be laid out', () => {
  it('are said by their count, the list of warnings saying why', async () => {
    mocks.check.mockResolvedValue({ ...CHECKED, left_out: 2 });
    target = document.createElement('div');
    document.body.append(target);
    app = mount(LibraryExport, { target, props: { caseId: 'c1', library: LIBRARY } });
    await settle();
    expect(document.querySelector('.library-export').textContent).toContain('2 notes could not be laid out');
  });
});
