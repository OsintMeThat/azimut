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

const {
  pluginsState, syncPlugins, pluginContext, PLUGIN_API_VERSION, PLUGIN_TIMEOUT_MS, USER_EVERY_MS, HOST_QUIET_MS,
} = await import('./host.svelte.js');
const { caseState, prefs, uiState } = await import('../state.svelte.js');
const { holdPluginMarks } = await import('./marks.js');
const { pointing, stopPointing } = await import('../showInApp.svelte.js');
const { joinOverlays } = await import('../overlayStack.js');
const { installBackButton, showTool } = await import('../backButton.js');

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
    expect(Object.keys(host).sort()).toEqual([
      'anchors', 'api', 'apiVersion', 'context', 'go', 'id', 'map', 'on', 'root', 'show', 'spotlight', 'toast',
    ]);
    expect(Object.keys(host.api).sort()).toEqual(['del', 'get', 'post', 'put']);
    expect(Object.keys(host.map).sort()).toEqual(['capture', 'mark', 'show', 'unmark']);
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
    // a write says which plugin sent it, so the app reads the case again (server.ProgramWrites)
    const signed = { headers: { 'X-Azimut-Plugin': 'hello' } };
    expect(mocks.api.get).toHaveBeenCalledWith('/api/plugins/hello/greet', undefined);
    expect(mocks.api.post).toHaveBeenCalledWith('/api/plugins/hello/ask', { text: 'where?' }, signed);
    expect(mocks.api.put).toHaveBeenCalledWith('/api/plugins/hello/secret', { value: 'k' }, signed);
    expect(mocks.api.del).toHaveBeenCalledWith('/api/plugins/hello/thing', signed);
    await host.api.post('/api/cases/c1/geolocating/leads', { lat: 1, lon: 2 }, { keepalive: true, headers: { 'X-Mine': '1' } });
    expect(mocks.api.post).toHaveBeenLastCalledWith('/api/cases/c1/geolocating/leads', { lat: 1, lon: 2 }, {
      keepalive: true, headers: { 'X-Mine': '1', 'X-Azimut-Plugin': 'hello' },
    });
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

/** A plugin mounted for the tests below, and its host. */
async function mountedHost(id = 'hello') {
  const plugin = fakePlugin();
  await syncPlugins({ listing: listing(listed(id)), importModule: async () => plugin.module });
  return plugin.seen.hosts[0];
}

describe('what a plugin can count on', () => {
  it('finds every function after the first set by asking for it, and an event by trying it', async () => {
    const host = await mountedHost();
    // what a plugin written for an older host checks before it calls
    for (const name of ['show', 'anchors', 'spotlight']) expect(typeof host[name]).toBe('function');
    for (const name of ['mark', 'unmark', 'capture']) expect(typeof host.map[name]).toBe('function');
    expect(() => host.on('user', () => {})).not.toThrow();
    expect(() => host.on('hover', () => {})).toThrow(/no event "hover", only tool, case, map, user/);
    // and it cannot add one of its own, or swap one
    expect(() => { host.show = () => {}; }).toThrow(TypeError);
    expect(() => { host.map.mark = () => {}; }).toThrow(TypeError);
  });

  it('moves nothing and marks nothing once it is switched off, whatever it still runs', async () => {
    const host = await mountedHost();
    await syncPlugins({ listing: listing() });
    const off = { shown: false, reason: 'the plugin is switched off' };
    await expect(host.show({ view: 'satellite', lat: 1, lon: 2 })).resolves.toEqual(off);
    await expect(host.spotlight({ anchor: 'sat.search', text: 'Here' })).resolves.toEqual(off);
    expect(host.map.mark({ id: 'late', kind: 'point', lat: 1, lon: 2 })).toBe(false);
    const view = { lat: 1, lon: 2, zoom: 16, bearing: 0, pitch: 60 };
    await expect(host.map.capture(view)).resolves.toEqual({ filed: false, reason: 'the plugin is switched off' });
    expect(uiState.tool).toBe('overview');
    // nor does its mark come back with the plugin
    const map = { set: vi.fn(), visible: vi.fn(), destroy: vi.fn() };
    const held = holdPluginMarks({}, { make: () => map });
    const again = await mountedHost();
    expect(map.set).not.toHaveBeenCalled();
    expect(again.map.mark({ id: 'now', kind: 'point', lat: 1, lon: 2 })).toBe(true);
    held.release();
  });
});

describe('show', () => {
  let uninstall;
  beforeEach(() => {
    caseState.current = { id: 'c1', name: 'Port watch' };
    // no tool is mounted here to take a handoff up
    uiState.openProof = null;
    history.replaceState({ azimut: 1, case: 'c1' }, '', '#overview');
    uninstall = installBackButton(['overview', 'media', 'inspect', 'satellite', 'landmarks', 'proof']);
  });
  afterEach(() => uninstall());

  it('opens a proof as the app does, and Back returns to where the analyst was', async () => {
    const host = await mountedHost();
    mocks.api.get.mockImplementation(async (path) => {
      if (path === '/api/cases/c1/proofs/harbour-crane') return { title: 'Harbour crane' };
      throw Object.assign(new Error('not found'), { status: 404 });
    });
    expect(await host.show({ view: 'proof', name: 'harbour-crane' })).toEqual({ shown: true });
    expect(uiState.openProof).toBe('harbour-crane');
    expect(uiState.tool).toBe('proof');
    // App.svelte writes the switch as an entry (lib/backButton.js)
    showTool(uiState.tool);
    expect(location.hash).toBe('#proof');
    const state = { azimut: 1, case: 'c1' };
    history.replaceState(state, '', '#overview');
    window.dispatchEvent(new PopStateEvent('popstate', { state }));
    expect(uiState.tool).toBe('overview');
  });

  it('moves nothing for a view it does not know or an item that is not there', async () => {
    const host = await mountedHost();
    mocks.api.get.mockRejectedValue(Object.assign(new Error('proof not found'), { status: 404 }));
    expect(await host.show({ view: 'timeline' })).toEqual({
      shown: false, reason: 'no view timeline; there are media, inspect, satellite, landmarks, sun, proof, geolocate, note, library, wall',
    });
    expect(await host.show({ view: 'proof', name: 'gone' })).toEqual({ shown: false, reason: 'no proof named gone in this case' });
    expect(await host.show(null)).toMatchObject({ shown: false });
    caseState.current = null;
    expect(await host.show({ view: 'proof', name: 'gone' })).toEqual({ shown: false, reason: 'no case is open' });
    expect(uiState.tool).toBe('overview');
    expect(uiState.openProof).toBeNull();
  });

  it('answers a failure the server gave, and never throws', async () => {
    const host = await mountedHost();
    mocks.api.get.mockRejectedValue(new Error('Azimut is not running'));
    await expect(host.show({ view: 'landmarks', search: 'Quay' })).resolves.toEqual({ shown: false, reason: 'Azimut is not running' });
  });
});

describe('a file opened for a plugin', () => {
  it('is closed by go and by a spotlight, which it would cover, and the analyst\'s own is not', async () => {
    const host = await mountedHost();
    const shown = vi.fn();
    const theirs = vi.fn();
    const leave = [joinOverlays({}, shown, { under: true })];
    host.go('media');
    expect(shown).toHaveBeenCalledTimes(1);
    void host.spotlight({ anchor: 'start.goto' });
    expect(shown).toHaveBeenCalledTimes(2);
    expect(host.go('nowhere')).toBe(false);
    expect(shown).toHaveBeenCalledTimes(2);
    // with a dialog of the analyst's over it, nothing is closed and nothing moves
    leave.push(joinOverlays({}, theirs));
    expect(host.go('media')).toBe(false);
    expect(shown).toHaveBeenCalledTimes(2);
    expect(theirs).not.toHaveBeenCalled();
    leave.forEach((out) => out());
    await host.spotlight(null);
  });
});

describe('a dialog the analyst has open', () => {
  it('holds the app where it is until it closes', async () => {
    const scout = fakePlugin();
    await syncPlugins({ listing: listing(listed('scout')), importModule: async () => scout.module });
    const [host] = scout.seen.hosts;
    const leave = joinOverlays({});
    expect(host.go('media')).toBe(false);
    const refused = { shown: false, reason: 'a dialog is open over the app' };
    expect(await host.show({ view: 'satellite', lat: 1, lon: 2 })).toEqual(refused);
    expect(await host.spotlight({ anchor: 'sat.search' })).toEqual(refused);
    expect(uiState.tool).toBe('overview');
    leave();
    expect(await host.show({ view: 'satellite', lat: 1, lon: 2 })).toEqual({ shown: true });
  });
});

describe('marks on the maps', () => {
  function fakeSurface() {
    const drawn = { sets: [], destroyed: false, visible: true };
    return {
      drawn,
      surface: {
        set: (shapes) => drawn.sets.push(shapes.map((shape) => shape.id)),
        visible: (on) => (drawn.visible = on),
        destroy: () => (drawn.destroyed = true),
      },
    };
  }
  const lastSet = (drawn) => drawn.sets.at(-1);

  it('draws on every map tab, redraws one opened later, and goes with the plugin', async () => {
    const satellite = fakeSurface();
    const held = holdPluginMarks({}, { make: () => satellite.surface });
    const host = await mountedHost();
    expect(host.map.mark({ id: 'quay', kind: 'point', lat: 12.6, lon: 43.3, label: 'Quay' })).toBe(true);
    expect(host.map.mark({ id: 2, kind: 'box', bbox: [12.5, 43.2, 12.7, 43.4] })).toBe(true);
    expect(lastSet(satellite.drawn)).toEqual(['hello:quay', 'hello:2']);
    // a map tab mounted now, Compare say, draws them at once
    const compare = fakeSurface();
    const later = holdPluginMarks({}, { make: () => compare.surface });
    expect(lastSet(compare.drawn)).toEqual(['hello:quay', 'hello:2']);
    // the same id moves the mark, unmark(id) takes one off
    host.map.mark({ id: 'quay', kind: 'ring', lat: 12.61, lon: 43.31 });
    expect(host.map.unmark(2)).toBe(true);
    expect(host.map.unmark('nowhere')).toBe(false);
    expect(lastSet(compare.drawn)).toEqual(['hello:quay']);
    // switched off: its marks leave every map
    await syncPlugins({ listing: listing() });
    expect(lastSet(satellite.drawn)).toEqual([]);
    expect(lastSet(compare.drawn)).toEqual([]);
    held.release();
    later.release();
    expect(satellite.drawn.destroyed && compare.drawn.destroyed).toBe(true);
  });

  it('takes all of its own with unmark(), and leaves another plugin\'s', async () => {
    const map = fakeSurface();
    const held = holdPluginMarks({}, { make: () => map.surface });
    const one = fakePlugin();
    const two = fakePlugin();
    await syncPlugins({
      listing: listing(listed('one'), listed('two')),
      importModule: async (url) => (url.includes('/one/') ? one.module : two.module),
    });
    const [first] = one.seen.hosts;
    const [second] = two.seen.hosts;
    first.map.mark({ id: 'a', kind: 'point', lat: 1, lon: 2 });
    first.map.mark({ id: 'b', kind: 'point', lat: 1, lon: 3 });
    second.map.mark({ id: 'a', kind: 'ring', lat: 1, lon: 4 });
    expect(first.map.unmark()).toBe(true);
    expect(lastSet(map.drawn)).toEqual(['two:a']);
    expect(first.map.unmark()).toBe(false);
    held.release();
  });

  it('goes when another case opens, and stays when the case is renamed', async () => {
    caseState.current = { id: 'a', name: 'Quay' };
    const scout = fakePlugin();
    await syncPlugins({ listing: listing(listed('scout')), importModule: async () => scout.module });
    const [host] = scout.seen.hosts;
    host.map.mark({ id: 'p', kind: 'point', lat: 1, lon: 2 });
    caseState.current = { id: 'a', name: 'The quay' };
    flushSync();
    expect(host.map.unmark('p')).toBe(true);
    host.map.mark({ id: 'p', kind: 'point', lat: 1, lon: 2 });
    caseState.current = { id: 'b', name: 'Bridge' };
    flushSync();
    expect(host.map.unmark('p')).toBe(false);
  });

  it('refuses a mark that is none', async () => {
    const host = await mountedHost();
    for (const wrong of [
      null, { kind: 'point', lat: 1, lon: 2 }, { id: 'x', kind: 'arrow', lat: 1, lon: 2 },
      { id: 'x', kind: 'point', lat: 95, lon: 2 }, { id: 'x', kind: 'box', bbox: [3, 2, 1, 4] },
      { id: 'x', kind: 'box', bbox: [1, 2, 3] },
    ]) expect(host.map.mark(wrong)).toBe(false);
  });
});

describe('spotlight', () => {
  afterEach(() => {
    stopPointing();
    vi.useRealTimers();
  });

  /** A control as the guide anchors it, drawn on screen. */
  function control(anchor) {
    const element = document.createElement('button');
    element.dataset.guide = anchor;
    element.getBoundingClientRect = () => ({ left: 20, top: 20, right: 80, bottom: 44, width: 60, height: 24, x: 20, y: 20 });
    document.body.append(element);
    return element;
  }

  it('lists the controls the guide names, by tool', async () => {
    const host = await mountedHost();
    const anchors = host.anchors();
    expect(anchors).toContainEqual({ anchor: 'sat.search', tool: 'satellite', label: expect.any(String) });
    expect(anchors).toContainEqual({ anchor: 'start.goto', tool: null, label: expect.any(String) });
    // one anchor on two tools is listed on each
    expect(anchors.filter((row) => row.anchor === 'map.layers').map((row) => row.tool)).toEqual(['compare', 'detect']);
    // the plugin's copy is its own
    anchors[0].anchor = 'changed';
    expect(host.anchors()[0].anchor).not.toBe('changed');
  });

  it('opens the anchor\'s tool, rings the control with the plugin\'s words, and puts it out', async () => {
    const host = await mountedHost();
    const lit = control('sat.search');
    const answer = await host.spotlight({ anchor: 'sat.search', text: 'Type the town here' });
    expect(answer).toEqual({ shown: true });
    expect(uiState.tool).toBe('satellite');
    expect(pointing.at).toEqual({ element: lit, label: 'Type the town here' });
    expect(await host.spotlight(null)).toEqual({ shown: false });
    expect(pointing.at).toBeNull();
  });

  it('says why when the control is not on screen', async () => {
    vi.useFakeTimers();
    const host = await mountedHost();
    const asked = host.spotlight({ anchor: 'compare.notes', text: 'Notes' });
    await vi.advanceTimersByTimeAsync(3500);
    expect(await asked).toEqual({ shown: false, reason: 'compare.notes is not on screen: a panel or a tab it is in may be closed' });
    expect(await host.spotlight({ text: 'nothing' })).toEqual({ shown: false, reason: 'an anchor, as host.anchors() lists them' });
  });
});

describe('the analyst\'s hand', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  const press = (target = document.body) => target.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, composed: true }));

  it('is told on a press, a key, a wheel or a scroll outside the plugin, once a second at most', async () => {
    const host = await mountedHost();
    const heard = [];
    host.on('user', (context) => heard.push(context.input));
    const outside = document.createElement('div');
    document.body.append(outside);
    press(outside);
    press(outside);
    outside.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }));
    expect(heard).toEqual(['press']);
    vi.advanceTimersByTime(USER_EVERY_MS);
    outside.dispatchEvent(new KeyboardEvent('keydown', { key: 'a', bubbles: true }));
    vi.advanceTimersByTime(USER_EVERY_MS);
    outside.dispatchEvent(new WheelEvent('wheel', { bubbles: true }));
    vi.advanceTimersByTime(USER_EVERY_MS + HOST_QUIET_MS);
    outside.dispatchEvent(new Event('scroll'));
    expect(heard).toEqual(['press', 'type', 'wheel', 'scroll']);
  });

  it('is not told what happens in the plugin\'s own root', async () => {
    const host = await mountedHost();
    const heard = vi.fn();
    host.on('user', heard);
    const shadow = host.root.attachShadow({ mode: 'open' });
    shadow.innerHTML = '<input class="ask">';
    press(host.root);
    shadow.querySelector('.ask').dispatchEvent(new KeyboardEvent('keydown', { key: 'w', bubbles: true, composed: true }));
    expect(heard).not.toHaveBeenCalled();
  });

  it('is not told the moves the host makes, nor the scroll they bring', async () => {
    const host = await mountedHost();
    const heard = vi.fn();
    host.on('user', heard);
    host.go('media');
    host.map.show({ lat: 1, lon: 2 });
    document.body.dispatchEvent(new Event('scroll'));
    expect(heard).not.toHaveBeenCalled();
    // and the context it hears is the app's, with what the hand did
    press();
    expect(heard).toHaveBeenCalledWith(expect.objectContaining({ tool: 'media', input: 'press' }));
  });

  it('stops being told once its plugin is gone', async () => {
    const host = await mountedHost();
    const heard = vi.fn();
    host.on('user', heard);
    await syncPlugins({ listing: listing() });
    press();
    expect(heard).not.toHaveBeenCalled();
  });
});
