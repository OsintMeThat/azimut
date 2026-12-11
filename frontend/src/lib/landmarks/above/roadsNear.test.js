import { describe, expect, it } from 'vitest';
import { grownFootprint, insideFootprint, roadsUnder } from './roadsNear.js';
import { SEEN_COLOUR } from '../seen.js';

/** A frame's footprint about (45.005, 5.995), as a spot's `frame` says it. */
const FRAME = [
  [45.008, 5.99],
  [45.008, 6.0],
  [45.002, 6.0],
  [45.002, 5.99],
];
const road = (coordinates, properties = {}) => ({ type: 'Feature', geometry: { type: 'LineString', coordinates }, properties });

describe('the map’s roads under a frame laid at a spot', () => {
  it('grows the footprint about its middle', () => {
    const grown = grownFootprint(FRAME, 0.5);
    expect(grown[0].lat).toBeCloseTo(45.0095, 6);
    expect(grown[0].lon).toBeCloseTo(5.9875, 6);
    expect(grownFootprint([[45, 6]])).toEqual([]);
    expect(insideFootprint({ lat: 45.005, lon: 5.995 }, grown)).toBe(true);
    expect(insideFootprint({ lat: 45.02, lon: 5.995 }, grown)).toBe(false);
  });

  it('keeps the stretches under it, reaching just past its edge, the map’s solid and those seen from space dashed', () => {
    const roads = [
      // across the frame and far past it on both sides
      road([[5.95, 45.005], [5.97, 45.005], [5.995, 45.005], [6.02, 45.005], [6.05, 45.005]]),
      // far away
      road([[6.2, 45.2], [6.21, 45.21]]),
      // seen from space, under it
      road([[5.995, 45.003], [5.995, 45.007]], { seen: true, origin: 'meta' }),
    ];
    const shapes = roadsUnder(FRAME, roads);
    expect(shapes.map((one) => one.id)).toEqual(['near-road-0-0-0', 'near-road-2-0-0']);
    // the far ends cut off: one point past the edge on each side
    expect(shapes[0].points.map((p) => p.lon)).toEqual([5.97, 5.995, 6.02]);
    expect(shapes[0].style).toMatchObject({ stroke: '#f4f1ea' });
    expect(shapes[0].style).not.toHaveProperty('dash');
    expect(shapes[1].style).toMatchObject({ stroke: SEEN_COLOUR, dash: [4, 3] });
    expect(shapes.every((one) => one.interactive === false)).toBe(true);
    expect(roadsUnder(null, roads)).toEqual([]);
  });

  it('keeps a country road whose long side passes through the frame with no corner inside it', () => {
    // corners 3 km apart either side of a frame a few hundred metres wide
    const shapes = roadsUnder(FRAME, [road([[5.96, 45.004], [6.03, 45.006]]), road([[5.96, 45.03], [6.03, 45.031]])]);
    expect(shapes.map((one) => one.id)).toEqual(['near-road-0-0-0']);
    expect(shapes[0].points.map((p) => p.lon)).toEqual([5.96, 6.03]);
  });
});
