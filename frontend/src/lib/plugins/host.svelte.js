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
 *   host.on('user', fn)  the analyst pressed, typed, scrolled or turned the wheel anywhere
 *                     outside the plugin's root: fn({ ...context, input }), `input` being
 *                     'press', 'type', 'scroll' or 'wheel', once a second at most. A move
 *                     the host makes (show, go, map.show, spotlight) is never one.
 *   host.go(tool)     opens a tool by its id ('satellite', 'notebook', 'settings', …), as
 *                     the app's own navigation does, so Back returns. False for an unknown id.
 *   host.show(target) puts a tool on screen in a given state (lib/plugins/show.js): a file
 *                     in the Media viewer or in Inspect, the map at a place and a date, a
 *                     Landmarks search, Sun and moon, a proof, a lead or a place. Answers
 *                     { shown, reason? } and never throws.
 *   host.map.show({ lat, lon, zoom, bearing })
 *                     moves the map tabs' shared camera there; a map tab on screen follows
 *                     at once and the others when they show. Zoom defaults to the camera's
 *                     own, bearing to north. False for a point that is none.
 *   host.map.mark({ id, kind, lat, lon, bbox, label }), host.map.unmark(id?)
 *                     a point, a ring or a box on every map tab while the plugin lives,
 *                     never saved (lib/plugins/marks.js); unmark() takes all of its own.
 *   host.map.capture({ lat, lon, zoom, bearing, pitch, provider?, width?, height?, caseId? }, { before? })
 *                     opens Satellite, sets its camera over the relief there and files
 *                     the tilted view in the open case, as its Capture does (lib/plugins/
 *                     capture.js), unless `before()`, asked last, answers anything but
 *                     true. Answers { filed, path?, entity?, reason? }, never throws.
 *   host.anchors()    [{ anchor, tool, label }]: the controls the guide names, by tool.
 *   host.spotlight({ anchor, text }) lights one with the guide's ring, its tool opened
 *                     first (lib/plugins/spotlight.js); null puts it out. { shown, reason? }.
 *   host.toast(text, kind)  a toast, kind 'info' (the default), 'ok', 'warn' or 'danger'.
 *
 * `show`, `map.mark`, `map.unmark`, `map.capture`, `anchors`, `spotlight` and the 'user' event are optional
 * to a plugin, which checks that one is there (`typeof host.show === 'function'`);
 * `host.on` throws for an event it lacks. A write sent through `host.api` says which
 * plugin sent it (`X-Azimut-Plugin`), so the app reads the case again as it does for a
 * program's write (server.ProgramWrites).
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
import { closeUnderPlugins, dialogOpen } from '../overlayStack.js';
import { captureView } from './capture.js';
import { dropMarksOf, markFor, unmarkFor } from './marks.js';
import { showTarget } from './show.js';
import { pluginAnchors, spotlight } from './spotlight.js';

export const PLUGIN_API_VERSION = 1;
/** How long a plugin's UI may take to import and mount, or to unmount, before it is
 *  taken for failed: one that never settles must not hold the others back. */
export const PLUGIN_TIMEOUT_MS = 10_000;
export const PLUGIN_EVENTS = Object.freeze(['tool', 'case', 'map', 'user']);
/** The analyst's hand is told to a plugin once in this long at most (`host.on('user')`). */
export const USER_EVERY_MS = 1000;
/** A scroll this soon after a move the host made is the move's, not the analyst's. */
export const HOST_QUIET_MS = 1500;
const TOAST_KINDS = new Set(['info', 'ok', 'warn', 'danger']);

/**
 * What Settings › Plugins shows: the server's list as last read, and why a plugin's UI
 * did not start, by id. `read` once the server has answered: an empty list means none.
 */
export const pluginsState = $state({ list: [], failed: {}, read: false });

/** id → { id, url, module, root, host, listeners, userAt } for each plugin mounted in this
 *  tab, `userAt` when it was last told of the analyst's hand. */
const mounted = new Map();
/** id → the UI address that did not start, tried again only once another is served. */
const refused = new Map();
let layer = null;
/** Keeps the layer in the element holding the screen, or in the page (lib/fullscreen.js). */
let layerPortal = null;
let stopWatching = null;
let queue = Promise.resolve();

/** The app's fetch wrapper, its writes signed with the plugin's id (server.ProgramWrites). */
export function hostApi(id) {
  const signed = (opts) => ({ ...opts, headers: { ...opts?.headers, 'X-Azimut-Plugin': id } });
  return Object.freeze({
    get: (path, opts) => api.get(path, opts),
    post: (path, body, opts) => api.post(path, body, signed(opts)),
    put: (path, body, opts) => api.put(path, body, signed(opts)),
    del: (path, opts) => api.del(path, signed(opts)),
  });
}

/** When the host last moved the app for a plugin: a scroll that follows is not the analyst's. */
let hostMovedAt = -Infinity;
function hostMoved() {
  hostMovedAt = Date.now();
}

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
  if (typeof tool !== 'string' || !Object.hasOwn(TOOL_LABELS, tool) || dialogOpen()) return false;
  hostMoved();
  closeUnderPlugins();
  uiState.tool = tool;
  return true;
}

function showOnMap({ lat, lon, zoom, bearing } = {}) {
  if (!finite(lat) || !finite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return false;
  const shared = uiState.mapView?.zoom;
  const level = finite(zoom) ? Math.min(22, Math.max(1, zoom)) : finite(shared) ? shared : 15;
  hostMoved();
  uiState.mapView = { lat, lon, zoom: level, bearing: finite(bearing) ? bearing : 0, by: 'plugin' };
  // With each map tab on its own camera (Settings › General), Satellite still goes there.
  if (!prefs.mapSync) uiState.gotoCoords = { lat, lon, zoom: level };
  return true;
}

export function say(text, kind = 'info') {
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

/** What the analyst's hand does, by the event that says so. */
const USER_INPUTS = [
  ['pointerdown', 'press'],
  ['keydown', 'type'],
  ['wheel', 'wheel'],
  ['scroll', 'scroll'],
];

/**
 * The analyst's hand anywhere in the page, told to each plugin listening outside its own
 * root, once a second at most. Heard on the way down, before a field keeps its keys.
 */
function heardHand(event) {
  const input = USER_INPUTS.find(([type]) => type === event.type)?.[1];
  if (!input) return;
  const now = Date.now();
  // a page scrolled to what the host showed or lit, as it settles
  if (input === 'scroll' && now - hostMovedAt < HOST_QUIET_MS) return;
  let path = null;
  let context = null;
  for (const entry of mounted.values()) {
    if (!entry.listeners.user.size || now - entry.userAt < USER_EVERY_MS) continue;
    path ??= event.composedPath?.() ?? [];
    if (path.includes(entry.root) || entry.root?.contains(event.target)) continue;
    entry.userAt = now;
    context ??= { ...pluginContext(), input };
    for (const fn of [...entry.listeners.user]) {
      try {
        fn({ ...context });
      } catch (error) {
        console.error(`Plugin ${entry.id}: its user listener failed`, error);
      }
    }
  }
}

function listenToHand() {
  const options = { capture: true, passive: true };
  for (const [type] of USER_INPUTS) window.addEventListener(type, heardHand, options);
  return () => {
    for (const [type] of USER_INPUTS) window.removeEventListener(type, heardHand, options);
  };
}

/** One watcher for every plugin, while at least one is mounted. */
function watch() {
  if (stopWatching) return;
  const stopHand = listenToHand();
  const stopEffects = $effect.root(() => {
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
        const another = event === 'case' && now.split('\u0000')[0] !== last.split('\u0000')[0];
        last = now;
        untrack(() => {
          // what was pointed at in a case says nothing about the next one
          if (another) for (const id of mounted.keys()) dropMarksOf(id);
          emit(event);
        });
      });
    }
  });
  stopWatching = () => {
    stopHand();
    stopEffects();
  };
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
export const FIELD_EVENTS = ['keydown', 'keyup', 'keypress', 'paste'];

/**
 * A key or a paste typed into a plugin's own field stops at its root, so the app's
 * shortcuts, heard on the window and the document as events bubble, never take it. The
 * listeners the app holds on the way down read the field through `keyTarget`.
 */
export function keepToField(event) {
  if (takesTyping(keyTarget(event))) event.stopPropagation();
}

/** `work` settled within `ms`, or rejected saying what took too long. */
export function within(work, ms, what) {
  let timer;
  const late = new Promise((_, reject) => {
    timer = setTimeout(() => reject(new Error(`its UI took longer than ${ms / 1000} s to ${what}`)), ms);
  });
  return Promise.race([Promise.resolve().then(work), late]).finally(() => clearTimeout(timer));
}

function makeHost(entry) {
  // what a plugin still runs once it is switched off neither moves the app nor marks a map
  const live = () => mounted.get(entry.id) === entry;
  const stopped = async () => ({ shown: false, reason: 'the plugin is switched off' });
  return Object.freeze({
    id: entry.id,
    apiVersion: PLUGIN_API_VERSION,
    root: entry.root,
    api: hostApi(entry.id),
    context: pluginContext,
    on: (event, fn) => listen(entry, event, fn),
    go,
    show: (target) => (live() ? showTarget(target, { moved: hostMoved }) : stopped()),
    map: Object.freeze({
      show: showOnMap,
      mark: (mark) => live() && markFor(entry.id, mark),
      unmark: (id) => live() && unmarkFor(entry.id, id),
      capture: async (ask, { before } = {}) => {
        const off = { filed: false, reason: 'the plugin is switched off' };
        if (!live()) return off;
        // switched off while the map loaded, it files nothing either
        const last = async () => live() && (typeof before === 'function' ? (await before()) === true : true);
        return captureView(ask, { moved: hostMoved, before: last });
      },
    }),
    anchors: pluginAnchors,
    spotlight: (ask) => (live() ? spotlight(ask, { moved: hostMoved }) : stopped()),
    toast: say,
  });
}

const importByUrl = (url) => import(/* @vite-ignore */ url);

async function mountPlugin(plugin, importModule, timeout) {
  const listeners = Object.fromEntries(PLUGIN_EVENTS.map((event) => [event, new Set()]));
  const entry = { id: plugin.id, url: plugin.ui, module: null, root: null, host: null, listeners, userAt: -Infinity };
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
    dropMarksOf(plugin.id);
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
  dropMarksOf(id);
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
  pluginsState.read = true;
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
