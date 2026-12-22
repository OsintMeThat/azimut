// @vitest-environment happy-dom
/**
 * The sheet: the camera on it, squares in metres, drawable all round; a thing pointed at on the photo whose dot
 * slides along its ray; a drawn thing moved, pushed and turned by hand; the bar that edits the thing picked.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import Plan from './Plan.svelte';
import { createLandmarksState } from './state.svelte.js';
import { BAND_METRES } from '../../lib/landmarks/clues.js';
import { fromOffset, toOffset } from '../../lib/landmarks/sheetScale.js';

function fakeApi() {
  return {
    estimate: vi.fn(async () => ({})),
    facts: vi.fn(async () => ({})),
    list: vi.fn(async () => []),
    cancel: vi.fn(async () => ({})),
  };
}

// the field 600 × 300: the eye in its middle, or low in it when all is ahead
let EYE = { x: 300, y: 150 };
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
  // the eye stands in the middle, or low in the field when all is ahead of it
  const eye = target.querySelector('.lm-eye')?.getAttribute('transform')?.match(/translate\(([-\d.]+) ([-\d.]+)\)/);
  EYE = eye ? { x: Number(eye[1]), y: Number(eye[2]) } : { x: 300, y: 150 };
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
const check = (root, label) => [...root.querySelectorAll('label')].find((l) => l.textContent.trim() === label)?.querySelector('input');
const button = (root, label) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim() === label || b.getAttribute('aria-label') === label);
/** The sheet's scale on show, pixels a metre, as its picture says it. */
const scaleOf = (root) => Number(root.querySelector('.lm-plan-field svg').getAttribute('data-scale'));
/** A point of the sheet, metres, on screen. */
const pxOf = (root, point) => {
  const o = toOffset(point, scaleOf(root));
  return [EYE.x + o.x, EYE.y + o.y];
};
/** Where a handle at pixel (x, y) goes for its point to stand `times` as far from the eye in metres. */
const fartherPx = (root, [x, y], times) => {
  const scale = scaleOf(root);
  const [mx, my] = fromOffset({ x: x - EYE.x, y: y - EYE.y }, scale);
  const o = toOffset([mx * times, my * times], scale);
  return [EYE.x + o.x, EYE.y + o.y];
};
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

describe('the sheet', () => {
  it('is squared in metres from the start, the camera on it, with things of a known size to judge by', () => {
    const { root } = plan(createLandmarksState({ api: fakeApi() }));
    expect(root.querySelector('.lm-plan-empty').textContent).toContain('Draw the ground as if you flew over it.');
    // nothing drawn yet: a hundred metres ahead fit, the camera low, the room before it
    expect(EYE).toEqual({ x: 300, y: 240 });
    expect(scaleOf(root)).toBeCloseTo(216 / 100, 6);
    expect(root.querySelector('.lm-square-key').textContent).toBe('20 m');
    expect(root.querySelector('.lm-square-key i').style.width).toBe(`${20 * scaleOf(root)}px`);
    // the same square everywhere: the lines stand evenly apart, the camera on one of them
    const across = [...root.querySelectorAll('.lm-squares line')].filter((l) => l.getAttribute('y1') === '0').map((l) => Number(l.getAttribute('x1')));
    expect(across).toContain(300);
    across.slice(1).forEach((x, i) => expect(x - across[i]).toBeCloseTo(20 * scaleOf(root), 3));
    expect([...root.querySelectorAll('.lm-square-say')].map((one) => one.textContent)).toEqual([]);
    // to scale: a car is 4.5 m long, a house 10 m
    const gauge = (name) => [...root.querySelectorAll('.lm-gauge')].find((one) => one.textContent === name);
    expect(gauge('car').querySelector('i').style.height).toBe(`${4.5 * scaleOf(root)}px`);
    expect(gauge('house').querySelector('i').style.width).toBe(`${10 * scaleOf(root)}px`);
    expect(root.querySelector('[role="toolbar"]')).toBeNull();
  });

  it('steps back to hold what is drawn, its squares growing round, one every hundred metres said', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'line', stroke: [[0, 0], [0, 400]], tidy: false });
    const { root } = plan(state);
    expect(root.querySelector('.lm-square-key').textContent).toBe('100 m');
    const [, top] = pxOf(root, [0, 400]);
    expect(top).toBeGreaterThan(20);
    expect(top).toBeLessThan(80);
  });

  it('draws a thing pointed at on the photo as a ray with its band, waiting at the edge when it stands past it', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('worship', { click: { u: 0.5, v: 0.4 } });
    const { root } = plan(state);
    // a kilometre off: the sheet stays at the scale things are drawn at, the dot at its edge saying how far
    expect(scaleOf(root)).toBeCloseTo(216 / 100, 6);
    expect(translate(root.querySelector('.lm-dot'))).toEqual([EYE.x, 12]);
    expect(root.querySelector('.lm-dot').classList.contains('clamped')).toBe(true);
    expect(root.querySelector('.lm-dot-say').textContent).toMatch(/^≈ /);
    expect(root.querySelectorAll('.lm-ray')).toHaveLength(1);
    expect(root.querySelector('.lm-wedge')).not.toBeNull();
    expect(root.querySelector('.lm-clue').getAttribute('style')).toContain('#ff7ad9');
    expect(root.querySelector('.lm-plan-empty')).toBeNull();
    // stepped back, it stands in the middle of its band
    for (let i = 0; i < 8; i += 1) button(root, 'Zoom out').click();
    flushSync();
    const eye = translate(root.querySelector('.lm-eye'));
    const dot = translate(root.querySelector('.lm-dot'));
    expect(dot[0]).toBeCloseTo(eye[0], 0);
    expect(eye[1] - dot[1]).toBeCloseTo(BAND_METRES.mid * scaleOf(root), -1);
    expect(root.querySelector('.lm-dot').classList.contains('clamped')).toBe(false);
  });

  it('slides a dot along its own ray only, and snaps it to the band it is let go in', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    // something drawn a few hundred metres off, so the sheet holds the band
    state.addDrawn({ form: 'line', stroke: [[-20, 0], [-20, 300]], tidy: false });
    const { root, field } = plan(state);
    const [x, y] = translate(root.querySelector('.lm-dot'));
    press(root.querySelector('.lm-dot circle'), 'pointerdown', x, y);
    // off to the side: only how far along the ray it lies counts, said in true metres
    const o = toOffset([0, 200], scaleOf(root));
    press(field, 'pointermove', EYE.x + 6, EYE.y + o.y);
    expect(root.querySelector('.lm-saying').textContent).toBe('≈ 200 m');
    press(field, 'pointerup', EYE.x + 6, EYE.y + o.y);
    expect(state.clues[0]).toMatchObject({ band: 'near', distance_m: null });
  });

  it('draws a line dragged on the sheet as a road where it is drawn, behind the eye included', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setTool('line');
    const { root, field } = plan(state);
    drag(field, field, [
      [300, 250],
      [301, 265],
      [299, 280],
      [300, 295],
    ]);
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0]).toMatchObject({ how: 'plan', kind: 'road', form: 'line' });
    for (const [, y] of state.clues[0].shape.points) expect(y).toBeLessThan(0);
    expect(root.querySelector('polyline.lm-shape-body.line')).not.toBeNull();
  });

  it('takes a point where it is clicked, asking what stands there', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setTool('point');
    const { root, field } = plan(state);
    press(field, 'pointerdown', 380, 270);
    press(field, 'pointerup', 380, 270);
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
    state.addDrawn({ form: 'line', stroke: [[0, 100], [50, 100]], tidy: false });
    const before = state.clues[0].shape.points;
    const { root, field } = plan(state);
    const handle = root.querySelector('[data-handle="push"]');
    const [hx, hy] = translate(handle);
    // half as far again on the ground, wherever the stretch puts that on screen
    drag(handle, field, [[hx, hy], fartherPx(root, [hx, hy], 1.25), fartherPx(root, [hx, hy], 1.5)]);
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
    state.addDrawn({ form: 'line', stroke: [[0, 100], [50, 100]], tidy: false });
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

  it('moves the clue picked whole by its body, its shape kept', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'line', stroke: [[0, 20], [10, 80]], tidy: false });
    const before = state.clues[0].shape.points;
    const { root, field } = plan(state);
    const body = root.querySelector('.lm-shape-hit');
    const [x, y] = body.getAttribute('points').split(' ')[0].split(',').map(Number);
    const scale = scaleOf(root);
    drag(body, field, [
      [x, y],
      [x + 40, y],
    ]);
    const moved = 40 / scale;
    state.clues[0].shape.points.forEach(([px, py], i) => {
      expect(px - before[i][0]).toBeCloseTo(moved, 0);
      expect(py).toBeCloseTo(before[i][1], 0);
    });
  });

  it('pushes and turns the clue picked from the keyboard', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'point', stroke: [[0, 100]], kind: 'tower' });
    const { field } = plan(state);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowUp', bubbles: true, cancelable: true }));
    flushSync();
    expect(state.clues[0].shape.points[0][1]).toBeCloseTo(105, 0);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'ArrowRight', shiftKey: true, bubbles: true, cancelable: true }));
    flushSync();
    expect(bearing(state.clues[0].shape.points[0])).toBeCloseTo(5, 0);
  });
});

describe('the card under the sheet', () => {
  it('edits a thing pointed at: its band, a measured distance, whether the map may lack it', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('worship', { click: { u: 0.3, v: 0.4 } });
    const { root } = plan(state);
    const card = root.querySelector('.lm-card');
    expect(card.textContent).toContain('Worship');
    expect(card.textContent).toMatch(/° left ±\d+°/);
    button(root, 'Far').click();
    flushSync();
    expect(state.clues[0].band).toBe('far');
    const measured = root.querySelector('[aria-label="Measured distance in metres"]');
    measured.value = '640';
    measured.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0]).toMatchObject({ distance_m: 640, band: 'mid' });
    // one box says whether the map may lack it, in place of three modes
    const missing = check(root, 'May be missing from the map');
    expect(missing.checked).toBe(false);
    missing.click();
    flushSync();
    expect(state.clues[0].mapped).toBe('maybe');
    missing.click();
    flushSync();
    expect(state.clues[0].mapped).toBe('auto');
  });

  it('edits a drawn line in one row: the camera standing on it, its middle’s distance, a turn', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'line', stroke: [[0, 100], [3, 140], [-2, 170], [0, 200]] });
    const { root } = plan(state);
    expect(root.querySelector('.lm-card-where').textContent).toBe('≈ 150 m, ahead');
    check(root, 'I stand on it').click();
    flushSync();
    expect(state.clues[0].on_eye).toBe(true);
    expect(root.querySelector('.lm-on-eye')).not.toBeNull();
    const middle = root.querySelector('[aria-label="Distance to its middle in metres"]');
    const was = Number(middle.value);
    middle.value = String(was * 2);
    middle.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(Math.hypot(...state.clues[0].shape.points.at(-1))).toBeGreaterThan(300);
    const turned = state.clues[0].shape.points.map((p) => bearing(p));
    button(root, 'Turn right').click();
    flushSync();
    state.clues[0].shape.points.forEach((p, i) => expect(bearing(p) - turned[i]).toBeCloseTo(1, 0));
  });

  it('keeps a stroke as drawn while it is still here', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'polygon', stroke: [[-10, -60], [9, -61], [11, -40], [-9, -39], [-10, -58]] });
    const { root } = plan(state);
    const raw = check(root, 'Keep it as drawn');
    expect(raw.checked).toBe(false);
    raw.click();
    flushSync();
    expect(state.clues[0].smart).toBe(false);
  });

  it('names a clue by the OpenStreetMap tag it was given, and says it is off', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 }, tag: 'man_made=water_tower' });
    const { root } = plan(state);
    expect(root.querySelector('.lm-card-name').textContent).toBe('Water tower');
    state.setOff('c1', true);
    flushSync();
    expect(root.querySelector('.lm-card').classList.contains('off')).toBe(true);
    expect(root.querySelector('.lm-card-note').textContent).toBe('Switched off: it stays drawn and is left out of the search.');
    expect(root.querySelector('.lm-clue').classList.contains('off')).toBe(true);
  });

  it('keeps the eye still while a shape is dragged behind it, and frames again once let go', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'polygon', stroke: [[-5, 20], [5, 20], [5, 30], [-5, 30]], kind: 'field', tidy: false });
    const { root, field } = plan(state);
    const eyeY = () => Number(root.querySelector('.lm-eye').getAttribute('transform').match(/translate\(([-\d.]+) ([-\d.]+)\)/)[2]);
    const before = eyeY();
    const body = root.querySelector('.lm-shape-body');
    const pts = body.getAttribute('points').split(' ').map((p) => p.split(',').map(Number));
    const cx = pts.reduce((sum, p) => sum + p[0], 0) / pts.length;
    const cy = pts.reduce((sum, p) => sum + p[1], 0) / pts.length;
    press(body, 'pointerdown', cx, cy);
    const seen = [];
    for (let k = 1; k <= 20; k += 1) {
      press(field, 'pointermove', cx, cy + k * 12);
      seen.push(eyeY());
    }
    // dragged behind the eye: the eye stays where the hand found it
    expect(Math.min(...state.clues[0].shape.points.map((p) => p[1]))).toBeLessThan(0);
    expect(new Set(seen)).toEqual(new Set([before]));
    press(field, 'pointerup', cx, cy + 240);
    expect(eyeY()).toBe(150);
  });

  it('stands the eye in the middle when something is drawn behind it', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'line', stroke: [[0, -40], [0, 60]], tidy: false });
    plan(state);
    expect(EYE).toEqual({ x: 300, y: 150 });
  });

  it('marks where the roads drawn meet', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'line', stroke: [[-40, 60], [40, 60]], tidy: false });
    state.addDrawn({ form: 'line', stroke: [[0, 0], [0, 60]], tidy: false });
    const { root } = plan(state);
    const marks = [...root.querySelectorAll('.lm-junction')];
    expect(marks).toHaveLength(1);
    expect(marks[0].textContent).toContain('T');
  });

  it('marks a junction only between lines of one kind, as the engine reads them, and none for two joined end to end', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'line', stroke: [[-40, 60], [40, 60]], tidy: false });
    state.addDrawn({ form: 'line', stroke: [[0, 0], [0, 60]], kind: 'rail', tidy: false });
    const { root } = plan(state);
    expect(root.querySelectorAll('.lm-junction')).toHaveLength(0);
    state.updateClue('c2', { kind: 'road' });
    flushSync();
    expect(root.querySelectorAll('.lm-junction')).toHaveLength(1);
    // switched off, a line meets nothing
    state.setOff('c2', true);
    flushSync();
    expect(root.querySelectorAll('.lm-junction')).toHaveLength(0);
    state.setOff('c2', false);
    state.removeClue('c2');
    state.addDrawn({ form: 'line', stroke: [[40, 60], [80, 120]], tidy: false });
    flushSync();
    expect(root.querySelectorAll('.lm-junction')).toHaveLength(0);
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
    expect(root.textContent).toContain('Pick a thing to say what it is and how far it stands.');
  });

  it('lays real ground under the sheet at its scale, moved and turned anywhere without moving a thing drawn', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'polygon', stroke: [[-5, 20], [5, 20], [5, 30], [-5, 30]], tidy: false });
    const { root, field } = plan(state, { groundAt: { lat: 37.9687, lon: 37.5155 } });
    expect(root.querySelector('.lm-ground')).toBeNull();
    const before = JSON.stringify(state.clues);
    const was = scaleOf(root);
    button(root, 'Scale ground').click();
    flushSync();
    // the imagery's tiles from the free imagery, faint under the squares, the sheet's scale unmoved
    expect(scaleOf(root)).toBe(was);
    const images = [...root.querySelectorAll('.lm-ground image')];
    expect(images.length).toBeGreaterThan(0);
    expect(images.every((one) => one.getAttribute('href').startsWith('/api/tiles/esri-world-imagery/'))).toBe(true);
    // moved by hand: the ground goes, the clue stays
    const tile = () => root.querySelector('.lm-ground image').getAttribute('transform');
    const at = tile();
    button(root, 'Move').click();
    flushSync();
    drag(field, field, [[100, 100], [140, 120], [180, 140]]);
    expect(tile()).not.toBe(at);
    expect(JSON.stringify(state.clues)).toBe(before);
    const moved = tile();
    button(root, 'Turn the ground right').click();
    flushSync();
    expect(tile()).not.toBe(moved);
    button(root, 'Scale ground').click();
    flushSync();
    expect(root.querySelector('.lm-ground')).toBeNull();
    expect(scaleOf(root)).toBe(was);
  });

  it('keeps the scale ground’s bar at the top, off the eye, a press on it never moving the plan', () => {
    const state = createLandmarksState({ api: fakeApi() });
    const { root } = plan(state, { groundAt: { lat: 37.9687, lon: 37.5155 } });
    button(root, 'Scale ground').click();
    flushSync();
    const bar = root.querySelector('.lm-ground-bar');
    expect(bar.closest('.lm-plan-top')).not.toBeNull();
    const framed = () => button(root, 'Frame what is drawn').getAttribute('aria-pressed');
    expect(framed()).toBe('true');
    press(bar, 'pointerdown', 120, 20);
    press(bar, 'pointermove', 180, 60);
    press(bar, 'pointerup', 180, 60);
    expect(framed()).toBe('true');
  });

  it('offers no scale ground before there is a place to read it from', () => {
    const { root } = plan(createLandmarksState({ api: fakeApi() }));
    expect(button(root, 'Scale ground').disabled).toBe(true);
  });

  it('suggests May be missing for buildings drawn close, ticks it on a press, and puts the suggestion aside', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'polygon', stroke: [[4, 8], [10, 8], [10, 14], [4, 14]], kind: 'buildings', tidy: false });
    const { root } = plan(state);
    const line = () => root.querySelector('.lm-card-suggest');
    expect(line().textContent).toContain('Buildings this close are often roadside cabins the map lacks.');
    button(root, 'Tick May be missing').click();
    flushSync();
    expect(state.clues[0].mapped).toBe('maybe');
    expect(line()).toBeNull();
    // a tower clicked close: the pole tag, offered once, put aside on a press
    state.addClue('tower', { click: { u: 0.5, v: 0.6 } });
    state.updateClue(state.clues[1].id, { band: 'near' });
    flushSync();
    expect(line().textContent).toContain('A pole this close? The tag power=pole finds power poles.');
    button(root, 'Put the suggestion aside').click();
    flushSync();
    expect(line()).toBeNull();
    expect(state.clues[1].tag).toBeUndefined();
  });

  it('shrinks the corners of a shape drawn with many close bends, so the bends show through', () => {
    const state = createLandmarksState({ api: fakeApi() });
    // a winding track a few hundred metres off, a bend every ten metres: its corners crowd on screen
    const zig = Array.from({ length: 25 }, (_, i) => [i % 2 ? 4 : -4, 300 + i * 10]);
    state.addDrawn({ form: 'line', stroke: zig, kind: 'road', tidy: false });
    const { root } = plan(state);
    const corners = [...root.querySelectorAll('.lm-corner')];
    expect(corners.length).toBeGreaterThan(6);
    expect(corners.every((one) => one.classList.contains('small') && one.getAttribute('r') === '2.5')).toBe(true);
    // a plain outline keeps its corners full size
    state.addDrawn({ form: 'polygon', stroke: [[-20, 80], [20, 80], [20, 120], [-20, 120]], kind: 'buildings', tidy: false });
    flushSync();
    expect([...root.querySelectorAll('.lm-corner')].every((one) => one.getAttribute('r') === '4.5')).toBe(true);
  });

  it('asks what a drawn clue is on a double click, the one the browser aims at the field included', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'polygon', stroke: [[-20, 80], [20, 80], [20, 120], [-20, 120]], kind: 'buildings', tidy: false });
    state.setFocus(null);
    const { root, field } = plan(state);
    const body = root.querySelector('.lm-shape-body');
    press(body, 'pointerdown', 300, 60);
    press(field, 'pointerup', 300, 60);
    // captured by the field, the double click lands there: the press before it says on what
    field.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, clientX: 300, clientY: 60 }));
    flushSync();
    expect(state.focus).toBe(state.clues[0].id);
    expect(root.querySelector('.lm-picker-head').textContent).toBe('What is it?');
    // its kinds, then OpenStreetMap's tags, a filter and a script, as everywhere
    expect(root.querySelector('.lm-picker-more')).not.toBeNull();
    [...root.querySelectorAll('.lm-kind')].find((b) => b.textContent.trim() === 'Field').click();
    flushSync();
    expect(state.clues[0].kind).toBe('field');
  });

  it('adds a corner from the ghost between two and takes one away by a double click, each one edit', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ form: 'polygon', stroke: [[-20, 80], [20, 80], [20, 120], [-20, 120]], kind: 'buildings', tidy: false });
    const { root, field } = plan(state);
    const ghosts = [...root.querySelectorAll('.lm-ghost')];
    // a ghost on each side long enough on screen to grab
    expect(ghosts.map((g) => g.getAttribute('data-index'))).toEqual(['0', '1', '2', '3']);
    const ghost = ghosts[0];
    const [x, y] = [Number(ghost.getAttribute('cx')), Number(ghost.getAttribute('cy'))];
    drag(ghost, field, [
      [x, y],
      [x, y + 4],
      [x, y + 10],
    ]);
    const points = state.clues[0].shape.points;
    expect(points).toHaveLength(5);
    // between the first two corners, pulled nearer the eye
    expect(points[1][1]).toBeLessThan(80);
    state.undo();
    expect(state.clues[0].shape.points).toHaveLength(4);
    flushSync();
    const corner = root.querySelector('.lm-corner[data-index="3"]');
    press(corner, 'pointerdown', Number(corner.getAttribute('cx')), Number(corner.getAttribute('cy')));
    press(field, 'pointerup', Number(corner.getAttribute('cx')), Number(corner.getAttribute('cy')));
    field.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.clues[0].shape.points).toEqual([
      [-20, 80],
      [20, 80],
      [20, 120],
    ]);
    // an outline keeps three
    const last = root.querySelector('.lm-corner[data-index="0"]');
    last.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.clues[0].shape.points).toHaveLength(3);
    expect(root.querySelector('.lm-picker')).toBeNull();
  });

  it('swaps with the photo when asked', () => {
    const onswap = vi.fn();
    const { root } = plan(createLandmarksState({ api: fakeApi() }), { onswap });
    button(root, 'Put the sheet on top').click();
    expect(onswap).toHaveBeenCalledTimes(1);
  });
});
