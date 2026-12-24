// @vitest-environment happy-dom
/**
 * Settings › Plugins: the empty state, each plugin with its version, source and what
 * keeps it from loading, a switch, an install that warns first and asks again before
 * replacing, and a remove that asks first.
 */
import { afterEach, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';

const mocks = vi.hoisted(() => {
  const plugin = (id, extra = {}) => ({
    id, name: id === 'hello' ? 'Hello' : 'Pip tool', version: '0.1.0', api: 1, description: '', source: 'folder',
    enabled: false, loaded: false, error: null, restart: false, status: null, ui: null, ...extra,
  });
  const state = { plugins: [] };
  const answer = () => ({ api_versions: [1], plugins: state.plugins });
  return {
    plugin,
    state,
    api: {
      get: vi.fn(async () => answer()),
      post: vi.fn(async (path) => {
        if (path.endsWith('/enable')) state.plugins = state.plugins.map((p) => (path.includes(`/${p.id}/`) ? { ...p, enabled: true, loaded: true } : p));
        if (path.endsWith('/disable')) state.plugins = state.plugins.map((p) => (path.includes(`/${p.id}/`) ? { ...p, enabled: false, loaded: false } : p));
        if (path === '/api/plugins/install') {
          state.plugins = [plugin('hello', { enabled: true, loaded: true, description: 'Says hello.' })];
          return { ...answer(), installed: 'hello' };
        }
        return answer();
      }),
      put: vi.fn(async () => ({})),
      del: vi.fn(async (path) => {
        state.plugins = state.plugins.filter((p) => !path.endsWith(`/${p.id}`));
        return answer();
      }),
    },
  };
});
vi.mock('../../lib/api.js', () => ({ api: mocks.api }));

const { default: PluginsTab } = await import('./PluginsTab.svelte');
const { prefs, uiState, updatesState } = await import('../../lib/state.svelte.js');
const { pluginsState } = await import('../../lib/plugins/host.svelte.js');
const { FULL_HOW, INSTALL_WARNING } = await import('../../lib/pluginHelp.js');

let held;
afterEach(() => {
  if (held) unmount(held);
  held = null;
  document.body.innerHTML = '';
  mocks.state.plugins = [];
  updatesState.app = null;
  pluginsState.list = [];
  prefs.scoutBubble = true;
  uiState.toasts.splice(0);
  vi.clearAllMocks();
});

async function settle() {
  for (let round = 0; round < 8; round++) { await tick(); await Promise.resolve(); }
  flushSync();
}
async function show(plugins = []) {
  mocks.state.plugins = plugins;
  held = mount(PluginsTab, { target: document.body });
  await settle();
}
const rows = () => [...document.querySelectorAll('.plugins > li')];
const dialog = () => document.querySelector('[role="alertdialog"]');
const press = async (label) => {
  [...dialog().querySelectorAll('button')].find((button) => button.textContent.trim() === label).click();
  await settle();
};
async function pick(name = 'hello-0.1.0.zip') {
  const input = document.querySelector('input[type="file"]');
  Object.defineProperty(input, 'files', { value: [new File(['zip'], name, { type: 'application/zip' })], configurable: true });
  input.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
}

it('says so when no plugin is installed', async () => {
  await show();
  expect(mocks.api.get).toHaveBeenCalledWith('/api/plugins');
  expect(document.body.textContent).toContain('No plugins installed.');
  expect(rows()).toHaveLength(0);
});

it('lists each plugin with its version, where it came from and why it is not loaded', async () => {
  await show([
    mocks.plugin('hello', { description: 'Says hello.', enabled: true, error: 'RuntimeError: no key set' }),
    mocks.plugin('pip-tool', { source: 'pip', enabled: true, loaded: true }),
    mocks.plugin('newer', { name: 'Newer', enabled: true, restart: true }),
  ]);
  const [hello, pip, newer] = rows();
  expect(hello.querySelector('b').textContent).toBe('Hello');
  expect(hello.textContent).toContain('0.1.0');
  expect(hello.textContent).toContain('Says hello.');
  expect(hello.textContent).toContain('Not loaded: RuntimeError: no key set');
  expect(hello.querySelector('input[type="checkbox"]').checked).toBe(true);
  expect(hello.querySelector('[aria-label="Remove Hello"]')).not.toBeNull();
  // one installed with pip is removed with pip
  expect(pip.querySelector('.source').textContent).toBe('pip');
  expect(pip.querySelector('[aria-label^="Remove"]')).toBeNull();
  expect(newer.textContent).toContain('Restart Azimut to load this version.');
});

it('shows the line a plugin says of itself, its licence for instance', async () => {
  await show([
    mocks.plugin('hello', { enabled: true, loaded: true, status: 'Full, 87 days left' }),
    mocks.plugin('pip-tool', { source: 'pip', enabled: true, loaded: true }),
  ]);
  const [hello, pip] = rows();
  expect(hello.querySelector('.status').textContent).toBe('Full, 87 days left');
  expect(hello.querySelector('.status.problem')).toBeNull();
  expect(pip.querySelector('.status')).toBeNull();
});

it('says why a plugin\'s screen did not start', async () => {
  await show([mocks.plugin('hello', { enabled: true, loaded: true })]);
  pluginsState.failed.hello = 'no key set';
  flushSync();
  expect(rows()[0].textContent).toContain('Did not start: no key set');
  delete pluginsState.failed.hello;
});

it('switches a plugin on and off at once', async () => {
  await show([mocks.plugin('hello')]);
  const box = () => rows()[0].querySelector('input[type="checkbox"]');
  box().checked = true;
  box().dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/hello/enable');
  expect(uiState.toasts.map((toast) => toast.message)).toContain('Hello is on');
  expect(box().checked).toBe(true);
  box().checked = false;
  box().dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/hello/disable');
  expect(box().checked).toBe(false);
});

it('puts the switch back when the server refuses it', async () => {
  await show([mocks.plugin('hello')]);
  mocks.api.post.mockRejectedValueOnce(Object.assign(new Error('it is installed as a folder and with pip: remove one'), { status: 422 }));
  const box = rows()[0].querySelector('input[type="checkbox"]');
  box.checked = true;
  box.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  expect(box.checked).toBe(false);
  expect(uiState.toasts.map((toast) => toast.message)).toContain(
    'Could not switch Hello on: it is installed as a folder and with pip: remove one',
  );
});

it('warns before an install that a plugin runs code here, then installs it switched on', async () => {
  await show();
  await pick();
  expect(dialog().textContent).toContain('Install this plugin?');
  expect(dialog().textContent).toContain(INSTALL_WARNING);
  expect(dialog().textContent).toContain('hello-0.1.0.zip');
  expect(mocks.api.post).not.toHaveBeenCalled();
  await press('Install');
  const [path, form] = mocks.api.post.mock.calls[0];
  expect(path).toBe('/api/plugins/install');
  expect(form.get('file').name).toBe('hello-0.1.0.zip');
  expect(form.get('enable')).toBe('true');
  expect(form.get('replace')).toBeNull();
  expect(dialog()).toBeNull();
  expect(rows()[0].textContent).toContain('Says hello.');
  expect(uiState.toasts.map((toast) => toast.message)).toContain('Hello is on');
});

it('installs nothing when the warning is turned down', async () => {
  await show();
  await pick();
  await press('Cancel');
  expect(dialog()).toBeNull();
  expect(mocks.api.post).not.toHaveBeenCalled();
});

it('asks before replacing a plugin installed already', async () => {
  await show([mocks.plugin('hello')]);
  const conflict = Object.assign(new Error('Hello 0.1.0 is installed already'), { status: 409 });
  mocks.api.post.mockRejectedValueOnce(conflict);
  await pick('hello-0.2.0.zip');
  await press('Install');
  expect(dialog().textContent).toContain('Replace the installed plugin?');
  expect(dialog().textContent).toContain('Hello 0.1.0 is installed already. Replace it with hello-0.2.0.zip?');
  await press('Replace');
  const [, form] = mocks.api.post.mock.calls[1];
  expect(form.get('replace')).toBe('true');
  expect(form.get('file').name).toBe('hello-0.2.0.zip');
});

it('says why a zip was refused', async () => {
  await show();
  mocks.api.post.mockRejectedValueOnce(Object.assign(new Error('the zip holds a link (hello/x.js)'), { status: 422 }));
  await pick();
  await press('Install');
  expect(uiState.toasts.map(({ message, kind }) => [message, kind])).toContainEqual(
    ['Could not install the plugin: the zip holds a link (hello/x.js)', 'danger'],
  );
  expect(dialog()).toBeNull();
});

it('asks before removing a plugin, saying what it saved stays', async () => {
  await show([mocks.plugin('hello')]);
  rows()[0].querySelector('[aria-label="Remove Hello"]').click();
  await settle();
  expect(dialog().textContent).toContain('Remove Hello?');
  expect(dialog().textContent).toContain('Its files are deleted from this computer. What it saved stays, keys included, for a reinstall.');
  await press('Remove');
  expect(mocks.api.del).toHaveBeenCalledWith('/api/plugins/hello');
  expect(document.body.textContent).toContain('No plugins installed.');
});

it('says a newer version is out until it is installed', async () => {
  updatesState.app = { plugins: [{ id: 'hello', current: '0.1.0', latest: '0.2.0', url: 'https://osintmethat.com/azimut/', download: true }] };
  await show([mocks.plugin('hello', { enabled: true, loaded: true })]);
  expect(rows()[0].textContent).toContain('0.2.0 is out.');
  expect(rows()[0].querySelector('a').href).toBe('https://osintmethat.com/azimut/');
  pluginsState.list = [mocks.plugin('hello', { version: '0.2.0', enabled: true, loaded: true })];
  await settle();
  expect(rows()[0].textContent).not.toContain('is out');
  expect(updatesState.app.plugins).toEqual([]);
});

it('updates a plugin of the project\'s in one press', async () => {
  updatesState.app = { plugins: [{ id: 'hello', current: '0.1.0', latest: '0.2.0', url: '', download: true }] };
  await show([mocks.plugin('hello', { enabled: true, loaded: true })]);
  mocks.api.post.mockResolvedValueOnce({
    api_versions: [1], installed: 'hello', plugins: [mocks.plugin('hello', { version: '0.2.0', enabled: true, restart: true })],
  });
  [...rows()[0].querySelectorAll('button')].find((button) => button.textContent.trim() === 'Update').click();
  await settle();
  expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/hello/download');
  expect(rows()[0].textContent).not.toContain('is out');
  expect(uiState.toasts.map((toast) => toast.message)).toContain('Restart Azimut to load Hello 0.2.0');
});

it('says why an update did not go through', async () => {
  updatesState.app = { plugins: [{ id: 'hello', current: '0.1.0', latest: '0.2.0', url: '', download: true }] };
  await show([mocks.plugin('hello', { enabled: true, loaded: true })]);
  mocks.api.post.mockRejectedValueOnce(new Error('osintmethat.com could not be reached'));
  [...rows()[0].querySelectorAll('button')].find((button) => button.textContent.trim() === 'Update').click();
  await settle();
  expect(uiState.toasts.map((toast) => toast.message)).toContain('Could not update Hello: osintmethat.com could not be reached');
  expect(rows()[0].textContent).toContain('0.2.0 is out.');
});

it('never sends the full Scout to the public one, and says where its new zip comes from', async () => {
  updatesState.app = { plugins: [{ id: 'scout', current: '0.16.0', latest: '0.17.0', url: 'https://osintmethat.com/azimut/#scout', download: false }] };
  await show([mocks.plugin('scout', { name: 'Scout', version: '0.16.0', enabled: true, loaded: true })]);
  expect(rows()[0].textContent).toContain(`0.17.0 is out. ${FULL_HOW}`);
  expect(rows()[0].querySelector('a')).toBeNull();
  expect([...rows()[0].querySelectorAll('button')].map((button) => button.textContent.trim())).not.toContain('Update');
});

it('shows Scout\'s bubble again, and says nothing of it once Scout runs', async () => {
  prefs.scoutBubble = false;
  await show();
  const box = () => document.querySelector('[aria-label="Show Scout\'s bubble"]');
  expect(box().checked).toBe(false);
  mocks.api.put.mockResolvedValueOnce({ scout_bubble: true });
  box().checked = true;
  box().dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
  expect(mocks.api.put).toHaveBeenCalledWith('/api/settings/prefs', { scout_bubble: true });
  expect(prefs.scoutBubble).toBe(true);
  pluginsState.list = [mocks.plugin('scout', { enabled: true, loaded: true })];
  await settle();
  expect(box()).toBeNull();
});
