// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** The case as the wall's routes answer for it: the whole of it is the scene. */
const held = { catalog: [] };
let count = 0;
const answer = async (method, path, body) => {
  held.calls.push([method, path.replace('/api/cases/c1', ''), body]);
  if (method !== 'get') await held.meanwhile?.(path.replace('/api/cases/c1', ''), body);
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
  if (path.includes('/catalog/entities')) return { items: held.catalog };
  if (method === 'del') return { trash: 'g1' };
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
/** For what a slow machine takes longer to answer. */
const WAIT = { timeout: 3000, interval: 10 };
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
const button = (name, by = 'aria-label') => [...document.querySelectorAll('button')].find((one) => (one.getAttribute(by) ?? one.textContent.trim()) === name);
const wrote = (path) => held.calls.filter(([method, at]) => method === 'post' && at === path).map(([, , body]) => body);
/** What a press outside every box does to them. */
const elsewhere = () => window.dispatchEvent(new Event('pointerdown', { bubbles: true }));
const paste = (field, text) => field.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData: { getData: (kind) => (kind === 'text/plain' ? text : '') } }));
const menuOn = (name) => card(name).dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 200, clientY: 200 }));
const items = () => [...document.querySelectorAll('[role="menuitem"]')];
const type = (field, text) => { field.value = text; field.dispatchEvent(new Event('input', { bubbles: true })); };

/** The box that creates, and its name. */
const make = () => document.querySelector('.make');
const name = () => document.querySelector('.make .name');
/** Where the next one goes, as the box says it. */
const where = () => (make()?.querySelector('.where') ? `${make().querySelector('.where > span').textContent} ${make().querySelector('.target b').textContent}` : null);
const press = (words) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim().startsWith(words)).click();
const escape = () => name().dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
/** A name typed and Enter, with nothing waited for after it. */
const enter = (text, field = name()) => {
  type(field, text);
  flushSync();
  field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  flushSync();
};
const later = (ms) => new Promise((done) => setTimeout(done, ms));
const labels = () => wrote('/entities').map((body) => body.label);
/** A case that takes its time to file a card. */
const slow = (ms = 20) => { held.meanwhile = (path) => (path === '/entities' ? later(ms) : undefined); };

beforeEach(() => {
  held.calls = [];
  held.catalog = [];
  held.meanwhile = null;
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
    press('Create a force');
    await settle();
    expect(document.activeElement).toBe(name());
    press('Hostile');
    type(name(), 'Kolm Guard');
    await settle();
    press('Create');
    await settle();
    expect(wrote('/entities')).toEqual([{ type: 'organization', label: 'Kolm Guard', attrs: {} }]);
    const [root] = wall.state.spec.orbat.roots;
    expect(wall.state.spec.orbat.sides).toEqual({ [root]: 'hostile' });
    // what is typed next goes in it
    expect(where()).toBe('Under Kolm Guard');
    expect(make().textContent).toContain('Kolm Guard added. Now its units.');
    expect(document.body.textContent).not.toContain('Which force is this about?');
    // taken back, it is asked again, of a case read once the unit has left it
    held.calls = [];
    await wall.undo();
    await settle();
    expect(where()).toBe(null);
    escape();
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
    expect(where()).toBe('Under 12th Brigade');
    type(name(), '9th Battalion');
    await settle();
    // its size is read off its name, and shown before it is filed
    expect([...make().querySelectorAll('.chips [aria-pressed="true"]')].map((one) => one.textContent)).toEqual(['Battalion']);
    press('Create');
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

  it('reads a list pasted in the first box, shows it, and files it as one step of Undo', async () => {
    const sample = army();
    sample.scene.links = [];
    await show(sample, [Orbat], emptySpec('orbat'));
    press('Create a force');
    await settle();
    paste(name(), 'Kolm Guard\n  1st Assault Brigade\n    A Company\n  2nd Assault Brigade');
    await settle();
    expect([...document.querySelectorAll('.lines li')].map((line) => [line.getAttribute('aria-level'), line.textContent.trim()])).toEqual([['1', 'Kolm Guard'], ['2', '1st Assault Brigade'], ['3', 'A Company'], ['2', '2nd Assault Brigade']]);
    // a name with no size or kind in it may be a company's: it takes no military sign
    expect([...document.querySelectorAll('.lines li')].map((line) => Boolean(line.querySelector('.kind')))).toEqual([true, false, false, false]);
    expect(wrote('/entities')).toEqual([]);
    // Enter files what is shown
    expect(document.activeElement).toBe(button('Add 4 units'));
    // corrected first, it is read again
    type(make().querySelector('textarea'), 'Kolm Guard\n  1st Assault Brigade\n    A Company');
    await settle();
    button('Add 3 units').click();
    await settle();
    await settle();
    expect(wrote('/entities').map((body) => body.label)).toEqual(['Kolm Guard', '1st Assault Brigade', 'A Company']);
    expect(wrote('/links')).toHaveLength(2);
    expect(wall.state.undos).toHaveLength(1);
    expect(cards()).toEqual(['1st Assault Brigade, brigade', 'A Company, company']);
  });

  it('files a list from the bar, and takes what the case has for what it is', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities);
    await show(sample, [Orbat]);
    await canvas.list([{ label: '41st Brigade', type: 'organization', attrs: {}, under: null }, { label: '2nd Battalion', type: 'organization', attrs: {}, under: 0 }, { label: '3rd Battalion', type: 'organization', attrs: { echelon: 'battalion' }, under: 0 }]);
    await settle();
    expect(wrote('/entities').map((body) => body.label)).toEqual(['3rd Battalion']);
    expect(wrote('/links')).toMatchObject([{ to_id: 'b41' }]);
    expect(card('3rd Battalion')).toBeTruthy();
    expect(canvas.tools.map((tool) => tool.words)).toEqual(['Unfold all', 'Fold all']);
  });

  it('goes under what is pressed on the wall while its box is open, and keeps what is typed', async () => {
    await show(army(), [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    expect(document.activeElement).toBe(name());
    type(name(), '9th Batt');
    card('41st Brigade').click();
    await settle();
    expect([where(), name().value, document.activeElement === name(), wall.state.sel]).toEqual(['Under 41st Brigade', '9th Batt', true, null]);
    button('Take it out of there', 'title').click();
    await settle();
    expect(where()).toBe(null);
    expect(make().textContent).toContain('Under whom?');
    card('41st Brigade').click();
    await settle();
    enter('9th Battalion');
    await settle();
    expect(wrote('/links')).toMatchObject([{ to_id: 'b41', type: 'part-of' }]);
    escape();
    await settle();
    expect(make()).toBe(null);
    // shut, a press picks again
    card('41st Brigade').click();
    await settle();
    expect(wall.state.sel).toEqual({ kind: 'entity', id: 'b41' });
  });

  it('takes a small unit of another command for another one, and asks of a larger', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities);
    sample.spec.day = '2026-02-01';
    await show(sample, [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    const enters = async (text) => {
      enter(text);
      await settle();
    };
    await enters('2nd Battalion');
    expect(wrote('/entities')).toMatchObject([{ label: '2nd Battalion', attrs: { echelon: 'battalion' } }]);
    expect(wrote('/links')).toMatchObject([{ to_id: 'b12' }]);
    await enters('41st brigade');
    expect(document.querySelector('.move').textContent).toContain('The case has it under Orsenian Army.');
    expect(document.activeElement).toBe(document.querySelector('.move input'));
    expect(wrote('/entities')).toHaveLength(1);
    button('Another 41st brigade').click();
    await settle();
    expect(wrote('/entities')).toMatchObject([{}, { label: '41st brigade', attrs: { echelon: 'brigade' } }]);
    // the box waits for the next name
    await enters('9th Battalion');
    expect(wrote('/entities')).toHaveLength(3);
  });

  it('leaves the field to the next name while one is on its way, and files each in turn', async () => {
    await show(army(), [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    slow();
    const field = name();
    enter('Alfa Company');
    expect(field.value).toBe('');
    type(field, 'Bra');
    await later(60);
    await settle();
    expect(labels()).toEqual(['Alfa Company']);
    expect(field.value).toBe('Bra');
    enter('Bravo Company');
    enter('Charlie Company');
    enter('Delta Company');
    expect(make().querySelector('[role="status"]').textContent).toBe('Adding 3 names…');
    // Escape shuts the box once they are all filed
    escape();
    await later(200);
    await settle();
    expect(labels()).toEqual(['Alfa Company', 'Bravo Company', 'Charlie Company', 'Delta Company']);
    expect(wrote('/links').map((body) => body.to_id)).toEqual(Array(4).fill('b12'));
    expect(wall.state.undos).toHaveLength(4);
    expect(make()).toBe(null);
  });

  it('puts a refused name back in the field, and keeps those behind it until asked again', async () => {
    await show(army(), [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    let down = true;
    held.meanwhile = async (path) => {
      if (path !== '/entities') return;
      await later(10);
      if (down) throw new Error('The case could not be written');
    };
    enter('Alfa Company');
    enter('Bravo Company');
    await later(40);
    await settle();
    const box = make();
    expect(name().value).toBe('Alfa Company');
    expect(box.querySelector('[role="alert"]').textContent).toBe('The case could not be written');
    expect(box.textContent).toContain('Not added yet: Bravo Company.');
    down = false;
    button('Try again').click();
    await later(40);
    await settle();
    enter('Alfa Company');
    await later(40);
    await settle();
    expect(cards()).toEqual(expect.arrayContaining(['Alfa Company, company', 'Bravo Company, company']));
    expect(box.querySelector('[role="alert"]')).toBe(null);
  });

  it('takes what is typed after a force for its units, however fast', async () => {
    const sample = army();
    sample.scene.links = [];
    await show(sample, [Orbat], emptySpec('orbat'));
    press('Create a force');
    await settle();
    slow();
    enter('Kolm Guard');
    enter('1st Assault Brigade');
    await vi.waitFor(() => expect(wrote('/links')).toHaveLength(1), WAIT);
    await settle();
    expect(labels()).toEqual(['Kolm Guard', '1st Assault Brigade']);
    const [root, ...others] = wall.state.spec.orbat.roots;
    expect(others).toEqual([]);
    expect(wrote('/links')).toMatchObject([{ to_id: root, type: 'part-of' }]);
    expect(where()).toBe('Under Kolm Guard');
    // another force has its own button, in the bar and on the ground
    canvas.makes.find((one) => one.id === 'force').run();
    await settle();
    enter('Tarsk Corps');
    await vi.waitFor(() => expect(wall.state.spec.orbat.roots).toHaveLength(2), WAIT);
  });

  it('takes a force named again as the one of the wall, with the side it had', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities);
    await show(sample, [Orbat], { ...emptySpec('orbat'), orbat: { ...emptySpec('orbat').orbat, roots: ['army'], sides: { army: 'hostile' } } });
    press('New force');
    await settle();
    enter('Orsenian Army');
    await vi.waitFor(() => expect(where()).toBe('Under Orsenian Army'), WAIT);
    expect(labels()).toEqual([]);
    expect(wall.state.spec.orbat).toMatchObject({ roots: ['army'], sides: { army: 'hostile' } });
  });

  it('says why a pasted text is no list, instead of running its lines together', async () => {
    await show(army(), [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    const many = Array.from({ length: 212 }, (_, i) => `${i + 1}th Company`);
    paste(name(), many.join('\n'));
    await settle();
    const box = make();
    expect(box.textContent).toContain('A list has 200 names at most, this one has 212. Paste it in parts.');
    expect(document.activeElement).toBe(box.querySelector('textarea'));
    type(box.querySelector('textarea'), 'Alfa Company\nIt was seen at the gate twice by the man who keeps it.');
    await settle();
    expect(box.textContent).toContain('reads as a sentence, not as a name.');
    type(box.querySelector('textarea'), many.slice(0, 200).join('\n'));
    await settle();
    expect(button('Add 200 units').disabled).toBe(false);
  });

  it('files a list pasted over a half typed name, and gives the name back', async () => {
    await show(army(), [Orbat]);
    press('New force');
    await settle();
    type(name(), 'Tarsk');
    await settle();
    paste(name(), 'Kolm Guard\n  1st Assault Brigade');
    await settle();
    button('Add 2 units').click();
    await settle();
    expect(labels()).toEqual(['Kolm Guard', '1st Assault Brigade']);
    expect(name().value).toBe('Tarsk');
    // a box asked for one is done once it is filed
    escape();
    await settle();
    canvas.makes.find((one) => one.id === 'list').run();
    await settle();
    const text = make().querySelector('textarea');
    expect(document.activeElement).toBe(text);
    type(text, 'Halst Group\n  2nd Assault Brigade');
    await settle();
    button('Add 2 units').click();
    await settle();
    expect(labels().slice(2)).toEqual(['Halst Group', '2nd Assault Brigade']);
    expect(make()).toBe(null);
  });

  it('keeps the question on the other of the same name until that one is filed', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities);
    sample.spec.day = '2026-02-01';
    await show(sample, [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    enter('41st brigade');
    await settle();
    // an Enter too many files nothing on a day nobody has read
    expect(document.querySelector('.move input').value).not.toBe('');
    document.querySelector('.move input').dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await settle();
    expect(wrote('/timeline/claims')).toEqual([]);
    held.meanwhile = async (path) => { if (path === '/entities') throw new Error('The case could not be written'); };
    button('Another 41st brigade').click();
    await settle();
    expect(document.querySelector('.move [role="alert"]').textContent).toBe('The case could not be written');
    held.calls = [];
    slow(5);
    button('Another 41st brigade').click();
    button('Another 41st brigade').click();
    await later(40);
    await settle();
    expect(labels()).toEqual(['41st brigade']);
    expect(document.querySelector('.move')).toBe(null);
  });

  it('asks since when once the hand rests, and gives back what was typed meanwhile', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities);
    await show(sample, [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    const field = name();
    enter('41st brigade');
    type(field, 'Bravo Comp');
    await later(100);
    await settle();
    expect(document.querySelector('.move')).toBe(null);
    await later(800);
    await settle();
    expect(document.querySelector('.move')).toBeTruthy();
    document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Tab', bubbles: true }));
    expect(name().value).toBe('Bravo Comp');
    button('Another 41st brigade').click();
    await settle();
    expect([field.isConnected, field.value, document.activeElement === field]).toEqual([true, 'Bravo Comp', true]);
  });

  it('offers no unit to its own command, whether it is added or moved', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities).filter((one) => one.type === 'organization');
    await show(sample, [Orbat]);
    const offered = () => [...document.querySelectorAll('.float-menu [role="option"]')].map((one) => /(\d+\w+ B\w+|Orsenian Army)/.exec(one.textContent)?.[1]).filter(Boolean).sort();
    menuOn('41st Brigade');
    await settle();
    items().find((one) => one.textContent.includes('Move under')).click();
    await settle();
    expect(offered()).toEqual(['12th Brigade', '1st Battalion']);
    await unmount(apps.pop());
    await show(army(), [Orbat]);
    menuOn('2nd Battalion');
    await settle();
    items().find((one) => one.textContent.includes('beside it')).click();
    await settle();
    // all of the case's are on the wall: one is found by its name, and shown where it stands
    expect(make().textContent).not.toContain('Take one the case already has');
    type(name(), 'brigade');
    await settle();
    expect(make().querySelector('.near')).toBe(null);
    type(name(), '2nd batt');
    await settle();
    // not itself
    expect(make().querySelector('.near')).toBe(null);
    type(name(), '1st batt');
    await settle();
    expect(make().querySelector('.near b').textContent).toBe('1st Battalion');
  });

  it('lets go of a unit a turn of the days takes off the wall while it is in hand', async () => {
    const sample = orbatCase({ army: [null, null, 'Orsenian Army'], n1: [null, 'battalion', '1st Battalion'], n2: ['army', 'battalion', '2nd Battalion'] }, [{ states: 'part-of', about: 'n1', joins: 'army', when: '2026-03-14' }], { orbat: { roots: ['army'] } });
    await show(sample, [Orbat]);
    const at = (type, x, y) => new PointerEvent(type, { bubbles: true, cancelable: true, button: 0, clientX: x, clientY: y });
    card('1st Battalion').dispatchEvent(at('pointerdown', 300, 300));
    window.dispatchEvent(at('pointermove', 360, 360));
    await settle();
    expect(document.querySelector('.held')).toBeTruthy();
    wall.setDay(dayOf('2026-03-01'));
    await settle();
    expect(document.querySelector('.held')).toBe(null);
    window.dispatchEvent(at('pointermove', 380, 380));
    window.dispatchEvent(at('pointerup', 380, 380));
    await settle();
    expect(document.querySelector('.move')).toBe(null);
  });

  it('says before Enter whether it takes the one of the case or files a new one', async () => {
    const sample = army();
    held.catalog = Object.values(sample.scene.entities);
    await show(sample, [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    const said = async (text) => {
      type(name(), text);
      await later(230);
      await settle();
      return [make().querySelector('footer .btn-primary').textContent.replace('Enter', ''), [...make().querySelectorAll('.near .held')].map((one) => [one.querySelector('b').textContent, one.querySelector('.does').textContent].join(': '))];
    };
    expect(await said('41st Brigade')).toEqual(['Take the one of the case', ['41st Brigade: Show it']]);
    expect(await said('2nd Battalion')).toEqual(['Create', ['2nd Battalion: Show it']]);
    expect(await said('77th Brigade')).toEqual(['Create', []]);
  });

  it('moves a unit at once, and takes since when after', async () => {
    await show(army(), [Orbat]);
    uiState.toasts.length = 0;
    menuOn('2nd Battalion');
    await settle();
    items().find((one) => one.textContent.includes('Take out of 41st Brigade')).click();
    await settle();
    expect(held.calls.filter(([method]) => method === 'del')).toHaveLength(1);
    expect(wall.state.spec.orbat.loose).toEqual(['n2']);
    const [{ message, action: actions }] = uiState.toasts;
    expect(message).toBe('2nd Battalion is under no command now.');
    expect(actions.map((one) => one.label)).toEqual(['Since when?', 'Undo']);

    actions[0].onClick();
    await settle();
    const field = document.querySelector('.move input');
    expect(document.activeElement).toBe(field);
    expect(document.querySelector('.move').textContent).not.toContain('never under');
    held.calls = [];
    type(field, '02/06/2026');
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await settle();
    await settle();
    // made again with its day: where it stood before is still said
    expect(wrote('/timeline/claims')).toMatchObject([{ states: 'part-of', about: ['n2'], joins: [], when: '2026-06-02' }]);
    expect(held.calls.filter(([method]) => method === 'del')).toEqual([]);
    expect(document.querySelector('.move')).toBe(null);
    expect(document.activeElement).toBe(card('2nd Battalion'));
  });

  it('ends the menu of a unit with the two ways of taking it away, and asks before the case loses it', async () => {
    await show(army(), [Orbat]);
    menuOn('2nd Battalion');
    await settle();
    expect(items().slice(-2).map((one) => one.querySelector('span')?.textContent ?? one.textContent)).toEqual([expect.stringContaining('Take off this wall'), expect.stringContaining('Delete from the case')]);
    items().at(-1).click();
    await settle();
    expect(held.calls.filter(([method]) => method === 'del')).toEqual([]);
    expect(document.querySelector('[role="alertdialog"]').textContent).toContain('Delete “2nd Battalion”?');
    [...document.querySelectorAll('[role="alertdialog"] button')].find((one) => one.textContent.trim() === 'Delete').click();
    await settle();
    expect(held.calls.filter(([method]) => method === 'del').map(([, path]) => path)).toEqual(['/entities/n2']);
    expect(wall.undoLabel).toBe('Deleted 2nd Battalion');
  });

  it('gives a force the two lines its name needs beside its buttons', async () => {
    const sample = orbatCase({ long: [null, null, '41st Mechanized Brigade of the North'], short: [null, null, 'Guard'], n1: ['long', 'battalion', '1st Battalion'] });
    await show(sample, [Orbat]);
    const names = Object.fromEntries([...document.querySelectorAll('.names')].map((one) => [one.querySelector('.name').textContent, one.classList.contains('long')]));
    expect(names).toEqual({ '41st Mechanized Brigade of the North': true, Guard: false });
  });

  it('opens at a size its names can be read at, on the first force, the whole a press away', async () => {
    const units = {};
    for (let force = 0; force < 10; force += 1) {
      units[`f${force}`] = [null, null, `Force ${force}`];
      for (let i = 0; i < 6; i += 1) units[`b${force}${i}`] = [`f${force}`, 'brigade', `${force}${i}th Brigade`];
    }
    await show(orbatCase(units), [Orbat]);
    const size = () => Number(/scale\(([\d.]+)\)/.exec(document.querySelector('.world').style.transform)[1]);
    expect(13.5 * size()).toBeGreaterThan(11);
    expect(card('00th Brigade')).toBeTruthy();
    expect(card('95th Brigade')).toBeUndefined();
    vi.spyOn(window, 'matchMedia').mockReturnValue({ matches: true });
    canvas.fit();
    await settle();
    expect(size()).toBeLessThan(0.82);
    expect(card('95th Brigade')).toBeTruthy();
  });

  it('asks first since when a unit leaves a command the case dates, with no day filled in on today', async () => {
    await show(army(), [Orbat]);
    card('1st Battalion').dispatchEvent(new MouseEvent('contextmenu', { bubbles: true, cancelable: true, clientX: 200, clientY: 200 }));
    await settle();
    [...document.querySelectorAll('[role="menuitem"]')].find((one) => one.textContent.includes('Take out of 12th Brigade')).click();
    await settle();
    expect(document.querySelector('.move input').value).toBe('');
    button('Take it out').click();
    await settle();
    expect(document.querySelector('.move [role="alert"]').textContent).toContain('Say since when');
    button('By today, start not known').click();
    await settle();
    button('Take it out').click();
    await settle();
    expect(wrote('/timeline/claims')).toMatchObject([{ states: 'part-of', about: ['n1'], joins: [] }]);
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
    enter('Tilda Falk');
    await settle();
    expect(wrote('/links').map((body) => [body.type, body.from_id])).toEqual([['parent-of', 'hedda'], ['parent-of', 'josse']]);
    expect(button('Add the other parent of Ilse Falk')).toBeTruthy();
  });

  it('files each name typed for the one the box was about, and no third parent', async () => {
    const sample = family();
    sample.spec.day = null;
    await show(sample, [Family]);
    slow();
    button('Add a child: Hedda Falk').click();
    await settle();
    enter('Tilda Falk');
    // the next one has no known father
    document.querySelectorAll('[role="radio"]')[1].click();
    flushSync();
    enter('Sanna Falk');
    await later(80);
    await settle();
    expect(wrote('/links').map((body) => [body.from_id, body.to_id])).toEqual([['hedda', expect.any(String)], ['hedda', expect.any(String)]]);
    escape();
    await settle();

    held.calls = [];
    button('Add a parent: Ilse Falk').click();
    await settle();
    enter('Vera Corin');
    enter('Bram Corin');
    await later(80);
    await settle();
    expect(labels()).toEqual(['Vera Corin']);
    expect(make().querySelector('[role="alert"]').textContent).toBe('Ilse Falk has two parents already.');
    expect(name().value).toBe('Bram Corin');
  });

  it('still asks for the other parent of a child two people are each said to be the father of', async () => {
    const said = (about, against) => ({ states: 'parent-of', about, joins: 'tilda', confidence: 'probable', contradicts: against });
    const sample = orbatCase({}, [said('josse', []), said('luc', ['s1'])], { people: { josse: 'Josse Falk', luc: 'Luc Ammery', tilda: 'Tilda Falk' } });
    sample.spec.family.roots = ['tilda'];
    await show(sample, [Family]);
    menuOn('Tilda Falk');
    await settle();
    items().find((one) => one.textContent.includes('Add a parent')).click();
    await settle();
    enter('Hedda Falk');
    await settle();
    expect(wrote('/links')).toMatchObject([{ type: 'parent-of', to_id: 'tilda' }]);
    // nobody has a third one
    expect(make()).toBe(null);

    // a sister of hers is the child of those she is drawn under, not of both men
    held.calls = [];
    menuOn('Tilda Falk');
    await settle();
    expect(items().some((one) => one.textContent.includes('Add a parent'))).toBe(false);
    items().find((one) => one.textContent.includes('Add a brother or sister')).click();
    await settle();
    enter('Sanna Falk');
    await settle();
    expect(wrote('/links').map((body) => body.type)).toEqual(['parent-of', 'parent-of']);
    expect(new Set(wrote('/links').map((body) => body.from_id)).size).toBe(2);
    expect(wrote('/links').filter((body) => ['josse', 'luc'].includes(body.from_id))).toHaveLength(1);
  });

  it('starts more families typed before the first one is drawn, then offers their relatives', async () => {
    await show(orbatCase({}, []), [Family], emptySpec('family'));
    expect(document.body.textContent).toContain('Whose family is this?');
    press('Create a person');
    await settle();
    slow();
    enter('Josse Falk');
    enter('Radko Vescar');
    await later(100);
    await settle();
    expect(cards().sort()).toEqual(['Josse Falk', 'Radko Vescar']);
    // nothing more typed: the last one is picked, and the bar adds their relatives
    expect(make()).toBe(null);
    expect(wall.nameOf(wall.state.sel.id)).toBe('Radko Vescar');
    expect([canvas.whom, canvas.makes.map((one) => one.label)]).toEqual(['For Radko Vescar', ['Parent', 'Partner', 'Child', 'Brother or sister', 'Note']]);
    wall.pick(null);
    await settle();
    expect(canvas.makes.map((one) => one.label)).toEqual(['Person', 'Note', 'Paste a list']);
  });

  it('keeps a name half typed when somebody is drawn, and goes with Escape', async () => {
    await show(orbatCase({}, []), [Family], emptySpec('family'));
    press('Create a person');
    await settle();
    enter('Josse Falk');
    type(name(), 'Radk');
    await settle();
    expect(name().value).toBe('Radk');
    escape();
    await settle();
    expect(make()).toBe(null);
    expect(labels()).toEqual(['Josse Falk']);
  });

  it('files nothing more once its wall is left, and says what', async () => {
    await show(army(), [Orbat]);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    slow();
    uiState.toasts.length = 0;
    enter('Alfa Company');
    enter('Bravo Company');
    await later(5);
    await unmount(apps.pop());
    await later(80);
    await settle();
    expect(labels()).toEqual(['Alfa Company']);
    expect(uiState.toasts.map((one) => one.message)).toEqual(['Not added: Bravo Company.']);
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

describe('a family typed or pasted', () => {
  it('reads who is indented as a child of the line above, and ends its menu as a unit’s does', async () => {
    const sample = orbatCase({}, []);
    await show(sample, [Family], emptySpec('family'));
    press('Create a person');
    await settle();
    paste(name(), 'Josse Falk\n\tEdric Falk\n\tTilda Falk');
    await settle();
    expect(document.querySelector('.how').textContent).toContain('is a child of the line above it');
    button('Add 3 people').click();
    await settle();
    await settle();
    expect(wrote('/links').map((body) => body.type)).toEqual(['parent-of', 'parent-of']);
    expect(cards().sort()).toEqual(['Edric Falk', 'Josse Falk', 'Tilda Falk']);
    menuOn('Tilda Falk');
    await settle();
    expect(items().slice(-2).map((one) => one.textContent)).toEqual([expect.stringContaining('Take off this wall'), expect.stringContaining('Delete from the case')]);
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
    expect(document.querySelector('.days').className).toContain('then');
    button('Back to today').click();
    await settle();
    expect(wall.state.spec.day).toBe(null);
    expect(document.querySelector('.days').className).not.toContain('then');
    expect(button('Back to today').disabled).toBe(true);
  });

  it('reads a year or a month typed at its end, and says so', async () => {
    await show(army(), [WallDays]);
    const field = document.querySelector('.when input');
    const said = () => document.querySelector('.when small').textContent;
    for (const [text, day, words] of [['2016', '2016-12-31', 'At the end of 2016'], ['Mar 2016', '2016-03-31', 'At the end of Mar 2016'], ['14/03/2016', '2016-03-14', 'No change that day']]) {
      type(field, text);
      await settle();
      expect([wall.state.spec.day, said(), field.value]).toEqual([day, words, text]);
    }
    // this year is not over: it is read today
    type(field, `${new Date().getFullYear()}`);
    await settle();
    expect([wall.state.spec.day, said()]).toEqual([null, 'Today']);
    type(field, 'soon');
    await settle();
    expect(document.querySelector('.when [aria-invalid="true"]')).toBeTruthy();
  });

  it('says the day of a reading with nothing dated in it, and the way back', async () => {
    const sample = orbatCase(UNITS);
    sample.spec.day = '2016-12-31';
    await show(sample, [WallDays]);
    expect(document.querySelector('.said').textContent).toContain('Nothing dated here');
    button('Back to today').click();
    await settle();
    expect(document.querySelector('.days')).toBe(null);
  });

  it('picks the statement a change comes from', async () => {
    const sample = army();
    sample.spec.day = '2026-03-14';
    await show(sample, [WallDays]);
    [...document.querySelectorAll('.told')][0].click();
    expect(wall.state.sel).toEqual({ kind: 'statement', id: 's2' });
  });
});
