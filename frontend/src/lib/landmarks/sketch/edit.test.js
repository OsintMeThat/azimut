import { describe, expect, it } from 'vitest';
import { MAX_SHAPE_POINTS, SHAPE_REACH } from '../clues.js';
import {
  cleanGive,
  GIVE,
  GIVE_BOUNDS,
  holdShape,
  moveShape,
  moveVertex,
  pushShape,
  rangeText,
  turnShape,
} from './edit.js';
import { bearingTo, centreOf, pointAt } from './plane.js';

const close = (a, b, digits = 9) => {
  expect(a[0]).toBeCloseTo(b[0], digits);
  expect(a[1]).toBeCloseTo(b[1], digits);
};
const square = { kind: 'polygon', points: [[-5, 45], [5, 45], [5, 55], [-5, 55]] };
const road = { kind: 'line', points: [[-10, 100], [10, 100]], width: 7 };

describe('the give', () => {
  it("is the engine's give unless said otherwise", () => {
    expect(GIVE).toEqual({ distance: 2, angle: 8, metres: 15 });
    expect(cleanGive(null)).toEqual(GIVE);
    expect(cleanGive({ angle: 3 })).toEqual({ ...GIVE, angle: 3 });
    expect(cleanGive({ distance: '1.5', angle: null, metres: 'x' })).toEqual({ ...GIVE, distance: 1.5 });
  });

  it('is held within its bounds', () => {
    expect(cleanGive({ distance: 0.5, angle: -2, metres: 1e6 })).toEqual({ distance: 1, angle: 0, metres: GIVE_BOUNDS.metres[1] });
    expect(cleanGive({ distance: 99, angle: 99 })).toEqual({ distance: 10, angle: 45, metres: 15 });
  });
});

describe('pushing a shape along its rays', () => {
  it('scales every distance and keeps every bearing', () => {
    const out = pushShape(square, 2);
    out.points.forEach((p, i) => {
      expect(Math.hypot(...p)).toBeCloseTo(2 * Math.hypot(...square.points[i]), 9);
      expect(bearingTo(p)).toBeCloseTo(bearingTo(square.points[i]), 9);
    });
    expect(out.kind).toBe('polygon');
    expect(pushShape(road, 0.5).width).toBe(7);
  });

  it('leaves the shape it was given alone', () => {
    const before = JSON.stringify(square);
    pushShape(square, 3);
    turnShape(square, 30);
    moveVertex(square, 0, [1, 1]);
    moveShape(square, [5, 5]);
    expect(JSON.stringify(square)).toBe(before);
  });

  it('stops at the reach and a metre out', () => {
    const far = pushShape(square, 1e6);
    expect(Math.max(...far.points.flat().map(Math.abs))).toBeCloseTo(SHAPE_REACH, 6);
    const near = pushShape(square, 1e-6);
    expect(Math.max(...near.points.map((p) => Math.hypot(...p)))).toBeCloseTo(1, 9);
    expect(pushShape(square, 0).points).toEqual(square.points);
    expect(pushShape(square, NaN).points).toEqual(square.points);
  });
});

describe('turning a shape about the eye', () => {
  it('turns it clockwise for a positive angle, distances kept', () => {
    const out = turnShape({ kind: 'point', points: [[0, 10]] }, 90);
    close(out.points[0], [10, 0]);
    close(turnShape({ kind: 'point', points: [[0, 10]] }, -90).points[0], [-10, 0]);
    const turned = turnShape(square, 37);
    turned.points.forEach((p, i) => {
      expect(Math.hypot(...p)).toBeCloseTo(Math.hypot(...square.points[i]), 9);
      expect(bearingTo(p)).toBeCloseTo(bearingTo(square.points[i]) + 37, 9);
    });
  });

  it('can turn it behind the eye', () => {
    const behind = turnShape(square, 180);
    expect(behind.points.every(([, y]) => y < 0)).toBe(true);
  });
});

describe('moving', () => {
  it('moves one corner, held within reach', () => {
    expect(moveVertex(square, 1, [9, 40]).points[1]).toEqual([9, 40]);
    expect(moveVertex(square, 1, [1e9, -1e9]).points[1]).toEqual([SHAPE_REACH, -SHAPE_REACH]);
    expect(moveVertex(square, 9, [1, 1]).points).toEqual(square.points);
    expect(moveVertex(square, 0, [NaN, 1]).points).toEqual(square.points);
  });

  it('moves the whole shape, the move cut short at the reach', () => {
    expect(moveShape(square, [10, -5]).points[0]).toEqual([5, 40]);
    const edge = moveShape(square, [1e9, 0]);
    expect(Math.max(...edge.points.map((p) => p[0]))).toBe(SHAPE_REACH);
    expect(edge.points[1][0] - edge.points[0][0]).toBe(10);
  });
});

describe('a shape held for the API', () => {
  it('rounds to a decimetre and keeps it within reach', () => {
    const out = holdShape({ kind: 'line', points: [[1.234, 5.678], [30000, -30000]], width: 7 });
    expect(out).toEqual({ kind: 'line', points: [[1.2, 5.7], [SHAPE_REACH, -SHAPE_REACH]], width: 7 });
  });

  it("drops the unreadable, the repeated and a ring's closing point", () => {
    const out = holdShape({ kind: 'polygon', points: [[0, 10], [0.01, 10.02], [NaN, 3], [10, 10], [10, 20], [0, 10]] });
    expect(out.points).toEqual([[0, 10], [10, 10], [10, 20]]);
  });

  it('thins a shape of too many points', () => {
    const points = Array.from({ length: 500 }, (_, i) => [i * 2, 100 + 30 * Math.sin(i / 7)]);
    const out = holdShape({ kind: 'line', points });
    expect(out.points.length).toBeLessThanOrEqual(MAX_SHAPE_POINTS);
    expect(out.points.length).toBeGreaterThan(20);
    const ring = holdShape({ kind: 'polygon', points: Array.from({ length: 400 }, (_, i) => pointAt((i / 400) * 360, 800).map((v) => v + (i % 2) * 0.4)) });
    expect(ring.points.length).toBeLessThanOrEqual(MAX_SHAPE_POINTS);
  });

  it('keeps one point for a point and a width for a line only', () => {
    expect(holdShape({ kind: 'point', points: [[1, 2], [3, 4]], width: 7 })).toEqual({ kind: 'point', points: [[1, 2]] });
    expect(holdShape({ kind: 'line', points: [[0, 0], [1, 1]], width: 900 }).width).toBe(100);
    expect(holdShape({ kind: 'line', points: [[0, 0], [1, 1]], width: -2 }).width).toBeUndefined();
  });

  it('refuses what is not a shape', () => {
    expect(holdShape(null)).toBeNull();
    expect(holdShape({ kind: 'circle', points: [[0, 0]] })).toBeNull();
    expect(holdShape({ kind: 'line', points: [[0, 0]] })).toBeNull();
    expect(holdShape({ kind: 'polygon', points: [[0, 0], [1, 1]] })).toBeNull();
  });
});

describe('saying where a shape stands', () => {
  it('says a range of distances, rough on purpose', () => {
    expect(rangeText(119.1, 260)).toBe('120–260 m');
    expect(rangeText(42, 47.2)).toBe('42–47 m');
    expect(rangeText(140, 141)).toBe('140 m');
    expect(rangeText(650, 1400)).toBe('0.7–1.4 km');
    expect(rangeText(12_000, 15_400)).toBe('12–15 km');
    expect(rangeText(100, 200, 'imperial')).toBe('328–656 ft');
    expect(rangeText(100, 2000, 'imperial')).toBe('328 ft–1.24 mi');
    expect(rangeText(100, 100, 'imperial')).toBe('328 ft');
  });
});
