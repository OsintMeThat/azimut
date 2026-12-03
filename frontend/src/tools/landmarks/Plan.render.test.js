// @vitest-environment happy-dom
/** The plan: a ray per clue, the dot sliding along it to a band, the bar that edits the clue picked. */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { flushSync, mount, unmount } from 'svelte';
import Plan from './Plan.svelte';
import { createLandmarksState } from './state.svelte.js';
import { BAND_RADIUS, PLAN_REACH } from '../../lib/landmarks/clues.js';

function fakeApi() {
  return {
    estimate: vi.fn(async () => ({})),
    facts: vi.fn(async () => ({})),
    list: vi.fn(async () => []),
    cancel: vi.fn(async () => ({})),
  };
}

// the field 600 × 300: the eye at (300, 272), the far ring 228.6 px out
const EYE = { x: 300, y: 272 };
const R = (EYE.y - 16) / PLAN_REACH;

let live = [];
function plan(state) {
  // happy-dom lays nothing out: the field is 600 × 300, the plan with its bar 600 × 380
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(600);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockImplementation(function () {
    return this.classList?.contains('lm-plan-field') ? 300 : 380;
  });
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(Plan, { target, props: { search: state } });
  live.push({ component, target });
  flushSync();
  return { root: target, field: target.querySelector('.lm-plan-field') };
}

function withClues(...list) {
  const state = createLandmarksState({ api: fakeApi() });
  state.setPicture({ path: 'media/a.jpg', kind: 'image' }, 'c1');
  for (const [kind, at] of list) state.addClue(kind, at);
  return state;
}

function press(node, type, x, y) {
  node.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, pointerId: 1 }));
  flushSync();
}
const button = (root, label) => [...root.querySelectorAll('button')].find((b) => b.textContent.trim() === label);

afterEach(() => {
  vi.restoreAllMocks();
  for (const { component, target } of live) {
    unmount(component);
    target.remove();
  }
  live = [];
});

describe('the plan', () => {
  it('says it is a sketch, and waits for the first clue', () => {
    const { root } = plan(createLandmarksState({ api: fakeApi() }));
    expect(root.textContent).toContain('A sketch, not to scale.');
    expect(root.textContent).toContain('Each clue shows here, seen from above.');
    expect([...root.querySelectorAll('.lm-ring-say')].map((t) => t.textContent)).toEqual(['300 m', '2 km', '8 km']);
    expect([...root.querySelectorAll('.lm-band-say')].map((t) => t.textContent)).toEqual(['Near', 'Mid', 'Far']);
  });

  it('draws each clue as a ray and a numbered dot in its colour, a thing off the frame as its side', () => {
    const state = withClues(['worship', { click: { u: 0.5, v: 0.4 } }], ['water', { side: 'left' }]);
    const { root } = plan(state);
    const dots = [...root.querySelectorAll('.lm-dot')];
    expect(dots.map((d) => d.textContent.trim())).toEqual(['1', '2']);
    // straight ahead, in the middle of the mid band
    expect(dots[0].getAttribute('transform')).toBe(`translate(${EYE.x.toFixed(1)} ${(EYE.y - BAND_RADIUS.mid * R).toFixed(1)})`);
    // to the left, level with the eye
    expect(dots[1].getAttribute('transform')).toBe(`translate(${(EYE.x - BAND_RADIUS.mid * R).toFixed(1)} ${EYE.y.toFixed(1)})`);
    expect(root.querySelectorAll('.lm-ray')).toHaveLength(2);
    expect(root.querySelector('.lm-clue').getAttribute('style')).toContain('#ff7ad9');
    expect(root.querySelector('.lm-plan-empty')).toBeNull();
  });

  it('slides a dot along its own ray only, and snaps it to the band it is let go in', () => {
    const state = withClues(['tower', { click: { u: 0.5, v: 0.4 } }]);
    const { root, field } = plan(state);
    const dot = root.querySelector('.lm-dot circle');
    press(dot, 'pointerdown', EYE.x, EYE.y - BAND_RADIUS.mid * R);
    // far off to the side: only how far along the ray it lies counts
    press(field, 'pointermove', EYE.x + 120, EYE.y - 0.1 * R);
    expect(root.querySelector('.lm-dot-say').textContent).toBe('≈ 90 m');
    press(field, 'pointerup', EYE.x + 120, EYE.y - 0.1 * R);
    expect(state.clues[0]).toMatchObject({ band: 'near', distance_m: null });
    expect(root.querySelector('.lm-dot').getAttribute('transform')).toBe(`translate(${EYE.x.toFixed(1)} ${(EYE.y - BAND_RADIUS.near * R).toFixed(1)})`);
  });

  it('edits the clue picked: its band, a measured distance, none that way', () => {
    const state = withClues(['worship', { click: { u: 0.3, v: 0.4 } }]);
    const { root } = plan(state);
    const bar = root.querySelector('.lm-plan-bar');
    expect(bar.textContent).toContain('Worship');
    expect(bar.textContent).toMatch(/° left ±\d+°/);
    button(root, 'Far').click();
    flushSync();
    expect(state.clues[0].band).toBe('far');
    const measured = root.querySelector('.lm-measured input');
    measured.value = '640';
    measured.dispatchEvent(new Event('change', { bubbles: true }));
    flushSync();
    expect(state.clues[0]).toMatchObject({ distance_m: 640, band: 'mid' });
    expect(root.querySelector('.lm-dot-say').textContent).toBe('640 m');
    // a band picked again lets the measure go
    button(root, 'Near').click();
    flushSync();
    expect(state.clues[0]).toMatchObject({ distance_m: null, band: 'near' });
    button(root, 'None that way').click();
    flushSync();
    expect(state.clues[0].seen).toBe(false);
    expect(root.querySelector('.lm-clue').classList.contains('none')).toBe(true);
    // sure is for water alone
    expect(button(root, 'Sure')).toBeUndefined();
  });

  it('offers sure for water, drawn as a second ring', () => {
    const state = withClues(['water', { click: { u: 0.6, v: 0.7 } }]);
    const { root } = plan(state);
    button(root, 'Sure').click();
    flushSync();
    expect(state.clues[0].sure).toBe(true);
    expect(root.querySelector('.lm-dot-sure')).not.toBeNull();
  });

  it('draws an outline about a building’s dot, corner by corner', () => {
    const state = withClues(['buildings', { click: { u: 0.5, v: 0.6 } }]);
    const { root, field } = plan(state);
    button(root, 'Outline').click();
    flushSync();
    expect(root.querySelector('.lm-plan-bar').textContent).toContain('Click its corners about the dot.');
    const dotY = EYE.y - BAND_RADIUS.mid * R;
    press(field, 'pointerdown', EYE.x - 10, dotY - 10);
    press(field, 'pointerdown', EYE.x + 10, dotY - 10);
    expect(button(root, 'Done').disabled).toBe(true);
    press(field, 'pointerdown', EYE.x + 10, dotY + 10);
    button(root, 'Done').click();
    flushSync();
    const shape = state.clues[0].shape;
    expect(shape.kind).toBe('polygon');
    expect(shape.points).toHaveLength(3);
    expect(shape.points[0][0]).toBeCloseTo(-10 / R, 3);
    expect(shape.points[0][1]).toBeCloseTo(10 / R, 3);
    expect(root.querySelector('polygon.lm-shape')).not.toBeNull();
    expect(button(root, 'Redraw')).toBeDefined();
  });

  it('draws a line across the plan for a road, and leaves the drawing on Escape', () => {
    const state = withClues(['road', { click: { u: 0.4, v: 0.8 } }]);
    const { root, field } = plan(state);
    button(root, 'Line').click();
    flushSync();
    press(field, 'pointerdown', EYE.x - 50, EYE.y - 40);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape', bubbles: true }));
    flushSync();
    expect(state.clues[0].shape).toBeNull();
    button(root, 'Line').click();
    flushSync();
    press(field, 'pointerdown', EYE.x - 50, EYE.y - 40);
    press(field, 'pointerdown', EYE.x + 60, EYE.y - 150);
    field.dispatchEvent(new KeyboardEvent('keydown', { key: 'Enter', bubbles: true }));
    flushSync();
    expect(state.clues[0].shape).toMatchObject({ kind: 'line' });
    expect(root.querySelector('polyline.lm-shape')).not.toBeNull();
  });

  it('asks to pick a clue when none is, and deletes the one picked', () => {
    const state = withClues(['tower', { click: { u: 0.5, v: 0.4 } }]);
    const { root } = plan(state);
    root.querySelector('[aria-label="Delete clue 1"]').click();
    flushSync();
    expect(state.clues).toHaveLength(0);
    state.addClue('rail', { click: { u: 0.2, v: 0.4 } });
    state.setFocus(null);
    flushSync();
    expect(root.textContent).toContain('Pick a clue to say how far it stands.');
  });
});
