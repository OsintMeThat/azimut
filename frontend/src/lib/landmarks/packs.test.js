import { describe, expect, it, vi } from 'vitest';
import { cleanLookup, cleanPack, createPacksApi, packArea, packLine, sizeText } from './packs.js';

const AREA = [
  { lat: 16.2, lon: 44.765 },
  { lat: 16.2, lon: 44.805 },
  { lat: 16.165, lon: 44.805 },
];

describe('the country packs', () => {
  it('are asked for an area as the route writes it, the list read only on the press', async () => {
    const api = { get: vi.fn(async () => ({ list: { kept: false }, packs: [], says: '' })), post: vi.fn(async () => ({ id: 'yemen', state: 'downloading', progress: { bytes: 1, total: 4 } })) };
    const packs = createPacksApi(api);
    expect(packArea(AREA)).toBe('16.2,44.765,16.2,44.805,16.165,44.805');
    await packs.lookup(AREA);
    expect(api.get).toHaveBeenLastCalledWith('/api/landmarks/pack?area=16.2%2C44.765%2C16.2%2C44.805%2C16.165%2C44.805');
    await packs.lookup(AREA, { check: true, tag: 'man_made=mast' });
    expect(api.get.mock.calls.at(-1)[0]).toContain('&check=true&tag=man_made%3Dmast');
    expect(await packs.start('yemen')).toMatchObject({ id: 'yemen', state: 'downloading', progress: { bytes: 1, total: 4 } });
    expect(api.post).toHaveBeenCalledWith('/api/landmarks/pack', { id: 'yemen' });
    // removed on the analyst's press: its id in the query, as Geofabrik's ids hold slashes
    api.del = vi.fn(async () => ({ id: 'us/california', state: 'none', freed_mb: 1203.4 }));
    expect(await createPacksApi(api).remove('us/california')).toMatchObject({ id: 'us/california', state: 'none', freedMb: 1203.4 });
    expect(api.del).toHaveBeenCalledWith('/api/landmarks/pack?id=us%2Fcalifornia');
  });

  it('say how each stands, its size first', () => {
    const lookup = cleanLookup({ list: { kept: true }, packs: [{ id: 'yemen', name: 'Yemen', state: 'none', share: 1, megabytes: 41.2 }, { id: 'oman', state: 'kept', data_date: '2026-11-30', age_days: 4 }], says: 'Masts aren’t in the map tiles: the Yemen pack has them.' });
    expect(lookup.listed).toBe(true);
    expect(lookup.packs.map(packLine)).toEqual(['41 MB', 'on this computer · data of 2026-11-30']);
    expect(packLine(cleanPack({ id: 'x', state: 'downloading', progress: { bytes: 1, total: 4 } }))).toBe('downloading · 25%');
    expect(packLine(cleanPack({ id: 'x', state: 'none', megabytes: 4100, too_big: true }))).toBe('4.1 GB, too big to offer here');
    expect(sizeText(0.4)).toBe('under 1 MB');
    expect(sizeText(null)).toBe('');
  });
});
