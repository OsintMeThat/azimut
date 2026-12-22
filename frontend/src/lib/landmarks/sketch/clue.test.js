import { describe, expect, it } from 'vitest';
import { clueFromJson } from '../clues.js';
import { MAPPED, ON_EYE_M, onEye, sketchFromJson, sketchJson } from './clue.js';
import { GIVE } from './edit.js';

const road = { kind: 'line', points: [[-3, -40], [-2.5, 0], [-1, 60]], width: 7 };
const drawn = (more = {}) => ({
  id: 'c3',
  kind: 'road',
  how: 'plan',
  shape: road,
  give: { distance: 3, angle: 10, metres: 20 },
  on_eye: true,
  mapped: 'maybe',
  seen: true,
  sure: false,
  trace: null,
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

describe('the Clue JSON V2', () => {
  it('carries every field the contract names, and only those', () => {
    const json = sketchJson(drawn());
    expect(Object.keys(json).sort()).toEqual(
      ['band', 'bearing', 'click', 'distance_m', 'give', 'how', 'id', 'kind', 'mapped', 'on_eye', 'seen', 'shape', 'side', 'slack', 'sure', 'trace'].sort()
    );
    expect(json).toMatchObject({
      id: 'c3',
      kind: 'road',
      how: 'plan',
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
    expect(json.trace).toBeNull();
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
      how: 'plan',
      shape: json.shape,
      give: json.give,
      on_eye: true,
      mapped: 'maybe',
      seen: true,
      sure: false,
      trace: null,
    });
    expect(sketchJson(clue)).toEqual(json);
    // one a program laid from a photo, or drawn on it before: on the sheet, where it stood
    expect(sketchFromJson({ ...json, how: 'photo', trace: { photo: [[0.4, 0.95], [0.49, 0.6]] } })).toEqual(clue);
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
