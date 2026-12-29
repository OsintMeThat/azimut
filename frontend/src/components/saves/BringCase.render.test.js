// @vitest-environment happy-dom
/**
 * *Bring a case back*, mounted: what a place holds, a password that opens or does not, a save that
 * cannot come, and the one that does.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const calls = vi.hoisted(() => ({ get: vi.fn(), post: vi.fn(), put: vi.fn() }));
vi.mock('../../lib/api.js', () => ({ api: { ...calls, del: vi.fn() } }));
const { default: BringCase } = await import('./BringCase.svelte');
const { bring } = await import('../../lib/bringCase.svelte.js');
const { uiState } = await import('../../lib/state.svelte.js');

const AT = '2026-12-20T09:10:00Z';
const refuse = (message, status) => Object.assign(new Error(message), { status });
const row = (more) => ({ vault: 'v1', name: null, known: false, saves: 2, last_at: AT, by: '', cases: [], ...more });
const save = (id, more) => ({ id, at: AT, by: 'Heron', azimut: '0.4.0', readable: true, arrived: true, contents: { media: 3 }, ...more });
const CASE = { name: 'Strait crossing', cover: ['data:image/png;base64,'], saves: [save('s2'), save('s1')] };
const done = { id: 'r', kind: 'bring', state: 'done', stage: 'opening', done: 1, total: 1, error: '', result: { case_id: 'strait', name: 'Strait crossing', files: 4, follows: true } };

/** What the server answers, each one a function of the body so that a test can refuse. */
let server;
let app;

beforeEach(() => {
  server = {
    places: () => ({ places: [], chosen: { kind: 'folder', path: '/drive', name: 'Drive', ready: true }, me: '', remind: 7, github: { repo: '', tokens: [] } }),
    look: () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [row(), row({ vault: 'v2', known: true, name: 'Harbour', by: 'Kestrel' })] }),
    unlock: () => CASE,
    bring: () => done,
    check: ({ kind, path, repo }) => ({ place: { kind, path, repo, name: repo, where: repo ?? path }, sentence: '', tokens: [{ owner: 'desk', hint: '…1234' }] }),
    run: () => done,
  };
  calls.get.mockImplementation(async (path) => {
    if (path === '/api/saves/places') return server.places();
    if (path.startsWith('/api/saves/runs/')) return server.run();
    if (path === '/api/cases/strait') return { id: 'strait', name: 'Strait crossing' };
    return [];
  });
  calls.post.mockImplementation(async (path, body) => {
    if (path === '/api/saves/look') return server.look(body);
    if (path === '/api/saves/unlock') return server.unlock(body);
    if (path === '/api/saves/bring') return server.bring(body);
    if (path === '/api/saves/place/check') return server.check(body);
    return {};
  });
  Object.assign(bring, { open: true, run: null, name: '', cover: [], elsewhere: null });
});
afterEach(() => {
  unmount(app);
  document.body.innerHTML = '';
  uiState.toasts.length = 0;
  vi.clearAllMocks();
});

const settle = (check) => vi.waitFor(() => {
  flushSync();
  check();
});
const text = () => document.body.textContent.replace(/\s+/g, ' ');
const button = (label) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === label);
const says = (words) => settle(() => expect(text()).toContain(words));
const posted = (path) => calls.post.mock.calls.filter(([one]) => one === path).map(([, body]) => body);
function click(node) {
  node.click();
  flushSync();
}
async function show(words) {
  app = mount(BringCase, { target: document.body });
  await says(words);
}
async function write(field, value) {
  field.value = value;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  flushSync();
}
async function type(password) {
  const field = document.querySelector('input[type="password"]');
  field.value = password;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  flushSync();
  document.querySelector('form').dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
}

describe('the cases in the place', () => {
  it('are named when their key is here, and only looked at', async () => {
    await show('Saved in Drive.');
    const rows = [...document.querySelectorAll('li')].map((one) => one.textContent.replace(/\s+/g, ' ').trim());
    expect(rows[0]).toMatch(/^A locked case 2 saves, the last one /);
    expect(rows[1]).toMatch(/^Harbour 2 saves, .* by Kestrel$/);
    // the known one shows its pictures, the locked one is asked nothing
    await settle(() => expect(posted('/api/saves/unlock').map((one) => one.vault)).toEqual(['v2']));
    expect(posted('/api/saves/bring')).toEqual([]);
  });

  it('on GitHub are not each asked for their pictures', async () => {
    server.look = () => ({ place: { kind: 'github', name: 'k/c' }, cases: [row({ known: true, name: 'A' }), row({ vault: 'v2', known: true, name: 'B' })] });
    await show('Saved in k/c.');
    expect(posted('/api/saves/unlock')).toEqual([]);
  });

  it('that are here already open instead', async () => {
    server.look = () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [row({ known: true, name: 'Strait crossing', cases: ['strait'] }), row({ vault: 'v2' })] });
    await show('On this computer.');
    click(button('Open'));
    await settle(() => expect(calls.get).toHaveBeenCalledWith('/api/cases/strait'));
    expect(bring.open).toBe(false);
  });

  it('are asked for where they are when no place is chosen, and looking chooses none', async () => {
    server.places = () => ({ places: [{ id: 'gdrive', name: 'Google Drive', path: '/g', found: true }], chosen: null, me: '', remind: 7, github: { repo: '', tokens: [] } });
    await show('Where is it saved?');
    await says('Google Drive');
    expect(posted('/api/saves/look')).toEqual([]);
    click(button('Look there'));
    await says('Saved in Drive.');
    expect(posted('/api/saves/place/check')).toEqual([{ kind: 'folder', path: '/g', reading: true }]);
    expect(posted('/api/saves/look')).toEqual([{ place: { kind: 'folder', path: '/g' } }]);
    expect(calls.put).not.toHaveBeenCalled();
    expect(button('Your place')).toBeUndefined();
  });

  it('are looked for in a repository somebody shared, which is not typed again the next time', async () => {
    server.places = () => ({ places: [], chosen: { kind: 'github', repo: 'k/c', name: 'k/c', where: 'k/c', ready: true }, me: '', remind: 7, github: { repo: 'k/c', tokens: [{ owner: 'k', hint: '…9999' }] } });
    await show('Saved in Drive.');
    click(button('Another place…'));
    await says('Where is it saved?');
    await says('Repository');
    const [repo] = document.querySelectorAll('form .input');
    expect(repo.value).toBe('');
    await write(repo, 'desk/quay-7');
    expect(text()).toContain('Token for desk');
    await write(document.querySelectorAll('form .input')[1], 'github_pat_theirs');
    click(button('Look there'));
    await says('Saved in Drive.');
    expect(posted('/api/saves/place/check')).toEqual([{ kind: 'github', repo: 'desk/quay-7', token: 'github_pat_theirs', reading: true }]);
    const there = { place: { kind: 'github', repo: 'desk/quay-7' } };
    expect(posted('/api/saves/look')).toEqual([{ place: null }, there]);

    unmount(app);
    await show('Saved in Drive.');
    expect(posted('/api/saves/look').at(-1)).toEqual(there);
    click(button('Your place'));
    await settle(() => expect(posted('/api/saves/look').at(-1)).toEqual({ place: null }));
    expect(calls.put).not.toHaveBeenCalled();
  });

  it('can be none, which says what to do, and a place gone can be looked at again', async () => {
    server.look = () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [] });
    await show('No case is saved in Drive yet.');
    server.look = () => { throw refuse('the folder /drive is not there', 409); };
    click(button('Look again'));
    await says('The folder /drive is not there.');
    expect(document.querySelector('[role="alert"]')).toBeTruthy();
    server.look = () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [row(), row({ vault: 'v2' })] });
    click(button('Look again'));
    await says('Saved in Drive.');
  });
});

describe('a locked case', () => {
  beforeEach(() => {
    server.look = () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [row()] });
  });

  it('alone there goes straight to its password, which may not be the one', async () => {
    server.unlock = ({ password }) => { if (password !== 'tide') throw refuse('that password does not open this case', 403); return CASE; };
    await show('In Drive. 2 saves, the last one');
    expect(button('Open').disabled).toBe(true);
    await type('sea');
    await says('That password does not open this case.');
    expect(text()).not.toContain('Strait crossing');
    await type('tide');
    await says('Strait crossing');
    expect(posted('/api/saves/unlock').at(-1)).toEqual({ vault: 'v1', password: 'tide', place: null });
    expect([...document.querySelectorAll('input[type="radio"]')].map((one) => one.checked)).toEqual([true, false]);
    // nothing of the password stays on the page
    expect(document.querySelector('input[type="password"]')).toBeNull();
  });

  it('comes back, is opened, and the dialog goes', async () => {
    await show('A locked case');
    await type('tide');
    await says('Lands beside your other cases.');
    const press = button('Bring it back');
    press.click();
    press.click(); // twice in one go is one press
    await settle(() => expect(bring.open).toBe(false));
    expect(posted('/api/saves/bring')).toEqual([{ vault: 'v1', save: 's2' }]);
    expect(calls.get).toHaveBeenCalledWith('/api/cases/strait');
    expect(bring.run).toBeNull();
  });

  it('is asked for its password again when this computer lost its key', async () => {
    server.look = () => ({ place: { kind: 'github', name: 'k/c' }, cases: [row({ known: true, name: 'Harbour' })] });
    server.unlock = () => { throw refuse('that password does not open this case', 403); };
    await show('Harbour');
    click(document.querySelector('.case'));
    await says('Its password');
  });
});

describe('a save that cannot come', () => {
  beforeEach(() => {
    server.look = () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [row()] });
  });

  it('made by a newer Azimut points at the update, and an older one is picked', async () => {
    server.unlock = () => ({ ...CASE, saves: [save('s3', { readable: false, azimut: '0.5.0' }), save('s2')] });
    await show('A locked case');
    await type('tide');
    await says('The latest was made with Azimut 0.5.0. Update Azimut to open it.');
    expect(button('Bring it back').disabled).toBe(false);
    click(button('Update Azimut'));
    expect([bring.open, uiState.tool, uiState.settingsTab]).toEqual([false, 'settings', 'system']);
  });

  it('still arriving can be looked at again, with the password already given', async () => {
    server.unlock = () => ({ ...CASE, saves: [save('s2', { arrived: false })] });
    await show('A locked case');
    await type('tide');
    await says('Let Drive catch up, then look again.');
    expect(button('Bring it back').disabled).toBe(true);
    server.unlock = () => CASE;
    click(button('Look again'));
    await settle(() => expect(button('Bring it back').disabled).toBe(false));
    expect(posted('/api/saves/unlock').at(-1).password).toBe('tide');
  });
});

describe('a case on its way', () => {
  const going = { ...done, state: 'running', stage: 'fetching', done: 1, total: 4, result: null };
  beforeEach(() => {
    server.look = () => ({ place: { kind: 'folder', name: 'Drive', path: '/drive' }, cases: [row()] });
    server.bring = () => going;
    server.run = () => going;
  });
  async function start() {
    await show('A locked case');
    await type('tide');
    await says('Lands beside');
    click(button('Bring it back'));
    await says('Fetching its files');
  }

  it('can be stopped, back to its saves', async () => {
    await start();
    expect(document.querySelector('[role="progressbar"]').getAttribute('aria-valuenow')).toBe('25');
    server.run = () => ({ ...going, state: 'cancelled' });
    click(button('Stop'));
    await settle(() => expect(button('Bring it back')).toBeTruthy());
    expect(posted('/api/saves/runs/r/cancel')).toHaveLength(1);
    expect(calls.get).not.toHaveBeenCalledWith('/api/cases/strait');
  });

  it('goes on with the dialog put away, and offers the case once it is here', async () => {
    await start();
    click(button('Close'));
    expect(bring.open).toBe(false);
    server.run = () => done;
    await settle(() => expect(uiState.toasts.at(-1).message).toBe('“Strait crossing” is back'));
    // whatever the analyst was reading meanwhile stays open
    expect(calls.get).not.toHaveBeenCalledWith('/api/cases/strait');
    uiState.toasts.at(-1).action.onClick();
    await settle(() => expect(calls.get).toHaveBeenCalledWith('/api/cases/strait'));
  });

  it('that fails says why, and goes back to the choice', async () => {
    await start();
    server.run = () => ({ ...going, state: 'failed', error: 'the disk is full' });
    await says('The disk is full.');
    click(button('Try again'));
    await settle(() => expect(button('Bring it back')).toBeTruthy());
  });
});
