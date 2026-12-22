import { describe, expect, it } from 'vitest';
import {
  DAYS_BEFORE_ASKING,
  QUIET_DAYS_AFTER_SUPPORT,
  addDays,
  askedOn,
  countDay,
  localDay,
  mayAsk,
  normalizeAsk,
  quietOn,
  supportedOn,
} from './supportAsk.js';

const V = '0.3.5';

/** A memory past the first days, never asked. */
function used(days = DAYS_BEFORE_ASKING) {
  return { ...normalizeAsk({}), days, last_day: '2026-12-20' };
}

describe('the days Azimut is used', () => {
  it('counts a day once, however often the app opens on it', () => {
    let m = normalizeAsk({});
    m = countDay(m, '2026-12-20');
    const again = countDay(m, '2026-12-20');
    expect(again).toBe(m);
    m = countDay(m, '2026-12-21');
    expect(m).toMatchObject({ days: 2, last_day: '2026-12-21' });
  });

  it('reads a memory from an older or broken file as a fresh one', () => {
    expect(normalizeAsk(null)).toEqual(normalizeAsk({}));
    expect(normalizeAsk({ days: -3, last_day: '21/12/2026', asked: 7 })).toEqual(normalizeAsk({}));
    expect(countDay(undefined, '2026-12-22')).toMatchObject({ days: 1, last_day: '2026-12-22' });
  });

  it('keeps the local date, not the UTC one', () => {
    expect(localDay(new Date(2026, 0, 5, 23, 59))).toBe('2026-01-05');
    expect(localDay(new Date(2026, 11, 31, 0, 1))).toBe('2026-12-31');
  });

  it('moves days on the calendar, across months, years and leap days', () => {
    expect(addDays('2026-12-22', 10)).toBe('2027-01-01');
    expect(addDays('2028-02-28', 1)).toBe('2028-02-29');
    expect(addDays('2026-12-22', QUIET_DAYS_AFTER_SUPPORT)).toBe('2027-12-22');
  });
});

describe('when the card may ask', () => {
  const now = { version: V, day: '2026-12-22' };

  it('waits for the third day of use', () => {
    expect(DAYS_BEFORE_ASKING).toBe(3);
    expect(mayAsk(used(2), now)).toBe(false);
    expect(mayAsk(used(3), now)).toBe(true);
  });

  it('asks once a version', () => {
    const asked = askedOn(used(), now);
    expect(asked).toMatchObject({ asked: V, asked_day: '2026-12-22' });
    expect(mayAsk(asked, { version: V, day: '2026-12-30' })).toBe(false);
    expect(mayAsk(asked, { version: '0.3.6', day: '2026-12-30' })).toBe(true);
  });

  it('never twice a day, even across an update', () => {
    const asked = askedOn(used(), now);
    expect(mayAsk(asked, { version: '0.3.6', day: '2026-12-22' })).toBe(false);
  });

  it("keeps away on the day the update pop-up or What's new showed", () => {
    const quiet = quietOn(used(), '2026-12-22');
    expect(quietOn(quiet, '2026-12-22')).toBe(quiet);
    expect(mayAsk(quiet, now)).toBe(false);
    expect(mayAsk(quiet, { version: V, day: '2026-12-23' })).toBe(true);
  });

  it('keeps away for a year after Support', () => {
    const supported = supportedOn(askedOn(used(), now), '2026-12-22');
    expect(supported.quiet_until).toBe('2027-12-22');
    expect(mayAsk(supported, { version: '0.3.9', day: '2027-12-21' })).toBe(false);
    expect(mayAsk(supported, { version: '0.3.9', day: '2027-12-22' })).toBe(true);
  });

  it('never asks without a version or a day', () => {
    expect(mayAsk(used(), { version: '', day: '2026-12-22' })).toBe(false);
    expect(mayAsk(used(), { version: V, day: '' })).toBe(false);
  });
});
