// @vitest-environment happy-dom
import { flushSync, mount, tick, unmount } from 'svelte';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

/** The case as the wall's routes answer for it: the whole of it is the scene. */
const held = { catalog: [] };
let count = 0;
const answer = async (method, path, body) => {
  const short = path.replace('/api/cases/c1', '');
  held.calls.push([method, short, body]);
  if (short.endsWith('/walls/scene')) return { sources: {}, outside: {}, ...structuredClone(held.scene) };
  if (short === '/walls' && method === 'post') return { name: 'North', title: 'North', revision: 2 };
  if (short === '/walls/North') return held.saved;
  if (short === '/entities' && method === 'post') return (held.scene.entities[`new${++count}`] = { id: `new${count}`, attrs: {}, status: 'confirmed', picture: null, ...body });
  if (short === '/links' && method === 'post') {
    const link = { id: `lnk${++count}`, type: body.type, from: body.from_id, to: body.to_id, nature: null, confidence: null, status: 'confirmed' };
    held.scene.links.push(link);
    return link;
  }
  if (short.includes('/images')) {
    if (method === 'post') held.pictures.push({ id: body?.media_ids?.[0] ?? 'upload', primary: !held.pictures.length });
    return { images: structuredClone(held.pictures) };
  }
  if (method === 'patch') return Object.assign(held.scene.links.find((link) => short.endsWith(link.id)) ?? {}, body);
  if (short.includes('/catalog/entities')) return { items: held.catalog.filter((row) => short.includes(row.type)) };
  if (method === 'del') {
    held.scene.links = held.scene.links.filter((link) => !short.endsWith(link.id));
    return { trash: 'g1' };
  }
  return short.includes('-types') ? [] : {};
};
vi.mock('../../lib/api.js', () => ({ api: Object.fromEntries(['get', 'post', 'patch', 'put', 'del'].map((method) => [method, (path, body) => answer(method, path, body)])), ApiError: Error }));

const { createWall } = await import('../../lib/wall/state.svelte.js');
const { emptySpec } = await import('../../lib/wall/spec.js');
const { uiState } = await import('../../lib/state.svelte.js');
const { orbatCase } = await import('../../lib/wall/orbat.fixture.js');
const { default: Orbat } = await import('./Orbat.svelte');
const { default: Family } = await import('./Family.svelte');
const { default: MakeBar } = await import('./make/MakeBar.svelte');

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
async function show(sample, Reading, spec = sample.spec) {
  held.scene = sample.scene;
  held.catalog = Object.values(sample.scene.entities);
  held.saved = { name: 'North', title: 'North', revision: 1, spec };
  wall = createWall();
  wall.state.caseId = 'c1';
  await wall.open('North');
  uiState.tool = 'wall';
  uiState.toasts.length = 0;
  apps.push(mount(Reading, { target: document.body, props: { wall, oncanvas: (answers) => (canvas = answers) } }));
  await settle();
  apps.push(mount(MakeBar, { target: document.body, props: { canvas } }));
  await settle();
  held.calls = [];
}
const wrote = (path) => held.calls.filter(([method, at]) => method === 'post' && at === path).map(([, , body]) => body);
const card = (name) => [...document.querySelectorAll('[data-card]')].find((one) => one.getAttribute('aria-label').startsWith(name));
const button = (name) => [...document.querySelectorAll('button')].find((one) => (one.getAttribute('aria-label') ?? one.textContent.trim()) === name);
const press = (words) => [...document.querySelectorAll('button')].find((one) => one.textContent.trim().startsWith(words)).click();
const bar = (name) => [...document.querySelectorAll('.makes button')].find((one) => one.textContent.trim() === name);
const make = () => document.querySelector('.make');
const title = () => make()?.querySelector('h2').textContent;
const name = () => document.querySelector('.make .name');
const where = () => (make()?.querySelector('.where') ? `${make().querySelector('.where > span').textContent} ${make().querySelector('.target b').textContent}` : null);
const items = () => [...document.querySelectorAll('[role="menuitem"]')];
const choose = (words) => items().find((one) => one.textContent.includes(words)).click();
const keyOn = (node, key) => node.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }));
const type = (field, text) => { field.value = text; field.dispatchEvent(new Event('input', { bubbles: true })); flushSync(); };
const enter = (text) => { type(name(), text); keyOn(name(), 'Enter'); };
const ground = () => document.querySelector('[role="application"]');
const mouse = (kind, node, [x, y] = [200, 200], more = {}) => node.dispatchEvent(Object.assign(new MouseEvent(kind, { bubbles: true, cancelable: true, clientX: x, clientY: y }), more));

/** A point of the window by where it is on a card, a note or a zone, `across` and `down` it. */
function over(id, across = 0.5, down = 0.5) {
  const { cards, zones } = canvas.drawing();
  const box = cards.find((one) => one.id === id) ?? zones.find((one) => one.id === id);
  const [, x, y, k] = /translate\((-?[\d.]+)px, (-?[\d.]+)px\) scale\(([\d.]+)\)/.exec(document.querySelector('.world').style.transform).map(Number);
  return [x + (box.x + box.w * across) * k, y + (box.y + box.h * down) * k];
}
const pointer = (kind, [x, y], node = window) => node.dispatchEvent(new PointerEvent(kind, { bubbles: true, cancelable: true, button: 0, clientX: x, clientY: y }));
/** Carry something by a point of it to another, and answer what is said at the pointer there. */
async function carry(node, from, to) {
  pointer('pointerdown', from, node);
  pointer('pointermove', [(from[0] + to[0]) / 2 + 9, (from[1] + to[1]) / 2]);
  pointer('pointermove', to);
  await settle();
  const said = document.querySelector('.says')?.textContent ?? null;
  pointer('pointerup', to);
  node.click();
  await settle();
  return said;
}
/** Open ground, clear of the edges the wall comes along at. */
const NOWHERE = [700, 740];

beforeEach(() => {
  held.calls = [];
  held.pictures = [];
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(1400);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(800);
  document.elementFromPoint = () => ground();
});
afterEach(async () => {
  for (const app of apps) await unmount(app);
  apps = [];
  document.body.innerHTML = '';
  delete document.elementFromPoint;
  vi.restoreAllMocks();
});

const army = (said = [], options = {}) => orbatCase({
  army: [null, null, 'Orsenian Army'], b41: ['army', 'brigade', '41st Brigade'], b12: ['army', 'brigade', '12th Brigade'],
  n1: ['b41', 'battalion', '1st Battalion'], n2: ['b41', 'battalion', '2nd Battalion'], guard: [null, null, 'Kolm Guard'], g1: ['guard', 'brigade', '1st Assault Brigade'],
}, said, { orbat: { roots: ['army', 'guard'], sides: { army: 'friend' } }, ...options });

describe('the bar that puts things on the wall', () => {
  it('has a button for each thing the reading can make, and opens its box', async () => {
    await show(army(), Orbat);
    expect([...document.querySelectorAll('.makes button')].map((one) => one.textContent.trim())).toEqual(['Force', 'Unit', 'Note', 'Paste a list']);
    bar('Unit').click();
    await settle();
    // two forces and none picked: it is asked on the wall
    expect(make().textContent).toContain('Under whom?');
    expect(bar('Unit').getAttribute('aria-pressed')).toBe('true');
    bar('Force').click();
    await settle();
    expect(title()).toBe('New force');
  });

  it('puts a unit under the card picked, and says so beside it', async () => {
    await show(army(), Orbat);
    card('12th Brigade').click();
    await settle();
    expect(document.querySelector('.whom').textContent).toBe('Under 12th Brigade');
    bar('Unit').click();
    await settle();
    expect(where()).toBe('Under 12th Brigade');
  });

  it('is dragged onto a card, a force or the ground, and says where it goes', async () => {
    await show(army(), Orbat);
    expect(await carry(bar('Unit'), [40, 20], over('n1'))).toBe('Under 1st Battalion');
    expect(where()).toBe('Under 1st Battalion');
    expect(await carry(bar('Unit'), [40, 20], over('guard', 0.5, 0.04))).toBe('Under Kolm Guard');
    expect(where()).toBe('Under Kolm Guard');
    expect(await carry(bar('Force'), [40, 20], NOWHERE)).toBe('A force of its own');
    expect(title()).toBe('New force');
    // over the bars it is put nowhere
    make().querySelector('.off').click();
    await settle();
    document.elementFromPoint = () => bar('Unit');
    expect(await carry(bar('Unit'), [40, 20], [90, 20])).toBe(null);
    expect(make()).toBe(null);
  });
});

describe('the box that creates', () => {
  it('reads the size and the kind off the name, and lets either be changed', async () => {
    await show(army(), Orbat);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    const on = () => [...make().querySelectorAll('[aria-pressed="true"]')].map((one) => one.title || one.textContent.trim());
    type(name(), '54th Mechanized Brigade');
    expect(on()).toEqual(['Mechanized infantry', 'Brigade']);
    press('Regiment');
    make().querySelector('[title="Mechanized infantry"]').click();
    await settle();
    expect(on()).toEqual(['Regiment']);
    keyOn(name(), 'Enter');
    await settle();
    expect(wrote('/entities')).toMatchObject([{ label: '54th Mechanized Brigade', attrs: { echelon: 'regiment' } }]);
    expect(wrote('/entities')[0].attrs).not.toHaveProperty('arm');
    // the next one is read afresh
    type(name(), '3rd Tank Battalion');
    expect(on()).toEqual([expect.stringContaining('Armour'), 'Battalion']);
  });

  it('asks whether it is one of the case when the name looks like it, and lists the others at the foot', async () => {
    const sample = army();
    sample.scene.entities.far = { id: 'far', type: 'organization', label: 'Tarsk Corps', attrs: {}, status: 'confirmed', picture: null };
    await show(sample, Orbat);
    button('Add a unit under it: 12th Brigade').click();
    await settle();
    expect(make().querySelector('.near')).toBe(null);
    type(name(), 'tarsk');
    await settle();
    expect(make().querySelector('.near').textContent).toContain('Is it this one?');
    type(name(), '');
    press('Take one the case already has (1)');
    await settle();
    make().querySelector('.holds .held').click();
    await settle();
    expect(wrote('/entities')).toEqual([]);
    expect(wrote('/links')).toMatchObject([{ from_id: 'far', to_id: 'b12', type: 'part-of' }]);
  });

  it('is filled by a list pasted on the wall, read before it is filed', async () => {
    await show(orbatCase({}, []), Orbat, emptySpec('orbat'));
    const text = 'Kolm Guard\n  1st Assault Brigade';
    const clipboardData = { getData: (kind) => (kind.startsWith('text/plain') || kind === 'text' ? text : ''), items: [], files: [], types: ['text/plain'] };
    window.dispatchEvent(Object.assign(new Event('paste', { bubbles: true, cancelable: true }), { clipboardData }));
    await settle();
    expect(make()?.querySelector('textarea').value).toBe(text);
    expect(wrote('/entities')).toEqual([]);
    expect(button('Add 2 units')).toBeTruthy();
  });
});

describe('a name that Find has nowhere', () => {
  it('is in the box that creates, where a unit would go', async () => {
    await show(army(), Orbat);
    card('12th Brigade').click();
    await settle();
    canvas.create('3rd Tank Battalion');
    await settle();
    expect([title(), where(), name().value]).toEqual(['New unit', 'Under 12th Brigade', '3rd Tank Battalion']);
    expect(wrote('/entities')).toEqual([]);
    keyOn(name(), 'Enter');
    await settle();
    expect(wrote('/entities')).toMatchObject([{ label: '3rd Tank Battalion', attrs: { echelon: 'battalion', arm: 'armour' } }]);
    // shut with a name in it, the box opens empty the next time
    canvas.create('Never mind');
    await settle();
    button('Close').click();
    await settle();
    bar('Unit').click();
    await settle();
    expect(name().value).toBe('');
  });

  it('is somebody new in the tree, or a relative while the box asks for one', async () => {
    const sample = orbatCase({}, [{ states: 'partner-of', about: 'edric', joins: 'ilse' }], { people: { edric: 'Edric Falk', ilse: 'Ilse Falk' } });
    sample.spec.family.roots = ['edric'];
    await show(sample, Family);
    canvas.create('Oren Vescar');
    await settle();
    expect([title(), name().value]).toEqual(['New person', 'Oren Vescar']);
    button('Close').click();
    await settle();
    card('Edric Falk').click();
    await settle();
    bar('Child').click();
    await settle();
    canvas.create('Radko Falk');
    await settle();
    expect([title(), where(), name().value]).toEqual(['New child', 'Child of Edric Falk', 'Radko Falk']);
  });
});

describe('the box, turned from a name to a list and back', () => {
  it.each([['Orbat', 'Unit', 'New unit'], ['Family', 'Person', 'New person']])('follows the bar in %s', async (reading, one, says) => {
    await show(army(), reading === 'Orbat' ? Orbat : Family);
    bar('Paste a list').click();
    await settle();
    expect(title()).toBe('Paste a list');
    bar(one).click();
    await settle();
    expect(title()).toBe(says);
    bar('Paste a list').click();
    await settle();
    expect(title()).toBe('Paste a list');
    canvas.create('Halven');
    await settle();
    expect([title(), name().value]).toEqual([says, 'Halven']);
  });
});

describe('a unit in the hand', () => {
  it('goes under the card it is let go on, at once, and offers its date', async () => {
    await show(army(), Orbat);
    expect(await carry(card('2nd Battalion'), over('n2'), over('b12'))).toBe('Under 12th Brigade');
    expect(wrote('/timeline/claims')).toEqual([]);
    expect(canvas.drawing().edges.find((edge) => edge.id === 'n2').from).toBe('b12');
    expect(uiState.toasts.map((one) => [one.message, one.action.map((each) => each.label)])).toEqual([['2nd Battalion is under 12th Brigade now.', ['Since when?', 'Undo']]]);
    expect(wall.state.undos).toHaveLength(1);
    await uiState.toasts[0].action[1].onClick();
    await settle();
    expect(canvas.drawing().edges.find((edge) => edge.id === 'n2').from).toBe('b41');
  });

  it('is a force of its own on open ground, on the side it was on', async () => {
    await show(army(), Orbat);
    expect(await carry(card('12th Brigade'), over('b12'), NOWHERE)).toBe('A force of its own');
    expect(wall.state.spec.orbat.roots).toEqual(['army', 'guard', 'b12']);
    expect(wall.state.spec.orbat.sides.b12).toBe('friend');
  });

  it('waits for its date when the case dates where it stood', async () => {
    await show(army([{ states: 'part-of', about: 'n1', joins: 'b12', when: '2026-03-14' }]), Orbat);
    await carry(card('1st Battalion'), over('n1'), over('b41'));
    expect(document.querySelector('.move').textContent).toContain('1st Battalion under 41st Brigade');
    expect(held.calls.filter(([method, at]) => method !== 'get' && !at.startsWith('/walls'))).toEqual([]);
    expect(uiState.toasts).toHaveLength(0);
  });

  it('changes the order of the forces when one is let go at the edge of another', async () => {
    await show(army(), Orbat);
    const grip = [...document.querySelectorAll('.zone .who')].find((one) => one.textContent.includes('Kolm Guard'));
    expect(await carry(grip, over('guard', 0.3, 0.05), over('army', 0.02, 0.9))).toBe('Here in the order');
    expect(wall.state.spec.orbat.roots).toEqual(['guard', 'army']);
  });
});

describe('the ground of the wall', () => {
  it('makes a force pressed twice, and a unit in the ground of a force', async () => {
    await show(army(), Orbat);
    mouse('dblclick', ground(), NOWHERE);
    await settle();
    expect(title()).toBe('New force');
    mouse('dblclick', ground(), over('guard', 0.5, 0.98));
    await settle();
    expect(where()).toBe('Under Kolm Guard');
  });

  it('offers what can be put there by its menu, and + adds under the card in hand', async () => {
    await show(army(), Orbat);
    mouse('contextmenu', ground(), NOWHERE);
    await settle();
    for (const [i, words] of ['New force', 'New unit', 'New note', 'Paste a list'].entries()) expect(items()[i].textContent).toContain(words);
    choose('New unit');
    await settle();
    expect(make().textContent).toContain('Under whom?');
    keyOn(name(), 'Escape');
    await settle();
    card('12th Brigade').focus();
    keyOn(card('12th Brigade'), '+');
    await settle();
    expect(where()).toBe('Under 12th Brigade');
  });
});

describe('a note', () => {
  const written = (part = 'orbat') => wall.state.spec[part].notes.map(({ text, on }) => [text, on]);
  const write = async (text) => {
    const field = document.querySelector('.wall-note textarea');
    type(field, text);
    field.dispatchEvent(new FocusEvent('blur'));
    await settle();
  };
  it('is written on the card picked, dragged onto another, and deleted by its key', async () => {
    await show(army(), Orbat);
    card('12th Brigade').click();
    await settle();
    bar('Note').click();
    await settle();
    expect(wall.state.spec.orbat.notes).toEqual([]);
    await write('Ask Hedda');
    expect(written()).toEqual([['Ask Hedda', 'b12']]);
    const [{ id }] = wall.state.spec.orbat.notes;
    expect(await carry(card('Note: Ask Hedda'), over(id), over('b41'))).toBe('About 41st Brigade');
    expect(written()).toEqual([['Ask Hedda', 'b41']]);
    expect(await carry(card('Note: Ask Hedda'), over(id), NOWHERE)).toBe('On its own');
    expect(written()).toEqual([['Ask Hedda', null]]);
    keyOn(card('Note: Ask Hedda'), 'Delete');
    await settle();
    expect(written()).toEqual([]);
  });

  it('has a menu of its own', async () => {
    const sample = army();
    sample.spec.orbat.notes = [{ id: 'a', on: 'b12', text: 'Ask Hedda' }];
    await show(sample, Orbat);
    mouse('contextmenu', card('Note: Ask Hedda'));
    await settle();
    expect(items()).toHaveLength(3);
    choose('Not about 12th Brigade');
    await settle();
    expect(written()).toEqual([['Ask Hedda', null]]);
  });

  it('stands by somebody of the family tree, clear of their card', async () => {
    const sample = orbatCase({}, [{ states: 'parent-of', about: 'edric', joins: 'ilse' }], { people: { edric: 'Edric Falk', ilse: 'Ilse Falk' } });
    sample.spec.family.roots = ['edric'];
    await show(sample, Family);
    card('Ilse Falk').click();
    await settle();
    bar('Note').click();
    await settle();
    await write('Two brothers?');
    expect(written('family')).toEqual([['Two brothers?', 'ilse']]);
    const { cards } = canvas.drawing();
    const [note, ilse] = [cards.find((one) => one.kind === 'note'), cards.find((one) => one.id === 'ilse')];
    const [kept] = wall.state.spec.family.notes;
    expect([note.x, note.y]).toEqual([ilse.x + kept.x, ilse.y + kept.y]);
    expect(note.x >= ilse.x + ilse.w || note.y >= ilse.y + ilse.h || note.x + note.w <= ilse.x || note.y + note.h <= ilse.y).toBe(true);
    // nor over the line that says whose child she is
    for (const edge of canvas.drawing().edges) {
      const points = [...edge.path.matchAll(/(-?[\d.]+)[ ,](-?[\d.]+)/g)].map(([, x, y]) => [Number(x), Number(y)]);
      expect(points.some(([x, y]) => x > note.x && x < note.x + note.w && y > note.y && y < note.y + note.h)).toBe(false);
    }
  });
});

describe('a crest', () => {
  const picture = () => new File(['x'], 'eagle.png', { type: 'image/png' });
  const sent = () => held.calls.filter(([method, at]) => method === 'post' && at.includes('/images')).map(([, at]) => at);
  it('is given by dropping a picture on a force or a unit', async () => {
    await show(army(), Orbat);
    const drop = async (point, file) => {
      for (const [kind, files] of [['dragover', []], ['drop', [file]]]) {
        mouse(kind, ground(), point, { dataTransfer: { files, types: ['Files'], items: [] } });
        await settle();
      }
    };
    await drop(over('b41'), picture());
    expect(sent()).toEqual(['/entities/b41/images/upload']);
    expect(wall.undoLabel).toBe('Gave 41st Brigade a crest');
    await drop(over('guard', 0.5, 0.04), new File(['x'], 'list.txt', { type: 'text/plain' }));
    expect(sent()).toHaveLength(1);
    expect(uiState.toasts.at(-1).message).toBe('Only a picture can be a crest.');
  });

  it('is asked for from the head of a force that has none, and from the menu of a unit', async () => {
    const sample = army();
    sample.scene.entities.guard.picture = 'images/guard.png';
    await show(sample, Orbat);
    expect(button('Add the crest of Kolm Guard')).toBeUndefined();
    button('Add the crest of Orsenian Army').click();
    await settle();
    expect(items().map((one) => one.textContent.trim())).toEqual(['From the computer', 'From the case']);
    keyOn(items()[0], 'Escape');
    await settle();
    mouse('contextmenu', card('12th Brigade'));
    await settle();
    choose('Add its crest');
    await settle();
    expect(items()).toHaveLength(2);
  });

  it('comes with a new force', async () => {
    await show(army(), Orbat);
    bar('Force').click();
    await settle();
    const input = make().querySelector('input[type="file"]');
    Object.defineProperty(input, 'files', { value: [picture()] });
    input.dispatchEvent(new Event('change', { bubbles: true }));
    await settle();
    expect(make().querySelector('.crest img')).toBeTruthy();
    press('Hostile');
    enter('Tarsk Corps');
    await settle();
    const made = wall.state.spec.orbat.roots.at(-1);
    expect(sent()).toEqual([`/entities/${made}/images/upload`]);
    expect(wall.state.spec.orbat.sides[made]).toBe('hostile');
    expect(wall.state.undos).toHaveLength(1);
  });
});

describe('somebody of the family tree in the hand', () => {
  it('is tied to whom they are let go on, by where on their card', async () => {
    const sample = orbatCase({}, [{ states: 'parent-of', about: 'edric', joins: 'ilse' }, { states: 'partner-of', about: 'oren', joins: 'radko' }], { people: { edric: 'Edric Falk', ilse: 'Ilse Falk', oren: 'Oren Vescar', radko: 'Radko Vescar' } });
    sample.spec.family.roots = ['edric', 'oren'];
    await show(sample, Family);
    // a child of theirs already
    expect(await carry(card('Ilse Falk'), over('ilse'), over('edric', 0.5, 0.9))).toBe('Drop them on a relative of theirs');
    expect(wrote('/links')).toEqual([]);
    expect(await carry(card('Oren Vescar'), over('oren'), over('ilse', 0.04, 0.6))).toBe('Partner of Ilse Falk');
    expect(wrote('/links')).toMatchObject([{ type: 'partner-of' }]);
    expect(uiState.toasts.at(-1).message).toBe('Oren Vescar is now the partner of Ilse Falk.');
    expect(uiState.toasts.at(-1).action.label).toBe('Undo');
  });
});
