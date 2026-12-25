import { describe, expect, it } from 'vitest';
import { readFacts } from './day.js';
import { orbatCase } from './orbat.fixture.js';
import { aloneOf, familyShown, forcesOf, forcesShown, kinOf, settleForces } from './seeds.js';
import { sceneAsk } from './spec.js';

const UNITS = { army: [null, null, 'Orsenian Army'], b41: ['army', 'brigade'], n1: ['b41', 'battalion'], n2: ['b41', 'battalion'], guard: [null, 'brigade'], g1: ['guard', 'battalion'], alone: [null, 'battalion'], freight: [null] };
/** A wall with cards and no force of its own. */
function walled(cards, said = [], options = {}) {
  const sample = orbatCase(UNITS, said, options);
  sample.spec.orbat.roots = [];
  sample.spec.people.cards = Object.fromEntries(cards.map((id) => [id, { x: 0, y: 0 }]));
  return sample;
}

describe('an order of battle nobody chose the forces of', () => {
  it('starts from the top commands of the units on the wall, each once', () => {
    const { facts, spec } = walled(['n1', 'g1', 'b41', 'n2', 'alone']);
    expect(forcesOf(facts, spec)).toEqual(['army', 'guard']);
    expect(forcesShown(facts, spec).roots).toEqual(['army', 'guard']);
    expect(spec.orbat.roots).toEqual([]);
  });

  it('takes every command a unit ever had, whatever its days', () => {
    const { facts, spec } = walled(['n1'], [{ states: 'part-of', about: 'n1', joins: 'guard', when: '2026-05-01' }]);
    expect(forcesOf(facts, spec).sort()).toEqual(['army', 'guard']);
  });

  it('follows the forces it was given once it has any, and forgets those taken off', () => {
    const { facts, spec } = walled(['n1', 'g1']);
    expect(forcesShown(facts, { ...spec, orbat: { ...spec.orbat, roots: ['b41'] } }).roots).toEqual(['b41']);
    spec.orbat.hidden = ['guard'];
    settleForces(facts, spec);
    expect(spec.orbat.roots).toEqual(['army']);
  });

  it('is not lost in a ring of commands', () => {
    const { scene, spec } = walled(['b41', 'n1']);
    scene.links = [{ id: 'a', type: 'part-of', from: 'b41', to: 'n1' }, { id: 'b', type: 'part-of', from: 'n1', to: 'b41' }];
    expect(forcesOf(readFacts(scene), spec)).toEqual(['b41']);
  });
});

it('gives a unit tied to nothing a place under no command, and leaves out what is no unit', () => {
  const { facts, spec } = walled(['alone', 'n1', 'freight']);
  expect(aloneOf(facts, spec)).toEqual(['alone']);
  settleForces(facts, spec);
  expect([spec.orbat.roots, spec.orbat.loose]).toEqual([['army'], ['alone']]);
});

it('has the case read what stands under the cards and who is kin to them, for the reading that starts from them', () => {
  const { spec } = walled(['n1', 'g1']);
  expect(sceneAsk({ ...spec, view: 'orbat' })).toEqual({ members: ['n1', 'g1'], roots: ['n1', 'g1'], family: [] });
  expect(sceneAsk({ ...spec, view: 'family' })).toEqual({ members: ['n1', 'g1'], roots: [], family: ['n1', 'g1'] });
  expect(sceneAsk({ ...spec, view: 'people' })).toEqual({ members: ['n1', 'g1'], roots: [], family: [] });
  expect(sceneAsk({ ...spec, view: 'orbat', orbat: { ...spec.orbat, roots: ['army'] } }).roots).toEqual(['army']);
});

it('starts a family from the people on the wall somebody of it is kin to', () => {
  const sample = walled(['josse', 'hedda', 'oren'], [
    { states: 'parent-of', about: 'josse', joins: 'hedda' },
    { states: 'associated-with', about: 'josse', joins: 'oren' },
  ], { people: { josse: 'Josse', hedda: 'Hedda', oren: 'Oren Falk' } });
  expect(kinOf(sample.facts, sample.spec)).toEqual(['josse', 'hedda']);
  expect(familyShown(sample.facts, sample.spec).roots).toEqual(['josse', 'hedda']);
});

it('counts a brother said in words as kin, and a friend as none', () => {
  const sample = walled(['josse', 'oren', 'radko'], [
    { states: 'associated-with', about: 'josse', joins: 'oren', value: 'brother of' },
    { states: 'associated-with', about: 'josse', joins: 'radko', value: 'friend of' },
  ], { people: { josse: 'Josse', oren: 'Oren Falk', radko: 'Radko Vescar' } });
  expect(kinOf(sample.facts, sample.spec)).toEqual(['josse', 'oren']);
});
