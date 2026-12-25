import { describe, expect, it } from 'vitest';
import { apartWords, kmBetween, tooFarApart } from './apart.js';
import { dayOf, readFacts } from './day.js';

// one degree of latitude is 111 km: `north(36)` is 36 km up the meridian
const north = (km) => ({ lat: 48 + km / 111.195, lon: 37 });
const seen = (id, km, raw, more = {}) => ({ id, states: 'seen-at', about: 'ilen', at: id, when: { raw, start: raw.slice(0, 10), end: null }, cites: [], contradicts: [], status: 'confirmed', km, ...more });
const facts = (...rows) => readFacts({
  entities: Object.fromEntries(rows.map((row) => [row.at, { id: row.at, type: 'place', label: row.at, point: row.km === null ? null : north(row.km) }])), links: [], statements: rows, sources: {},
});
const pairs = (...rows) => tooFarApart(facts(...rows), 'ilen').map((pair) => [pair.one, pair.other, pair.minutes, Math.round(pair.km)]);

describe('two sightings too far apart', () => {
  it('is what no road joins in the time between them', () => {
    expect(pairs(seen('a', 0, '2026-03-14T09:10'), seen('b', 36, '2026-03-14T09:22'))).toEqual([['a', 'b', 12, 36]]);
    // 150 km/h: 36 km take a quarter of an hour, the minute each was noted in included
    expect(pairs(seen('a', 0, '2026-03-14T09:10'), seen('b', 36, '2026-03-14T09:24'))).toEqual([]);
    expect(pairs(seen('b', 36, '2026-03-14T09:22'), seen('a', 0, '2026-03-14T09:10'))).toEqual([['a', 'b', 12, 36]]);
  });

  it('allows a flight once there was time for one', () => {
    expect(pairs(seen('a', 0, '2026-03-14T06:00'), seen('b', 2000, '2026-03-14T09:30'))).toEqual([]);
    expect(pairs(seen('a', 0, '2026-03-14T06:00'), seen('b', 4000, '2026-03-14T09:30'))).toHaveLength(1);
    expect(pairs(seen('a', 0, '2026-03-14T06:00'), seen('b', 600, '2026-03-14T08:30'))).toHaveLength(1);
  });

  it('takes a day for all its hours, and hours written with their zones for one clock', () => {
    expect(pairs(seen('a', 0, '2026-03-14'), seen('b', 900, '2026-03-14'))).toEqual([]);
    expect(pairs(seen('a', 0, '2026-03-14T09:10+02:00'), seen('b', 100, '2026-03-14T08:10+01:00'))).toHaveLength(1);
    // one hour with a zone and one without are not two hours of one clock
    expect(pairs(seen('a', 0, '2026-03-14T09:10Z'), seen('b', 900, '2026-03-14T09:22'))).toEqual([]);
  });

  it('asks nothing of a place nobody placed, of one place named twice, or of what is settled', () => {
    expect(pairs(seen('a', null, '2026-03-14T09:10'), seen('b', 36, '2026-03-14T09:22'))).toEqual([]);
    expect(pairs(seen('a', 0, '2026-03-14T09:10'), seen('b', 1.5, '2026-03-14T09:10'))).toEqual([]);
    expect(pairs(seen('a', 0, '2026-03-14T09:10', { contradicts: ['b'] }), seen('b', 36, '2026-03-14T09:22'))).toEqual([]);
    const both = facts(seen('a', 0, '2026-03-14T09:10'), seen('b', 36, '2026-03-14T09:22'));
    expect(tooFarApart(both, 'ilen', { told: ['a b'] })).toEqual([]);
    expect(tooFarApart(both, 'ilen', { until: dayOf('2026-03-13') })).toEqual([]);
  });

  it('is said as two facts', () => {
    expect(apartWords({ minutes: 12, km: 36.2 })).toBe('twelve minutes and 36 km apart');
    expect(apartWords({ minutes: 1, km: 4.26 })).toBe('one minute and 4.3 km apart');
    expect(apartWords({ minutes: 95, km: 1400 })).toBe('one hour 35 min and 1,400 km apart');
    expect(apartWords({ minutes: 0, km: 36 })).toBe('at the same minute, 36 km apart');
  });

  it('measures as the crow flies', () => {
    expect(kmBetween({ lat: 0, lon: 179.5 }, { lat: 0, lon: -179.5 })).toBeCloseTo(111.2, 0);
  });
});
