import { describe, expect, it } from 'vitest';
import {
  BANDS,
  KINDS,
  KIND_COLOURS,
  SIDES,
  STATE_COLOURS,
  STATE_MARKS,
  along,
  azimuthTo,
  ghostShapes,
  isDrawn,
  kindColour,
  layClues,
  metresTo,
  movedTo,
  planReach,
  reachOf,
  sector,
  shapeMiddle,
  shapeOnGround,
  spanOf,
  toWorld,
  turnedTo,
  viewHalf,
} from './laid.js';

const EYE = { lat: 45, lon: 6 };
const close = (a, b, tolerance = 1e-6) => expect(Math.abs(a - b)).toBeLessThan(tolerance);

describe('the eye’s frame turned to a heading', () => {
  it('matches the engine’s to_world: ahead is the heading, right is a quarter turn clockwise', () => {
    // facing east: ahead is east, right is south
    const ahead = toWorld([0, 100], 90);
    close(ahead.x, 100);
    close(ahead.y, 0);
    const right = toWorld([100, 0], 90);
    close(right.x, 0);
    close(right.y, -100);
    // facing north: the frame is the map's own
    const north = toWorld([30, 40], 0);
    close(north.x, 30);
    close(north.y, 40);
  });
});

describe('distances and directions on the ground', () => {
  it('goes out along a direction and reads it back', () => {
    const point = along(EYE, 212, 640);
    close(azimuthTo(EYE, point), 212, 1e-6);
    close(metresTo(EYE, point), 640, 1e-6);
  });

  it('reads a band, or a short tick about a measured distance', () => {
    expect(reachOf({ band: 'near' })).toEqual(BANDS.near);
    expect(reachOf({ band: 'far' })).toEqual(BANDS.far);
    expect(reachOf({})).toEqual(BANDS.mid);
    const [near, far] = reachOf({ band: 'far', distance_m: 1000 });
    expect(near).toBeLessThan(1000);
    expect(far).toBeGreaterThan(1000);
    expect(far - near).toBeLessThan(200);
  });

  it('reads a click with its slack, a side as its whole wedge', () => {
    expect(spanOf({ bearing: -12, slack: 3 })).toEqual([-15, -9]);
    expect(spanOf({ bearing: 4, slack: 0 })).toEqual([3, 5]);
    expect(spanOf({ side: 'left', bearing: 10 })).toEqual(SIDES.left);
    expect(spanOf({ side: 'behind' })).toEqual([135, 225]);
  });
});

describe('a sector', () => {
  it('runs along the far arc and back along the near one', () => {
    const ring = sector(EYE, 80, 100, 300, 2000);
    close(metresTo(EYE, ring[0]), 2000, 1e-6);
    close(azimuthTo(EYE, ring[0]), 80, 1e-6);
    close(metresTo(EYE, ring.at(-1)), 300, 1e-6);
    close(azimuthTo(EYE, ring.at(-1)), 80, 1e-6);
  });

  it('starts at the eye when the band starts there', () => {
    const ring = sector(EYE, -5, 5, 0, 300);
    expect(ring[0]).toEqual(EYE);
    close(metresTo(EYE, ring[1]), 300, 1e-6);
  });
});

describe('a shape drawn under the photo', () => {
  it('is turned to the heading and laid from the eye', () => {
    // a square 100 m ahead, facing east: it lies east of the eye
    const shape = { kind: 'polygon', points: [[-10, 90], [10, 90], [10, 110], [-10, 110]] };
    const laid = shapeOnGround(shape, EYE, 90);
    expect(laid.kind).toBe('polygon');
    expect(laid.points).toHaveLength(4);
    for (const point of laid.points) {
      const azimuth = azimuthTo(EYE, point);
      expect(azimuth).toBeGreaterThan(80);
      expect(azimuth).toBeLessThan(100);
    }
    // the corner ahead and to the left of a viewer facing east lies north of the line ahead
    expect(laid.points[0].lat).toBeGreaterThan(EYE.lat);
  });

  it('lays a point drawn behind the eye behind it', () => {
    // facing north, 200 m behind and 50 m right: south and a little east
    const laid = shapeOnGround({ kind: 'point', points: [[50, -200], [0, 0]] }, EYE, 0);
    expect(laid.kind).toBe('point');
    expect(laid.points).toHaveLength(1);
    close(metresTo(EYE, laid.points[0]), Math.hypot(50, 200), 1e-3);
    expect(laid.points[0].lat).toBeLessThan(EYE.lat);
    expect(laid.points[0].lon).toBeGreaterThan(EYE.lon);
  });

  it('is named half way along a line, in the middle of an outline, on a point', () => {
    const line = shapeOnGround({ kind: 'line', points: [[0, 0], [0, 100], [0, 300]] }, EYE, 0);
    close(metresTo(EYE, shapeMiddle(line)), 150, 1e-3);
    const square = shapeOnGround({ kind: 'polygon', points: [[-10, 90], [10, 90], [10, 110], [-10, 110]] }, EYE, 0);
    close(metresTo(EYE, shapeMiddle(square)), 100, 1e-3);
    const point = shapeOnGround({ kind: 'point', points: [[0, 40]] }, EYE, 0);
    expect(shapeMiddle(point)).toEqual(point.points[0]);
    expect(shapeMiddle(null)).toBeNull();
  });

  it('drops a shape too short to be one', () => {
    expect(shapeOnGround({ kind: 'point', points: [] }, EYE, 0)).toBeNull();
    expect(shapeOnGround({ kind: 'polygon', points: [[0, 1], [1, 1]] }, EYE, 0)).toBeNull();
    expect(shapeOnGround({ kind: 'line', points: [[0, 1]] }, EYE, 0)).toBeNull();
    expect(shapeOnGround({ kind: 'circle', points: [[0, 1], [1, 1], [1, 2]] }, EYE, 0)).toBeNull();
    expect(shapeOnGround(null, EYE, 0)).toBeNull();
  });
});

describe('the clues laid from a point', () => {
  const clues = [
    { id: 'c1', kind: 'worship', bearing: -12, slack: 3, band: 'mid', seen: true },
    { id: 'c2', kind: 'water', side: 'right', band: 'near', seen: false, sure: true },
    { id: 'c3', kind: 'tower', bearing: 20, slack: 2, band: 'far', distance_m: 3000 },
    { id: 'c4', kind: 'road', bearing: 0, band: 'near', shape: { kind: 'line', points: [[-50, 100], [50, 120]] } },
  ];

  it('points each clicked clue at heading + bearing, out to its far edge', () => {
    const [worship] = layClues(clues, { ...EYE, heading: 212 });
    expect(worship).toMatchObject({ id: 'c1', kind: 'worship', colour: KIND_COLOURS.worship, none: false, sure: false, side: null });
    close(worship.azimuth, 200);
    close(azimuthTo(EYE, worship.ray[1]), 200, 1e-6);
    close(metresTo(EYE, worship.ray[1]), BANDS.mid[1], 1e-6);
    // its wedge sits between the band's edges, as wide as the click's slack
    close(azimuthTo(EYE, worship.wedge[0]), 197, 1e-6);
    close(metresTo(EYE, worship.wedge[0]), BANDS.mid[1], 1e-6);
    expect(worship.dot).toBeNull();
  });

  it('lays a clue off the frame as its side’s wedge, with no ray, and keeps none and sure', () => {
    const water = layClues(clues, { ...EYE, heading: 0 })[1];
    expect(water).toMatchObject({ side: 'right', none: true, sure: true, ray: null, dot: null });
    close(water.azimuth, 90);
    // from the eye, the near band: the first point is the eye
    expect(water.wedge[0]).toEqual(EYE);
  });

  it('puts a dot where a measured distance says', () => {
    const tower = layClues(clues, { ...EYE, heading: 0 })[2];
    close(metresTo(EYE, tower.dot), 3000, 1e-6);
    close(azimuthTo(EYE, tower.dot), 20, 1e-6);
  });

  it('turns a drawn line with the plan', () => {
    const road = layClues(clues, { ...EYE, heading: 180 })[3];
    expect(road.shape.kind).toBe('line');
    // facing south, ahead of the eye is south of it
    for (const point of road.shape.points) expect(point.lat).toBeLessThan(EYE.lat);
  });

  it('lays nothing for no clues, and reads a missing heading as north', () => {
    expect(layClues([], { ...EYE, heading: 30 })).toEqual([]);
    expect(layClues(null, { ...EYE, heading: 30 })).toEqual([]);
    const [worship] = layClues([clues[0]], { ...EYE, heading: undefined });
    close(worship.azimuth, 348);
  });

  it('has a colour for every kind', () => {
    for (const kind of KINDS) expect(kindColour(kind)).toMatch(/^#[0-9a-f]{6}$/);
    expect(kindColour('unknown')).toMatch(/^#/);
  });
});

describe('a clue drawn rather than clicked', () => {
  const drawn = [
    { id: 'd1', kind: 'road', how: 'photo', bearing: null, shape: { kind: 'line', points: [[-20, -300], [10, 400]] }, on_eye: true },
    { id: 'd2', kind: 'buildings', how: 'plan', bearing: null, shape: { kind: 'polygon', points: [[-150, -250], [-110, -250], [-110, -210], [-150, -210]] } },
    { id: 'd3', kind: 'tower', how: 'plan', bearing: null, shape: { kind: 'point', points: [[300, 600]] } },
  ];

  it('is told from a click by how it was given', () => {
    expect(isDrawn(drawn[0])).toBe(true);
    expect(isDrawn(drawn[1])).toBe(true);
    expect(isDrawn({ how: 'click' })).toBe(false);
    expect(isDrawn({})).toBe(false);
  });

  it('stands where it is drawn, with no ray and no wedge, behind the eye included', () => {
    const [road, building, tower] = layClues(drawn, { ...EYE, heading: 0 });
    expect(road).toMatchObject({ id: 'd1', wedge: null, ray: null, dot: null });
    expect(road.shape.kind).toBe('line');
    // the line runs from behind the eye to ahead of it
    expect(road.shape.points[0].lat).toBeLessThan(EYE.lat);
    expect(road.shape.points[1].lat).toBeGreaterThan(EYE.lat);
    // the outline drawn behind and left lies south-west
    expect(building.shape.kind).toBe('polygon');
    for (const point of building.shape.points) {
      expect(point.lat).toBeLessThan(EYE.lat);
      expect(point.lon).toBeLessThan(EYE.lon);
    }
    // a point is its dot, named past it
    expect(tower.shape).toBeNull();
    close(metresTo(EYE, tower.dot), Math.hypot(300, 600), 1e-3);
    expect(metresTo(EYE, tower.label)).toBeGreaterThan(metresTo(EYE, tower.dot));
    close(azimuthTo(EYE, tower.label), azimuthTo(EYE, tower.dot), 1e-6);
  });

  it('turns with the plan', () => {
    const [, , tower] = layClues(drawn, { ...EYE, heading: 90 });
    // ahead and right, facing east: east and south
    expect(tower.dot.lon).toBeGreaterThan(EYE.lon);
    expect(tower.dot.lat).toBeLessThan(EYE.lat);
  });

  it('reaches as far as it is drawn, whatever band it carries', () => {
    expect(planReach([{ how: 'plan', band: 'far', shape: { kind: 'point', points: [[0, 120]] } }])).toBe(120);
    expect(planReach(drawn)).toBeCloseTo(Math.hypot(300, 600), 6);
  });
});

describe('the ghost', () => {
  const CLUES = [
    { id: 'c1', kind: 'road', how: 'photo', shape: { kind: 'line', points: [[-30, 50], [40, 260]] } },
    { id: 'c2', kind: 'tower', bearing: 12, slack: 3, band: 'mid' },
    { id: 'c3', kind: 'buildings', how: 'plan', shape: { kind: 'polygon', points: [[-60, -120], [-20, -120], [-20, -80], [-60, -80]] } },
    { id: 'c4', kind: 'water', side: 'left', band: 'near' },
    { id: 'c5', kind: 'worship', how: 'plan', shape: { kind: 'point', points: [[80, 500]] } },
  ];
  const PLACE = { lat: 45, lon: 6, heading: 30 };
  const byId = (shapes, id) => shapes.find((shape) => shape.id === id);

  it('colours each clue by its state there: found, against, unknown dashed, and plain where nothing is said', () => {
    const states = new Map([['c1', 'found'], ['c2', 'against'], ['c3', 'unknown'], ['c5', 'checked']]);
    const { shapes } = ghostShapes(CLUES, PLACE, states);
    expect(byId(shapes, 'g-c1').style).toMatchObject({ stroke: STATE_COLOURS.found });
    expect(byId(shapes, 'g-c1').style.dash).toBeUndefined();
    expect(byId(shapes, 'g-c2').style.stroke).toBe(STATE_COLOURS.against);
    expect(byId(shapes, 'g-c3')).toMatchObject({ kind: 'polygon', style: { stroke: STATE_COLOURS.unknown, dash: [5, 4] } });
    expect(byId(shapes, 'g-c4').style.stroke).toBe(STATE_COLOURS.plain);
    expect(byId(shapes, 'g-c5')).toMatchObject({ kind: 'dot', style: { fill: STATE_COLOURS.checked } });
    // semi-transparent over the imagery, a casing under each line, nothing in the way of the map's clicks
    for (const shape of shapes) {
      expect(shape.interactive).toBe(false);
      if (shape.id.startsWith('g-case-')) continue;
      expect(shape.style.strokeOpacity ?? shape.style.fillOpacity).toBeLessThan(1);
    }
    expect(byId(shapes, 'g-case-c1').style.stroke).toBe('#0b0d10');
  });

  it('lays the sketch at the place, turned to its heading, behind the eye included', () => {
    const { shapes } = ghostShapes(CLUES, PLACE, {});
    const road = byId(shapes, 'g-c1').points;
    close(metresTo(PLACE, road[1]), Math.hypot(40, 260), 1e-3);
    close(azimuthTo(PLACE, road[1]), (30 + (Math.atan2(40, 260) * 180) / Math.PI + 360) % 360, 1e-6);
    // the outline drawn behind lies behind a viewer facing 30°
    for (const point of byId(shapes, 'g-c3').points) {
      const off = ((azimuthTo(PLACE, point) - 30 + 540) % 360) - 180;
      expect(Math.abs(off)).toBeGreaterThan(90);
    }
  });

  it('draws a clicked clue as its band along its bearing, or as a ray to where the map has it found', () => {
    const { shapes: away } = ghostShapes(CLUES, PLACE, { c2: 'unknown' });
    const band = byId(away, 'g-c2').points;
    close(azimuthTo(PLACE, band[0]), 42, 1e-6);
    close(metresTo(PLACE, band[0]), BANDS.mid[0], 1e-6);
    close(metresTo(PLACE, band[1]), BANDS.mid[1], 1e-6);
    const at = along(PLACE, 44, 900);
    const { shapes, tags } = ghostShapes(CLUES, PLACE, { c2: 'found' }, { c2: at });
    expect(byId(shapes, 'g-c2').points).toEqual([{ lat: 45, lon: 6 }, at]);
    expect(byId(shapes, 'g-at-c2')).toMatchObject({ kind: 'dot', at });
    expect(tags.find((tag) => tag.id === 'c2')).toEqual({ id: 'c2', at, state: 'found' });
  });

  it('draws a clue off the frame as its side’s wedge', () => {
    const { shapes } = ghostShapes(CLUES, PLACE, { c4: 'against' });
    const wedge = byId(shapes, 'g-c4');
    expect(wedge.kind).toBe('polygon');
    // the near band starts at the eye, on the left of a viewer facing 30°
    expect(wedge.points[0]).toEqual({ lat: 45, lon: 6 });
    close(azimuthTo(PLACE, wedge.points[1]), (30 + SIDES.left[0] + 360) % 360, 1e-6);
  });

  it('names every clue where it stands, with its state', () => {
    const { tags } = ghostShapes(CLUES, PLACE, { c1: 'found', c2: 'against' });
    expect(tags.map((tag) => [tag.id, tag.state])).toEqual([
      ['c1', 'found'],
      ['c2', 'against'],
      ['c3', 'plain'],
      ['c4', 'plain'],
      ['c5', 'plain'],
    ]);
    expect(STATE_MARKS).toMatchObject({ found: '✓', against: '✗', unknown: '?' });
  });

  it('lays nothing without a place or a heading, and skips a drawn clue with no shape', () => {
    expect(ghostShapes(CLUES, null)).toEqual({ shapes: [], tags: [] });
    expect(ghostShapes(CLUES, { lat: 45, lon: 6, heading: null })).toEqual({ shapes: [], tags: [] });
    const { shapes, tags } = ghostShapes([{ id: 'x', kind: 'road', how: 'photo', shape: null }], PLACE);
    expect(shapes).toEqual([]);
    expect(tags).toEqual([]);
  });
});

describe('the plan as a whole', () => {
  it('reaches as far as its farthest clue or shape', () => {
    expect(planReach([{ band: 'near' }, { band: 'mid' }])).toBe(BANDS.mid[1]);
    expect(planReach([{ band: 'near', shape: { kind: 'line', points: [[0, 0], [0, 900]] } }])).toBe(900);
    expect(planReach([])).toBe(BANDS.mid[1]);
  });

  it('looks as wide as its widest click, a little past it, within reason', () => {
    expect(viewHalf([{ bearing: -20, slack: 3 }, { bearing: 10, slack: 3 }])).toBe(27);
    expect(viewHalf([{ side: 'left' }])).toBe(16);
    expect(viewHalf([{ bearing: 80, slack: 3 }])).toBe(60);
  });

  it('moves and turns, keeping the other', () => {
    expect(movedTo({ lat: 1, lon: 2, heading: 370 }, { lat: 3, lon: 4 })).toEqual({ lat: 3, lon: 4, heading: 10 });
    expect(turnedTo({ lat: 1, lon: 2, heading: 0 }, -90.04)).toEqual({ lat: 1, lon: 2, heading: 270 });
  });
});
