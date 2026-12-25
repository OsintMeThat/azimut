/**
 * What size a unit is, and what it does, read from words the analyst typed.
 *
 * The case keeps both as they were written ("Bde", "bn.", "brigada", "41-а бригада"); the order
 * of battle reads them to a key to draw a sign, choose a card's size and fold the small ones
 * first. Anything it does not know is no size at all: the words stay as typed and the unit
 * draws with no sign. `engine/echelon.py` reads the same words (`echelonWords.json`, copied
 * byte for byte) and `echelon.fixture.json` holds the two to one answer.
 */
import WORDS from './echelonWords.json';

const LABELS = {
  section: 'Section', platoon: 'Platoon', company: 'Company', battalion: 'Battalion', regiment: 'Regiment',
  brigade: 'Brigade', division: 'Division', corps: 'Corps', army: 'Army',
};

/** The sizes, smallest first: `[{ key, label, rank }]`. */
export const ECHELONS = Object.freeze(WORDS.order.map((key, rank) => Object.freeze({ key, label: LABELS[key], rank })));
const RANK = new Map(ECHELONS.map(({ key, rank }) => [key, rank]));

/** Words as both readers compare them: no accents, no case, no punctuation. */
export function fold(text) {
  return String(text ?? '')
    .normalize('NFKD')
    .replace(/\p{Mn}/gu, '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, ' ')
    .trim();
}

/** `{ key: [words] }` as `[phrase, key]`, folded. */
const table = (words) => Object.entries(words).flatMap(([key, list]) => list.map((word) => [fold(word), key]));
const SIZES = [...table(WORDS.echelons.words), ...table({ '': WORDS.echelons.nothing })];
const WHOLE = new Map(table(WORDS.echelons.whole));
const KINDS = table(WORDS.arms.words);
const KIND_ORDER = Object.keys(WORDS.arms.words);

/** The keys whose phrase the text holds, only the longest phrases kept. */
function held(text, phrases) {
  const padded = ` ${text} `;
  let longest = 0;
  let found = new Set();
  for (const [phrase, key] of phrases) {
    if (!padded.includes(` ${phrase} `)) continue;
    const words = phrase.split(' ').length;
    if (words < longest) continue;
    if (words > longest) found = new Set();
    longest = words;
    found.add(key);
  }
  return [...found];
}

/** The size a text names, as a key, or null: "Bde" is a brigade, "Bn of the 4th Bde" is neither. */
export function readEchelon(text) {
  const words = fold(text);
  if (!words) return null;
  const whole = WHOLE.get(words);
  if (whole) return whole;
  const found = held(words, SIZES);
  return found.length === 1 && found[0] ? found[0] : null;
}

/** What a unit does, as an `arm` key, or null: the most particular kind the text names. */
export function readArm(text) {
  const found = held(fold(text), KINDS);
  return found.sort((a, b) => KIND_ORDER.indexOf(b) - KIND_ORDER.indexOf(a))[0] ?? null;
}

/** How high a size stands, 0 for a section to 8 for an army; null when it is not known. */
export function rankOf(echelon) {
  return RANK.get(echelon) ?? RANK.get(readEchelon(echelon)) ?? null;
}

/** A size to read: its own name when it is known, else what was typed. */
export function echelonLabel(echelon) {
  const key = readEchelon(echelon);
  return key ? LABELS[key] : String(echelon ?? '').trim();
}
