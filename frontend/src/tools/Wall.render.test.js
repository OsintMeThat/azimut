// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, expect, it, vi } from 'vitest';
import { RELATIONS, STATEMENTS } from '../lib/wall/people.fixture.js';

/** Two cases with a wall each, `failing` once their disk is full, `made` what is filed in them, held back by `gate`. */
const held = { calls: [], failing: false, made: {}, gate: null, bare: false };
const answer = async (method, path, body) => {
  held.calls.push([method, path, body]);
  if (path.includes('relation-types')) return RELATIONS;
  if (path.includes('statement-types')) return STATEMENTS;
  if (path.includes('-types')) return [];
  if (path.endsWith('/entities') && method === 'post') {
    await held.gate;
    const id = `new${Object.keys(held.made).length}`;
    return (held.made[id] = { id, attrs: {}, status: 'confirmed', ...body });
  }
  if (path.endsWith('/walls/scene')) return { entities: { p1: { id: 'p1', type: 'person', label: 'Radko Vescar', attrs: {}, status: 'confirmed' }, ...held.made }, links: [], statements: [], sources: {}, outside: {}, truncated: false };
  if (path.endsWith('/walls') && method === 'post') {
    if (held.failing) throw Object.assign(new Error('disk full'), { status: 500 });
    return { name: 'North', title: 'North', revision: 2 };
  }
  if (path.endsWith('/walls')) return [{ name: 'North', title: 'North', view: 'people', cards: 1, units: 0, family: 0, updated_at: null, thumb: null }];
  if (path.endsWith('/walls/North')) {
    const spec = emptySpec();
    if (!held.bare) spec.people.cards = { p1: { x: 0, y: 0 } };
    return { name: 'North', title: 'North', revision: 1, spec };
  }
  if (path.endsWith('/catalog/summary')) return { by_type: {} };
  const [, id] = path.match(/^\/api\/cases\/(c\d)$/) ?? [];
  return id ? { id, name: id } : {};
};
vi.mock('../lib/api.js', () => ({ api: Object.fromEntries(['get', 'post', 'patch', 'put', 'del'].map((method) => [method, (path, body) => answer(method, path, body)])), ApiError: Error }));
let drawn;
vi.mock('../lib/wall/picture.js', () => ({ wallPicture: vi.fn(), wallThumb: vi.fn(() => drawn) }));

const { emptySpec } = await import('../lib/wall/spec.js');
const { createWall } = await import('../lib/wall/state.svelte.js');
const { anyUnsaved } = await import('../lib/backButton.js');
const { caseState, openCase, uiState } = await import('../lib/state.svelte.js');
const { default: Wall } = await import('./Wall.svelte');

let app;
let store;
const settle = async () => {
  for (let i = 0; i < 8; i += 1) {
    await new Promise((done) => setTimeout(done));
    await tick();
    flushSync();
  }
};
const pressed = async (label) => {
  document.querySelector(`button[aria-label="${label}"], button[title="${label}"]`).click();
  await settle();
};

beforeEach(async () => {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1200);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(700);
  sessionStorage.clear();
  drawn = Promise.resolve(new Blob(['png']));
  Object.assign(held, { calls: [], failing: false, made: {}, gate: null, bare: false });
  uiState.toasts = [];
  uiState.tool = 'wall';
  caseState.current = { id: 'c1', name: 'c1' };
  store = createWall();
  app = mount(Wall, { target: document.body, props: { store } });
  await settle();
  await store.open('North');
  await settle();
});
afterEach(async () => {
  held.failing = false;
  await unmount(app);
  document.body.innerHTML = '';
  caseState.current = null;
  vi.restoreAllMocks();
});
const nudged = () => store.edit('Moved a card', (spec) => { spec.people.cards.p1.x += 8; });

it('files the picture of a wall in the case it was drawn in, when another is opened before it is done', async () => {
  let done;
  drawn = new Promise((ready) => (done = ready));
  await pressed('Back to the walls of this case');
  caseState.current = { id: 'c2', name: 'c2' };
  await settle();
  expect(store.state.caseId).toBe('c2');
  done(new Blob(['png']));
  await settle();
  expect(held.calls.filter(([method]) => method === 'put').map(([, path]) => path)).toEqual(['/api/cases/c1/walls/North/thumb']);
});

it('stays on a wall that cannot be saved, and has the page ask before it goes', async () => {
  expect(anyUnsaved()).toBe(false);
  held.failing = true;
  await nudged();
  await pressed('Back to the walls of this case');
  expect([store.state.name, store.state.spec.people.cards.p1.x, anyUnsaved()]).toEqual(['North', 8, true]);
  expect(uiState.toasts.map((one) => one.message)).toContain('The wall could not be saved, so it stays open.');
  held.failing = false;
  await pressed('Back to the walls of this case');
  expect([store.state.name, anyUnsaved()]).toEqual([null, false]);
});

it('keeps the case open when the wall turns out not to be saved as it is left, and lets go once that was said', async () => {
  held.failing = true;
  await nudged();
  expect(await openCase('c2')).toBe(false);
  expect([caseState.current.id, store.state.name]).toEqual(['c1', 'North']);
  expect(uiState.toasts.at(-1).message).toBe('The wall could not be saved, so its case stays open.');
  // asked again, the app has said what would be lost (CaseChangeGuard)
  expect(await openCase('c2')).toBe(true);
  await settle();
  expect([store.state.caseId, store.state.name]).toEqual(['c2', null]);
});

it('files the names entered one after the other in the box of an empty wall, and keeps the one being typed', async () => {
  held.bare = true;
  await store.open('North');
  await settle();
  [...document.querySelectorAll('button')].find((one) => one.textContent.includes('Create a person')).click();
  await settle();
  let land;
  held.gate = new Promise((done) => (land = done));
  const field = () => document.querySelector('[role="dialog"] input[aria-label="Name"]');
  const write = (words) => { field().value = words; field().dispatchEvent(new Event('input', { bubbles: true })); };
  for (const words of ['Ilse Corvane', 'Oren Falk']) {
    write(words);
    field().dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
    await settle();
  }
  write('Til');
  await settle();
  land();
  await settle();
  await settle();
  expect(Object.values(held.made).map((one) => one.label)).toEqual(['Ilse Corvane', 'Oren Falk']);
  expect([field().value, document.activeElement === field()]).toEqual(['Til', true]);
});

it('puts a name filed as its wall is left on that wall, with nothing said of it', async () => {
  let land;
  held.gate = new Promise((done) => (land = done));
  [...document.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Person').click();
  await settle();
  const field = document.querySelector('[role="dialog"] input[aria-label="Name"]');
  field.value = 'Orla Venn';
  field.dispatchEvent(new Event('input', { bubbles: true }));
  await new Promise((done) => setTimeout(done, 200));
  await settle();
  field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true, cancelable: true }));
  await vi.waitFor(() => expect(held.calls.some(([method, path]) => method === 'post' && path.endsWith('/entities'))).toBe(true));
  const left = store.leave();
  land();
  await left;
  await settle();
  expect(Object.values(held.made).map((one) => one.label)).toEqual(['Orla Venn']);
  expect(uiState.toasts.map((one) => one.message)).toEqual([]);
  const [id] = Object.keys(held.made);
  expect(held.calls.findLast(([method, path]) => method === 'post' && path.endsWith('/walls'))?.[2].spec.people.cards).toHaveProperty(id);
});

it('takes what a wall opened from elsewhere was to show to no other wall', async () => {
  uiState.openWall = { name: 'North', day: '2026-02-01' };
  await settle();
  expect(store.state.spec.day).toBe('2026-02-01');
  held.calls.length = 0;
  const open = store.open;
  store.open = async () => false; // another was asked for meanwhile
  uiState.openWall = { name: 'South', day: '2026-03-01' };
  await settle();
  store.open = open;
  expect([store.state.name, store.state.spec.day]).toEqual(['North', '2026-02-01']);
});
