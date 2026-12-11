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
 *
 * A result of the second kind ranks places by what the map holds against them
 * first, then by what it finds: each clue at a place is found, against (the map is
 * trusted there and says no), unknown (the map cannot tell), or checked by the
 * analyst on the imagery. Its lines say so ("14 places with nothing against · 5
 * found", "Against: the tower"). A first-kind result, which says nothing against,
 * reads as nothing against, a clue not found as one the map cannot tell.
 */
import { facingLabel } from '../map/turnRing.js';
import { formatDistance } from '../measure.js';
import { clearBestOf, heatFloor, levelLook, LOOKS, tierLook } from './heat.js';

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
  vehicle: 'vehicle',
  empty: 'empty patch',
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
 * Whether a result says what the map holds against each place (the second kind): its levels, its spots
 * or its heat carry `against`.
 */
export function tiered(result) {
  return Boolean(
    (result?.levels ?? []).some((level) => Number.isFinite(level?.against)) ||
      (result?.spots ?? []).some((spot) => Number.isFinite(spot?.against)) ||
      result?.heat?.against
  );
}

/** How many clues the map holds against a place: 0 for one that says nothing of it. */
export const againstOf = (place) => (Number.isFinite(place?.against) ? place.against : 0);

/**
 * The levels, as the heat's legend: `{ key, text, places, look }`, `look` the heat's `{ colour, alpha }`
 * for the places, or null for none drawn. A first-kind result reads most clues first, "12 places match
 * all 5", "340 match 4", saying first when no place matches every clue. A second-kind one reads in the
 * heat's tiers: nothing against by how many are found, one against, then the others not drawn ("14
 * places with nothing against · 5 found", "320 with 1 against", "9,000 others, not drawn").
 */
export function levelLines(result) {
  return tiered(result) ? tierLines(result) : countLines(result);
}

/** How many of the levels' places were read only roughly, the search's budget spent before them (`level.unread`). */
const unreadOf = (levels) => levels.reduce((total, level) => total + (Number(level?.unread) > 0 ? Number(level.unread) : 0), 0);

function countLines(result) {
  const of = Number(result?.of) || 0;
  const levels = (result?.levels ?? [])
    .filter((level) => Number.isFinite(level?.matched) && level.matched >= 1 && level.places > 0)
    .sort((a, b) => b.matched - a.matched);
  const floor = heatFloor(of, levels[0]?.matched ?? 0);
  const lines = [];
  if (of > 1 && levels.length && levels[0].matched < of) lines.push({ key: 'none', places: 0, look: null, text: `No place matches all ${of}` });
  for (const level of levels) {
    const all = level.matched === of;
    const what = of === 1 ? 'the clue' : all ? `all ${of}` : String(level.matched);
    const verb = level.places === 1 ? 'matches' : 'match';
    const who = lines.some((line) => line.places) ? '' : level.places === 1 ? 'place ' : 'places ';
    lines.push({ key: `m${level.matched}`, places: level.places, unread: unreadOf([level]), look: levelLook(level.matched, of, floor), text: `${count(level.places)} ${who}${verb} ${what}` });
  }
  return lines;
}

/** "5 found", "all 5 found", "1 to 3 found". */
function foundWords(low, high, of) {
  if (low === high) return of > 1 && high === of ? `all ${of} found` : `${high} found`;
  return `${low} to ${high} found`;
}

function tierLines(result) {
  const of = Number(result?.of) || 0;
  const levels = (result?.levels ?? []).filter((level) => Number.isFinite(level?.matched) && level.places > 0);
  const best = clearBestOf(levels);
  const lines = [];
  const add = (key, keep, look, words) => {
    const held = levels.filter(keep);
    const places = held.reduce((total, level) => total + level.places, 0);
    if (!places) return;
    const who = lines.some((line) => line.places) ? '' : places === 1 ? ' place' : ' places';
    lines.push({ key, places, unread: unreadOf(held), look, text: `${count(places)}${who} ${words}` });
  };
  const clear = (level) => againstOf(level) === 0;
  if (!best) lines.push({ key: 'none', places: 0, look: null, text: 'No place with nothing against' });
  else {
    add('a0-best', (l) => clear(l) && l.matched === best, tierLook(0, best, best), `with nothing against · ${foundWords(best, best, of)}`);
    if (best > 1) add('a0-next', (l) => clear(l) && l.matched === best - 1, tierLook(0, best - 1, best), `with nothing against · ${foundWords(best - 1, best - 1, of)}`);
    if (best > 2) add('a0-rest', (l) => clear(l) && l.matched >= 1 && l.matched <= best - 2, tierLook(0, 1, best), `with nothing against · ${foundWords(1, best - 2, of)}`);
  }
  add('a1', (l) => againstOf(l) === 1 && l.matched >= 1, tierLook(1, 1, best), 'with 1 against');
  add('rest', (l) => againstOf(l) > 1 || l.matched < 1, null, lines.some((line) => line.places) ? 'others, not drawn' : 'with more against, or nothing found');
  return lines;
}

/**
 * A spot's heading line: "Facing 212° SW · 4 of 5", "Facing 212° SW · 4 of 5 found" for a second-kind spot,
 * "Within 500 m · 4 of 4 found" for a pattern's, which no camera faces.
 */
export function spotTitle(spot) {
  const facing = placeWords(spot);
  return `${facing} · ${spot?.matched ?? 0} of ${spot?.of ?? 0}${Number.isFinite(spot?.against) ? ' found' : ''}`;
}

/** Where a place stands as a line says it: the way it faces, or for a pattern how close its things stand. */
export function placeWords(place) {
  if (Number.isFinite(place?.within_m)) return `Within ${place.within_m < 1000 ? `${Math.round(place.within_m)} m` : `${Math.round(place.within_m / 100) / 10} km`}`;
  return Number.isFinite(place?.heading) ? `Facing ${facingLabel(place.heading)}` : 'Facing any way';
}

/** "the tower", "the tower and the road", "the tower, the road and the field". */
function namesList(names) {
  return names.length < 2 ? (names[0] ?? '') : `${names.slice(0, -1).join(', ')} and ${names.at(-1)}`;
}

/**
 * What the map holds against a spot, in a few words: "Nothing against", "Against: the tower", "Against:
 * the tower and the road", or a count past three names ("4 against"). Empty for a first-kind spot.
 * `said` is what the spot says of each (its clues), `name` how one is named by its id.
 */
export function againstLine(spot, clues = [], { said = spot?.clues, name = (id) => nameOf(id, clues) } = {}) {
  if (!Number.isFinite(spot?.against)) return '';
  if (spot.against <= 0) return 'Nothing against';
  const ids = (said ?? []).filter((one) => one?.state === 'against').map((one) => one.id);
  if (ids.length !== spot.against || ids.length > 3) return `${count(spot.against)} against`;
  return `Against: ${namesList(ids.map(name))}`;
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

/** What a clue can be at a place: found, against, unknown (the map cannot tell), or checked on the imagery. */
export const STATES = ['found', 'against', 'unknown', 'checked'];

/**
 * A clue's state at a place, from what the engine said of it there: its `state`, else found when it is
 * `ok` and unknown when not (a first-kind result holds nothing against).
 */
export function stateOf(said) {
  if (STATES.includes(said?.state)) return said.state;
  return said?.ok ? 'found' : 'unknown';
}

/**
 * A spot's clues one by one, in the search's order: `{ id, name, state, ok, why, origin, at }`, `why`
 * in the analyst's `units` and `origin` the source the map has the thing from ('' when none), `ok`
 * whether it is found or checked. A clue the engine said nothing about is one the map cannot tell.
 */
export function clueLines(spot, clues = [], units = 'metric') {
  const said = new Map((spot?.clues ?? []).map((one) => [one.id, one]));
  const order = (clues ?? []).length ? clues.map((clue) => clue.id) : [...said.keys()];
  return order.map((id) => {
    const one = said.get(id);
    const clue = (clues ?? []).find((c) => c.id === id);
    const state = stateOf(one);
    const ok = state === 'found' || state === 'checked';
    const exact = Number.isFinite(one?.distance_m) ? one.distance_m : null;
    const why = one?.why
      ? inUnits(one.why, units, exact)
      : state === 'checked'
        ? 'Checked on the imagery'
        : ok
          ? 'Found that way'
          : state === 'against'
            ? 'The map holds none there'
            : clue?.seen === false
              ? 'There is some that way'
              : 'Not on the map that way';
    const origin = typeof one?.origin === 'string' ? one.origin.trim() : '';
    return { id, name: capital(nameOf(id, clues)), state, ok, why, origin, at: Array.isArray(one?.at) ? { lat: one.at[0], lon: one.at[1] } : null };
  });
}

/** The most places a top tier may hold, or the share of all places, before it is said not to narrow it yet. */
export const WIDE_PLACES = 1000;
export const WIDE_SHARE = 0.2;

/**
 * Whether the top tier holds too many places to narrow anything yet: over `WIDE_PLACES`, or over
 * `WIDE_SHARE` of every place counted.
 */
export function wideTop(result) {
  const lines = levelLines(result);
  const top = lines.find((line) => line.look && line.places);
  if (!top) return false;
  const all = lines.reduce((sum, line) => sum + (Number(line.places) || 0), 0);
  return top.places > WIDE_PLACES || (all > 0 && top.places / all > WIDE_SHARE && all >= 20);
}

/** Whether a spot is a pattern's: things that stand together within a distance, no camera. */
export const isPatternSpot = (spot) => Number.isFinite(spot?.within_m);

/**
 * A pattern's pairs at a spot, as its card lists them after its things: `{ id, name, state, ok, why }`,
 * "Worship and tower", why in the analyst's `units` or how far apart they stand.
 */
export function pairLines(spot, clues = [], units = 'metric') {
  return (spot?.pairs ?? [])
    .filter((pair) => pair?.a && pair?.b)
    .map((pair, index) => {
      const state = stateOf(pair);
      const apart = Number.isFinite(pair.distance_m) ? `${distanceWords(pair.distance_m, units)} apart` : '';
      const why = pair.why ? inUnits(pair.why, units, pair.distance_m) : apart || (state === 'found' ? 'Near enough' : 'Not near enough');
      return { id: `pair-${index}`, name: `${capital(nameOf(pair.a, clues))} and ${nameOf(pair.b, clues)}`, state, ok: state === 'found' || state === 'checked', why, pair: true };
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

/** The clue a place one short misses. */
export const nearClue = (place) => place?.missing ?? '';

/**
 * What the clue a place one short misses is there: against (the map says no), or unknown (the map cannot
 * tell, or a first-kind result, which says nothing against).
 */
export const nearState = (place) => (place?.state === 'against' ? 'against' : 'unknown');

/**
 * How a place one short is drawn, as the heat draws it: one against is the faint tier; nothing against,
 * the tier of `of - 1` found (`clearBest` the most found with nothing against); a first-kind place, one
 * short of all.
 */
export function nearLook(place, { of = 0, clearBest = 0, tiers = false } = {}) {
  if (nearState(place) === 'against') return LOOKS[3];
  if (!tiers) return LOOKS[1];
  return tierLook(0, Math.max(1, of - 1), clearBest || of - 1) ?? LOOKS[1];
}

/**
 * The places one clue short (`all_but_one`), grouped by the clue they miss and what it is there, those
 * with nothing against first, then the group with the most places: `{ key, missing, state, text, places:
 * [{ place, index }] }`, `index` the place's in `all_but_one`.
 */
export function allButOneGroups(result, clues = []) {
  const groups = new Map();
  for (const [index, place] of (result?.all_but_one ?? []).entries()) {
    if (!place) continue;
    const key = `${nearClue(place)}|${place.state ?? ''}`;
    if (!groups.has(key)) groups.set(key, { key, missing: nearClue(place), state: place.state ?? null, places: [] });
    groups.get(key).places.push({ place, index });
  }
  const text = ({ missing, state }) => {
    const name = nameOf(missing, clues);
    if (state === 'against') return `Only ${name} against: check it on the imagery`;
    if (state === 'unknown') return `All but ${name}, not on the map here: check it on the imagery`;
    return `Matches all but ${name}: check that one`;
  };
  return [...groups.values()]
    .sort((a, b) => (a.state === 'against') - (b.state === 'against') || b.places.length - a.places.length)
    .map((group) => ({ ...group, text: text(group) }));
}

/** A place one short, as its mark on the map says it: "Only the tower against", "Matches all but the tower". */
export function nearTip(place, clues = []) {
  const name = nameOf(nearClue(place), clues);
  if (place?.state === 'against') return `Only ${name} against`;
  if (place?.state === 'unknown') return `All but ${name}, not on the map here`;
  return `Matches all but ${name}`;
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
  return `Mirrored, ${many} ${label}, against ${count(places)} as drawn.`;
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

/**
 * A heat cell under the pointer: "4 of 5 here · facing 212° SW"; for a second-kind result, "Nothing
 * against · 4 of 5 found here", "1 against · 3 of 5 found here".
 */
export function cellLine(cell, of) {
  if (!cell) return '';
  const facing = Number.isFinite(cell.heading) ? ` · facing ${facingLabel(cell.heading)}` : '';
  if (!Number.isFinite(cell.against)) return `${cell.matched} of ${of} here${facing}`;
  const against = cell.against ? `${cell.against} against` : 'Nothing against';
  return `${against} · ${cell.matched} of ${of} found here${facing}`;
}

/** The analyst's own looks the score counted: "Your 3 checks on the imagery are counted." */
export function checksLine(used) {
  const n = Math.round(Number(used) || 0);
  if (n <= 0) return '';
  return n === 1 ? 'Your check on the imagery is counted.' : `Your ${count(n)} checks on the imagery are counted.`;
}

/** A coverage tile's reading: how many of the buildings known there OpenStreetMap holds. */
export function coverageTip(tile) {
  const all = Number(tile?.all);
  const share = Number(tile?.share);
  if (!Number.isFinite(all) || all <= 0 || !Number.isFinite(share)) return 'No buildings known here';
  return `OpenStreetMap holds ${Math.round(Math.min(1, Math.max(0, share)) * 100)}% of the ${count(all)} buildings known here`;
}
