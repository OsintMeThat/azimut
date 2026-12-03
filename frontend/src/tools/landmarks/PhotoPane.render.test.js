// @vitest-environment happy-dom
/** The photo pane: a click asks what is there and puts a numbered clue; things off the frame; the lens. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import PhotoPane from './PhotoPane.svelte';
import { createLandmarksState } from './state.svelte.js';

function fakeApi(over = {}) {
  return {
    estimate: vi.fn(async () => ({ tiles: 1, cached: 0, megabytes: 1 })),
    prepare: vi.fn(),
    status: vi.fn(),
    cancel: vi.fn(async () => ({})),
    score: vi.fn(),
    coverage: vi.fn(),
    list: vi.fn(async () => []),
    read: vi.fn(),
    save: vi.fn(),
    create: vi.fn(),
    remove: vi.fn(),
    facts: vi.fn(async () => ({})),
    ...over,
  };
}

let live = [];
/** The pane 800 × 600 over a 4:3 photo: the photo fills it, so a pixel is a share of it. */
function pane(state, props = {}) {
  // happy-dom lays nothing out: the pane's size is read once, as it mounts
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(800);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(600);
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(PhotoPane, { target, props: { search: state, caseId: 'c1', ...props } });
  live.push({ component, target });
  flushSync();
  const box = target.querySelector('.lm-photo');
  target.querySelector('img')?.dispatchEvent(new Event('load'));
  flushSync();
  return { root: target, box };
}

function withPhoto(api = fakeApi()) {
  const state = createLandmarksState({ api });
  state.setPicture({ path: 'media/street.jpg', kind: 'image', title: 'street.jpg' }, 'c1');
  state.setSize({ width: 4000, height: 3000 });
  return state;
}

function press(node, type, x, y) {
  node.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, pointerId: 1 }));
  flushSync();
}
const click = (node, x, y) => {
  press(node, 'pointerdown', x, y);
  press(node, 'pointerup', x, y);
};
const kindButton = (root, label) => [...root.querySelectorAll('.lm-kind')].find((b) => b.textContent.trim() === label);

afterEach(() => {
  vi.restoreAllMocks();
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the photo pane', () => {
  it('asks for the photo while there is none', () => {
    const onchoose = vi.fn();
    const { root } = pane(createLandmarksState({ api: fakeApi() }), { onchoose });
    expect(root.textContent).toContain('Add the photo you want to place.');
    [...root.querySelectorAll('button')].find((b) => b.textContent.includes('Choose a photo')).click();
    expect(onchoose).toHaveBeenCalledTimes(1);
  });

  it('shows the case’s photo and says what a click does', () => {
    const { root } = pane(withPhoto());
    expect(root.querySelector('img').getAttribute('src')).toBe('/files/c1/media/street.jpg');
    expect(root.textContent).toContain('Click what the photo shows: a road, a church, a wood.');
  });

  it('asks what is there at a click, and puts a numbered clue in its kind’s colour', () => {
    const state = withPhoto();
    const { root, box } = pane(state);
    click(box, 200, 450);
    expect(root.querySelector('.lm-picker').textContent).toContain('What is here?');
    expect(root.querySelectorAll('.lm-kind')).toHaveLength(8);
    kindButton(root, 'Worship').click();
    flushSync();
    expect(root.querySelector('.lm-picker')).toBeNull();
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0]).toMatchObject({ kind: 'worship', click: { u: 0.25, v: 0.75 } });
    const marker = root.querySelector('[data-clue="c1"]');
    expect(marker.textContent).toBe('1');
    expect(marker.getAttribute('style')).toContain('#ff7ad9');
    // the clue picked says where it stands
    expect(root.querySelector('.lm-tag').textContent).toContain('Worship');
    expect(root.querySelector('.lm-tag').textContent).toMatch(/° left ±\d+°/);
    expect(root.querySelector('.lm-bearing')).not.toBeNull();
  });

  it('picks a kind by its number key, and closes on Escape', () => {
    const state = withPhoto();
    const { root, box } = pane(state);
    click(box, 400, 300);
    root.querySelector('.lm-picker').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    flushSync();
    expect(root.querySelector('.lm-picker')).toBeNull();
    click(box, 400, 300);
    root.querySelector('.lm-picker').dispatchEvent(new KeyboardEvent('keydown', { key: '1', bubbles: true }));
    flushSync();
    expect(state.clues[0].kind).toBe('road');
  });

  it('moves a clue dragged, and asks nothing', () => {
    const state = withPhoto();
    state.addClue('tower', { click: { u: 0.5, v: 0.5 } });
    const { root, box } = pane(state);
    const marker = root.querySelector('[data-clue="c1"] circle');
    press(marker, 'pointerdown', 400, 300);
    press(box, 'pointermove', 600, 150);
    press(box, 'pointerup', 600, 150);
    expect(state.clues[0].click).toEqual({ u: 0.75, v: 0.25 });
    expect(root.querySelector('.lm-picker')).toBeNull();
  });

  it('deletes the clue picked with Delete', () => {
    const state = withPhoto();
    state.addClue('tower', { click: { u: 0.5, v: 0.5 } });
    const { box } = pane(state);
    box.dispatchEvent(new KeyboardEvent('keydown', { key: 'Delete', bubbles: true }));
    flushSync();
    expect(state.clues).toHaveLength(0);
  });

  it('adds a thing off the frame on its side, shown along that edge', () => {
    const state = withPhoto();
    const { root } = pane(state);
    const left = [...root.querySelectorAll('.lm-bottom button')].find((b) => b.textContent.trim() === 'Left');
    left.click();
    flushSync();
    expect(root.querySelector('.lm-picker').textContent).toContain('Off the frame, left: what is there?');
    kindButton(root, 'Water').click();
    flushSync();
    expect(state.clues[0]).toMatchObject({ kind: 'water', side: 'left', click: null });
    const chip = root.querySelector('.lm-off.left .lm-chip');
    expect(chip.getAttribute('aria-label')).toBe('Clue 1: Water, off the frame left');
  });

  it('ticks the lens in Find’s words, or as the file says it', async () => {
    const state = withPhoto(fakeApi({ facts: vi.fn(async () => ({ focal35_mm: 26 })) }));
    await vi.waitFor(() => expect(state.lens.file).toBe(true));
    const { root } = pane(state);
    const lens = [...root.querySelectorAll('[aria-label="The lens"] button')];
    // a phone's 26 mm across a 4:3 frame
    expect(lens.map((b) => b.textContent.trim())).toEqual(['File · 67°', '×0.5', '×1', '×2–3', '×5+']);
    expect(lens[0].getAttribute('aria-pressed')).toBe('true');
    lens[2].click();
    flushSync();
    expect(state.lens).toEqual({ zoom: ['normal'], file: false });
    expect(lens[2].getAttribute('aria-pressed')).toBe('true');
    expect(lens[0].getAttribute('aria-pressed')).toBe('false');
  });

  it('says a panorama Azimut stitched as the stitch says it', async () => {
    const state = createLandmarksState({ api: fakeApi({ facts: vi.fn(async () => ({ panorama: { degrees: 140 } })) }) });
    state.setPicture({ path: 'media/pano.jpg', kind: 'image', title: 'pano.jpg' }, 'c1');
    await vi.waitFor(() => expect(state.lens.file).toBe(true));
    const { root } = pane(state);
    const chip = root.querySelector('[aria-label="The lens"] button');
    expect(chip.textContent.trim()).toBe('Panorama · 140°');
    expect(chip.getAttribute('aria-pressed')).toBe('true');
  });

  it('shows a file read in this browser while no case is open', () => {
    const state = createLandmarksState({ api: fakeApi(), dropUrl: () => {} });
    state.setPicture({ url: 'blob:local-photo', kind: 'image', title: 'local.jpg' }, null);
    const { root } = pane(state, { caseId: null });
    expect(root.querySelector('img').getAttribute('src')).toBe('blob:local-photo');
    expect(root.textContent).not.toContain('Opening…');
  });

  it('never shows the frame of the video before over the one read now', async () => {
    let landFrame;
    const fetch = vi.fn(async (url) => {
      if (String(url).includes('/inspect/probe')) return { ok: true, status: 200, json: async () => ({ duration: 10, fps: 25, width: 640, height: 360 }) };
      return new Promise((resolve) => (landFrame = () => resolve({ ok: true, status: 200, blob: async () => new Blob(['png']) })));
    });
    vi.stubGlobal('fetch', fetch);
    const made = vi.spyOn(URL, 'createObjectURL').mockReturnValue('blob:frame');
    vi.spyOn(URL, 'revokeObjectURL').mockImplementation(() => {});
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/old.mkv', kind: 'video', title: 'old.mkv' }, 'c1');
    const { root } = pane(state);
    // the browser cannot play it: the app is asked for its frame
    root.querySelector('video').dispatchEvent(new Event('error'));
    await vi.waitFor(() => expect(landFrame).toBeTypeOf('function'));
    state.setPicture({ path: 'media/new.mp4', kind: 'video', title: 'new.mp4' }, 'c1');
    flushSync();
    landFrame();
    await new Promise((resolve) => setTimeout(resolve, 0));
    flushSync();
    expect(made).not.toHaveBeenCalled();
    expect(root.querySelector('img')).toBeNull();
    expect(root.querySelector('video').getAttribute('src')).toBe('/files/c1/media/new.mp4');
    vi.unstubAllGlobals();
  });

  it('reads a video at the moment the slider says', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/clip.mp4', kind: 'video', title: 'clip.mp4' }, 'c1');
    const { root } = pane(state);
    const video = root.querySelector('video');
    expect(video.getAttribute('src')).toBe('/files/c1/media/clip.mp4');
    expect(root.querySelector('[aria-label="The moment read"]')).not.toBeNull();
    expect(root.querySelector('[aria-label="The moment read"]').textContent).toContain('0:00.0');
  });
});
