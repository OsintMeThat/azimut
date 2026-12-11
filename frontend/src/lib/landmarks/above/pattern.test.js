import { describe, expect, it } from 'vitest';
import { local } from '../../horizon/find.js';
import cases from './pattern.cases.json';
import { fitPreview, layAt, scaleRange, shapeFor, toRequest, widthRange, WIDTH_GIVE } from './pattern.js';
import { camera, trace } from './rectify.js';

describe("the scale, as the engine's scale_range says it (pattern.cases.json)", () => {
  for (const c of cases) {
    it(c.name, () => {
      if (c.error) {
        expect(() => scaleRange(c.pattern)).toThrow(c.error);
        return;
      }
      const got = scaleRange(c.pattern);
      expect(got.source).toBe(c.source);
      expect(got.low).toBeCloseTo(c.low, 9);
      expect(got.high).toBeCloseTo(c.high, 9);
      expect(got.says).toHaveLength(c.says);
    });
  }
});

describe('what gives the scale', () => {
  it('says it: typed, the height, or the houses, the lines’ widths and the vehicles traced', () => {
    const frame = { width: 1000, height: 750 };
    const house = { id: 'h', kind: 'buildings', shape: { kind: 'polygon', points: [[0.2, 0.2], [0.3, 0.2], [0.3, 0.3], [0.2, 0.3]] } };
    const road = { id: 'r', kind: 'road', width: 0.01, shape: { kind: 'line', points: [[0, 0.5], [1, 0.5]] } };
    expect(scaleRange({ frame, elements: [house] }).from).toEqual(['houses']);
    expect(scaleRange({ frame, elements: [road] }).from).toEqual(['widths']);
    expect(scaleRange({ frame, elements: [house, road] }).from).toEqual(['houses', 'widths']);
    // a height with no lens spans every lens, zoomed ones too: the buildings traced narrow it, as any building
    expect(scaleRange({ frame, elements: [house], height_m: [200, 300] }).from).toEqual(['height', 'houses']);
    expect(scaleRange({ frame, elements: [house], height_m: [200, 300], lens: { hfov_deg: 70 } }).from).toEqual(['height']);
    const pickup = { id: 'v', kind: 'vehicle', shape: { kind: 'polygon', points: [[0.5, 0.5], [0.55, 0.5], [0.55, 0.52], [0.5, 0.52]] } };
    expect(scaleRange({ frame, elements: [road, pickup] }).from).toEqual(['widths', 'vehicles']);
    expect(scaleRange({ frame, elements: [], scale: { metres_per_px_min: 0.1, metres_per_px_max: 0.2 } }).from).toEqual(['typed']);
  });
});

describe('the request', () => {
  it('keeps what the engine reads and leaves the rest', () => {
    const pattern = {
      view: 'oblique',
      frame: { width: 3999.6, height: 3000 },
      tilt_deg: 30,
      horizon: { v: 0.1 },
      lens: { focal35_mm: 24 },
      height_m: [80, 120],
      elements: [
        { id: 'r', kind: 'road', shape: { kind: 'line', points: [[0, 0], [1, 1]] }, width: 0.003, width_m: 6, colour: 'x' },
        { id: 'h', kind: 'buildings', shape: { kind: 'polygon', points: [[0, 0], [1, 0], [1, 1]] }, width: 0.2 },
      ],
      selected: 'r',
    };
    expect(toRequest(pattern)).toEqual({
      view: 'oblique',
      frame: { width: 4000, height: 3000 },
      horizon: { v: 0.1, roll: 0 },
      lens: { focal35_mm: 24 },
      height_m: [80, 120],
      elements: [
        { id: 'r', kind: 'road', shape: { kind: 'line', points: [[0, 0], [1, 1]] }, width: 0.003, width_m: 6 },
        { id: 'h', kind: 'buildings', shape: { kind: 'polygon', points: [[0, 0], [1, 0], [1, 1]] } },
      ],
    });
    // what names an element and that the map may lack it ride when said
    const named = toRequest({ frame: { width: 10, height: 10 }, elements: [{ id: 'h', kind: 'buildings', shape: { kind: 'polygon', points: [[0, 0], [1, 0], [1, 1]] }, tag: 'building=mosque', mapped: 'maybe', label: 'x' }] });
    expect(toRequest({ frame: { width: 10, height: 10 }, elements: [], complete: true }).complete).toBe(true);
    // a patch traced empty says what it rules out, no building unless said
    const patch = { id: 'z', kind: 'empty', shape: { kind: 'polygon', points: [[0, 0], [1, 0], [1, 1]] } };
    expect(toRequest({ frame: { width: 10, height: 10 }, elements: [patch, { ...patch, id: 'y', none: 'roads' }] }).elements.map((one) => one.none)).toEqual(['buildings', 'roads']);
    expect(toRequest({ frame: { width: 10, height: 10 }, elements: [], complete: false })).not.toHaveProperty('complete');
    expect(named.elements[0]).toEqual({ id: 'h', kind: 'buildings', shape: { kind: 'polygon', points: [[0, 0], [1, 0], [1, 1]] }, tag: 'building=mosque', mapped: 'maybe' });
    expect(toRequest({ frame: { width: 10, height: 10 }, tilt_deg: 30, elements: [] })).toEqual({
      view: 'nadir', frame: { width: 10, height: 10 }, elements: [],
    });
  });

  it('traces each kind as the engine takes it', () => {
    expect(shapeFor('road', true)).toBe('line');
    expect(shapeFor('buildings', false)).toBe('polygon');
    expect(shapeFor('water', true)).toBe('polygon');
    expect(shapeFor('water', false)).toBe('line');
    expect(widthRange(6)).toEqual([6 / WIDTH_GIVE, 6 * WIDTH_GIVE]);
    expect(widthRange([4, 5])).toEqual([4, 5]);
    expect(widthRange(null)).toBeNull();
  });
});

describe('a found spot laid back on the map', () => {
  it("puts the frame's points where the spot's ground matrix says", () => {
    // a ground matrix laying the frame's top 500 m west of the spot and its right edge 500 m south
    const spot = { lat: 13.17, lon: 43.8, ground: [[0, 1000, -500], [-1000, 0, 500], [0, 0, 1]] };
    const top = layAt(spot, [0.5, 0]);
    const metres = local({ lat: spot.lat, lon: spot.lon }, top);
    expect(metres.x).toBeCloseTo(-500 + 0, 6);
    expect(metres.y).toBeCloseTo(0, 6);
    const right = local({ lat: spot.lat, lon: spot.lon }, layAt(spot, [1, 0.5]));
    expect(right.x).toBeCloseTo(0, 6);
    expect(right.y).toBeCloseTo(-500, 6);
    expect(layAt({ ...spot, ground: [[1, 0, 0], [0, 1, 0], [0, 0, -1]] }, [0.5, 0.5])).toBeNull();
  });

  it('reads a matrix scaled by any positive weight the same (the engine scales the centre to 1)', () => {
    const tilted = [[2.1e3, -4.0e2, -9.5e2], [3.0e2, -1.6e3, 1.1e3], [0, 0.9, 0.55]];
    const weight = tilted[2][0] * 0.5 + tilted[2][1] * 0.5 + tilted[2][2];
    const scaled = tilted.map((row) => row.map((v) => v / weight));
    for (const uv of [[0.5, 0.5], [0, 1], [1, 0.4], [0.2, 0.7]]) {
      const a = layAt({ lat: 13.17, lon: 43.8, ground: tilted }, uv);
      const b = layAt({ lat: 13.17, lon: 43.8, ground: scaled }, uv);
      expect(b.lat).toBeCloseTo(a.lat, 12);
      expect(b.lon).toBeCloseTo(a.lon, 12);
    }
  });
});

describe('the live preview', () => {
  it('fits the laid-flat trace in its box, north up', () => {
    const pattern = {
      frame: { width: 4000, height: 3000 },
      elements: [{ id: 'r', kind: 'road', shape: { kind: 'line', points: [[0.25, 0.5], [0.75, 0.25]] } }],
    };
    const laid = trace(pattern, camera(pattern));
    const fit = fitPreview(laid, { width: 220, height: 120 }, 10);
    const screen = laid.elements[0].pieces[0].map(([x, y]) => [fit.x0 + x * fit.scale, fit.y0 - y * fit.scale]);
    screen.flat().forEach((v) => expect(v).toBeGreaterThanOrEqual(9.999));
    expect(Math.max(...screen.map((p) => p[0]))).toBeLessThanOrEqual(210.001);
    expect(screen[1][1]).toBeLessThan(screen[0][1]); // the second point lies higher on the frame, and on screen
    expect(fitPreview({ elements: [] }, { width: 100, height: 50 })).toEqual({ scale: 1, x0: 50, y0: 25 });
  });
});
