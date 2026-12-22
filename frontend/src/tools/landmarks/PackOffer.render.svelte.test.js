// @vitest-environment happy-dom
/** The OpenStreetMap country packs, offered in the Map data step: folded, found on a press, downloaded on another. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import PackOffer from './PackOffer.svelte';

const AREA = [
  { lat: 16.2, lon: 44.765 },
  { lat: 16.2, lon: 44.805 },
  { lat: 16.165, lon: 44.805 },
];
const YEMEN = { id: 'yemen', name: 'Yemen', state: 'none', share: 1, megabytes: 41, tooBig: false, ageDays: null, dataDate: '', progress: null, reason: '' };

let live = [];
function offer(api, props = {}) {
  const target = document.createElement('div');
  document.body.append(target);
  const timers = [];
  const later = (fn) => (timers.push(fn), timers.length);
  const component = mount(PackOffer, { target, props: { area: AREA, api, later, cancel: () => {}, ...props } });
  live.push({ component, target });
  flushSync();
  return { root: target, timers };
}
const landed = async () => {
  for (let i = 0; i < 3; i += 1) await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};
const button = (root, text) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim().startsWith(text));

afterEach(() => {
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the country packs', () => {
  it('fold to a line, read from the disk alone until the press reads Geofabrik’s list', async () => {
    const api = {
      lookup: vi.fn(async (area, { check }) => (check ? { listed: true, packs: [YEMEN], says: '' } : { listed: false, packs: [], says: '' })),
      start: vi.fn(),
      state: vi.fn(),
      cancel: vi.fn(),
    };
    const { root } = offer(api);
    await landed();
    expect(api.lookup).toHaveBeenCalledWith(AREA, { check: false, tag: null });
    button(root, 'Every OpenStreetMap tag').click();
    flushSync();
    expect(root.textContent).toContain('A country pack from Geofabrik holds every tag the map tiles leave out. Free, read on this computer.');
    expect(root.textContent).toContain('download.geofabrik.de');
    button(root, 'Find the packs for this area').click();
    await landed();
    expect(api.lookup).toHaveBeenLastCalledWith(AREA, { check: true, tag: null });
    expect(root.querySelector('.lm-pack').textContent).toContain('Yemen');
    expect(button(root, 'Download').textContent.trim()).toBe('Download · 41 MB');
  });

  it('opens on its own when a clue names a tag the tiles lack, then downloads a pack on its press with Stop', async () => {
    const api = {
      lookup: vi.fn(async () => ({ listed: true, packs: [YEMEN], says: 'Masts aren’t in the map tiles: the Yemen pack has them.' })),
      start: vi.fn(async () => ({ ...YEMEN, name: 'yemen', megabytes: null, state: 'downloading', progress: { bytes: 10, total: 40 } })),
      state: vi.fn(async () => ({ ...YEMEN, name: 'yemen', megabytes: null, state: 'kept', dataDate: '2026-11-30' })),
      cancel: vi.fn(async () => ({ ...YEMEN, state: 'none' })),
    };
    const onchanged = vi.fn();
    const { root, timers } = offer(api, { tag: 'man_made=mast', onchanged });
    await landed();
    expect(api.lookup).toHaveBeenCalledWith(AREA, { check: false, tag: 'man_made=mast' });
    expect(root.querySelector('.lm-packs-says').textContent).toBe('Masts aren’t in the map tiles: the Yemen pack has them.');
    button(root, 'Download').click();
    await landed();
    expect(api.start).toHaveBeenCalledWith('yemen');
    expect(root.querySelector('.lm-pack').textContent).toContain('Yemen');
    expect(root.querySelector('.lm-pack-line').textContent).toBe('downloading · 25%');
    expect(button(root, 'Stop')).toBeDefined();
    await timers.at(-1)();
    await landed();
    expect(root.querySelector('.lm-pack-line').textContent).toBe('on this computer · data of 2026-11-30');
    expect(onchanged).toHaveBeenCalledWith('yemen');
  });

  it('says its size before any download, and finds it on a press when it is not known', async () => {
    const api = {
      lookup: vi.fn(async (area, { check }) => ({ listed: true, packs: [{ ...YEMEN, megabytes: check ? 41 : null }], says: 'Masts aren’t in the map tiles.' })),
      start: vi.fn(),
      state: vi.fn(),
      cancel: vi.fn(),
    };
    const { root } = offer(api, { tag: 'man_made=mast' });
    await landed();
    expect(button(root, 'Download')).toBeUndefined();
    button(root, 'Find its size').click();
    await landed();
    expect(api.lookup).toHaveBeenLastCalledWith(AREA, { check: true, tag: 'man_made=mast' });
    expect(button(root, 'Download').textContent.trim()).toBe('Download · 41 MB');
  });

  it('says what failed: this computer’s packs, or Geofabrik’s list on the press', async () => {
    const api = { lookup: vi.fn(async () => Promise.reject(new Error(''))), start: vi.fn(), state: vi.fn(), cancel: vi.fn() };
    const { root } = offer(api);
    await landed();
    button(root, 'Every OpenStreetMap tag').click();
    flushSync();
    expect(root.textContent).toContain('The packs on this computer could not be read');
    expect(root.textContent).not.toContain('Geofabrik’s list could not be read');
  });

  it('keeps the last lookup asked, and asks nothing more once gone', async () => {
    let land;
    const slow = new Promise((resolve) => (land = resolve));
    const api = {
      lookup: vi.fn(async (area, { tag }) => (tag === 'man_made=mast' ? slow : { listed: true, packs: [YEMEN], says: 'Chimneys aren’t in the map tiles.' })),
      start: vi.fn(async () => ({ ...YEMEN, state: 'downloading', progress: { bytes: 1, total: 4 } })),
      state: vi.fn(async () => ({ ...YEMEN, state: 'downloading', progress: { bytes: 2, total: 4 } })),
      cancel: vi.fn(),
    };
    const target = document.createElement('div');
    document.body.append(target);
    const timers = [];
    const props = $state({ area: AREA, tag: 'man_made=mast', api, later: (fn) => (timers.push(fn), timers.length), cancel: () => {} });
    const component = mount(PackOffer, { target, props });
    flushSync();
    props.tag = 'man_made=chimney';
    flushSync();
    await landed();
    land({ listed: true, packs: [], says: 'Masts aren’t in the map tiles.' });
    await landed();
    // the answer to the tag asked first lands last: it is dropped
    expect(target.querySelector('.lm-packs-says').textContent).toBe('Chimneys aren’t in the map tiles.');
    button(target, 'Download').click();
    await landed();
    const armed = timers.length;
    unmount(component);
    target.remove();
    await timers.at(-1)();
    expect(timers.length).toBe(armed);
  });

  it('removes a pack on this computer once confirmed, its size said, and says so for what it fed', async () => {
    const KEPT = { ...YEMEN, state: 'kept', megabytes: 44, dataDate: '2026-11-30' };
    const api = {
      lookup: vi.fn(async () => ({ listed: true, packs: [KEPT], says: '' })),
      start: vi.fn(),
      state: vi.fn(),
      cancel: vi.fn(),
      remove: vi.fn(async () => ({ ...YEMEN, state: 'none', megabytes: null, freedMb: 44 })),
    };
    const onchanged = vi.fn();
    const { root } = offer(api, { onchanged });
    await landed();
    button(root, 'Every OpenStreetMap tag').click();
    flushSync();
    const remove = button(root, 'Remove');
    expect(remove.textContent.trim()).toBe('Remove · 44 MB');
    remove.click();
    flushSync();
    // asked first, in the app's own dialog: nothing goes on the press alone
    expect(api.remove).not.toHaveBeenCalled();
    const dialog = document.querySelector('[role="alertdialog"]');
    expect(dialog.textContent).toContain('Remove the Yemen pack?');
    [...dialog.querySelectorAll('button')].find((b) => b.textContent.trim() === 'Remove · 44 MB').click();
    await landed();
    expect(api.remove).toHaveBeenCalledWith('yemen');
    expect(onchanged).toHaveBeenCalledWith('yemen');
    expect(document.querySelector('[role="alertdialog"]')).toBeNull();
    // gone from this computer: offered again, its size kept
    expect(button(root, 'Download').textContent.trim()).toBe('Download · 44 MB');
  });

  it('says why a pack cannot be removed while it downloads', async () => {
    const api = {
      lookup: vi.fn(async () => ({ listed: true, packs: [{ ...YEMEN, state: 'kept' }], says: '' })),
      start: vi.fn(),
      state: vi.fn(),
      cancel: vi.fn(),
      remove: vi.fn(async () => Promise.reject(new Error('This pack is downloading: stop it first.'))),
    };
    const onchanged = vi.fn();
    const { root } = offer(api, { onchanged });
    await landed();
    button(root, 'Every OpenStreetMap tag').click();
    flushSync();
    button(root, 'Remove').click();
    flushSync();
    [...document.querySelectorAll('[role="alertdialog"] button')].find((b) => b.textContent.trim() === 'Remove · 41 MB').click();
    await landed();
    expect(onchanged).not.toHaveBeenCalled();
    expect(root.textContent).toContain('This pack is downloading: stop it first.');
  });
});

