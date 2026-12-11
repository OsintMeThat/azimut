import { afterEach, describe, expect, it, vi } from 'vitest';
import { areaJson, areaPoints, areaProblem, cleanView, createLandmarksApi, frameBlob, landmarksApi, loadingEnded, needsSignature, viewParam } from './api.js';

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

describe('what an area is loaded for', () => {
  it('weighs again when a clue reaches farther, not when it is nudged', () => {
    const tower = { id: 'c1', kind: 'tower', band: 'mid', distance_m: 812 };
    const road = { id: 'c2', kind: 'road', shape: { kind: 'line', points: [[0, 20], [10, 400]] } };
    const key = (clues) => JSON.stringify(needsSignature({ clues }));
    expect(key([tower, road])).toBe(key([{ ...tower, distance_m: 806 }, road]));
    expect(key([tower, road])).not.toBe(key([{ ...tower, distance_m: 4000 }, road]));
    expect(key([tower, road])).not.toBe(key([tower, { ...road, tag: 'highway=track' }]));
    expect(key([tower, road])).toBe(key([road, tower]));
    const pattern = { items: [{ id: 'p1', kind: 'worship' }], radius_m: 500 };
    expect(needsSignature({ pattern })).toEqual({ items: [['worship', '']], radius: 500, pairs: [] });
    expect(needsSignature({ kinds: ['water', 'road'] })).toEqual({ kinds: ['road', 'water'] });
    // the kinds the layers show beside the clues or a pattern's things move the load as well
    expect(needsSignature({ pattern, kinds: ['trees'] })).toEqual({ items: [['worship', '']], radius: 500, pairs: [], shown: ['trees'] });
    // from above: the kinds and what names each element, never where it lies on the frame
    const track = { id: 'e1', kind: 'road', tag: 'highway=track', shape: { kind: 'line', points: [[0, 0], [1, 1]] } };
    const elements = (list) => JSON.stringify(needsSignature({ kinds: ['road'], elements: list }));
    expect(elements([track])).toBe(elements([{ ...track, shape: { kind: 'line', points: [[0.2, 0], [1, 0.9]] } }]));
    expect(elements([track])).not.toBe(elements([{ ...track, tag: 'highway=path' }]));
    expect(needsSignature({ kinds: ['road'], elements: [track] })).toEqual({ kinds: ['road'], elements: [['road', 'highway=track']] });
    // the camera the clues were laid with moves the load: a search let try weighs it again
    const said = { fov_deg: 66, eye_height_m: 1.6, eye: 'standing', projection: 'camera', search_lens: false, search_height: false };
    expect(JSON.stringify(needsSignature({ clues: [tower], laid_with: said }))).not.toBe(JSON.stringify(needsSignature({ clues: [tower], laid_with: { ...said, search_lens: true } })));
    expect(JSON.stringify(needsSignature({ clues: [tower], laid_with: said }))).toBe(JSON.stringify(needsSignature({ clues: [tower], laid_with: { ...said, fov_deg: 66.2 } })));
  });
});

describe('the routes', () => {
  it('estimate and load with the area and what is asked of it, follow and stop a loading by its id', async () => {
    const http = { get: vi.fn(async () => ({})), post: vi.fn(async () => ({})), put: vi.fn(), del: vi.fn() };
    const api = createLandmarksApi(http);
    const clues = [{ id: 'c1', kind: 'road', band: 'far', bearing: 0, slack: 3 }];
    await api.estimate(AREA, { clues });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/estimate', { area: areaJson(AREA), clues });
    // the area loaded already named: the estimate says what it lacks
    await api.estimate(AREA, { clues }, 'p1');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/estimate', { area: areaJson(AREA), clues, prepared: 'p1' });
    await api.prepare(AREA, { kinds: ['road', 'water'] });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/prepare', { area: areaJson(AREA), kinds: ['road', 'water'] });
    await api.status('p/1');
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/prepare/p%2F1');
    await api.cancel('p1');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/prepare/p1/cancel', {});
    // every query running, those inside a score included
    await api.cancelQueries();
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/overpass/cancel', { run: 'all' });
    await api.score({ prepared: 'p1', area: [], clues: [] });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/score', { prepared: 'p1', area: [], clues: [] });
    // a click on the heat from above is read with the search's own body
    await api.aboveAt({ prepared: 'p1', area: [], pattern: {}, lat: 13.17, lon: 43.8 });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/above/at', { prepared: 'p1', area: [], pattern: {}, lat: 13.17, lon: 43.8 });
    // a script's eye: in a body, as a query outgrows a URL; a filter's in the query string
    await api.features('p1', { query: 'nwr[shop]({{bbox}});out;' });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/features/p1', { query: 'nwr[shop]({{bbox}});out;' });
    await api.features('p1', { filter: '[shop]' });
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/features/p1?filter=%5Bshop%5D');
    await api.coverage('p1');
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/coverage/p1');
    // the part of the area the map shows, for a kind too many to draw at once and for the roads seen from space
    const view = { south: 13.5, west: 44.0, north: 13.5123456789, east: 44.02 };
    await api.features('p1', { kind: 'buildings' }, view);
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/features/p1?kind=buildings&view=13.5%2C44%2C13.512346%2C44.02');
    await api.features('p1', { query: 'nwr[shop];out;' }, view);
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/features/p1', { query: 'nwr[shop];out;', view: '13.5,44,13.512346,44.02' });
    await api.seen('p1', view);
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/seen/p1?view=13.5,44,13.512346,44.02');
    // a view that is no box is left out of the ask
    await api.seen('p1', { south: 1, west: 2, north: 1, east: 3 });
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/seen/p1');
  });

  it('read the map’s view as a box on the earth, or none', () => {
    expect(cleanView({ south: -95, west: -200, north: 10, east: 20 })).toEqual({ south: -90, west: -180, north: 10, east: 20 });
    expect(cleanView({ south: 10, west: 0, north: 5, east: 1 })).toBeNull();
    expect(cleanView({ south: 1, west: 0, north: 2 })).toBeNull();
    expect(viewParam(null)).toBeNull();
    expect(viewParam({ south: 1.0000004, west: 2, north: 3, east: 4 })).toBe('1,2,3,4');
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
    const said = await landmarksApi.estimate(AREA, { kinds: ['road'] });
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
    expect(areaProblem(square(121))).toBe('The area is too wide: keep it within 120 km either way');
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
