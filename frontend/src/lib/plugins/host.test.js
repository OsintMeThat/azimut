// @vitest-environment happy-dom
/**
 * The plugin host in the tab: a loaded plugin's UI module mounted over the tools with
 * the v1 host, its events, its moves through the app, and a plugin that fails kept
 * from taking anything with it.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync } from 'svelte';

const mocks = vi.hoisted(() => ({
  api: {
    get: vi.fn(async () => ({ api_versions: [1], plugins: [] })),
    post: vi.fn(async () => ({ ok: true })),
    put: vi.fn(async () => ({ ok: true })),
    del: vi.fn(async () => null),
    patch: vi.fn(),
  },
}));
vi.mock('../api.js', () => ({ api: mocks.api }));

const { pluginsState, syncPlugins, pluginContext, PLUGIN_API_VERSION, PLUGIN_TIMEOUT_MS } = await import('./host.svelte.js');
const { caseState, prefs, uiState } = await import('../state.svelte.js');

/** A plugin as `GET /api/plugins` lists it. */
const listed = (id, extra = {}) => ({
  id, name: id[0].toUpperCase() + id.slice(1), version: '0.1.0', api: 1, description: '', source: 'folder',
  enabled: true, loaded: true, error: null, restart: false, ui: `/plugins/${id}/0.1.0/ui/${id}.js`, ...extra,
});
const listing = (...plugins) => ({ api_versions: [1], plugins });

/** A UI module like the test plugin's (tests/fixtures/plugins/hello/ui/hello.js). */
function fakePlugin() {
  const seen = { hosts: [], unmounted: [] };
  return {
    seen,
    module: {
      mount: vi.fn((host) => {
        seen.hosts.push(host);
        const line = document.createElement('p');
        line.className = 'hello-plugin';
        line.textContent = `Hello from ${host.context().tool}`;
        host.root.append(line);
      }),
      unmount: vi.fn((host) => seen.unmounted.push(host)),
    },
  };
}

const layer = () => document.querySelector('.azimut-plugin-layer');

beforeEach(() => {
  uiState.tool = 'overview';
  uiState.mapView = null;
  uiState.gotoCoords = null;
  uiState.toasts.splice(0);
  caseState.current = null;
  prefs.mapSync = true;
});

afterEach(async () => {
  // what every test leaves mounted goes, as a plugin switched off does
  await syncPlugins({ listing: listing() });
  vi.clearAllMocks();
  document.body.innerHTML = '';
});

describe('mounting', () => {
  it('shows nothing while no plugin is loaded', async () => {
    await syncPlugins();
    expect(mocks.api.get).toHaveBeenCalledWith('/api/plugins');
    expect(layer()).toBeNull();
    expect(pluginsState.list).toEqual([]);
  });

  it('imports each loaded plugin with a UI and mounts it in its own root over the tools', async () => {
    const hello = fakePlugin();
    const importModule = vi.fn(async () => hello.module);
    await syncPlugins({
      listing: listing(listed('hello'), listed('quiet', { ui: null }), listed('off', { loaded: false })),
      importModule,
    });
    expect(importModule).toHaveBeenCalledTimes(1);
    expect(importModule).toHaveBeenCalledWith('/plugins/hello/0.1.0/ui/hello.js');
    const [host] = hello.seen.hosts;
    expect(layer()).not.toBeNull();
    expect(host.root.parentElement).toBe(layer());
    expect(host.root.dataset.plugin).toBe('hello');
    expect(layer().textContent).toBe('Hello from overview');
    expect(pluginsState.list.map((plugin) => plugin.id)).toEqual(['hello', 'quiet', 'off']);
  });

  it('hands over a frozen host speaking API 1', async () => {
    const hello = fakePlugin();
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => hello.module });
    const [host] = hello.seen.hosts;
    expect(host.id).toBe('hello');
    expect(host.apiVersion).toBe(PLUGIN_API_VERSION);
    expect(PLUGIN_API_VERSION).toBe(1);
    expect(Object.isFrozen(host)).toBe(true);
    expect(Object.isFrozen(host.api)).toBe(true);
    expect(Object.isFrozen(host.map)).toBe(true);
    expect(Object.keys(host).sort()).toEqual(['api', 'apiVersion', 'context', 'go', 'id', 'map', 'on', 'root', 'toast']);
    expect(Object.keys(host.api).sort()).toEqual(['del', 'get', 'post', 'put']);
  });

  it('mounts a plugin once, however many reads overlap', async () => {
    const hello = fakePlugin();
    const importModule = vi.fn(async () => hello.module);
    const both = listing(listed('hello'));
    await Promise.all([syncPlugins({ listing: both, importModule }), syncPlugins({ listing: both, importModule })]);
    expect(hello.module.mount).toHaveBeenCalledTimes(1);
    expect(document.querySelectorAll('.azimut-plugin-root')).toHaveLength(1);
  });

  it('keeps the list it had when the server cannot be read', async () => {
    await syncPlugins({ listing: listing(listed('hello', { loaded: false })) });
    mocks.api.get.mockRejectedValueOnce(new Error('the workspace folder is not available'));
    await syncPlugins();
    expect(pluginsState.list.map((plugin) => plugin.id)).toEqual(['hello']);
  });
});

describe('what a plugin reads and does', () => {
  async function mounted() {
    const hello = fakePlugin();
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => hello.module });
    return hello.seen.hosts[0];
  }

  it('reads the case, the tool, its workspace and the shared camera as plain values', async () => {
    const host = await mounted();
    expect(host.context()).toEqual({ caseId: null, caseName: null, workspace: 'home', tool: 'overview', mapView: null });
    caseState.current = { id: 'c1', name: 'Port watch' };
    uiState.tool = 'satellite';
    uiState.mapView = { lat: 12.6, lon: 43.3, zoom: 14, bearing: 30, by: 'satellite' };
    expect(host.context()).toEqual({
      caseId: 'c1', caseName: 'Port watch', workspace: 'map', tool: 'satellite',
      mapView: { lat: 12.6, lon: 43.3, zoom: 14, bearing: 30 },
    });
    uiState.tool = 'settings';
    expect(pluginContext().workspace).toBeNull();
  });

  it('hears a tool, a case and a camera change, and never the state it found', async () => {
    const host = await mounted();
    const heard = { tool: [], case: [], map: [] };
    for (const event of ['tool', 'case', 'map']) host.on(event, (context) => heard[event].push(context));
    flushSync();
    expect(heard).toEqual({ tool: [], case: [], map: [] });
    uiState.tool = 'notebook';
    flushSync();
    caseState.current = { id: 'c2', name: 'Strait' };
    flushSync();
    uiState.mapView = { lat: 1, lon: 2, zoom: 9, bearing: 0, by: 'compare' };
    flushSync();
    expect(heard.tool.map((context) => context.tool)).toEqual(['notebook']);
    expect(heard.case.map((context) => context.caseName)).toEqual(['Strait']);
    expect(heard.map.map((context) => context.mapView)).toEqual([{ lat: 1, lon: 2, zoom: 9, bearing: 0 }]);
  });

  it('stops hearing once it says so, and a listener that throws stops no other', async () => {
    const host = await mounted();
    const calls = [];
    const off = host.on('tool', () => calls.push('first'));
    host.on('tool', () => { throw new Error('broken listener'); });
    host.on('tool', () => calls.push('last'));
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    uiState.tool = 'media';
    flushSync();
    off();
    uiState.tool = 'files';
    flushSync();
    expect(calls).toEqual(['first', 'last', 'last']);
    quiet.mockRestore();
    expect(() => host.on('save', () => {})).toThrow(/no event "save"/);
  });

  it('opens a tool as the app does, and refuses one that does not exist', async () => {
    const host = await mounted();
    expect(host.go('notebook')).toBe(true);
    expect(uiState.tool).toBe('notebook');
    expect(host.go('settings')).toBe(true);
    expect(host.go('assistant')).toBe(false);
    expect(host.go('toString')).toBe(false);
    expect(uiState.tool).toBe('settings');
  });

  it('moves the map tabs\' shared camera to a place', async () => {
    const host = await mounted();
    expect(host.map.show({ lat: 12.58, lon: 43.33, zoom: 15 })).toBe(true);
    expect(uiState.mapView).toEqual({ lat: 12.58, lon: 43.33, zoom: 15, bearing: 0, by: 'plugin' });
    // the zoom the camera had, when none is given
    host.map.show({ lat: 10, lon: 20 });
    expect(uiState.mapView.zoom).toBe(15);
    expect(uiState.gotoCoords).toBeNull();
    for (const wrong of [{ lat: 91, lon: 0 }, { lat: 0, lon: 'east' }, {}, undefined]) expect(host.map.show(wrong)).toBe(false);
  });

  it('still sends Satellite there with the map tabs each on their own', async () => {
    const host = await mounted();
    prefs.mapSync = false;
    host.map.show({ lat: 1, lon: 2, zoom: 40 });
    expect(uiState.gotoCoords).toEqual({ lat: 1, lon: 2, zoom: 22 });
  });

  it('calls the app\'s routes and its own through the app\'s fetch wrapper', async () => {
    const host = await mounted();
    await host.api.get('/api/plugins/hello/greet');
    await host.api.post('/api/plugins/hello/ask', { text: 'where?' });
    await host.api.put('/api/plugins/hello/secret', { value: 'k' });
    await host.api.del('/api/plugins/hello/thing');
    expect(mocks.api.get).toHaveBeenCalledWith('/api/plugins/hello/greet', undefined);
    expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/hello/ask', { text: 'where?' }, undefined);
    expect(mocks.api.put).toHaveBeenCalledWith('/api/plugins/hello/secret', { value: 'k' }, undefined);
    expect(mocks.api.del).toHaveBeenCalledWith('/api/plugins/hello/thing');
  });

  it('says a toast, of a kind the app has', async () => {
    const host = await mounted();
    host.toast('Ready');
    host.toast('Key missing', 'warn');
    host.toast('Odd', 'purple');
    expect(uiState.toasts.map(({ message, kind }) => [message, kind])).toEqual([
      ['Ready', 'info'], ['Key missing', 'warn'], ['Odd', 'info'],
    ]);
  });
});

describe('switched off, and failing', () => {
  it('unmounts a plugin switched off, its corner and its listeners gone with it', async () => {
    const hello = fakePlugin();
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => hello.module });
    const [host] = hello.seen.hosts;
    const heard = vi.fn();
    host.on('tool', heard);
    await syncPlugins({ listing: listing(listed('hello', { enabled: false, loaded: false, ui: null })) });
    expect(hello.module.unmount).toHaveBeenCalledWith(host);
    expect(layer()).toBeNull();
    uiState.tool = 'media';
    flushSync();
    expect(heard).not.toHaveBeenCalled();
  });

  it('mounts a replaced plugin afresh from its new address', async () => {
    const first = fakePlugin();
    const second = fakePlugin();
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => first.module });
    const importModule = vi.fn(async () => second.module);
    await syncPlugins({ listing: listing(listed('hello', { version: '0.2.0', ui: '/plugins/hello/0.2.0/ui/hello.js' })), importModule });
    expect(first.module.unmount).toHaveBeenCalledTimes(1);
    expect(importModule).toHaveBeenCalledWith('/plugins/hello/0.2.0/ui/hello.js');
    expect(document.querySelectorAll('.azimut-plugin-root')).toHaveLength(1);
  });

  it('reports a mount that throws, and keeps the others running', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    const hello = fakePlugin();
    const broken = { mount: vi.fn(() => { throw new Error('no key set'); }) };
    const importModule = vi.fn(async (url) => (url.includes('/broken/') ? broken : hello.module));
    await syncPlugins({ listing: listing(listed('broken'), listed('hello')), importModule });
    expect(pluginsState.failed).toEqual({ broken: 'no key set' });
    expect(uiState.toasts.map(({ message, kind }) => [message, kind])).toEqual([['Broken did not start: no key set', 'danger']]);
    expect([...document.querySelectorAll('.azimut-plugin-root')].map((root) => root.dataset.plugin)).toEqual(['hello']);
    // not tried again on every read, until it is switched off and on
    await syncPlugins({ listing: listing(listed('broken'), listed('hello')), importModule });
    expect(broken.mount).toHaveBeenCalledTimes(1);
    await syncPlugins({ listing: listing(listed('broken', { loaded: false, ui: null }), listed('hello')), importModule });
    expect(pluginsState.failed).toEqual({});
    await syncPlugins({ listing: listing(listed('broken'), listed('hello')), importModule });
    expect(broken.mount).toHaveBeenCalledTimes(2);
    quiet.mockRestore();
  });

  it('reports a module that cannot be imported or exports no mount', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    const importModule = vi.fn(async (url) => {
      if (url.includes('/gone/')) throw new TypeError('Failed to fetch dynamically imported module');
      return { start() {} };
    });
    await syncPlugins({ listing: listing(listed('gone'), listed('odd')), importModule });
    expect(pluginsState.failed).toEqual({
      gone: 'Failed to fetch dynamically imported module',
      odd: 'its UI exports no mount(host)',
    });
    expect(layer()).toBeNull();
    quiet.mockRestore();
  });

  it('still takes a plugin down whose unmount throws', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    const hello = fakePlugin();
    hello.module.unmount.mockImplementation(() => { throw new Error('stuck'); });
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => hello.module });
    await syncPlugins({ listing: listing() });
    expect(layer()).toBeNull();
    quiet.mockRestore();
  });
});

describe('a plugin that never settles', () => {
  const never = () => new Promise(() => {});

  it('counts a mount that never settles as a failed start, and mounts the next one', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    const hello = fakePlugin();
    const stuck = { mount: vi.fn(never), unmount: vi.fn() };
    const importModule = async (url) => (url.includes('/stuck/') ? stuck : hello.module);
    await syncPlugins({ listing: listing(listed('stuck'), listed('hello')), importModule, timeout: 30 });
    expect(pluginsState.failed).toEqual({ stuck: 'its UI took longer than 0.03 s to start' });
    expect(uiState.toasts.map((toast) => toast.message)).toEqual(['Stuck did not start: its UI took longer than 0.03 s to start']);
    expect([...document.querySelectorAll('.azimut-plugin-root')].map((root) => root.dataset.plugin)).toEqual(['hello']);
    // told to give up, without being waited on
    expect(stuck.unmount).toHaveBeenCalledTimes(1);
    quiet.mockRestore();
  });

  it('counts an import that never settles the same way', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    await syncPlugins({ listing: listing(listed('slow')), importModule: never, timeout: 30 });
    expect(pluginsState.failed).toEqual({ slow: 'its UI took longer than 0.03 s to load' });
    expect(layer()).toBeNull();
    quiet.mockRestore();
  });

  it('takes a plugin down whose unmount never settles, and the queue goes on', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    const hello = fakePlugin();
    hello.module.unmount.mockImplementation(never);
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => hello.module, timeout: 30 });
    await syncPlugins({ listing: listing(), timeout: 30 });
    expect(layer()).toBeNull();
    const next = fakePlugin();
    await syncPlugins({ listing: listing(listed('next')), importModule: async () => next.module, timeout: 30 });
    expect(next.module.mount).toHaveBeenCalledTimes(1);
    quiet.mockRestore();
  });

  it('waits ten seconds before it gives up, by default', () => {
    expect(PLUGIN_TIMEOUT_MS).toBe(10_000);
  });
});

describe('full screen', () => {
  it('follows a tool into full screen and back out, so the plugin stays in reach', async () => {
    const hello = fakePlugin();
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => hello.module });
    const tool = document.createElement('div');
    document.body.append(tool);
    let holder = null;
    Object.defineProperty(document, 'fullscreenElement', { configurable: true, get: () => holder });
    try {
      holder = tool;
      document.dispatchEvent(new Event('fullscreenchange'));
      expect(layer().parentElement).toBe(tool);
      holder = null;
      document.dispatchEvent(new Event('fullscreenchange'));
      expect(layer().parentElement).toBe(document.body);
    } finally {
      delete document.fullscreenElement;
    }
  });
});

describe('keys typed into a plugin field', () => {
  it('stay with the plugin: the app\'s shortcuts on the window never hear them', async () => {
    const module = {
      mount(host) {
        const shadow = host.root.attachShadow({ mode: 'open' });
        shadow.innerHTML = '<input class="ask"><button class="send">Send</button>';
      },
    };
    await syncPlugins({ listing: listing(listed('hello')), importModule: async () => module });
    const shadow = document.querySelector('.azimut-plugin-root').shadowRoot;
    const heard = [];
    const shortcut = (event) => heard.push(event.key);
    window.addEventListener('keydown', shortcut);
    window.addEventListener('paste', shortcut);
    try {
      const input = shadow.querySelector('.ask');
      input.dispatchEvent(new KeyboardEvent('keydown', { key: 'n', altKey: true, bubbles: true, composed: true }));
      input.dispatchEvent(new Event('paste', { bubbles: true, composed: true }));
      // a key on one of its buttons is no typing: the app's keys still hear it
      shadow.querySelector('.send').dispatchEvent(new KeyboardEvent('keydown', { key: 'k', ctrlKey: true, bubbles: true, composed: true }));
    } finally {
      window.removeEventListener('keydown', shortcut);
      window.removeEventListener('paste', shortcut);
    }
    expect(heard).toEqual(['k']);
  });
});
