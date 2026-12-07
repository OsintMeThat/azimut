// @vitest-environment happy-dom
/** From above: the traced layout laid flat, its scale bar, what is said of the frame, the element picked. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import DrawAbovePreview from './DrawAbovePreview.svelte';
import { createLandmarksState } from './state.svelte.js';

function fakeApi() {
  return { estimate: vi.fn(async () => ({})), facts: vi.fn(async () => ({})), list: vi.fn(async () => []), cancel: vi.fn(async () => ({})) };
}

let live = [];
function preview(state, props = {}) {
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function () {
    return this.classList?.contains('ap-field') ? 300 : 460;
  });
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(DrawAbovePreview, { target, props: { search: state, ...props } });
  live.push({ component, target });
  flushSync();
  return target;
}

/** A drone's frame, 1000 × 750: two roads crossing, two houses. */
function traced() {
  const state = createLandmarksState({ api: fakeApi() });
  state.setPicture({ path: 'media/dji.jpg', kind: 'image' }, 'c1');
  state.setSize({ width: 1000, height: 750 });
  state.setMode('above');
  state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.05, 0.5], [0.95, 0.52]], tidy: false });
  state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.5, 0.05], [0.49, 0.95]], tidy: false });
  state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.2, 0.2], [0.3, 0.2], [0.3, 0.3], [0.2, 0.3]], tidy: false });
  state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.65, 0.65], [0.75, 0.65], [0.75, 0.75], [0.65, 0.75]], tidy: false });
  return state;
}
const button = (root, label) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim() === label || b.getAttribute('aria-label') === label);
const type = (input, value) => {
  input.value = String(value);
  input.dispatchEvent(new Event(input.type === 'range' ? 'input' : 'change', { bubbles: true }));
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

describe('the layout from above', () => {
  it('waits for the first thing traced, with no eye and no rings', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('above');
    const root = preview(state);
    expect(root.textContent).toContain('Seen from above, the frame is a map: trace its roads and houses.');
    expect(root.querySelector('.lm-eye')).toBeNull();
    expect(root.querySelector('.lm-ring')).toBeNull();
  });

  it('lays what is traced flat, its scale from the houses said with a bar in metres', () => {
    const root = preview(traced());
    expect(root.querySelectorAll('.ap-el')).toHaveLength(4);
    expect(root.querySelectorAll('polygon.ap-shape')).toHaveLength(2);
    expect([...root.querySelectorAll('.ap-badge text')].map((t) => t.textContent)).toEqual(['1', '2', '3', '4']);
    expect(root.querySelector('.ap-scale').textContent).toMatch(/\d+–\d+ m/);
    expect(root.querySelector('.ap-note').textContent).toContain('Scale from the houses');
  });

  it('says what the search needs when nothing gives the scale', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    const root = preview(state);
    expect(root.querySelector('.ap-say').textContent).toContain('The search needs a scale');
    // what the analyst may know folds under one button, every field optional
    expect(root.querySelector('[aria-label="Lowest height in metres"]')).toBeNull();
    const know = button(root, 'If you know it');
    expect(know.getAttribute('aria-expanded')).toBe('false');
    know.click();
    flushSync();
    expect(root.querySelector('.ap-know-box').textContent).toContain('All optional');
    type(root.querySelector('[aria-label="Lowest height in metres"]'), 90);
    type(root.querySelector('[aria-label="Highest height in metres"]'), 120);
    expect(state.above.height_m).toEqual([90, 120]);
    expect(root.querySelector('.ap-say')).toBeNull();
    expect(root.querySelector('.ap-scale')).not.toBeNull();
  });

  it('says how the camera looked: oblique with a tilt, or tilted by the horizon drawn', () => {
    const state = traced();
    const root = preview(state);
    button(root, 'Oblique').click();
    flushSync();
    expect(state.above).toMatchObject({ view: 'oblique', tilt_deg: 30 });
    type(root.querySelector('[aria-label="Tilt from straight down in degrees"]'), 45);
    expect(state.above.tilt_deg).toBe(45);
    state.setHorizon({ v: -0.3, roll: 0 });
    flushSync();
    expect(root.textContent).toContain('Tilt from the horizon');
    button(root, 'Let the horizon go').click();
    flushSync();
    expect(state.above.horizon).toBeNull();
    button(root, 'If you know it').click();
    flushSync();
    type(root.querySelector('[aria-label="Lens width in degrees"]'), 82);
    expect(state.above.lens).toEqual({ hfov_deg: 82 });
    type(root.querySelector('[aria-label="Facing in degrees"]'), 212);
    expect(state.above.turn).toEqual({ deg: 212, give_deg: 10 });
    expect(root.querySelector('.ap-north')).not.toBeNull();
    type(root.querySelector('[aria-label="Fewest metres per pixel"]'), 0.1);
    expect(state.above.scale).toEqual({ metres_per_px_min: 0.1, metres_per_px_max: 0.1 });
    // something said there keeps it open
    expect(button(root, 'If you know it').getAttribute('aria-expanded')).toBe('true');
  });

  it('fades an element switched off, kept in the layout', () => {
    const state = traced();
    state.setOff('e2', true);
    const root = preview(state);
    const els = [...root.querySelectorAll('.ap-el')];
    expect(els).toHaveLength(4);
    expect(els.filter((el) => el.classList.contains('off'))).toHaveLength(1);
    // and the search is asked without it
    expect(state.sentItems.map((one) => one.id)).not.toContain('e2');
    expect(state.pattern.elements.map((one) => one.id)).toContain('e2');
  });

  it('takes a drag of the tilt slider back as one edit', () => {
    const state = traced();
    state.setAbove({ view: 'oblique', tilt_deg: 30 });
    const root = preview(state);
    const slider = root.querySelector('[aria-label="Tilt from straight down in degrees"]');
    slider.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }));
    for (const value of [31, 32, 33, 34]) type(slider, value);
    slider.dispatchEvent(new Event('change', { bubbles: true }));
    slider.dispatchEvent(new PointerEvent('pointerup', { bubbles: true }));
    flushSync();
    expect(state.above.tilt_deg).toBe(34);
    state.undo();
    expect(state.above.tilt_deg).toBe(30);
  });

  it('edits the element picked: its kind among those its form takes, its width on the ground, delete', () => {
    const state = traced();
    state.setFocus('e1');
    const root = preview(state);
    root.querySelector('[aria-label="Element 1: Road, change what it is"]').click();
    flushSync();
    expect([...root.querySelectorAll('.lm-kind')].map((b) => b.textContent.trim())).toEqual(['Road', 'Rail', 'Water']);
    [...root.querySelectorAll('.lm-kind')][1].click();
    flushSync();
    expect(state.items[0].kind).toBe('rail');
    type(root.querySelector('[aria-label="Width on the ground in metres"]'), 6);
    expect(state.items[0].width_m).toBe(6);
    expect(root.querySelector('.ap-where').textContent).toBe('a line · 6 m wide');
    root.querySelector('[aria-label="Delete element 1"]').click();
    flushSync();
    expect(state.items).toHaveLength(3);
  });

  it('picks what is pressed in the layout', () => {
    const state = traced();
    const root = preview(state);
    root.querySelector('[data-element="e3"]').dispatchEvent(new MouseEvent('click', { bubbles: true }));
    flushSync();
    expect(state.focus).toBe('e3');
    expect(root.querySelector('.ap-el.on')).not.toBeNull();
  });
});
