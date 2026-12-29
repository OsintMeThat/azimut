/**
 * The open case's saves online, for the button beside its name, its panel and the window that puts
 * two people's work together. One copy of what the server says (`GET …/online`), read:
 *
 * - when a case opens, and on a press;
 * - when the server says something happened to it (`online`), or a program wrote to it (`changed`),
 *   a burst of either being one read;
 * - when the window comes back to the front, and every two minutes while it is in sight.
 *
 * That read walks the case folder, so the quiet ones never come closer than that, and none is made
 * while a save runs: the run is followed instead, to its end, whether the panel is open or not, and
 * taken up again after a reload. A run is the server's: leaving the case or the page stops nothing.
 */
import { heldStamp } from './caseStamp.js';
import { copyText } from './clipboard.js';
import { onEvent } from './events.js';
import { flushNotes, letNotesGo } from './notes/noteDoc.svelte.js';
import { cancelSave, followRun, getTheirs, lookOnline, openOlderSave, readOnline, shareCase, startSave } from './savesApi.js';
import { sentence } from './saveWords.js';
import { askBeforeReplacing, openCase, refreshCaseList, reopenCase, toast } from './state.svelte.js';

export const saves = $state({
  /** The case the rest is about, or null: no case open, or a scratch session. */
  caseId: null,
  /** What the server says of it, or null until the first answer. */
  state: null,
  /** The run being followed, or null. */
  run: null,
  /** The last run that ended here, for the panel to say how, until the next press. */
  ended: null,
  /** Why the state could not be read, "" when it was. */
  failed: '',
  /** The place is being asked on a press. */
  looking: false,
  /** An older save on its way beside the case: `{ save, run }`, or null. */
  opening: null,
  panelOpen: false,
  joinOpen: false,
  /** Another save is on its way into the case, which nothing is written in meanwhile. */
  taking: false,
});

/** Nudges about the case are gathered this long into one read. */
export const GATHER_MS = 400;
/** A program writing without a pause has the case read again no closer than this. */
export const CHANGED_MS = 20_000;
/** The page's own first write since a save shows this long after. */
export const WROTE_MS = 3000;
/** Coming back to the window twice in a moment is one coming back. */
export const FRONT_MS = 15_000;
/** The quiet read while the window is in sight. */
export const QUIET_MS = 120_000;

// -- reading ------------------------------------------------------------------------------------

/** The read under way: its case, whether another was asked meanwhile, and its answer to come. */
let reading = null;
let readAt = 0;
/** Set while the open case is read again whole, so its short absence is not taken for a close. */
let reopening = false;
/** The case whose analyst kept an unsaved work rather than read what another window brought in. */
let kept = null;

/**
 * Read the case's state again. `look` asks its place too, over the network for one that is there,
 * and is only ever a press. Answers the state, or null when it could not be read.
 */
export function refreshSaves({ look = false, opened = false } = {}) {
  const id = saves.caseId;
  if (!id) return Promise.resolve(null);
  if (reading?.id === id) {
    // what is asked for now may have happened since that read began
    reading.again = { look: look || reading.again?.look };
    return reading.done;
  }
  const one = { id, again: null, done: null };
  reading = one;
  one.done = (async () => {
    let next = { look, opened };
    let state = null;
    while (next && saves.caseId === id) {
      one.again = null;
      state = await readOnce(id, next);
      next = one.again;
    }
    if (reading === one) reading = null;
    return state;
  })();
  return one.done;
}

async function readOnce(id, { look = false, opened = false }) {
  if (look) saves.looking = true;
  try {
    const state = look ? await lookOnline(id) : await readOnline(id, { opened });
    if (saves.caseId !== id) return null;
    readAt = Date.now();
    saves.failed = '';
    const going = state.run?.state === 'running';
    // while a run goes the server counts nothing: what was known stands until it ends
    saves.state = going && saves.state ? { ...saves.state, run: state.run } : state;
    if (going) void follow(state.run);
    return saves.state;
  } catch (error) {
    if (saves.caseId === id) saves.failed = error?.message || 'Could not read the saves of this case';
    return null;
  } finally {
    if (look && saves.caseId === id) saves.looking = false;
  }
}

/** The case the button is about: null for none, and for a scratch session, which has no saves. */
export function showSavesOf(caseId) {
  const id = caseId ?? null;
  if (reopening || id === saves.caseId) return;
  following = null;
  Object.assign(saves, {
    caseId: id, state: null, run: null, ended: null, failed: '', looking: false, panelOpen: false, joinOpen: false, taking: false,
  });
  readAt = 0;
  kept = null;
  if (id) void refreshSaves({ opened: true });
}

// -- when it is read by itself --------------------------------------------------------------------

let timer = 0;
let due = Infinity;
/** When the page's own writes last had, or will have, the case read. */
let wroteBy = 0;
function readBy(moment) {
  if (moment >= due) return;
  due = moment;
  clearTimeout(timer);
  timer = setTimeout(() => {
    due = Infinity;
    if (!saves.run) void refreshSaves();
  }, Math.max(0, moment - Date.now()));
}

const inSight = () => globalThis.document?.visibilityState !== 'hidden';

/** Keep the button true while it is on screen. Returns the way to stop. */
export function watchSaves() {
  const ofCase = (event) => saves.caseId && event.case_id === saves.caseId;
  const readIfOlder = (age) => {
    if (saves.caseId && !saves.run && !reading && inSight() && Date.now() - readAt >= age) void refreshSaves();
  };
  const front = () => readIfOlder(FRONT_MS);
  const stops = [
    onEvent('online', (event) => ofCase(event) && readBy(Date.now() + GATHER_MS)),
    onEvent('changed', (event) => ofCase(event) && readBy(Math.max(Date.now() + GATHER_MS, readAt + CHANGED_MS))),
    // "Saved" stops being true at the first write; how many more there are can wait for the quiet read,
    // and so can a write that turned out to change nothing
    onEvent('replaced', (event) => ofCase(event) && event.stamp === heldStamp(event.case_id) && void takenElsewhere()),
    onEvent('wrote', (event) => {
      if (!ofCase(event) || !saves.state?.linked || saves.state.due) return;
      const moment = Math.max(Date.now() + WROTE_MS, wroteBy + CHANGED_MS);
      if (Date.now() >= wroteBy) wroteBy = moment;
      readBy(moment);
    }),
  ];
  const quiet = setInterval(() => readIfOlder(QUIET_MS), 10_000);
  window.addEventListener('focus', front);
  document.addEventListener('visibilitychange', front);
  return () => {
    for (const stop of stops) stop();
    clearInterval(quiet);
    clearTimeout(timer);
    [due, wroteBy] = [Infinity, 0];
    window.removeEventListener('focus', front);
    document.removeEventListener('visibilitychange', front);
  };
}

// -- runs -----------------------------------------------------------------------------------------

/** The run followed now, `{ id, done }`: `done` answers it once it ended, or null when it was lost. */
let following = null;

/** Follow a run of the open case to its end, then read what it left. */
function follow(run) {
  if (following?.id === run.id) return following.done;
  const one = { id: run.id, done: null };
  following = one;
  saves.run = run;
  one.done = (async () => {
    const stop = new AbortController();
    let ended = null;
    try {
      ended = await followRun(run, {
        signal: stop.signal,
        step: (now) => {
          if (following !== one) stop.abort();
          else if (now.state === 'running') saves.run = now;
        },
      });
    } catch {
      /* the app was restarted, or the run is not known any more: what it left is read below */
    }
    if (following !== one) return ended;
    saves.ended = ended;
    // the read comes first, so the button never shows for a moment what was true before the run
    await refreshSaves();
    if (following !== one) return ended;
    following = null;
    saves.run = null;
    if (ended?.state === 'failed' && !saves.panelOpen && ['save', 'share'].includes(ended.kind)) {
      toast(`Not ${ended.kind}d. ${sentence(ended.error)}`, 'danger', null, {
        label: 'See', onClick: () => (saves.panelOpen = true),
      });
    }
    return ended;
  })();
  return one.done;
}

/** Save the case, and follow it. `password` is for the first save, or once this computer lost the
 *  case's key; `place` for a first save that goes elsewhere than the other cases. Throws when the
 *  save could not start. */
export const saveNow = (password = null, place = null) => start((id) => startSave(id, password, place));

/** Send this case alone to another place under a new password, and follow it. */
export const shareNow = (place, password) => start((id) => shareCase(id, place, password));

async function start(press) {
  const id = saves.caseId;
  if (!id) return null;
  saves.ended = null;
  const run = await press(id);
  return saves.caseId === id ? follow(run) : null;
}

/** Stop the run going on. What a save had sent already serves the next one. */
export async function stopRun() {
  if (saves.caseId && saves.run) await cancelSave(saves.caseId);
}

/** Open an older save as a case of its own, beside this one, and say when it is there. Throws when
 *  it could not start. */
export async function openOlder(save) {
  if (saves.opening || !saves.caseId) return;
  saves.opening = { save, run: null };
  try {
    const ended = await followRun(await openOlderSave(saves.caseId, save), {
      step: (run) => { saves.opening = { save, run }; },
    });
    if (ended.state !== 'done') throw new Error(ended.error || 'It was stopped');
    await refreshCaseList().catch(() => {});
    const { case_id: id, name } = ended.result;
    toast(`“${name}” is beside this case`, 'ok', null, { label: 'Open', onClick: () => openCase(id) });
  } finally {
    saves.opening = null;
  }
}

// -- somebody else's work --------------------------------------------------------------------------

/**
 * Bring the newer save into this case, then read the case again the way opening it does: an editor
 * still holding the old copy would write it back over what came. Unsaved work is asked about first,
 * what a note still had to write is written, and nothing is edited until the case is there again
 * (`taking`, App). Throws when it could not start.
 */
export async function getIt() {
  const id = saves.caseId;
  if (!id) return null;
  saves.ended = null;
  if (!(await askBeforeReplacing()) || saves.caseId !== id) return null;
  saves.taking = true;
  try {
    await flushNotes(id);
    const run = await getTheirs(id);
    if (saves.caseId !== id) return null;
    const ended = await follow(run);
    if (ended?.state === 'done' && saves.caseId === id) await readCaseAgain();
    return ended;
  } finally {
    if (saves.caseId === id) saves.taking = false;
  }
}

async function readCaseAgain() {
  const typed = letNotesGo(saves.caseId);
  reopening = true;
  try {
    await reopenCase();
  } catch (error) {
    toast(error?.message || 'Could not read the case again', 'danger');
  } finally {
    reopening = false;
  }
  if (typed.length) {
    toast('Another save came into this case. What you had just typed in a note is not in it.', 'info', 30_000, {
      label: 'Copy it', onClick: () => copyText(typed.join('\n\n')),
    });
  }
}

/**
 * Another window brought a save into this case: the tools of this one still hold what it was, and
 * the server refuses what they write (`caseStamp.js`). The case is read again, once its unsaved
 * work was asked about. Kept, that work can still be copied, and each write says to reload.
 */
async function takenElsewhere() {
  const id = saves.caseId;
  if (saves.taking || saves.joinOpen || reopening || kept === id) return;
  kept = id;
  if ((await askBeforeReplacing()) && saves.caseId === id) {
    await readCaseAgain();
    kept = null;
  }
}

/** Open the window that puts both versions together (`components/saves/JoinWork.svelte`). */
export async function openJoin() {
  const id = saves.caseId;
  if (!id || !(await askBeforeReplacing()) || saves.caseId !== id) return;
  saves.panelOpen = false;
  saves.ended = null;
  saves.joinOpen = true;
}

/** Leave it: nothing changed, or everything did (`joined`). */
export function closeJoin() {
  saves.joinOpen = false;
  void refreshSaves();
}

/** Both versions are one now. Nothing could be edited behind that window, so nothing is asked. */
export async function joined() {
  await readCaseAgain();
  await refreshSaves();
}
