/**
 * Where the lines traced on a frame seen from above meet: a T, a Y, a crossroads, each one the map must hold
 * at the place the frame lies. Read as the engine reads them (engine/landmarks/lines.py `find_junctions`
 * on the frame's pixels, an end within `MEET_SHARE` of the frame's width from another line making a T), so
 * the dots drawn while tracing are the junctions the search scores; after a search its own answer
 * (`result.junctions`) stands.
 *
 * The analyst may say of two lines that they meet or that they only pass (a bridge, a flyover):
 * `[{ a, b, said: 'meet' | 'pass' }]`, by the pair of element ids, so a word survives the lines being
 * edited. Lines meet lines of their kind, and a line named by a tag, a filter or a query meets none (the
 * engine reads it on its own). A junction said to pass is never scored; two lines said to meet are, even where the reading finds
 * no junction, at the end of one nearest the other. An end that nearly reaches another line is offered as a
 * junction that may be (`maybe`), scored only once said. Lines whose ends meet at one place are one meeting of
 * all of them, and a word on it is said of every pair.
 *
 * An end released within reach of another line is laid onto it (`joinedEnds`), so a T drawn is a T read.
 */
import { findJunctions } from '../sketch/line.js';
import { nearestOnPath } from '../sketch/plane.js';
import { namedOf } from '../named.js';

/** An end within this share of the frame's width from another line meets it (engine `MEET_SHARE`). */
export const MEET_SHARE = 0.02;
/** An end this many reaches from another line, but no nearer than one, is offered as a junction that may be. */
export const MAYBE_REACHES = 4;
/** The most words on junctions a search keeps and sends (api/landmarks_above.py `JUNCTIONS_MAX`). */
export const SAID_MAX = 100;
/** Two strokes joined end to end with their arms this near opposite, degrees, are one line going on: no junction. */
export const CONTINUES = 150;
const SAID = new Set(['meet', 'pass']);
const ID = /^[A-Za-z0-9_-]{1,40}$/;

/** A junction's id, as the engine names it: the element ids meeting there, sorted, joined by '+'. */
export const junctionId = (ids) => [...ids].sort().join('+');

/** The analyst's words on junctions as kept: each pair once (the last word standing), ids that read. */
export function cleanSaid(list) {
  const out = new Map();
  for (const one of Array.isArray(list) ? list : []) {
    const [a, b] = [String(one?.a ?? ''), String(one?.b ?? '')];
    if (!ID.test(a) || !ID.test(b) || a === b || !SAID.has(one?.said)) continue;
    const [x, y] = [a, b].sort();
    out.delete(`${x}+${y}`);
    out.set(`${x}+${y}`, { a: x, b: y, said: one.said });
  }
  return [...out.values()].slice(-SAID_MAX);
}

/**
 * The lines a frame's junctions are read from: those switched on, two corners at least, named by nothing
 * more than their kind (a line named by a tag, a filter or a query is read on its own and meets no other).
 */
export const meetsOthers = (one) => one?.form === 'line' && !one.off && (one.trace?.photo?.length ?? 0) >= 2 && !Object.keys(namedOf(one)).length;
const linesOf = (elements) => (elements ?? []).filter(meetsOthers);

const toPixels = (points, frame) => points.map(([u, v]) => [u * frame.width, v * frame.height]);
const toShares = ([x, y], frame) => [Math.round((x / frame.width) * 1e4) / 1e4, Math.round((y / frame.height) * 1e4) / 1e4];

/** Where an end of one line comes nearest the other, in pixels: `{ at, distance }`, the nearer of its two ends. */
function nearestEnd(one, other) {
  let best = null;
  for (const [a, b] of [[one, other], [other, one]]) {
    for (const end of [a[0], a.at(-1)]) {
      const near = nearestOnPath(end, b);
      if (!best || near.distance < best.distance) best = { at: end, distance: near.distance };
    }
  }
  return best;
}

/**
 * The junctions of the lines traced on a frame (`frame` its size in pixels): `[{ id, kind, at, elements,
 * state }]`, `at` in shares of the frame, `state` 'auto' (read so), 'meet' or 'pass' (said), or 'maybe' (an
 * end that nearly reaches another line, scored once said to meet). Lines of one kind meet one another.
 */
export function frameJunctions(elements, frame, said = []) {
  if (!(frame?.width > 0 && frame?.height > 0)) return [];
  const words = new Map(cleanSaid(said).map((one) => [`${one.a}+${one.b}`, one.said]));
  const reach = MEET_SHARE * frame.width;
  const byKind = new Map();
  for (const one of linesOf(elements)) byKind.set(one.kind, [...(byKind.get(one.kind) ?? []), one]);
  const out = [];
  const seen = new Set();
  for (const lines of byKind.values()) {
    if (lines.length < 2) continue;
    const pixels = lines.map((one) => toPixels(one.trace.photo, frame));
    for (const junction of findJunctions(pixels, { reach }).junctions) {
      if (junction.kind === 'end') {
        // one road traced in two strokes goes on where they join: nothing to offer there; an L stays offered
        if (junction.angle >= CONTINUES) seen.add(junctionId(junction.lines.map((i) => lines[i].id)));
        continue;
      }
      const ids = junction.lines.map((i) => lines[i].id).sort();
      const id = junctionId(ids);
      const pair = ids.length === 2 ? words.get(id) : null;
      out.push({ id, kind: junction.kind, at: toShares(junction.at, frame), elements: ids, state: pair ?? 'auto' });
      for (let x = 0; x < ids.length; x += 1) for (let y = x + 1; y < ids.length; y += 1) seen.add(`${ids[x]}+${ids[y]}`);
    }
    // two lines that meet nowhere the reading sees: said to meet, or an end nearly reaching the other
    const pairs = [];
    for (let x = 0; x < lines.length; x += 1) {
      for (let y = x + 1; y < lines.length; y += 1) {
        const id = junctionId([lines[x].id, lines[y].id]);
        if (seen.has(id)) continue;
        const near = nearestEnd(pixels[x], pixels[y]);
        const word = words.get(id);
        if (word !== 'meet' && !(near && near.distance <= MAYBE_REACHES * reach)) continue;
        pairs.push({ at: near.at, elements: id.split('+'), state: word ?? 'maybe' });
      }
    }
    out.push(...meetings(pairs, MAYBE_REACHES * reach, frame));
  }
  return uniqueIds(out);
}

/**
 * The junctions with ids of their own: two lines meeting twice (a winding road crossing a straight one) keep
 * `a+b` for the first, top to bottom then left to right, and `a+b#2` and on for the others. Only the dots
 * read these ids; a word is said of the pair, and a search answers with ids of its own.
 */
function uniqueIds(list) {
  const groups = new Map();
  for (const one of list) groups.set(one.id, [...(groups.get(one.id) ?? []), one]);
  const named = new Map();
  for (const [id, same] of groups) {
    [...same].sort((a, b) => a.at[1] - b.at[1] || a.at[0] - b.at[0]).forEach((one, i) => named.set(one, i ? `${id}#${i + 1}` : id));
  }
  return list.map((one) => ({ ...one, id: named.get(one) }));
}

/**
 * Pairs of lines meeting by their ends, as one meeting of all their lines wherever they share a line and stand
 * within `near` pixels of each other: a lane ending where a track goes on and another leaves is one T of three
 * lines, as the engine reads the words said on its pairs (above_match `trace_of`). A meeting of three lines or
 * more stands at the middle of its pairs, said to meet once every pair is, to pass once any one is.
 */
function meetings(pairs, near, frame) {
  const groups = [];
  for (const pair of pairs) {
    const joins = groups.filter((group) => group.some((one) => one.elements.some((id) => pair.elements.includes(id))
      && Math.hypot(one.at[0] - pair.at[0], one.at[1] - pair.at[1]) <= near));
    const group = [pair, ...joins.flat()];
    for (const gone of joins) groups.splice(groups.indexOf(gone), 1);
    groups.push(group);
  }
  return groups.map((group) => {
    const elements = [...new Set(group.flatMap((one) => one.elements))].sort();
    const states = group.map((one) => one.state);
    const state = states.includes('pass') ? 'pass' : states.includes('maybe') ? 'maybe' : 'meet';
    const at = [0, 1].map((i) => group.reduce((sum, one) => sum + one.at[i], 0) / group.length);
    return { id: junctionId(elements), kind: elements.length > 3 ? 'cross' : 'T', at: toShares(at, frame), elements, state };
  });
}

/** The next word on a junction pressed: one read or said to meet only passes; one that passes, or may be, meets. */
export const nextWord = (state) => (state === 'pass' || state === 'maybe' ? 'meet' : 'pass');

/** The words on junctions with a junction's word set on every pair of its lines. */
export function withWord(said, junction, word) {
  const ids = junction?.elements ?? [];
  if (ids.length < 2) return cleanSaid(said);
  const pairs = [];
  for (let x = 0; x < ids.length; x += 1) for (let y = x + 1; y < ids.length; y += 1) pairs.push({ a: ids[x], b: ids[y], said: word });
  const ours = new Set(pairs.map((one) => junctionId([one.a, one.b])));
  return cleanSaid([...cleanSaid(said).filter((one) => !ours.has(junctionId([one.a, one.b]))), ...pairs]);
}

/** The words the search is asked with: those about lines still traced. */
export function saidFor(said, elements) {
  const ids = new Set((elements ?? []).map((one) => one.id));
  return cleanSaid(said)
    .filter((one) => ids.has(one.a) && ids.has(one.b))
    .slice(-SAID_MAX);
}

/**
 * A line's ends laid onto another line of its kind they stop within reach of (frame shares): the points
 * with each end moved, or the same points when neither is near one. `others` are the frame's other elements.
 */
export function joinedEnds(points, kind, others, frame) {
  if (!(points?.length >= 2) || !(frame?.width > 0 && frame?.height > 0)) return points;
  const reach = MEET_SHARE * frame.width;
  const lines = linesOf(others).filter((one) => one.kind === kind).map((one) => toPixels(one.trace.photo, frame));
  if (!lines.length) return points;
  const out = points.map(([u, v]) => [u, v]);
  for (const index of [0, out.length - 1]) {
    const end = [out[index][0] * frame.width, out[index][1] * frame.height];
    let best = null;
    for (const line of lines) {
      const near = nearestOnPath(end, line);
      if (near.distance <= reach && (!best || near.distance < best.distance)) best = near;
    }
    if (best && best.distance > 0) out[index] = toShares(best.point, frame);
  }
  return out;
}

/** What a junction's dot says on hover: what it is, what the search does with it, what a press does. */
export function junctionTitle(junction) {
  const what = { T: 'A T junction', Y: 'A Y junction', cross: 'A crossroads' }[junction.kind] ?? 'A junction';
  if (junction.state === 'pass') return 'They only pass here: not a junction the map must have · press if they meet';
  if (junction.state === 'maybe') return 'An end nearly meets this line · press if they meet';
  if (junction.state === 'meet') return `${what}, said to meet: the map must have one here · press if they only pass`;
  return `${what}: the map must have one here · press if they only pass`;
}
