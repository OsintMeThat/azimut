import { describe, expect, it } from 'vitest';
import {
  BANDS,
  KINDS,
  KIND_COLOURS,
  SIDES,
  along,
  azimuthTo,
  kindColour,
  layClues,
  metresTo,
  movedTo,
  planReach,
  reachOf,
  sector,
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

  it('drops a shape too short to be one', () => {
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
