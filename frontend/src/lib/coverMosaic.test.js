import { describe, expect, it } from 'vitest';
import { coverBoxes, filling, seedOf, shuffled, tileProgress } from './coverMosaic.js';

describe('a cover in tiles', () => {
  it('shuffles every tile once, the same way for the same case', () => {
    const order = shuffled(224, seedOf('c'.repeat(32)));
    expect([...order].sort((a, b) => a - b)).toEqual(Array.from({ length: 224 }, (_, k) => k));
    expect(shuffled(224, seedOf('c'.repeat(32)))).toEqual(order);
    expect(shuffled(224, seedOf('d'.repeat(32)))).not.toEqual(order);
  });

  it('gives each picture its box, inside the cover', () => {
    for (const count of [1, 2, 3, 4, 5]) {
      const boxes = coverBoxes(count, 480, 150);
      expect(boxes).toHaveLength(count);
      for (const box of boxes) {
        expect(box.x + box.w).toBeLessThanOrEqual(480.001);
        expect(box.y + box.h).toBeLessThanOrEqual(150.001);
      }
    }
    expect(coverBoxes(0, 480, 150)).toEqual([]);
  });

  it('fills a box from the middle of a picture', () => {
    expect(filling({ width: 400, height: 100 }, { w: 50, h: 50 })).toEqual({ x: 150, y: 0, w: 100, h: 100 });
  });

  it('starts shuffled, ends in place, and the left leaves first', () => {
    expect(tileProgress(27, 28, 0)).toBe(0);
    expect(tileProgress(0, 28, 1)).toBe(1);
    expect(tileProgress(27, 28, 1)).toBe(1);
    expect(tileProgress(0, 28, 0.4)).toBeGreaterThan(tileProgress(20, 28, 0.4));
  });
});
