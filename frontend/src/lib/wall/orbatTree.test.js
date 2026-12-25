import { describe, expect, it } from 'vitest';
import { heldAt, readFacts, treeAt } from './day.js';
import { bigCase, day, orbatCase } from './orbat.fixture.js';
import { below, disputedAt, forcesAt, isNews, readLives, readOut, readTree, strengthAt } from './orbatTree.js';

const shape = (node) => (node.units.length ? { [node.id]: node.units.map(shape) } : node.id);
const read = (sample, on) => forcesAt(readTree(sample.facts), sample.spec, day(on));

const BRIGADES = {
  army: [null, null, 'Orsenian Army'],
  b41: ['army', 'Bde', '41st Brigade'], b12: ['army', 'brigade', '12th Brigade'],
  n1: ['b41', 'bn', '1st Battalion'], n2: ['b41', 'bn', '2nd Battalion'], n10: ['b41', 'bn', '10th Battalion'], hq: ['b41', 'company', 'Headquarters Company'],
  n5: ['b12', 'battalion', '5th Battalion'],
};

describe('the forces of a day', () => {
  it('puts the biggest first, then who came first, then the names as people count', () => {
    const sample = orbatCase(BRIGADES, [{ states: 'part-of', about: 'n5', joins: 'b41', when: '2026-03-14' }]);
    expect(read(sample, '2026-03-13').forces.map(shape)).toEqual([{ army: [{ b12: ['n5'] }, { b41: ['n1', 'n2', 'n10', 'hq'] }] }]);
    // the one who joins takes its place after those already there
    expect(read(sample, '2026-03-14').forces.map(shape)).toEqual([{ army: ['b12', { b41: ['n1', 'n2', 'n10', 'n5', 'hq'] }] }]);
  });

  it('keeps an order set by hand, and puts after it those it never placed', () => {
    const sample = orbatCase(BRIGADES, [], { orbat: { order: { b41: ['hq', 'n2'], army: ['b41'] } } });
    expect(read(sample, '2026-03-13').forces.map(shape)).toEqual([{ army: [{ b41: ['hq', 'n2', 'n1', 'n10'] }, { b12: ['n5'] }] }]);
  });

  it('draws a force under another once it joined it, never twice', () => {
    const sample = orbatCase({ ...BRIGADES, guard: [null, 'brigade', 'Guards Brigade'], g1: ['guard', 'battalion'] }, [{ states: 'part-of', about: 'guard', joins: 'army', when: '2026-05-01/2026-06-30' }]);
    expect(read(sample, '2026-04-30').forces.map((force) => force.id)).toEqual(['army', 'guard']);
    const joined = read(sample, '2026-05-01');
    expect(joined.forces.map((force) => force.id)).toEqual(['army']);
    expect(joined.nodes.get('g1').force).toBe('army');
    expect(read(sample, '2026-07-01').forces.map((force) => force.id)).toEqual(['army', 'guard']);
  });

  it('keeps aside a unit nobody commands that was put on the wall, until somebody does', () => {
    const sample = orbatCase(BRIGADES, [{ states: 'part-of', about: 'n5', joins: null, when: '2026-04-01' }], { orbat: { loose: ['n5'] } });
    expect(read(sample, '2026-03-31').loose).toEqual([]);
    expect(read(sample, '2026-04-01').loose.map((node) => node.id)).toEqual(['n5']);
    expect(read(sample, '2026-04-01').nodes.get('n5')).toMatchObject({ parent: null, force: null });
  });

  it('leaves out what the wall hides, with all under it', () => {
    const sample = orbatCase(BRIGADES, [], { orbat: { hidden: ['b41'] } });
    expect([...read(sample, '2026-03-01').nodes.keys()].sort()).toEqual(['army', 'b12', 'n5']);
  });

  it('keeps an ended unit under the command it had, and a merged one too', () => {
    const sample = orbatCase(BRIGADES, [
      { states: 'ended', about: 'n1', condition: 'destroyed', when: '2026-05-22' },
      { states: 'ended', about: 'n2', joins: 'n10', when: '2026-05-22/2026-06-30' },
    ]);
    const gone = (on) => [...read(sample, on).nodes.values()].filter((node) => node.gone).map((node) => node.id);
    expect(gone('2026-05-21')).toEqual([]);
    expect(gone('2026-05-22')).toEqual(['n1', 'n2']);
    expect(gone('2026-07-01')).toEqual(['n1']);
    expect(read(sample, '2026-06-01').nodes.get('n1').parent).toBe('b41');
  });

  it('cuts a ring of commands at the force the wall starts with, and marks it', () => {
    const sample = orbatCase(BRIGADES, [{ states: 'part-of', about: 'army', joins: 'n1', when: '2026-05-01' }]);
    const { forces, nodes } = read(sample, '2026-05-02');
    expect(forces.map((force) => force.id)).toEqual(['army']);
    expect(nodes.get('army').loop).toBe(true);
    expect(nodes.size).toBe(8);
  });

  it('reads the same parents as day.js, on every day a large case changes', () => {
    const sample = bigCase({ size: 200 });
    const tree = readTree(sample.facts);
    for (const on of [tree.turns[0] - 1, ...tree.turns]) {
      const { parent } = treeAt(sample.facts, on);
      const forest = forcesAt(tree, sample.spec, on);
      for (const [id, node] of forest.nodes) if (node.depth) expect(node.parent).toBe(parent.get(id).target);
      expect(forest.nodes.size).toBe(200);
    }
  });

  it('knows the most units a command ever had at once', () => {
    const sample = orbatCase(BRIGADES, [{ states: 'part-of', about: 'n5', joins: 'b41', when: '2026-03-14/2026-03-31' }, { states: 'part-of', about: 'n1', joins: 'b12', when: '2026-04-01' }]);
    const { peak, turns } = readTree(sample.facts);
    expect([peak.get('b41'), peak.get('b12')]).toEqual([5, 2]);
    expect(turns).toEqual([day('2026-03-14'), day('2026-04-01')]);
  });
});

describe('a unit only proposed', () => {
  const offered = (changes = {}) => {
    const sample = orbatCase({ ...BRIGADES, new: [null, 'battalion', '99th Battalion'] });
    sample.spec.orbat.roots = ['army'];
    sample.scene.links.push({ id: 'offer', type: 'part-of', from: 'new', to: 'b41', confidence: null, nature: null, status: 'suggested', ...changes });
    return { ...sample, facts: readFacts(sample.scene) };
  };

  it('hangs under the command proposed for it, marked, and moves nothing the case holds', () => {
    const { nodes } = read(offered(), '2026-02-01');
    expect(nodes.get('new')).toMatchObject({ parent: 'b41', offer: { kind: 'link', id: 'offer' } });
    expect(nodes.get('n1').offer).toBe(null);
    expect(read(offered({ from: 'n1', to: 'b12' }), '2026-02-01').nodes.get('n1').parent).toBe('b41');
  });
});

describe('what a unit has and hides', () => {
  const sample = orbatCase(BRIGADES, [
    { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 22, when: '2026-02-01' },
    { states: 'equipped-with', about: 'n1', joins: 'tank', count: 4, when: '2026-02-01' },
    { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 3, condition: 'destroyed', when: '2026-03-28' },
    { states: 'led-by', about: 'n2', joins: 'radko', when: '2026-04-10' },
    { states: 'led-by', about: 'n2', joins: 'oren', when: '2026-04-10' },
  ], { people: { radko: 'Radko Vescar', oren: 'Oren Falk' } });
  const { facts, spec } = sample;
  const lives = readLives(facts);

  it('counts what was seen and lost by a day', () => {
    expect(strengthAt(facts, 'n1', day('2026-02-01'))).toEqual({ seen: 26, lost: 0, since: 0 });
    expect(strengthAt(facts, 'n1', day('2026-03-28'))).toEqual({ seen: 26, lost: 3, since: 3 });
    expect(strengthAt(facts, 'n2', day('2026-03-28'))).toEqual({ seen: null, lost: 0, since: 0 });
  });

  it('tells what a folded command hides that day', () => {
    const inside = (on) => readOut(readTree(facts), lives, forcesAt(readTree(facts), spec, day(on)), day(on)).get('b41').inside;
    expect(inside('2026-02-15')).toEqual({ units: 4, seen: 26, since: 0, lost: 0, news: true, disputed: false });
    expect(inside('2026-04-10')).toEqual({ units: 4, seen: 26, since: 3, lost: 3, news: true, disputed: true });
    expect(inside('2026-07-10')).toEqual({ units: 4, seen: 26, since: 3, lost: 3, news: false, disputed: true });
  });

  it('never counts the same vehicles twice when a command and its units are both counted', () => {
    const both = orbatCase(BRIGADES, [
      { states: 'equipped-with', about: 'b41', joins: 'ifv', count: 40, when: '2026-02-01' },
      { states: 'equipped-with', about: 'b41', joins: 'ifv', count: 2, condition: 'destroyed', when: '2026-02-03' },
      { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 22, when: '2026-02-01' },
      { states: 'equipped-with', about: 'n2', joins: 'ifv', count: 20, when: '2026-02-01' },
      { states: 'equipped-with', about: 'n2', joins: 'ifv', count: 5, condition: 'abandoned', when: '2026-02-04' },
    ]);
    const on = day('2026-03-01');
    const totals = readOut(readTree(both.facts), readLives(both.facts), forcesAt(readTree(both.facts), both.spec, on), on);
    expect(totals.get('b41')).toMatchObject({ units: 4, seen: 42, lost: 5 });
    expect(totals.get('army')).toMatchObject({ units: 7, seen: 42, lost: 5 });
    expect(totals.get('n5')).toMatchObject({ units: 0, seen: null, lost: 0 });
  });

  describe('losses, where they were suffered', () => {
    const moved = orbatCase(BRIGADES, [
      { states: 'equipped-with', about: 'n5', joins: 'ifv', count: 30, when: '2026-01-01' },
      { states: 'equipped-with', about: 'n5', joins: 'ifv', count: 4, condition: 'destroyed', when: '2026-02-10' },
      { states: 'part-of', about: 'n5', joins: 'b41', when: '2026-03-01' },
      { states: 'equipped-with', about: 'n5', joins: 'ifv', count: 2, condition: 'destroyed', when: '2026-03-09' },
    ]);
    const lost = (sample, on, id) => readOut(readTree(sample.facts), readLives(sample.facts), forcesAt(readTree(sample.facts), sample.spec, day(on)), day(on)).get(id).lost;

    it('stay with the command a unit had then, and never count twice over both', () => {
      expect(['b12', 'b41', 'army'].map((id) => lost(moved, '2026-02-28', id))).toEqual([4, 0, 4]);
      expect(['b12', 'b41', 'army', 'n5'].map((id) => lost(moved, '2026-03-20', id))).toEqual([4, 2, 6, 6]);
    });

    it('come back with a unit only lent for a while, each part in its place', () => {
      const lent = orbatCase(BRIGADES, [
        { states: 'part-of', about: 'n5', joins: 'b41', when: '2026-03-01/2026-03-31' },
        { states: 'equipped-with', about: 'n5', joins: 'ifv', count: 3, condition: 'destroyed', when: '2026-03-15' },
        { states: 'equipped-with', about: 'n5', joins: 'ifv', count: 1, condition: 'destroyed', when: '2026-04-15' },
        { states: 'equipped-with', about: 'n5', joins: 'tank', condition: 'destroyed' },
      ]);
      expect(['b12', 'b41'].map((id) => lost(lent, '2026-03-20', id))).toEqual([0, 4]);
      // what nobody dated goes with where the unit stands
      expect(['b12', 'b41'].map((id) => lost(lent, '2026-05-01', id))).toEqual([2, 3]);
    });

    it('leave out what was taken off this wall', () => {
      const less = { ...moved, spec: { ...moved.spec, orbat: { ...moved.spec.orbat, hidden: ['n5'] } } };
      expect(lost(less, '2026-03-20', 'army')).toBe(0);
    });
  });

  it('tells what is left from the last count, not from every loss there ever was', () => {
    const recount = orbatCase(BRIGADES, [
      { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 30, when: '2026-01-01' },
      { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 12, condition: 'destroyed', when: '2026-02-01' },
      { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 25, when: '2026-03-01' },
      { states: 'equipped-with', about: 'n1', joins: 'ifv', count: 5, condition: 'destroyed', when: '2026-04-01' },
    ]);
    expect(strengthAt(recount.facts, 'n1', day('2026-03-01'))).toEqual({ seen: 25, lost: 12, since: 0 });
    expect(strengthAt(recount.facts, 'n1', day('2026-04-02'))).toEqual({ seen: 25, lost: 17, since: 5 });
  });

  it('says which answers are disputed, and what changed lately', () => {
    expect(disputedAt(facts, 'n2', day('2026-04-10'))).toEqual(['led-by']);
    expect(heldAt(facts, 'led-by', 'n2', day('2026-04-10')).rivals).toHaveLength(1);
    expect([isNews(lives, 'n1', day('2026-01-27')), isNews(lives, 'n1', day('2026-04-01')), isNews(lives, 'n10', day('2026-04-01'))]).toEqual([false, true, false]);
    expect(lives.get('n1')).toEqual({ lost: 3, disputed: false, turns: [day('2026-02-01'), day('2026-02-01'), day('2026-03-28')] });
    expect(lives.get('n2').disputed).toBe(true);
  });

  it('walks everything under a unit', () => {
    expect([...below(read(sample, '2026-02-01').forces[0])]).toHaveLength(7);
  });
});
