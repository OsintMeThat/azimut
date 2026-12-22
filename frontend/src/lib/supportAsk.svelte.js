/**
 * The tip card's moments (lib/supportAsk.js says when it may ask): a piece of work
 * finished calls `workDone()`, and the card comes out of Tip a moment later if it may.
 *
 * Nothing here may stand in the way of the work that called it. Every entry point
 * catches its own failures, returns at once and awaits nothing: the memory is written
 * in the background, and a write that fails only means the card may ask again.
 */
import { api } from './api.js';
import { dialogOpen } from './overlayStack.js';
import { appInfo, prefs, uiState, updateState } from './state.svelte.js';
import {
  ASK_DELAY_MS,
  THANKS_MS,
  askedOn,
  countDay,
  localDay,
  mayAsk,
  normalizeAsk,
  quietOn,
  supportedOn,
} from './supportAsk.js';

/** What the top bar draws: the card, and its thanks once Support was pressed. */
export const supportCard = $state({ open: false, thanked: false });

let hosts = 0;
let waiting = null;
let thanking = null;
// Once a page, whatever the memory says: a slower answer to another preference's save
// can hand back the memory as it was before the card asked.
let askedThisPage = false;

/**
 * Keep the memory, here at once and on disk in the background. Only what changed is
 * sent: another tab may have moved the rest on since this one read it.
 */
function keep(memory) {
  const before = normalizeAsk(prefs.supportAsk);
  const changed = Object.fromEntries(Object.entries(memory).filter(([key, value]) => value !== before[key]));
  prefs.supportAsk = memory;
  try {
    api.put('/api/settings/prefs', { support_ask: changed }).catch(() => {});
  } catch {
    /* the card may ask again: a nicety lost, not work */
  }
}

/**
 * The top bar is on screen to hold the card. App holds this while it is; a map
 * window or a page in focus has no bar, and finished work there asks nothing. A card
 * up when the bar goes does not come back with it.
 */
export function hostSupportCard() {
  hosts += 1;
  return () => {
    hosts -= 1;
    if (!hosts) {
      clearTimeout(waiting);
      waiting = null;
      closeCard();
    }
  };
}

/** Azimut was opened today. Waits for the settings to have been read. */
export function noteDayOfUse(now = new Date()) {
  try {
    const memory = prefs.supportAsk;
    if (!memory) return;
    const next = countDay(memory, localDay(now));
    if (next !== memory) keep(next);
  } catch {
    /* a day not counted asks a day later */
  }
}

/** The update pop-up or What's new showed, so the card keeps away today. */
export function noteQuietDay(now = new Date()) {
  try {
    const memory = prefs.supportAsk;
    if (!memory) return;
    const next = quietOn(memory, localDay(now));
    if (next !== memory) keep(next);
  } catch {
    /* the card might ask on an update's day */
  }
}

/** Something the analyst made was saved or written: the card's moment, if it may ask. */
export function workDone() {
  try {
    if (!hosts) return;
    // a tab left open for days counts them here, having no load to count them on
    noteDayOfUse();
    if (askedThisPage || waiting || supportCard.open) return;
    if (!mayAsk(prefs.supportAsk, { version: appInfo.version, day: localDay() })) return;
    waiting = setTimeout(() => {
      waiting = null;
      askNow().catch(() => {}); // no card this time
    }, ASK_DELAY_MS);
  } catch {
    /* no card this time */
  }
}

/**
 * Whether the card can be seen now. Never over a dialog, the welcome, the tour, What's
 * new or the update pop-up, nor while a tool holds the full screen, which hides the top
 * bar: the moment is lost rather than spent, and the next finished piece of work asks.
 */
function inSight() {
  if (askedThisPage || !hosts || supportCard.open) return false;
  return !uiState.onboarding && !updateState.show && !document.fullscreenElement && !dialogOpen();
}

async function askNow() {
  if (!inSight()) return;
  // another tab may have asked since this one read the settings
  const { support_ask: saved } = await api.get('/api/settings');
  const memory = normalizeAsk(saved);
  prefs.supportAsk = memory;
  const version = appInfo.version;
  const day = localDay();
  if (!inSight() || !mayAsk(memory, { version, day })) return;
  askedThisPage = true;
  keep(askedOn(memory, { version, day }));
  supportCard.thanked = false;
  supportCard.open = true;
}

/** Support was pressed: Ko-fi opens on its own link, the card thanks and goes home. */
export function answerSupport() {
  try {
    if (prefs.supportAsk) keep(supportedOn(prefs.supportAsk, localDay()));
  } catch {
    /* the year without the card is lost, not the tip */
  }
  supportCard.thanked = true;
  clearTimeout(thanking);
  thanking = setTimeout(closeCard, THANKS_MS);
}

/** Later, or Escape: home into Tip, back with the next version. */
export function answerLater() {
  closeCard();
}

function closeCard() {
  clearTimeout(thanking);
  thanking = null;
  supportCard.open = false;
  supportCard.thanked = false;
}