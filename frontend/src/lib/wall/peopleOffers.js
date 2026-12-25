/**
 * What the small menu of a new tie shows: the readings the case knows for these two, those that
 * answer what is being typed, and what the typed words would be kept as.
 */
import { entityLabel, entityTypes } from '../entityTypes.svelte.js';
import { readings, readWords } from './peopleWords.js';

/** Between a card and a theory or a note, whose lines are only the wall's. */
export const WALL_LINES = Object.freeze([
  { id: 'pro', words: 'speaks for', side: 1 },
  { id: 'con', words: 'speaks against', side: -1 },
  { id: 'line', words: 'a plain line', side: 0 },
]);

/** The words of a tie between two cards that may be one. The card of that tie offers to make them one. */
export const MAYBE_SAME = 'maybe the same as';

/** The two last rows between two cards of one type: one and the same, or perhaps. */
function sameRows(from, to, tied) {
  if (from.type !== to.type || !entityTypes().find((entry) => entry.type === from.type)?.mergeable) return [];
  const what = entityLabel(from.type).toLowerCase();
  return [
    { id: 'same', words: `is the same ${what}`, kind: 'merge', title: 'Make the two cards one, with everything tied to either. Undo takes it back' },
    tied && { id: 'maybe', words: `may be the same ${what}`, type: 'associated-with', direction: 'out', nature: MAYBE_SAME, confidence: 1, dated: true, title: 'A possible tie, whose card can make them one later' },
  ].filter(Boolean);
}

/** Whether that reading is already said between the two: `ties` are those drawn or known between them. */
const said = (reading, from, to, ties) => ties.find((tie) => tie.type === reading.type && !tie.past
  && (reading.states === 'based-at' ? (tie.own ?? null) === reading.nature : !reading.nature && !reading.moment)
  && (reading.direction === 'in' ? tie.from === to.id && tie.to === from.id : tie.from === from.id && tie.to === to.id));

/**
 * `{ rows, own }`: the readings to press, each with the tie that says it already as `held`, and
 * what the typed words mean when no row is them. The row they do mean comes first and keeps them
 * as `typed`. `same` offers to make two cards of a type one.
 */
export function tieOffers({ from, to, text = '', ties = [], loose = false, same = false }) {
  const typed = text.trim().toLowerCase();
  const fits = (words) => !typed || words.toLowerCase().includes(typed);
  if (loose) {
    return { rows: WALL_LINES.filter((line) => fits(line.words)), own: typed ? { kind: 'wall', words: text.trim(), side: 0 } : null };
  }
  const all = readings(from, to).map((reading) => ({ ...reading, held: said(reading, from, to, ties) ?? null }));
  const own = typed ? readWords(text, from, to) : null;
  // "works for" is "is a member of": the row it means leads, whatever its words, and keeps those typed
  const at = !own?.meant ? -1 : all.findIndex((row) => (own.way ? row.way === own.way : row.type === own.type && row.direction === own.direction && !row.nature));
  const meant = at < 0 ? null : { ...all[at], nature: own.nature, typed: own.way ? null : own.nature };
  if (meant) all[at] = meant;
  const rows = all.filter((row) => row === meant || fits(row.words));
  if (meant) rows.sort((a, b) => Number(b === meant) - Number(a === meant));
  if (same) rows.push(...sameRows(from, to, all.some((row) => row.type === 'associated-with')).filter((row) => fits(row.words)));
  return { rows, own: meant ? null : own };
}
