import { afterEach, describe, expect, it, vi } from 'vitest';
import { footageLoader, loadFrame } from './footage.js';

/** A scene's picture: the proof's own footage from the case, else the video's frame at its moment. */

afterEach(() => vi.unstubAllGlobals());
const PLACE = { number: 1, footage: 'frames/bridge.jpg', at: 12.5 };

describe('a place\'s picture', () => {
  it('is the footage its proof holds, read once however often the map is drawn', async () => {
    const panel = vi.fn(async () => 'panel');
    const frame = vi.fn();
    const load = footageLoader('case-1', 'media/convoy.mp4', { panel, frame });
    expect([await load(PLACE), await load({ ...PLACE })]).toEqual(['panel', 'panel']);
    expect(panel).toHaveBeenCalledTimes(1);
    expect(panel).toHaveBeenCalledWith('case-1', 'frames/bridge.jpg', expect.any(Number));
    expect(frame).not.toHaveBeenCalled();
  });

  it('is the video\'s frame when the proof holds none, or when its file is gone', async () => {
    const frame = vi.fn(async () => 'frame');
    const load = footageLoader('case-1', 'media/convoy.mp4', { panel: async () => { throw new Error('404'); }, frame });
    expect(await load({ ...PLACE, footage: null })).toBe('frame');
    expect(await load(PLACE)).toBe('frame');
    expect(frame.mock.calls[0].slice(0, 3)).toEqual(['case-1', 'media/convoy.mp4', 12.5]);
  });

  it('is none for a place with no moment, or that cannot be read, asked again the next time', async () => {
    const frame = vi.fn(async () => { throw new Error('422'); });
    const load = footageLoader('case-1', 'media/convoy.mp4', { panel: async () => null, frame });
    expect(await load({ number: 2, footage: null, at: null })).toBeNull();
    expect(frame).not.toHaveBeenCalled();
    expect([await load(PLACE), await load(PLACE)]).toEqual([null, null]);
    expect(frame).toHaveBeenCalledTimes(2);
  });

  it('is cut by the app from the case\'s own video, nothing filed', async () => {
    const fetchSpy = vi.fn(async () => new Response(new Blob(['jpeg'])));
    vi.stubGlobal('fetch', fetchSpy);
    vi.stubGlobal('createImageBitmap', vi.fn(async () => 'bitmap'));
    expect(await loadFrame('case 1', 'media/convoy.mp4', 3)).toBe('bitmap');
    const [url, init] = fetchSpy.mock.calls[0];
    expect(url).toBe('/api/cases/case%201/inspect/render-preview');
    expect(JSON.parse(init.body)).toEqual({ path: 'media/convoy.mp4', time: 3, ops: [], format: 'jpeg' });
    vi.stubGlobal('fetch', async () => new Response(null, { status: 422 }));
    await expect(loadFrame('case-1', 'media/convoy.mp4', 3)).rejects.toThrow('HTTP 422');
  });
});
