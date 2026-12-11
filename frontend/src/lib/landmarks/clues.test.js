import { describe, expect, it } from 'vitest';
import {
  alongRay,
  BAND_METRES,
  bandAt,
  BANDS,
  bearingOf,
  bearingText,
  canBeSure,
  clueAngles,
  clueDirection,
  clueFromJson,
  GROUND_KINDS,
  clueJson,
  clueMetres,
  fileLens,
  cluesText,
  followDot,
  fovRange,
  GIVE_SENT,
  isDrawn,
  KINDS,
  kindOf,
  neededKinds,
  newClue,
  NONE_OF,
  noneOf,
  nextClueId,
  pointAt,
  RAY_FLOOR,
  RAY_REACH,
  SHAPE_REACH,
  SLACK_MAX,
  roughDistance,
  SIDES,
  snapped,
  whereText,
} from './clues.js';
import { photoOffset } from '../horizon/find.js';
import { KIND_COLOURS } from './laid.js';
import { cleanItem } from './together.js';
import { zoomWithin } from '../horizon/hints.js';

const near = (a, b, eps = 1e-6) => Math.abs(a - b) < eps;

describe('the kinds', () => {
  it('are the engine’s eight, each with a label, a colour and a glyph, and a vehicle and nothing here traced from above only', () => {
    expect(KINDS.map((kind) => kind.id)).toEqual(['road', 'rail', 'water', 'buildings', 'trees', 'field', 'worship', 'tower', 'vehicle', 'empty']);
    expect(GROUND_KINDS.map((kind) => kind.id)).toEqual(['road', 'rail', 'water', 'buildings', 'trees', 'field', 'worship', 'tower']);
    expect(kindOf('vehicle')).toMatchObject({ label: 'Vehicle', title: 'A car, a pickup or a lorry: gives the scale only', above: true });
    // never loaded, never a clue from the ground or a pattern's thing
    expect(neededKinds([])).not.toContain('vehicle');
    expect(neededKinds([{ kind: 'vehicle' }, { kind: 'road' }])).toEqual(['road']);
    expect(kindOf('empty')).toMatchObject({ label: 'Nothing here', above: true });
    expect(neededKinds([{ kind: 'empty' }, { kind: 'road' }])).toEqual(['road']);
    // an empty outline rules out buildings unless it says roads, or both
    expect([noneOf('buildings'), noneOf('roads'), noneOf('both'), noneOf(undefined)].map((one) => one.kinds)).toEqual([['buildings'], ['road'], ['buildings', 'road'], ['buildings']]);
    expect(NONE_OF.map((one) => one.label)).toEqual(['No building here', 'No road here', 'Nothing here']);
    expect(clueFromJson({ id: 'c1', kind: 'vehicle', how: 'click', band: 'near', click: { u: 0.5, v: 0.6 } })).toBeNull();
    expect(cleanItem({ kind: 'vehicle' }, [])).toBeNull();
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

  it('are found by id, and nothing else is one', () => {
    expect(kindOf('road').label).toBe('Road');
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
      ['any', [30, 15000]],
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

describe('distances on the plan', () => {
  it('rests a dot in the middle of its band, or at its measured distance', () => {
    expect(clueMetres({ band: 'near' })).toBe(BAND_METRES.near);
    expect(clueMetres({ band: 'far' })).toBe(BAND_METRES.far);
    expect(clueMetres({ band: 'mid', distance_m: 2000 })).toBe(2000);
    expect(clueMetres({ band: 'nope' })).toBe(BAND_METRES.mid);
    for (const band of BANDS.filter((one) => one.id !== 'any')) expect(bandAt(BAND_METRES[band.id])).toBe(band.id);
    // a distance not known rests where a mid one would, its wedge the whole ray
    expect(clueMetres({ band: 'any' })).toBe(BAND_METRES.mid);
    expect(clueFromJson({ id: 'c1', kind: 'tower', how: 'click', band: 'any', click: { u: 0.5, v: 0.4 } }).band).toBe('any');
  });

  it('slides a dot along its own ray only, held to the plan, and snaps it to the band it is let go in', () => {
    // a pointer off to the side of a ray straight ahead counts only for how far along it lies
    expect(alongRay({ x: 400, y: 500 }, 0)).toBeCloseTo(500);
    expect(alongRay({ x: 500, y: 0 }, 90)).toBeCloseTo(500);
    expect(alongRay({ x: 0, y: -100 }, 0)).toBe(RAY_FLOOR);
    expect(alongRay({ x: 0, y: 99_999 }, 0)).toBe(RAY_REACH);
    expect(snapped(200)).toEqual({ band: 'near', distance_m: null });
    expect(snapped(900)).toEqual({ band: 'mid', distance_m: null });
    expect(snapped(4000)).toEqual({ band: 'far', distance_m: null });
  });

  it('points a clue at its bearing, a thing off the frame at the middle of its side', () => {
    const fov = { min: 60, max: 60 };
    expect(clueDirection({ click: { u: 1, v: 0.5 } }, fov)).toBeCloseTo(30);
    expect(clueDirection({ side: 'left' }, fov)).toBe(-90);
    expect(clueDirection({ side: 'behind' }, fov)).toBe(180);
    const p = pointAt(90, 500);
    expect(p.x).toBeCloseTo(500);
    expect(p.y).toBeCloseTo(0);
  });

  it('moves a clicked clue’s kept outline with its dot, and leaves a line where it was drawn', () => {
    const fov = { min: 60, max: 60, projection: 'camera' };
    const before = { ...newClue([], 'buildings', { click: { u: 0.5, v: 0.5 } }), band: 'mid', shape: { kind: 'polygon', points: [[-10, 1140], [10, 1140], [10, 1160]] } };
    const after = followDot(before, { ...before, band: 'near' }, fov);
    expect(after.shape.points[0][1]).toBeCloseTo(1140 - (BAND_METRES.mid - BAND_METRES.near));
    const road = { ...before, shape: { kind: 'line', points: [[0, 10], [0, 50]] } };
    expect(followDot(road, { ...road, band: 'far' }, fov).shape.points).toEqual([[0, 10], [0, 50]]);
  });
});

describe('clues', () => {
  it('number themselves one past the highest', () => {
    expect(nextClueId([])).toBe('c1');
    expect(nextClueId([{ id: 'c1' }, { id: 'c7' }, { id: 'x' }])).toBe('c8');
  });

  it('start clicked, in the mid band, seen, not sure, the map trusted as it reads, on the photo or off it', () => {
    const one = newClue([], 'worship', { click: { u: 0.42123456, v: 0.7 } });
    expect(one).toEqual({ id: 'c1', kind: 'worship', how: 'click', click: { u: 0.4212, v: 0.7 }, side: null, band: 'mid', distance_m: null, seen: true, sure: false, shape: null, mapped: 'auto' });
    expect(isDrawn(one)).toBe(false);
    expect(isDrawn({ how: 'photo' })).toBe(true);
    expect(isDrawn({ how: 'plan' })).toBe(true);
    const off = newClue([one], 'water', { side: 'left' });
    expect(off.click).toBeNull();
    expect(off.side).toBe('left');
  });

  it('name the kinds to load, every kind while there is none', () => {
    expect(neededKinds([])).toHaveLength(8);
    expect(neededKinds([{ kind: 'tower' }, { kind: 'road' }, { kind: 'tower' }])).toEqual(['road', 'tower']);
  });

  it('go to the API as the plan’s Clue JSON V2, clicked', () => {
    const fov = { min: 60, max: 60 };
    const clue = { ...newClue([], 'worship', { click: { u: 0.25, v: 0.71 } }), band: 'far', mapped: 'maybe' };
    const json = clueJson(clue, fov);
    expect(json).toEqual({
      id: 'c1',
      kind: 'worship',
      how: 'click',
      bearing: expect.any(Number),
      slack: 1,
      side: null,
      band: 'far',
      distance_m: null,
      seen: true,
      sure: false,
      shape: null,
      give: GIVE_SENT,
      on_eye: false,
      mapped: 'maybe',
      click: { u: 0.25, v: 0.71 },
      trace: null,
    });
    expect(clueJson({ ...clue, mapped: 'bogus' }, fov).mapped).toBe('auto');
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

  it('come back from the JSON as they went, a kept outline or line included', () => {
    const fov = { min: 50, max: 85 };
    const clues = [
      { ...newClue([], 'buildings', { click: { u: 0.3, v: 0.6 } }), band: 'near', shape: { kind: 'polygon', points: [[0, 140], [40, 140], [40, 170]] } },
      { ...newClue([{ id: 'c1' }], 'road', { click: { u: 0.7, v: 0.8 } }), shape: { kind: 'line', points: [[10, 20], [30, 60]] }, mapped: 'surely' },
      { ...newClue([{ id: 'c2' }], 'water', { side: 'right' }), sure: true, seen: false },
    ];
    const back = clues.map((clue) => clueFromJson(clueJson(clue, fov)));
    back.forEach((clue, i) => expect(clue).toEqual(clues[i]));
  });

  it('read a search kept before clues were drawn: clicks with no way said', () => {
    const v1 = { id: 'c1', kind: 'tower', bearing: 12, slack: 4, side: null, band: 'far', distance_m: null, seen: true, sure: false, shape: null, click: { u: 0.7, v: 0.4 } };
    expect(clueFromJson(v1)).toEqual({ ...newClue([], 'tower', { click: { u: 0.7, v: 0.4 } }), band: 'far' });
  });

  it('leave out what is not a clicked clue', () => {
    expect(clueFromJson({ kind: 'castle', click: { u: 0.5 } })).toBeNull();
    expect(clueFromJson({ kind: 'road' })).toBeNull();
    expect(clueFromJson({ kind: 'road', how: 'plan', shape: { kind: 'line', points: [[0, 1], [0, 9]] } })).toBeNull();
    // a kept shape out of reach is held within it
    const far = clueFromJson({ kind: 'road', click: { u: 0.5, v: 0.5 }, shape: { kind: 'line', points: [[0, 1], [0, 99_999]] } });
    expect(far.shape.points[1][1]).toBe(SHAPE_REACH);
  });

  it('say themselves in a line', () => {
    expect(cluesText([])).toBe('');
    expect(cluesText([{ kind: 'road' }])).toBe('1 clue');
    expect(cluesText([{ kind: 'road' }, { kind: 'water', side: 'left', seen: false }])).toBe('2 clues · 1 off the frame · 1 none that way');
    expect(cluesText([{ kind: 'road', how: 'photo' }, { kind: 'buildings', how: 'plan' }, { kind: 'tower', how: 'click' }])).toBe('3 clues · 2 drawn');
  });

  it('say a distance roughly', () => {
    expect(roughDistance(643)).toBe('≈ 640 m');
    expect(roughDistance(1150)).toBe('≈ 1.2 km');
    expect(roughDistance(12_400)).toBe('≈ 12 km');
    expect(roughDistance(NaN)).toBe('');
    expect(roughDistance(2000, 'imperial')).toBe('≈ 1.24 mi');
  });
});
