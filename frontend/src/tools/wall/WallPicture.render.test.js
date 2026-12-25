// @vitest-environment happy-dom
/** The dialog of a wall's picture: nothing leaves but the page on screen, drawn as it was last asked. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { readFacts } from '../../lib/wall/day.js';
import { emptySpec } from '../../lib/wall/spec.js';

/** What the case answers of the words to hide, when a test lets it. */
let hiding;
const post = vi.fn(async (_path, body) => {
  await hiding;
  return { words: body.words.map((text) => text.replaceAll('Radko Vescar', '•••')), places: [], ties: [], shared: [], photos: [] };
});
const written = vi.fn(async (_caseId, page) => ({ file: page.filename, path: '/x' }));
vi.mock('../../lib/api.js', () => ({ api: { post, get: vi.fn(async () => ({})) } }));
vi.mock('../../lib/plateExport.js', async (actual) => ({ ...(await actual()), writePlate: written, copyPlateImage: vi.fn() }));
vi.mock('../../lib/exportDest.js', () => ({ destinationLabel: () => 'exports', readDestinations: async () => ({ views: '/x' }) }));
vi.mock('../../lib/supportAsk.svelte.js', () => ({ workDone: vi.fn() }));
const { pinNote } = await import('../../lib/notes/putInNote.svelte.js');
const { default: WallPicture } = await import('./WallPicture.svelte');

const ENTITIES = { radko: { id: 'radko', type: 'person', label: 'Radko Vescar', attrs: {}, status: 'confirmed', picture: null } };
const DRAWING = { box: { x: 0, y: 0, w: 120, h: 150 }, zones: [], edges: [], cards: [{ id: 'radko', kind: 'person', x: 0, y: 0, w: 120, h: 150, folded: false }] };

let app;
let unpin = () => {};
const settle = async () => {
  for (let i = 0; i < 6; i += 1) await new Promise((done) => setTimeout(done));
  flushSync();
};
const button = (words) => [...document.querySelectorAll('footer button')].find((one) => one.textContent.includes(words));
const outs = () => ['Copy', 'Put', 'Save the file'].map((words) => button(words).disabled);
const box = (words) => [...document.querySelectorAll('.keep')].find((one) => one.textContent.includes(words)).querySelector('input');

beforeEach(async () => {
  hiding = Promise.resolve();
  written.mockClear();
  const scene = { entities: ENTITIES, links: [], statements: [], sources: {} };
  const wall = { facts: readFacts(scene), day: 20_000, nameOf: (id) => ENTITIES[id].label, state: { caseId: 'c1', title: 'About Radko Vescar', spec: emptySpec(), scene } };
  unpin = pinNote({ caseId: 'c1', noteId: 'n1', title: 'Port strike', editor: {} });
  app = mount(WallPicture, { target: document.body, props: { wall, canvas: { drawing: () => DRAWING, visible: () => null } } });
  await settle();
});
afterEach(async () => { await unmount(app); unpin(); document.body.innerHTML = ''; });

describe('the picture of a wall', () => {
  it('lets nothing out while what is on screen is not what was last asked', async () => {
    expect(outs()).toEqual([false, false, false]);
    let answered;
    hiding = new Promise((done) => { answered = done; });
    box('Names of people').click();
    flushSync();
    // the page with the names is still the one on screen
    expect(outs()).toEqual([true, true, true]);
    button('Save the file').click();
    await settle();
    expect(written).not.toHaveBeenCalled();
    answered();
    await settle();
    expect(outs()).toEqual([false, false, false]);
    button('Save the file').click();
    await settle();
    const [, page] = written.mock.calls[0];
    expect(`${page.svg} ${page.filename}`).not.toContain('Vescar');
    expect(page.filename).toContain('Names and homes hidden');
  });

  it('lets nothing out when it could not be drawn again', async () => {
    hiding = Promise.reject(new Error('Azimut is not running'));
    hiding.catch(() => {});
    box('Homes').click();
    await settle();
    expect(document.querySelector('[role="alert"]').textContent).toContain('Azimut is not running');
    expect(outs()).toEqual([true, true, true]);
    hiding = Promise.resolve();
    box('Homes').click();
    await settle();
    expect(outs()).toEqual([false, false, false]);
  });

  it('is drawn once for a title being typed, and lets nothing out meanwhile', async () => {
    box('Names of people').click();
    await settle();
    post.mockClear();
    const field = document.querySelector('.named input');
    for (const words of ['A', 'Ab', 'Abo', 'About them']) {
      field.value = words;
      field.dispatchEvent(new Event('input', { bubbles: true }));
      flushSync();
      expect(outs()).toEqual([true, true, true]);
    }
    await new Promise((done) => setTimeout(done, 260));
    await settle();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.calls[0][1].words).toContain('About them');
    expect(outs()).toEqual([false, false, false]);
  });

  it('says what it cannot hide once something is to be hidden', async () => {
    expect(document.body.textContent).not.toContain('is not found');
    box('Homes').click();
    await settle();
    expect(document.querySelector('.how').textContent).toContain('A name or an address written on a photo, spelled another way or with another ending, is not found.');
  });
});
