/**
 * A list as somebody typed or pasted it, read with its indents: what is indented is under the
 * line above it, and each line is of the kind its words look like.
 *
 *   41st Mechanized Brigade          an indent is spaces, tabs, a bullet, a number ("1.", "1.1")
 *     - 1st Battalion                or the lines of a drawn tree ("└── "), whichever the list
 *       - A Company                  came with
 *
 * The box that creates, the field that finds and Bring in all read a list here, so one paste is the
 * same units whichever door it came through.
 */
import { fold, readArm, readEchelon } from './echelon.js';
import { coordsIn, entityFor, guessType } from './peopleCards.js';

const TREE = /[│├└─┌┬╠╚═║┃┣┗━|`]/;
/** A bullet, doubled for each step down in some lists; a dash glued to a number is a minus. */
const BULLET = /^(?:([*•·▪▫◦○●‣⁃►▸▶➤→■□◆◇☐☑✓✔])\1*\s*(?=\S)|([-–—])\2*(?:\s+|(?=\p{L}))|(o)\s+)/u;
const COUNTED = /^(\d{1,3}(?:\.\d{1,3})*)(?:\.|\))\s+(?=\S)|^(\d{1,3}(?:\.\d{1,3})+)\s+(?=\S)/;
const LETTERED = /^\(?(?:[a-z]|[ivx]{1,4})\)\s+(?=\S)/i;
const TAB = 4;
const STEP = 2;
/** How many names a list holds at most: each of them is filed on its own. */
export const LINES = 200;

/** One line as `{ col, mark, steps, label, said }`: how far in it starts, what marks it, how many steps that mark goes down by itself. */
function lineOf(raw) {
  let at = 0;
  let col = 0;
  let drawn = false;
  for (; at < raw.length; at += 1) {
    const sign = raw[at];
    if (sign === '\t') col += TAB - (col % TAB);
    else if (TREE.test(sign) || ('+\\'.includes(sign) && raw[at + 1] === '-') || (drawn && sign === '-')) {
      drawn = true;
      col += 1;
    } else if (/\s/.test(sign)) col += 1;
    else break;
  }
  const said = raw.slice(at).trim();
  const plain = { col, mark: '', steps: 0, said, label: said };
  if (coordsIn(said)) return plain;
  const bullet = BULLET.exec(said);
  if (bullet) {
    const signs = bullet[0].trim();
    return { ...plain, mark: signs, steps: bullet[3] ? 1 : signs.length, label: said.slice(bullet[0].length) };
  }
  const counted = COUNTED.exec(said);
  if (counted) {
    const parts = (counted[1] ?? counted[2]).split('.');
    // "1." and no other sign may be an ordinal: "1. Panzerdivision"
    const ordinal = parts.length === 1 && counted[0].trim().endsWith('.') ? Number(parts[0]) : null;
    return { ...plain, mark: `1${'.1'.repeat(parts.length - 1)}`, steps: parts.length, ordinal, label: said.slice(counted[0].length) };
  }
  const lettered = LETTERED.exec(said);
  return lettered ? { ...plain, mark: 'a', steps: 1, label: said.slice(lettered[0].length) } : plain;
}

/** Whether the "1." of these lines counts them, rather than being part of their names. */
function counts(lines) {
  const numbered = lines.filter((line) => line.ordinal !== undefined && line.ordinal !== null);
  if (new Set(numbered.map((line) => fold(line.label))).size < numbered.length) return false;
  if (numbered.some((line) => !/\s/.test(line.label) && readEchelon(line.label))) return false;
  const last = new Map();
  return numbered.every((line) => {
    for (const col of last.keys()) if (col > line.col) last.delete(col);
    const next = line.ordinal === 1 || line.ordinal === (last.get(line.col) ?? NaN) + 1;
    last.set(line.col, line.ordinal);
    return next;
  });
}

/** Without the stars of a bold line, the note marks of an encyclopedia ("[12]") or a colon left at its end. */
const tidy = (label) => label.replace(/\s*\[(?:\d{1,3}|[a-z])\]/g, '').replace(/^(\*\*|__)(.+)\1$/, '$2').replace(/[\s:;,]+$/, '').replace(/\s+/g, ' ');
const isSentence = (label) => label.length > 100 || label.split(' ').length > 10 || (/[.!?]$/.test(label) && label.split(' ').length > 5);

/** Which line each is under, by how far in it stands: the nearest one above that stands less far in. */
function placed(lines) {
  // a list flattened on its way here says its steps by its marks alone
  const flat = new Set(lines.map((line) => line.col)).size === 1;
  const marks = [...new Set(lines.map((line) => line.mark).filter(Boolean))];
  const above = [];
  return lines.map((line, index) => {
    const depth = flat ? (line.mark ? marks.indexOf(line.mark) + 1 : 0) : line.col + line.steps * STEP;
    while (above.length && above.at(-1).depth >= depth) above.pop();
    const under = above.at(-1)?.index ?? null;
    above.push({ depth, index });
    return under;
  });
}

const LISTS = 'ul, ol';
/** What a list copied from a page says beside its plain text, which often lost the indents: written out again, a tab a step. */
function written(html) {
  const page = new DOMParser().parseFromString(html, 'text/html');
  const rows = [];
  const walk = (node, depth) => {
    for (const child of node.childNodes) {
      if (child.nodeType === Node.TEXT_NODE) rows.at(-1)?.words.push(child.data);
      else if (child.nodeType !== Node.ELEMENT_NODE || child.matches('style, script')) continue;
      else if (child.matches(LISTS)) {
        walk(child, depth + 1);
        // what follows a list inside a line is another line
        rows.push({ depth, words: [] });
      } else {
        const block = child.matches('li, p, div, h1, h2, h3, h4, h5, h6, tr, br, dt, dd');
        if (block) rows.push({ depth, words: [] });
        walk(child, depth);
        if (block && !child.matches('li')) rows.push({ depth, words: [] });
      }
    }
  };
  rows.push({ depth: 0, words: [] });
  walk(page.body, 0);
  return rows.map(({ depth, words }) => ({ depth, said: words.join('').replace(/\s+/g, ' ').trim() })).filter(({ said }) => said)
    .map(({ depth, said }) => '\t'.repeat(depth) + said).join('\n');
}

/** The text of a paste (`event.clipboardData`), a list of a web page or a document with its steps. */
export function textOf(clipboard) {
  const plain = clipboard?.getData('text/plain') ?? '';
  const html = clipboard?.getData('text/html') ?? '';
  return /<li[\s>]/i.test(html) && html.length < 2_000_000 ? written(html) || plain : plain;
}

/** The lines of a text by name, `{ read }`, or `{ why }` it is no list. */
function readLines(text) {
  const all = String(text ?? '').split(/\r\n?|\n/).filter((raw) => raw.trim());
  if (all.length < 2) return { why: 'One name on each line, two at least.' };
  const read = all.map(lineOf).filter((line) => line.label);
  if (read.length > LINES) return { why: `A list has ${LINES} names at most, this one has ${read.length.toLocaleString('en')}. Paste it in parts.` };
  if (!counts(read)) for (const line of read) if (Number.isInteger(line.ordinal)) Object.assign(line, { mark: '', steps: 0, label: line.said });
  for (const line of read) line.label = tidy(line.label);
  const named = read.filter((line) => line.label);
  if (named.length < 2) return { why: 'One name on each line, two at least.' };
  const sentence = named.find((line) => isSentence(line.label))?.label;
  if (sentence) return { why: `“${sentence.length > 40 ? `${sentence.slice(0, 38).trimEnd()}…` : sentence}” reads as a sentence, not as a name.` };
  return { read: named, why: '' };
}
/** Why a text of several lines is no list, in words, or '' when it is one. */
export const whyNoList = (text) => readLines(text).why;

/**
 * A pasted list as `[{ label, type, attrs, under }]`, `under` the place in it of the line this one
 * stands under, or null; null when the text is no list (one line, or sentences).
 *
 * `takes` are the types the reading holds: a line of another becomes the first of them. The same
 * name twice under one line is one; under two lines it is two, as each battalion has its A Company.
 */
export function linesIn(text, takes = null) {
  const { read, why } = readLines(text);
  if (why) return null;
  const own = placed(read);
  const seen = new Map();
  const kept = [];
  const lines = [];
  read.forEach(({ label }, index) => {
    const under = own[index] === null ? null : kept[own[index]];
    const key = `${under} ${fold(label) || label}`;
    if (!seen.has(key)) {
      seen.set(key, lines.length);
      lines.push({ label, under });
    }
    kept.push(seen.get(key));
  });
  return typed(lines, takes);
}

/** Each line with what it is filed as. */
function typed(lines, takes) {
  const sized = lines.map(({ label }) => /\d/.test(label) && Boolean(readEchelon(label)));
  // a list with one sized unit in it is a list of units from its top down
  const top = [];
  lines.forEach(({ under }, index) => { top[index] = under === null ? index : top[under]; });
  const armies = new Set(top.filter((_, index) => sized[index]));
  const holds = new Set();
  lines.forEach(({ under }, index) => { for (let up = sized[index] ? under : null; up !== null; up = lines[up].under) holds.add(up); });
  return lines.map(({ label, under }, index) => {
    const among = armies.has(top[index]);
    const guess = guessType(label);
    // "Recon", "Mortar battery", "Alpha" in a list of units; two words that say neither size nor kind are somebody
    const unit = sized[index] || holds.has(index) || (among && ['person', 'note'].includes(guess) && (Boolean(readEchelon(label) || readArm(label)) || !label.includes(' ')));
    const wanted = unit ? 'organization' : guess === 'note' ? 'person' : guess;
    const type = takes?.length && !takes.includes(wanted) ? takes[0] : wanted;
    const { attrs } = entityFor(label, type);
    if (type !== 'organization' || !(among || takes?.length === 1)) return { label, type, attrs, under };
    const [echelon, arm] = [readEchelon(label), readArm(label)];
    return { label, type, attrs: { ...attrs, ...(arm && { arm }), ...(echelon && { echelon }) }, under };
  });
}
