/**
 * What a Landmarks result says, in words.
 *
 * A result ranks places by how many of the clues they match, k of n, never by a
 * probability: a count is what the search can stand behind, and the analyst reads
 * the rest off the imagery. So every line here is a count, a clue by its name, or
 * where to look next: the levels ("12 places match all 5"), a spot's heading and
 * its clues one by one with why and where the map has them from, what holds it up
 * ("Without the tower, it falls to 40th"), the places one clue short and which clue
 * that is, the clues that line up from most places, the mirrored run, where the map
 * is thin, the clues said for sure that ruled ground out, and the sources it ran
 * without. Distances read in the analyst's units.
 */
import { facingLabel } from '../map/turnRing.js';
import { formatDistance } from '../measure.js';

/** A kind, as a sentence names it. */
export const KIND_NOUNS = {
  road: 'road',
  rail: 'railway',
  water: 'water',
  buildings: 'buildings',
  trees: 'trees',
  field: 'field',
  worship: 'place of worship',
  tower: 'tower',
};

const ORDINALS = ['first', 'second', 'third', 'fourth', 'fifth', 'sixth', 'seventh', 'eighth', 'ninth', 'tenth'];

const count = (n) => Math.round(Number(n) || 0).toLocaleString('en-US');

/** "1st", "2nd", "3rd", "11th", "40th". */
export function rankWord(n) {
  const value = Math.round(Number(n));
  if (!Number.isFinite(value) || value < 1) return '';
  const tens = value % 100;
  const suffix = tens >= 11 && tens <= 13 ? 'th' : ({ 1: 'st', 2: 'nd', 3: 'rd' }[value % 10] ?? 'th');
  return `${value.toLocaleString('en-US')}${suffix}`;
}

/** The first letter up: a name opening a sentence. */
export const capital = (text) => (text ? text[0].toUpperCase() + text.slice(1) : '');

/**
 * A clue by name, "the tower": its kind, told apart by its order when two clues share a kind ("the
 * second tower"). `clues` is every clue of the search.
 */
export function clueName(clue, clues = []) {
  if (!clue) return 'a clue';
  const noun = KIND_NOUNS[clue.kind] ?? clue.kind ?? 'clue';
  const same = (clues ?? []).filter((one) => one?.kind === clue.kind);
  const index = same.findIndex((one) => one.id === clue.id);
  if (same.length < 2 || index < 0) return `the ${noun}`;
  return index < ORDINALS.length ? `the ${ORDINALS[index]} ${noun}` : `${noun} ${index + 1}`;
}

/** A clue's name by its id, the id itself when the clue has gone. */
export function nameOf(id, clues = []) {
  const clue = (clues ?? []).find((one) => one?.id === id);
  return clue ? clueName(clue, clues) : `clue ${id}`;
}

/**
 * The levels, most clues first: "12 places match all 5", "340 match 4". When no place matches every
 * clue, the first line says so before the best level.
 */
export function levelLines(result) {
  const of = Number(result?.of) || 0;
  const levels = (result?.levels ?? [])
    .filter((level) => Number.isFinite(level?.matched) && level.matched >= 1 && level.places > 0)
    .sort((a, b) => b.matched - a.matched);
  const lines = [];
  if (of > 1 && levels.length && levels[0].matched < of) lines.push({ matched: of, places: 0, text: `No place matches all ${of}` });
  for (const level of levels) {
    const all = level.matched === of;
    const what = of === 1 ? 'the clue' : all ? `all ${of}` : String(level.matched);
    const verb = level.places === 1 ? 'matches' : 'match';
    const first = !lines.length || (lines.length === 1 && lines[0].places === 0);
    const who = first ? (level.places === 1 ? 'place ' : 'places ') : '';
    lines.push({ matched: level.matched, places: level.places, text: `${count(level.places)} ${who}${verb} ${what}` });
  }
  return lines;
}

/** A spot's heading line: "Facing 212° SW · 4 of 5". */
export function spotTitle(spot) {
  const facing = Number.isFinite(spot?.heading) ? `Facing ${facingLabel(spot.heading)}` : 'Facing any way';
  return `${facing} · ${spot?.matched ?? 0} of ${spot?.of ?? 0}`;
}

/**
 * A distance as the lines say it, in the analyst's units: "640 m", "1.2 km" and "12 km" as the engine
 * writes them; in feet under a quarter mile, else miles; nautical miles at sea.
 */
export function distanceWords(metres, units = 'metric') {
  const m = Number(metres);
  if (!Number.isFinite(m) || m < 0) return '';
  if (units === 'imperial') {
    const feet = m * 3.28084;
    if (feet < 1320) return `${Math.max(10, Math.round(feet / 10) * 10).toLocaleString('en-US')} ft`;
    const miles = feet / 5280;
    return miles < 10 ? `${miles.toFixed(1)} mi` : `${Math.round(miles)} mi`;
  }
  if (units === 'nautical') return formatDistance(m, 'nautical');
  if (m < 1000) return `${Math.max(10, Math.round(m / 10) * 10)} m`;
  const km = m / 1000;
  return km >= 10 || Math.abs(km - Math.round(km)) < 0.05 ? `${Math.round(km)} km` : `${km.toFixed(1)} km`;
}

/** A distance the engine wrote: "640 m", "1.2 km". */
const WRITTEN = /(\d+(?:\.\d+)?) (km|m)\b/g;

/**
 * The engine's line in the analyst's units: as written in metric, else each distance said again, the
 * first from the exact one found (`exact`, metres) when there is one.
 */
export function inUnits(why, units = 'metric', exact = null) {
  if (!why || units === 'metric') return why ?? '';
  let first = true;
  return why.replace(WRITTEN, (_, value, unit) => {
    const metres = first && Number.isFinite(exact) ? exact : Number(value) * (unit === 'km' ? 1000 : 1);
    first = false;
    return distanceWords(metres, units);
  });
}

/**
 * A spot's clues one by one, in the search's order: `{ id, name, ok, why, origin, at }`, `why` in the
 * analyst's `units` and `origin` the source the map has the thing from ('' when none). A clue the
 * engine said nothing about is one it did not find that way.
 */
export function clueLines(spot, clues = [], units = 'metric') {
  const said = new Map((spot?.clues ?? []).map((one) => [one.id, one]));
  const order = (clues ?? []).length ? clues.map((clue) => clue.id) : [...said.keys()];
  return order.map((id) => {
    const one = said.get(id);
    const clue = (clues ?? []).find((c) => c.id === id);
    const ok = Boolean(one?.ok);
    const exact = Number.isFinite(one?.distance_m) ? one.distance_m : null;
    const why = one?.why
      ? inUnits(one.why, units, exact)
      : ok
        ? 'Found that way'
        : clue?.seen === false
          ? 'There is some that way'
          : 'Not on the map that way';
    const origin = typeof one?.origin === 'string' ? one.origin.trim() : '';
    return { id, name: capital(nameOf(id, clues)), ok, why, origin, at: Array.isArray(one?.at) ? { lat: one.at[0], lon: one.at[1] } : null };
  });
}

/**
 * What holds a spot up, at `rank` (1 for the first): a line per clue it would fall far without (past
 * twice its rank, and more than two places), the hardest fall first, "Without the tower, it falls to
 * 40th". When none moves it that far, it holds without any one of them.
 */
export function holdLines(spot, rank, clues = [], most = 3) {
  const holds = (spot?.holds ?? []).filter((hold) => hold && hold.id != null);
  if (!holds.length) return [];
  const falls = holds
    .map((hold) => ({ ...hold, to: Number.isFinite(hold.rank_without) && hold.rank_without > 0 ? hold.rank_without : null }))
    .filter((hold) => hold.to === null || hold.to > Math.max(rank + 2, rank * 2))
    .sort((a, b) => (b.to ?? Infinity) - (a.to ?? Infinity));
  if (!falls.length) return ['It holds without any one clue.'];
  return falls.slice(0, most).map((hold) => {
    const name = nameOf(hold.id, clues);
    return hold.to === null ? `Without ${name}, it drops out.` : `Without ${name}, it falls to ${rankWord(hold.to)}.`;
  });
}

/**
 * The places one clue short, grouped by the clue they miss, the group with the most places first:
 * `{ missing, text, places: [{ place, index }] }`, `index` the place's in `all_but_one`.
 */
export function allButOneGroups(result, clues = []) {
  const groups = new Map();
  for (const [index, place] of (result?.all_but_one ?? []).entries()) {
    if (!place) continue;
    const key = place.missing ?? '';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push({ place, index });
  }
  return [...groups.entries()]
    .sort((a, b) => b[1].length - a[1].length)
    .map(([missing, places]) => ({ missing, text: `Matches all but ${nameOf(missing, clues)}: check that one`, places }));
}

/**
 * The mirrored run against the real one, as the engine weighs it (engine/landmarks/explain.py
 * `mirror`): the most clues any place matches (`top`), how many places do (`places`), and how many
 * match as many once the clues are mirrored (`mirrored`).
 */
function mirrorCounts(result) {
  const live = (result?.levels ?? []).filter((level) => Number.isFinite(level?.matched) && level.matched >= 1 && level.places > 0);
  const top = Math.max(0, ...live.map((level) => level.matched));
  const places = top ? (live.find((level) => level.matched === top)?.places ?? 0) : 0;
  const mirrored = top
    ? (result?.mirror?.levels ?? []).filter((level) => level?.matched >= top).reduce((sum, level) => sum + (Number(level.places) || 0), 0)
    : 0;
  return { top, places, mirrored };
}

/**
 * The mirrored run's line: the engine's own words, and nothing when it said none (no place matched
 * anything, so a mirror has nothing to tell apart). Worked out the engine's way only when it sent no
 * words at all.
 */
export function mirrorLine(result) {
  const mirror = result?.mirror;
  if (!mirror) return '';
  if (typeof mirror.says === 'string') return mirror.says.trim();
  const of = Number(result?.of) || 0;
  const { top, places, mirrored } = mirrorCounts(result);
  if (!of || !top || !places) return '';
  const label = top === of ? `all ${of}` : `${top} of ${of}`;
  if (!mirrored) return `Mirrored, no place matches ${label}: these landmarks tell places apart.`;
  const many = mirrored === 1 ? '1 place matches' : `${count(mirrored)} places match`;
  if (2 * mirrored >= places) return `Mirrored, ${many} ${label}: these landmarks don't tell places apart.`;
  return `Mirrored, ${many} ${label}, against ${count(places)} as clicked.`;
}

/**
 * Whether the mirrored run did about as well as the real one (half as many places or more at the
 * best level): the clues then say little about where, and the line is a warning. Never when no place
 * matched anything.
 */
export function mirrorWarns(result) {
  if (!result?.mirror?.levels?.length) return false;
  const { top, places, mirrored } = mirrorCounts(result);
  return top > 0 && places > 0 && 2 * mirrored >= places;
}

/** The engine's own sentences in a list of `{says}`, blanks dropped. */
function saidLines(list) {
  return (list ?? [])
    .map((one) => (typeof one?.says === 'string' ? one.says.trim() : ''))
    .filter(Boolean);
}

/** The clues that line up from most places, so tell little here, in the engine's words. */
export function weakLines(result) {
  return saidLines(result?.weak);
}

/** The clues of a kind the area's map data was loaded without, so not searched: "Towers weren't loaded…". */
export function unloadedLines(result) {
  return saidLines(result?.unloaded);
}

/** A clue said for sure that ruled ground out: "The water rules out 1,200 places". */
export function ruledOutLines(result, clues = []) {
  return (result?.ruled_out ?? [])
    .filter((one) => one && one.places > 0)
    .map((one) => `${capital(nameOf(one.id, clues))}, said for sure, rules out ${count(one.places)} ${one.places === 1 ? 'place' : 'places'}.`);
}

/** The sources the search ran without, in one sentence, or ''. */
export function missingLine(missing) {
  const list = (missing ?? []).filter((one) => typeof one === 'string' && one.trim()).map((one) => one.trim());
  if (!list.length) return '';
  const names = list.length === 1 ? list[0] : `${list.slice(0, -1).join(', ')} and ${list.at(-1)}`;
  return `Ran without ${names}, which could not be read.`;
}

/** How long the search took: "Scored in 2.1 s". */
export function tookLine(seconds) {
  if (seconds === null || seconds === undefined || seconds === '') return '';
  const s = Number(seconds);
  if (!Number.isFinite(s) || s < 0) return '';
  return s < 10 ? `Scored in ${s.toFixed(1)} s` : `Scored in ${Math.round(s)} s`;
}

/** The credits the sources ask for, on one line. */
export function creditsLine(credits) {
  return (credits ?? []).filter((one) => typeof one === 'string' && one.trim()).join(' · ');
}

/** A heat cell under the pointer: "4 of 5 here · facing 212° SW". */
export function cellLine(cell, of) {
  if (!cell) return '';
  const facing = Number.isFinite(cell.heading) ? ` · facing ${facingLabel(cell.heading)}` : '';
  return `${cell.matched} of ${of} here${facing}`;
}

/** A coverage tile's reading: how many of the buildings known there OpenStreetMap holds. */
export function coverageTip(tile) {
  const all = Number(tile?.all);
  const share = Number(tile?.share);
  if (!Number.isFinite(all) || all <= 0 || !Number.isFinite(share)) return 'No buildings known here';
  return `OpenStreetMap holds ${Math.round(Math.min(1, Math.max(0, share)) * 100)}% of the ${count(all)} buildings known here`;
}
