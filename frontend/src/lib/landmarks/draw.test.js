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
  drawnFromJson,
  newDrawn,
  redrawn,
  strokeForm,
  toolForKey,
  TOOLS,
} from './draw.js';
import { GIVE } from './sketch/edit.js';
import { phoneLens } from './clues.js';

const LENS = phoneLens(16 / 9);

describe('the tools', () => {
  it('are put out by their key', () => {
    expect(TOOLS.map((tool) => tool.key)).toEqual(['P', 'L', 'O', 'H']);
    expect(toolForKey('l')).toBe('line');
    expect(toolForKey('O')).toBe('outline');
    expect(toolForKey('x')).toBeNull();
  });

  it('read a stroke for its form: a line closing on itself is an outline, an outline asked stays one', () => {
    const square = [[0, 0], [100, 0], [100, 100], [0, 100], [2, 3]];
    expect(strokeForm(square, 'line')).toBe('polygon');
    expect(strokeForm([[0, 0], [50, 40], [120, 60]], 'line')).toBe('line');
    expect(strokeForm([[0, 0], [50, 40], [120, 60]], 'polygon')).toBe('polygon');
  });
});

describe('a clue drawn on the sheet', () => {
  it('is squared when it is a building, and stands where it was drawn, behind included', () => {
    const wobbly = [[-10, -60], [9, -61], [11, -40], [-9, -39], [-10, -58]];
    const clue = newDrawn([], { form: 'polygon', stroke: wobbly });
    expect(clue).toMatchObject({ kind: 'buildings', how: 'plan', trace: null });
    expect(clue.shape.points).toHaveLength(4);
    const [a, b, c] = clue.shape.points;
    const dot = (b[0] - a[0]) * (c[0] - b[0]) + (b[1] - a[1]) * (c[1] - b[1]);
    // a right angle, to the decimetre the API keeps
    expect(Math.abs(dot) / (Math.hypot(b[0] - a[0], b[1] - a[1]) * Math.hypot(c[0] - b[0], c[1] - b[1]))).toBeLessThan(0.01);
    // behind the eye
    for (const [, y] of clue.shape.points) expect(y).toBeLessThan(-30);
    expect(clueJson(clue, LENS)).toMatchObject({ how: 'plan', shape: { kind: 'polygon' }, give: GIVE, trace: null });
  });

  it('takes a point where it is clicked, of the kind said', () => {
    const clue = newDrawn([{ id: 'c4' }], { form: 'point', stroke: [[120, -300]], kind: 'tower' });
    expect(clue).toMatchObject({ id: 'c5', kind: 'tower', shape: { kind: 'point', points: [[120, -300]] } });
  });

  it('is a road stood on when its line runs under the eye, tidied or as drawn while its stroke is here', () => {
    const wobbly = Array.from({ length: 60 }, (_, i) => [Math.sin(i) * 0.6, i * 3 - 30]);
    const road = newDrawn([], { form: 'line', stroke: wobbly });
    expect(road).toMatchObject({ kind: 'road', form: 'line', smart: true, on_eye: true, shape: { kind: 'line', width: 7 } });
    const raw = redrawn(road, false);
    expect(raw.smart).toBe(false);
    expect(raw.shape.points.length).toBeGreaterThan(road.shape.points.length);
    expect(redrawn(raw, true).shape).toEqual(road.shape);
    // opened again, its stroke is gone: nothing to draw it again from
    const back = drawnFromJson(clueJson(road, LENS));
    expect(back).toMatchObject({ how: 'plan', form: 'line', raw: null, trace: null, shape: road.shape });
    expect(redrawn(back, false)).toBe(back);
    expect(newDrawn([], { form: 'line', stroke: [[40, 0], [40, 90]] }).on_eye).toBe(false);
  });
});

describe('a search read back', () => {
  it('opens a search kept before clues were drawn, its clicks as they were', () => {
    const v1 = [
      { id: 'c1', kind: 'tower', bearing: 12, slack: 4, side: null, band: 'far', distance_m: null, seen: true, sure: false, shape: null, click: { u: 0.7, v: 0.4 } },
      { id: 'c2', kind: 'buildings', bearing: -3, slack: 4, side: null, band: 'near', distance_m: 180, seen: true, sure: false, shape: { kind: 'polygon', points: [[0, 170], [20, 170], [20, 190]] }, click: { u: 0.45, v: 0.6 } },
      { kind: 'castle', click: { u: 0.5 } },
    ];
    const back = cluesFromJson(v1);
    expect(back.map((clue) => [clue.id, clue.how, clue.kind])).toEqual([
      ['c1', 'click', 'tower'],
      ['c2', 'click', 'buildings'],
    ]);
    expect(back[1].shape.points[1]).toEqual([20, 170]);
  });

  it('gives each clue an id of its own', () => {
    const back = cluesFromJson([
      { id: 'c1', kind: 'road', click: { u: 0.1, v: 0.1 } },
      { id: 'c1', kind: 'rail', click: { u: 0.2, v: 0.2 } },
      { id: 'c3', kind: 'tower', how: 'plan', shape: { kind: 'point', points: [[10, 10]] } },
    ]);
    expect(back.map((clue) => clue.id)).toEqual(['c1', 'c2', 'c3']);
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

