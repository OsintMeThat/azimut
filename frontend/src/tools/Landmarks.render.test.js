// @vitest-environment happy-dom
/** Landmarks: the three columns, the four steps lit as they are done, the size said before loading, the keys. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import { caseState, uiState } from '../lib/state.svelte.js';
import Landmarks from './Landmarks.svelte';
import { createLandmarksState, ESTIMATE_MS, POLL_MS, RESCORE_MS } from './landmarks/state.svelte.js';
import * as apiModule from '../lib/api.js';

vi.mock('./landmarks/LandmarksMap.svelte', () => import('./detect/MapSurface.stub.svelte'));
vi.mock('./landmarks/LookCloser.svelte', () => import('./landmarks/LookCloser.stub.svelte'));
// the packs are read from the disk on the app's side: none here, unless a test keeps one
const packs = vi.hoisted(() => ({ kept: false }));
vi.mock('../lib/landmarks/packs.js', async (original) => ({
  ...(await original()),
  packsApi: {
    lookup: vi.fn(async () =>
      packs.kept
        ? { listed: true, packs: [{ id: 'yemen', name: 'Yemen', state: 'kept', megabytes: 44, share: 1, tooBig: false, ageDays: 1, dataDate: '2026-11-30', progress: null, reason: '' }], says: '' }
        : { listed: false, packs: [], says: '' }
    ),
    start: vi.fn(),
    state: vi.fn(),
    cancel: vi.fn(),
    remove: vi.fn(async () => ({ id: 'yemen', name: 'yemen', state: 'none', megabytes: null, freedMb: 44 })),
  },
}));

const AREA = [
  { lat: 48.1, lon: 2.5 },
  { lat: 48.12, lon: 2.5 },
  { lat: 48.12, lon: 2.53 },
  { lat: 48.1, lon: 2.53 },
];

function fakeApi(over = {}) {
  return {
    estimate: vi.fn(async () => ({ tiles: 12, cached: 4, megabytes: 38, too_big: false, reason: '' })),
    prepare: vi.fn(async () => ({ id: 'p1', state: 'running', tiles: 12, done: 0, megabytes: 38, missing: [] })),
    status: vi.fn(async () => ({ state: 'done', done: 12 })),
    cancel: vi.fn(async () => ({})),
    plan: vi.fn(async () => ({ plan: true, of: 1, levels: [{ matched: 4, places: 12 }], spots: [], all_but_one: [], credits: ['© OpenStreetMap contributors'] })),
    pattern: vi.fn(async () => ({ of: 1, levels: [{ matched: 1, against: 0, places: 12 }], spots: [], all_but_one: [] })),
    coverage: vi.fn(async () => ({ tiles: [], says: [] })),
    list: vi.fn(async () => []),
    read: vi.fn(),
    save: vi.fn(async (caseId, name) => ({ name })),
    create: vi.fn(async (caseId, body) => ({ name: body.title })),
    remove: vi.fn(async () => null),
    facts: vi.fn(async () => ({})),
    ...over,
  };
}

let shown = null;
function show(search) {
  shown = mount(Landmarks, { target: document.body, props: { search } });
  flushSync();
  return document.body;
}

const steps = (root) => [...root.querySelectorAll('.lm-step')];
const button = (root, text) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim().startsWith(text));
const settle = async (ms = 1) => {
  await vi.advanceTimersByTimeAsync(ms);
  flushSync();
};

beforeEach(() => {
  vi.useFakeTimers();
  caseState.current = { id: 'c1', name: 'Case' };
  uiState.tool = 'landmarks';
});

afterEach(() => {
  if (shown) unmount(shown);
  shown = null;
  document.body.innerHTML = '';
  caseState.current = null;
  vi.useRealTimers();
});

describe('Landmarks', () => {
  it('switches Meta’s roads off and on for every area, the setting kept before the area is weighed again', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    const put = vi.spyOn(apiModule.api, 'put').mockImplementation(async (path, body) => body);
    try {
      const root = show(state);
      state.setArea(AREA);
      await settle(ESTIMATE_MS);
      const roads = () => button(root, 'Meta');
      expect(roads().getAttribute('aria-pressed')).toBe('true');
      expect(roads().title).toContain('rapideditor.org');
      expect(api.estimate).toHaveBeenCalledTimes(1);
      roads().click();
      await settle();
      expect(put).toHaveBeenCalledWith('/api/settings/prefs', { landmarks_meta_roads: false });
      await settle(ESTIMATE_MS);
      expect([roads().getAttribute('aria-pressed'), api.estimate.mock.calls.length]).toEqual(['false', 2]);
      put.mockRejectedValueOnce(new Error('disk full'));
      roads().click();
      await settle(ESTIMATE_MS);
      expect([roads().getAttribute('aria-pressed'), api.estimate.mock.calls.length]).toEqual(['false', 2]); // not kept: nothing changed
      roads().click();
      await settle();
      expect(roads().getAttribute('aria-pressed')).toBe('true');
    } finally {
      put.mockRestore();
    }
  });

  it('lists its searches again when the case is read again, and keeps the setup on screen', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    show(state);
    state.setArea(AREA);
    await settle();
    expect(api.list).toHaveBeenCalledTimes(1);
    caseState.rev += 1;
    await settle();
    expect(api.list).toHaveBeenCalledTimes(2);
    expect(state.area).toEqual(AREA);
  });

  it('lays out the photo and its plan, the map and four steps, each waiting for what comes before', () => {
    const root = show(createLandmarksState({ api: fakeApi() }));
    expect(root.querySelector('.tool-header h2').textContent).toBe('Landmarks');
    // said beside the title, whatever the search holds
    expect(root.querySelector('.tool-header h2 + .badge').textContent).toBe('Beta');
    // the app names a first save past the names taken, the Trash's too
    expect(root.querySelector('.title-input').getAttribute('placeholder')).toBe('Name (optional)');
    expect(root.querySelector('[aria-label="The photo and its plan"] .lm-photo')).not.toBeNull();
    expect(root.querySelector('[aria-label="The photo and its plan"] .lm-plan')).not.toBeNull();
    expect(root.querySelector('[aria-label="The map and the area"]')).not.toBeNull();
    expect(steps(root).map((step) => step.querySelector('h3').textContent.trim())).toEqual(['1Plan', '2Area', '3Map data', '4Results']);
    expect(root.querySelectorAll('.lm-step.done')).toHaveLength(0);
    expect(steps(root)[0].textContent).toContain('Draw the ground on the sheet as if you flew over it');
    expect(steps(root)[2].textContent).toContain('Draw the area first.');
    expect(steps(root)[3].textContent).toContain('Load the map data, then search for your plan.');
    expect(root.querySelector('[aria-label="Save the search"]').disabled).toBe(true);
    expect(root.querySelector('[aria-label="Save the search"]').getAttribute('title')).toBe('Nothing to keep yet');
  });

  it('says the size before loading the area’s data, and loads it only on the press', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    expect(steps(root)[1].classList.contains('done')).toBe(true);
    expect(steps(root)[2].textContent).toContain('12 tiles, 4 already here.');
    const load = button(root, 'Load map data');
    expect(load.textContent.trim()).toBe('Load map data · 38 MB');
    expect(api.prepare).not.toHaveBeenCalled();
    load.click();
    await settle();
    expect(api.prepare).toHaveBeenCalledTimes(1);
    expect(steps(root)[2].textContent).toContain('Loading · 0 of 12 tiles');
    expect(button(root, 'Stop')).toBeDefined();
    await settle(POLL_MS);
    expect(steps(root)[2].classList.contains('done')).toBe(true);
    expect(steps(root)[2].textContent).toContain('Loaded · 12 tiles');
    expect(steps(root)[2].textContent).not.toContain('seen from space:');
  });

  it('says what the roads seen from space added once the area is loaded', async () => {
    const seen = 'Roads seen from space: +412 km that OpenStreetMap lacks (Meta about 2020, Microsoft 2025).';
    const api = fakeApi({ status: vi.fn(async () => ({ state: 'done', done: 12, seen })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    expect(button(root, 'Meta').getAttribute('aria-pressed')).toBe('true');
    button(root, 'Load map data').click();
    await settle();
    await settle(POLL_MS);
    expect(steps(root)[2].textContent).toContain('Loaded · 12 tiles');
    expect(steps(root)[2].textContent).toContain(seen);
  });

  it('weighs each source and says what a big area read coarser leaves out', async () => {
    const api = fakeApi({
      estimate: vi.fn(async () => ({
        tiles: 900, cached: 0, megabytes: 41, too_big: false, reason: null, detail_zoom: 12,
        lost: { road: 'tracks and service roads', water: 'streams' },
        sources: { openstreetmap: { label: 'OpenStreetMap', tiles: 600, cached: 0, megabytes: 30 }, worldcover: { label: 'ESA WorldCover', tiles: 4, cached: 4, megabytes: 0 }, overture: { label: 'Overture buildings', tiles: 296, cached: 0, megabytes: 11 } },
      })),
    });
    const state = createLandmarksState({ api });
    const shell = show(state);
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    expect(shell.querySelector('.lm-sources').textContent).toBe('OpenStreetMap 30 MB · Overture buildings 11 MB');
    expect(steps(shell)[2].textContent).toContain('A big area, read coarser: tracks and service roads, streams are left out.');
  });

  it('offers to load only what a new clue needs once the area is loaded', async () => {
    const lacks = { kinds: [], reach_m: 15000, tags: [], any: true, megabytes: 12 };
    const api = fakeApi({ estimate: vi.fn(async (area, needs, prepared) => ({ tiles: 12, cached: 4, megabytes: 38, too_big: false, lacks: prepared ? lacks : null })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('tower', { click: { u: 0.4, v: 0.5 } });
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    await settle(ESTIMATE_MS);
    // the estimate names the area loaded, and the clues: what it lacks comes back
    expect(api.estimate.mock.calls.at(-1)[2]).toBe('p1');
    expect(api.estimate.mock.calls.at(-1)[1].clues).toHaveLength(1);
    expect(steps(root)[2].textContent).toContain('The clues now need ground farther out, to 15 km.');
    const more = button(root, 'Load what the new clue needs');
    expect(more.textContent.trim()).toBe('Load what the new clue needs · 12 MB');
    more.click();
    await settle();
    expect(api.prepare).toHaveBeenCalledTimes(2);
  });

  it('speaks of things, not clues, when a pattern needs more than what is loaded', async () => {
    const lacks = { kinds: [], reach_m: 3000, tags: [], any: true, megabytes: 5 };
    const api = fakeApi({ estimate: vi.fn(async (area, needs, prepared) => ({ tiles: 12, cached: 4, megabytes: 38, too_big: false, lacks: prepared ? lacks : null })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setMode('pattern');
    state.addThing('worship');
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    await settle(ESTIMATE_MS);
    expect(steps(root)[2].textContent).toContain('The things now need ground farther out, to 3 km.');
    expect(button(root, 'Load what the new thing needs').textContent.trim()).toBe('Load what the new thing needs · 5 MB');
  });

  it('offers Stop while a search runs a script, and says a script’s eye was cut short', async () => {
    const api = fakeApi({
      plan: vi.fn(() => new Promise(() => {})),
      cancelQueries: vi.fn(async () => ({ stopped: true })),
      features: vi.fn(async () => ({ type: 'FeatureCollection', features: [], count: 5000, truncated: true, note: 'Cut at 5,000 elements.' })),
    });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('tower', { click: { u: 0.4, v: 0.5 }, query: 'nwr[man_made=mast]({{bbox}});out;' });
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    await settle(RESCORE_MS);
    const results = () => steps(root)[3];
    // never on its own: the plan is searched on the press
    expect(api.plan).not.toHaveBeenCalled();
    button(results(), 'Search').click();
    await settle(1);
    expect(results().textContent).toContain('Searching…');
    button(results(), 'Stop').click();
    await settle(1);
    expect(api.cancelQueries).toHaveBeenCalledTimes(1);
    expect(results().textContent).toContain('Stopped');
    state.toggleEye(state.clues[0].id);
    await settle(1);
    const cut = root.querySelector('.lm-clue-cut');
    expect(cut.textContent).toBe('cut');
    expect(cut.getAttribute('title')).toBe('Cut at 5,000 elements.');
  });

  it('lights every step once the plan is searched over the loaded area, shows the results, and offers the search again once it changes', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('worship', { click: { u: 0.4, v: 0.5 } });
    state.addDrawn({ form: 'line', stroke: [[0, 0], [0, 90]] });
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    await settle(RESCORE_MS);
    expect(root.querySelectorAll('.lm-step.done')).toHaveLength(3);
    button(steps(root)[3], 'Search').click();
    await settle(1);
    expect(api.plan).toHaveBeenCalledTimes(1);
    expect(root.querySelectorAll('.lm-step.done')).toHaveLength(4);
    expect(root.querySelector('.lm-result .lr')).not.toBeNull();
    // each thing is listed in the first step, with where it stands
    const rows = [...steps(root)[0].querySelectorAll('.lm-clue-row')].map((row) => row.textContent);
    expect(rows[0]).toMatch(/Worship.*° left/);
    expect(rows[1]).toMatch(/Road.*passes under you/);
    const again = button(steps(root)[3], 'Search again');
    expect(again.disabled).toBe(true);
    state.updateClue('c1', { band: 'near' });
    await settle(RESCORE_MS * 4);
    expect(api.plan).toHaveBeenCalledTimes(1);
    expect(again.disabled).toBe(false);
    expect(steps(root)[3].textContent).toContain('Changed since this search.');
    expect(root.querySelector('.lm-result').classList.contains('stale')).toBe(true);
    expect(root.querySelector('.lm-file').textContent.trim()).toBe('a.jpg');
    expect(root.querySelector('.lm-file').getAttribute('title')).toBe('Read another photo or frame');
  });

  it('lets a fresh search go to a pattern and back, the New button lit by the pattern', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    expect(root.querySelector('[aria-label="New search"]').disabled).toBe(true);
    root.querySelector('[aria-label="Pattern"]').click();
    flushSync();
    expect(state.mode).toBe('pattern');
    expect(root.querySelector('[aria-label="New search"]').disabled).toBe(false);
    expect(button(root, 'Add a photo')).toBeDefined();
    // the steps speak of things, not of a photo
    expect(steps(root)[1].textContent).toContain('where the things may stand');
    expect(steps(root)[3].textContent).toContain('Load the map data to search for the things.');
    root.querySelector('[aria-label="From above"]').click();
    flushSync();
    expect(state.mode).toBe('ground');
    expect(root.querySelector('.lm-photo-empty')).not.toBeNull();
  });

  it('reads the area and the score again once a kept pack is removed', async () => {
    packs.kept = true;
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    const changed = vi.spyOn(state, 'packChanged');
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    button(root, 'Every OpenStreetMap tag').click();
    await settle();
    button(root, 'Remove').click();
    flushSync();
    [...document.querySelectorAll('[role="alertdialog"] button')].find((b) => b.textContent.trim() === 'Remove · 44 MB').click();
    await settle();
    expect(changed).toHaveBeenCalledTimes(1);
    packs.kept = false;
  });

  it('switches a thing off from its row: drawn still, faded, and searched without it at once', async () => {
    const api = fakeApi({
      pattern: vi.fn(async () => ({ of: 2, levels: [{ matched: 2, against: 0, places: 3 }], spots: [], all_but_one: [], worth: [{ id: 'p1', share: 0.11 }, { id: 'p2', share: 0.4 }] })),
    });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setMode('pattern');
    state.addThing('worship');
    state.addThing('tower');
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    await settle(RESCORE_MS);
    expect(api.pattern.mock.calls.at(-1)[0].items.map((item) => item.id)).toEqual(['p1', 'p2']);
    const box = root.querySelector('[aria-label="Search with thing 1, Worship"]');
    expect(box.checked).toBe(true);
    box.click();
    flushSync();
    expect(state.items[0].off).toBe(true);
    expect(root.querySelector('.lm-clue').classList.contains('off')).toBe(true);
    expect(root.querySelector('.lm-clue-share').textContent).toBe('off');
    box.click();
    flushSync();
    await settle(RESCORE_MS);
    // a clue reads rare or common; its share of places is said on hover and to a reader, never a bare chance
    const shares = [...root.querySelectorAll('.lm-clue-share')];
    expect(shares.map((one) => one.textContent)).toEqual(['rare', 'rare']);
    expect(shares[0].getAttribute('aria-label')).toBe('Found in 11% of places');
    expect(root.querySelector('.lm-clue-gauge').classList.contains('rare')).toBe(true);
    box.click();
    flushSync();
    expect(steps(root)[0].textContent).toContain('2 things, all within 500 m · 1 off');
    await settle(RESCORE_MS);
    expect(api.pattern.mock.calls.at(-1)[0].items.map((item) => item.id)).toEqual(['p2']);
    // it is still kept with the search
    expect(state.body().pattern.items.find((item) => item.id === 'p1').off).toBe(true);
    state.undo();
    flushSync();
    expect(state.items[0].off).toBeUndefined();
  });

  it('shows every feature of a clue’s kind on the map from its eye, read once the data is in', async () => {
    const api = fakeApi({ features: vi.fn(async () => ({ type: 'FeatureCollection', features: [], count: 0 })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('tower', { click: { u: 0.6, v: 0.4 } });
    flushSync();
    const eye = root.querySelector('[aria-label="Show every Tower of the area on the map"]');
    expect(eye.getAttribute('aria-pressed')).toBe('false');
    // off reads as an eye not pressed, never a crossed one that would say hidden
    expect(eye.querySelector('svg').getAttribute('data-icon')).toBe('eye');
    expect(eye.getAttribute('title')).toBe('Shown on the map once its data is loaded');
    eye.click();
    flushSync();
    expect(eye.getAttribute('aria-pressed')).toBe('true');
    expect(api.features).not.toHaveBeenCalled();
    expect(state.featureLayers[0].data.status).toBe('waiting');
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    expect(api.features).toHaveBeenCalledWith('p1', { kind: 'tower' }, null);
  });

  it('saves with Ctrl+S while it is on screen, and leaves the keys to the tool in front', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    flushSync();
    uiState.tool = 'horizon';
    window.dispatchEvent(new KeyboardEvent('keydown', { key: 's', ctrlKey: true, bubbles: true, cancelable: true }));
    await settle();
    expect(api.create).not.toHaveBeenCalled();
    uiState.tool = 'landmarks';
    const event = new KeyboardEvent('keydown', { key: 's', ctrlKey: true, bubbles: true, cancelable: true });
    window.dispatchEvent(event);
    await settle();
    expect(event.defaultPrevented).toBe(true);
    expect(api.create).toHaveBeenCalledTimes(1);
    expect(api.create.mock.calls[0][1].title).toBe('Landmarks');
  });

  it('asks before a new search lets go of clues no search keeps', async () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('road', { click: { u: 0.2, v: 0.8 } });
    flushSync();
    root.querySelector('[aria-label="New search"]').click();
    flushSync();
    expect(root.textContent).toContain('Start a new search?');
    button(root, 'Start a new one').click();
    flushSync();
    expect(state.picture).toBeNull();
    expect(state.clues).toHaveLength(0);
  });

  it('asks before a typed name takes the place of another search', async () => {
    const api = fakeApi({ list: vi.fn(async () => [{ name: 'Church row', title: 'Church row' }]) });
    const state = createLandmarksState({ api });
    const root = show(state);
    await settle();
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setName('Church row');
    flushSync();
    root.querySelector('[aria-label="Save the search"]').click();
    flushSync();
    expect(root.textContent).toContain('Replace this search?');
    expect(api.save).not.toHaveBeenCalled();
    button(root, 'Replace').click();
    await settle();
    expect(api.save).toHaveBeenCalledWith('c1', 'Church row', expect.any(Object));
  });

  it('opens a search the app hands it by name, from Files or the sidebar', async () => {
    const kept = { name: 'Church row', picture: { path: 'media/a.jpg', kind: 'image', time: null, title: 'a.jpg' }, lens: { zoom: ['normal'] }, clues: [], area: null };
    const api = fakeApi({ read: vi.fn(async () => kept) });
    const state = createLandmarksState({ api });
    show(state);
    uiState.openLandmarks = 'Church row';
    flushSync();
    await settle();
    expect(api.read).toHaveBeenCalledWith('c1', 'Church row');
    expect(uiState.openLandmarks).toBeNull();
    expect(state.name).toBe('Church row');
    expect(state.picture.path).toBe('media/a.jpg');
  });

  it('says an area the app would refuse in plain words, and keeps it from being saved', async () => {
    const api = fakeApi();
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setArea([
      { lat: 48, lon: 2 },
      { lat: 49.2, lon: 2 },
      { lat: 49.2, lon: 3.4 },
    ]);
    await settle(ESTIMATE_MS);
    expect(steps(root)[1].textContent).toContain('The area is too wide: keep it within 120 km either way');
    expect(steps(root)[1].classList.contains('done')).toBe(false);
    const save = root.querySelector('[aria-label="Save the search"]');
    expect(save.disabled).toBe(true);
    expect(save.getAttribute('title')).toBe('The area is too wide: keep it within 120 km either way');
    expect(api.estimate).not.toHaveBeenCalled();
  });

  it('says a loading it lost track of, and offers to try again', async () => {
    const api = fakeApi({
      status: vi.fn(async () => {
        throw new Error('Azimut is not running.');
      }),
    });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    button(root, 'Load map data').click();
    await settle();
    await settle(POLL_MS * 8);
    expect(steps(root)[2].textContent).toContain('Azimut is not running.');
    const again = button(root, 'Try again');
    expect(again.disabled).toBe(false);
    again.click();
    await settle();
    expect(api.prepare).toHaveBeenCalledTimes(2);
  });

  it('lets the setup go when another case opens', async () => {
    const state = createLandmarksState({ api: fakeApi() });
    show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    flushSync();
    caseState.current = { id: 'c2', name: 'Other' };
    flushSync();
    expect(state.picture).toBeNull();
  });

  it('puts a drawing tool out by its key anywhere in the tool but the map and the fields, Esc putting it away', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    flushSync();
    const keyOn = (node, key, more = {}) => {
      const event = new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true, ...more });
      node.dispatchEvent(event);
      flushSync();
      return event;
    };
    const photo = root.querySelector('.lm-photo');
    keyOn(photo, 'o');
    expect(state.tool).toBe('outline');
    keyOn(root.querySelector('.lm-plan-field'), 'P');
    expect(state.tool).toBe('point');
    // no horizon on a sheet, nor an edge to snap to: those are a drone frame's
    keyOn(document.body, 'h');
    expect(state.tool).toBe('point');
    keyOn(photo, 'm');
    expect(state.magnet).toBe(true);
    state.setMode('above');
    keyOn(document.body, 'h');
    expect(state.tool).toBe('horizon');
    keyOn(document.body, 'Escape');
    expect(state.tool).toBeNull();
    keyOn(photo, 'm');
    expect(state.magnet).toBe(false);
    keyOn(photo, 'M');
    expect(state.magnet).toBe(true);
    // the map and a field typed in keep their keys
    keyOn(root.querySelector('[aria-label="The map and the area"]'), 'l');
    expect(state.tool).toBeNull();
    keyOn(root.querySelector('.title-input'), 'l');
    expect(state.tool).toBeNull();
    // another tool in front: none of its keys
    uiState.tool = 'horizon';
    keyOn(document.body, 'l');
    expect(state.tool).toBeNull();
  });

  it('takes an edit back with Ctrl+Z and does it again with Ctrl+Shift+Z, from the photo or the plan', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    flushSync();
    root.querySelector('.lm-photo').dispatchEvent(new KeyboardEvent('keydown', { key: 'z', ctrlKey: true, bubbles: true, cancelable: true }));
    flushSync();
    expect(state.clues).toHaveLength(0);
    root.querySelector('.lm-plan-field').dispatchEvent(new KeyboardEvent('keydown', { key: 'Z', ctrlKey: true, shiftKey: true, bubbles: true, cancelable: true }));
    flushSync();
    expect(state.clues).toHaveLength(1);
  });

  it('lays the traced frame flat in the plan’s place while it is read from above', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    flushSync();
    expect(root.querySelector('.lm-plan')).not.toBeNull();
    state.setMode('above');
    flushSync();
    expect(root.querySelector('.lm-plan')).toBeNull();
    expect(root.querySelector('[aria-label="The layout seen from straight above"]')).not.toBeNull();
    expect(steps(root)[0].textContent).toContain('Trace the frame’s roads and houses on it');
    // the point has no use from above
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'p', bubbles: true, cancelable: true }));
    flushSync();
    expect(state.tool).not.toBe('point');
  });

  it('says from above why it cannot search yet, rather than that it is searching', async () => {
    const api = fakeApi({ above: vi.fn(async () => ({ view: 'nadir', of: 1, levels: [], spots: [] })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    await settle(RESCORE_MS);
    expect(steps(root)[3].textContent).toContain('The search needs a scale');
    expect(steps(root)[3].textContent).not.toContain('Scoring the clues…');
    expect(api.above).not.toHaveBeenCalled();
  });

  it('keeps what is loaded usable when a new clue asks for a kind it lacks, the new clue waiting for its load', async () => {
    const lacks = { kinds: ['buildings'], reach_m: 0, tags: [], any: true, megabytes: 132 };
    const api = fakeApi({
      estimate: vi.fn(async (area, needs, prepared) => ({ tiles: 402, cached: 270, megabytes: 132, too_big: false, lacks: prepared ? lacks : null })),
      features: vi.fn(async () => ({ type: 'FeatureCollection', features: [], count: 12 })),
    });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    for (const x of [-30, 30]) state.addDrawn({ form: 'line', stroke: [[x, 0], [x, 90]] });
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    button(steps(root)[3], 'Search').click();
    await settle(1);
    expect(api.plan).toHaveBeenCalledTimes(1);
    const road = state.clues[0].id;
    state.toggleEye(road);
    // a building pointed at: its kind is not loaded here
    const house = state.addClue('buildings', { click: { u: 0.7, v: 0.55 } });
    state.toggleEye(house.id);
    await settle(ESTIMATE_MS);
    await settle(RESCORE_MS);
    expect(state.ready).toBe(true);
    expect(state.complete).toBe(false);
    expect(state.waiting).toEqual([house.id]);
    // the results stand, said changed; searched again, the engine says the building's data is not here
    expect(steps(root)[3].textContent).not.toContain('no longer loaded');
    expect(api.plan).toHaveBeenCalledTimes(1);
    button(steps(root)[3], 'Search again').click();
    await settle(1);
    expect(api.plan.mock.calls.at(-1)[0].clues).toHaveLength(3);
    expect(root.querySelector('.lm-result.stale')).toBeNull();
    // the roads are still shown on the map; the building's eye says the load it waits for
    expect(api.features).toHaveBeenCalledWith('p1', { kind: 'road' }, null);
    expect(api.features.mock.calls.some(([, query]) => query.kind === 'buildings')).toBe(false);
    expect(state.featureLayers.map((layer) => layer.data.status)).toEqual(['done', 'lacking']);
    expect(state.featureLayers[1].data.megabytes).toBe(132);
    const rows = [...root.querySelectorAll('.lm-clue')];
    expect(rows[2].querySelector('.lm-clue-share').textContent).toBe('not loaded');
    expect(rows[2].querySelector('.lm-clue-eye').getAttribute('title')).toBe('Its map data is not loaded yet: 132 MB to load under Map data');
    expect(steps(root)[2].textContent).toContain('Buildings not loaded here yet.');
    expect(button(root, 'Load what the new clue needs').textContent.trim()).toBe('Load what the new clue needs · 132 MB');
    // while it loads, what came in before is still read
    api.status.mockImplementation(async () => ({ state: 'running', done: 300 }));
    api.prepare.mockImplementation(async () => ({ id: 'p2', state: 'running', tiles: 402, done: 270 }));
    button(root, 'Load what the new clue needs').click();
    await settle(POLL_MS);
    expect(state.loading).toBe(true);
    expect(state.ready).toBe(true);
    expect(state.loadedId).toBe('p1');
    expect(steps(root)[3].textContent).not.toContain('no longer loaded');
    api.status.mockImplementation(async () => ({ state: 'done', done: 402 }));
    await settle(POLL_MS);
    await settle(RESCORE_MS);
    expect(state.loadedId).toBe('p2');
    expect(state.waiting).toEqual([]);
    button(steps(root)[3], 'Search again').click();
    await settle(1);
    expect(api.plan.mock.calls.at(-1)[0].prepared).toBe('p2');
  });

  it('names an element traced from above in the list as from the ground, a double click asking what it is', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setMode('above');
    const track = state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.updateClue(track.id, { tag: 'highway=track' });
    flushSync();
    const row = root.querySelector('.lm-clue-row');
    expect(row.querySelector('.lm-clue-name').textContent).toBe('Track');
    row.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    const picker = root.querySelector('.lm-steps .lm-picker');
    expect(picker.querySelector('.lm-picker-head').textContent).toBe('What is it?');
    expect([...picker.querySelectorAll('.lm-kind')].map((b) => b.textContent.trim())).toEqual(['Road', 'Rail', 'Water']);
    [...picker.querySelectorAll('.lm-kind')][1].click();
    flushSync();
    // a kind picked alone lets the tag go
    expect(state.items[0]).toMatchObject({ kind: 'rail' });
    expect(state.items[0].tag).toBeUndefined();
  });

  it('marks in the list a thing the app found on the frame, until it is touched', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.addFound([{ kind: 'road', shape: { kind: 'line', points: [[0.1, 0.9], [0.9, 0.88]] } }]);
    flushSync();
    const marks = [...root.querySelectorAll('.lm-clue')].map((row) => row.querySelector('.lm-clue-found')?.textContent ?? '');
    expect(marks).toEqual(['', 'found']);
    expect(root.querySelector('.lm-clue-found').getAttribute('title')).toBe('Found by the app: check it, fix it or delete it');
    state.updateClue(state.items[1].id, { width_m: 6 });
    flushSync();
    expect(root.querySelector('.lm-clue-found')).toBeNull();
  });

  it('offers Stop from above while an element named by a script is searched, and the country packs', async () => {
    const api = fakeApi({ above: vi.fn(() => new Promise(() => {})), cancelQueries: vi.fn(async () => ({ stopped: true })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.setAbove({ height_m: [100, 120] });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false, query: 'way[highway=track]({{bbox}});out geom;' });
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    // the load is asked with the elements, their names read on the app's side
    expect(api.estimate.mock.calls.at(-1)[1]).toMatchObject({ kinds: ['road'], elements: [{ id: 'e1', kind: 'road', query: 'way[highway=track]({{bbox}});out geom;' }] });
    await state.prepare();
    await settle(POLL_MS);
    await settle(RESCORE_MS);
    expect(api.above.mock.calls.at(-1)[0].pattern.elements[0].query).toContain('highway=track');
    const results = () => steps(root)[3];
    button(results(), 'Stop').click();
    await settle(1);
    expect(api.cancelQueries).toHaveBeenCalledTimes(1);
    expect(results().textContent).toContain('Stopped');
    // the packs are offered from above too, now that an element can name a tag
    expect(button(steps(root)[2], 'Every OpenStreetMap tag')).toBeDefined();
  });

  it('folds the eight directions into one Facing line, opened on a press', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    flushSync();
    const facing = root.querySelector('.lm-facing');
    expect(facing.textContent.replace(/\s+/g, ' ').trim()).toBe('Facing: any');
    expect(facing.getAttribute('aria-expanded')).toBe('false');
    expect(root.querySelector('[aria-label="Which way the photo may face"][role="group"]')).toBeNull();
    facing.click();
    flushSync();
    const compass = root.querySelector('[role="group"][aria-label="Which way the photo may face"]');
    expect(compass.querySelectorAll('button')).toHaveLength(8);
    [...compass.querySelectorAll('button')].find((one) => one.textContent === 'SW').click();
    flushSync();
    expect(state.facing).toEqual(['sw']);
    facing.click();
    flushSync();
    expect(root.querySelector('.lm-facing').textContent.replace(/\s+/g, ' ').trim()).toBe('Facing: SW');
  });

  it('reads a photo pasted with Ctrl+V, filed in the case as a paste, the address it came from kept', async () => {
    const post = vi.spyOn(apiModule.api, 'post').mockResolvedValue({ item: { path: 'media/pasted.png', title: 'Pasted photo' }, duplicate: false });
    // the case read again after the paste: answered here, not by a server
    const get = vi.spyOn(apiModule.api, 'get').mockImplementation(() => new Promise(() => {}));
    const state = createLandmarksState({ api: fakeApi() });
    show(state);
    const file = new File([new Uint8Array([1, 2, 3])], 'image.png', { type: 'image/png' });
    const paste = new Event('paste', { bubbles: true, cancelable: true });
    paste.clipboardData = {
      getData: (type) => (type === 'text/plain' ? 'https://www.google.com/maps/@37.9687,37.5155,3a,75y' : ''),
      items: [{ kind: 'file', type: 'image/png', getAsFile: () => file }],
      files: [file],
    };
    window.dispatchEvent(paste);
    await settle(1);
    expect(post).toHaveBeenCalledWith('/api/cases/c1/media/paste', expect.any(FormData));
    expect(state.picture).toMatchObject({ path: 'media/pasted.png', source: 'https://www.google.com/maps/@37.9687,37.5155,3a,75y' });
    post.mockRestore();
    get.mockRestore();
  });

  it('opens the script editor over the photo column, its results on the map', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    expect(root.querySelector('[aria-label="Overpass script"]')).toBeNull();
    state.openScript({ onuse: () => {} });
    flushSync();
    const editor = root.querySelector('[aria-label="Overpass script"]');
    expect(editor.closest('.lm-col.photo')).not.toBeNull();
    root.querySelector('[aria-label="Close the script"]').click();
    flushSync();
    expect(root.querySelector('[aria-label="Overpass script"]')).toBeNull();
  });

  it('tells traced roads apart in the list by where each lies on the frame', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.05, 0.5], [0.95, 0.52]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.5, 0.05], [0.49, 0.95]], tidy: false });
    flushSync();
    const wheres = [...root.querySelectorAll('.lm-clue-where')].map((one) => one.textContent);
    expect(wheres).toEqual(['left to right', 'top to bottom']);
  });

  it('gives a ground photo less of the column than its sheet, a pattern’s apart, a drone frame the most', () => {
    localStorage.removeItem('azimut.landmarks.layout');
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    const line = () => root.querySelector('.lm-hsplit');
    expect(line().getAttribute('aria-valuenow')).toBe('36');
    state.setMode('above');
    flushSync();
    expect(line().getAttribute('aria-valuenow')).toBe('52');
    state.setMode('pattern');
    flushSync();
    expect(line().getAttribute('aria-valuenow')).toBe('30');
    line().dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowDown', bubbles: true }));
    flushSync();
    expect(line().getAttribute('aria-valuenow')).toBe('35');
    state.setMode('ground');
    flushSync();
    expect(line().getAttribute('aria-valuenow')).toBe('36');
  });

  it('puts the sheet in the photo’s place, and keeps it so in this browser', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    const column = root.querySelector('[aria-label="The photo and its plan"] .lm-panes');
    expect(column.classList.contains('swapped')).toBe(false);
    root.querySelector('[aria-label="Put the sheet on top"]').click();
    flushSync();
    expect(column.classList.contains('swapped')).toBe(true);
    expect(JSON.parse(localStorage.getItem('azimut.landmarks.layout')).swapped).toBe(true);
    root.querySelector('[aria-label="Put the photo back on top"]').click();
    flushSync();
    expect(column.classList.contains('swapped')).toBe(false);
  });

  it('keeps the search and the map’s layers in two tabs, the one left open coming back in this browser', () => {
    localStorage.removeItem('azimut.landmarks.layout');
    const state = createLandmarksState({ api: fakeApi() });
    const root = show(state);
    const tab = (name) => [...root.querySelectorAll('[role="tab"]')].find((one) => one.textContent.trim() === name);
    const body = (name) => tab(name).closest('aside').querySelector(name === 'Search' ? '.lm-tab-body:not(.lm-layers-tab)' : '.lm-layers-tab');
    expect([...root.querySelectorAll('[role="tab"]')].map((one) => [one.textContent.trim(), one.getAttribute('aria-selected')])).toEqual([
      ['Search', 'true'],
      ['Layers', 'false'],
    ]);
    expect(body('Search').hidden).toBe(false);
    expect(body('Layers').hidden).toBe(true);
    tab('Layers').click();
    flushSync();
    expect(tab('Layers').getAttribute('aria-selected')).toBe('true');
    expect(body('Search').hidden).toBe(true);
    // every kind the map may hold, the photo's or not, with the roads seen from space
    expect(body('Layers').querySelectorAll('button.lm-layer')).toHaveLength(9);
    expect(body('Layers').textContent).toContain('Draw the area to load what the map holds there.');
    expect(JSON.parse(localStorage.getItem('azimut.landmarks.layout')).tab).toBe('layers');
    tab('Search').click();
    flushSync();
    expect(body('Search').hidden).toBe(false);
  });

  it('opens Look closer from the results, its answers going to the search, and shuts it', async () => {
    const spot = { lat: 48.11, lon: 2.51, heading: 30, matched: 1, of: 1, against: 0, clues: [{ id: 'c1', state: 'unknown' }] };
    const api = fakeApi({ plan: vi.fn(async () => ({ plan: true, of: 1, levels: [{ matched: 4, places: 3 }], spots: [spot], all_but_one: [] })) });
    const state = createLandmarksState({ api });
    const root = show(state);
    state.setPicture({ path: 'media/a.jpg', kind: 'image', title: 'a.jpg' }, 'c1');
    state.addClue('tower', { click: { u: 0.4, v: 0.5 } });
    state.setArea(AREA);
    await settle(ESTIMATE_MS);
    await state.prepare();
    await settle(POLL_MS);
    button(steps(root)[3], 'Search').click();
    await settle(1);
    button(root, 'Look closer').click();
    flushSync();
    const sheet = root.querySelector('.closer-stub');
    expect(sheet.dataset).toMatchObject({ spots: '1', clues: '1', checks: '0', result: 'true', mode: 'ground', frame: '/files/c1/media/a.jpg', picture: 'media/a.jpg' });
    // the drawing keys wait while it is open
    document.body.dispatchEvent(new KeyboardEvent('keydown', { key: 'o', bubbles: true, cancelable: true }));
    flushSync();
    expect(state.tool).not.toBe('outline');
    button(sheet, 'Yes').click();
    flushSync();
    expect(state.checks).toEqual([{ lat: 48.11, lon: 2.51, clue: 'c1', verdict: 'yes' }]);
    expect(root.querySelector('.closer-stub').dataset.checks).toBe('1');
    button(root.querySelector('.closer-stub'), 'Close').click();
    flushSync();
    expect(root.querySelector('.closer-stub')).toBeNull();
  });
});
