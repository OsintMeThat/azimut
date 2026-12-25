import { describe, expect, it } from 'vitest';
import { bigCase, day, dice, orbatCase } from './orbat.fixture.js';
import { drawOrbat, planOrbat, readDays } from './orbat.js';
import { CARD, layoutOrbat, pathOf } from './orbatLayout.js';
import { forcesAt, readLives, readTree } from './orbatTree.js';

function open(sample, { room = null, on = '2026-09-24', opened } = {}) {
  const tree = readTree(sample.facts);
  const plan = planOrbat({ tree, days: readDays(tree, sample.spec, day(on)), lives: readLives(sample.facts), spec: sample.spec, room, opened });
  return (iso = on) => drawOrbat({ tree, spec: sample.spec, plan, day: typeof iso === 'number' ? iso : day(iso) });
}
const touching = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
function overlaps(boxes) {
  const sorted = [...boxes].sort((a, b) => a.y - b.y);
  const out = [];
  sorted.forEach((a, i) => {
    for (let j = i + 1; j < sorted.length && sorted[j].y < a.y + a.h; j++) if (touching(a, sorted[j])) out.push([a.id, sorted[j].id]);
  });
  return out;
}
const inside = (box, zone) => box.x >= zone.x && box.y >= zone.y && box.x + box.w <= zone.x + zone.w && box.y + box.h <= zone.y + zone.h;

/** Any tree at all: sizes known or not, wide or deep. */
function anyCase(seed) {
  const roll = dice(seed);
  const sizes = [null, null, 'company', 'battalion', 'regiment', 'brigade', 'division', 'Night shift'];
  const units = {};
  const ids = [];
  const count = 5 + roll(120);
  for (let i = 0; i < count; i++) {
    const parent = i < 1 + (seed % 4) ? null : roll(5) === 0 ? ids[i - 1] : ids[roll(ids.length)];
    units[`u${i}`] = [parent, sizes[roll(sizes.length)], `Unit ${i}`];
    ids.push(`u${i}`);
  }
  const said = [];
  for (let i = 0; i < count / 4; i++) said.push({ states: 'part-of', about: ids[roll(count)], joins: roll(6) ? ids[roll(count)] : null, when: `2026-0${1 + roll(9)}-1${roll(9)}` });
  const notes = Array.from({ length: roll(9) }, (_, i) => ({ id: `note${i}`, on: roll(4) ? ids[roll(count)] : null, text: 'Seen at the gate, twice. '.repeat(1 + roll(9)) }));
  return orbatCase(units, said.filter((claim) => claim.about !== claim.joins), { orbat: { loose: ids.filter(() => roll(4) === 0), notes } });
}

describe('an order of battle laid out', () => {
  it('never lays a card or a note over another, nor one out of its zone, whatever the tree and the day', () => {
    for (let seed = 1; seed <= 60; seed++) {
      const sample = anyCase(seed);
      const draw = open(sample, { room: seed % 2 ? { w: 1200, h: 700 } : null });
      for (const on of ['2026-01-01', '2026-05-05', '2026-09-24']) {
        const { cards, zones, notes, forest, spare } = draw(on);
        expect(overlaps([...cards.values(), ...notes]), `seed ${seed} on ${on}`).toEqual([]);
        expect(overlaps([...zones, ...notes.filter((note) => !note.on), { id: 'spare', ...spare }]), `the ground of seed ${seed} on ${on}`).toEqual([]);
        for (const note of notes.filter((one) => one.on)) {
          const zone = zones.find((each) => each.id === (forest.nodes.get(note.on).depth ? cards.get(note.on).force ?? 'loose' : note.on));
          expect(inside(note, zone), `seed ${seed}: ${note.id} in ${zone.id}`).toBe(true);
        }
        expect(overlaps(zones), `zones of seed ${seed} on ${on}`).toEqual([]);
        for (const card of cards.values()) {
          expect(card.w).toBeGreaterThanOrEqual(CARD.least);
          const zone = zones.find((each) => each.id === (card.force ?? 'loose'));
          expect(inside(card, zone), `seed ${seed}: ${card.id} in ${zone.id}`).toBe(true);
        }
        if (!(seed % 2)) expect(cards.size).toBe([...forest.nodes.values()].filter((node) => node.depth > 0).length);
      }
    }
  });

  it('draws every unit of a large case once, none over another', () => {
    const { cards, zones } = open(bigCase({ size: 500 }))();
    expect(cards.size).toBe(497);
    expect(overlaps(cards.values())).toEqual([]);
    expect(zones).toHaveLength(3);
  });

  const ARMY = {
    army: [null], corps: ['army', 'corps'], b1: ['corps', 'brigade'], b2: ['corps', 'brigade'], b3: ['corps', 'brigade'],
    n1: ['b1', 'battalion'], n2: ['b1', 'battalion'], n3: ['b1', 'battalion'], n4: ['b2', 'battalion'], n5: ['b3', 'battalion'], c1: ['n1', 'company'],
    foe: [null], g1: ['foe', 'brigade'], g2: ['foe', 'brigade'], m1: ['g1', 'battalion'],
    band: [null], cell: ['band', 'platoon'], gang: [null], crew: ['gang', 'platoon'],
  };

  it('stands the brigades in a row under their corps and lists each one\'s battalions under it', () => {
    const { cards, edges } = open(orbatCase(ARMY))();
    const [b1, b2, b3, n1, n2, c1] = ['b1', 'b2', 'b3', 'n1', 'n2', 'c1'].map((id) => cards.get(id));
    expect([b1.y, b2.y]).toEqual([b3.y, b3.y]);
    expect(b1.x < b2.x && b2.x < b3.x).toBe(true);
    expect(cards.get('corps').x + CARD.w / 2).toBeCloseTo(b2.x + CARD.w / 2);
    expect([n1.x, n2.x]).toEqual([b1.x + 18, b1.x + 18]);
    expect(c1.x).toBe(n1.x + 18);
    expect(c1.y).toBeGreaterThan(n1.y);
    expect(n2.y).toBeGreaterThan(c1.y);
    // a line to every unit but those a zone already holds
    expect(edges.map((edge) => edge.to).sort()).toEqual(['b1', 'b2', 'b3', 'c1', 'm1', 'n1', 'n2', 'n3', 'n4', 'n5']);
  });

  it('puts the forces side by side and stacks the small ones in one column', () => {
    const zones = Object.fromEntries(open(orbatCase(ARMY))().zones.map((zone) => [zone.id, zone]));
    expect(zones.foe.x).toBeGreaterThan(zones.army.x + zones.army.w);
    expect(zones.foe.y).toBe(zones.army.y);
    expect(zones.foe.h).toBe(zones.army.h);
    expect(zones.gang.x).toBe(zones.band.x);
    expect(zones.gang.y).toBeGreaterThan(zones.band.y + zones.band.h);
  });

  it('cuts a long list of battalions into columns under their brigade', () => {
    const units = { army: [null], b: ['army', 'brigade'] };
    for (let i = 0; i < 24; i++) units[`n${i}`] = ['b', 'battalion', `${i + 1}th Battalion`];
    const { cards } = open(orbatCase(units))();
    const own = [...cards.values()].filter((card) => card.id.startsWith('n'));
    expect(new Set(own.map((card) => card.x)).size).toBe(3);
    expect(Math.max(...own.map((card) => card.y + card.h)) - cards.get('b').y).toBeLessThan(700);
    for (const card of own) expect(card.y).toBeGreaterThan(cards.get('b').y + cards.get('b').h);
  });

  it('wraps a long row of brigades under their corps', () => {
    const units = { army: [null], corps: ['army', 'corps'] };
    for (let i = 0; i < 14; i++) units[`b${i}`] = ['corps', 'brigade'];
    const { cards, box } = open(orbatCase(units))();
    expect(new Set([...cards.values()].filter((card) => card.id !== 'corps').map((card) => card.y)).size).toBeGreaterThan(1);
    expect(box.w).toBeLessThan(2400);
  });

  it('sets apart the units nobody commands', () => {
    const { zones, cards } = open(orbatCase({ ...ARMY, lost: [null, 'company'] }, [], { orbat: { roots: ['army'], loose: ['lost'] } }))();
    expect(zones.map((zone) => [zone.id, zone.loose])).toEqual([['army', false], ['loose', true]]);
    expect(cards.get('lost').force).toBeNull();
  });

  it('gives a force with nothing in it a zone to be filled', () => {
    const { zones, box } = open(orbatCase({ army: [null] }))();
    const [{ foot, h }] = zones;
    // its name, then the button that adds the first one
    expect(foot).toBeGreaterThan(50);
    expect(h - foot).toBeGreaterThan(40);
    expect(box.h).toBe(h);
  });

  it('keeps the button of a force under its last unit, and room for the next force beside them', () => {
    const { zones, cards, spare } = open(orbatCase(ARMY))();
    for (const zone of zones) {
      const own = [...cards.values()].filter((card) => card.force === zone.id);
      expect(zone.y + zone.foot).toBeGreaterThan(Math.max(...own.map((card) => card.y + card.h)));
      expect(zone.foot).toBeLessThan(zone.h);
    }
    expect(spare.x).toBeGreaterThan(Math.max(...zones.map((zone) => zone.x + zone.w)));
  });

  it('writes a note under its unit, at the head of its force, or under them all, and makes room for it', () => {
    const plain = open(orbatCase(ARMY))();
    const notes = [{ id: 'a', on: 'n1', text: 'Seen twice' }, { id: 'b', on: 'foe', text: 'Ask again' }, { id: 'c', on: null, text: 'To read' }];
    const { cards, zones, notes: drawn, box } = open(orbatCase(ARMY, [], { orbat: { notes } }))();
    const [a, b, c] = ['a', 'b', 'c'].map((id) => drawn.find((note) => note.id === id));
    const [n1, c1] = [cards.get('n1'), cards.get('c1')];
    expect([a.x > n1.x, a.y >= n1.y + n1.h, a.y + a.h <= c1.y]).toEqual([true, true, true]);
    expect(c1.y - plain.cards.get('c1').y).toBeGreaterThanOrEqual(a.h);
    const foe = zones.find((zone) => zone.id === 'foe');
    expect([b.y > foe.y, b.y + b.h <= cards.get('g1').y]).toEqual([true, true]);
    expect(c.y).toBeGreaterThan(Math.max(...zones.map((zone) => zone.y + zone.h)));
    expect(box.h).toBe(c.y + c.h);
  });

  it('leaves out the note of a unit folded away', () => {
    const notes = [{ id: 'a', on: 'c1', text: 'Seen twice' }];
    expect(open(orbatCase(ARMY, [], { orbat: { notes, folds: { n1: true } } }))().notes).toEqual([]);
  });

  it('moves nothing between two days but what changed and what it left or joined', () => {
    const sample = orbatCase(ARMY, [{ states: 'part-of', about: 'n2', joins: 'b3', when: '2026-03-14' }, { states: 'part-of', about: 'g2', joins: null, when: '2026-04-01' }]);
    const draw = open(sample);
    const [before, after] = [draw('2026-03-13'), draw('2026-03-14')];
    const moved = [...before.cards.keys()].filter((id) => ['x', 'y'].some((side) => before.cards.get(id)[side] !== after.cards.get(id)?.[side]));
    expect(moved.sort()).toEqual(['n2', 'n3']);
    expect(after.zones).toEqual(before.zones);
    // a brigade leaving one force moves nothing of the others
    const later = draw('2026-04-01');
    expect(later.zones).toEqual(before.zones);
    for (const id of ['b1', 'n4', 'cell', 'crew']) expect(later.cards.get(id)).toEqual(after.cards.get(id));
  });

  it('leaves the other commands where they are on every turn of a large case', () => {
    const sample = bigCase({ size: 300, seed: 3 });
    const { turns } = readTree(sample.facts);
    const draw = open(sample);
    let last = draw(turns[0] - 1);
    for (const on of turns) {
      const next = draw(on);
      expect(next.zones).toEqual(last.zones);
      const touched = new Set();
      for (const [id, node] of next.forest.nodes) {
        const was = last.forest.nodes.get(id)?.parent;
        if (was !== node.parent) for (const command of [node.parent, was]) touched.add(command);
      }
      for (const [id, card] of next.cards) {
        let command = card.parent;
        while (command && !touched.has(command)) command = next.forest.nodes.get(command)?.parent;
        if (command || touched.has(id)) continue;
        expect([id, card.x, card.y]).toEqual([id, last.cards.get(id).x, last.cards.get(id).y]);
      }
      last = next;
    }
  });

  it('gives the place a line of its own only on the cards that need one', () => {
    const sample = orbatCase(ARMY);
    const tree = readTree(sample.facts);
    const forest = forcesAt(tree, sample.spec, 0);
    const plain = layoutOrbat({ forest, tree });
    const sited = layoutOrbat({ forest, tree, sites: new Set(['n1']) });
    expect(sited.cards.get('n1').h - plain.cards.get('n1').h).toBe(CARD.site);
    expect(sited.cards.get('n2').h).toBe(plain.cards.get('n2').h);
  });

  it('draws five hundred units in a few milliseconds', () => {
    const sample = bigCase({ size: 500 });
    const draw = open(sample);
    const { turns } = readTree(sample.facts);
    draw();
    const start = performance.now();
    for (let i = 0; i < 40; i++) draw(turns[i % turns.length]);
    const each = (performance.now() - start) / 40;
    console.info(`a day of 500 units: ${each.toFixed(2)} ms`);
    expect(each).toBeLessThan(40);
  });
});

describe('a line through right angles', () => {
  it('rounds its corners and drops what goes nowhere', () => {
    expect(pathOf([[0, 0], [0, 0], [0, 20], [40, 20]])).toBe('M0 0L0 12Q0 20 8 20L40 20');
    expect(pathOf([[0, 0], [0, 6], [4, 6]])).toBe('M0 0L0 3Q0 6 2 6L4 6');
    expect(pathOf([[5, 5], [5, 5]])).toBe('');
  });
});
