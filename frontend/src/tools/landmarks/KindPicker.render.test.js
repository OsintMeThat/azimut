// @vitest-environment happy-dom
/** What is here: the eight kinds, and under them OpenStreetMap's own words with how many the area holds. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import KindPicker from './KindPicker.svelte';

const CATALOGUE = [
  { tag: 'amenity=place_of_worship', label: 'Place of worship', group: 'Religion', kind: 'worship', geometry: 'point', synonyms: [], source: 'OpenStreetMap' },
  { tag: 'building=mosque', label: 'Mosque', group: 'Religion', kind: 'worship', geometry: 'area', synonyms: ['masjid'], source: 'OpenStreetMap' },
  { tag: 'man_made=water_tower', label: 'Water tower', group: 'Water', kind: 'tower', geometry: 'point', synonyms: [], source: 'Overture' },
  { tag: 'power=line', label: 'Power line', group: 'Power and telecoms', kind: null, geometry: 'line', synonyms: [], source: 'Overture' },
];

let live = [];
function picker(props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  const read = {
    catalogue: vi.fn(async () => CATALOGUE),
    counts: vi.fn(async (prepared) =>
      prepared ? { read: true, entries: [{ ...CATALOGUE[2], count: 3 }, { ...CATALOGUE[0], count: 40 }], note: '', pack: { state: 'none', offer: 'the Yemen pack (41 MB)' } } : { read: false, entries: [], note: '', pack: null }
    ),
  };
  const onpick = vi.fn();
  const onpicktag = vi.fn();
  const component = mount(KindPicker, { target, props: { x: 100, y: 100, width: 800, height: 600, read, onpick, onpicktag, ...props } });
  live.push({ component, target });
  flushSync();
  return { root: target, read, onpick, onpicktag };
}
const landed = async () => {
  for (let i = 0; i < 3; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const rows = (root) => [...root.querySelectorAll('.lm-tag-row')];

afterEach(() => {
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the kind picker', () => {
  it('offers the eight kinds, a number key picking one, and no tags unless asked', () => {
    const { root, onpick } = picker();
    expect(root.querySelectorAll('.lm-kind')).toHaveLength(8);
    expect(root.querySelector('.lm-picker-more')).toBeNull();
    root.querySelector('.lm-picker').dispatchEvent(new KeyboardEvent('keydown', { key: '8', bubbles: true }));
    expect(onpick).toHaveBeenCalledWith('tower');
  });

  it('opens OpenStreetMap’s tags under More precise, the area’s by group, the rare ones marked and a pack offered', async () => {
    const { root, read } = picker({ tags: true, prepared: 'p1' });
    const more = root.querySelector('.lm-picker-more');
    expect(more.textContent).toContain('More precise…');
    more.click();
    await landed();
    expect(read.counts).toHaveBeenCalledWith('p1');
    // none typed: the tags the area holds, by group
    expect([...root.querySelectorAll('.lm-picker-group')].map((g) => g.textContent)).toEqual(['Water', 'Religion']);
    expect(rows(root).map((row) => [row.querySelector('.lm-tag-label').textContent, row.querySelector('.lm-tag-count').textContent])).toEqual([
      ['Water tower', '3 here'],
      ['Place of worship', '40 here'],
    ]);
    expect(rows(root)[0].classList.contains('rare')).toBe(true);
    expect(rows(root)[0].getAttribute('title')).toContain('rare here, so it tells more');
    expect(root.querySelector('.lm-picker-note.offer').textContent).toBe('Any other tag: the Yemen pack (41 MB) has them all, under Map data.');
    expect(root.querySelectorAll('.lm-picker-note')).toHaveLength(1);
  });

  it('finds a tag typed, one the area lacks dimmed, and picks it', async () => {
    const { root, onpicktag } = picker({ tags: true, prepared: 'p1' });
    root.querySelector('.lm-picker-more').click();
    await landed();
    const input = root.querySelector('[aria-label="Search OpenStreetMap tags"]');
    input.value = 'masjid';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    expect(rows(root).map((row) => row.querySelector('.lm-tag-label').textContent)).toEqual(['Mosque']);
    expect(rows(root)[0].classList.contains('none')).toBe(true);
    expect(rows(root)[0].querySelector('.lm-tag-count').textContent).toBe('none mapped');
    rows(root)[0].click();
    expect(onpicktag).toHaveBeenCalledWith(expect.objectContaining({ tag: 'building=mosque', kind: 'worship' }));
  });

  it('takes a key=value the catalogue does not name, as typed, for a pack to read', async () => {
    const { root, onpicktag } = picker({ tags: true, prepared: 'p1' });
    root.querySelector('.lm-picker-more').click();
    await landed();
    const input = root.querySelector('[aria-label="Search OpenStreetMap tags"]');
    input.value = 'man_made=mast';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    expect(root.querySelector('.lm-tag-row.typed').textContent).toContain('man_made=mast');
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    expect(onpicktag).toHaveBeenCalledWith(expect.objectContaining({ tag: 'man_made=mast', kind: null }));
  });

  it('opens the search on a letter typed, and keeps the tags a line takes for a line', async () => {
    const { root } = picker({ tags: true, form: 'line' });
    root.querySelector('.lm-picker').dispatchEvent(new KeyboardEvent('keydown', { key: 'p', bubbles: true }));
    await landed();
    expect(root.querySelector('[aria-label="Search OpenStreetMap tags"]').value).toBe('p');
    // with no area loaded, no counts: the catalogue's lines alone, and why
    expect(rows(root).map((row) => row.querySelector('.lm-tag-label').textContent)).toEqual(['Power line']);
    expect(root.querySelector('.lm-picker-note').textContent).toBe('Load the map data to see how many the area holds.');
  });

  it('takes a catalogue tag typed with the kind it is read as, and refuses one whose shape is not the clue’s', async () => {
    const { root, onpicktag } = picker({ tags: true, form: 'point' });
    root.querySelector('.lm-picker-more').click();
    await landed();
    const input = root.querySelector('[aria-label="Search OpenStreetMap tags"]');
    // a power line is a line: not a clicked point's
    input.value = 'power=line';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    const row = root.querySelector('.lm-tag-row.typed');
    expect(row.disabled).toBe(true);
    expect(root.textContent).toContain('Power line is a line: draw it as one.');
    input.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    expect(onpicktag).not.toHaveBeenCalled();
  });

  it('offers every shape for a pattern’s thing', async () => {
    const { root } = picker({ tags: true, form: null });
    root.querySelector('.lm-picker-more').click();
    await landed();
    expect(rows(root).map((row) => row.querySelector('.lm-tag-label').textContent)).toEqual(expect.arrayContaining(['Power line', 'Mosque', 'Water tower']));
  });
});

