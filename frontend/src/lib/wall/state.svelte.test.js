import { beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from './day.fixture.json';
import { dayOf } from './day.js';
import { emptySpec, followed, fullSpec, isBare, rowReadings, sceneAsk } from './spec.js';

const calls = [];
const answers = {};
const reply = (method) => vi.fn(async (path, body) => {
  calls.push([method, path.replace('/api/cases/c1', ''), body]);
  // the closest answer given for it, so /walls/North 2 is not answered as /walls/North
  const key = Object.keys(answers).filter((start) => `${method} ${path}`.includes(start)).sort((a, b) => b.length - a.length)[0];
  const answer = answers[key];
  return structuredClone(typeof answer === 'function' ? answer(body) : answer ?? {});
});
vi.mock('../api.js', () => ({ api: { get: reply('get'), post: reply('post'), patch: reply('patch'), put: reply('put'), del: reply('del') } }));
const toast = vi.fn();
vi.mock('../state.svelte.js', () => ({ reloadCaseSoon: vi.fn(), toast: (...words) => toast(...words) }));
const deleted = vi.fn();
vi.mock('../trash.js', () => ({ restoreGroup: vi.fn(async (caseId, group) => calls.push(['restore', group])), deletedToast: (...words) => deleted(...words) }));
const { createWall } = await import('./state.svelte.js');

const refuse = (status, message) => () => { throw Object.assign(new Error(message), { status }); };
const sent = (method, start) => calls.filter(([how, path]) => how === method && path.startsWith(start));

async function opened() {
  const wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  calls.length = 0;
  return wall;
}

beforeEach(() => {
  toast.mockClear();
  deleted.mockClear();
  calls.length = 0;
  for (const key of Object.keys(answers)) delete answers[key];
  const spec = emptySpec('orbat');
  spec.orbat.roots = ['army'];
  spec.day = '2026-03-20';
  Object.assign(answers, {
    'post /api/cases/c1/walls/scene': fixture.scene,
    'get /api/cases/c1/walls/North': { name: 'North', title: 'North', revision: 'r1', spec },
    'post /api/cases/c1/walls': { name: 'North', title: 'North', revision: 'r2' },
    'get /api/cases/c1/walls': [],
    'post /api/cases/c1/links': { id: 'new-link' },
    'post /api/cases/c1/timeline/claims': { entity: { id: 'new-claim' } },
    'post /api/cases/c1/entities': (body) => ({ id: 'new', ...body }),
    'del /api/cases/c1/entities': { trash: 'g1' },
  });
});

describe('an open wall', () => {
  it('reads the scene its cards and forces need, at the day it was left on', async () => {
    const wall = await opened();
    expect(wall.state.status).toBe('ready');
    expect(wall.day).toBe(dayOf('2026-03-20'));
    expect(wall.held('part-of', 'bn3').target).toBe('b41');
    wall.peekDay(dayOf('2026-03-01'));
    expect(wall.held('part-of', 'bn3').target).toBe('b12');
    wall.peekDay(null);
    expect(wall.held('part-of', 'bn3').target).toBe('b41');
  });

  it('gathers one gesture into one step of Undo, and asks the case again only for a new card', async () => {
    const wall = await opened();
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    expect(sent('post', '/walls/scene')).toHaveLength(1);
    for (const x of [10, 20, 30]) await wall.edit('Moved a card', (spec) => { spec.people.cards.radko.x = x; }, { gather: 'drag-1' });
    expect(sent('post', '/walls/scene')).toHaveLength(1);
    expect(wall.state.undos).toHaveLength(2);
    await wall.undo();
    expect(wall.state.spec.people.cards.radko.x).toBe(0);
    await wall.redo();
    expect(wall.state.spec.people.cards.radko.x).toBe(30);
  });

  it('files a dated move as a statement of the case, whose words the case writes, and takes it back', async () => {
    const wall = await opened();
    await wall.say({ states: 'part-of', about: 'bn3', joins: 'b12', when: '2026-04-02', confidence: 'probable', cites: ['p1'], contradicts: ['s1'] });
    const [, , body] = sent('post', '/timeline/claims')[0];
    expect(wall.undoLabel).toBe('3rd Battalion is part of 12th Brigade');
    expect(body).toEqual({
      states: 'part-of', about: ['bn3'], joins: ['b12'], at: [],
      cites: ['p1'], when: '2026-04-02', confidence: 'probable',
    });
    expect(sent('post', '/links')[0][2]).toEqual({ from_id: 'new-claim', to_id: 's1', type: 'contradicts' });
    await wall.undo();
    expect(sent('del', '/entities/new-claim')).toHaveLength(1);
    await wall.redo();
    expect(calls).toContainEqual(['restore', 'g1']);
  });

  it('leaves nothing to undo when the case refuses', async () => {
    const wall = await opened();
    answers['post /api/cases/c1/links'] = () => { throw new Error('a place cannot be the subject'); };
    await expect(wall.tie({ type: 'part-of', from: 'sarne', to: 'army' })).rejects.toThrow('a place');
    expect(wall.canUndo).toBe(false);
  });
});

describe('undo', () => {
  it('takes a step back without the camera or the day chosen since', async () => {
    const wall = await opened();
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    wall.setDay(dayOf('2026-02-01'));
    wall.look((spec) => { spec.camera.people = { x: 4, y: 5, k: 1 }; });
    await wall.undo();
    expect(wall.state.spec.people.cards).toEqual({});
    expect(wall.state.spec.day).toBe('2026-02-01');
    expect(wall.state.spec.camera.people.x).toBe(4);
  });

  it('makes one step of a card filed, put on the wall and tied', async () => {
    const wall = await opened();
    await wall.together('Added Ilse Corin', async () => {
      const made = await wall.addEntity({ type: 'person', label: 'Ilse Corin' });
      await wall.edit('Put it here', (spec) => { spec.people.cards[made.id] = { x: 10, y: 10 }; });
      await wall.tie({ type: 'leads', from: made.id, to: 'army' });
    });
    expect(wall.state.undos).toHaveLength(1);
    expect(wall.undoLabel).toBe('Added Ilse Corin');
    calls.length = 0;
    await wall.undo();
    expect(calls.filter(([how]) => how === 'del').map(([, path]) => path)).toEqual(['/links/new-link', '/entities/new']);
    expect(wall.state.spec.people.cards).toEqual({});
    await wall.redo();
    expect(wall.state.spec.people.cards.new).toEqual({ x: 10, y: 10 });
  });

  it('reads the case again once after several facts taken back as one, and after they are done again', async () => {
    const wall = await opened();
    await wall.together('Chose between two', async () => {
      await wall.patchClaim('s1', { confidence: 'possible' });
      await wall.tie({ type: 'contradicts', from: 's2', to: 's1' });
    });
    for (const turn of ['undo', 'redo']) {
      calls.length = 0;
      await wall[turn]();
      expect(sent('post', '/walls/scene')).toHaveLength(1);
      expect(sent('patch', '/timeline/claims/s1')).toHaveLength(1);
    }
  });

  it('waits for a write still on its way, and follows a tie filed again under another id', async () => {
    const wall = await opened();
    let n = 0;
    answers['post /api/cases/c1/links'] = () => ({ id: `link-${(n += 1)}` });
    const tied = wall.tie({ type: 'leads', from: 'radko', to: 'army' });
    const undone = wall.undo();
    await tied;
    await undone;
    expect(sent('del', '/links/link-1')).toHaveLength(1);
    await wall.redo();
    await wall.undo();
    expect(sent('del', '/links/link-2')).toHaveLength(1);
  });

  it('leaves nothing behind when the second half of an act is refused', async () => {
    const wall = await opened();
    answers['patch /api/cases/c1/links'] = refuse(400, 'too long');
    await expect(wall.tie({ type: 'associated-with', from: 'a', to: 'b', nature: 'x', confidence: 2 })).rejects.toThrow('too long');
    expect(sent('del', '/links/new-link')).toHaveLength(1);
    expect(wall.canUndo).toBe(false);
  });
});

describe('a wall that is not only here', () => {
  it('joins what another tab saved with what was done here, and saves the two', async () => {
    const wall = await opened();
    const theirs = emptySpec('orbat');
    theirs.orbat.roots = ['army', 'police'];
    let refused = 0;
    answers['post /api/cases/c1/walls'] = (body) => {
      if (body.revision === 'r1' && (refused += 1)) refuse(409, 'changed')();
      return { name: 'North', title: 'North', revision: 'r3' };
    };
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 'r2', spec: theirs };
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    await wall.retrySave();
    const [, , body] = sent('post', '/walls').filter(([, path]) => path === '/walls').at(-1);
    expect(refused).toBe(1);
    expect(body.revision).toBe('r2');
    expect(body.spec.orbat.roots).toEqual(['army', 'police']);
    expect(body.spec.people.cards).toEqual({ radko: { x: 0, y: 0 } });
    expect(wall.saving.status).toBe('saved');
    expect(toast.mock.calls[0][0]).toMatch(/both/);
  });

  it('says a save that failed, and keeps the work for another try', async () => {
    const wall = await opened();
    answers['post /api/cases/c1/walls'] = refuse(500, 'disk full');
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    await wall.retrySave();
    expect(wall.saving).toMatchObject({ status: 'error', error: 'disk full' });
    answers['post /api/cases/c1/walls'] = { name: 'North', revision: 'r2' };
    await wall.retrySave();
    expect(wall.saving.status).toBe('saved');
  });

  it('stays on screen when it was deleted elsewhere, and can be kept as a new one', async () => {
    const wall = await opened();
    answers['post /api/cases/c1/walls'] = (body) => (body.name ? refuse(404, 'gone')() : { name: 'North 2', revision: 'r1' });
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    await wall.retrySave();
    expect(wall.state.status).toBe('gone');
    expect(wall.state.spec.people.cards.radko).toEqual({ x: 0, y: 0 });
    answers['get /api/cases/c1/walls/North%202'] = { name: 'North 2', title: 'North 2', revision: 'r1', spec: emptySpec() };
    await wall.rescue();
    const [, , body] = sent('post', '/walls').filter(([, path]) => path === '/walls').at(-1);
    expect(body.spec.people.cards.radko).toEqual({ x: 0, y: 0 });
    expect(wall.state.name).toBe('North 2');
  });

  it('finishes an act on the case it began on when the case changes under it', async () => {
    const wall = await opened();
    let go;
    answers['post /api/cases/c1/links'] = () => ({ id: 'new-link' });
    const slow = new Promise((resolve) => (go = resolve));
    const acting = wall.act('Two writes', async (at) => {
      await slow;
      return { value: at.case, undo: () => {}, redo: () => {} };
    });
    await wall.enter('c2');
    go();
    expect(await acting).toBe('/api/cases/c1');
    expect(wall.canUndo).toBe(false);
    expect(wall.state.caseId).toBe('c2');
  });

  it('keeps the facts as they are while a card is in hand, and reads them once it is let go', async () => {
    const wall = await opened();
    const drop = wall.hold();
    await wall.reload();
    await wall.reload();
    expect(sent('post', '/walls/scene')).toHaveLength(0);
    drop();
    await vi.waitFor(() => expect(sent('post', '/walls/scene')).toHaveLength(1));
  });
});

describe('two cards made one', () => {
  const together = () => {
    const spec = emptySpec();
    spec.people.cards = { radko: { x: 1, y: 1 }, ilen: { x: 9, y: 9 } };
    spec.people.groups = [{ id: 'g', name: 'Seen together', of: ['radko', 'ilen'], tint: null }];
    spec.people.lines = [{ id: 'l1', from: 'radko', to: 'ilen', text: 'alike', side: 0 }];
    spec.orbat.sides = { ilen: 'hostile' };
    return spec;
  };

  it('stand where the one kept was, and take the groups and lines of the other', () => {
    const now = followed(together(), { ilen: 'radko' });
    expect(now.people.cards).toEqual({ radko: { x: 1, y: 1 } });
    expect(now.people.groups[0].of).toEqual(['radko']);
    expect(now.people.lines).toEqual([]);
    expect(now.orbat.sides).toEqual({ radko: 'hostile' });
  });

  it('are parted again by Undo, each back in its place', async () => {
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 'r1', spec: together() };
    const wall = await opened();
    answers['post /api/cases/c1/walls/scene'] = { ...fixture.scene, moved: { ilen: 'radko' } };
    await wall.joined({ merge: 'm1', survivor: 'radko', other: 'ilen' });
    expect(Object.keys(wall.state.spec.people.cards)).toEqual(['radko']);
    answers['post /api/cases/c1/walls/scene'] = fixture.scene;
    await wall.undo();
    expect(sent('post', '/merges/m1/undo')).toHaveLength(1);
    expect(wall.state.spec.people.cards.ilen).toEqual({ x: 9, y: 9 });
    expect(wall.state.spec.people.lines).toHaveLength(1);
    answers['post /api/cases/c1/entities/radko/merge'] = { merge: 'm2' };
    await wall.redo();
    expect(sent('post', '/entities/radko/merge')[0][2]).toEqual({ other: 'ilen' });
  });
});

describe('what a wall opens on', () => {
  const kept = (change) => {
    const spec = emptySpec('family');
    change(spec);
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 'r1', spec };
  };

  it('is a reading that has cards, when it was left on one that has none', async () => {
    kept((spec) => { spec.orbat.roots = ['army']; });
    const wall = await opened();
    expect(wall.state.spec.view).toBe('orbat');
    kept((spec) => { spec.people.cards = { bn3: { x: 0, y: 0 } }; });
    expect((await opened()).state.spec.view).toBe('people');
    // what left the case is not something to open on
    kept((spec) => { spec.view = 'people'; spec.people.cards = { nobody: { x: 0, y: 0 } }; spec.orbat.roots = ['army']; });
    expect((await opened()).state.spec.view).toBe('orbat');
    // nothing anywhere: the reading it was made for
    kept(() => {});
    expect((await opened()).state.spec.view).toBe('family');
  });

  it('is never kept as a reading with nothing in it, which the screen still shows', async () => {
    const wall = await opened();
    wall.look((spec) => { spec.view = 'family'; });
    await wall.retrySave();
    expect(sent('post', '/walls').findLast(([, path]) => path === '/walls')[2].spec.view).toBe('orbat');
    expect(wall.state.spec.view).toBe('family');
    wall.look((spec) => { spec.family.roots = ['radko']; });
    await wall.retrySave();
    expect(sent('post', '/walls').findLast(([, path]) => path === '/walls')[2].spec.view).toBe('family');
  });

  it('is chosen on the first look at each reading, and left alone after', async () => {
    const wall = await opened();
    expect([wall.firstLook('people'), wall.firstLook('people'), wall.firstLook('orbat')]).toEqual([true, false, true]);
    await wall.open('North');
    expect(wall.firstLook('people')).toBe(true);
  });
});

describe('a wall with nothing on it', () => {
  const bare = (more = {}) => { answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 'r1', spec: emptySpec(), ...more }; };

  it('is not kept once it is left, and says so only when somebody may miss it', async () => {
    bare();
    answers['post /api/cases/c1/walls'] = { name: 'North', title: 'North', revision: 'r1' };
    const wall = createWall();
    wall.state.caseId = 'c1';
    await wall.create({ title: 'North' });
    await wall.leave();
    expect(sent('del', '/walls/North')).toHaveLength(1);
    expect(deleted).not.toHaveBeenCalled();

    // here before this page was: the way back is offered
    const older = await opened();
    older.state.list = [{ name: 'North' }, { name: 'South' }];
    await older.leave();
    expect(sent('del', '/walls/North')).toHaveLength(1);
    expect(deleted).toHaveBeenCalledWith('c1', expect.anything(), 'North');
    expect(older.state.list).toEqual([{ name: 'South' }]);
  });

  it('goes when another is opened or made, and its name is free again', async () => {
    bare();
    const wall = await opened();
    await wall.create({ title: 'North' });
    expect(calls.filter(([how]) => how !== 'get').map(([how, path]) => `${how} ${path}`).slice(0, 2)).toEqual(['del /walls/North', 'post /walls']);
  });

  it('stays when somebody put a card on it meanwhile, when it holds a note, and when it is opened again', async () => {
    bare();
    const wall = await opened();
    await wall.open('North');
    expect(sent('del', '/walls')).toHaveLength(0);
    const theirs = emptySpec();
    theirs.people.cards.radko = { x: 0, y: 0 };
    bare({ revision: 'r9', spec: theirs });
    await wall.leave();
    expect(sent('del', '/walls')).toHaveLength(0);

    const noted = emptySpec();
    noted.people.free = [{ id: 'f1', kind: 'note', text: 'Who paid?', x: 0, y: 0 }];
    bare({ spec: noted });
    await (await opened()).leave();
    expect(sent('del', '/walls')).toHaveLength(0);
  });
});

it('changes what a card is, and Undo makes it what it was', async () => {
  const wall = await opened();
  await wall.patchEntity('radko', { type: 'account' });
  await wall.undo();
  expect(sent('patch', '/entities/radko').map(([, , body]) => body)).toEqual([{ type: 'account' }, { type: 'person' }]);
});

describe('what a wall keeps', () => {
  it('counts what every reading holds, the one it opens in first', () => {
    const said = (row) => rowReadings({ cards: 0, units: 0, family: 0, ...row }).map((one) => `${one.view.id} ${one.words}`);
    expect(said({ view: 'orbat', cards: 6, units: 24 })).toEqual(['orbat 24 units', 'people 6 cards']);
    expect(said({ view: 'family', units: 1 })).toEqual(['orbat 1 unit']);
    expect(said({ view: 'family', cards: 1, family: 1 })).toEqual(['family 1 person', 'people 1 card']);
    expect(said({ view: 'family' })).toEqual(['family Empty']);
  });

  it('fills what an older wall leaves out', () => {
    const spec = fullSpec({ view: 'people', people: { cards: { a: { x: 1, y: 2 } } } });
    expect(spec.people.groups).toEqual([]);
    expect(spec.orbat.folds).toEqual({});
    expect(sceneAsk(spec)).toEqual({ members: ['a'], roots: [], family: [] });
    expect([isBare(spec), isBare(spec, 'people'), isBare(spec, 'orbat')]).toEqual([false, false, true]);
  });
});
