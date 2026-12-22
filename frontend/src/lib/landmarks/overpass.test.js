import { describe, expect, it, vi } from 'vitest';
import { buildQuery, clauseQL, countLine, createOverpassApi, errorText, kindFromElements, readSelector, runNotes, styledShapes, styleFor, tokens, TURBO } from './overpass.js';

describe('the routes', () => {
  it('check and count a filter, read a pasted query, check, run and stop a script', async () => {
    const http = { get: vi.fn(async () => ({})), post: vi.fn(async () => ({})) };
    const api = createOverpassApi(http);
    await api.checkFilter('[shop]');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/filters/check', { text: '[shop]' });
    await api.countFilter('p 1', '[shop]');
    expect(http.get).toHaveBeenLastCalledWith('/api/landmarks/tags/p%201?filter=%5Bshop%5D');
    await api.parseQuery('nwr[shop];');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/filters/parse', { text: 'nwr[shop];' });
    await api.check('nwr[shop];');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/overpass/check', { query: 'nwr[shop];' });
    await api.run('p1', 'nwr[shop];', 'r1');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/overpass', { prepared: 'p1', query: 'nwr[shop];', run: 'r1' });
    await api.cancel('r1');
    expect(http.post).toHaveBeenLastCalledWith('/api/landmarks/overpass/cancel', { run: 'r1' });
  });
});

describe('the guided editor', () => {
  it('writes each clause as Overpass does: a value, a pattern with ,i, a tag missing, a number compared', () => {
    expect(clauseQL({ key: 'amenity', op: '=', value: 'cafe' })).toBe('["amenity"="cafe"]');
    expect(clauseQL({ key: 'name', op: '~', value: '^bla', i: true })).toBe('["name"~"^bla",i]');
    expect(clauseQL({ key: 'building', op: 'exists' })).toBe('["building"]');
    expect(clauseQL({ key: 'name', op: 'missing' })).toBe('[!"name"]');
    expect(clauseQL({ key: 'building:levels', op: '>=', value: '3' })).toBe('(if: number(t["building:levels"]) >= 3)');
    expect(clauseQL({ key: 'height', op: '>', value: 'tall' })).toBe('');
    expect(clauseQL({ key: '' })).toBe('');
  });

  it('writes blocks into sets, one around another, and shows them joined or one less the rest', () => {
    const blocks = [
      { type: 'nwr', clauses: [{ key: 'amenity', op: '=', value: 'place_of_worship' }], around: null },
      { type: 'node', clauses: [{ key: 'man_made', op: '=', value: 'water_tower' }], around: { of: 0, metres: 300 } },
    ];
    expect(buildQuery({ blocks })).toBe(['[out:json][timeout:25];', 'nwr["amenity"="place_of_worship"]({{bbox}})->.a;', 'node["man_made"="water_tower"](around.a:300)->.b;', '.b out center;'].join('\n'));
    expect(buildQuery({ blocks, show: { sets: [0, 1], as: 'union' } }).split('\n').slice(-2)).toEqual(['(.a; .b;);', 'out center;']);
    expect(buildQuery({ blocks, show: { sets: [0, 1], as: 'difference' } }).split('\n').slice(-2)).toEqual(['(.a; - .b;);', 'out center;']);
    // three or more: the rest joined first, as Overpass takes a difference of two sets only
    const three = [...blocks, { type: 'way', clauses: [{ key: 'highway', op: 'exists' }], around: null }];
    expect(buildQuery({ blocks: three, show: { sets: [0, 1, 2], as: 'difference' } }).split('\n').slice(-2)).toEqual(['(.a; - (.b; .c;););', 'out center;']);
  });
});

describe('the free editor', () => {
  it('cuts a query into tokens for its colours, keeping every character', () => {
    const query = '[out:json];\nnwr["amenity"="cafe"]({{bbox}})->.a; // cafes\n.a out center;';
    const cut = tokens(query);
    expect(cut.map((one) => one.text).join('')).toBe(query);
    const kinds = (text) => cut.find((one) => one.text === text)?.kind;
    expect(kinds('[out:json]')).toBe('setting');
    expect(kinds('nwr')).toBe('keyword');
    expect(kinds('"amenity"')).toBe('string');
    expect(kinds('{{bbox}}')).toBe('shortcut');
    expect(kinds('.a')).toBe('set');
    expect(kinds('// cafes')).toBe('comment');
    expect(errorText({ line: 3, col: 12, message: 'a ; is missing' })).toBe('Line 3, column 12: a ; is missing');
  });
});

describe('the results, as Turbo draws them', () => {
  const point = { type: 'Feature', geometry: { type: 'Point', coordinates: [44.1, 15.3] }, properties: { type: 'node', id: 7, tags: { amenity: 'cafe', name: 'Bla' } } };
  const way = { type: 'Feature', geometry: { type: 'LineString', coordinates: [[44, 15], [44.1, 15.1]] }, properties: { type: 'way', id: 9, tags: { highway: 'track' } } };
  const area = { type: 'Feature', geometry: { type: 'Polygon', coordinates: [[[44, 15], [44.1, 15], [44.1, 15.1], [44, 15]]] }, properties: { type: 'way', id: 10, tags: { building: 'yes' } } };

  it('reads a MapCSS selector and the look it gives, later rules over earlier', () => {
    expect(readSelector('node[amenity=cafe]')).toEqual({ type: 'node', tests: [{ key: 'amenity', op: '=', value: 'cafe' }] });
    expect(readSelector('way[!name]')).toEqual({ type: 'way', tests: [{ key: 'name', op: 'missing', value: '' }] });
    const rules = [{ selector: 'node', color: '#ff0000' }, { selector: 'node[amenity=cafe]', color: '#00ff00', width: 3 }, { selector: 'area', fill_color: '#0000ff' }];
    expect(styleFor(point, rules)).toEqual({ color: '#00ff00', width: 3 });
    expect(styleFor(area, rules)).toEqual({ fill_color: '#0000ff' });
    expect(styleFor(way, rules)).toEqual({});
  });

  it('draws points, lines and areas in their style or Turbo’s own, said on hover', () => {
    const shapes = styledShapes({ features: [point, way, area] }, [{ selector: 'node', color: '#ff0000' }]);
    expect(shapes.map((one) => one.kind)).toEqual(['dot', 'geojson', 'geojson']);
    expect(shapes[0].style.stroke).toBe('#ff0000');
    expect(shapes[0].style.fill).toBe(TURBO.fill);
    // Turbo's own look under the query's: a line #03f, 5 wide at 0.6; an area edged #03f and filled #fc0 at 0.3
    expect(shapes[1].style).toEqual({ stroke: TURBO.stroke, strokeWidth: 5, strokeOpacity: 0.6 });
    expect(shapes[2].style).toEqual({ stroke: TURBO.stroke, strokeWidth: 2, strokeOpacity: 0.7, fill: TURBO.fill, fillOpacity: 0.3 });
    expect(TURBO).toEqual({ stroke: '#03f', fill: '#fc0', relation: '#d0f' });
    // what a relation holds is violet
    const relation = { type: 'Feature', geometry: { type: 'LineString', coordinates: [[44, 15], [44.2, 15.2]] }, properties: { type: 'relation', id: 3 } };
    expect(styledShapes({ features: [relation] })[0].style.stroke).toBe(TURBO.relation);
    expect(shapes[0].tip).toBe('node 7 · amenity=cafe · name=Bla');
  });

  it('says the constructs read approximately by line, then the run’s own notes, never that a thing is not read', () => {
    const ran = { unsupported: [{ line: 4, col: 3, construct: 'around', why: 'read from the footprints' }], says: 'The map tiles keep names on points of interest only.' };
    expect(runNotes(ran)).toEqual(['Line 4: around, read from the footprints', 'The map tiles keep names on points of interest only.']);
    expect(runNotes({ says: ['One.', 'Two.'] })).toEqual(['One.', 'Two.']);
    expect(runNotes({ says: '', unsupported: [] })).toEqual([]);
    expect(runNotes(ran).join(' ')).not.toContain('not read');
  });

  it('says what each statement gave, and the kind a script’s results read as', () => {
    expect(countLine({ line: 2, nodes: 14, ways: 3, total: 17 })).toBe('Line 2 · 14 points, 3 ways');
    expect(countLine({ line: 4, total: 0 })).toBe('Line 4 · none');
    expect(kindFromElements({ features: [point] })).toBe('tower');
    expect(kindFromElements({ features: [point, way] })).toBe('road');
    expect(kindFromElements({ features: [area] })).toBe('buildings');
  });
});
