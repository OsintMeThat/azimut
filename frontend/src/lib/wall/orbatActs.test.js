import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from './day.fixture.json';
import { forcesAt, readTree } from './orbatTree.js';
import { emptySpec } from './spec.js';

const calls = [];
let filed = 0;
let spec;
/** What the case answers about a unit the wall does not hold. */
let outside = null;
/** The pictures of whichever card is asked about. */
let pictures = [];
const reply = (method) => vi.fn(async (path, body) => {
  const short = path.replace('/api/cases/c1', '');
  calls.push([method, short, body]);
  if (method === 'get' && short === '/walls/North') return { name: 'North', title: 'North', revision: 'r1', spec: structuredClone(spec) };
  if (short.startsWith('/walls/around/')) return { items: Object.values(outside.entities).filter((row) => row.id !== 'far').map((row) => ({ ...row, type: 'organization' })) };
  if (short === '/walls/scene' && outside) return structuredClone(outside);
  if (short === '/walls/scene') return structuredClone(fixture.scene);
  if (method === 'post' && short === '/walls') return { name: 'North', title: 'North', revision: 'r2' };
  if (method === 'post' && short === '/entities') return { id: `new${++filed}`, ...body };
  if (method === 'post' && short === '/links') return { id: `link${++filed}`, ...body };
  if (method === 'post' && short === '/timeline/claims') return { entity: { id: `claim${++filed}` } };
  if (short.endsWith('/images') || short.endsWith('/images/upload')) {
    if (method === 'post') pictures.push({ id: body?.media_ids?.[0] ?? `upload${pictures.length}`, primary: !pictures.length });
    return { images: structuredClone(pictures) };
  }
  if (method === 'del') return { trash: 'g1' };
  return {};
});
vi.mock('../api.js', () => ({ api: { get: reply('get'), post: reply('post'), patch: reply('patch'), put: reply('put'), del: reply('del') } }));
vi.mock('../state.svelte.js', () => ({ reloadCaseSoon: vi.fn(), toast: vi.fn() }));
vi.mock('../trash.js', () => ({ restoreGroup: vi.fn() }));
const { createWall } = await import('./state.svelte.js');
const { addForce, addUnit, hide, lower, moveOver, placeForce, raise, setCrest, movesFrom, moveUnit, reorder, setFolds, shiftForce, showHidden } = await import('./orbatActs.js');

let wall;
const forest = () => forcesAt(readTree(wall.facts), wall.state.spec, wall.day);
const wrote = (method, path) => calls.filter(([how, at]) => how === method && at.startsWith(path)).map(([, at, body]) => body ?? at);

beforeEach(async () => {
  spec = emptySpec('orbat');
  spec.day = '2026-03-20';
  spec.orbat.roots = ['army', 'b7'];
  spec.orbat.sides = { army: 'friend' };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  calls.length = 0;
  filed = 0;
});
afterEach(() => { [outside, pictures] = [null, []]; });

describe('adding units', () => {
  it('puts a new force on the wall, filed in the case, in one step of Undo', async () => {
    const id = await addForce(wall, { label: 'Kolm Guard' }, { side: 'hostile' });
    expect(wrote('post', '/entities')).toEqual([{ type: 'organization', label: 'Kolm Guard', attrs: {} }]);
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'b7', id]);
    expect(wall.state.spec.orbat.sides[id]).toBe('hostile');
    expect(wall.state.undos).toHaveLength(1);
    await wall.undo();
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'b7']);
  });

  it('puts a new force on the wall with its crest, still one step', async () => {
    await addForce(wall, { label: 'Kolm Guard' }, { side: 'hostile', crest: new Blob(['x']) });
    expect(calls.some(([method, at]) => method === 'post' && at === '/entities/new1/images/upload')).toBe(true);
    expect(wall.state.undos).toHaveLength(1);
  });

  it('leaves the side of a force named again, unless another was said', async () => {
    await addForce(wall, { id: 'army', label: 'Orsenian Army' }, { side: 'unknown' });
    expect(wall.state.spec.orbat).toMatchObject({ roots: ['army', 'b7'], sides: { army: 'friend' } });
    await addForce(wall, { id: 'army', label: 'Orsenian Army' }, { side: 'neutral' });
    expect(wall.state.spec.orbat.sides.army).toBe('neutral');
  });

  it('hangs a new unit under or beside another by a tie with no date', async () => {
    const under = await addUnit(wall, forest(), { label: '9th Battalion', attrs: { echelon: 'battalion' } }, { where: 'under', by: 'b41' });
    expect(wrote('post', '/links')).toEqual([{ from_id: under, to_id: 'b41', type: 'part-of' }]);
    const beside = await addUnit(wall, forest(), { label: '10th Battalion' }, { where: 'beside', by: 'bn3' });
    expect(wrote('post', '/links').at(-1)).toMatchObject({ from_id: beside, to_id: 'b41' });
    expect(wrote('post', '/timeline/claims')).toEqual([]);
    expect(wall.state.undos).toHaveLength(2);
  });

  it('hangs one under another with no order of battle drawn', async () => {
    const under = await addUnit(wall, null, { label: '9th Battalion' }, { where: 'under', by: 'b41' });
    expect(wrote('post', '/links')).toEqual([{ from_id: under, to_id: 'b41', type: 'part-of' }]);
    expect(await movesFrom(wall, null, { id: 'bn3', label: '3rd Battalion' }, { where: 'under', by: 'b12' })).toMatchObject({ parent: 'b12' });
  });

  it('tells what a unit of the case would be taken from, whether the wall holds it or not', async () => {
    const bn3 = { id: 'bn3', label: '3rd Battalion' };
    expect(await movesFrom(wall, forest(), bn3, { where: 'under', by: 'b12' })).toEqual({ parent: 'b12', from: wall.nameOf('b41') });
    expect(await movesFrom(wall, forest(), bn3, { where: 'under', by: 'b41' })).toBe(null);
    expect(await movesFrom(wall, forest(), { label: 'New' }, { where: 'under', by: 'b12' })).toBe(null);
    // one the wall lacks is asked of the case: what it is tied to, then what those ties say
    outside = { entities: { far: { id: 'far', label: 'Far' }, guard: { id: 'guard', label: 'Kolm Guard' } }, links: [{ id: 'x', type: 'part-of', from: 'far', to: 'guard' }], statements: [] };
    expect(await movesFrom(wall, forest(), { id: 'far', label: 'Far' }, { where: 'beside', by: 'bn3' })).toEqual({ parent: 'b41', from: 'Kolm Guard' });
    expect(wrote('post', '/walls/scene')).toEqual([{ members: ['far', 'guard'], roots: [], family: [] }]);
    expect(wrote('post', '/links')).toEqual([]);
  });

  it('puts a command over the top of a force, in its place and on its side', async () => {
    const id = await addUnit(wall, forest(), { label: 'Northern Command' }, { where: 'over', by: 'army' });
    expect(wrote('post', '/links')).toEqual([{ from_id: 'army', to_id: id, type: 'part-of' }]);
    expect(wall.state.spec.orbat.roots).toEqual([id, 'b7']);
    expect(wall.state.spec.orbat.sides[id]).toBe('friend');
  });

  it('slips a command between a unit and the one above it', async () => {
    const id = await addUnit(wall, forest(), { label: '2nd Division' }, { where: 'over', by: 'b41' });
    expect(wrote('post', '/links')).toEqual([{ from_id: id, to_id: 'army', type: 'part-of' }, { from_id: 'b41', to_id: id, type: 'part-of' }]);
    expect(wrote('del', '/links/')).toEqual(['/links/l2']);
    expect(wall.state.undos).toHaveLength(1);
  });

  it('moves the unit of the case that goes over another from a day on, and the other with it', async () => {
    const b12 = { id: 'b12', label: '12th Brigade' };
    expect(await movesFrom(wall, forest(), b12, { where: 'over', by: 'bn3' })).toEqual({ parent: 'b41', from: wall.nameOf('army') });
    await moveOver(wall, forest(), b12, { by: 'bn3', to: 'b41', when: '2026-04-02' });
    expect(wrote('post', '/timeline/claims')).toMatchObject([
      { states: 'part-of', about: ['b12'], joins: ['b41'], when: '2026-04-02' }, { states: 'part-of', about: ['bn3'], joins: ['b12'], when: '2026-04-02' },
    ]);
    expect(wrote('post', '/links')).toEqual([]);
    expect(wall.state.undos).toHaveLength(1);
  });

  it('ties a unit that goes over its neighbour to their command once', async () => {
    const b41 = { id: 'b41', label: '41st Brigade' };
    expect(await movesFrom(wall, forest(), b41, { where: 'over', by: 'b12' })).toBe(null);
    await addUnit(wall, forest(), b41, { where: 'over', by: 'b12' });
    expect(wrote('post', '/links')).toEqual([{ from_id: 'b12', to_id: 'b41', type: 'part-of' }]);
  });
});

describe('moving a unit', () => {
  it('makes one a force of its own, on the side it was on', async () => {
    await moveUnit(wall, forest(), 'b41', { to: null, force: true, side: 'friend', mistake: true });
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'b7', 'b41']);
    expect(wall.state.spec.orbat.sides.b41).toBe('friend');
    expect(wall.undoLabel).toBe('Made 41st Brigade a force of its own');
    await moveUnit(wall, forest(), 'b12', { to: null, side: 'friend', mistake: true });
    expect(wall.state.spec.orbat).toMatchObject({ loose: ['b12'], sides: { b12: 'friend' } });
    // back under a command, it is on its side
    await moveUnit(wall, forest(), 'b12', { to: 'b7', mistake: true });
    expect(wall.state.spec.orbat.loose).toEqual([]);
    expect(wall.state.spec.orbat.sides).not.toHaveProperty('b12');
  });

  it('files a dated statement when it moved', async () => {
    await moveUnit(wall, forest(), 'bn3', { to: 'b12', when: '2026-04-02' });
    expect(wrote('post', '/timeline/claims')).toMatchObject([{ states: 'part-of', about: ['bn3'], joins: ['b12'], when: '2026-04-02' }]);
    expect(wall.state.spec.orbat.order).toEqual({});
    expect(wall.state.undos).toHaveLength(1);
  });

  it('corrects the tie itself when it was a mistake', async () => {
    const held = wall.held('part-of', 'bn3');
    await moveUnit(wall, forest(), 'bn3', { to: 'b12', mistake: true });
    expect(wrote('post', '/timeline/claims')).toEqual([]);
    expect(wrote('patch', `/timeline/claims/${held.statement}`)).toMatchObject([{ joins: ['b12'] }]);
  });

  it('keeps on the wall a unit taken out of its command', async () => {
    await moveUnit(wall, forest(), 'bn3', { to: null, when: '2026-04-02' });
    expect(wrote('post', '/timeline/claims')).toMatchObject([{ states: 'part-of', about: ['bn3'], joins: [], when: '2026-04-02' }]);
    expect(wall.state.spec.orbat.loose).toEqual(['bn3']);
  });
});

describe('a crest', () => {
  it('is the picture the card shows, over the one it had, in one step', async () => {
    pictures = [{ id: 'old', primary: true }];
    await setCrest(wall, 'b41', { media: 'eagle' });
    expect(wrote('post', '/entities/b41/images')).toEqual([{ media_ids: ['eagle'] }]);
    expect(wrote('put', '/entities/b41/images')).toEqual(['/entities/b41/images/eagle/primary']);
    expect(wall.undoLabel).toBe('Gave 41st Brigade a crest');
    expect(wall.state.undos).toHaveLength(1);
  });

  it('is shown already when it is the first', async () => {
    await setCrest(wall, 'b41', { file: new Blob(['x']) });
    expect(wrote('put', '/entities/b41/images')).toEqual([]);
  });
});

describe('what only this wall keeps', () => {
  it('stands a force before another, and turns one into a unit that waits and back', async () => {
    await placeForce(wall, 'b7', 'army');
    expect(wall.state.spec.orbat.roots).toEqual(['b7', 'army']);
    await placeForce(wall, 'b7', null);
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'b7']);
    await lower(wall, 'b7');
    expect(wall.state.spec.orbat).toMatchObject({ roots: ['army'], loose: ['b7'] });
    await raise(wall, 'b7');
    expect(wall.state.spec.orbat).toMatchObject({ roots: ['army', 'b7'], loose: [] });
  });

  it('lets the notes about a force go with it', async () => {
    await wall.edit('Added a note', ({ orbat }) => { orbat.notes = [{ id: 'n1', text: 'Seen twice', on: 'b41' }, { id: 'n2', text: 'To read', on: null }, { id: 'n3', text: 'Ask', on: 'b7' }]; });
    await hide(wall, forest(), 'b7');
    expect(wall.state.spec.orbat.notes.map((note) => note.id)).toEqual(['n1', 'n2']);
  });

  it('orders units and forces by hand', async () => {
    const [first, second] = forest().nodes.get('army').units;
    await reorder(wall, forest(), 'army', second.id, first.id);
    expect(wall.state.spec.orbat.order.army.slice(0, 2)).toEqual([second.id, first.id]);
    await shiftForce(wall, 'b7', -1);
    expect(wall.state.spec.orbat.roots).toEqual(['b7', 'army']);
  });

  it('hides a unit under a force by name, and simply lets go of a force', async () => {
    await hide(wall, forest(), 'b41');
    expect(wall.state.spec.orbat.hidden).toEqual(['b41']);
    await showHidden(wall);
    expect(wall.state.spec.orbat.hidden).toEqual([]);
    await hide(wall, forest(), 'b7');
    expect(wall.state.spec.orbat.roots).toEqual(['army']);
  });

  it('makes the forces its cards drew its own once one is added or taken off', async () => {
    const start = (cards) => {
      wall.state.spec.orbat.roots = [];
      wall.state.spec.people.cards = Object.fromEntries(cards.map((id) => [id, { x: 0, y: 0 }]));
    };
    start(['bn3']);
    const made = await addForce(wall, { label: 'Kolm Guard' });
    expect(wall.state.spec.orbat.roots).toEqual(['army', made]);
    // the last one taken off does not come back by itself
    start(['b41']);
    await hide(wall, forcesAt(readTree(wall.facts), { orbat: { ...emptySpec().orbat, roots: ['army'] } }, wall.day), 'army');
    expect(wall.state.spec.orbat).toMatchObject({ roots: [], hidden: ['army'] });
  });

  it('folds and opens every command in one step', async () => {
    await setFolds(wall, ['b41', 'b12'], true);
    expect(wall.state.spec.orbat.folds).toEqual({ b41: true, b12: true });
    await setFolds(wall, ['b41', 'b12'], false);
    await wall.undo();
    expect(wall.state.spec.orbat.folds).toEqual({ b41: true, b12: true });
  });
});
