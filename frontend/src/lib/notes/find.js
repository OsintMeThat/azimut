/**
 * Find in a note: the words typed looked for through its whole text, accents and case
 * aside, as the Notebook's Ctrl+F does in Write. Each character folds to one, so a place
 * found in the folded text is the same place in the note.
 */

/** How many places one search lists at most. */
export const MAX_FOUND = 5000;

/** The text with each character folded on its own: no accent, lower case, its length kept. */
export function foldEach(text) {
  let out = '';
  for (const char of String(text ?? '')) {
    const bare = char.normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
    // a character that folds to none or to several keeps its own length, as it was
    out += bare.length === char.length ? bare : char.toLowerCase().length === char.length ? char.toLowerCase() : char;
  }
  return out;
}

/** Every place the words stand in the text, `{ from, to }`, in order, none overlapping. */
export function findIn(text, words) {
  const wanted = foldEach(String(words ?? '').trim());
  if (!wanted) return [];
  const folded = foldEach(text);
  const found = [];
  let at = folded.indexOf(wanted);
  while (at >= 0 && found.length < MAX_FOUND) {
    found.push({ from: at, to: at + wanted.length });
    at = folded.indexOf(wanted, at + wanted.length);
  }
  return found;
}

/** The place to go to next from `at` (the one shown, or -1), backwards with `back`, round the ends. */
export function step(count, at, back = false) {
  if (!count) return -1;
  if (at < 0) return back ? count - 1 : 0;
  return (at + (back ? count - 1 : 1)) % count;
}
