// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const answers = vi.hoisted(() => ({ rows: [], held: null, fails: false }));
vi.mock('../lib/api.js', () => ({
  api: {
    get: vi.fn(async (url) => {
      if (url.includes('/catalog/summary')) return { by_type: { person: 2 } };
      const query = new URL(url, 'http://localhost').searchParams.get('q')?.toLowerCase() ?? '';
      if (answers.held) await answers.held;
      if (answers.fails) throw new Error('The case could not be read');
      return { items: answers.rows.filter((row) => row.label.toLowerCase().includes(query)) };
    }),
  },
}));
const { default: EntityFinder } = await import('./EntityFinder.svelte');

const ORLO = { id: 'p1', type: 'person', label: 'Dana Orlo', attrs: {} };
const VESCAR = { id: 'p2', type: 'person', label: 'Radko Vescar', attrs: {} };

let component;
let onpick;
let onnone;
const settle = async () => { for (let i = 0; i < 6; i += 1) { await Promise.resolve(); await tick(); } flushSync(); };
const field = () => document.querySelector('input[type="search"]');
const key = (name) => { field().dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true })); flushSync(); };
const type = (text) => { field().value = text; field().dispatchEvent(new Event('input', { bubbles: true })); flushSync(); };
const marked = () => document.querySelector('[role="option"][aria-selected="true"] .name')?.textContent ?? null;

beforeEach(async () => {
  answers.rows = [ORLO, VESCAR];
  answers.held = null;
  answers.fails = false;
  onpick = vi.fn();
  onnone = vi.fn();
  component = mount(EntityFinder, { target: document.body, props: { caseId: 'c', types: ['person'], onpick, onnone } });
  await settle();
});
afterEach(() => {
  unmount(component);
  document.body.replaceChildren();
});

describe('what Enter takes in the list of the case', () => {
  it('is nothing while nobody chose a row', () => {
    expect(document.querySelectorAll('[role="option"]')).toHaveLength(2);
    expect(marked()).toBeNull();
    key('Enter');
    expect(onpick).not.toHaveBeenCalled();
    expect(onnone).not.toHaveBeenCalled();
  });

  it('is nothing either with the pointer resting on a row', () => {
    document.querySelector('[role="option"]').dispatchEvent(new Event('pointermove', { bubbles: true }));
    flushSync();
    key('Enter');
    expect(onpick).not.toHaveBeenCalled();
  });

  it('is the row an arrow went to, from either end', () => {
    key('ArrowDown');
    expect(marked()).toBe('Dana Orlo');
    key('ArrowUp');
    key('Enter');
    expect(onpick).toHaveBeenCalledWith(VESCAR);
  });

  it('is the first one that answers to what was typed', async () => {
    type('rad');
    await settle();
    expect(marked()).toBe('Radko Vescar');
    key('Enter');
    expect(onpick).toHaveBeenCalledWith(VESCAR);
  });

  it('waits for the answer to what was typed rather than taking a row of the list before it', async () => {
    let answer;
    answers.held = new Promise((resolve) => { answer = resolve; });
    type('rad');
    key('Enter');
    expect(onpick).not.toHaveBeenCalled();
    answer();
    await settle();
    expect(onpick).toHaveBeenCalledExactlyOnceWith(VESCAR);
  });

  it('is what was typed when the case has nothing by that name', async () => {
    type('Rosa Finch');
    await settle();
    key('Enter');
    expect(onnone).toHaveBeenCalledOnce();
    expect(onpick).not.toHaveBeenCalled();
  });

  it('is nothing while the case could not be asked, which is said, and is not a name it lacks', async () => {
    answers.fails = true;
    for (const waits of [true, false]) {
      type(waits ? 'rad' : 'radk');
      if (waits) key('Enter');
      await settle();
      key('Enter');
      expect(document.querySelector('.none').textContent).toContain('The case could not be searched.');
    }
    expect(onnone).not.toHaveBeenCalled();
    expect(onpick).not.toHaveBeenCalled();
    answers.fails = false;
    type('rad');
    await settle();
    key('Enter');
    expect(onpick).toHaveBeenCalledExactlyOnceWith(VESCAR);
  });

  it('is nothing again once the field is emptied', async () => {
    type('rad');
    await settle();
    type('');
    expect(marked()).toBeNull();
    await settle();
    key('Enter');
    expect(onpick).not.toHaveBeenCalled();
  });
});
