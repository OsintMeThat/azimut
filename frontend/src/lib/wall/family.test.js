import { describe, expect, it } from 'vitest';
import { readFacts } from './day.js';
import { familyAt, hiddenBy, planFamily, readKin } from './family.js';
import { layoutFamily, PERSON, settleRow } from './familyLayout.js';
import { rangeOf, siblingWords, yearsOf } from './familyTree.js';
import { day, dice } from './orbat.fixture.js';
import { above } from './orbatFold.js';
import { emptySpec } from './spec.js';

/**
 * `people` is `{ id: 'born/died' | '' }`, `ties` `'josse+hedda'` for a couple and `'josse>edric'`
 * for a parent, `said` the statements that matter.
 */
function clan(people, ties = [], said = [], { roots = [Object.keys(people)[0]], folds = {} } = {}) {
  const entities = Object.fromEntries(Object.entries(people).map(([id, years]) => {
    const [born, died] = years.split('/');
    return [id, { id, type: 'person', label: id, attrs: { ...(born ? { born } : {}), ...(died ? { died } : {}) }, status: 'confirmed', picture: null }];
  }));
  const links = ties.map((tie, i) => {
    const [from, to] = tie.split(/[+>]/);
    return { id: `l${i + 1}`, type: tie.includes('+') ? 'partner-of' : 'parent-of', from, to, confidence: 3, nature: null, status: 'confirmed' };
  });
  const statements = said.map((claim, i) => ({ id: `s${i + 1}`, label: '', joins: null, at: null, value: null, confidence: 'certain', cites: [], contradicts: [], status: 'confirmed', ...claim, when: claim.when ? { raw: claim.when, start: claim.when.split('/')[0], end: claim.when.split('/')[1] ?? null } : null }));
  const facts = readFacts({ entities, links, statements, sources: {}, outside: {} });
  const spec = emptySpec('family');
  spec.family = { roots, folds };
  return { facts, spec, kin: readKin(facts, roots) };
}
const open = (sample, options = {}) => planFamily({ kin: sample.kin, spec: sample.spec, ...options });
const centre = (card) => card.x + card.w / 2;
const overlaps = (cards) => {
  const list = [...cards.values()];
  return list.flatMap((a, i) => list.slice(i + 1).filter((b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h).map((b) => [a.id, b.id]));
};
/** How many times two lines to children cross, one going across another going down. */
function crossings(lines) {
  const parts = lines.flatMap((line) => line.points.slice(1).map((to, i) => ({ line: line.union ?? line.id, from: line.points[i], to })));
  const flat = parts.filter(({ from, to }) => from[1] === to[1] && from[0] !== to[0]);
  const down = parts.filter(({ from, to }) => from[0] === to[0] && from[1] !== to[1]);
  let count = 0;
  for (const a of flat) {
    for (const b of down) {
      if (a.line === b.line) continue;
      const [x, y] = [b.from[0], a.from[1]];
      if (x > Math.min(a.from[0], a.to[0]) && x < Math.max(a.from[0], a.to[0]) && y > Math.min(b.from[1], b.to[1]) && y < Math.max(b.from[1], b.to[1])) count += 1;
    }
  }
  return count;
}

/** Four generations: Josse and Hedda, their children, a partner with parents of their own, half-siblings. */
const PEOPLE = {
  edric: '1951/2019', josse: '1920/1990', hedda: '1924', tilda: '1949', sanna: '1955', bram: '1925', mirel: '1930',
  ilse: '1984', anselm: '1980', luc: '1978', vera: '1960', petra: '1992', noor: '2010', kasper: '2012',
};
const TIES = [
  'josse+hedda', 'josse>edric', 'hedda>edric', 'josse>tilda', 'hedda>tilda',
  'edric+sanna', 'bram+mirel', 'bram>sanna', 'mirel>sanna',
  'edric>ilse', 'sanna>ilse', 'edric>anselm', 'sanna>anselm', 'edric+vera', 'edric>petra', 'vera>petra',
  'ilse+luc', 'ilse>noor', 'luc>noor', 'ilse>kasper', 'luc>kasper',
];

describe('a family laid out', () => {
  const sample = clan(PEOPLE, TIES);
  const { cards, lines, unions, box } = open(sample);

  it('puts everybody tied to the one it starts from, one row to a generation', () => {
    expect(cards.size).toBe(14);
    const rows = Object.groupBy([...cards.values()], (card) => card.row);
    expect(Object.values(rows).map((row) => row.map((card) => card.id).sort())).toEqual([
      ['bram', 'hedda', 'josse', 'mirel'], ['edric', 'sanna', 'tilda', 'vera'], ['anselm', 'ilse', 'luc', 'petra'], ['kasper', 'noor'],
    ]);
    expect(overlaps(cards)).toEqual([]);
    expect(box).toMatchObject({ x: 0, y: 0 });
  });

  it('stands somebody with two partners between them, the children of each under each', () => {
    const [left, mid, right] = [cards.get('sanna'), cards.get('edric'), cards.get('vera')].sort((a, b) => a.x - b.x);
    expect(mid.id).toBe('edric');
    const [near, far] = [left, right].map((card) => (card.id === 'vera' ? ['petra'] : ['anselm', 'ilse']));
    expect(Math.max(...near.map((id) => centre(cards.get(id))))).toBeLessThan(Math.min(...far.map((id) => centre(cards.get(id)))));
  });

  it('crosses no line where it can be avoided', () => {
    expect(crossings(lines)).toBe(0);
  });

  it('ends every line on the card it is about', () => {
    for (const line of lines) {
      const to = cards.get(line.to);
      const end = line.points.at(-1);
      expect(end[0]).toBeGreaterThanOrEqual(to.x);
      expect(end[0]).toBeLessThanOrEqual(to.x + to.w);
      if (line.kind === 'child') expect(end[1]).toBe(to.y);
    }
    expect(lines.filter((line) => line.kind === 'couple')).toHaveLength(5);
    expect(unions.filter((union) => union.unknown)).toEqual([]);
  });

  it('centres a couple over its children, and an only child under its parents', () => {
    const small = open(clan({ a: '1950', b: '1951', c: '1980', d: '1982' }, ['a+b', 'a>c', 'b>c', 'a>d', 'b>d'])).cards;
    expect((centre(small.get('a')) + centre(small.get('b'))) / 2).toBeCloseTo((centre(small.get('c')) + centre(small.get('d'))) / 2, 0);
    const one = open(clan({ a: '1950', b: '1951', c: '1980' }, ['a+b', 'a>c', 'b>c'])).cards;
    expect((centre(one.get('a')) + centre(one.get('b'))) / 2).toBeCloseTo(centre(one.get('c')), 0);
  });

  it('keeps brothers and sisters in one row when one of them married a generation down', () => {
    const { cards: small } = open(clan({ ...PEOPLE, oren: '1980', ivo: '1945' }, [...TIES, 'ivo>luc', 'ivo>oren']));
    expect(small.get('oren').y).toBe(small.get('luc').y);
    expect(small.get('ivo').y).toBe(small.get('edric').y);
  });

  it('puts the eldest first', () => {
    const { cards: small } = open(clan({ a: '1950', late: '1990', early: '1975', mid: '1980' }, ['a>late', 'a>early', 'a>mid']));
    expect(['early', 'mid', 'late'].map((id) => small.get(id).x)).toEqual([...['early', 'mid', 'late'].map((id) => small.get(id).x)].sort((a, b) => a - b));
  });

  it('marks the parent nobody knows, and asks nothing when both are', () => {
    const { unions: one } = open(clan({ a: '1950', c: '1980' }, ['a>c']));
    expect(one).toMatchObject([{ a: 'a', b: null, unknown: { x: PERSON.w / 2 } }]);
  });

  it('ties two people who only have a child together, without saying they were a couple', () => {
    const { lines: drawn, unions: one } = open(clan({ a: '1950', b: '1952', c: '1980' }, ['a>c', 'b>c']));
    expect(one[0].tie).toBeNull();
    expect(drawn.map((line) => line.kind)).toEqual(['couple', 'child']);
  });

  it('stands nobody in the row of their own child, however they married', () => {
    // luc's father married the daughter of luc's wife
    const { cards: small } = open(clan({ a: '1940', luc: '1960', vera: '1945', ilse: '1965' }, ['a>luc', 'luc+vera', 'vera>ilse', 'ilse+a']));
    expect(small.get('luc').y).toBeGreaterThan(small.get('a').y);
    expect(small.get('ilse').y).toBeGreaterThan(small.get('vera').y);
  });

  it('takes the couple among three people said to be the parents', () => {
    const { kin } = clan({ kid: '1980', a: '1950', b: '1951', c: '1952' }, ['a>kid', 'b>kid', 'c>kid', 'b+c']);
    expect(kin.unions.find((union) => union.kids.length)).toMatchObject({ a: 'b', b: 'c', tie: { target: expect.any(String) } });
    expect(kin.others).toMatchObject([{ parent: 'a', child: 'kid' }]);
  });

  it('never lays one card over another, whatever the family', () => {
    for (let seed = 1; seed <= 60; seed++) {
      const roll = dice(seed);
      const people = {};
      const ties = new Set();
      const count = 4 + roll(50);
      for (let i = 0; i < count; i++) people[`p${i}`] = roll(3) ? String(1900 + i * 2) : '';
      for (let i = 1; i < count; i++) {
        const parent = roll(i);
        ties.add(`p${parent}>p${i}`);
        if (roll(2)) ties.add(`p${roll(i)}>p${i}`);
        if (roll(3) === 0) ties.add(`p${roll(i)}+p${i}`);
      }
      const { cards: many, lines: drawn } = open(clan(people, [...ties]));
      expect(many.size, `seed ${seed}`).toBe(count);
      expect(overlaps(many), `seed ${seed}`).toEqual([]);
      for (const line of drawn) for (const point of line.points) expect(point.every(Number.isFinite), `seed ${seed}: ${line.id}`).toBe(true);
    }
  });

  it('has nothing to draw for nobody', () => {
    expect(layoutFamily({ people: [], unions: [] })).toMatchObject({ box: null, lines: [] });
  });
});

describe('what the case is not sure of', () => {
  it('draws one of two people said to be the same parent, and names the other', () => {
    const sample = clan({ tilda: '1980', josse: '1950', luc: '1951', mother: '1953' }, ['mother>tilda'], [
      { states: 'parent-of', about: 'josse', joins: 'tilda', confidence: 'probable' },
      { states: 'parent-of', about: 'luc', joins: 'tilda', confidence: 'probable', contradicts: ['s1'] },
    ]);
    expect(sample.kin.unions).toMatchObject([{ kids: [{ id: 'tilda', disputed: true }] }]);
    expect(sample.kin.others).toHaveLength(1);
    const { lines } = open(sample);
    expect(lines.filter((line) => line.kind === 'other')).toHaveLength(1);
    expect(sample.kin.known.get('tilda').disputed).toBe(true);
  });

  it('leaves out a parent a surer source rules out', () => {
    const { kin } = clan({ ilse: '1984', luc: '1951', anselm: '1955' }, ['luc>ilse'], [
      { states: 'parent-of', about: 'luc', joins: 'ilse', confidence: 'refuted' },
      { states: 'parent-of', about: 'anselm', joins: 'ilse', confidence: 'probable' },
    ], { roots: ['ilse'] });
    expect(kin.unions).toMatchObject([{ a: 'anselm', b: null }]);
  });

  it('draws the line to a child as sure as the less sure of its two parents', () => {
    const { kin } = clan({ c: '1980', a: '1950', b: '1951' }, ['a>c'], [{ states: 'parent-of', about: 'b', joins: 'c', confidence: 'possible' }]);
    expect(kin.unions[0].kids[0].confidence).toBe(1);
  });
});

describe('the family through the years', () => {
  const sample = clan(PEOPLE, TIES, [{ states: 'partner-of', about: 'ilse', joins: 'luc', when: '2005-06-01/2015-03-01' }]);
  const plan = open(sample);
  const on = (iso) => familyAt(plan, day(iso));

  it('holds who is born by the day, and knows who is dead', () => {
    expect([...on('1950-06-01').here].sort()).toEqual(['bram', 'hedda', 'josse', 'mirel', 'tilda']);
    expect(on('2000-01-01').late).toEqual(new Set(['josse']));
    expect(on('2019-06-01').late.has('edric')).toBe(false);
    expect(on('2020-01-01').late.has('edric')).toBe(true);
  });

  it('ties a couple from its day, or from its first child, and says when it was over', () => {
    const couple = (iso) => on(iso).couples.find((union) => [union.a, union.b].includes('ilse') && union.b);
    expect(couple('2004-01-01')).toBeUndefined();
    expect(couple('2006-01-01')).toMatchObject({ over: false, kids: [] });
    expect(couple('2020-01-01').over).toBe(true);
    expect(on('1970-01-01').couples.some((union) => union.a === 'edric' || union.b === 'edric')).toBe(false);
    expect(on('1970-01-01').lines.some((line) => line.kind === 'couple' && line.to === 'edric')).toBe(false);
  });

  it('brings somebody nobody dated in after their parents, or with their first child', () => {
    const { kin } = clan({ a: '1950', b: '', c: '1980', d: '' }, ['a+b', 'a>c', 'b>c', 'c>d']);
    expect(kin.spans.get('b').from).toBe(day('1950-01-01'));
    expect(kin.spans.get('d').from).toBe(day('1980-01-02'));
  });

  it('reads a date with parts of it missing', () => {
    expect(rangeOf('0050')).toEqual({ from: day('0050-01-01'), to: day('0050-12-31') });
    expect(rangeOf('1951')).toEqual({ from: day('1951-01-01'), to: day('1951-12-31') });
    expect(rangeOf('1952-02~')).toEqual({ from: day('1952-02-01'), to: day('1952-02-29') });
    expect(rangeOf('1951-03-04')).toEqual({ from: day('1951-03-04'), to: day('1951-03-04') });
    expect([rangeOf(''), rangeOf('unknown')]).toEqual([null, null]);
    const years = (attrs, iso) => yearsOf({ attrs }, day(iso));
    expect([years({ born: '1951', died: '2019-04' }, '2010-01-01'), years({ born: '1951', died: '2019-04' }, '2019-05-01'), years({ died: '2019' }, '2020-01-01'), years({}, '2020-01-01')])
      .toEqual(['Born 1951', '1951 to 2019', 'Died 2019', '']);
  });
});

describe('a family folded', () => {
  const sample = clan(PEOPLE, TIES);

  it('folds nothing while it fits, then the youngest first', () => {
    expect(open(sample, { room: { w: 1800, h: 900 } }).folded.size).toBe(0);
    const { folded, cards } = open(sample, { room: { w: 1800, h: 330 } });
    expect([...folded]).toEqual(['ilse']);
    expect(cards.has('noor')).toBe(false);
    expect(cards.has('luc')).toBe(true);
  });

  it('takes away the children, all after them and the partners only they tie here', () => {
    expect([...hiddenBy(sample.kin, new Set(['hedda']))].sort()).toEqual(['anselm', 'edric', 'ilse', 'kasper', 'luc', 'noor', 'petra', 'tilda', 'vera']);
    const { inside } = open(clan(PEOPLE, TIES, [], { folds: { hedda: true } }));
    expect(inside.get('hedda')).toMatchObject({ units: 9, disputed: false });
  });

  it('opens the way to somebody folded away', () => {
    expect(above(sample.kin.tree, 'noor')).toEqual(['ilse', 'edric', 'hedda']);
  });

  it('takes away whoever only the partner of somebody gone ties here, and leaves one with a child of their own', () => {
    const { kin } = clan({ hedda: '1924', edric: '1951', vera: '1960', oren: '1961', ilse: '1984' }, ['hedda>edric', 'edric+vera', 'vera+oren']);
    expect([...hiddenBy(kin, new Set(['hedda']))].sort()).toEqual(['edric', 'oren', 'vera']);
    const other = clan({ hedda: '1924', edric: '1951', vera: '1960', ilse: '1984' }, ['hedda>edric', 'edric+vera', 'vera>ilse']);
    expect([...hiddenBy(other.kin, new Set(['hedda']))]).toEqual(['edric']);
    // two who only have a child together: folded with it, the other one has no line left here
    const apart = clan({ edric: '1951', vera: '1960', petra: '1992' }, ['edric>petra', 'vera>petra']);
    expect([...hiddenBy(apart.kin, new Set(['edric']))].sort()).toEqual(['petra', 'vera']);
    expect(open(clan({ edric: '1951', vera: '1960', petra: '1992' }, ['edric>petra', 'vera>petra'], [], { folds: { edric: true } })).inside.get('edric')).toMatchObject({ units: 2 });
  });

  it('asks for no other parent where that one is only folded away', () => {
    const { unions } = layoutFamily({ people: ['vera', 'ilse'], unions: [{ id: 'edric vera', a: 'edric', b: 'vera', kids: [{ id: 'ilse' }], tie: null }] });
    expect(unions).toMatchObject([{ a: 'vera', b: null, unknown: null }]);
  });
});

it('keeps a row in order, each as near its wish as the others allow', () => {
  const item = (want, w = 10) => ({ want, w, gap: 2, weight: 1 });
  expect(settleRow([item(0), item(50), item(100)])).toEqual([0, 50, 100]);
  const [a, b] = settleRow([item(20), item(20)]);
  expect([a, b]).toEqual([14, 26]);
  const row = settleRow([item(30), item(0), item(10)]);
  expect(row[1] - row[0]).toBeCloseTo(12, 6);
  expect(row[2] - row[1]).toBeCloseTo(12, 6);
});

describe('a brother or a sister known by the tie’s words alone', () => {
  const brother = (from, to, words = 'brother of') => ({ states: 'associated-with', about: from, joins: to, value: words });
  it('reads the words, whatever their language, and not those of a marriage', () => {
    expect(['brother of', 'Half-sister of', 'frère de', 'sœur', 'hermana de', 'брат', 'twin of', 'شقيقة'].map(siblingWords)).toEqual(Array(8).fill(true));
    expect(['brother-in-law of', 'beau-frère de', 'cousin of', 'accountant', 'сводный брат', '', null].map(siblingWords)).toEqual(Array(7).fill(false));
  });

  it('stands beside the other under parents nobody knows', () => {
    const plan = open(clan({ oren: '1980', radko: '1984', ilen: '' }, [], [brother('oren', 'radko'), brother('ilen', 'radko', 'sister of')]));
    const [ghost] = plan.unions;
    expect(ghost).toMatchObject({ ghost: true, b: null });
    expect(ghost.kids.map((kid) => kid.id).sort()).toEqual(['ilen', 'oren', 'radko']);
    expect(new Set(['oren', 'radko', 'ilen'].map((id) => plan.cards.get(id).y)).size).toBe(1);
    expect(plan.cards.get(ghost.a).y).toBeLessThan(plan.cards.get('oren').y);
    expect(overlaps(plan.cards)).toEqual([]);
    expect([...familyAt(plan, day('1982-01-01')).here].sort()).toEqual([ghost.a, 'ilen', 'oren'].sort());
  });

  it.each([['vera', 1, []], ['vera', -1, ['edric>petra', 'vera>petra']], ['luc', 1, []], ['sanna', 1, []]])('stands next to %s, who married into the family, on side %i and not at the end of the row', (id, side, first) => {
    const plan = open(clan({ edric: '1951', vera: '1960', ...PEOPLE, oren: '1961' }, [...new Set([...first, ...TIES])], [brother('oren', id)]));
    const [one, other] = [plan.cards.get('oren'), plan.cards.get(id)];
    expect(one.y).toBe(other.y);
    expect(Math.sign(centre(one) - centre(other))).toBe(side);
    expect([...plan.cards.values()].filter((card) => card.y === one.y && Math.abs(centre(card) - (centre(one) + centre(other)) / 2) < Math.abs(centre(one) - centre(other)) / 2)).toEqual([]);
    expect(overlaps(plan.cards)).toEqual([]);
    expect(crossings(plan.lines)).toBeLessThanOrEqual(2);
  });

  it('stands under the parents of the other when those are known, and says it is only by them', () => {
    const plan = open(clan({ josse: '1950', oren: '1980', radko: '1984' }, ['josse>oren'], [brother('radko', 'oren')]));
    expect(plan.unions).toHaveLength(1);
    expect(plan.unions[0].kids.find((kid) => kid.id === 'radko')).toMatchObject({ beside: 'oren' });
    expect(plan.lines.find((line) => line.to === 'radko')).toMatchObject({ kind: 'child', beside: 'oren' });
  });

  it('names the one each is said to be a brother of, not another further on', () => {
    const { unions } = clan({ josse: '1950', oren: '1980', radko: '1984', ilen: '1986' }, ['josse>oren'], [brother('radko', 'oren'), brother('ilen', 'radko')]).kin;
    expect(unions[0].kids.map((kid) => [kid.id, kid.beside ?? null])).toEqual([['oren', null], ['radko', 'oren'], ['ilen', 'radko']]);
  });

  it('stands nobody under themselves, whatever the words say', () => {
    // called the brother of a grandchild, then of a child of the couple she is in
    const old = clan({ josse: '1950', oren: '1980', radko: '2004' }, ['josse>oren', 'oren>radko'], [brother('josse', 'radko')]);
    expect(old.kin.tree.nodes.get('josse').parent).toBe(null);
    const own = clan({ josse: '1950', oren: '1980' }, ['josse>oren'], [brother('josse', 'oren')]);
    expect(own.kin.unions.map((union) => union.kids.map((kid) => kid.id))).toEqual([['oren']]);
    for (let seed = 1; seed <= 80; seed++) {
      const roll = dice(seed);
      const people = Object.fromEntries(Array.from({ length: 12 }, (_, i) => [`p${i}`, '']));
      const ties = new Set(Array.from({ length: 11 }, (_, i) => `p${roll(i + 1)}>p${i + 1}`));
      const said = Array.from({ length: 6 }, () => [roll(12), roll(12)]).filter(([a, b]) => a !== b).map(([a, b]) => brother(`p${a}`, `p${b}`));
      const { kin } = clan(people, [...ties], said);
      for (const id of kin.people) {
        const over = new Set();
        for (let up = kin.tree.nodes.get(id).parent; up; up = kin.tree.nodes.get(up)?.parent) {
          expect(over.has(up), `seed ${seed}: ${id} under ${up} twice`).toBe(false);
          over.add(up);
        }
      }
    }
  });
});
