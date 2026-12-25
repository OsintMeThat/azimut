import { describe, expect, it } from 'vitest';
import { cardsOf } from './peopleCards.js';
import { caseHolds, fromTheCase, laidOut, seats } from './peopleStart.js';
import { emptySpec } from './spec.js';
import { tiesAt } from './peopleTies.js';
import { readFacts, today } from './day.js';
import { touch } from './camera.svelte.js';

const person = (id, label) => ({ id, type: 'person', label, attrs: {}, status: 'confirmed' });
const SCENE = {
  entities: {
    per_ilen: person('per_ilen', 'Ilen Vescar'),
    per_radko: person('per_radko', 'Radko Vescar'),
    org_41: { id: 'org_41', type: 'organization', label: '41st Brigade', attrs: {}, status: 'confirmed' },
    veh_1: { id: 'veh_1', type: 'vehicle', label: 'HV 2207', attrs: {}, status: 'confirmed' },
    pla_far: { id: 'pla_far', type: 'place', label: 'Toll Pass', attrs: {}, status: 'confirmed' },
  },
  links: [
    { id: 'lnk_1', type: 'member-of', from: 'per_radko', to: 'org_41', confidence: 3, status: 'confirmed' },
    { id: 'lnk_2', type: 'uses', from: 'per_ilen', to: 'veh_1', confidence: null, status: 'confirmed' },
    { id: 'lnk_3', type: 'based-at', from: 'org_41', to: 'pla_far', confidence: null, status: 'suggested' },
  ],
  statements: [], sources: {}, outside: {}, truncated: false,
};

describe('a wall started from the case', () => {
  it('says how many people and units there are', async () => {
    const held = await caseHolds('c1', { get: async () => ({ by_type: { person: 12, media: 40 } }) });
    expect(held).toEqual({ people: 12, groups: 0 });
  });

  it('takes the people and units, and what they are tied to', async () => {
    const asked = [];
    const get = async (path) => ({ items: (path.includes('person') ? ['per_ilen', 'per_radko', 'org_41'] : ['veh_1', 'pla_far']).map((id) => SCENE.entities[id]) });
    const post = async (path, body) => (asked.push([path, body]), SCENE);
    const spec = await fromTheCase('c1', { get, post });
    // the place is only proposed as a base: it waits to be kept
    expect(Object.keys(spec.people.cards).sort()).toEqual(['org_41', 'per_ilen', 'per_radko', 'veh_1']);
    expect(asked[0][0]).toBe('/api/cases/c1/walls/scene');
    expect(Object.values(spec.people.cards).every((card) => card.auto)).toBe(true);
  });

  it('lays them out with no card over another, the same way each time', () => {
    const ids = Object.keys(SCENE.entities);
    const cards = Object.values(laidOut(ids, SCENE).people.cards);
    const boxes = cards.map((card) => ({ ...card, w: 100, h: 38 }));
    for (const [i, a] of boxes.entries()) for (const b of boxes.slice(i + 1)) expect(touch(a, b)).toBe(false);
    expect(laidOut([...ids].reverse(), SCENE).people.cards).toEqual(laidOut(ids, SCENE).people.cards);
  });
});

describe('what a program put on a wall with no place', () => {
  const wall = () => {
    const spec = emptySpec();
    Object.assign(spec.people.cards, { per_radko: { x: 400, y: 80 }, org_41: { x: null, y: null, auto: true }, gone: { x: null, y: null } });
    spec.people.free.push({ id: 'n1', kind: 'theory', text: 'He was not alone', x: null, y: null });
    spec.people.lines.push({ id: 'l1', from: 'n1', to: 'per_radko', text: 'same car', side: 1 });
    return spec;
  };

  it('is neither drawn nor tied until it has one', () => {
    const spec = wall();
    expect(cardsOf(spec, SCENE.entities).map((card) => card.id)).toEqual(['per_radko']);
    expect(tiesAt({ facts: readFacts(SCENE), spec, day: today() })).toEqual([]);
  });

  it('goes beside what it is tied to, and moves nothing that has its place', () => {
    const spec = wall();
    const spots = seats(spec, SCENE);
    // a card of the case that is not there waits for the Trash to give it back
    expect([...spots.keys()].sort()).toEqual(['n1', 'org_41']);
    for (const at of spots.values()) expect(Math.hypot(at.x - 400, at.y - 80)).toBeLessThan(900);
    expect(seats(laidOut(['per_ilen', 'veh_1'], SCENE), SCENE).size).toBe(0);
  });
});
