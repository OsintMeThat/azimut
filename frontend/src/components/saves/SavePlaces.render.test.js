// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const NONE = { places: [], chosen: null, me: '', remind: 3, folder_name: 'Azimut cases', github: { repo: '', token: { set: false, hint: '' } } };
const WINDOWS = {
  ...NONE,
  places: [
    { id: 'google-drive', name: 'Google Drive', path: '', found: false },
    { id: 'onedrive', name: 'OneDrive', path: 'C:\\Users\\you\\OneDrive\\Azimut cases', found: true },
    { id: 'onedrive-2', name: 'OneDrive', path: 'C:\\Users\\you\\OneDrive - Harbour\\Azimut cases', found: true },
  ],
};
let server;
const nameOf = (place) => (place.kind === 'github' ? 'GitHub' : 'OneDrive');
const readPlaces = vi.fn(async () => server);
const choosePlace = vi.fn(async (place) => {
  server = { ...server, chosen: { ...place, name: nameOf(place), where: place.path ?? place.repo, ready: true, error: '' } };
  return server;
});
const setSaveToken = vi.fn(async (token) => {
  server = { ...server, github: { ...server.github, token: { set: Boolean(token), hint: token ? `…${token.slice(-4)}` : '' } } };
  return server;
});
const setSavePreferences = vi.fn(async (body) => (server = { ...server, ...body }));
const checkSaveRepository = vi.fn(async (repo) => ({ ok: true, sentence: `Azimut reaches ${repo}, a private repository` }));
vi.mock('../../lib/savesApi.js', () => ({ readPlaces, choosePlace, setSaveToken, setSavePreferences, checkSaveRepository }));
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
  for (const mock of [readPlaces, choosePlace, setSaveToken, setSavePreferences, checkSaveRepository, refreshSaves]) mock.mockClear();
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
  it('is asked at the press, with the token kept first, and chosen on a yes', async () => {
    await show(NONE);
    await pick('github');
    expect(checkSaveRepository).not.toHaveBeenCalled();
    const [repo, token] = document.querySelectorAll('form .input');
    expect(press('Check').disabled).toBe(true);
    await type(repo, ' kestrel/azimut-cases ');
    await type(token, 'github_pat_secret1234');
    press('Check').click();
    await settle();
    expect(setSaveToken).toHaveBeenCalledWith('github_pat_secret1234');
    expect(checkSaveRepository).toHaveBeenCalledWith('kestrel/azimut-cases');
    expect(choosePlace).toHaveBeenCalledWith({ kind: 'github', repo: 'kestrel/azimut-cases' });
    expect($('.good').textContent).toContain('Azimut reaches kestrel/azimut-cases');
    expect(document.body.innerHTML).not.toContain('secret1234'); // kept, and never shown again
  });

  it('is not chosen on a no, and says why', async () => {
    checkSaveRepository.mockResolvedValueOnce({ ok: false, sentence: 'kestrel/azimut-cases is public; make it private on GitHub, in its Settings' });
    const onchosen = vi.fn();
    await show({ ...NONE, github: { repo: '', token: { set: true, hint: '…1234' } } }, { onchosen });
    await type($('form .input'), 'kestrel/azimut-cases');
    press('Use this place').click();
    await settle();
    expect($('[role="alert"]').textContent).toContain('is public; make it private');
    expect(choosePlace).not.toHaveBeenCalled();
    expect(onchosen).not.toHaveBeenCalled();
  });

  it('forgets the token on a press', async () => {
    await show({ ...NONE, chosen: { kind: 'github', repo: 'k/c', name: 'GitHub', where: 'k/c', ready: true, error: '' }, github: { repo: 'k/c', token: { set: true, hint: '…1234' } } });
    press('Forget the token').click();
    await settle();
    expect(setSaveToken).toHaveBeenCalledWith('');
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
