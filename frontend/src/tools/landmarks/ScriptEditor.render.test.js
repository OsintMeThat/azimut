// @vitest-environment happy-dom
/** The script editor: guided blocks writing Overpass, a free query checked as it is typed, a run drawn on the map, a query used as a thing. */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import ScriptEditor from './ScriptEditor.svelte';

let live = null;
let search = null;
const POINT = { type: 'Feature', geometry: { type: 'Point', coordinates: [44.1, 15.3] }, properties: { type: 'node', id: 7, tags: { man_made: 'water_tower' } } };

function fakeApi(over = {}) {
  return {
    check: vi.fn(async (query) => (query.includes('nwr[') && !query.includes(';') ? { ok: false, errors: [{ line: 1, col: 8, message: 'a ; is missing' }] } : { ok: true, errors: [], statements: 2 })),
    run: vi.fn(async () => ({ ok: true, source: 'OpenStreetMap', elements: { type: 'FeatureCollection', features: [POINT] }, counts: [{ line: 2, nodes: 1, total: 1 }], style: [], csv: '@id\n7', errors: [], unsupported: [], took_s: 0.2 })),
    cancel: vi.fn(async () => ({ stopped: true })),
    ...over,
  };
}
function show({ query = '', onuse = vi.fn(), api = fakeApi() } = {}) {
  search = {
    scripting: { query, kind: null, onuse },
    ready: true,
    prepared: { id: 'p1' },
    loadedId: 'p1',
    setScriptResult: vi.fn(),
    closeScript: vi.fn(),
  };
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(ScriptEditor, { target, props: { search, api, waitMs: 10 } });
  flushSync();
  return { root: target, api, onuse };
}
const button = (root, label) => [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === label || one.getAttribute('aria-label') === label);
const settle = async (ms = 20) => {
  await vi.advanceTimersByTimeAsync(ms);
  flushSync();
};

beforeEach(() => vi.useFakeTimers());
afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
  vi.useRealTimers();
});

describe('the script editor', () => {
  it('builds a query from blocks, one around another, and shows what it writes', async () => {
    const { root } = show();
    const set = (label, value, type = 'input') => {
      const node = root.querySelector(`[aria-label="${label}"]`);
      node.value = value;
      node.dispatchEvent(new Event(type, { bubbles: true }));
      flushSync();
    };
    set('Block 1 clause 1 key', 'amenity');
    set('Block 1 clause 1 value', 'place_of_worship');
    button(root, 'A block').click();
    flushSync();
    set('Block 2 clause 1 key', 'man_made');
    set('Block 2 clause 1 value', 'water_tower');
    const around = [...[...root.querySelectorAll('.se-block')][1].querySelectorAll('.se-check')].find((one) => one.textContent.trim() === 'Around').querySelector('input');
    around.click();
    flushSync();
    const written = root.querySelector('[aria-label="The query it writes"]').textContent;
    expect(written).toContain('nwr["amenity"="place_of_worship"]({{bbox}})->.a;');
    expect(written).toContain('nwr["man_made"="water_tower"](around.a:300)->.b;');
    expect(written).toContain('.b out center;');
  });

  it('checks a query typed by hand and says its errors by line and column, with Turbo’s shortcuts a press away', async () => {
    const { root, api } = show({ query: 'nwr[shop]' });
    expect(root.querySelector('[aria-label="The Overpass query"]')).not.toBeNull();
    await settle();
    expect(api.check).toHaveBeenCalledWith('nwr[shop]');
    expect(root.querySelector('.se-errors').textContent).toBe('Line 1, column 8: a ; is missing');
    expect(root.querySelector('.se-gutter .bad').textContent).toBe('1');
    expect(button(root, 'Run').disabled).toBe(true);
    button(root, '{{bbox}}').click();
    flushSync();
    expect(root.querySelector('[aria-label="The Overpass query"]').value).toContain('{{bbox}}');
  });

  it('never writes over a query written by hand: Free pressed again keeps it, and Guided seeds an empty one only', async () => {
    const { root } = show({ query: 'nwr["shop"]({{bbox}});\nout;' });
    const area = () => root.querySelector('[aria-label="The Overpass query"]');
    button(root, 'Free').click();
    flushSync();
    expect(area().value).toBe('nwr["shop"]({{bbox}});\nout;');
    // to Guided and back: the hand's query stays
    button(root, 'Guided').click();
    flushSync();
    button(root, 'Free').click();
    flushSync();
    expect(area().value).toBe('nwr["shop"]({{bbox}});\nout;');
    unmount(live);
    document.body.innerHTML = '';
    // opened empty, Free takes the guided query to go on from
    const fresh = show();
    button(fresh.root, 'Free').click();
    flushSync();
    expect(fresh.root.querySelector('[aria-label="The Overpass query"]').value).toContain('[out:json][timeout:25];');
  });

  it('stops a run still going when it is closed, and drops its late answer', async () => {
    let answer = null;
    const api = fakeApi({ run: vi.fn(() => new Promise((resolve) => (answer = resolve))) });
    const { root } = show({ query: 'nwr["shop"]({{bbox}});\nout;', api });
    await settle();
    button(root, 'Run').click();
    await settle(1);
    const id = api.run.mock.calls[0][2];
    unmount(live);
    live = null;
    expect(api.cancel).toHaveBeenCalledWith(id);
    answer({ ok: true, elements: { type: 'FeatureCollection', features: [POINT] }, counts: [], style: [] });
    await settle(1);
    expect(search.setScriptResult).not.toHaveBeenCalled();
  });

  it('runs over the loaded area, draws what it found, copies it, and makes it a thing read as a kind', async () => {
    const writeText = vi.fn(async () => {});
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    const { root, api, onuse } = show({ query: 'nwr["man_made"="water_tower"]({{bbox}});\nout center;' });
    await settle();
    button(root, 'Run').click();
    await settle(1);
    expect(api.run).toHaveBeenCalledWith('p1', 'nwr["man_made"="water_tower"]({{bbox}});\nout center;', expect.stringMatching(/^run-/));
    expect(search.setScriptResult).toHaveBeenCalledWith(expect.objectContaining({ ok: true }));
    expect(root.querySelector('.se-ran').textContent).toContain('1 found');
    expect(root.querySelector('.se-ran').textContent).toContain('Line 2 · 1 point');
    button(root, 'CSV').click();
    await settle(1);
    expect(writeText).toHaveBeenCalledWith('@id\n7');
    // its points read as towers, until another kind is picked
    expect(root.querySelector('[aria-label="The kind its results are read as"]').value).toBe('tower');
    // a vehicle is no kind a script's results are read as
    expect([...root.querySelectorAll('[aria-label="The kind its results are read as"] option')].map((one) => one.textContent)).not.toContain('Vehicle');
    button(root, 'Use as a thing').click();
    expect(onuse).toHaveBeenCalledWith({ kind: 'tower', query: 'nwr["man_made"="water_tower"]({{bbox}});\nout center;' });
    expect(search.closeScript).toHaveBeenCalled();
  });

  it('runs on Ctrl+Enter, says what loading it needs first, and what only a country pack answers as the runner says it', async () => {
    const api = fakeApi({ check: vi.fn(async () => ({ ok: true, errors: [], tiles: false, tiles_why: 'Needs the Yemen pack (Map data): around another set is not in the map tiles.' })) });
    const { root } = show({ query: 'nwr["shop"]({{bbox}})->.a;\nnwr["amenity"](around.a:50);\nout;', api });
    await settle();
    expect(root.querySelector('.se-pack').textContent).toBe('Needs the Yemen pack (Map data): around another set is not in the map tiles.');
    const area = root.querySelector('[aria-label="The Overpass query"]');
    area.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', ctrlKey: true, bubbles: true, cancelable: true }));
    await settle(1);
    expect(api.run).toHaveBeenCalledTimes(1);
    // before the map data is in, Run is greyed and a line says why
    unmount(live);
    document.body.innerHTML = '';
    const target = document.createElement('div');
    document.body.append(target);
    live = mount(ScriptEditor, { target, props: { search: { ...search, ready: false, prepared: null, loadedId: null }, api: fakeApi(), waitMs: 10 } });
    flushSync();
    expect(target.querySelector('.se-load').textContent).toBe('Runs on this computer over the loaded area: load the map data first (step 3, Map data).');
    expect(button(target, 'Run').disabled).toBe(true);
  });
});
