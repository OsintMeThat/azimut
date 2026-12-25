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
  return structuredClone(typeof answer === 'function' ? await answer(body) : answer ?? {});
});
vi.mock('../api.js', () => ({ api: { get: reply('get'), post: reply('post'), patch: reply('patch'), put: reply('put'), del: reply('del') } }));
const toast = vi.fn();
vi.mock('../state.svelte.js', () => ({ reloadCaseSoon: vi.fn(), dismissToast: vi.fn(), toast: (...words) => toast(...words) }));
const deleted = vi.fn();
vi.mock('../trash.js', () => ({ restoreGroup: vi.fn(async (caseId, group) => calls.push(['restore', group])), deletedToast: (...words) => deleted(...words) }));
const { createWall } = await import('./state.svelte.js');
const { knownWall } = await import('./known.js');

const refuse = (status, message) => () => { throw Object.assign(new Error(message), { status }); };
/** An answer that waits for `open()`. */
const waiting = (answer) => {
  let open;
  const gate = new Promise((done) => (open = done));
  return { open, answer: async (body) => { await gate; return typeof answer === 'function' ? answer(body) : answer; } };
};
const breath = () => new Promise((done) => setTimeout(done));
/** What was asked to leave the case, one by one or several in one go. */
const trashed = () => calls.flatMap(([how, path, body]) => (how === 'del' && path.startsWith('/entities/') ? [path.replace('/entities/', '')] : how === 'post' && path === '/entities/delete' ? body.ids : []));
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
    await wall.together('Added Ilse Corin', async (wall) => {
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
    await wall.together('Chose between two', async (wall) => {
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

  it('never deletes a tie the case held before: Undo gives back its words and its place among the proposals', async () => {
    const wall = await opened();
    const answered = (row, now = {}) => { answers['post /api/cases/c1/links'] = { ...fixture.scene.links.find((link) => link.id === row), ...now }; };
    // held as it is, rating included: nothing was done
    answered('l4');
    expect((await wall.tie({ type: 'leads', from: 'radko', to: 'b41', confidence: 1 })).id).toBe('l4');
    expect([wall.canUndo, sent('patch', '/links')]).toEqual([false, []]);
    // one off the wall counts too
    answers['post /api/cases/c1/links'] = { id: 'l90', type: 'part-of', from: 'bn21', to: 'b30', nature: null };
    await wall.tie({ type: 'part-of', from: 'bn21', to: 'b30' });
    expect(wall.canUndo).toBe(false);
    // given words it did not have
    answered('l9', { nature: 'married' });
    await wall.tie({ type: 'partner-of', from: 'radko', to: 'oren', nature: 'married' });
    await wall.undo();
    expect(sent('patch', '/links')).toEqual([['patch', '/links/l9', { nature: null }]]);
    await wall.redo();
    expect(sent('post', '/links').at(-1)[2]).toEqual({ from_id: 'radko', to_id: 'oren', type: 'partner-of', nature: 'married' });
    calls.length = 0;
    // proposed until then
    answered('l11', { status: 'confirmed' });
    await wall.tie({ type: 'part-of', from: 'bn5', to: 'army' });
    await wall.undo();
    expect(sent('patch', '/links')).toEqual([['patch', '/links/l11', { status: 'suggested' }]]);
    expect(sent('del', '/links')).toEqual([]);
  });

  it('puts a tie right towards one the case held already, and Undo gives back the wrong one alone', async () => {
    const wall = await opened();
    answers['post /api/cases/c1/links'] = fixture.scene.links.find((link) => link.id === 'l7');
    await wall.together('Corrected a tie', async (wall) => {
      await wall.tie({ type: 'part-of', from: 'bn5', to: 'b41', confidence: 2 });
      await wall.untie('l6');
    });
    calls.length = 0;
    answers['post /api/cases/c1/links'] = { id: 'l6b' };
    await wall.undo();
    expect(calls.filter(([, path]) => path.startsWith('/links'))).toEqual([['post', '/links', { from_id: 'bn5', to_id: 'b12', type: 'part-of' }]]);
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

  it('lays out what a program put on it with no place, once, and saves that', async () => {
    const spec = emptySpec('people');
    Object.assign(spec.people.cards, { bn3: {}, b41: {} });
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 1, spec };
    const wall = await opened();
    const { bn3, b41 } = wall.state.spec.people.cards;
    for (const at of [bn3, b41]) expect(at).toEqual({ x: expect.any(Number), y: expect.any(Number), auto: true });
    expect(wall.canUndo).toBe(false);
    await wall.finish();
    expect(sent('post', '/walls').filter(([, path]) => path === '/walls').map(([, , body]) => body.spec.people.cards)).toEqual([{ bn3: { ...bn3 }, b41: { ...b41 } }]);
  });

  it('takes at once what a program saved on it, and leaves alone one nobody touched', async () => {
    const spec = emptySpec('people');
    spec.people.cards.bn3 = { x: 0, y: 0 };
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 1, spec };
    answers['get /api/cases/c1/walls'] = [{ name: 'North', revision: 1 }];
    const wall = await opened();
    await wall.refresh();
    calls.length = 0;
    await wall.catchUp();
    expect(sent('get', '/walls')).toEqual([]);
    const theirs = structuredClone(spec);
    theirs.people.cards.b41 = {};
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 2, spec: theirs };
    answers['get /api/cases/c1/walls'] = [{ name: 'North', revision: 2 }];
    await wall.refresh();
    await wall.catchUp();
    expect(wall.state.spec.people.cards).toEqual({ bn3: { x: 0, y: 0 }, b41: { x: expect.any(Number), y: expect.any(Number), auto: true } });
    expect(toast).toHaveBeenCalledWith('This wall was changed elsewhere, and is shown as it is now.');
    // one card more leaves the eye where it is, a wall laid out again calls it back
    const had = wall.state.laid;
    answers['post /api/cases/c1/walls'] = { name: 'North', title: 'North', revision: 2 };
    const again = structuredClone(theirs);
    Object.assign(again.people, { cards: { bn3: { x: 0, y: 0 }, b41: { auto: true }, radko: { auto: true } }, groups: [{ id: 'g1', name: 'Staff', of: ['b41', 'radko'], tint: null }] });
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 3, spec: again };
    answers['get /api/cases/c1/walls'] = [{ name: 'North', revision: 3 }];
    await wall.finish();
    await wall.refresh();
    await wall.catchUp();
    expect(wall.state.spec.people.groups.map((group) => group.name)).toEqual(['Staff']);
    expect(wall.state.spec.people.cards.b41.x).toEqual(expect.any(Number));
    expect(wall.state.laid).toBe(had + 1);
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

describe('what is done by hand while an act of several steps runs', () => {
  const gates = new Map();
  /** An act that files `labels`, held back at the one named `stop` until `open()`. */
  async function running(wall, label, labels, stop) {
    let open;
    gates.set(stop, new Promise((done) => (open = done)));
    answers['post /api/cases/c1/entities'] = async (body) => { await gates.get(body.label); return { id: body.label, ...body }; };
    const done = wall.together(label, async (wall) => {
      for (const one of labels) {
        const made = await wall.addEntity({ type: 'person', label: one });
        await wall.edit('Put it here', (spec) => { spec.people.cards[made.id] = { x: 0, y: 0 }; });
      }
    });
    await vi.waitFor(() => expect(sent('post', '/entities').some(([, , body]) => body.label === stop)).toBe(true));
    return { open, done };
  }
  const labels = (list) => list.map((one) => one.label);
  const cards = (wall) => Object.keys(wall.state.spec.people.cards);
  const move = (wall, x) => wall.edit('Moved a card', (spec) => { spec.people.cards.radko = { x, y: 0 }; });

  it('is no part of it: its Undo leaves a card moved, a fact stated and a person added meanwhile', async () => {
    const wall = await opened();
    await move(wall, 0);
    const act = await running(wall, 'Added 2 cards', ['One', 'Two'], 'Two');
    await move(wall, 900);
    await wall.addEntity({ type: 'person', label: 'By hand' });
    act.open();
    await act.done;
    expect(labels(wall.state.undos)).toEqual(['Moved a card', 'Moved a card', 'Added By hand', 'Added 2 cards']);
    await wall.undo();
    expect(trashed()).toEqual(['Two', 'One']);
    expect(wall.state.spec.people.cards).toEqual({ radko: { x: 900, y: 0 } });
    await wall.undo();
    await wall.undo();
    expect([trashed().at(-1), wall.state.spec.people.cards.radko.x]).toEqual(['By hand', 0]);
    for (let i = 0; i < 3; i += 1) await wall.redo();
    expect(labels(wall.state.undos)).toEqual(['Moved a card', 'Moved a card', 'Added By hand', 'Added 2 cards']);
    expect([cards(wall), wall.state.spec.people.cards.radko.x]).toEqual([['radko', 'One', 'Two'], 900]);
  });

  it('may be another act of several steps, each with its own and its own Undo, whichever ends first', async () => {
    const wall = await opened();
    const long = await running(wall, 'Added 2 cards', ['One', 'Two'], 'Two');
    const short = await running(wall, 'Added 2 more', ['Three', 'Four'], 'Four');
    short.open();
    await short.done;
    expect(labels(wall.state.undos)).toEqual(['Added 2 more']);
    long.open();
    await long.done;
    expect(labels(wall.state.undos)).toEqual(['Added 2 more', 'Added 2 cards']);
    await wall.undo();
    expect([trashed(), cards(wall)]).toEqual([['Two', 'One'], ['Three', 'Four']]);
    await wall.undo();
    expect([trashed(), cards(wall)]).toEqual([['Two', 'One', 'Four', 'Three'], []]);
  });

  it('is taken back at once, and the act once it is done, whole', async () => {
    const wall = await opened();
    await move(wall, 0);
    const act = await running(wall, 'Added 2 cards', ['One', 'Two'], 'Two');
    // nothing by hand since it was begun: it is what Undo is about
    expect([wall.canUndo, wall.undoLabel]).toEqual([true, 'Added 2 cards']);
    await move(wall, 900);
    expect(wall.undoLabel).toBe('Moved a card');
    await wall.undo();
    expect([wall.state.spec.people.cards.radko.x, trashed()]).toEqual([0, []]);
    // what was undone meanwhile can be done again, during the act and after it
    await wall.redo();
    await wall.undo();
    const undone = wall.undo();
    await breath();
    expect(trashed()).toEqual([]);
    act.open();
    await act.done;
    await undone;
    expect([trashed(), cards(wall), labels(wall.state.undos)]).toEqual([['Two', 'One'], ['radko'], ['Moved a card']]);
    expect(labels(wall.state.redos)).toEqual(['Moved a card', 'Added 2 cards']);
  });

  it('keeps what an act that files nothing was begun over: Undo takes back no older step in its place', async () => {
    const wall = await opened();
    await move(wall, 0);
    answers['post /api/cases/c1/links'] = refuse(400, 'a place cannot be the subject');
    const tied = wall.tie({ type: 'part-of', from: 'sarne', to: 'army' }).catch(() => {});
    await Promise.all([tied, wall.undo()]);
    expect([cards(wall), wall.undoLabel]).toEqual([['radko'], 'Moved a card']);
  });

  it('gives the act the wall as whoever asked reads it', async () => {
    const wall = await opened();
    const known = knownWall(wall);
    const read = await known.together('Tied two cards', async (wall) => {
      const names = [wall.nameOf('b30'), Boolean(wall.facts.scene.entities.b30)];
      await wall.together('inside', async (wall) => { names.push(wall.nameOf('b30')); await wall.tie({ type: 'leads', from: 'radko', to: 'army' }); });
      return names;
    });
    expect(known.nameOf('b30')).not.toBe(wall.nameOf('b30'));
    expect(read).toEqual([known.nameOf('b30'), true, known.nameOf('b30')]);
    expect(labels(wall.state.undos)).toEqual(['Tied two cards']);
  });

  it('is told apart by the wall each act is given: none asks its steps of the wall itself', () => {
    const sources = import.meta.glob(['./*.js', '!./*.test.js', '../../tools/wall/**/*.svelte'], { query: '?raw', import: 'default', eager: true });
    const asks = Object.entries(sources).flatMap(([file, text]) => text.split('\n').filter((line) => /\bwall\.together\(/.test(line)).map((line) => `${file} ${line.trim()}`));
    expect(asks.length).toBeGreaterThan(20);
    expect(asks.filter((line) => !line.includes('(wall) =>'))).toEqual([]);
  });

  it('stops with every act under way when the wall is left, and is saved', async () => {
    const wall = await opened();
    const one = await running(wall, 'Added 2 cards', ['One', 'Two', 'Never'], 'Two');
    const other = await running(wall, 'Added 2 more', ['Three', 'Four', 'Not either'], 'Four');
    const said = Promise.all([one.done, other.done].map((done) => done.catch((error) => error.message)));
    const left = wall.leave();
    await breath();
    await move(wall, 900);
    one.open();
    other.open();
    expect(await said).toEqual([expect.stringContaining('Added One; Added Two'), expect.stringContaining('Added Three; Added Four')]);
    await left;
    expect(sent('post', '/entities').map(([, , body]) => body.label)).toEqual(['One', 'Two', 'Three', 'Four']);
    expect(sent('post', '/walls').findLast(([, path]) => path === '/walls')[2].spec.people.cards.radko.x).toBe(900);
  });
});

describe('leaving a wall', () => {
  /** Three people being added, the second one still on its way when `leave` is asked. */
  async function halfway(leave) {
    const wall = await opened();
    Object.assign(answers, {
      'get /api/cases/c2/walls': [],
      'get /api/cases/c1/walls/South': { name: 'South', title: 'South', revision: 's1', spec: emptySpec() },
      'get /api/cases/c2/walls/South': { name: 'South', title: 'South', revision: 's1', spec: emptySpec() },
    });
    let two = null;
    answers['post /api/cases/c1/entities'] = (body) => {
      if (body.label !== 'Two') return { id: body.label, ...body };
      two = waiting({ id: 'Two', ...body });
      return two.answer();
    };
    const said = vi.fn();
    const adding = wall.together('Added 3 cards', async (wall) => {
      for (const label of ['One', 'Two', 'Three']) {
        const made = await wall.addEntity({ type: 'person', label });
        await wall.edit('Put it here', (spec) => { spec.people.cards[made.id] = { x: 0, y: 0 }; });
      }
    }).catch((error) => said(error.message));
    await vi.waitFor(() => expect(two).toBeTruthy());
    const left = leave(wall);
    await breath();
    two.open();
    await adding;
    await left;
    return { wall, said };
  }
  const filed = () => calls.filter(([how, path]) => how === 'post' && path.endsWith('/entities')).map(([, path, body]) => `${path} ${body.label}`);

  it.each([
    ['for another case', async (wall) => { await wall.enter('c2'); await wall.open('South'); }, 'c2'],
    ['for another wall', (wall) => wall.open('South'), 'c1'],
  ])('%s stops an act of several steps, says what it filed, and takes that back where it is', async (_, leave, id) => {
    const { wall, said } = await halfway(leave);
    expect(filed()).toEqual(['/entities One', '/entities Two']);
    expect([wall.state.caseId, wall.state.name, wall.state.spec.people.cards, wall.canUndo]).toEqual([id, 'South', {}, false]);
    const words = '“Added 3 cards” was stopped as you left the wall. Done in the case before that: Added One; Added Two. The rest was not.';
    expect(said).toHaveBeenCalledWith(words);
    const [shown, , , undo] = toast.mock.calls.find(([, , , action]) => action);
    expect([shown, undo.label]).toEqual([words, 'Undo']);
    calls.length = 0;
    await undo.onClick();
    await undo.onClick();
    expect(trashed()).toEqual(['Two', 'One']);
    expect(wall.state.spec.people.cards).toEqual({});
  });

  it('puts on the wall what an act had filed whole as it was left, and says nothing', async () => {
    const wall = await opened();
    const one = waiting((body) => ({ id: 'One', ...body }));
    answers['post /api/cases/c1/entities'] = one.answer;
    const adding = wall.together('Added One', async (wall) => {
      const made = await wall.addEntity({ type: 'person', label: 'One' });
      await wall.edit('Put it here', (spec) => { spec.people.cards[made.id] = { x: 0, y: 0 }; });
      return made.id;
    });
    const left = wall.leave();
    await breath();
    one.open();
    expect(await adding).toBe('One');
    await left;
    expect(toast).not.toHaveBeenCalled();
    expect(Object.keys(calls.findLast(([how, path]) => how === 'post' && path.endsWith('/walls'))[2].spec.people.cards)).toEqual(['One']);
  });

  it('goes back to the first case with its wall still open, when it is asked for before the other was reached', async () => {
    const wall = await opened();
    const saving = waiting({ name: 'North', title: 'North', revision: 'r2' });
    answers['post /api/cases/c1/walls'] = saving.answer;
    answers['get /api/cases/c2/walls'] = [{ name: 'Theirs' }];
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    const trips = [wall.enter('c2'), wall.enter('c1')];
    saving.open();
    await Promise.all(trips);
    expect([wall.state.caseId, wall.state.name, wall.state.status, wall.state.list]).toEqual(['c1', 'North', 'ready', []]);
    expect(Object.keys(wall.state.spec.people.cards)).toEqual(['radko']);
  });

  it('keeps what is changed while it is being saved', async () => {
    const wall = await opened();
    const saving = waiting({ name: 'North', title: 'North', revision: 'r2' });
    answers['post /api/cases/c1/walls'] = saving.answer;
    const put = (id) => wall.edit('Added a card', (spec) => { spec.people.cards[id] = { x: 0, y: 0 }; });
    await put('radko');
    const left = wall.leave();
    await breath();
    void put('ilen');
    saving.open();
    await left;
    expect(Object.keys(sent('post', '/walls').findLast(([, path]) => path === '/walls')[2].spec.people.cards)).toEqual(['radko', 'ilen']);
    expect(wall.state.name).toBe(null);
  });

  it('is not done while it cannot be saved, unless there is no staying: what is lost is then said', async () => {
    const wall = await opened();
    answers['post /api/cases/c1/walls'] = refuse(500, 'disk full');
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    for (const go of [() => wall.leave(), () => wall.open('South'), () => wall.create(), () => wall.copy()]) await expect(go()).rejects.toThrow('could not be saved');
    expect([wall.state.name, wall.unsaved, Object.keys(wall.state.spec.people.cards)]).toEqual(['North', true, ['radko']]);
    toast.mockClear();
    answers['get /api/cases/c2/walls'] = [];
    await wall.enter('c2');
    expect([wall.state.caseId, wall.state.name, wall.unsaved]).toEqual(['c2', null, false]);
    expect(toast).toHaveBeenCalledWith('What was last changed on “North” was not saved: disk full', 'danger');
  });

  it('makes no wall for somebody already gone elsewhere, and lets nothing go on to fill one', async () => {
    const wall = await opened();
    const making = waiting({ name: 'Wall', title: 'Wall', revision: 'w1' });
    answers['post /api/cases/c1/walls'] = making.answer;
    answers['get /api/cases/c2/walls'] = [];
    const made = expect(wall.create()).rejects.toThrow('opened meanwhile');
    await breath();
    const gone = wall.enter('c2');
    making.open();
    await made;
    await gone;
    expect(sent('del', '/walls/Wall')).toHaveLength(1);
    expect([wall.state.caseId, wall.state.name]).toEqual(['c2', null]);
  });

  it('files the picture of a wall under the one it was drawn from', async () => {
    const wall = await opened();
    answers['get /api/cases/c2/walls'] = [];
    const whose = { caseId: 'c1', name: 'North' };
    await wall.enter('c2');
    await wall.keepThumb(whose, new Blob(['x']));
    expect(calls.filter(([how]) => how === 'put').map(([, path]) => path)).toEqual(['/walls/North/thumb']);
  });

  it('tells what waits for something else whether its wall is still the one open', async () => {
    const wall = await opened();
    const here = wall.mark();
    expect(here()).toBe(true);
    await wall.open('North');
    expect(here()).toBe(false);
  });
});

describe('an undo that fails', () => {
  const gone = async (wall) => { await wall.drop('radko', 'Deleted Radko'); await wall.drop('ilen', 'Deleted Ilen'); };

  it('waits for another try when the server was away', async () => {
    const wall = await opened();
    await wall.tie({ type: 'leads', from: 'radko', to: 'army' });
    answers['del /api/cases/c1/links'] = refuse(0, 'Azimut is not running');
    await wall.undo();
    expect([wall.canUndo, wall.canRedo, toast.mock.calls.at(-1)[0]]).toEqual([true, false, 'Azimut is not running']);
    delete answers['del /api/cases/c1/links'];
    await wall.undo();
    expect([wall.canUndo, wall.canRedo]).toEqual([false, true]);
  });

  it('takes up an act of several steps where it stopped', async () => {
    const wall = await opened();
    await wall.together('Deleted 2 cards', (wall) => gone(wall));
    await wall.undo();
    await wall.redo();
    let down = true;
    answers['del /api/cases/c1/entities/ilen'] = () => { if (down) refuse(500, 'locked')(); return { trash: 'g2' }; };
    await wall.undo();
    calls.length = 0;
    await wall.redo();
    expect([wall.canRedo, sent('del', '/entities').length]).toEqual([true, 2]);
    down = false;
    calls.length = 0;
    await wall.redo();
    expect(sent('del', '/entities').map(([, path]) => path)).toEqual(['/entities/ilen']);
    expect([wall.canUndo, wall.canRedo]).toEqual([true, false]);
  });

  describe('of a list', () => {
    /** Three people under the army, each with a card, then a tie between two who were there. */
    async function listed(wall) {
      let made = 0;
      answers['post /api/cases/c1/entities'] = (body) => ({ id: `n${(made += 1)}`, ...body });
      answers['post /api/cases/c1/links'] = () => ({ id: `l${made}` });
      answers['post /api/cases/c1/entities/delete'] = { trash: 'lot' };
      await wall.together('Added 3 people', async (wall) => {
        for (const label of ['A', 'B', 'C']) {
          const { id } = await wall.addEntity({ type: 'person', label });
          await wall.tie({ type: 'leads', from: id, to: 'army' });
          await wall.edit('Added a card', (spec) => { spec.people.cards[id] = { x: made, y: 0 }; });
        }
      });
      calls.length = 0;
    }

    it('is one deletion, its ties and its cards with it, and one way back', async () => {
      const wall = await opened();
      await listed(wall);
      for (let turn = 0; turn < 2; turn += 1) {
        calls.length = 0;
        await wall.undo();
        expect(sent('post', '/entities')).toEqual([['post', '/entities/delete', { ids: ['n3', 'n2', 'n1'] }]]);
        expect(sent('del', '')).toEqual([]);
        expect(wall.state.spec.people.cards).toEqual({});
        calls.length = 0;
        await wall.redo();
        expect(calls.filter(([how]) => how === 'restore')).toEqual([['restore', 'lot']]);
        expect([sent('post', '/entities'), sent('post', '/links')]).toEqual([[], []]);
        expect(Object.keys(wall.state.spec.people.cards)).toEqual(['n1', 'n2', 'n3']);
      }
    });

    it('goes one by one when one of them is gone already, and says which could not', async () => {
      const wall = await opened();
      await listed(wall);
      answers['post /api/cases/c1/entities/delete'] = refuse(404, 'n2 not found');
      answers['del /api/cases/c1/entities/n2'] = refuse(404, 'n2 not found');
      await wall.undo();
      expect(sent('del', '/entities').map(([, path]) => path)).toEqual(['/entities/n3', '/entities/n2', '/entities/n1']);
      expect(wall.state.spec.people.cards).toEqual({});
      expect(toast.mock.calls.at(-1)[0]).toBe('n2 not found The rest of “Added 3 people” was undone.');
    });

    it('waits whole for another try when the server was away', async () => {
      const wall = await opened();
      await listed(wall);
      answers['post /api/cases/c1/entities/delete'] = refuse(0, 'Azimut is not running');
      await wall.undo();
      expect([wall.canUndo, Object.keys(wall.state.spec.people.cards).length]).toEqual([true, 3]);
      answers['post /api/cases/c1/entities/delete'] = { trash: 'lot' };
      await wall.undo();
      expect([wall.canUndo, wall.canRedo, wall.state.spec.people.cards]).toEqual([false, true, {}]);
    });

    it('takes back by itself a tie between two who stay', async () => {
      const wall = await opened();
      answers['post /api/cases/c1/entities/delete'] = { trash: 'lot' };
      await wall.together('Added', async (wall) => {
        await wall.tie({ type: 'leads', from: 'radko', to: 'army' });
        for (const label of ['A', 'B']) {
          answers['post /api/cases/c1/entities'] = { id: label, label };
          await wall.addEntity({ type: 'person', label });
        }
      });
      calls.length = 0;
      await wall.undo();
      expect(trashed().sort()).toEqual(['A', 'B']);
      expect(sent('del', '/links')).toHaveLength(1);
    });
  });

  it('deletes several cards in one go, and brings back what went when the rest was refused', async () => {
    const wall = await opened();
    const ids = Array.from({ length: 250 }, (_, i) => `p${i}`);
    let turn = 0;
    answers['post /api/cases/c1/entities/delete'] = () => ({ trash: `lot${(turn += 1)}` });
    await wall.drop(ids, 'Deleted 250 cards');
    expect(sent('post', '/entities/delete').map(([, , body]) => body.ids.length)).toEqual([200, 50]);
    calls.length = 0;
    await wall.undo();
    expect(calls.filter(([how]) => how === 'restore')).toEqual([['restore', 'lot1'], ['restore', 'lot2']]);
    answers['post /api/cases/c1/entities/delete'] = () => { if (turn >= 3) refuse(404, 'gone')(); return { trash: `lot${(turn += 1)}` }; };
    calls.length = 0;
    await expect(wall.drop(ids, 'Deleted 250 cards')).rejects.toThrow('gone');
    expect(calls.filter(([how]) => how === 'restore')).toEqual([['restore', 'lot3']]);
  });

  it('leaves the steps before it within reach when the case refuses it for good, and says so', async () => {
    const wall = await opened();
    await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
    await wall.tie({ type: 'leads', from: 'radko', to: 'army' });
    answers['del /api/cases/c1/links'] = refuse(404, 'no such link');
    await wall.undo();
    expect(toast.mock.calls.at(-1)[0]).toBe('no such link “Tied two cards” can no longer be undone.');
    expect(wall.undoLabel).toBe('Added a card');
    await wall.undo();
    expect(wall.state.spec.people.cards).toEqual({});
  });

  it('takes back the rest of an act when the case refuses one part of it', async () => {
    const wall = await opened();
    await wall.together('Added Ilse Corin', async (wall) => {
      const made = await wall.addEntity({ type: 'person', label: 'Ilse Corin' });
      await wall.tie({ type: 'leads', from: made.id, to: 'army' });
    });
    answers['del /api/cases/c1/links'] = refuse(404, 'no such link');
    await wall.undo();
    expect(sent('del', '/entities/new')).toHaveLength(1);
    expect(toast.mock.calls.at(-1)[0]).toBe('no such link The rest of “Added Ilse Corin” was undone.');
    expect(wall.canUndo).toBe(false);
  });
});

describe('the Undo of a message', () => {
  it('takes back its own step, and nothing done since in its place', async () => {
    const wall = await opened();
    const put = (id) => wall.edit(`Added ${id}`, (spec) => { spec.people.cards[id] = { x: 0, y: 0 }; });
    await put('radko');
    const back = wall.undoLast('Added radko');
    await put('ilen');
    await back();
    expect(Object.keys(wall.state.spec.people.cards)).toEqual(['radko', 'ilen']);
    expect(toast.mock.calls.at(-1)[0]).toMatch('Something else was done since');
    await wall.undo();
    await back();
    expect(wall.state.spec.people.cards).toEqual({});
  });
});

it('takes back the nudges of a card and not the day turned between two of them', async () => {
  const wall = await opened();
  await wall.edit('Added a card', (spec) => { spec.people.cards.radko = { x: 0, y: 0 }; });
  const nudge = () => wall.edit('Moved a card', (spec) => { spec.people.cards.radko.x += 8; }, { gather: 'nudge radko' });
  await nudge();
  wall.setDay(dayOf('2026-02-01'));
  await nudge();
  await wall.undo();
  expect([wall.state.spec.people.cards.radko.x, wall.state.spec.day]).toEqual([0, '2026-02-01']);
  await wall.redo();
  expect([wall.state.spec.people.cards.radko.x, wall.state.spec.day]).toEqual([16, '2026-02-01']);
});

it('gives an hour corrected back with the name of its clock', async () => {
  const seen = { ...fixture.scene.statements[0], id: 'seen', when: { raw: '2026-03-14T14:05:00+02:00', start: '2026-03-14', end: null, approx: false }, when_zone: 'Europe/Kyiv' };
  answers['post /api/cases/c1/walls/scene'] = { ...fixture.scene, statements: [...fixture.scene.statements, seen] };
  const wall = await opened();
  for (const patch of [{ when: '2026-03-14T15:00:00+01:00', when_zone: 'Europe/Warsaw' }, { when: null }]) {
    calls.length = 0;
    await wall.patchClaim('seen', patch);
    await wall.undo();
    expect(sent('patch', '/timeline/claims/seen').at(-1)[2]).toEqual({ when: seen.when.raw, when_zone: 'Europe/Kyiv' });
  }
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

  it('are two again in the order of battle and the family tree too', async () => {
    const spec = together();
    Object.assign(spec.orbat, { roots: ['radko', 'ilen'], sides: { radko: 'hostile', ilen: 'friend' }, folds: { ilen: true }, order: { ilen: ['x', 'y'] }, hidden: ['ilen'], loose: ['ilen'] });
    Object.assign(spec.family, { roots: ['ilen'], folds: { ilen: true } });
    answers['get /api/cases/c1/walls/North'] = { name: 'North', title: 'North', revision: 'r1', spec };
    const wall = await opened();
    const { orbat, family } = JSON.parse(JSON.stringify(wall.state.spec));
    answers['post /api/cases/c1/walls/scene'] = { ...fixture.scene, moved: { ilen: 'radko' } };
    await wall.joined({ merge: 'm1', survivor: 'radko', other: 'ilen' });
    expect([wall.state.spec.orbat.roots, wall.state.spec.family.roots]).toEqual([['radko'], ['radko']]);
    answers['post /api/cases/c1/walls/scene'] = fixture.scene;
    await wall.undo();
    expect([wall.state.spec.orbat, wall.state.spec.family]).toEqual([orbat, family]);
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
