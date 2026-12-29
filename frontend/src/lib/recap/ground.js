/**
 * The ground under the recap map: a background's tiles, asked of the app's tile route
 * (`/api/tiles`), laid side by side at the zoom the picture needs, a few at a time, then
 * calmed so the marks stand out. The main map and each loupe are one ground each.
 */
import { toWorld } from '../plate/geo.js';
import { PAGE } from './page.js';

/** The two grounds the map can stand on, as the app's basemaps name them. */
export const BACKGROUNDS = Object.freeze({ satellite: 'esri-world-imagery', map: 'osm' });
/** The deepest tiles asked, whatever the places' spread: what the free imagery holds. */
export const MAX_TILE_ZOOM = 19;
/** The least deep a loupe's imagery is looked for before giving up on it. */
const MIN_DEPTH = 15;
/** The most tiles asked at once: the six connections a browser keeps to the app, less one. */
const AT_ONCE = 5;

/** A plain ground for a map whose tiles were not asked for yet: the preview before the press. */
const PLAIN = Object.freeze({ satellite: '#4a4f50', map: '#ece8df' });

/**
 * The tiles a ground of `width` × `height` canvas pixels needs, for `view` framed as
 * `frame`: `{ zoom, scale, tiles: [{ x, y, z, left, top, size }] }`, each tile placed
 * in canvas pixels. The zoom is the one nearest a tile pixel a canvas pixel.
 */
export function groundTiles(view, width, height, { frame = PAGE, maxZoom = MAX_TILE_ZOOM } = {}) {
  // one tile pixel a canvas pixel: the 256-pixel grid's zoom, a view's being on 512
  const want = view.zoom + Math.log2(width / frame.width) + 1;
  const zoom = Math.max(0, Math.min(maxZoom, Math.round(want)));
  const per = 2 ** (zoom - want); // tile pixels a canvas pixel
  const [cx, cy] = toWorld([view.lon, view.lat], zoom - 1);
  const left = cx - (width / 2) * per;
  const top = cy - (height / 2) * per;
  const count = 2 ** zoom;
  const tiles = [];
  for (let ty = Math.floor(top / 256); ty <= Math.floor((top + height * per) / 256); ty += 1) {
    if (ty < 0 || ty >= count) continue;
    for (let tx = Math.floor(left / 256); tx <= Math.floor((left + width * per) / 256); tx += 1) {
      tiles.push({ x: ((tx % count) + count) % count, y: ty, z: zoom, left: (tx * 256 - left) / per, top: (ty * 256 - top) / per, size: 256 / per });
    }
  }
  return { zoom, scale: per, tiles };
}

/** Throws once `signal` was told to stop. */
export function heed(signal) {
  if (signal?.aborted) throw new DOMException('the making was stopped', 'AbortError');
}

/** A tile of the app's tile route, decoded, or null where there is none. `signal` lets go of it. */
export async function loadAppTile(provider, { x, y, z }, { signal } = {}) {
  const res = await fetch(`/api/tiles/${encodeURIComponent(provider)}/${z}/${x}/${y}`, { signal });
  if (!res.ok || res.status === 204) return null;
  return createImageBitmap(await res.blob());
}

/** Whether the app's tile route holds a tile of its own there, rather than a parent magnified. */
export async function hasAppTile(provider, { x, y, z }, { signal } = {}) {
  const res = await fetch(`/api/tiles/${encodeURIComponent(provider)}/${z}/${x}/${y}?climb=false`, { signal });
  return res.ok && res.status !== 204;
}

/**
 * The deepest zoom a background has pixels at over a point, looked for from
 * `MAX_TILE_ZOOM` down: the imagery ends a level or two short in empty country, where
 * the tile route magnifies what stands above it.
 */
export async function groundDepth([lon, lat], background, hasTile, signal = undefined) {
  for (let zoom = MAX_TILE_ZOOM; zoom > MIN_DEPTH; zoom -= 1) {
    const [x, y] = toWorld([lon, lat], zoom - 1);
    const count = 2 ** zoom;
    const tile = { x: ((Math.floor(x / 256) % count) + count) % count, y: Math.min(count - 1, Math.max(0, Math.floor(y / 256))), z: zoom };
    heed(signal);
    if (await hasTile(BACKGROUNDS[background] ?? BACKGROUNDS.satellite, tile, { signal })) return zoom;
  }
  return MIN_DEPTH;
}

export function defaultCanvas(width, height) {
  if (typeof OffscreenCanvas === 'function') return new OffscreenCanvas(width, height);
  const canvas = document.createElement('canvas');
  canvas.width = width;
  canvas.height = height;
  return canvas;
}

/** How bright imagery may stay, 0 to 1: white marks stand out on it, and its own relief still reads. */
const BRIGHT = 0.46;
const DARK = 0.27;

/** The brightest a roof or a cloud stays, 0 to 255: under the white of the marks. */
const WHITEST = 218;
/** How spread its brightness is on ground that needs no relief given back, a city's roofs and shadows. */
const RELIEF = 0.15;

/** How bright a canvas is as a whole and how spread that is, 0 to 1 each, or null when it cannot be read. */
function brightness(canvas, makeCanvas) {
  const [w, h] = [64, 36];
  const small = makeCanvas(w, h);
  const ctx = small.getContext('2d', { willReadFrequently: true });
  ctx.drawImage(canvas, 0, 0, w, h);
  const data = ctx.getImageData(0, 0, w, h)?.data;
  if (!data?.length) return null;
  const levels = Array.from({ length: data.length / 4 }, (_, i) => (data[i * 4] * 0.299 + data[i * 4 + 1] * 0.587 + data[i * 4 + 2] * 0.114) / 255);
  const mean = levels.reduce((sum, one) => sum + one, 0) / levels.length;
  return { mean, spread: Math.sqrt(levels.reduce((sum, one) => sum + (one - mean) ** 2, 0) / levels.length) };
}

/**
 * A ground calmed in place, for the marks to stand out. Imagery is given back the relief a
 * flat desert loses, the less the more it has, taken a little towards grey, its whites kept
 * under the marks' own, then held between two brightnesses: sand is multiplied down, which
 * keeps its relief where a dark veil would fog it, and dark fields or sea are lifted. A
 * drawn map is paled.
 */
export function calmGround(ctx, background, width, height, makeCanvas = defaultCanvas) {
  const lay = (operation, colour) => {
    ctx.globalCompositeOperation = operation;
    ctx.fillStyle = colour;
    ctx.fillRect(0, 0, width, height);
  };
  ctx.save();
  if (background === 'map') {
    lay('saturation', 'rgba(128, 128, 128, 0.5)');
    lay('source-over', 'rgba(255, 255, 255, 0.34)');
  } else {
    const { mean, spread } = brightness(ctx.canvas, makeCanvas) ?? { mean: BRIGHT, spread: RELIEF };
    ctx.globalCompositeOperation = mean < DARK ? 'soft-light' : 'overlay';
    ctx.globalAlpha = 0.55 * Math.max(0, 1 - spread / RELIEF);
    if (ctx.globalAlpha > 0.02) ctx.drawImage(ctx.canvas, 0, 0);
    ctx.globalAlpha = 1;
    lay('saturation', 'rgba(128, 128, 128, 0.2)');
    lay('darken', `rgb(${WHITEST}, ${WHITEST}, ${WHITEST})`);
    const after = brightness(ctx.canvas, makeCanvas)?.mean ?? BRIGHT;
    if (after > BRIGHT) {
      const by = Math.round(255 * Math.max(0.68, BRIGHT / after));
      lay('multiply', `rgb(${by}, ${by}, ${Math.min(255, by + 3)})`);
    } else if (after < DARK) {
      // a colour dodge of a grey multiplies up, so black stays black
      const grey = Math.round(255 * Math.min(0.34, 1 - after / DARK));
      lay('color-dodge', `rgb(${grey}, ${grey}, ${grey})`);
    }
  }
  ctx.restore();
}

/**
 * The ground of `view` on a canvas of `width` × `height`: its tiles laid side by side, a
 * few asked at a time, or a plain ground when `loadTile` is null. A tile that does not
 * come leaves the plain ground showing there. Answers the canvas, how many tiles were
 * asked and how many were missing. `signal` stops it at the next tile, the ones asked let go.
 */
export async function drawGround(view, background, width, height, {
  loadTile = null, makeCanvas = defaultCanvas, frame = PAGE, maxZoom = MAX_TILE_ZOOM, signal = undefined,
} = {}) {
  const canvas = makeCanvas(width, height);
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = PLAIN[background] ?? PLAIN.satellite;
  ctx.fillRect(0, 0, width, height);
  if (!loadTile) return { canvas, missing: 0, asked: 0 };
  const { tiles } = groundTiles(view, width, height, { frame, maxZoom });
  let missing = 0;
  let next = 0;
  const work = async () => {
    while (next < tiles.length) {
      heed(signal);
      const tile = tiles[next];
      next += 1;
      let picture = null;
      try {
        picture = await loadTile(BACKGROUNDS[background] ?? BACKGROUNDS.satellite, tile, { signal });
      } catch {
        picture = null;
      }
      heed(signal);
      if (!picture) {
        missing += 1;
        continue;
      }
      // a hair over its place, so no seam shows between two tiles
      ctx.drawImage(picture, Math.floor(tile.left), Math.floor(tile.top), Math.ceil(tile.size) + 1, Math.ceil(tile.size) + 1);
      picture.close?.();
    }
  };
  await Promise.all(Array.from({ length: Math.min(AT_ONCE, tiles.length) }, work));
  calmGround(ctx, background, width, height, makeCanvas);
  return { canvas, missing, asked: tiles.length };
}
