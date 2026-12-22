import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanEntries, cleanEntry, countText, forgetTags, groupTags, humanTag, kindForTag, rareness, readCatalogue, readCounts, searchTags, tagLabel } from './tags.js';

const CATALOGUE = {
  groups: ['Religion', 'Water', 'Power and telecoms'],
  tags: [
    { tag: 'amenity=place_of_worship', label: 'Place of worship', group: 'Religion', kind: 'worship', geometry: 'point', synonyms: ['church', 'temple'], source: 'OpenStreetMap' },
    { tag: 'building=mosque', label: 'Mosque', group: 'Religion', kind: 'worship', geometry: 'area', synonyms: ['masjid'], source: 'OpenStreetMap' },
    { tag: 'man_made=water_tower', label: 'Water tower', group: 'Water', kind: 'tower', geometry: 'point', synonyms: ['reservoir'], source: 'Overture' },
    { tag: 'power=line', label: 'Power line', group: 'Power and telecoms', kind: null, geometry: 'line', synonyms: ['pylons'], source: 'Overture' },
  ],
};

afterEach(() => forgetTags());

describe('a tag', () => {
  it('reads as words, and is made safe as the routes give it', () => {
    expect(humanTag('man_made=water_tower')).toBe('Water tower');
    expect(humanTag('military=*')).toBe('*');
    expect(cleanEntry({ tag: 'not a tag' })).toBeNull();
    expect(cleanEntry({ tag: 'man_made=mast', count: 3.2 })).toMatchObject({ tag: 'man_made=mast', label: 'Mast', group: 'Other', kind: null, count: 3 });
    expect(cleanEntries({ tags: [CATALOGUE.tags[0], CATALOGUE.tags[0], { tag: '=x' }] })).toHaveLength(1);
  });

  it('says how telling it is in the area, a few there telling the most', () => {
    expect(rareness({})).toBeNull();
    expect(rareness({ count: 0 })).toBe('none');
    expect(rareness({ count: 3 })).toBe('rare');
    expect(rareness({ count: 40 })).toBe('common');
    expect(countText({ count: 1240 })).toBe('1,240 here');
    expect(countText({ count: 0 })).toBe('none mapped');
    expect(countText({})).toBe('');
  });

  it('is found by its label, another word for it or the tag itself, the area’s first', () => {
    const entries = cleanEntries(CATALOGUE);
    expect(searchTags(entries, 'water').map((one) => one.label)).toEqual(['Water tower']);
    expect(searchTags(entries, 'masjid').map((one) => one.label)).toEqual(['Mosque']);
    expect(searchTags(entries, 'power=line').map((one) => one.label)).toEqual(['Power line']);
    expect(searchTags(entries, 'église').map((one) => one.label)).toEqual([]);
    const counted = entries.map((one) => ({ ...one, count: one.label === 'Mosque' ? 2 : 0 }));
    expect(searchTags(counted, '')[0].label).toBe('Mosque');
  });

  it('is grouped as the catalogue orders its groups, and takes its kind or the clue’s', () => {
    expect(groupTags(cleanEntries(CATALOGUE)).map((group) => [group.group, group.entries.length])).toEqual([
      ['Religion', 2],
      ['Water', 1],
      ['Power and telecoms', 1],
    ]);
    expect(kindForTag({ kind: 'tower' }, 'road')).toBe('tower');
    // the engine reads a tag of no family as a kind: the clue carries that one
    expect(kindForTag(cleanEntry({ tag: 'power=line', kind: null, reads_as: 'road' }), 'tower')).toBe('road');
    expect(kindForTag({ kind: null }, 'road')).toBe('road');
    expect(kindForTag({ kind: null }, null, 'line')).toBe('road');
    expect(kindForTag({ kind: null }, null, 'polygon')).toBe('buildings');
  });
});

describe('the tags read from the app', () => {
  it('reads the catalogue once, and names a tag by its label from then on', async () => {
    const api = { get: vi.fn(async () => CATALOGUE) };
    expect(tagLabel('man_made=water_tower')).toBe('Water tower');
    const [one, two] = await Promise.all([readCatalogue(api), readCatalogue(api)]);
    expect(one).toHaveLength(4);
    expect(two).toBe(one);
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(api.get).toHaveBeenCalledWith('/api/landmarks/tags/catalogue');
    expect(tagLabel('amenity=place_of_worship')).toBe('Place of worship');
  });

  it('offers none while the app has no catalogue', async () => {
    expect(await readCatalogue({ get: vi.fn(async () => Promise.reject(new Error('404'))) })).toEqual([]);
  });

  it('reads what a loaded area holds once, with the pack’s offer, and again once a pack is being read', async () => {
    const api = { get: vi.fn(async () => ({ tags: [{ ...CATALOGUE.tags[2], count: 3 }], pack: { state: 'none', offer: 'the Yemen pack (41 MB)' } })) };
    const read = await readCounts('p1', api);
    expect(read).toMatchObject({ read: true, pack: { state: 'none', offer: 'the Yemen pack (41 MB)' } });
    expect(read.entries[0]).toMatchObject({ tag: 'man_made=water_tower', count: 3 });
    await readCounts('p1', api);
    expect(api.get).toHaveBeenCalledTimes(1);
    expect(api.get).toHaveBeenCalledWith('/api/landmarks/tags/p1');
    const reading = { get: vi.fn(async () => ({ tags: [], pack: { state: 'reading' } })) };
    await readCounts('p2', reading);
    await readCounts('p2', reading);
    expect(reading.get).toHaveBeenCalledTimes(2);
    expect(await readCounts(null, api)).toMatchObject({ read: false, entries: [] });
  });
});
