import { describe, expect, it } from 'vitest';
import { GIVE } from './edit.js';
import { ANY_LENS, HORIZON_GIVE, shapeOnPhoto, toGround, toPhoto } from './ground.js';
import { lineShape } from './line.js';
import { ringArea } from './plane.js';
import { buildingFromFront, DEPTH, footOf, PHOTO_SHIVER, roadFromEdges, TRACE_NOTES, tidyOnPhoto, traceToPlan } from './trace.js';

const ASPECT = 16 / 9;
const view = (more = {}) => ({
  aspect: ASPECT,
  lens: { min: 60, max: 60, projection: 'camera' },
  horizon: { v: 0.5, roll: 0, give: HORIZON_GIVE },
  eyeHeight: 1.6,
  ...more,
});
const onPhoto = (points, seen = view()) => points.map((p) => {
  const at = toPhoto(p, seen);
  return [at.u, at.v];
});
const close = (a, b, digits = 6) => {
  expect(a[0]).toBeCloseTo(b[0], digits);
  expect(a[1]).toBeCloseTo(b[1], digits);
};
const cos = (a, b, c) => {
  const u = [a[0] - b[0], a[1] - b[1]];
  const v = [c[0] - b[0], c[1] - b[1]];
  return (u[0] * v[0] + u[1] * v[1]) / (Math.hypot(...u) * Math.hypot(...v));
};

describe('the foot of a building outlined on the photo', () => {
  it('is the bottom of a box, left to right', () => {
    expect(footOf([[0.3, 0.3], [0.6, 0.3], [0.6, 0.7], [0.3, 0.7]])).toEqual([[0.3, 0.7], [0.6, 0.7]]);
    expect(footOf([[0.3, 0.7], [0.6, 0.7], [0.6, 0.3], [0.3, 0.3]])).toEqual([[0.3, 0.7], [0.6, 0.7]]);
  });

  it("leaves off a wall's upright end drawn by hand", () => {
    expect(footOf([[0.29, 0.3], [0.6, 0.3], [0.61, 0.7], [0.3, 0.71]])).toEqual([[0.3, 0.71], [0.61, 0.7]]);
  });

  it('keeps a corner where two walls are seen', () => {
    const outline = [[0.2, 0.3], [0.5, 0.25], [0.8, 0.3], [0.8, 0.65], [0.5, 0.75], [0.2, 0.65]];
    expect(footOf(outline)).toEqual([[0.2, 0.65], [0.5, 0.75], [0.8, 0.65]]);
  });

  it('gives back what is too small to have one', () => {
    expect(footOf([[0.2, 0.3], [0.4, 0.5]])).toEqual([[0.2, 0.3], [0.4, 0.5]]);
  });
});

describe('a building from its front on the plan', () => {
  it('stands one wall seen a depth deep, away from the eye', () => {
    const out = buildingFromFront([[-5, 30], [5, 30]]);
    expect(out.points).toEqual([[-5, 30], [5, 30], [5, 30 + DEPTH], [-5, 30 + DEPTH]]);
    expect(out.size).toEqual({ long: 10, short: 10 });
    expect(out.front).toEqual([[-5, 30], [5, 30]]);
    const behind = buildingFromFront([[5, -30], [-5, -30]], { depth: 6 });
    expect(behind.points[2]).toEqual([-5, -36]);
    expect(behind.size).toEqual({ long: 10, short: 6 });
  });

  it('squares two walls that meet at a corner into the rectangle they stand on', () => {
    const out = buildingFromFront([[-10, 28], [-5, 24], [0, 20], [10, 30]]);
    expect(out.points).toHaveLength(4);
    for (let i = 0; i < 4; i += 1) expect(Math.abs(cos(out.points[(i + 3) % 4], out.points[i], out.points[(i + 1) % 4]))).toBeLessThan(1e-9);
    // the walls keep their lengths and the corner stays where it was seen
    close(out.points[1], [0, 20]);
    expect(out.size.long).toBeCloseTo(Math.hypot(10, 10), 9);
    expect(out.size.short).toBeCloseTo(Math.hypot(10, 8), 9);
    // the building lies beyond the corner
    expect(Math.hypot(...out.points[3])).toBeGreaterThan(Math.hypot(...out.points[1]));
    expect(Math.abs(ringArea(out.points))).toBeCloseTo(out.size.long * out.size.short, 6);
  });

  it('reads walls seen from inside their corner as the longer wall', () => {
    const out = buildingFromFront([[-10, 20], [0, 30], [12, 18]]);
    expect(out.points).toHaveLength(4);
    expect(out.front).toEqual([[0, 30], [12, 18]]);
  });

  it('needs a front a metre long', () => {
    expect(buildingFromFront([[0, 30], [0.4, 30]])).toBeNull();
    expect(buildingFromFront([[0, 30]])).toBeNull();
  });
});

describe('a road from its two edges', () => {
  // a road 7 m wide whose middle runs 3 m right of the eye, from 8 to 80 m out
  const left = onPhoto([[-0.5, 8], [-0.5, 80]]);
  const right = onPhoto([[6.5, 8], [6.5, 80]]);

  it('finds its centre line and its width', () => {
    const out = roadFromEdges(left, right, view());
    expect(out.shape.kind).toBe('line');
    for (const [x] of out.shape.points) expect(x).toBeCloseTo(3, 6);
    expect(out.shape.points[0][1]).toBeCloseTo(8, 6);
    expect(out.measured).toBeCloseTo(7, 6);
    expect(out.road).toBe('road');
    expect(out.shape.width).toBe(7);
    expect(out.raw.left).toHaveLength(2);
    expect(out.give.distance).toBeGreaterThanOrEqual(GIVE.distance);
  });

  it("reads a track and a highway by their width, or takes the analyst's class", () => {
    expect(roadFromEdges(onPhoto([[1, 8], [1, 80]]), onPhoto([[5, 8], [5, 80]]), view()).road).toBe('track');
    expect(roadFromEdges(onPhoto([[-8, 8], [-8, 80]]), onPhoto([[12, 8], [12, 80]]), view()).road).toBe('highway');
    const chosen = roadFromEdges(left, right, view(), { road: 'highway' });
    expect(chosen.shape.width).toBe(20);
    expect(chosen.measured).toBeCloseTo(7, 6);
  });

  it('reads only where the edges face each other', () => {
    // the left edge drawn on three times as far: most of it has nothing across from it
    const out = roadFromEdges(onPhoto([[-0.5, 8], [-0.5, 200]]), onPhoto([[6.5, 8], [6.5, 60]]), view());
    expect(out.measured).toBeCloseTo(7, 6);
    expect(Math.max(...out.shape.points.map((p) => p[1]))).toBeLessThanOrEqual(60 + 1e-6);
  });

  it('gives nothing when an edge is all above the horizon', () => {
    expect(roadFromEdges(left, [[0.6, 0.3], [0.7, 0.2]], view())).toBeNull();
  });
});

describe('a trace laid on the plan', () => {
  it('lays a tap on the ground as a point', () => {
    const out = traceToPlan('tower', { kind: 'point', points: [[0.6, 0.7]] }, view());
    expect(out.shape.kind).toBe('point');
    close(out.shape.points[0], toGround({ u: 0.6, v: 0.7 }, view()).point, 9);
    expect(out.note).toBeNull();
    expect(out.give).toEqual({ distance: GIVE.distance, angle: GIVE.angle, metres: GIVE.metres });
  });

  it('turns a tap above the horizon or at it into a click, its bearing only', () => {
    const sky = traceToPlan('tower', { kind: 'point', points: [[0.7, 0.2]] }, view());
    expect(sky).toMatchObject({ shape: null, note: 'sky', click: { u: 0.7, v: 0.2 } });
    expect(sky.bearing).toBeGreaterThan(0);
    expect(traceToPlan('tower', { kind: 'point', points: [[0.5, 0.501]] }, view()).note).toBe('far');
    expect(TRACE_NOTES.sky).toBeTruthy();
    expect(TRACE_NOTES.far).toBeTruthy();
  });

  it('lays a road drawn along its middle, smoothed and given a width', () => {
    const trace = onPhoto([[0, 6], [1, 20], [3, 40], [6, 70]]);
    const out = traceToPlan('road', { kind: 'line', points: trace }, view(), { road: 'track' });
    expect(out.shape.kind).toBe('line');
    expect(out.shape.width).toBe(4);
    expect(out.raw).toHaveLength(4);
    close(out.raw[2], [3, 40]);
    close(out.shape.points[0], [0, 6]);
    close(out.shape.points.at(-1), [6, 70]);
  });

  it('lays a road from its two edges when the second is given', () => {
    const left = onPhoto([[-0.5, 8], [-0.5, 80]]);
    const right = onPhoto([[6.5, 8], [6.5, 80]]);
    const out = traceToPlan('road', { kind: 'line', points: left }, view(), { edge: right });
    expect(out.road).toBe('road');
    expect(out.shape.width).toBe(7);
    expect(out.raw.right).toHaveLength(2);
    expect(traceToPlan('road', { kind: 'line', points: left }, view(), { edge: [[0.5, 0.1], [0.6, 0.2]] }).note).toBe('sky');
  });

  it('lays a building from its foot line', () => {
    const foot = onPhoto([[-6, 30], [6, 30]]);
    const out = traceToPlan('buildings', { kind: 'line', points: foot }, view(), { depth: 8 });
    expect(out.form).toBe('rect');
    expect(out.size.long).toBeCloseTo(12, 9);
    expect(out.size.short).toBe(8);
    close(out.shape.points[0], [-6, 30]);
    close(out.shape.points[2], [6, 38]);
  });

  it('lays a building from its outline by its foot', () => {
    const [a, b] = onPhoto([[-6, 30], [6, 30]]);
    const outline = [[a[0], 0.3], [b[0], 0.3], b, a];
    const out = traceToPlan('buildings', { kind: 'polygon', points: outline }, view());
    expect(out.shape.kind).toBe('polygon');
    close(out.shape.points[0], [-6, 30]);
    expect(out.size.long).toBeCloseTo(12, 9);
    expect(out.size.short).toBe(DEPTH);
  });

  it("lays a field's outline as the ground it covers", () => {
    const corners = [[-20, 30], [20, 30], [25, 90], [-25, 90]];
    const out = traceToPlan('field', { kind: 'polygon', points: onPhoto(corners) }, view());
    expect(out.shape.kind).toBe('polygon');
    expect(out.shape.points).toHaveLength(4);
    for (const corner of corners) expect(out.shape.points.some((p) => Math.hypot(p[0] - corner[0], p[1] - corner[1]) < 1e-6)).toBe(true);
  });

  it('cuts an outline drawn up into the sky at the horizon', () => {
    const out = traceToPlan('field', { kind: 'polygon', points: [[0.3, 0.3], [0.7, 0.3], [0.7, 0.8], [0.3, 0.8]] }, view());
    expect(out.shape.points).toHaveLength(4);
    const far = Math.max(...out.shape.points.map((p) => Math.hypot(...p)));
    expect(far).toBeGreaterThan(500);
  });

  it('lays nothing of a trace all above the horizon, and says so', () => {
    expect(traceToPlan('road', { kind: 'line', points: [[0.2, 0.3], [0.8, 0.2]] }, view())).toMatchObject({ shape: null, note: 'sky' });
    expect(traceToPlan('buildings', { kind: 'line', points: [[0.2, 0.3], [0.8, 0.2]] }, view()).note).toBe('sky');
    expect(traceToPlan('buildings', { kind: 'line', points: onPhoto([[0, 30], [0.3, 30]]) }, view()).note).toBe('short');
    expect(traceToPlan('road', { kind: 'line', points: [] }, view()).note).toBe('short');
  });

  it('loosens the give as far as the lens leaves the photo unsure', () => {
    const trace = { kind: 'line', points: onPhoto([[0, 6], [2, 30], [3, 60]]) };
    const known = traceToPlan('road', trace, view());
    const any = traceToPlan('road', trace, view({ lens: ANY_LENS }));
    expect(known.give.distance).toBe(GIVE.distance);
    expect(any.give.distance).toBeGreaterThan(5);
    expect(any.give.angle).toBeGreaterThanOrEqual(GIVE.angle);
  });

  it('comes back on the photo where it was traced', () => {
    const traced = [[0.42, 0.93], [0.57, 0.62]];
    const out = traceToPlan('road', { kind: 'line', points: traced }, view());
    const { pieces } = shapeOnPhoto(out.shape, view());
    close(pieces[0].points[0], traced[0], 9);
    close(pieces[0].points.at(-1), traced[1], 9);
    const outline = [[0.3, 0.9], [0.7, 0.9], [0.62, 0.6], [0.38, 0.6]];
    const field = traceToPlan('field', { kind: 'polygon', points: outline }, view());
    const back = shapeOnPhoto(field.shape, view()).pieces[0].points;
    for (const corner of outline) expect(back.some((p) => Math.hypot(p[0] - corner[0], p[1] - corner[1]) < 1e-9)).toBe(true);
  });
});

describe('a line traced on the photo', () => {
  /** A road on the ground traced on the photo every half metre, a pixel or so of shiver on each point but the ends. */
  function traced(ground, size = 0.0012) {
    const dense = [];
    for (let i = 1; i < ground.length; i += 1) {
      const [a, b] = [ground[i - 1], ground[i]];
      const n = Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / 0.5);
      for (let k = 0; k < n; k += 1) dense.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n]);
    }
    dense.push(ground.at(-1));
    const shiver = (i) => size * (0.6 * Math.sin(i * 1.7) + 0.4 * Math.sin(i * 4.3 + 1));
    return onPhoto(dense).map((p, i, all) => (i === 0 || i === all.length - 1 ? p : [p[0] + shiver(i), p[1] + shiver(i + 40)]));
  }

  it('is tidied where the hand drew it: its shiver gone, its bend kept on the ground', () => {
    const bend = 25 * (Math.PI / 180);
    const hand = traced([[0, 6], [0, 30], [30 * Math.sin(bend), 30 + 30 * Math.cos(bend)]]);
    const out = traceToPlan('road', { kind: 'line', points: hand }, view());
    const [turn, ...more] = lineShape(out.shape.points).bends;
    expect(more).toEqual([]);
    expect(Math.abs(turn.angle - 25)).toBeLessThan(2.5);
    expect(out.shape.width).toBe(7);
    expect(out.shape.points.length).toBeLessThan(hand.length / 4);
    // as drawn, every point of the hand laid on the ground
    expect(out.raw).toHaveLength(hand.length);
  });

  it('straightens a shivering straight trace on the photo, its ends kept', () => {
    const hand = traced([[2, 6], [2, 60]]);
    const out = tidyOnPhoto(hand, ASPECT);
    expect(out).toHaveLength(2);
    close(out[0], hand[0], 12);
    close(out[1], hand.at(-1), 12);
    expect(PHOTO_SHIVER).toBeGreaterThan(0);
  });
});
