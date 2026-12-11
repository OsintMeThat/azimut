// @vitest-environment happy-dom
/** What a clue, an element or a thing is, asked again: the same picker in every mode, its naming included. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import ItemPicker from './ItemPicker.svelte';
import { createLandmarksState } from './state.svelte.js';

const CATALOGUE = [
  { tag: 'highway=track', label: 'Track', group: 'Roads', kind: 'road', geometry: 'line', synonyms: [], source: 'OpenStreetMap' },
  { tag: 'waterway=canal', label: 'Canal', group: 'Water', kind: 'water', geometry: 'line', synonyms: [], source: 'OpenStreetMap' },
  { tag: 'building=mosque', label: 'Mosque', group: 'Religion', kind: 'worship', geometry: 'area', synonyms: [], source: 'OpenStreetMap' },
  { tag: 'leisure=pitch', label: 'Pitch', group: 'Sport', kind: 'field', geometry: 'area', synonyms: [], source: 'OpenStreetMap' },
];
const read = { catalogue: vi.fn(async () => CATALOGUE), counts: vi.fn(async () => ({ read: false, entries: [], note: '', pack: null })) };
const filters = {
  checkFilter: vi.fn(async (text) => ({ ok: true, filter: text, kind: 'buildings', geometry: 'area', says: 'Buildings over 20 m' })),
  countFilter: vi.fn(async () => ({ count: 12 })),
};

function fakeApi() {
  return { estimate: vi.fn(async () => ({})), facts: vi.fn(async () => ({})), list: vi.fn(async () => []), cancel: vi.fn(async () => ({})) };
}

let live = [];
function picker(state, id, props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  const onclose = vi.fn();
  const component = mount(ItemPicker, { target, props: { search: state, id, x: 40, y: 40, width: 600, height: 400, read, filters, onclose, ...props } });
  live.push({ component, target });
  flushSync();
  return { root: target, onclose };
}
const landed = async () => {
  for (let i = 0; i < 4; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const kinds = (root) => [...root.querySelectorAll('.lm-kind')].map((b) => b.textContent.trim());
const row = (root, label) => [...root.querySelectorAll('.lm-tag-row')].find((one) => one.textContent.includes(label));
const button = (root, label) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim() === label);

/** A drone's frame with a road and a house traced on it. */
function fromAbove() {
  const state = createLandmarksState({ api: fakeApi() });
  state.setPicture({ path: 'media/dji.jpg', kind: 'image' }, 'c1');
  state.setSize({ width: 1000, height: 750 });
  state.setMode('above');
  state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.05, 0.5], [0.95, 0.52]], tidy: false });
  state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.2, 0.2], [0.3, 0.2], [0.3, 0.3], [0.2, 0.3]], tidy: false });
  return state;
}

afterEach(() => {
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the picker on a thing drawn', () => {
  it('names an element traced from above by an OpenStreetMap tag, its kind still the one its form takes', async () => {
    const state = fromAbove();
    const { root, onclose } = picker(state, 'e1');
    // the kinds a line takes, then the same More precise… as from the ground
    expect(kinds(root)).toEqual(['Road', 'Rail', 'Water']);
    root.querySelector('.lm-picker-more').click();
    await landed();
    // a line's tags only: the outlines' are not offered for it
    expect(row(root, 'Track')).toBeTruthy();
    expect(row(root, 'Mosque')).toBeUndefined();
    row(root, 'Canal').click();
    flushSync();
    expect(onclose).toHaveBeenCalled();
    expect(state.items[0]).toMatchObject({ kind: 'water', tag: 'waterway=canal' });
    // the search is asked with it, and the save keeps it
    expect(state.pattern.elements[0].tag).toBe('waterway=canal');
    expect(state.body().above.elements[0].tag).toBe('waterway=canal');
  });

  it('keeps an outline’s kind when the tag reads as one its form does not take', async () => {
    const state = fromAbove();
    const { root } = picker(state, 'e2');
    expect(kinds(root)).toEqual(['Water', 'Buildings', 'Trees', 'Field', 'Vehicle', 'Nothing here']);
    root.querySelector('.lm-picker-more').click();
    await landed();
    row(root, 'Mosque').click();
    flushSync();
    expect(state.items[1]).toMatchObject({ kind: 'buildings', tag: 'building=mosque' });
  });

  it('takes an Overpass filter, and a kind picked alone lets the naming go', async () => {
    const state = fromAbove();
    const { root } = picker(state, 'e2');
    root.querySelector('.lm-picker-more').click();
    await landed();
    button(root, 'Filter').click();
    flushSync();
    const input = root.querySelector('[aria-label="Overpass filter"]');
    input.value = '[building][height>20]';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    // the filter is checked once the typing rests
    await new Promise((resolve) => setTimeout(resolve, 350));
    await landed();
    button(root, 'Use this filter').click();
    flushSync();
    expect(state.items[1]).toMatchObject({ kind: 'buildings', filter: '[building][height>20]' });
    expect(state.items[1].tag).toBeUndefined();
    const again = picker(state, 'e2');
    again.root.querySelectorAll('.lm-kind')[3].click();
    flushSync();
    expect(state.items[1].kind).toBe('field');
    expect(state.items[1].filter).toBeUndefined();
    state.undo();
    expect(state.items[1].filter).toBe('[building][height>20]');
  });

  it('opens the script editor on it: Use as a thing names it by the query, in a kind its form takes', async () => {
    const state = fromAbove();
    const { root } = picker(state, 'e1');
    root.querySelector('.lm-picker-more').click();
    await landed();
    button(root, 'Script…').click();
    flushSync();
    expect(state.scripting).toMatchObject({ query: '', kind: 'road' });
    state.scripting.onuse({ kind: 'tower', query: 'way[highway=track]({{bbox}});out geom;' });
    expect(state.items[0]).toMatchObject({ kind: 'road', query: 'way[highway=track]({{bbox}});out geom;' });
    // the score it asks runs a script: the Stop press is offered while it runs
    expect(state.pattern.elements[0].query).toContain('highway=track');
  });

  it('offers a vehicle for an outline from above, named by nothing more than its kind', () => {
    const state = fromAbove();
    state.updateClue('e2', { tag: 'building=mosque' });
    const first = picker(state, 'e2');
    first.root.querySelectorAll('.lm-kind')[4].click();
    flushSync();
    // picked alone, it lets the tag go
    expect(state.items[1]).toMatchObject({ kind: 'vehicle' });
    expect(state.items[1].tag).toBeUndefined();
    const again = picker(state, 'e2');
    expect(again.root.querySelector('.lm-picker-more')).toBeNull();
    expect(again.root.querySelectorAll('.lm-picker-chip')).toHaveLength(0);
    // and a naming said all the same is not taken
    state.updateClue('e2', { query: 'way[highway]({{bbox}});out geom;', mapped: 'maybe' });
    expect(state.items[1].query).toBeUndefined();
    expect(state.items[1].mapped).toBeUndefined();
    // a line never offers it
    expect(kinds(picker(state, 'e1').root)).not.toContain('Vehicle');
  });

  it('offers a pasted query’s things a traced form takes', () => {
    const state = fromAbove();
    state.takeQuery({ things: [{ kind: 'road', tag: 'highway=track', label: 'Track' }, { kind: 'tower', tag: 'man_made=mast', label: 'Mast' }] });
    const { root } = picker(state, 'e1');
    expect([...root.querySelectorAll('.lm-picker-chip')].map((chip) => chip.textContent.trim())).toEqual(['Track']);
  });

  it('is the same picker from the ground and for a pattern’s thing, every kind offered', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    const clue = state.addClue('worship', { click: { u: 0.4, v: 0.5 } });
    const ground = picker(state, clue.id);
    expect(kinds(ground.root)).toHaveLength(8);
    expect(kinds(ground.root)).not.toContain('Vehicle');
    expect(ground.root.querySelector('.lm-picker-more')).not.toBeNull();
    ground.root.querySelectorAll('.lm-kind')[7].click();
    flushSync();
    expect(state.clues[0].kind).toBe('tower');

    state.setMode('pattern');
    const thing = state.addThing('tower');
    const pattern = picker(state, thing.id);
    expect(kinds(pattern.root)).toHaveLength(8);
    expect(kinds(pattern.root)).not.toContain('Vehicle');
    pattern.root.querySelectorAll('.lm-kind')[3].click();
    flushSync();
    expect(state.together.items[0].kind).toBe('buildings');
  });
});
