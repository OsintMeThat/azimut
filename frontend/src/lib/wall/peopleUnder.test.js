import { describe, expect, it } from 'vitest';
import { dayOf, readFacts } from './day.js';
import { leadersAt, underName } from './peopleUnder.js';

const FACTS = readFacts({
  entities: {
    p1: { id: 'p1', type: 'person', label: 'Radko Vescar', attrs: { role: 'Colonel' } },
    p2: { id: 'p2', type: 'person', label: 'Ilse Corvane', attrs: {} },
    p3: { id: 'p3', type: 'person', label: 'Luc Ammery', attrs: {} },
    u1: { id: 'u1', type: 'organization', label: '41st Brigade', attrs: { echelon: 'brigade' } },
    u2: { id: 'u2', type: 'organization', label: 'Halven Freight', attrs: { country: 'Halven' } },
    v1: { id: 'v1', type: 'vehicle', label: 'HV 2207', attrs: { model: 'Flatbed', colour: 'green' } },
    l1: { id: 'l1', type: 'place', label: 'Toll Pass', attrs: {}, point: { lat: -38.3021, lon: 71.6117 } },
    l2: { id: 'l2', type: 'place', label: 'Sarne barracks', attrs: {}, point: null },
  },
  links: [{ id: 'l', type: 'member-of', from: 'p3', to: 'u2', confidence: null, status: 'confirmed' }],
  statements: [
    { id: 's1', states: 'led-by', about: 'u1', joins: 'p1', when: { start: '2026-03-01', end: '2026-05-01' }, status: 'confirmed' },
    { id: 's2', states: 'led-by', about: 'u1', joins: 'p2', when: { start: '2026-05-02', end: null }, status: 'confirmed' },
    { id: 's3', states: 'ended', about: 'u2', joins: null, when: { start: '2026-06-01', end: null }, status: 'confirmed' },
  ],
});
const at = (id, day) => {
  const read = { facts: FACTS, day: dayOf(day) };
  return underName(FACTS.scene.entities[id], { ...read, leaders: leadersAt(FACTS, read.day) });
};

describe('the line under a name', () => {
  it('says the role, and what is led that day', () => {
    expect(at('p1', '2026-04-01')).toBe('Colonel, 41st Brigade');
    expect(at('p1', '2026-05-10')).toBe('Colonel');
    expect(at('p2', '2026-05-10')).toBe('Leads 41st Brigade');
    expect(at('p3', '2026-05-10')).toBe('Halven Freight');
  });

  it('says what a group is, and how it ended', () => {
    expect(at('u1', '2026-04-01')).toBe('Brigade');
    expect(at('u2', '2026-04-01')).toBe('Halven');
    expect(at('u2', '2026-06-01')).toBe('Disbanded');
  });

  it('says a model, and where a place is', () => {
    expect(at('v1', '2026-04-01')).toBe('Flatbed, green');
    expect(at('l1', '2026-04-01')).toBe('-38.3021, 71.6117');
    expect(at('l2', '2026-04-01')).toBe('Not located yet');
  });
});

it('names nothing that has no card', () => {
  const statement = (id, states, about, joins) => ({ id, states, about, joins, when: { start: '2026-06-01', end: null }, status: 'confirmed', after: 9 });
  const facts = readFacts({ ...FACTS.scene, beyond: { entities: {}, links: [], sources: {}, statements: [statement('f1', 'led-by', 'u1', 'far'), statement('f2', 'member-of', 'p1', 'far'), statement('f3', 'ended', 'u1', 'far')] } });
  const day = dayOf('2026-06-02');
  const says = (id) => underName(facts.scene.entities[id], { facts, day, leaders: leadersAt(facts, day) });
  expect([says('p1'), says('p2'), says('u1')]).toEqual(['Colonel', '', 'Merged into another']);
});
