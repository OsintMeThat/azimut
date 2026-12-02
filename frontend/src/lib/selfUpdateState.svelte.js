/**
 * The one-click update in the tab: where the download stands, the box that allows
 * it, and the restart (lib/selfUpdate.js has the words and the decisions).
 *
 * Nothing here reaches the network on its own. The server downloads only once the
 * box is ticked, and refuses to otherwise; installing is always the analyst's
 * press on Install and restart. While a download runs, its progress is read from
 * this machine's server every half second, and only then.
 */
import { api } from './api.js';
import { prefs, applyPrefs, updatesState, updateState, appInfo, toast } from './state.svelte.js';
import { afterRestart, shouldPrepare } from './selfUpdate.js';

/** GET /api/settings/update's `self_update`, and the `install` it came with. */
export const selfUpdate = $state({
  state: 'idle',
  version: '',
  done: 0,
  total: 0,
  error: '',
  supported: false,
  reason: '',
  busy: '',
  install: null,
});

/**
 * The restart after the press: '' none, 'restarting' waiting, 'lost' it did not come
 * back. `slow` once it takes longer than a usual start.
 */
export const restart = $state({ phase: '', version: '', slow: false });

/** Kept across the reload, so the tab that comes back can say how it went. */
export const MARK = 'azimut:update-installing';

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export function adopt(status, install) {
  if (!status) return;
  selfUpdate.state = status.state ?? 'idle';
  selfUpdate.version = status.version ?? '';
  selfUpdate.done = status.done ?? 0;
  selfUpdate.total = status.total ?? 0;
  selfUpdate.error = status.error ?? '';
  selfUpdate.supported = Boolean(status.supported);
  selfUpdate.reason = status.reason ?? '';
  selfUpdate.busy = status.busy ?? '';
  if (install) selfUpdate.install = install;
}

const underWay = () => selfUpdate.state === 'downloading' || selfUpdate.state === 'checking';

let following = false;

/** Read the progress while a download runs, and stop as soon as it doesn't. */
async function follow(every = 500) {
  if (following) return;
  following = true;
  try {
    while (underWay()) {
      await sleep(every);
      const body = await api.get('/api/settings/update');
      adopt(body.self_update, body.install);
    }
  } catch {
    /* the next look at Settings reads it again */
  } finally {
    following = false;
  }
}

/** Where the update stands, from this machine's server. No network beyond it. */
export async function readSelfUpdate() {
  const body = await api.get('/api/settings/update');
  adopt(body.self_update, body.install);
  if (underWay()) follow();
}

/** Fetch, check and try `tag`. `retry` is Try again, for a version that failed this run. */
export async function prepare(tag, { retry = false } = {}) {
  try {
    adopt(await api.post('/api/settings/update/prepare', retry ? { tag, retry } : { tag }));
    follow();
  } catch (e) {
    selfUpdate.state = 'failed';
    selfUpdate.version = tag.replace(/^v/i, '');
    selfUpdate.error = e.message;
  }
}

/** After the startup check, or once the box is ticked: download if it says to. */
export async function prepareIfTicked() {
  const update = updatesState.app;
  if (update?.self_update) adopt(update.self_update, update.install);
  if (notInstalled.version && notInstalled.version === update?.latest?.replace(/^v/i, '')) {
    selfUpdate.state = 'failed';
    selfUpdate.version = notInstalled.version;
    selfUpdate.error = notInstalled.said;
    return;
  }
  const allowed = { on: prefs.updateAutoDownload, checkOnStart: prefs.updateCheckOnStart };
  if (shouldPrepare(update, selfUpdate, allowed)) await prepare(update.latest);
}

/** Try again, after a download or a trial that failed. */
export function retry() {
  const tag = updatesState.app?.latest || (selfUpdate.version ? `v${selfUpdate.version}` : '');
  if (tag) prepare(tag, { retry: true });
}

/** Tick or untick the box. Unticking forgets the download and its file. */
export async function setAutoDownload(on) {
  prefs.updateAutoDownload = on;
  try {
    applyPrefs(await api.put('/api/settings/prefs', { update_auto_download: on }));
  } catch (e) {
    prefs.updateAutoDownload = !on;
    toast(`Could not save: ${e.message}`, 'danger');
    return;
  }
  if (on) await prepareIfTicked();
  else adopt({ ...selfUpdate, state: 'idle', version: '', done: 0, total: 0, error: '', busy: '' });
}

/**
 * Wait for the server to come back, then reload. Back on the new version, or on the
 * old one after a swap that failed: the reloaded tab says which (announceRestart).
 */
/**
 * A minute before saying it is slower than usual, two before saying it did not come
 * back. A first start on Windows unpacks the whole program while the antivirus reads
 * each file, so past that the tab keeps listening, more slowly, and still reloads if
 * Azimut answers.
 */
async function waitForVersion(version, { slow = 60, tries = 120, every = 1000, after = 5000 } = {}) {
  let wentDown = false;
  for (let i = 0; ; i += 1) {
    if (i === slow) restart.slow = true;
    if (i === tries) restart.phase = 'lost';
    await sleep(i < tries ? every : after);
    let running = '';
    try {
      const answer = await fetch('/api/health', { cache: 'no-store' });
      running = (await answer.json()).version ?? '';
    } catch {
      wentDown = true;
      continue;
    }
    if (running === version || (wentDown && running)) {
      location.reload();
      return;
    }
  }
}

export async function installNow() {
  let answer;
  try {
    answer = await api.post('/api/settings/update/install');
  } catch (e) {
    toast(`Could not install: ${e.message}`, 'danger');
    readSelfUpdate().catch(() => {});
    return;
  }
  updateState.show = false;
  restart.phase = 'restarting';
  restart.version = answer.version;
  restart.slow = false;
  try {
    localStorage.setItem(MARK, answer.version);
  } catch {
    /* the tab still comes back; it only cannot say how it went */
  }
  waitForVersion(answer.version);
}

/**
 * The version Install and restart did not install, and what the tab said about it.
 * Until the next start the box holds it as failed rather than getting it ready again,
 * so the pop-up offers the download by hand and Try again is the analyst's call.
 */
let notInstalled = { version: '', said: '' };

/** On load: if this tab is back from Install and restart, say how it went. */
export function announceRestart() {
  let target = '';
  try {
    target = localStorage.getItem(MARK) ?? '';
    localStorage.removeItem(MARK);
  } catch {
    return;
  }
  const said = afterRestart(target, appInfo.version);
  if (said?.kind === 'danger') notInstalled = { version: target, said: said.text };
  if (said) toast(said.text, said.kind, 8000);
}
