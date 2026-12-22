import { describe, expect, it } from 'vitest';
import {
  bearingTo,
  boxOf,
  centreOf,
  cleanPoints,
  fold,
  insideRing,
  median,
  nearestOnPath,
  nearestOnSegment,
  pathLength,
  pointAt,
  ringArea,
  simplifyLine,
  simplifyRing,
  turned,
} from './plane.js';

const near = (a, b, digits = 6) => {
  expect(a[0]).toBeCloseTo(b[0], digits);
  expect(a[1]).toBeCloseTo(b[1], digits);
};

describe('angles on the plan', () => {
  it('folds degrees into (-180, 180]', () => {
    expect(fold(190)).toBe(-170);
    expect(fold(-180)).toBe(180);
    expect(fold(540)).toBe(180);
    expect(fold(-10)).toBe(-10);
  });

  it('reads a bearing clockwise from ahead, + right', () => {
    expect(bearingTo([0, 10])).toBe(0);
    expect(bearingTo([10, 0])).toBe(90);
    expect(bearingTo([-10, 0])).toBe(-90);
    expect(bearingTo([0, -10])).toBe(180);
    expect(bearingTo([0, 0])).toBe(0);
  });

  it('places a point along a bearing and turns points clockwise', () => {
    near(pointAt(90, 5), [5, 0]);
    near(pointAt(-45, Math.SQRT2), [-1, 1]);
    near(turned([0, 10], 90), [10, 0]);
    near(turned([0, 10], -90), [-10, 0]);
    near(turned([1, 2], 180, [1, 1]), [1, 0]);
  });
});

describe('points and rings', () => {
  it('keeps finite points and drops repeats', () => {
    expect(cleanPoints([[0, 0], [0, 0], [1, NaN], null, [2, 3], [2, 3]])).toEqual([[0, 0], [2, 3]]);
  });

  it('measures lengths, areas, middles and boxes', () => {
    const square = [[0, 0], [2, 0], [2, 2], [0, 2]];
    expect(pathLength(square)).toBe(6);
    expect(pathLength(square, true)).toBe(8);
    expect(ringArea(square)).toBe(4);
    expect(ringArea([...square].reverse())).toBe(-4);
    near(centreOf(square, true), [1, 1]);
    near(centreOf([[0, 0], [4, 0]]), [2, 0]);
    expect(boxOf(square)).toMatchObject({ minX: 0, maxX: 2, minY: 0, maxY: 2 });
    expect(boxOf(square).diagonal).toBeCloseTo(Math.hypot(2, 2));
  });

  it('tells inside from outside a ring', () => {
    const square = [[0, 0], [2, 0], [2, 2], [0, 2]];
    expect(insideRing([1, 1], square)).toBe(true);
    expect(insideRing([3, 1], square)).toBe(false);
  });

  it('finds the nearest point on a segment and a path', () => {
    const hit = nearestOnSegment([1, 5], [0, 0], [4, 0]);
    near(hit.point, [1, 0]);
    expect(hit.t).toBeCloseTo(0.25);
    expect(hit.distance).toBeCloseTo(5);
    expect(nearestOnSegment([9, 1], [0, 0], [4, 0]).t).toBe(1);
    const path = nearestOnPath([5, 3], [[0, 0], [4, 0], [4, 4]]);
    expect(path.index).toBe(1);
    expect(path.distance).toBeCloseTo(1);
    expect(nearestOnPath([1, -1], [[0, 0], [0, 4], [4, 4], [4, 0]], true).index).toBe(3);
  });

  it('takes the median', () => {
    expect(median([3, 1, 2])).toBe(2);
    expect(median([4, 1, 2, 3])).toBe(2.5);
    expect(median([])).toBeNaN();
  });
});

describe('simplifying', () => {
  it('drops the points of a straight line that change nothing', () => {
    const line = Array.from({ length: 50 }, (_, i) => [i, (i % 2) * 0.1]);
    expect(simplifyLine(line, 0.5)).toEqual([[0, 0], [49, 0.1]]);
  });

  it('thins a line further until it holds the most points allowed', () => {
    const zigzag = Array.from({ length: 500 }, (_, i) => [i, (i % 2) * 5]);
    expect(simplifyLine(zigzag, 0.1, 200).length).toBeLessThanOrEqual(200);
  });

  it('simplifies a ring and leaves no corner where the hand began', () => {
    const ring = [[5, 0], [10, 0], [10, 5], [10, 10], [5, 10], [0, 10], [0, 5], [0, 0]];
    const out = simplifyRing(ring, 0.5);
    expect(out).toHaveLength(4);
    expect(out).toEqual(expect.arrayContaining([[10, 0], [10, 10], [0, 10], [0, 0]]));
  });
});
