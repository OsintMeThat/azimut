import { describe, expect, it } from 'vitest';
import { carry } from './specMerge.js';
import { emptySpec } from './spec.js';

const wall = (change) => {
  const spec = emptySpec();
  spec.people.cards = { a: { x: 0, y: 0 }, b: { x: 100, y: 0 } };
  spec.people.groups = [{ id: 'g1', name: 'Family', of: ['a', 'b'] }];
  spec.orbat.roots = ['army'];
  change?.(spec);
  return spec;
};

describe('carrying a change over', () => {
  it('takes a step back without what was done since', () => {
    const before = wall();
    const after = wall((spec) => { spec.people.cards.a.x = 50; spec.people.cards.c = { x: 9, y: 9 }; });
    const now = wall((spec) => { spec.people.cards = { a: { x: 50, y: 0 }, b: { x: 100, y: 300 }, c: { x: 9, y: 9 } }; spec.day = '2026-03-01'; spec.camera = { people: { x: 1, y: 2, k: 1 } }; });
    carry(now, after, before);
    expect(now.people.cards).toEqual({ a: { x: 0, y: 0 }, b: { x: 100, y: 300 } });
    expect(now.day).toBe('2026-03-01');
    expect(now.camera.people.k).toBe(1);
  });

  it('keeps what both tabs did', () => {
    const base = wall();
    const mine = wall((spec) => { spec.people.groups[0].name = 'The Vescars'; spec.people.groups.push({ id: 'g2', name: 'Supply', of: [] }); spec.orbat.roots = ['army', 'police']; });
    const theirs = wall((spec) => { spec.people.groups[0].of = ['a']; spec.orbat.roots = ['army', 'navy']; spec.people.free = [{ id: 'f1', kind: 'note', text: 'x', x: 0, y: 0 }]; });
    carry(theirs, base, mine);
    expect(theirs.people.groups).toEqual([{ id: 'g1', name: 'The Vescars', of: ['a'] }, { id: 'g2', name: 'Supply', of: [] }]);
    expect(theirs.orbat.roots).toEqual(['army', 'navy', 'police']);
    expect(theirs.people.free).toHaveLength(1);
  });

  it('puts an order set by hand as it was asked, and drops what was removed', () => {
    const base = wall((spec) => { spec.orbat.order = { army: ['b1', 'b2', 'b3'] }; });
    const mine = wall((spec) => { spec.orbat.order = { army: ['b3', 'b1', 'b2'] }; spec.people.groups = []; delete spec.people.cards.b; });
    const theirs = wall((spec) => { spec.orbat.order = { army: ['b1', 'b2', 'b3'] }; });
    carry(theirs, base, mine);
    expect(theirs.orbat.order.army).toEqual(['b3', 'b1', 'b2']);
    expect(theirs.people.groups).toEqual([]);
    expect(Object.keys(theirs.people.cards)).toEqual(['a']);
  });

  it('brings a thing back whole, and leaves gone what the other side deleted', () => {
    const note = { id: 'f1', kind: 'note', text: 'Who paid?', x: 0, y: 0 };
    const now = wall();
    carry(now, wall(), wall((spec) => { spec.people.free = [note]; }));
    expect(now.people.free).toEqual([note]);
    const theirs = wall();
    carry(theirs, wall((spec) => { spec.people.free = [note]; }), wall((spec) => { spec.people.free = [{ ...note, text: 'Who?' }]; }));
    expect(theirs.people.free).toEqual([]);
  });
});
