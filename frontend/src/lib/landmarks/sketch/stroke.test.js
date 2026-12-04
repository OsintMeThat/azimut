import { describe, expect, it } from 'vitest';
import { ringArea } from './plane.js';
import {
  KIND_FOR_FORM,
  rangeTolerance,
  readStroke,
  roadClass,
  roadWidth,
  ROAD_WIDTHS,
  simplifyArea,
  smartShape,
  smoothRoad,
  squareBuilding,
} from './stroke.js';

const RAD = Math.PI / 180;

/** A wobble that is the same on every run: a few sines, `size` at most. */
const wobble = (i, size) => size * (0.6 * Math.sin(i * 1.7) + 0.4 * Math.sin(i * 4.3 + 1));

/** Points along the sides of a ring, `per` a side, each nudged by the wobble. */
function handDrawn(corners, per = 20, size = 0.3) {
  const out = [];
  let k = 0;
  for (let i = 0; i < corners.length; i += 1) {
    const a = corners[i];
    const b = corners[(i + 1) % corners.length];
    for (let s = 0; s < per; s += 1) {
      const t = s / per;
      out.push([a[0] + (b[0] - a[0]) * t + wobble(k, size), a[1] + (b[1] - a[1]) * t + wobble(k + 50, size)]);
      k += 1;
    }
  }
  return out;
}

const spun = ([x, y], degrees, [cx, cy] = [0, 0]) => {
  const a = degrees * RAD;
  return [cx + (x - cx) * Math.cos(a) - (y - cy) * Math.sin(a), cy + (x - cx) * Math.sin(a) + (y - cy) * Math.cos(a)];
};

/** Every corner of a ring is a right angle. */
function expectSquare(points) {
  for (let i = 0; i < points.length; i += 1) {
    const a = points[(i + points.length - 1) % points.length];
    const b = points[i];
    const c = points[(i + 1) % points.length];
    const u = [b[0] - a[0], b[1] - a[1]];
    const v = [c[0] - b[0], c[1] - b[1]];
    const cos = (u[0] * v[0] + u[1] * v[1]) / (Math.hypot(...u) * Math.hypot(...v));
    expect(Math.abs(cos)).toBeLessThan(1e-9);
  }
}

describe('reading a stroke', () => {
  it('reads a tap as a point in its middle', () => {
    const out = readStroke([[10, 10], [11, 10], [12, 11]]);
    expect(out.kind).toBe('point');
    expect(out.points[0][0]).toBeCloseTo(11, 9);
    expect(out.points[0][1]).toBeCloseTo(31 / 3, 9);
    expect(out.raw).toHaveLength(3);
  });

  it('reads a stroke that goes somewhere as a line, its wobble thinned', () => {
    const stroke = Array.from({ length: 60 }, (_, i) => [i * 3, 100 + (i % 2) * 0.8]);
    const out = readStroke(stroke);
    expect(out.kind).toBe('line');
    expect(out.points).toHaveLength(2);
    expect(out.raw).toHaveLength(60);
  });

  it('reads a stroke that comes back to its start as an outline', () => {
    const stroke = handDrawn([[0, 0], [120, 0], [120, 80], [0, 80]], 15, 0.6).slice(0, -1);
    const out = readStroke(stroke);
    expect(out.kind).toBe('polygon');
    expect(out.points.length).toBeGreaterThanOrEqual(4);
    expect(out.points.length).toBeLessThanOrEqual(8);
  });

  it('closes a large loop whose end stops short, by a share of its length', () => {
    const loop = Array.from({ length: 80 }, (_, i) => {
      const a = (i / 80) * 1.93 * Math.PI;
      return [200 + 150 * Math.cos(a), 200 + 150 * Math.sin(a)];
    });
    expect(readStroke(loop).kind).toBe('polygon');
  });

  it('keeps a line drawn out and back, which encloses nothing, a line', () => {
    expect(readStroke([[0, 0], [100, 0], [50, 0.5], [0, 1]]).kind).toBe('line');
  });

  it('keeps a U whose ends stay apart a line', () => {
    expect(readStroke([[0, 0], [0, 100], [100, 100], [100, 0]]).kind).toBe('line');
  });

  it('takes its tolerances from the caller', () => {
    const small = [[0, 0], [3, 0], [3, 3]];
    expect(readStroke(small).kind).toBe('point');
    expect(readStroke(small, { tap: 1 }).kind).toBe('line');
  });

  it('reads nothing from nothing', () => {
    expect(readStroke([])).toBeNull();
    expect(readStroke(null)).toBeNull();
    expect(readStroke([[NaN, 1]])).toBeNull();
  });

  it("names a form's kind until the analyst says another", () => {
    expect(KIND_FOR_FORM).toEqual({ line: 'road', polygon: 'buildings', point: 'tower' });
  });
});

describe('roads', () => {
  it('has three widths', () => {
    expect(ROAD_WIDTHS.map((one) => [one.id, one.metres])).toEqual([
      ['track', 4],
      ['road', 7],
      ['highway', 20],
    ]);
    expect(roadWidth('highway')).toBe(20);
    expect(roadWidth('lane')).toBe(7);
  });

  it('gives a measured width the nearest class', () => {
    expect(roadClass(3)).toBe('track');
    expect(roadClass(5)).toBe('track');
    expect(roadClass(6)).toBe('road');
    expect(roadClass(11)).toBe('road');
    expect(roadClass(13)).toBe('highway');
    expect(roadClass(40)).toBe('highway');
    expect(roadClass(0)).toBe('road');
    expect(roadClass(NaN)).toBe('road');
  });

  it('smooths a wobbly road, keeping its two ends', () => {
    const drawn = Array.from({ length: 80 }, (_, i) => [i * 2 + wobble(i, 0.3), 50 + wobble(i + 9, 0.3)]);
    const out = smoothRoad(drawn);
    expect(out.kind).toBe('line');
    expect(out.points[0]).toEqual(drawn[0]);
    expect(out.points.at(-1)).toEqual(drawn.at(-1));
    expect(out.points.length).toBeLessThan(10);
    expect(out.raw).toEqual(drawn);
  });

  it('rounds a bend rather than leaving a corner', () => {
    const bend = [...Array.from({ length: 20 }, (_, i) => [0, i * 5]), ...Array.from({ length: 20 }, (_, i) => [i * 5 + 5, 95])];
    const out = smoothRoad(bend);
    // the corner at (0, 95) is cut: no point of the smooth road stands on it
    expect(out.points.some(([x, y]) => x === 0 && y === 95)).toBe(false);
    expect(out.points.length).toBeGreaterThan(3);
    // and it stays close to the drawn line
    for (const [x, y] of out.points) expect(Math.min(Math.abs(x), Math.abs(y - 95))).toBeLessThan(12);
  });

  it('needs two points', () => {
    expect(smoothRoad([[1, 1]])).toBeNull();
  });
});

describe('buildings', () => {
  it('squares a wobbly, turned rectangle and gives its sides in metres', () => {
    const corners = [[-10, -5], [10, -5], [10, 5], [-10, 5]].map((p) => spun([p[0] + 100, p[1] + 50], 30, [100, 50]));
    const out = squareBuilding(handDrawn(corners, 20, 0.3));
    expect(out.form).toBe('rect');
    expect(out.points).toHaveLength(4);
    expectSquare(out.points);
    // the hand's wobble cancels: the sides drawn, not the outermost reach of the stroke
    expect(out.size).toEqual({ long: 20, short: 10 });
    expect(Math.abs(ringArea(out.points))).toBeCloseTo(out.size.long * out.size.short, 6);
    // turned as drawn: its long side runs at 30°
    const sides = out.points.map((p, i) => [p, out.points[(i + 1) % 4]]);
    const longest = sides.reduce((a, b) => (Math.hypot(b[1][0] - b[0][0], b[1][1] - b[0][1]) > Math.hypot(a[1][0] - a[0][0], a[1][1] - a[0][1]) ? b : a));
    const angle = (Math.atan2(longest[1][1] - longest[0][1], longest[1][0] - longest[0][0]) / RAD + 360) % 180;
    expect(angle).toBeCloseTo(30, 0);
    expect(out.raw).toHaveLength(80);
  });

  it('gives its sides to half a metre', () => {
    const out = squareBuilding([[0, 0], [12.3, 0], [12.3, 7.8], [0, 7.8]]);
    expect(out.size).toEqual({ long: 12.5, short: 8 });
  });

  it('squares an L as an L', () => {
    const corners = [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]].map((p) => spun(p, -15));
    const out = squareBuilding(handDrawn(corners, 12, 0.2));
    expect(out.form).toBe('L');
    expect(out.points).toHaveLength(6);
    expectSquare(out.points);
    expect(Math.abs(ringArea(out.points))).toBeGreaterThan(250);
    expect(Math.abs(ringArea(out.points))).toBeLessThan(350);
  });

  it('finds the notch in any corner', () => {
    const notched = [
      [[0, 0], [20, 0], [20, 20], [10, 20], [10, 10], [0, 10]],
      [[0, 0], [10, 0], [10, 10], [20, 10], [20, 20], [0, 20]],
      [[10, 0], [20, 0], [20, 20], [0, 20], [0, 10], [10, 10]],
    ];
    for (const ring of notched) {
      const out = squareBuilding(ring);
      expect(out.form).toBe('L');
      expectSquare(out.points);
      expect(Math.abs(ringArea(out.points))).toBeCloseTo(300, -1);
    }
  });

  it('keeps a rectangle with a small bite a rectangle', () => {
    const out = squareBuilding([[0, 0], [20, 0], [20, 9], [18, 9], [18, 10], [0, 10]]);
    expect(out.form).toBe('rect');
  });

  it('is made a rectangle or an L when the analyst says', () => {
    const l = [[0, 0], [20, 0], [20, 10], [10, 10], [10, 20], [0, 20]];
    expect(squareBuilding(l, { as: 'rect' }).form).toBe('rect');
    expect(squareBuilding(l, { as: 'rect' }).points).toHaveLength(4);
    const forced = squareBuilding([[0, 0], [20, 0], [20, 10], [0, 10]], { as: 'L' });
    expect(forced.form).toBe('L');
    expectSquare(forced.points);
  });

  it('takes an outline drawn back to its start', () => {
    expect(squareBuilding([[0, 0], [10, 0], [10, 6], [0, 6], [0, 0]]).points).toHaveLength(4);
  });

  it('refuses what encloses nothing', () => {
    expect(squareBuilding([[0, 0], [10, 0]])).toBeNull();
    expect(squareBuilding([[0, 0], [5, 0], [10, 0]])).toBeNull();
  });
});

describe('fields and water', () => {
  it('simplifies a hand-drawn outline, keeping its ground', () => {
    const circle = Array.from({ length: 120 }, (_, i) => [50 * Math.cos((i / 120) * 2 * Math.PI), 50 * Math.sin((i / 120) * 2 * Math.PI)]);
    const out = simplifyArea(circle);
    expect(out.kind).toBe('polygon');
    expect(out.points.length).toBeLessThan(40);
    expect(Math.abs(ringArea(out.points)) / (Math.PI * 2500)).toBeGreaterThan(0.95);
    expect(out.raw).toHaveLength(120);
  });

  it('keeps the near corners of ground laid far out, where a share of the distance is metres', () => {
    // a field seen on the photo: its near side 4 m wide at 6 m, its far side 400 m wide at 800 m
    const field = [[-2, 6], [2, 6], [200, 800], [-200, 800]];
    expect(simplifyArea(field).points).toHaveLength(4);
    expect(rangeTolerance([0, 6])).toBe(0.5);
    expect(rangeTolerance([0, 800])).toBeCloseTo(8, 9);
  });

  it('refuses what encloses nothing', () => {
    expect(simplifyArea([[0, 0], [1, 1]])).toBeNull();
    expect(simplifyArea([[0, 0], [1, 1], [2, 2]])).toBeNull();
  });
});

describe('the smart shape for a kind', () => {
  const line = Array.from({ length: 30 }, (_, i) => [i * 4, 20 + wobble(i, 0.2)]);
  const outline = [[0, 0], [20, 0.4], [20, 10], [0.3, 10]];

  it("gives a road its width, a road's unless chosen", () => {
    expect(smartShape('road', { kind: 'line', points: line }).width).toBe(7);
    expect(smartShape('road', { kind: 'line', points: line }, { road: 'highway' }).width).toBe(20);
  });

  it('smooths a rail or a river, without a width', () => {
    const rail = smartShape('rail', { kind: 'line', points: line });
    expect(rail.kind).toBe('line');
    expect(rail.width).toBeUndefined();
    expect(smartShape('water', { kind: 'line', points: line }).points.length).toBeLessThan(line.length);
  });

  it('squares a building and simplifies a field', () => {
    const building = smartShape('buildings', { kind: 'polygon', points: outline });
    expect(building.form).toBe('rect');
    expectSquare(building.points);
    const field = smartShape('field', { kind: 'polygon', points: outline });
    expect(field.form).toBeUndefined();
    expect(field.points).toHaveLength(4);
  });

  it('thins a line of trees and keeps a point', () => {
    expect(smartShape('trees', { kind: 'line', points: line }).points.length).toBeLessThan(line.length);
    expect(smartShape('tower', { kind: 'point', points: [[3, 4]] })).toEqual({ kind: 'point', points: [[3, 4]], raw: [[3, 4]] });
  });

  it('keeps every raw stroke so the tidying can be taken back', () => {
    for (const kind of ['road', 'rail', 'trees']) expect(smartShape(kind, { kind: 'line', points: line }).raw).toEqual(line);
    expect(smartShape('buildings', { kind: 'polygon', points: outline }).raw).toEqual(outline);
  });

  it('gives nothing for nothing', () => {
    expect(smartShape('road', { kind: 'line', points: [] })).toBeNull();
    expect(smartShape('road', { kind: 'line', points: [[1, 1]] })).toBeNull();
    expect(smartShape('road', null)).toBeNull();
  });
});
