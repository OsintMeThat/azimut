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
import { fromOffset, radial, toOffset } from '../../lib/landmarks/planScale.js';

function fakeApi() {
  return {
    estimate: vi.fn(async () => ({})),
    facts: vi.fn(async () => ({})),
    list: vi.fn(async () => []),
    cancel: vi.fn(async () => ({})),
  };
}

// the field 600 × 300: the eye in its middle, the plan framing what is drawn within 128 px of it, the
// near ground stretched (lib/landmarks/planScale.js)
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
/** The plan's scale on show, as its picture says it. */
const scaleOf = (root) => {
  const svg = root.querySelector('.lm-plan-field svg');
  return { k: Number(svg.getAttribute('data-k')), knee: Number(svg.getAttribute('data-knee')) };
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

describe('the plan', () => {
  it('waits for the first clue, its rings at round distances, the photo’s tools drawing on it from the bar over both', () => {
    const { root } = plan(createLandmarksState({ api: fakeApi() }));
    expect(root.textContent).toContain('Seen from above: draw here too, behind you included.');
    // round distances, each tenfold farther about as far again out, and only the labels that fit apart
    const rings = [...root.querySelectorAll('.lm-ring-say')].map((t) => t.textContent);
    expect(rings.slice(0, 3)).toEqual(['10 m', '30 m', '100 m']);
    const radii = [...root.querySelectorAll('.lm-ring')].map((c) => Number(c.getAttribute('r')));
    expect(radii[2] - radii[0]).toBeCloseTo(radii[4] - radii[2], -1);
    expect(root.querySelector('[role="toolbar"]')).toBeNull();
    // how the photo was taken sits under it, since it lays the photo's strokes on it
    expect(root.querySelector('[aria-label="How the photo was taken"]')).not.toBeNull();
    // nothing drawn yet: the eye in the middle, ready for what stands behind too
    expect(EYE).toEqual({ x: 300, y: 150 });
  });

  it('draws a clicked clue as a ray with its band, its dot in the middle of it, framed to fit', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('worship', { click: { u: 0.5, v: 0.4 } });
    const { root } = plan(state);
    expect(translate(root.querySelector('.lm-dot'))).toEqual([EYE.x, Number((EYE.y - radial(BAND_METRES.mid, scaleOf(root))).toFixed(1))]);
    // all of it ahead: the eye stands low, the frame holding it in the room above, with some to spare
    expect(EYE).toEqual({ x: 300, y: 240 });
    expect(radial(BAND_METRES.mid * 1.18, scaleOf(root))).toBeCloseTo(216, 0);
    expect(root.querySelectorAll('.lm-ray')).toHaveLength(1);
    expect(root.querySelector('.lm-wedge')).not.toBeNull();
    expect(root.querySelector('.lm-clue').getAttribute('style')).toContain('#ff7ad9');
    expect(root.querySelector('.lm-plan-empty')).toBeNull();
  });

  it('slides a dot along its own ray only, and snaps it to the band it is let go in', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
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
    expect(root.querySelector('.lm-card-where').getAttribute('title')).toContain('Set on the plan');
  });

  it('shows how loosely the clue picked is held, and widens it by the halo’s handle', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 100], [50, 100]], tidy: false });
    const { root, field } = plan(state);
    expect(root.querySelectorAll('.lm-halo path').length).toBeGreaterThan(5);
    const handle = root.querySelector('[data-handle="give-far"]');
    const [hx, hy] = translate(handle);
    drag(handle, field, [[hx, hy], fartherPx(root, [hx, hy], 1.5)]);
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

describe('the card under the plan', () => {
  it('edits a clicked clue: its band, a measured distance, whether the map may lack it, none that way under More', () => {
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
    // the rest folds under More
    expect(check(root, 'None that way')).toBeUndefined();
    button(root, 'More').click();
    flushSync();
    check(root, 'None that way').click();
    flushSync();
    expect(state.clues[0].seen).toBe(false);
    expect(button(root, 'Sure')).toBeUndefined();
  });

  it('edits a drawn line: the eye standing on it in sight, its middle’s distance, a turn and its give under More', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 100], [3, 140], [-2, 170], [0, 200]] });
    const { root } = plan(state);
    check(root, 'I stand on it').click();
    flushSync();
    expect(state.clues[0].on_eye).toBe(true);
    expect(root.querySelector('.lm-on-eye')).not.toBeNull();
    expect(root.querySelector('[aria-label="Distance to its middle in metres"]')).toBeNull();
    const more = button(root, 'More');
    expect(more.getAttribute('aria-expanded')).toBe('false');
    more.click();
    flushSync();
    expect(more.getAttribute('aria-expanded')).toBe('true');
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
    const angle = root.querySelector('[aria-label="Bearing give in degrees"]');
    angle.value = '15';
    angle.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0].give.angle).toBe(15);
  });

  it('keeps a stroke as drawn while it is still here, from More', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-10, -60], [9, -61], [11, -40], [-9, -39], [-10, -58]] });
    const { root } = plan(state);
    button(root, 'More').click();
    flushSync();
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

  it('shows a road under the feet and a tower over a kilometre off at once, the near ground stretched', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addClue('tower', { click: { u: 0.5, v: 0.4 } });
    state.updateClue('c1', { distance_m: 1200 });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 5], [0, 35]], tidy: false });
    const { root } = plan(state);
    const pts = root.querySelector('.lm-shape-hit').getAttribute('points').split(' ').map((p) => p.split(',').map(Number));
    // a linear plan would give the road 30 m of 1,416 over 216 px, under 5 px; stretched it is long enough to grab
    expect(Math.abs(pts[0][1] - pts.at(-1)[1])).toBeGreaterThan(40);
    const [, dotY] = translate(root.querySelector('.lm-dot'));
    expect(dotY).toBeGreaterThan(12);
    expect(EYE.y - dotY).toBeGreaterThan(150);
  });

  it('keeps the eye still while a shape is dragged behind it, and frames again once let go', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-5, 20], [5, 20], [5, 30], [-5, 30]], kind: 'field', tidy: false });
    const { root, field } = plan(state);
    const eyeY = () => Number(root.querySelector('.lm-eye').getAttribute('transform').match(/translate\(([-\d.]+) ([-\d.]+)\)/)[2]);
    const before = eyeY();
    const body = root.querySelector('.lm-shape-body');
    const pts = body.getAttribute('points').split(' ').map((p) => p.split(',').map(Number));
    const cx = pts.reduce((sum, p) => sum + p[0], 0) / pts.length;
    const cy = pts.reduce((sum, p) => sum + p[1], 0) / pts.length;
    press(body, 'pointerdown', cx, cy);
    const seen = [];
    for (let k = 1; k <= 12; k += 1) {
      press(field, 'pointermove', cx, cy + k * 12);
      seen.push(eyeY());
    }
    // dragged behind the eye: the eye stays where the hand found it
    expect(Math.min(...state.clues[0].shape.points.map((p) => p[1]))).toBeLessThan(0);
    expect(new Set(seen)).toEqual(new Set([before]));
    press(field, 'pointerup', cx, cy + 144);
    expect(eyeY()).toBe(150);
  });

  it('stands the eye in the middle when something is drawn behind it', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, -40], [0, 60]], tidy: false });
    plan(state);
    expect(EYE).toEqual({ x: 300, y: 150 });
  });

  it('marks where the roads drawn meet', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[-40, 60], [40, 60]], tidy: false });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 0], [0, 60]], tidy: false });
    const { root } = plan(state);
    const marks = [...root.querySelectorAll('.lm-junction')];
    expect(marks).toHaveLength(1);
    expect(marks[0].textContent).toContain('T');
  });

  it('marks a junction only between lines of one kind, as the engine reads them, and none for two joined end to end', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[-40, 60], [40, 60]], tidy: false });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 0], [0, 60]], kind: 'rail', tidy: false });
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
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[40, 60], [80, 120]], tidy: false });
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
    expect(root.textContent).toContain('Pick a clue to say how far and how loosely it stands.');
  });

  it('lays real ground under the plan at true scale, moved and turned anywhere without moving a clue', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-5, 20], [5, 20], [5, 30], [-5, 30]], tidy: false });
    const { root, field } = plan(state, { groundAt: { lat: 37.9687, lon: 37.5155 } });
    expect(root.querySelector('.lm-ground')).toBeNull();
    const stretched = scaleOf(root);
    button(root, 'Scale ground').click();
    flushSync();
    // true scale: the stretch let go, the imagery's tiles from the free imagery, faint under the plan
    const linear = scaleOf(root);
    expect(linear.knee).toBeGreaterThan(1e9);
    expect(stretched.knee).toBeLessThan(100);
    const images = [...root.querySelectorAll('.lm-ground image')];
    expect(images.length).toBeGreaterThan(0);
    expect(images.every((one) => one.getAttribute('href').startsWith('/api/tiles/esri-world-imagery/'))).toBe(true);
    // the car, the house and the road near the eye; the pitch on a press
    expect([...root.querySelectorAll('.lm-gauge')].map((one) => one.getAttribute('data-gauge'))).toEqual(['car', 'house', 'road']);
    button(root, 'Pitch').click();
    button(root, 'Car').click();
    flushSync();
    expect([...root.querySelectorAll('.lm-gauge')].map((one) => one.getAttribute('data-gauge'))).toEqual(['house', 'road', 'pitch']);
    // moved by hand: the ground goes, the clue stays
    const before = JSON.stringify(state.clues);
    const tile = () => root.querySelector('.lm-ground image').getAttribute('transform');
    const was = tile();
    button(root, 'Move').click();
    flushSync();
    drag(field, field, [[100, 100], [140, 120], [180, 140]]);
    expect(tile()).not.toBe(was);
    expect(JSON.stringify(state.clues)).toBe(before);
    const moved = tile();
    button(root, 'Turn the ground right').click();
    flushSync();
    expect(tile()).not.toBe(moved);
    // put away: the plan stretches again
    button(root, 'Scale ground').click();
    flushSync();
    expect(root.querySelector('.lm-ground')).toBeNull();
    expect(scaleOf(root).knee).toBeLessThan(100);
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
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[4, 8], [10, 8], [10, 14], [4, 14]], kind: 'buildings', tidy: false });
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

  it('takes a building’s floors in plain sight and its height under More, a range or a number', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-10, 90], [10, 90], [10, 110], [-10, 110]], kind: 'buildings', tidy: false });
    const { root } = plan(state);
    // the floors in plain sight, beside the two boxes; the height under More
    const floors = root.querySelector('[aria-label="Floors counted on the photo"]');
    expect(floors.closest('.lm-card-more')).toBeNull();
    expect(root.querySelector('[aria-label="Building height in metres"]')).toBeNull();
    root.querySelector('.lm-card-icon[aria-expanded]').click();
    flushSync();
    floors.value = '3-4';
    floors.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0].floors).toEqual([3, 4]);
    expect(floors.value).toBe('3–4');
    const height = root.querySelector('[aria-label="Building height in metres"]');
    height.value = 'tall';
    height.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    // what does not read leaves it as it was
    expect(state.clues[0].height_m).toBeUndefined();
    expect(height.value).toBe('');
    height.value = '12';
    height.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0].height_m).toEqual([12, 12]);
    floors.value = '';
    floors.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0].floors).toBeUndefined();
  });

  it('shrinks the corners of a shape drawn with many close bends, so the bends show through', () => {
    const state = createLandmarksState({ api: fakeApi() });
    // a winding track a few hundred metres off, a bend every ten metres: its corners crowd on screen
    const zig = Array.from({ length: 25 }, (_, i) => [i % 2 ? 4 : -4, 300 + i * 10]);
    state.addDrawn({ how: 'plan', form: 'line', stroke: zig, kind: 'road', tidy: false });
    const { root } = plan(state);
    const corners = [...root.querySelectorAll('.lm-corner')];
    expect(corners.length).toBeGreaterThan(6);
    expect(corners.every((one) => one.classList.contains('small') && one.getAttribute('r') === '2.5')).toBe(true);
    // a plain outline keeps its corners full size
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-20, 80], [20, 80], [20, 120], [-20, 120]], kind: 'buildings', tidy: false });
    flushSync();
    expect([...root.querySelectorAll('.lm-corner')].every((one) => one.getAttribute('r') === '4.5')).toBe(true);
  });

  it('asks what a drawn clue is on a double click, the one the browser aims at the field included', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-20, 80], [20, 80], [20, 120], [-20, 120]], kind: 'buildings', tidy: false });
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
    state.addDrawn({ how: 'plan', form: 'polygon', stroke: [[-20, 80], [20, 80], [20, 120], [-20, 120]], kind: 'buildings', tidy: false });
    const { root, field } = plan(state);
    const ghosts = [...root.querySelectorAll('.lm-ghost')];
    // a ghost on each side long enough on screen to grab: the near ground stretched, the depth sides are short
    expect(ghosts.map((g) => g.getAttribute('data-index'))).toEqual(['0', '2']);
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
    button(root, 'Put the plan on top').click();
    expect(onswap).toHaveBeenCalledTimes(1);
  });
});
