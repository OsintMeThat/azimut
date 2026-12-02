/**
 * The typefaces a proof is set in: those shipped with the app, then the analyst's own.
 *
 * The system's own font is a different font on every machine (Segoe UI, San
 * Francisco, Cantarell…), so a proof set in it changed width from one computer to
 * the next: a tag outgrew its box, a label moved off its point, and a re-export no
 * longer matched what was published. These ship in the build, so a proof reads the
 * same everywhere, offline included. Each carries Latin, and Cyrillic where the face
 * has it; a script a face lacks falls back to the system's. The faces themselves are
 * loaded by `proofFontFaces.js`, where a proof is drawn.
 *
 * The analyst's own families come from Settings → Fonts (`fontLibrary.svelte.js`), each
 * named `own:<slug>` after its family's name. A proof or a template naming one this
 * computer does not hold keeps the name and draws in the system's font, saying so,
 * until the family is imported here.
 */
import { fontLibrary, isOwnFontId, ownFontFamily } from './fontLibrary.svelte.js';

export { isOwnFontId };

const SYSTEM = 'system-ui, sans-serif';

export const PROOF_FONTS = [
  { id: 'inter', label: 'Inter', family: 'Inter' },
  { id: 'barlow', label: 'Barlow Condensed', family: 'Barlow Condensed' },
  { id: 'oxanium', label: 'Oxanium', family: 'Oxanium' },
  { id: 'plexmono', label: 'IBM Plex Mono', family: 'IBM Plex Mono' },
  { id: 'system', label: "This computer's font", family: null },
];

/** What a new proof is set in. One saved before fonts existed keeps the system's. */
export const DEFAULT_PROOF_FONT = 'inter';

/** What the composer and the template editor say of an own font this computer lacks. */
export const MISSING_FONT_LINE = "This font isn't in Settings → Fonts on this computer, so the system font stands in for it.";

/**
 * A font id the app knows, one of the analyst's own whether or not this computer holds
 * it (so a proof keeps it), or the system's for anything else.
 */
export function proofFontId(id) {
  return PROOF_FONTS.some((f) => f.id === id) || isOwnFontId(id) ? id : 'system';
}

/** The family a font id is set in, or null for the system's. */
function familyOf(id) {
  if (isOwnFontId(id)) return ownFontFamily(id);
  return PROOF_FONTS.find((f) => f.id === id)?.family ?? null;
}

/**
 * The CSS family list a canvas text is set in: the face, then the system's. An own
 * family this computer lacks is not in the page, so the system's draws instead.
 */
export function fontStack(id) {
  const face = familyOf(id);
  return face ? `"${face}", ${SYSTEM}` : SYSTEM;
}

/** Whether `id` names an own family the library, once read, does not hold. */
export function ownFontMissing(id, library = fontLibrary) {
  return isOwnFontId(id) && library.loaded && !library.find(id);
}

/** A font id in words: the shipped face's name, the own family's, or its id's words when missing. */
export function proofFontLabel(id, library = fontLibrary) {
  if (isOwnFontId(id)) return library.find(id)?.family ?? id.slice('own:'.length);
  return PROOF_FONTS.find((f) => f.id === id)?.label ?? PROOF_FONTS.at(-1).label;
}

/**
 * What a font menu lists: the shipped faces, the analyst's families under their own
 * heading, and, when `current` names an own family this computer lacks, that one too,
 * so the menu shows what the proof keeps rather than another face.
 */
export function proofFontChoices(current, library = fontLibrary) {
  const own = library.families.map((family) => ({ id: family.id, label: family.family }));
  const missing = isOwnFontId(current) && !own.some((font) => font.id === current)
    ? { id: current, label: proofFontLabel(current, library) }
    : null;
  return { shipped: PROOF_FONTS, own, missing };
}

/**
 * Have the face's two weights ready before a canvas measures text with it: a canvas
 * does not wait for a font, and a word measured in the fallback keeps the fallback's
 * width once the real face arrives. An own family waits for the library to be read,
 * since its faces are registered from it.
 */
export async function loadProofFont(id, library = fontLibrary) {
  if (isOwnFontId(id)) {
    await library.load();
    if (!library.find(id)) return;
  }
  const face = familyOf(id);
  if (!face || typeof document === 'undefined' || !document.fonts?.load) return;
  await Promise.all(
    ['400', '700'].map((weight) => document.fonts.load(`${weight} 16px "${face}"`, 'Az Жж')),
  ).catch(() => undefined);
}
