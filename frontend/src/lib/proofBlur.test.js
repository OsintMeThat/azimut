import { describe, expect, it, vi } from 'vitest';
import { WORK_RADIUS, blurWork, createBlurCache } from './proofBlur.js';

/** A canvas that records what was drawn into it, and pixels it can hand back. */
function fakeCanvas(width, height, { unreadable = false } = {}) {
  const draws = [];
  const ctx = {
    drawImage: (...args) => draws.push(args),
    getImageData: (x, y, w, h) => {
      if (unreadable) throw new DOMException('The operation is insecure.', 'SecurityError');
      return { data: new Uint8ClampedArray(w * h * 4), width: w, height: h };
    },
    putImageData: vi.fn(),
  };
  return { width, height, draws, ctx, getContext: () => ctx };
}

function setup(options = {}) {
  const made = [];
  const blur = vi.fn();
  const cache = createBlurCache({
    blur,
    makeCanvas: (w, h) => {
      const canvas = fakeCanvas(w, h, options);
      made.push(canvas);
      return canvas;
    },
    ...options,
  });
  return { cache, blur, made };
}

const picture = () => ({ naturalWidth: 4000, naturalHeight: 3000 });
const crop = (x = 100, y = 100, width = 300, height = 200) => ({ x, y, width, height });

describe('a blur box patch', () => {
  it('is blurred once, then laid down again as it was', () => {
    const { cache, blur } = setup();
    const image = picture();
    const first = cache.patch(image, crop(), 40);
    expect(first).not.toBeNull();
    for (let i = 0; i < 5; i += 1) expect(cache.patch(image, crop(), 40)).toBe(first);
    expect(blur).toHaveBeenCalledTimes(1);
    expect(cache.size()).toBe(1);
  });

  it('is blurred again for another picture, another part of it, or another strength', () => {
    const { cache, blur } = setup();
    const image = picture();
    cache.patch(image, crop(), 40);
    cache.patch(picture(), crop(), 40);
    cache.patch(image, crop(120), 40);
    cache.patch(image, crop(100, 100, 320), 40);
    cache.patch(image, crop(), 41);
    expect(blur).toHaveBeenCalledTimes(5);
  });

  it('is worked out on a smaller copy, its strength counted in the picture', () => {
    expect(blurWork(1000, 500, 80)).toEqual({ w: 100, h: 50, radius: WORK_RADIUS });
    // a light blur is worked out at the picture's own size
    expect(blurWork(42, 33, 6)).toEqual({ w: 42, h: 33, radius: 6 });
    const { cache, blur, made } = setup();
    const canvas = cache.patch(picture(), crop(0, 0, 1000, 500), 80);
    expect([canvas.width, canvas.height]).toEqual([100, 50]);
    expect(blur.mock.calls[0][1]).toBe(WORK_RADIUS);
    // halved on the way down, so no step skips more than every other pixel
    for (const step of made) {
      const [, , , sw, sh, , , dw, dh] = step.draws[0];
      expect(sw / dw).toBeLessThanOrEqual(2);
      expect(sh / dh).toBeLessThanOrEqual(2);
    }
  });

  it('is never handed back plain when the picture cannot be read', () => {
    const { cache } = setup({ unreadable: true });
    expect(cache.patch(picture(), crop(), 40)).toBeNull();
    expect(cache.size()).toBe(0);
    expect(setup().cache.patch(null, crop(), 40)).toBeNull();
    expect(setup().cache.patch(picture(), crop(0, 0, 0, 10), 40)).toBeNull();
  });

  it('keeps no more than its cap or its pixels, the oldest going first', () => {
    const { cache, blur } = setup({ cap: 3 });
    const image = picture();
    for (let x = 0; x < 5; x += 1) cache.patch(image, crop(x * 10), 40);
    expect(cache.size()).toBe(3);
    cache.patch(image, crop(40), 40); // kept
    cache.patch(image, crop(0), 40); // gone, blurred again
    expect(blur).toHaveBeenCalledTimes(6);
    const tight = setup({ budget: 5_000 }).cache; // two patches of 60 × 40
    for (let x = 0; x < 5; x += 1) tight.patch(image, crop(x * 10), 40);
    expect(tight.size()).toBe(2);
    expect(tight.pixels()).toBeLessThanOrEqual(5_000);
  });
});
