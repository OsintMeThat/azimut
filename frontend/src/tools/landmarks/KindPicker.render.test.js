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
    // a vehicle only where it is asked for: an outline traced from above
    expect(root.textContent).not.toContain('Vehicle');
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


describe('a filter, a pasted query and a script', () => {
  const type = (node, value) => {
    node.value = value;
    node.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
  };
  const filters = (over = {}) => ({
    checkFilter: vi.fn(async (text) =>
      text.includes('((')
        ? { ok: false, error: 'a bracket is not closed', at: 9 }
        : { ok: true, filter: text, name: text, tag: null, kind: 'buildings', geometry: 'area', needs_pack: false, says: 'Read from the map tiles, which merge some values and keep names on points of interest only.' }
    ),
    countFilter: vi.fn(async () => ({ count: 12, note: '' })),
    parseQuery: vi.fn(async () => ({ things: [], pairs: [], notes: [], skipped: [] })),
    ...over,
  });
  const openFilter = async (root) => {
    root.querySelector('.lm-picker-more').click();
    await landed();
    [...root.querySelectorAll('[role="tab"]')].find((one) => one.textContent.trim() === 'Filter').click();
    flushSync();
  };

  it('checks a filter as it is typed, says how many the area holds, and hands it on with the kind it reads as', async () => {
    vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
    try {
      const api = filters();
      const { root, onpicktag } = picker({ tags: true, form: 'polygon', prepared: 'p1', filters: api, waitMs: 10 });
      root.querySelector('.lm-picker-more').click();
      await vi.advanceTimersByTimeAsync(5);
      flushSync();
      [...root.querySelectorAll('[role="tab"]')].find((one) => one.textContent.trim() === 'Filter').click();
      flushSync();
      const box = root.querySelector('[aria-label="Overpass filter"]');
      type(box, '[building]((height>20]');
      await vi.advanceTimersByTimeAsync(20);
      flushSync();
      expect(root.querySelector('.lm-picker-filter [role="alert"]').textContent).toBe('a bracket is not closed (at 10)');
      type(box, '[building][height>20]');
      await vi.advanceTimersByTimeAsync(20);
      flushSync();
      expect(api.countFilter).toHaveBeenCalledWith('p1', '[building][height>20]');
      expect(root.querySelector('.lm-picker-filter').textContent).toContain('12 in the area');
      [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Use this filter').click();
      expect(onpicktag).toHaveBeenCalledWith(expect.objectContaining({ filter: '[building][height>20]', kind: 'buildings' }));
    } finally {
      vi.useRealTimers();
    }
  });

  it('lets the filter box and the pasted query be typed into: no digit picks a kind, no letter searches the tags', async () => {
    const search = { mode: 'ground', takeQuery: vi.fn() };
    const { root, onpick } = picker({ tags: true, filters: filters(), search });
    await openFilter(root);
    const keys = (node, text) =>
      [...text].map((key) => {
        const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true });
        node.dispatchEvent(event);
        flushSync();
        return event.defaultPrevented;
      });
    const box = root.querySelector('[aria-label="Overpass filter"]');
    expect(keys(box, '[building][height>20]').some(Boolean)).toBe(false);
    expect(onpick).not.toHaveBeenCalled();
    // still the filter, not a tag search opened by a letter
    expect(root.querySelector('[aria-label="Overpass filter"]')).not.toBeNull();
    [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Paste an Overpass query…').click();
    flushSync();
    expect(keys(root.querySelector('.qp textarea'), 'nwr[shop](around.a:20);').some(Boolean)).toBe(false);
    expect(onpick).not.toHaveBeenCalled();
  });

  it('offers a pasted query’s things first, and the script editor beside the tags', async () => {
    const onscript = vi.fn();
    const { root, onpicktag } = picker({ tags: true, fromQuery: [{ kind: 'tower', filter: '["man_made"="water_tower"]', label: 'Water tower' }], onscript });
    const chip = root.querySelector('.lm-picker-chip');
    expect(chip.textContent.trim()).toBe('Water tower');
    chip.click();
    expect(onpicktag).toHaveBeenCalledWith({ kind: 'tower', filter: '["man_made"="water_tower"]', label: 'Water tower' });
    await openFilter(root);
    [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Script…').click();
    expect(onscript).toHaveBeenCalledTimes(1);
  });

  it('reads a pasted Overpass query into the search, saying what it left out', async () => {
    const api = filters({ parseQuery: vi.fn(async () => ({ things: [{ id: 'a', filter: '["amenity"="cafe"]', kind: 'buildings', label: 'Cafe' }], pairs: [], notes: ['Draw the area the query names on the map.'], skipped: [{ text: 'is_in', why: 'the area is drawn on the map' }] })) });
    const search = { mode: 'ground', takeQuery: vi.fn(() => ({ taken: 1, left: [{ text: 'is_in', why: 'the area is drawn on the map' }] })) };
    const { root } = picker({ tags: true, filters: api, search });
    await openFilter(root);
    [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Paste an Overpass query…').click();
    flushSync();
    const area = root.querySelector('.qp textarea');
    area.value = 'nwr["amenity"="cafe"]({{bbox}});';
    area.dispatchEvent(new Event('input', { bubbles: true }));
    flushSync();
    [...root.querySelectorAll('.qp button')].find((one) => one.textContent.trim() === 'Read it').click();
    await landed();
    expect(api.parseQuery).toHaveBeenCalledWith('nwr["amenity"="cafe"]({{bbox}});');
    expect(search.takeQuery).toHaveBeenCalled();
    const said = root.querySelector('.qp').textContent;
    expect(said).toContain('1 thing offered first in the kind picker: click where the photo shows each.');
    expect(said).toContain('Draw the area the query names on the map.');
    expect(said).toContain('is_in: the area is drawn on the map');
  });
});
