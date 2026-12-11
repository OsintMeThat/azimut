// @vitest-environment happy-dom
import { describe, expect, it } from 'vitest';
import { canRemove, crowded, DOUBLE_MS, doubleClickOn, ghostsOf, pressedOn, recentPress, sideMiddle, withCorner, withoutCorner } from './corners.js';

describe('a shape’s corners edited by hand', () => {
  it('adds a corner after the side it was dragged from, an outline’s closing side included', () => {
    const line = [[0, 0], [10, 0], [10, 10]];
    expect(withCorner(line, 0, [5, 1])).toEqual([[0, 0], [5, 1], [10, 0], [10, 10]]);
    expect(withCorner(line, 2, [5, 5])).toEqual([[0, 0], [10, 0], [10, 10], [5, 5]]);
    // a side that is not there changes nothing, and the points handed in are never touched
    expect(withCorner(line, 7, [1, 1])).toEqual(line);
    expect(line).toHaveLength(3);
  });

  it('takes a corner away while the shape keeps its fewest: two for a line, three for an outline', () => {
    expect(withoutCorner([[0, 0], [5, 5], [10, 0]], 1, 'line')).toEqual([[0, 0], [10, 0]]);
    expect(withoutCorner([[0, 0], [10, 0]], 0, 'line')).toBeNull();
    expect(withoutCorner([[0, 0], [10, 0], [10, 10]], 0, 'polygon')).toBeNull();
    expect(withoutCorner([[0, 0], [10, 0], [10, 10], [0, 10]], 3, 'polygon')).toEqual([[0, 0], [10, 0], [10, 10]]);
    expect(canRemove([[0, 0], [1, 1], [2, 2]], 'polygon')).toBe(false);
    expect(canRemove([[0, 0], [1, 1], [2, 2]], 'line')).toBe(true);
  });

  it('puts a ghost in the middle of every side long enough to grab, none on a short one', () => {
    const pts = [{ x: 0, y: 0 }, { x: 100, y: 0 }, { x: 110, y: 0 }, { x: 110, y: 100 }];
    expect(ghostsOf(pts, false)).toEqual([
      { x: 50, y: 0, after: 0 },
      { x: 110, y: 50, after: 2 },
    ]);
    // an outline's closing side has one too
    expect(ghostsOf(pts, true).at(-1)).toEqual({ x: 55, y: 50, after: 3 });
    // a corner not on screen leaves its two sides without
    expect(ghostsOf([{ x: 0, y: 0 }, null, { x: 200, y: 0 }], false)).toEqual([]);
    expect(sideMiddle([[0, 0], [10, 0], [10, 10]], 2)).toEqual([5, 5]);
  });

  it('says corners crowded on screen, so their handles shrink', () => {
    expect(crowded([{ x: 0, y: 0 }, { x: 5, y: 0 }])).toBe(true);
    expect(crowded([{ x: 0, y: 0 }, { x: 50, y: 0 }])).toBe(false);
  });

  it('reads a double click from the press before it: a corner taken away, else the thing asked what it is', () => {
    const corner = document.createElement('div');
    corner.setAttribute('data-handle', 'corner');
    corner.setAttribute('data-clue', 'c2');
    corner.setAttribute('data-index', '3');
    const shape = document.createElement('div');
    shape.setAttribute('data-clue', 'c1');
    const inner = document.createElement('span');
    shape.append(inner);
    expect(pressedOn(corner, { now: 10 })).toEqual({ id: 'c2', handle: 'corner', index: 3, at: 10 });
    expect(pressedOn(inner, { now: 10 })).toEqual({ id: 'c1', handle: null, index: null, at: 10 });
    expect(pressedOn(document.createElement('div'))).toBeNull();
    expect(doubleClickOn(pressedOn(corner))).toEqual({ remove: 'c2', index: 3 });
    expect(doubleClickOn(pressedOn(inner))).toEqual({ ask: 'c1' });
    expect(doubleClickOn(null)).toBeNull();
    // the preview names its elements by another attribute
    const element = document.createElement('div');
    element.setAttribute('data-element', 'e4');
    expect(pressedOn(element, { attr: 'data-element', now: 0 }).id).toBe('e4');
  });

  it('keeps a press for a double click only a moment', () => {
    const press = { id: 'c1', at: 1000 };
    expect(recentPress(press, 1000 + DOUBLE_MS)).toBe(press);
    expect(recentPress(press, 1001 + DOUBLE_MS)).toBeNull();
    expect(recentPress(null)).toBeNull();
  });
});
