// @vitest-environment happy-dom
/** How the photo was taken, under the plan: the camera as the analyst knows it, the lens unknown or said, and what the search read. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import CameraRow from './CameraRow.svelte';
import { createLandmarksState, ESTIMATE_MS, POLL_MS, RESCORE_MS } from './state.svelte.js';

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
  it('tries lenses while none is ticked, said in one plain line, and stops for a lens ticked', () => {
    const state = withPhoto();
    const root = row(state);
    expect(lens(root).map((b) => b.textContent.trim())).toEqual(['×0.5', '×1', '×2–3', '×5+']);
    // searched by default: one line, and the press beside it
    expect(state.lens.search).toBe(true);
    expect(root.querySelector('.lm-camera-tries span').textContent).toBe("Lens unknown: the search tries 55°–100°, a phone's ×1 to ×0.5.");
    expect(root.querySelectorAll('.lm-camera > *')).toHaveLength(2);
    const tries = () => [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Try lenses');
    expect(tries().getAttribute('aria-pressed')).toBe('true');
    // pressed off: every bearing loose, said plainly
    tries().click();
    flushSync();
    expect(state.lens.search).toBe(false);
    expect(root.querySelector('.lm-camera-tries span').textContent).toBe('Lens unknown: every bearing is loose.');
    tries().click();
    flushSync();
    // a lens ticked: nothing to try, nothing more said
    lens(root)[1].click();
    flushSync();
    expect(state.lens).toEqual({ zoom: ['normal'], file: false, read: null, search: false });
    expect(tries()).toBeUndefined();
    expect(root.querySelector('.lm-camera-tries')).toBeNull();
    // two words ticked: a range between them
    lens(root)[2].click();
    flushSync();
    expect(state.lens.zoom).toEqual(['normal', 'zoomed']);
    // unticked again: back to trying
    lens(root)[1].click();
    lens(root)[2].click();
    flushSync();
    expect(state.lens).toEqual({ zoom: [], file: false, read: null, search: true });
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
    expect(state.lens).toEqual({ zoom: ['normal'], file: false, read: null, search: false });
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

  it('names the camera: a phone, Street View with its wide lens, a roof, a drone typed, or a height unknown', () => {
    const state = withPhoto();
    const root = row(state);
    const eye = root.querySelector('[aria-label="The camera, and how high it stood"]');
    expect([...eye.querySelectorAll('option')].map((o) => o.textContent.trim())).toEqual(['Phone · 1.6 m', 'Street View · 2.5 m, wide', 'Roof · 8 m', 'Drone', 'Unknown height']);
    const pick = (value) => {
      eye.value = value;
      eye.dispatchEvent(new Event('change', { bubbles: true }));
      flushSync();
    };
    pick('vehicle');
    // Street View ticks its wide lens with its height
    expect(state.camera).toMatchObject({ eye: 'vehicle', eye_height_m: 2.5 });
    expect(state.lens.zoom).toEqual(['wide']);
    pick('roof');
    expect(state.camera).toMatchObject({ eye: 'roof', eye_height_m: 8 });
    expect(root.querySelector('[aria-label="Drone height in metres"]')).toBeNull();
    pick('drone');
    const typed = root.querySelector('[aria-label="Drone height in metres"]');
    // as high as a height is taken anywhere else
    expect(typed.getAttribute('max')).toBe('1000');
    typed.value = '120';
    typed.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.camera).toMatchObject({ eye: 'drone', eye_height_m: 120 });
    pick('unknown');
    expect(state.camera.eye).toBe('unknown');
    // the lens Street View ticked stays: only a height unknown is said
    expect(root.querySelector('.lm-camera-tries span').textContent).toBe('Height unknown: the search tries 1.6, 2.5 and 8 m.');
  });

  it('offers Street View for a picture as wide as a browser’s view or named so, never taking it unasked', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/capture.png', kind: 'image', title: 'capture.png' }, 'c1');
    state.setSize({ width: 1900, height: 950 });
    const root = row(state);
    const offer = root.querySelector('.lm-camera-offer');
    expect(offer.textContent).toContain('Looks like Street View: as wide as a browser’s view.');
    expect(state.camera.eye).toBe('standing');
    [...offer.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Use Street View').click();
    flushSync();
    expect(state.camera.eye).toBe('vehicle');
    expect(root.querySelector('.lm-camera-offer')).toBeNull();
    // said no to: the offer goes for this picture
    const other = createLandmarksState({ api: fakeApi() });
    other.setPicture({ path: 'media/streetview-1.jpg', kind: 'image', title: 'streetview-1.jpg' }, 'c1');
    other.setSize({ width: 1600, height: 900 });
    const second = row(other);
    expect(second.querySelector('.lm-camera-offer').textContent).toContain('its name says so.');
    second.querySelector('[aria-label="Not Street View"]').click();
    flushSync();
    expect(second.querySelector('.lm-camera-offer')).toBeNull();
    // a phone's 4:3 photo, a dashcam's 16:9 and a screenshot pasted from a feed are not offered it
    expect(withPhoto().streetLike).toBe('');
    const dash = createLandmarksState({ api: fakeApi() });
    dash.setPicture({ path: 'media/dash.jpg', kind: 'image', title: 'Pasted photo' }, 'c1');
    dash.setSize({ width: 1920, height: 1080 });
    expect(dash.streetLike).toBe('');
  });

  it('offers what the search read of the camera, and takes it on Use it', async () => {
    vi.useFakeTimers();
    try {
      const AREA = [{ lat: 48.1, lon: 2.5 }, { lat: 48.12, lon: 2.5 }, { lat: 48.12, lon: 2.53 }, { lat: 48.1, lon: 2.53 }];
      const api = fakeApi({
        estimate: vi.fn(async () => ({ tiles: 12, cached: 12, megabytes: 0, too_big: false })),
        prepare: vi.fn(async () => ({ id: 'p1', state: 'done', tiles: 12, done: 12 })),
        status: vi.fn(async () => ({ state: 'done' })),
        score: vi.fn(async () => ({ of: 1, levels: [{ matched: 1, places: 3 }], spots: [{ lat: 48.11, lon: 2.51, heading: 30, matched: 1, of: 1, fitted: { fov_deg: 74.6, eye_height_m: 2.4 } }], all_but_one: [] })),
      });
      const state = withPhoto(api);
      state.setEye('unknown');
      state.setLens({ search: true });
      state.addClue('tower', { click: { u: 0.6, v: 0.4 } });
      state.setArea(AREA);
      await vi.advanceTimersByTimeAsync(ESTIMATE_MS + POLL_MS + RESCORE_MS + 50);
      // the lens and the height unknown: the score asks the search to read both
      expect(api.score.mock.calls.at(-1)[0].laid_with).toMatchObject({ search_lens: true, search_height: true, eye_height_m: 1.6, eye: 'standing' });
      expect(state.fitted).toEqual({ fov_deg: 75, eye_height_m: 2.4 });
      const root = row(state);
      const offer = root.querySelector('.lm-camera-offer.read');
      expect(offer.textContent).toContain("Lens: about 75°, a phone's ×1 · Height: about 2.4 m");
      [...offer.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Use it').click();
      flushSync();
      expect(state.lens).toEqual({ zoom: [], file: false, read: 75, search: false });
      expect(state.camera).toMatchObject({ eye: 'vehicle', eye_height_m: 2.5 });
      expect(lens(root).map((b) => b.textContent.trim())).toContain('Read · 75°');
      expect(root.querySelector('.lm-camera-offer.read')).toBeNull();
      // both said now: the score asks nothing of the camera
      await vi.advanceTimersByTimeAsync(RESCORE_MS + 50);
      expect(api.score.mock.calls.at(-1)[0].laid_with).toMatchObject({ search_lens: false, search_height: false });
      // the read lens let go: back to trying lenses
      lens(root).find((b) => b.textContent.trim() === 'Read · 75°').click();
      flushSync();
      expect(state.lens).toEqual({ zoom: [], file: false, read: null, search: true });
    } finally {
      vi.useRealTimers();
    }
  });

  it('offers the reading on the camera row only while the best place stands alone, and says the lenses it tries', async () => {
    vi.useFakeTimers();
    try {
      const AREA = [{ lat: 48.1, lon: 2.5 }, { lat: 48.12, lon: 2.5 }, { lat: 48.12, lon: 2.53 }, { lat: 48.1, lon: 2.53 }];
      const tied = { against: 0, matched: 1, places: 9, shown: 5, says: '9 places match the clue with nothing against: the 5 the drawing fits best are shown.' };
      const api = fakeApi({
        estimate: vi.fn(async () => ({ tiles: 12, cached: 12, megabytes: 0, too_big: false })),
        prepare: vi.fn(async () => ({ id: 'p1', state: 'done', tiles: 12, done: 12 })),
        status: vi.fn(async () => ({ state: 'done' })),
        score: vi.fn(async () => ({ of: 1, levels: [{ matched: 1, places: 9 }], tied, spots: [{ lat: 48.11, lon: 2.51, heading: 30, matched: 1, of: 1, fitted: { fov_deg: 70, eye_height_m: 1.6 } }], all_but_one: [] })),
      });
      const state = withPhoto(api);
      const root = row(state);
      const tries = [...root.querySelectorAll('button')].find((one) => one.textContent.trim() === 'Try lenses');
      tries.click();
      flushSync();
      expect(tries.getAttribute('title')).toBe("Tries 55°–100°, a phone's ×1 to ×0.5: each spot says the one that fits there");
      tries.click();
      state.addClue('tower', { click: { u: 0.6, v: 0.4 } });
      state.setArea(AREA);
      await vi.advanceTimersByTimeAsync(ESTIMATE_MS + POLL_MS + RESCORE_MS + 50);
      flushSync();
      expect(state.fitted).toMatchObject({ fov_deg: 70 });
      // tied: the reading is one among many, offered on each spot card instead
      expect(root.querySelector('.lm-camera-offer.read')).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it('keeps a tied lens reading off the camera row, offered on its spot card instead', async () => {
    vi.useFakeTimers();
    try {
      const AREA = [{ lat: 48.1, lon: 2.5 }, { lat: 48.12, lon: 2.5 }, { lat: 48.12, lon: 2.53 }, { lat: 48.1, lon: 2.53 }];
      const says = 'Read through a lens about 70° wide, the eye about 1.6 m up: others fit about as well here, this one a little better.';
      const api = fakeApi({
        estimate: vi.fn(async () => ({ tiles: 12, cached: 12, megabytes: 0, too_big: false })),
        prepare: vi.fn(async () => ({ id: 'p1', state: 'done', tiles: 12, done: 12 })),
        status: vi.fn(async () => ({ state: 'done' })),
        score: vi.fn(async () => ({ of: 1, levels: [{ matched: 1, places: 1 }], spots: [{ lat: 48.11, lon: 2.51, heading: 30, matched: 1, of: 1, fitted: { fov_deg: 70, eye_height_m: 1.6, tied: true, says } }], all_but_one: [] })),
      });
      const state = withPhoto(api);
      const root = row(state);
      state.addClue('tower', { click: { u: 0.6, v: 0.4 } });
      state.setArea(AREA);
      await vi.advanceTimersByTimeAsync(ESTIMATE_MS + POLL_MS + RESCORE_MS + 50);
      flushSync();
      expect(state.fitted).toEqual({ fov_deg: 70, tied: true, says });
      expect(root.querySelector('.lm-camera-offer.read')).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});
