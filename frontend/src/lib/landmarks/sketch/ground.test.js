import { describe, expect, it } from 'vitest';
import { SHAPE_REACH } from '../clues.js';
import {
  ANY_LENS,
  cleanHorizon,
  cleanLens,
  cleanView,
  DRONE_HEIGHT,
  EYES,
  eyeHeight,
  groundGive,
  groundTrace,
  HORIZON_GIVE,
  HORIZON_NOTES,
  horizonAt,
  horizonFrom,
  horizonFromEdges,
  horizonFromLine,
  LEVEL_GIVE,
  shapeOnPhoto,
  toGround,
  toPhoto,
} from './ground.js';

const RAD = Math.PI / 180;
const ASPECT = 16 / 9;
/** The focal length, in heights of the photo, of a lens 60° across a 16:9 frame. */
const F60 = ASPECT / 2 / Math.tan(30 * RAD);
const lens = (min, max = min, projection = 'camera') => ({ min, max, projection });
const level = { v: 0.5, roll: 0, give: HORIZON_GIVE };
const view = (more = {}) => ({ aspect: ASPECT, lens: lens(60), horizon: level, eyeHeight: 1.6, ...more });

/** The flat ground's distance at a row of the centre column, a camera tilted so the horizon is at `vh`. */
const centreDistance = (v, vh, f = F60, h = 1.6) => {
  const elevation = Math.atan((vh - 0.5) / f) - Math.atan((v - 0.5) / f);
  return h / Math.tan(-elevation);
};

describe('the eye', () => {
  it('offers standing, vehicle, roof and drone heights', () => {
    expect(EYES.map((eye) => [eye.id, eye.metres])).toEqual([
      ['standing', 1.6],
      ['vehicle', 2.5],
      ['roof', 8],
      ['drone', null],
    ]);
    expect(eyeHeight('vehicle')).toBe(2.5);
    expect(eyeHeight('roof', 99)).toBe(8);
  });

  it('takes a drone typed, held within reason', () => {
    expect(eyeHeight('drone', 120)).toBe(120);
    expect(eyeHeight('drone', '45')).toBe(45);
    expect(eyeHeight('drone', 50_000)).toBe(1000);
    expect(eyeHeight('drone', 0.1)).toBe(0.5);
    expect(eyeHeight('drone')).toBe(DRONE_HEIGHT);
    expect(eyeHeight('drone', 'high')).toBe(DRONE_HEIGHT);
    expect(eyeHeight('nothing')).toBe(1.6);
  });
});

describe('reading a view', () => {
  it('cleans a horizon and drops what is not one', () => {
    expect(cleanHorizon({ v: 0.4, roll: 3 })).toEqual({ v: 0.4, roll: 3, give: HORIZON_GIVE });
    expect(cleanHorizon({ v: 0.4, roll: 80, give: 9 })).toEqual({ v: 0.4, roll: 45, give: 0.25 });
    expect(cleanHorizon({ v: 'x' })).toBeNull();
    expect(cleanHorizon(null)).toBeNull();
  });

  it('cleans a lens: any lens when it says nothing, ends put in order, a photo held under 180°', () => {
    expect(cleanLens(null)).toEqual(ANY_LENS);
    expect(cleanLens(lens(85, 50))).toEqual(lens(50, 85));
    expect(cleanLens({ min: 40 })).toEqual(lens(40));
    expect(cleanLens(lens(200, 250))).toEqual(lens(179, 179));
    expect(cleanLens(lens(300, 400, 'panorama'))).toEqual(lens(300, 360, 'panorama'));
  });

  it('assumes a level camera with a wide give when no horizon is drawn', () => {
    const laid = cleanView({ aspect: 1.5, eyeHeight: -3 });
    expect(laid.horizon).toEqual({ v: 0.5, roll: 0, give: LEVEL_GIVE });
    expect(laid.assumed).toBe(true);
    expect(laid.eyeHeight).toBe(1.6);
    expect(cleanView(laid).assumed).toBe(true);
    expect(cleanView(view()).assumed).toBe(false);
  });

  it('runs the horizon across the photo with its roll', () => {
    expect(horizonAt({ v: 0.5, roll: 0 }, 0.9)).toBe(0.5);
    // rising to the right: higher (smaller v) on the right
    expect(horizonAt({ v: 0.5, roll: 10 }, 1, 1)).toBeCloseTo(0.5 - Math.tan(10 * RAD) * 0.5);
    expect(horizonAt({ v: 0.5, roll: 10 }, 0, 1)).toBeCloseTo(0.5 + Math.tan(10 * RAD) * 0.5);
  });
});

describe('a point of the photo on the ground', () => {
  it('stands k pixels under a level horizon at h·f/k', () => {
    // a 1080-row photo, 54 pixels under the horizon at 1.6 m, through a lens 60° across
    const at = toGround({ u: 0.5, v: 0.5 + 54 / 1080 }, view());
    expect(at.at).toBe('ground');
    expect(at.bearing).toBe(0);
    expect(at.slack).toBe(0);
    expect(at.distance).toBeCloseTo((1.6 * F60) / 0.05, 6);
    expect(at.distance).toBeCloseTo(49.267, 2);
    expect(at.point[0]).toBeCloseTo(0, 9);
    expect(at.point[1]).toBeCloseTo(at.distance, 9);
  });

  it("reads the horizon's few pixels of doubt into near and far", () => {
    const at = toGround({ u: 0.5, v: 0.6 }, view());
    expect(at.distance).toBeCloseTo(24.6336, 3);
    expect(at.near).toBeCloseTo(centreDistance(0.6, 0.5 - HORIZON_GIVE), 6);
    expect(at.far).toBeCloseTo(centreDistance(0.6, 0.5 + HORIZON_GIVE), 6);
  });

  it('reads a camera tilted down from a horizon drawn high', () => {
    const at = toGround({ u: 0.5, v: 0.6 }, view({ horizon: { v: 0.4, roll: 0 } }));
    expect(at.distance).toBeCloseTo(1.6 / Math.tan(2 * Math.atan(0.1 / F60)), 6);
    expect(at.distance).toBeCloseTo(centreDistance(0.6, 0.4), 9);
  });

  it('gives a point off the centre its bearing and its slant distance', () => {
    const at = toGround({ u: 0.75, v: 0.6 }, view());
    const across = (0.25 * ASPECT) / F60;
    expect(at.bearing).toBeCloseTo(Math.atan(across) / RAD, 6);
    expect(at.distance).toBeCloseTo(((1.6 * F60) / 0.1) * Math.hypot(1, across), 6);
    expect(toGround({ u: 0.25, v: 0.6 }, view()).bearing).toBeCloseTo(-at.bearing, 9);
  });

  it("scales with the eye's height", () => {
    const low = toGround({ u: 0.4, v: 0.7 }, view());
    const high = toGround({ u: 0.4, v: 0.7 }, view({ eyeHeight: 8 }));
    expect(high.distance / low.distance).toBeCloseTo(5, 9);
    expect(high.bearing).toBeCloseTo(low.bearing, 9);
  });

  it('widens near and far honestly with the lens range', () => {
    const known = toGround({ u: 0.7, v: 0.65 }, view());
    const normal = toGround({ u: 0.7, v: 0.65 }, view({ lens: lens(50, 85) }));
    const any = toGround({ u: 0.7, v: 0.65 }, view({ lens: ANY_LENS }));
    expect(normal.near).toBeLessThan(known.near);
    expect(normal.far).toBeGreaterThan(known.far);
    expect(any.far / any.near).toBeGreaterThan(normal.far / normal.near);
    expect(normal.near).toBeLessThan(normal.distance);
    expect(normal.distance).toBeLessThan(normal.far);
    // the lens's long end sees farther: f grows as the angle shrinks
    const narrow = toGround({ u: 0.7, v: 0.65 }, view({ lens: lens(50) }));
    const wide = toGround({ u: 0.7, v: 0.65 }, view({ lens: lens(85) }));
    expect(narrow.distance).toBeGreaterThan(wide.distance);
    expect(normal.far).toBeGreaterThanOrEqual(narrow.distance - 1e-9);
    expect(normal.near).toBeLessThanOrEqual(wide.distance + 1e-9);
    // a bearing off the centre spreads across the lens range; on it, none
    expect(normal.slack).toBeGreaterThan(1);
    expect(toGround({ u: 0.5, v: 0.65 }, view({ lens: lens(50, 85) })).slack).toBeCloseTo(0, 9);
  });

  it('widens with a horizon drawn less surely', () => {
    const sure = toGround({ u: 0.5, v: 0.56 }, view());
    const unsure = toGround({ u: 0.5, v: 0.56 }, view({ horizon: { v: 0.5, roll: 0, give: 0.02 } }));
    expect(unsure.distance).toBeCloseTo(sure.distance, 9);
    expect(unsure.far - unsure.near).toBeGreaterThan(sure.far - sure.near);
  });

  it('gives only a bearing, far, within a hair of the horizon', () => {
    const at = toGround({ u: 0.7, v: 0.5 + HORIZON_GIVE / 2 }, view());
    expect(at.at).toBe('far');
    expect(at.distance).toBeNull();
    expect(at.point).toBeNull();
    expect(at.far).toBeNull();
    expect(at.near).toBeGreaterThan(500);
    expect(at.bearing).toBeCloseTo(toGround({ u: 0.7, v: 0.8 }, view()).bearing, 0);
    // just above it, within the same hair: still far, not sky
    expect(toGround({ u: 0.5, v: 0.5 - HORIZON_GIVE / 2 }, view()).at).toBe('far');
  });

  it('gives only a bearing above the horizon', () => {
    const at = toGround({ u: 0.2, v: 0.3 }, view());
    expect(at).toMatchObject({ at: 'sky', distance: null, near: null, far: null, point: null });
    expect(at.bearing).toBeLessThan(0);
  });

  it("calls ground past the plan's reach far", () => {
    // a long lens, a pixel under the horizon: kilometres beyond the reach
    const at = toGround({ u: 0.5, v: 0.5 + 0.0035 }, view({ lens: lens(2), horizon: { v: 0.5, roll: 0, give: 0.003 } }));
    expect(at.at).toBe('far');
  });

  it("holds far to the plan's reach", () => {
    const at = toGround({ u: 0.5, v: 0.52 }, view({ lens: lens(5, 60) }));
    expect(at.at).toBe('ground');
    expect(at.far).toBeLessThanOrEqual(SHAPE_REACH);
  });

  it('says when it took the camera as level', () => {
    const at = toGround({ u: 0.5, v: 0.9 }, { aspect: ASPECT, lens: lens(60) });
    expect(at.assumed).toBe(true);
    expect(at.distance).toBeCloseTo((1.6 * F60) / 0.4, 6);
    expect(at.near).toBeCloseTo(centreDistance(0.9, 0.5 - LEVEL_GIVE), 6);
    // a point a little under the middle may well be at the horizon
    expect(toGround({ u: 0.5, v: 0.55 }, { aspect: ASPECT, lens: lens(60) }).at).toBe('far');
  });

  it('reads a rolled horizon: a point on its line is far wherever it is across', () => {
    const rolled = view({ horizon: { v: 0.5, roll: 12 } });
    expect(toGround({ u: 0.9, v: horizonAt(rolled.horizon, 0.9, ASPECT) }, rolled).at).toBe('far');
    expect(toGround({ u: 0.1, v: horizonAt(rolled.horizon, 0.1, ASPECT) + 0.1 }, rolled).at).toBe('ground');
    // the same row under the horizon on the right stands nearer than on the left, where the horizon is lower
    const right = toGround({ u: 0.8, v: 0.75 }, rolled);
    const left = toGround({ u: 0.2, v: 0.75 }, rolled);
    expect(toGround({ u: 0.2, v: 0.6 }, rolled).at).toBe('sky');
    expect(right.distance).toBeLessThan(left.distance);
  });

  it('reads a panorama linearly: the same degrees per pixel both ways', () => {
    const pano = { aspect: 4, lens: lens(180, 180, 'panorama'), horizon: level, eyeHeight: 1.6 };
    const at = toGround({ u: 0.75, v: 0.6 }, pano);
    expect(at.bearing).toBeCloseTo(45, 9);
    // 180° over 4 heights: 45° a height, so 0.1 under the horizon is 4.5° down
    expect(at.distance).toBeCloseTo(1.6 / Math.tan(4.5 * RAD), 9);
    const spread = toGround({ u: 0.75, v: 0.6 }, { ...pano, lens: lens(144, 216, 'panorama') });
    expect(spread.slack).toBeCloseTo(9, 9);
  });

  it("holds a tall panorama's ground under the feet", () => {
    const tall = { aspect: 1, lens: lens(360, 360, 'panorama'), horizon: { v: 0.1, roll: 0 }, eyeHeight: 1.6 };
    const at = toGround({ u: 0.5, v: 0.95 }, tall);
    expect(at.distance).toBeGreaterThanOrEqual(0);
    expect(at.distance).toBeLessThan(1e-9);
  });
});

describe('a point of the plan on the photo', () => {
  const grid = [];
  for (const u of [0.05, 0.3, 0.5, 0.71, 0.95]) for (const v of [0.58, 0.7, 0.93]) grid.push([u, v]);

  it.each([
    ['a level photo', view()],
    ['a tilted, rolled photo through an unsure lens', view({ horizon: { v: 0.42, roll: -8 }, lens: lens(50, 85), eyeHeight: 2.5 })],
    ['a portrait photo', view({ aspect: 9 / 16, horizon: { v: 0.47, roll: 4 }, lens: lens(40) })],
    ['a rolled panorama', { aspect: 3.5, lens: lens(160, 240, 'panorama'), horizon: { v: 0.45, roll: 6 }, eyeHeight: 1.6 }],
  ])('comes back where it was drawn: %s', (_, seen) => {
    for (const [u, v] of grid) {
      const at = toGround({ u, v }, seen);
      if (at.at !== 'ground') continue;
      const back = toPhoto(at.point, seen);
      expect(back.visible).toBe(true);
      expect(back.inFrame).toBe(true);
      expect(back.u).toBeCloseTo(u, 9);
      expect(back.v).toBeCloseTo(v, 9);
    }
  });

  it("is not seen behind a photo's lens, nor in the frame off to its side", () => {
    expect(toPhoto([0, -30], view())).toMatchObject({ visible: false, inFrame: false });
    const aside = toPhoto([100, 10], view());
    expect(aside.visible).toBe(true);
    expect(aside.inFrame).toBe(false);
    expect(aside.u).toBeGreaterThan(1);
  });

  it('is seen all round on a panorama of the whole turn', () => {
    const pano = { aspect: 6, lens: lens(360, 360, 'panorama'), horizon: level, eyeHeight: 1.6 };
    const behind = toPhoto([1, -40], pano);
    expect(behind.visible).toBe(true);
    expect(behind.u).toBeGreaterThan(0.99);
  });

  it('puts the ground farther up the photo, toward the horizon', () => {
    expect(toPhoto([0, 10], view()).v).toBeGreaterThan(toPhoto([0, 100], view()).v);
    expect(toPhoto([0, 10_000], view()).v).toBeCloseTo(0.5, 3);
  });
});

describe("the plan's drawings on the photo", () => {
  it('draws an outline ahead whole and closed', () => {
    const square = { kind: 'polygon', points: [[-5, 20], [5, 20], [5, 30], [-5, 30]] };
    const { pieces, inView } = shapeOnPhoto(square, view());
    expect(inView).toBe(true);
    expect(pieces).toHaveLength(1);
    expect(pieces[0].closed).toBe(true);
    expect(pieces[0].points).toHaveLength(4);
    expect(pieces[0].points[0][0]).toBeCloseTo(toPhoto([-5, 20], view()).u, 9);
  });

  it('cuts a line that runs behind the lens where it crosses the near plane', () => {
    const road = { kind: 'line', points: [[2, -50], [2, 50]] };
    const { pieces } = shapeOnPhoto(road, view());
    expect(pieces).toHaveLength(1);
    expect(pieces[0].closed).toBe(false);
    expect(pieces[0].points).toHaveLength(2);
    expect(pieces[0].points[1][1]).toBeCloseTo(toPhoto([2, 50], view()).v, 9);
    // the cut end lies far below the frame, where the ground meets the lens's near plane
    expect(pieces[0].points[0][1]).toBeGreaterThan(1);
  });

  it('breaks a line that goes behind and comes back', () => {
    const line = { kind: 'line', points: [[-10, 20], [-10, -20], [10, -20], [10, 20]] };
    expect(shapeOnPhoto(line, view()).pieces).toHaveLength(2);
  });

  it('keeps an outline cut by the lens closed', () => {
    const field = { kind: 'polygon', points: [[-20, -20], [20, -20], [20, 40], [-20, 40]] };
    const { pieces } = shapeOnPhoto(field, view());
    expect(pieces).toHaveLength(1);
    expect(pieces[0].closed).toBe(true);
    expect(pieces[0].points.length).toBeGreaterThanOrEqual(4);
  });

  it('shows nothing of a shape wholly behind', () => {
    expect(shapeOnPhoto({ kind: 'polygon', points: [[-5, -20], [5, -20], [0, -30]] }, view())).toEqual({ pieces: [], inView: false });
    expect(shapeOnPhoto({ kind: 'point', points: [[0, -20]] }, view())).toEqual({ pieces: [], inView: false });
  });

  it('draws a point where it falls', () => {
    const { pieces, inView } = shapeOnPhoto({ kind: 'point', points: [[3, 40]] }, view());
    expect(inView).toBe(true);
    expect(pieces[0].points[0][0]).toBeCloseTo(toPhoto([3, 40], view()).u, 9);
  });

  it('says a shape off the frame is out of view', () => {
    expect(shapeOnPhoto({ kind: 'line', points: [[200, 10], [300, 20]] }, view()).inView).toBe(false);
  });

  it('bends a straight side on a panorama and breaks it at the seam behind', () => {
    const pano = { aspect: 6, lens: lens(360, 360, 'panorama'), horizon: level, eyeHeight: 1.6 };
    const across = shapeOnPhoto({ kind: 'line', points: [[-30, 10], [30, 10]] }, pano);
    expect(across.pieces).toHaveLength(1);
    expect(across.pieces[0].points.length).toBeGreaterThan(10);
    const behind = shapeOnPhoto({ kind: 'line', points: [[-30, -10], [30, -10]] }, pano);
    expect(behind.pieces).toHaveLength(2);
    const ring = shapeOnPhoto({ kind: 'polygon', points: [[-5, 20], [5, 20], [5, 30], [-5, 30]] }, pano);
    expect(ring.pieces).toHaveLength(1);
    expect(ring.pieces[0].closed).toBe(true);
  });
});

describe('a trace laid on the ground', () => {
  it('lays a line below the horizon point by point', () => {
    const [line] = groundTrace([[0.5, 0.9], [0.5, 0.6]], view());
    expect(line).toHaveLength(2);
    expect(line[1][1]).toBeCloseTo(toGround({ u: 0.5, v: 0.6 }, view()).distance, 9);
  });

  it('cuts a line where it climbs to the horizon, its give below it', () => {
    const [line] = groundTrace([[0.5, 0.9], [0.5, 0.3]], view());
    expect(line).toHaveLength(2);
    const end = toPhoto(line[1], view());
    expect(end.v).toBeCloseTo(0.5 + HORIZON_GIVE, 9);
  });

  it('gives nothing for a line all above the horizon', () => {
    expect(groundTrace([[0.2, 0.3], [0.8, 0.2]], view())).toEqual([]);
  });

  it('gives the longest piece first when a line dips under the horizon twice', () => {
    const pieces = groundTrace([[0.1, 0.55], [0.2, 0.3], [0.5, 0.95], [0.9, 0.3]], view());
    expect(pieces.length).toBe(2);
  });

  it('cuts an outline across the horizon into the ground it covers', () => {
    const [ring] = groundTrace([[0.3, 0.4], [0.7, 0.4], [0.7, 0.8], [0.3, 0.8]], view(), { closed: true });
    expect(ring).toHaveLength(4);
    for (const p of ring) expect(Math.hypot(...p)).toBeLessThanOrEqual(SHAPE_REACH);
    expect(groundTrace([[0.3, 0.1], [0.7, 0.1], [0.5, 0.3]], view(), { closed: true })).toEqual([]);
  });

  it("holds what is laid within the plan's reach", () => {
    const [line] = groundTrace([[0.5, 0.9], [0.5, 0.5035]], view({ lens: lens(1.5), horizon: { v: 0.5, roll: 0, give: 0.0001 } }));
    expect(Math.hypot(...line[1])).toBeLessThanOrEqual(SHAPE_REACH + 1e-6);
  });

  it("asks a give that grows with the lens's doubt", () => {
    const trace = [[0.4, 0.9], [0.45, 0.7], [0.5, 0.6]];
    const known = groundGive(trace, view());
    const any = groundGive(trace, view({ lens: ANY_LENS }));
    expect(known.distance).toBeLessThan(1.2);
    expect(any.distance).toBeGreaterThan(5);
    expect(any.angle).toBeGreaterThan(known.angle);
    expect(known.angle).toBeGreaterThanOrEqual(1);
    expect(groundGive([[0.5, 0.2]], view())).toBeNull();
  });
});

describe('the horizon', () => {
  it('reads a level line drawn along it', () => {
    expect(horizonFromLine([0.1, 0.45], [0.9, 0.45])).toEqual({ horizon: { v: 0.45, roll: 0, give: HORIZON_GIVE }, note: null });
  });

  it('reads a rolled line, either way round: rising to the right is a positive roll', () => {
    const a = horizonFromLine([0.1, 0.5], [0.9, 0.4], 1);
    const b = horizonFromLine([0.9, 0.4], [0.1, 0.5], 1);
    expect(a.horizon.roll).toBeCloseTo(Math.atan(0.1 / 0.8) / RAD, 9);
    expect(a.horizon.v).toBeCloseTo(0.45, 9);
    expect(b.horizon.roll).toBeCloseTo(a.horizon.roll, 9);
    expect(b.horizon.v).toBeCloseTo(a.horizon.v, 9);
    expect(horizonAt(a.horizon, 0.1, 1)).toBeCloseTo(0.5, 9);
  });

  it('refuses a line too short or too steep, and says why', () => {
    expect(horizonFromLine([0.5, 0.5], [0.505, 0.5])).toEqual({ horizon: null, note: 'short' });
    expect(horizonFromLine([0.5, 0.2], [0.55, 0.8])).toEqual({ horizon: null, note: 'steep' });
    expect(HORIZON_NOTES.short).toBeTruthy();
    expect(HORIZON_NOTES.steep).toBeTruthy();
  });

  it("finds the row where a road's two edges meet", () => {
    const met = horizonFromEdges([[0.2, 1], [0.45, 0.55]], [[0.8, 1], [0.55, 0.55]]);
    expect(met.note).toBeNull();
    expect(met.vanishing.u).toBeCloseTo(0.5, 9);
    expect(met.vanishing.v).toBeCloseTo(0.46, 9);
    expect(met.horizon.v).toBeCloseTo(0.46, 9);
    expect(met.horizon.roll).toBe(0);
    expect(met.horizon.give).toBeGreaterThanOrEqual(HORIZON_GIVE);
  });

  it('reads the edges from strokes of many points', () => {
    const edge = (from, to) => Array.from({ length: 11 }, (_, i) => [from[0] + ((to[0] - from[0]) * i) / 10, from[1] + ((to[1] - from[1]) * i) / 10]);
    const met = horizonFromEdges(edge([0.1, 0.95], [0.35, 0.6]), edge([0.7, 0.95], [0.48, 0.6]));
    expect(met.horizon).not.toBeNull();
    expect(horizonAt(met.horizon, met.vanishing.u, ASPECT)).toBeCloseTo(met.vanishing.v, 9);
  });

  it('carries a drawn roll through the vanishing point', () => {
    const met = horizonFromEdges([[0.2, 1], [0.45, 0.55]], [[0.8, 1], [0.55, 0.55]], ASPECT, { roll: 5 });
    expect(met.horizon.roll).toBe(5);
    // the horizon passes through the vanishing point, here on the centre column
    expect(horizonAt(met.horizon, met.vanishing.u, ASPECT)).toBeCloseTo(met.vanishing.v, 9);
    const aside = horizonFromEdges([[0.3, 1], [0.6, 0.55]], [[0.9, 1], [0.7, 0.55]], ASPECT, { roll: 5 });
    expect(horizonAt(aside.horizon, aside.vanishing.u, ASPECT)).toBeCloseTo(aside.vanishing.v, 9);
  });

  it('gives short edges more give than long ones', () => {
    const long = horizonFromEdges([[0.1, 1], [0.4, 0.6]], [[0.9, 1], [0.6, 0.6]]);
    const short = horizonFromEdges([[0.36, 0.66], [0.4, 0.6]], [[0.64, 0.66], [0.6, 0.6]]);
    expect(short.horizon.give).toBeGreaterThan(long.horizon.give);
  });

  it('refuses parallel edges', () => {
    expect(horizonFromEdges([[0.3, 1], [0.3, 0.5]], [[0.7, 1], [0.7, 0.5]])).toMatchObject({ horizon: null, note: 'parallel' });
    // nearly parallel: they meet so far off that nothing can be read from it
    expect(horizonFromEdges([[0.3, 1], [0.3, 0.5]], [[0.7, 1], [0.699, 0.5]]).horizon).toBeNull();
  });

  it('refuses edges that spread going up, and edges that cross where drawn', () => {
    expect(horizonFromEdges([[0.45, 1], [0.2, 0.5]], [[0.55, 1], [0.8, 0.5]]).note).toBe('below');
    expect(horizonFromEdges([[0.2, 1], [0.8, 0.5]], [[0.8, 1], [0.2, 0.5]]).note).toBe('crossed');
  });

  it('keeps a horizon above the frame and says so', () => {
    // a camera looking down: the edges meet above the top of the photo
    const met = horizonFromEdges([[0.3, 1], [0.45, 0.2]], [[0.7, 1], [0.55, 0.2]]);
    expect(met.note).toBe('above');
    expect(met.horizon.v).toBeLessThan(0);
    const at = toGround({ u: 0.5, v: 0.5 }, view({ horizon: met.horizon }));
    expect(at.at).toBe('ground');
  });

  it('refuses edges too short to read', () => {
    expect(horizonFromEdges([[0.3, 1], [0.3, 0.995]], [[0.7, 1], [0.6, 0.5]]).note).toBe('short');
    expect(horizonFromEdges([[0.3, 1]], [[0.7, 1], [0.6, 0.5]]).note).toBe('short');
  });

  it('takes the row from the edges and the roll from the line', () => {
    const both = horizonFrom({ line: [[0.1, 0.5], [0.9, 0.45]], edges: [[[0.2, 1], [0.45, 0.55]], [[0.8, 1], [0.55, 0.55]]] });
    const line = horizonFromLine([0.1, 0.5], [0.9, 0.45]);
    expect(both.horizon.roll).toBeCloseTo(line.horizon.roll, 9);
    expect(both.horizon.v).toBeCloseTo(0.46, 9);
  });

  it('falls back on the line when the edges say nothing, keeping their note', () => {
    const out = horizonFrom({ line: [[0.1, 0.5], [0.9, 0.5]], edges: [[[0.3, 1], [0.3, 0.5]], [[0.7, 1], [0.7, 0.5]]] });
    expect(out.horizon.v).toBeCloseTo(0.5, 9);
    expect(out.note).toBe('parallel');
  });

  it('reads edges alone, a line alone, or nothing', () => {
    expect(horizonFrom({ edges: [[[0.2, 1], [0.45, 0.55]], [[0.8, 1], [0.55, 0.55]]] }).horizon.v).toBeCloseTo(0.46, 9);
    expect(horizonFrom({ line: [[0.1, 0.4], [0.9, 0.4]] }).horizon.v).toBeCloseTo(0.4, 9);
    expect(horizonFrom({})).toEqual({ horizon: null, note: null });
    expect(horizonFrom()).toEqual({ horizon: null, note: null });
  });
});
