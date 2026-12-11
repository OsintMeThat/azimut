import { describe, expect, it } from 'vitest';
import {
  aboveKind,
  cleanAbove,
  ELEMENTS_MAX,
  foundElements,
  redrawnElement,
  retraced,
  snappedTo,
  unfound,
  cleanCamera,
  DEFAULT_ABOVE,
  elementJson,
  elementText,
  fromFile,
  fromFileText,
  frameWhere,
  kindsFor,
  newElement,
  clueJson,
  cluesFromJson,
  DEFAULT_CAMERA,
  drawnFromJson,
  drawnText,
  floorOf,
  GIVE,
  giveSent,
  haloPieces,
  cleanFitted,
  EYES,
  eyeFor,
  fittedEyeText,
  fittedFor,
  fittedLensText,
  newDrawn,
  redrawn,
  ringText,
  shapeOf,
  strokeForm,
  toolForKey,
  TOOLS,
  viewOf,
} from './draw.js';
import { fovRange, LENS_TRIES, READ_LENS_GIVE, zoomWord } from './clues.js';

const ANY = fovRange({ zoom: [] });
const ONE = fovRange({ zoom: ['normal'] });
const view = (camera = DEFAULT_CAMERA, fov = ONE) => viewOf({ camera, fov, aspect: 16 / 9 });
/** A road drawn up the middle of the photo, from its foot toward a level horizon. */
const ROAD = [
  [0.5, 0.96],
  [0.5, 0.8],
  [0.5, 0.66],
  [0.5, 0.58],
];
const far = (points) => Math.max(...points.map(([x, y]) => Math.hypot(x, y)));

describe('the tools', () => {
  it('are put out by their key, the horizon for the photo alone', () => {
    expect(TOOLS.map((tool) => tool.key)).toEqual(['P', 'L', 'O', 'H']);
    expect(toolForKey('l')).toBe('line');
    expect(toolForKey('O')).toBe('outline');
    expect(toolForKey('x')).toBeNull();
    expect(TOOLS.filter((tool) => tool.photo).map((tool) => tool.id)).toEqual(['horizon']);
  });

  it('read a stroke for its form: a line closing on itself is an outline, an outline asked stays one', () => {
    const square = [[0, 0], [100, 0], [100, 100], [0, 100], [2, 3]];
    expect(strokeForm(square, 'line')).toBe('polygon');
    expect(strokeForm([[0, 0], [50, 40], [120, 60]], 'line')).toBe('line');
    expect(strokeForm([[0, 0], [50, 40], [120, 60]], 'polygon')).toBe('polygon');
  });
});

describe('the camera', () => {
  it('keeps where the eye stood, a drone’s height typed, the horizon cleaned', () => {
    expect(DEFAULT_CAMERA).toEqual({ horizon: null, eye_height_m: 1.6, eye: 'standing' });
    expect(cleanCamera({ eye: 'roof' }).eye_height_m).toBe(8);
    expect(cleanCamera({ eye: 'drone', eye_height_m: 120 })).toMatchObject({ eye: 'drone', eye_height_m: 120 });
    expect(cleanCamera({ eye: 'drone' }).eye_height_m).toBe(50);
    expect(cleanCamera({ eye: 'balloon' }).eye).toBe('standing');
    expect(cleanCamera({ horizon: { v: 0.42, roll: 3 } }).horizon).toMatchObject({ v: 0.42, roll: 3 });
    expect(cleanCamera({ horizon: { v: 'x' } }).horizon).toBeNull();
  });
});

describe('a clue drawn on the photo', () => {
  it('lands on the ground ahead, taken for a road, stood on when it runs out of the photo’s foot', () => {
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: ROAD, view: view() });
    expect(clue).toMatchObject({ id: 'c1', kind: 'road', how: 'photo', form: 'line', smart: true, on_eye: true, mapped: 'auto' });
    const shape = shapeOf(clue, view());
    expect(shape.kind).toBe('line');
    // straight ahead, from a few metres out
    for (const [x] of shape.points) expect(Math.abs(x)).toBeLessThan(1);
    expect(Math.min(...shape.points.map(([, y]) => y))).toBeLessThan(8);
    expect(far(shape.points)).toBeGreaterThan(15);
  });

  it('follows the eye’s height: from a roof every distance is five times a standing one', () => {
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: ROAD, view: view() });
    const standing = far(shapeOf(clue, view()).points);
    const roof = far(shapeOf(clue, view(cleanCamera({ eye: 'roof' }))).points);
    expect(roof / standing).toBeCloseTo(5, 0);
  });

  it('follows the horizon: drawn higher, the same trace stands nearer', () => {
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: ROAD, view: view() });
    const level = far(shapeOf(clue, view()).points);
    const higher = far(shapeOf(clue, view(cleanCamera({ horizon: { v: 0.4, roll: 0 } }))).points);
    expect(higher).toBeLessThan(level);
  });

  it('says nothing of the ground when all of it stands over the horizon', () => {
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: [[0.2, 0.3], [0.6, 0.25]], view: view() });
    expect(shapeOf(clue, view())).toBeNull();
    expect(clueJson(clue, ONE, view())).toBeNull();
    expect(drawnText(clue, view())).toBe('nothing of it on the ground');
  });

  it('is held at least as loosely as the photo leaves it, and kept with the analyst’s own give', () => {
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: [[0.9, 0.95], [0.8, 0.7]], view: view(DEFAULT_CAMERA, ANY) });
    const floor = floorOf(clue, view(DEFAULT_CAMERA, ANY));
    expect(floor.angle).toBeGreaterThan(GIVE.angle);
    const sent = clueJson(clue, ANY, view(DEFAULT_CAMERA, ANY));
    expect(sent.give.angle).toBeCloseTo(Math.min(45, floor.angle), 1);
    expect(sent).toMatchObject({ how: 'photo', bearing: null, side: null, click: null });
    expect(sent.trace.photo.length).toBeGreaterThanOrEqual(2);
    // a lens picked tightens it
    expect(clueJson(clue, ONE, view()).give.angle).toBeLessThan(sent.give.angle);
    expect(clueJson(clue, ANY, view(DEFAULT_CAMERA, ANY), { kept: true }).give).toEqual(GIVE);
    // the analyst may hold it looser than the photo does
    expect(giveSent({ ...GIVE, angle: 40 }, floor).angle).toBe(40);
  });

  it('is tidied, or kept as drawn while its stroke is here', () => {
    const wobbly = [[0.3, 0.95], [0.33, 0.85], [0.345, 0.8], [0.37, 0.72], [0.38, 0.66], [0.4, 0.6]];
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: wobbly, view: view() });
    const raw = redrawn(clue, false);
    expect(raw.smart).toBe(false);
    expect(raw.trace.photo.length).toBeGreaterThanOrEqual(clue.trace.photo.length);
    expect(redrawn(raw, true).trace).toEqual(clue.trace);
  });

  it('comes back from a save still following the photo, or held where it was kept once moved', () => {
    const v = view();
    const clue = newDrawn([], { how: 'photo', form: 'line', stroke: ROAD, view: v });
    const kept = clueJson(clue, ONE, v, { kept: true });
    const back = drawnFromJson(kept, v);
    expect(back).toMatchObject({ how: 'photo', form: 'line', smart: true, raw: null });
    expect(back.trace.photo).toEqual(clue.trace.photo);
    const moved = { ...kept, shape: { ...kept.shape, points: kept.shape.points.map(([x, y]) => [x + 30, y]) } };
    const held = drawnFromJson(moved, v);
    expect(held).toMatchObject({ how: 'plan', trace: null });
    expect(held.shape.points[0][0]).toBeCloseTo(kept.shape.points[0][0] + 30, 1);
  });
});

describe('a clue drawn on the plan', () => {
  it('is squared when it is a building, and stands where it was drawn, behind included', () => {
    const wobbly = [[-10, -60], [9, -61], [11, -40], [-9, -39], [-10, -58]];
    const clue = newDrawn([], { how: 'plan', form: 'polygon', stroke: wobbly });
    expect(clue).toMatchObject({ kind: 'buildings', how: 'plan', trace: null });
    expect(clue.shape.points).toHaveLength(4);
    const [a, b, c] = clue.shape.points;
    const dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]);
    // a right angle, to the decimetre the API keeps
    expect(Math.abs(dot) / (Math.hypot(b[0] - a[0], b[1] - a[1]) * Math.hypot(c[0] - b[0], c[1] - b[1]))).toBeLessThan(0.01);
    // behind the eye
    for (const [, y] of clue.shape.points) expect(y).toBeLessThan(-30);
    expect(clueJson(clue, ONE, null)).toMatchObject({ how: 'plan', shape: { kind: 'polygon' }, give: GIVE, trace: null });
  });

  it('takes a point where it is clicked, of the kind said', () => {
    const clue = newDrawn([{ id: 'c4' }], { how: 'plan', form: 'point', stroke: [[120, -300]], kind: 'tower' });
    expect(clue).toMatchObject({ id: 'c5', kind: 'tower', shape: { kind: 'point', points: [[120, -300]] } });
  });
});

describe('a search read back', () => {
  it('opens a search kept before clues were drawn, its clicks as they were', () => {
    const v1 = [
      { id: 'c1', kind: 'tower', bearing: 12, slack: 4, side: null, band: 'far', distance_m: null, seen: true, sure: false, shape: null, click: { u: 0.7, v: 0.4 } },
      { id: 'c2', kind: 'buildings', bearing: -3, slack: 4, side: null, band: 'near', distance_m: 180, seen: true, sure: false, shape: { kind: 'polygon', points: [[0, 170], [20, 170], [20, 190]] }, click: { u: 0.45, v: 0.6 } },
      { kind: 'castle', click: { u: 0.5 } },
    ];
    const back = cluesFromJson(v1, view());
    expect(back.map((clue) => [clue.id, clue.how, clue.kind])).toEqual([
      ['c1', 'click', 'tower'],
      ['c2', 'click', 'buildings'],
    ]);
    expect(back[1].shape.points[1]).toEqual([20, 170]);
  });

  it('gives each clue an id of its own', () => {
    const back = cluesFromJson(
      [
        { id: 'c1', kind: 'road', click: { u: 0.1, v: 0.1 } },
        { id: 'c1', kind: 'rail', click: { u: 0.2, v: 0.2 } },
        { id: 'c3', kind: 'tower', how: 'plan', shape: { kind: 'point', points: [[10, 10]] } },
      ],
      view()
    );
    expect(back.map((clue) => clue.id)).toEqual(['c1', 'c2', 'c3']);
  });
});

describe('the plan’s marks', () => {
  it('draws a give as ring pieces about each sample, never tighter than its metres', () => {
    const pieces = haloPieces([[0, 100]], { distance: 2, angle: 10, metres: 15 });
    expect(pieces).toHaveLength(1);
    expect(pieces[0]).toMatchObject({ r0: 50, r1: 200, a0: -10, a1: 10 });
    // near the eye, the metres say more than the angle
    const near = haloPieces([[0, 20]], { distance: 1.1, angle: 2, metres: 15 })[0];
    expect(near.r1).toBeCloseTo(35);
    expect(near.a1).toBeGreaterThan(30);
    expect(haloPieces([[0, 0], [0, 100]], GIVE).length).toBeGreaterThan(10);
  });

  it('says a ring’s distance shortly', () => {
    expect(ringText(50)).toBe('50 m');
    expect(ringText(2000)).toBe('2 km');
    expect(ringText(1500)).toBe('1.5 km');
  });

  it('names the cameras an analyst knows, Street View with its wide lens, and a height unknown', () => {
    expect(EYES.map((eye) => eye.label)).toEqual(['Phone', 'Street View', 'Roof', 'Drone', 'Unknown height']);
    expect(EYES.find((eye) => eye.id === 'vehicle').lens).toEqual(['wide']);
    // a height unknown is read at a phone's until the search says
    expect(cleanCamera({ eye: 'unknown' })).toMatchObject({ eye: 'unknown', eye_height_m: 1.6 });
  });

  it('reads what the search read of the camera, and the camera a height stands for', () => {
    expect(cleanFitted({ fov_deg: 74.6, eye_height_m: 2.46 })).toEqual({ fov_deg: 75, eye_height_m: 2.5 });
    expect(cleanFitted({ fov_deg: 400 })).toBeNull();
    expect(cleanFitted(null)).toBeNull();
    expect(fittedLensText({ fov_deg: 75 })).toBe("Lens: about 75°, a phone's ×1");
    expect(fittedLensText({ fov_deg: 100 })).toBe("Lens: about 100°, a phone's ×0.5");
    expect(fittedEyeText({ eye_height_m: 2.5 })).toBe('Height: about 2.5 m');
    // the engine's own sentence rides along: whether other lenses fit about as well there
    const says = 'Read through a lens about 70° wide, the eye about 2.5 m up: others fit about as well here, this one a little better.';
    expect(cleanFitted({ fov_deg: 70, eye_height_m: 2.5, says })).toEqual({ fov_deg: 70, eye_height_m: 2.5, says });
    expect(fittedFor({ fov_deg: 70, eye_height_m: 2.5, says }, { lens: true, eye: false })).toEqual({ fov_deg: 70, says });
    expect(eyeFor(2.3)).toEqual({ eye: 'vehicle', metres: null });
    expect(eyeFor(1.5)).toEqual({ eye: 'standing', metres: null });
    expect(eyeFor(9)).toEqual({ eye: 'roof', metres: null });
    // no camera that high: the height typed, on the chip that takes any
    expect(eyeFor(40)).toEqual({ eye: 'drone', metres: 40 });
    expect(eyeFor(4.1)).toEqual({ eye: 'drone', metres: 4.1 });
  });

  it('says only what the search was let try: a lens it was given back is no reading', () => {
    const read = { fov_deg: 100, eye_height_m: 2.4 };
    expect(fittedFor(read, { lens: false, eye: true })).toEqual({ eye_height_m: 2.4 });
    expect(fittedFor(read, { lens: true, eye: false })).toEqual({ fov_deg: 100 });
    expect(fittedFor(read, { lens: false, eye: false })).toBeNull();
  });
});

describe('what the app found from above', () => {
  const road = { kind: 'road', shape: { kind: 'line', points: [[0.1, 0.2], [0.9, 0.3]] }, width: 0.03 };
  const house = { kind: 'buildings', shape: { kind: 'polygon', points: [[0.4, 0.4], [0.5, 0.4], [0.5, 0.5], [0.4, 0.5]] } };

  it('adds each as an element marked found, numbered on from the analyst\'s own, as the app drew it', () => {
    const mine = newElement([], { form: 'line', stroke: [[0.2, 0.2], [0.3, 0.9]] });
    const out = foundElements([mine], [road, house]);
    expect(out.map((one) => [one.id, one.kind, one.form, one.found ?? false])).toEqual([
      ['e1', 'road', 'line', false],
      ['e2', 'road', 'line', true],
      ['e3', 'buildings', 'polygon', true],
    ]);
    expect(out[1]).toMatchObject({ how: 'frame', smart: false, width: 0.03 });
    expect(out[1].trace.photo).toEqual(road.shape.points);
    expect(out[2].width).toBeNull();
  });

  it('replaces what is still marked found, keeps what the analyst drew or touched, and holds the 60', () => {
    const first = foundElements([], [road, house]);
    const touched = [unfound(first[0]), first[1]];
    expect(foundElements(touched, [house]).map((one) => [one.id, Boolean(one.found)])).toEqual([
      ['e1', false],
      ['e2', true],
    ]);
    expect(foundElements(touched, [house], { replace: false })).toHaveLength(3);
    const many = Array.from({ length: 80 }, () => house);
    expect(foundElements(touched, many)).toHaveLength(ELEMENTS_MAX);
  });

  it('leaves out what is not a shape the search takes', () => {
    const odd = [
      { kind: 'road', shape: { kind: 'polygon', points: house.shape.points } },
      { kind: 'tower', shape: { kind: 'line', points: road.shape.points } },
      { kind: 'trees', shape: { kind: 'polygon', points: [[0.1, 0.1], [Number.NaN, 0.2], [0.3, 0.3]] } },
      { kind: 'water', shape: { kind: 'line', points: [[0.1, 0.1]] } },
      null,
    ];
    expect(foundElements([], odd)).toEqual([]);
    expect(foundElements([], null)).toEqual([]);
  });

  it('is no longer the app\'s once the analyst edits it, and says so in a save but never to the search', () => {
    const [line, outline] = foundElements([], [road, house]);
    expect(retraced(line, [[0.1, 0.1], [0.5, 0.5]]).found).toBeUndefined();
    expect(snappedTo(line, [[0.1, 0.1], [0.5, 0.5]]).found).toBeUndefined();
    expect(redrawnElement(outline, true, { width: 1000, height: 1000 }, 'nadir').found).toBeUndefined();
    expect(unfound(unfound(line))).toEqual(unfound(line));
    expect(elementJson(line).found).toBe(true);
    expect(elementJson(unfound(line)).found).toBeUndefined();
    const back = cleanAbove({ elements: [elementJson(line), elementJson(unfound(outline))] }).elements;
    expect(back.map((one) => one.found ?? false)).toEqual([true, false]);
  });
});

describe('from above', () => {
  it('traces roads and rail as lines, buildings, fields and trees as outlines, water as either', () => {
    expect(kindsFor('line')).toEqual(['road', 'rail', 'water']);
    expect(kindsFor('polygon')).toEqual(['water', 'buildings', 'field', 'trees', 'vehicle', 'empty']);
  });

  it('sends a vehicle traced for its size alone, named by nothing more than its kind', () => {
    const car = newElement([], { form: 'polygon', stroke: [[0.5, 0.5], [0.52, 0.5], [0.52, 0.51], [0.5, 0.51]], kind: 'vehicle', tidy: false });
    expect(car).toMatchObject({ kind: 'vehicle', form: 'polygon' });
    expect(elementJson({ ...car, tag: 'highway=track', mapped: 'maybe' })).not.toHaveProperty('tag');
    // a line is never a vehicle
    expect(newElement([], { form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], kind: 'vehicle' }).kind).toBe('road');
  });

  it('sends a patch traced empty with what it rules out, named by nothing more, and keeps it so', () => {
    const patch = newElement([], { form: 'polygon', stroke: [[0.5, 0.5], [0.7, 0.5], [0.7, 0.7], [0.5, 0.7]], kind: 'empty', tidy: false });
    expect(patch).toMatchObject({ kind: 'empty', form: 'polygon' });
    // no building when unsaid; a tag and a "may be missing" mean nothing on it
    const sent = elementJson({ ...patch, tag: 'building=yes', mapped: 'maybe' });
    expect(sent).toEqual({ id: 'e1', kind: 'empty', shape: { kind: 'polygon', points: patch.trace.photo }, none: 'buildings' });
    expect(elementJson({ ...patch, none: 'roads' }).none).toBe('roads');
    // kept and read back; a word it does not know rules out buildings
    const back = cleanAbove({ elements: [{ ...elementJson(patch), none: 'both' }, { ...elementJson(patch), id: 'e2', none: 'trees', tag: 'x=y' }] }).elements;
    expect(back.map((one) => [one.kind, one.none, one.tag])).toEqual([['empty', 'both', undefined], ['empty', 'buildings', undefined]]);
    // a line is never empty, and another kind says nothing of it
    expect(newElement([], { form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], kind: 'empty' }).kind).toBe('road');
    expect(cleanAbove({ elements: [{ id: 'h', kind: 'buildings', none: 'roads', shape: { kind: 'polygon', points: [[0, 0], [1, 0], [1, 1]] } }] }).elements[0]).not.toHaveProperty('none');
  });

  it('keeps a stroke on the frame as an element, a building squared straight down', () => {
    const wobbly = [[0.4, 0.4], [0.5, 0.41], [0.51, 0.5], [0.41, 0.49], [0.4, 0.41]];
    const house = newElement([], { form: 'polygon', stroke: wobbly, frame: { width: 1000, height: 1000 }, view: 'nadir' });
    expect(house).toMatchObject({ id: 'e1', kind: 'buildings', how: 'frame', form: 'polygon', smart: true });
    expect(house.trace.photo).toHaveLength(4);
    const road = newElement([house], { form: 'line', stroke: [[0.1, 0.9], [0.5, 0.52], [0.9, 0.1]], kind: 'buildings', tidy: false });
    // a kind the form cannot be is not taken
    expect(road).toMatchObject({ id: 'e2', kind: 'road', form: 'line' });
    expect(elementJson({ ...road, width: 0.02, width_m: 6 })).toEqual({ id: 'e2', kind: 'road', shape: { kind: 'line', points: road.trace.photo }, width: 0.02, width_m: 6 });
    expect(elementJson(house)).not.toHaveProperty('width');
  });

  it('names an element by a tag, a filter or a query and says the map may lack it, each only when said', () => {
    const track = newElement([], { form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false, tag: 'highway=track' });
    expect(track).toMatchObject({ kind: 'road', tag: 'highway=track' });
    expect(elementJson({ ...track, mapped: 'maybe' })).toMatchObject({ kind: 'road', tag: 'highway=track', mapped: 'maybe' });
    // one naming at most, the strongest said; a bad tag is none
    expect(elementJson({ ...track, filter: '[highway=track][surface=sand]' })).toMatchObject({ filter: '[highway=track][surface=sand]' });
    expect(elementJson({ ...track, filter: '[highway=track]' })).not.toHaveProperty('tag');
    expect(elementJson({ ...track, tag: 'not a tag' })).not.toHaveProperty('tag');
    expect(elementJson({ ...track, tag: null })).not.toHaveProperty('mapped');
    // kept and read back as said
    const back = cleanAbove({ elements: [elementJson({ ...track, query: 'way[highway=track]({{bbox}});out geom;', mapped: 'maybe' })] });
    expect(back.elements[0]).toMatchObject({ kind: 'road', query: 'way[highway=track]({{bbox}});out geom;', mapped: 'maybe' });
    expect(back.elements[0]).not.toHaveProperty('tag');
  });

  it('gives an element the kind its form takes for a kind a tag reads as', () => {
    expect(aboveKind('water', 'line', 'road')).toBe('water');
    expect(aboveKind('worship', 'polygon', 'field')).toBe('field');
    expect(aboveKind('tower', 'polygon', null)).toBe('buildings');
    expect(aboveKind('buildings', 'line', 'rail')).toBe('rail');
    expect(aboveKind(null, 'line')).toBe('road');
  });

  it('reads what a search kept of a frame from above, leaving out what the route would refuse', () => {
    const above = cleanAbove({
      view: 'oblique',
      tilt_deg: 95,
      horizon: { v: 0.9, roll: 2 },
      lens: { hfov_deg: 82 },
      height_m: [140, 100],
      scale: null,
      turn: { deg: 400 },
      elements: [
        { id: 'e1', kind: 'road', shape: { kind: 'line', points: [[0, 1.2], [0.5, 0.5]] }, width: 0.9, width_m: [5, 7] },
        { id: 'e2', kind: 'buildings', shape: { kind: 'line', points: [[0, 0], [1, 1]] } },
        { id: 'e1', kind: 'field', shape: { kind: 'polygon', points: [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2]] } },
      ],
    });
    expect(above).toMatchObject({ view: 'oblique', tilt_deg: 80, horizon: { v: 0.5, roll: 2 }, lens: { hfov_deg: 82 }, height_m: [100, 140], turn: { deg: 40, give_deg: 10 } });
    expect(above.elements.map((one) => [one.id, one.kind])).toEqual([
      ['e1', 'road'],
      ['e2', 'field'],
    ]);
    expect(above.elements[0].trace.photo[0]).toEqual([0, 1.05]);
    expect(above.elements[0].width).toBe(0.5);
    expect(above.elements[0].width_m).toBeCloseTo(5.9, 1);
    expect(cleanAbove(null)).toEqual(DEFAULT_ABOVE);
    // everything in the frame traced is kept only as said
    expect(cleanAbove({ complete: true }).complete).toBe(true);
    expect(cleanAbove({ complete: 'yes' }).complete).toBe(false);
  });

  it('takes what a drone’s file says, and says it in a line', () => {
    const suggest = { view: 'oblique', tilt_deg: 35, turn: { deg: 212, give_deg: 10 }, height_m: [102, 138], lens: { hfov_deg: 73.7 } };
    expect(fromFile(suggest)).toEqual(suggest);
    expect(fromFileText(suggest)).toBe('From the file: drone at 120 m, tilted 35°, facing 212°');
    expect(fromFileText({ view: 'nadir' })).toBe('From the file: looking straight down');
    expect(fromFileText({})).toBe('');
    expect(elementText({ form: 'line', width_m: 6 })).toBe('a line · 6 m wide');
    expect(elementText({ form: 'polygon' })).toBe('an outline, traced from above');
  });

  it('says where each element lies on the frame, so three roads read apart', () => {
    const road = (points, width_m = null) => ({ form: 'line', trace: { photo: points }, width_m });
    expect(frameWhere(road([[0.9, 0.1], [0.5, 0.5]]))).toBe('top right to middle');
    expect(frameWhere(road([[0.05, 0.5], [0.95, 0.52]], 6))).toBe('left to right · 6 m wide');
    expect(frameWhere(road([[0.1, 0.9], [0.2, 0.95]]))).toBe('in the bottom left');
    const house = { form: 'polygon', trace: { photo: [[0.1, 0.1], [0.2, 0.1], [0.2, 0.2], [0.1, 0.2]] } };
    expect(frameWhere(house)).toBe('in the top left');
    expect(frameWhere({ form: 'line', trace: { photo: [] } })).toBe('');
  });
});

describe('a lens read by the search', () => {
  it('is held half a try either way, a true 78° read as 70° still about inside', () => {
    const read = fovRange({ read: 70 });
    expect(read.max).toBeGreaterThanOrEqual(70 + 7.5);
    expect(read.min).toBeLessThanOrEqual(70 - 7.5);
    expect(READ_LENS_GIVE).toBeCloseTo(0.11, 2);
    // the tries, said in a phone's words
    expect(LENS_TRIES.map(zoomWord)).toEqual(['×1', '×1', '×0.5', '×0.5']);
  });
});

