import { describe, expect, it } from 'vitest';
import { day, orbatCase } from './orbat.fixture.js';
import { drawOrbat, planOrbat, readDays } from './orbat.js';
import { dropAt, orderWith } from './orbatDrop.js';
import { readLives, readTree } from './orbatTree.js';

const UNITS = {
  army: [null], corps: ['army', 'corps'], b1: ['corps', 'brigade'], b2: ['corps', 'brigade'], n1: ['b1', 'battalion'], n2: ['b1', 'battalion'], n3: ['b2', 'battalion'],
  other: [null], alone: [null, 'company'],
};
const sample = orbatCase(UNITS, [], { orbat: { roots: ['army', 'other'], loose: ['alone'] } });
const tree = readTree(sample.facts);
const plan = planOrbat({ tree, days: readDays(tree, sample.spec, day('2026-01-01')), lives: readLives(sample.facts), spec: sample.spec });
const drawing = drawOrbat({ tree, spec: sample.spec, plan, day: day('2026-01-01') });
const { forest } = drawing;
/** Let go of a unit at a share of the way across and down another's card. */
const on = (unit, card, across = 0.5, down = 0.5) => {
  const box = drawing.cards.get(card);
  return dropAt(drawing, forest, unit, box.x + box.w * across, box.y + box.h * down);
};
const zone = (id) => drawing.zones.find((each) => each.id === id);

describe('where a dragged unit lands', () => {
  it('goes under the unit it is dropped on', () => {
    expect(on('n1', 'b2')).toEqual({ kind: 'under', parent: 'b2', next: null, line: null });
    expect(on('alone', 'n3')).toMatchObject({ kind: 'under', parent: 'n3' });
  });

  it('goes beside it near its edge, on the side the mark shows', () => {
    expect(on('n1', 'n3', 0.5, 0.95)).toMatchObject({ kind: 'beside', parent: 'b2', next: null, same: false });
    expect(on('n1', 'n3', 0.5, 0.05)).toMatchObject({ kind: 'beside', parent: 'b2', next: 'n3', same: false });
    expect(on('n1', 'b2', 0.02)).toMatchObject({ kind: 'beside', parent: 'corps', next: 'b2' });
  });

  it('changes nothing on itself, under what it commands, on its own command, or back in its place', () => {
    expect(on('b1', 'b1')).toBe(null);
    expect(on('b1', 'n1')).toBe(null);
    expect(on('n1', 'b1')).toBe(null);
    expect(on('n1', 'n2', 0.5, 0.05)).toBe(null);
    expect(on('n1', 'n2', 0.5, 0.95)).toMatchObject({ kind: 'beside', parent: 'b1', next: null, same: true });
  });

  it('goes straight under a force in its zone, and out of every command on open ground', () => {
    const other = zone('other');
    expect(dropAt(drawing, forest, 'n1', other.x + 20, other.y + other.h - 10)).toMatchObject({ kind: 'under', parent: 'other' });
    expect(dropAt(drawing, forest, 'n1', -500, -500)).toMatchObject({ kind: 'out', parent: null });
    expect(dropAt(drawing, forest, 'alone', -500, -500)).toBe(null);
    const own = zone('army');
    expect(dropAt(drawing, forest, 'corps', own.x + 4, own.y + 4)).toBe(null);
  });

  it('goes nowhere once a turn of the days took it off the wall', () => {
    expect(on('gone', 'b2')).toBe(null);
  });
});

it('puts a unit before another of its command, or last', () => {
  expect(orderWith(forest, 'b1', 'n2', 'n1')).toEqual(['n2', 'n1']);
  expect(orderWith(forest, 'b1', 'n3', null)).toEqual(['n1', 'n2', 'n3']);
  expect(orderWith(forest, null, 'n3', 'alone')).toEqual(['n3', 'alone']);
});
