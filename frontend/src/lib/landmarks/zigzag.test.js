/**
 * A zigzag stays a zigzag: drawn on the photo or on the plan, tidied, laid on the ground and drawn on the
 * plan, its bends survive; the magnet may not straighten them.
 */
import { describe, expect, it } from 'vitest';
import { DEFAULT_CAMERA, newDrawn, shapeOf, viewOf } from './draw.js';
import { fovRange } from './clues.js';
import { densify, fitScale, linearScale, toOffset } from './planScale.js';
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
const view = viewOf({ camera: DEFAULT_CAMERA, fov: fovRange({ zoom: ['normal'] }, { aspect: 16 / 9 }), aspect: 16 / 9 });

describe('a zigzag road', () => {
  it('drawn on the photo, keeps its bends laid on the ground', () => {
    const stroke = zigzag(4, (t, tooth) => [0.45 + 0.1 * tooth, 0.95 - t * 0.37]);
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke, kind: 'road', view });
    expect(bendsOf(shapeOf(clue, view).points)).toBeGreaterThanOrEqual(6);
  });

  it('drawn on the plan, near or a kilometre off, keeps its bends tidied', () => {
    const near = newDrawn([], { how: 'plan', form: 'line', stroke: zigzag(4, (t, tooth) => [-10 + 20 * tooth, 20 + t * 200]), kind: 'road' });
    const far = newDrawn([], { how: 'plan', form: 'line', stroke: zigzag(4, (t, tooth) => [-30 + 60 * tooth, 1000 + t * 400]), kind: 'road' });
    expect(bendsOf(near.shape.points)).toBeGreaterThanOrEqual(6);
    expect(bendsOf(far.shape.points)).toBeGreaterThanOrEqual(6);
  });

  it('drawn on the plan’s stretched scale and at true scale, still bends on screen', () => {
    const points = zigzag(4, (t, tooth) => [-30 + 60 * tooth, 1000 + t * 400]);
    for (const scale of [fitScale(1500, 140), linearScale(140 / 1500)]) {
      const screen = densify(points, scale).map((p) => {
        const o = toOffset(p, scale);
        return [o.x, -o.y];
      });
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
