// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** A picture is encoded in a worker, and by the page whenever that does not work out. */

let workers;
let answer; // what the stand-in worker does with a message
class FakeWorker {
  constructor() {
    this.stopped = false;
    workers.push(this);
  }
  postMessage(message, moved) {
    this.moved = moved;
    answer?.(this, message);
  }
  terminate() {
    this.stopped = true;
  }
}
const away = new Blob(['away'], { type: 'image/png' });
const here = new Blob(['here'], { type: 'image/png' });
const canvas = { toBlob: vi.fn((done) => done(here)) };
let png;

beforeEach(async () => {
  workers = [];
  answer = (worker, { id }) => queueMicrotask(() => worker.onmessage({ data: { id, blob: away } }));
  canvas.toBlob.mockClear();
  vi.stubGlobal('Worker', FakeWorker);
  vi.stubGlobal('createImageBitmap', vi.fn(async () => ({ close() {} })));
  vi.resetModules();
  png = await import('./pngPicture.js');
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('a canvas as a PNG', () => {
  it('is encoded in one worker, kept for the next', async () => {
    expect(await png.pngBlob(canvas)).toBe(away);
    expect(await png.pngBlob(canvas)).toBe(away);
    expect(workers).toHaveLength(1);
    expect(workers[0].moved).toHaveLength(1); // handed over, not copied
    expect(canvas.toBlob).not.toHaveBeenCalled();
  });

  it('is the text a save carries', async () => {
    expect(atob(await png.pngBase64(canvas))).toBe('away');
  });

  it('is encoded by the page where there is no worker', async () => {
    vi.stubGlobal('Worker', undefined);
    expect(await png.pngBlob(canvas)).toBe(here);
  });

  it('is encoded by the page when the worker cannot', async () => {
    answer = (worker, { id }) => queueMicrotask(() => worker.onmessage({ data: { id, error: 'no OffscreenCanvas' } }));
    expect(await png.pngBlob(canvas)).toBe(here);
  });

  it('is encoded by the page when the worker stops, and the next one starts another', async () => {
    answer = (worker) => queueMicrotask(() => worker.onerror({ message: 'gone' }));
    expect(await png.pngBlob(canvas)).toBe(here);
    expect(workers[0].stopped).toBe(true);
    answer = (worker, { id }) => queueMicrotask(() => worker.onmessage({ data: { id, blob: away } }));
    expect(await png.pngBlob(canvas)).toBe(away);
    expect(workers).toHaveLength(2);
  });

  it('never waits on a worker that does not answer', async () => {
    vi.useFakeTimers();
    answer = null;
    const got = png.pngBlob(canvas);
    await vi.advanceTimersByTimeAsync(15000);
    expect(await got).toBe(here);
  });

  it('says so when no picture comes out', async () => {
    vi.stubGlobal('Worker', undefined);
    canvas.toBlob.mockImplementationOnce((done) => done(null));
    await expect(png.pngBlob(canvas)).rejects.toThrow('could not be drawn');
  });
});
