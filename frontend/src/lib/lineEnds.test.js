import { describe, expect, it } from 'vitest';
import { ENDED, LINE_ENDS, defaultEnds, endAngles, endAttrs, endsOf, headsFor } from './lineEnds.js';

describe('the ends a mark is stored with', () => {
  it('are its kind\'s own when it says nothing, so an older proof draws as it did', () => {
    expect(endsOf({ kind: 'arrow' })).toEqual({ start: 'none', end: 'arrow' });
    expect(endsOf({ kind: 'line' })).toEqual({ start: 'none', end: 'none' });
    expect(endsOf({ kind: 'curve', heads: { end: 'dot' } })).toEqual({ start: 'none', end: 'dot' });
    expect(endsOf({ kind: 'arrow', heads: { start: 'spear', end: 7 } })).toEqual(defaultEnds('arrow'));
  });

  it('are written only when they differ from the kind\'s own', () => {
    expect(headsFor('arrow', { start: 'none', end: 'arrow' })).toEqual({});
    expect(headsFor('line', {})).toEqual({});
    expect(headsFor('line', { end: 'arrow' })).toEqual({ heads: { start: 'none', end: 'arrow' } });
    expect(headsFor('arrow', { start: 'bar', end: 'none' })).toEqual({ heads: { start: 'bar', end: 'none' } });
  });
});

describe('the way an end points', () => {
  it('is out of the line, from the vertex before it', () => {
    const { start, end } = endAngles([0, 0, 10, 0, 10, 10]);
    expect(start).toBeCloseTo(Math.PI);
    expect(end).toBeCloseTo(Math.PI / 2);
  });

  it('follows the bend of a curve rather than its chord', () => {
    // control points above the chord: the curve leaves going up and comes back down
    const { start, end } = endAngles([0, 0, 50, -40, 100, 0], [0, -30, 20, -40, 80, -40, 100, -30]);
    expect(start).toBeCloseTo(Math.PI / 2);
    expect(end).toBeCloseTo(Math.PI / 2);
  });

  it('skips a neighbour lying on the tip', () => {
    expect(endAngles([0, 0, 10, 0], [0, 0, 10, 0]).end).toBeCloseTo(0);
    expect(endAngles([5, 5, 5, 5]).end).toBe(0);
  });
});

/** Runs a line's `sceneFunc` and lists what it asked of the canvas. */
function drawn(ends, { dash = false, tension = 0, points = [0, 0, 100, 0] } = {}) {
  const calls = [];
  const ctx = new Proxy({}, { get: (_, key) => (...args) => calls.push([key, ...args.filter((a) => typeof a === 'number')]) });
  const attrs = endAttrs(ends, 14);
  const shape = {
    attrs: { dashEnabled: dash },
    _sceneFunc: () => calls.push(['line']),
    points: () => points,
    tension: () => tension,
    getTensionPoints: () => [0, -10, 100, -10],
    dashEnabled: () => shape.attrs.dashEnabled,
    pointerWidth: () => 14,
    strokeWidth: () => 4,
  };
  attrs.sceneFunc?.(ctx, shape);
  return { calls, attrs, shape };
}

describe('how the ends are drawn', () => {
  it('leaves a plain line and a filled arrow to Konva', () => {
    expect(endAttrs({ start: 'none', end: 'none' }, 14)).toEqual({ pointerLength: 0, pointerWidth: 0, pointerAtBeginning: false, pointerAtEnding: true });
    expect(endAttrs({ start: 'arrow', end: 'none' }, 14)).toEqual({ pointerLength: 14, pointerWidth: 14, pointerAtBeginning: true, pointerAtEnding: false });
    expect(endAttrs({ start: 'none', end: 'arrow' }, 14).sceneFunc).toBeUndefined();
  });

  it('draws the others over the line, each at its own tip', () => {
    const { calls } = drawn({ start: 'dot', end: 'bar' });
    const names = calls.map(([name]) => name);
    expect(names[0]).toBe('line');
    expect(calls.filter(([name]) => name === 'translate')).toEqual([['translate', 0, 0], ['translate', 100, 0]]);
    // the dot is filled, the bar is a stroke
    expect(names.filter((n) => n === 'fillStrokeShape')).toHaveLength(1);
    expect(names.filter((n) => n === 'strokeShape')).toHaveLength(1);
  });

  it('never dashes an end, and leaves the line\'s dash as it was', () => {
    const { calls, shape } = drawn({ start: 'none', end: 'open' }, { dash: true });
    expect(calls.some(([name]) => name === 'setLineDash')).toBe(true);
    expect(shape.attrs.dashEnabled).toBe(true);
  });

  it('has a drawing for every end and offers them on what has two ends', () => {
    for (const one of LINE_ENDS) expect(one.path, one.id).toMatch(/^M/);
    expect([...ENDED]).toEqual(['arrow', 'line', 'curve']);
  });
});
