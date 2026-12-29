import { afterEach, describe, expect, it, vi } from 'vitest';
import { PAGE } from './page.js';
import { drawGround, groundDepth, groundTiles, hasAppTile, loadAppTile } from './ground.js';

/** The ground's tiles: the ones a view needs, a few at a time, no deeper than the imagery goes. */

const VIEW = { lon: 45.17, lat: 15.9, zoom: 12.4, bearing: 0 };
const covers = ({ tiles }, width, height) => {
  const edge = (pick) => tiles.map(pick);
  return Math.min(...edge((t) => t.left)) <= 0 && Math.min(...edge((t) => t.top)) <= 0
    && Math.max(...edge((t) => t.left + t.size)) >= width && Math.max(...edge((t) => t.top + t.size)) >= height;
};
afterEach(() => vi.unstubAllGlobals());

describe('the tiles', () => {
  it('cover the canvas at about a pixel for a pixel: a dozen or so for the preview, a bounded number for the picture', () => {
    const small = groundTiles(VIEW, 480, 270);
    const full = groundTiles(VIEW, PAGE.width, PAGE.height);
    expect([covers(small, 480, 270), covers(full, PAGE.width, PAGE.height)]).toEqual([true, true]);
    expect(small.tiles.length).toBeLessThanOrEqual(16);
    expect(full.tiles.length).toBeLessThanOrEqual(80);
    expect(full.zoom).toBeGreaterThan(small.zoom);
    for (const { scale } of [small, full]) expect(Math.abs(Math.log2(scale))).toBeLessThanOrEqual(0.5);
  });

  it('stop at the depth given, drawn larger, and wrap round the world', () => {
    const deep = groundTiles({ ...VIEW, zoom: 18 }, PAGE.width, PAGE.height, { maxZoom: 17 });
    expect(deep.zoom).toBe(17);
    expect(deep.tiles[0].size).toBeGreaterThan(256);
    expect(covers(deep, PAGE.width, PAGE.height)).toBe(true);
    const round = groundTiles({ lon: 179.99, lat: -16.8, zoom: 10, bearing: 0 }, PAGE.width, PAGE.height);
    expect(round.tiles.every((one) => one.x >= 0 && one.x < 2 ** round.zoom)).toBe(true);
    expect(new Set(round.tiles.map((one) => one.x)).has(0)).toBe(true);
  });
});

describe('how deep the imagery goes', () => {
  it('is the first zoom with pixels of its own, from the deepest up, and no lower than 15', async () => {
    const hasTile = vi.fn(async (provider, { z }) => z <= 17);
    expect(await groundDepth([45.17, 15.9], 'satellite', hasTile)).toBe(17);
    expect(hasTile.mock.calls.map(([provider, { z }]) => [provider, z])).toEqual([19, 18, 17].map((z) => ['esri-world-imagery', z]));
    expect(await groundDepth([45.17, 15.9], 'map', async () => false)).toBe(15);
  });

  it('is asked of the app without letting it magnify a parent', async () => {
    const fetchSpy = vi.fn(async (url) => new Response(null, { status: url.includes('/19/') ? 404 : 200 }));
    vi.stubGlobal('fetch', fetchSpy);
    expect(await hasAppTile('osm', { x: 1, y: 2, z: 19 })).toBe(false);
    expect(await hasAppTile('osm', { x: 1, y: 2, z: 18 })).toBe(true);
    expect(fetchSpy).toHaveBeenLastCalledWith('/api/tiles/osm/18/1/2?climb=false');
    expect(await loadAppTile('osm', { x: 1, y: 2, z: 19 })).toBeNull();
    expect(fetchSpy).toHaveBeenLastCalledWith('/api/tiles/osm/19/1/2');
  });
});

describe('the ground drawn', () => {
  const canvas = (level = 120) => (width, height) => {
    const calls = [];
    const ctx = new Proxy({}, {
      get(target, key) {
        if (key in target) return target[key];
        if (key === 'canvas') return made;
        if (key === 'getImageData') return () => ({ data: new Uint8ClampedArray(32 * 18 * 4).fill(level) });
        return (...args) => { calls.push([key, target.globalCompositeOperation, ...args]); };
      },
      set(target, key, value) { target[key] = value; return true; },
    });
    const made = { width, height, calls, getContext: () => ctx };
    return made;
  };
  const operations = (drawn) => drawn.canvas.calls.filter(([op]) => op === 'fillRect').map(([, operation]) => operation).filter(Boolean);

  it('is plain with no tile asked, for the preview before the press', async () => {
    const drawn = await drawGround(VIEW, 'satellite', 480, 270, { makeCanvas: canvas() });
    expect([drawn.asked, drawn.missing]).toEqual([0, 0]);
    expect(drawn.canvas.calls.map(([op]) => op)).toEqual(['fillRect']);
  });

  it('asks five at a time at most and counts what did not come', async () => {
    let [open, most] = [0, 0];
    const loadTile = vi.fn(async (provider, tile) => {
      most = Math.max(most, open += 1);
      await Promise.resolve();
      open -= 1;
      if (tile.y % 2) throw new Error('offline');
      return { close() {} };
    });
    const drawn = await drawGround(VIEW, 'map', PAGE.width, PAGE.height, { loadTile, makeCanvas: canvas() });
    expect(loadTile).toHaveBeenCalledTimes(drawn.asked);
    expect(new Set(loadTile.mock.calls.map(([provider]) => provider))).toEqual(new Set(['osm']));
    expect(most).toBe(5);
    expect(drawn.missing).toBe(loadTile.mock.calls.filter(([, tile]) => tile.y % 2).length);
  });

  it('is calmed: bright sand taken down, dark ground lifted, the street map paled', async () => {
    const loadTile = async () => ({ close() {} });
    const by = async (level, background = 'satellite') => operations(await drawGround(VIEW, background, 480, 270, { loadTile, makeCanvas: canvas(level) }));
    expect(await by(200)).toEqual(['saturation', 'multiply']);
    expect(await by(30)).toEqual(['saturation', 'color-dodge']);
    expect(await by(90)).toEqual(['saturation']);
    expect(await by(200, 'map')).toEqual(['saturation', 'source-over']);
  });
});
