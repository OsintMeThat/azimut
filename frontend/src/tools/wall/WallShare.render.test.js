// @vitest-environment happy-dom
/**
 * Share, mounted: what leaves is listed before it does, a file brought in is compared before it
 * enters, and nothing is written while a line is still to be decided.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { emptySpec } from '../../lib/wall/spec.js';

const post = vi.fn();
const get = vi.fn(async () => ({ items: [], export_dirs: { views: '' } }));
const toast = vi.fn();
vi.mock('../../lib/api.js', () => ({ api: { get, post, put: vi.fn(), del: vi.fn() } }));
vi.mock('../../lib/state.svelte.js', () => ({ toast, reloadCaseSoon: vi.fn(), caseState: { current: { id: 'c1' } }, uiState: {} }));
vi.mock('../../lib/supportAsk.svelte.js', () => ({ workDone: vi.fn() }));
const { default: WallShare } = await import('./WallShare.svelte');

const side = (text) => ({ text, when: null, confidence: null, sources: [] });
const line = (id, state, more = {}) => ({
  id, state, kind: 'fact', title: id, text: '', why: '', unsure: false, needs: [], when: null, yours: null, theirs: side(''),
  choices: ['add', 'leave'], pick: state === 'new' ? 'add' : null, ...more,
});
const CLASH = line('fact:s0', 'clash', {
  title: 'Where 3rd Battalion belongs', choices: ['mine', 'theirs', 'both'], yours: side('12th Brigade'), theirs: side('41st Brigade'),
});
const BORN = line('field:r:born', 'clash', {
  kind: 'field', title: 'When Radko Vescar was born', choices: ['mine', 'theirs'], text: 'The other one is kept in the note', yours: side('1981'), theirs: side('1979'),
});
const OREN = line('thing:o', 'new', { kind: 'thing', type: 'person', thing: 'o', title: 'Oren Falk' });
const LEADS = line('fact:s1', 'new', { title: 'Oren Falk leads 3rd Battalion', needs: ['o'] });
const UNSURE = line('thing:r', 'same', {
  kind: 'thing', type: 'person', thing: 'r', title: 'R. Vescar', why: 'Same surname, first names that agree', unsure: true,
  ours: { id: 'e1', label: 'Radko Vescar' }, choices: [],
});
const plan = (lines, more = {}) => ({
  format: 'wall', file: 'North.azimut-wall', title: 'Front north', sender: 'North desk', word: '', table: null, digest: 'd1',
  lines, layout: true, view: 'orbat', left: [], ...more,
});
const TOLD = {
  file: 'North.azimut-wall', bytes: 2048, loses: '', table: null, left: [{ what: 'private notes', count: 2 }],
  inside: [{ count: 2, what: 'people', names: ['Radko Vescar', 'Oren Falk'] }, { count: 1, what: 'tie', names: [] }],
};
const LANDED = {
  layout: {
    view: 'orbat', day: null, cards: {}, place: [], groups: [], free: [], lines: [], roots: [], loose: [], sides: {}, folds: {}, order: {}, family: [],
  },
  receipt: {}, counts: { things: 1, facts: 2, matched: 1 }, skipped: [],
};

let live = null;
let wall;
let target;

function open(props = {}, name = 'North') {
  const spec = emptySpec('orbat');
  wall = {
    state: { caseId: 'c1', name, title: 'Front north', spec, scene: { entities: { a: { type: 'person' }, b: { type: 'organization' } } } },
    day: 20_000,
    retrySave: vi.fn(async () => {}),
    undo: vi.fn(),
    open: vi.fn(async () => {}),
    remove: vi.fn(async () => {}),
    create: vi.fn(async () => 'Brought in'),
    together: (_label, go) => go(),
    act: async (_label, go) => (await go({ walls: '/api/cases/c1/walls' })).value,
    edit: async (_label, change) => change(spec),
  };
  target = document.createElement('div');
  document.body.append(target);
  live = mount(WallShare, { target, props: { wall, onclose: vi.fn(), ...props } });
  flushSync();
}
async function settle() {
  for (let i = 0; i < 8; i++) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
}
const all = (selector) => [...document.querySelectorAll(selector)];
const button = (label) => all('button').find((one) => one.textContent.trim().startsWith(label));
const last = () => all('footer button').at(-1);
const text = () => document.querySelector('[role="dialog"]').textContent;
async function press(target_) { target_.click(); await settle(); }
async function bring(file = new File(['x'], 'North.azimut-wall')) {
  const input = document.querySelector('input[type="file"]');
  Object.defineProperty(input, 'files', { value: [file], configurable: true });
  input.dispatchEvent(new Event('change', { bubbles: true }));
  await settle();
}
const sentAt = (end) => post.mock.calls.filter(([path]) => path.endsWith(end)).at(-1)?.[1];
const askedAt = (end) => JSON.parse(sentAt(end).get('asked'));

/** The server's answers, by the end of the path. */
function answers(more = {}) {
  const held = { '/send/preview': TOLD, '/send': { file: 'North.azimut-wall', path: '/tmp/x', bytes: 2048 }, '/bring/plan': plan([CLASH, OREN, LEADS, UNSURE]), '/bring': LANDED, ...more };
  post.mockImplementation(async (path) => {
    const end = Object.keys(held).filter((one) => path.endsWith(one)).sort((a, b) => b.length - a.length)[0];
    if (held[end] instanceof Error) throw held[end];
    return held[end];
  });
}

beforeEach(() => {
  localStorage.clear();
  post.mockReset();
  toast.mockReset();
  answers();
});
afterEach(() => { unmount(live); target.remove(); });

describe('sending a wall', () => {
  it('lists what leaves and what is kept back, before it is written', async () => {
    open();
    await settle();
    expect(text()).toContain('2 people');
    expect(text()).toContain('private notes (2)');
    expect(post.mock.calls.every(([path]) => path.endsWith('/send/preview'))).toBe(true);
    expect(sentAt('/send/preview')).toEqual({ format: 'wall', version: '5.5.1', keep: { identifiers: true, homes: true, notes: true, births: true, sources: false } });
  });

  it('lists again when something more is kept back', async () => {
    open();
    await settle();
    await press(all('.keep input').at(-1));
    expect(sentAt('/send/preview').keep.sources).toBe(true);
  });

  it('writes the file on a press, with the sender it is from', async () => {
    open();
    await settle();
    const from = document.querySelector('.words input');
    from.value = ' North desk ';
    from.dispatchEvent(new Event('input', { bubbles: true }));
    await press(button('Save the file'));
    expect(sentAt('/send')).toMatchObject({ format: 'wall', sender: 'North desk' });
    expect(toast.mock.calls[0][0]).toContain('North.azimut-wall saved');
  });

  it('shows a table as it will be written', async () => {
    open();
    await settle();
    answers({ '/send/preview': { ...TOLD, file: 'North units.csv', inside: [], loses: 'No sources.', table: { columns: ['Name'], rows: [['3rd Battalion']], total: 1 } } });
    await press(button('Units'));
    expect(document.querySelector('td').textContent).toBe('3rd Battalion');
    expect(text()).toContain('No sources.');
  });
});

describe('bringing one in', () => {
  it('writes nothing while a line is to be decided', async () => {
    open({ start: 'bring' });
    await bring();
    expect(text()).toContain('2 to decide');
    expect(last().disabled).toBe(true);
    expect(post).toHaveBeenCalledTimes(1);
  });

  it('asks again with a match made by hand', async () => {
    open({ start: 'bring' });
    await bring();
    await press(button('It is Radko Vescar'));
    expect(askedAt('/bring/plan').matches).toEqual({ r: 'e1' });
    await press(button('Somebody else'));
    expect(askedAt('/bring/plan').matches).toEqual({ r: null });
  });

  it('leaves out what is left out, and what needs it', async () => {
    open({ start: 'bring' });
    await bring();
    await press(document.querySelector('input[aria-label="Add Oren Falk"]'));
    expect(text()).toContain('Left out with Oren Falk');
  });

  it('brings in what was decided', async () => {
    answers({ '/bring/plan': plan([CLASH, OREN, LEADS]) });
    open({ start: 'bring' });
    await bring();
    await press(all('.side').find((one) => one.textContent.includes('Keep both')));
    expect(text()).toContain('3 lines to bring in');
    await press(last());
    expect(askedAt('/walls/bring')).toMatchObject({ digest: 'd1', sender: 'North desk', choices: { 'fact:s0': 'both' } });
    // the wall was bare, so what came is on it
    expect(wall.create).not.toHaveBeenCalled();
    expect(toast.mock.calls.at(-1)[3].label).toBe('Undo');
  });

  it('puts on the wall a file the case holds all of', async () => {
    const held = line('thing:r', 'same', { kind: 'thing', type: 'person', thing: 'r', title: 'Radko Vescar', why: 'Same name', ours: { id: 'e1', label: 'Radko Vescar' }, choices: [] });
    answers({ '/bring/plan': plan([held]), '/bring': { ...LANDED, counts: { things: 0, facts: 0, matched: 1 } } });
    open({ start: 'bring' });
    await bring();
    expect([text().includes('Nothing new to bring in'), last().textContent]).toEqual([true, 'Put on the wall']);
    await press(last());
    expect(toast.mock.calls.at(-1)[0]).toBe('On the wall, with nothing new for the case');
  });

  it('says where the other date of a birth goes, and offers no two of them', async () => {
    answers({ '/bring/plan': plan([BORN]) });
    open({ start: 'bring' });
    await bring();
    expect(text()).toContain('The other one is kept in the note');
    expect(all('.side')).toHaveLength(2);
  });

  it('makes its own wall from the list of walls, and takes it back when nothing came in', async () => {
    answers({ '/bring/plan': plan([OREN, LEADS]), '/bring': Object.assign(new Error('the case changed since'), { status: 409 }) });
    open({}, null);
    await bring();
    await press(last());
    expect(wall.create).toHaveBeenCalledWith({ title: 'Front north', view: 'orbat' });
    expect(wall.remove).toHaveBeenCalledWith('Brought in');
    expect(post.mock.calls.filter(([path]) => path.endsWith('/bring/plan'))).toHaveLength(2);
  });

  it('has the columns of a table said before it is compared', async () => {
    const table = {
      kind: 'units', columns: [{ name: 'Who', role: 'name' }, { name: 'Under', role: '' }],
      roles: [{ id: 'name', label: 'Name' }, { id: 'parent', label: 'Part of' }],
      rows: [['3rd Battalion', '41st Brigade']], total: 1, encoding: 'utf-8', encodings: [{ id: 'utf-8', label: 'Unicode' }],
    };
    answers({ '/bring/plan': plan([CLASH, OREN], { format: 'units', table }) });
    open({ start: 'bring' });
    await bring(new File(['x'], 'a.csv'));
    const [, under] = all('th select');
    under.value = 'parent';
    under.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(askedAt('/bring/plan')).toMatchObject({ kind: 'units', roles: ['name', 'parent'] });
    await press(button('Compare with the case'));
    expect(text()).toContain('They disagree');
  });

  it('says why a file could not be read', async () => {
    answers({ '/bring/plan': new Error('this file cannot be opened') });
    open({ start: 'bring' });
    await bring();
    expect(document.querySelector('[role="alert"]').textContent).toBe('this file cannot be opened');
  });
});
