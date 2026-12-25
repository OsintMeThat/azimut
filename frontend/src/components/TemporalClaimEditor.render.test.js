// @vitest-environment happy-dom
/** The claim form: an ordinary claim is asked nothing more, a dated tie is stated whole. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { relationTypes, statementTypes } from '../../e2e/app.fixture.js';

const UNIT = { id: 'bn3', type: 'organization', label: '3rd Battalion', attrs: {} };
const BRIGADE = { id: 'b41', type: 'organization', label: '41st Brigade', attrs: {} };
const LODGER = { id: 'radko', type: 'person', label: 'Radko Vescar', attrs: {} };
const HOUSE = { id: 'quay', type: 'place', label: '4 Quay Street', attrs: {} };
const FILM = { id: 'film', type: 'media', label: 'column', attrs: { kind: 'video' } };
let chain = null;
const get = vi.fn(async (url) => {
  if (url.includes('/relation-types')) return relationTypes;
  if (url.includes('/statement-types')) return statementTypes;
  if (url.includes('/entity-types')) {
    return ['organization', 'person', 'place', 'media'].map((type) => ({ type, label: type, family: 'actor', icon: 'file', attrs: [] }));
  }
  if (url.includes('/catalog/summary')) return { total: 2, by_type: { organization: 2 } };
  if (url.includes('/catalog/entities')) return { items: [BRIGADE, UNIT], next_cursor: null };
  if (url.includes('/chain')) return chain;
  return [];
});
const post = vi.fn(async () => ({}));
const patch = vi.fn(async () => ({}));
vi.mock('../lib/api.js', () => ({ api: { get, post, patch } }));
vi.mock('../lib/state.svelte.js', () => ({ toast: vi.fn(), caseState: { current: { id: 'c' } } }));

const { default: TemporalClaimEditor } = await import('./TemporalClaimEditor.svelte');
const { loadRelationTypes } = await import('../lib/relations.svelte.js');
const { loadEntityTypes } = await import('../lib/entityTypes.svelte.js');

let live = null;
let target = null;

async function settle() {
  for (let i = 0; i < 14; i += 1) await Promise.resolve();
  flushSync();
}

async function show(props) {
  await loadRelationTypes();
  await loadEntityTypes();
  target = document.createElement('div');
  document.body.append(target);
  live = mount(TemporalClaimEditor, { target, props: { caseId: 'c', onsaved: vi.fn(), oncancel: vi.fn(), ...props } });
  await settle();
}

const button = (words) => [...target.querySelectorAll('button')].find((one) => one.textContent.trim().startsWith(words));
const picker = (label) =>
  [...target.querySelectorAll('.target-picker')].find((one) => one.querySelector('.modal-label').textContent === label);
async function choose(select, value) {
  select.value = value;
  select.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
}
async function write(field, value) {
  field.value = value;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
}
async function save(words) {
  button(words).click();
  await settle();
}

beforeEach(() => { post.mockClear(); patch.mockClear(); chain = null; });
afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the claim form', () => {
  it('files an ordinary claim as it always did', async () => {
    await show({ subject: UNIT });
    expect(target.querySelector('.tie')).toBeNull();
    await write(target.querySelector('#temporal-statement'), 'Seen on the move');
    await save('Add event');
    const body = post.mock.calls[0][1];
    expect(body.statement).toBe('Seen on the move');
    for (const key of ['states', 'joins', 'value', 'count', 'condition']) expect(body).not.toHaveProperty(key);
  });

  it('offers a tie only for one subject that can have one', async () => {
    await show({ subject: FILM });
    expect(button('Date a tie')).toBeUndefined();
    unmount(live);
    await show({ initialAbout: [UNIT, BRIGADE] });
    expect(button('Date a tie')).toBeUndefined();
  });

  it('states a tie between two things, in words that write themselves', async () => {
    await show({ subject: UNIT, initialWhen: '2026-03-14' });
    button('Date a tie').click();
    await settle();
    await choose(target.querySelector('.tie select'), 'part-of');
    expect(target.querySelector('.tie .help').textContent).toBe('3rd Battalion is under no known organization');
    picker('Other end').querySelector('button').click();
    await settle();
    const offered = [...target.querySelectorAll('[role="option"]')];
    offered[0].dispatchEvent(new Event('pointerdown', { bubbles: true }));
    await settle();
    expect(target.querySelector('.tie .help').textContent).toBe('3rd Battalion is part of 41st Brigade');
    await save('Add event');
    // no sentence of its own: the server writes it, and it follows a name corrected later
    expect(post.mock.calls[0][1]).toMatchObject({
      statement: '', states: 'part-of', about: ['bn3'], joins: ['b41'], value: null, ends: null, when: '2026-03-14',
    });
  });

  it('offers a home and a workplace by name, and says the day one stopped', async () => {
    await show({ subject: LODGER, initialAt: [HOUSE], initialWhen: '2026-05-01' });
    button('Date a tie').click();
    await settle();
    const states = target.querySelector('.tie select');
    expect([...states.options].map((option) => option.textContent).slice(1, 5)).toEqual([
      'is based at', 'lives at', 'works at', 'was seen at',
    ]);
    await choose(states, 'based-at:home');
    expect(states.value).toBe('based-at:home');
    expect(target.querySelector('.tie .help').textContent).toBe('Radko Vescar lives at 4 Quay Street');
    const stopped = target.querySelector('.tie input[type="checkbox"]');
    stopped.click();
    await settle();
    expect(target.querySelector('.tie .help').textContent).toBe('Radko Vescar stopped living at 4 Quay Street');
    await save('Add event');
    expect(post.mock.calls[0][1]).toMatchObject({ states: 'based-at', value: 'home', ends: true, at: ['quay'], joins: [] });

    // a sighting has no day it stopped, and takes no words
    await choose(states, 'seen-at');
    expect(target.querySelector('.tie input')).toBeNull();
    await save('Add event');
    expect(post.mock.calls[1][1]).toMatchObject({ states: 'seen-at', value: null, ends: null, at: ['quay'] });
  });

  it('asks what a tie is where it takes words, and reads them back', async () => {
    const link = (type, entity) => ({ direction: 'out', link: { type }, entity });
    chain = {
      entity: { id: 'cl', label: 'Radko Vescar is a member of 41st Brigade, accountant', attrs: { states: 'member-of', value: 'accountant' } },
      relations: [link('about', LODGER), link('joins', BRIGADE)],
    };
    await show({ item: { owner_id: 'cl', label: chain.entity.label, states: 'member-of' } });
    // it wrote itself, so the field is empty and shows it, and it goes on following
    const statement = target.querySelector('#temporal-statement');
    expect([statement.value, statement.placeholder]).toEqual(['', chain.entity.label]);
    const words = target.querySelector('.tie input.words');
    expect(words.closest('label').textContent).toContain('What they do there');
    expect(words.value).toBe('accountant');
    await write(words, 'founder');
    expect(statement.placeholder).toBe('Radko Vescar is a member of 41st Brigade, founder');
    await save('Update claim');
    expect(patch.mock.calls[0][1]).toMatchObject({ statement: '', states: 'member-of', value: 'founder', joins: ['b41'] });

    // stating nothing any more, it keeps the words it had
    await choose(target.querySelector('.tie select'), '');
    expect(statement.value).toBe('Radko Vescar is a member of 41st Brigade, founder');
  });

  it('asks a new name, an end and a loss what each one needs', async () => {
    await show({ subject: UNIT });
    button('Date a tie').click();
    await settle();
    const states = target.querySelector('.tie select');
    await choose(states, 'named');
    await write(target.querySelector('.tie input.input'), 'Guards Battalion');
    await save('Add event');
    expect(post.mock.calls[0][1]).toMatchObject({ statement: '', states: 'named', value: 'Guards Battalion', joins: [] });

    await choose(states, 'ended');
    expect(picker('Merged into')).toBeTruthy();
    const destroyed = target.querySelector('.tie input[type="checkbox"]');
    destroyed.checked = true;
    destroyed.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    await save('Add event');
    expect(post.mock.calls[1][1]).toMatchObject({ statement: '', states: 'ended', condition: 'destroyed', joins: [], value: null });

    await choose(states, 'equipped-with');
    await write(target.querySelector('.tie input[type="number"]'), '3');
    await choose(target.querySelectorAll('.tie select')[1], 'destroyed');
    await write(target.querySelector('#temporal-statement'), 'Three lost');
    await save('Add event');
    expect(post.mock.calls[2][1]).toMatchObject({ statement: 'Three lost', states: 'equipped-with', count: 3, condition: 'destroyed' });
  });

  it('shows the count the entry line read in the field of the tie, and holds a half back', async () => {
    await show({ subject: UNIT, initialFacts: { count: 3, condition: 'destroyed' } });
    expect(target.querySelector('.carried').textContent).toContain('3 counted · destroyed');
    button('Date a tie').click();
    await settle();
    await choose(target.querySelector('.tie select'), 'equipped-with');
    expect(target.querySelector('.carried')).toBe(null);
    const count = target.querySelector('.tie input[type="number"]');
    expect(count.value).toBe('3');
    await write(target.querySelector('#temporal-statement'), 'Some lost');
    await write(count, '2.5');
    expect(target.querySelector('.tie [role="alert"]').textContent).toBe('How many is a whole number, or nothing.');
    expect(button('Add event').disabled).toBe(true);
    await write(count, '2');
    await save('Add event');
    expect(post.mock.lastCall[1]).toMatchObject({ states: 'equipped-with', count: 2, condition: 'destroyed' });
  });

  it('takes the count and the state away with the tie they were of', async () => {
    const link = (type, entity) => ({ direction: 'out', link: { type }, entity });
    chain = {
      entity: { id: 'cl', label: 'Three lost', attrs: { states: 'equipped-with', count: 3, condition: 'destroyed' } },
      relations: [link('about', UNIT), link('joins', BRIGADE)],
    };
    for (const next of ['part-of', '']) {
      await show({ item: { owner_id: 'cl', label: 'Three lost', states: 'equipped-with' } });
      expect(target.querySelector('.tie input[type="number"]').value).toBe('3');
      await choose(target.querySelector('.tie select'), next);
      if (next) await write(target.querySelector('#temporal-statement'), 'Under the 41st');
      await save('Update claim');
      expect(patch.mock.lastCall[1]).toMatchObject({ states: next || null, count: null, condition: null });
    }
  });

  it('opens a dated tie on what it states, and can stop stating it', async () => {
    const link = (type, entity) => ({ direction: 'out', link: { type }, entity });
    chain = {
      entity: { id: 'cl', label: 'Moved', attrs: { states: 'part-of', when: '2026-03-14' } },
      relations: [link('about', UNIT), link('joins', BRIGADE)],
    };
    await show({ item: { owner_id: 'cl', label: 'Moved', raw: '2026-03-14', states: 'part-of' } });
    expect(target.querySelector('.tie .help').textContent).toBe('3rd Battalion is part of 41st Brigade');
    await choose(target.querySelector('.tie select'), '');
    await save('Update claim');
    expect(patch).toHaveBeenCalledWith('/api/cases/c/timeline/claims/cl', expect.objectContaining({
      statement: 'Moved', states: null, joins: [], value: null, about: ['bn3'],
    }));
  });
});
