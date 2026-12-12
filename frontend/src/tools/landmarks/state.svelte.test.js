import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { CHECK_SAME_M, createLandmarksState, FRAME_CHECK, ESTIMATE_MS, NAME_PREFIX, POLL_MS, POLL_TRIES, RESCORE_MS, summaryOf, summaryText, UNDO_DEPTH } from './state.svelte.js';
import { clueJson } from '../../lib/landmarks/clues.js';
import { GIVE } from '../../lib/landmarks/draw.js';
import { hereKey } from '../../lib/landmarks/spots.js';

const AREA = [
  { lat: 48.1, lon: 2.5 },
  { lat: 48.12, lon: 2.5 },
  { lat: 48.12, lon: 2.53 },
  { lat: 48.1, lon: 2.53 },
];
const OTHER = AREA.map((p) => ({ lat: p.lat + 0.05, lon: p.lon }));

const RESULT = (of = 1) => ({ of, heat: null, levels: [{ matched: of, places: 12 }], spots: [] });

/** A stand-in for the routes: each answer can be held back to land later. */
function fakeApi(over = {}) {
  return {
    estimate: vi.fn(async () => ({ tiles: 4, cached: 0, megabytes: 38, too_big: false, reason: '' })),
    prepare: vi.fn(async () => ({ id: 'p1', state: 'running', tiles: 4, done: 0, megabytes: 38, missing: [] })),
    status: vi.fn(async () => ({ state: 'done', done: 4 })),
    cancel: vi.fn(async () => ({})),
    score: vi.fn(async () => RESULT()),
    coverage: vi.fn(async () => ({ tiles: [], says: ['thin'] })),
    list: vi.fn(async () => []),
    read: vi.fn(),
    save: vi.fn(async (caseId, name) => ({ name })),
    create: vi.fn(async (caseId, body) => ({ name: body.title })),
    remove: vi.fn(async () => null),
    facts: vi.fn(async () => ({ width: 4000, height: 3000 })),
    ...over,
  };
}

/** A promise held open until the test lets it land. */
function held() {
  let land;
  const promise = new Promise((resolve) => (land = resolve));
  return { promise, land };
}

/** Lets what is due land: a timer set from inside another one is due a millisecond later under fake timers. */
const flush = () => vi.advanceTimersByTimeAsync(1);

/** A store with its area loaded and nothing scored yet. */
async function loaded(api = fakeApi()) {
  const state = createLandmarksState({ api });
  state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
  state.setArea(AREA);
  await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
  await state.prepare();
  await vi.advanceTimersByTimeAsync(POLL_MS);
  return { state, api };
}

beforeEach(() => {
  vi.useFakeTimers();
});

afterEach(() => {
  vi.useRealTimers();
});

describe('the area’s data', () => {
  it('is estimated a moment after the area is drawn, and never for less than three corners', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    state.setArea(AREA.slice(0, 2));
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS * 2);
    expect(api.estimate).not.toHaveBeenCalled();
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS - 10);
    expect(api.estimate).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(10);
    expect(api.estimate).toHaveBeenCalledTimes(1);
    expect(state.estimate.megabytes).toBe(38);
    // nothing asked while no clue is drawn: every kind, read so on the app's side
    expect(api.estimate.mock.calls[0][1]).toEqual({});
    expect(api.prepare).not.toHaveBeenCalled();
  });

  it('is loaded by the press, followed until it is in, then the clues are scored', async () => {
    const api = fakeApi({ status: vi.fn().mockResolvedValueOnce({ state: 'running', done: 2 }).mockResolvedValue({ state: 'done', done: 4 }) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addClue('worship', { click: { u: 0.3, v: 0.5 } });
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    await state.prepare();
    // the clues themselves: the kinds, tags and reach are read off them on the app's side
    // no lens ticked: the search tries lenses, the load reads as far as those tries lay the shapes
    expect(api.prepare).toHaveBeenCalledWith(state.area, { clues: [clueJson(state.clues[0], state.fov)], laid_with: expect.objectContaining({ search_lens: true, search_height: false }) });
    expect(state.loading).toBe(true);
    expect(state.ready).toBe(false);
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.prepared.done).toBe(2);
    expect(api.score).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.ready).toBe(true);
    await flush();
    expect(api.score).toHaveBeenCalledTimes(1);
    expect(api.score.mock.calls[0][0]).toEqual({
      prepared: 'p1',
      area: [
        [48.1, 2.5],
        [48.12, 2.5],
        [48.12, 2.53],
        [48.1, 2.53],
      ],
      clues: [clueJson(state.clues[0], state.fov)],
      laid_with: { fov_deg: Math.round(((state.fov.min + state.fov.max) / 2) * 100) / 100, projection: 'camera', eye_height_m: 1.6, eye: 'standing', search_lens: true, search_height: false },
    });
    expect(state.result.of).toBe(1);
  });

  it('is loaded with no press when all of it is cached already, since nothing is fetched', async () => {
    const api = fakeApi({ estimate: vi.fn(async () => ({ tiles: 4, cached: 4, megabytes: 0, too_big: false })) });
    const state = createLandmarksState({ api });
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(api.prepare).toHaveBeenCalledTimes(1);
  });

  it('is not loaded on its own when too big, or when some must be fetched', async () => {
    const api = fakeApi({ estimate: vi.fn(async () => ({ tiles: 4, cached: 4, megabytes: 0, too_big: true, reason: 'Too big' })) });
    const state = createLandmarksState({ api });
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(api.prepare).not.toHaveBeenCalled();
  });

  it('stops when asked, and the area it was for is left as it was', async () => {
    const api = fakeApi({ status: vi.fn(async () => ({ state: 'running' })) });
    const state = createLandmarksState({ api });
    state.setArea(AREA);
    await state.prepare();
    await state.stopLoading();
    expect(api.cancel).toHaveBeenCalledWith('p1');
    expect(state.loading).toBe(false);
    expect(state.ready).toBe(false);
    await vi.advanceTimersByTimeAsync(POLL_MS * 3);
    expect(api.status).not.toHaveBeenCalled();
  });

  it('says a failed loading', async () => {
    const api = fakeApi({ status: vi.fn(async () => ({ state: 'failed', error: 'OpenFreeMap did not answer' })) });
    const state = createLandmarksState({ api });
    state.setArea(AREA);
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.loadError).toBe('OpenFreeMap did not answer');
    expect(state.ready).toBe(false);
  });

  it('asks again, a little later each time, when the loading goes unanswered, and says it in the end', async () => {
    const status = vi.fn().mockRejectedValueOnce(new Error('Azimut is not running.')).mockRejectedValueOnce(new Error('Azimut is not running.')).mockResolvedValue({ state: 'done', done: 4 });
    const state = createLandmarksState({ api: fakeApi({ status }) });
    state.setArea(AREA);
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    await vi.advanceTimersByTimeAsync(POLL_MS * 2);
    expect(status).toHaveBeenCalledTimes(2);
    expect(state.loading).toBe(true);
    expect(state.loadError).toBe('');
    await vi.advanceTimersByTimeAsync(POLL_MS * 4);
    expect(status).toHaveBeenCalledTimes(3);
    expect(state.ready).toBe(true);

    const lost = vi.fn(async () => {
      throw new Error('Azimut is not running.');
    });
    const other = createLandmarksState({ api: fakeApi({ status: lost }) });
    other.setArea(AREA);
    await other.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS * (2 ** POLL_TRIES));
    expect(lost).toHaveBeenCalledTimes(POLL_TRIES);
    expect(other.loading).toBe(false);
    expect(other.failed).toBe(true);
    expect(other.loadError).toBe('Azimut is not running.');
  });

  it('checks the area against the app’s own limits before asking anything', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    // 1.4° of longitude at 48° N: about 104 km across, and 1.2° north: 133 km
    state.setArea([
      { lat: 48, lon: 2 },
      { lat: 49.2, lon: 2 },
      { lat: 49.2, lon: 3.4 },
    ]);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(state.areaOk).toBe(false);
    expect(state.areaProblem).toBe('The area is too wide: keep it within 120 km either way');
    expect(api.estimate).not.toHaveBeenCalled();
    await state.prepare();
    expect(api.prepare).not.toHaveBeenCalled();
  });

  it('stays usable for a clue whose kind the loaded data lacks, the clue waiting for the next load', async () => {
    const api = fakeApi({ estimate: vi.fn(async () => ({ tiles: 4, cached: 2, megabytes: 38, lacks: { any: true, kinds: ['buildings'], megabytes: 132 } })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addClue('road', { click: { u: 0.5, v: 0.8 } });
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.prepared.kinds).toEqual(['road']);
    const house = state.addClue('buildings', { click: { u: 0.3, v: 0.5 } });
    expect(state.ready).toBe(true);
    expect(state.complete).toBe(false);
    expect(state.unloaded).toEqual(['buildings']);
    expect(state.waiting).toEqual([house.id]);
    expect(state.loadedId).toBe('p1');
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS + RESCORE_MS);
    // scored with both: the engine says what it could not read
    expect(api.score.mock.lastCall[0].clues).toHaveLength(2);
    // nothing all cached: the new kind is not loaded without the press
    expect(api.prepare).toHaveBeenCalledTimes(1);
    state.toggleEye(house.id);
    expect(state.featureLayers[0].data).toEqual({ status: 'lacking', megabytes: 132 });
    // a loading stopped keeps what came in before usable
    api.prepare.mockImplementation(async () => ({ id: 'p2', state: 'running', tiles: 6, done: 4 }));
    api.status.mockImplementation(async () => ({ state: 'running' }));
    await state.prepare();
    await state.stopLoading();
    expect(state.ready).toBe(true);
    expect(state.loadedId).toBe('p1');
    // another area reads none of it
    state.setArea(OTHER);
    expect(state.ready).toBe(false);
    expect(state.waiting).toEqual([]);
  });

  it('waits for a load under way when the app let the data read before go, saying nothing wrong', async () => {
    const gone = Object.assign(new Error('This area’s map data is not loaded yet: load it first.'), { status: 409 });
    const api = fakeApi();
    const { state } = await loaded(api);
    state.addClue('road', { click: { u: 0.5, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.result).not.toBeNull();
    // a new kind loads; meanwhile the app let the first loading go to make room
    api.prepare.mockImplementation(async () => ({ id: 'p2', state: 'running', tiles: 6, done: 4 }));
    api.status.mockImplementation(async () => ({ state: 'running' }));
    api.score.mockImplementation(async () => {
      throw gone;
    });
    state.addClue('buildings', { click: { u: 0.3, v: 0.5 } });
    await state.prepare();
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.error).toBe('');
    expect(state.ready).toBe(false);
    expect(state.result).not.toBeNull();
    // once in, the score follows on the new loading
    api.score.mockImplementation(async () => RESULT(2));
    api.status.mockImplementation(async () => ({ state: 'done', done: 6 }));
    await vi.advanceTimersByTimeAsync(POLL_MS);
    await flush();
    expect(state.ready).toBe(true);
    expect(api.score.mock.lastCall[0].prepared).toBe('p2');
    expect(state.result.of).toBe(2);
    // a 409 with no load under way is said as it is
    api.score.mockImplementation(async () => {
      throw gone;
    });
    state.addClue('tower', { click: { u: 0.6, v: 0.4 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.error).toBe('This area’s map data is not loaded yet: load it first.');
  });

  it('must be loaded again for another area, or for a kind not loaded yet', async () => {
    const { state } = await loaded();
    expect(state.ready).toBe(true);
    state.setArea(OTHER);
    expect(state.ready).toBe(false);
    state.setArea(AREA);
    expect(state.ready).toBe(true);
    state.addClue('rail', { click: { u: 0.5, v: 0.5 } });
    // loaded for every kind while there was no clue: rail is in
    expect(state.ready).toBe(true);
  });

  it('draws where the map is thin only while asked, from the loaded data', async () => {
    const { state, api } = await loaded();
    expect(state.coverage).toBeNull();
    state.setCoverage(true);
    await flush();
    expect(api.coverage).toHaveBeenCalledWith('p1');
    expect(state.coverage.says).toEqual(['thin']);
    state.setCoverage(false);
    expect(state.coverage).toBeNull();
  });
});

describe('live scoring', () => {
  it('scores a moment after a change, once for changes made together', async () => {
    const { state, api } = await loaded();
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    state.updateClue(clue.id, { band: 'near' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS - 10);
    expect(api.score).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(10);
    expect(api.score).toHaveBeenCalledTimes(1);
    expect(api.score.mock.calls[0][0].clues[0]).toMatchObject({ kind: 'road', band: 'near' });
  });

  it('asks nothing again for a change that changes nothing sent', async () => {
    const { state, api } = await loaded();
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    state.setFocus(clue.id);
    state.updateClue(clue.id, { band: 'mid' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(1);
  });

  it('keeps one score on its way at most, the changes made meanwhile sent as one once it lands', async () => {
    const first = held();
    const second = held();
    const api = fakeApi({ score: vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise) });
    const { state } = await loaded(api);
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    for (const band of ['far', 'near', 'mid', 'far']) {
      state.updateClue(clue.id, { band });
      await vi.advanceTimersByTimeAsync(RESCORE_MS);
    }
    // the app scores one at a time: nothing more is asked while the first is out
    expect(api.score).toHaveBeenCalledTimes(1);
    expect(state.scoring).toBe(true);
    first.land(RESULT(1));
    await flush();
    // its clues changed since: it is dropped, and the latest go at once
    expect(state.result).toBeNull();
    expect(api.score).toHaveBeenCalledTimes(2);
    expect(api.score.mock.calls[1][0].clues[0].band).toBe('far');
    second.land(RESULT(2));
    await flush();
    expect(state.result.of).toBe(2);
    expect(state.scoring).toBe(false);
    expect(state.stale).toBe(false);
  });

  it('drops the result when the last clue goes', async () => {
    const { state } = await loaded();
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.result).not.toBeNull();
    state.removeClue(clue.id);
    expect(state.result).toBeNull();
    expect(state.focus).toBeNull();
  });

  it('scores again when the lens changes, since every bearing moves with it', async () => {
    const { state, api } = await loaded();
    state.addClue('road', { click: { u: 0.9, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    state.setLens({ zoom: ['telephoto'] });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(2);
    expect(Math.abs(api.score.mock.calls[1][0].clues[0].bearing)).toBeLessThan(Math.abs(api.score.mock.calls[0][0].clues[0].bearing));
  });

  it('says a refused score, and that the result on show is older than the clues', async () => {
    const api = fakeApi({ score: vi.fn().mockResolvedValueOnce(RESULT()).mockRejectedValueOnce(new Error('Too many clues')) });
    const { state } = await loaded(api);
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    state.updateClue(clue.id, { seen: false });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.error).toBe('Too many clues');
    expect(state.stale).toBe(true);
  });
});

describe('the photo', () => {
  it('takes the file’s lens when it says one, until the zoom is ticked', async () => {
    const api = fakeApi({ facts: vi.fn(async () => ({ width: 4000, height: 3000, focal35_mm: 26 })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    await flush();
    expect(api.facts).toHaveBeenCalledWith('c1', 'media/a.jpg');
    expect(state.lens.file).toBe(true);
    expect(state.fov.max - state.fov.min).toBeLessThan(4);
    state.setLens({ zoom: ['normal'], file: false });
    expect(state.fov).toEqual({ min: 50, max: 85, projection: 'camera' });
  });

  it('reads a panorama Azimut stitched as the stitch says, the same degrees all along', async () => {
    const api = fakeApi({ facts: vi.fn(async () => ({ width: 6000, height: 1500, panorama: { degrees: 140, stitched: 5 } })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/pano.jpg', kind: 'image' }, 'c1');
    await flush();
    expect(state.lens.file).toBe(true);
    expect(state.fileLens).toEqual({ projection: 'panorama', fov: 140 });
    expect(state.fov).toEqual({ min: 112, max: 168, projection: 'panorama' });
    const clue = state.addClue('tower', { click: { u: 0.25, v: 0.5 } });
    // a quarter across, a quarter of the span left
    expect(clueJson(clue, state.fov).bearing).toBeCloseTo(-35, 1);
  });

  it('reads a file from this computer while no case is open, and lets it go with the next one', () => {
    const dropUrl = vi.fn();
    const api = fakeApi();
    const state = createLandmarksState({ api, dropUrl });
    state.setPicture({ url: 'blob:one', kind: 'image', title: 'one.jpg' }, null);
    expect(state.picture).toMatchObject({ path: null, url: 'blob:one', kind: 'image', title: 'one.jpg' });
    expect(api.facts).not.toHaveBeenCalled();
    state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    // nothing of it can be kept in a case
    expect(state.body().picture).toBeNull();
    state.setPicture({ url: 'blob:two', kind: 'image', title: 'two.jpg' }, null);
    expect(state.clues).toHaveLength(0);
    expect(dropUrl).toHaveBeenCalledWith('blob:one');
    state.clear();
    expect(dropUrl).toHaveBeenCalledWith('blob:two');
  });

  it('lets the clues go with another photo, and keeps them for another frame of the same video', async () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/v.mp4', kind: 'video' }, 'c1');
    state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    state.setFrame(12.5);
    expect(state.picture.at).toBe(12.5);
    expect(state.clues).toHaveLength(1);
    state.setPicture({ path: 'media/b.jpg', kind: 'image' }, 'c1');
    expect(state.clues).toHaveLength(0);
  });

  it('moves, edits and deletes a clue, and keeps sure for water alone', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const road = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    const water = state.addClue('water', { side: 'left' });
    expect(state.focus).toBe(water.id);
    state.moveClue(road.id, { u: 1.4, v: -1 });
    expect(state.clues[0].click).toEqual({ u: 1, v: 0 });
    state.updateClue(road.id, { sure: true });
    expect(state.clues[0].sure).toBe(false);
    state.updateClue(water.id, { sure: true });
    expect(state.clues[1].sure).toBe(true);
    state.removeClue(water.id);
    expect(state.focus).toBe(road.id);
  });
});

describe('searches the case keeps', () => {
  it('keep the first places of their answer and say the best on their card', () => {
    expect(summaryOf(null)).toBeNull();
    const spots = Array.from({ length: 8 }, (_, i) => ({ lat: i, lon: i, heading: 10 * i, matched: 4, of: 5, clues: [], holds: [] }));
    const summary = summaryOf({ of: 5, levels: [{ matched: 4, places: 340 }], spots });
    expect(summary.of).toBe(5);
    expect(summary.best).toBe(4);
    expect(summary.spots).toHaveLength(5);
    expect(summary.spots[1]).toEqual({ lat: 1, lon: 1, heading: 10, matched: 4, of: 5, against: null });
    expect(summaryText(summary)).toBe('4 of 5 clues match');
    expect(summaryText({ of: 5, best: 0 })).toBe('no place matches');
    expect(summaryText(null)).toBe('not scored');
    expect(summaryText({ of: null, best: null })).toBe('not scored');
  });

  it('save the setup under its name, rename it in place, and say when it differs from what is kept', async () => {
    // the app numbers a first save past the names taken, the Trash's included
    const create = vi.fn(async () => ({ name: 'Landmarks 2' }));
    const { state, api } = await loaded(fakeApi({ create, list: vi.fn(async () => [{ name: 'Landmarks' }]) }));
    await state.refresh('c1');
    state.addClue('worship', { click: { u: 0.4, v: 0.5 } });
    expect(state.dirty).toBe(true);
    await state.save('c1');
    expect(api.save).not.toHaveBeenCalled();
    const body = api.create.mock.calls[0][1];
    expect(body.title).toBe(NAME_PREFIX);
    expect(body.picture).toEqual({ path: 'media/a.jpg', kind: 'image', time: null, title: 'a.jpg' });
    expect(body.clues).toHaveLength(1);
    expect(body.area).toHaveLength(4);
    expect(body.lens).toMatchObject({ zoom: [], file: false, facing: [] });
    expect(body.lens.aspect).toBeCloseTo(16 / 9, 3);
    expect(state.name).toBe('Landmarks 2');
    expect(state.dirty).toBe(false);
    await state.save('c1');
    expect(api.save).toHaveBeenLastCalledWith('c1', 'Landmarks 2', expect.any(Object));
    expect(api.remove).not.toHaveBeenCalled();
    expect(api.save.mock.lastCall[2].old).toBeUndefined();
    state.setName('Church row');
    await state.save('c1');
    // the name is the file's: the same search is renamed in place, never sent to the Trash
    expect(api.save).toHaveBeenLastCalledWith('c1', 'Church row', expect.objectContaining({ old: 'Landmarks 2' }));
    expect(api.remove).not.toHaveBeenCalled();
    expect(state.bound).toBe('Church row');
  });

  it('keep unsaved what changed while a save was on its way', async () => {
    const out = held();
    const { state } = await loaded(fakeApi({ create: vi.fn(() => out.promise) }));
    state.addClue('worship', { click: { u: 0.4, v: 0.5 } });
    const saving = state.save('c1');
    state.addClue('road', { click: { u: 0.7, v: 0.9 } });
    out.land({ name: 'Landmarks' });
    await saving;
    expect(state.bound).toBe('Landmarks');
    expect(state.dirty).toBe(true);
  });

  it('open unchanged, though the file’s lens lands after the search', async () => {
    const api = fakeApi({ facts: vi.fn(async () => ({ focal35_mm: 26 })) });
    const first = createLandmarksState({ api });
    first.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    await flush();
    expect(first.lens.file).toBe(true);
    first.addClue('worship', { click: { u: 0.8, v: 0.5 } });
    const kept = { name: 'Church row', ...first.body() };

    const facts = held();
    const state = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept), facts: vi.fn(() => facts.promise) }) });
    await state.open('c1', 'Church row');
    expect(state.dirty).toBe(false);
    facts.land({ focal35_mm: 26 });
    await flush();
    expect(state.fileLens).not.toBeNull();
    expect(state.dirty).toBe(false);
  });

  it('open in place of the setup on screen, clues and shapes as they were kept', async () => {
    const api = fakeApi();
    const first = createLandmarksState({ api });
    first.setPicture({ path: 'media/v.mp4', kind: 'video' }, 'c1');
    first.setSize({ width: 4000, height: 3000 });
    first.setFrame(4.25);
    first.setFacing(['sw', 'n', 'bogus']);
    first.setLaid({ lat: 48.11, lon: 2.51, heading: 200 });
    first.setLens({ zoom: ['zoomed'] });
    const clue = first.addClue('buildings', { click: { u: 0.7, v: 0.6 } });
    first.updateClue(clue.id, { band: 'near', shape: { kind: 'polygon', points: [[0, 140], [40, 140], [40, 170]] } });
    first.setArea(AREA);
    const kept = { name: 'Church row', ...first.body() };

    const state = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    state.addClue('road', { click: { u: 0.1, v: 0.1 } });
    await state.open('c1', 'Church row');
    expect(state.name).toBe('Church row');
    expect(state.picture).toMatchObject({ path: 'media/v.mp4', kind: 'video', at: 4.25 });
    expect(state.aspect).toBeCloseTo(4 / 3, 3);
    expect(state.lens).toEqual({ zoom: ['zoomed'], file: false, read: null, search: false });
    expect(state.facing).toEqual(['n', 'sw']);
    expect(state.laid).toEqual({ lat: 48.11, lon: 2.51, heading: 200 });
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0].shape.points[1]).toEqual([40, 140]);
    expect(state.area).toEqual(AREA);
    expect(state.dirty).toBe(false);
    // a saved search with no zoom ticked keeps any lens, whatever its file says
    expect(state.lens.file).toBe(false);
  });

  it('send the facing ticked with the clues, none for any', async () => {
    const { state, api } = await loaded();
    state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls[0][0].facing).toBeUndefined();
    state.setFacing(['ne', 'e']);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls[1][0].facing).toEqual(['ne', 'e']);
  });

  it('are deleted by name, the one on screen then kept by none', async () => {
    const { state, api } = await loaded();
    state.addClue('worship', { click: { u: 0.4, v: 0.5 } });
    await state.save('c1');
    expect(state.name).toBe('Landmarks');
    await state.remove('c1', 'Landmarks');
    expect(api.remove).toHaveBeenCalledWith('c1', 'Landmarks');
    expect(state.bound).toBeNull();
    expect(state.dirty).toBe(true);
    // its name waits in the Trash: a save asks the app for a new one
    expect(state.name).toBe('');
  });

  it('let everything go for a new search, a loading on its way stopped', async () => {
    const api = fakeApi({ status: vi.fn(async () => ({ state: 'running' })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setArea(AREA);
    await state.prepare();
    state.clear();
    expect(api.cancel).toHaveBeenCalledWith('p1');
    expect(state.picture).toBeNull();
    expect(state.area).toEqual([]);
    expect(state.dirty).toBe(false);
    await vi.advanceTimersByTimeAsync(POLL_MS * 3);
    expect(api.status).not.toHaveBeenCalled();
  });
});

/** A road drawn up the middle of the photo, from its foot toward a level horizon. */
const ROAD = [
  [0.5, 0.96],
  [0.5, 0.8],
  [0.5, 0.66],
  [0.5, 0.58],
];
const farthest = (points) => Math.max(...points.map(([x, y]) => Math.hypot(x, y)));

describe('drawing', () => {
  it('starts a new photo with the line out, and keeps the tool said; a stroke is tidied unless asked not to', () => {
    const state = createLandmarksState({ api: fakeApi() });
    expect(state.tool).toBeNull();
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    expect(state.tool).toBe('line');
    state.setTool('outline');
    expect(state.tool).toBe('outline');
    state.setTool('lasso');
    expect(state.tool).toBeNull();
    expect(state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [1, 30], [0, 60]] }).smart).toBe(true);
    expect(state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [1, 30], [0, 60]], tidy: false }).smart).toBe(false);
  });

  it('keeps a long winding trace whole enough to keep its curves', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    // a track winding up the photo, 300 points: once held to 64, it kept 47 of them; it keeps over a hundred now
    const wavy = Array.from({ length: 300 }, (_, i) => [0.5 + 0.05 * Math.sin(i / 5) + 0.02 * Math.sin(i / 1.7), 0.98 - (0.4 * i) / 300]);
    const clue = state.addDrawn({ how: 'photo', form: 'line', stroke: wavy, tidy: false });
    expect(clue.trace.photo.length).toBeGreaterThan(64);
    expect(clue.trace.photo.length).toBeLessThanOrEqual(200);
  });

  it('lays a line drawn on the photo on the plan, and follows the eye and the horizon as they change', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setLens({ zoom: ['normal'] });
    const clue = state.addDrawn({ how: 'photo', form: 'line', stroke: ROAD });
    expect(clue).toMatchObject({ kind: 'road', how: 'photo', on_eye: true });
    expect(state.focus).toBe(clue.id);
    const standing = farthest(state.shapeOf(state.clues[0]).points);
    state.setEye('roof');
    expect(state.camera).toMatchObject({ eye: 'roof', eye_height_m: 8 });
    expect(farthest(state.shapeOf(state.clues[0]).points) / standing).toBeCloseTo(5, 0);
    state.setEye('drone', 100);
    expect(state.camera.eye_height_m).toBe(100);
    state.setHorizon({ v: 0.45, roll: 0 });
    expect(state.camera.horizon.v).toBe(0.45);
    // the routes get the shape where it stands now, and the trace to draw it again
    const sent = state.sent[0];
    expect(sent).toMatchObject({ how: 'photo', kind: 'road', on_eye: true, shape: { kind: 'line' } });
    expect(sent.trace.photo).toEqual(state.clues[0].trace.photo);
  });

  it('holds a clue moved on the plan where it is set, its trace let go', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    const clue = state.addDrawn({ how: 'photo', form: 'line', stroke: ROAD });
    const points = state.shapeOf(state.clues[0]).points;
    state.reshape(clue.id, points.map(([x, y]) => [x * 2, y * 2]));
    expect(state.clues[0]).toMatchObject({ how: 'plan', trace: null, raw: null });
    // the eye changing moves it no more
    state.setEye('roof');
    expect(farthest(state.shapeOf(state.clues[0]).points)).toBeCloseTo(farthest(points) * 2, 0);
  });

  it('draws on the plan anywhere, behind included, and takes the tidying back on asking', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const wobbly = [[-10, -60], [9, -61], [11, -40], [-9, -39], [-10, -58]];
    const clue = state.addDrawn({ how: 'plan', form: 'polygon', stroke: wobbly });
    expect(clue).toMatchObject({ how: 'plan', kind: 'buildings', smart: true });
    expect(state.clues[0].shape.points).toHaveLength(4);
    state.setTidy(clue.id, false);
    expect(state.clues[0].smart).toBe(false);
    expect(state.clues[0].shape.points.length).toBeGreaterThanOrEqual(4);
    state.setTidy(clue.id, true);
    expect(state.clues[0].shape.points).toHaveLength(4);
    // Alt held: as drawn from the start
    const raw = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [3, 40], [-2, 80], [1, 120]], tidy: false });
    expect(raw.smart).toBe(false);
    expect(raw.shape.points).toHaveLength(4);
  });

  it('reads a road from its two edges drawn on the photo, its width said, and lets the other edge go', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setLens({ zoom: ['normal'] });
    const road = state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.4, 0.98], [0.47, 0.62]] });
    state.setEdging(road.id);
    expect(state.edging).toBe(road.id);
    state.setEdge(road.id, [[0.62, 0.98], [0.53, 0.62]]);
    expect(state.edging).toBeNull();
    expect(state.clues[0].trace.edge).toHaveLength(2);
    const shape = state.shapeOf(state.clues[0]);
    expect(shape.width).toBeGreaterThan(0);
    // its middle runs between the two edges
    for (const [x] of shape.points) expect(Math.abs(x)).toBeLessThan(3);
    expect(state.sent[0].trace.edge).toHaveLength(2);
    state.dropEdge(road.id);
    expect(state.clues[0].trace.edge).toBeUndefined();
    // only a road drawn on the photo takes an edge
    const shed = state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[0, 20], [10, 20], [10, 30], [0, 30]] });
    state.setEdging(shed.id);
    expect(state.edging).toBeNull();
  });

  it('lays a stroke on the picture’s edges as an edit of its own, an undo going back to the stroke as drawn', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    expect(state.magnet).toBe(true);
    state.setMagnet(false);
    expect(state.magnet).toBe(false);
    const road = state.addDrawn({ how: 'photo', form: 'line', stroke: ROAD, tidy: false });
    const drawn = state.clues[0].trace.photo;
    const edge = [[0.47, 0.97], [0.48, 0.8], [0.495, 0.6]];
    expect(state.snapTo(road.id, edge, { from: drawn })).toBe(true);
    expect(state.clues[0].trace.photo).toEqual(edge);
    expect(state.clues[0].raw).toEqual(edge);
    state.undo();
    expect(state.clues[0].trace.photo).toEqual(drawn);
    // an answer for a stroke since moved, or a clue since gone, is dropped
    state.retrace(road.id, drawn.map(([u, v]) => [u + 0.01, v]));
    expect(state.snapTo(road.id, edge, { from: drawn })).toBe(false);
    expect(state.snapTo('c9', edge)).toBe(false);
    // a road's other edge, the same way
    state.setEdge(road.id, [[0.6, 0.97], [0.52, 0.6]]);
    const other = state.clues[0].trace.edge;
    expect(state.snapTo(road.id, [[0.61, 0.97], [0.53, 0.6]], { from: other, part: 'edge' })).toBe(true);
    expect(state.clues[0].trace.edge).toEqual([[0.61, 0.97], [0.53, 0.6]]);
  });

  it('says on the map or not for each clue, and the eye standing on a line', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const line = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 30], [0, 300]] });
    expect(line.on_eye).toBe(false);
    state.updateClue(line.id, { on_eye: true, mapped: 'maybe' });
    expect(state.sent[0]).toMatchObject({ on_eye: true, mapped: 'maybe' });
    const tower = state.addClue('tower', { click: { u: 0.6, v: 0.3 } });
    state.updateClue(tower.id, { mapped: 'surely' });
    expect(state.sent[1]).toMatchObject({ how: 'click', mapped: 'surely' });
  });
});

describe('undo and redo', () => {
  it('take back and do again every edit, the photo’s and the plan’s alike', () => {
    const state = createLandmarksState({ api: fakeApi() });
    expect(state.canUndo).toBe(false);
    const tower = state.addClue('tower', { click: { u: 0.6, v: 0.3 } });
    const road = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 30], [0, 300]] });
    state.updateClue(tower.id, { band: 'far' });
    state.setHorizon({ v: 0.4, roll: 0 });
    expect(state.canUndo).toBe(true);
    state.undo();
    expect(state.camera.horizon).toBeNull();
    state.undo();
    expect(state.clues[0].band).toBe('mid');
    state.undo();
    expect(state.clues.map((clue) => clue.id)).toEqual([tower.id]);
    expect(state.canRedo).toBe(true);
    state.redo();
    expect(state.clues.map((clue) => clue.id)).toEqual([tower.id, road.id]);
    state.redo();
    state.redo();
    expect(state.camera.horizon.v).toBe(0.4);
    expect(state.canRedo).toBe(false);
    // a new edit after an undo lets the redone ones go
    state.undo();
    state.removeClue(road.id);
    expect(state.canRedo).toBe(false);
  });

  it('take a drag back as one edit, and a drag that changed nothing as none', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const road = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 30], [0, 300]] });
    const before = state.clues[0].shape.points;
    state.beginGesture();
    for (const k of [1.1, 1.2, 1.3]) state.reshape(road.id, before.map(([x, y]) => [x, y * k]));
    state.endGesture();
    state.beginGesture();
    state.endGesture();
    state.undo();
    expect(state.clues[0].shape.points).toEqual(before);
    state.undo();
    expect(state.clues).toHaveLength(0);
  });

  it('keep a hundred edits, and forget them with another photo', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    const clue = state.addClue('tower', { click: { u: 0.5, v: 0.5 } });
    for (let i = 0; i < UNDO_DEPTH + 20; i += 1) state.moveClue(clue.id, { u: (i % 10) / 10, v: 0.5 });
    let steps = 0;
    while (state.canUndo) {
      state.undo();
      steps += 1;
    }
    expect(steps).toBe(UNDO_DEPTH);
    state.setPicture({ path: 'media/b.jpg', kind: 'image' }, 'c1');
    expect(state.canUndo).toBe(false);
    expect(state.canRedo).toBe(false);
  });

  it('score again after an undo', async () => {
    const { state, api } = await loaded();
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    state.updateClue(clue.id, { band: 'far' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    state.undo();
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(3);
    expect(api.score.mock.calls[2][0].clues[0].band).toBe('mid');
  });

  it('search again on their own while a country pack is read for the area, and stop once it is in', async () => {
    const reading = vi.fn(async () => ({ ...RESULT(), reading: true }));
    const { state, api } = await loaded(fakeApi({ score: reading }));
    state.addClue('tower', { click: { u: 0.5, v: 0.4 }, tag: 'man_made=mast' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(1);
    // the pack still read: the same search is made again a moment after, nothing touched
    await vi.advanceTimersByTimeAsync(4010);
    expect(api.score).toHaveBeenCalledTimes(2);
    expect(api.score.mock.calls[1][0]).toEqual(api.score.mock.calls[0][0]);
    // read: no more
    reading.mockImplementation(async () => ({ ...RESULT(), reading: false }));
    await vi.advanceTimersByTimeAsync(4010);
    expect(api.score).toHaveBeenCalledTimes(3);
    await vi.advanceTimersByTimeAsync(12000);
    expect(api.score).toHaveBeenCalledTimes(3);
  });
});

describe('looks at the imagery', () => {
  it('are set by place and clue, the later look standing in place of the one before, and taken back', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const tower = state.addClue('tower', { click: { u: 0.6, v: 0.3 } });
    state.setCheck({ lat: 48.11, lon: 2.51 }, tower.id, 'yes');
    expect(state.checks).toEqual([{ lat: 48.11, lon: 2.51, clue: tower.id, verdict: 'yes' }]);
    // a metre off is the same place
    state.setCheck({ lat: 48.11001, lon: 2.51 }, tower.id, 'no');
    expect(state.checks).toHaveLength(1);
    expect(state.checks[0].verdict).toBe('no');
    expect(state.checkAt({ lat: 48.11, lon: 2.51 }, tower.id).verdict).toBe('no');
    // another place, another look
    state.setCheck({ lat: 48.12, lon: 2.51 }, tower, 'yes');
    expect(state.checks).toHaveLength(2);
    state.setCheck({ lat: 48.11, lon: 2.51 }, tower.id, null);
    expect(state.checks).toHaveLength(1);
    state.setCheck({ lat: 'x', lon: 2 }, tower.id, 'yes');
    state.setCheck({ lat: 48, lon: 2 }, tower.id, 'maybe');
    expect(state.checks).toHaveLength(1);
    expect(CHECK_SAME_M).toBeGreaterThan(1);
  });

  it('go with every score, for the clues still there, and score again when one comes in', async () => {
    const { state, api } = await loaded();
    const tower = state.addClue('tower', { click: { u: 0.6, v: 0.3 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls[0][0].checks).toBeUndefined();
    state.setCheck({ lat: 48.11, lon: 2.51 }, tower.id, 'yes');
    state.setCheck({ lat: 48.11, lon: 2.52 }, 'c99', 'no');
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(2);
    expect(api.score.mock.calls[1][0].checks).toEqual([{ lat: 48.11, lon: 2.51, clue: tower.id, verdict: 'yes' }]);
  });
});

describe('a search kept with what was drawn', () => {
  it('saves the camera, the looks and the drawn clues, and opens them as they were', async () => {
    const api = fakeApi();
    const first = createLandmarksState({ api });
    first.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    first.setSize({ width: 1920, height: 1080 });
    first.setLens({ zoom: ['normal'] });
    first.setEye('vehicle');
    first.setHorizon({ v: 0.47, roll: 1.5 });
    const road = first.addDrawn({ how: 'photo', form: 'line', stroke: ROAD });
    const shed = first.addDrawn({ how: 'plan', form: 'polygon', stroke: [[30, -40], [50, -40], [50, -25], [30, -25]] });
    first.updateClue(shed.id, { give: { distance: 3, angle: 12, metres: 20 }, mapped: 'surely' });
    first.setCheck({ lat: 48.11, lon: 2.51 }, road.id, 'yes');
    const body = first.body();
    expect(body.camera).toMatchObject({ eye: 'vehicle', eye_height_m: 2.5, horizon: { v: 0.47, roll: 1.5 } });
    expect(body.checks).toHaveLength(1);
    expect(body.clues.map((clue) => clue.how)).toEqual(['photo', 'plan']);
    // a save keeps the analyst's own give, not the photo's floor
    expect(body.clues[0].give).toEqual(GIVE);
    const kept = { name: 'Drawn', ...body };

    const state = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    await state.open('c1', 'Drawn');
    expect(state.camera).toEqual(first.camera);
    expect(state.checks).toEqual(first.checks);
    expect(state.clues[0]).toMatchObject({ how: 'photo', kind: 'road', on_eye: first.clues[0].on_eye });
    expect(state.clues[0].trace.photo).toEqual(first.clues[0].trace.photo);
    expect(state.clues[1]).toMatchObject({ how: 'plan', kind: 'buildings', mapped: 'surely', give: { distance: 3, angle: 12, metres: 20 } });
    expect(state.shapeOf(state.clues[0]).points).toEqual(first.shapeOf(first.clues[0]).points);
    expect(state.dirty).toBe(false);
    expect(state.tool).toBeNull();
    expect(state.canUndo).toBe(false);
    state.setEye('roof');
    expect(state.dirty).toBe(true);
  });

  it('opens a search kept before clues were drawn', async () => {
    const kept = {
      name: 'Old',
      picture: { path: 'media/a.jpg', kind: 'image', time: null, title: 'a.jpg' },
      lens: { zoom: ['normal'], file: false, fov: { min: 50, max: 85, projection: 'camera' }, aspect: 1.7778, facing: [] },
      clues: [{ id: 'c1', kind: 'worship', bearing: -8.2, slack: 4.1, side: null, band: 'far', distance_m: null, seen: true, sure: false, shape: null, click: { u: 0.4, v: 0.5 } }],
      area: null,
      laid: null,
      summary: null,
    };
    const state = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    await state.open('c1', 'Old');
    expect(state.camera).toEqual({ horizon: null, eye_height_m: 1.6, eye: 'standing' });
    expect(state.checks).toEqual([]);
    expect(state.clues[0]).toMatchObject({ how: 'click', kind: 'worship', band: 'far', mapped: 'auto' });
    expect(state.dirty).toBe(false);
  });

  it('is dirty when a look comes in', async () => {
    const { state } = await loaded();
    const tower = state.addClue('tower', { click: { u: 0.6, v: 0.3 } });
    await state.save('c1');
    expect(state.dirty).toBe(false);
    state.setCheck({ lat: 48.11, lon: 2.51 }, tower.id, 'no');
    expect(state.dirty).toBe(true);
  });
});

describe('from above', () => {
  /** A drone's frame of a crossroads with two houses, 1000 × 750. */
  const ROADS = [
    [[0.05, 0.5], [0.95, 0.52]],
    [[0.5, 0.05], [0.49, 0.95]],
  ];
  const HOUSES = [
    [[0.2, 0.2], [0.3, 0.2], [0.3, 0.3], [0.2, 0.3]],
    [[0.65, 0.65], [0.75, 0.65], [0.75, 0.75], [0.65, 0.75]],
  ];

  function traced(state) {
    for (const road of ROADS) state.addDrawn({ how: 'frame', form: 'line', stroke: road, tidy: false });
    for (const house of HOUSES) state.addDrawn({ how: 'frame', form: 'polygon', stroke: house, tidy: false });
  }

  it('takes what a drone’s file says on going above, and says it', async () => {
    const suggest = { view: 'nadir', turn: { deg: 212, give_deg: 10 }, height_m: [102, 138] };
    const api = fakeApi({ aboveMeta: vi.fn(async () => ({ suggest })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/dji.jpg', kind: 'image' }, 'c1');
    await flush();
    expect(api.aboveMeta).toHaveBeenCalledWith('c1', 'media/dji.jpg');
    expect(state.aboveMeta.suggest).toEqual(suggest);
    expect(state.mode).toBe('ground');
    state.setMode('above');
    expect(state.mode).toBe('above');
    expect(state.above).toMatchObject({ view: 'nadir', turn: { deg: 212 }, height_m: [102, 138] });
    expect(state.aboveSaid).toBe('From the file: drone at 120 m, looking straight down, facing 212°');
    // nothing stands alone from above: the point is not a tool there
    state.setTool('point');
    expect(state.tool).toBeNull();
    // what the analyst says next is theirs
    state.setAbove({ height_m: [60, 80] });
    expect(state.aboveSaid).toBe('');
  });

  it('traces the frame as elements, kept apart from the clues, and takes them back with an undo', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addClue('tower', { click: { u: 0.5, v: 0.3 } });
    state.setMode('above');
    expect(state.items).toEqual([]);
    traced(state);
    expect(state.items.map((one) => [one.id, one.kind, one.form])).toEqual([
      ['e1', 'road', 'line'],
      ['e2', 'road', 'line'],
      ['e3', 'buildings', 'polygon'],
      ['e4', 'buildings', 'polygon'],
    ]);
    expect(state.clues).toHaveLength(1);
    state.updateClue('e1', { kind: 'rail', width: 0.03, width_m: 6 });
    expect(state.items[0]).toMatchObject({ kind: 'rail', width: 0.03, width_m: 6 });
    // a line is never a field
    state.updateClue('e1', { kind: 'field' });
    expect(state.items[0].kind).toBe('rail');
    state.retrace('e3', [[0.21, 0.2], [0.3, 0.2], [0.3, 0.3], [0.2, 0.3]]);
    expect(state.items[2].trace.photo[0]).toEqual([0.21, 0.2]);
    state.removeClue('e4');
    expect(state.items).toHaveLength(3);
    state.undo();
    state.undo();
    expect(state.items).toHaveLength(4);
    expect(state.items[2].trace.photo[0]).toEqual([0.2, 0.2]);
    state.setMode('ground');
    expect(state.items).toHaveLength(1);
  });

  it('reads a horizon drawn on an oblique frame as its tilt', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setMode('above');
    state.setHorizon({ v: -0.4, roll: 1 });
    expect(state.above).toMatchObject({ view: 'oblique', horizon: { v: -0.4, roll: 1 } });
    expect(state.horizonNow).toEqual({ v: -0.4, roll: 1 });
    expect(state.camera.horizon).toBeNull();
    // a horizon under the frame's middle is a photo from the ground, and the search says so
    state.setHorizon({ v: 0.7, roll: 0 });
    expect(state.aboveRead.error).toMatch(/from the ground/);
  });

  it('searches the area for the traced frame in place of the clues, once something says its scale', async () => {
    const answer = { view: 'nadir', of: 4, levels: [{ against: 0, found: 4, places: 2 }], spots: [{ lat: 48.11, lon: 2.51, turn: 30, found: 4, against: 0, of: 4 }] };
    const api = fakeApi({ above: vi.fn(async () => answer) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    for (const road of ROADS) state.addDrawn({ how: 'frame', form: 'line', stroke: road, tidy: false });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    // two roads with no width and nothing said: no scale, no search
    expect(api.above).not.toHaveBeenCalled();
    expect(state.aboveRead.error).toMatch(/needs a scale/);
    state.setAbove({ height_m: [80, 120] });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above).toHaveBeenCalledTimes(1);
    expect(api.score).not.toHaveBeenCalled();
    const body = api.above.mock.calls[0][0];
    expect(body.prepared).toBe('p1');
    expect(body.pattern).toMatchObject({ view: 'nadir', frame: { width: 1000, height: 750 }, height_m: [80, 120] });
    expect(body.pattern.elements.map((one) => one.id)).toEqual(['e1', 'e2']);
    expect(state.result.view).toBe('nadir');
    expect(summaryOf(state.result)).toEqual({ of: 4, best: 4, spots: [{ lat: 48.11, lon: 2.51, heading: 30, matched: 4, of: 4, against: 0 }] });
  });

  /** A store searched from above: two roads, a height said, the answer in. */
  async function searchedAbove(over = {}) {
    const answer = () => ({ view: 'nadir', of: 2, levels: [], spots: [{ lat: 48.11, lon: 2.51, turn: 30, found: 2, against: 0, of: 2 }] });
    const api = fakeApi({ above: vi.fn(async () => answer()), ...over });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    for (const road of ROADS) state.addDrawn({ how: 'frame', form: 'line', stroke: road, tidy: false });
    state.setAbove({ height_m: [80, 120] });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    return { state, api };
  }
  const GROUND = [[1000, 0, -500], [0, -750, 375], [0, 0, 1]];
  const readThere = (lat, lon) => ({ lat: lat - 0.0001, lon, turn: 31, found: 2, against: 0, of: 2, ground: GROUND, here: { lat, lon } });

  it('reads the frame where the heat is clicked, on the body searched, its answer the spot picked until another is', async () => {
    const reading = held();
    const { state, api } = await searchedAbove({ aboveAt: vi.fn(() => reading.promise) });
    const searched = api.above.mock.lastCall[0];
    const key = hereKey(48.1121, 2.5122);
    state.select(key);
    expect(api.aboveAt).toHaveBeenCalledWith({ ...searched, lat: 48.1121, lon: 2.5122 });
    // picked at once, nothing to show yet
    expect(state.selected).toBe(key);
    expect(state.result.here).toBeUndefined();
    reading.land(readThere(48.1121, 2.5122));
    await flush();
    expect(state.result.here).toEqual(readThere(48.1121, 2.5122));
    expect(state.result.spots).toHaveLength(1);
    // a spot picked from the list lets it go
    state.select('s:0');
    expect(state.selected).toBe('s:0');
    expect(state.result.here).toBeUndefined();
  });

  it('drops a click read late: another click came after it, or the result changed under it', async () => {
    const [first, second, third] = [held(), held(), held()];
    const aboveAt = vi.fn().mockReturnValueOnce(first.promise).mockReturnValueOnce(second.promise).mockReturnValueOnce(third.promise);
    const { state, api } = await searchedAbove({ aboveAt });
    state.select(hereKey(48.111, 2.511));
    state.select(hereKey(48.112, 2.512));
    first.land(readThere(48.111, 2.511));
    await flush();
    expect(state.result.here).toBeUndefined();
    second.land(readThere(48.112, 2.512));
    await flush();
    expect(state.result.here.here).toEqual({ lat: 48.112, lon: 2.512 });
    // the search changes: what was read on the result before picks nothing, and an answer on its way is dropped
    state.select(hereKey(48.113, 2.513));
    state.setAbove({ height_m: [90, 130] });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above).toHaveBeenCalledTimes(2);
    third.land(readThere(48.113, 2.513));
    await flush();
    expect(state.result.here).toBeUndefined();
    expect(state.selected).toBeNull();
  });

  it('says why a click could not be read, and reads nothing from the ground', async () => {
    const aboveAt = vi.fn(async () => {
      throw new Error('The place clicked lies outside the area searched.');
    });
    const { state } = await searchedAbove({ aboveAt });
    state.select(hereKey(48.2, 2.5));
    await flush();
    expect(state.result.here_error).toBe('The place clicked lies outside the area searched.');
    state.select(null);
    expect(state.result.here_error).toBeUndefined();
    // a result from the ground has no heat to read a frame on
    const ground = await loaded(fakeApi({ aboveAt: vi.fn() }));
    ground.state.addClue('tower', { click: { u: 0.5, v: 0.3 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    ground.state.select(hereKey(48.11, 2.51));
    expect(ground.api.aboveAt).not.toHaveBeenCalled();
  });

  it('sends the looks at the frame laid at a place with the search from above, and none of them from the ground', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 2, levels: [], spots: [] })) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    const tower = state.addClue('tower', { click: { u: 0.5, v: 0.3 } });
    state.setCheck({ lat: 48.11, lon: 2.51 }, tower.id, 'yes');
    state.setCheck({ lat: 48.112, lon: 2.512 }, FRAME_CHECK, 'no');
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.lastCall[0].checks).toEqual([{ lat: 48.11, lon: 2.51, clue: tower.id, verdict: 'yes' }]);
    state.setMode('above');
    for (const road of ROADS) state.addDrawn({ how: 'frame', form: 'line', stroke: road, tidy: false });
    state.setAbove({ height_m: [80, 120] });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above.mock.lastCall[0].checks).toEqual([{ lat: 48.112, lon: 2.512, clue: 'frame', verdict: 'no' }]);
    // both kinds of look are kept with the search
    expect(state.body().checks).toHaveLength(2);
  });

  it('keeps the mode and the frame with the search, and opens them as they were', async () => {
    const first = createLandmarksState({ api: fakeApi() });
    first.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    first.setSize({ width: 4000, height: 3000 });
    first.setMode('above');
    traced(first);
    first.setAbove({ view: 'oblique', tilt_deg: 35, lens: { hfov_deg: 80 }, turn: { deg: 90, give_deg: 15 } });
    first.updateClue('e1', { width_m: 7 });
    const body = first.body();
    expect(body.mode).toBe('above');
    expect(body.above).toMatchObject({ view: 'oblique', tilt_deg: 35, frame: { width: 4000, height: 3000 } });
    expect(body.above.elements[0]).toMatchObject({ id: 'e1', kind: 'road', width_m: 7 });

    const state = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => ({ name: 'Drone', ...body })) }) });
    await state.open('c1', 'Drone');
    expect(state.mode).toBe('above');
    expect(state.above).toMatchObject({ view: 'oblique', tilt_deg: 35, lens: { hfov_deg: 80 }, turn: { deg: 90, give_deg: 15 } });
    expect(state.items).toHaveLength(4);
    expect(state.pattern.frame).toEqual({ width: 4000, height: 3000 });
    expect(state.dirty).toBe(false);
    state.setAbove({ tilt_deg: 40 });
    expect(state.dirty).toBe(true);
  });

  it('names an element more closely than its kind, the last naming said standing, an edit an undo takes back', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 2, levels: [], spots: [] })) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    traced(state);
    state.updateClue('e1', { kind: 'road', tag: 'highway=track' });
    expect(state.items[0]).toMatchObject({ kind: 'road', tag: 'highway=track' });
    state.updateClue('e1', { filter: '[highway=track][surface=sand]' });
    expect(state.items[0].filter).toBe('[highway=track][surface=sand]');
    expect(state.items[0].tag).toBeUndefined();
    // a tag read as a kind an outline does not take names it all the same, its kind kept
    state.updateClue('e3', { kind: 'worship', tag: 'building=mosque', mapped: 'maybe' });
    expect(state.items[2]).toMatchObject({ kind: 'buildings', tag: 'building=mosque', mapped: 'maybe' });
    // a kind picked alone lets the naming go
    state.updateClue('e1', { kind: 'rail', tag: null });
    expect(state.items[0].filter).toBeUndefined();
    state.undo();
    expect(state.items[0].filter).toBe('[highway=track][surface=sand]');
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    const sent = api.above.mock.lastCall[0].pattern.elements;
    expect(sent[0]).toMatchObject({ id: 'e1', kind: 'road', filter: '[highway=track][surface=sand]' });
    expect(sent[2]).toMatchObject({ id: 'e3', kind: 'buildings', tag: 'building=mosque', mapped: 'maybe' });
    // the load is asked for what names them, the switched-off ones left out
    state.setOff('e4', true);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    const needs = api.estimate.mock.lastCall[1];
    expect(needs.kinds).toEqual(['road', 'buildings']);
    expect(needs.elements.map((one) => one.id)).toEqual(['e1', 'e2', 'e3']);
    expect(needs.elements[2].tag).toBe('building=mosque');
    // kept with the search, and read back
    const reopened = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => ({ name: 'Drone', ...state.body() })) }) });
    await reopened.open('c1', 'Drone');
    expect(reopened.items[2]).toMatchObject({ tag: 'building=mosque', mapped: 'maybe' });
  });

  it('asks the search from above to count what is drawn untraced once everything in the frame is said traced', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 4, levels: [], spots: [] })) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    traced(state);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above.mock.lastCall[0].pattern).not.toHaveProperty('complete');
    state.setAbove({ complete: true });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above.mock.lastCall[0].pattern.complete).toBe(true);
    // kept, and read back
    const reopened = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => ({ name: 'Drone', ...state.body() })) }) });
    await reopened.open('c1', 'Drone');
    expect(reopened.above.complete).toBe(true);
  });

  it('reads where the traced roads meet, a press saying they only pass in one edit sent with the search', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 4, levels: [], spots: [] })) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    traced(state);
    // the two roads cross: one junction, the houses none
    expect(state.junctions.map((one) => [one.id, one.kind, one.state])).toEqual([['e1+e2', 'cross', 'auto']]);
    state.sayJunction('e1+e2');
    expect(state.junctions[0].state).toBe('pass');
    expect(state.above.junctions).toEqual([{ a: 'e1', b: 'e2', said: 'pass' }]);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above.mock.lastCall[0].pattern.junctions).toEqual([{ a: 'e1', b: 'e2', said: 'pass' }]);
    state.sayJunction('e1+e2');
    expect(state.junctions[0].state).toBe('meet');
    state.undo();
    expect(state.junctions[0].state).toBe('pass');
    state.undo();
    expect(state.junctions[0].state).toBe('auto');
    // kept with the search
    state.sayJunction('e1+e2');
    expect(state.body().above.junctions).toEqual([{ a: 'e1', b: 'e2', said: 'pass' }]);
  });

  it('lets a word on lines that meet go with a line deleted, so a road drawn after under its id inherits none', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.2, 0.1], [0.2, 0.9]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.6, 0.1], [0.6, 0.9]], tidy: false });
    state.sayJunction('e1+e3');
    expect(state.above.junctions).toEqual([{ a: 'e1', b: 'e3', said: 'pass' }]);
    state.removeClue('e3');
    expect(state.above.junctions).toEqual([]);
    // a new road takes the id e3 again: it crosses e1 with no word of its own
    const again = state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.7, 0.1], [0.7, 0.9]], tidy: false });
    expect(again.id).toBe('e3');
    expect(state.junctions.find((one) => one.id === 'e1+e3').state).toBe('auto');
    // taken back, the road deleted comes back with its word
    state.undo();
    state.undo();
    expect(state.above.junctions).toEqual([{ a: 'e1', b: 'e3', said: 'pass' }]);
    // the app's finds replaced: the same
    state.sayJunction('e1+e2');
    state.removeClue('e2');
    expect(state.above.junctions.map((one) => `${one.a}+${one.b}`)).toEqual(['e1+e3']);
  });

  it('lays a road’s end drawn just short of another onto it, so it makes a T', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    // stops 12 px short, within the reach of 20 px
    const side = state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.4, 0.1], [0.4, 0.5 - 12 / 750]], tidy: false });
    expect(side.trace.photo.at(-1)[1]).toBeCloseTo(0.5, 4);
    expect(state.junctions.map((one) => [one.id, one.kind])).toEqual([['e1+e2', 'T']]);
    // dragged off and let go near it again, as a drag ends
    state.beginGesture();
    state.retrace(side.id, [[0.4, 0.1], [0.42, 0.5 - 15 / 750]]);
    state.joinEnds(side.id);
    state.endGesture();
    expect(state.items[1].trace.photo.at(-1)[1]).toBeCloseTo(0.5, 4);
    state.undo();
    expect(state.items[1].trace.photo.at(-1)[1]).toBeCloseTo(0.5, 4);
    expect(state.items[1].trace.photo.at(-1)[0]).toBeCloseTo(0.4, 4);
  });

  it('sends a vehicle traced from above with the pattern, for its size, never loading nor waiting for it', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 1, levels: [], spots: [] })) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    const car = state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.5, 0.6], [0.52, 0.6], [0.52, 0.61], [0.5, 0.61]], kind: 'vehicle', tidy: false });
    expect(car.kind).toBe('vehicle');
    // the car's length says the scale: the search goes with nothing else said
    expect(state.aboveRead.scale?.from).toContain('vehicles');
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above.mock.lastCall[0].pattern.elements.map((one) => [one.id, one.kind])).toEqual([
      ['e1', 'road'],
      ['e2', 'vehicle'],
    ]);
    expect(state.kinds).toEqual(['road']);
    expect(state.waiting).toEqual([]);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(api.estimate.mock.lastCall[1].kinds).toEqual(['road']);
  });

  it('traces a patch as empty, ruling out buildings, roads or both, loading what it rules out and showing it on its eye', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 1, levels: [], spots: [] })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.2, 0.2], [0.3, 0.2], [0.3, 0.3], [0.2, 0.3]], tidy: false });
    // the area loaded for the house alone
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.prepared.kinds).toEqual(['buildings']);
    const patch = state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.6, 0.6], [0.8, 0.6], [0.8, 0.8], [0.6, 0.8]], tidy: false });
    state.updateClue(patch.id, { kind: 'empty', tag: 'building=yes', mapped: 'maybe' });
    // no building unless said; named by nothing more, never "may be missing"
    expect(state.items[1]).toMatchObject({ kind: 'empty', none: 'buildings' });
    expect(state.items[1]).not.toHaveProperty('tag');
    expect(state.items[1]).not.toHaveProperty('mapped');
    expect(state.kinds).toEqual(['buildings']);
    expect(state.waiting).toEqual([]);
    state.updateClue(patch.id, { none: 'roads' });
    expect(state.items[1].none).toBe('roads');
    expect(state.kinds).toEqual(['road', 'buildings']);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.above.mock.lastCall[0].pattern.elements[1]).toMatchObject({ id: patch.id, kind: 'empty', none: 'roads' });
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(api.estimate.mock.lastCall[1].kinds).toEqual(['road', 'buildings']);
    // what the area loaded lacks (roads): the patch waits for it
    expect(state.waiting).toEqual([patch.id]);
    // its eye shows the roads it rules out
    state.toggleEye(patch.id);
    expect(state.featureLayers.map((layer) => [layer.kind, layer.ids])).toEqual([['road', [patch.id]]]);
    // back to buildings, the patch says nothing of what it ruled out
    state.updateClue(patch.id, { kind: 'buildings' });
    expect(state.items[1]).not.toHaveProperty('none');
    state.undo();
    expect(state.items[1]).toMatchObject({ kind: 'empty', none: 'roads' });
  });

  it('loads the houses too once everything in the frame is said traced', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    expect(state.kinds).toEqual(['road']);
    state.setAbove({ complete: true });
    expect(state.kinds).toEqual(['road', 'buildings']);
  });

  it('says a search from above runs a script while an element is named by a query, so it can be stopped', async () => {
    let land;
    const api = fakeApi({ above: vi.fn(() => new Promise((resolve) => (land = resolve))), cancelQueries: vi.fn(async () => ({ stopped: true })) });
    const { state } = await loaded(api);
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    traced(state);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.scoreRunsScripts).toBe(false);
    land({ view: 'nadir', of: 4, levels: [], spots: [] });
    await flush();
    state.updateClue('e2', { query: 'way[highway=track]({{bbox}});out geom;' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.scoring).toBe(true);
    expect(state.scoreRunsScripts).toBe(true);
    await state.stopScoring();
    expect(api.cancelQueries).toHaveBeenCalledTimes(1);
    expect(state.scoreStopped).toBe(true);
  });

  it('says where the frame on show can be fetched, a video’s moment as caught', () => {
    const state = createLandmarksState({ api: fakeApi() });
    expect(state.frameUrl).toBeNull();
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    expect(state.frameUrl).toBe('/files/c1/media/a.jpg');
    state.setPicture({ path: 'media/v.mp4', kind: 'video' }, 'c1');
    expect(state.frameUrl).toBeNull();
    state.setShot('blob:moment');
    expect(state.frameUrl).toBe('blob:moment');
  });
});

describe('what the review found', () => {
  it('stops saying it scores once an undo takes the clues back to the answer on show', async () => {
    const out = held();
    const api = fakeApi({ score: vi.fn().mockResolvedValueOnce(RESULT(1)).mockReturnValueOnce(out.promise) });
    const { state } = await loaded(api);
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.result.of).toBe(1);
    state.updateClue(clue.id, { band: 'far' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.scoring).toBe(true);
    state.undo();
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    out.land(RESULT(9));
    await flush();
    expect(state.scoring).toBe(false);
    expect(state.result.of).toBe(1);
    expect(state.stale).toBe(false);
  });

  it('never gives a new clue the id a look at the imagery still names', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.2, v: 0.3 } });
    const second = state.addClue('worship', { click: { u: 0.6, v: 0.3 } });
    state.setCheck({ lat: 48.11, lon: 2.51 }, second.id, 'yes');
    state.removeClue(second.id);
    const next = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [0, 90]] });
    expect(next.id).toBe('c3');
    expect(state.addClue('rail', { click: { u: 0.5, v: 0.5 } }).id).toBe('c4');
  });

  it('lets the other mode’s result go on switching, an answer on its way included', async () => {
    const out = held();
    const api = fakeApi({ score: vi.fn().mockResolvedValueOnce(RESULT(1)).mockReturnValueOnce(out.promise) });
    const { state } = await loaded(api);
    const clue = state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(state.result).not.toBeNull();
    state.updateClue(clue.id, { band: 'near' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    state.setMode('above');
    expect(state.result).toBeNull();
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    out.land(RESULT(3));
    await flush();
    // the ground's answer lands while above, with no scale to search: nothing is shown
    expect(state.result).toBeNull();
    expect(state.scoring).toBe(false);
  });

  it('keeps the tilt a horizon gave when the horizon goes from above, so the frame stays readable', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.setHorizon({ v: -0.4, roll: 0 });
    const tilt = Math.round((state.aboveRead.cam.tilt * 180) / Math.PI);
    state.setHorizon(null);
    expect(state.above).toMatchObject({ view: 'oblique', horizon: null, tilt_deg: tilt });
    expect(state.aboveRead.cam).not.toBeNull();
    // an oblique frame said with nothing else is read at the slider's own tilt
    state.setAbove({ tilt_deg: null });
    expect(state.above.tilt_deg).toBe(30);
  });

  it('gives the drone its own height, not the chip before it', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setEye('roof');
    state.setEye('drone');
    expect(state.camera).toMatchObject({ eye: 'drone', eye_height_m: 50 });
    state.setEye('drone', 120);
    state.setEye('drone');
    expect(state.camera.eye_height_m).toBe(120);
  });

  it('stops standing on a line moved off the eye, and keeps one the analyst said stands under it', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const road = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 2], [0, 80]], tidy: false });
    expect(road.on_eye).toBe(true);
    state.reshape(road.id, [[60, 2], [60, 80]]);
    expect(state.clues[0].on_eye).toBe(false);
    const far = state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 30], [0, 90]], tidy: false });
    state.updateClue(far.id, { on_eye: true });
    state.reshape(far.id, [[0, 40], [0, 100]]);
    expect(state.clues[1].on_eye).toBe(true);
  });

  it('takes a drone file’s word for a picture picked while reading from above', async () => {
    const suggest = { view: 'nadir', height_m: [90, 110] };
    const api = fakeApi({ aboveMeta: vi.fn(async () => ({ suggest })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/first.jpg', kind: 'image' }, 'c1');
    await flush();
    state.setMode('above');
    state.setPicture({ path: 'media/second.jpg', kind: 'image' }, 'c1');
    await flush();
    expect(state.above.height_m).toEqual([90, 110]);
    expect(state.aboveSaid).toBe('From the file: drone at 100 m, looking straight down');
  });

  it('keeps each spot’s count of what holds against it', () => {
    expect(summaryOf({ of: 3, levels: [], spots: [{ lat: 1, lon: 2, heading: 10, matched: 2, against: 1, of: 3 }] }).spots[0].against).toBe(1);
    expect(summaryOf({ of: 3, levels: [], spots: [{ lat: 1, lon: 2, turn: 40, found: 2, against: 0, of: 3 }] }).spots[0]).toEqual({ lat: 1, lon: 2, heading: 40, matched: 2, of: 3, against: 0 });
    expect(summaryOf({ of: 3, levels: [], spots: [{ lat: 1, lon: 2, matched: 2, of: 3 }] }).spots[0].against).toBeNull();
  });

  it('lists a stroke over the horizon as left out, numbered in the list order the coach reads', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    const sky = state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.2, 0.3], [0.6, 0.25]] });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    expect(state.skipped).toEqual([sky.id]);
    expect(state.sent.map((one) => one.id)).toEqual(['c2']);
    expect(state.listed[0]).toEqual({ id: 'c1', kind: 'road', how: 'photo', shape: null });
    expect(state.listed[1]).toEqual(state.sent[0]);
  });
});

describe('a clue switched off, a tag, the map showing a kind', () => {
  it('leaves a clue switched off out of the score, keeps it drawn and saved, and takes the switch back with an undo', async () => {
    const { state, api } = await loaded();
    state.addClue('worship', { click: { u: 0.4, v: 0.5 } });
    state.addClue('tower', { click: { u: 0.6, v: 0.45 } });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls.at(-1)[0].clues.map((clue) => clue.id)).toEqual(['c1', 'c2']);
    state.setOff('c1', true);
    expect(state.clues[0].off).toBe(true);
    expect(state.sent.map((clue) => clue.id)).toEqual(['c2']);
    // still listed, numbered as on the photo
    expect(state.listed.map((clue) => clue.id)).toEqual(['c1', 'c2']);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls.at(-1)[0].clues.map((clue) => clue.id)).toEqual(['c2']);
    expect(state.body().clues.map((clue) => [clue.id, clue.off ?? false])).toEqual([
      ['c1', true],
      ['c2', false],
    ]);
    const kept = { name: 'Off', ...state.body() };
    const again = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    await again.open('c1', 'Off');
    expect(again.clues[0].off).toBe(true);
    expect(again.clues[1].off).toBeUndefined();
    state.undo();
    expect(state.clues[0].off).toBeUndefined();
    // every clue off: nothing to score
    state.setOff('c1', true);
    state.setOff('c2', true);
    const asked = api.score.mock.calls.length;
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls.length).toBe(asked);
  });

  it('leaves an element switched off out of the search from above, and out of the scale', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 3, levels: [], spots: [] })) });
    const { state } = await loaded(api);
    state.setMode('above');
    state.setAbove({ height_m: [80, 120] });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.05, 0.5], [0.95, 0.52]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.5, 0.05], [0.49, 0.95]], tidy: false });
    state.setOff('e2', true);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    const body = api.above.mock.calls.at(-1)[0];
    expect(body.pattern.elements.map((one) => one.id)).toEqual(['e1']);
    expect(body.pattern.elements[0]).not.toHaveProperty('off');
    expect(state.body().above.elements.map((one) => [one.id, one.off ?? false])).toEqual([
      ['e1', false],
      ['e2', true],
    ]);
  });

  it('keeps the OpenStreetMap tag a clue names, sends it, and lets it go when a kind is picked', async () => {
    const { state, api } = await loaded();
    state.addClue('tower', { click: { u: 0.5, v: 0.4 }, tag: 'man_made=water_tower' });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[30, -40], [50, -40], [50, -25], [30, -25]], tag: 'building=school' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score.mock.calls.at(-1)[0].clues.map((clue) => clue.tag)).toEqual(['man_made=water_tower', 'building=school']);
    const kept = { name: 'Tagged', ...state.body() };
    const again = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    await again.open('c1', 'Tagged');
    expect(again.clues.map((clue) => clue.tag)).toEqual(['man_made=water_tower', 'building=school']);
    state.updateClue('c1', { kind: 'worship', tag: null });
    expect(state.sent[0]).not.toHaveProperty('tag');
    // a tag the engine would refuse is never kept
    state.addClue('tower', { click: { u: 0.2, v: 0.4 }, tag: 'not a tag' });
    expect(state.clues.at(-1)).not.toHaveProperty('tag');
  });

  it('shows a clue’s kind on the map: read once per loading on the eye’s press, dropped when the area moves', async () => {
    const features = vi.fn(async (id, query) => ({ type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'Point', coordinates: [2.51, 48.11] } }], count: 3, truncated: true, source: 'OpenStreetMap', query }));
    const { state, api } = await loaded(fakeApi({ features }));
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    expect(state.featureLayers).toEqual([]);
    state.toggleEye('c1');
    expect(state.eyes).toEqual(['c1']);
    await vi.advanceTimersByTimeAsync(0);
    expect(features).toHaveBeenCalledWith('p1', { kind: 'tower' }, null);
    expect(state.featureLayers[0]).toMatchObject({ key: 'kind:tower', kind: 'tower', data: { status: 'done', total: 3, truncated: true, source: 'OpenStreetMap' } });
    // a second clue of the same kind shares the layer; asked again, nothing is read again
    state.addClue('tower', { click: { u: 0.6, v: 0.4 } });
    state.toggleEye('c2');
    await vi.advanceTimersByTimeAsync(0);
    expect(state.featureLayers).toHaveLength(1);
    expect(features).toHaveBeenCalledTimes(1);
    // a tag asks for its own
    state.updateClue('c2', { tag: 'man_made=water_tower' });
    await vi.advanceTimersByTimeAsync(0);
    expect(features).toHaveBeenLastCalledWith('p1', { tag: 'man_made=water_tower' }, null);
    // a filter and a script ask for theirs, the script in a body
    state.updateClue('c2', { filter: '[man_made=mast]' });
    await vi.advanceTimersByTimeAsync(0);
    expect(features).toHaveBeenLastCalledWith('p1', { filter: '[man_made=mast]' }, null);
    state.updateClue('c2', { query: 'nwr[man_made=mast]({{bbox}});out;' });
    await vi.advanceTimersByTimeAsync(0);
    expect(features).toHaveBeenLastCalledWith('p1', { query: 'nwr[man_made=mast]({{bbox}});out;' }, null);
    expect(state.featureLayers.find((one) => one.query)).toMatchObject({ key: 'query:nwr[man_made=mast]({{bbox}});out;', data: { status: 'done' } });
    state.updateClue('c2', { tag: 'man_made=water_tower' });
    await vi.advanceTimersByTimeAsync(0);
    // the area moved: its loading is another, read afresh once loaded
    state.setArea(AREA.map((p) => ({ lat: p.lat + 0.001, lon: p.lon })));
    expect(state.featureLayers[0].data.status).toBe('waiting');
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    api.prepare.mockResolvedValueOnce({ id: 'p2', state: 'running', tiles: 4, done: 0, megabytes: 38, missing: [] });
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(features).toHaveBeenCalledWith('p2', { kind: 'tower' }, null);
    state.toggleEye('c1');
    state.toggleEye('c2');
    expect(state.featureLayers).toEqual([]);
  });

  it('shows any kind the map may hold from the Map data layers, a kind too many to draw at once read where the map looks', async () => {
    const VIEW = { south: 48.1, west: 2.5, north: 48.12, east: 2.52 };
    const point = (lon) => ({ type: 'Feature', geometry: { type: 'Point', coordinates: [lon, 48.11] } });
    const features = vi.fn(async (id, query, view) =>
      view ? { type: 'FeatureCollection', features: [point(2.51), point(2.512)], count: 900, in_view: 2, truncated: false } : { type: 'FeatureCollection', features: [point(2.6)], count: 900, truncated: true }
    );
    const { state } = await loaded(fakeApi({ features }));
    // no clue names houses: the layer shows them all the same
    state.toggleLayer('buildings');
    state.toggleLayer('lamp');
    expect(state.layerKinds).toEqual(['buildings']);
    await vi.advanceTimersByTimeAsync(0);
    expect(features).toHaveBeenCalledWith('p1', { kind: 'buildings' }, null);
    expect(state.featureLayers).toMatchObject([{ key: 'kind:buildings', ids: [], data: { total: 900, truncated: true } }]);
    // too many for the whole area: read for the view the map settles on, a moment after
    state.setMapView(VIEW);
    expect(features).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(300);
    expect(features).toHaveBeenLastCalledWith('p1', { kind: 'buildings' }, VIEW);
    expect(state.featureLayers[0].data).toMatchObject({ total: 900, inView: 2, truncated: false });
    expect(state.featureLayers[0].data.features).toHaveLength(2);
    // the same view is not read again; another one is, what is drawn staying until it comes
    state.setMapView({ ...VIEW });
    await vi.advanceTimersByTimeAsync(300);
    expect(features).toHaveBeenCalledTimes(2);
    const slow = held();
    features.mockImplementationOnce(() => slow.promise);
    state.setMapView({ ...VIEW, north: 48.13 });
    await vi.advanceTimersByTimeAsync(300);
    expect(features).toHaveBeenCalledTimes(3);
    expect(state.featureLayers[0].data.features).toHaveLength(2);
    slow.land({ type: 'FeatureCollection', features: [point(2.51)], count: 900, in_view: 1, truncated: false });
    await vi.advanceTimersByTimeAsync(0);
    expect(state.featureLayers[0].data).toMatchObject({ inView: 1 });
    // everything at once, the roads seen from space with it, and nothing
    state.showAllLayers(true);
    expect(state.layerKinds).toEqual(['road', 'rail', 'water', 'buildings', 'trees', 'field', 'worship', 'tower']);
    expect(state.seenOn).toBe(true);
    state.showAllLayers(false);
    expect([state.layerKinds, state.seenOn, state.featureLayers]).toEqual([[], false, []]);
  });

  it('weighs a layer’s kind the loaded data lacks for the next load, never for the search', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.complete).toBe(true);
    state.toggleLayer('trees');
    expect(state.layersLacking).toEqual(['trees']);
    expect(state.featureLayers[0]).toMatchObject({ key: 'kind:trees', data: { status: 'lacking' } });
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(api.estimate.mock.calls.at(-1)[1]).toMatchObject({ kinds: ['trees'] });
    // the search still reads the tower alone, and is not held back by the layer
    expect(state.complete).toBe(true);
    // the search answered on the first loading
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(1);
    expect(state.result).toBeTruthy();
    api.prepare.mockResolvedValueOnce({ id: 'p2', state: 'running', tiles: 6, done: 0, megabytes: 12, missing: [] });
    await state.prepare();
    expect(api.prepare.mock.calls.at(-1)[1]).toMatchObject({ kinds: ['trees'], clues: [expect.objectContaining({ kind: 'tower' })] });
    await vi.advanceTimersByTimeAsync(POLL_MS);
    expect(state.loadedId).toBe('p2');
    expect(state.layersLacking).toEqual([]);
    // a load that only brought the layer's trees leaves the answer standing: nothing is searched again
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(1);
    expect(state.stale).toBe(false);
    // a change to the search is searched on the new loading
    state.updateClue('c1', { band: 'far' });
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).toHaveBeenCalledTimes(2);
    expect(api.score.mock.calls.at(-1)[0].prepared).toBe('p2');
  });
});

describe('a pattern', () => {
  it('searches the things switched on, how close they stand and the pairs, reads its answer as a score’s, and keeps it with the search', async () => {
    const answer = { of: 2, levels: [{ against: 0, matched: 2, places: 3 }], spots: [{ lat: 48.11, lon: 2.51, matched: 2, against: 0, of: 2, items: [{ id: 'p1', state: 'found' }] }] };
    const api = fakeApi({ pattern: vi.fn(async () => answer) });
    const { state } = await loaded(api);
    state.setMode('pattern');
    expect(state.tool).toBeNull();
    state.setTool('line');
    expect(state.tool).toBeNull();
    state.addThing('worship');
    state.addThing('tower', { tag: 'man_made=water_tower' });
    state.addThing('road');
    state.updateClue('p2', { at_least: 2 });
    state.setRadius(400);
    state.addPair();
    state.setOff('p3', true);
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(api.score).not.toHaveBeenCalled();
    const body = api.pattern.mock.calls.at(-1)[0];
    expect(body).toMatchObject({ prepared: 'p1', radius_m: 400, pairs: [{ a: 'p1', b: 'p2', within_m: 200 }] });
    expect(body.items).toEqual([
      { id: 'p1', kind: 'worship', mapped: 'auto' },
      { id: 'p2', kind: 'tower', tag: 'man_made=water_tower', at_least: 2, mapped: 'auto' },
    ]);
    expect(state.result.spots[0].clues).toEqual([{ id: 'p1', state: 'found' }]);
    expect(state.kinds).toEqual(['road', 'worship', 'tower']);
    const kept = { name: 'Together', ...state.body() };
    expect(kept.mode).toBe('pattern');
    const again = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    await again.open('c1', 'Together');
    expect(again.mode).toBe('pattern');
    expect(again.together).toEqual(state.together);
    expect(again.items.map((one) => one.id)).toEqual(['p1', 'p2', 'p3']);
    // a thing taken out takes its pairs with it, and an undo brings both back
    state.removeClue('p1');
    expect(state.together.pairs).toEqual([]);
    state.undo();
    expect(state.together.pairs).toHaveLength(1);
  });
});

describe('where the map opens', () => {
  it('reads the area of the case’s newest search that has one, and none in a case without', async () => {
    const kept = {
      Newest: { name: 'Newest', area: null },
      Older: { name: 'Older', area: [[48.1, 2.5], [48.12, 2.5], [48.12, 2.53]] },
    };
    const api = fakeApi({ list: vi.fn(async () => [{ name: 'Newest' }, { name: 'Older' }]), read: vi.fn(async (caseId, name) => kept[name]) });
    const state = createLandmarksState({ api });
    await state.refresh('c1');
    await vi.waitFor(() => expect(state.lastArea).toHaveLength(3));
    expect(state.lastArea[0]).toEqual({ lat: 48.1, lon: 2.5 });
    // read once while the list stays as it was
    await state.refresh('c1');
    expect(api.read).toHaveBeenCalledTimes(2);
    // as the map lands: where another map tab looks first, else the case's last area
    expect(state.openingFor({ mapSync: true, mapView: { lat: 1, lon: 2, zoom: 9, by: 'satellite' } })).toEqual({ view: { lat: 1, lon: 2, zoom: 9, by: 'satellite' } });
    expect(state.openingFor({ mapSync: true, mapView: { lat: 1, lon: 2, zoom: 9, by: 'landmarks' } })).toEqual({ area: state.lastArea });
    expect(state.openingFor({ mapSync: false, mapView: { lat: 1, lon: 2, zoom: 9, by: 'satellite' } })).toEqual({ area: state.lastArea });
    await state.refresh(null);
    expect(state.lastArea).toEqual([]);
    // no area of the case's: where the other maps look, only while they share one camera
    expect(state.openingFor({ mapSync: true, mapView: { lat: 1, lon: 2, zoom: 9 } })).toEqual({ view: { lat: 1, lon: 2, zoom: 9 } });
    expect(state.openingFor({ mapSync: false, mapView: { lat: 1, lon: 2, zoom: 9 } })).toBeNull();
    expect(state.openingFor({ mapSync: true, mapView: null })).toBeNull();
  });
});

describe('a photo changed beside a pattern', () => {
  it('keeps the pattern, its looks and its undo, and arms no tool', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    state.addThing('worship');
    state.addThing('tower');
    state.setCheck({ lat: 48.11, lon: 2.51 }, 'p1', 'yes');
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    expect(state.tool).toBeNull();
    expect(state.together.items.map((one) => one.id)).toEqual(['p1', 'p2']);
    expect(state.checks).toEqual([{ lat: 48.11, lon: 2.51, clue: 'p1', verdict: 'yes' }]);
    expect(state.canUndo).toBe(true);
    // a stroke has no tool to make it: nothing invisible joins the ground clues
    state.setTool('line');
    expect(state.tool).toBeNull();
    state.setPicture({ path: 'media/b.jpg', kind: 'image', title: 'b.jpg' }, 'c1');
    state.undo();
    expect(state.together.items.map((one) => one.id)).toEqual(['p1']);
    expect(state.clues).toEqual([]);
    // from the ground, another photo starts afresh as before
    state.setMode('ground');
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    state.setPicture({ path: 'media/c.jpg', kind: 'image', title: 'c.jpg' }, 'c1');
    expect(state.clues).toEqual([]);
    expect(state.tool).toBe('line');
    expect(state.canUndo).toBe(false);
  });
});

describe('what the map shows of a kind, kept calm', () => {
  const ROADS = { type: 'FeatureCollection', features: [{ type: 'Feature', geometry: { type: 'LineString', coordinates: [[2.5, 48.1], [2.51, 48.11]] } }], count: 1 };

  it('hands the map the same layers while only a clue moves, and new ones when what is shown changes', async () => {
    const features = vi.fn(async () => ROADS);
    const { state } = await loaded(fakeApi({ features }));
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [0, 60]], tidy: false });
    state.toggleEye('c1');
    await vi.advanceTimersByTimeAsync(0);
    const shown = state.featureLayers;
    expect(shown[0].data.status).toBe('done');
    // a drag, step after step: nothing for the map to draw again
    for (let k = 1; k <= 5; k += 1) state.reshape('c1', [[k, 10], [k, 60]]);
    expect(state.featureLayers).toBe(shown);
    expect(features).toHaveBeenCalledTimes(1);
    // its kind changed: another layer
    state.updateClue('c1', { kind: 'rail' });
    await vi.advanceTimersByTimeAsync(0);
    expect(state.featureLayers).not.toBe(shown);
    expect(state.featureLayers[0].kind).toBe('rail');
  });

  it('asks again a little later for what a pack was still being read for, and keeps what is final', async () => {
    let calls = 0;
    const features = vi.fn(async () => (++calls === 1 ? { type: 'FeatureCollection', features: [], count: 0, note: 'The country pack is being read for this area: what it holds comes in a moment.' } : ROADS));
    const { state } = await loaded(fakeApi({ features }));
    state.addClue('tower', { click: { u: 0.5, v: 0.4 }, tag: 'man_made=mast' });
    state.toggleEye('c1');
    await vi.advanceTimersByTimeAsync(0);
    expect(state.featureLayers[0].data).toMatchObject({ total: 0, final: false });
    await vi.advanceTimersByTimeAsync(4000);
    expect(features).toHaveBeenCalledTimes(2);
    expect(state.featureLayers[0].data).toMatchObject({ total: 1, final: true });
    await vi.advanceTimersByTimeAsync(10_000);
    state.updateClue('c1', { band: 'far' });
    await vi.advanceTimersByTimeAsync(0);
    expect(features).toHaveBeenCalledTimes(2);
  });

  it('reads the map’s features and the score again once a pack lands', async () => {
    const features = vi.fn(async () => ROADS);
    const { state, api } = await loaded(fakeApi({ features }));
    state.addClue('tower', { click: { u: 0.5, v: 0.4 }, tag: 'man_made=mast' });
    state.toggleEye('c1');
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    const scored = api.score.mock.calls.length;
    expect(features).toHaveBeenCalledTimes(1);
    state.packChanged();
    await vi.advanceTimersByTimeAsync(RESCORE_MS);
    expect(features).toHaveBeenCalledTimes(2);
    expect(api.score.mock.calls.length).toBe(scored + 1);
  });
});

describe('a pattern search kept in the case', () => {
  it('saves its things, radius and pairs as the route takes them, and opens again from what the case keeps', async () => {
    const api = fakeApi({ create: vi.fn(async () => ({ name: 'Together' })) });
    const state = createLandmarksState({ api });
    state.setMode('pattern');
    state.addThing('worship');
    state.addThing('tower', { tag: 'man_made=water_tower' });
    state.addThing('water', { tag: 'waterway=river' });
    state.addThing('buildings');
    state.updateClue('p2', { at_least: 3 });
    state.updateClue('p1', { mapped: 'maybe' });
    state.setRadius(750);
    state.addPair();
    state.setOff('p4', true);
    await state.save('c1');
    const sent = api.create.mock.calls[0][1];
    expect(sent.mode).toBe('pattern');
    // the exact body api/landmarks.py `SearchIn.pattern` was checked to take
    expect(sent.pattern).toEqual({
      items: [
        { id: 'p1', kind: 'worship', mapped: 'maybe' },
        { id: 'p2', kind: 'tower', tag: 'man_made=water_tower', at_least: 3, mapped: 'auto' },
        { id: 'p3', kind: 'water', tag: 'waterway=river', mapped: 'auto' },
        { id: 'p4', kind: 'buildings', mapped: 'auto', off: true },
      ],
      radius_m: 750,
      pairs: [{ a: 'p1', b: 'p2', within_m: 200 }],
    });
    // what the case keeps, as the route writes it back: every default said
    const kept = {
      ...sent,
      name: 'Together',
      pattern: {
        items: sent.pattern.items.map((item) => ({ at_least: 1, off: false, ...item })),
        radius_m: 750.0,
        pairs: sent.pattern.pairs.map((pair) => ({ ...pair, within_m: 200.0 })),
      },
    };
    const again = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    await again.open('c1', 'Together');
    expect(again.mode).toBe('pattern');
    expect(again.together).toEqual(state.together);
    expect(again.dirty).toBe(false);
  });
});

describe('the camera, a pasted query, and what a thing is named by', () => {
  const scored = async (state) => {
    state.setArea(AREA);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    await state.prepare();
    await vi.advanceTimersByTimeAsync(POLL_MS * 2);
    await vi.advanceTimersByTimeAsync(RESCORE_MS + 10);
  };

  it('tries lenses while none is ticked, the drawn clues sent with the give the analyst set; told not to, every bearing loose', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.9, 0.95], [0.94, 0.7], [0.97, 0.6]], kind: 'road' });
    await scored(state);
    // no lens ticked: the search tries lenses, the clue sent with the analyst's own give
    const first = api.score.mock.calls.at(-1)[0];
    expect(first.laid_with).toMatchObject({ projection: 'camera', eye_height_m: 1.6, eye: 'standing', search_lens: true, search_height: false });
    expect(first.laid_with.fov_deg).toBeCloseTo((state.fov.min + state.fov.max) / 2, 1);
    expect(first.clues[0].give).toEqual(GIVE);
    // the load is asked with the very camera the score is: one object for the three
    expect(api.estimate.mock.calls.at(-1)[1].laid_with).toEqual(first.laid_with);
    expect(api.prepare.mock.calls.at(-1)[1].laid_with).toEqual(first.laid_with);
    // told not to try: nothing searched, the bearings loose, the area weighed again for that camera
    const weighed = api.estimate.mock.calls.length;
    state.setLens({ search: false });
    await vi.advanceTimersByTimeAsync(RESCORE_MS + 10);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    const loose = api.score.mock.calls.at(-1)[0];
    expect(loose.laid_with).toMatchObject({ search_lens: false, search_height: false });
    expect(loose.clues[0].give).not.toEqual(GIVE);
    expect(api.estimate.mock.calls.length).toBeGreaterThan(weighed);
    expect(api.estimate.mock.calls.at(-1)[1].laid_with).toEqual(loose.laid_with);
    // a height unknown and the lenses tried again: both searched
    state.setLens({ search: true });
    state.setEye('unknown');
    await vi.advanceTimersByTimeAsync(RESCORE_MS + 10);
    expect(api.score.mock.calls.at(-1)[0].laid_with).toMatchObject({ search_lens: true, search_height: true });
  });

  it('stops a score running a script: every query stopped on the app’s side, its answer dropped', async () => {
    let answer = null;
    const api = fakeApi({ score: vi.fn(() => new Promise((resolve) => (answer = resolve))), cancelQueries: vi.fn(async () => ({ stopped: true })) });
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addClue('tower', { click: { u: 0.5, v: 0.4 }, query: 'nwr[man_made=mast]({{bbox}});out;' });
    await scored(state);
    expect(state.scoring).toBe(true);
    expect(state.scoreRunsScripts).toBe(true);
    await state.stopScoring();
    expect(api.cancelQueries).toHaveBeenCalledTimes(1);
    expect(state.scoring).toBe(false);
    expect(state.scoreStopped).toBe(true);
    answer({ of: 1, levels: [], spots: [], all_but_one: [] });
    await vi.advanceTimersByTimeAsync(1);
    expect(state.result).toBeNull();
  });

  it('keeps an eye of unknown height through a save, the route taking a camera it knows', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.setEye('unknown');
    const body = state.body();
    expect(body.camera.eye).toBe('standing');
    expect(body.lens.eye).toBe('unknown');
    const again = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => ({ ...body, name: 'Kept' })) }) });
    await again.open('c1', 'Kept');
    expect(again.camera.eye).toBe('unknown');
  });

  it('takes what the search read as said, the lens about its degrees and the eye at its camera', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.useFitted({ fov_deg: 81.4, eye_height_m: 2.7 });
    expect(state.lens).toEqual({ zoom: [], file: false, read: 81, search: false });
    expect(state.camera).toMatchObject({ eye: 'vehicle', eye_height_m: 2.5 });
    // its lens read as about those degrees, a little either way
    expect(state.fov.min).toBeLessThan(81);
    expect(state.fov.max).toBeGreaterThan(81);
    state.undo();
    expect(state.camera.eye).toBe('standing');
  });

  it('fills a pattern from a pasted query, its pairs kept, what it cannot read left out', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('pattern');
    const taken = state.takeQuery({
      things: [
        { id: 'a', filter: '["amenity"="place_of_worship"]', kind: 'worship' },
        { id: 'b', tag: 'man_made=water_tower', kind: 'tower' },
        { id: 'c', filter: '["shop"]', kind: null },
        // a house number read on the photo: a building, read as a script
        { id: 'd', filter: '["addr:housenumber"~"^7 ?bis$",i]', kind: null },
      ],
      pairs: [{ a: 'a', b: 'b', within_m: 300 }],
      skipped: [{ text: 'is_in', why: 'draw the area instead' }],
    });
    expect(taken.taken).toBe(3);
    expect(taken.left).toEqual([{ text: 'is_in', why: 'draw the area instead' }, { text: '["shop"]', why: 'it reads as none of the eight kinds: run it with Script…' }]);
    expect(state.together.items.map((one) => [one.kind, one.filter ?? one.tag ?? one.query])).toEqual([
      ['worship', '["amenity"="place_of_worship"]'],
      ['tower', 'man_made=water_tower'],
      ['buildings', 'nwr["addr:housenumber"~"^7 ?bis$",i]({{bbox}});\nout center;'],
    ]);
    expect(state.together.pairs).toEqual([{ a: state.together.items[0].id, b: state.together.items[1].id, within_m: 300 }]);
    // from the ground, the things wait in the kind picker
    const ground = createLandmarksState({ api: fakeApi() });
    expect(ground.takeQuery({ things: [{ id: 'a', filter: '["amenity"="cafe"]', kind: 'buildings', label: 'Cafe' }] }).taken).toBe(1);
    expect(ground.queryThings).toEqual([{ kind: 'buildings', filter: '["amenity"="cafe"]', label: 'Cafe' }]);
  });

  it('lets the script editor, its results and a pasted query’s things go with the search', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.openScript({ query: 'nwr[shop];', onuse: () => {} });
    state.setScriptResult({ ok: true, elements: { type: 'FeatureCollection', features: [] }, style: [] });
    state.takeQuery({ things: [{ id: 'a', filter: '[shop]', kind: 'buildings' }] });
    expect(state.scripting).not.toBeNull();
    expect(state.queryThings).toHaveLength(1);
    state.clear();
    expect(state.scripting).toBeNull();
    expect(state.scriptResult).toBeNull();
    expect(state.queryThings).toEqual([]);
  });

  it('takes Street View back whole on undo, its wide lens with its height', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setEye('vehicle');
    expect(state.lens.zoom).toEqual(['wide']);
    state.undo();
    expect(state.camera.eye).toBe('standing');
    expect(state.lens).toEqual({ zoom: [], file: false, read: null, search: true });
    // a lens ticked is an edit of its own too
    state.setLens({ zoom: ['normal'] });
    state.undo();
    expect(state.lens.zoom).toEqual([]);
  });

  it('names a clue by a tag, a filter or a script, one at a time, and a building by its storeys', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const clue = state.addClue('buildings', { click: { u: 0.4, v: 0.6 }, filter: '[building][height>20]' });
    expect(state.clues[0].filter).toBe('[building][height>20]');
    state.updateClue(clue.id, { query: 'nwr[building]({{bbox}});out;' });
    expect(state.clues[0]).toMatchObject({ query: 'nwr[building]({{bbox}});out;' });
    expect(state.clues[0].filter).toBeUndefined();
    state.updateClue(clue.id, { floors: [3, 4], height_m: [10, 14] });
    const sent = state.body().clues[0];
    expect(sent).toMatchObject({ query: 'nwr[building]({{bbox}});out;', floors: [3, 4], height_m: [10, 14] });
    expect(sent.tag).toBeUndefined();
    // a kind picked alone lets the script go; a building's storeys go with another kind
    state.updateClue(clue.id, { kind: 'tower', tag: null });
    expect(state.clues[0].query).toBeUndefined();
    expect(state.clues[0].floors).toBeUndefined();
  });
});
