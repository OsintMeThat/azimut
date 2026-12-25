import { beforeEach, expect, it, vi } from 'vitest';
import { orbatCase } from './orbat.fixture.js';

const calls = [];
let filed = 0;
let sample;
const reply = (method) => vi.fn(async (path, body) => {
  const short = path.replace('/api/cases/c1', '');
  calls.push([method, short, body]);
  if (short === '/walls/North') return { name: 'North', title: 'North', revision: 1, spec: structuredClone(sample.spec) };
  if (short === '/walls/scene') return { sources: {}, outside: {}, ...structuredClone(sample.scene) };
  if (short === '/walls') return { name: 'North', title: 'North', revision: 2 };
  if (method === 'post' && short === '/entities') return { id: `new${++filed}`, ...body };
  if (method === 'post' && short === '/links') return { id: `link${++filed}`, ...body };
  return {};
});
vi.mock('../api.js', () => ({ api: { get: reply('get'), post: reply('post'), patch: reply('patch'), put: reply('put'), del: reply('del') } }));
vi.mock('../state.svelte.js', () => ({ reloadCaseSoon: vi.fn(), toast: vi.fn() }));
vi.mock('../trash.js', () => ({ restoreGroup: vi.fn() }));
const { createWall } = await import('./state.svelte.js');
const { addFamily, addKin, leaveFamily } = await import('./familyActs.js');

let wall;
const ties = () => calls.filter(([method, path]) => method === 'post' && path === '/links').map(([, , { type, from_id, to_id, nature }]) => [type, from_id, to_id, ...(nature ? [nature] : [])]);
async function open(change = () => {}) {
  sample = orbatCase({}, [{ states: 'parent-of', about: 'hedda', joins: 'edric' }], { people: { hedda: 'Hedda Falk', edric: 'Edric Falk', tilda: 'Tilda Falk' } });
  sample.spec.family.roots = ['edric'];
  sample.scene.links.push({ id: 'l1', type: 'parent-of', from: 'hedda', to: 'tilda', nature: null, confidence: null, status: 'confirmed', by: 'user' });
  change(sample);
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  calls.length = 0;
  filed = 0;
}
beforeEach(() => open());

it('files a new parent of each child it is asked for, in one step of Undo', async () => {
  const id = await addKin(wall, { label: 'Josse Falk' }, { rel: 'parent', of: ['edric', 'tilda'] });
  expect(id).toBe('new1');
  expect(ties()).toEqual([['parent-of', 'new1', 'edric'], ['parent-of', 'new1', 'tilda']]);
  expect(wall.state.undos).toHaveLength(1);
});

it('ties a child to both parents, a partner to one, and never twice the same two', async () => {
  await addKin(wall, { id: 'tilda', label: 'Tilda Falk' }, { rel: 'child', of: ['hedda', 'edric'] });
  expect(ties()).toEqual([['parent-of', 'edric', 'tilda']]);
  calls.length = 0;
  await addKin(wall, { id: 'hedda', label: 'Hedda Falk' }, { rel: 'partner', of: ['edric', 'tilda'] });
  expect(ties()).toEqual([['partner-of', 'hedda', 'edric']]);
});

it('says a brother or a sister in words while no parent is known, and creates none', async () => {
  await addKin(wall, { label: 'Oren Falk' }, { rel: 'sibling', of: ['hedda'] });
  expect(ties()).toEqual([['associated-with', 'new1', 'hedda', 'brother or sister of']]);
  expect(calls.filter(([method, path]) => method === 'post' && path === '/entities')).toHaveLength(1);
  // the wall asks for them by name: no parent brings them with the family
  expect(wall.state.spec.family.roots).toEqual(['edric', 'new1']);
});

it('makes the family drawn from the cards the wall’s own once somebody is added to it', async () => {
  await open(({ spec }) => { spec.family.roots = []; spec.people.cards = { hedda: { x: 0, y: 0 } }; });
  await addKin(wall, { label: 'Ilse Falk' }, { rel: 'child', of: ['edric'] });
  expect(wall.state.spec.family.roots).toEqual(['hedda']);
});

it('puts a second family on the wall beside the first, and takes one off', async () => {
  const id = await addFamily(wall, { label: 'Radko Vescar' });
  expect(wall.state.spec.family.roots).toEqual(['edric', id]);
  await addFamily(wall, { id, label: 'Radko Vescar' });
  expect(wall.state.spec.family.roots).toEqual(['edric', id]);
  await leaveFamily(wall, 'edric', new Set(['edric', 'hedda', 'tilda']));
  expect(wall.state.spec.family.roots).toEqual([id]);
});
