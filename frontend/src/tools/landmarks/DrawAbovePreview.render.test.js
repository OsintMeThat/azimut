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
/** A press and its release where nothing moves: a click as the field reads it. */
function press(el, at = [0, 0]) {
  el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, clientX: at[0], clientY: at[1] }));
  el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, button: 0, clientX: at[0], clientY: at[1] }));
  flushSync();
}
/** A drag from one point of the field to another. */
function drag(el, [x0, y0], [x1, y1]) {
  el.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0, clientX: x0, clientY: y0 }));
  flushSync();
  for (const t of [0.5, 1]) el.dispatchEvent(new PointerEvent('pointermove', { bubbles: true, clientX: x0 + (x1 - x0) * t, clientY: y0 + (y1 - y0) * t }));
  el.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: x1, clientY: y1 }));
  flushSync();
}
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
    // nothing gives the scale yet: the foot says what would, never that it is all optional
    expect(root.querySelector('.ap-know-say').textContent).toBe('One of these, or a house traced, gives the scale.');
    type(root.querySelector('[aria-label="Lowest height in metres"]'), 90);
    type(root.querySelector('[aria-label="Highest height in metres"]'), 120);
    expect(state.above.height_m).toEqual([90, 120]);
    expect(root.querySelector('.ap-say')).toBeNull();
    expect(root.querySelector('.ap-scale')).not.toBeNull();
    // the height typed gave it, no house traced
    expect(root.querySelector('.ap-know-say').textContent).toBe('All optional: the height typed gives the scale.');
  });

  it('says in the know box’s foot what gives the scale: the houses, the height, or a scale typed', () => {
    const state = traced();
    const root = preview(state);
    button(root, 'If you know it').click();
    flushSync();
    expect(root.querySelector('.ap-know-say').textContent).toBe('All optional: the houses traced give the scale.');
    type(root.querySelector('[aria-label="Lowest height in metres"]'), 200);
    type(root.querySelector('[aria-label="Highest height in metres"]'), 300);
    // a height typed comes first, the houses narrowing it when they can
    expect(root.querySelector('.ap-know-say').textContent).toMatch(/^All optional: the height typed (gives|and the houses traced give) the scale\.$/);
    type(root.querySelector('[aria-label="Lens width in degrees"]'), 82);
    expect(root.querySelector('.ap-know-say').textContent).toBe('All optional: the height and the lens typed give the scale.');
    type(root.querySelector('[aria-label="Fewest metres per pixel"]'), 0.1);
    expect(root.querySelector('.ap-know-say').textContent).toBe('All optional: the scale typed is the one searched.');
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
    // the same naming as from the ground
    expect(root.querySelector('.lm-picker-more')).not.toBeNull();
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

  it('picks what is pressed in the layout, and lets it go on a press on the blank field', () => {
    const state = traced();
    const root = preview(state);
    press(root.querySelector('[data-element="e3"]'));
    expect(state.focus).toBe('e3');
    expect(root.querySelector('.ap-el.on')).not.toBeNull();
    press(root.querySelector('.ap-field'));
    expect(state.focus).toBeNull();
  });

  it('asks what a thing is on a double click, with OpenStreetMap’s tags under its kinds', () => {
    const state = traced();
    const root = preview(state);
    const road = root.querySelector('.ap-hit[data-element="e2"]');
    press(road);
    road.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.focus).toBe('e2');
    expect([...root.querySelectorAll('.lm-kind')].map((b) => b.textContent.trim())).toEqual(['Road', 'Rail', 'Water']);
    expect(root.querySelector('.lm-picker-more').textContent).toContain('More precise…');
  });

  it('takes the double click the browser aims at the field for the thing pressed just before', () => {
    const state = traced();
    const root = preview(state);
    press(root.querySelector('[data-element="e4"]'));
    root.querySelector('.ap-field').dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(root.querySelector('.lm-picker')).not.toBeNull();
    expect(root.querySelector('.lm-picker-head').textContent).toBe('What is it?');
  });

  it('edits the picked thing’s corners: dragged, added from a ghost, taken away by a double click, each one edit', () => {
    const state = traced();
    state.setFocus('e3');
    const root = preview(state);
    const corners = () => [...root.querySelectorAll('.ap-corner')];
    expect(corners()).toHaveLength(4);
    // a ghost on each side long enough on screen to grab: the house's short sides have none
    expect([...root.querySelectorAll('.ap-ghost')].map((g) => g.getAttribute('data-index'))).toEqual(['0', '2']);
    const before = state.items[2].trace.photo.map((p) => [...p]);
    // a corner dragged lands back on the frame where the pointer leaves it
    const first = corners()[0];
    const [x, y] = [Number(first.getAttribute('cx')), Number(first.getAttribute('cy'))];
    drag(first, [x, y], [x - 20, y - 10]);
    const moved = state.items[2].trace.photo;
    expect(moved).toHaveLength(4);
    expect(moved[0][0]).toBeLessThan(before[0][0]);
    expect(moved[1]).toEqual(before[1]);
    state.undo();
    expect(state.items[2].trace.photo).toEqual(before);
    // a ghost dragged is a new corner after its side
    const ghost = root.querySelector('.ap-ghost[data-index="0"]');
    const [gx, gy] = [Number(ghost.getAttribute('cx')), Number(ghost.getAttribute('cy'))];
    drag(ghost, [gx, gy], [gx, gy - 15]);
    expect(state.items[2].trace.photo).toHaveLength(5);
    // between the first two corners, pulled out above them
    expect(state.items[2].trace.photo[1][1]).toBeLessThan(before[0][1]);
    expect(state.items[2].trace.photo[2]).toEqual(before[1]);
    state.undo();
    expect(state.items[2].trace.photo).toHaveLength(4);
    flushSync();
    // a double click on a corner takes it away while the outline keeps three
    const corner = root.querySelector('.ap-corner[data-index="2"]');
    press(corner);
    corner.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.items[2].trace.photo).toHaveLength(3);
    const last = root.querySelector('.ap-corner[data-index="0"]');
    last.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.items[2].trace.photo).toHaveLength(3);
  });

  it('moves a picked thing whole by a drag', () => {
    const state = traced();
    const root = preview(state);
    const house = root.querySelector('.ap-shape.fill[data-element="e4"]');
    const before = state.items[3].trace.photo.map((p) => [...p]);
    drag(house, [300, 150], [330, 150]);
    expect(state.focus).toBe('e4');
    const after = state.items[3].trace.photo;
    expect(after[0][0]).toBeGreaterThan(before[0][0]);
    // its shape kept: every corner moved alike
    expect(after[1][0] - after[0][0]).toBeCloseTo(before[1][0] - before[0][0], 5);
  });

  it('says on the card what names the element, whether the map may lack it, and that it is switched off', () => {
    const state = traced();
    state.updateClue('e3', { tag: 'building=mosque' });
    state.setFocus('e3');
    const root = preview(state);
    expect(root.querySelector('.ap-who-name').textContent).toBe('Mosque');
    expect(root.querySelector('.ap-who').getAttribute('title')).toBe('building=mosque: change what it is');
    const maybe = [...root.querySelectorAll('.ap-check')].find((label) => label.textContent.includes('May be missing from the map')).querySelector('input');
    maybe.click();
    flushSync();
    expect(state.items[2].mapped).toBe('maybe');
    expect(state.pattern.elements[2]).toMatchObject({ tag: 'building=mosque', mapped: 'maybe' });
    state.setOff('e3', true);
    flushSync();
    expect(root.querySelector('.ap-picked-note').textContent).toBe('Switched off: it stays drawn and is left out of the search.');
  });

  it('hatches a patch traced empty, its card saying what it rules out in place of whether the map may lack it', () => {
    const state = traced();
    state.updateClue('e4', { kind: 'empty' });
    state.setFocus('e4');
    const root = preview(state);
    const patch = [...root.querySelectorAll('.ap-el')].find((el) => el.querySelector('[data-element="e4"]'));
    expect(patch.classList.contains('empty')).toBe(true);
    expect(patch.querySelector('polygon').getAttribute('style')).toMatch(/fill: url\(#aph[a-z0-9]+\)/);
    expect(root.querySelector('pattern[id^="aph"]')).not.toBeNull();
    // the houses stay filled as things
    expect([...root.querySelectorAll('.ap-el')].filter((el) => el.classList.contains('empty'))).toHaveLength(1);
    expect(root.querySelector('.ap-who-name').textContent).toBe('No building here');
    expect([...root.querySelectorAll('.ap-check')].some((label) => label.textContent.includes('May be missing from the map'))).toBe(false);
    const choices = root.querySelector('[aria-label="What is not there"]');
    expect([...choices.querySelectorAll('button')].map((one) => [one.textContent.trim(), one.getAttribute('aria-pressed')])).toEqual([
      ['No building', 'true'],
      ['No road', 'false'],
      ['Neither', 'false'],
    ]);
    button(choices, 'No road here').click();
    flushSync();
    expect(state.items[3].none).toBe('roads');
    expect(root.querySelector('.ap-who-name').textContent).toBe('No road here');
    expect(state.pattern.elements[3]).toMatchObject({ kind: 'empty', none: 'roads' });
    // an empty patch gives no scale: the first house alone gives it
    expect(state.aboveRead.scale.from).toEqual(['houses']);
  });

  it('marks a thing the app found until it is kept, a press on the mark keeping it as the analyst’s', () => {
    const state = traced();
    state.addFound([{ kind: 'road', shape: { kind: 'line', points: [[0.1, 0.9], [0.9, 0.88]] } }]);
    const found = state.items.at(-1);
    state.setFocus(found.id);
    const root = preview(state);
    const mark = root.querySelector('.ap-found');
    expect(mark.getAttribute('title')).toBe('Found by the app: press to keep it as yours');
    mark.click();
    flushSync();
    expect(state.items.at(-1).found).toBeUndefined();
    expect(root.querySelector('.ap-found')).toBeNull();
  });

  it('says everything in the frame is traced from a box, kept with the search and sent with it', () => {
    const state = traced();
    const root = preview(state);
    const box = [...root.querySelectorAll('.ap-check')].find((label) => label.textContent.includes('Everything in the frame is traced'));
    expect(box.getAttribute('title')).toBe('Roads and houses the map draws in the frame that you did not trace count against a place');
    expect(box.querySelector('input').checked).toBe(false);
    expect(state.pattern).not.toHaveProperty('complete', true);
    box.querySelector('input').click();
    flushSync();
    expect(state.above.complete).toBe(true);
    expect(state.body().above.complete).toBe(true);
    state.undo();
    expect(state.above.complete).toBe(false);
  });

  it('dots where the roads meet on the layout, a press saying they only pass', () => {
    const state = traced();
    const root = preview(state);
    const dot = root.querySelector('.ap-junction');
    expect(dot.getAttribute('data-junction')).toBe('e1+e2');
    dot.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }));
    flushSync();
    expect(state.junctions[0].state).toBe('pass');
    expect(root.querySelector('.ap-junction').classList.contains('pass')).toBe(true);
  });

  it('dots both crossings of a road crossed twice, a three-line meeting pressable too', () => {
    const state = createLandmarksState({ api: fakeApi() });
    state.setPicture({ path: 'media/dji.jpg', kind: 'image' }, 'c1');
    state.setSize({ width: 1000, height: 750 });
    state.setMode('above');
    state.setAbove({ height_m: [100, 120] });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.2, 0.2], [0.3, 0.8], [0.5, 0.2]], tidy: false });
    const root = preview(state);
    expect([...root.querySelectorAll('.ap-junction')].map((dot) => dot.getAttribute('data-junction'))).toEqual(['e1+e2', 'e1+e2#2']);
    // a lane stopping short where two tracks meet: one meeting of three lines, said with one press
    const lanes = createLandmarksState({ api: fakeApi() });
    lanes.setPicture({ path: 'media/dji.jpg', kind: 'image' }, 'c1');
    lanes.setSize({ width: 1000, height: 750 });
    lanes.setMode('above');
    lanes.setAbove({ height_m: [100, 120] });
    lanes.addDrawn({ how: 'frame', form: 'line', stroke: [[0.0, 0.44], [0.38, 0.49]], tidy: false });
    lanes.addDrawn({ how: 'frame', form: 'line', stroke: [[0.45, 0.5], [1.0, 0.47]], tidy: false });
    lanes.addDrawn({ how: 'frame', form: 'line', stroke: [[0.45, 0.52], [0.42, 0.97]], tidy: false });
    const three = preview(lanes).querySelector('.ap-junction');
    expect(three.getAttribute('data-junction')).toBe(lanes.junctions[0].id);
    expect(lanes.junctions[0].elements).toHaveLength(3);
    three.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true, button: 0 }));
    flushSync();
    expect(lanes.junctions[0].state).toBe('meet');
    expect(lanes.above.junctions).toHaveLength(3);
  });

  it('takes the picked thing away with Delete', () => {
    const state = traced();
    const root = preview(state);
    press(root.querySelector('[data-element="e1"]'));
    root.querySelector('.ap-field').dispatchEvent(new KeyboardEvent('keydown', { key: 'Delete', bubbles: true }));
    flushSync();
    expect(state.items.map((one) => one.id)).toEqual(['e2', 'e3', 'e4']);
  });
});
