import { describe, expect, it } from 'vitest';
import { BEND_KEEP, BEND_MIN, CORNER, findJunctions, lineShape, lineTolerance, offsetLine, roadBand, tidyLine } from './line.js';
import { nearestOnPath, nearestOnSegment, pathLength, ringArea } from './plane.js';

const RAD = Math.PI / 180;

/** A shiver that is the same on every run: a few sines, `size` at most. */
const shiver = (i, size) => size * (0.6 * Math.sin(i * 1.7) + 0.4 * Math.sin(i * 4.3 + 1));

/** A line through `corners` drawn as a hand does: a point every `step`, each but the ends nudged by the shiver. */
function drawn(corners, step = 1, size = 0.3) {
  const out = [];
  for (let i = 1; i < corners.length; i += 1) {
    const [a, b] = [corners[i - 1], corners[i]];
    const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / step));
    for (let k = 0; k < n; k += 1) out.push([a[0] + ((b[0] - a[0]) * k) / n, a[1] + ((b[1] - a[1]) * k) / n]);
  }
  out.push(corners.at(-1));
  return out.map((p, i) => (i === 0 || i === out.length - 1 ? p : [p[0] + shiver(i, size), p[1] + shiver(i + 40, size)]));
}

/** The point `metres` on from `from` along `bearing` degrees clockwise from ahead. */
const onFrom = (from, bearing, metres) => [from[0] + metres * Math.sin(bearing * RAD), from[1] + metres * Math.cos(bearing * RAD)];

/** Whether two sides of a line that do not touch cross each other. */
function crossesItself(points) {
  const cross = (a, b, c, d) => {
    const side = (p, q, r) => Math.sign((q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0]));
    return side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
  };
  for (let i = 0; i < points.length - 1; i += 1) {
    for (let j = i + 2; j < points.length - 1; j += 1) if (cross(points[i], points[i + 1], points[j], points[j + 1])) return true;
  }
  return false;
}

describe('the tolerance a line is tidied with', () => {
  it("is a share of the line's length wherever it is drawn, a quarter metre at least", () => {
    expect(lineTolerance([[0, 100], [0, 300]])).toBeCloseTo(2, 9);
    expect(lineTolerance([[0, 1500], [0, 1540]])).toBeCloseTo(0.4, 9);
    expect(lineTolerance([[0, 10], [0, 12]])).toBe(0.25);
  });
});

describe('tidying a line', () => {
  it('straightens a wobbly straight road, its ends where they were drawn', () => {
    const hand = drawn([[0, 100], [0, 300]], 1, 0.4);
    const out = tidyLine(hand);
    expect(out.kind).toBe('line');
    expect(out.points).toEqual([[0, 100], [0, 300]]);
    expect(out.raw).toEqual(hand);
    expect(lineShape(out.points).bends).toEqual([]);
  });

  it('keeps a 20° bend near the eye', () => {
    const hand = drawn([[0, 50], [0, 150], onFrom([0, 150], 20, 100)], 1, 0.3);
    const [bend, ...more] = lineShape(tidyLine(hand).points).bends;
    expect(more).toEqual([]);
    expect(Math.abs(bend.angle - 20)).toBeLessThan(1.5);
    expect(bend.turn).toBe('right');
    expect(bend.at).toBeCloseTo(100, -1);
  });

  it('keeps a 20° bend of a short road far out, which a share of the distance alone would flatten', () => {
    const hand = drawn([[0, 1500], [0, 1520], onFrom([0, 1520], -20, 20)], 0.5, 0.1);
    const [bend] = lineShape(tidyLine(hand).points).bends;
    expect(Math.abs(bend.angle + 20)).toBeLessThan(1.5);
    expect(bend.turn).toBe('left');
  });

  it('keeps a gentle bend of a few degrees', () => {
    const hand = drawn([[0, 100], [0, 200], onFrom([0, 200], 6, 100)], 1, 0.2);
    const bends = lineShape(tidyLine(hand).points).bends;
    expect(bends).toHaveLength(1);
    expect(bends[0].angle).toBeGreaterThan(BEND_MIN);
    expect(bends[0].angle).toBeLessThan(7.5);
  });

  it('keeps a hairpin a hairpin', () => {
    const turn = Array.from({ length: 35 }, (_, k) => {
      const a = Math.PI - ((k + 1) * Math.PI) / 36;
      return [4 + 4 * Math.cos(a), 100 + 4 * Math.sin(a)];
    });
    const hand = drawn([[0, 50], [0, 100], ...turn, [8, 100], [8, 50]], 1, 0.15);
    const out = tidyLine(hand);
    const shape = lineShape(out.points);
    expect(Math.max(...out.points.map((p) => p[1]))).toBeCloseTo(104, 0);
    expect(shape.straightness).toBeLessThan(0.1);
    expect(shape.bends).toHaveLength(1);
    expect(shape.bends[0].angle).toBeCloseTo(180, -1);
    expect(shape.bends[0].radius).toBeGreaterThan(3.5);
    expect(shape.bends[0].radius).toBeLessThan(5.5);
  });

  it("keeps a junction's corner sharp, where it was drawn", () => {
    const out = tidyLine(drawn([[0, 0], [0, 60], [60, 60]], 0.5, 0.15));
    expect(Math.min(...out.points.map(([x, y]) => Math.hypot(x, y - 60)))).toBeLessThan(0.5);
    const [bend] = lineShape(out.points).bends;
    expect(bend.angle).toBeCloseTo(90, 0);
    expect(bend.span).toBeLessThan(1);
    expect(CORNER).toBeLessThan(90);
  });

  it('keeps a curve a curve', () => {
    const arc = Array.from({ length: 91 }, (_, k) => [50 - 50 * Math.cos(k * RAD), 100 + 50 * Math.sin(k * RAD)]);
    const out = tidyLine(drawn(arc, 1, 0.2));
    expect(out.points.length).toBeGreaterThan(8);
    for (const [x, y] of out.points) expect(Math.abs(Math.hypot(x - 50, y - 100) - 50)).toBeLessThan(0.5);
    const [bend] = lineShape(out.points).bends;
    expect(bend.angle).toBeGreaterThan(80);
    expect(bend.radius).toBeGreaterThan(44);
    expect(bend.radius).toBeLessThan(56);
  });

  it('keeps an S an S', () => {
    const out = tidyLine(drawn([[0, 0], [0, 50], [20, 70], [20, 120]], 1, 0.2));
    expect(lineShape(out.points).bends.map((bend) => bend.turn)).toEqual(['right', 'left']);
  });

  it('takes the shiver away', () => {
    const truth = [[0, 100], [0, 300]];
    const hand = drawn(truth, 1, 0.6);
    // how far the line runs off the truth, read every metre along it
    const off = (points) => {
      const along = [];
      for (let i = 1; i < points.length; i += 1) {
        const n = Math.max(1, Math.ceil(Math.hypot(points[i][0] - points[i - 1][0], points[i][1] - points[i - 1][1])));
        for (let k = 0; k < n; k += 1) along.push(nearestOnPath([points[i - 1][0] + ((points[i][0] - points[i - 1][0]) * k) / n, points[i - 1][1] + ((points[i][1] - points[i - 1][1]) * k) / n], truth).distance);
      }
      return Math.sqrt(along.reduce((sum, d) => sum + d * d, 0) / along.length);
    };
    expect(off(tidyLine(hand).points)).toBeLessThan(off(hand) / 3);
    expect(BEND_KEEP).toBeGreaterThan(0);
  });

  it('works in any units with the shiver the caller gives', () => {
    // a stroke in pixels: a 1.5 px shiver along a 300 px line with a 30° bend
    const hand = drawn([[100, 250], [100, 400], onFrom([100, 400], 30, 150)], 1, 1.2);
    const out = tidyLine(hand, { tolerance: 2 });
    expect(out.points.length).toBeLessThan(12);
    expect(lineShape(out.points).bends[0].angle).toBeCloseTo(30, -1);
  });

  it('holds the most points asked', () => {
    const river = Array.from({ length: 2000 }, (_, i) => [i * 0.5, 200 + 20 * Math.sin(i / 25)]);
    expect(tidyLine(river, { most: 50 }).points.length).toBeLessThanOrEqual(50);
    expect(tidyLine(river).points.length).toBeLessThanOrEqual(200);
    // a zigzag of sixty sharp corners asked for twenty points
    const zigzag = Array.from({ length: 61 }, (_, i) => [i * 10, 100 + (i % 2) * 10]);
    const out = tidyLine(zigzag, { tolerance: 0.5, most: 20 });
    expect(out.points.length).toBeLessThanOrEqual(20);
    expect(tidyLine(zigzag, { tolerance: 0.5 }).points.length).toBeGreaterThan(55);
  });

  it('needs a line', () => {
    expect(tidyLine([[1, 1]])).toBeNull();
    expect(tidyLine([[1, 1], [1, 1]])).toBeNull();
    expect(tidyLine(null)).toBeNull();
    expect(tidyLine([[0, 0], [0, 5]]).points).toEqual([[0, 0], [0, 5]]);
  });
});

describe("what a line's shape says", () => {
  it('reads a right turn', () => {
    expect(lineShape([[0, 0], [0, 100], [50, 100]])).toEqual({
      length: 150,
      chord: Math.hypot(50, 100),
      straightness: Math.hypot(50, 100) / 150,
      ends: [[0, 0], [50, 100]],
      bends: [{ at: 100, point: [0, 100], angle: 90, turn: 'right', from: 100, to: 100, span: 0, radius: 0 }],
      parts: [
        { from: 0, to: 100, length: 100, bearing: 0 },
        { from: 100, to: 150, length: 50, bearing: 90 },
      ],
    });
  });

  it('reads a left turn and a straight line', () => {
    expect(lineShape([[0, 0], [0, 100], [-50, 100]]).bends[0]).toMatchObject({ angle: -90, turn: 'left' });
    const straight = lineShape([[0, 0], [10, 10]]);
    expect(straight.bends).toEqual([]);
    expect(straight.straightness).toBeCloseTo(1, 12);
    expect(straight.parts).toEqual([{ from: 0, to: Math.hypot(10, 10), length: Math.hypot(10, 10), bearing: 45 }]);
  });

  it('reads a curve as one bend, with its radius', () => {
    // a quarter circle of 50 m, a point every degree: a polyline turns 89° between its first and last side
    const arc = Array.from({ length: 91 }, (_, k) => [50 - 50 * Math.cos(k * RAD), 100 + 50 * Math.sin(k * RAD)]);
    const [bend, ...more] = lineShape(arc).bends;
    expect(more).toEqual([]);
    expect(bend.angle).toBeCloseTo(89, 6);
    expect(bend.turn).toBe('right');
    expect(bend.at).toBeCloseTo(pathLength(arc) / 2, 6);
    expect(bend.radius).toBeGreaterThan(49);
    expect(bend.radius).toBeLessThan(51);
  });

  it('reads an S as two bends, each its own way', () => {
    const { bends, parts } = lineShape([[0, 0], [0, 50], [20, 70], [20, 120]]);
    expect(bends.map((bend) => [bend.turn, bend.angle])).toEqual([['right', 45], ['left', -45]]);
    expect(parts.map((part) => part.bearing)).toEqual([0, 45, 0]);
  });

  it('reads two turns of one way close together as one bend, and far apart as two', () => {
    const tight = lineShape([[0, 0], [0, 100], [6, 100], [6, 0]]).bends;
    expect(tight).toHaveLength(1);
    expect(tight[0]).toMatchObject({ angle: 180, span: 6, from: 100, to: 106 });
    expect(lineShape([[0, 0], [0, 100], [100, 100], [100, 0]]).bends.map((bend) => bend.angle)).toEqual([90, 90]);
  });

  it('names no bend under a few degrees', () => {
    expect(lineShape([[0, 0], [0, 100], [3, 200]]).bends).toEqual([]);
  });

  it('needs a line', () => {
    expect(lineShape([[0, 0]])).toBeNull();
    expect(lineShape([[0, 0], [0, 0]])).toBeNull();
  });
});

describe('where lines meet', () => {
  const main = [[-50, 100], [50, 100]];

  it('finds a T whose stem stops short, and draws the stem on to it', () => {
    const { junctions, lines } = findJunctions([main, [[0, 0], [0, 98]]]);
    expect(junctions).toEqual([{ kind: 'T', at: [0, 100], lines: [0, 1], arms: [-90, 90, 180], angle: 90 }]);
    expect(lines[1]).toEqual([[0, 0], [0, 100]]);
    expect(lines[0]).toEqual([[-50, 100], [0, 100], [50, 100]]);
  });

  it('finds a T whose stem runs past, and trims it', () => {
    const { junctions, lines } = findJunctions([main, [[0, 0], [0, 103]]]);
    expect(junctions[0].kind).toBe('T');
    expect(lines[1]).toEqual([[0, 0], [0, 100]]);
  });

  it('finds a crossroads, a Y and two ends joined', () => {
    expect(findJunctions([main, [[0, 50], [0, 150]]]).junctions[0]).toMatchObject({ kind: 'cross', arms: [-90, 0, 90, 180], angle: 90 });
    const fork = findJunctions([[[0, 0], [0, 200]], [[0, 100], [40, 170]]]).junctions[0];
    expect(fork.kind).toBe('Y');
    expect(fork.angle).toBeCloseTo(Math.atan2(40, 70) / RAD, 9);
    const elbow = findJunctions([[[0, 0], [0, 100]], [[0, 100], [60, 100]]]).junctions[0];
    expect(elbow).toMatchObject({ kind: 'end', arms: [90, 180], angle: 90 });
    const onward = findJunctions([[[0, 0], [0, 100]], [[0, 101], [0, 200]]]);
    expect(onward.junctions[0].kind).toBe('end');
    expect(onward.junctions[0].angle).toBeCloseTo(180, 0);
  });

  it('meets three lines at one point as one junction', () => {
    const { junctions } = findJunctions([main, [[0, 0], [0, 100]], [[0, 200], [0, 101]]]);
    expect(junctions).toHaveLength(1);
    expect(junctions[0]).toMatchObject({ kind: 'cross', lines: [0, 1, 2] });
    expect(junctions[0].arms).toHaveLength(4);
  });

  it('reaches farther far from the eye, and the caller may say how far', () => {
    const far = [[-200, 1000], [200, 1000]];
    expect(findJunctions([far, [[0, 600], [0, 980]]]).junctions[0].kind).toBe('T');
    expect(findJunctions([main, [[0, 0], [0, 80]]]).junctions).toEqual([]);
    expect(findJunctions([main, [[0, 0], [0, 80]]], { reach: 25 }).junctions[0].kind).toBe('T');
  });

  it('leaves lines apart, or alongside each other, apart', () => {
    expect(findJunctions([main, [[0, 0], [0, 50]]]).junctions).toEqual([]);
    expect(findJunctions([[[0, 0], [0, 200]], [[7, 0], [7, 200]]]).junctions).toEqual([]);
    expect(findJunctions([[[0, 0], [0, 200]], [[4, 100], [4, 300]]]).junctions).toEqual([]);
  });

  it('takes shapes, leaves what is not a line out, and gives back lines it did not touch as they were', () => {
    const { junctions, lines } = findJunctions([{ points: main }, { points: [[0, 0], [0, 98]] }, { points: [[5, 5]] }, [[300, 0], [300, 50]]]);
    expect(junctions).toHaveLength(1);
    expect(lines[2]).toEqual([[5, 5]]);
    expect(lines[3]).toEqual([[300, 0], [300, 50]]);
    expect(findJunctions([]).junctions).toEqual([]);
    expect(findJunctions(null)).toEqual({ junctions: [], lines: [] });
  });
});

describe('a line moved sideways', () => {
  it('moves a straight line square to itself, right when positive', () => {
    expect(offsetLine([[0, 0], [0, 10]], 2)).toEqual([[2, 0], [2, 10]]);
    expect(offsetLine([[0, 0], [0, 10]], -2)).toEqual([[-2, 0], [-2, 10]]);
    expect(offsetLine([[0, 0], [0, 10]], 0)).toEqual([[0, 0], [0, 10]]);
  });

  it('meets its sides inside a turn and mitres them outside', () => {
    expect(offsetLine([[0, 0], [0, 10], [10, 10]], 2)).toEqual([[2, 0], [2, 8], [10, 8]]);
    expect(offsetLine([[0, 0], [0, 10], [10, 10]], -2)).toEqual([[-2, 0], [-2, 12], [10, 12]]);
  });

  it('rounds the outside of a sharp turn', () => {
    const out = offsetLine([[0, 0], [0, 10], [3, 0]], -2);
    expect(out.length).toBeGreaterThan(4);
    for (const p of out.slice(1, -1)) expect(Math.hypot(p[0], p[1] - 10)).toBeCloseTo(2, 6);
  });

  it('takes out the loop a tight curve makes inside', () => {
    const arc = Array.from({ length: 37 }, (_, k) => [3 - 3 * Math.cos(k * 5 * RAD), 3 * Math.sin(k * 5 * RAD)]);
    const inner = offsetLine(arc, 5);
    expect(crossesItself(inner)).toBe(false);
  });

  it('needs a line and an offset', () => {
    expect(offsetLine([[0, 0]], 2)).toBeNull();
    expect(offsetLine([[0, 0], [0, 1]], NaN)).toBeNull();
  });
});

describe("a road's surface", () => {
  it('widens a straight road half each side', () => {
    expect(roadBand([[0, 0], [0, 10]], 4)).toEqual({ kind: 'polygon', points: [[-2, 0], [-2, 10], [2, 10], [2, 0]] });
  });

  it('follows a curve all along, with no gap and no overlap', () => {
    const arc = Array.from({ length: 91 }, (_, k) => [50 - 50 * Math.cos(k * RAD), 100 + 50 * Math.sin(k * RAD)]);
    const band = roadBand(arc, 7);
    // a mitred corner stands a hair past the half width, by 1 / cos(half its turn)
    for (const p of band.points) expect(Math.abs(nearestOnPath(p, arc).distance - 3.5)).toBeLessThan(0.01);
    expect(Math.abs(ringArea(band.points))).toBeCloseTo(7 * pathLength(arc), -1);
    expect(crossesItself([...band.points, band.points[0]])).toBe(false);
  });

  it('follows a hairpin round, inside and out', () => {
    const turn = Array.from({ length: 37 }, (_, k) => [5 - 5 * Math.cos(k * 5 * RAD), 50 + 5 * Math.sin(k * 5 * RAD)]);
    const centre = [[0, 0], ...turn, [10, 0]];
    const band = roadBand(centre, 7);
    expect(crossesItself([...band.points, band.points[0]])).toBe(false);
    for (const p of band.points) expect(Math.abs(nearestOnPath(p, centre).distance - 3.5)).toBeLessThan(0.02);
    expect(Math.abs(ringArea(band.points))).toBeCloseTo(7 * pathLength(centre), -1);
    expect(nearestOnSegment([0, 0], [0, 0], [0, 1]).distance).toBe(0);
  });

  it('needs a width', () => {
    expect(roadBand([[0, 0], [0, 10]], 0)).toBeNull();
    expect(roadBand([[0, 0]], 4)).toBeNull();
  });
});
