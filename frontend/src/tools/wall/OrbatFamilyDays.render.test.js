// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** The case as the wall's routes answer for it: the whole of it is the scene. */
const held = {};
let count = 0;
const answer = async (method, path, body) => {
  held.calls.push([method, path.replace('/api/cases/c1', ''), body]);
  if (path.endsWith('/walls/scene')) return { sources: {}, outside: {}, ...structuredClone(held.scene) };
  if (path.endsWith('/walls') && method === 'post') return { name: 'North', title: 'North', revision: 2 };
  if (path.endsWith('/entities') && method === 'post') return (held.scene.entities[`new${++count}`] = { id: `new${count}`, attrs: {}, status: 'confirmed', picture: null, ...body });
  if (path.endsWith('/links') && method === 'post') {
    const link = { id: `lnk${++count}`, type: body.type, from: body.from_id, to: body.to_id, nature: null, confidence: null, status: 'confirmed' };
    held.scene.links.push(link);
    return link;
  }
  if (path.endsWith('/timeline/claims')) {
    const id = `clm${++count}`;
    held.scene.statements.push({ id, label: body.statement, states: body.states, about: body.about[0], joins: body.joins[0] ?? null, at: null, value: null, when: body.when ? { raw: body.when, start: body.when, end: null } : null, confidence: null, cites: [], contradicts: [], status: 'confirmed' });
    return { entity: { id } };
  }
  if (method === 'patch') return Object.assign(held.scene.links.find((link) => path.endsWith(link.id)) ?? {}, body);
  if (path.endsWith('/walls/North')) return held.saved;
  if (path.includes('/catalog/entities')) return { items: [] };
  return path.includes('-types') ? [] : {};
};
vi.mock('../../lib/api.js', () => ({ api: Object.fromEntries(['get', 'post', 'patch', 'put', 'del'].map((method) => [method, (path, body) => answer(method, path, body)])), ApiError: Error }));

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { dayOf } = await import('../../lib/wall/day.js');
const { uiState } = await import('../../lib/state.svelte.js');
const { orbatCase } = await import('../../lib/wall/orbat.fixture.js');
const { default: Orbat } = await import('./Orbat.svelte');
const { default: Family } = await import('./Family.svelte');
const { default: WallDays } = await import('./WallDays.svelte');

let apps = [];
let wall;
let canvas;
async function settle() {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((done) => setTimeout(done));
    await tick();
    flushSync();
  }
}
async function show(sample, components, spec = sample.spec) {
  held.scene = sample.scene;
  held.saved = { name: 'North', title: 'North', revision: 1, spec };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  uiState.tool = 'wall';
  held.calls = [];
  for (const Component of components) apps.push(mount(Component, { target: document.body, props: { wall, oncanvas: (answers) => (canvas = answers) } }));
  await settle();
}
const cards = () => [...document.querySelectorAll('[data-card]')].map((card) => card.getAttribute('aria-label'));
const card = (name) => [...document.querySelectorAll('[data-card]')].find((one) => one.getAttribute('aria-label').startsWith(name));
const button = (name) => [...document.querySelectorAll('button')].find((one) => (one.getAttribute('aria-label') ?? one.textContent.trim()) === name);
const wrote = (path) => held.calls.filter(([method, at]) => method === 'post' && at === path).map(([, , body]) => body);
const type = (field, text) => { field.value = text; field.dispatchEvent(new Event('input', { bubbles: true })); };

beforeEach(() => {
  held.calls = [];
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1400);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(800);
});
afterEach(async () => {
  for (const app of apps) await unmount(app);
  apps = [];
  document.body.innerHTML = '';
  vi.restoreAllMocks();
});

const UNITS = {
  army: [null, null, 'Orsenian Army'], b41: ['army', 'brigade', '41st Brigade'], b12: ['army', 'brigade', '12th Brigade'],
  n1: ['b41', 'battalion', '1st Battalion'], n2: ['b41', 'battalion', '2nd Battalion'],
};
const SAID = [
  { states: 'led-by', about: 'b41', joins: 'radko', when: '2026-02-01' },
  { states: 'part-of', about: 'n1', joins: 'b12', when: '2026-03-14' },
  { states: 'equipped-with', about: 'n2', joins: 'ifv', count: 20, when: '2026-01-10' },
  { states: 'equipped-with', about: 'n2', joins: 'ifv', count: 5, condition: 'destroyed', when: '2026-02-20' },
];
const army = (options) => orbatCase(UNITS, SAID, { people: { radko: 'Radko Vescar', ifv: 'IFV' }, ...options });

describe('the order of battle', () => {
  it('asks an empty wall which force it is about, and starts one by its name', async () => {
    const sample = army();
    sample.scene.links = [];
    await show(sample, [Orbat], emptySpec('orbat'));
    expect(document.body.textContent).toContain('Which force is this about?');
    type(document.querySelector('input'), 'Kolm Guard');
    await settle();
    [...document.querySelectorAll('button')].find((one) => one.textContent.includes('New:')).click();
    await settle();
    expect(wrote('/entities')).toEqual([{ type: 'organization', label: 'Kolm Guard', attrs: {} }]);
    expect(wall.state.spec.orbat.roots).toHaveLength(1);
    expect(document.body.textContent).not.toContain('Which force is this about?');
    // taken back, it is asked again, of a case read once the unit has left it
    held.calls = [];
    await wall.undo();
    await settle();
    expect(document.body.textContent).toContain('Which force is this about?');
    const last = (found) => held.calls.findLastIndex(([method, path]) => found(method, path));
    const gone = last((method, path) => method !== 'get' && !path.includes('/walls'));
    expect(gone).toBeGreaterThanOrEqual(0);
    expect(last((method, path) => path.includes('/catalog/entities'))).toBeGreaterThan(gone);
  });

  it('draws the units of the day with what they have, and moves them when the day turns', async () => {
    const sample = army();
    sample.spec.day = '2026-03-01';
    await show(sample, [Orbat]);
    expect(cards()).toEqual(expect.arrayContaining(['41st Brigade, brigade, led by Radko Vescar, 20 seen, 5 lost', '2nd Battalion, battalion, 20 seen, 5 lost']));
    expect(canvas.drawing().edges.find((edge) => edge.to === 'n1' || edge.id === 'n1').from).toBe('b41');
    wall.setDay(dayOf('2026-03-15'));
    await settle();
    expect(canvas.drawing().edges.find((edge) => edge.id === 'n1').from).toBe('b12');
    const [drawn] = canvas.drawing().cards.filter((one) => one.id === 'n2');
    expect(drawn).toMatchObject({ name: '2nd Battalion', under: '20 seen · 5 lost', gone: false, kind: 'unit' });
  });

  it('draws from the cards of the wall while it has no force of its own', async () => {
    const sample = army();
    sample.spec.orbat.roots = [];
    sample.spec.people.cards = { n1: { x: 0, y: 0 } };
    await show(sample, [Orbat]);
    expect(cards()).toHaveLength(4);
    expect(wall.state.spec.orbat.roots).toEqual([]);
  });

  it('adds a unit under another in one press and its name', async () => {
    await show(army(), [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    type(document.querySelector('input'), '9th Battalion');
    await settle();
    [...document.querySelectorAll('button')].find((one) => one.textContent.includes('New:')).click();
    await settle();
    expect(wrote('/entities')).toMatchObject([{ label: '9th Battalion', attrs: { echelon: 'battalion' } }]);
    expect(wrote('/links')).toMatchObject([{ to_id: 'b12', type: 'part-of' }]);
    expect(card('9th Battalion')).toBeTruthy();
  });

  it('folds what is under a unit, keeps the count in sight, and opens it for a search', async () => {
    await show(army(), [Orbat]);
    button('Fold 41st Brigade').click();
    await settle();
    expect(wall.state.spec.orbat.folds).toEqual({ b41: true });
    expect(card('2nd Battalion')).toBeUndefined();
    expect(button('Unfold 41st Brigade').textContent).toContain('5 lost');
    expect(await canvas.reveal('n2')).toBe(true);
    await settle();
    expect(card('2nd Battalion')).toBeTruthy();
    expect(wall.state.spec.orbat.folds).toEqual({ b41: true });
  });

  it('asks since when a unit is taken out of its command, with no day filled in on today', async () => {
    await show(army(), [Orbat]);
    card('2nd Battalion').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 200, clientY: 200 }));
    await settle();
    [...document.querySelectorAll('[role="menuitem"]')].find((one) => one.textContent.includes('Take out of 41st Brigade')).click();
    await settle();
    expect(document.querySelector('.move input').value).toBe('');
    button('Take it out').click();
    await settle();
    expect(document.querySelector('.move [role="alert"]').textContent).toContain('Say since when');
    button('By today, start not known').click();
    await settle();
    button('Take it out').click();
    await settle();
    expect(wrote('/timeline/claims')).toMatchObject([{ states: 'part-of', about: ['n2'], joins: [] }]);
    expect(wrote('/timeline/claims')[0].when).toMatch(/~$/);
  });
});

describe('the family tree', () => {
  const family = () => {
    const sample = orbatCase({}, [
      { states: 'partner-of', about: 'josse', joins: 'hedda', when: '1948-06-01/1970-02-01' },
      { states: 'parent-of', about: 'josse', joins: 'edric' }, { states: 'parent-of', about: 'hedda', joins: 'edric' },
      { states: 'parent-of', about: 'edric', joins: 'ilse' },
      { states: 'associated-with', about: 'oren', joins: 'radko', value: 'brother of' },
    ], { people: { josse: 'Josse Falk', hedda: 'Hedda Falk', edric: 'Edric Falk', ilse: 'Ilse Falk', oren: 'Oren Vescar', radko: 'Radko Vescar' } });
    for (const [id, born, died] of [['josse', '1920', '1990'], ['hedda', '1924', null], ['edric', '1951', null], ['ilse', '1984', null]]) Object.assign(sample.scene.entities[id].attrs, { born, ...(died ? { died } : {}) });
    sample.spec.family.roots = ['edric'];
    sample.spec.day = '1960-01-01';
    return sample;
  };

  it('draws who was born by the day, their years and the couple’s', async () => {
    await show(family(), [Family]);
    expect(cards()).toEqual(expect.arrayContaining(['Josse Falk, Born 1920', 'Edric Falk, Born 1951']));
    expect(card('Ilse Falk')).toBeUndefined();
    expect(button('1948')).toBeTruthy();
    wall.setDay(null);
    await settle();
    expect(cards()).toEqual(expect.arrayContaining(['Josse Falk, 1920 to 1990', 'Ilse Falk, Born 1984']));
    expect(button('1948 to 1970').className).toContain('past');
    wall.look((spec) => { spec.show.past = false; });
    await settle();
    expect(button('1948 to 1970')).toBeUndefined();
  });

  it('adds a child to the couple, and the missing parent from its mark', async () => {
    const sample = family();
    sample.spec.day = null;
    await show(sample, [Family]);
    button('Add a child: Hedda Falk').click();
    await settle();
    expect([...document.querySelectorAll('[role="radio"]')].map((one) => one.textContent)).toEqual(['With Josse Falk', 'Other parent not known']);
    document.querySelector('[role="radio"]').click();
    await settle();
    type(document.querySelector('input'), 'Tilda Falk');
    await settle();
    [...document.querySelectorAll('button')].find((one) => one.textContent.includes('New:')).click();
    await settle();
    expect(wrote('/links').map((body) => [body.type, body.from_id])).toEqual([['parent-of', 'hedda'], ['parent-of', 'josse']]);
    expect(button('Add the other parent of Ilse Falk')).toBeTruthy();
  });

  it('stands a brother beside the other under parents unknown', async () => {
    const sample = family();
    sample.spec.day = null;
    sample.spec.family.roots = ['radko'];
    await show(sample, [Family]);
    expect(cards().sort()).toEqual(['Oren Vescar', 'Radko Vescar']);
    expect(button('Parents unknown')).toBeTruthy();
    expect(held.scene.entities).not.toHaveProperty('parents of radko');
  });
});

describe('the bar of days', () => {
  const day = () => document.querySelector('[role="slider"]');
  it('stays away while nothing is dated', async () => {
    await show(orbatCase(UNITS), [WallDays]);
    expect(document.querySelector('.days')).toBe(null);
  });

  it('says what changed that day, and steps from a change to the next', async () => {
    const sample = army();
    sample.spec.day = '2026-02-01';
    await show(sample, [WallDays]);
    expect(document.querySelector('.said').textContent).toContain('Radko Vescar leads 41st Brigade');
    button('The change after').click();
    await settle();
    expect(wall.state.spec.day).toBe('2026-03-14');
    expect(day().getAttribute('aria-valuetext')).toBe('14 Mar 2026. 1st Battalion is part of 12th Brigade');
    day().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true, cancelable: true }));
    await settle();
    expect(wall.state.spec.day).toBe('2026-03-13');
    expect(document.querySelector('.said').textContent).toContain('20 Feb 2026');
    button('Today').click();
    await settle();
    expect(wall.state.spec.day).toBe(null);
  });

  it('picks the statement a change comes from', async () => {
    const sample = army();
    sample.spec.day = '2026-03-14';
    await show(sample, [WallDays]);
    [...document.querySelectorAll('.told')][0].click();
    expect(wall.state.sel).toEqual({ kind: 'statement', id: 's2' });
  });
});
