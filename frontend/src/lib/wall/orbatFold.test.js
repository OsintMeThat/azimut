import { describe, expect, it } from 'vitest';
import { day, orbatCase } from './orbat.fixture.js';
import { above, foldedOf, foldOrder } from './orbatFold.js';
import { planOrbat, readDays } from './orbat.js';
import { forcesAt, readLives, readTree } from './orbatTree.js';

/** A corps of two brigades; the companies of its battalions differ in what happened to them. */
const UNITS = {
  army: [null], corps: ['army', 'corps'], other: ['army', 'corps'],
  b1: ['corps', 'brigade'], b2: ['corps', 'brigade'],
  n1: ['b1', 'battalion'], n2: ['b1', 'battalion'], n3: ['b2', 'battalion'], n4: ['b2', 'battalion'],
  c1: ['n1', 'company'], c2: ['n2', 'company'], c3: ['n3', 'company'], c4: ['n4', 'company'],
};
const SAID = [
  { states: 'equipped-with', about: 'c1', joins: 'ifv', count: 2, condition: 'destroyed', when: '2026-01-10' },
  { states: 'equipped-with', about: 'c2', joins: 'ifv', count: 9, condition: 'destroyed', when: '2026-01-10' },
  { states: 'led-by', about: 'c3', joins: 'radko', when: '2026-09-01' },
];
const people = { radko: 'Radko Vescar', oren: 'Oren Falk' };

function plan({ said = SAID, folds = {}, opened, room, units = UNITS } = {}) {
  const { facts, spec } = orbatCase(units, said, { orbat: { folds }, people });
  const tree = readTree(facts);
  const days = readDays(tree, spec, day('2026-09-24'));
  return [...planOrbat({ tree, days, lives: readLives(facts), spec, opened, room }).folded].sort();
}
const order = (said, units = UNITS) => {
  const { facts, spec } = orbatCase(units, said, { people });
  return foldOrder(forcesAt(readTree(facts), spec, day('2026-09-24')), readLives(facts));
};

describe('the folding rule', () => {
  it('folds nothing while the whole tree fits at a size that reads', () => {
    expect(plan({ room: { w: 1600, h: 900 } })).toEqual([]);
  });

  it('folds the smallest levels first, and only as many as it takes', () => {
    const some = plan({ room: { w: 1600, h: 360 } });
    expect(some.length).toBeGreaterThan(0);
    expect(some.length).toBeLessThan(4);
    expect(some.every((id) => id.startsWith('n'))).toBe(true);
    expect(plan({ room: { w: 1600, h: 260 } })).toEqual(expect.arrayContaining(['n1', 'n2', 'n3', 'n4']));
  });

  it('takes the calmest of a level first: few losses, nothing new, nothing disputed', () => {
    // n4 has nothing, n1 lost 2, n2 lost 9, n3 has news
    expect(order(SAID).slice(0, 4)).toEqual(['n4', 'n1', 'n2', 'n3']);
    const disputed = [...SAID, { states: 'led-by', about: 'c4', joins: 'radko', when: '2026-09-02' }, { states: 'led-by', about: 'c4', joins: 'oren', when: '2026-09-02' }];
    expect(order(disputed).slice(0, 4)).toEqual(['n1', 'n2', 'n3', 'n4']);
  });

  it('puts a level before a bigger one however restless it is, and never folds a force', () => {
    expect(order(SAID)).toEqual(['n4', 'n1', 'n2', 'n3', 'b1', 'b2', 'corps']);
  });

  it('reads how high a unit stands from what is under it when its size is not known', () => {
    const firm = { firm: [null], sales: ['firm'], works: ['firm'], line: ['works'], shift: ['line'] };
    expect(order([], firm)).toEqual(['line', 'works']);
  });

  it('keeps what was folded or opened by hand, whatever the room', () => {
    expect(plan({ folds: { b1: true }, room: { w: 5000, h: 5000 } })).toEqual(['b1']);
    const tight = plan({ folds: { n4: false, n1: false }, room: { w: 200, h: 100 } });
    expect(tight).not.toContain('n4');
    expect(tight).not.toContain('n1');
    expect(tight).toContain('n2');
  });

  it('opens what a search, a gap or a turn of the day asks for, even folded by hand', () => {
    expect(plan({ folds: { b1: true }, opened: new Set(['b1', 'n1']), room: { w: 5000, h: 5000 } })).toEqual([]);
    const tight = plan({ opened: new Set(['corps', 'b1', 'n1']), room: { w: 200, h: 100 } });
    for (const id of ['corps', 'b1', 'n1']) expect(tight).not.toContain(id);
  });

  it('knows what to open for a unit to show', () => {
    const { facts, spec } = orbatCase(UNITS);
    expect(above(forcesAt(readTree(facts), spec, 0), 'c1')).toEqual(['n1', 'b1', 'corps', 'army']);
  });

  it('chooses the same whatever the day being read', () => {
    const { facts, spec } = orbatCase(UNITS, SAID, { people });
    const tree = readTree(facts);
    const at = (on) => [...planOrbat({ tree, days: readDays(tree, spec, day(on)), lives: readLives(facts), spec, room: { w: 1600, h: 360 } }).folded];
    expect(at('2026-01-01')).toEqual(at('2026-09-24'));
  });

  it('stops at the first count that fits, and folds all it may when none does', () => {
    const asked = [];
    const fits = (folded) => { asked.push(folded.size); return folded.size >= 3; };
    expect([...foldedOf({ order: ['a', 'b', 'c', 'd', 'e'], fits })]).toEqual(['a', 'b', 'c']);
    expect(asked.length).toBeLessThan(6);
    expect([...foldedOf({ order: ['a', 'b'], fits: () => false })]).toEqual(['a', 'b']);
    expect([...foldedOf({ order: [], fits: () => false })]).toEqual([]);
  });
});
