/**
 * A zigzag stays a zigzag: drawn on the sheet, tidied and drawn back on screen, its bends survive; the magnet
 * of a frame from above may not straighten them.
 */
import { describe, expect, it } from 'vitest';
import { newDrawn } from './draw.js';
import { toOffset } from './sheetScale.js';
import { lineShape } from './sketch/line.js';
import { photoBends, snapKeepsBends } from './trace.js';

/** A zigzag of `n` teeth, each point `at(t, tooth)`, `t` along it 0 to 1, `tooth` 0 to 1 and back. */
function zigzag(n, at) {
  const out = [];
  for (let i = 0; i <= n * 8; i += 1) {
    const t = i / (n * 8);
    const phase = (t * n) % 1;
    out.push(at(t, phase < 0.5 ? phase * 2 : 2 - phase * 2));
  }
  return out;
}
const bendsOf = (points) => lineShape(points)?.bends?.length ?? 0;

describe('a zigzag road', () => {
  it('drawn on the sheet, near or a kilometre off, keeps its bends tidied', () => {
    const near = newDrawn([], { form: 'line', stroke: zigzag(4, (t, tooth) => [-10 + 20 * tooth, 20 + t * 200]), kind: 'road' });
    const far = newDrawn([], { form: 'line', stroke: zigzag(4, (t, tooth) => [-30 + 60 * tooth, 1000 + t * 400]), kind: 'road' });
    expect(bendsOf(near.shape.points)).toBeGreaterThanOrEqual(6);
    expect(bendsOf(far.shape.points)).toBeGreaterThanOrEqual(6);
    // and on screen, close up or stepped back
    for (const scale of [2, 0.2]) {
      const screen = near.shape.points.map((p) => Object.values(toOffset(p, scale)));
      expect(bendsOf(screen)).toBeGreaterThanOrEqual(6);
    }
  });

  it('is not straightened by the magnet, while a stroke with no bends is laid on the edges', () => {
    const drawn = zigzag(4, (t, tooth) => [0.3 + 0.4 * t + 0.04 * tooth, 0.9 - 0.3 * t]);
    expect(photoBends(drawn)).toBeGreaterThanOrEqual(4);
    const straight = [[0.3, 0.9], [0.7, 0.6]];
    expect(snapKeepsBends(drawn, straight)).toBe(false);
    expect(snapKeepsBends(drawn, drawn)).toBe(true);
    expect(snapKeepsBends([[0.3, 0.9], [0.5, 0.75], [0.7, 0.6]], straight)).toBe(true);
  });
});
