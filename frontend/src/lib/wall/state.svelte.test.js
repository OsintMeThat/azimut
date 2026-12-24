import { beforeEach, describe, expect, it, vi } from 'vitest';
import fixture from './day.fixture.json';
import { dayOf } from './day.js';
import { emptySpec, fullSpec, isBare, sceneAsk } from './spec.js';

const calls = [];
const answers = {};
const reply = (method) => vi.fn(async (path, body) => {
  calls.push([method, path.replace('/api/cases/c1', ''), body]);
  const key = Object.keys(answers).find((start) => `${method} ${path}`.includes(start));
  const answer = answers[key];
  return structuredClone(typeof answer === 'function' ? answer(body) : answer ?? {});
});
vi.mock('../api.js', () => ({ api: { get: reply('get'), post: reply('post'), patch: reply('patch'), del: reply('del') } }));
vi.mock('../state.svelte.js', () => ({ reloadCaseSoon: vi.fn(), toast: vi.fn() }));
vi.mock('../trash.js', () => ({ restoreGroup: vi.fn(async (caseId, group) => calls.push(['restore', group])) }));
const { createWall } = await import('./state.svelte.js');

const sent = (method, start) => calls.filter(([how, path]) => how === method && path.startsWith(start));

async function opened() {
  const wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  calls.length = 0;
  return wall;
}

beforeEach(() => {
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

  it('files a dated move as a statement of the case, its words whole, and takes it back', async () => {
    const wall = await opened();
    await wall.say({ states: 'part-of', about: 'bn3', joins: 'b12', when: '2026-04-02', confidence: 'probable', cites: ['p1'], contradicts: ['s1'] });
    const [, , body] = sent('post', '/timeline/claims')[0];
    expect(body).toEqual({
      statement: '3rd Battalion is part of 12th Brigade', states: 'part-of', about: ['bn3'], joins: ['b12'], at: [],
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

describe('what a wall keeps', () => {
  it('fills what an older wall leaves out', () => {
    const spec = fullSpec({ view: 'people', people: { cards: { a: { x: 1, y: 2 } } } });
    expect(spec.people.groups).toEqual([]);
    expect(spec.orbat.folds).toEqual({});
    expect(sceneAsk(spec)).toEqual({ members: ['a'], roots: [], family: [] });
    expect([isBare(spec), isBare(spec, 'people'), isBare(spec, 'orbat')]).toEqual([false, false, true]);
  });
});
