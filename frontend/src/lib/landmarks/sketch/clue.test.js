import { describe, expect, it } from 'vitest';
import { clueFromJson } from '../clues.js';
import { cleanTrace, MAPPED, newSketch, ON_EYE_M, onEye, sketchFromJson, sketchJson } from './clue.js';
import { GIVE } from './edit.js';

const road = { kind: 'line', points: [[-3, -40], [-2.5, 0], [-1, 60]], width: 7 };
const drawn = (more = {}) => ({
  id: 'c3',
  kind: 'road',
  how: 'photo',
  shape: road,
  give: { distance: 3, angle: 10, metres: 20 },
  on_eye: true,
  mapped: 'maybe',
  seen: true,
  sure: false,
  trace: { photo: [[0.41234567, 0.95], [0.49, 0.6]] },
  ...more,
});

describe('standing on a line', () => {
  it('is a line passing within a few metres of the eye', () => {
    expect(onEye(road)).toBe(true);
    expect(onEye({ kind: 'line', points: [[-ON_EYE_M - 1, -40], [-ON_EYE_M - 1, 40]] })).toBe(false);
    expect(onEye({ kind: 'line', points: [[-2, 30], [2, 90]] })).toBe(false);
  });

  it("takes a wide road's half width", () => {
    const highway = { kind: 'line', points: [[-9, -40], [-9, 40]], width: 20 };
    expect(onEye(highway)).toBe(true);
    expect(onEye({ ...highway, width: 7 })).toBe(false);
  });

  it('is never an outline nor a point', () => {
    expect(onEye({ kind: 'polygon', points: [[-5, -5], [5, -5], [5, 5]] })).toBe(false);
    expect(onEye({ kind: 'point', points: [[0, 1]] })).toBe(false);
    expect(onEye(null)).toBe(false);
  });
});

describe('a new drawn clue', () => {
  it("takes the next id, the engine's give and stands on a line under the eye", () => {
    const clue = newSketch([{ id: 'c1' }, { id: 'c4' }], { kind: 'road', shape: road, trace: { photo: [[0.4, 0.9], [0.5, 0.6]] } });
    expect(clue).toEqual({
      id: 'c5',
      kind: 'road',
      how: 'photo',
      shape: road,
      give: GIVE,
      on_eye: true,
      mapped: 'auto',
      seen: true,
      sure: false,
      trace: { photo: [[0.4, 0.9], [0.5, 0.6]] },
    });
  });

  it('keeps no trace when drawn on the plan', () => {
    const clue = newSketch([], { kind: 'field', how: 'plan', shape: { kind: 'polygon', points: [[0, 50], [20, 50], [20, 70]] }, trace: { photo: [[0.1, 0.1]] } });
    expect(clue.id).toBe('c1');
    expect(clue.trace).toBeNull();
    expect(clue.on_eye).toBe(false);
  });
});

describe('the Clue JSON V2', () => {
  it('carries every field the contract names, and only those', () => {
    const json = sketchJson(drawn());
    expect(Object.keys(json).sort()).toEqual(
      ['band', 'bearing', 'click', 'distance_m', 'give', 'how', 'id', 'kind', 'mapped', 'on_eye', 'seen', 'shape', 'side', 'slack', 'sure', 'trace'].sort()
    );
    expect(json).toMatchObject({
      id: 'c3',
      kind: 'road',
      how: 'photo',
      bearing: null,
      slack: 3,
      side: null,
      distance_m: null,
      give: { distance: 3, angle: 10, metres: 20 },
      on_eye: true,
      mapped: 'maybe',
      seen: true,
      sure: false,
      click: null,
    });
    expect(json.shape).toEqual({ kind: 'line', points: [[-3, -40], [-2.5, 0], [-1, 60]], width: 7 });
    expect(json.trace).toEqual({ photo: [[0.4123, 0.95], [0.49, 0.6]] });
  });

  it('holds the shape and the give where the API takes them', () => {
    const json = sketchJson(drawn({ shape: { kind: 'polygon', points: [[1.26, 30000], [5, 5], [9, 1]] }, give: { distance: 50, angle: -1 } }));
    expect(json.shape.points[0]).toEqual([1.3, 20000]);
    expect(json.give).toEqual({ distance: 10, angle: 0, metres: GIVE.metres });
  });

  it('gives the band its shape mostly stands in', () => {
    expect(sketchJson(drawn({ shape: { kind: 'point', points: [[0, 120]] } })).band).toBe('near');
    expect(sketchJson(drawn({ shape: { kind: 'point', points: [[0, 900]] } })).band).toBe('mid');
    expect(sketchJson(drawn({ shape: { kind: 'line', points: [[0, 100], [0, 3000], [0, 5000]] } })).band).toBe('far');
  });

  it('stands on a line only', () => {
    expect(sketchJson(drawn({ kind: 'field', shape: { kind: 'polygon', points: [[-5, -5], [5, -5], [5, 5]] }, on_eye: true })).on_eye).toBe(false);
  });

  it('keeps sure for water only, and mapped to its three words', () => {
    expect(sketchJson(drawn({ sure: true })).sure).toBe(false);
    expect(sketchJson(drawn({ kind: 'water', sure: true })).sure).toBe(true);
    expect(MAPPED).toEqual(['auto', 'maybe', 'surely']);
    expect(sketchJson(drawn({ mapped: 'never' })).mapped).toBe('auto');
    expect(sketchJson(drawn({ mapped: 'surely' })).mapped).toBe('surely');
  });

  it('sends a plan drawing without a trace', () => {
    expect(sketchJson(drawn({ how: 'plan' })).trace).toBeNull();
    expect(sketchJson(drawn({ how: 'elsewhere' })).how).toBe('photo');
  });

  it('refuses what is not a drawn clue', () => {
    expect(sketchJson(drawn({ kind: 'castle' }))).toBeNull();
    expect(sketchJson(drawn({ shape: { kind: 'line', points: [[0, 1]] } }))).toBeNull();
    expect(sketchJson(null)).toBeNull();
  });

  it('is not read as a clicked clue', () => {
    expect(clueFromJson(sketchJson(drawn()), { min: 60, max: 60, projection: 'camera' })).toBeNull();
  });
});

describe('reading a drawn clue back', () => {
  it('comes back as it was sent', () => {
    const json = sketchJson(drawn());
    const clue = sketchFromJson(json);
    expect(clue).toEqual({
      id: 'c3',
      kind: 'road',
      how: 'photo',
      shape: json.shape,
      give: json.give,
      on_eye: true,
      mapped: 'maybe',
      seen: true,
      sure: false,
      trace: json.trace,
    });
    expect(sketchJson(clue)).toEqual(json);
  });

  it("keeps a road's second edge", () => {
    const clue = sketchFromJson(sketchJson(drawn({ trace: { photo: [[0.3, 0.9], [0.45, 0.6]], edge: [[0.7, 0.9], [0.55, 0.6]] } })));
    expect(clue.trace.edge).toEqual([[0.7, 0.9], [0.55, 0.6]]);
  });

  it('leaves clicked clues and anything else alone', () => {
    expect(sketchFromJson({ id: 'c1', kind: 'tower', bearing: 3, slack: 2, click: { u: 0.5, v: 0.5 } })).toBeNull();
    expect(sketchFromJson({ ...sketchJson(drawn()), how: 'click' })).toBeNull();
    expect(sketchFromJson({ ...sketchJson(drawn()), kind: 'castle' })).toBeNull();
    expect(sketchFromJson({ ...sketchJson(drawn()), shape: null })).toBeNull();
    expect(sketchFromJson(null)).toBeNull();
  });

  it('cleans what a saved search may hold', () => {
    const clue = sketchFromJson({ id: 7, kind: 'field', how: 'plan', shape: { kind: 'polygon', points: [[0, 50], [20, 50], [20, 70]] }, give: 'loose', trace: { photo: [[0.1, 0.1]] } });
    expect(clue).toMatchObject({ id: '7', give: GIVE, mapped: 'auto', on_eye: false, trace: null, seen: true });
  });
});

describe('a photo trace kept', () => {
  it('keeps finite points to four decimals, two hundred at most', () => {
    expect(cleanTrace({ photo: [[0.123456, 0.5], [NaN, 1], [0.2, 0.7]] })).toEqual({ photo: [[0.1235, 0.5], [0.2, 0.7]] });
    const long = Array.from({ length: 600 }, (_, i) => [i / 600, 0.5 + 0.2 * Math.sin(i / 9)]);
    expect(cleanTrace({ photo: long }).photo.length).toBeLessThanOrEqual(200);
    expect(cleanTrace({ photo: [] })).toBeNull();
    expect(cleanTrace(null)).toBeNull();
  });
});
