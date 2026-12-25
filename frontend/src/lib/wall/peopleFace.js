/** What stands for an entity with no picture: up to two letters of its name, or a number it leads with. */
const SMALL = new Set(['the', 'of', 'and', 'de', 'la', 'le', 'du', 'des', 'el', 'al', 'von', 'van']);

export function initials(label) {
  const words = String(label ?? '').replace(/["'“”«»()[\]]/g, ' ').split(/[\s_./-]+/).map((word) => word.replace(/^[@#+]+/, '')).filter(Boolean);
  if (!words.length) return '';
  const number = /^(\d{1,3})(?:st|nd|rd|th|e|er)?$/iu.exec(words[0]);
  if (number) return number[1];
  const said = words.filter((word) => !SMALL.has(word.toLowerCase()));
  const from = said.length ? said : words;
  const picked = from.length > 1 ? [from[0], from.at(-1)] : [from[0]];
  return picked.map((word) => [...word][0].toLocaleUpperCase()).join('');
}

/** A hue of its own for a name, always the same one, so two cards without a photo are told apart. */
export function hueOf(label) {
  let sum = 7;
  for (const char of String(label ?? '')) sum = (sum * 31 + char.codePointAt(0)) >>> 0;
  return sum % 360;
}

const NOBODY_KNOWN = /^(?:unknown|unidentified|unnamed|somebody|someone|name unknown)\b/i;
/** Whether somebody is there for having been seen, their name still to be found. */
export const isUnknown = (entity) => entity?.type === 'person' && NOBODY_KNOWN.test(String(entity.label ?? '').trim());
/** A name for the next one of them, told apart from those there already: "Unknown person 2". */
export function unknownName(known) {
  const names = new Set(known.map((entity) => entity.label));
  let label = 'Unknown person';
  for (let i = 2; names.has(label); i += 1) label = `Unknown person ${i}`;
  return label;
}
