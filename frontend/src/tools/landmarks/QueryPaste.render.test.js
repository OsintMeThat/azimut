// @vitest-environment happy-dom
/** A query pasted from Overpass Turbo: read as things, said as replacing a pattern, or waiting in the picker from the ground. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';
import QueryPaste from './QueryPaste.svelte';
import { createLandmarksState } from './state.svelte.js';

let live = null;
const settle = async () => {
  for (let i = 0; i < 4; i += 1) {
    await tick();
    await Promise.resolve();
  }
  flushSync();
};
afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('a pasted Overpass query', () => {
  it('says it replaces the pattern, which an undo brings back', async () => {
    const api = { parseQuery: vi.fn(async () => ({ things: [{ id: 'a', filter: '["amenity"="cafe"]', kind: 'buildings' }, { id: 'b', tag: 'man_made=water_tower', kind: 'tower' }], pairs: [], notes: [], skipped: [] })) };
    const state = createLandmarksState({ api: { estimate: vi.fn(async () => ({})), facts: vi.fn(async () => ({})), list: vi.fn(async () => []), cancel: vi.fn(async () => ({})) } });
    state.setMode('pattern');
    state.addThing('worship');
    const target = document.createElement('div');
    document.body.append(target);
    live = mount(QueryPaste, { target, props: { search: state, api } });
    flushSync();
    const area = target.querySelector('textarea');
    area.value = 'nwr["amenity"="cafe"]({{bbox}});';
    area.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    [...target.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Read it').click();
    await settle();
    expect(target.textContent).toContain("The pattern is now the query's 2 things, in place of what it held (Ctrl+Z brings it back).");
    expect(state.together.items.map((one) => one.kind)).toEqual(['buildings', 'tower']);
    state.undo();
    expect(state.together.items.map((one) => one.kind)).toEqual(['worship']);
  });
});
