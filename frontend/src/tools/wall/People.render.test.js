// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RELATIONS, STATEMENTS } from '../../lib/wall/people.fixture.js';

/** The case, as the routes the wall uses answer for it. */
const held = { entities: {}, links: [], statements: [], walls: [], calls: [] };
const CLAIM = { label: '', count: null, condition: null, confidence: null, method: null, verbatim: null, cites: [], contradicts: [], status: 'confirmed', by: 'user' };
let count = 0;
const answer = async (method, path, body) => {
  held.calls.push([method, path, body]);
  if (path.includes('relation-types')) return RELATIONS;
  if (path.includes('statement-types')) return STATEMENTS;
  if (path.endsWith('entity-types')) return [{ type: 'person', label: 'person', mergeable: true, fields: [] }];
  if (path.includes('-types')) return [];
  if (path.includes('/merge-preview')) return { fields: { kept: {}, added: {}, conflicts: [] }, links: { moved: 0, twins: 0, loops: 0 }, images: {}, pins: {}, views: [], sheets: 0, notes: 0 };
  if (path.endsWith('/catalog/summary')) return { by_type: Object.values(held.entities).reduce((all, one) => ({ ...all, [one.type]: (all[one.type] ?? 0) + 1 }), {}) };
  if (path.includes('/catalog/entities')) return { items: Object.values(held.entities) };
  if (path.endsWith('/walls/scene')) {
    const shown = body.members.filter((id) => held.entities[id]);
    return { entities: Object.fromEntries(shown.map((id) => [id, held.entities[id]])), links: held.links.filter((link) => shown.includes(link.from) && shown.includes(link.to)), statements: held.statements.filter((claim) => shown.includes(claim.about)), sources: {}, outside: held.outside ?? {}, truncated: false };
  }
  if (path.endsWith('/walls') && method === 'post') return { name: 'North', title: 'North', revision: 2 };
  if (path.endsWith('/duplicate')) return (held.saved = { ...held.saved, name: 'North copy', title: 'North copy', revision: 1 });
  if (path.endsWith('/walls')) return held.walls;
  if (path.endsWith('/timeline/claims')) {
    const claim = { ...CLAIM, id: `cla${++count}`, states: body.states, about: body.about[0], joins: body.joins?.[0] ?? null, at: body.at?.[0] ?? null, value: body.value ?? null, when: { raw: body.when, start: body.when.replace('~', ''), end: null, approx: body.when.includes('~') } };
    held.statements.push(claim);
    return { entity: { id: claim.id, type: 'claim', label: '', attrs: {} } };
  }
  if (path.endsWith('/entities')) return (held.entities[`new${++count}`] = { id: `new${count}`, status: 'confirmed', ...body });
  if (path.endsWith('/links')) { const link = { id: `lnk${++count}`, type: body.type, from: body.from_id, to: body.to_id, nature: body.nature ?? null, confidence: null, status: 'confirmed' }; held.links.push(link); return link; }
  if (method === 'patch') { const link = held.links.find((one) => path.endsWith(one.id)); return Object.assign(link, body); }
  return held.saved ?? {};
};
vi.mock('../../lib/api.js', () => ({ api: Object.fromEntries(['get', 'post', 'patch', 'put', 'del'].map((method) => [method, (path, body) => answer(method, path, body)])), ApiError: Error }));

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { dayOf } = await import('../../lib/wall/day.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { loadRelationTypes } = await import('../../lib/relations.svelte.js');
const { loadEntityTypes } = await import('../../lib/entityTypes.svelte.js');
const { uiState } = await import('../../lib/state.svelte.js');
const { default: People } = await import('./People.svelte');
const { default: WallHome } = await import('./WallHome.svelte');
const { default: WallBar } = await import('./WallBar.svelte');
const { default: DayChip } = await import('./DayChip.svelte');
const { default: FindBox } = await import('./people/FindBox.svelte');

const person = (id, label, more = {}) => ({ id, type: 'person', label, attrs: {}, status: 'confirmed', ...more });
let app = null;
let wall;
let canvas;
const settle = async () => {
  for (let i = 0; i < 6; i += 1) {
    await new Promise((done) => setTimeout(done));
    await tick();
    flushSync();
  }
};
async function show(spec = emptySpec()) {
  await loadRelationTypes();
  held.saved = { name: 'North', title: 'North', revision: 1, spec };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  uiState.tool = 'wall';
  const room = document.createElement('div');
  room.dataset.wallRoom = '';
  document.body.append(room);
  app = mount(People, { target: room, props: { wall, oncanvas: (answers) => (canvas = answers) } });
  await settle();
}
const cardsOn = () => [...document.querySelectorAll('[data-card]')].map((card) => card.getAttribute('aria-label'));
const press = (key, more = {}, target = document.body) => target.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, composed: true, cancelable: true, ...more }));

beforeEach(() => {
  // the canvas has a size: everything within it is drawn
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1200);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(700);
  Object.assign(held, { entities: { p1: person('p1', 'Radko Vescar', { attrs: { role: 'Colonel' } }), p2: person('p2', 'Ilen Vescar') }, links: [], statements: [], walls: [], calls: [], outside: {} });
});
afterEach(async () => {
  if (app) await unmount(app);
  app = null;
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});
const two = () => {
  const spec = emptySpec();
  spec.people.cards = { p1: { x: 0, y: 0 }, p2: { x: 300, y: 0, auto: true } };
  return spec;
};

describe('the People wall', () => {
  it('asks an empty wall who it is about, and offers what the case holds', async () => {
    await show();
    expect(document.body.textContent).toContain('Who is this wall about?');
    expect(document.body.textContent).toContain('Lay out the 2 people and units of the case');
    expect(document.querySelector('input[role="combobox"]')).toBeTruthy();
  });

  it('counts the case again once an undo is done with it', async () => {
    await show();
    // the wall is bare before the case is: what was brought in leaves it last
    held.entities.p3 = person('p3', 'Hedda Corvane');
    wall.state.redos = [...wall.state.redos];
    await settle();
    expect(document.body.textContent).toContain('Lay out the 3 people and units of the case');
  });

  it('names each card for a screen reader, and one of them for Tab', async () => {
    await show(two());
    expect(cardsOn()).toEqual(['Radko Vescar, person, Colonel', 'Ilen Vescar, person']);
    expect(document.querySelectorAll('[data-card][tabindex="0"]')).toHaveLength(1);
  });

  it('draws the ties between them with their words, and says what is off the wall', async () => {
    held.links = [{ id: 'l1', type: 'associated-with', from: 'p1', to: 'p2', nature: 'brother of', confidence: 3, status: 'confirmed' }];
    held.outside = { p2: 4 };
    await show(two());
    expect(document.querySelector('.tag .words').getAttribute('aria-label')).toBe('Radko Vescar brother of Ilen Vescar');
    expect(document.querySelectorAll('.tie .line')).toHaveLength(1);
    expect(document.querySelector('.beyond').textContent).toBe('+4');
    expect(canvas.legend).toEqual([{ value: 3, label: 'Certain', count: 1 }]);
    wall.look((spec) => { spec.show.sure = [3]; });
    await settle();
    expect(document.querySelectorAll('.tie .line')).toHaveLength(0);
  });

  it('offers a proposal to keep or drop', async () => {
    held.links = [{ id: 'l1', type: 'associated-with', from: 'p1', to: 'p2', nature: null, confidence: null, status: 'suggested' }];
    await show(two());
    document.querySelector('.tag .keep').click();
    await settle();
    expect(held.calls.find(([method, path]) => method === 'patch' && path.endsWith('/links/l1'))[2]).toEqual({ status: 'confirmed' });
    expect(document.querySelector('.tag .keep')).toBe(null);
  });

  it('ties two cards from the keyboard, in words', async () => {
    await show(two());
    const [first, second] = document.querySelectorAll('[data-card]');
    first.focus();
    press('t', {}, first);
    await settle();
    second.focus();
    press('Enter', {}, second);
    await settle();
    const menu = document.querySelector('[role="dialog"][aria-label="How they are tied"]');
    const option = [...menu.querySelectorAll('[role="option"]')].find((one) => one.textContent.includes('is a parent of'));
    option.click();
    await settle();
    expect(held.links).toMatchObject([{ type: 'parent-of', from: 'p1', to: 'p2' }]);
    expect(document.querySelector('.tag .said').textContent).toBe('parent of');
  });

  it('says so when the case has no tie between two such things, and asks no day it could not keep', async () => {
    held.entities.p1 = { ...person('p1', 'HV 2207'), type: 'vehicle' };
    held.entities.p2 = { ...person('p2', '@halst_41'), type: 'account' };
    await show(two());
    const [first, second] = document.querySelectorAll('[data-card]');
    first.focus();
    press('t', {}, first);
    await settle();
    second.focus();
    press('Enter', {}, second);
    await settle();
    const menu = document.querySelector('[role="dialog"][aria-label="How they are tied"]');
    expect(menu.querySelector('input').placeholder).toBe('Write how they are tied');
    expect(menu.textContent).toContain('what you write stays a line of this wall');
    expect(menu.querySelectorAll('[role="option"]')).toHaveLength(0);
    expect(menu.querySelector('.since')).toBe(null);
  });

  it('makes two cards one, keeping the one with a name', async () => {
    await loadEntityTypes();
    held.entities.p1 = person('p1', 'Unidentified officer');
    await show(two());
    const [first, second] = document.querySelectorAll('[data-card]');
    first.focus();
    press('t', {}, first);
    await settle();
    second.focus();
    press('Enter', {}, second);
    await settle();
    [...document.querySelectorAll('[role="option"]')].find((one) => one.textContent.includes('is the same person')).click();
    await settle();
    expect(document.querySelector('.survivors .chosen strong').textContent).toBe('Ilen Vescar');
  });

  it('takes a picked card off the wall and never out of the case', async () => {
    await show(two());
    wall.pick('entity', 'p2');
    await settle();
    press('Delete');
    await settle();
    expect(cardsOn()).toEqual(['Radko Vescar, person, Colonel']);
    expect(held.calls.some(([method]) => method === 'del')).toBe(false);
    await wall.undo();
    await settle();
    expect(cardsOn()).toHaveLength(2);
  });

  it('lays out what the app placed and leaves what a hand did', async () => {
    held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', confidence: null, status: 'confirmed' }];
    await show(two());
    await canvas.tools.find((tool) => tool.id === 'tidy').run();
    await settle();
    expect(wall.state.spec.people.cards.p1).toEqual({ x: 0, y: 0 });
    expect(wall.state.spec.people.cards.p2.auto).toBe(true);
  });

  it('answers a picture with every card and tie, on screen or not', async () => {
    held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', confidence: 2, status: 'confirmed' }];
    const spec = two();
    spec.people.cards.p2 = { x: 90000, y: 0 };
    await show(spec);
    const drawn = canvas.drawing();
    expect(drawn.cards.map((card) => [card.id, card.kind, card.name])).toEqual([['p1', 'person', 'Radko Vescar'], ['p2', 'person', 'Ilen Vescar']]);
    expect(drawn.edges).toMatchObject([{ id: 'l1', kind: 'tie', from: 'p1', to: 'p2', label: 'parent of', confidence: 2, waiting: false }]);
    expect(drawn.box.w).toBeGreaterThan(90000);
  });
});

const words = () => document.querySelector('[role="dialog"][aria-label="How they are tied"]');
const choose = (text) => [...words().querySelectorAll('[role="option"]')].find((one) => one.textContent.includes(text)).click();
async function tieFromKeys() {
  const [first, second] = document.querySelectorAll('[data-card]');
  first.focus();
  press('t', {}, first);
  await settle();
  second.focus();
  press('Enter', {}, second);
  await settle();
}

describe('what a tie says of its time', () => {
  it('asks a sighting for its day, and files nothing without one', async () => {
    held.entities.p2 = { id: 'p2', type: 'place', label: 'Sarne barracks', attrs: {}, status: 'confirmed' };
    await show(two());
    await tieFromKeys();
    choose('seen there');
    await settle();
    expect(words().textContent).toContain('On which day?');
    expect([...words().querySelectorAll('button')].find((one) => one.textContent === 'File it').disabled).toBe(true);
    expect(held.statements).toHaveLength(0);
    expect(held.links).toHaveLength(0);
  });

  it('draws what ended faint with its years, until Past ties is put out', async () => {
    held.statements = [{ ...CLAIM, id: 'c1', states: 'partner-of', about: 'p1', joins: 'p2', at: null, value: 'married to', when: { raw: '2009/2018', start: '2009-01-01', end: '2018-12-31', approx: false } }];
    await show(two());
    expect(document.querySelector('.tie.past')).toBeTruthy();
    expect(document.querySelector('.tag .said').textContent).toBe('married to, 2009 to 2018');
    wall.look((spec) => { spec.show.past = false; });
    await settle();
    expect(document.querySelector('.tie')).toBe(null);
  });

  it('keeps the words off the lines when shown simply', async () => {
    held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', confidence: 2, status: 'confirmed' }];
    await show(two());
    wall.look((spec) => { spec.show.level = 'less'; });
    await settle();
    expect(document.querySelectorAll('.tie .line')).toHaveLength(1);
    expect(document.querySelector('.tag')).toBe(null);
  });
});

describe('the way from one card to another', () => {
  it('is lit and told, with the weakest tie named, and Escape puts it out', async () => {
    held.entities.p3 = person('p3', 'Hedda Corvane');
    held.links = [
      { id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', nature: null, confidence: 3, status: 'confirmed' },
      { id: 'l2', type: 'associated-with', from: 'p2', to: 'p3', nature: 'works with', confidence: 1, status: 'confirmed' },
    ];
    const spec = two();
    spec.people.cards.p3 = { x: 600, y: 0 };
    await show(spec);
    canvas.way('p1');
    await settle();
    expect(document.querySelector('.hint').textContent).toBe('Press the card to reach from Radko Vescar. Esc gives up.');
    // the panel may cover the card to press: it steps aside until there is one
    expect(canvas.asking).toBe(true);
    expect(document.activeElement.dataset.card).toBe('p1');
    const last = document.querySelector('[data-card="p3"]');
    last.focus();
    press('Enter', {}, last);
    await settle();
    expect(canvas.asking).toBe(false);
    const strip = document.querySelector('[role="region"]');
    expect([...strip.querySelectorAll('.who')].map((one) => one.textContent)).toEqual(['Radko Vescar', 'Ilen Vescar', 'Hedda Corvane']);
    expect(strip.querySelector('p').textContent).toMatch(/^2 ties\. The weakest: “works with”, /);
    expect(document.querySelectorAll('.tie.lit')).toHaveLength(2);
    press('Escape');
    await settle();
    expect(document.querySelector('[role="region"]')).toBe(null);
  });
});

describe('a theory', () => {
  it('says where it stands, and that nothing speaks against it yet', async () => {
    const spec = two();
    spec.people.free = [{ id: 't1', kind: 'theory', text: 'They share a workshop', x: 0, y: 300 }];
    spec.people.lines = [{ id: 'n1', from: 'p1', to: 't1', text: '', side: 1 }];
    await show(spec);
    const theory = () => document.querySelector('[data-card="t1"]');
    expect(theory().textContent).toContain('Nothing against yet. Worth looking for.');
    theory().querySelector('.kind').click();
    await settle();
    [...document.querySelectorAll('[role="menuitem"]')].find((one) => one.textContent.includes('The likeliest so far')).click();
    await settle();
    expect(wall.state.spec.people.free[0].state).toBe('leading');
    expect(theory().textContent).toContain('Theory, the likeliest so far');
  });
});

describe('the bar over a wall', () => {
  let bar;
  beforeEach(async () => {
    await show(two());
    bar = mount(WallBar, { target: document.body, props: { wall, canvas } });
    await settle();
  });
  afterEach(() => unmount(bar));

  it('says what a copy shares with the wall it came from', async () => {
    document.querySelector('[aria-label="Other walls, and a copy of this one"]').click();
    await settle();
    const copy = [...document.querySelectorAll('[role="menuitem"]')].find((one) => one.textContent.includes('Make a copy'));
    expect(copy.textContent).toContain('Same cards, its own layout');
    copy.click();
    await settle();
    expect(wall.state.title).toBe('North copy');
    expect(uiState.toasts.map((one) => one.message)).toContain('What you change about people and units changes on every wall.');
  });

  it('offers three levels and the past ties, and lights the eye when something is left out', async () => {
    const eye = document.querySelector('[aria-label="What is shown"]');
    expect(eye.classList.contains('on')).toBe(false);
    eye.click();
    await settle();
    expect([...document.querySelectorAll('[role="radio"]')].map((one) => [one.textContent, one.getAttribute('aria-checked')])).toEqual([['Simple', 'false'], ['Usual', 'true'], ['Everything', 'false']]);
    [...document.querySelectorAll('[role="menuitemcheckbox"]')].find((one) => one.textContent.includes('Past ties')).click();
    await settle();
    expect(wall.state.spec.show.past).toBe(false);
    expect(eye.classList.contains('on')).toBe(true);
  });
});

describe('the day a wall is read at', () => {
  it('is said over it, and one press comes back to today', async () => {
    await show(two());
    const chip = mount(DayChip, { target: document.body, props: { wall } });
    await settle();
    expect(document.querySelector('.then')).toBe(null);
    wall.setDay(dayOf('2016-09-03'));
    await settle();
    expect(document.querySelector('.then').textContent).toContain('On 3 Sep 2016');
    document.querySelector('.then button').click();
    await settle();
    expect(document.querySelector('.then')).toBe(null);
    expect(wall.state.spec.day).toBe(null);
    await unmount(chip);
  });
});

describe('find or add', () => {
  it('adds nobody on a stray Enter, and the one typed on the next', async () => {
    held.entities = {};
    const picked = [];
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization'], onpick: async (row) => picked.push(row) } });
    await settle();
    const field = document.querySelector('input');
    field.focus();
    await settle();
    expect(document.querySelector('.offers').textContent).toContain('Somebody unknown');
    press('Enter', {}, field);
    await settle();
    expect(picked).toEqual([]);
    field.value = 'Ilse Corvane';
    field.dispatchEvent(new Event('input', { bubbles: true }));
    await new Promise((done) => setTimeout(done, 200));
    await settle();
    press('Enter', {}, field);
    await settle();
    expect(picked).toMatchObject([{ kind: 'new', type: 'person', label: 'Ilse Corvane' }]);
    // the field waits for the next name
    expect(field.value).toBe('');
    expect(document.activeElement).toBe(field);
  });
});

describe('the walls of a case', () => {
  async function home() {
    wall = createWall();
    await wall.enter('c1');
    app = mount(WallHome, { target: document.body, props: { wall } });
    await settle();
  }

  it('offers three ways to start, and the case itself when it holds somebody', async () => {
    await home();
    expect([...document.querySelectorAll('.start strong')].map((one) => one.textContent)).toEqual(['From this case', 'People and links', 'Order of battle', 'Family tree']);
    expect(document.querySelector('.whole small').textContent).toBe('2 people, laid out by their ties.');
  });

  it('lists the walls with what is on them', async () => {
    held.entities = {};
    held.walls = [{ name: 'North', title: 'North', view: 'people', cards: 12, units: 0, family: 0, updated_at: '2026-12-20T10:00:00Z', thumb: null }, { name: 'Army', title: 'Army', view: 'orbat', cards: 0, units: 1, family: 0, updated_at: null, thumb: null }];
    await home();
    expect(document.querySelectorAll('.start')).toHaveLength(3);
    expect([...document.querySelectorAll('.meta')].map((one) => one.textContent.trim())).toEqual([expect.stringMatching(/^People · 12 cards · /), expect.stringMatching(/^Order of battle · 1 unit/)]);
  });
});
