// @vitest-environment happy-dom
/**
 * Import geolocations, mounted: one row per event, what it would do, and the analyst's
 * presses. Nothing is downloaded on opening, a refuted place comes unticked, Import lands
 * only what is ticked and the analyst on what it brought, and closing without importing
 * discards what was staged.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';

const get = vi.fn();
const post = vi.fn();
const del = vi.fn();
const toast = vi.fn();
vi.mock('../lib/api.js', () => ({ api: { get, post, del } }));
vi.mock('../lib/state.svelte.js', () => ({ toast, uiState: {} }));
const geolocateInInspect = vi.fn();
vi.mock('../lib/geolocating.svelte.js', () => ({ readSceneQueue: vi.fn(), geolocateInInspect }));

const { default: OsaImportDialog } = await import('./OsaImportDialog.svelte');

const ROW = {
  id: 'e1', title: 'Strike on a depot', tool: 'ubi', authors: ['analyst_a'], refuted: false, graphic: false,
  outcome: 'new', ready: true, ticked: true, reason: '', leads: 4, pictures: 1,
  footage: { state: 'case', source: 's1', path: 'media/clip.mp4', kind: 'video', title: 'clip', links: [] },
};
const LINKED = {
  ...ROW, id: 'e2', title: 'Fire at a fuel depot', ready: false, ticked: false, reason: 'Download its footage first',
  footage: { state: 'linked', source: 's2', links: ['https://t.me/channel/77'] },
};
const REFUTED = { ...ROW, id: 'e3', title: 'Ruled out', refuted: true, ticked: false };
const preview = (events) => ({
  document: { name: 'feed.osa.zip', version: '0.5.0', newer: false, producer: { tool: 'ubi', version: '0.1' }, events: events.length },
  events,
});

let live = null;

function open(props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  live = mount(OsaImportDialog, {
    target,
    props: { caseId: 'c1', file: { name: 'feed.osa.zip' }, onclose: vi.fn(), ondone: vi.fn(), ...props },
  });
  flushSync();
  return live;
}

async function settle() {
  for (let i = 0; i < 8; i++) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
}

const rows = () => [...document.querySelectorAll('[data-testid="osa-row"]')];
const button = (label) => [...document.querySelectorAll('button')].find((b) => b.textContent.trim().startsWith(label));

beforeEach(() => {
  get.mockReset();
  post.mockReset();
  del.mockReset().mockResolvedValue({ discarded: true });
  toast.mockReset();
  geolocateInInspect.mockReset().mockResolvedValue({});
});

afterEach(() => {
  if (live) unmount(live);
  live = null;
  document.body.innerHTML = '';
});

describe('the preview', () => {
  it('lists each event with who it comes from, its footage and what it would do, fetching nothing', async () => {
    post.mockResolvedValue({ token: 't1', preview: preview([ROW, LINKED, REFUTED]) });
    open();
    await settle();
    expect(post).toHaveBeenCalledTimes(1);
    expect(post.mock.calls[0][0]).toBe('/api/cases/c1/osa-imports');
    expect(post.mock.calls[0][1]).toBeInstanceOf(FormData);
    expect(get).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain('feed.osa.zip · ubi 0.1 · 3 events');

    const [first, second, third] = rows();
    expect(first.textContent).toContain('From ubi · analyst_a');
    expect(first.textContent).toContain('4 leads · 1 proof picture');
    expect(first.textContent).toContain('In the case: clip');
    expect(first.textContent).toContain('New scene');
    expect(first.querySelector('input').checked).toBe(true);
    // linked footage waits for a press, and the event cannot be ticked until then
    expect(second.textContent).toContain('Download its footage first');
    expect(second.querySelector('input').disabled).toBe(true);
    expect(second.querySelector('a').getAttribute('href')).toBe('https://t.me/channel/77');
    // a place its own authors ruled out comes unticked, the analyst free to tick it
    expect(third.textContent).toContain('New scene · Ruled out by its authors');
    expect(third.querySelector('input').checked).toBe(false);
    expect(third.querySelector('input').disabled).toBe(false);
    expect(button('Import').textContent.trim()).toBe('Import 1');
  });

  it('shows one of the case\'s own proofs, its export brought back, as a row that cannot land', async () => {
    // as the server says it: no footage planned, not ready, its reason in place of an outcome
    const own = {
      id: 'e8', title: 'Our own strike', tool: 'Azimut', authors: [], refuted: false, graphic: false,
      outcome: 'own', ready: false, ticked: false, reason: 'Already a proof in this case', leads: 2, pictures: 1,
    };
    post.mockResolvedValue({ token: 't1', preview: preview([own]) });
    open();
    await settle();
    const [row] = rows();
    expect(row.classList.contains('off')).toBe(true);
    expect(row.querySelector('input').disabled).toBe(true);
    expect(row.querySelector('input').checked).toBe(false);
    expect(row.querySelector('.outcome').textContent.trim()).toBe('Already a proof in this case');
    expect(row.querySelector('.footage')).toBeNull();
    expect(button('Import').disabled).toBe(true);
  });

  it('downloads linked footage on the press and ticks the event once it is ready', async () => {
    post.mockImplementation(async (path) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([LINKED]) };
      if (path.endsWith('/fetch')) return { job_id: 'j1' };
      return {};
    });
    const ready = { ...LINKED, ready: true, ticked: true, reason: '', footage: { ...LINKED.footage, state: 'held', title: '77', size: 1024 } };
    get.mockResolvedValue({ status: 'done', result: { staged: {}, preview: preview([ready]) } });
    open();
    await settle();
    button('Download').click();
    await settle();
    expect(post).toHaveBeenCalledWith('/api/cases/c1/osa-imports/t1/fetch', { source: 's2', url: 'https://t.me/channel/77', index: null });
    const [row] = rows();
    expect(row.textContent).toContain('Ready: 77');
    expect(row.querySelector('input').checked).toBe(true);
  });
});

describe('importing', () => {
  const landed = (event, extra = {}) => ({
    event, outcome: 'new', video: 'media/clip.mp4', scene: `sc_${event}`, leads: [{ n: 1, role: 'location' }], ...extra,
  });

  it('lands only what is ticked, and the analyst on its scene in Inspect, at the first second their proof shows', async () => {
    post.mockImplementation(async (path, body) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([ROW, REFUTED]) };
      if (path.endsWith('/commit')) return { landed: body.events.map((event) => landed(event, { at: 12.4 })), left: [] };
      return {};
    });
    const ondone = vi.fn();
    const onclose = vi.fn();
    open({ ondone, onclose });
    await settle();
    button('Import').click();
    await settle();
    expect(post).toHaveBeenCalledWith('/api/cases/c1/osa-imports/t1/commit', { events: ['e1'] });
    expect(geolocateInInspect).toHaveBeenCalledWith('c1', { video: 'media/clip.mp4', id: 'sc_e1' }, { time: 12.4 });
    // no second road: no toast to catch
    expect(toast).not.toHaveBeenCalled();
    expect(ondone).toHaveBeenCalled();
    expect(onclose).toHaveBeenCalled();
    expect(del).not.toHaveBeenCalled();
  });

  it('opens a landed event at its scene\'s start when no second is said', async () => {
    post.mockImplementation(async (path, body) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([ROW]) };
      if (path.endsWith('/commit')) return { landed: body.events.map((event) => landed(event)), left: [] };
      return {};
    });
    open();
    await settle();
    button('Import').click();
    await settle();
    expect(geolocateInInspect).toHaveBeenCalledWith('c1', { video: 'media/clip.mp4', id: 'sc_e1' }, { time: undefined });
  });

  it('stays on what landed when several did, each opened in a press, and says what was left out', async () => {
    const twin = { ...ROW, id: 'e6', title: 'Second strike' };
    const third = { ...ROW, id: 'e7', title: 'Third strike' };
    post.mockImplementation(async (path) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([ROW, twin, third]) };
      if (path.endsWith('/commit')) {
        return {
          landed: [landed('e1'), landed('e6', { leads: [{ n: 1 }, { n: 2 }], at: 3 })],
          left: [{ event: 'e7', reason: 'It could not be landed', links: [] }],
        };
      }
      return {};
    });
    const onclose = vi.fn();
    open({ onclose });
    await settle();
    button('Import').click();
    await settle();
    expect(geolocateInInspect).not.toHaveBeenCalled();
    expect(onclose).not.toHaveBeenCalled();
    expect(document.body.textContent).toContain('2 geolocations to check');
    const done = [...document.querySelectorAll('[data-testid="osa-landed"]')];
    expect(done.map((row) => row.querySelector('.title').textContent)).toEqual(['Strike on a depot', 'Second strike']);
    expect(done[1].textContent).toContain('2 leads');
    const [left] = document.querySelectorAll('[data-testid="osa-left"]');
    expect(document.body.textContent).toContain('1 left out');
    expect(left.textContent).toContain('Third strike');
    expect(left.textContent).toContain('It could not be landed');
    expect(toast).not.toHaveBeenCalled();
    // the preview's presses are gone
    expect(button('Import')).toBeUndefined();
    expect(button('Cancel')).toBeUndefined();

    done[1].querySelector('button').click();
    await settle();
    expect(geolocateInInspect).toHaveBeenCalledWith('c1', { video: 'media/clip.mp4', id: 'sc_e6' }, { time: 3 });
    expect(onclose).toHaveBeenCalled();
    expect(del).not.toHaveBeenCalled();
  });

  it('stays on what landed when the scene cannot be geolocated, and says why', async () => {
    post.mockImplementation(async (path, body) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([ROW]) };
      if (path.endsWith('/commit')) return { landed: body.events.map((event) => landed(event)), left: [] };
      return {};
    });
    geolocateInInspect.mockRejectedValue(new Error('that scene is no longer in its file'));
    const onclose = vi.fn();
    open({ onclose });
    await settle();
    button('Import').click();
    await settle();
    expect(toast).toHaveBeenCalledWith('that scene is no longer in its file', 'danger');
    expect(onclose).not.toHaveBeenCalled();
    expect(document.querySelectorAll('[data-testid="osa-landed"]')).toHaveLength(1);
    // closing then discards nothing: the staging went with the commit
    button('Close').click();
    await settle();
    expect(onclose).toHaveBeenCalled();
    expect(del).not.toHaveBeenCalled();
  });

  it('says what was left out when nothing landed', async () => {
    post.mockImplementation(async (path) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([ROW]) };
      if (path.endsWith('/commit')) return { landed: [], left: [{ event: 'e1', reason: 'Download its footage first', links: [] }] };
      return {};
    });
    open();
    await settle();
    button('Import').click();
    await settle();
    expect(document.body.textContent).not.toContain('to check');
    expect(document.querySelector('[data-testid="osa-left"]').textContent).toContain('Download its footage first');
  });

  it('discards what was staged when it is closed without importing', async () => {
    post.mockResolvedValue({ token: 't1', preview: preview([ROW]) });
    const onclose = vi.fn();
    open({ onclose });
    await settle();
    button('Cancel').click();
    await settle();
    expect(del).toHaveBeenCalledWith('/api/cases/c1/osa-imports/t1');
    expect(onclose).toHaveBeenCalled();
  });

  it('says why a file cannot be read', async () => {
    post.mockRejectedValue(new Error('that file is not an OSA document'));
    open();
    await settle();
    expect(document.querySelector('[role="alert"]').textContent).toContain('not an OSA document');
  });
});

describe('downloading every linked footage', () => {
  it('downloads one footage once, two events filmed in it sharing the download', async () => {
    const twin = { ...LINKED, id: 'e4', title: 'Second place in the clip' };
    post.mockImplementation(async (path) => {
      if (path.endsWith('/osa-imports')) return { token: 't1', preview: preview([LINKED, twin, { ...LINKED, id: 'e5', footage: { ...LINKED.footage, source: 's9' } }]) };
      if (path.endsWith('/fetch')) return { job_id: 'j1' };
      return {};
    });
    get.mockResolvedValue({ status: 'done', result: { staged: {} } });
    open();
    await settle();
    button('Download linked (2)').click();
    await settle();
    const fetched = post.mock.calls.filter(([path]) => path.endsWith('/fetch')).map(([, body]) => body.source);
    expect(fetched).toEqual(['s2', 's9']);
  });
});
