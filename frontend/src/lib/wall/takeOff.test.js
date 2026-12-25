import { describe, expect, it } from 'vitest';
import { emptySpec } from './spec.js';
import { takeOff, takeOffWords } from './takeOff.js';

function desk(change) {
  const spec = emptySpec();
  change(spec);
  const wall = {
    state: { spec }, facts: { units: new Set(['bn']) }, picked: 'x', pick: (one) => { wall.picked = one; }, entity: (id) => ({ label: id }),
    edit: async (label, go) => { wall.label = label; go(spec); },
  };
  return wall;
}

describe('taking a card off this wall', () => {
  it('leaves People without it, its lines and its place in a group', async () => {
    const wall = desk((spec) => {
      spec.people.cards = { radko: { x: 0, y: 0 }, ilen: { x: 0, y: 0 } };
      spec.people.lines = [{ id: 'l', from: 'radko', to: 'n1' }, { id: 'k', from: 'ilen', to: 'n1' }];
      spec.people.groups = [{ id: 'g', of: ['radko', 'ilen'] }, { id: 'h', of: ['radko'] }];
    });
    await takeOff(wall, 'radko');
    const { people } = wall.state.spec;
    expect([Object.keys(people.cards), people.lines.map((line) => line.id), people.groups]).toEqual([['ilen'], ['k'], [{ id: 'g', of: ['ilen'] }]]);
    expect([wall.label, wall.picked]).toEqual(['Took radko off', null]);
  });

  it('hides a unit that follows its command, and drops one put there itself', async () => {
    const wall = desk((spec) => { spec.view = 'orbat'; spec.orbat.roots = ['army']; });
    await takeOff(wall, 'bn');
    await takeOff(wall, 'army');
    expect([wall.state.spec.orbat.hidden, wall.state.spec.orbat.roots]).toEqual([['bn'], []]);
  });

  it('is not offered for what this reading did not put there', () => {
    const wall = desk((spec) => { spec.view = 'family'; spec.family.roots = ['tilda']; });
    expect([takeOffWords(wall, 'tilda'), takeOffWords(wall, 'josse')]).toEqual(['Take off this wall', '']);
  });
});
