// @vitest-environment happy-dom
import { mount, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { begin, button, choose, claim, held, press, sent, settle, text, thing, type, whenOf } from './wallCase.fixture.js';

vi.mock('../../lib/api.js', async () => ({ api: (await import('./wallCase.fixture.js')).api, ApiError: Error }));

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { default: WallCard } = await import('./WallCard.svelte');
const { default: WallGaps } = await import('./card/WallGaps.svelte');

let apps = [];
let wall;
const canvas = {
  reveal: vi.fn(),
  add: vi.fn((things) => wall.edit('Put on the wall', (spec) => { for (const { id } of things) spec.people.cards[id] = { x: 0, y: 0 }; })),
};
async function open(kind, id, { cards = ['bde', 'radko', 'ilen'], day = '2026-03-20', view = 'people' } = {}) {
  held.spec = { ...emptySpec(view), day };
  for (const one of cards) held.spec.people.cards[one] = { x: 0, y: 0 };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  apps = [mount(WallCard, { target: document.body, props: { wall, canvas } })];
  wall.pick(kind, id);
  await settle();
}
const form = () => document.querySelector('.tie-form');
const box = (label) => document.querySelector(`[role="dialog"][aria-label="${label}"]`);
const key = async (at, name) => {
  at.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true }));
  await settle();
};
const typeIn = async (field, words) => {
  field.value = words;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  await settle();
};
const feet = (at) => [...at.querySelectorAll('button')].map((one) => one.textContent.trim()).slice(-2);

beforeEach(() => {
  begin();
  canvas.add.mockClear();
  canvas.reveal.mockClear();
});
afterEach(async () => {
  for (const one of apps) await unmount(one);
  document.body.innerHTML = '';
});

describe('the two ways a tie leaves', () => {
  it('stand at the foot of its card: off this wall, where the case keeps it', async () => {
    await open('link', 'l1');
    expect(feet(document.querySelector('.wall-card footer'))).toEqual(['Take off this wall', 'Delete from the case']);
    await press('Take off this wall');
    expect(wall.state.spec.people.hidden).toEqual(['l1']);
    expect(wall.state.sel).toBe(null);
    expect(held.links).toHaveLength(1);
    await wall.undo();
    await settle();
    expect(wall.state.spec.people.hidden).toEqual([]);
  });

  it('or out of the case, which Undo brings back', async () => {
    await open('link', 'l1');
    await press('Delete from the case');
    expect(held.links).toEqual([]);
    expect(document.querySelector('.wall-card')).toBe(null);
    await wall.undo();
    await settle();
    expect(held.links).toHaveLength(1);
  });

  it('stand under its line on another card too, last and in the same words', async () => {
    await open('entity', 'bde');
    await press('Led by Radko Vescar');
    expect(feet(document.querySelector('.fact .more'))).toEqual(['Take off this wall', 'Delete from the case']);
    await press('Take off this wall', document.querySelector('.fact .more'));
    expect(wall.state.spec.people.hidden).toEqual(['l1']);
  });

  it('are the last two of a card as well', async () => {
    await open('entity', 'radko');
    expect(feet(document.querySelector('.wall-card footer'))).toEqual(['Take off this wall', 'Delete from the case']);
  });
});

it('a tie undone while its card is open closes it, whatever was open in it', async () => {
  const broken = [];
  const heard = (event) => { broken.push(event.error ?? event.reason); };
  window.addEventListener('error', heard);
  process.on('unhandledRejection', heard);
  held.links = [];
  held.statements = [claim('led', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-01-10') })];
  await open('entity', 'bde');
  for (const inside of [null, 'Add a source', 'Something says otherwise', 'Somebody else since…', 'Wrong name? Correct it']) {
    await wall.say({ states: 'led-by', about: 'bde', joins: 'ilen', when: '2026-03-18', cites: [] });
    wall.pick('statement', held.statements.at(-1).id);
    await settle();
    if (inside) await press(inside);
    await wall.undo();
    await settle();
    expect(document.querySelector('.wall-card'), inside ?? 'nothing open').toBe(null);
    expect(document.querySelector('.float-menu'), inside ?? 'nothing open').toBe(null);
  }
  window.removeEventListener('error', heard);
  process.off('unhandledRejection', heard);
  expect(broken).toEqual([]);
});

describe('a new commander', () => {
  it('is said from the line of the one before, who keeps his days', async () => {
    held.links = [];
    held.statements = [claim('led', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-01-10') })];
    await open('entity', 'bde');
    await press('Led by Radko Vescar');
    // first on the line that opens, above how it is known
    expect([...document.querySelectorAll('.fact .more button')].slice(0, 2).map((one) => one.textContent.trim())).toEqual(['Somebody else since…', 'Wrong name? Correct it']);
    await press('Somebody else since…');
    await choose('Who leads it?', 'Ilen');
    expect(document.activeElement.getAttribute('aria-label')).toBe('Since when');
    await type('Since when', '18/03/2026', form());
    expect(text(form())).toContain('Radko Vescar until 17 Mar 2026.');
    await press('Add', form().querySelector('.acts'));
    expect(held.statements.map((one) => [one.joins, one.when.raw])).toEqual([['radko', '2026-01-10'], ['ilen', '2026-03-18']]);
    // filed, it took the line it was opened from: nothing half written is left on the card
    wall.pick('entity', 'radko');
    await settle();
    wall.pick('entity', 'bde');
    await settle();
    expect(form()).toBe(null);
  });

  it('is not what a wrong name is: that one is corrected, its day kept', async () => {
    held.links = [];
    held.statements = [claim('led', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-01-10') })];
    await open('entity', 'bde');
    await press('Led by Radko Vescar');
    await press('Wrong name? Correct it');
    await choose('Who or what it is instead', 'Ilen');
    expect(held.statements.map((one) => [one.joins, one.when.raw])).toEqual([['ilen', '2026-01-10']]);
  });
});

describe('a source', () => {
  const cited = () => held.statements.find((one) => one.id === 's1').cites;
  beforeEach(() => {
    held.links = [];
    held.sources = { ...held.sources, s1: { id: 's1', type: 'claim', label: 'Radko Vescar leads 41st Brigade' }, s2: { id: 's2', type: 'claim', label: 'Ilen Corin leads 41st Brigade' } };
    held.statements = [claim('s1', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-03-14') }), claim('s2', 'led-by', 'bde', { joins: 'ilen', when: whenOf('2026-03-14'), contradicts: ['s1'] })];
  });

  it('is never picked by an Enter with nothing typed, and is never the tie nor what stands against it', async () => {
    await open('statement', 's1');
    await press('Add a source');
    const rows = () => [...box('Add a source').querySelectorAll('[role="option"]')].map((one) => text(one));
    expect(rows().join(' ')).toContain('A post');
    expect(rows().join(' ')).not.toContain('leads 41st Brigade');
    await key(box('Add a source').querySelector('input'), 'Enter');
    expect(cited()).toEqual([]);
    expect(sent('patch', 'claims')).toEqual([]);
    expect(box('Add a source')).toBeTruthy();
  });

  it('is a witness as well: told by them, whose hand it is', async () => {
    held.sources.rosa = { id: 'rosa', type: 'person', label: 'Rosa Kemper', by: null, at: null };
    await open('statement', 's1');
    await press('Add a source');
    await choose('Add a source', 'Rosa');
    expect(cited()).toEqual(['rosa']);
    const card = document.querySelector('[aria-label="Sources"]');
    expect(text(card)).toContain('Told by Rosa Kemper');
    expect(text(card)).not.toContain('No author or date given');
    expect(button('Open Details', card)).toBeTruthy();
  });

  it('is the page whose address is typed, cited when the case has it', async () => {
    held.lookup = [{ id: 'post', type: 'social-post', label: 'A post', attrs: {} }];
    await open('statement', 's1');
    await press('Add a source');
    const field = box('Add a source').querySelector('input');
    await typeIn(field, 'https://example.org/post/9');
    await key(field, 'Enter');
    await new Promise((done) => setTimeout(done, 260)); // the address is looked up once typing stops
    await settle();
    expect(sent('get', 'sources/lookup')[0][1]).toContain(encodeURIComponent('https://example.org/post/9'));
    expect(cited()).toEqual(['post']);
    expect(box('Add a source')).toBe(null);
  });

  it('that denies it is named as one only when there is one', async () => {
    const says = () => text(document.querySelector('[aria-label="What says otherwise"]'));
    const denial = (cites) => [held.statements[0], claim('s2', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-03-14'), contradicts: ['s1'], confidence: 'refuted', cites })];
    held.statements = denial([]);
    await open('statement', 's1');
    expect(says()).toContain('Said to be wrong, no source yet');
    for (const one of apps) await unmount(one);
    held.statements = denial(['post']);
    await open('statement', 's1');
    expect(says()).toContain('A source denies it');
  });
});

describe('a place', () => {
  it('is put somewhere from its card, in any form the app reads', async () => {
    held.entities.osk = thing('osk', 'place', 'Osk depot');
    held.statements = [claim('one', 'seen-at', 'ilen', { at: 'kiln', when: whenOf('2026-03-14T09:10'), cites: ['post'] }), claim('two', 'seen-at', 'ilen', { at: 'osk', when: whenOf('2026-03-14T09:22'), cites: ['page'] })];
    await open('entity', 'osk', { cards: ['ilen', 'osk', 'kiln'] });
    apps.push(mount(WallGaps, { target: document.body, props: { wall, canvas } }));
    await settle();
    expect(document.querySelector('.gaps').textContent.trim()).toBe('To check');
    await type('Where is it?', 'nowhere at all');
    expect(text()).toContain('No position could be read from that.');
    expect(document.querySelector('[aria-label="Where is it?"]').value).toBe('nowhere at all');
    await type('Where is it?', '37U DQ 00000 53000');
    expect(held.entities.osk.attrs).toMatchObject({ lat: 48.33, lon: 37 });
    // located, its sighting can be held against another
    expect(document.querySelector('.gaps').textContent.trim()).toBe('1 to settle');
    await type('Where is it?', '');
    expect(held.entities.osk.point).toBe(null);
  });

  it('asks what kind it is without a press, and the rest in words anybody has', async () => {
    await open('entity', 'osk');
    await type('Kind of place', 'depot');
    expect(held.entities.osk.attrs.kind).toBe('depot');
    expect(text(document.querySelector('[aria-label="Facts"]'))).toContain('give or take, in metres, how it was found');
  });
});

describe('a unit under another', () => {
  it('is typed in the box of the order of battle, and gets its card beside', async () => {
    await open('entity', 'bde');
    await press('Unit under it');
    expect(form()).toBe(null);
    const dialog = box('Add a unit');
    await typeIn(dialog.querySelector('input'), '3rd Company');
    await key(dialog.querySelector('input'), 'Enter');
    const made = Object.values(held.entities).find((one) => one.label === '3rd Company');
    expect(held.links.at(-1)).toMatchObject({ type: 'part-of', from: made.id, to: 'bde' });
    expect(canvas.add).toHaveBeenCalledWith([expect.objectContaining({ id: made.id })], { by: 'bde' });
    // the box waits for the next one
    expect(box('Add a unit')).toBeTruthy();
    // which is told from those of the wall, and is never the one it goes under
    await typeIn(dialog.querySelector('input'), '3rd company');
    expect(text(dialog.querySelector('.near'))).toContain('On the wall');
    await typeIn(dialog.querySelector('input'), held.entities.bde.label);
    expect(dialog.querySelector('.near')?.textContent ?? '').not.toContain(held.entities.bde.label);
  });
});

describe('words typed and not filed', () => {
  it('are there again on the card they were left on, until they are filed or given up', async () => {
    await open('entity', 'bde');
    await press('Tie it to…');
    await press('Its leader', document.querySelector('[aria-label="Tie it to"]'));
    await typeIn(box('Who leads it?').querySelector('input'), 'Ile');
    wall.pick('entity', 'radko');
    await settle();
    expect(form()).toBe(null);
    wall.pick('entity', 'bde');
    await settle();
    expect(box('Who leads it?').querySelector('input').value).toBe('Ile');
    await choose('Who leads it?', 'Ilen');
    wall.pick('entity', 'radko');
    await settle();
    wall.pick('entity', 'bde');
    await settle();
    expect(text(form().querySelector('.who'))).toContain('Ilen Corin');
    await press('Cancel', form());
    wall.pick('entity', 'radko');
    await settle();
    wall.pick('entity', 'bde');
    await settle();
    expect(form()).toBe(null);
    expect(held.statements).toEqual([]);
  });

  it('a new name and a count too', async () => {
    held.entities.tank = thing('tank', 'equipment-type', 'T-90M');
    await open('entity', 'bde');
    await press('New name');
    await typeIn(document.querySelector('[aria-label="Its new name"]'), '41st Mechanized');
    wall.pick('entity', 'radko');
    await settle();
    wall.pick('entity', 'bde');
    await settle();
    expect(document.querySelector('[aria-label="Its new name"]').value).toBe('41st Mechanized');
    await press('Cancel', document.querySelector('.change'));
    await press('Count');
    await press('Which model?');
    await choose('Which model', 'T-90M');
    wall.pick('entity', 'radko');
    await settle();
    wall.pick('entity', 'bde');
    await settle();
    expect(text(document.querySelector('.kit .who'))).toContain('T-90M');
  });
});

describe('Enter in a form', () => {
  it('files what is in it, and says what is missing rather than nothing', async () => {
    await open('entity', 'bde');
    await press('New name');
    await typeIn(document.querySelector('[aria-label="Its new name"]'), '41st Mechanized');
    await key(document.querySelector('[aria-label="Its new name"]'), 'Enter');
    expect(held.statements).toMatchObject([{ states: 'named', about: 'bde', value: '41st Mechanized' }]);
    await press('No known base');
    await choose('Which place?', 'Osk');
    await key(form().querySelector('[aria-checked="true"]'), 'Enter');
    expect(form()).toBe(null);
    expect(held.statements.concat(held.links)).toContainEqual(expect.objectContaining(held.statements.length > 1 ? { states: 'based-at', at: 'osk' } : { type: 'based-at', to: 'osk' }));
  });
});

describe('the keyboard', () => {
  const at = () => document.activeElement?.getAttribute('aria-label') || document.activeElement?.textContent.trim();
  it('is in what opens, and back where it was once that closes', async () => {
    held.links = [];
    held.statements = [claim('led', 'led-by', 'bde', { joins: 'radko', when: whenOf('2026-01-10') })];
    await open('entity', 'bde');
    await press('Led by Radko Vescar');
    for (const [words, field] of [['Add a source', 'Add a source'], ['Unit under it', 'Add a unit'], ['Symbol', null]]) {
      button(words).focus();
      await press(words);
      const inside = document.querySelector('.float-menu');
      expect(inside.contains(document.activeElement), words).toBe(true);
      if (field) expect(document.activeElement.tagName).toBe('INPUT');
      await key(document.activeElement, 'Escape');
      expect(document.querySelector('.float-menu'), words).toBe(null);
      expect(at()).toBe(words);
    }
  });

  it('goes from the name to what is asked next, and to the first field of a form', async () => {
    await open('entity', 'bde');
    await press('No known base');
    await choose('Which place?', 'Osk');
    expect(form().contains(document.activeElement)).toBe(true);
    await press('Cancel', form());
    await press('New name');
    expect(at()).toBe('Its new name');
  });
});

describe('a year nobody said the day of', () => {
  it('is that year in the history and at the end of a unit', async () => {
    held.links = [];
    const year = (raw) => ({ raw, start: `${raw.slice(0, 4)}-01-01`, end: null });
    held.statements = [claim('a', 'led-by', 'bde', { joins: 'radko', when: year('2009') }), claim('b', 'led-by', 'bde', { joins: 'ilen', when: year('2012') }), claim('end', 'ended', 'bde', { when: year('2019') })];
    await open('entity', 'bde');
    expect(text(document.querySelector('.ended'))).toMatch(/Disbanded 2019/);
    const history = text(document.querySelector('[aria-label="History"]'));
    expect(history).toContain('2012');
    expect(text()).not.toMatch(/1 Jan|31 Dec/);
  });
});
