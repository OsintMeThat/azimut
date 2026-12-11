import { describe, expect, it } from 'vitest';
import { MAX_SHAPE_POINTS, SHAPE_REACH } from '../clues.js';
import {
  angleText,
  cleanGive,
  GIVE,
  GIVE_BOUNDS,
  holdShape,
  moveShape,
  moveVertex,
  pushShape,
  rangeText,
  scaleGive,
  scaleShape,
  shapeReach,
  shapeSpan,
  shapeText,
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

  it('widens and tightens all at once, the distance about 1', () => {
    expect(scaleGive(GIVE, 2)).toEqual({ distance: 3, angle: 16, metres: 30 });
    expect(scaleGive(GIVE, 0.5)).toEqual({ distance: 1.5, angle: 4, metres: 7.5 });
    expect(scaleGive(GIVE, 0).distance).toBe(2);
    expect(scaleGive(GIVE, 100)).toEqual({ distance: 10, angle: 45, metres: 500 });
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
    scaleShape(square, 2);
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

describe('scaling a shape about its middle', () => {
  it('grows and shrinks it with its middle kept', () => {
    const out = scaleShape(square, 2);
    close(centreOf(out.points, true), [0, 50]);
    expect(out.points[1][0] - out.points[0][0]).toBeCloseTo(20, 9);
    expect(scaleShape(square, 0.5).points[1][0] - scaleShape(square, 0.5).points[0][0]).toBeCloseTo(5, 9);
  });

  it('stops at the reach and at a metre across', () => {
    const big = scaleShape(square, 1e6);
    expect(Math.max(...big.points.flat().map(Math.abs))).toBeLessThanOrEqual(SHAPE_REACH + 1e-6);
    const small = scaleShape(square, 1e-6);
    const across = Math.hypot(small.points[2][0] - small.points[0][0], small.points[2][1] - small.points[0][1]);
    expect(across).toBeCloseTo(1, 9);
  });

  it('leaves a point as it is', () => {
    expect(scaleShape({ kind: 'point', points: [[3, 4]] }, 2).points).toEqual([[3, 4]]);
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

describe('where a shape stands', () => {
  it('spans the bearings of a line ahead', () => {
    const span = shapeSpan(road);
    expect(span.from).toBeCloseTo(-Math.atan(0.1) * (180 / Math.PI), 9);
    expect(span.to).toBeCloseTo(Math.atan(0.1) * (180 / Math.PI), 9);
    expect(span.all).toBe(false);
  });

  it('follows a line round the back of the eye, not across the front', () => {
    const span = shapeSpan({ kind: 'line', points: [[-10, -100], [10, -100]] });
    expect(span.from).toBeCloseTo(174.29, 2);
    expect(span.to).toBeCloseTo(-174.29, 2);
    expect(span.width).toBeCloseTo(11.42, 2);
    const across = shapeSpan({ kind: 'line', points: [[-100, 10], [100, 10]] });
    expect(across.width).toBeCloseTo(168.58, 2);
  });

  it('goes all round an outline that holds the eye, or a line that circles it', () => {
    expect(shapeSpan({ kind: 'polygon', points: [[-5, -5], [5, -5], [5, 5], [-5, 5]] }).all).toBe(true);
    const circling = { kind: 'line', points: [0, 90, 180, 270, 359, 30].map((b) => pointAt(b, 50)) };
    expect(shapeSpan(circling).all).toBe(true);
  });

  it('spans nothing for a point, and is null for a shape on the eye', () => {
    expect(shapeSpan({ kind: 'point', points: [[10, 10]] })).toEqual({ from: 45, to: 45, width: 0, all: false });
    expect(shapeSpan({ kind: 'point', points: [[0, 0]] })).toBeNull();
  });

  it('reaches from its nearest side to its farthest point', () => {
    const reach = shapeReach(road);
    expect(reach.near).toBeCloseTo(100, 9);
    expect(reach.far).toBeCloseTo(Math.hypot(10, 100), 9);
    expect(shapeReach({ kind: 'polygon', points: [[-5, -5], [5, -5], [5, 5], [-5, 5]] }).near).toBe(0);
    expect(shapeReach({ kind: 'point', points: [[30, 40]] })).toEqual({ near: 50, far: 50 });
    expect(shapeReach({ kind: 'line', points: [] })).toBeNull();
  });
});

describe('saying where a shape stands', () => {
  it('says a bearing', () => {
    expect(angleText(0.3)).toBe('ahead');
    expect(angleText(-12.4)).toBe('12° left');
    expect(angleText(4)).toBe('4° right');
    expect(angleText(179.8)).toBe('behind');
    expect(angleText(-200)).toBe('160° right');
  });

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

  it('says where a shape stands in a line', () => {
    const wedge = { kind: 'polygon', points: [pointAt(-10, 120), pointAt(-10, 260), pointAt(4, 260), pointAt(4, 120)] };
    expect(shapeText(wedge)).toBe('10° left to 4° right · 120–260 m');
    expect(shapeText({ kind: 'point', points: [pointAt(-30, 140)] })).toBe('30° left · 140 m');
    expect(shapeText({ kind: 'polygon', points: [[-24, -32], [24, -32], [24, 32], [-24, 32]] })).toBe('all round · 0–40 m');
    expect(shapeText({ kind: 'line', points: [] })).toBe('');
  });
});
