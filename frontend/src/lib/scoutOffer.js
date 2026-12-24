/**
 * Scout's bubble before Scout is there (components/ScoutBubble.svelte): what it has to say,
 * and where it stands. Scout's own bubble has the same size and keeps its place under the
 * same key, so the one that takes over once Scout is on is where this one was left.
 */
export const SCOUT = 'scout';
export const SCOUT_PAGE = 'https://osintmethat.com/azimut/#scout';

export const BUBBLE = 56;
/** How far from the sides it rests. */
export const REST = 20;
const PLACE_KEY = 'azimut.scout.bubble';

/**
 * Why Scout is not on: 'absent', 'off', 'restart' or 'broken', and null once it runs and
 * shows a bubble of its own. `failed` holds why a plugin's screen did not start, by id.
 */
export function scoutStands({ list, failed }) {
  const scout = list.find((plugin) => plugin.id === SCOUT);
  if (!scout) return { state: 'absent' };
  const version = scout.version ?? '';
  if (scout.restart) return { state: 'restart', version };
  const why = scout.error || failed[SCOUT];
  if (why) return { state: 'broken', why, version };
  return scout.loaded ? null : { state: 'off', version };
}

const within = (value, room, margin) => Math.max(margin, Math.min(value, room - BUBBLE - margin));

/** The bubble kept in the window. */
export function kept({ left, top }, view, margin = 6) {
  return { left: within(left, view.width, margin), top: within(top, view.height, margin) };
}

/** Where a bubble let go of rests: against the nearest side. */
export function landed({ left, top }, view) {
  return kept({ left: left + BUBBLE / 2 > view.width / 2 ? view.width : 0, top }, view, REST);
}

/** Where it was left, or the bottom right corner. */
export function readPlace(view, storage = localStorage) {
  let saved = null;
  try {
    saved = JSON.parse(storage.getItem(PLACE_KEY) ?? 'null');
  } catch {
    /* unreadable, or a browser that keeps nothing: the corner */
  }
  const from = (value) => (Number.isFinite(value) ? value : REST);
  return kept({ left: view.width - from(saved?.right) - BUBBLE, top: view.height - from(saved?.bottom) - BUBBLE }, view);
}

export function writePlace({ left, top }, view, storage = localStorage) {
  try {
    storage.setItem(PLACE_KEY, JSON.stringify({ right: view.width - left - BUBBLE, bottom: view.height - top - BUBBLE }));
  } catch {
    /* it starts from the corner again next time */
  }
}

/** The card beside it: over or under the bubble, on the side with room. */
export function cardPlace({ left, top }, view, gap = 12) {
  const right = left + BUBBLE / 2 > view.width / 2;
  const low = top + BUBBLE / 2 > view.height / 2;
  return {
    left: right ? 'auto' : `${left}px`,
    right: right ? `${view.width - left - BUBBLE}px` : 'auto',
    top: low ? 'auto' : `${top + BUBBLE + gap}px`,
    bottom: low ? `${view.height - top + gap}px` : 'auto',
    room: Math.max(160, (low ? top : view.height - top - BUBBLE) - gap - 8),
    origin: `${right ? 'calc(100% - 28px)' : '28px'} ${low ? '100%' : '0'}`,
  };
}
