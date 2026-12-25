import { describe, expect, it } from 'vitest';
import { cardOf, disputes, proposalsOf, readAloud, sideOf, strengthWords, sumOf } from './orbatCards.js';
import { readFacts } from './day.js';
import { day, orbatCase } from './orbat.fixture.js';
import { forcesAt, readLives, readTree } from './orbatTree.js';

const UNITS = { army: [null, null, 'Orsenian Army'], b41: ['army', 'brigade', '41st Brigade'], b12: ['army', 'brigade', '12th Brigade'], n1: ['b41', 'battalion', '1st Battalion'] };
const people = { radko: 'Radko Vescar', oren: 'Oren Falk' };

function card(sample, id, on) {
  const at = day(on);
  return cardOf(sample.facts, readLives(sample.facts), forcesAt(readTree(sample.facts), sample.spec, at).nodes.get(id), at);
}

describe('what a unit’s card says', () => {
  const sample = orbatCase(UNITS, [
    { states: 'led-by', about: 'b41', joins: 'radko', when: '2026-03-01' },
    { states: 'led-by', about: 'b41', joins: null, when: '2026-04-01' },
    { states: 'named', about: 'b41', value: '41st Guards Brigade', when: '2026-03-20' },
    { states: 'equipped-with', about: 'b41', joins: 'ifv', count: 70, when: '2026-03-01' },
    { states: 'equipped-with', about: 'b41', joins: 'ifv', count: 20, condition: 'destroyed', when: '2026-03-02' },
    { states: 'ended', about: 'n1', joins: 'b12', when: '2026-05-01' },
  ], { people });

  it('answers for the day, and says nothing the case does not', () => {
    expect(card(sample, 'b41', '2026-01-10')).toMatchObject({ name: '41st Brigade', leader: null, leaderless: false, seen: null, lost: 0, isUnit: true, kind: 'Brigade', gone: false, news: false });
    const march = card(sample, 'b41', '2026-03-21');
    expect(march).toMatchObject({ name: '41st Guards Brigade', leader: { label: 'Radko Vescar' }, seen: 70, lost: 20, news: true });
    expect(strengthWords(march)).toBe('70 seen · 20 lost');
    expect(sumOf({ units: 3, seen: 70, lost: 0 })).toBe('3 units · 70 seen');
    expect(sumOf({ units: 3, seen: 70, lost: 0 }, false)).toBe('3 units');
    expect(sumOf(null)).toBe('Under nothing known that day');
    expect(card(sample, 'b41', '2026-04-02')).toMatchObject({ leader: null, leaderless: true });
  });

  it('says how one ended', () => {
    expect(card(sample, 'n1', '2026-04-30').ended).toBe(null);
    expect(card(sample, 'n1', '2026-05-02')).toMatchObject({ gone: true, ended: 'Merged into 12th Brigade 1 May 2026' });
  });

  it('is read aloud whole', () => {
    expect(readAloud(card(sample, 'b41', '2026-03-21'), { units: 5 })).toBe('41st Guards Brigade, brigade, led by Radko Vescar, 70 seen, 20 lost, 5 units folded');
  });

  it('names what else is said when two answers stand', () => {
    const two = orbatCase(UNITS, [{ states: 'led-by', about: 'n1', joins: 'radko', when: '2026-03-01' }, { states: 'led-by', about: 'n1', joins: 'oren', when: '2026-03-01' }], { people });
    expect(card(two, 'n1', '2026-03-02').disputed).toEqual(['led-by']);
    const [said] = disputes(two.facts, 'n1', day('2026-03-02'));
    expect(said).toMatch(/^Also said to be led by (Radko Vescar|Oren Falk)$/);
  });

  it('names nobody who is not on the wall, neither as leading it nor as another answer', () => {
    const { scene } = orbatCase(UNITS, [{ states: 'led-by', about: 'n1', joins: 'radko', when: '2026-03-01' }], { people });
    const far = (id, on) => ({ ...scene.statements[0], id, joins: 'mila', when: { raw: on, start: on, end: null, approx: false }, after: 0 });
    const facts = readFacts({ ...scene, beyond: { entities: { mila: { label: 'Mila Orre' } }, links: [], sources: {}, statements: [far('f1', '2026-03-01'), far('f2', '2026-05-01')] } });
    const on = (iso) => cardOf(facts, readLives(facts), forcesAt(readTree(facts), orbatCase(UNITS).spec, day(iso)).nodes.get('n1'), day(iso));
    expect(on('2026-03-02')).toMatchObject({ leader: { label: 'Radko Vescar' }, disputed: ['led-by'] });
    expect(disputes(facts, 'n1', day('2026-03-02'))).toEqual(['Also said to be led by another, not on this wall']);
    expect(on('2026-05-02')).toMatchObject({ leader: null, leaderless: false });
  });
});

it('takes a unit’s side from the nearest command that has one', () => {
  const { facts, spec } = orbatCase(UNITS);
  const forest = forcesAt(readTree(facts), spec, day('2026-01-01'));
  expect([sideOf(forest, {}, 'n1'), sideOf(forest, { army: 'hostile' }, 'n1'), sideOf(forest, { army: 'hostile', b41: 'neutral' }, 'n1')]).toEqual([null, 'hostile', 'neutral']);
});

it('puts what waits in words, on the unit it is about', () => {
  const { scene } = orbatCase(UNITS, [
    { states: 'led-by', about: 'b41', joins: 'radko', when: '2026-03-01', status: 'suggested' },
    { states: 'equipped-with', about: 'n1', joins: 'b12', count: 3, condition: 'destroyed', status: 'suggested' },
    { states: 'part-of', about: 'n1', joins: null, status: 'suggested' },
    { states: 'led-by', about: 'army', joins: null, at: 'radko', status: 'suggested' }, // where it was said is not who leads
  ], { people });
  scene.links.push({ id: 'offer', type: 'leads', from: 'oren', to: 'b12', status: 'suggested' });
  const waiting = proposalsOf(readFacts(scene));
  expect(waiting.get('b41').map((one) => one.text)).toEqual(['Led by Radko Vescar, since 1 Mar 2026']);
  expect(waiting.get('n1').map((one) => one.text)).toEqual(['3 × 12th Brigade destroyed', 'Under nobody']);
  expect(waiting.get('army')).toMatchObject([{ target: null, text: 'No known leader' }]);
  expect(waiting.get('b12')).toMatchObject([{ kind: 'link', id: 'offer', text: 'Led by Oren Falk' }]);
});
