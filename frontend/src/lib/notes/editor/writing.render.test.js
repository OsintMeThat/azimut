// @vitest-environment happy-dom
import { afterEach, describe, expect, it } from 'vitest';
import { EditorView } from '@codemirror/view';
import { EditorState } from '@codemirror/state';
import { setLinePrefix } from './writing.js';

let view;
afterEach(() => { view?.destroy(); view = null; });

/** An editor on `doc`, the selection from `from` to `to`, at its end when not given. */
function editor(doc, from = doc.length, to = from) {
  const parent = document.createElement('div');
  document.body.append(parent);
  view = new EditorView({ parent, state: EditorState.create({ doc, selection: { anchor: from, head: to } }) });
  return view;
}
const text = () => view.state.doc.toString();

describe('the toolbar\'s lists', () => {
  it('starts a numbered list, and counts on from the item above', () => {
    editor('Seen on the quay');
    setLinePrefix(view, '1. ');
    expect(text()).toBe('1. Seen on the quay');
    expect(view.state.selection.main.head).toBe(text().length);
    view.destroy();
    editor('1. First\n2. Second\nThird');
    setLinePrefix(view, '1. ');
    expect(text()).toBe('1. First\n2. Second\n3. Third');
  });

  it('takes the number off when pressed again, whatever it was', () => {
    editor('1. First\n2. Second');
    setLinePrefix(view, '1. ');
    expect(text()).toBe('1. First\nSecond');
  });

  it('turns a bullet into a number, keeping its indent', () => {
    editor('- One\n  - Two');
    setLinePrefix(view, '1. ');
    expect(text()).toBe('- One\n  1. Two');
  });

  it('lists every selected line that has words, and undoes it the same way', () => {
    const doc = 'One\n\nTwo\nThree\nAfter';
    editor(doc, 0, doc.indexOf('After'));
    setLinePrefix(view, '1. ');
    expect(text()).toBe('1. One\n\n2. Two\n3. Three\nAfter');
    setLinePrefix(view, '1. ');
    expect(text()).toBe(doc);
    setLinePrefix(view, '- ');
    expect(text()).toBe('- One\n\n- Two\n- Three\nAfter');
  });

  it('opens one callout on the first of several lines, the others and the blank ones held in it', () => {
    const doc = 'First\n\nSecond\nAfter';
    editor(doc, 0, doc.indexOf('\nAfter'));
    setLinePrefix(view, '> [!note] ');
    expect(text()).toBe('> [!note] First\n>\n> Second\nAfter');
    setLinePrefix(view, '> [!note] ');
    expect(text()).toBe(doc);
  });

  it.each([
    ['a list', '- One\n  - Under\n- Two'],
    ['ticks', '- [x] Done\n- [ ] Left'],
    ['a heading', '## Head\n\nWords'],
    ['code', '```js\nif (a) {\n  b();\n}\n```'],
    ['a table', '| a | b |\n|---|---|\n| 1 | 2 |'],
  ])('holds %s as it is in a callout, and gives it back', (_, doc) => {
    editor(doc, 0, doc.length);
    setLinePrefix(view, '> [!note] ');
    expect(text()).toBe(['> [!note]', ...doc.split('\n').map((line) => (line ? `> ${line}` : '>'))].join('\n'));
    setLinePrefix(view, '> [!lead] ');
    expect(text().split('\n')[0]).toBe('> [!lead]');
    setLinePrefix(view, '> [!lead] ');
    expect(text()).toBe(doc);
  });

  it('turns a quote of several lines into a callout', () => {
    editor('> First\n>\n> Second', 0, 17);
    setLinePrefix(view, '> [!note] ');
    expect(text()).toBe('> [!note] First\n>\n> Second');
  });

  it('starts an empty line, and leaves a selection of nothing alone', () => {
    editor('');
    setLinePrefix(view, '- ');
    expect(text()).toBe('- ');
    view.destroy();
    editor('\n\n', 0, 2);
    expect(setLinePrefix(view, '- ')).toBe(false);
  });
});
