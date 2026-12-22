/**
 * When the tip card asks (components/SupportAsk.svelte): once a version at most,
 * a moment after a piece of work is finished, from the third day Azimut is used.
 * Never on a day the update pop-up or What's new showed, never twice a day, and for
 * a year after Support was pressed, nothing. It has no switch, on purpose.
 *
 * What it remembers is `support_ask` in settings.json:
 * `{ days, last_day, asked, asked_day, quiet_day, quiet_until }`. Days are the
 * browser's own local dates, `YYYY-MM-DD`, and compare as text. Every function here
 * is pure and hands back a new memory, or the one it was given when nothing changes.
 */

/** The day of use the card first may ask on. */
export const DAYS_BEFORE_ASKING = 3;

/** How long Support keeps the card away. */
export const QUIET_DAYS_AFTER_SUPPORT = 365;

/** Long enough for the saved or written toast to be read first. */
export const ASK_DELAY_MS = 1600;

/** How long the card lets presses through as it comes: one already on its way to a
 *  button under it lands there, not on Support or Later. */
export const ARM_MS = 700;

/** How long the card waits for an answer before it goes home by itself, as Later does. */
export const STAY_MS = 20_000;

/** How long the thanks stays before the card goes home. */
export const THANKS_MS = 2300;

const FRESH = Object.freeze({
  days: 0,
  last_day: '',
  asked: '',
  asked_day: '',
  quiet_day: '',
  quiet_until: '',
});

const DAY = /^\d{4}-\d{2}-\d{2}$/;

/** A memory with every field in its shape, whatever was handed in. */
export function normalizeAsk(memory) {
  const m = memory && typeof memory === 'object' ? memory : {};
  const day = (value) => (typeof value === 'string' && DAY.test(value) ? value : '');
  return {
    days: Number.isInteger(m.days) && m.days > 0 ? m.days : 0,
    last_day: day(m.last_day),
    asked: typeof m.asked === 'string' ? m.asked.slice(0, 64) : '',
    asked_day: day(m.asked_day),
    quiet_day: day(m.quiet_day),
    quiet_until: day(m.quiet_until),
  };
}

/** The local date of `now`, as the memory keeps days. */
export function localDay(now = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
}

/** `day` moved on by `count` days, counted on the calendar. */
export function addDays(day, count) {
  const [y, m, d] = day.split('-').map(Number);
  return localDay(new Date(y, m - 1, d + count));
}

/** Azimut was opened on `day`: one more day of use, the first time that day. */
export function countDay(memory, day) {
  const m = normalizeAsk(memory);
  if (m.last_day === day) return memory;
  return { ...m, days: Math.min(m.days + 1, 1_000_000), last_day: day };
}

/** The update pop-up or What's new showed on `day`, so the card keeps away that day. */
export function quietOn(memory, day) {
  const m = normalizeAsk(memory);
  if (m.quiet_day === day) return memory;
  return { ...m, quiet_day: day };
}

/** Whether the card may ask now, `version` being the running Azimut. */
export function mayAsk(memory, { version, day }) {
  if (!version || !day) return false;
  const m = normalizeAsk(memory);
  if (m.days < DAYS_BEFORE_ASKING) return false;
  if (m.asked === version || m.asked_day === day) return false;
  if (m.quiet_day === day) return false;
  if (m.quiet_until && day < m.quiet_until) return false;
  return true;
}

/** The card is showing: it has asked for this version, today. */
export function askedOn(memory, { version, day }) {
  return { ...normalizeAsk(memory), asked: version, asked_day: day };
}

/** Support was pressed on `day`: a year without the card. */
export function supportedOn(memory, day) {
  return { ...normalizeAsk(memory), quiet_until: addDays(day, QUIET_DAYS_AFTER_SUPPORT) };
}
