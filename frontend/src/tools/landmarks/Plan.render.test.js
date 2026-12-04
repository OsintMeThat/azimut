// @vitest-environment happy-dom
/**
 * The plan: the eye in the middle, rings at round distances, drawable all round with the photo's tools;
 * a clicked clue's dot sliding along its ray; a drawn clue moved, pushed, turned and loosened by hand;
 * the bar that edits the clue picked.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import Plan from './Plan.svelte';
import { createLandmarksState } from './state.svelte.js';
import { BAND_METRES } from '../../lib/landmarks/clues.js';

function fakeApi() {
  return {
    estimate: vi.fn(async () => ({})),
    facts: vi.fn(async () => ({})),
    list: vi.fn(async () => []),
    cancel: vi.fn(async () => ({})),
  };
}

// the field 600 × 300: the eye in its middle, the plan framing what is drawn within 128 px of it
const EYE = { x: 300, y: 150 };
const FRAME_PX = 128;
const RAD = Math.PI / 180;

let live = [];
function plan(state, props = {}) {
  // happy-dom lays nothing out: the field is 600 × 300, the plan with its bar 600 × 420
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function () {
    return this.classList?.contains('lm-plan-field') ? 300 : 420;
  });
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(Plan, { target, props: { search: state, ...props } });
  live.push({ component, target });
  flushSync();
  return { root: target, field: target.querySelector('.lm-plan-field') };
}

function press(node, type, x, y, more = {}) {
  node.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, pointerId: 1, ...more }));
  flushSync();
}
function drag(node, field, points) {
  press(node, 'pointerdown', ...points[0]);
  for (const p of points.slice(1)) press(field, 'pointermove', ...p);
  press(field, 'pointerup', ...points.at(-1));
}
const button = (root, label) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim() === label || b.getAttribute('aria-label') === label);
const translate = (node) => node.getAttribute('transform').match(/translate\(([-\d.]+) ([-\d.]+)\)/).slice(1).map(Number);
const bearing = ([x, y]) => Math.atan2(x, y) / RAD;

afterEach(() => {
  vi.restoreAllMocks();
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the plan', () => {
  it('waits for the first clue, its rings at round distances and its tools the photo’s but the horizon', () => {
    const { root } = plan(createLandmarksState({ api: fakeApi() }));
    expect(root.textContent).toContain('Seen from above: draw here too, behind you included.');
    const rings = [...root.querySelectorAll('.lm-ring-say')].map((t) => t.textContent);
    expect(rings.slice(0, 3)).toEqual(['50 m', '100 m', '150 m']);
    const tools = [...root.querySelectorAll('[role="toolbar"] button')].map((b) => b.getAttribute('aria-label'));
    expect(tools).toEqual(['Point', 'Line', 'Outline', 'Smart drawing', 'Undo', 'Redo']);
    expect(root.querySelector('.lm-eye').getAttribute('transform')).toBe(`translate(${EYE.x.toFixed(1)} ${EYE.y.toFixed(1)})`);
  });

  it('draws a clicked clue as a ray with its band, its dot in the middle of it, framed to fit', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('worship', { click: { u: 0.5, v: 0.4 } });
    const { root } = plan(state);
    const s = FRAME_PX / (BAND_METRES.mid * 1.18);
    expect(translate(root.querySelector('.lm-dot'))).toEqual([EYE.x, Number((EYE.y - BAND_METRES.mid * s).toFixed(1))]);
    expect(root.querySelectorAll('.lm-ray')).toHaveLength(1);
    expect(root.querySelector('.lm-wedge')).not.toBeNull();
    expect(root.querySelector('.lm-clue').getAttribute('style')).toContain('#ff7ad9');
    expect(root.querySelector('.lm-plan-empty')).toBeNull();
  });

  it('slides a dot along its own ray only, and snaps it to the band it is let go in', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    const { root, field } = plan(state);
    const s = FRAME_PX / (BAND_METRES.mid * 1.18);
    const [x, y] = translate(root.querySelector('.lm-dot'));
    press(root.querySelector('.lm-dot circle'), 'pointerdown', x, y);
    // far off to the side: only how far along the ray it lies counts
    press(field, 'pointermove', EYE.x + 120, EYE.y - 200 * s);
    expect(root.querySelector('.lm-saying').textContent).toBe('≈ 200 m');
    press(field, 'pointerup', EYE.x + 120, EYE.y - 200 * s);
    expect(state.clues[0]).toMatchObject({ band: 'near', distance_m: null });
  });

  it('draws a line dragged on the plan as a road where it is drawn, behind the eye included', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setTool('line');
    const { root, field } = plan(state);
    drag(field, field, [
      [300, 170],
      [302, 220],
      [298, 260],
      [300, 290],
    ]);
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0]).toMatchObject({ how: 'plan', kind: 'road', form: 'line' });
    for (const [, y] of state.clues[0].shape.points) expect(y).toBeLessThan(0);
    expect(root.querySelector('polyline.lm-shape-body.line')).not.toBeNull();
  });

  it('lays what is drawn on the photo on the plan, live', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.5, 0.95], [0.5, 0.6]] });
    const { root } = plan(state);
    const line = root.querySelector('.lm-shape.photo polyline.lm-shape-body');
    const pts = line
      .getAttribute('points')
      .split(' ')
      .map((p) => p.split(',').map(Number));
    // straight ahead of the eye
    for (const [x, y] of pts) {
      expect(Math.abs(x - EYE.x)).toBeLessThan(1);
      expect(y).toBeLessThan(EYE.y);
    }
    expect(root.querySelector('.lm-shape.photo .lm-on-eye')).not.toBeNull();
  });

  it('takes a point where it is clicked, asking what stands there', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setTool('point');
    const { root, field } = plan(state);
    press(field, 'pointerdown', 380, 220);
    press(field, 'pointerup', 380, 220);
    expect(root.querySelector('.lm-picker').textContent).toContain('What stands here?');
    [...root.querySelectorAll('.lm-kind')].find((b) => b.textContent.trim() === 'Tower').click();
    flushSync();
    expect(state.clues[0]).toMatchObject({ how: 'plan', kind: 'tower', shape: { kind: 'point' } });
    const [[x, y]] = state.clues[0].shape.points;
    // to the right and behind
    expect(x).toBeGreaterThan(0);
    expect(y).toBeLessThan(0);
  });

  it('pushes the clue picked farther by its handle: its distances grow, its bearings stay', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 100], [50, 100]], tidy: false });
    const before = state.clues[0].shape.points;
    const { root, field } = plan(state);
    const handle = root.querySelector('[data-handle="push"]');
    const [hx, hy] = translate(handle);
    drag(handle, field, [
      [hx, hy],
      [EYE.x + (hx - EYE.x) * 1.25, EYE.y + (hy - EYE.y) * 1.25],
      [EYE.x + (hx - EYE.x) * 1.5, EYE.y + (hy - EYE.y) * 1.5],
    ]);
    const after = state.clues[0].shape.points;
    after.forEach((p, i) => {
      expect(bearing(p)).toBeCloseTo(bearing(before[i]), 1);
      expect(Math.hypot(...p) / Math.hypot(...before[i])).toBeCloseTo(1.5, 1);
    });
    // one drag, one edit
    state.undo();
    expect(state.clues[0].shape.points).toEqual(before);
  });

  it('turns the clue picked about the eye by its handle: its bearings move, its distances stay', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 100], [50, 100]], tidy: false });
    const before = state.clues[0].shape.points;
    const { root, field } = plan(state);
    const handle = root.querySelector('[data-handle="turn"]');
    const [hx, hy] = translate(handle);
    const r = Math.hypot(hx - EYE.x, hy - EYE.y);
    const a = Math.atan2(hx - EYE.x, EYE.y - hy) + 20 * RAD;
    drag(handle, field, [
      [hx, hy],
      [EYE.x + r * Math.sin(a), EYE.y - r * Math.cos(a)],
    ]);
    state.clues[0].shape.points.forEach((p, i) => {
      expect(Math.hypot(...p)).toBeCloseTo(Math.hypot(...before[i]), 0);
      expect(bearing(p) - bearing(before[i])).toBeCloseTo(20, 0);
    });
  });

  it('moves the clue picked whole by its body, and a clue drawn on the photo is then held on the plan', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.5, 0.95], [0.5, 0.6]] });
    const before = state.shapeOf(state.clues[0]).points;
    const { root, field } = plan(state);
    const body = root.querySelector('.lm-shape-hit');
    const [x, y] = body.getAttribute('points').split(' ')[0].split(',').map(Number);
    drag(body, field, [
      [x, y],
      [x + 40, y],
    ]);
    expect(state.clues[0]).toMatchObject({ how: 'plan', trace: null });
    expect(state.clues[0].shape.points[0][0]).toBeGreaterThan(before[0][0]);
    expect(root.querySelector('.lm-plan').textContent).toContain('Set on the plan');
  });

  it('shows how loosely the clue picked is held, and widens it by the halo’s handle', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 100], [50, 100]], tidy: false });
    const { root, field } = plan(state);
    expect(root.querySelectorAll('.lm-halo path').length).toBeGreaterThan(5);
    const handle = root.querySelector('[data-handle="give-far"]');
    const [hx, hy] = translate(handle);
    drag(handle, field, [
      [hx, hy],
      [EYE.x + (hx - EYE.x) * 1.5, EYE.y + (hy - EYE.y) * 1.5],
    ]);
    expect(state.clues[0].give.distance).toBeCloseTo(3, 0);
    expect(state.clues[0].shape.points).toEqual([
      [0, 100],
      [50, 100],
    ]);
  });

  it('pushes and turns the clue picked from the keyboard', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'point', stroke: [[0, 100]], kind: 'tower' });
    const { field } = plan(state);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true, cancelable: true }));
    flushSync();
    expect(state.clues[0].shape.points[0][1]).toBeCloseTo(105, 0);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true, cancelable: true }));
    flushSync();
    expect(bearing(state.clues[0].shape.points[0])).toBeCloseTo(5, 0);
  });
});

describe('the bar under the plan', () => {
  it('edits a clicked clue: its band, a measured distance, none that way, on the map or not', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('worship', { click: { u: 0.3, v: 0.4 } });
    const { root } = plan(state);
    const bar = root.querySelector('.db');
    expect(bar.textContent).toContain('Worship');
    expect(bar.textContent).toMatch(/° left ±\d+°/);
    button(root, 'Far').click();
    flushSync();
    expect(state.clues[0].band).toBe('far');
    const measured = root.querySelector('[aria-label="Measured distance in metres"]');
    measured.value = '640';
    measured.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0]).toMatchObject({ distance_m: 640, band: 'mid' });
    button(root, 'None that way').click();
    flushSync();
    expect(state.clues[0].seen).toBe(false);
    const modes = [...root.querySelectorAll('[aria-label="On the map?"] button')];
    expect(modes.map((b) => b.textContent.trim())).toEqual(['Auto', 'Maybe not mapped', 'Surely mapped']);
    expect(modes.every((b) => b.getAttribute('title'))).toBe(true);
    modes[1].click();
    flushSync();
    expect(state.clues[0].mapped).toBe('maybe');
    expect(modes[1].getAttribute('aria-pressed')).toBe('true');
    expect(button(root, 'Sure')).toBeUndefined();
  });

  it('edits a drawn line: its middle’s distance, a turn, its give, the eye standing on it, its tidying', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 100], [3, 140], [-2, 170], [0, 200]] });
    const { root } = plan(state);
    const middle = root.querySelector('[aria-label="Distance to its middle in metres"]');
    const was = Number(middle.value);
    middle.value = String(was * 2);
    middle.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(Math.hypot(...state.clues[0].shape.points[0])).toBeCloseTo(200, -1);
    button(root, 'Turn right').click();
    flushSync();
    expect(bearing(state.clues[0].shape.points[0])).toBeCloseTo(1, 0);
    const angle = root.querySelector('[aria-label="Bearing give in degrees"]');
    angle.value = '15';
    angle.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0].give.angle).toBe(15);
    button(root, 'I stand on it').click();
    flushSync();
    expect(state.clues[0].on_eye).toBe(true);
    expect(root.querySelector('.lm-on-eye')).not.toBeNull();
  });

  it('takes the tidying back while the stroke is still here', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-10, -60], [9, -61], [11, -40], [-9, -39], [-10, -58]] });
    const { root } = plan(state);
    expect(button(root, 'Tidied').getAttribute('aria-pressed')).toBe('true');
    button(root, 'As drawn').click();
    flushSync();
    expect(state.clues[0].smart).toBe(false);
  });

  it('asks to pick a clue when none is, and deletes the one picked', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    const { root } = plan(state);
    root.querySelector('[aria-label="Delete clue 1"]').click();
    flushSync();
    expect(state.clues).toHaveLength(0);
    state.addClue('rail', { click: { u: 0.2, v: 0.4 } });
    state.setFocus(null);
    flushSync();
    expect(root.textContent).toContain('Pick a clue to say how far and how loosely it stands.');
  });

  it('swaps with the photo when asked', () => {
    const onswap = vi.fn();
    const { root } = plan(createLandmarksState({ api: fakeApi() }), { onswap });
    button(root, 'Put the plan on top').click();
    expect(onswap).toHaveBeenCalledTimes(1);
  });
});
