import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from './day.fixture.json';
import { emptySpec } from './spec.js';

const calls = [];
let filed = 0;
let spec;
/** What the case holds beside the wall, and what its scene says of it. */
let others = [];
let beside = null;
const reply = (method) => vi.fn(async (path, body) => {
  const short = path.replace('/api/cases/c1', '');
  calls.push([method, short, body]);
  if (method === 'get' && short === '/walls/North') return { name: 'North', title: 'North', revision: 'r1', spec: structuredClone(spec) };
  if (short.startsWith('/catalog/entities')) {
    const type = new URLSearchParams(short.split('?')[1]).get('type');
    return { items: [...Object.entries(fixture.scene.entities).map(([id, one]) => ({ ...one, id })), ...others].filter((one) => one.type === type) };
  }
  if (short === '/walls/scene') return structuredClone(beside && body.members.includes('far') ? beside : fixture.scene);
  if (method === 'post' && short === '/walls') return { name: 'North', title: 'North', revision: 'r2' };
  if (method === 'post' && short === '/entities') return { id: `new${++filed}`, ...body };
  if (method === 'post' && short === '/links') return { id: `link${++filed}`, ...body };
  if (method === 'del') return { trash: 'g1' };
  return {};
});
vi.mock('../api.js', () => ({ api: { get: reply('get'), post: reply('post'), patch: reply('patch'), put: reply('put'), del: reply('del') } }));
vi.mock('../state.svelte.js', () => ({ reloadCaseSoon: vi.fn(), toast: vi.fn() }));
vi.mock('../trash.js', () => ({ restoreGroup: vi.fn() }));
const { createWall } = await import('./state.svelte.js');
const { linesIn } = await import('./lines.js');
const { addLines, addPeople, heldLines, linesWords } = await import('./orbatLines.js');

let wall;
const wrote = (path) => calls.filter(([method, at]) => method === 'post' && at === path).map(([, , body]) => body);
const units = (text) => linesIn(text, ['organization']);
const nameOf = (id) => fixture.scene.entities[id].label;

beforeEach(async () => {
  spec = emptySpec('orbat');
  spec.day = '2026-03-20';
  spec.orbat.roots = ['army', 'b7'];
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  calls.length = 0;
  filed = 0;
});
afterEach(() => { others = []; beside = null; });

describe('a list of units', () => {
  it('is filed each under its own, as one step of Undo', async () => {
    const lines = units('Kolm Guard\n  1st Assault Brigade\n    A Company\n  2nd Assault Brigade\n    A Company\n5th Recon Company');
    expect(await heldLines(wall, lines)).toEqual(lines.map(() => null));
    const steps = [];
    const ids = await addLines(wall, lines, [], { onstep: (count) => steps.push(count) });
    expect(wrote('/entities').map(({ label, attrs }) => [label, attrs.echelon ?? null])).toEqual([
      ['Kolm Guard', null], ['1st Assault Brigade', 'brigade'], ['A Company', 'company'], ['2nd Assault Brigade', 'brigade'], ['A Company', 'company'], ['5th Recon Company', 'company'],
    ]);
    const [guard, first, , second] = ids;
    expect(wrote('/links').map((link) => [link.type, link.to_id])).toEqual([['part-of', guard], ['part-of', first], ['part-of', guard], ['part-of', second]]);
    // what commands is a force; a company alone waits under no command
    expect(wall.state.spec.orbat).toMatchObject({ roots: ['army', 'b7', guard], loose: [ids[5]] });
    expect(steps).toEqual([1, 2, 3, 4, 5, 6]);
    expect(wall.state.undos).toHaveLength(1);
    expect(wall.undoLabel).toBe('Added 6 units');
    await wall.undo();
    // in one go, the ties leaving with the units
    expect(wrote('/entities/delete')).toEqual([{ ids: [...ids].reverse() }]);
    expect(calls.filter(([method]) => method === 'del')).toEqual([]);
    expect(wall.state.spec.orbat).toMatchObject({ roots: ['army', 'b7'], loose: [] });
  });

  it('goes under the unit its box was opened on, and takes what stands there already', async () => {
    const lines = units(`${nameOf('bn3')}\n19th Battalion`);
    const held = await heldLines(wall, lines, { by: 'b41' });
    expect(held).toEqual([{ id: 'bn3', under: 'b41' }, null]);
    expect(linesWords(lines, held)).toBe('Add 1 unit');
    const ids = await addLines(wall, lines, held, { by: 'b41' });
    expect(ids[0]).toBe('bn3');
    expect(wrote('/entities')).toMatchObject([{ label: '19th Battalion' }]);
    expect(wrote('/links')).toMatchObject([{ from_id: ids[1], to_id: 'b41' }]);
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'b7']);
  });

  it('never takes the unit of another command for the one it names', async () => {
    // the same name under another brigade is another battalion
    expect(await heldLines(wall, units(`${nameOf('bn3')}\n19th Battalion`), { by: 'b12' })).toEqual([null, null]);
    // nor puts a command under what it commands
    others = [{ id: 'far', type: 'organization', label: 'Far Brigade 5', status: 'confirmed' }];
    beside = { ...fixture.scene, entities: { ...fixture.scene.entities, far: others[0] } };
    expect(await heldLines(wall, units(`${nameOf('b41')}\nFar Brigade 5`), { by: 'bn3' })).toEqual([null, { id: 'far', under: null }]);
    // one a program proposed is not in the case yet
    others = [{ ...others[0], status: 'suggested' }];
    expect(await heldLines(wall, units('Far Brigade 5\n19th Battalion'))).toEqual([null, null]);
  });

  it('puts what the case has on the wall when nothing of it is new', async () => {
    others = [{ id: 'far', type: 'organization', label: 'Far Brigade 5', status: 'confirmed' }];
    beside = { ...fixture.scene, entities: { ...fixture.scene.entities, far: others[0] } };
    const lines = units(`Far Brigade 5\n${nameOf('army')}`);
    const held = await heldLines(wall, lines);
    expect(held.map((one) => one?.id)).toEqual(['far', 'army']);
    expect(linesWords(lines, held)).toBe('Put these 2 here');
    await addLines(wall, lines, held);
    expect([wrote('/entities'), wrote('/links')]).toEqual([[], []]);
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'b7', 'far']);
  });
});

describe('a list of people', () => {
  it('is a family, the indented a child of the one above', async () => {
    const lines = linesIn('Josse Falk\n  Edric Falk\n    Ilse Falk\n  Tilda Falk', ['person']);
    others = [{ id: 'far', type: 'person', label: 'Edric Falk', status: 'confirmed' }];
    const held = await heldLines(wall, lines, { type: 'person' });
    expect(held.map((one) => one?.id ?? null)).toEqual([null, 'far', null, null]);
    expect(linesWords(lines, held, 'person')).toBe('Add 3 people');
    const ids = await addPeople(wall, lines, held);
    expect(wrote('/links').map((link) => [link.type, link.from_id, link.to_id])).toEqual([['parent-of', ids[0], 'far'], ['parent-of', 'far', ids[2]], ['parent-of', ids[0], ids[3]]]);
    expect(wall.state.spec.family.roots).toEqual([ids[0]]);
    expect(wall.state.undos).toHaveLength(1);
  });
});
