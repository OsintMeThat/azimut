// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const NONE = { places: [], chosen: null, me: '', remind: 3, folder_name: 'Azimut cases', github: { repo: '', tokens: [] } };
const WINDOWS = {
  ...NONE,
  places: [
    { id: 'google-drive', name: 'Google Drive', path: '', found: false },
    { id: 'onedrive', name: 'OneDrive', path: 'C:\\Users\\you\\OneDrive\\Azimut cases', found: true },
    { id: 'onedrive-2', name: 'OneDrive', path: 'C:\\Users\\you\\OneDrive - Harbour\\Azimut cases', found: true },
  ],
};
let server;
const nameOf = (place) => (place.kind === 'github' ? place.repo : 'OneDrive');
const shown = (place) => ({ ...place, name: nameOf(place), where: place.path ?? place.repo });
const readPlaces = vi.fn(async () => server);
const choosePlace = vi.fn(async (place) => {
  server = { ...server, chosen: { ...shown(place), ready: true, error: '' } };
  return server;
});
/** The tokens kept, `token` being `owner`'s from then on, or forgotten. */
const keeping = (owner, token) => {
  const rest = server.github.tokens.filter((one) => one.owner !== owner);
  return token ? [...rest, { owner, hint: `…${token.slice(-4)}` }] : rest;
};
const setSaveToken = vi.fn(async (owner, token) => (server = { ...server, github: { ...server.github, tokens: keeping(owner, token) } }));
const setSavePreferences = vi.fn(async (body) => (server = { ...server, ...body }));
const checkPlace = vi.fn(async ({ kind, path, repo, token }) => {
  if (token) server = { ...server, github: { ...server.github, tokens: keeping(repo.split('/')[0], token) } };
  return {
    place: shown(kind === 'github' ? { kind, repo } : { kind, path }), tokens: server.github.tokens,
    sentence: repo ? `Azimut reaches ${repo}, a private repository` : '',
  };
});
vi.mock('../../lib/savesApi.js', () => ({ readPlaces, choosePlace, setSaveToken, setSavePreferences, checkPlace }));
const refreshSaves = vi.fn(async () => {});
vi.mock('../../lib/saves.svelte.js', () => ({ refreshSaves }));
vi.mock('../../lib/exportDest.js', () => ({
  CASE_FOLDER_LABEL: '', createFolder: vi.fn(), saveDestination: vi.fn(),
  folderRoots: async () => ({ roots: [{ path: '/home/you', label: 'Home' }] }),
  listFolder: async (path) => ({ path, crumbs: [{ name: 'you', path }], folders: [], writable: true, truncated: false }),
}));
const { default: SavePlaces } = await import('./SavePlaces.svelte');

let live;
async function settle() {
  for (let i = 0; i < 12; i++) await Promise.resolve();
  flushSync();
}
async function show(said, props = {}) {
  server = said;
  live = mount(SavePlaces, { target: document.body, props });
  flushSync();
  await settle();
}
const $ = (selector) => document.querySelector(selector);
const radio = (id) => $(`input[type="radio"][value="${id}"]`);
const press = (label) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === label);
const picked = () => $('input[type="radio"]:checked')?.value;
async function type(input, value) {
  input.value = value;
  input.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
}
/** What a mouse does to a radio, or the arrows, which only walk. */
async function pick(id, { byKey = false } = {}) {
  const box = radio(id);
  box.dispatchEvent(byKey ? new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }) : new Event('pointerdown', { bubbles: true }));
  box.checked = true;
  box.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
}

beforeEach(() => {
  for (const mock of [readPlaces, choosePlace, setSaveToken, setSavePreferences, checkPlace, refreshSaves]) mock.mockClear();
});
afterEach(() => {
  if (live) unmount(live);
  document.body.innerHTML = '';
});

describe('the drives of this computer', () => {
  it('come first, the paths telling two of the same name apart, and one that is not here cannot be picked', async () => {
    await show(WINDOWS);
    const rows = [...document.querySelectorAll('.place')].map((row) => row.textContent.replace(/\s+/g, ' ').trim());
    expect(rows).toEqual([
      'Google Drive not on this computer', 'OneDrive C:\\Users\\you\\OneDrive\\Azimut cases',
      'OneDrive C:\\Users\\you\\OneDrive - Harbour\\Azimut cases', 'Another folder a disk, a NAS, any synced folder',
      'GitHub a private repository, nothing to install',
    ]);
    expect(radio('google-drive').disabled).toBe(true);
  });

  it('are offered in the panel and kept at the press alone', async () => {
    const onchosen = vi.fn();
    await show(WINDOWS, { onchosen });
    expect(picked()).toBe('onedrive');
    await pick('onedrive-2');
    expect(choosePlace).not.toHaveBeenCalled();
    press('Use this place').click();
    await settle();
    expect(choosePlace).toHaveBeenCalledWith({ kind: 'folder', path: 'C:\\Users\\you\\OneDrive - Harbour\\Azimut cases' });
    expect(onchosen).toHaveBeenCalledWith(server);
  });

  it('are kept as picked in Settings, where nothing is picked for the analyst', async () => {
    await show(WINDOWS);
    expect(picked()).toBeUndefined();
    await pick('onedrive');
    expect(choosePlace).toHaveBeenCalledWith({ kind: 'folder', path: 'C:\\Users\\you\\OneDrive\\Azimut cases' });
    expect(refreshSaves).toHaveBeenCalled();
    expect(press('Use this place')).toBeUndefined();
  });

  it('leave GitHub, which needs nothing installed, on a computer with none', async () => {
    await show(NONE, { onchosen: vi.fn() });
    expect(picked()).toBe('github');
    expect(press('Use this place').disabled).toBe(true);
  });
});

describe('another folder', () => {
  it('is walked to on a press, not as the arrows go by', async () => {
    await show(NONE);
    await pick('folder', { byKey: true });
    expect($('[role="dialog"]')).toBeNull();
    press('Choose…').click();
    await settle();
    expect($('[role="dialog"]').textContent).toContain('Where to save your cases');
    press('Save them here').click();
    await settle();
    expect(choosePlace).toHaveBeenCalledWith({ kind: 'folder', path: '/home/you' });
  });

  it('opens the walk at once under the mouse', async () => {
    await show(NONE);
    await pick('folder');
    expect($('[role="dialog"]')).not.toBeNull();
  });
});

describe('GitHub', () => {
  it('is asked at the press, with the token typed, and chosen on a yes', async () => {
    await show(NONE);
    await pick('github');
    expect(checkPlace).not.toHaveBeenCalled();
    const [repo, token] = document.querySelectorAll('form .input');
    expect(press('Check').disabled).toBe(true);
    await type(repo, ' kestrel/azimut-cases ');
    await type(token, 'github_pat_secret1234');
    press('Check').click();
    await settle();
    expect(checkPlace).toHaveBeenCalledWith({ kind: 'github', repo: 'kestrel/azimut-cases', token: 'github_pat_secret1234', reading: false });
    expect(choosePlace).toHaveBeenCalledWith({ kind: 'github', repo: 'kestrel/azimut-cases' });
    expect($('.good').textContent).toContain('Azimut reaches kestrel/azimut-cases');
    expect(document.body.innerHTML).not.toContain('secret1234'); // kept, and never shown again
  });

  it('is not chosen on a no, and says why', async () => {
    checkPlace.mockRejectedValueOnce(new Error('kestrel/azimut-cases is public; make it private on GitHub, in its Settings'));
    const onchosen = vi.fn();
    await show({ ...NONE, github: { repo: '', tokens: [{ owner: 'Kestrel', hint: '…1234' }] } }, { onchosen });
    await type($('form .input'), 'kestrel/azimut-cases');
    press('Use this place').click();
    await settle();
    expect($('[role="alert"]').textContent).toContain('is public; make it private');
    expect(choosePlace).not.toHaveBeenCalled();
    expect(onchosen).not.toHaveBeenCalled();
  });

  const MINE = {
    ...NONE, chosen: { ...shown({ kind: 'github', repo: 'k/c' }), ready: true, error: '' },
    github: { repo: 'k/c', tokens: [{ owner: 'k', hint: '…1234' }, { owner: 'desk', hint: '…5678' }] },
  };
  const said = () => [...document.querySelectorAll('.kept span')].map((one) => one.textContent);

  it('asks for no token it has, whose it is being the repository’s', async () => {
    await show(MINE);
    expect(said()).toEqual(['GitHub token for k kept …1234', 'GitHub token for desk kept …5678']);
    expect($('form input[type="password"]')).toBeNull();
    await type($('form .input'), 'press/quay-7');
    expect($('form label[for$="-token"]').textContent).toBe('Token for press');
    expect(press('Check').disabled).toBe(true);
    await type($('form .input'), 'DESK/quay-7');
    expect(said()).toEqual(['GitHub token for desk kept …5678', 'GitHub token for k kept …1234']);
    expect(press('Check').disabled).toBe(false);
  });

  it('lets each token go or be replaced', async () => {
    await show(MINE);
    const [, theirs] = document.querySelectorAll('.kept');
    [...theirs.querySelectorAll('button')].find((one) => one.textContent === 'Replace…').click();
    await settle();
    await type($('.tokens input'), 'github_pat_new9999');
    press('Replace').click();
    await settle();
    expect(setSaveToken).toHaveBeenLastCalledWith('desk', 'github_pat_new9999');
    expect(said()).toEqual(['GitHub token for k kept …1234', 'GitHub token for desk kept …9999']);
    press('Forget').click();
    await settle();
    expect(setSaveToken).toHaveBeenLastCalledWith('k', '');
    expect($('form input[type="password"]')).not.toBeNull();
  });

  it('asks for another when GitHub refuses the one kept', async () => {
    checkPlace.mockRejectedValueOnce(new Error('GitHub refused the token for k: it may be mistyped, expired or revoked; make a new one, then paste it'));
    await show(MINE);
    press('Check').click();
    await settle();
    expect($('form label[for$="-token"]').textContent).toBe('Token for k');
    press('Cancel').click();
    await settle();
    expect(said()[0]).toBe('GitHub token for k kept …1234');
  });
});

describe('one case alone', () => {
  const HERE = WINDOWS.places[1].path;

  it('goes to a repository of its own, and the others where they went', async () => {
    const onchosen = vi.fn();
    const mine = { ...shown({ kind: 'github', repo: 'k/c' }), ready: true, error: '' };
    await show({ ...WINDOWS, chosen: mine, github: { repo: 'k/c', tokens: [{ owner: 'k', hint: '…1234' }] } }, { onchosen, forCase: true });
    expect([picked(), $('form .input').value]).toEqual(['github', '']);
    expect(document.body.textContent).toContain('For two or three');
    await type($('form .input'), 'desk/quay-7');
    await type($('form input[type="password"]'), 'github_pat_desk5678');
    press('Use this place').click();
    await settle();
    expect(checkPlace).toHaveBeenCalledWith({ kind: 'github', repo: 'desk/quay-7', token: 'github_pat_desk5678', reading: false });
    expect(onchosen).toHaveBeenCalledWith(shown({ kind: 'github', repo: 'desk/quay-7' }));
    expect(choosePlace).not.toHaveBeenCalled();
  });

  it('or to a folder the analyst picks, never the one it is in', async () => {
    const onchosen = vi.fn();
    await show({ ...WINDOWS, chosen: { ...shown({ kind: 'folder', path: HERE }), ready: true, error: '' } }, { onchosen, forCase: true, except: HERE });
    expect(picked()).toBe('folder');
    expect(document.body.textContent).not.toContain(HERE);
    press('Choose…').click();
    await settle();
    expect($('[role="dialog"]').textContent).toContain('Where to save this case');
    press('Save it here').click();
    await settle();
    expect(checkPlace).not.toHaveBeenCalled();
    press('Use this place').click();
    await settle();
    expect(onchosen).toHaveBeenCalledWith(shown({ kind: 'folder', path: '/home/you' }));
    expect(choosePlace).not.toHaveBeenCalled();
  });
});

describe('what goes with the place, in Settings', () => {
  it('keeps the name and the reminder, and asks for neither in the panel', async () => {
    await show(WINDOWS);
    const name = $('.mine .input');
    await type(name, ' Kestrel ');
    name.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(setSavePreferences).toHaveBeenCalledWith({ me: 'Kestrel' });
    const wait = $('.mine select');
    expect([...wait.options].map((one) => one.textContent)).toEqual(['3 days', 'a week', 'never']);
    wait.value = '7';
    wait.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(setSavePreferences).toHaveBeenLastCalledWith({ remind: 7 });
    unmount(live);
    document.body.innerHTML = '';
    await show(WINDOWS, { onchosen: vi.fn() });
    expect($('.mine')).toBeNull();
  });

  it('says when the chosen place does not answer', async () => {
    await show({ ...WINDOWS, chosen: { kind: 'folder', path: '/mnt/disk/cases', name: 'cases', where: '/mnt/disk/cases', ready: false, error: 'the folder /mnt/disk/cases is not there; plug its disk in' } });
    expect(picked()).toBe('folder');
    expect($('[role="alert"]').textContent).toBe('The folder /mnt/disk/cases is not there; plug its disk in.');
  });

  it('gives every control a title', async () => {
    await show(NONE);
    await pick('github');
    for (const one of document.querySelectorAll('input, select, button, a, summary')) expect(one.title, one.outerHTML).not.toBe('');
  });
});
