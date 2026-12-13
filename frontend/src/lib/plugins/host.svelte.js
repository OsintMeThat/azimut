/**
 * Plugins in the tab: each loaded plugin's UI, imported and mounted over the tools.
 *
 * The server says which plugins are loaded (`GET /api/plugins`, src/azimut/plugins.py).
 * For each one with a `ui`, this imports the module from `/plugins/<id>/<version>/…` and
 * calls its `mount(host)`; when the plugin is switched off or removed, its `unmount(host)`,
 * and its corner of the page goes. A new version comes from a new address, so the browser
 * never runs it beside modules it kept of the last. Nothing shows while no plugin is
 * loaded: the layer is made for the first one and leaves with the last, and it follows
 * a tool into full screen and back out.
 *
 * The contract, plugin API 1. A plugin's UI is a prebuilt ES module exporting
 *
 *   mount(host)     called once it is imported; may return a promise
 *   unmount(host)   optional, called when it is switched off or removed
 *
 * and `host` is frozen:
 *
 *   host.id           the plugin's id
 *   host.apiVersion   1
 *   host.root         an element of its own, in a layer above every tool and under the
 *                     dialogs, on screen in full screen too. The layer lets the pointer
 *                     through; what the plugin puts in its root takes it. A plugin that
 *                     attaches a shadow root to it keeps its styles to itself.
 *   host.api          { get, post, put, del }: the app's own fetch wrapper (lib/api.js),
 *                     for the app's routes and its own at `/api/plugins/<id>/…`. Each
 *                     answers the parsed JSON and throws an Error with the server's reason.
 *   host.context()    { caseId, caseName, workspace, tool, mapView }: the open case or
 *                     nulls, the rail's workspace ('collect', 'map', …, null in Settings),
 *                     the tool on screen, and the map tabs' shared camera
 *                     { lat, lon, zoom, bearing } or null while no map has looked anywhere.
 *   host.on(event, fn) 'tool' | 'case' | 'map': fn(context) on each change, never on the
 *                     state it found. Answers the function that stops listening.
 *   host.go(tool)     opens a tool by its id ('satellite', 'notebook', 'settings', …), as
 *                     the app's own navigation does, so Back returns. False for an unknown id.
 *   host.map.show({ lat, lon, zoom, bearing })
 *                     moves the map tabs' shared camera there; a map tab on screen follows
 *                     at once and the others when they show. Zoom defaults to the camera's
 *                     own, bearing to north. False for a point that is none.
 *   host.toast(text, kind)  a toast, kind 'info' (the default), 'ok', 'warn' or 'danger'.
 *
 * A key or a paste typed into a field of the plugin's (a shadow root's included) stays
 * with it: the app's own shortcuts never take a letter typed there.
 *
 * A mount that throws, or that has not settled within `PLUGIN_TIMEOUT_MS` (its import
 * included), is caught: the plugin's corner goes, a toast and Settings › Plugins say why,
 * and the rest of the app carries on. So does a listener that throws, and an `unmount`
 * that throws or never settles.
 */
import { untrack } from 'svelte';
import { api } from '../api.js';
import { caseState, prefs, toast, uiState } from '../state.svelte.js';
import { TOOL_LABELS, workspaceOf } from '../workspaces.js';
import { portal } from '../fullscreen.js';
import { keyTarget, takesTyping } from '../keyTarget.js';

export const PLUGIN_API_VERSION = 1;
/** How long a plugin's UI may take to import and mount, or to unmount, before it is
 *  taken for failed: one that never settles must not hold the others back. */
export const PLUGIN_TIMEOUT_MS = 10_000;
export const PLUGIN_EVENTS = Object.freeze(['tool', 'case', 'map']);
const TOAST_KINDS = new Set(['info', 'ok', 'warn', 'danger']);

/**
 * What Settings › Plugins shows: the server's list as last read, and why a plugin's UI
 * did not start, by id.
 */
export const pluginsState = $state({ list: [], failed: {} });

/** id → { id, url, module, root, host, listeners } for each plugin mounted in this tab. */
const mounted = new Map();
/** id → the UI address that did not start, tried again only once another is served. */
const refused = new Map();
let layer = null;
/** Keeps the layer in the element holding the screen, or in the page (lib/fullscreen.js). */
let layerPortal = null;
let stopWatching = null;
let queue = Promise.resolve();

const HOST_API = Object.freeze({
  get: (path, opts) => api.get(path, opts),
  post: (path, body, opts) => api.post(path, body, opts),
  put: (path, body, opts) => api.put(path, body, opts),
  del: (path) => api.del(path),
});

const finite = (value) => typeof value === 'number' && Number.isFinite(value);

/** What a plugin reads of the app, as plain values. */
export function pluginContext() {
  const tool = uiState.tool;
  const view = uiState.mapView;
  const seen = view && finite(view.lat) && finite(view.lon) && finite(view.zoom);
  return {
    caseId: caseState.current?.id ?? null,
    caseName: caseState.current?.name ?? null,
    workspace: workspaceOf(tool)?.id ?? null,
    tool,
    mapView: seen ? { lat: view.lat, lon: view.lon, zoom: view.zoom, bearing: finite(view.bearing) ? view.bearing : 0 } : null,
  };
}

function go(tool) {
  if (typeof tool !== 'string' || !Object.hasOwn(TOOL_LABELS, tool)) return false;
  uiState.tool = tool;
  return true;
}

function showOnMap({ lat, lon, zoom, bearing } = {}) {
  if (!finite(lat) || !finite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return false;
  const shared = uiState.mapView?.zoom;
  const level = finite(zoom) ? Math.min(22, Math.max(1, zoom)) : finite(shared) ? shared : 15;
  uiState.mapView = { lat, lon, zoom: level, bearing: finite(bearing) ? bearing : 0, by: 'plugin' };
  // With each map tab on its own camera (Settings › General), Satellite still goes there.
  if (!prefs.mapSync) uiState.gotoCoords = { lat, lon, zoom: level };
  return true;
}

function say(text, kind = 'info') {
  toast(String(text), TOAST_KINDS.has(kind) ? kind : 'info');
}

function listen(entry, event, fn) {
  if (!PLUGIN_EVENTS.includes(event)) throw new TypeError(`host.on: no event "${event}", only ${PLUGIN_EVENTS.join(', ')}`);
  if (typeof fn !== 'function') throw new TypeError('host.on: a function to call');
  entry.listeners[event].add(fn);
  return () => entry.listeners[event].delete(fn);
}

function emit(event) {
  const context = pluginContext();
  for (const entry of mounted.values()) {
    for (const fn of [...entry.listeners[event]]) {
      try {
        fn(context);
      } catch (error) {
        console.error(`Plugin ${entry.id}: its ${event} listener failed`, error);
      }
    }
  }
}

/** One watcher for every plugin, while at least one is mounted. */
function watch() {
  if (stopWatching) return;
  stopWatching = $effect.root(() => {
    const caseKey = () => `${caseState.current?.id ?? ''}\u0000${caseState.current?.name ?? ''}`;
    const mapKey = () => {
      const view = uiState.mapView;
      return view ? `${view.lat},${view.lon},${view.zoom},${view.bearing ?? 0}` : '';
    };
    const watched = [
      ['tool', () => uiState.tool],
      ['case', caseKey],
      ['map', mapKey],
    ];
    for (const [event, read] of watched) {
      let last = read();
      $effect(() => {
        const now = read();
        if (now === last) return;
        last = now;
        untrack(() => emit(event));
      });
    }
  });
}

function ensureLayer() {
  if (layer?.isConnected) return layer;
  layerPortal?.destroy();
  layer = document.createElement('div');
  layer.className = 'azimut-plugin-layer';
  // the Fullscreen API paints only the element holding the screen: the layer goes in
  // with a tool that takes it, and comes back out with it
  layerPortal = portal(layer);
  return layer;
}

/** What a field of a plugin's keeps to itself (`keepToField`). */
const FIELD_EVENTS = ['keydown', 'keyup', 'keypress', 'paste'];

/**
 * A key or a paste typed into a plugin's own field stops at its root, so the app's
 * shortcuts, heard on the window and the document as events bubble, never take it. The
 * listeners the app holds on the way down read the field through `keyTarget`.
 */
function keepToField(event) {
  if (takesTyping(keyTarget(event))) event.stopPropagation();
}

/** `work` settled within `ms`, or rejected saying what took too long. */
function within(work, ms, what) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`its UI took longer than ${ms / 1000} s to ${what}`)), ms);
  });
  return Promise.race([Promise.resolve().then(work), late]).finally(() => clearTimeout(timer));
}

function makeHost(entry) {
  return Object.freeze({
    id: entry.id,
    apiVersion: PLUGIN_API_VERSION,
    root: entry.root,
    api: HOST_API,
    context: pluginContext,
    on: (event, fn) => listen(entry, event, fn),
    go,
    map: Object.freeze({ show: showOnMap }),
    toast: say,
  });
}

const importByUrl = (url) => import(/* @vite-ignore */ url);

async function mountPlugin(plugin, importModule, timeout) {
  const entry = { id: plugin.id, url: plugin.ui, module: null, root: null, host: null, listeners: { tool: new Set(), case: new Set(), map: new Set() } };
  try {
    const module = await within(() => importModule(plugin.ui), timeout, 'load');
    if (typeof module?.mount !== 'function') throw new Error('its UI exports no mount(host)');
    entry.module = module;
    entry.root = document.createElement('div');
    entry.root.className = 'azimut-plugin-root';
    entry.root.dataset.plugin = plugin.id;
    for (const type of FIELD_EVENTS) entry.root.addEventListener(type, keepToField);
    ensureLayer().append(entry.root);
    entry.host = makeHost(entry);
    mounted.set(plugin.id, entry);
    watch();
    await within(() => module.mount(entry.host), timeout, 'start');
    refused.delete(plugin.id);
    delete pluginsState.failed[plugin.id];
  } catch (error) {
    mounted.delete(plugin.id);
    refused.set(plugin.id, plugin.ui);
    for (const listeners of Object.values(entry.listeners)) listeners.clear();
    entry.root?.remove();
    // a mount still under way is told to give up, without waiting on it
    if (entry.host) within(() => entry.module.unmount?.(entry.host), timeout, 'stop').catch(() => {});
    settleLayer();
    const reason = error?.message || String(error);
    pluginsState.failed[plugin.id] = reason;
    console.error(`Plugin ${plugin.id} did not start`, error);
    toast(`${plugin.name} did not start: ${reason}`, 'danger');
  }
}

async function unmountPlugin(id, timeout) {
  const entry = mounted.get(id);
  if (!entry) return;
  mounted.delete(id);
  try {
    await within(() => entry.module.unmount?.(entry.host), timeout, 'stop');
  } catch (error) {
    console.error(`Plugin ${id} did not stop cleanly`, error);
  }
  for (const listeners of Object.values(entry.listeners)) listeners.clear();
  entry.root.remove();
  settleLayer();
}

/** The layer and the watcher leave with the last plugin. */
function settleLayer() {
  if (mounted.size) return;
  layerPortal?.destroy();
  layerPortal = null;
  layer?.remove();
  layer = null;
  stopWatching?.();
  stopWatching = null;
}

async function sync({ listing, importModule = importByUrl, timeout = PLUGIN_TIMEOUT_MS } = {}) {
  let answer = listing;
  if (!answer) {
    try {
      answer = await api.get('/api/plugins');
    } catch {
      // a workspace that cannot be opened, or an Azimut from before plugins: none
      return;
    }
  }
  pluginsState.list = answer.plugins ?? [];
  const wanted = new Map(pluginsState.list.filter((plugin) => plugin.loaded && plugin.ui).map((plugin) => [plugin.id, plugin]));
  // a plugin switched off, removed or replaced gets another try when it is back
  for (const [id, url] of [...refused]) {
    if (wanted.get(id)?.ui === url) continue;
    refused.delete(id);
    delete pluginsState.failed[id];
  }
  for (const [id, entry] of [...mounted]) {
    if (wanted.get(id)?.ui !== entry.url) await unmountPlugin(id, timeout);
  }
  for (const plugin of wanted.values()) {
    if (!mounted.has(plugin.id) && !refused.has(plugin.id)) await mountPlugin(plugin, importModule, timeout);
  }
}

/**
 * Read which plugins are loaded and mount or unmount their UI to match. At startup, and
 * after Settings › Plugins changes one, with the list its route answered (`listing`).
 * One at a time, so two calls never mount a plugin twice; a plugin that never settles
 * holds the queue `timeout` at most. `importModule` stands in for the browser's own
 * `import()` in the tests, and `timeout` for `PLUGIN_TIMEOUT_MS`.
 */
export function syncPlugins(options = {}) {
  queue = queue.then(() => sync(options), () => sync(options));
  return queue;
}
