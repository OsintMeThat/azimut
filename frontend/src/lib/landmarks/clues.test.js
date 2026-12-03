import { describe, expect, it } from 'vitest';
import {
  alongRay,
  anchorOf,
  BAND_RADIUS,
  bandAt,
  BANDS,
  bearingOf,
  bearingText,
  canBeSure,
  clueAngles,
  clueDirection,
  clueFromJson,
  clueJson,
  clueRadius,
  fileLens,
  cluesFromJson,
  cluesText,
  fovRange,
  KINDS,
  kindOf,
  localScale,
  MAX_CLUES,
  neededKinds,
  newClue,
  nextClueId,
  planMetres,
  planPoint,
  planRadius,
  PLAN_FLOOR,
  PLAN_REACH,
  SHAPE_REACH,
  SLACK_MAX,
  roughDistance,
  shapeDrawn,
  shapeMetres,
  shapeOnPlan,
  SIDES,
  snapped,
  whereText,
} from './clues.js';
import { photoOffset } from '../horizon/find.js';
import { KIND_COLOURS } from './laid.js';
import { zoomWithin } from '../horizon/hints.js';

const near = (a, b, eps = 1e-6) => Math.abs(a - b) < eps;

describe('the kinds', () => {
  it('are the engine’s eight, each with a label, a colour and a glyph', () => {
    expect(KINDS.map((kind) => kind.id)).toEqual(['road', 'rail', 'water', 'buildings', 'trees', 'field', 'worship', 'tower']);
    for (const kind of KINDS) {
      expect(kind.label).toBeTruthy();
      expect(kind.title).toBeTruthy();
      expect(kind.colour).toMatch(/^#[0-9a-f]{6}$/i);
      expect(kind.glyph).toMatch(/^M/);
    }
    expect(new Set(KINDS.map((kind) => kind.colour)).size).toBe(KINDS.length);
  });

  it('wear the same colour on the photo, the plan and the map', () => {
    expect(Object.fromEntries(KINDS.map((kind) => [kind.id, kind.colour]))).toEqual(KIND_COLOURS);
  });

  it('give an outline to buildings and fields, a line to roads and water, nothing to the rest', () => {
    expect(KINDS.filter((kind) => kind.shape === 'polygon').map((kind) => kind.id)).toEqual(['buildings', 'field']);
    expect(KINDS.filter((kind) => kind.shape === 'line').map((kind) => kind.id)).toEqual(['road', 'water']);
    expect(kindOf('nope')).toBeNull();
  });

  it('offer sure only where the map is near complete: water', () => {
    expect(KINDS.filter((kind) => canBeSure(kind.id)).map((kind) => kind.id)).toEqual(['water']);
  });

  it('keep the engine’s bands and sides', () => {
    expect(BANDS.map((band) => [band.id, band.range])).toEqual([
      ['near', [0, 300]],
      ['mid', [300, 2000]],
      ['far', [2000, 8000]],
    ]);
    expect(Object.fromEntries(SIDES.map((side) => [side.id, side.wedge]))).toEqual({ left: [-135, -45], right: [45, 135], behind: [135, 225] });
  });
});

describe('a bearing from a click', () => {
  it('reads the middle as ahead and the edges as half the lens', () => {
    expect(bearingOf(0.5, 60)).toBe(0);
    expect(near(bearingOf(1, 60), 30)).toBe(true);
    expect(near(bearingOf(0, 60), -30)).toBe(true);
  });

  it('reads through the lens as Find does a pair of clicks, rectilinear', () => {
    for (const u of [0.1, 0.33, 0.8, 0.97]) {
      expect(near(bearingOf(u, 66), photoOffset({ u: 0.5, v: 0 }, { u, v: 0 }, { fov: 66 }))).toBe(true);
    }
  });

  it('takes the middle of the bearings at both ends of the lens, and half their spread plus a degree as slack', () => {
    const fov = { min: 50, max: 85 };
    const { bearing, slack } = clueAngles(0.9, fov);
    const a = bearingOf(0.9, 50);
    const b = bearingOf(0.9, 85);
    expect(near(bearing, (a + b) / 2)).toBe(true);
    expect(near(slack, (b - a) / 2 + 1)).toBe(true);
    // the centre line is the same through any lens: only the click's own degree remains
    expect(clueAngles(0.5, fov)).toEqual({ bearing: 0, slack: 1 });
  });

  it('widens with an unsure lens and tightens with a known one', () => {
    const any = clueAngles(0.85, fovRange({ zoom: [] }));
    const one = clueAngles(0.85, fovRange({ zoom: ['normal'] }));
    const file = clueAngles(0.85, fovRange({ zoom: [], file: true }, { file: { projection: 'camera', fov: 66 } }));
    expect(any.slack).toBeGreaterThan(one.slack);
    expect(one.slack).toBeGreaterThan(file.slack);
    expect(file.slack).toBeLessThan(2);
  });

  it('reads the lens from the zoom words for the picture’s shape, or from the file when kept', () => {
    const [min, max] = zoomWithin(['zoomed'], 4 / 3);
    expect(fovRange({ zoom: ['zoomed'] }, { aspect: 4 / 3 })).toEqual({ min, max, projection: 'camera' });
    // portrait: the same words, narrower across
    expect(fovRange({ zoom: ['normal'] }, { aspect: 9 / 16 }).max).toBeLessThan(fovRange({ zoom: ['normal'] }, { aspect: 16 / 9 }).max);
    expect(fovRange({ zoom: ['normal'], file: true }, { file: { projection: 'camera', fov: 70 } })).toEqual({ min: 68.6, max: 71.4, projection: 'camera' });
    // the file said nothing: the words stand
    expect(fovRange({ zoom: ['normal'], file: true }, { file: null })).toEqual(fovRange({ zoom: ['normal'] }));
  });

  it('reads a panorama Azimut stitched as Find does, the same degrees all along, its span give or take a fifth', () => {
    const said = fileLens({ panorama: { degrees: 150 }, focal35_mm: 26 }, 67);
    expect(said).toEqual({ projection: 'panorama', fov: 150 });
    expect(fileLens({ focal35_mm: 26 }, 67)).toEqual({ projection: 'camera', fov: 67 });
    expect(fileLens({}, null)).toBeNull();
    const fov = fovRange({ zoom: [], file: true }, { file: said });
    expect(fov).toEqual({ min: 120, max: 180, projection: 'panorama' });
    // a quarter across is a quarter of the span left, not a lens's bent reading
    expect(bearingOf(0.25, 150, 'panorama')).toBeCloseTo(-37.5);
    expect(bearingOf(0.25, 150, 'panorama')).toBeCloseTo(photoOffset({ u: 0.5, v: 0 }, { u: 0.25, v: 0 }, { fov: 150, projection: 'panorama' }));
    const { bearing, slack } = clueAngles(0.25, fov);
    expect(bearing).toBeCloseTo(-37.5);
    expect(slack).toBeCloseTo(8.5);
    // the whole turn reaches behind the camera, inside what the routes take
    expect(clueAngles(0, fovRange({ file: true }, { file: { projection: 'panorama', fov: 360 } })).bearing).toBeGreaterThanOrEqual(-180);
  });

  it('never sends more slack than the routes take', () => {
    expect(clueAngles(1, { min: 1, max: 179, projection: 'camera' }).slack).toBe(SLACK_MAX);
  });

  it('says where a clue stands in words', () => {
    expect(bearingText(-12.4)).toBe('12° left');
    expect(bearingText(8.6)).toBe('9° right');
    expect(bearingText(0.3)).toBe('ahead');
    const fov = { min: 60, max: 60 };
    expect(whereText({ click: { u: 0.5, v: 0.5 } }, fov)).toBe('ahead ±1°');
    expect(whereText({ side: 'behind' }, fov)).toBe('off the frame, behind');
  });
});

describe('the plan', () => {
  it('lays each band over a third of the radius, past 8 km on to the engine’s reach', () => {
    expect(planRadius(0)).toBe(0);
    expect(near(planRadius(300), 1 / 3)).toBe(true);
    expect(near(planRadius(2000), 2 / 3)).toBe(true);
    expect(near(planRadius(8000), 1)).toBe(true);
    expect(near(planRadius(15000), 1.25)).toBe(true);
    expect(near(planRadius(99999), 1.25)).toBe(true);
    for (const m of [10, 150, 299, 750, 1999, 4000, 12000]) expect(near(planMetres(planRadius(m)), m, 1e-6)).toBe(true);
  });

  it('rests a dot in the middle of its band, or at its measured distance', () => {
    expect(clueRadius({ band: 'near' })).toBe(BAND_RADIUS.near);
    expect(clueRadius({ band: 'far' })).toBe(BAND_RADIUS.far);
    expect(clueRadius({ band: 'mid', distance_m: 2000 })).toBeCloseTo(2 / 3);
    // past the plan's edge: drawn there, sent where it was measured
    expect(clueRadius({ band: 'mid', distance_m: 15000 })).toBeCloseTo(1.25);
    expect(bandAt(planMetres(BAND_RADIUS.near))).toBe('near');
    expect(bandAt(planMetres(BAND_RADIUS.mid))).toBe('mid');
    expect(bandAt(planMetres(BAND_RADIUS.far))).toBe('far');
  });

  it('slides a dot along its own ray only, and snaps it to the band it is let go in', () => {
    // a pointer off to the side of a ray straight ahead counts only for how far along it lies
    expect(alongRay({ x: 0.4, y: 0.5 }, 0)).toBeCloseTo(0.5);
    expect(alongRay({ x: 0.5, y: 0 }, 90)).toBeCloseTo(0.5);
    expect(alongRay({ x: 0, y: -1 }, 0)).toBe(PLAN_FLOOR);
    expect(alongRay({ x: 0, y: 5 }, 0)).toBe(PLAN_REACH);
    expect(snapped(0.2)).toEqual({ band: 'near', distance_m: null });
    expect(snapped(0.5)).toEqual({ band: 'mid', distance_m: null });
    expect(snapped(0.9)).toEqual({ band: 'far', distance_m: null });
  });

  it('points a clue at its bearing, a thing off the frame at the middle of its side', () => {
    const fov = { min: 60, max: 60 };
    expect(clueDirection({ click: { u: 1, v: 0.5 } }, fov)).toBeCloseTo(30);
    expect(clueDirection({ side: 'left' }, fov)).toBe(-90);
    expect(clueDirection({ side: 'behind' }, fov)).toBe(180);
    const p = planPoint(90, 0.5);
    expect(p.x).toBeCloseTo(0.5);
    expect(p.y).toBeCloseTo(0);
  });

  it('sizes an outline by the plan’s scale about its dot', () => {
    expect(localScale(0.1)).toBeCloseTo(900);
    expect(localScale(0.5)).toBeCloseTo(5100);
    expect(localScale(0.9)).toBeCloseTo(18000);
  });
});

describe('shapes', () => {
  const anchor = { direction: 0, radius: BAND_RADIUS.mid };

  it('turns an outline about its dot into metres in the eye’s frame, and back', () => {
    const drawn = { kind: 'polygon', points: [[-0.01, -0.01], [0.01, -0.01], [0.01, 0.01], [-0.01, 0.01]] };
    const metres = shapeMetres(drawn, anchor);
    expect(metres.kind).toBe('polygon');
    // straight ahead, at the middle of the mid band (1150 m), 102 m across
    const xs = metres.points.map(([x]) => x);
    const ys = metres.points.map(([, y]) => y);
    expect(Math.max(...xs) - Math.min(...xs)).toBeCloseTo(102, 0);
    expect((Math.max(...ys) + Math.min(...ys)) / 2).toBeCloseTo(1150, 0);
    const back = shapeOnPlan(metres, anchor);
    back.points.forEach(([x, y], i) => {
      expect(x).toBeCloseTo(drawn.points[i][0], 3);
      expect(y).toBeCloseTo(drawn.points[i][1], 3);
    });
  });

  it('reads a line point by point through the rings, so it keeps its place whatever the dot', () => {
    const drawn = { kind: 'line', points: [[-0.5, 1 / 3], [0, 2 / 3]] };
    const metres = shapeMetres(drawn, anchor);
    expect(metres.points[1]).toEqual([0, 2000]);
    expect(Math.hypot(...metres.points[0])).toBeGreaterThan(300);
    const back = shapeOnPlan(metres, { direction: 40, radius: 0.9 });
    back.points.forEach(([x, y], i) => {
      expect(x).toBeCloseTo(drawn.points[i][0], 3);
      expect(y).toBeCloseTo(drawn.points[i][1], 3);
    });
  });

  it('stands about a dot measured far out, and stays within the reach the routes take', () => {
    const fov = { min: 60, max: 60, projection: 'camera' };
    const clue = { ...newClue([], 'buildings', { click: { u: 0.5, v: 0.5 } }), distance_m: 15000, shape: { kind: 'polygon', points: [[-0.01, -0.01], [0.01, -0.01], [0, 0.01]] } };
    const json = clueJson(clue, fov);
    const ys = json.shape.points.map(([, y]) => y);
    // centred on the 15 km measured, not on the plan's edge
    expect((Math.max(...ys) + Math.min(...ys)) / 2).toBeCloseTo(15000, -2);
    const wide = clueJson({ ...clue, shape: { kind: 'polygon', points: [[-0.5, 0], [0.5, 0], [0, 0.5]] } }, fov);
    for (const [x, y] of wide.shape.points) {
      expect(Math.abs(x)).toBeLessThanOrEqual(SHAPE_REACH);
      expect(Math.abs(y)).toBeLessThanOrEqual(SHAPE_REACH);
    }
  });

  it('is nothing until it is whole: an outline of three points, a line of two', () => {
    expect(shapeMetres(null, anchor)).toBeNull();
    expect(shapeMetres({ kind: 'line', points: [[0, 0.1]] }, anchor)).toBeNull();
    expect(shapeMetres({ kind: 'polygon', points: [[0, 0], [0.1, 0]] }, anchor)).toBeNull();
    expect(shapeDrawn({ kind: 'line', points: [[0, 0.1], [0.2, 0.3]] })).toBe(true);
    expect(shapeDrawn({ kind: 'polygon', points: [[0, 0], [0.1, 0], [0.1, 0.1]] })).toBe(true);
  });
});

describe('clues', () => {
  it('number themselves one past the highest', () => {
    expect(nextClueId([])).toBe('c1');
    expect(nextClueId([{ id: 'c1' }, { id: 'c7' }, { id: 'x' }])).toBe('c8');
  });

  it('start in the mid band, seen, not sure, on the photo or off it', () => {
    const one = newClue([], 'worship', { click: { u: 0.42123456, v: 0.7 } });
    expect(one).toEqual({ id: 'c1', kind: 'worship', click: { u: 0.4212, v: 0.7 }, side: null, band: 'mid', distance_m: null, seen: true, sure: false, shape: null });
    const off = newClue([one], 'water', { side: 'left' });
    expect(off.click).toBeNull();
    expect(off.side).toBe('left');
  });

  it('name the kinds to load, every kind while there is none', () => {
    expect(neededKinds([])).toHaveLength(8);
    expect(neededKinds([{ kind: 'tower' }, { kind: 'road' }, { kind: 'tower' }])).toEqual(['road', 'tower']);
  });

  it('go to the API as the plan’s Clue JSON', () => {
    const fov = { min: 60, max: 60 };
    const clue = { ...newClue([], 'worship', { click: { u: 0.25, v: 0.71 } }), band: 'far' };
    const json = clueJson(clue, fov);
    expect(json).toEqual({
      id: 'c1',
      kind: 'worship',
      bearing: expect.any(Number),
      slack: 1,
      side: null,
      band: 'far',
      distance_m: null,
      seen: true,
      sure: false,
      shape: null,
      click: { u: 0.25, v: 0.71 },
    });
    expect(json.bearing).toBeCloseTo(bearingOf(0.25, 60), 2);
  });

  it('send a thing off the frame with its side and no bearing, and sure only for water', () => {
    const fov = { min: 60, max: 60 };
    const off = clueJson({ ...newClue([], 'road', { side: 'behind' }), sure: true, seen: false }, fov);
    expect(off).toMatchObject({ bearing: null, slack: 3, side: 'behind', click: null, seen: false, sure: false });
    expect(clueJson({ ...newClue([], 'water', { side: 'left' }), sure: true }, fov).sure).toBe(true);
  });

  it('send a measured distance with the band it falls in', () => {
    const fov = { min: 60, max: 60 };
    const json = clueJson({ ...newClue([], 'tower', { click: { u: 0.5, v: 0.5 } }), band: 'near', distance_m: 640.4 }, fov);
    expect(json).toMatchObject({ band: 'mid', distance_m: 640 });
    expect(clueJson({ ...newClue([], 'tower', { click: { u: 0.5, v: 0.5 } }), distance_m: 99999 }, fov).distance_m).toBe(15000);
  });

  it('come back from the JSON as they went, shapes included', () => {
    const fov = { min: 50, max: 85 };
    const clues = [
      { ...newClue([], 'buildings', { click: { u: 0.3, v: 0.6 } }), band: 'near', shape: { kind: 'polygon', points: [[0, 0], [0.05, 0], [0.05, 0.04]] } },
      { ...newClue([{ id: 'c1' }], 'road', { click: { u: 0.7, v: 0.8 } }), shape: { kind: 'line', points: [[0.1, 0.2], [0.3, 0.6]] } },
      { ...newClue([{ id: 'c2' }], 'water', { side: 'right' }), sure: true, seen: false },
    ];
    const back = cluesFromJson(clues.map((clue) => clueJson(clue, fov)), fov);
    expect(back).toHaveLength(3);
    back.forEach((clue, i) => {
      expect({ ...clue, shape: null }).toEqual({ ...clues[i], shape: null });
      if (clues[i].shape) {
        clue.shape.points.forEach(([x, y], k) => {
          expect(x).toBeCloseTo(clues[i].shape.points[k][0], 3);
          expect(y).toBeCloseTo(clues[i].shape.points[k][1], 3);
        });
      }
    });
    expect(anchorOf(back[0], fov).radius).toBe(BAND_RADIUS.near);
  });

  it('leave out what is not a clue, and give each one an id of its own', () => {
    expect(clueFromJson({ kind: 'castle', click: { u: 0.5 } }, { min: 60, max: 60 })).toBeNull();
    expect(clueFromJson({ kind: 'road' }, { min: 60, max: 60 })).toBeNull();
    const back = cluesFromJson(
      [
        { id: 'c1', kind: 'road', click: { u: 0.1, v: 0.1 } },
        { id: 'c1', kind: 'rail', click: { u: 0.2, v: 0.2 } },
        { kind: 'nope' },
      ],
      { min: 60, max: 60 }
    );
    expect(back.map((clue) => clue.id)).toEqual(['c1', 'c2']);
    expect(cluesFromJson(Array.from({ length: 40 }, () => ({ kind: 'road', click: { u: 0.5, v: 0.5 } })), { min: 60, max: 60 })).toHaveLength(MAX_CLUES);
  });

  it('say themselves in a line', () => {
    expect(cluesText([])).toBe('');
    expect(cluesText([{ kind: 'road' }])).toBe('1 clue');
    expect(cluesText([{ kind: 'road' }, { kind: 'water', side: 'left', seen: false }])).toBe('2 clues · 1 off the frame · 1 none that way');
  });

  it('say a distance roughly', () => {
    expect(roughDistance(643)).toBe('≈ 640 m');
    expect(roughDistance(1150)).toBe('≈ 1.2 km');
    expect(roughDistance(12_400)).toBe('≈ 12 km');
    expect(roughDistance(NaN)).toBe('');
    expect(roughDistance(2000, 'imperial')).toBe('≈ 1.24 mi');
  });
});
