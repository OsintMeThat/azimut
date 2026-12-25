// @vitest-environment happy-dom
import { flushSync, mount, unmount } from 'svelte';
import { afterEach, expect, it, vi } from 'vitest';

vi.mock('../lib/api.js', () => ({ api: { get: vi.fn(async (path) => (path.includes('relation-types')
  ? [{ type: 'associated-with', label: 'is associated with', inverse_label: 'is associated with', from_types: ['person'], to_types: ['person'], manual: true, qualifier: 'What kind of tie' }] : [])) } }));
const { loadRelationTypes } = await import('../lib/relations.svelte.js');
const { default: RelationWords } = await import('./RelationWords.svelte');

let app;
afterEach(() => {
  unmount(app);
  document.body.replaceChildren();
});

it('keeps the space before the next word, and tells the words without it', async () => {
  await loadRelationTypes();
  const words = $state({ now: '' });
  const onset = vi.fn((next) => { words.now = next; });
  app = mount(RelationWords, { target: document.body, props: { type: 'associated-with', live: true, onset, get value() { return words.now; } } });
  flushSync();
  const field = document.querySelector('input');
  const put = (typed) => {
    field.value = typed;
    field.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    return field.value;
  };
  // each value typed by hand, a letter taken back among them
  for (const typed of ['works', 'works ', 'works w', 'works ', 'works with']) expect(put(typed)).toBe(typed);
  expect(onset.mock.calls.map(([told]) => told)).toEqual(['works', 'works', 'works w', 'works', 'works with']);
  // said by somebody else, they are what is read
  words.now = 'brother of';
  flushSync();
  expect(field.value).toBe('brother of');
});
