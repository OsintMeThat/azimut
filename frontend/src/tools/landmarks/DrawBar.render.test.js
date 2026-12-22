// @vitest-environment happy-dom
/** The bar over the photo and its plan: what to search by, what the picture is, the tools, the magnet, undo and redo. */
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
const withFrame = (api = fakeApi()) => {
  const state = withPhoto(api);
  state.setMode('above');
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
  it('asks what to search by, then what the picture is, its tools, undo and redo', () => {
    const root = bar(withPhoto());
    expect(root.querySelector('[role="toolbar"]').getAttribute('aria-label')).toBe('Draw on the photo and the plan');
    expect(labels(root, 'What to search by')).toEqual(['From above', 'Pattern']);
    expect(byLabel(root, 'From above').getAttribute('aria-pressed')).toBe('true');
    expect(labels(root, 'What the picture is')).toEqual(['Ground photo', 'Drone frame']);
    expect(byLabel(root, 'Ground photo').getAttribute('aria-pressed')).toBe('true');
    // a plan drawn from memory has no horizon to draw, and nothing in the picture to snap to
    expect(labels(root, 'Tools')).toEqual(['Point', 'Line', 'Outline']);
    expect(byLabel(root, 'Snap to the edges in the picture')).toBeNull();
    expect(byLabel(root, 'Line').getAttribute('aria-pressed')).toBe('true');
    expect(byLabel(root, 'Line').getAttribute('title')).toBe('Draw along a road, a track or a rail (L)');
    expect(byLabel(root, 'Undo').disabled).toBe(true);
    expect(byLabel(root, 'Redo').disabled).toBe(true);
  });

  it('puts a tool out and away, and says the picture is a drone’s', () => {
    const state = withPhoto();
    const root = bar(state);
    byLabel(root, 'Outline').click();
    flushSync();
    expect(state.tool).toBe('outline');
    byLabel(root, 'Outline').click();
    flushSync();
    expect(state.tool).toBeNull();
    byLabel(root, 'Drone frame').click();
    flushSync();
    expect(state.mode).toBe('above');
    // from above, nothing stands alone to click
    expect(labels(root, 'Tools')).toEqual(['Line', 'Outline', 'Horizon']);
  });

  it('turns the magnet, and keeps it off for a file the case does not hold', () => {
    const state = withFrame();
    const root = bar(state);
    byLabel(root, 'Snap to the edges in the picture').click();
    flushSync();
    expect(state.magnet).toBe(false);
    const local = createLandmarksState({ api: fakeApi(), dropUrl: () => {} });
    local.setPicture({ url: 'blob:here', kind: 'image', title: 'here.jpg' }, null);
    local.setMode('above');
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

  it('draws on the sheet with no photo, a drone’s frame waiting for its picture, and goes back from a pattern to the one before', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const root = bar(state);
    const shut = () => [...root.querySelectorAll('[aria-label="Tools"] button')].map((b) => b.disabled);
    expect(shut()).toEqual([false, false, false]);
    byLabel(root, 'Drone frame').click();
    flushSync();
    expect(shut()).toEqual([true, true, true]);
    byLabel(root, 'Pattern').click();
    flushSync();
    expect(state.mode).toBe('pattern');
    // a pattern is listed, not drawn: no picture to say, no tools, no magnet
    expect(byLabel(root, 'What the picture is')).toBeNull();
    expect(byLabel(root, 'Tools')).toBeNull();
    expect(byLabel(root, 'Snap to the edges in the picture')).toBeNull();
    expect(byLabel(root, 'Undo')).not.toBeNull();
    byLabel(root, 'From above').click();
    flushSync();
    expect(state.mode).toBe('above');
    byLabel(root, 'Ground photo').click();
    flushSync();
    byLabel(root, 'Pattern').click();
    flushSync();
    byLabel(root, 'From above').click();
    flushSync();
    expect(state.mode).toBe('ground');
  });

  it('rings the switch when the file says a drone took it', async () => {
    const api = fakeApi({ aboveMeta: vi.fn(async () => ({ suggest: { view: 'nadir', height_m: [90, 110] } })) });
    const state = withPhoto(api);
    await landed();
    const root = bar(state);
    expect(root.querySelector('.lm-drawbar-mode').classList.contains('told')).toBe(true);
    expect(byLabel(root, 'Drone frame').getAttribute('title')).toBe('The file says a drone took it: trace the frame itself');
    state.setMode('above');
    flushSync();
    expect(root.querySelector('.lm-drawbar-mode').classList.contains('told')).toBe(false);
  });

  it('folds its tools into icons in a narrow column, the names kept, the picture’s two losing theirs icons first', () => {
    const narrow = bar(withPhoto(), {}, 520);
    expect(byLabel(narrow, 'Line').textContent.trim()).toBe('');
    expect(byLabel(narrow, 'Ground photo').textContent.trim()).toBe('Photo');
    expect(byLabel(narrow, 'Ground photo').querySelector('svg')).toBeNull();
    expect(byLabel(narrow, 'Ground photo').getAttribute('title')).toContain('draw what it shows as it lies seen from above');
    const wide = bar(withPhoto(), {}, 700);
    expect(byLabel(wide, 'Line').textContent.trim()).toBe('Line');
    expect(byLabel(wide, 'Ground photo').querySelector('svg')).not.toBeNull();
  });

  it('shows the magnet as a quiet toggle, outlined while on, never filled', () => {
    const root = bar(withFrame());
    const magnet = byLabel(root, 'Snap to the edges in the picture');
    expect(magnet.classList.contains('lm-drawbar-toggle')).toBe(true);
    expect(magnet.classList.contains('on')).toBe(true);
  });
});
