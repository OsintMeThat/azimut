// @vitest-environment happy-dom
/**
 * Share, mounted: what leaves is listed before it does, a file brought in is compared before it
 * enters, and nothing is written while a line is still to be decided.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { PAGE_DRAG } from '../../lib/drag.js';
import { emptySpec } from '../../lib/wall/spec.js';

const post = vi.fn();
const get = vi.fn(async () => ({ items: [], export_dirs: { views: '' } }));
const toast = vi.fn();
const undone = vi.fn();
vi.mock('../../lib/api.js', () => ({ api: { get, post, put: vi.fn(), del: vi.fn() } }));
vi.mock('../../lib/state.svelte.js', () => ({ toast, dismissToast: vi.fn(), reloadCaseSoon: vi.fn(), caseState: { current: { id: 'c1' } }, uiState: {} }));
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
  file: 'North.azimut-wall', title: 'Front north', ended: 0, bytes: 2048, loses: '', table: null, left: [{ what: 'private notes', count: 2 }],
  inside: [{ count: 2, what: 'people', names: ['Radko Vescar', 'Oren Falk'] }, { count: 1, what: 'tie', names: [] }],
};
const LANDED = {
  layout: {
    view: 'orbat', day: null, cards: {}, place: [], groups: [], free: [], lines: [], roots: [], loose: [], sides: {}, folds: {}, order: {}, family: [], pinned: [], beside: [],
  },
  receipt: {}, counts: { things: 1, facts: 2, matched: 1 }, skipped: [],
};

let live = null;
let wall;
let target;

function open(props = {}, name = 'North', sources = {}) {
  const spec = emptySpec('orbat');
  wall = {
    state: { caseId: 'c1', name, title: 'Front north', spec, scene: { entities: { a: { type: 'person' }, b: { type: 'organization' } }, sources } },
    day: 20_000,
    retrySave: vi.fn(async () => {}),
    undoLast: vi.fn(() => undone),
    mark: () => () => wall.state.name !== 'Another',
    open: vi.fn(async () => {}),
    remove: vi.fn(async () => {}),
    create: vi.fn(async () => 'Brought in'),
    together: (_label, go) => go(wall),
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
    expect(sentAt('/send/preview')).toEqual({ format: 'wall', version: '5.5.1', keep: { identifiers: true, homes: true, notes: true, births: true, witnesses: true, sources: false } });
    expect(text()).not.toContain('Names of witnesses');
  });

  it('asks about who told it where somebody did', async () => {
    open({}, 'North', { s: { type: 'person', label: 'Ilen Corin' } });
    await settle();
    const box = all('.keep').find((one) => one.textContent.includes('Names of witnesses')).querySelector('input');
    expect(box.checked).toBe(true);
    await press(box);
    expect(sentAt('/send/preview').keep).toMatchObject({ witnesses: false, sources: false });
  });

  it('asks about them too where only the case cites somebody, and goes on asking once let out', async () => {
    answers({ '/send/preview': { ...TOLD, heard: true } });
    open();
    await settle();
    const box = () => all('.keep').find((one) => one.textContent.includes('Names of witnesses'))?.querySelector('input');
    await press(box());
    expect(sentAt('/send/preview').keep.witnesses).toBe(false);
    expect(box().checked).toBe(false);
  });

  it('says the ends it was given, and the title it leaves with', async () => {
    answers({ '/send/preview': { ...TOLD, title: 'Wall', ended: 3 } });
    open();
    await settle();
    expect(text()).toContain('Ends given for 3 answers the case knows have changed');
    expect(document.querySelector('.pack strong').textContent).toBe('Wall');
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
    expect(text()).toContain('Left out: private notes (2).');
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

  it('keeps the new wall, and its Undo, when the case holds the file and only the wall fails', async () => {
    answers({ '/bring/plan': plan([OREN]), '/bring': { ...LANDED, layout: { ...LANDED.layout, place: ['x1'] } }, '/walls/scene': new Error('The case could not be read') });
    const onclose = vi.fn();
    open({ onclose }, null);
    await bring();
    await press(last());
    expect(wall.create).toHaveBeenCalled();
    expect(wall.remove).not.toHaveBeenCalled();
    expect(toast).toHaveBeenLastCalledWith(expect.stringContaining('Brought in, but not all of it could be put on the wall: The case could not be read'), 'warn', 8000, expect.objectContaining({ label: 'Undo' }));
    toast.mock.calls.at(-1)[3].onClick();
    expect(wall.undoLast).toHaveBeenCalledWith('Brought in North.azimut-wall');
    expect(undone).toHaveBeenCalled();
    expect(onclose).toHaveBeenCalled();
  });

  it('touches no wall opened meanwhile', async () => {
    answers({ '/bring/plan': plan([OREN]) });
    open({}, null);
    await bring();
    const [answered] = [post.getMockImplementation()];
    post.mockImplementation(async (path, body) => {
      if (!path.endsWith('/bring')) return answered(path, body);
      wall.state.name = 'Another';
      throw new Error('that did not work');
    });
    await press(last());
    expect(wall.remove).not.toHaveBeenCalled();
  });

  it('takes a file dropped from outside, never a picture dragged from the page', async () => {
    answers({ '/bring/plan': plan([OREN]) });
    open({ start: 'bring' });
    const drop = async (types) => {
      const event = new Event('drop', { bubbles: true, cancelable: true });
      event.dataTransfer = { types, files: [new File(['x'], 'North.azimut-wall')] };
      document.querySelector('.bring').dispatchEvent(event);
      await settle();
    };
    await drop(['Files', PAGE_DRAG]);
    expect(post).not.toHaveBeenCalled();
    await drop(['Files']);
    expect(sentAt('/bring/plan')).toBeTruthy();
  });

  it('has the columns of a table said before it is compared', async () => {
    const table = {
      kind: 'units', columns: [{ name: 'Who', role: 'name' }, { name: 'Under', role: '' }],
      roles: [{ id: 'name', label: 'Name' }, { id: 'parent', label: 'Part of' }],
      rows: [['3rd Battalion', '41st Brigade']], total: 1, encoding: 'utf-8', encodings: [{ id: 'utf-8', label: 'Any alphabet' }],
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

  it('asks which of the day and the month comes first where the dates do not say it', async () => {
    const table = { kind: 'units', columns: [{ name: 'Name', role: 'name' }, { name: 'Since', role: 'since' }], roles: [{ id: 'name', label: 'Name' }, { id: 'since', label: 'Since' }],
      rows: [['3rd Battalion', '03/04/2026']], total: 1 };
    answers({ '/bring/plan': plan([OREN], { format: 'units', table: { ...table, day_first: null } }) });
    open({ start: 'bring' });
    await bring(new File(['x'], 'a.csv'));
    expect(text()).not.toContain('Dates read as');
    await press(button('Another file'));
    answers({ '/bring/plan': plan([OREN], { format: 'units', table: { ...table, day_first: true } }) });
    await bring(new File(['x'], 'b.csv'));
    const order = all('.reads label').find((label) => label.textContent.includes('Dates read as')).querySelector('select');
    expect([order.value, all('.reads option').map((one) => one.textContent)]).toEqual(['true', expect.arrayContaining(['03/01 = 3 Jan', '03/01 = 1 Mar'])]);
    order.value = 'false';
    order.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(askedAt('/bring/plan')).toMatchObject({ day_first: false });
    await press(button('Compare with the case'));
    await press(last());
    expect(askedAt('/walls/bring')).toMatchObject({ day_first: false });
  });

  const LIST = '41st Mechanized Brigade\n\t1st Battalion\n\t\tA Company\n\t2nd Battalion';
  /** A paste as the browser gives it, on whatever holds the focus. */
  function paste(plain, on = document.body, html = '') {
    const event = new Event('paste', { bubbles: true, cancelable: true });
    event.clipboardData = { files: [], types: ['text/plain'], getData: (type) => (type === 'text/plain' ? plain : type === 'text/html' ? html : '') };
    on.dispatchEvent(event);
    return event;
  }

  it('reads a pasted list, shows it, and compares it like a table', async () => {
    const behind = vi.fn();
    window.addEventListener('paste', behind);
    answers({ '/bring/plan': plan([OREN], { format: 'list', title: '41st Mechanized Brigade, pasted list', view: 'orbat' }) });
    open({ start: 'bring' });
    paste(LIST);
    await settle();
    // the wall behind does not take it as well
    expect(behind).not.toHaveBeenCalled();
    window.removeEventListener('paste', behind);
    expect(document.querySelector('textarea').value).toBe(LIST);
    expect(all('.lines li').map((one) => [one.getAttribute('aria-level'), one.querySelector('.name').textContent])).toEqual([
      ['1', '41st Mechanized Brigade'], ['2', '1st Battalion'], ['3', 'A Company'], ['2', '2nd Battalion'],
    ]);
    expect(post).not.toHaveBeenCalled();
    await press(button('Compare with the case'));
    const sent = JSON.parse(await sentAt('/bring/plan').get('file').text());
    expect(sent).toMatchObject({ format: 'azimut-list', family: false });
    expect(sent.lines.map((one) => [one.label, one.type, one.under])).toEqual([
      ['41st Mechanized Brigade', 'organization', null], ['1st Battalion', 'organization', 0], ['A Company', 'organization', 1], ['2nd Battalion', 'organization', 0],
    ]);
    expect(text()).toContain('1 line to bring in');
    // what was misread is put right in the list itself
    await press(button('The list'));
    expect(document.querySelector('textarea').value).toBe(LIST);
  });

  it('keeps the steps of a list copied from a page', async () => {
    open({ start: 'bring' });
    await press(button('Or paste a list'));
    const box = document.querySelector('textarea');
    paste('1st Battalion\nA Company', box, '<ul><li>1st Battalion<ul><li>A Company</li></ul></li></ul>');
    await settle();
    expect(all('.lines li').map((one) => one.getAttribute('aria-level'))).toEqual(['1', '2']);
  });

  it('says what a list is when the text is none', async () => {
    open({ start: 'bring' });
    paste('Seen at the gate');
    await settle();
    expect(text()).toContain('One name on each line, two at least');
    expect(button('Compare with the case').disabled).toBe(true);
  });

  it('says why a file could not be read', async () => {
    answers({ '/bring/plan': new Error('this file cannot be opened') });
    open({ start: 'bring' });
    await bring();
    expect(document.querySelector('[role="alert"]').textContent).toBe('this file cannot be opened');
  });
});
