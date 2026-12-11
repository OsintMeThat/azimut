import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  acrossOf,
  cleanBox,
  cleanPoint,
  cleanStroke,
  createTracer,
  foundText,
  magnetic,
  NOT_A_CASE_FILE,
  offersReader,
  readerProgress,
  readerTitle,
  STROKE_MAX,
  TOLERANCE,
  traceTarget,
  WAIT_MS,
} from './trace.js';

const TARGET = { case: 'c1', picture: 'media/road.jpg' };

function stand(answer = { shape: null }) {
  return { post: vi.fn(async () => answer) };
}

describe('what the route is sent', () => {
  it('names a case picture, a video at its moment to the millisecond, and nothing for a file only this browser reads', () => {
    expect(traceTarget('c1', { path: 'media/road.jpg', kind: 'image', at: 3 })).toEqual(TARGET);
    expect(traceTarget('c1', { path: 'media/clip.mp4', kind: 'video', at: 12.34567 })).toEqual({ case: 'c1', picture: 'media/clip.mp4', time: 12.346 });
    expect(traceTarget('c1', { path: 'media/clip.mp4', kind: 'video' })).toEqual({ case: 'c1', picture: 'media/clip.mp4', time: 0 });
    expect(traceTarget('c1', { url: 'blob:x', kind: 'image' })).toBeNull();
    expect(traceTarget(null, { path: 'media/road.jpg' })).toBeNull();
  });

  it('keeps points inside the frame, finite, and no more than the route takes, both ends kept', () => {
    expect(cleanPoint([1.2, -0.1])).toEqual([1, 0]);
    expect(cleanPoint({ u: 0.25, v: 0.5 })).toEqual([0.25, 0.5]);
    expect(cleanPoint([Number.NaN, 0.5])).toBeNull();
    expect(cleanStroke([[0.1, 0.2], null, [Infinity, 0], { u: 0.3, v: 0.4 }])).toEqual([
      [0.1, 0.2],
      [0.3, 0.4],
    ]);
    const long = Array.from({ length: 1234 }, (_, i) => [i / 1233, 0.5]);
    const kept = cleanStroke(long);
    expect(kept).toHaveLength(STROKE_MAX);
    expect(kept[0]).toEqual([0, 0.5]);
    expect(kept.at(-1)).toEqual([1, 0.5]);
    expect(cleanBox([0.8, 0.9, 0.2, 0.1])).toEqual([0.2, 0.1, 0.8, 0.9]);
    expect(cleanBox([0, 0, 1])).toBeNull();
  });

  it('offers the six ops the route answers and the reader, and nothing the tools do not call', () => {
    expect(Object.keys(createTracer({ api: stand() })).sort()).toEqual(['cancel', 'cut', 'find', 'horizon', 'reader', 'snapLine', 'tracks', 'wand']);
  });

  it('lets Alt draw without the magnet', () => {
    expect(magnetic(true, { altKey: false })).toBe(true);
    expect(magnetic(true, { altKey: true })).toBe(false);
    expect(magnetic(false, {})).toBe(false);
  });
});

describe('the magnetic line', () => {
  it('snaps a stroke and keeps it as drawn beside the answer, for an undo', async () => {
    const snapped = { shape: { kind: 'line', points: [[0.1, 0.5], [0.9, 0.52]] } };
    const http = stand(snapped);
    const tracer = createTracer({ api: http });
    const stroke = [[0.1, 0.48], [0.5, 0.49], [0.9, 0.5]];
    const answer = await tracer.snapLine(TARGET, stroke);
    expect(http.post).toHaveBeenCalledWith('/api/landmarks/trace', { ...TARGET, op: 'snap', stroke });
    expect(answer.shape).toEqual(snapped.shape);
    expect(answer.raw).toEqual({ kind: 'line', points: stroke });
  });

  it('closes an outline for the route and hands back its ring', async () => {
    const http = stand({ shape: { kind: 'line', points: [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5], [0.1, 0.1]] } });
    const tracer = createTracer({ api: http });
    const loop = [[0.1, 0.1], [0.5, 0.1], [0.5, 0.5], [0.1, 0.5]];
    const answer = await tracer.snapLine(TARGET, loop, { closed: true });
    expect(http.post.mock.calls[0][1].stroke).toEqual([...loop, loop[0]]);
    expect(answer.shape).toEqual({ kind: 'polygon', points: loop });
    expect(answer.raw).toEqual({ kind: 'polygon', points: loop });
  });

  it('says what went wrong and keeps the stroke, never throws', async () => {
    const tracer = createTracer({ api: { post: vi.fn(async () => Promise.reject(new Error('the picture could not be read'))) } });
    const answer = await tracer.snapLine(TARGET, [[0.1, 0.1], [0.2, 0.2]]);
    expect(answer).toEqual({ shape: null, says: 'the picture could not be read', failed: true, raw: { kind: 'line', points: [[0.1, 0.1], [0.2, 0.2]] } });
    const lone = await createTracer({ api: stand() }).snapLine(null, [[0.1, 0.1], [0.2, 0.2]]);
    expect(lone.says).toBe(NOT_A_CASE_FILE);
    expect((await createTracer({ api: stand() }).snapLine(TARGET, [[0.1, 0.1]])).shape).toBeNull();
  });
});

describe('the wand and the cut', () => {
  beforeEach(() => vi.useFakeTimers());
  afterEach(() => vi.useRealTimers());

  it('ask once the tolerance settles, the asks it replaced resolving null', async () => {
    const http = stand({ shape: { kind: 'polygon', points: [] } });
    const tracer = createTracer({ api: http });
    const first = tracer.wand(TARGET, [0.5, 0.5], 10);
    const second = tracer.wand(TARGET, [0.5, 0.5], 500);
    expect(await first).toBeNull();
    expect(http.post).not.toHaveBeenCalled();
    await vi.advanceTimersByTimeAsync(WAIT_MS);
    expect(await second).toEqual({ shape: { kind: 'polygon', points: [] } });
    expect(http.post).toHaveBeenCalledTimes(1);
    expect(http.post).toHaveBeenCalledWith('/api/landmarks/trace', { ...TARGET, op: 'wand', point: [0.5, 0.5], tolerance: TOLERANCE.max });
  });

  it('cut a box or a loop, and stop waiting when the pane closes', async () => {
    const http = stand({ shape: null, says: 'Nothing stands apart in it.' });
    const tracer = createTracer({ api: http });
    const boxed = tracer.cut(TARGET, { box: [0.6, 0.6, 0.2, 0.2] });
    await vi.advanceTimersByTimeAsync(WAIT_MS);
    expect(await boxed).toEqual({ shape: null, says: 'Nothing stands apart in it.' });
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/trace', { ...TARGET, op: 'cut', box: [0.2, 0.2, 0.6, 0.6] });
    const loop = [[0.2, 0.2], [0.6, 0.2], [0.4, 0.6]];
    const looped = tracer.cut(TARGET, { stroke: loop });
    tracer.cancel();
    expect(await looped).toBeNull();
    expect(http.post).toHaveBeenCalledTimes(1);
    expect(await tracer.cut(TARGET, {})).toEqual({ shape: null, says: 'Draw round the thing first.' });
    expect(await tracer.wand(TARGET, null)).toEqual({ shape: null, says: 'Click inside the thing to outline.' });
  });
});

describe('the horizon and tracks', () => {
  it('ask once per picture and area, since a frame always answers the same', async () => {
    const http = stand({ shape: null, suggestions: [] });
    const tracer = createTracer({ api: http });
    await tracer.horizon(TARGET);
    await tracer.horizon(TARGET);
    await tracer.horizon(TARGET, { box: [0.5, 0.5, 0, 0] });
    await tracer.horizon(TARGET, { region: [[0.1, 0.1], [0.3, 0.1], [0.2, 0.3]] });
    await tracer.tracks({ ...TARGET, picture: 'media/drone.jpg' });
    expect(http.post.mock.calls.map(([, body]) => body)).toEqual([
      { ...TARGET, op: 'horizon' },
      { ...TARGET, op: 'horizon', box: [0, 0, 0.5, 0.5] },
      { ...TARGET, op: 'horizon', region: [[0.1, 0.1], [0.3, 0.1], [0.2, 0.3]] },
      { ...TARGET, picture: 'media/drone.jpg', op: 'tracks' },
    ]);
  });

  it('ask again after a failure, and say a file only this browser reads cannot be traced', async () => {
    let calls = 0;
    const http = { post: vi.fn(async () => (calls++ === 0 ? Promise.reject(new Error('Azimut is not running.')) : { shape: null, suggestions: [] })) };
    const tracer = createTracer({ api: http });
    expect((await tracer.tracks(TARGET)).failed).toBe(true);
    expect(await tracer.tracks(TARGET)).toEqual({ shape: null, suggestions: [] });
    expect(await tracer.horizon(null)).toEqual({ shape: null, says: NOT_A_CASE_FILE });
    expect(http.post).toHaveBeenCalledTimes(2);
  });
});

describe('everything a frame from above shows', () => {
  it('asks afresh each time, with what the frame measures across only when it is a sane width', async () => {
    const http = stand({ shape: null, found: [], by: 'colour', counts: {} });
    const tracer = createTracer({ api: http });
    await tracer.find(TARGET);
    await tracer.find(TARGET);
    await tracer.find(TARGET, { acrossM: 240 });
    await tracer.find(TARGET, { acrossM: Number.NaN });
    await tracer.find(TARGET, { acrossM: 1e9 });
    expect(http.post.mock.calls.map(([path, body]) => [path, body])).toEqual([
      ['/api/landmarks/trace', { ...TARGET, op: 'find' }],
      ['/api/landmarks/trace', { ...TARGET, op: 'find' }],
      ['/api/landmarks/trace', { ...TARGET, op: 'find', across_m: 240 }],
      ['/api/landmarks/trace', { ...TARGET, op: 'find' }],
      ['/api/landmarks/trace', { ...TARGET, op: 'find' }],
    ]);
    expect(await tracer.find(null)).toEqual({ shape: null, says: NOT_A_CASE_FILE });
  });

  it('reads, downloads and stops the frame reader on its own route, and says a failure rather than throwing', async () => {
    const http = { get: vi.fn(async () => ({ state: 'none' })), post: vi.fn(async () => ({ state: 'downloading' })) };
    const tracer = createTracer({ api: http });
    expect(await tracer.reader.get()).toEqual({ state: 'none' });
    expect(await tracer.reader.download()).toEqual({ state: 'downloading' });
    await tracer.reader.stop();
    expect(http.get).toHaveBeenCalledWith('/api/landmarks/reader');
    expect(http.post.mock.calls.map(([path]) => path)).toEqual(['/api/landmarks/reader', '/api/landmarks/reader/cancel']);
    const down = createTracer({ api: { post: vi.fn(async () => Promise.reject(new Error('The reader is downloading already.'))) } });
    expect(await down.reader.download()).toMatchObject({ failed: true, says: 'The reader is downloading already.' });
  });

  it('reads the ground width from a typed scale, or the height and the lens, straight down only', () => {
    const frame = { width: 1280, height: 720 };
    expect(acrossOf({ frame, scale: { metres_per_px_min: 0.1, metres_per_px_max: 0.4 } })).toBeCloseTo(256);
    expect(acrossOf({ frame, height_m: [100, 100], lens: { hfov_deg: 90 } })).toBeCloseTo(200);
    expect(acrossOf({ frame, height_m: [100, 100] })).toBeCloseTo(2 * 100 * Math.tan((35 * Math.PI) / 180));
    expect(acrossOf({ frame, height_m: [100, 100], lens: { focal35_mm: 18 } })).toBeCloseTo(200);
    expect(acrossOf({ frame, view: 'oblique', height_m: [100, 100] })).toBeNull();
    expect(acrossOf({ frame })).toBeNull();
    expect(acrossOf({ frame: null, height_m: [100, 100] })).toBeNull();
  });

  it('says what was found in a line, what did not fit, and that colour reads no buildings', () => {
    expect(foundText({ by: 'model', counts: { paved: 2, track: 1, building: 6, water: 0, trees: 1, field: 0 } }, 10)).toBe(
      'Found 2 roads, 1 track, 6 buildings and 1 wood: keep, fix or delete each.'
    );
    expect(foundText({ by: 'model', counts: { building: 30 } }, 12)).toBe('Found 30 buildings: keep, fix or delete each. Only 12 fit beside your own traces.');
    expect(foundText({ by: 'colour', counts: { paved: 1 } }, 1)).toBe('Found 1 road: keep, fix or delete each. By colour only: the frame reader also finds buildings, tracks and water.');
    expect(foundText({ by: 'colour', counts: {}, says: 'Nothing clear enough to trace was found.' })).toBe('Nothing clear enough to trace was found.');
    expect(foundText({ by: 'colour', reader_failed: true, counts: { trees: 2 } }, 2)).toBe(
      'Found 2 woods: keep, fix or delete each. The frame reader failed on this frame, so it was read by colour.'
    );
  });

  it('offers the reader after a reading by colour while it is neither here nor coming, and says its download', () => {
    expect(offersReader({ by: 'colour' }, { state: 'none' })).toBe(true);
    expect(offersReader({ by: 'colour' }, { state: 'failed' })).toBe(true);
    expect(offersReader({ by: 'colour' }, { state: 'downloading' })).toBe(false);
    expect(offersReader({ by: 'model' }, { state: 'kept' })).toBe(false);
    expect(readerProgress({ progress: { bytes: 45, total: 100 } })).toBe('Downloading the frame reader… 45%');
    expect(readerProgress({})).toBe('Downloading the frame reader…');
    expect(readerTitle({ megabytes: 98 })).toContain('Hugging Face, 98 MB, free');
  });
});
