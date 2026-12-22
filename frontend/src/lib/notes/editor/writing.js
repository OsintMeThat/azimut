/**
 * What the toolbar and the keys write: a mark around the selection, a line's
 * prefix, text at the cursor, the cover page; where a jump to a line lands; Enter
 * on an empty list item; a task box ticked.
 */
import { isolateHistory } from '@codemirror/commands';
import { EditorView } from '@codemirror/view';

import { coverChange } from '../reportParts.js';
import { markAtCaret } from './caret.js';
import { drawn } from './decorations.js';
import { lineShape } from './lineKeys.js';
import { PICTURE_LINE } from './pictureBlock.js';
import { runFormat, toggleInline } from './marks.js';
import { lightLines } from './puts.js';
import { blocksIn } from './ranges.js';
import { setFocused, setOpenBlock } from './state.js';

/** What each mark the toolbar and the keys write is, for `editor/marks.js`. */
const WRAPS = { '**': 'bold', '*': 'italic', '`': 'code', '~~': 'strike' };

/**
 * Set a mark on the selection (`**` for bold), or take it off the words that carry
 * it, read from the syntax tree so the `*` of italic is never taken for half of the
 * `**` of bold. One Undo step. With nothing selected on the drawn page, the caret
 * steps out of the mark or into it, or holds it for what is typed next
 * (`markAtCaret`), so no empty `****` is ever written there.
 */
export function toggleWrap(view, mark) {
  const kind = WRAPS[mark] ?? 'bold';
  const caret = view.state.selection.main.empty && view.state.field(drawn, false) ? markAtCaret(view.state, kind) : null;
  if (caret) view.dispatch(caret);
  else runFormat(view, toggleInline(view.state, kind));
  view.focus();
  return true;
}

/** What a line starts with: its indent, then the heading, quote or list mark it has. */
const LINE_MARK = /^(\s*)(#{1,6}\s+|>\s*(\[![A-Za-z]+\]\s*)?|[-*+]\s+(\[[ xX]\]\s+)?|\d+[.)]\s+)?/;
const NUMBERED = /^(\d+)[.)]\s+$/;
/** The mark that opens a callout. */
const CALLOUT = /^>\s*\[!/;

function markOf(line) {
  const [, indent, mark = ''] = LINE_MARK.exec(line.text);
  return { indent: indent.length, mark };
}

/** The number an item put on `line` takes: one more than the item right above it, or 1. */
function numberAt(state, line, indent) {
  if (line.number === 1) return 1;
  const above = markOf(state.doc.line(line.number - 1));
  const item = above.indent === indent ? NUMBERED.exec(above.mark) : null;
  return item ? Number(item[1]) + 1 : 1;
}

/**
 * Start the line the cursor is on with `prefix` (`## `, `- [ ] `, `1. `), replacing a
 * heading or list mark it had, or take it off when it is there already. Over several
 * lines, each one that has words; a numbered list counts on from the item above it, and
 * a callout (`> [!note] `) opens on the first and holds the others, blank ones included.
 */
export function setLinePrefix(view, prefix) {
  const { state } = view;
  const { from, to, head } = state.selection.main;
  const first = state.doc.lineAt(from);
  const last = state.doc.lineAt(to);
  let lines = [state.doc.lineAt(head)];
  if (last.number > first.number) {
    lines = [];
    // a selection that ends before a line's first letter does not hold that line
    for (let n = first.number; n <= last.number - (to === last.from ? 1 : 0); n += 1) {
      const line = state.doc.line(n);
      if (line.text.trim()) lines.push(line);
    }
  }
  if (!lines.length) return false;
  const opens = lines.length > 1 && CALLOUT.test(prefix);
  if (opens) {
    const [top, bottom] = [lines[0].number, lines[lines.length - 1].number];
    lines = Array.from({ length: bottom - top + 1 }, (_, i) => state.doc.line(top + i));
  }
  const numbered = NUMBERED.test(prefix);
  const has = (mark) => (numbered ? NUMBERED.test(mark) : mark === prefix);
  const marks = lines.map(markOf);
  const off = marks.every(({ mark }, i) => (opens && i ? /^>\s*$/.test(mark) : has(mark)));
  const start = numbered ? numberAt(state, lines[0], marks[0].indent) : 0;
  const written = lines.map((one, i) => {
    if (off) return '';
    if (numbered) return `${start + i}. `;
    if (opens && i) return one.text.trim() ? '> ' : '>';
    return prefix;
  });
  const [line, { indent, mark }] = [lines[0], marks[0]];
  view.dispatch({
    changes: lines.map((one, i) => ({
      from: one.from + marks[i].indent, to: one.from + marks[i].indent + marks[i].mark.length, insert: written[i],
    })),
    ...(lines.length === 1
      ? { selection: { anchor: line.from + indent + written[0].length + (line.length - indent - mark.length) } } : {}),
    userEvent: 'input',
  });
  view.focus();
  return true;
}

/** Put text at the cursor, replacing the selection, with spaces around a chip so it stands alone. */
export function insertAtCursor(view, text, { block = false } = {}) {
  const { state } = view;
  const range = state.selection.main;
  let insert = text;
  if (block) {
    const line = state.doc.lineAt(range.from);
    const lead = line.text.trim() ? (range.from === line.to ? '\n\n' : '\n') : '';
    insert = `${lead}${text}\n`;
  } else {
    const before = state.sliceDoc(range.from - 1, range.from);
    const after = state.sliceDoc(range.to, range.to + 1);
    if (before && !/\s/.test(before)) insert = ` ${insert}`;
    if (!after || !/\s/.test(after)) insert = `${insert} `;
  }
  view.dispatch({
    changes: { from: range.from, to: range.to, insert },
    selection: { anchor: range.from + insert.length },
    scrollIntoView: true,
    userEvent: 'input',
  });
  view.focus();
}

/** A heading written with `#` at the top level of the note, not in a quote, a list or code. */
function headingLine(state, line) {
  return /^ {0,3}#{1,6}(?:[ \t]|$)/.test(line.text) && lineShape(state, line)?.type === 'heading';
}

/** A line that prints nothing: a comment, guidance, a page break, the cover's rule. */
const SILENT_LINE = /^[ \t]*<!--.*-->[ \t]*$/;

/**
 * Where a press on a warning about a heading (line `number`, 1-based) puts the caret:
 * on the line under it, never among the heading's hidden marks, where words typed would
 * lengthen the heading. A section that holds words gets the caret at the start of its
 * first line of them (`{ line }`). An empty one, up to the next heading or the end of the
 * note, gets an empty paragraph of its own after the heading and any guidance under it,
 * a blank line parting it from both sides, written as one Undo step (`{ changes, anchor }`).
 * Null for a line that is no heading.
 */
export function underHeading(state, number) {
  const { doc } = state;
  const heading = doc.line(number);
  if (!headingLine(state, heading)) return null;
  let last = heading;
  let next = null;
  for (let at = number + 1; at <= doc.lines; at += 1) {
    const line = doc.line(at);
    if (!line.text.trim()) continue;
    if (SILENT_LINE.test(line.text)) { last = line; continue; }
    if (headingLine(state, line)) { next = line; break; }
    return { line: at };
  }
  const to = next ? next.from : doc.length;
  const insert = next ? `${state.lineBreak.repeat(4)}` : state.lineBreak.repeat(2);
  const anchor = last.to + state.lineBreak.length * 2;
  if (state.sliceDoc(last.to, to) === insert) return { anchor };
  return { changes: { from: last.to, to, insert }, anchor };
}

/**
 * Put the cursor at the start of a line (0-based), and bring it into view. A line
 * holding a picture is picked, brought into view and lit rather than opened, so the
 * picture stays drawn with its bar, which is where a picture is sized, captioned and
 * sourced. A line inside another drawn block (a table row, a line of an aligned
 * block) opens that block there. With `section` (a warning's Go to, `lib/notes/warnings.js`),
 * a heading's line takes the caret under the heading (`underHeading`).
 */
/**
 * Where `word` stands in the paragraph from line `number` on (the paragraph's lines, up to a
 * blank one): `{ from, to }` in the document, or null. Whole words first, then any stretch.
 */
export function wordInParagraph(state, number, word) {
  const wanted = String(word ?? '').trim();
  if (!wanted || wanted.length > 80) return null;
  const escaped = wanted.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const whole = new RegExp(`(?<![\\p{L}\\p{N}])${escaped}(?![\\p{L}\\p{N}])`, 'iu');
  const loose = new RegExp(escaped, 'iu');
  for (const pattern of [whole, loose]) {
    for (let at = number; at <= Math.min(state.doc.lines, number + 40); at += 1) {
      const line = state.doc.line(at);
      if (at > number && !line.text.trim()) break;
      const found = pattern.exec(line.text);
      if (found) return { from: line.from + found.index, to: line.from + found.index + found[0].length };
    }
  }
  return null;
}

export function jumpToLine(view, line, { section = false, word = '' } = {}) {
  let number = Math.min(view.state.doc.lines, Math.max(1, Number(line) + 1));
  const under = section ? underHeading(view.state, number) : null;
  if (under?.line) number = under.line;
  else if (under && !(under.changes && view.state.readOnly)) {
    view.dispatch({
      ...(under.changes && { changes: under.changes }),
      selection: { anchor: under.anchor },
      effects: EditorView.scrollIntoView(under.anchor, { y: 'center' }),
      userEvent: 'input',
      annotations: isolateHistory.of('full'),
    });
    view.focus();
    return;
  }
  const target = view.state.doc.line(number);
  const block = blocksIn(view.state, target.from, target.to).find((item) => item.from <= target.from && target.to <= item.to);
  const picture = PICTURE_LINE.test(target.text);
  if (block && picture) {
    view.dispatch({ selection: { anchor: block.from } });
    lightLines(view, target.from, target.to);
    view.focus();
    return;
  }
  // a word double-clicked in the preview: the cursor on it, as a TeX viewer leaves it
  const spot = word ? wordInParagraph(view.state, number, word) : null;
  const effects = [EditorView.scrollIntoView(spot?.from ?? target.from, { y: 'center' })];
  if (block) effects.push(setOpenBlock.of({ from: block.from, to: block.to }));
  view.dispatch({ selection: spot ? { anchor: spot.from, head: spot.to } : { anchor: target.from }, effects });
  // a picture's line, shown as text, is lit as a picture is
  if (picture) lightLines(view, target.from, target.to);
  view.focus();
}

/**
 * Write the cover page at the top of the note, unless it has one, and put the
 * cursor on its first line to write. Answers whether it wrote one. Without
 * `focus` (Look › Cover was changed) the keyboard stays where it is.
 */
export function insertCover(view, { focus = true } = {}) {
  if (view.state.readOnly) return false;
  const change = coverChange(view.state.doc.toString());
  if (!change) {
    if (!focus) return false;
    view.dispatch({ selection: { anchor: 0 }, scrollIntoView: true });
    view.focus();
    return false;
  }
  const changes = { from: change.from, to: change.to, insert: change.insert };
  if (!focus) {
    view.dispatch({ changes, userEvent: 'input' });
    return true;
  }
  // drawn as focused at once, so the page opens around the cursor rather than over it
  view.dispatch({ changes, selection: { anchor: change.cursor }, effects: setFocused.of(true), scrollIntoView: true, userEvent: 'input' });
  view.focus();
  return true;
}

/**
 * Enter on a list item with nothing in it leaves the list, a task as well as a bullet:
 * Markdown's own Enter counts `[ ]` as the item's text and would start another one.
 * The raw Markdown's rule; the drawn page has its own (`editor/lineKeys.js`).
 */
export function leaveEmptyItem(view) {
  const { state } = view;
  const range = state.selection.main;
  if (!range.empty || state.field(drawn, false)) return false;
  const line = state.doc.lineAt(range.head);
  if (range.head !== line.to || !/^\s*(?:[-*+]|\d+[.)])\s+\[[ xX]\]\s*$/.test(line.text)) return false;
  view.dispatch({ changes: { from: line.from, to: line.to, insert: '' }, selection: { anchor: line.from }, userEvent: 'delete' });
  return true;
}

/** Tick a task box: the `[ ]` at `at` becomes `[x]`, or back. */
export function tickTask(view, at) {
  const marker = view.state.sliceDoc(at, at + 3);
  if (!/^\[[ xX]\]$/.test(marker)) return;
  view.dispatch({ changes: { from: at + 1, to: at + 2, insert: marker[1] === ' ' ? 'x' : ' ' }, userEvent: 'input' });
}
