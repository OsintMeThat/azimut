import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = { get: vi.fn(), post: vi.fn() };
vi.mock('../api.js', () => ({ api }));
const { readPosition } = await import('./whereIs.js');

beforeEach(() => {
  api.get.mockReset().mockRejectedValue(new Error('not a map'));
  api.post.mockReset().mockRejectedValue(new Error('not a position'));
});

describe('where a place is, as somebody typed it', () => {
  it('is read here when it is a pair of numbers, and asked of nobody', async () => {
    expect(await readPosition(' 48.0163, 37.8021 ')).toEqual({ lat: 48.0163, lon: 37.8021 });
    expect([api.get, api.post].map((one) => one.mock.calls)).toEqual([[], []]);
  });

  it('is the point of a map whose address was pasted', async () => {
    api.get.mockResolvedValue({ provider: 'osm', lat: 48.1, lon: 37.2, zoom: 12 });
    expect(await readPosition('https://www.openstreetmap.org/#map=12/48.1/37.2')).toEqual({ lat: 48.1, lon: 37.2 });
    expect(api.get.mock.calls[0][0]).toContain(encodeURIComponent('https://www.openstreetmap.org/#map=12/48.1/37.2'));
  });

  it('is any other form the map reads, a grid square among them', async () => {
    api.post.mockResolvedValue({ lat: 48.2, lon: 37.3 });
    expect(await readPosition('37U DQ 12345 67890')).toEqual({ lat: 48.2, lon: 37.3 });
    expect(api.post).toHaveBeenCalledWith('/api/geo/parse', { text: '37U DQ 12345 67890' });
  });

  it('says what would be read when none of them does, a point off the Earth included', async () => {
    api.post.mockResolvedValue({ lat: 148, lon: 37 });
    for (const text of ['by the river', '148.2, 37.1']) await expect(readPosition(text)).rejects.toThrow('No position could be read from that. Try 50.4501, 30.5234, or the link of a map.');
  });
});
