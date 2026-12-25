/**
 * Two sightings of one thing further apart than the time between them lets anybody travel.
 *
 * Read from the hours and the places as they were filed, and only ever said as two facts,
 * "twelve minutes and 36 km apart": which of the two holds is the analyst's to say.
 */
import { sightingsOf } from './day.js';

/** On a road in an afternoon, then in the air: km/h nobody beats, the longest wait included. */
const BY_ROAD = 150;
const BY_AIR = 900;
/** Hours after which it may have been a flight. */
const FLIGHT = 3;
/** Under this many km two places may be one, named twice. */
const SAME_PLACE = 2;

const HOUR = 3600000;
const END = /^(\d{4}-\d{2}-\d{2})(?:T(\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?(Z|[+-]\d{2}:\d{2})?)?$/;

/** One end of a stored date as the first and the last moment it may mean: `{ from, to, zoned }`. */
function momentOf(text, last) {
  const at = END.exec(text.replace(/[~?%]/g, ''));
  if (!at) return null;
  const [, day, hour, minute, zone] = at;
  const time = Date.parse(`${day}T${hour ?? '00'}:${minute ?? '00'}:00${!zone || zone === 'Z' ? 'Z' : zone}`);
  if (!Number.isFinite(time)) return null;
  return { time: last ? time + (hour ? 60000 : 24 * HOUR) : time, zoned: Boolean(zone) };
}
/** The moments between which a sighting was, null when its date is no day at all. */
function windowOf(raw) {
  const [first, last = first] = String(raw ?? '').split('/');
  const from = momentOf(first, false);
  const to = momentOf(last, true);
  return from && to ? { from: from.time, to: to.time, zoned: from.zoned && to.zoned } : null;
}

const radians = (degrees) => (degrees * Math.PI) / 180;
/** Kilometres between two points, as the crow flies. */
export function kmBetween(a, b) {
  const half = (one, other) => Math.sin(radians(other - one) / 2) ** 2;
  const h = half(a.lat, b.lat) + Math.cos(radians(a.lat)) * Math.cos(radians(b.lat)) * half(a.lon, b.lon);
  return 2 * 6371 * Math.asin(Math.min(1, Math.sqrt(h)));
}

/** How the wall keeps "cannot tell yet" (`spec.show.apart`), whichever of the two came first. */
export const apartKey = (one, other) => [one, other].sort().join(' ');

/**
 * Each sighting of a thing beside the next one, where no road and no flight joins them in the time:
 * `[{ key, who, one, other, minutes, km }]`, `one` the earlier. Two that contradict each other
 * already, and the pairs in `told`, are left alone.
 */
export function tooFarApart(facts, who, { until = Infinity, told = [] } = {}) {
  const seen = sightingsOf(facts, who).filter((row) => row.day !== null && row.day <= until)
    .map((row) => ({ ...row, point: facts.scene.entities[row.target]?.point ?? null, window: windowOf(row.raw) }))
    .filter((row) => row.point && row.window).sort((a, b) => a.window.from - b.window.from || a.window.to - b.window.to);
  const out = [];
  for (const [i, other] of seen.entries()) {
    const one = seen[i - 1];
    if (!one || one.window.zoned !== other.window.zoned) continue;
    const key = apartKey(one.statement, other.statement);
    if (told.includes(key) || (facts.against.get(one.statement) ?? []).some((row) => row.statement === other.statement)) continue;
    const km = kmBetween(one.point, other.point);
    const hours = (other.window.to - one.window.from) / HOUR;
    if (km < SAME_PLACE || km <= hours * (hours < FLIGHT ? BY_ROAD : BY_AIR)) continue;
    out.push({ key, who, one: one.statement, other: other.statement, minutes: Math.max(0, Math.round((other.window.from - one.window.from) / 60000)), km });
  }
  return out;
}

const COUNTS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten', 'eleven', 'twelve'];
const so = (count, one) => `${COUNTS[count] ?? count} ${count === 1 ? one : `${one}s`}`;
/** "twelve minutes and 36 km apart". */
export function apartWords({ minutes, km }) {
  const hours = Math.floor(minutes / 60);
  const rest = minutes % 60;
  const time = !minutes ? 'at the same minute' : !hours ? so(rest, 'minute') : rest ? `${so(hours, 'hour')} ${rest} min` : so(hours, 'hour');
  return `${time}${minutes ? ' and' : ','} ${km < 10 ? km.toFixed(1) : Math.round(km).toLocaleString('en-GB')} km apart`;
}
