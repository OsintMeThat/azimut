import { describe, expect, it } from 'vitest';
import { HORIZON_GIVE, HORIZON_NOTES, horizonAt, horizonFromEdges, horizonFromLine } from './ground.js';

const RAD = Math.PI / 180;
const ASPECT = 16 / 9;

describe('the horizon', () => {
  it('reads a level line drawn along it', () => {
    expect(horizonFromLine([0.1, 0.45], [0.9, 0.45])).toEqual({ horizon: { v: 0.45, roll: 0, give: HORIZON_GIVE }, note: null });
  });

  it('reads a rolled line, either way round: rising to the right is a positive roll', () => {
    const a = horizonFromLine([0.1, 0.5], [0.9, 0.4], 1);
    const b = horizonFromLine([0.9, 0.4], [0.1, 0.5], 1);
    expect(a.horizon.roll).toBeCloseTo(Math.atan(0.1 / 0.8) / RAD, 9);
    expect(a.horizon.v).toBeCloseTo(0.45, 9);
    expect(b.horizon.roll).toBeCloseTo(a.horizon.roll, 9);
    expect(b.horizon.v).toBeCloseTo(a.horizon.v, 9);
    expect(horizonAt(a.horizon, 0.1, 1)).toBeCloseTo(0.5, 9);
  });

  it('refuses a line too short or too steep, and says why', () => {
    expect(horizonFromLine([0.5, 0.5], [0.505, 0.5])).toEqual({ horizon: null, note: 'short' });
    expect(horizonFromLine([0.5, 0.2], [0.55, 0.8])).toEqual({ horizon: null, note: 'steep' });
    expect(HORIZON_NOTES.short).toBeTruthy();
    expect(HORIZON_NOTES.steep).toBeTruthy();
  });

  it("finds the row where a road's two edges meet", () => {
    const met = horizonFromEdges([[0.2, 1], [0.45, 0.55]], [[0.8, 1], [0.55, 0.55]]);
    expect(met.note).toBeNull();
    expect(met.vanishing.u).toBeCloseTo(0.5, 9);
    expect(met.vanishing.v).toBeCloseTo(0.46, 9);
    expect(met.horizon.v).toBeCloseTo(0.46, 9);
    expect(met.horizon.roll).toBe(0);
    expect(met.horizon.give).toBeGreaterThanOrEqual(HORIZON_GIVE);
  });

  it('reads the edges from strokes of many points', () => {
    const edge = (from, to) => Array.from({ length: 11 }, (_, i) => [from[0] + ((to[0] - from[0]) * i) / 10, from[1] + ((to[1] - from[1]) * i) / 10]);
    const met = horizonFromEdges(edge([0.1, 0.95], [0.35, 0.6]), edge([0.7, 0.95], [0.48, 0.6]));
    expect(met.horizon).not.toBeNull();
    expect(horizonAt(met.horizon, met.vanishing.u, ASPECT)).toBeCloseTo(met.vanishing.v, 9);
  });

  it('carries a drawn roll through the vanishing point', () => {
    const met = horizonFromEdges([[0.2, 1], [0.45, 0.55]], [[0.8, 1], [0.55, 0.55]], ASPECT, { roll: 5 });
    expect(met.horizon.roll).toBe(5);
    // the horizon passes through the vanishing point, here on the centre column
    expect(horizonAt(met.horizon, met.vanishing.u, ASPECT)).toBeCloseTo(met.vanishing.v, 9);
    const aside = horizonFromEdges([[0.3, 1], [0.6, 0.55]], [[0.9, 1], [0.7, 0.55]], ASPECT, { roll: 5 });
    expect(horizonAt(aside.horizon, aside.vanishing.u, ASPECT)).toBeCloseTo(aside.vanishing.v, 9);
  });

  it('gives short edges more give than long ones', () => {
    const long = horizonFromEdges([[0.1, 1], [0.4, 0.6]], [[0.9, 1], [0.6, 0.6]]);
    const short = horizonFromEdges([[0.36, 0.66], [0.4, 0.6]], [[0.64, 0.66], [0.6, 0.6]]);
    expect(short.horizon.give).toBeGreaterThan(long.horizon.give);
  });

  it('refuses parallel edges', () => {
    expect(horizonFromEdges([[0.3, 1], [0.3, 0.5]], [[0.7, 1], [0.7, 0.5]])).toMatchObject({ horizon: null, note: 'parallel' });
    // nearly parallel: they meet so far off that nothing can be read from it
    expect(horizonFromEdges([[0.3, 1], [0.3, 0.5]], [[0.7, 1], [0.699, 0.5]]).horizon).toBeNull();
  });

  it('refuses edges that spread going up, and edges that cross where drawn', () => {
    expect(horizonFromEdges([[0.45, 1], [0.2, 0.5]], [[0.55, 1], [0.8, 0.5]]).note).toBe('below');
    expect(horizonFromEdges([[0.2, 1], [0.8, 0.5]], [[0.8, 1], [0.2, 0.5]]).note).toBe('crossed');
  });

  it('keeps a horizon above the frame and says so', () => {
    // a camera looking down: the edges meet above the top of the photo
    const met = horizonFromEdges([[0.3, 1], [0.45, 0.2]], [[0.7, 1], [0.55, 0.2]]);
    expect(met.note).toBe('above');
    expect(met.horizon.v).toBeLessThan(0);
  });

  it('refuses edges too short to read', () => {
    expect(horizonFromEdges([[0.3, 1], [0.3, 0.995]], [[0.7, 1], [0.6, 0.5]]).note).toBe('short');
    expect(horizonFromEdges([[0.3, 1]], [[0.7, 1], [0.6, 0.5]]).note).toBe('short');
  });
});
