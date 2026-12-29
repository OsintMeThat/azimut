/**
 * The picture under a Geo Proof blur box, blurred once and kept.
 *
 * The composer rebuilds its whole page after every edit. A blur box used to blur
 * its patch again on each rebuild, through a Konva filter at the screen's pixel
 * ratio, so three boxes held the page for a third of a second on a 2x screen
 * after any edit at all. A patch is now blurred once for what it shows (the
 * picture, the part of it, the strength) and laid down again from then on.
 *
 * The blur is worked out on a copy shrunk until its strength is about
 * `WORK_RADIUS` of its pixels, then stretched back over the box: the same soft
 * patch, a small share of the pixels to blur. The strength is counted in the
 * picture's pixels, so the patch is the same whatever screen the proof is on.
 */

import { blurPatch, blurRadiusFor } from './proofSurface.js';

/** The blur's strength in the working copy's pixels, past which the copy is shrunk. */
export const WORK_RADIUS = 8;
/** How many patches are kept, and how many working pixels they may hold in all. */
export const KEPT_CAP = 64;
export const KEPT_BUDGET = 4_000_000;

/** The working copy for a patch of `width` × `height` picture pixels blurred by `radius`. */
export function blurWork(width, height, radius) {
  const shrink = Math.max(1, radius / WORK_RADIUS);
  return {
    w: Math.max(1, Math.round(width / shrink)),
    h: Math.max(1, Math.round(height / shrink)),
    radius: Math.max(1, Math.round(radius / shrink)),
  };
}

const newCanvas = (w, h) => Object.assign(document.createElement('canvas'), { width: w, height: h });
const tenth = (v) => Math.round(v * 10) / 10;

/**
 * Blurred patches kept for reuse. `blur(imageData, radius)` blurs pixels in place,
 * and `makeCanvas(w, h)` gives a canvas to work in.
 *
 * `patch(image, crop, radius)` answers a canvas holding `crop` of `image` (in the
 * source's pixels) blurred by `radius` of them, smaller than the crop and meant to
 * be stretched over it. It answers null when the picture cannot be read back, and
 * the caller then covers the box: a box that hides nothing must never show the
 * picture plain.
 */
export function createBlurCache({ blur, makeCanvas = newCanvas, cap = KEPT_CAP, budget = KEPT_BUDGET }) {
  const ids = new WeakMap();
  let nextId = 0;
  const kept = new Map();
  let pixels = 0;

  const idOf = (image) => {
    let id = ids.get(image);
    if (id === undefined) ids.set(image, (id = ++nextId));
    return id;
  };

  function keep(key, entry) {
    kept.set(key, entry);
    pixels += entry.pixels;
    for (const [oldKey, old] of kept) {
      if (kept.size <= cap && pixels <= budget) break;
      if (oldKey === key) continue;
      kept.delete(oldKey);
      pixels -= old.pixels;
    }
  }

  /** Halving first, so every source pixel counts towards the copy rather than one in many. */
  function shrinkInto(image, crop, work) {
    let source = image;
    let x = crop.x;
    let y = crop.y;
    let w = crop.width;
    let h = crop.height;
    while (w > work.w * 2 && h > work.h * 2) {
      const half = makeCanvas(Math.ceil(w / 2), Math.ceil(h / 2));
      half.getContext('2d').drawImage(source, x, y, w, h, 0, 0, half.width, half.height);
      source = half;
      x = 0;
      y = 0;
      w = half.width;
      h = half.height;
    }
    const out = makeCanvas(work.w, work.h);
    const ctx = out.getContext('2d', { willReadFrequently: true });
    ctx.drawImage(source, x, y, w, h, 0, 0, work.w, work.h);
    return { out, ctx };
  }

  function patch(image, crop, radius) {
    if (!image || !(crop?.width > 0) || !(crop?.height > 0)) return null;
    const key = [idOf(image), tenth(crop.x), tenth(crop.y), tenth(crop.width), tenth(crop.height), radius].join('|');
    const found = kept.get(key);
    if (found) {
      kept.delete(key);
      kept.set(key, found);
      return found.canvas;
    }
    const work = blurWork(crop.width, crop.height, radius);
    try {
      const { out, ctx } = shrinkInto(image, crop, work);
      const data = ctx.getImageData(0, 0, work.w, work.h);
      blur(data, work.radius);
      ctx.putImageData(data, 0, 0);
      keep(key, { canvas: out, pixels: work.w * work.h });
      return out;
    } catch {
      // a picture from elsewhere cannot be read back, nor one still decoding
      return null;
    }
  }

  return {
    patch,
    size: () => kept.size,
    pixels: () => pixels,
    clear: () => { kept.clear(); pixels = 0; },
  };
}

/** Konva's own blur, as `createBlurCache` takes it. */
export const konvaBlur = (Konva) => (data, radius) => Konva.Filters.Blur.call({ blurRadius: () => radius }, data);

/**
 * What a blur box shows in place of the picture under it, in the box's own space: `{ image,
 * dx, dy, w, h, turn }`, `image` laid at (`dx`, `dy`) at `w` × `h`, turned by `turn`, and
 * clipped to the box. `surface` is the picture and the part of it drawn, `{ img,
 * sourceNatural, crop }`. Null when the box is off the picture, or when its pixels cannot be
 * read: the caller then covers the box. Geo Proof and a thread's recap map both hide by it,
 * the map `harder` times as strong.
 */
export function blurredBox(patches, box, surface, harder = 1) {
  const radius = Math.round(blurRadiusFor(box) * harder);
  // A turned box still hides the ground it stands on: the patch is read upright and turned
  // back the other way inside the box (`blurPatch`).
  const patch = surface?.img ? blurPatch(box, surface.sourceNatural, surface.crop, radius) : null;
  const image = patch ? patches.patch(surface.img, patch.crop, radius) : null;
  return image ? { ...patch, image } : null;
}
