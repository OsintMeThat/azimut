import { describe, expect, it } from 'vitest';
import { contours } from './ground.js';

describe('the ground under a wall', () => {
  it('draws the same contour lines every time, all of them on the sheet', () => {
    const [lines, again] = [contours(420, 280), contours(420, 280)];
    expect(again).toEqual(lines);
    expect(lines.length).toBeGreaterThan(3);
    expect(lines.some((line) => line.strong)).toBe(true);
    for (const { segments } of lines) {
      expect(segments.length % 4).toBe(0);
      for (let i = 0; i < segments.length; i += 2) {
        expect(segments[i]).toBeGreaterThanOrEqual(0);
        expect(segments[i]).toBeLessThanOrEqual(420);
        expect(segments[i + 1]).toBeGreaterThanOrEqual(0);
        expect(segments[i + 1]).toBeLessThanOrEqual(280);
      }
    }
  });

  it('has nothing to draw on a sheet of no size', () => {
    expect(contours(0, 0)).toEqual([]);
  });
});
