// @vitest-environment happy-dom
/** What a claim states between two things, read and changed in Details. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { relationTypes, statementTypes } from '../../e2e/app.fixture.js';

const BRIGADES = [
  { id: 'b41', type: 'organization', label: '41st Brigade', attrs: {} },
  { id: 'b12', type: 'organization', label: '12th Brigade', attrs: {} },
];
const get = vi.fn(async (url) => {
  if (url.includes('/relation-types')) return relationTypes;
  if (url.includes('/statement-types')) return statementTypes;
  if (url.includes('/catalog/summary')) return { total: 2, by_type: { organization: 2 } };
  if (url.includes('/catalog/entities')) return { items: BRIGADES, next_cursor: null };
  return [];
});
const patch = vi.fn(async () => ({}));
const toast = vi.fn();
vi.mock('../lib/api.js', () => ({ api: { get, patch, post: vi.fn(), del: vi.fn() } }));
vi.mock('../lib/state.svelte.js', () => ({ toast, caseState: { current: { id: 'c' } } }));

const { default: ClaimConnections } = await import('./ClaimConnections.svelte');
const { loadRelationTypes } = await import('../lib/relations.svelte.js');

const BATTALION = { id: 'bn3', type: 'organization', label: '3rd Battalion', attrs: {} };
const end = (type, entity) => ({ direction: 'out', link: { id: `l-${type}-${entity.id}`, type }, entity });

let live = null;
let changed;

async function settle() {
  for (let i = 0; i < 12; i += 1) await Promise.resolve();
  flushSync();
}

async function show(attrs, relations, label = 'It says so') {
  await loadRelationTypes();
  const target = document.createElement('div');
  document.body.append(target);
  changed = vi.fn();
  live = mount(ClaimConnections, {
    target,
    props: { caseId: 'c', claim: { id: 'cl', type: 'claim', label, attrs }, relations, onchanged: changed },
  });
  await settle();
  return target;
}

const button = (target, words) =>
  [...target.querySelectorAll('button')].find((one) => one.textContent.trim().startsWith(words));
const headings = (target) => [...target.querySelectorAll('h4')].map((one) => one.textContent);

beforeEach(() => { patch.mockClear(); toast.mockClear(); });
afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('a claim that states a tie', () => {
  it('reads as its sentence, its two ends out of the ordinary headings', async () => {
    const target = await show({ states: 'part-of' }, [end('about', BATTALION), end('joins', BRIGADES[0])]);
    expect(target.querySelector('.reads').textContent).toBe('3rd Battalion is part of 41st Brigade');
    expect(headings(target)).toEqual(['States', 'Location', 'Sources', 'Contradictions']);
  });

  it('changes its other end in one press, and says when there is none', async () => {
    const target = await show({ states: 'part-of' }, [end('about', BATTALION), end('joins', BRIGADES[0])]);
    button(target, 'Change').click();
    await settle();
    // the one it already names and the subject itself are not offered
    const offered = [...target.querySelectorAll('[role="option"]')];
    expect(offered.map((one) => one.querySelector('.name').textContent)).toEqual(['12th Brigade']);
    offered[0].dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await settle();
    expect(patch).toHaveBeenCalledWith('/api/cases/c/timeline/claims/cl', { joins: ['b12'] });
    expect(changed).toHaveBeenCalledTimes(1);

    const none = [...target.querySelectorAll('button')].find((one) => one.title === 'From that day, it is under no known organization');
    none.click();
    await settle();
    expect(patch).toHaveBeenLastCalledWith('/api/cases/c/timeline/claims/cl', { joins: [] });
  });

  it('offers no empty end where the case may hold several', async () => {
    const target = await show({ states: 'member-of' }, [end('about', { ...BATTALION, type: 'person', label: 'Radko Vescar' }), end('joins', BRIGADES[0])]);
    expect(target.querySelector('.reads').textContent).toBe('Radko Vescar is a member of 41st Brigade');
    expect([...target.querySelectorAll('button')].filter((one) => one.title.startsWith('From that day'))).toEqual([]);
  });

  it('reads a base at its place, a new name and an end with nothing after it', async () => {
    const based = await show({ states: 'based-at' }, [end('about', BATTALION), end('at', { id: 'p', type: 'place', label: 'Sarne', attrs: {} })]);
    expect(based.querySelector('.reads').textContent).toBe('3rd Battalion is based at Sarne');
    expect(headings(based)).toEqual(['States', 'Sources', 'Contradictions']);
    unmount(live);

    const named = await show({ states: 'named', value: 'Guards Battalion' }, [end('about', BATTALION)]);
    expect(named.querySelector('.reads').textContent).toBe('3rd Battalion is called Guards Battalion');
    unmount(live);

    const ended = await show({ states: 'ended', condition: 'destroyed' }, [end('about', BATTALION)]);
    expect(ended.querySelector('.reads').textContent).toBe('3rd Battalion was destroyed');
    unmount(live);

    const led = await show({ states: 'led-by' }, [end('about', BATTALION)]);
    expect(led.querySelector('.reads').textContent).toBe('3rd Battalion has no known leader');
    expect(button(led, 'Name its other end')).toBeTruthy();
  });

  it('reads a home, a day it stopped and its own words, once', async () => {
    const person = { id: 'radko', type: 'person', label: 'Radko Vescar', attrs: {} };
    const quay = { id: 'p', type: 'place', label: '4 Quay Street', attrs: {} };
    const home = await show({ states: 'based-at', value: 'home' }, [end('about', person), end('at', quay)]);
    expect(home.querySelector('.reads').textContent).toBe('Radko Vescar lives at 4 Quay Street');
    expect([...home.querySelectorAll('button')].filter((one) => one.title === 'From that day, it has no known home')).toHaveLength(1);
    unmount(live);

    // somebody works in several places, and what stopped has to say what
    for (const attrs of [{ value: 'work' }, { value: 'home', ends: true }]) {
      const target = await show({ states: 'based-at', ...attrs }, [end('about', person), end('at', quay)]);
      expect([...target.querySelectorAll('button')].filter((one) => one.title.startsWith('From that day'))).toEqual([]);
      unmount(live);
    }

    // the claim is already called that, so the sentence is not said twice
    const said = 'Radko Vescar stopped being a member of 41st Brigade, accountant';
    const target = await show({ states: 'member-of', value: 'accountant', ends: true },
      [end('about', person), end('joins', BRIGADES[0])], said);
    expect(target.querySelector('.reads')).toBeNull();
    expect(headings(target)[0]).toBe('States');
  });

  it('becomes an ordinary claim again, about both', async () => {
    const target = await show({ states: 'part-of' }, [end('about', BATTALION), end('joins', BRIGADES[0])]);
    button(target, 'Untie').click();
    await settle();
    expect(patch).toHaveBeenCalledWith('/api/cases/c/timeline/claims/cl', {
      states: null, value: null, count: null, condition: null, about: ['bn3', 'b41'], joins: [],
    });
  });

  it('says why a change was refused, once', async () => {
    patch.mockRejectedValueOnce(new Error('nobody can be their own ancestor'));
    const target = await show({ states: 'part-of' }, [end('about', BATTALION), end('joins', BRIGADES[0])]);
    button(target, 'Change').click();
    await settle();
    target.querySelector('[role="option"]').dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await settle();
    expect(toast).toHaveBeenCalledWith('nobody can be their own ancestor', 'danger');
    expect(patch).toHaveBeenCalledTimes(1);
  });
});

it('a claim that states nothing is laid out as it always was', async () => {
  const target = await show({}, [end('about', BATTALION)]);
  expect(headings(target)).toEqual(['Subjects', 'Location', 'Sources', 'Contradictions']);
  expect(target.querySelector('.reads')).toBeNull();
});
