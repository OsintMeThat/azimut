// @vitest-environment happy-dom
/**
 * What is being typed on a card: nothing files over a date it cannot read, nothing takes it away,
 * and a late answer writes nothing in the case opened since.
 */
import { mount, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { begin, button, choose, claim, held, press, sent, settle, text, thing, type, whenOf } from './wallCase.fixture.js';

/** Holds the requests `shut` names until `open`. */
const gate = { test: null, open: null, wait: null, answer: null, left: null };
const shut = (test) => {
  gate.test = test;
  gate.wait = new Promise((done) => { gate.open = () => { gate.test = null; done(); }; });
};
vi.mock('../../lib/api.js', async () => {
  const { api } = await import('./wallCase.fixture.js');
  const held = ([method, call]) => [method, async (path, body) => {
    if (gate.test?.(method, path)) await gate.wait;
    return gate.answer?.(method, path) ?? call(path, body);
  }];
  return { api: Object.fromEntries(Object.entries(api).map(held)), ApiError: Error };
});

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { uiState } = await import('../../lib/state.svelte.js');
const { MAYBE_SAME } = await import('../../lib/wall/peopleOffers.js');
const { loadRelationTypes } = await import('../../lib/relations.svelte.js');
const { addSource, change, correct, remove, reread } = await import('../../lib/wall/cardActs.js');
const { tieOf } = await import('../../lib/wall/cardFacts.js');
const { default: WallCard } = await import('./WallCard.svelte');
const { default: MoveUnit } = await import('./orbat/MoveUnit.svelte');
const { default: TieWords } = await import('./people/TieWords.svelte');

const UNREADABLE = '1O/03/2026';
let apps = [];
let wall;
let cases = 0;
/** A wall of its own each time: what a form leaves is kept by case. */
async function open(pick, day = '2026-03-20') {
  held.spec = { ...emptySpec(), day };
  held.spec.people.cards.osk = { x: 0, y: 0 }; // one with nothing on it goes when it is left
  wall = createWall();
  wall.state.caseId = `c${++cases}`;
  await wall.open('North');
  apps.push(mount(WallCard, { target: document.body, props: { wall } }));
  if (pick) await picks(...(Array.isArray(pick) ? pick : ['entity', pick]));
}
async function picks(kind, id) {
  wall.pick(kind, id);
  await settle();
}
const field = (label) => document.querySelector(`[aria-label="${label}"]`);
const add = (form) => button('Add', document.querySelector(`${form} .acts`));
async function enter(label) {
  field(label).dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  await settle();
}
async function tie(what) {
  await press('Tie it to…');
  await press(what, document.querySelector('[aria-label="Tie it to"]'));
}
/** Typed, and the field still has the keyboard. */
async function typing(label, words) {
  field(label).focus();
  field(label).value = words;
  field(label).dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
}
async function leave(label) {
  field(label).blur();
  field(label).dispatchEvent(new FocusEvent('focusout', { bubbles: true, relatedTarget: document.body }));
  await settle();
}
/** Neither its button nor Enter files the form, and both do once the date reads. */
async function refuses(form, label, filed) {
  const before = filed();
  expect([add(form).disabled, add(form).title]).toEqual([true, 'The date cannot be read']);
  await enter(label);
  expect(filed()).toBe(before);
  await type(label, '10/03/2026');
  expect(add(form).disabled).toBe(false);
  await enter(label);
  expect(filed()).toBe(before + 1);
  expect(held.statements.at(-1).when.raw).toBe('2026-03-10');
}

beforeEach(begin);
afterEach(async () => {
  gate.open?.();
  gate.answer = gate.left = null;
  uiState.toasts = [];
  for (const app of apps) await unmount(app);
  apps = [];
  document.body.innerHTML = '';
});

describe('a date that cannot be read', () => {
  const statements = () => held.statements.length;

  it('holds a tie back, on its button and on Enter', async () => {
    held.links = [];
    await open('bde');
    await tie('Its leader');
    await choose('Who leads it?', 'Ilen');
    // the day the wall is read at was in the field, and is not what was meant
    await type('Since when', UNREADABLE);
    expect(text(document.querySelector('.tie-form'))).not.toContain('since 20 Mar 2026');
    await refuses('.tie-form', 'Since when', statements);
  });

  it('is there again, and still holds it back, once another card was looked at', async () => {
    await open('bde');
    await tie('Its leader');
    await choose('Who leads it?', 'Ilen');
    await type('Since when', UNREADABLE);
    await picks('entity', 'osk');
    await picks('entity', 'bde');
    expect(field('Since when').value).toBe(UNREADABLE);
    await refuses('.tie-form', 'Since when', statements);
  });

  it('holds back the day it stopped, typed beside the one it began', async () => {
    held.links = [];
    await open('ilen');
    await tie('A place');
    await choose('Which place?', 'Kiln');
    await press('Lives there', document.querySelector('.tie-form'));
    await press('Until…');
    await type('Until when', UNREADABLE);
    expect(add('.tie-form').disabled).toBe(true);
    await enter('Until when');
    expect(statements()).toBe(0);
  });

  it('holds back a new name, and the end of a unit', async () => {
    await open('bde');
    await press('New name');
    await type('Its new name', 'Guards Brigade');
    await type('Since when', UNREADABLE);
    await refuses('.change', 'Since when', statements);
    await press('Its end');
    await type('When', UNREADABLE);
    await refuses('.change', 'When', statements);
  });

  it('holds back a loss, as does a count that is no number', async () => {
    held.entities.tank = thing('tank', 'equipment-type', 'T-90M');
    await open('bde');
    await press('Count');
    await press('Which model?');
    await choose('Which model', 'T-90M');
    await type('When', UNREADABLE);
    // it is not a loss with no date either
    expect(text(document.querySelector('.kit'))).not.toContain('With no date it counts from the start.');
    expect(add('.kit').title).toBe('The date cannot be read');
    await type('When', '');
    expect([add('.kit').disabled, text(document.querySelector('.kit')).includes('With no date it counts from the start.')]).toEqual([false, true]);
    // the browser hands an empty value for the letters of a number field, and says so apart
    Object.defineProperty(field('How many'), 'validity', { configurable: true, value: { badInput: true } });
    await type('How many', '');
    expect([add('.kit').disabled, add('.kit').title]).toEqual([true, 'How many is a whole number, or nothing']);
    delete field('How many').validity;
    await type('How many', '2');
    await type('When', UNREADABLE);
    await refuses('.kit', 'When', statements);
    expect(held.statements.at(-1)).toMatchObject({ states: 'equipped-with', count: 2 });
  });

  it('holds back a unit put under another, and a tie drawn between two cards', async () => {
    const [onmove, onpick] = [vi.fn(async () => {}), vi.fn()];
    await open(null);
    apps.push(mount(MoveUnit, { target: document.body, props: { wall, unit: '3rd Battalion', to: '41st Brigade', onmove, onclose() {} } }));
    await settle();
    await type('Since when', UNREADABLE);
    expect(button('Move it').disabled).toBe(true);
    await enter('Since when');
    expect(onmove).not.toHaveBeenCalled();
    await unmount(apps.pop());

    await loadRelationTypes();
    const [from, to] = [held.entities.radko, held.entities.bde];
    apps.push(mount(TieWords, { target: document.body, props: { from, to, at: { x: 10, y: 10 }, onpick, onclose() {} } }));
    await settle();
    await type('Since when', UNREADABLE);
    document.querySelector('[role="option"]').click();
    await settle();
    await enter('Since when');
    expect(onpick).not.toHaveBeenCalled();
  });
});

it('a likely day pressed after typing one is the day shown, and the day filed', async () => {
  await open('ilen', null);
  await tie('A place');
  await choose('Which place?', 'Kiln');
  const form = document.querySelector('.tie-form');
  await press('Lives there', form);
  for (const typed of ['14/03/2026', UNREADABLE]) {
    await type('Since when', typed);
    await press('By today', form);
    expect(field('Since when').value).not.toBe(typed);
    expect(add('.tie-form').disabled).toBe(false);
  }
  const shown = field('Since when').value;
  await press('Add', form.querySelector('.acts'));
  const { raw } = held.statements.at(-1).when;
  expect(raw).toMatch(/^\d{4}-\d\d-\d\d~$/);
  const [year, month, day] = raw.slice(0, 10).split('-');
  expect(shown).toContain(`${day}/${month}/${year}`);
});

describe('two statements of one kind between the same two', () => {
  const post = (from, to) => ({ joins: 'bde', when: { raw: to ? `${from}/${to}` : from, start: from, end: to ?? null } });
  beforeEach(() => {
    held.entities.fifth = thing('fifth', 'organization', '5th Battalion', { attrs: { echelon: 'battalion' } });
    held.links = [];
    held.statements = [claim('first', 'member-of', 'radko', post('2020-01-01', '2021-01-01')), claim('second', 'member-of', 'radko', post('2025-01-01'))];
  });

  it('share neither a date half typed nor what says otherwise', async () => {
    await open(['statement', 'first']);
    await typing('Since when', 'xx/2020');
    await press('Something says otherwise');
    await press('It belongs somewhere else', document.querySelector('.contrary'));
    await choose('It belongs somewhere else', '5th');
    await picks('statement', 'second');
    expect(field('Since when').value).toBe('01/01/2025');
    expect(document.querySelector('.contrary')).toBe(null);
    // left half written, it is there again on the one it was begun on, and filed against it
    await picks('statement', 'first');
    await press('Add it');
    expect(held.statements.at(-1)).toMatchObject({ states: 'member-of', joins: 'fifth', contradicts: ['first'], when: { raw: '2020-01-01/2021-01-01' } });
  });

  it('share nothing either in the line of a card that turns from one to the other with the day', async () => {
    await open('radko', '2020-06-01');
    await press('41st Brigade');
    await press('Something says otherwise');
    wall.setDay(Math.floor(Date.UTC(2025, 5, 1) / 86_400_000));
    await settle();
    expect(text()).toContain('since 1 Jan 2025');
    expect(document.querySelector('.contrary')).toBe(null);
  });

  it('are each given what was typed on it, though the day turned that line into the other', async () => {
    await open('radko', '2020-06-01');
    await press('41st Brigade');
    shut((method) => method === 'patch');
    await type('Since when', '02/01/2020');
    await type('Since when', '03/01/2020');
    wall.setDay(Math.floor(Date.UTC(2025, 5, 1) / 86_400_000));
    await settle();
    expect(text()).toContain('since 1 Jan 2025');
    gate.open();
    await settle();
    expect(held.statements.map((row) => [row.id, row.when.raw])).toEqual([['first', '2020-01-03/2021-01-01'], ['second', '2025-01-01']]);
  });
});

it('a tie dated from its card stays the card it was', async () => {
  await open(['link', 'l1']);
  const card = document.querySelector('.wall-card header');
  await type('Since when', '14/03/2026');
  expect(wall.state.sel).toMatchObject({ kind: 'statement', id: held.statements[0].id });
  expect(document.querySelector('.wall-card header')).toBe(card);
});

describe('what says otherwise, left half written', () => {
  it('is there again as it was left, until it is given up', async () => {
    await open(['link', 'l1']);
    await press('Something says otherwise');
    await press('Somebody else leads it');
    await choose('Somebody else leads it', 'Ilen');
    await picks('entity', 'osk');
    await picks('link', 'l1');
    expect(button('Ilen Corin', document.querySelector('.contrary')).getAttribute('aria-pressed')).toBe('true');
    await press('Cancel', document.querySelector('.contrary'));
    await picks('entity', 'osk');
    await picks('link', 'l1');
    expect(document.querySelector('.contrary')).toBe(null);
  });
});

describe('typed while the case is saving', () => {
  it('words are kept, and saved after', async () => {
    await open('radko');
    shut((method, path) => path.endsWith('/walls/scene'));
    await typing('Role', 'General');
    await leave('Role');
    await typing('Role', 'General of the 41st');
    gate.open();
    await settle();
    expect(field('Role').value).toBe('General of the 41st');
    await leave('Role');
    expect(held.entities.radko.attrs.role).toBe('General of the 41st');
  });

  it('words left before the first save is over are saved after it, on their own card', async () => {
    await open('radko');
    shut((method) => method === 'patch');
    await typing('Role', 'General');
    await leave('Role');
    await typing('Role', 'General of the 41st');
    await leave('Role');
    await picks('entity', 'ilen');
    gate.open();
    await settle();
    expect(sent('patch', '/entities/').map(([, path, body]) => [path.split('/').at(-1), body.attrs.role])).toEqual([['radko', 'General'], ['radko', 'General of the 41st']]);
    expect(held.entities.ilen.attrs.role).toBe(undefined);
  });

  it('a date is kept, and saved after', async () => {
    held.links = [];
    held.statements = [claim('m1', 'member-of', 'radko', { joins: 'bde', when: whenOf('2020-01-01') })];
    await open(['statement', 'm1'], null);
    shut((method) => method === 'patch');
    await typing('Since when', '02/01/2020');
    await leave('Since when');
    await typing('Since when', '03/01/2020');
    gate.open();
    await settle();
    expect(field('Since when').value).toBe('03/01/2020');
    await leave('Since when');
    expect(held.statements[0].when.raw).toBe('2020-01-03');
  });
});

/**
 * One field of each kind saved twice before the first save is over. Each is opened by `on`, writes at
 * `at`, and `other` is the next one of its kind.
 */
const TWICE = [
  { label: 'Name', on: ['entity', 'radko'], other: ['entity', 'ilen'], at: '/entities/radko', typed: ['Radko V.', 'Radko J. Vescar'], reads: (body) => body.label },
  { label: 'Role', on: ['entity', 'radko'], other: ['entity', 'ilen'], at: '/entities/radko', typed: ['General', 'General of the 41st'], reads: (body) => body.attrs.role },
  { label: 'Other names', on: ['entity', 'radko'], other: ['entity', 'ilen'], at: '/entities/radko', typed: ['Rado', 'Rado, Vesco'], reads: (body) => body.attrs.aliases },
  { label: 'Where is it?', on: ['entity', 'kiln'], other: ['entity', 'osk'], at: '/entities/kiln', typed: ['48.1, 37', '48.2, 37'], reads: (body) => `${body.attrs.lat}, ${body.attrs.lon}` },
  { label: 'Kind of place', on: ['entity', 'kiln'], other: ['entity', 'osk'], at: '/entities/kiln', typed: ['bridge', 'railway bridge'], reads: (body) => body.attrs.kind },
  { label: 'Give or take, in metres', on: ['entity', 'kiln'], other: ['entity', 'osk'], at: '/entities/kiln', typed: ['50', '500'], reads: (body) => String(body.attrs.radius_m) },
  { label: 'Since when', on: ['statement', 'm1'], other: ['statement', 'm2'], at: '/claims/m1', typed: ['02/01/2020', '03/01/2020'], reads: (body) => body.when.split('-').reverse().join('/') },
  { label: 'In what way', on: ['statement', 'm1'], other: ['statement', 'm2'], at: '/claims/m1', typed: ['driver', 'driver of the staff car'], reads: (body) => body.value },
  { label: 'Why it is believed', on: ['statement', 'm1'], other: ['statement', 'm2'], at: '/claims/m1', typed: ['his patch', 'his patch, seen twice'], reads: (body) => body.method },
  { label: 'Its words', on: ['statement', 'm1'], other: ['statement', 'm2'], at: '/claims/m1', typed: ['one of ours', 'one of ours since spring'], reads: (body) => body.verbatim },
  { label: 'How many', on: ['statement', 'k1'], other: ['statement', 'k2'], at: '/claims/k1', typed: ['2', '20'], reads: (body) => String(body.count) },
];
const AWAY = [
  ['another card opened meanwhile', (one) => picks(...one.other)],
  ['its card shut meanwhile', () => picks(null)],
  ['the wall left meanwhile', async () => { gate.left = wall.leave(); await settle(); }],
];
describe.each(AWAY)('typed twice before the case has answered, %s', (_, away) => {
  beforeEach(() => {
    held.entities.tank = thing('tank', 'equipment-type', 'T-90M');
    for (const id of ['kiln', 'osk']) held.entities[id].attrs = { radius_m: 5 };
    held.links = [];
    const since = { joins: 'bde', cites: ['post'], when: whenOf('2020-01-01') };
    held.statements = [claim('m1', 'member-of', 'radko', since), claim('m2', 'member-of', 'ilen', since),
      ...['k1', 'k2'].map((id) => claim(id, 'equipped-with', 'bde', { joins: 'tank', count: 9 }))];
  });

  it.each(TWICE)('$label is written as it was last, where it was typed', async (one) => {
    await open(one.on);
    shut((method) => method === 'patch');
    for (const words of one.typed) await type(one.label, words);
    await away(one);
    gate.open();
    await gate.left;
    await settle();
    const wrote = sent('patch', '/cases/').filter(([, path]) => !path.includes('/walls/'));
    expect(wrote.map(([, path, body]) => [path.slice(-one.at.length), one.reads(body)])).toEqual(one.typed.map((words) => [one.at, words]));
    expect(uiState.toasts).toEqual([]);
  });

  it('a line put back to what it was is written so', async () => {
    await open(['statement', 'm1']);
    shut((method) => method === 'patch');
    for (const words of ['driver', '']) await type('In what way', words);
    for (const words of ['02/01/2020', '01/01/2020']) await type('Since when', words);
    await away({ other: ['statement', 'm2'] });
    gate.open();
    await gate.left;
    await settle();
    expect(held.statements[0]).toMatchObject({ value: null, when: { raw: '2020-01-01' } });
  });

  it('a tie with no date is dated once, then corrected', async () => {
    held.links = [{ id: 'l1', type: 'leads', from: 'radko', to: 'bde', nature: null, confidence: 2, status: 'confirmed' }];
    held.statements = held.statements.slice(1);
    await open(['link', 'l1']);
    shut((method, path) => method === 'post' && path.endsWith('/timeline/claims'));
    await type('Since when', '02/01/2020');
    await type('Since when', '03/01/2020');
    await away({ other: ['statement', 'm2'] });
    gate.open();
    await gate.left;
    await settle();
    expect(held.links).toEqual([]);
    expect(held.statements.filter((row) => !['m2', 'k1', 'k2'].includes(row.id)).map((row) => [row.states, row.about, row.joins, row.when.raw])).toEqual([['led-by', 'bde', 'radko', '2020-01-03']]);
    expect(uiState.toasts).toEqual([]);
  });

  it('an hour is put on the clock of its place first', async () => {
    held.statements.push(claim('seen', 'seen-at', 'ilen', { at: 'kiln', when: whenOf('2026-03-14') }));
    await open(['statement', 'seen']);
    shut((method, path) => path.startsWith('/api/geo/zone') || method === 'patch');
    await type('When', '14/03/2026 09:20');
    await away({ other: ['statement', 'm2'] });
    gate.open();
    await gate.left;
    await settle();
    expect(held.statements.at(-1).when.raw).toMatch(/^2026-03-14T09:20/);
  });
});

describe('a line whose card is shut while it is being saved', () => {
  it('says why it was refused', async () => {
    held.links = [];
    held.statements = [claim('m1', 'member-of', 'radko', { joins: 'bde', when: whenOf('2020-01-01') })];
    gate.answer = (method) => { if (method === 'patch') throw new Error('The case refused'); };
    for (const [label, words] of [['In what way', 'driver'], ['Since when', '02/01/2020']]) {
      await open(['statement', 'm1']);
      shut((method) => method === 'patch');
      await type(label, words);
      await picks(null);
      gate.open();
      await settle();
      expect(uiState.toasts.map((one) => one.message)).toEqual(['The case refused']);
      uiState.toasts = [];
      await unmount(apps.pop());
    }
  });
});

describe('several things asked of one tie before the case has answered', () => {
  const drawn = () => tieOf(wall.facts, 'link', 'l1');

  it('are said of one statement, each source with the last', async () => {
    await open(['link', 'l1']);
    const tie = drawn();
    shut((method) => method === 'post');
    const asked = [change(wall, tie, { when: '2020-01-01' }), addSource(wall, tie, 'post'), addSource(wall, tie, 'page'), change(wall, tie, { nature: 'acting' })];
    await settle();
    gate.open();
    await Promise.all(asked);
    expect([held.links, held.statements]).toMatchObject([[], [{ states: 'led-by', joins: 'radko', cites: ['post', 'page'], value: 'acting', when: { raw: '2020-01-01' } }]]);
    expect(held.statements).toHaveLength(1);
  });

  it('are asked of the one it was corrected to', async () => {
    await open(['link', 'l1']);
    const tie = drawn();
    await Promise.all([correct(wall, tie, { id: 'ilen', type: 'person', label: 'Ilen Corin' }), change(wall, tie, { confidence: 3 })]);
    expect(held.links).toMatchObject([{ type: 'leads', from: 'ilen', to: 'bde', confidence: 3 }]);
  });

  it('are asked of it still when one of them was refused', async () => {
    await open(['link', 'l1']);
    const tie = drawn();
    gate.answer = (method, path) => { if (path.endsWith('/timeline/claims')) throw new Error('The case refused'); };
    const [dated, rated] = await Promise.allSettled([change(wall, tie, { when: '2020-01-01' }), change(wall, tie, { confidence: 3 })]);
    expect([dated.reason.message, rated.status]).toEqual(['The case refused', 'fulfilled']);
    expect(held.links).toMatchObject([{ id: 'l1', confidence: 3 }]);
  });
});

it('a tie taken away slowly leaves the card opened since', async () => {
  for (const words of ['Delete from the case', 'Drop']) {
    held.links = [{ id: 'l1', type: 'leads', from: 'radko', to: 'bde', nature: null, confidence: 2, status: 'suggested' }];
    await open(['link', 'l1']);
    shut((method) => method === 'del');
    await press(words);
    await picks('entity', 'osk');
    gate.open();
    await settle();
    expect([held.links, wall.state.sel]).toEqual([[], { kind: 'entity', id: 'osk' }]);
    await unmount(apps.pop());
  }
});

it('a tie of which only the end is known, said another way, still ends that day', async () => {
  held.links = [];
  held.statements = [claim('m1', 'member-of', 'radko', { joins: 'bde', when: whenOf('2024-05-01', true) })];
  await open(['statement', 'm1'], '2024-01-01');
  document.querySelector('[title="Say it another way"]').click();
  await settle();
  await press('eads', [...document.querySelectorAll('.float-menu')].at(-1));
  expect(sent('patch', '/timeline/claims/m1').at(-1)[2]).toMatchObject({ states: 'led-by', ends: true });
});

it('a tie with its own words is turned round, and one Undo turns it back', async () => {
  held.links = [{ id: 'kin', type: 'associated-with', from: 'ilen', to: 'radko', nature: 'uncle of', confidence: null, status: 'confirmed' }];
  await open(['link', 'kin']);
  const reads = () => held.links.map(({ type, from, to, nature }) => [type, from, nature, to]);
  document.querySelector('[title="Say it another way"]').click();
  await settle();
  await press('Turn it round');
  expect(reads()).toEqual([['associated-with', 'radko', 'uncle of', 'ilen']]);
  expect(wall.state.sel).toEqual({ kind: 'link', id: held.links[0].id });
  await wall.undo();
  await settle();
  expect(reads()).toEqual([['associated-with', 'ilen', 'uncle of', 'radko']]);
});

describe('a tie turned round', () => {
  const [first, second] = [['part-of', 'bde', 'div', 'attached', 2, 'confirmed'], ['part-of', 'div', 'bde', 'attached', 2, 'confirmed']];
  const under = () => held.links.map(({ type, from, to, nature, confidence, status }) => [type, from, to, nature, confidence, status]);
  const turn = () => reread(wall, tieOf(wall.facts, 'link', 'p1'), { states: 'part-of', subject: 'div', target: 'bde', value: 'attached' });
  const begun = () => { held.links = [{ id: 'p1', type: 'part-of', from: 'bde', to: 'div', nature: 'attached', confidence: 2, status: 'confirmed' }]; };
  beforeEach(() => {
    held.entities.div = thing('div', 'organization', '9th Division');
    begun();
  });

  it.each([['the wall stays open', null], ['the wall is left as the first goes', 'del'], ['the wall is left as the second is filed', 'post']])('is one tie of the case, refused or not: %s', async (_, slow) => {
    for (const refused of [false, true]) {
      begun();
      await open(['link', 'p1']);
      if (slow) shut((method, path) => method === slow && path.includes('/links'));
      let loop = refused;
      gate.answer = (method, path) => {
        if (!loop || method !== 'post' || !path.endsWith('/links')) return null;
        loop = false;
        throw new Error('A loop of command');
      };
      const turned = turn().then(() => 'turned', (e) => e.message);
      await settle();
      const left = slow ? wall.leave() : null;
      await settle();
      gate.open?.();
      expect(await turned).toBe(refused ? 'A loop of command' : 'turned');
      await left;
      await settle();
      expect(under()).toEqual([refused ? first : second]);
      // refused, nothing was done: there is nothing to undo
      if (!slow) expect([wall.state.sel, wall.state.undos.length]).toEqual([{ kind: 'link', id: held.links[0].id }, refused ? 0 : 1]);
      await unmount(apps.pop());
    }
  });

  it('goes back and round again with Undo and Redo, and a proposal stays one', async () => {
    // nobody rated what nobody kept yet
    Object.assign(held.links[0], { status: 'suggested', confidence: null });
    const [proposed, turned] = [first, second].map((one) => [...one.slice(0, 4), null, one === first ? 'suggested' : 'confirmed']);
    await open(['link', 'p1']);
    await turn();
    await settle();
    expect(under()).toEqual([turned]);
    for (const [way, one] of [['undo', proposed], ['redo', turned], ['undo', proposed]]) {
      await wall[way]();
      await settle();
      expect(under()).toEqual([one]);
    }
    await remove(wall, tieOf(wall.facts, 'link', held.links[0].id));
    expect(under()).toEqual([]);
    await wall.undo();
    expect(under()).toEqual([proposed]);
  });

  it('leaves the card opened since', async () => {
    await open(['link', 'p1']);
    shut((method) => method === 'del');
    const turned = turn();
    await picks('entity', 'osk');
    gate.open();
    await turned;
    expect(wall.state.sel).toEqual({ kind: 'entity', id: 'osk' });
  });
});

it('a position read slowly is of the place it was typed on, whatever is picked since', async () => {
  await open('kiln');
  shut((method, path) => path.startsWith('/api/geo/parse'));
  await typing('Where is it?', '37U DQ 00000 53000');
  await enter('Where is it?');
  await picks('entity', 'osk');
  gate.open();
  await settle();
  expect(sent('patch', '/entities/').map(([, path]) => path)).toEqual([`/api/cases/${wall.state.caseId}/entities/kiln`]);
});

describe('asked of the card of a case left before the answer', () => {
  /** Leave for another case while `asked` is waited for: what was written there. */
  async function leftDuring(asked, act) {
    let waited = 0;
    shut((method, path) => asked(method, path) && Boolean(waited += 1));
    await act();
    expect(waited).toBeGreaterThan(0);
    const away = wall.enter('elsewhere');
    await settle();
    gate.open();
    await away;
    await settle();
    expect(wall.state.caseId).toBe('elsewhere');
    return held.calls.filter(([method, path]) => method !== 'get' && path.includes('/cases/elsewhere/'));
  }

  it('where a place is, or the hour of a sighting, is written in no other', async () => {
    await open('kiln');
    expect(await leftDuring((method, path) => path.startsWith('/api/geo/parse'), async () => {
      await typing('Where is it?', '37U DQ 00000 53000');
      await enter('Where is it?');
    })).toEqual([]);
    held.links = [];
    held.statements = [claim('seen', 'seen-at', 'ilen', { at: 'kiln', when: whenOf('2026-03-14') })];
    await unmount(apps.pop());
    await open(['statement', 'seen']);
    expect(await leftDuring((method, path) => path.startsWith('/api/geo/zone'), () => type('When', '14/03/2026 09:20'))).toEqual([]);
  });

  it('a picture deleted, or two made one, is not looked for nor undone there', async () => {
    const image = { id: 'p1', path: 'a.png', thumbnail: 'a.png', title: 'From the desk', direct: true, primary: true };
    gate.answer = (method, path) => {
      if (path.includes('/merge-preview')) return { fields: { kept: {}, added: {}, conflicts: [] }, links: { moved: 0, twins: 0, loops: 0 }, images: {}, pins: {}, views: [], sheets: 0, notes: 0 };
      if (path.endsWith('/merge')) return { merge: 'm1', survivor: held.entities.radko };
      return path.endsWith('/images') ? { images: [image] } : null;
    };
    await open('radko');
    button('Look at From the desk').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true }));
    await settle();
    await press('Take it off');
    await leftDuring((method) => method === 'del', () => press('Delete', document.querySelector('[role="alertdialog"], [role="dialog"]')));
    expect(held.calls.filter(([, path]) => path.includes('/cases/elsewhere/entities/'))).toEqual([]);
    expect(uiState.toasts).toEqual([]);

    await unmount(apps.pop());
    held.links = [{ id: 'same', type: 'associated-with', from: 'radko', to: 'ilen', nature: MAYBE_SAME, confidence: null, status: 'confirmed' }];
    await open(['link', 'same']);
    await press('Make them one');
    await leftDuring((method, path) => path.endsWith('/merge'), () => press('Merge subjects'));
    expect([wall.canUndo, wall.state.sel]).toEqual([false, null]);
    expect(uiState.toasts.map((one) => [one.message, Boolean(one.action)])).toEqual([['Ilen Corin and Radko Vescar are one card now, on every wall.', false]]);
  });
});
