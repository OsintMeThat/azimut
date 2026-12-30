import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** The worker's own side: the picture drawn at its size, and an answer whatever happens. */

const drawn = vi.fn();
let made;
beforeEach(async () => {
  drawn.mockClear();
  made = [];
  vi.stubGlobal('self', { postMessage: vi.fn() });
  vi.stubGlobal('OffscreenCanvas', class {
    constructor(...size) {
      made.push(size);
    }
    getContext() {
      return { drawImage: drawn };
    }
    async convertToBlob({ type }) {
      return `a ${type}`;
    }
  });
  vi.resetModules();
  await import('./pngWorker.js');
});
afterEach(() => vi.unstubAllGlobals());

describe('the picture worker', () => {
  it('draws the picture at its size, lets it go and answers with the file', async () => {
    const bitmap = { width: 1200, height: 800, close: vi.fn() };
    await self.onmessage({ data: { id: 7, bitmap } });
    expect(made).toEqual([[1200, 800]]);
    expect(drawn).toHaveBeenCalledWith(bitmap, 0, 0);
    expect(bitmap.close).toHaveBeenCalled();
    expect(self.postMessage).toHaveBeenCalledWith({ id: 7, blob: 'a image/png' });
  });

  it('says it could not, so the page encodes it', async () => {
    vi.stubGlobal('OffscreenCanvas', undefined);
    await self.onmessage({ data: { id: 8, bitmap: { width: 1, height: 1, close() {} } } });
    expect(self.postMessage).toHaveBeenCalledWith({ id: 8, error: expect.any(String) });
  });
});
