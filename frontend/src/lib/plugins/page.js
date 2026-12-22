/**
 * The web page the extension's side panel stands beside, for a plugin shown there
 * (`beside.svelte.js`): what the tab in front is, and a capture of the map it holds.
 *
 * It speaks the note's own messages (`../notes/panel.js`), so an extension that can add
 * to the note can serve a plugin too. The extension reads a tab only when it is asked,
 * and it is asked only from a press in the panel: opening the plugin's tab, or a press
 * the plugin turns into a read.
 *
 * A capture comes back as the `note-put` it would be for the note. The plugin that asked
 * takes it first (`takePut`), and it goes to the note once nobody waits for it.
 */
import { api } from '../api.js';
import { askTab, receiveTab, runTab } from '../notes/panel.js';

/** How long the extension has to say what the tab is before the page counts as closed to it. */
export const READ_MS = 1500;
/** How long the browser's own question may stay open before a first permission counts as refused. */
export const ALLOW_MS = 60_000;
/** How long an area may be drawn on the page before the capture is given up. */
export const CAPTURE_MS = 180_000;

const CLOSED = Object.freeze({ access: 'closed', url: '', title: '', selection: '', post: false, map: false });

/** The capture a plugin waits for: `{ settle, timer }`, or null. */
let awaited = null;

/** What the extension says of the tab in front within `ms`, asked by `ask`, or null. */
function nextTab(ask, ms, win) {
  return new Promise((resolve) => {
    let stop = () => {};
    const timer = setTimeout(() => done(null), ms);
    function done(tab) {
      clearTimeout(timer);
      stop();
      resolve(tab);
    }
    stop = receiveTab(done, { win });
    if (!ask()) done(null);
  });
}

/**
 * The tab with the point its map is on, as the app reads its address. Nothing leaves the
 * machine. The extension knows a map site only once paired; the app knows them all, so a
 * page it can place is a map whatever the extension said.
 */
async function placed(tab) {
  if (tab.access !== 'open') return { ...tab, place: null };
  try {
    const at = await api.get(`/api/satellite/link?url=${encodeURIComponent(tab.url)}`);
    return at?.site ? { ...tab, map: true, place: at } : { ...tab, place: null };
  } catch {
    return { ...tab, place: null };
  }
}

/**
 * The tab in front: `{ access, url, title, selection, post, map, place }`. `access` is
 * `open`, `closed` (the extension was never allowed on pages, or does not answer) or
 * `none` (not a web page). `place` is `{ site, lat, lon, zoom, bearing }` on a map.
 */
export async function readPage({ win = globalThis.window } = {}) {
  return placed((await nextTab(() => askTab(win), READ_MS, win)) ?? CLOSED);
}

/** Ask the browser's one permission, then answer the page as `readPage` does. */
export async function allowPage({ win = globalThis.window } = {}) {
  return placed((await nextTab(() => runTab('allow', win), ALLOW_MS, win)) ?? CLOSED);
}

/**
 * Capture the map in front: its area is drawn on the page, and the picture filed in the
 * case. Answers `{ filed: true, entityId, path, title, url }` or `{ filed: false, reason }`.
 * A second ask takes the place of the first, and `dropCapture` gives up the one waiting.
 */
export function capturePage({ caseId, win = globalThis.window } = {}) {
  dropCapture('another capture was asked for');
  return new Promise((resolve) => {
    const settle = async (put, reason = 'nothing was captured') => {
      if (!put) return resolve({ filed: false, reason });
      try {
        const { entity } = await api.get(`/api/cases/${encodeURIComponent(caseId)}/entities/${encodeURIComponent(put.entityId)}/chain`);
        resolve({ filed: true, entityId: put.entityId, path: entity?.attrs?.path ?? null, title: put.title, url: put.url });
      } catch (error) {
        resolve({ filed: false, reason: error?.message ?? 'the capture could not be read' });
      }
    };
    awaited = { settle, timer: setTimeout(() => dropCapture('no area was drawn'), CAPTURE_MS) };
    if (!runTab('capture', win)) dropCapture('no extension beside this page');
  });
}

/** Give up the capture waiting, if there is one. */
export function dropCapture(reason) {
  if (!awaited) return;
  const { settle, timer } = awaited;
  awaited = null;
  clearTimeout(timer);
  settle(null, reason);
}

/** A put from the extension, taken by the plugin that waits for one. False leaves it to the note. */
export function takePut(put) {
  if (!awaited || put.action !== 'picture') return false;
  const { settle, timer } = awaited;
  awaited = null;
  clearTimeout(timer);
  settle(put);
  return true;
}
