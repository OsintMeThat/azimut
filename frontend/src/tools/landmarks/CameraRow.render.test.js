// @vitest-environment happy-dom
/** How the photo was taken, under the plan: the lens in Find's words or the file's, what no lens costs, the eye. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import CameraRow from './CameraRow.svelte';
import { createLandmarksState } from './state.svelte.js';

function fakeApi(over = {}) {
  return { estimate: vi.fn(async () => ({})), facts: vi.fn(async () => ({})), list: vi.fn(async () => []), cancel: vi.fn(async () => ({})), ...over };
}

let live = [];
function row(state) {
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(CameraRow, { target, props: { search: state } });
  live.push({ component, target });
  flushSync();
  return target;
}
const withPhoto = (api = fakeApi()) => {
  const state = createLandmarksState({ api });
  state.setPicture({ path: 'media/street.jpg', kind: 'image', title: 'street.jpg' }, 'c1');
  state.setSize({ width: 4000, height: 3000 });
  return state;
};
const lens = (root) => [...root.querySelectorAll('[aria-label="The lens"] button')];

afterEach(() => {
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('how the photo was taken', () => {
  it('says what no lens costs each point, until one is ticked', () => {
    const state = withPhoto();
    const root = row(state);
    // one figure, one line, the same the coach says: the store's own cost
    const cost = root.querySelector('.lm-camera-cost');
    expect(cost.textContent).toBe(`±${state.lensCost}° on each point. Most phones: ×1.`);
    expect(cost.getAttribute('title')).toBe(`No lens: ±${state.lensCost}° on each point. Most phones: ×1.`);
    expect(state.lensCost).toBeGreaterThan(0);
    expect(lens(root).map((b) => b.textContent.trim())).toEqual(['×0.5', '×1', '×2–3', '×5+']);
    lens(root)[1].click();
    flushSync();
    expect(state.lens).toEqual({ zoom: ['normal'], file: false });
    expect(lens(root)[1].getAttribute('aria-pressed')).toBe('true');
    expect(root.querySelector('.lm-camera-cost')).toBeNull();
    expect(state.lensCost).toBe(0);
    // two words ticked: a range between them
    lens(root)[2].click();
    flushSync();
    expect(state.lens.zoom).toEqual(['normal', 'zoomed']);
  });

  it('ticks the lens the file says, or Find’s words in its place', async () => {
    const state = withPhoto(fakeApi({ facts: vi.fn(async () => ({ focal35_mm: 26 })) }));
    await vi.waitFor(() => expect(state.lens.file).toBe(true));
    const root = row(state);
    // a phone's 26 mm across a 4:3 frame
    expect(lens(root).map((b) => b.textContent.trim())).toEqual(['File · 67°', '×0.5', '×1', '×2–3', '×5+']);
    expect(lens(root)[0].getAttribute('aria-pressed')).toBe('true');
    lens(root)[2].click();
    flushSync();
    expect(state.lens).toEqual({ zoom: ['normal'], file: false });
    expect(lens(root)[0].getAttribute('aria-pressed')).toBe('false');
  });

  it('says a panorama Azimut stitched as the stitch says it', async () => {
    const state = createLandmarksState({ api: fakeApi({ facts: vi.fn(async () => ({ panorama: { degrees: 140 } })) }) });
    state.setPicture({ path: 'media/pano.jpg', kind: 'image', title: 'pano.jpg' }, 'c1');
    await vi.waitFor(() => expect(state.lens.file).toBe(true));
    const root = row(state);
    expect(lens(root)[0].textContent.trim()).toBe('Panorama · 140°');
    expect(lens(root)[0].getAttribute('aria-pressed')).toBe('true');
  });

  it('says where the eye stood, with each height, a drone’s typed', () => {
    const state = withPhoto();
    const root = row(state);
    const eye = root.querySelector('[aria-label="Where the eye stood"]');
    expect([...eye.querySelectorAll('option')].map((o) => o.textContent.trim())).toEqual(['Standing · 1.6 m', 'Vehicle · 2.5 m', 'Roof · 8 m', 'Drone']);
    eye.value = 'roof';
    eye.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.camera).toMatchObject({ eye: 'roof', eye_height_m: 8 });
    expect(root.querySelector('[aria-label="Drone height in metres"]')).toBeNull();
    eye.value = 'drone';
    eye.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    const typed = root.querySelector('[aria-label="Drone height in metres"]');
    typed.value = '120';
    typed.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.camera).toMatchObject({ eye: 'drone', eye_height_m: 120 });
  });
});
