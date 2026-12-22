// @vitest-environment happy-dom
/** A pattern in the plan's place: things that stand together, how many of each, how close, pairs nearer. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, tick, unmount } from 'svelte';

// the catalogue as the app gives it: a river is a line read as water, a water tower a point read as a tower
vi.mock('../../lib/landmarks/tags.js', async (original) => {
  const real = await original();
  const entries = real.cleanEntries([
    { tag: 'waterway=river', label: 'River', group: 'Water', kind: 'water', reads_as: 'water', geometry: 'line' },
    { tag: 'man_made=water_tower', label: 'Water tower', group: 'Water', kind: 'tower', reads_as: 'tower', geometry: 'point' },
  ]);
  return { ...real, readCatalogue: vi.fn(async () => entries), readCounts: vi.fn(async () => ({ read: false, entries: [], note: '', pack: null })) };
});

import PatternPanel from './PatternPanel.svelte';
import { createLandmarksState } from './state.svelte.js';

function fakeApi(over = {}) {
  return { estimate: vi.fn(async () => ({})), facts: vi.fn(async () => ({})), list: vi.fn(async () => []), cancel: vi.fn(async () => ({})), ...over };
}

let live = [];
function panel(state) {
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(PatternPanel, { target, props: { search: state } });
  live.push({ component, target });
  flushSync();
  return target;
}
const settle = async () => {
  for (let i = 0; i < 5; i += 1) {
    await tick();
    await Promise.resolve();
  }
  flushSync();
};
const button = (root, label) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim() === label || b.getAttribute('aria-label') === label);
const kind = (root, label) => [...root.querySelectorAll('.lm-kind')].find((b) => b.textContent.trim() === label);
const change = (node, value, type = 'change') => {
  node.value = String(value);
  node.dispatchEvent(new Event(type, { bubbles: true }));
  flushSync();
};

afterEach(() => {
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('a pattern', () => {
  it('says what it is, and adds things by their kind', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    const root = panel(state);
    expect(root.textContent).toContain('Pattern: what stands together, no camera needed.');
    button(root, 'Add a thing').click();
    flushSync();
    expect(root.querySelector('.lm-picker').textContent).toContain('What stands there?');
    kind(root, 'Worship').click();
    flushSync();
    button(root, 'Add a thing').click();
    flushSync();
    kind(root, 'Tower').click();
    flushSync();
    expect(state.together.items.map((one) => [one.id, one.kind])).toEqual([
      ['p1', 'worship'],
      ['p2', 'tower'],
    ]);
    expect([...root.querySelectorAll('.lm-pattern-name')].map((n) => n.textContent)).toEqual(['Worship', 'Tower']);
  });

  it('says how many of a thing, whether the map may lack it, how close they all stand, and a pair held nearer', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    state.addThing('worship');
    state.addThing('tower', { tag: 'man_made=water_tower' });
    const root = panel(state);
    expect(root.querySelectorAll('.lm-pattern-name')[1].textContent).toBe('Water tower');
    // "at least" shows once raised above one, by its "+"; a worship is counted too, a road would not be
    expect(root.querySelector('[aria-label="At least how many of thing 2"]')).toBeNull();
    button(root, 'More than one of thing 2').click();
    flushSync();
    expect(state.together.items[1].at_least).toBe(2);
    change(root.querySelector('[aria-label="At least how many of thing 2"]'), 3);
    expect(state.together.items[1].at_least).toBe(3);
    root.querySelectorAll('.lm-pattern-check input')[0].click();
    flushSync();
    expect(state.together.items[0].mapped).toBe('maybe');
    const radius = root.querySelector('[aria-label="How close they all stand"]');
    change(radius, 11, 'input');
    expect(state.together.radius_m).toBe(1000);
    expect(root.querySelector('.lm-pattern-metres').textContent).toBe('1 km');
    button(root, 'A pair').click();
    flushSync();
    expect(state.together.pairs).toEqual([{ a: 'p1', b: 'p2', within_m: 200 }]);
    change(root.querySelector('[aria-label="Pair 1 within metres"]'), 120);
    expect(state.together.pairs[0].within_m).toBe(120);
    // the same thing on both sides is not offered, and asking it changes nothing
    expect([...root.querySelectorAll('[aria-label="The second of pair 1"] option')].find((o) => o.value === 'p1').disabled).toBe(true);
    state.setPair(0, { b: 'p1' });
    expect(state.together.pairs).toEqual([{ a: 'p1', b: 'p2', within_m: 120 }]);
    // a distance cleared keeps the one there was
    change(root.querySelector('[aria-label="Pair 1 within metres"]'), '');
    expect(state.together.pairs[0].within_m).toBe(120);
    expect(root.querySelector('[aria-label="Pair 1 within metres"]').value).toBe('120');
    button(root, 'Let pair 1 go').click();
    flushSync();
    expect(state.together.pairs).toEqual([]);
    button(root, 'Delete thing 1').click();
    flushSync();
    expect(state.together.items.map((one) => one.id)).toEqual(['p2']);
  });

  it('folds "at least" away again once set back to one', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    state.addThing('buildings');
    state.addThing('road');
    const root = panel(state);
    expect(button(root, 'More than one of thing 2')).toBeUndefined();
    button(root, 'More than one of thing 1').click();
    flushSync();
    change(root.querySelector('[aria-label="At least how many of thing 1"]'), 1);
    expect(state.together.items[0].at_least ?? null).toBeNull();
    expect(root.querySelector('[aria-label="At least how many of thing 1"]')).toBeNull();
    expect(button(root, 'More than one of thing 1')).toBeDefined();
  });

  it('sets the radius and a pair’s distance in words: next to, near, in sight', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    state.addThing('worship');
    state.addThing('tower');
    const root = panel(state);
    const words = (group) => [...root.querySelector(`[aria-label="${group}"]`).querySelectorAll('button')];
    const radius = words('How close they all stand, in words');
    expect(radius.map((one) => one.textContent.replace(/\s+/g, ' ').trim())).toEqual(['next to 50 m', 'near 300 m', 'in sight 1 km']);
    radius[1].click();
    flushSync();
    expect(state.together.radius_m).toBe(300);
    expect(radius[1].getAttribute('aria-pressed')).toBe('true');
    expect(root.querySelector('.lm-pattern-metres').textContent).toBe('300 m');
    button(root, 'A pair').click();
    flushSync();
    words('How close pair 1 stands, in words')[0].click();
    flushSync();
    expect(state.together.pairs[0].within_m).toBe(50);
    expect(root.querySelector('[aria-label="Pair 1 within metres"]').value).toBe('50');
  });

  it('opens the script editor to add a query as a thing, read as the kind picked', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    const root = panel(state);
    button(root, 'Script…').click();
    flushSync();
    expect(state.scripting).not.toBeNull();
    state.scripting.onuse({ kind: 'tower', query: 'nwr["man_made"="water_tower"]({{bbox}});out;' });
    flushSync();
    expect(state.together.items).toEqual([expect.objectContaining({ kind: 'tower', query: 'nwr["man_made"="water_tower"]({{bbox}});out;' })]);
    expect(root.querySelector('.lm-pattern-name').textContent).toBe('Script: nwr["man_made"="water_tow…');
  });

  it('opens a thing’s own script in the editor, and keeps the paste out of a thing’s picker', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    state.addThing('tower', { query: 'nwr["man_made"="mast"]({{bbox}});out;' });
    const root = panel(state);
    root.querySelector('.lm-pattern-kind').click();
    flushSync();
    root.querySelector('.lm-picker-more').click();
    flushSync();
    [...root.querySelectorAll('[role="tab"]')].find((one) => one.textContent.trim() === 'Filter').click();
    flushSync();
    expect([...root.querySelectorAll('button')].some((one) => one.textContent.trim() === 'Paste an Overpass query…')).toBe(false);
    button(root.querySelector('.lm-picker'), 'Script…').click();
    flushSync();
    expect(state.scripting).toMatchObject({ query: 'nwr["man_made"="mast"]({{bbox}});out;', kind: 'tower' });
  });

  it('opens a box for a query pasted from Overpass Turbo', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    const root = panel(state);
    expect(root.querySelector('.qp')).toBeNull();
    button(root, 'Paste an Overpass query').click();
    flushSync();
    expect(root.querySelector('.qp textarea')).not.toBeNull();
  });

  it('offers to add a photo for reference while there is none', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    const onchoose = vi.fn();
    const target = document.createElement('div');
    document.body.append(target);
    live.push({ component: mount(PatternPanel, { target, props: { search: state, onchoose } }), target });
    flushSync();
    button(target, 'Add a photo').click();
    expect(onchoose).toHaveBeenCalledTimes(1);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    flushSync();
    expect(button(target, 'Add a photo')).toBeUndefined();
  });

  it('offers a tag of any shape, a river among them, and takes one typed with the kind it is read as', async () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    const root = panel(state);
    button(root, 'Add a thing').click();
    flushSync();
    root.querySelector('.lm-picker-more').click();
    await settle();
    expect([...root.querySelectorAll('.lm-tag-label')].map((one) => one.textContent)).toEqual(['River', 'Water tower']);
    const input = root.querySelector('[aria-label="Search OpenStreetMap tags"]');
    input.value = 'waterway=river';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    await settle();
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await settle();
    // the engine reads a river as water: the thing carries that kind, so the search and the save take it
    expect(state.together.items[0]).toMatchObject({ kind: 'water', tag: 'waterway=river' });
  });
});
