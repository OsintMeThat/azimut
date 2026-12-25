// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { RELATIONS, STATEMENTS } from '../../lib/wall/people.fixture.js';

/** The case, as the routes the wall uses answer for it. */
const held = { entities: {}, links: [], statements: [], walls: [], calls: [] };
const CLAIM = { label: '', count: null, condition: null, confidence: null, method: null, verbatim: null, cites: [], contradicts: [], status: 'confirmed', by: 'user' };
let count = 0;
/** Holds back the answers `test` picks until `open()`. */
function shut(test) {
  let open;
  held.gate = { test, wait: new Promise((done) => (open = done)) };
  return () => { held.gate = null; open(); };
}
const answer = async (method, path, body) => {
  held.calls.push([method, path, body]);
  if (held.gate?.test(method, path)) await held.gate.wait;
  if (held.down?.test(path)) throw new Error('No answer.');
  if (path.startsWith('/api/geo/zone')) return { name: 'Europe/Kyiv' };
  if (path.includes('relation-types')) return RELATIONS;
  if (path.includes('statement-types')) return STATEMENTS;
  if (path.endsWith('entity-types')) return ['person', 'organization', 'vehicle', 'account', 'phone', 'place'].map((type) => ({ type, label: type, mergeable: true, retypable: type !== 'place', image_gallery: type === 'person', fields: [] }));
  if (path.includes('-types')) return [];
  if (path.includes('/images')) return { images: [] };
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
  if (path.includes('/entities/') && method === 'patch') return Object.assign(held.entities[path.split('/').at(-1)], body);
  if (path.includes('/links/') && method === 'del') { held.links = held.links.filter((one) => !path.endsWith(one.id)); return {}; }
  if (path.includes('/entities/') && method === 'del' && held.statements.some((one) => path.endsWith(one.id))) { held.statements = held.statements.filter((one) => !path.endsWith(one.id)); return { trash: 'g1' }; }
  if (path.includes('/entities/') && method === 'del') { delete held.entities[path.split('/').at(-1)]; return { trash: 'g1', deleted: ['x'] }; }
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
  Object.assign(held, { entities: { p1: person('p1', 'Radko Vescar', { attrs: { role: 'Colonel' } }), p2: person('p2', 'Ilen Vescar') }, links: [], statements: [], walls: [], calls: [], outside: {}, gate: null, down: null });
});
afterEach(async () => {
  if (app) await unmount(app);
  app = null;
  // at rest, so that its last save is not counted in the next test
  held.gate = held.down = null;
  await wall?.leave({ anyway: true });
  wall = null;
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
    expect(document.querySelector('.begin input')).toBe(null);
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

const rowsIn = (box) => [...box.querySelectorAll('[role="option"]')];
const box = (label) => document.querySelector(`[role="dialog"][aria-label="${label}"]`);
const type = async (field, text) => {
  field.value = text;
  field.dispatchEvent(new Event('input', { bubbles: true }));
  await new Promise((done) => setTimeout(done, 200));
  await settle();
};
const nameField = () => document.querySelector('[role="dialog"] input[aria-label="Name"]');
/** Whom the open box ties its card to. */
const tiedTo = () => document.querySelector('[role="dialog"] .target b')?.textContent ?? null;
const button = (name) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim().startsWith(name));
const at = (target, kind, x, y, more = {}) => target.dispatchEvent(new MouseEvent(kind, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, ...more }));
/** Pull the dot of a card to a point of the window. */
async function pullTo(name, x, y) {
  const dot = document.querySelector(`[data-card][aria-label^="${name}"] .dot`);
  at(dot, 'pointerdown', 10, 10);
  at(window, 'pointermove', x - 5, y - 5);
  at(window, 'pointermove', x, y);
  at(window, 'pointerup', x, y);
  await settle();
}

describe('a box the wall opens', () => {
  it('takes the keyboard from whatever has it, and gives it back', async () => {
    await show(two());
    const elsewhere = document.body.appendChild(document.createElement('input'));
    elsewhere.focus();
    await pullTo('Radko Vescar', 900, 600);
    const field = nameField();
    expect(document.activeElement).toBe(field);
    press('Escape', {}, field);
    await settle();
    expect(nameField()).toBe(null);
    // to the card the pull came from: the hand is there now
    expect(document.activeElement.getAttribute('aria-label')).toMatch(/^Radko Vescar/);
  });

  it('files nothing on Enter until something is typed or an arrow pressed', async () => {
    await show(two());
    await tieFromKeys();
    const field = box('How they are tied').querySelector('input');
    expect(document.activeElement).toBe(field);
    expect(rowsIn(words()).some((row) => row.getAttribute('aria-selected') === 'true')).toBe(false);
    press('Enter', {}, field);
    await settle();
    expect(held.links).toHaveLength(0);
    expect(words()).toBeTruthy();
    press('ArrowDown', {}, field);
    await settle();
    press('Enter', {}, field);
    await settle();
    expect(held.links).toMatchObject([{ type: 'parent-of', from: 'p1', to: 'p2' }]);
  });

  it('keeps what is typed through a press elsewhere, and Enter in the day files it', async () => {
    await show(two());
    await tieFromKeys();
    await type(words().querySelector('input'), 'owes money to');
    at(document.body, 'pointerdown', 5, 5);
    await settle();
    expect(words().querySelector('input').value).toBe('owes money to');
    const day = words().querySelector('[aria-label="Since when"]');
    day.focus();
    await type(day, '12/03/2026');
    press('Enter', {}, day);
    await settle();
    expect(held.statements).toMatchObject([{ states: 'associated-with', about: 'p1', joins: 'p2', value: 'owes money to', when: { raw: '2026-03-12' } }]);
    expect(words()).toBe(null);
  });

  it('keeps the words a kind of tie was meant by', async () => {
    held.entities.p2 = { id: 'p2', type: 'organization', label: 'Halven Freight', attrs: {}, status: 'confirmed' };
    await show(two());
    await tieFromKeys();
    const field = words().querySelector('input');
    await type(field, 'works for');
    expect(rowsIn(words())[0].textContent).toContain('is a member of');
    expect(rowsIn(words())[0].textContent).toContain('“works for”');
    press('Enter', {}, field);
    await settle();
    expect(held.links).toMatchObject([{ type: 'member-of', from: 'p1', to: 'p2', nature: 'works for' }]);
    expect(document.querySelector('.tag .said').textContent).toBe('works for');
  });
});

describe('creating on the wall', () => {
  const make = (id) => canvas.makes.find((one) => one.id === id).run();
  const cardOf = (name) => document.querySelector(`[data-card][aria-label^="${name}"]`);
  const chip = (words) => [...document.querySelectorAll('.way')].find((one) => one.textContent === words);
  /** Type a name in the box and press Enter. */
  async function enter(name) {
    await type(nameField(), name);
    press('Enter', {}, nameField());
    await settle();
  }

  it('starts an empty wall with the box, and leaves the card picked for the next one', async () => {
    held.entities = {};
    await show();
    expect(canvas.makes.map((one) => one.label)).toEqual(['Person', 'Unit', 'Organization', 'Place', 'Account', 'Phone', 'Vehicle', 'Photo', 'Note']);
    button('Create a person').click();
    await settle();
    expect(document.activeElement).toBe(nameField());
    await type(nameField(), 'Tamsin Rook');
    // the card to come is drawn with its name where it will stand
    expect(document.querySelector('.coming').textContent).toContain('Tamsin Rook');
    press('Enter', {}, nameField());
    await settle();
    expect([nameField(), cardsOn(), canvas.whom]).toEqual([null, ['Tamsin Rook, person'], 'Tied to Tamsin Rook']);
    expect(document.activeElement.dataset.card).toBe(wall.state.sel.id);
    expect(held.links).toEqual([]);
  });

  it('ties a new one to the card picked in the words chosen, as one step of Undo', async () => {
    await show(two());
    wall.pick('entity', 'p1');
    await settle();
    expect(canvas.whom).toBe('Tied to Radko Vescar');
    make('person');
    await settle();
    expect(tiedTo()).toBe('Radko Vescar');
    expect(chip('is tied to').getAttribute('aria-pressed')).toBe('true');
    chip('is a child of').click();
    await enter('Hedda Vescar');
    const [link] = held.links;
    expect(link).toMatchObject({ type: 'parent-of', from: 'p1', to: Object.values(held.entities).find((one) => one.label === 'Hedda Vescar').id });
    await wall.undo();
    await settle();
    expect([cardsOn().length, held.links]).toEqual([2, []]);
  });

  it('keeps words of your own on the tie, read for a kind the case has', async () => {
    await show(two());
    wall.pick('entity', 'p1');
    make('organization');
    await settle();
    const own = document.querySelector('input[aria-label="How they are tied, in your words"]');
    await type(own, 'employs');
    // said of the new one, it is that he is a member of it
    expect(chip('has member').getAttribute('aria-pressed')).toBe('true');
    await type(own, 'pays the rent of');
    await enter('Halven Freight');
    expect(held.links).toMatchObject([{ type: 'associated-with', nature: 'pays the rent of', to: 'p1' }]);
  });

  it('is tied to the card pressed meanwhile, or to nobody once that is taken off', async () => {
    await show(two());
    wall.pick('entity', 'p1');
    make('person');
    await settle();
    await type(nameField(), 'Oren Falk');
    const other = cardOf('Ilen Vescar');
    at(other, 'pointerdown', 10, 10);
    at(window, 'pointerup', 10, 10);
    await settle();
    // the keyboard is back in the field, and so is the name
    expect([tiedTo(), nameField().value, document.activeElement === nameField()]).toEqual(['Ilen Vescar', 'Oren Falk', true]);
    expect(wall.state.sel.id).toBe('p1');
    document.querySelector('.target button').click();
    await settle();
    expect(document.querySelector('.ways')).toBe(null);
    press('Enter', {}, nameField());
    await settle();
    expect([cardsOn().length, held.links]).toEqual([3, []]);
  });

  it('turns into anything else the wall holds, with the name kept', async () => {
    await show(two());
    make('person');
    await settle();
    await type(nameField(), 'Sarne depot');
    button('It is something else').click();
    await settle();
    const kinds = [...document.querySelectorAll('.more .pick')];
    expect(kinds).toHaveLength(13);
    kinds.find((one) => /structure/i.test(one.textContent)).click();
    await settle();
    press('Enter', {}, nameField());
    await settle();
    expect(Object.values(held.entities).at(-1)).toMatchObject({ type: 'structure', label: 'Sarne depot' });
    // the bar turns it too
    make('phone');
    await settle();
    make('account');
    await settle();
    expect(box('New account')).toBeTruthy();
  });

  it('asks a sighting for its day before anything is filed', async () => {
    await show(two());
    wall.pick('entity', 'p1');
    make('place');
    await settle();
    chip('seen there').click();
    await enter('Sarne ferry');
    expect([box('New place').querySelector('[role="alert"]').textContent, nameField().value, cardsOn().length]).toEqual(['Give the day it was seen there first.', 'Sarne ferry', 2]);
    const day = document.querySelector('input[aria-label="Seen on which day"]');
    day.value = '14/03/2026';
    for (const kind of ['input', 'change']) day.dispatchEvent(new Event(kind, { bubbles: true }));
    await settle();
    press('Enter', {}, nameField());
    await settle();
    expect(held.statements).toMatchObject([{ states: 'seen-at', about: 'p1', when: { raw: '2026-03-14' } }]);
    // a sighting is worth its source: its card asks for it
    expect(wall.state.sel).toEqual({ kind: 'statement', id: held.statements[0].id });
  });

  it('asks how two are tied once both are there, when no words were chosen and none go without saying', async () => {
    await show(two());
    wall.pick('entity', 'p1');
    make('vehicle');
    await settle();
    expect([...document.querySelectorAll('.way')].map((one) => [one.textContent, one.getAttribute('aria-pressed')])).toEqual([['is used by', 'false'], ['is owned by', 'false']]);
    await enter('HV 2207');
    expect(held.links).toEqual([]);
    expect(words().textContent).toContain('HV 2207');
    choose('is used by');
    await settle();
    expect(held.links).toMatchObject([{ type: 'uses', from: 'p1' }]);
    expect(document.activeElement.getAttribute('aria-label')).toMatch(/^HV 2207/);
  });

  it('draws a line of this wall where the case has no tie for the two, and to a theory', async () => {
    held.entities.p1 = { ...person('p1', 'HV 2207'), type: 'vehicle' };
    const spec = two();
    spec.people.free = [{ id: 'th1', kind: 'theory', text: 'He sold it', x: 0, y: 400 }];
    await show(spec);
    wall.pick('entity', 'p1');
    make('account');
    await settle();
    expect(box('New account').textContent).toContain('it stays a line of this wall');
    await enter('@halst_41');
    wall.pick('free', 'th1');
    await settle();
    expect(canvas.whom).toBe('Tied to this theory');
    make('person');
    await settle();
    chip('speaks against').click();
    await enter('Oren Falk');
    expect(held.links).toEqual([]);
    expect(wall.state.spec.people.lines.map((line) => [line.to, line.side])).toEqual([['p1', 0], ['th1', -1]]);
  });

  it('takes the one the case has, and says no tie of theirs twice', async () => {
    held.entities.p3 = person('p3', 'Hedda Corvane');
    held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p3', confidence: null, status: 'confirmed' }];
    await show(two());
    wall.pick('entity', 'p1');
    make('person');
    await settle();
    await enter('hedda corvane');
    expect([cardsOn().length, held.links.length]).toEqual([3, 1]);
    expect(wall.undoLabel).toBe('Put hedda corvane on the wall');
  });

  it('gives a name the case refused back to the box, and files it at the next Enter', async () => {
    await show(two());
    make('person');
    await settle();
    held.down = /\/entities$/;
    await enter('Tamsin Rook');
    expect([nameField().value, box('New person').querySelector('[role="alert"]').textContent]).toEqual(['Tamsin Rook', 'No answer.']);
    held.down = null;
    press('Enter', {}, nameField());
    await settle();
    expect([nameField(), cardsOn().includes('Tamsin Rook, person')]).toEqual([null, true]);
  });

  it('makes somebody nobody named yet', async () => {
    held.entities.p3 = person('p3', 'Unknown person');
    await show(two());
    make('person');
    await settle();
    button('The name is not known yet').click();
    await settle();
    expect(cardsOn()).toContain('Unknown person 2, person');
  });

  it('opens at the ground pressed twice or with the other button, and by +, where = zooms', async () => {
    await show(two());
    const ground = document.querySelector('.people');
    const seen = camera();
    press('=');
    await settle();
    expect([nameField(), camera() === seen]).toEqual([null, false]);
    const first = document.querySelector('[data-card]');
    first.focus();
    press('+', {}, first);
    await settle();
    expect(tiedTo()).toBe('Radko Vescar');
    press('Escape', {}, nameField());
    await settle();
    at(ground, 'dblclick', 900, 600);
    await settle();
    await enter('Oren Falk');
    at(ground, 'contextmenu', 200, 600);
    await settle();
    [...document.querySelectorAll('[role="menuitem"]')].find((one) => one.textContent.includes('New place')).click();
    await settle();
    document.querySelector('.target button').click();
    await settle();
    await enter('Sarne ferry');
    // put there by hand, neither is the app's to lay out
    const auto = (label) => wall.state.spec.people.cards[Object.values(held.entities).find((one) => one.label === label).id].auto;
    expect([auto('Oren Falk'), auto('Sarne ferry')]).toEqual([undefined, undefined]);
  });
  const camera = () => document.querySelector('.world').style.transform;

  it('comes from the end of a tie let go on the ground', async () => {
    await show(two());
    await pullTo('Ilen Vescar', 900, 600);
    expect(tiedTo()).toBe('Ilen Vescar');
    await enter('Oren Falk');
    expect(held.links).toMatchObject([{ type: 'associated-with', to: 'p2' }]);
  });

  it('says where one dragged from the bar would go, and asks its name there', async () => {
    await show(two());
    const over = document.querySelector('[data-card]');
    const { x, y } = wall.state.spec.people.cards.p1;
    const [, dx, dy, k] = /translate\((.+)px, (.+)px\) scale\((.+)\)/.exec(camera()).map(Number);
    const point = [dx + (x + 20) * k, dy + (y + 20) * k];
    expect([canvas.aim('person', ...point), over.classList.contains('over')]).toEqual(['Tied to Radko Vescar', false]);
    await settle();
    expect(over.classList.contains('over')).toBe(true);
    expect([canvas.aim('photo', ...point), canvas.aim('note', ...point), canvas.aim('person', 5, 5), canvas.aim(null)]).toEqual(['On Radko Vescar', 'Here', 'Here', null]);
    canvas.put('person', ...point);
    await settle();
    expect(tiedTo()).toBe('Radko Vescar');
    canvas.put('note', 5, 5);
    await settle();
    expect(wall.state.spec.people.free).toHaveLength(1);
  });

  it('puts a photo from the computer on the card picked', async () => {
    await show(two());
    wall.pick('entity', 'p1');
    await settle();
    const input = document.querySelector('input[aria-label="A photo from the computer"]');
    vi.spyOn(input, 'click').mockImplementation(() => {});
    make('photo');
    Object.defineProperty(input, 'files', { value: [new File(['x'], 'radko.png', { type: 'image/png' })] });
    input.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(held.calls.filter(([method]) => method === 'post').map(([, path]) => path)).toContain('/api/cases/c1/entities/p1/images/upload');
  });

  it('reads a list pasted on the wall before filing it, and says why one cannot be', async () => {
    held.entities.p3 = person('p3', 'Hedda Corvane');
    await show(two());
    const paste = async (text) => { document.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData: { files: [], items: [], types: ['text/plain'], getData: (kind) => (kind === 'text/plain' ? text : '') } })); await settle(); };
    await paste(Array.from({ length: 212 }, (_, i) => `${i + 1}th Company`).join('\n'));
    expect(box('Paste a list').textContent).toContain('A list has 200 names at most, this one has 212.');
    expect(document.querySelector('.go').disabled).toBe(true);
    await paste('Hedda Corvane\nQuill Holdings\nHV 2207');
    expect([...document.querySelectorAll('.lines li')].map((one) => one.textContent.replace(/\s+/g, ' ').trim())).toEqual(['Hedda Corvane in the case', 'Quill Holdings', 'HV 2207']);
    expect(document.querySelector('.go').textContent).toBe('Add 2 cards');
    document.querySelector('.go').click();
    await settle();
    expect(cardsOn()).toHaveLength(5);
    expect(box('Paste a list')).toBe(null);
    // prose is a note, and one name opens the box of what it looks like
    await paste('He left on Monday.\nNobody saw him come back to the depot after that.');
    expect(wall.state.spec.people.free.map((note) => note.text)).toEqual(['He left on Monday.\nNobody saw him come back to the depot after that.']);
    await paste('41st Brigade');
    expect([box('New unit') && nameField().value]).toEqual(['41st Brigade']);
  });

  it('is opened by the field that finds, for a name nobody has', async () => {
    await show(two());
    wall.pick('entity', 'p2');
    const bar = mount(WallBar, { target: document.body, props: { wall, canvas } });
    await settle();
    const field = document.querySelector('.finder input');
    field.focus();
    await type(field, '@halst_41');
    expect(rowsIn(document.querySelector('.offers')).map((row) => row.textContent.trim())).toEqual(['Create “@halst_41”…']);
    press('Enter', {}, field);
    await settle();
    expect(box('New account')).toBeTruthy();
    expect([tiedTo(), nameField().value, cardsOn().length]).toEqual(['Ilen Vescar', '@halst_41', 2]);
    await unmount(bar);
  });
});

describe('what a wall opens on', () => {
  const many = () => {
    const spec = emptySpec();
    for (let i = 0; i < 40; i += 1) {
      held.entities[`q${i}`] = person(`q${i}`, `Somebody ${i}`);
      spec.people.cards[`q${i}`] = { x: (i % 10) * 420, y: Math.floor(i / 10) * 300 };
    }
    held.links = [1, 2, 3, 12, 14].map((i) => ({ id: `t${i}`, type: 'associated-with', from: 'q33', to: `q${i}`, nature: null, confidence: null, status: 'confirmed' }));
    return spec;
  };
  /** Where the wall is looked at from is kept once it has come to rest. */
  const rest = async () => { await new Promise((done) => setTimeout(done, 200)); await settle(); };
  it('is its most tied card, at a size its names are read at, and all of it is one press away', async () => {
    await show(many());
    await rest();
    expect(wall.state.spec.camera.people.k).toBeCloseTo(0.71, 5);
    const drawn = canvas.drawing().cards.find((card) => card.id === 'q33');
    const { x, y } = wall.state.spec.camera.people;
    expect(Math.abs(drawn.x + drawn.w / 2 - x) * 0.71).toBeLessThan(600);
    expect(Math.abs(drawn.y + drawn.h / 2 - y) * 0.71).toBeLessThan(350);
    // the keyboard may still be on the button that zoomed in
    const button = document.body.appendChild(document.createElement('button'));
    button.focus();
    press('0', {}, button);
    await new Promise((done) => setTimeout(done, 900));
    await settle();
    expect(wall.state.spec.camera.people.k).toBeLessThan(0.4);
  });
  /** One person thirty others are tied to, put on the wall by a program: nobody has a place. */
  const about = () => {
    const spec = emptySpec();
    for (let i = 0; i < 31; i += 1) {
      held.entities[`q${i}`] = person(`q${i}`, `Somebody ${i}`);
      spec.people.cards[`q${i}`] = { auto: true };
    }
    held.links = Array.from({ length: 30 }, (_, i) => ({ id: `t${i}`, type: 'associated-with', from: 'q0', to: `q${i + 1}`, nature: null, confidence: null, status: 'confirmed' }));
    return spec;
  };
  const wholeOn = () => {
    const { x, y, k } = wall.state.spec.camera.people;
    return canvas.drawing().cards.every((card) => Math.abs(card.x + card.w / 2 - x) * k < 600 && Math.abs(card.y + card.h / 2 - y) * k < 350);
  };
  it('is all of it when it is about one person, whom the others stand round', async () => {
    await show(about());
    await rest();
    expect(wholeOn()).toBe(true);
  });
  it('is all of it again once a program had it laid out afresh', async () => {
    await show(about());
    await rest();
    canvas.fit(['q3']);
    await new Promise((done) => setTimeout(done, 900));
    await settle();
    expect(wholeOn()).toBe(false);
    const spec = about();
    spec.people.groups = [{ id: 'scout_1', name: 'Family', of: ['q1', 'q2', 'q3'], tint: null }];
    await wall.finish();
    held.saved = { ...held.saved, revision: 9, spec };
    held.walls = [{ name: 'North', title: 'North', revision: 9 }];
    await wall.refresh();
    await wall.catchUp();
    await new Promise((done) => setTimeout(done, 900));
    await settle();
    expect(document.body.textContent).toContain('Family');
    expect(wholeOn()).toBe(true);
  });
  it('is where it was left, unless that shows almost nobody or is too far to read', async () => {
    const spec = many();
    spec.camera.people = { x: 500, y: 200, k: 1 };
    await show(spec);
    await rest();
    expect(wall.state.spec.camera.people).toMatchObject({ x: 500, y: 200, k: 1 });
    await unmount(app);
    document.body.innerHTML = '';
    spec.camera.people = { x: 90000, y: 200, k: 1 };
    await show(spec);
    await rest();
    expect(Math.abs(wall.state.spec.camera.people.x)).toBeLessThan(5000);
  });
  it('keeps no place while it is empty, and goes to the first cards that come from elsewhere', async () => {
    await show();
    await rest();
    expect(wall.state.spec.camera.people).toBeUndefined();
    await wall.edit('Brought in', (spec) => { spec.people.cards = { p1: { x: 7000, y: 5000 }, p2: { x: 7400, y: 5000 } }; });
    await settle();
    await rest();
    expect(wall.state.spec.camera.people.x).toBeGreaterThan(6500);
  });
});

describe('a menu of the wall', () => {
  const items = () => [...document.querySelectorAll('[role="menuitem"]')];
  const said = () => items().map((one) => one.textContent.trim());
  it('ends with what leaves the wall, then what leaves the case, for a card and for a tie', async () => {
    held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', confidence: null, status: 'confirmed' }];
    await loadEntityTypes();
    await show(two());
    at(document.querySelector('[data-card]'), 'contextmenu', 40, 40);
    await settle();
    expect(said().slice(-2)).toEqual([expect.stringMatching(/^Take off this wall/), 'Delete from the case']);
    press('Escape');
    await settle();
    at(document.querySelector('.tag .words'), 'contextmenu', 40, 40);
    await settle();
    expect(said().slice(-2)).toEqual([expect.stringMatching(/^Take off this wall/), 'Delete from the case']);
  });

  it('deletes a card from the case once asked again, which Undo brings back', async () => {
    await loadEntityTypes();
    await show(two());
    at(document.querySelector('[data-card][aria-label^="Ilen"]'), 'contextmenu', 40, 40);
    await settle();
    items().find((one) => one.textContent.includes('Delete from the case')).click();
    await settle();
    expect(held.entities.p2).toBeTruthy();
    [...document.querySelectorAll('.modal button, [role="dialog"] button, [role="alertdialog"] button')].find((one) => /^Delete/.test(one.textContent.trim())).click();
    await settle();
    expect(held.entities.p2).toBeUndefined();
    expect(wall.canUndo).toBe(true);
  });

  it('deletes a tie with the undated one it stands in for, as its card does', async () => {
    held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', confidence: null, status: 'confirmed' }];
    held.statements = [{ ...CLAIM, id: 's1', states: 'parent-of', about: 'p1', joins: 'p2', at: null, value: null, when: { raw: '2009', start: '2009-01-01', end: null, approx: true } }];
    await show(two());
    expect(document.querySelectorAll('.tie')).toHaveLength(1);
    at(document.querySelector('.tag .words'), 'contextmenu', 40, 40);
    await settle();
    items().find((one) => one.textContent.includes('Delete from the case')).click();
    await settle();
    expect([held.links, held.statements]).toEqual([[], []]);
    expect(document.querySelector('.tie')).toBe(null);
    expect(wall.state.undos).toHaveLength(1);
  });

  it('changes what a card is, through the case', async () => {
    await loadEntityTypes();
    await show(two());
    at(document.querySelector('[data-card][aria-label^="Ilen"]'), 'contextmenu', 40, 40);
    await settle();
    items().find((one) => one.textContent.includes('Change kind')).click();
    await settle();
    expect(said()).not.toContain('person');
    items().find((one) => one.textContent.trim() === 'account').click();
    await settle();
    expect(held.calls.find(([method, path]) => method === 'patch' && path.endsWith('/entities/p2'))[2]).toEqual({ type: 'account' });
    expect(cardsOn()[1]).toMatch(/^Ilen Vescar, account/);
  });
});

it('keeps the words of a note being written while its card is out of sight', async () => {
  const spec = two();
  spec.people.cards.p2 = { x: 90000, y: 90000 };
  spec.people.free = [{ id: 'n1', kind: 'note', text: '', x: 0, y: 300 }];
  spec.camera.people = { x: 0, y: 0, k: 1 };
  await show(spec);
  const drawn = () => [...document.querySelectorAll('[data-card]')].map((card) => card.dataset.card);
  expect(drawn()).toEqual(['p1', 'n1']);
  document.querySelector('[data-card="n1"]').focus();
  press('Enter', {}, document.querySelector('[data-card="n1"]'));
  await settle();
  const area = document.querySelector('textarea');
  area.value = 'Who paid for the boat?';
  area.dispatchEvent(new Event('input', { bubbles: true }));
  canvas.fit(['p2']);
  await vi.waitFor(async () => { await settle(); expect(drawn()).toEqual(['p2', 'n1']); });
  expect(document.querySelector('textarea').value).toBe('Who paid for the boat?');
  document.querySelector('textarea').dispatchEvent(new FocusEvent('blur'));
  await settle();
  expect(wall.state.spec.people.free[0].text).toBe('Who paid for the boat?');
  // and is out of the way like any other once it is written
  expect(drawn()).toEqual(['p2']);
});

describe('a wall left while something is waited for', () => {
  const written = () => held.calls.filter(([method, path]) => method === 'post' && !/walls|merge|impact|parse/.test(path)).map(([, path]) => path);

  it('files nobody of a pasted list in the case opened since', async () => {
    await show(two());
    const open = shut((method, path) => method === 'get' && path.includes('/catalog/entities'));
    const adding = canvas.place({ kind: 'many', lines: [{ type: 'person', label: 'Oren Falk' }, { type: 'person', label: 'Hedda Corvane' }] }).then(() => 'added', (error) => error.message);
    await settle();
    const left = wall.enter('c2');
    await settle();
    open();
    expect(await adding).toBe('“Added 2 cards” was stopped as you left the wall. Nothing was filed in the case.');
    await left;
    expect([written(), wall.state.caseId, wall.state.spec.people.cards]).toEqual([[], 'c2', {}]);
  });

  it('files no sighting there either, whose clock was being read', async () => {
    held.entities.p2 = { id: 'p2', type: 'place', label: 'Sarne barracks', attrs: { lat: 48.3, lon: 37 }, point: { lat: 48.3, lon: 37 }, status: 'confirmed' };
    await show(two());
    await tieFromKeys();
    choose('seen there');
    await settle();
    const day = words().querySelector('input[id$="-day"]');
    day.value = '14/03/2026 14:05';
    day.dispatchEvent(new Event('input', { bubbles: true }));
    day.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    const open = shut((method, path) => path.startsWith('/api/geo/zone'));
    [...words().querySelectorAll('button')].find((one) => one.textContent === 'File it').click();
    await settle();
    expect(held.calls.some(([, path]) => path.startsWith('/api/geo/zone'))).toBe(true);
    await wall.enter('c2');
    open();
    await settle();
    expect(written()).toEqual([]);
    expect(uiState.toasts.at(-1).message).toBe('That tie was not filed: its wall was left first.');
  });

  it('lays nothing out on the wall opened since', async () => {
    await show();
    const open = shut((method, path) => path.includes('/catalog/entities'));
    [...document.querySelectorAll('button')].find((one) => one.textContent.includes('Lay out the 2 people')).click();
    await settle();
    await wall.open('North');
    open();
    await settle();
    expect([wall.state.name, wall.state.spec.people.cards]).toEqual(['North', {}]);
  });
});

it('says why laying out moved nothing, and lays them all out if asked', async () => {
  held.links = [{ id: 'l1', type: 'parent-of', from: 'p1', to: 'p2', confidence: null, status: 'confirmed' }];
  const spec = two();
  delete spec.people.cards.p2.auto;
  await show(spec);
  await canvas.tools.find((tool) => tool.id === 'tidy').run();
  await settle();
  expect(document.body.textContent).toContain('You placed every card here yourself, so none was moved.');
  expect(wall.state.spec.people.cards).toEqual({ p1: { x: 0, y: 0 }, p2: { x: 300, y: 0 } });
  [...document.querySelectorAll('button')].find((one) => one.textContent.includes('Lay them all out')).click();
  await settle();
  expect(wall.state.spec.people.cards.p2).not.toEqual({ x: 300, y: 0 });
  expect(document.body.textContent).not.toContain('You placed every card');
  await wall.undo();
  expect(wall.state.spec.people.cards.p2).toEqual({ x: 300, y: 0 });
});

it('makes each line of a list what its words look like, and takes what the case holds already', async () => {
  await show(two());
  const { offers } = await import('../../lib/wall/peopleFind.js');
  held.entities.p3 = person('p3', 'Hedda Corvane');
  const [row] = offers({ query: 'Hedda Corvane\nQuill Holdings\nHV 2207\n+00 555 0142', here: [], found: [], takes: canvas.takes });
  await canvas.place(row);
  await settle();
  const made = Object.values(held.entities).filter((entity) => !['p1', 'p2'].includes(entity.id));
  expect(made.map((entity) => [entity.type, entity.label])).toEqual([['person', 'Hedda Corvane'], ['organization', 'Quill Holdings'], ['vehicle', 'HV 2207'], ['phone', '+00 555 0142']]);
  expect(Object.keys(wall.state.spec.people.cards)).toHaveLength(6);
  await wall.undo();
  expect(Object.keys(wall.state.spec.people.cards)).toHaveLength(2);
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

  it('hands a list with its indents to a reading that reads them', async () => {
    const lists = [];
    await unmount(bar);
    bar = mount(WallBar, { target: document.body, props: { wall, canvas: { ...canvas, takes: ['organization'], drawing: () => ({ cards: [] }), list: async (lines) => lists.push(lines), tools: [{ id: 'fold', icon: 'chevronUp', title: 'Fold all', words: 'Fold all', run: () => {} }] } } });
    await settle();
    const field = document.querySelector('.finder input');
    field.focus();
    const pasted = new Event('paste', { bubbles: true, cancelable: true });
    pasted.clipboardData = { getData: (kind) => (kind === 'text/plain' ? '4th Army\n  41st Brigade\n    3rd Battalion\n  12th Brigade' : ''), types: ['text/plain'] };
    field.dispatchEvent(pasted);
    await new Promise((done) => setTimeout(done, 200));
    await settle();
    // four names, not one word made of them
    expect([field.value, field.readOnly]).toEqual(['4th Army and 3 more', true]);
    press('Enter', {}, field);
    await settle();
    expect([field.value, field.readOnly]).toEqual(['', false]);
    expect(lists).toHaveLength(1);
    expect(lists[0].map((line) => [line.label, line.under])).toEqual([['4th Army', null], ['41st Brigade', 0], ['3rd Battalion', 1], ['12th Brigade', 0]]);
    // what an arrow alone does not say, the eye menu does
    document.querySelector('[aria-label="What is shown"]')?.click();
    await settle();
    expect([...document.querySelectorAll('.fm-item')].map((one) => one.textContent.trim())).toContain('Fold all');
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

describe('the field that finds', () => {
  it('lists who is in the case before what was filed about them, while nothing is typed', async () => {
    held.entities = { b1: { id: 'b1', type: 'bookmark', label: 'Town register' }, v1: { id: 'v1', type: 'vehicle', label: 'HV 2207' }, p1: person('p1', 'Radko Vescar') };
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization', 'vehicle', 'bookmark'], onpick: async () => {} } });
    document.querySelector('input').dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }));
    await new Promise((done) => setTimeout(done, 200));
    await settle();
    expect(rowsIn(document).map((row) => row.querySelector('.name').textContent).slice(0, 3)).toEqual(['Radko Vescar', 'HV 2207', 'Town register']);
  });

  it('says which of a pasted list the case holds, and lets the list go for another name', async () => {
    held.entities = { p1: person('p1', 'Radko Vescar') };
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization', 'vehicle'], onpick: async () => {} } });
    const field = document.querySelector('input');
    field.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData: { getData: (kind) => (kind === 'text/plain' ? 'Radko Vescar\nIlen Vescar\nHV 2207' : '') } }));
    await new Promise((done) => setTimeout(done, 200));
    await settle();
    expect([...document.querySelectorAll('.lines li')].map((one) => one.textContent.replace(/\s+/g, ' ').trim())).toEqual(['Radko Vescar in the case', 'Ilen Vescar', 'HV 2207']);
    expect(field.value).toBe('Radko Vescar and 2 more');
    press('I', {}, field);
    await settle();
    expect([field.value, field.readOnly]).toEqual(['I', false]);
    expect(document.querySelector('.lines')).toBe(null);
  });

  it('has each name wait its turn while the next is typed over it', async () => {
    held.entities = { a1: person('a1', 'Ilse Corvane'), b1: person('b1', 'Hedda Corvane') };
    const picked = [];
    let land;
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization'], onpick: (row) => { picked.push(row.entity.label); return new Promise((done) => (land = done)); } } });
    await settle();
    const field = document.querySelector('input');
    for (const words of ['Ilse Corvane', 'Hedda Corvane']) {
      await type(field, words);
      press('Enter', {}, field);
      flushSync();
      expect(field.value).toBe('');
    }
    await type(field, 'Ra');
    expect(picked).toEqual(['Ilse Corvane']);
    land();
    await settle();
    expect(picked).toEqual(['Ilse Corvane', 'Hedda Corvane']);
    land();
    await settle();
    expect(field.value).toBe('Ra');
  });

  it('hands one new name at a time to the box that creates, and gives back what was entered behind it', async () => {
    held.entities = {};
    uiState.toasts = [];
    const picked = [];
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person'], onpick: async (row) => picked.push([row.kind, row.label]) } });
    await settle();
    const field = document.querySelector('input');
    const open = shut((method, path) => path.includes('/catalog/entities'));
    for (const words of ['Ilse Corvane', 'Oren Falk', 'Tilda Quist']) {
      field.value = words;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      press('Enter', {}, field);
      flushSync();
    }
    open();
    await settle();
    expect(picked).toEqual([['new', 'Ilse Corvane']]);
    expect([field.value, uiState.toasts.map((one) => one.message)]).toEqual(['Oren Falk', ['Not added: Tilda Quist.']]);
  });

  it('says which names were not added when its wall is left before their turn', async () => {
    uiState.toasts = [];
    held.entities = Object.fromEntries(['Ilse Corvane', 'Oren Falk', 'Tilda Quist'].map((name, i) => [`q${i}`, person(`q${i}`, name)]));
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person'], onpick: () => new Promise(() => {}) } });
    await settle();
    const field = document.querySelector('input');
    for (const words of ['Ilse Corvane', 'Oren Falk', 'Tilda Quist']) {
      field.value = words;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      press('Enter', {}, field);
      await settle();
    }
    await unmount(app);
    app = null;
    expect(uiState.toasts.map((one) => one.message)).toEqual(['Not added: Oren Falk, Tilda Quist.']);
  });

  it('never says a name was not added once it is filed, at whatever moment the wall goes', async () => {
    held.entities = { q1: person('q1', 'Orla Venn') };
    for (let steps = 0; steps < 10; steps += 1) {
      uiState.toasts = [];
      let land;
      const picked = [];
      app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person'], onpick: (row) => { picked.push(row.entity.label); return new Promise((done) => (land = done)); } } });
      await settle();
      const field = document.querySelector('input');
      field.value = 'Orla Venn';
      field.dispatchEvent(new Event('input', { bubbles: true }));
      press('Enter', {}, field);
      await settle();
      expect(picked).toEqual(['Orla Venn']);
      land();
      for (let i = 0; i < steps; i += 1) await Promise.resolve();
      await unmount(app);
      app = null;
      expect([steps, uiState.toasts]).toEqual([steps, []]);
    }
  });

  it('asks nothing more of a wall that is gone, and says the name it was still looking for', async () => {
    uiState.toasts = [];
    const picked = [];
    let left = false;
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', onpick: (row) => picked.push(row), get takes() { if (left) throw new Error('no canvas'); return ['person']; } } });
    await settle();
    const field = document.querySelector('input');
    field.value = 'Ilse Corvane';
    field.dispatchEvent(new Event('input', { bubbles: true }));
    press('Enter', {}, field);
    await Promise.resolve();
    const going = unmount(app);
    left = true;
    await going;
    app = null;
    await settle();
    expect(picked).toEqual([]);
    expect(uiState.toasts.map((one) => one.message)).toEqual(['Not added: Ilse Corvane.']);
  });

  it('says the case could not be searched, and asks again before a name is taken for a new one', async () => {
    uiState.toasts = [];
    held.entities = { a1: person('a1', 'Ilse Corvane') };
    const picked = [];
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization'], onpick: async (row) => picked.push(`${row.kind} ${row.label ?? row.entity.label}`) } });
    await settle();
    const field = document.querySelector('input');
    const look = async () => {
      field.dispatchEvent(new Event('input', { bubbles: true }));
      await new Promise((done) => setTimeout(done, 200));
      await settle();
    };
    held.down = /catalog/;
    field.value = 'Ilse Corvane';
    await look();
    expect(document.querySelector('.offers').textContent).toContain('The case could not be searched.');
    press('Enter', {}, field);
    await settle();
    expect(picked).toEqual([]);
    expect(field.value).toBe('Ilse Corvane');
    expect(uiState.toasts.map((one) => one.message)).toEqual(['No answer.']);
    held.down = null;
    press('Enter', {}, field);
    await settle();
    expect(picked).toEqual(['case Ilse Corvane']);
  });

  it('goes on after a step that failed with nothing typed', async () => {
    uiState.toasts = [];
    held.entities = Object.fromEntries(['Tamsin Rook', 'Oren Vask'].map((name, i) => [`q${i}`, person(`q${i}`, name)]));
    const picked = [];
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person'], onpick: async (row) => picked.push(row.entity.label) } });
    await settle();
    const field = document.querySelector('input');
    field.focus();
    press('ArrowDown', {}, field);
    held.down = /catalog/;
    press('Enter', {}, field);
    await settle();
    held.down = null;
    for (const name of ['Tamsin Rook', 'Oren Vask']) {
      await type(field, name);
      press('Enter', {}, field);
      await settle();
    }
    expect([picked, field.value]).toEqual([['Tamsin Rook', 'Oren Vask'], '']);
  });

  it('gives back the name of a card the wall could not take, and puts it there at the next Enter', async () => {
    let down = true;
    uiState.toasts = [];
    held.entities = { p1: person('p1', 'Radko Vescar') };
    const picked = [];
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person'], onpick: async (row) => { if (down) throw new Error('No answer.'); picked.push(row.entity.id); } } });
    await settle();
    const field = document.querySelector('input');
    await type(field, 'Radko Vescar');
    press('Enter', {}, field);
    await settle();
    expect([field.value, uiState.toasts.map((one) => one.message)]).toEqual(['Radko Vescar', ['No answer.']]);
    down = false;
    press('Enter', {}, field);
    await settle();
    expect(picked).toEqual(['p1']);
  });

  it('adds nobody on a stray Enter, and the one typed on the next', async () => {
    held.entities = {};
    const picked = [];
    app = mount(FindBox, { target: document.body, props: { caseId: 'c1', takes: ['person', 'organization'], onpick: async (row) => picked.push(row) } });
    await settle();
    const field = document.querySelector('input');
    // given the keyboard back by a box that closes it stays shut: a press, or a letter, opens its list
    field.focus();
    await settle();
    expect(document.querySelector('.offers')).toBe(null);
    field.dispatchEvent(new MouseEvent('pointerdown', { bubbles: true }));
    await settle();
    expect(document.querySelector('.offers').textContent).toContain('Type a name, or paste a list of them.');
    press('Enter', {}, field);
    await settle();
    expect(picked).toEqual([]);
    field.value = 'Ilse Corvane';
    field.dispatchEvent(new Event('input', { bubbles: true }));
    await new Promise((done) => setTimeout(done, 200));
    await settle();
    press('Enter', {}, field);
    await settle();
    expect(picked).toEqual([{ key: 'new', kind: 'new', label: 'Ilse Corvane' }]);
    // the box that creates has the name now, and the list of the field is shut
    expect(field.value).toBe('');
    expect(document.querySelector('.offers')).toBe(null);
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

  it('counts what the other readings hold too, and never opens on an empty one', async () => {
    held.entities = {};
    held.walls = [{ name: 'Front', title: 'Front', view: 'family', cards: 6, units: 24, family: 0, updated_at: null, thumb: null }];
    await home();
    expect(document.querySelector('.meta').textContent.trim()).toMatch(/^People · 6 cards, 24 units/);
  });

  it('starts, renames and deletes nothing in the case opened since', async () => {
    held.walls = [{ name: 'North', title: 'North', view: 'people', cards: 1, units: 0, family: 0, updated_at: null, thumb: null }];
    await home();
    let open = shut((method, path) => path.includes('/catalog/entities'));
    document.querySelector('.whole').click();
    await settle();
    await wall.enter('c2');
    open();
    await settle();
    expect(held.calls.some(([method, path]) => method === 'post' && path.endsWith('/walls'))).toBe(false);

    const menu = async (words) => {
      at(document.querySelector('li.one'), 'contextmenu', 40, 40);
      await settle();
      const item = [...document.querySelectorAll('[role="menuitem"]')].find((one) => one.textContent.includes(words));
      expect(item, words).toBeTruthy();
      item.click();
      await settle();
    };
    await menu('Rename');
    expect(document.querySelector('input[aria-label="Name of the wall"]')).toBeTruthy();
    await wall.enter('c1');
    await settle();
    expect(document.querySelector('input[aria-label="Name of the wall"]')).toBe(null);
  });

  it('lists the walls with what is on them', async () => {
    held.entities = {};
    held.walls = [{ name: 'North', title: 'North', view: 'people', cards: 12, units: 0, family: 0, updated_at: '2026-12-20T10:00:00Z', thumb: null }, { name: 'Army', title: 'Army', view: 'orbat', cards: 0, units: 1, family: 0, updated_at: null, thumb: null }];
    await home();
    expect(document.querySelectorAll('.start')).toHaveLength(3);
    expect([...document.querySelectorAll('.meta')].map((one) => one.textContent.trim())).toEqual([expect.stringMatching(/^People · 12 cards · /), expect.stringMatching(/^Order of battle · 1 unit/)]);
  });
});
