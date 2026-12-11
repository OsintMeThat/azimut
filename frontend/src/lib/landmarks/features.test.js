import { describe, expect, it } from 'vitest';
import { cleanFeatures, cutNote, featureKey, featureShapes, featuresName, lackingText, legendText } from './features.js';

const ANSWER = {
  type: 'FeatureCollection',
  features: [
    { type: 'Feature', geometry: { type: 'LineString', coordinates: [[44.78, 16.18], [44.79, 16.19]] }, properties: { source: 'OpenStreetMap tiles' } },
    { type: 'Feature', geometry: { type: 'Point', coordinates: [44.785, 16.185] }, properties: { source: 'Overture' } },
    { type: 'Feature', geometry: { type: 'Polygon', coordinates: [[[44.78, 16.18], [44.781, 16.18], [44.781, 16.181], [44.78, 16.18]]] }, properties: { source: 'OpenStreetMap tiles' } },
    { type: 'Feature', geometry: null },
  ],
  count: 1240,
  truncated: true,
  note: '',
};

describe('what the map data holds of a kind', () => {
  it('is asked for by a clue’s tag, else its kind', () => {
    expect(featureKey({ kind: 'tower' })).toBe('kind:tower');
    expect(featureKey({ kind: 'tower', tag: 'man_made=water_tower' })).toBe('tag:man_made=water_tower');
    expect(featureKey({ kind: 'tower', filter: '[man_made=mast]' })).toBe('filter:[man_made=mast]');
    expect(featureKey({ kind: 'tower', query: 'nwr[man_made=mast]({{bbox}});out;' })).toBe('query:nwr[man_made=mast]({{bbox}});out;');
    expect(featuresName({ query: 'nwr[man_made=mast]({{bbox}});out;' })).toBe('From the script nwr[man_made=mast]({{bbox…');
  });

  it('is read safely: how many in all, whether only the first came, from where', () => {
    const read = cleanFeatures(ANSWER);
    expect(read.features).toHaveLength(3);
    expect(read).toMatchObject({ total: 1240, truncated: true, source: 'OpenStreetMap tiles, Overture' });
    expect(cleanFeatures({ features: [] })).toMatchObject({ total: 0, truncated: false });
  });

  it('is named in the legend with its count, truncation and source, or why there is nothing', () => {
    const layer = { kind: 'road', data: { status: 'done', ...cleanFeatures(ANSWER) } };
    expect(legendText(layer)).toBe('Roads · 1,240 in the area · first 3 shown · OpenStreetMap tiles, Overture');
    expect(legendText({ kind: 'tower', data: { status: 'reading' } })).toBe('Towers and masts · reading…');
    expect(legendText({ kind: 'tower', data: { status: 'waiting' } })).toBe('Towers and masts · load the map data to show them');
    // a kind the loaded data lacks says the load that brings it, its weight once weighed
    expect(legendText({ kind: 'buildings', data: { status: 'lacking', megabytes: 132.4 } })).toBe('Buildings · not loaded yet: 132 MB to load under Map data');
    expect(legendText({ kind: 'buildings', data: { status: 'lacking', megabytes: null } })).toBe('Buildings · not loaded yet: load it under Map data');
    expect(lackingText({ megabytes: 0.4 })).toBe('not loaded yet: under 1 MB to load under Map data');
    expect(legendText({ kind: 'water', data: { status: 'done', features: [], total: 0, note: 'Nothing of it in the map data here.' } })).toBe('Water · Nothing of it in the map data here.');
    expect(featuresName({ tag: 'man_made=water_tower' })).toBe('Water towers');
    // a script cut at its limit says so in its own words, in the legend and beside its clue's eye
    const cut = { kind: 'tower', query: 'nwr[man_made=mast];out;', data: { status: 'done', ...cleanFeatures({ ...ANSWER, note: 'Cut at 5,000 elements.' }) } };
    expect(legendText(cut)).toContain('Cut at 5,000 elements.');
    expect(cutNote(cut)).toBe('Cut at 5,000 elements.');
    expect(cutNote({ data: { status: 'done', ...cleanFeatures({ ...ANSWER, truncated: false, count: 3, note: 'x' }) } })).toBe('');
  });

  it('is drawn thin in the clue’s colour: lines, small dots, areas lightly filled', () => {
    const shapes = featureShapes({ key: 'kind:road', colour: '#f4f1ea', data: cleanFeatures(ANSWER) });
    expect(shapes.map((shape) => shape.kind)).toEqual(['geojson', 'dot', 'geojson']);
    expect(shapes.every((shape) => shape.interactive === false)).toBe(true);
    expect(shapes[0].style).toMatchObject({ stroke: '#f4f1ea', strokeWidth: 1.6 });
    expect(shapes[1]).toMatchObject({ at: { lat: 16.185, lon: 44.785 }, style: { fill: '#f4f1ea', radius: 3.5 } });
    expect(shapes[2].style).toMatchObject({ fill: '#f4f1ea', fillOpacity: 0.12 });
  });
});
