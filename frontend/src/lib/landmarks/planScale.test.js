import { describe, expect, it } from 'vitest';
import { densify, fitScale, fromOffset, kneeFor, metresPerPixel, radial, ringLabels, ringsFor, roundDistances, toOffset, unradial } from './planScale.js';

describe('the plan’s stretched scale', () => {
  it('lays the reach at the frame’s edge and gives each tenfold farther about the same room', () => {
    const scale = fitScale(1400, 128);
    expect(scale.knee).toBeCloseTo(kneeFor(1400));
    expect(radial(1400, scale)).toBeCloseTo(128);
    const step = (a, b) => radial(b, scale) - radial(a, scale);
    expect(step(100, 1000)).toBeCloseTo(step(1000, 10000), -1);
    // the road under the feet keeps room beside a far tower
    expect(radial(35, scale) - radial(5, scale)).toBeGreaterThan(20);
  });

  it('reads back true metres, bearings kept', () => {
    const scale = fitScale(800, 120);
    for (const point of [[0, 100], [-40, 30], [250, -600], [3, 2]]) {
      const back = fromOffset(toOffset(point, scale), scale);
      expect(back[0]).toBeCloseTo(point[0], 6);
      expect(back[1]).toBeCloseTo(point[1], 6);
    }
    expect(unradial(radial(321, scale), scale)).toBeCloseTo(321, 6);
    // a point ahead stands up the screen, one to the right to its right
    expect(toOffset([0, 50], scale).y).toBeLessThan(0);
    expect(toOffset([50, 0], scale).x).toBeGreaterThan(0);
    expect(metresPerPixel(1000, scale)).toBeGreaterThan(metresPerPixel(10, scale));
  });

  it('bends a straight stretch passing near the eye as the stretch bends it, and leaves a radial one straight', () => {
    const scale = fitScale(500, 120);
    expect(densify([[-200, 20], [200, 20]], scale).length).toBeGreaterThan(10);
    expect(densify([[0, 10], [0, 400]], scale)).toEqual([[0, 10], [0, 400]]);
    expect(densify([[0, 50], [50, 50], [50, 0]], scale, { closed: true }).at(-1)).not.toEqual([0, 50]);
  });

  it('draws rings at round distances from 10 m, and labels only those that fit apart inside the field', () => {
    expect(roundDistances(5, 400).map((ring) => ring.metres)).toEqual([10, 30, 100, 300]);
    const scale = fitScale(1400, 128);
    const rings = ringsFor(scale, { maxPx: 330 });
    expect(rings[0].metres).toBe(10);
    expect(rings.every((ring, i) => i === 0 || ring.px - rings[i - 1].px >= 9)).toBe(true);
    const labels = ringLabels(rings, { eye: { x: 300, y: 150 }, width: 600, height: 300 });
    expect(labels.length).toBeGreaterThan(1);
    for (const [i, label] of labels.entries()) {
      expect(label.x + 44).toBeLessThanOrEqual(600);
      if (i) expect(label.x - labels[i - 1].x).toBeGreaterThan(25);
    }
    // the eye pushed right: the labels go left, inside the field still
    const left = ringLabels(rings, { eye: { x: 520, y: 150 }, width: 600, height: 300 });
    expect(left.every((label) => label.anchor === 'end' && label.x - 44 >= 0)).toBe(true);
  });
});
