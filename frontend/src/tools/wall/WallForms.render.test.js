// @vitest-environment happy-dom
import { mount, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { begin, button, choose, claim, held, press, settle, text, thing, type, whenOf } from './wallCase.fixture.js';

vi.mock('../../lib/api.js', async () => ({ api: (await import('./wallCase.fixture.js')).api, ApiError: Error }));

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { default: WallCard } = await import('./WallCard.svelte');

let app;
let wall;
async function open(id, day = '2026-03-20') {
  held.spec = { ...emptySpec(), day };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  app = mount(WallCard, { target: document.body, props: { wall } });
  wall.pick('entity', id);
  await settle();
}
const form = () => document.querySelector('.tie-form');
const add = () => button('Add', form().querySelector('.acts'));
/** What a new tie is said to be, from the menu of the card. */
async function tie(what) {
  await press('Tie it to…');
  await press(what, document.querySelector('[aria-label="Tie it to"]'));
}
beforeEach(begin);
afterEach(async () => {
  await unmount(app);
  document.body.innerHTML = '';
});

describe('a place said of somebody', () => {
  it('is asked for what it is to them, and files only that', async () => {
    await open('ilen', null);
    await tie('A place');
    await choose('Which place?', 'Osk');
    expect(add().title).toBe('Say what the place is to them');
    await press('Lives there', form());
    expect(add().disabled).toBe(false);
    await press('Add', form().querySelector('.acts'));
    expect(held.links.at(-1)).toMatchObject({ type: 'based-at', from: 'ilen', to: 'osk', nature: 'home' });
  });

  it('may be answered by nobody knowing it, for a home as for a base', async () => {
    await open('ilen');
    await tie('A place');
    await press('No known home');
    expect(text(form())).not.toContain('Lives there');
    await press('Add', form().querySelector('.acts'));
    expect(held.statements.at(-1)).toMatchObject({ states: 'based-at', about: 'ilen', at: null, value: 'home', when: { raw: '2026-03-20' } });
    expect(text(document.querySelector('.wall-card'))).toContain('No known home');
  });

  it('seen there takes its day, and says nothing of where they live', async () => {
    await open('ilen', null);
    await tie('A place');
    await choose('Which place?', 'Kiln');
    await press('Seen there', form());
    // on Today no day is put in: a sighting without one is no sighting
    expect(document.querySelector('[aria-label="When"]').value).toBe('');
    expect(add().title).toBe('Say when');
    await type('When', '14/03/2026 09:20');
    await press('Add', form().querySelector('.acts'));
    expect(held.statements[0]).toMatchObject({ states: 'seen-at', about: 'ilen', at: 'kiln', when: { raw: '2026-03-14T09:20:00+02:00' } });
    expect(held.links).toHaveLength(1);
  });
});

describe('a second answer to what has one', () => {
  it('asks whether it changed or a source disagrees, and files the two differently', async () => {
    held.statements = [claim('led', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-01-10') })];
    held.links = [];
    await open('bde');
    await tie('Its leader');
    await choose('Who leads it?', 'Ilen');
    await type('Since when', '18/03/2026');
    expect(text(form())).toContain('Radko Vescar until 17 Mar 2026.');
    await press('A source says otherwise', form());
    expect(text(form())).toContain('Radko Vescar stays, with this beside it');
    await press('Add', form().querySelector('.acts'));
    expect(held.statements).toHaveLength(2);
    expect(held.statements[1]).toMatchObject({ states: 'led-by', joins: 'ilen', contradicts: ['led'], when: { raw: '2026-01-10' } });
  });

  it('opens what the case says already rather than file it twice', async () => {
    await open('bde');
    await tie('Its leader');
    await choose('Who leads it?', 'Radko');
    expect(text(form())).toContain('The case says so already.');
    await press('Open it', form());
    expect(wall.state.sel).toEqual({ kind: 'link', id: 'l1' });
  });
});

it('a name the case does not have is filed with its tie, on Enter', async () => {
  await open('ilen', null);
  await tie('Somebody they know');
  await choose('Who are they tied to?', 'Pavel Orsk');
  await type('In what way', 'brother of');
  await press('Add', form().querySelector('.acts'));
  const made = Object.values(held.entities).find((one) => one.label === 'Pavel Orsk');
  expect(made.type).toBe('person');
  expect(held.links.at(-1)).toMatchObject({ type: 'associated-with', nature: 'brother of' });
});

describe('equipment counted by hand', () => {
  beforeEach(() => {
    held.entities.tank = thing('tank', 'equipment-type', 'T-90M');
    held.statements = [claim('first', 'equipped-with', 'bde', { joins: 'tank', count: 3, condition: 'destroyed', when: whenOf('2026-03-12'), cites: ['page'] })];
  });
  async function lose(day) {
    await press('Count');
    await press('Which model?');
    await choose('Which model', 'T-90M');
    await type('How many', '3');
    await press('Destroyed', document.querySelector('.kit'));
    await type('When', day);
    await press('Add', document.querySelector('.kit .acts'));
  }

  it('asks whether a loss of the same week is the same one, and then only adds its source', async () => {
    await open('bde');
    await lose('14/03/2026');
    expect(text(document.querySelector('[aria-label="Already counted?"]'))).toContain('3 × T-90M destroyed, 12 Mar 2026, from Kiln crossing proof.');
    expect(held.statements).toHaveLength(1);
    await press('The same one');
    expect(held.statements).toHaveLength(1);
  });

  it('counts another one apart', async () => {
    await open('bde');
    await lose('14/03/2026');
    await press('Another one');
    expect(held.statements).toHaveLength(2);
    expect(held.statements[1]).toMatchObject({ states: 'equipped-with', about: 'bde', joins: 'tank', count: 3, condition: 'destroyed' });
  });

  it('asks nothing of a loss two months later', async () => {
    held.spec = null;
    await open('bde', null);
    await lose('14/05/2026');
    expect(held.statements).toHaveLength(2);
  });
});

it('a unit ends by merging into another, on a day', async () => {
  held.entities.fifth = thing('fifth', 'organization', '5th Battalion', { attrs: { echelon: 'battalion' } });
  await open('bde');
  await press('Its end');
  await press('Merged into…');
  await choose('Merged into', '5th');
  await type('When', '03/03/2026');
  await press('Add', document.querySelector('.change .acts'));
  expect(held.statements[0]).toMatchObject({ states: 'ended', about: 'bde', joins: 'fifth', when: { raw: '2026-03-03' } });
  expect(text()).toContain('Merged into 5th Battalion 3 Mar 2026');
});
