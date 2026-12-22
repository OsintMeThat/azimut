import { describe, expect, it } from 'vitest';
import { cleanSeen, SEEN_COLOUR, seenLegend, seenShapes, seenStroke } from './seen.js';
import { cleanFeatures, featureShapes } from './features.js';

const road = (origin, coordinates = [[44.78, 16.18], [44.79, 16.19]]) => ({
  type: 'Feature',
  geometry: { type: 'LineString', coordinates },
  properties: { origin, track: false, said: `seen by ${origin}` },
});

const ANSWER = {
  type: 'FeatureCollection',
  features: [road('Meta'), road('both'), { type: 'Feature', geometry: { type: 'Point', coordinates: [44.78, 16.18] } }, { type: 'Feature', geometry: null }],
  count: 31250,
  truncated: true,
  credits: ['Roads detected by Meta from Maxar imagery (MIT)', 'Road detections © Microsoft (ODbL)', 7],
};

describe('roads seen from space', () => {
  it('are read safely: lines only, how many in all, whether only the first came, and whom to credit', () => {
    const read = cleanSeen(ANSWER);
    expect(read.features).toHaveLength(2);
    expect(read).toMatchObject({ total: 31250, truncated: true, credits: ['Roads detected by Meta from Maxar imagery (MIT)', 'Road detections © Microsoft (ODbL)'] });
    expect(cleanSeen(null)).toEqual({ features: [], total: 0, inView: null, truncated: false, credits: [] });
    // read for the part of the area the map shows: cut only where more meet it than came
    const viewed = cleanSeen({ ...ANSWER, in_view: 2, truncated: false });
    expect(viewed).toMatchObject({ total: 31250, inView: 2, truncated: false });
    expect(seenLegend({ ...viewed, credits: [] })).toBe('Roads seen from space · 31,250 in the area · 2 in view');
    expect(seenLegend({ ...cleanSeen({ ...ANSWER, in_view: 0, features: [], truncated: false }), credits: [] })).toBe('Roads seen from space · 31,250 in the area · none in view');
  });

  it('are drawn dashed in a colour of their own, bolder where both detectors saw them, and claim no click', () => {
    const shapes = seenShapes(cleanSeen(ANSWER).features);
    expect(shapes.map((shape) => shape.style.strokeWidth)).toEqual([1.6, 2.4]);
    expect(shapes.every((shape) => shape.style.stroke === SEEN_COLOUR && shape.style.dash && shape.interactive === false)).toBe(true);
  });

  it('are named in the legend with their count, truncation and credits', () => {
    expect(seenLegend(cleanSeen(ANSWER))).toBe(
      'Roads seen from space · 31,250 in the area · first 2 shown · Roads detected by Meta from Maxar imagery (MIT); Road detections © Microsoft (ODbL)'
    );
    expect(seenLegend(cleanSeen({ features: [road('Microsoft')], count: 1, credits: [] }))).toBe('Roads seen from space · 1 in the area');
  });

  it('look the same in a road clue’s eye, the map’s own roads in the clue’s colour', () => {
    const shapes = featureShapes({ key: 'kind:road', colour: '#f4f1ea', data: cleanFeatures({ features: [{ ...road('Meta'), properties: { seen: true, origin: 'Meta' } }, road('x')] }) });
    expect(shapes[0].style).toEqual(seenStroke('Meta'));
    expect(shapes[1].style).toMatchObject({ stroke: '#f4f1ea', strokeWidth: 1.6 });
    expect(shapes[1].style.dash).toBeUndefined();
  });
});
