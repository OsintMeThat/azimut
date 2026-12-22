/**
 * Plugins in the extension's side panel, beside any web page.
 *
 * A plugin's UI module may export, with its `mount(host)`, a `mountPanel(host)` and an
 * `unmountPanel(host)`. The panel (`components/SidePanel.svelte`) then gives it a tab
 * beside the note, and calls `mountPanel` the first time that tab is shown. A plugin that
 * exports none keeps to the app, and with none at all the panel is the note alone.
 *
 * `host` there is frozen, and smaller than the app's (`host.svelte.js`), since the panel
 * has no tool and no map of its own:
 *
 *   host.place        'panel'
 *   host.id, host.apiVersion, host.api, host.toast    as in the app
 *   host.root         an element that fills the panel under the tabs
 *   host.context()    { caseId, caseName, workspace, tool, mapView }, the last three null
 *   host.on(event, fn)  as in the app; only 'case' ever comes
 *   host.page.read()  what the tab in front is (`page.js`)
 *   host.page.allow() the browser's one permission asked, then the same
 *   host.page.capture()  the map in front captured into the case
 *   host.open(target) Azimut in a tab, on what `host.show` takes there (`showLink.js`).
 *                     Called inside a press. False when the browser refused the tab.
 */
import { api } from '../api.js';
import { caseState, toast } from '../state.svelte.js';
import { openShown } from '../showLink.js';
import { FIELD_EVENTS, PLUGIN_API_VERSION, PLUGIN_EVENTS, PLUGIN_TIMEOUT_MS, hostApi, keepToField, say, within } from './host.svelte.js';
import { allowPage, capturePage, dropCapture, readPage } from './page.js';

const importByUrl = (url) => import(/* @vite-ignore */ url);

/** What a plugin reads of the app from the panel: its case, and no screen. */
export function besideContext() {
  return { caseId: caseState.current?.id ?? null, caseName: caseState.current?.name ?? null, workspace: null, tool: null, mapView: null };
}

/**
 * The loaded plugins with a tab in the panel, `[{ id, name, module }]`, in the server's
 * order. One that cannot be imported is left out: the app itself says why it did not start.
 */
export async function pluginsBeside({ importModule = importByUrl, timeout = PLUGIN_TIMEOUT_MS } = {}) {
  let listed;
  try {
    listed = (await api.get('/api/plugins')).plugins ?? [];
  } catch {
    return [];
  }
  const read = await Promise.all(
    listed.filter((plugin) => plugin.loaded && plugin.ui).map(async ({ id, name, ui }) => {
      try {
        const module = await within(() => importModule(ui), timeout, 'load');
        return typeof module?.mountPanel === 'function' ? { id, name, module } : null;
      } catch (error) {
        console.error(`Plugin ${id} did not load in the panel`, error);
        return null;
      }
    })
  );
  return read.filter(Boolean);
}

/**
 * A plugin's `mountPanel` called in `into`. Answers `{ ready, changed, stop }`: `ready`
 * settles once it has mounted, or rejects with why not; `changed()` tells it the case
 * changed; `stop()` unmounts it.
 */
export function mountBeside({ id, module }, into, { timeout = PLUGIN_TIMEOUT_MS } = {}) {
  const listeners = Object.fromEntries(PLUGIN_EVENTS.map((event) => [event, new Set()]));
  const root = document.createElement('div');
  root.className = 'azimut-plugin-beside';
  root.dataset.plugin = id;
  for (const type of FIELD_EVENTS) root.addEventListener(type, keepToField);
  into.append(root);
  const host = Object.freeze({
    id,
    apiVersion: PLUGIN_API_VERSION,
    place: 'panel',
    root,
    api: hostApi(id),
    context: besideContext,
    on(event, fn) {
      if (!PLUGIN_EVENTS.includes(event)) throw new TypeError(`host.on: no event "${event}", only ${PLUGIN_EVENTS.join(', ')}`);
      if (typeof fn !== 'function') throw new TypeError('host.on: a function to call');
      listeners[event].add(fn);
      return () => listeners[event].delete(fn);
    },
    page: Object.freeze({
      read: () => readPage(),
      allow: () => allowPage(),
      capture: () => capturePage({ caseId: besideContext().caseId }),
    }),
    open(target) {
      const opened = openShown(target, { caseId: besideContext().caseId });
      if (!opened) toast('The browser refused a new tab. Allow pop-ups for Azimut', 'warn', 8000);
      return opened;
    },
    toast: say,
  });
  const ready = within(() => module.mountPanel(host), timeout, 'start');
  return {
    ready,
    changed() {
      const context = besideContext();
      for (const fn of [...listeners.case]) {
        try {
          fn(context);
        } catch (error) {
          console.error(`Plugin ${id}: its case listener failed`, error);
        }
      }
    },
    stop() {
      dropCapture('the plugin is gone from the panel');
      for (const set of Object.values(listeners)) set.clear();
      within(() => module.unmountPanel?.(host), timeout, 'stop').catch((error) => console.error(`Plugin ${id} did not stop cleanly`, error));
      root.remove();
    },
  };
}
