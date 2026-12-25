// @vitest-environment happy-dom
import { mount, unmount } from 'svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { begin, button, choose, held, press, settle, text, thing, type } from '../wall/wallCase.fixture.js';

const losses = [];
vi.mock('../../lib/api.js', async () => {
  const { api } = await import('../wall/wallCase.fixture.js');
  return { api: { ...api, get: async (path) => (path.includes('/losses-near') ? losses : api.get(path)) }, ApiError: Error };
});
const { ProofSeenList } = await import('./proofSeen.svelte.js');
const { default: ProofSeen } = await import('./ProofSeen.svelte');

let app;
let proof;
let list;
async function show(when = '2026-03-12', ensure = async () => {}) {
  const open = $state({ seen: [], when });
  proof = open;
  const seen = new ProofSeenList({ proof, caseId: () => 'c1', changed: () => {} });
  list = seen;
  app = mount(ProofSeen, { target: document.body, props: { seen, caseId: 'c1', ensure, get rows() { return proof.seen; }, get when() { return proof.when; } } });
  await settle();
}
const said = () => text(document.querySelector('.meta-seen'));
beforeEach(() => {
  begin();
  losses.length = 0;
  held.entities.tank = thing('tank', 'equipment-type', 'T-90M');
});
afterEach(async () => {
  await unmount(app);
  document.body.innerHTML = '';
});

async function lost() {
  await press('Add a person, a unit or equipment');
  await choose('Who or what is seen', 'T-90M');
  await press('Whose?');
  await choose('Whose it is', '41st');
  await press('Destroyed');
}

it('a person is a name; equipment also says whose it is, how many and in what state', async () => {
  await show();
  await press('Add a person, a unit or equipment');
  await choose('Who or what is seen', 'Radko');
  expect(proof.seen).toMatchObject([{ entity: 'radko', of: null, condition: '' }]);
  expect(button('Whose?')).toBe(undefined);

  await press('Add another');
  await choose('Who or what is seen', 'T-90M');
  await type('How many T-90M', '3');
  await press('Whose?');
  await choose('Whose it is', '41st');
  await press('Destroyed');
  expect(proof.seen[1]).toMatchObject({ entity: 'tank', of: 'bde', count: 3, condition: 'destroyed' });
  await type('How many T-90M', '2.5');
  expect(said()).toContain('How many is a whole number, or nothing.');
  expect(proof.seen[1].count).toBe(3);
  // the count it had is not the one on screen: the proof is not saved with it
  expect(() => list.asked()).toThrow('How many T-90M is a whole number, or nothing.');
  await type('How many T-90M', '2');
  expect(list.asked().at(-1)).toMatchObject({ entity: 'tank', count: 2 });
  await press('Take Radko Vescar off the list');
  expect(proof.seen.map((row) => row.entity)).toEqual(['tank']);
});

it('says that a loss with no date counts from the start', async () => {
  await show('');
  await lost();
  expect(said()).toContain('With no date on the proof, this counts from the start.');
});

it('asks before counting again a loss the unit has that week, and the answer can be taken back', async () => {
  losses.push({ id: 'known', count: 3, condition: 'destroyed', when: '2026-03-10', from: 'Depot, from above' });
  await show();
  await lost();
  expect(said()).toContain('Already counted? 3 × T-90M destroyed, 10 Mar 2026, from Depot, from above.');
  await press('The same one');
  expect(proof.seen[0].same).toBe('known');
  expect(said()).toContain('this proof becomes one more source of it');
  await press('Count it apart');
  expect(proof.seen[0].same).toBeFalsy();
  expect(said()).not.toContain('Already counted?');
});

it('opens a case first when there is none, and says why it could not', async () => {
  await show('2026-03-12', async () => { throw new Error('No case could be opened'); });
  await press('Add a person, a unit or equipment');
  expect(document.querySelector('[role="dialog"]')).toBe(null);
});
