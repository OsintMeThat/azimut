import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createLandmarksState, ESTIMATE_MS, NAME_PREFIX, POLL_MS, POLL_TRIES, RESCORE_MS, summaryOf, summaryText } from './state.svelte.js';
import { clueJson } from '../../lib/landmarks/clues.js';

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
    // every kind while no clue names one
    expect(api.estimate.mock.calls[0][1]).toHaveLength(8);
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
    expect(api.prepare).toHaveBeenCalledWith(state.area, ['worship']);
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
    // 0.7° of longitude at 48° N: about 52 km across, and 0.6° north: 67 km
    state.setArea([
      { lat: 48, lon: 2 },
      { lat: 48.6, lon: 2 },
      { lat: 48.6, lon: 2.7 },
    ]);
    await vi.advanceTimersByTimeAsync(ESTIMATE_MS);
    expect(state.areaOk).toBe(false);
    expect(state.areaProblem).toBe('The area is too wide: keep it within 60 km either way');
    expect(api.estimate).not.toHaveBeenCalled();
    await state.prepare();
    expect(api.prepare).not.toHaveBeenCalled();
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
    expect(summary.spots[1]).toEqual({ lat: 1, lon: 1, heading: 10, matched: 4, of: 5 });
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
    first.updateClue(clue.id, { band: 'near', shape: { kind: 'polygon', points: [[0, 0], [0.04, 0], [0.04, 0.03]] } });
    first.setArea(AREA);
    const kept = { name: 'Church row', ...first.body() };

    const state = createLandmarksState({ api: fakeApi({ read: vi.fn(async () => kept) }) });
    state.addClue('road', { click: { u: 0.1, v: 0.1 } });
    await state.open('c1', 'Church row');
    expect(state.name).toBe('Church row');
    expect(state.picture).toMatchObject({ path: 'media/v.mp4', kind: 'video', at: 4.25 });
    expect(state.aspect).toBeCloseTo(4 / 3, 3);
    expect(state.lens).toEqual({ zoom: ['zoomed'], file: false });
    expect(state.facing).toEqual(['n', 'sw']);
    expect(state.laid).toEqual({ lat: 48.11, lon: 2.51, heading: 200 });
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0].shape.points[1][0]).toBeCloseTo(0.04, 3);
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
