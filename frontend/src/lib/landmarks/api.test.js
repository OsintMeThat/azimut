import { afterEach, describe, expect, it, vi } from 'vitest';
import { areaJson, areaPoints, areaProblem, createLandmarksApi, frameBlob, landmarksApi, loadingEnded } from './api.js';

const AREA = [
  { lat: 48.1234567, lon: 2.5 },
  { lat: 48.2, lon: 2.6 },
  { lat: 48.15, lon: 2.7 },
];

function answer(body, ok = true, status = 200) {
  return { ok, status, json: async () => body, blob: async () => new Blob(['png']) };
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe('areas', () => {
  it('go to the routes as [lat, lon] corners to a millionth, from either form', () => {
    expect(areaJson(AREA)).toEqual([
      [48.123457, 2.5],
      [48.2, 2.6],
      [48.15, 2.7],
    ]);
    expect(areaJson([[1, 2], [3, 4]])).toEqual([
      [1, 2],
      [3, 4],
    ]);
    expect(areaJson([{ lat: 'x', lon: 1 }, null])).toEqual([]);
    expect(areaPoints([[1, 2]])).toEqual([{ lat: 1, lon: 2 }]);
    expect(areaJson(null)).toEqual([]);
  });
});

describe('the routes', () => {
  it('estimate and load with the area and the kinds, follow and stop a loading by its id', async () => {
    const http = { get: vi.fn(async () => ({})), post: vi.fn(async () => ({})), put: vi.fn(), del: vi.fn() };
    const api = createLandmarksApi(http);
    await api.estimate(AREA, ['road']);
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/estimate', { area: areaJson(AREA), kinds: ['road'] });
    await api.prepare(AREA, ['road', 'water']);
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/prepare', { area: areaJson(AREA), kinds: ['road', 'water'] });
    await api.status('p/1');
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/prepare/p%2F1');
    await api.cancel('p1');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/prepare/p1/cancel', {});
    await api.score({ prepared: 'p1', area: [], clues: [] });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/score', { prepared: 'p1', area: [], clues: [] });
    await api.coverage('p1');
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/coverage/p1');
  });

  it('keep, read and delete a case’s searches by name', async () => {
    const http = { get: vi.fn(async () => []), post: vi.fn(async () => ({})), put: vi.fn(async () => ({})), del: vi.fn(async () => null) };
    const api = createLandmarksApi(http);
    await api.list('my case');
    expect(http.get).toHaveBeenLastCalledWith('/api/cases/my%20case/landmarks');
    await api.read('c1', 'Church row');
    expect(http.get).toHaveBeenLastCalledWith('/api/cases/c1/landmarks/Church%20row');
    await api.create('c1', { title: 'Landmarks 1' });
    expect(http.post).toHaveBeenLastCalledWith('/api/cases/c1/landmarks', { title: 'Landmarks 1' });
    await api.save('c1', 'Landmarks 1', { clues: [] });
    expect(http.put).toHaveBeenLastCalledWith('/api/cases/c1/landmarks/Landmarks%201', { clues: [] });
    await api.remove('c1', 'Landmarks 1');
    expect(http.del).toHaveBeenLastCalledWith('/api/cases/c1/landmarks/Landmarks%201');
    await api.facts('c1', 'media/a b.jpg');
    expect(http.get).toHaveBeenLastCalledWith('/api/horizon/photo?case=c1&path=media%2Fa%20b.jpg');
  });

  it('go through the app’s fetch wrapper by default', async () => {
    const fetch = vi.fn(async () => answer({ tiles: 4, cached: 0, megabytes: 12, too_big: false, reason: '' }));
    vi.stubGlobal('fetch', fetch);
    const said = await landmarksApi.estimate(AREA, ['road']);
    expect(said.megabytes).toBe(12);
    const [url, init] = fetch.mock.calls[0];
    expect(url).toBe('/api/landmarks/estimate');
    expect(init.method).toBe('POST');
    expect(JSON.parse(init.body)).toEqual({ area: areaJson(AREA), kinds: ['road'] });
  });

  it('say the app’s own words when a route refuses', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => answer({ detail: 'The area is too large' }, false, 422)));
    await expect(landmarksApi.prepare(AREA, ['road'])).rejects.toThrow('The area is too large');
  });
});

describe('a loading', () => {
  it('ends in the states the app sends (done, failed, cancelled), and runs until then', () => {
    for (const state of ['done', 'failed', 'cancelled']) expect(loadingEnded(state)).toBe(true);
    for (const state of ['running', 'ready', 'error', undefined]) expect(loadingEnded(state)).toBe(false);
  });
});

describe('the area’s limits', () => {
  /** A square `km` on a side about 48.1° N, 2.5° E. */
  const square = (km) => {
    const dLat = km / 111.195;
    const dLon = km / (111.195 * Math.cos((48.1 * Math.PI) / 180));
    return [
      { lat: 48.1, lon: 2.5 },
      { lat: 48.1 + dLat, lon: 2.5 },
      { lat: 48.1 + dLat, lon: 2.5 + dLon },
      { lat: 48.1, lon: 2.5 + dLon },
    ];
  };

  it('takes what the routes take, and says the rest in plain words', () => {
    expect(areaProblem(square(5))).toBe('');
    expect(areaProblem(square(59))).toBe('');
    expect(areaProblem(square(61))).toBe('The area is too wide: keep it within 60 km either way');
    expect(areaProblem(square(0.11))).toBe('');
    expect(areaProblem(square(0.09))).toBe('The area is too small: draw one of a hectare at least');
    expect(areaProblem(square(5).slice(0, 2))).toBe('Draw at least three corners');
    const many = Array.from({ length: 101 }, (_, i) => ({ lat: 48 + Math.sin(i) * 0.01, lon: 2 + Math.cos(i) * 0.01 }));
    expect(areaProblem(many)).toBe('Keep the area to 100 corners');
  });
});

describe('a frame of a video', () => {
  it('is read by the app at the moment asked', async () => {
    const fetcher = vi.fn(async () => answer(null));
    const blob = await frameBlob('c1', 'media/v.mp4', 12.5, fetcher);
    expect(blob).toBeInstanceOf(Blob);
    const [url, init] = fetcher.mock.calls[0];
    expect(url).toBe('/api/cases/c1/inspect/render-preview');
    expect(JSON.parse(init.body)).toEqual({ path: 'media/v.mp4', time: 12.5, ops: [] });
  });

  it('says so when the app cannot read it', async () => {
    await expect(frameBlob('c1', 'v.mp4', 0, async () => answer(null, false, 500))).rejects.toThrow('could not read this frame');
  });
});
