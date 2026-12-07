// @vitest-environment happy-dom
/** The bar over the photo and the plan: where it was taken from, the tools, the magnet, undo and redo. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import DrawBar from './DrawBar.svelte';
import { createLandmarksState } from './state.svelte.js';

function fakeApi(over = {}) {
  return { estimate: vi.fn(async () => ({})), facts: vi.fn(async () => ({})), list: vi.fn(async () => []), cancel: vi.fn(async () => ({})), ...over };
}

let live = [];
function bar(state, props = {}, width = 800) {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(width);
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(DrawBar, { target, props: { search: state, caseId: 'c1', ...props } });
  live.push({ component, target });
  flushSync();
  return target;
}
const withPhoto = (api = fakeApi()) => {
  const state = createLandmarksState({ api });
  state.setPicture({ path: 'media/street.jpg', kind: 'image', title: 'street.jpg' }, 'c1');
  return state;
};
const labels = (root, group) => [...root.querySelectorAll(`[aria-label="${group}"] button`)].map((b) => b.getAttribute('aria-label'));
const byLabel = (root, label) => root.querySelector(`[aria-label="${label}"]`);
const landed = async () => {
  await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};

afterEach(() => {
  vi.restoreAllMocks();
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the drawing bar', () => {
  it('says where the photo was taken from, the tools for both the photo and the plan, the magnet, undo and redo', () => {
    const root = bar(withPhoto());
    expect(root.querySelector('[role="toolbar"]').getAttribute('aria-label')).toBe('Draw on the photo and the plan');
    expect(labels(root, 'Where it was taken from')).toEqual(['From the ground', 'From above', 'Pattern']);
    expect([...root.querySelectorAll('[aria-label="Where it was taken from"] button')].map((b) => b.textContent.trim())).toEqual(['Ground', 'Above', 'Pattern']);
    expect(labels(root, 'Tools')).toEqual(['Point', 'Line', 'Outline', 'Horizon']);
    expect(byLabel(root, 'Line').getAttribute('aria-pressed')).toBe('true');
    expect(byLabel(root, 'Line').getAttribute('title')).toBe('Draw along a road, a track or a rail (L)');
    expect(byLabel(root, 'Snap to the edges in the picture').getAttribute('aria-pressed')).toBe('true');
    expect(byLabel(root, 'Undo').disabled).toBe(true);
    expect(byLabel(root, 'Redo').disabled).toBe(true);
    // no smart drawing switch: a stroke is tidied, its card gives it back as drawn
    expect(byLabel(root, 'Smart drawing')).toBeNull();
  });

  it('puts a tool out and away, and the mode switched', () => {
    const state = withPhoto();
    const root = bar(state);
    byLabel(root, 'Outline').click();
    flushSync();
    expect(state.tool).toBe('outline');
    byLabel(root, 'Outline').click();
    flushSync();
    expect(state.tool).toBeNull();
    byLabel(root, 'From above').click();
    flushSync();
    expect(state.mode).toBe('above');
    // from above, nothing stands alone to click
    expect(labels(root, 'Tools')).toEqual(['Line', 'Outline', 'Horizon']);
  });

  it('turns the magnet, and keeps it off for a file the case does not hold', () => {
    const state = withPhoto();
    const root = bar(state);
    byLabel(root, 'Snap to the edges in the picture').click();
    flushSync();
    expect(state.magnet).toBe(false);
    const local = createLandmarksState({ api: fakeApi(), dropUrl: () => {} });
    local.setPicture({ url: 'blob:here', kind: 'image', title: 'here.jpg' }, null);
    const alone = bar(local, { caseId: null });
    const off = byLabel(alone, 'Snap to the edges in the picture');
    expect(off.disabled).toBe(true);
    expect(off.getAttribute('title')).toBe('Only a picture in the case snaps to its edges');
  });

  it('takes an edit back and does it again', () => {
    const state = withPhoto();
    const root = bar(state);
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    flushSync();
    byLabel(root, 'Undo').click();
    flushSync();
    expect(state.clues).toHaveLength(0);
    byLabel(root, 'Redo').click();
    flushSync();
    expect(state.clues).toHaveLength(1);
  });

  it('waits for a photo before any tool, a pattern needing none, and goes back from a pattern with no photo', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = bar(state);
    expect([...root.querySelectorAll('[aria-label="Tools"] button')].every((b) => b.disabled)).toBe(true);
    byLabel(root, 'Pattern').click();
    flushSync();
    expect(state.mode).toBe('pattern');
    // a pattern is listed, not drawn: no tools, no magnet
    expect(root.querySelector('[aria-label="Tools"]')).toBeNull();
    expect(byLabel(root, 'Snap to the edges in the picture')).toBeNull();
    expect(byLabel(root, 'Undo')).not.toBeNull();
    // no dead end: the ground and above stay open, their pane asking for the photo
    expect(byLabel(root, 'From the ground').disabled).toBe(false);
    expect(byLabel(root, 'From above').disabled).toBe(false);
    byLabel(root, 'From the ground').click();
    flushSync();
    expect(state.mode).toBe('ground');
  });

  it('rings the switch when the file says a drone took it', async () => {
    const api = fakeApi({ aboveMeta: vi.fn(async () => ({ suggest: { view: 'nadir', height_m: [90, 110] } })) });
    const state = withPhoto(api);
    await landed();
    const root = bar(state);
    expect(root.querySelector('.lm-drawbar-mode').classList.contains('told')).toBe(true);
    expect(byLabel(root, 'From above').getAttribute('title')).toBe('The file says a drone took it: read it from above');
    state.setMode('above');
    flushSync();
    expect(root.querySelector('.lm-drawbar-mode').classList.contains('told')).toBe(false);
  });

  it('folds its words into icons in a narrow column, the tools keeping theirs longest, the names kept', () => {
    const narrow = bar(withPhoto(), {}, 420);
    expect(byLabel(narrow, 'Line').textContent.trim()).toBe('');
    expect(byLabel(narrow, 'From the ground').textContent.trim()).toBe('');
    expect(byLabel(narrow, 'From the ground').getAttribute('title')).toBe('A photo taken on the ground: its clues are read through the horizon');
    // a column of the owner's usual width: the tools say their words, the mode its icons
    const usual = bar(withPhoto(), {}, 614);
    expect(byLabel(usual, 'Line').textContent.trim()).toBe('Line');
    expect(byLabel(usual, 'From the ground').textContent.trim()).toBe('');
  });

  it('shows the magnet as a quiet toggle, outlined while on, never filled', () => {
    const root = bar(withPhoto());
    const magnet = byLabel(root, 'Snap to the edges in the picture');
    expect(magnet.classList.contains('lm-drawbar-toggle')).toBe(true);
    expect(magnet.classList.contains('on')).toBe(true);
  });
});
