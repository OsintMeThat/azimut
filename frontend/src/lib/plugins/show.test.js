// @vitest-environment happy-dom
/**
 * `host.show`: each view read through the API first, then written as the handoff its
 * tool takes up and the tool switched, or refused with nothing moved.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const mocks = vi.hoisted(() => ({ get: vi.fn() }));
vi.mock('../api.js', () => ({ api: { get: mocks.get, post: vi.fn(), put: vi.fn(), patch: vi.fn(), del: vi.fn() } }));

const { showTarget, localWhen, SHOW_VIEWS } = await import('./show.js');
const { caseState, uiState } = await import('../state.svelte.js');
const { takeSeek } = await import('../../tools/inspect/handoff.js');

const missing = () => Object.assign(new Error('not found'), { status: 404 });

/** The server, as a table of the paths a test lets it answer. */
function serve(routes) {
  mocks.get.mockImplementation(async (path) => {
    if (Object.hasOwn(routes, path)) return routes[path];
    throw missing();
  });
}

const HANDOFFS = ['viewMedia', 'focusMedia', 'inspectPath', 'gotoCoords', 'skyAt', 'openLandmarks', 'openProof', 'geolocateRef', 'openNotebook'];

beforeEach(() => {
  caseState.current = { id: 'c1', name: 'Port watch' };
  uiState.tool = 'overview';
  for (const key of HANDOFFS) uiState[key] = null;
});
afterEach(() => vi.clearAllMocks());

describe('a file', () => {
  const video = { path: 'media/clip.mp4', kind: 'video', title: 'Clip', filename: 'clip.mp4', thumbnail: 'thumbs/clip.jpg', thumb_state: 'ready' };

  it('opens in the Media viewer, a video standing at its moment', async () => {
    serve({ '/api/cases/c1/media/item?path=media%2Fclip.mp4': video });
    const moved = vi.fn();
    expect(await showTarget({ view: 'media', path: 'media/clip.mp4', at: 12.5 }, { moved })).toEqual({ shown: true });
    expect(uiState.tool).toBe('media');
    expect(uiState.viewMedia).toEqual({
      path: 'media/clip.mp4', at: 12.5, forPlugin: true,
      item: { path: 'media/clip.mp4', kind: 'video', title: 'Clip', filename: 'clip.mp4', thumbnail: 'thumbs/clip.jpg', thumb_state: 'ready' },
    });
    expect(moved).toHaveBeenCalledTimes(1);
  });

  it('opens in Inspect, a video at its moment', async () => {
    serve({ '/api/cases/c1/media/item?path=media%2Fclip.mp4': video });
    expect(await showTarget({ view: 'inspect', path: 'media/clip.mp4', at: 3 })).toEqual({ shown: true });
    expect(uiState.tool).toBe('inspect');
    expect(uiState.inspectPath).toBe('media/clip.mp4');
    expect(takeSeek('media/clip.mp4')).toBe(3);
  });

  it('is refused when it is not there, cannot be shown, or the moment is no number', async () => {
    serve({ '/api/cases/c1/media/item?path=docs%2Fplan.pdf': { path: 'docs/plan.pdf', kind: 'file' } });
    expect(await showTarget({ view: 'media', path: 'media/gone.jpg' })).toEqual({ shown: false, reason: 'no file at media/gone.jpg in this case' });
    expect(await showTarget({ view: 'media', path: 'docs/plan.pdf' })).toEqual({ shown: false, reason: 'the viewer shows pictures, videos and sounds' });
    expect(await showTarget({ view: 'inspect', path: 'docs/plan.pdf' })).toEqual({ shown: false, reason: 'Inspect opens pictures and videos' });
    expect(await showTarget({ view: 'media', path: 'media/clip.mp4', at: 'noon' })).toEqual({ shown: false, reason: 'at is a number of seconds' });
    expect(await showTarget({ view: 'media' })).toMatchObject({ shown: false });
    expect(uiState.tool).toBe('overview');
    expect(uiState.viewMedia).toBeNull();
  });
});

describe('the map', () => {
  const PROVIDERS = [{ id: 'esri-world-imagery' }, { id: 'esri-wayback' }, { id: 'sentinel2' }];
  const RELEASES = { releases: [{ release: 300, date: '2024-06-01' }, { release: 200, date: '2023-01-15' }, { release: 100, date: '2021-03-10' }] };

  it('flies there with the imagery asked for', async () => {
    serve({ '/api/satellite/providers': PROVIDERS });
    expect(await showTarget({ view: 'satellite', lat: 12.6, lon: 43.3, zoom: 40, source: 'esri-world-imagery' })).toEqual({ shown: true });
    expect(uiState.tool).toBe('satellite');
    expect(uiState.gotoCoords).toEqual({ lat: 12.6, lon: 43.3, zoom: 22, provider: 'esri-world-imagery' });
    // no source asked, no source changed, and no catalogue read
    mocks.get.mockClear();
    await showTarget({ view: 'satellite', lat: 1, lon: 2 });
    expect(uiState.gotoCoords).toEqual({ lat: 1, lon: 2 });
    expect(mocks.get).not.toHaveBeenCalled();
  });

  it('shows a Wayback release by its number, or the last one published by a day', async () => {
    serve({ '/api/satellite/providers': PROVIDERS, '/api/satellite/wayback/releases': RELEASES });
    await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'esri-wayback', date: 200 });
    expect(uiState.gotoCoords).toMatchObject({ provider: 'esri-wayback', release: 200 });
    await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'esri-wayback', date: '100' });
    expect(uiState.gotoCoords.release).toBe(100);
    await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'esri-wayback', date: '2023-12-31' });
    expect(uiState.gotoCoords.release).toBe(200);
    expect(await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'esri-wayback', date: '2020-01-01' })).toEqual({
      shown: false, reason: 'no Wayback release by that number or published by that day',
    });
    expect(await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'esri-wayback', date: 7 })).toMatchObject({ shown: false });
  });

  it('takes no date it would spend quota on, nor a source or a point that is none', async () => {
    serve({ '/api/satellite/providers': PROVIDERS });
    expect(await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'sentinel2', date: '2024-05-01' })).toEqual({
      shown: false,
      reason: 'a date is taken with source esri-wayback only: a Sentinel day spends Copernicus quota, so the analyst picks it on the map',
    });
    expect(await showTarget({ view: 'satellite', lat: 1, lon: 2, source: 'mapbox' })).toEqual({
      shown: false, reason: 'no imagery source mapbox here; /api/satellite/providers lists them',
    });
    expect(await showTarget({ view: 'satellite', lat: 91, lon: 2 })).toEqual({ shown: false, reason: 'lat and lon name a point on Earth' });
    expect(uiState.gotoCoords).toBeNull();
  });
});

describe('Sun and moon', () => {
  it('opens at a local time there, as Coords & Sky hands it over', async () => {
    expect(await showTarget({ view: 'sun', lat: 12.6, lon: 43.3, when: '2024-05-01T06:30' })).toEqual({ shown: true });
    expect(uiState.tool).toBe('satellite');
    expect(uiState.gotoCoords).toEqual({ lat: 12.6, lon: 43.3 });
    expect(uiState.skyAt).toEqual({ lat: 12.6, lon: 43.3, date: '2024-05-01', time: '06:30' });
  });

  it('reads an instant on the point\'s own clock, and a day as a day', async () => {
    serve({ '/api/geo/zone?lat=12.61&lon=43.31': { name: 'Asia/Aden' } });
    await showTarget({ view: 'sun', lat: 12.61, lon: 43.31, when: '2024-05-01T22:30:00Z' });
    expect(uiState.skyAt).toEqual({ lat: 12.61, lon: 43.31, date: '2024-05-02', time: '01:30' });
    await showTarget({ view: 'sun', lat: 12.61, lon: 43.31, when: '2024-05-01' });
    expect(uiState.skyAt).toEqual({ lat: 12.61, lon: 43.31, date: '2024-05-01' });
  });

  it('is refused a time it cannot read', async () => {
    expect(await showTarget({ view: 'sun', lat: 1, lon: 2, when: 'dawn' })).toMatchObject({ shown: false });
    expect(await showTarget({ view: 'sun', lat: 1, lon: 2 })).toMatchObject({ shown: false });
    expect(await localWhen('2024-05-01T10:00+03:00', { lat: 0, lon: 0 }, async () => '')).toEqual({
      error: 'the time zone at that point could not be read',
    });
  });
});

describe('saved work', () => {
  it('opens a Landmarks search under the name the case keeps it by', async () => {
    serve({ '/api/cases/c1/landmarks/Quay%20crane': { name: 'quay-crane', title: 'Quay crane' } });
    expect(await showTarget({ view: 'landmarks', search: 'Quay crane' })).toEqual({ shown: true });
    expect(uiState.openLandmarks).toBe('quay-crane');
    expect(uiState.tool).toBe('landmarks');
    expect(await showTarget({ view: 'landmarks', search: 'gone' })).toEqual({ shown: false, reason: 'no Landmarks search named gone in this case' });
  });

  it('opens a proof', async () => {
    serve({ '/api/cases/c1/proofs/harbour': { title: 'Harbour' } });
    expect(await showTarget({ view: 'proof', name: 'harbour' })).toEqual({ shown: true });
    expect(uiState.openProof).toBe('harbour');
    expect(uiState.tool).toBe('proof');
  });

  it('needs a case open for what a case holds', async () => {
    caseState.current = null;
    for (const target of [
      { view: 'media', path: 'a.jpg' }, { view: 'inspect', path: 'a.jpg' }, { view: 'landmarks', search: 'x' },
      { view: 'proof', name: 'x' }, { view: 'geolocate', lead: 'ld1' },
    ]) expect(await showTarget(target)).toEqual({ shown: false, reason: 'no case is open' });
    expect(mocks.get).not.toHaveBeenCalled();
  });

  it('moves nothing when the case changed while it was read', async () => {
    mocks.get.mockImplementation(async () => {
      caseState.current = { id: 'c2', name: 'Other' };
      return { title: 'Harbour' };
    });
    expect(await showTarget({ view: 'proof', name: 'harbour' })).toEqual({ shown: false, reason: 'another case was opened meanwhile' });
    expect(uiState.tool).toBe('overview');
  });
});

describe('geolocate', () => {
  const held = { video: 'media/clip.mp4', id: 'sc1', start: 1, end: 4, label: 'Bridge', order: 0, file_kind: 'video' };

  it('opens a lead of the scene being geolocated on the map, its video beside it', async () => {
    serve({ '/api/cases/c1/geolocating/gathered': { geolocating: held, leads: [{ id: 'ld1', n: 1, lat: 12.6, lon: 43.3 }] } });
    expect(await showTarget({ view: 'geolocate', lead: 'ld1' })).toEqual({ shown: true });
    expect(uiState.tool).toBe('satellite');
    expect(uiState.gotoCoords).toEqual({ lat: 12.6, lon: 43.3 });
    expect(uiState.geolocateRef).toMatchObject({ video: 'media/clip.mp4', draft: 'sc1', label: 'Bridge', kind: 'video' });
    expect(await showTarget({ view: 'geolocate', lead: 'ld9' })).toEqual({ shown: false, reason: 'no lead ld9 on the scene being geolocated' });
  });

  it('says there is no lead when no scene is being geolocated', async () => {
    serve({ '/api/cases/c1/geolocating/gathered': { geolocating: null } });
    expect(await showTarget({ view: 'geolocate', lead: 'ld1' })).toEqual({
      shown: false, reason: 'no scene is being geolocated, and a lead belongs to one',
    });
  });

  it('opens a place as the case opens one, at its zoom and its turn', async () => {
    serve({
      '/api/cases/c1/entities/pl1/chain': { entity: { id: 'pl1', type: 'place', label: 'Quay', attrs: { lat: 12.6, lon: 43.3, zoom: 17, bearing: 30 } } },
      '/api/cases/c1/entities/md1/chain': { entity: { id: 'md1', type: 'media', attrs: { path: 'a.jpg' } } },
    });
    expect(await showTarget({ view: 'geolocate', place: 'pl1' })).toEqual({ shown: true });
    expect(uiState.tool).toBe('satellite');
    expect(uiState.gotoCoords).toEqual({ lat: 12.6, lon: 43.3, zoom: 17, bearing: 30 });
    expect(await showTarget({ view: 'geolocate', place: 'md1' })).toEqual({ shown: false, reason: 'no place md1 in this case' });
    expect(await showTarget({ view: 'geolocate', place: 'pl1', lead: 'ld1' })).toEqual({ shown: false, reason: 'geolocate takes a lead id or a place id' });
  });
});

it('names every view it shows', () => {
  expect(SHOW_VIEWS).toEqual(['media', 'inspect', 'satellite', 'landmarks', 'sun', 'proof', 'geolocate', 'note', 'library', 'wall']);
});

it('opens a wall by its name', async () => {
  serve({ '/api/cases/c1/walls/North%20front': { name: 'North front', spec: {} } });
  expect(await showTarget({ view: 'wall', name: 'North front' })).toEqual({ shown: true });
  expect(uiState.openWall).toBe('North front');
  expect(uiState.tool).toBe('wall');
  expect(await showTarget({ view: 'wall', name: 'South' })).toEqual({ shown: false, reason: 'no wall named South in this case' });
  expect(await showTarget({ view: 'wall' })).toEqual({ shown: false, reason: 'a wall is named as /api/cases/{case}/walls lists it' });
});

describe('the Notebook', () => {
  it('opens a note read as its page at a line, or written, as the app opens one', async () => {
    const { reading } = await import('../notes/libraries.svelte.js');
    serve({ '/api/cases/c1/notes/e_1': { text: '# Lead' }, '/api/cases/c1/notes': { text: '' } });
    expect(await showTarget({ view: 'note', note: 'e_1', line: 12, read: true })).toEqual({ shown: true });
    expect(uiState.openNotebook).toEqual({ noteId: 'e_1', line: 12 });
    expect(uiState.tool).toBe('notebook');
    expect(reading.read).toBe(true);
    expect(await showTarget({ view: 'note', note: 'case', read: false })).toEqual({ shown: true });
    expect(uiState.openNotebook).toEqual({ noteId: null });
    expect(reading.read).toBe(false);
    expect(await showTarget({ view: 'note', note: 'gone' })).toEqual({ shown: false, reason: 'no note gone in this case' });
    expect(await showTarget({ view: 'note', note: 'e_1', line: -1 })).toEqual({ shown: false, reason: "line counts the note's lines from 0" });
  });

  it('opens a library on its cover, read, or Folders', async () => {
    const { reading } = await import('../notes/libraries.svelte.js');
    serve({ '/api/cases/c1/libraries': { items: [{ id: 'e_lib', title: 'For the lawyer' }] } });
    expect(await showTarget({ view: 'library', library: 'e_lib' })).toEqual({ shown: true });
    expect(uiState.openNotebook).toEqual({ library: 'e_lib' });
    expect(reading.read).toBe(true);
    expect(await showTarget({ view: 'library', library: 'folders' })).toEqual({ shown: true });
    expect(await showTarget({ view: 'library', library: 'e_none' })).toEqual({ shown: false, reason: 'no library e_none in this case' });
  });
});
