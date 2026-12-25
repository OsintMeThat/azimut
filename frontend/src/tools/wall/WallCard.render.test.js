// @vitest-environment happy-dom
import { mount, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { begin, button, claim, held, press, sent, settle, text, type, whenOf } from './wallCase.fixture.js';

vi.mock('../../lib/api.js', async () => ({ api: (await import('./wallCase.fixture.js')).api, ApiError: Error }));

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { default: WallCard } = await import('./WallCard.svelte');
const { default: WallGaps } = await import('./card/WallGaps.svelte');

let app = [];
let wall;
async function show({ day = '2026-03-20', pick = null, canvas = null, gaps = false, cards = [], view = 'people' } = {}) {
  held.spec = { ...emptySpec(view), day };
  for (const id of cards) held.spec.people.cards[id] = { x: 0, y: 0 };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  app = [mount(WallCard, { target: document.body, props: { wall, canvas } })];
  if (gaps) app.push(mount(WallGaps, { target: document.body, props: { wall, canvas } }));
  if (pick) wall.pick(...pick);
  await settle();
}
beforeEach(begin);
afterEach(async () => {
  for (const one of app) await unmount(one);
  app = [];
  document.body.innerHTML = '';
});

describe('the card of what is picked', () => {
  it('reads a unit at the day, and asks for what nobody said', async () => {
    await show({ pick: ['entity', 'bde'] });
    expect(text()).toContain('Led by Radko Vescar');
    expect(text()).toContain('Under no known unit');
    expect(text()).toContain('No known base');
    await press('No known base');
    // a base asked for is a base: only the place is left to say
    expect(document.querySelector('.tie-form [aria-checked="true"]').textContent).toBe('Based there');
    expect(button('Add', document.querySelector('.tie-form .acts')).title).toBe('Say which place first');
  });

  it('saves a field as it is left, one step of Undo', async () => {
    await show({ pick: ['entity', 'radko'] });
    await type('Role', 'General');
    expect(held.entities.radko.attrs.role).toBe('General');
    await wall.undo();
    await settle();
    expect(document.querySelector('[aria-label="Role"]').value).toBe('Colonel');
  });

  it('closes on Escape, and offers the way to another card only where there is one', async () => {
    const way = vi.fn();
    await show({ pick: ['entity', 'radko'], canvas: { way } });
    await press('Way to…');
    expect(way).toHaveBeenCalledWith('radko');
    document.querySelector('.wall-card').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    await settle();
    expect(document.querySelector('.wall-card')).toBe(null);
    await unmount(app.pop());
    wall.pick('entity', 'radko');
    app.push(mount(WallCard, { target: document.body, props: { wall } }));
    await settle();
    expect(document.querySelector('.wall-card [aria-label="Name"]').value).toBe('Radko Vescar');
    expect(text()).not.toContain('Way to…');
  });

  it('says how a unit ended, and asks nothing more of it', async () => {
    held.statements = [claim('end', 'ended', 'bde', { when: whenOf('2026-03-03') })];
    await show({ pick: ['entity', 'bde'] });
    expect(document.querySelector('.ended').textContent.replace(/\s+/g, ' ').trim()).toBe('Disbanded 3 Mar 2026');
    expect(text()).not.toContain('No known base');
  });
});

describe('where somebody is, and where they were seen', () => {
  beforeEach(() => {
    held.links.push({ id: 'l2', type: 'based-at', from: 'ilen', to: 'osk', nature: 'home', confidence: null, status: 'confirmed' });
    held.statements = [claim('s1', 'seen-at', 'ilen', { at: 'kiln', when: whenOf('2026-03-14T09:22'), cites: ['page'] })];
    held.entities.ilen.proofs = 2;
    held.proofs.ilen = [
      { id: 'page', type: 'proof', label: 'Kiln crossing proof', attrs: { spec: 'proofs/a.json', thumb: null }, when: '2026-03-14', places: [{ id: 'kiln', label: 'Kiln crossing' }], seen: true },
      { id: 'other', type: 'proof', label: 'Depot gate', attrs: { spec: 'proofs/b.json', thumb: null }, when: '2026-03-16', places: [{ id: 'osk', label: 'Osk depot' }], seen: true },
    ];
  });

  it('lists a home as a home, and each sighting once, the last first', async () => {
    await show({ pick: ['entity', 'ilen'] });
    expect(text()).toContain('Lives at Osk depot');
    const seen = document.querySelector('[aria-label="Seen"]');
    // the proof cited by the sighting adds nothing, the other is read in without being filed
    expect([...seen.querySelectorAll('li b')].map((one) => one.textContent)).toEqual(['Osk depot', 'Kiln crossing']);
    expect(text(seen)).toContain('14 Mar 2026, 09:22');
    expect(document.querySelectorAll('[aria-label="Proofs"] li')).toHaveLength(2);
    expect(sent('post', 'claims')).toEqual([]);
  });
});

describe('an undated tie', () => {
  it('becomes a statement on its first date, says so nowhere, and Undo brings the tie back', async () => {
    await show({ pick: ['link', 'l1'] });
    expect(text()).toContain('How do we know?');
    await type('Since when', '14/03/2026');
    expect(held.links).toEqual([]);
    expect(held.statements[0]).toMatchObject({ states: 'led-by', about: 'bde', joins: 'radko', confidence: 'probable', when: { start: '2026-03-14' } });
    expect(text()).toContain('since 14 Mar 2026');
    await wall.undo();
    await settle();
    expect(held.links).toHaveLength(1);
    expect(held.statements).toEqual([]);
  });

  it('offers today only as a press, never as a day already put in', async () => {
    await show({ day: null, pick: ['link', 'l1'] });
    expect(document.querySelector('[aria-label="Since when"]').value).toBe('');
    await press('By today, start not known');
    expect(held.statements[0].when.raw).toMatch(/^\d{4}-\d{2}-\d{2}~$/);
  });
});

describe('how it is known', () => {
  beforeEach(() => {
    held.links = [];
    held.statements = [claim('s1', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-03-14'), cites: ['post', 'page'] }), claim('s2', 'led-by', 'bde', { joins: 'ilen', when: whenOf('2026-03-14'), contradicts: ['s1'], cites: ['post'] })];
  });

  it('counts two sources of one hand once, with what says otherwise beside them', async () => {
    await show({ pick: ['statement', 's1'] });
    expect(text()).toContain('Both from Tamsin Rook, counted once');
    expect(text(document.querySelector('[aria-label="What says otherwise"]'))).toContain('Ilen Corin leads 41st Brigade');
  });

  it('rates it in one press, and unrates it in another', async () => {
    await show({ pick: ['statement', 's1'] });
    await press('Certain');
    expect(held.statements[0].confidence).toBe('certain');
    await press('Certain');
    expect(held.statements[0].confidence).toBe(null);
  });
});

/** The list behind the button of what is to be settled or found out, opened and closed. */
const toCheck = () => document.querySelector('[role="dialog"][aria-label="To check"]');
const check = async () => { document.querySelector('.gaps').click(); await settle(); };

describe('what the wall does not know', () => {
  const cards = ['bde', 'radko', 'ilen'];
  const sightings = () => { held.statements = [claim('one', 'seen-at', 'ilen', { at: 'kiln', when: whenOf('2026-03-14T09:10'), cites: ['post'] }), claim('two', 'seen-at', 'ilen', { at: 'osk', when: whenOf('2026-03-14T09:22'), cites: ['page'] })]; };

  it('is folded by kind and counted nowhere but there, each line opening the card it is about', async () => {
    await show({ gaps: true, cards });
    // a leader with no source and no known base are nothing to settle
    expect(document.querySelector('.gaps').textContent.trim()).toBe('To check');
    await check();
    expect([...toCheck().querySelectorAll('h3')].map((one) => text(one))).toEqual(['No known leader or base1', 'No source1']);
    expect(text(toCheck())).not.toContain('41st Brigade has no known base');
    await press('No source', toCheck());
    expect(text(toCheck())).toContain('Radko Vescar leads 41st Brigade');
    await press('No known leader or base', toCheck());
    await press('has no known base', toCheck());
    expect(wall.state.sel).toEqual({ kind: 'entity', id: 'bde' });
  });

  it('counts what is to be settled, and opens the list on it', async () => {
    sightings();
    held.links = [];
    held.statements.push(claim('led', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-01-10'), cites: ['post'] }), claim('other', 'led-by', 'bde', { joins: 'ilen', when: whenOf('2026-01-10'), cites: ['page'] }));
    await show({ gaps: true, cards });
    expect(document.querySelector('.gaps').textContent.trim()).toBe('2 to settle');
    await check();
    const [first, second, ...others] = [...toCheck().querySelectorAll('section')];
    expect(text(first)).toContain(' leads 41st Brigade, or ');
    expect(text(second)).toContain('twelve minutes and 37 km apart');
    expect(others.map((one) => one.querySelector('button').getAttribute('aria-expanded'))).toEqual(['false']);
  });

  it('has nothing to say of a reading with nothing on it', async () => {
    await show({ gaps: true });
    expect(document.querySelector('.gaps').textContent.trim()).toBe('To check');
    await check();
    expect(text(toCheck()).trim()).toBe('Nothing on this reading yet.');
  });

  it('keeps its list while a hand moves through the days, and reads the day it stops on', async () => {
    held.statements = [claim('base', 'based-at', 'bde', { at: 'osk', when: whenOf('2026-04-01'), cites: ['page'] })];
    await show({ gaps: true, cards });
    await check();
    const said = () => text(toCheck());
    const before = said();
    const april = wall.day + 30;
    wall.peekDay(april);
    await settle();
    expect(said()).toBe(before);
    wall.setDay(april);
    await settle();
    expect(said()).not.toBe(before);
  });

  it('sets two sightings side by side, and one press says which holds', async () => {
    sightings();
    await show({ gaps: true, cards });
    await press('1 to settle');
    await press('twelve minutes and 37 km apart');
    expect(text()).toContain('Twelve minutes and 37 km apart');
    expect([...document.querySelectorAll('.where b')].map((one) => one.textContent)).toEqual(['Kiln crossing', 'Osk depot']);
    await press('This one holds', document.querySelectorAll('.wall-card .part')[1]);
    expect(held.statements.map((one) => one.confidence)).toEqual(['possible', 'probable']);
    expect(held.statements[1].contradicts).toEqual(['one']);
    expect(wall.state.sel).toEqual({ kind: 'statement', id: 'two' });
    await wall.undo();
    await settle();
    expect(held.statements.map((one) => one.confidence)).toEqual([null, null]);
    await press('1 to settle');
    expect(text(toCheck())).toContain('twelve minutes and 37 km apart');
  });

  it('opens who was seen from the two sightings', async () => {
    sightings();
    await show({ pick: ['apart', 'one two'], cards });
    await press('Open the card of Ilen Corin');
    expect(wall.state.sel).toEqual({ kind: 'entity', id: 'ilen' });
  });

  it('leaves two sightings as they are, and does not ask again', async () => {
    held.statements = [claim('one', 'seen-at', 'ilen', { at: 'kiln', when: whenOf('2026-03-14T09:10') }), claim('two', 'seen-at', 'ilen', { at: 'osk', when: whenOf('2026-03-14T09:22') })];
    await show({ gaps: true, cards, pick: ['apart', 'one two'] });
    await press('Cannot tell yet');
    expect(wall.state.spec.show.apart).toEqual(['one two']);
    await check();
    expect(text(toCheck())).not.toContain('apart');
    expect(held.statements.map((one) => one.confidence)).toEqual([null, null]);
  });
});

describe('what the case names and the wall does not show', () => {
  const canvas = {
    reveal: vi.fn(),
    add: vi.fn((things) => wall.edit('Put on the wall', (spec) => { for (const { id } of things) spec.people.cards[id] = { x: 0, y: 0 }; })),
  };
  beforeEach(() => {
    canvas.add.mockClear();
    held.apart = true;
    held.statements = [
      claim('s1', 'led-by', 'bde', { joins: 'ilen', when: whenOf('2026-03-10'), cites: ['post'] }), claim('s2', 'based-at', 'bde', { at: 'osk', when: whenOf('2026-03-01') }),
      claim('one', 'seen-at', 'radko', { at: 'kiln', when: whenOf('2026-03-14T09:10'), cites: ['post'] }), claim('two', 'seen-at', 'radko', { at: 'osk', when: whenOf('2026-03-14T09:22'), cites: ['page'] }),
    ];
  });

  it('is on the card by name, with its source, and one press puts it on the wall', async () => {
    await show({ pick: ['entity', 'bde'], cards: ['bde', 'radko'], canvas });
    expect(text()).toContain('Led by Ilen Corin');
    expect(text()).toContain('Based at Osk depot');
    expect(text()).not.toMatch(/No known (leader|base)/);
    await press('Led by Ilen Corin');
    expect(text(document.querySelector('.wall-card .more'))).toContain('A post');
    await press('Put Ilen Corin on the wall');
    expect(canvas.add).toHaveBeenCalledWith([expect.objectContaining({ id: 'ilen' })], { by: 'bde' });
    expect(button('Open the card of Ilen Corin')).toBeTruthy();
    expect(button('Put Ilen Corin on the wall')).toBeFalsy();
  });

  it('takes a day, a rating and a new answer like any other', async () => {
    await show({ pick: ['statement', 's1'], cards: ['bde', 'radko'], canvas });
    expect(text()).toContain('41st Brigade led by Ilen Corin');
    expect(button('Take off this wall')).toBeFalsy(); // it draws no line to leave out
    await press('Certain');
    expect(held.statements[0].confidence).toBe('certain');
    await wall.undo();
    await settle();
    expect(held.statements[0].confidence).toBe(null);
    await press('Put Ilen Corin on the wall');
    expect(wall.state.spec.people.cards.ilen).toBeTruthy();
  });

  it('is in the gaps: two sightings compared with neither place there, both put on in one press', async () => {
    await show({ gaps: true, cards: ['bde', 'radko'], canvas });
    await press('1 to settle');
    expect(text(toCheck())).not.toContain('41st Brigade has no known');
    await press('twelve minutes and 37 km apart');
    await press('Put both places on the wall');
    expect(canvas.add.mock.calls[0][0].map((one) => one.id)).toEqual(['kiln', 'osk']);
    expect(button('Put both places on the wall')).toBeFalsy();
  });

  it('offers no card where a reading takes none', async () => {
    held.spec = null;
    await show({ pick: ['entity', 'bde'], cards: ['bde', 'radko'], canvas, view: 'orbat' });
    expect(text()).toContain('Led by Ilen Corin');
    expect(button('Put Ilen Corin on the wall')).toBeFalsy();
    expect(button('Open the card of Ilen Corin')).toBeFalsy();
  });

  it('says that not everything was read, and never that nobody is known, past what a wall holds', async () => {
    held.statements = [];
    held.links = [];
    held.truncated = true;
    await show({ gaps: true, pick: ['entity', 'bde'], cards: ['bde', 'radko'], canvas });
    expect(text()).toContain('Not everything is read here.');
    expect(text()).not.toContain('No known');
    await check();
    expect(text(toCheck())).toContain('Not everything is read here: a wall reads 3,000 things at most.');
    expect(text(toCheck())).not.toContain('Everything here has a source');
  });
});
