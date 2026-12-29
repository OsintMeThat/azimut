import { describe, expect, it, vi } from 'vitest';
import world from './plate/world.json';
import { recorder } from './recap/plan.fixture.js';
import { animateRecapMap, clipBox } from './recapAnimation.js';
import { drawRecapMap, recapPlaces } from './recapMap.js';

/** The recap map as a video: the still seen at each moment, sent as it is drawn, ending on the still itself. */

const slide = (name, lat, lon, start, end) => ({ name, title: name, moments: [{ start, end }], row: { points: [{ lat, lon }], place: 'Marib, Yemen' } });
const PLACES = recapPlaces([slide('a', 15.9, 45.17, 18, 49), slide('b', 15.93, 45.2, 60, 61), slide('c', 15.88, 45.23, 70, null)]);
const SCENES = { background: 'satellite', scenes: true };
const picture = () => ({ width: 1280, height: 720, close: vi.fn() });

/** Makes the animation, on canvases that write down what they are asked to draw. */
async function make(options = SCENES, more = {}, places = PLACES) {
  const qualities = [];
  const { made, makeCanvas } = recorder({ sizes: (quality) => { qualities.push(quality); return 10; } });
  const sent = { frames: [], overs: [], tweens: [] };
  const pictures = { add: async (series, blob) => { sent[series].push(blob.type); }, count: (series) => sent[series].length };
  const frames = [];
  const said = [];
  const deps = {
    world, handle: '@desk', providers: [], makeCanvas, pictures, video: 'media/convoy.mp4', loadPicture: async () => picture(),
    loadTile: async () => ({ close() {} }), hasTile: async () => true,
    frame: async (time) => { const one = { time, ...picture() }; frames.push(one); return one; },
    say: (words, done, total) => said.push([words, done, total]), ...more,
  };
  const { beats, seconds } = await animateRecapMap(places, options, deps);
  return { beats, seconds, sent, frames, said, qualities, made, deps };
}

/** What was asked of a canvas, whichever picture was drawn on it. */
const plain = (calls) => calls.map(({ op, args, fill, alpha }) =>
  JSON.stringify([op, args.map((one) => (one?.width !== undefined ? 'picture' : one)), op.startsWith('fill') ? fill : null, alpha]));

describe('the animation', () => {
  it('is a beat after the other: its movements drawn frame by frame, a picture held, each place\'s passage in its picture', async () => {
    const { beats, seconds, sent } = await make();
    expect(seconds).toBeLessThanOrEqual(20);
    expect(sent.frames).toHaveLength(beats.length);
    // the movements follow one another in the series, none left over
    let at = 0;
    for (const { tween } of beats) if (tween) { expect(tween[0]).toBe(at); at += tween[1]; }
    expect(sent.tweens).toHaveLength(at);
    const clips = beats.flatMap((one) => one.clips ?? []);
    expect(clips.map((one) => [one.src, one.start])).toEqual([['media/convoy.mp4', 18.5], ['media/convoy.mp4', 60], ['media/convoy.mp4', 70]]);
    // a passage never runs past its moment nor its beat
    expect(clips[1].end).toBe(61);
    expect(clips[0].end - clips[0].start).toBeLessThanOrEqual(beats[2].seconds + 1e-9);
    expect(clips.every(({ box }) => box.every((one) => one % 2 === 0))).toBe(true);
    expect(beats.flatMap((one) => (one.clips ? [one.over] : []))).toEqual([0, 1, 2]);
    expect(sent.overs).toEqual(['image/png', 'image/png', 'image/png']);
  });

  it('ends on the still, drawn as the still is', async () => {
    for (const options of [SCENES, { background: 'map', line: true, signature: true }]) {
      const { made, deps } = await make(options);
      const still = await drawRecapMap(PLACES, options, { ...deps, makeCanvas: recorder().makeCanvas });
      // the canvas drawn over and over: the one with words and a fresh start at each frame
      const film = made.find(({ calls }) => ['setTransform', 'fillText'].every((op) => calls.some((call) => call.op === op)));
      const last = film.calls.slice(film.calls.findLastIndex((call) => call.op === 'setTransform') + 1);
      const [seen, wanted] = [plain(last), plain(still.canvas.calls)];
      expect(seen).toHaveLength(wanted.length);
      expect(seen.find((one, i) => one !== wanted[i])).toBeUndefined();
    }
  });

  it('writes every frame one way, so a flat colour holds', async () => {
    const { qualities } = await make();
    expect(new Set(qualities.filter((one) => one !== undefined)).size).toBe(1);
  });

  it('plays none where a place has no time, and starts on the ground with no country to show', async () => {
    const still = PLACES.map((one) => ({ ...one, moment: null }));
    const { beats, sent, frames } = await make(SCENES, {}, still);
    expect([beats.some((one) => one.clips), sent.overs, frames]).toEqual([false, [], []]);
    const away = await make({ background: 'satellite' }, { world: null });
    expect(away.beats[0].tween).toBeUndefined();
  });

  it('keeps a place still where its proof hides something: neither its passage nor a frame of the video', async () => {
    const held = PLACES.map((one) => ({ ...one, held: one.number === 2 }));
    const { beats, frames } = await make(SCENES, {}, held);
    const clips = beats.flatMap((one) => one.clips ?? []);
    expect(clips.map((one) => one.start)).toEqual([18.5, 70]);
    expect(frames.some(({ time }) => time >= 59 && time <= 61)).toBe(false);
  });

  it('lets go of the video\'s frames it read, and says what it is drawing', async () => {
    const { frames, said } = await make();
    expect(frames).toHaveLength(6);
    expect(frames.every((one) => one.close.mock.calls.length >= 1)).toBe(true);
    const words = [...new Set(said.map(([one]) => one))];
    expect(words).toEqual(['Loading the map…', 'Drawing the country…', 'Drawing the way down…', 'Drawing place 1 of 3…', 'Drawing place 2 of 3…', 'Drawing place 3 of 3…', 'Drawing the map…', 'Making the video…']);
    const last = said.at(-1);
    expect(last[1]).toBe(last[2]);
  });
});

describe('what stops it', () => {
  it('is a hole in the map\'s own ground, said as the still says it, but not one in the way down', async () => {
    await expect(make({ background: 'satellite' }, { loadTile: async () => null })).rejects.toThrow(/tiles did not load/);
    let count = 0;
    // the map's tiles are asked first
    const still = await drawRecapMap(PLACES, { background: 'satellite' }, { world, makeCanvas: recorder().makeCanvas, loadTile: async () => ({ close() {} }) });
    const { beats } = await make({ background: 'satellite' }, { loadTile: async () => ((count += 1) > still.asked ? null : { close() {} }) });
    expect(beats).toHaveLength(6);
  });

  it('is the press on Stop, at the next frame, and a video that cannot be read', async () => {
    const stop = new AbortController();
    const sent = [];
    const pictures = { add: async (series) => { sent.push(series); if (sent.length === 10) stop.abort(); }, count: () => 0 };
    await expect(make(SCENES, { signal: stop.signal, pictures })).rejects.toThrow('stopped');
    expect(sent).toHaveLength(10);
    await expect(make(SCENES, { frame: async () => { throw new Error('404'); } })).rejects.toThrow('the video could not be read (404)');
  });
});

describe('Stop pressed while the tiles load', () => {
  /** Pressed at the `at`th tile asked, on tiles that take a while: how many were asked after it, and what became of them. */
  async function stopAt(at) {
    const stop = new AbortController();
    const [asked, letGo] = [[], []];
    const loadTile = (_provider, tile, { signal }) => new Promise((resolve, reject) => {
      asked.push(tile);
      signal.addEventListener('abort', () => { letGo.push(tile); reject(signal.reason); });
      if (asked.length === at) stop.abort();
      else setTimeout(() => resolve({ close() {} }), 1);
    });
    await expect(make({ background: 'satellite' }, { signal: stop.signal, loadTile })).rejects.toThrow('stopped');
    return { after: asked.length - at, letGo: letGo.length };
  }

  it('is heard at the next one, in the map\'s own ground and on the way down, those waiting let go', async () => {
    const still = await drawRecapMap(PLACES, { background: 'satellite' }, { world, makeCanvas: recorder().makeCanvas, loadTile: async () => ({ close() {} }) });
    for (const at of [7, still.asked + 9]) {
      const { after, letGo } = await stopAt(at);
      expect(after).toBe(0);
      expect(letGo).toBeGreaterThan(0);
    }
  });

  it('is heard while it looks how deep the imagery goes', async () => {
    const stop = new AbortController();
    let looked = 0;
    const hasTile = async () => { looked += 1; stop.abort(); return false; };
    const close = PLACES.map((one, i) => ({ ...one, lat: 15.9 + i * 0.0006, lon: 45.17 }));
    await expect(make({ background: 'satellite' }, { signal: stop.signal, hasTile }, close)).rejects.toThrow('stopped');
    expect(looked).toBe(1);
  });
});

it('gives a clip whole even pixels, over the hair of its frame', () => {
  expect(clipBox({ x: 101.2, y: 49.9, w: 300.1, h: 169 })).toEqual([100, 48, 302, 172]);
});
