import { describe, expect, it } from 'vitest';
import { LOOKS, OUTSIDE } from './heat.js';
import { KIND_COLOURS, STATE_COLOURS, azimuthTo, metresTo } from './laid.js';
import {
  BEST,
  FIT_TIERS,
  aboveAgainst,
  aboveCellLine,
  aboveClearBest,
  aboveHeatAt,
  aboveHeatPixels,
  aboveTitle,
  heightWords,
  untracedLine,
  junctionLines,
  junctionShapes,
  unmatchedLines,
  decodeAboveHeat,
  droppedLine,
  elementLines,
  elementName,
  elementWhy,
  emptyWhy,
  fitLines,
  fitTier,
  frameShapes,
  hatchLines,
  heldWords,
  isAbove,
  layoutShapes,
  pixelWords,
  scaleLine,
  unloadedKindsLine,
} from './aboveResults.js';

const b64 = (bytes) => btoa(String.fromCharCode(...bytes));
const rgb = (hex) => [1, 3, 5].map((i) => Number.parseInt(hex.slice(i, i + 2), 16));
const close = (a, b, tolerance = 1e-6) => expect(Math.abs(a - b)).toBeLessThan(tolerance);

/** A heat from above: scores, turns halved and scale indices, row 0 north. */
function heatOf(score, turn = null, scale = null, bounds = [45, 6, 45.01, 6.02]) {
  return {
    bounds,
    width: score[0].length,
    height: score.length,
    score: b64(score.flat()),
    ...(turn ? { turn: b64(turn.flat()) } : {}),
    ...(scale ? { scale: b64(scale.flat()) } : {}),
  };
}

/**
 * A spot straight down, turned 0, one metre a pixel on a 1000 × 750 frame, the frame's centre on the
 * spot: (u, v) lies (u - 0.5) × 1000 m east and (0.5 - v) × 750 m north of it.
 */
const NADIR = [
  [1000, 0, -500],
  [0, -750, 375],
  [0, 0, 1],
];
const ELEMENTS = [
  { id: 'e1', kind: 'road', shape: { kind: 'line', points: [[0.1, 0.5], [0.9, 0.5]] } },
  { id: 'e2', kind: 'buildings', shape: { kind: 'polygon', points: [[0.6, 0.2], [0.7, 0.2], [0.7, 0.3], [0.6, 0.3]] } },
  { id: 'e3', kind: 'buildings', shape: { kind: 'polygon', points: [[0.2, 0.6], [0.3, 0.6], [0.3, 0.7], [0.2, 0.7]] } },
  { id: 'e4', kind: 'field', shape: { kind: 'polygon', points: [[0.1, 0.8], [0.4, 0.8], [0.4, 0.95], [0.1, 0.95]] } },
];
const SPOT = {
  lat: 45,
  lon: 6,
  turn: 212.4,
  metres_per_px: 1.4,
  height_m: 183.2,
  found: 2,
  against: 1,
  unknown: 0,
  of: 3,
  elements: [
    { id: 'e1', kind: 'road', state: 'found', off_m: 2.6, fit: 0.9, origin: 'OpenStreetMap' },
    { id: 'e2', kind: 'buildings', state: 'against', covered: 0.12, fit: 0.12, origin: '' },
    { id: 'e3', kind: 'buildings', state: 'found', covered: 0.86, fit: 0.86, origin: 'Overture' },
  ],
  frame: [
    [45.0034, 5.9936],
    [45.0034, 6.0064],
    [44.9966, 6.0064],
    [44.9966, 5.9936],
  ],
  frame_centre: [45, 6],
  camera_at: [44.993, 6],
  ground: NADIR,
};

describe('telling a search from above', () => {
  it('reads it off the view', () => {
    expect(isAbove({ view: 'nadir' })).toBe(true);
    expect(isAbove({ view: 'oblique' })).toBe(true);
    expect(isAbove({ of: 3, levels: [] })).toBe(false);
    expect(isAbove(null)).toBe(false);
  });
});

describe('the heat of fit', () => {
  it('reads a score in tiers against the best place here, nothing under the last', () => {
    expect([BEST, 229, 228, 191, 190, 152, 151, 0, OUTSIDE].map(fitTier)).toEqual([0, 0, 1, 1, 2, 2, -1, -1, -1]);
    expect(FIT_TIERS.map((tier) => tier.look)).toEqual([LOOKS[0], LOOKS[1], LOOKS[2]]);
  });

  it('decodes the score, the turn and the scale, and refuses what does not hold', () => {
    const decoded = decodeAboveHeat(heatOf([[254, 200, OUTSIDE]], [[106, 0, OUTSIDE]], [[2, 0, OUTSIDE]]));
    expect([...decoded.score]).toEqual([254, 200, OUTSIDE]);
    expect([...decoded.turn]).toEqual([106, 0, OUTSIDE]);
    expect(decoded.bounds).toEqual({ south: 45, west: 6, north: 45.01, east: 6.02 });
    // no turn or scale sent: every cell has none
    expect([...decodeAboveHeat(heatOf([[10, 20]])).turn]).toEqual([OUTSIDE, OUTSIDE]);
    expect(decodeAboveHeat({ ...heatOf([[1, 2]]), width: 3 })).toBeNull();
    expect(decodeAboveHeat(null)).toBeNull();
  });

  it('paints each place in its tier, the rest and the outside clear', () => {
    const decoded = decodeAboveHeat(heatOf([[254, 200, 160, 100, OUTSIDE]]));
    const { data } = aboveHeatPixels(decoded, { mercator: false });
    const pixel = (i) => [...data.slice(i * 4, i * 4 + 4)];
    expect(pixel(0)).toEqual([...rgb(LOOKS[0].colour), LOOKS[0].alpha]);
    expect(pixel(1)).toEqual([...rgb(LOOKS[1].colour), LOOKS[1].alpha]);
    expect(pixel(2)).toEqual([...rgb(LOOKS[2].colour), LOOKS[2].alpha]);
    expect(pixel(3)).toEqual([0, 0, 0, 0]);
    expect(pixel(4)).toEqual([0, 0, 0, 0]);
    // the top tier alone, as the map draws it until the weaker ones are asked for
    const top = aboveHeatPixels(decoded, { mercator: false, top: true });
    expect([...top.data].filter((_, i) => i % 4 === 3)).toEqual([LOOKS[0].alpha, 0, 0, 0, 0]);
  });

  it('says under the pointer how well the place fits, its turn and its scale', () => {
    const decoded = decodeAboveHeat(heatOf([[240, 170], [OUTSIDE, 90]], [[106, 45], [0, OUTSIDE]], [[1, 0], [0, OUTSIDE]], [45, 6, 45.02, 6.02]));
    const scales = [0.7, 1.4];
    const cell = aboveHeatAt(decoded, { lat: 45.015, lon: 6.005 }, scales);
    expect(cell).toEqual({ score: 240, tier: 0, turn: 212, metresPerPx: 1.4 });
    expect(aboveCellLine(cell)).toBe('Fits about as well as the best · top faces 212° SW · 1.4 m/px');
    expect(aboveCellLine(aboveHeatAt(decoded, { lat: 45.015, lon: 6.015 }, scales))).toBe('Fits less well than the best · top faces 90° E · 0.70 m/px');
    expect(aboveCellLine(aboveHeatAt(decoded, { lat: 45.005, lon: 6.015 }, scales))).toBe('Fits far behind the best');
    expect(aboveHeatAt(decoded, { lat: 45.005, lon: 6.005 }, scales)).toBeNull();
    expect(aboveHeatAt(decoded, { lat: 46, lon: 6.01 }, scales)).toBeNull();
    expect(aboveCellLine(null)).toBe('');
  });

  it('counts the places of each tier for the legend, never a probability', () => {
    const lines = fitLines(decodeAboveHeat(heatOf([[254, 240, 200, 160, 160, 100, 0, OUTSIDE]])));
    expect(lines.map((line) => line.text)).toEqual([
      '2 places fit about as well as the best',
      '1 fits a little less well',
      '2 fit less well',
      '2 others, not drawn',
    ]);
    expect(lines.map((line) => line.look)).toEqual([LOOKS[0], LOOKS[1], LOOKS[2], null]);
    for (const line of lines) expect(line.text).not.toMatch(/%|probab|likel|chance/i);
    expect(fitLines(null)).toEqual([]);
  });
});

describe('a spot from above', () => {
  it('heads with its turn, the metres a pixel spans and the height it gives, and what it finds', () => {
    expect(aboveTitle(SPOT)).toBe('Top faces 212° SW · 1.4 m/px (≈ 180 m high) · 2 of 3 found');
    expect(aboveTitle({ ...SPOT, metres_per_px: 0.35, height_m: 46 })).toBe('Top faces 212° SW · 0.35 m/px (≈ 50 m high) · 2 of 3 found');
    expect(aboveTitle(SPOT, 'imperial')).toBe('Top faces 212° SW · 4.6 ft/px (≈ 600 ft high) · 2 of 3 found');
    expect(aboveTitle({ found: 1, of: 2 })).toBe('1 of 2 found');
  });

  it('gives the height as a range, with the lenses a typed height leaves, when the lens was not said', () => {
    // never one height read off a lens nobody said: the heights the usual lenses give, and the lenses a typed height implies
    const unsaid = { ...SPOT, metres_per_px: 0.14, height_m: null, height_range_m: [200, 300], lens_range_deg: [61.4, 84.6] };
    expect(aboveTitle(unsaid)).toBe('Top faces 212° SW · 0.14 m/px (200–300 m high, lens 61–85°) · 2 of 3 found');
    expect(heightWords({ height_range_m: [95, 140] })).toBe('95–140 m high');
    expect(heightWords({ height_range_m: [1200, 1800] })).toBe('1.2–1.8 km high');
    expect(heightWords({ height_range_m: [100, 150], lens_range_deg: [70, 70.2] })).toBe('100–150 m high, lens 70°');
    expect(heightWords({ height_m: null, height_range_m: null })).toBe('');
    expect(aboveTitle({ ...SPOT, height_m: null })).toBe('Top faces 212° SW · 1.4 m/px · 2 of 3 found');
    // the junctions traced and found there, when some were traced
    expect(aboveTitle({ ...SPOT, junctions: { found: 1, of: 2 } })).toBe('Top faces 212° SW · 1.4 m/px (≈ 180 m high) · 2 of 3 found · 1 of 2 junctions found');
    expect(aboveTitle({ ...SPOT, junctions: { found: 1, of: 1 } })).toMatch(/1 of 1 junction found$/);
    expect(aboveTitle({ ...SPOT, junctions: { found: 0, of: 0 } })).not.toMatch(/junction/);
  });

  it('says a pixel in the analyst’s units', () => {
    expect([0.04, 0.35, 1.44, 12.6].map((m) => pixelWords(m))).toEqual(['4 cm', '0.35 m', '1.4 m', '13 m']);
    expect([0.1, 1.4, 5].map((m) => pixelWords(m, 'imperial'))).toEqual(['4 in', '4.6 ft', '16 ft']);
    expect(pixelWords(0)).toBe('');
  });

  it('names each element, a house outline as a building, told apart by its order', () => {
    expect(elementName('e1', ELEMENTS)).toBe('the road');
    expect(elementName('e3', ELEMENTS)).toBe('the second building');
    expect(elementName('e9', ELEMENTS)).toBe('element e9');
    expect(aboveAgainst(SPOT, ELEMENTS)).toBe('Against: the first building');
    expect(aboveAgainst({ ...SPOT, against: 0 }, ELEMENTS)).toBe('Nothing against');
  });

  it('says why each element is what it is there, by how it fits', () => {
    expect(elementWhy(SPOT.elements[0], 'road')).toBe('On the map’s road, 3 m off on average');
    expect(elementWhy({ state: 'unknown', off_m: 24 }, 'road')).toBe('20 m from the map’s road on average');
    expect(elementWhy({ state: 'against', off_m: null }, 'rail')).toBe('No railway on the map near it');
    expect(elementWhy(SPOT.elements[1], 'buildings')).toBe('12% of it on the map’s footprints');
    expect(elementWhy({ state: 'found', covered: 0.7 }, 'field')).toBe('70% of it on the map’s fields');
    // a building judged on the one footprint under it as itself
    expect(elementWhy({ state: 'found', covered: 0.9, alike: 0.72 }, 'buildings')).toBe('On one of the map’s buildings, 72% alike');
    expect(elementWhy({ state: 'against', covered: 0.8, alike: 0.21 }, 'buildings')).toBe('No building of its shape on the map here, the nearest 21% alike');
    expect(elementWhy({ state: 'unknown', alike: 0 }, 'buildings')).toBe('No building of its shape on the map here');
    expect(elementWhy({ state: 'found', off_m: 2.6 }, 'road', 'imperial')).toBe('On the map’s road, 9 ft off on average');
  });

  it('lists the elements in the order traced, one not read said so', () => {
    const lines = elementLines(SPOT, ELEMENTS, { dropped: [], unloaded: ['field'] });
    expect(lines.map((line) => [line.name, line.state, line.ok])).toEqual([
      ['The road', 'found', true],
      ['The first building', 'against', false],
      ['The second building', 'found', true],
      ['The field', 'out', false],
    ]);
    expect(lines[0].origin).toBe('OpenStreetMap');
    expect(lines[3].why).toBe('Not loaded for this area');
    expect(elementLines(SPOT, ELEMENTS, { dropped: ['e4'] })[3].why).toBe('Past the horizon: left out');
  });

  it('says a vehicle gives the scale, never that it was lost', () => {
    const elements = [...ELEMENTS, { id: 'e5', kind: 'vehicle', shape: { kind: 'polygon', points: [[0.5, 0.5], [0.52, 0.5], [0.52, 0.51]] } }];
    expect(elementLines(SPOT, elements, { unloaded: ['vehicle'] }).at(-1)).toEqual({ id: 'e5', kind: 'vehicle', name: 'The vehicle', state: 'scale', ok: false, why: 'Gives the scale', origin: '' });
  });

  it('says an element named by a tag the area holds nothing of in the engine’s words', () => {
    const unmatched = [{ id: 'e4', says: 'Masts aren’t in the map tiles: an OpenStreetMap country pack has them.' }];
    expect(elementLines(SPOT, ELEMENTS, { unmatched })[3]).toMatchObject({ state: 'out', ok: false, why: unmatched[0].says });
    expect(unmatchedLines([...unmatched, { id: 'e5', says: unmatched[0].says }, { id: 'e6' }])).toEqual([unmatched[0].says]);
    expect(unmatchedLines(undefined)).toEqual([]);
  });

  it('says what is held against a spot past its elements: the map drawn untraced, a junction it lacks', () => {
    expect(aboveAgainst({ ...SPOT, against: 0, against_more: 1, untraced: { roads_m: 120, buildings: 3 } }, ELEMENTS)).toBe('Against: what the map draws untraced');
    expect(aboveAgainst({ ...SPOT, against_more: 1, untraced: { roads_m: 0, buildings: 0 }, junctions: { found: 0, of: 1, each: [{ id: 'a+b', state: 'missing' }] } }, ELEMENTS)).toBe(
      'Against: the first building, a junction it lacks'
    );
    expect(aboveAgainst({ ...SPOT, against: 0, against_more: 0 }, ELEMENTS)).toBe('Nothing against');
  });

  it('says what the map draws there untraced when everything was traced and it counts against the spot', () => {
    expect(untracedLine({ against_more: 2, untraced: { roads_m: 123, buildings: 14 } })).toBe('Untraced on the map here: 120 m of road, 14 buildings');
    expect(untracedLine({ against_more: 1, untraced: { roads_m: 0, buildings: 1 } })).toBe('Untraced on the map here: 1 building');
    expect(untracedLine({ against_more: 1, untraced: { roads_m: 1800, buildings: 0 } }, 'imperial')).toBe('Untraced on the map here: 1.1 mi of road');
    // nothing more held against it: nothing said
    expect(untracedLine({ against_more: 0, untraced: { roads_m: 40, buildings: 3 } })).toBe('');
    expect(untracedLine({ against_more: 1, untraced: { roads_m: 0, buildings: 0 } })).toBe('');
    expect(untracedLine({})).toBe('');
  });

  it('lists the junctions after the elements, found or missing, one missing against only when said to meet', () => {
    const junctions = [
      { id: 'e1+e3', kind: 'T', at: [0.5, 0.5], elements: ['e1', 'e3'] },
      { id: 'e1+e4', kind: 'cross', at: [0.2, 0.5], elements: ['e1', 'e4'], said: true },
      { id: 'e1+e5', kind: 'Y', at: [0.8, 0.5], elements: ['e1', 'e5'] },
    ];
    const elements = ['e1', 'e3', 'e4', 'e5'].map((id) => ({ id, kind: 'road' }));
    const spot = { ...SPOT, junctions: { found: 1, of: 3, each: [{ id: 'e1+e3', state: 'found' }, { id: 'e1+e4', state: 'missing' }, { id: 'e1+e5', state: 'missing' }] } };
    const lines = junctionLines(spot, junctions, elements);
    expect(lines.map((line) => [line.name, line.state, line.ok])).toEqual([
      ['T junction of the first road and the second road', 'found', true],
      ['Crossroads of the first road and the third road', 'against', false],
      ['Y junction of the first road and the fourth road', 'unknown', false],
    ]);
    expect(lines[1].why).toBe('The map has those lines here but they do not meet, and you said they do');
    expect(lines[2].why).toBe('The map has no junction with those arms here');
    expect(junctionLines({}, junctions, elements)[0].state).toBe('out');
  });

  it('keys two junctions a search names alike apart, in the list and on the map', () => {
    const twice = [
      { id: 'a+b', kind: 'cross', at: [0.3, 0.5], elements: ['a', 'b'] },
      { id: 'a+b', kind: 'cross', at: [0.6, 0.5], elements: ['a', 'b'] },
    ];
    const ground = [[1000, 0, -500], [0, -750, 375], [0, 0, 1]];
    expect(junctionLines({}, twice, []).map((line) => line.id)).toEqual(['junction:a+b', 'junction:a+b#2']);
    expect(junctionShapes({ lat: 45, lon: 6, ground }, twice).map((dot) => dot.id)).toEqual(['junction-a+b', 'junction-a+b#2']);
  });

  it('marks the junctions at a spot on the map: found filled, missing hollow in the against colour', () => {
    const ground = [[1000, 0, -500], [0, -750, 375], [0, 0, 1]];
    const spot = { lat: 45, lon: 6, ground, junctions: { found: 1, of: 2, each: [{ id: 'a+b', state: 'found' }, { id: 'a+c', state: 'missing' }] } };
    const junctions = [
      { id: 'a+b', kind: 'T', at: [0.5, 0.5], elements: ['a', 'b'] },
      { id: 'a+c', kind: 'cross', at: [0.6, 0.5], elements: ['a', 'c'] },
    ];
    const dots = junctionShapes(spot, junctions);
    expect(dots.map((dot) => [dot.id, dot.kind, dot.style.fill])).toEqual([
      ['junction-a+b', 'dot', '#74e08f'],
      ['junction-a+c', 'dot', '#0b0d10'],
    ]);
    expect(dots[1].style.stroke).toBe('#ff6f61');
    expect(dots[0].at.lat).toBeCloseTo(45, 6);
    expect(dots[1].tip).toBe('Crossroads: the map has none here');
    // laid with the layout
    expect(layoutShapes(spot, [], junctions).shapes.map((shape) => shape.id)).toEqual(['junction-a+b', 'junction-a+c']);
  });

  it('takes the engine’s own sentence for an element when it says one, its source after it', () => {
    const spot = { ...SPOT, elements: [{ id: 'e1', kind: 'road', state: 'found', off_m: 9, why: 'Lies on a road seen from space (Meta), not on the map.', origin: 'Meta' }, ...SPOT.elements.slice(1)] };
    expect(elementLines(spot, ELEMENTS)[0]).toMatchObject({ why: 'Lies on a road seen from space (Meta), not on the map.', origin: 'Meta', ok: true });
  });

  it('takes the best found with nothing against for the spots’ tiers', () => {
    expect(aboveClearBest([{ against: 0, found: 7 }, { against: 1, found: 9 }, { against: 0, found: 8 }])).toBe(8);
    expect(aboveClearBest([{ against: 2, found: 9 }])).toBe(0);
    expect(aboveClearBest(null)).toBe(0);
  });
});

describe('what the search says beside', () => {
  it('says the scale it searched and where it came from', () => {
    expect(scaleLine({ scale: { metres_per_px: [1.2, 2.4], source: 'height' } })).toBe('Searched 1.2 m/px to 2.4 m/px, from the height.');
    expect(scaleLine({ scale: { metres_per_px: [0.5, 0.5], source: 'typed' } })).toBe('Searched 0.50 m/px, as said.');
    expect(scaleLine({ scale: { metres_per_px: [1, 3], source: 'sizes' } })).toBe('Searched 1.0 m/px to 3.0 m/px, from the sizes traced.');
    expect(scaleLine({})).toBe('');
  });

  it('names the elements past the horizon and the kinds not loaded', () => {
    expect(droppedLine(['e1'], ELEMENTS)).toBe('The road lies past the horizon: left out.');
    expect(droppedLine(['e1', 'e4'], ELEMENTS)).toBe('The road and the field lie past the horizon: left out.');
    expect(droppedLine([], ELEMENTS)).toBe('');
    expect(unloadedKindsLine(['field'])).toBe("Fields weren't loaded for this area: load the map data again.");
    expect(unloadedKindsLine(['water'])).toBe("Water wasn't loaded for this area: load the map data again.");
    expect(unloadedKindsLine(['road', 'buildings'])).toBe("Roads and buildings weren't loaded for this area: load the map data again.");
    expect(unloadedKindsLine([])).toBe('');
  });
});

describe('the layout on the map', () => {
  const byId = (shapes, id) => shapes.find((shape) => shape.id === id);

  it('lays each element where the spot’s ground puts it, in its kind’s colour', () => {
    const { shapes, tags } = layoutShapes(SPOT, ELEMENTS);
    const road = byId(shapes, 'l-e1');
    expect(road.kind).toBe('line');
    expect(road.style.stroke).toBe(KIND_COLOURS.road);
    // 0.1 → 400 m west, 0.9 → 400 m east, on the spot's parallel
    close(metresTo(SPOT, road.points[0]), 400, 1e-3);
    close(azimuthTo(SPOT, road.points[0]), 270, 1e-6);
    close(azimuthTo(SPOT, road.points[1]), 90, 1e-6);
    const house = byId(shapes, 'l-e3');
    expect(house).toMatchObject({ kind: 'polygon', style: { stroke: KIND_COLOURS.buildings, fill: KIND_COLOURS.buildings } });
    // south-west of the spot: down and left on the frame
    for (const point of house.points) {
      expect(point.lat).toBeLessThan(SPOT.lat);
      expect(point.lon).toBeLessThan(SPOT.lon);
    }
    expect(tags.map((tag) => [tag.id, tag.state, tag.label])).toEqual([
      ['e1', 'found', 'road'],
      ['e2', 'against', 'first building'],
      ['e3', 'found', 'second building'],
      ['e4', 'plain', 'field'],
    ]);
    for (const shape of shapes) expect(shape.interactive).toBe(false);
  });

  it('marks each state as the ghost does: against haloed, unknown dashed, one not read faint', () => {
    const spot = { ...SPOT, elements: [{ ...SPOT.elements[0], state: 'unknown' }, ...SPOT.elements.slice(1)] };
    const { shapes } = layoutShapes(spot, ELEMENTS);
    expect(byId(shapes, 'l-case-e2').style.stroke).toBe(STATE_COLOURS.against);
    expect(byId(shapes, 'l-case-e3').style.stroke).toBe('#0b0d10');
    expect(byId(shapes, 'l-e1').style.dash).toEqual([5, 4]);
    expect(byId(shapes, 'l-e3').style.dash).toBeUndefined();
    expect(byId(shapes, 'l-e4').style).toMatchObject({ dash: [2, 4], strokeOpacity: 0.5 });
  });

  it('cuts what lies past the horizon of a tilted frame', () => {
    // w = 2v - 0.2: under v = 0.1 a point has no ground
    const tilted = { ...SPOT, ground: [NADIR[0], NADIR[1], [0, 2, -0.2]] };
    const line = [{ id: 'e1', kind: 'road', shape: { kind: 'line', points: [[0.2, 0.9], [0.3, 0.5], [0.4, 0.05], [0.5, 0.5], [0.6, 0.9]] } }];
    const { shapes } = layoutShapes({ ...tilted, elements: [] }, line);
    expect(shapes.filter((shape) => !shape.id.includes('case')).map((shape) => [shape.id, shape.points.length])).toEqual([
      ['l-e1', 2],
      ['l-e1-1', 2],
    ]);
    const field = [{ id: 'e4', kind: 'field', shape: { kind: 'polygon', points: [[0.1, 0.05], [0.4, 0.5], [0.1, 0.9]] } }];
    expect(layoutShapes(tilted, field).shapes).toEqual([]);
  });

  it('lays nothing at a spot with no ground', () => {
    expect(layoutShapes({ lat: 45, lon: 6 }, ELEMENTS)).toEqual({ shapes: [], tags: [] });
  });

  it('outlines the frame’s footprint, its top edge whole, and an oblique frame’s camera', () => {
    const nadir = frameShapes(SPOT, 'nadir');
    expect(nadir.shapes.map((shape) => shape.id)).toEqual(['frame', 'frame-top']);
    expect(nadir.shapes[0].style.dash).toEqual([6, 4]);
    expect(nadir.shapes[1].points).toEqual([
      { lat: 45.0034, lon: 5.9936 },
      { lat: 45.0034, lon: 6.0064 },
    ]);
    expect(nadir.tags).toEqual([]);
    const oblique = frameShapes(SPOT, 'oblique');
    expect(oblique.shapes.map((shape) => shape.id)).toEqual(['frame', 'frame-top', 'sight', 'camera']);
    expect(oblique.shapes[2].points).toEqual([
      { lat: 44.993, lon: 6 },
      { lat: 45, lon: 6 },
    ]);
    expect(oblique.tags).toEqual([{ id: 'camera', at: { lat: 44.993, lon: 6 }, state: 'camera', label: 'camera' }]);
    expect(frameShapes({ frame: [[1, 2]] }, 'nadir').shapes).toEqual([]);
  });
});

describe('a patch traced empty', () => {
  const PATCHES = [
    ...ELEMENTS,
    { id: 'z1', kind: 'empty', none: 'buildings', shape: { kind: 'polygon', points: [[0.75, 0.6], [0.95, 0.6], [0.95, 0.9], [0.75, 0.9]] } },
    { id: 'z2', kind: 'empty', none: 'both', shape: { kind: 'polygon', points: [[0.05, 0.05], [0.25, 0.05], [0.25, 0.25], [0.05, 0.25]] } },
  ];
  const spot = (empty, extra = {}) => ({ ...SPOT, empty, against_more: empty.filter((one) => one.state === 'against').length, ...extra });
  const byId = (shapes, id) => shapes.find((shape) => shape.id === id);

  it('says what the map holds in it, clear, too little or against, never found', () => {
    const lines = elementLines(
      spot([
        { id: 'z1', state: 'clear', buildings: 0, roads_m: 0 },
        { id: 'z2', state: 'against', buildings: 3, roads_m: 42.4 },
      ]),
      PATCHES
    );
    expect(lines.slice(-2).map((line) => [line.name, line.state, line.ok, line.why])).toEqual([
      ['The first empty patch', 'clear', true, 'No building on the map here'],
      ['The second empty patch', 'against', false, 'The map has 3 buildings and 40 m of road here'],
    ]);
    expect(emptyWhy({ state: 'unknown', buildings: 1, roads_m: 0 }, 'buildings')).toBe('The map has 1 building here: too little to count against');
    expect(emptyWhy({ state: 'unknown', buildings: 0, roads_m: 0 }, 'roads')).toBe('No road on the map, which is thin here: tells little');
    expect(emptyWhy({ state: 'against', buildings: 0, roads_m: 0 }, 'roads')).toBe('Ruled out on the imagery');
    expect(heldWords({ buildings: 0, roads_m: 30 }, 'imperial')).toBe('98 ft of road');
    // one the spot did not read (past the horizon) is said so
    expect(elementLines(spot([]), PATCHES, { dropped: ['z1'] }).at(-2)).toMatchObject({ state: 'out', why: 'Past the horizon: left out' });
  });

  it('names a patch the map fills among what holds against the spot', () => {
    const filled = spot([{ id: 'z1', state: 'against', buildings: 2, roads_m: 0 }], { against: 0 });
    expect(aboveAgainst(filled, PATCHES)).toBe('Against: the first empty patch');
    expect(aboveAgainst(spot([{ id: 'z1', state: 'against', buildings: 2, roads_m: 0 }]), PATCHES)).toBe('Against: the first building, the first empty patch');
    expect(aboveAgainst(spot([{ id: 'z1', state: 'clear', buildings: 0, roads_m: 0 }], { against: 0 }), PATCHES)).toBe('Nothing against');
  });

  it('lays it dashed and hatched, never filled as a thing, its tag saying clear or what it holds', () => {
    const { shapes, tags } = layoutShapes(
      spot([
        { id: 'z1', state: 'clear', buildings: 0, roads_m: 0 },
        { id: 'z2', state: 'against', buildings: 3, roads_m: 0 },
      ]),
      PATCHES
    );
    const clear = byId(shapes, 'l-z1');
    expect(clear).toMatchObject({ kind: 'polygon', style: { stroke: KIND_COLOURS.empty, dash: [6, 4], fillOpacity: 0 } });
    expect(shapes.filter((shape) => shape.id.startsWith('l-hatch-z1-'))).toHaveLength(6);
    expect(byId(shapes, 'l-z2').style.stroke).toBe(STATE_COLOURS.against);
    expect(byId(shapes, 'l-case-z2').style.stroke).toBe(STATE_COLOURS.against);
    expect(byId(shapes, 'l-hatch-z2-0').style.stroke).toBe(STATE_COLOURS.against);
    expect(tags.slice(-2).map((tag) => [tag.id, tag.state, tag.label])).toEqual([
      ['z1', 'found', 'clear'],
      ['z2', 'against', 'holds 3 buildings'],
    ]);
    // a spot that says nothing of it lays it plain
    expect(layoutShapes(SPOT, PATCHES).tags.at(-1)).toMatchObject({ id: 'z2', state: 'plain', label: 'second empty patch' });
  });

  it('hatches an outline with lines inside it, cut at its edges', () => {
    const square = [
      { lat: 45, lon: 6 },
      { lat: 45, lon: 6.001 },
      { lat: 45.001, lon: 6.001 },
      { lat: 45.001, lon: 6 },
    ];
    const lines = hatchLines(square, 4);
    expect(lines).toHaveLength(4);
    for (const [a, b] of lines) {
      for (const point of [a, b]) {
        expect(point.lat).toBeGreaterThanOrEqual(45 - 1e-9);
        expect(point.lat).toBeLessThanOrEqual(45.001 + 1e-9);
        expect(point.lon).toBeGreaterThanOrEqual(6 - 1e-9);
        expect(point.lon).toBeLessThanOrEqual(6.001 + 1e-9);
      }
      // at 45° on the ground
      close(Math.abs(azimuthTo(a, b) % 90), 45, 0.5);
    }
    expect(hatchLines(square.slice(0, 2))).toEqual([]);
  });
});
