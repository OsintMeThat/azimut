// @vitest-environment happy-dom
/** The photo pane: what the tools out draw (point, line, outline, horizon), clues picked, moved and deleted, the picture read. */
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

/** A stand-in for the app's reading of the picture: every op answered at once, nothing found unless said. */
function fakeTracer(over = {}) {
  return {
    snapLine: vi.fn(async (target, stroke, { closed = false } = {}) => ({ shape: null, raw: { kind: closed ? 'polygon' : 'line', points: stroke }, says: 'Nothing to snap to.' })),
    wand: vi.fn(async () => ({ shape: null, says: 'Nothing there.' })),
    cut: vi.fn(async () => ({ shape: null, says: 'Nothing there.' })),
    horizon: vi.fn(async () => ({ shape: null, says: 'No converging edges to read a horizon from: drag it by hand.' })),
    tracks: vi.fn(async () => ({ shape: null, suggestions: [] })),
    cancel: vi.fn(),
    ...over,
  };
}
/** Lets the stand-in's answers land. */
const landed = async () => {
  await new Promise((resolve) => setTimeout(resolve, 0));
  flushSync();
};

let live = [];
/** The pane 800 × 600 over a 4:3 photo: the photo fills it, so a pixel is a share of it. */
function pane(state, props = {}) {
  // happy-dom lays nothing out: the pane's size is read once, as it mounts
  vi.spyOn(HTMLElement.prototype, 'clientWidth', 'get').mockReturnValue(800);
  vi.spyOn(HTMLElement.prototype, 'clientHeight', 'get').mockReturnValue(600);
  const target = document.createElement('div');
  document.body.append(target);
  const component = mount(PhotoPane, { target, props: { search: state, caseId: 'c1', tracer: fakeTracer(), ...props } });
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

function press(node, type, x, y, more = {}) {
  node.dispatchEvent(new PointerEvent(type, { bubbles: true, cancelable: true, clientX: x, clientY: y, button: 0, pointerId: 1, ...more }));
  flushSync();
}
const click = (node, x, y) => {
  press(node, 'pointerdown', x, y);
  press(node, 'pointerup', x, y);
};
const kindButton = (root, label) => [...root.querySelectorAll('.lm-kind')].find((b) => b.textContent.trim() === label);
const byLabel = (root, label) => root.querySelector(`[aria-label="${label}"]`);
/** A stroke dragged through pixel points. */
function drag(box, points) {
  press(box, 'pointerdown', ...points[0]);
  for (const p of points.slice(1)) press(box, 'pointermove', ...p);
  press(box, 'pointerup', ...points.at(-1));
}
const key = (node, name, more = {}) => {
  node.dispatchEvent(new KeyboardEvent('keydown', { key: name, bubbles: true, cancelable: true, ...more }));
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

describe('the photo pane', () => {
  it('asks for the photo while there is none', () => {
    const onchoose = vi.fn();
    const { root } = pane(createLandmarksState({ api: fakeApi() }), { onchoose });
    expect(root.textContent).toContain('Add the photo you want to place.');
    [...root.querySelectorAll('button')].find((b) => b.textContent.includes('Choose a photo')).click();
    expect(onchoose).toHaveBeenCalledTimes(1);
  });

  it('shows the case’s photo with the line out, and says what to draw first', () => {
    const state = withPhoto();
    const { root } = pane(state);
    expect(root.querySelector('img').getAttribute('src')).toBe('/files/c1/media/street.jpg');
    expect(root.querySelector('.lm-hint').textContent).toBe('Draw the road you stand on: it says the most.');
    // the tools are the bar's over the photo and the plan (DrawBar); the pane says what the one out does
    expect(root.querySelector('[role="toolbar"]')).toBeNull();
    expect(state.tool).toBe('line');
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Draw along a road, a track or a rail.');
  });

  it('asks what is there at a click with the point out, and puts a numbered clue in its kind’s colour', () => {
    const state = withPhoto();
    state.setTool('point');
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
    state.setTool('point');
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

  it('still shows a thing a search kept off the frame, along its edge', () => {
    const state = withPhoto();
    state.addClue('water', { side: 'left' });
    const { root } = pane(state);
    const chip = root.querySelector('.lm-off.left .lm-chip');
    expect(chip.getAttribute('aria-label')).toBe('Clue 1: Water, off the frame left');
  });

  it('draws a line dragged along a road as a road on the ground, tidied', () => {
    const state = withPhoto();
    state.setLens({ zoom: ['normal'] });
    const { root, box } = pane(state);
    drag(box, [
      [400, 580],
      [402, 520],
      [399, 460],
      [401, 400],
      [400, 350],
    ]);
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0]).toMatchObject({ how: 'photo', form: 'line', kind: 'road', smart: true });
    // a hand's wobble straightened
    expect(state.clues[0].trace.photo.length).toBeLessThan(5);
    expect(state.shapeOf(state.clues[0]).kind).toBe('line');
    expect(root.querySelector('.lm-drawn polyline.lm-drawn-shape')).not.toBeNull();
    // picked: what the ground makes of it, and its kind to change
    expect(root.querySelector('.lm-tag').textContent).toContain('Road');
    expect(root.querySelector('.lm-tag').textContent).toMatch(/ahead · /);
    expect(root.querySelector('.lm-hint')).toBeNull();
  });

  it('lays a line on the edge it follows while the magnet is on, Ctrl+Z going back to the stroke as drawn', async () => {
    const snapped = [[0.47, 0.97], [0.51, 0.8], [0.49, 0.62]];
    const tracer = fakeTracer({ snapLine: vi.fn(async (target, stroke) => ({ shape: { kind: 'line', points: snapped }, raw: { kind: 'line', points: stroke } })) });
    const state = withPhoto();
    const { root, box } = pane(state, { tracer });
    drag(box, [
      [400, 580],
      [402, 480],
      [399, 380],
    ]);
    expect(tracer.snapLine).toHaveBeenCalledTimes(1);
    const [target, stroke, options] = tracer.snapLine.mock.calls[0];
    expect(target).toEqual({ case: 'c1', picture: 'media/street.jpg' });
    expect(stroke[0]).toEqual([0.5, 580 / 600]);
    expect(options).toEqual({ closed: false });
    const drawn = state.clues[0].trace.photo;
    await landed();
    expect(state.clues[0].trace.photo).toEqual(snapped);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Snapped to the picture: Ctrl+Z keeps your stroke.');
    state.undo();
    expect(state.clues[0].trace.photo).toEqual(drawn);
  });

  it('draws as is with Alt held or the magnet off, and keeps it off quietly for a file the case does not hold', async () => {
    const tracer = fakeTracer();
    const state = withPhoto();
    const { box } = pane(state, { tracer });
    press(box, 'pointerdown', 300, 580);
    press(box, 'pointermove', 310, 480);
    box.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: 310, clientY: 400, button: 0, pointerId: 1, altKey: true }));
    flushSync();
    expect(tracer.snapLine).not.toHaveBeenCalled();
    expect(state.magnet).toBe(true);
    state.setMagnet(false);
    flushSync();
    drag(box, [
      [500, 580],
      [510, 380],
    ]);
    expect(tracer.snapLine).not.toHaveBeenCalled();

    const local = createLandmarksState({ api: fakeApi(), dropUrl: () => {} });
    local.setPicture({ url: 'blob:here', kind: 'image', title: 'here.jpg' }, null);
    local.setSize({ width: 4000, height: 3000 });
    const other = fakeTracer();
    const { box: free } = pane(local, { caseId: null, tracer: other });
    drag(free, [
      [400, 580],
      [400, 380],
    ]);
    expect(other.snapLine).not.toHaveBeenCalled();
    expect(local.clues).toHaveLength(1);
  });

  it('outlines a field from a click by colour, the tolerance doing it again', async () => {
    const field = [[0.2, 0.7], [0.6, 0.68], [0.65, 0.9], [0.18, 0.92]];
    const wider = [[0.15, 0.65], [0.7, 0.62], [0.72, 0.95], [0.1, 0.96]];
    const tracer = fakeTracer({ wand: vi.fn(async (target, point, tolerance) => ({ shape: { kind: 'polygon', points: tolerance > 24 ? wider : field } })) });
    const state = withPhoto();
    state.setTool('outline');
    const { root, box } = pane(state, { tracer });
    const modes = [...root.querySelectorAll('[aria-label="How to outline"] button')];
    expect(modes.map((b) => b.textContent.trim())).toEqual(['By hand', 'By colour', 'By box']);
    modes[1].click();
    flushSync();
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Click inside a field or on a roof.');
    click(box, 320, 480);
    await landed();
    expect(tracer.wand).toHaveBeenCalledWith({ case: 'c1', picture: 'media/street.jpg' }, [0.4, 0.8], 24);
    expect(state.clues[0]).toMatchObject({ how: 'photo', form: 'polygon' });
    expect(state.clues[0].trace.photo).toEqual(field);
    // the colour cannot say what it is: the analyst is asked
    expect(root.querySelector('.lm-picker').textContent).toContain('What is it?');
    kindButton(root, 'Field').click();
    flushSync();
    expect(state.clues[0].kind).toBe('field');
    const slider = byLabel(root, 'Colour tolerance');
    slider.value = '40';
    slider.dispatchEvent(new Event('input', { bubbles: true }));
    await landed();
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0].trace.photo).toEqual(wider);
  });

  it('fills by colour from above too, asking among the kinds an outline takes, the tolerance doing it again', async () => {
    const field = [[0.2, 0.7], [0.6, 0.68], [0.65, 0.9], [0.18, 0.92]];
    const wider = [[0.15, 0.65], [0.7, 0.62], [0.72, 0.95], [0.1, 0.96]];
    const tracer = fakeTracer({ wand: vi.fn(async (target, point, tolerance) => ({ shape: { kind: 'polygon', points: tolerance > 24 ? wider : field } })) });
    const state = withPhoto();
    state.setMode('above');
    state.setTool('outline');
    const { root, box } = pane(state, { tracer });
    [...root.querySelectorAll('[aria-label="How to outline"] button')][1].click();
    flushSync();
    click(box, 320, 480);
    await landed();
    expect(state.items[0]).toMatchObject({ how: 'frame', form: 'polygon' });
    expect([...root.querySelectorAll('.lm-kind')].map((b) => b.textContent.trim())).toEqual(['Water', 'Buildings', 'Trees', 'Field', 'Vehicle', 'Nothing here']);
    kindButton(root, 'Field').click();
    flushSync();
    expect(state.items[0].kind).toBe('field');
    const slider = byLabel(root, 'Colour tolerance');
    slider.value = '40';
    slider.dispatchEvent(new Event('input', { bubbles: true }));
    await landed();
    expect(state.items).toHaveLength(1);
    expect(state.items[0].trace.photo).toEqual(wider);
  });

  it('cuts a building out of a box dragged round it', async () => {
    const walls = [[0.3, 0.6], [0.5, 0.6], [0.5, 0.8], [0.3, 0.8]];
    const tracer = fakeTracer({ cut: vi.fn(async () => ({ shape: { kind: 'polygon', points: walls } })) });
    const state = withPhoto();
    state.setTool('outline');
    const { root, box } = pane(state, { tracer });
    [...root.querySelectorAll('[aria-label="How to outline"] button')][2].click();
    flushSync();
    press(box, 'pointerdown', 200, 330);
    press(box, 'pointermove', 300, 420);
    expect(root.querySelector('.lm-box')).not.toBeNull();
    press(box, 'pointermove', 440, 510);
    press(box, 'pointerup', 440, 510);
    await landed();
    expect(tracer.cut).toHaveBeenCalledWith({ case: 'c1', picture: 'media/street.jpg' }, { box: [0.25, 0.55, 0.55, 0.85] });
    expect(state.clues[0]).toMatchObject({ how: 'photo', form: 'polygon', kind: 'buildings' });
    expect(root.querySelector('.lm-box')).toBeNull();
  });

  it('finds the horizon where the picture’s edges meet, showing them faintly, a box aiming it', async () => {
    const tracer = fakeTracer({
      horizon: vi.fn(async () => ({
        shape: { kind: 'line', points: [[0, 0.43], [1, 0.45]] },
        horizon: { v: 0.44, roll: -1.2, give: 0.004 },
        vanishing: { u: 0.52, v: 0.44 },
        suggestions: [
          { kind: 'line', points: [[0.3, 0.95], [0.48, 0.5]] },
          { kind: 'line', points: [[0.75, 0.95], [0.55, 0.5]] },
        ],
      })),
    });
    const state = withPhoto();
    state.setTool('horizon');
    const { root, box } = pane(state, { tracer });
    [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Find it').click();
    await landed();
    expect(tracer.horizon).toHaveBeenCalledWith({ case: 'c1', picture: 'media/street.jpg' }, undefined);
    expect(state.camera.horizon).toMatchObject({ v: 0.44, roll: -1.2 });
    expect(root.querySelectorAll('.lm-voter')).toHaveLength(2);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Found where the edges shown meet.');
    press(box, 'pointerdown', 160, 300, { shiftKey: true });
    press(box, 'pointermove', 640, 590, { shiftKey: true });
    press(box, 'pointerup', 640, 590, { shiftKey: true });
    await landed();
    expect(tracer.horizon).toHaveBeenLastCalledWith({ case: 'c1', picture: 'media/street.jpg' }, { box: [0.2, 0.5, 0.8, 590 / 600] });
    // another tool lets the edges go
    state.setTool('line');
    flushSync();
    expect(root.querySelectorAll('.lm-voter')).toHaveLength(0);
  });

  it('says when the picture holds no horizon to find', async () => {
    const state = withPhoto();
    state.setTool('horizon');
    const { root } = pane(state);
    [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Find it').click();
    await landed();
    expect(state.camera.horizon).toBeNull();
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('drag it by hand');
  });

  it('traces a frame from above as a map', () => {
    const state = withPhoto();
    state.setMode('above');
    const { root, box } = pane(state);
    expect(root.querySelector('.lm-hint').textContent).toBe('Seen from above, the frame is a map: trace its roads and houses.');
    drag(box, [
      [160, 300],
      [400, 302],
      [640, 300],
    ]);
    expect(state.items[0]).toMatchObject({ id: 'e1', how: 'frame', kind: 'road', form: 'line' });
    expect(state.clues).toHaveLength(0);
    expect(root.querySelector('.lm-tag').textContent).toContain('a line, traced from above');
  });

  it('hatches a patch traced empty on the frame, never filled as a thing', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.1, 0.1], [0.3, 0.1], [0.3, 0.3], [0.1, 0.3]], tidy: false });
    const patch = state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]], tidy: false });
    state.updateClue(patch.id, { kind: 'empty' });
    const { root } = pane(state);
    const [house, empty] = root.querySelectorAll('.lm-drawn');
    expect(house.classList.contains('empty')).toBe(false);
    expect(house.querySelector('.lm-drawn-shape').getAttribute('style') ?? '').not.toContain('url(');
    expect(empty.classList.contains('empty')).toBe(true);
    const fill = empty.querySelector('.lm-drawn-shape').getAttribute('style');
    const id = /url\(#([^)]+)\)/.exec(fill)?.[1];
    expect(id).toMatch(/-hatch$/);
    expect(root.querySelector(`pattern[id="${id}"]`)).not.toBeNull();
  });

  it('edits an element traced from above on the frame: its corners and the whole of it', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'polygon', stroke: [[0.4, 0.4], [0.6, 0.4], [0.6, 0.6], [0.4, 0.6]], tidy: false });
    const { root, box } = pane(state);
    const corner = root.querySelector('[data-handle="corner"][data-index="2"]');
    press(corner, 'pointerdown', 480, 360);
    press(box, 'pointermove', 520, 380);
    press(box, 'pointerup', 520, 380);
    expect(state.items[0].trace.photo[2]).toEqual([0.65, 0.6333]);
    const body = root.querySelector('.lm-drawn-shape');
    press(body, 'pointerdown', 400, 300);
    press(box, 'pointermove', 440, 300);
    press(box, 'pointermove', 480, 300);
    press(box, 'pointerup', 480, 300);
    expect(state.items[0].trace.photo[0][0]).toBeCloseTo(0.5, 4);
    // the drag was one edit, the corner another
    state.undo();
    expect(state.items[0].trace.photo[0][0]).toBeCloseTo(0.4, 4);
    state.undo();
    expect(state.items[0].trace.photo[2]).toEqual([0.6, 0.6]);
  });

  it('moves a clue set on the plan by its dashed shape on the photo, on the ground under the pointer', () => {
    const state = withPhoto();
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [0, 40]], tidy: false });
    const { root, box } = pane(state);
    const before = state.clues[0].shape.points;
    const hit = root.querySelector('.lm-drawn.plan .lm-drawn-hit');
    const [x, y] = hit.getAttribute('points').split(' ')[0].split(',').map(Number);
    expect(() => {
      press(hit, 'pointerdown', x, y);
      press(box, 'pointermove', x + 30, y);
      press(box, 'pointermove', x + 60, y);
      press(box, 'pointerup', x + 60, y);
    }).not.toThrow();
    const after = state.clues[0].shape.points;
    expect(after[0][0]).toBeGreaterThan(before[0][0]);
    expect(state.clues[0].how).toBe('plan');
    // pressing it over the horizon only picks it, and a move after it is harmless
    expect(() => {
      press(hit, 'pointerdown', x, 100);
      press(box, 'pointermove', x + 40, 90);
      press(box, 'pointerup', x + 40, 90);
    }).not.toThrow();
    expect(state.clues[0].shape.points).toEqual(after);
  });

  it('says from above that a horizon let go leaves its tilt', () => {
    const state = withPhoto();
    state.setMode('above');
    state.setHorizon({ v: -0.3, roll: 0 });
    state.setTool('horizon');
    const { root } = pane(state);
    expect([...root.querySelectorAll('.lm-tool-hint button')].map((b) => b.textContent.trim())).toContain('No horizon');
    const clear = [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'No horizon');
    expect(clear.getAttribute('title')).toBe('Let the horizon go: the tilt it gave stays');
    clear.click();
    flushSync();
    expect(state.above).toMatchObject({ view: 'oblique', horizon: null });
    expect(state.above.tilt_deg).toBeGreaterThan(0);
    expect(state.aboveRead.error).toBe('');
  });

  it('drags a traced line’s width by its handle', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.2, 0.5], [0.8, 0.5]], tidy: false });
    const { root, box } = pane(state);
    const handle = root.querySelector('[data-handle="width"]');
    expect(Number(handle.getAttribute('y')) + 5).toBeCloseTo(312, 0);
    press(handle, 'pointerdown', 400, 312);
    press(box, 'pointermove', 400, 320);
    press(box, 'pointermove', 400, 330);
    press(box, 'pointerup', 400, 330);
    expect(state.items[0].width).toBeCloseTo(60 / 800, 4);
    expect(root.querySelector('.lm-band').getAttribute('stroke-width')).toBe('60');
    state.undo();
    expect(state.items[0].width).toBeNull();
  });

  it('suggests the light tracks the app sees, kept one by one', async () => {
    const tracks = [
      { kind: 'line', points: [[0.1, 0.2], [0.9, 0.25]] },
      { kind: 'line', points: [[0.3, 0.9], [0.35, 0.1]] },
    ];
    const tracer = fakeTracer({ tracks: vi.fn(async () => ({ shape: null, suggestions: tracks })) });
    const state = withPhoto();
    state.setMode('above');
    const { root } = pane(state, { tracer });
    [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Suggest tracks').click();
    await landed();
    expect(tracer.tracks).toHaveBeenCalledWith({ case: 'c1', picture: 'media/street.jpg' });
    expect(root.querySelectorAll('.lm-suggest')).toHaveLength(2);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('2 tracks seen: click one to keep it.');
    press(root.querySelector('[data-suggest="1"]'), 'pointerdown', 260, 300);
    expect(state.items).toHaveLength(1);
    expect(state.items[0]).toMatchObject({ kind: 'road', how: 'frame' });
    expect(state.items[0].trace.photo).toEqual(tracks[1].points);
    expect(root.querySelectorAll('.lm-suggest')).toHaveLength(1);
  });

  it('finds everything the frame shows in one press, marked found, a second press replacing what is still unchecked', async () => {
    const found = [
      { what: 'paved', kind: 'road', shape: { kind: 'line', points: [[0.1, 0.2], [0.9, 0.25]] }, width: 0.04 },
      { what: 'building', kind: 'buildings', shape: { kind: 'polygon', points: [[0.5, 0.5], [0.6, 0.5], [0.6, 0.6], [0.5, 0.6]] } },
      { what: 'trees', kind: 'trees', shape: { kind: 'polygon', points: [[0.1, 0.6], [0.3, 0.6], [0.2, 0.8]] } },
    ];
    const answer = { shape: null, found, by: 'model', counts: { paved: 1, track: 0, building: 1, water: 0, trees: 1, field: 0 }, reader: { state: 'kept', megabytes: 98 } };
    const tracer = fakeTracer({ find: vi.fn(async () => answer) });
    const state = withPhoto();
    state.setMode('above');
    const { root } = pane(state, { tracer });
    const findButton = () => [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Find everything');
    findButton().click();
    await landed();
    expect(tracer.find).toHaveBeenCalledWith({ case: 'c1', picture: 'media/street.jpg' }, { acrossM: null });
    expect(state.items.map((one) => [one.id, one.kind, one.form, one.found])).toEqual([
      ['e1', 'road', 'line', true],
      ['e2', 'buildings', 'polygon', true],
      ['e3', 'trees', 'polygon', true],
    ]);
    expect(state.items[0].width).toBe(0.04);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Found 1 road, 1 building and 1 wood: keep, fix or delete each.');
    expect([...root.querySelectorAll('.lm-tool-hint button')].some((b) => b.textContent === 'Get the reader')).toBe(false);
    // the analyst touches one: it is theirs now, and a second reading leaves it
    state.updateClue('e2', { kind: 'buildings' });
    expect(state.items.find((one) => one.id === 'e2').found).toBeUndefined();
    findButton().click();
    await landed();
    expect(state.items.map((one) => [one.id, Boolean(one.found)])).toEqual([
      ['e2', false],
      ['e3', true],
      ['e4', true],
      ['e5', true],
    ]);
    state.undo();
    expect(state.items).toHaveLength(3);
  });

  it('offers the frame reader after a reading by colour, downloads it on a press and reads the frame again with it', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const byColour = { shape: null, found: [], by: 'colour', counts: {}, says: 'Nothing clear enough to trace was found.', reader: { state: 'none', megabytes: 98 } };
    const byModel = { shape: null, found: [{ kind: 'buildings', shape: { kind: 'polygon', points: [[0.5, 0.5], [0.6, 0.5], [0.6, 0.6]] } }], by: 'model', counts: { building: 1 }, reader: { state: 'kept', megabytes: 98 } };
    const find = vi.fn(async () => (find.mock.calls.length > 1 ? byModel : byColour));
    const reader = {
      download: vi.fn(async () => ({ state: 'downloading', megabytes: 98, progress: { bytes: 10, total: 100 } })),
      get: vi.fn(async () => ({ state: 'kept', megabytes: 98 })),
      stop: vi.fn(),
    };
    const tracer = fakeTracer({ find, reader });
    const state = withPhoto();
    state.setMode('above');
    const { root } = pane(state, { tracer });
    const button = (label) => [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === label);
    button('Find everything').click();
    await landed();
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Nothing clear enough to trace was found.');
    expect(button('Get the reader').title).toContain('Hugging Face, 98 MB, free');
    button('Get the reader').click();
    await landed();
    expect(reader.download).toHaveBeenCalledTimes(1);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Downloading the frame reader… 10%');
    expect(button('Stop').title).toBe('Stop the download: what came in is thrown away');
    await vi.advanceTimersByTimeAsync(1100);
    await landed();
    expect(find).toHaveBeenCalledTimes(2);
    expect(state.items).toHaveLength(1);
    expect(state.items[0]).toMatchObject({ kind: 'buildings', found: true });
    vi.useRealTimers();
  });

  it('lets an answer go when the frame changed while it was read', async () => {
    let answer;
    const find = vi.fn(() => new Promise((resolve) => (answer = resolve)));
    const state = withPhoto();
    state.setMode('above');
    const { root } = pane(state, { tracer: fakeTracer({ find }) });
    [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Find everything').click();
    await landed();
    state.setPicture({ path: 'media/other.jpg', kind: 'image', title: 'other.jpg' }, 'c1');
    flushSync();
    answer({ shape: null, found: [{ kind: 'buildings', shape: { kind: 'polygon', points: [[0.5, 0.5], [0.6, 0.5], [0.6, 0.6]] } }], by: 'model', counts: { building: 1 }, reader: { state: 'kept' } });
    await landed();
    expect(state.items).toHaveLength(0);
    expect(root.querySelector('.lm-tool-hint')?.textContent ?? '').not.toContain('Found');
    expect([...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Find everything').disabled).toBe(false);
  });

  it('follows the download no further once the pane closes, nor when its progress cannot be read', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const byColour = { shape: null, found: [], by: 'colour', counts: {}, says: 'Nothing clear enough to trace was found.', reader: { state: 'none', megabytes: 98 } };
    const download = vi.fn(async () => ({ state: 'downloading', megabytes: 98, progress: { bytes: 1, total: 100 } }));
    // the progress cannot be read: said once, not asked again every second
    const failing = { download, get: vi.fn(async () => ({ shape: null, says: 'Azimut is not running.', failed: true })), stop: vi.fn() };
    const find = vi.fn(async () => byColour);
    const state = withPhoto();
    state.setMode('above');
    const first = pane(state, { tracer: fakeTracer({ find, reader: failing }) });
    const button = (root, label) => [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === label);
    button(first.root, 'Find everything').click();
    await landed();
    button(first.root, 'Get the reader').click();
    await landed();
    await vi.advanceTimersByTimeAsync(3500);
    await landed();
    expect(failing.get).toHaveBeenCalledTimes(1);
    expect(first.root.querySelector('.lm-tool-hint').textContent).toContain("The download's progress could not be read: Azimut is not running.");
    // closed while a progress read is on its way: once in, nothing reads the frame from the closed pane
    let progress;
    const slow = { download, get: vi.fn(() => new Promise((resolve) => (progress = resolve))), stop: vi.fn() };
    const second = pane(state, { tracer: fakeTracer({ find, reader: slow }) });
    button(second.root, 'Find everything').click();
    await landed();
    button(second.root, 'Get the reader').click();
    await landed();
    await vi.advanceTimersByTimeAsync(1100);
    expect(slow.get).toHaveBeenCalledTimes(1);
    const { component, target } = live.pop();
    unmount(component);
    target.remove();
    progress({ state: 'kept', megabytes: 98 });
    await vi.advanceTimersByTimeAsync(2500);
    expect(find).toHaveBeenCalledTimes(2);
    expect(slow.get).toHaveBeenCalledTimes(1);
    expect(state.items).toHaveLength(0);
    vi.useRealTimers();
  });

  it('stops the reader\'s download on a press and offers it again', async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    const answer = { shape: null, found: [], by: 'colour', counts: {}, says: 'Nothing clear enough to trace was found.', reader: { state: 'none', megabytes: 98 } };
    const reader = {
      download: vi.fn(async () => ({ state: 'downloading', megabytes: 98, progress: { bytes: 5, total: 100 } })),
      get: vi.fn(async () => ({ state: 'downloading', megabytes: 98, progress: { bytes: 6, total: 100 } })),
      stop: vi.fn(async () => ({ state: 'none', megabytes: 98 })),
    };
    const tracer = fakeTracer({ find: vi.fn(async () => answer), reader });
    const state = withPhoto();
    state.setMode('above');
    const { root } = pane(state, { tracer });
    const button = (label) => [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === label);
    button('Find everything').click();
    await landed();
    button('Get the reader').click();
    await landed();
    await vi.advanceTimersByTimeAsync(1100);
    expect(reader.get).toHaveBeenCalledTimes(1);
    button('Stop').click();
    await landed();
    expect(reader.stop).toHaveBeenCalledTimes(1);
    await vi.advanceTimersByTimeAsync(3000);
    expect(reader.get).toHaveBeenCalledTimes(1);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Download stopped.');
    expect(button('Get the reader')).toBeTruthy();
    expect(button('Stop')).toBeUndefined();
    vi.useRealTimers();
  });

  it('keeps a stroke as drawn with Alt held', () => {
    const state = withPhoto();
    const { box } = pane(state);
    press(box, 'pointerdown', 300, 580);
    press(box, 'pointermove', 310, 520);
    press(box, 'pointermove', 300, 470);
    press(box, 'pointermove', 315, 420);
    box.dispatchEvent(new PointerEvent('pointerup', { bubbles: true, clientX: 315, clientY: 420, button: 0, pointerId: 1, altKey: true }));
    flushSync();
    expect(state.clues[0].smart).toBe(false);
  });

  it('draws an outline corner by corner, closed with Enter, taken for buildings', () => {
    const state = withPhoto();
    state.setTool('outline');
    const { root, box } = pane(state);
    click(box, 300, 500);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Click each corner');
    click(box, 500, 500);
    click(box, 520, 560);
    click(box, 290, 565);
    expect(root.querySelectorAll('.lm-stroke-corner')).toHaveLength(4);
    key(box, 'Enter');
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0]).toMatchObject({ how: 'photo', form: 'polygon', kind: 'buildings' });
    // a building's foot squared on the ground
    expect(state.shapeOf(state.clues[0]).points).toHaveLength(4);
  });

  it('lets a stroke clicked corner by corner go on Escape', () => {
    const state = withPhoto();
    const { root, box } = pane(state);
    click(box, 300, 500);
    click(box, 340, 420);
    key(box, 'Escape');
    expect(root.querySelector('.lm-stroke')).toBeNull();
    expect(state.clues).toHaveLength(0);
  });

  it('moves a drawn clue on the photo and drags its corners, read again on the ground', () => {
    const state = withPhoto();
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.5, 0.95], [0.5, 0.6]] });
    const { root, box } = pane(state);
    const before = state.clues[0].trace.photo;
    press(root.querySelector('.lm-drawn-hit'), 'pointerdown', 400, 480);
    press(box, 'pointermove', 440, 480);
    press(box, 'pointerup', 440, 480);
    expect(state.clues[0].trace.photo[0][0]).toBeCloseTo(before[0][0] + 0.05, 3);
    expect(state.clues[0].how).toBe('photo');
    const corner = root.querySelector('[data-handle="corner"][data-index="1"]');
    press(corner, 'pointerdown', Number(corner.getAttribute('cx')), Number(corner.getAttribute('cy')));
    press(box, 'pointermove', 480, 330);
    press(box, 'pointerup', 480, 330);
    expect(state.clues[0].trace.photo[1]).toEqual([0.6, 0.55]);
    // one drag, one edit: undone, the corner is back
    state.undo();
    expect(state.clues[0].trace.photo[1][1]).toBeCloseTo(before[1][1], 4);
  });

  it('takes the next line as a road’s other edge while it waits for one', () => {
    const state = withPhoto();
    const road = state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.4, 0.98], [0.47, 0.62]] });
    state.setEdging(road.id);
    const { root, box } = pane(state);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Draw the road’s other edge');
    drag(box, [
      [496, 588],
      [460, 480],
      [424, 372],
    ]);
    expect(state.clues).toHaveLength(1);
    expect(state.clues[0].trace.edge.length).toBeGreaterThanOrEqual(2);
    // both edges drawn, in the road's colour
    expect(root.querySelectorAll('.lm-drawn polyline.lm-drawn-shape')).toHaveLength(2);
  });

  it('changes a drawn clue’s kind from its tag', () => {
    const state = withPhoto();
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.5, 0.95], [0.5, 0.6]] });
    const { root } = pane(state);
    root.querySelector('.lm-tag-kind').click();
    flushSync();
    expect(root.querySelector('.lm-picker').textContent).toContain('What is it?');
    kindButton(root, 'Rail').click();
    flushSync();
    expect(state.clues[0].kind).toBe('rail');
  });

  it('shows what is drawn on the plan where it is in view, dashed', () => {
    const state = withPhoto();
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, 10], [0, 80]], tidy: false });
    state.addDrawn({ how: 'plan', form: 'line', stroke: [[0, -10], [0, -80]], tidy: false });
    const { root } = pane(state);
    // the one ahead shows, the one behind does not
    expect(root.querySelectorAll('.lm-drawn.plan')).toHaveLength(1);
    expect(root.querySelector('.lm-drawn.plan [data-clue]').getAttribute('data-clue')).toBe('c1');
  });

  it('sets the horizon along a level stroke, or from two edges of a straight road', () => {
    const state = withPhoto();
    state.setTool('horizon');
    const { root, box } = pane(state);
    expect(root.querySelector('.lm-tool-hint').textContent).toContain('Drag along the horizon, or along both edges of a straight road.');
    drag(box, [
      [40, 250],
      [760, 262],
    ]);
    expect(state.camera.horizon.v).toBeCloseTo(256 / 600, 3);
    // rising to the left
    expect(state.camera.horizon.roll).toBeLessThan(0);
    expect(root.querySelectorAll('[data-handle^="h-"]')).toHaveLength(3);
    // the road's two edges meet where the horizon runs
    drag(box, [
      [300, 590],
      [380, 330],
    ]);
    expect(root.querySelectorAll('.lm-edge')).toHaveLength(1);
    drag(box, [
      [500, 590],
      [420, 330],
    ]);
    expect(state.camera.horizon.v).toBeCloseTo(265 / 600, 2);
    expect(root.querySelectorAll('.lm-edge')).toHaveLength(0);
    // Level lets it go: the camera is read as held level
    [...root.querySelectorAll('.lm-tool-hint button')].find((b) => b.textContent === 'Level').click();
    flushSync();
    expect(state.camera.horizon).toBeNull();
  });

  it('draws the horizon as a thin solid line with its name, apart from the dashed road edges', () => {
    const state = withPhoto();
    state.setHorizon({ v: 0.4, roll: 0 });
    const { root } = pane(state);
    expect(root.querySelector('.lm-horizon-say').textContent).toBe('horizon');
    expect(root.querySelector('.lm-horizon-line')).not.toBeNull();
  });

  it('raises the horizon by its middle handle', () => {
    const state = withPhoto();
    state.setHorizon({ v: 0.5, roll: 0 });
    state.setTool('horizon');
    const { root, box } = pane(state);
    press(root.querySelector('[data-handle="h-mid"]'), 'pointerdown', 400, 300);
    press(box, 'pointermove', 400, 240);
    press(box, 'pointerup', 400, 240);
    expect(state.camera.horizon.v).toBeCloseTo(0.4, 3);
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

describe('what the photo shows of each clue', () => {
  it('fades a clue switched off, still there to pick', () => {
    const state = withPhoto();
    state.setTool('point');
    state.addClue('tower', { click: { u: 0.25, v: 0.5 } });
    state.setOff('c1', true);
    const { root } = pane(state);
    const marker = root.querySelector('.lm-marker[data-clue="c1"]');
    expect(marker.classList.contains('off')).toBe(true);
  });

  it('numbers a stroke where the hand began it, inside the photo', () => {
    const state = withPhoto();
    const { root, box } = pane(state);
    drag(box, [
      [400, 598],
      [402, 480],
      [399, 380],
    ]);
    const badge = root.querySelector('.lm-badge[data-clue="c1"]');
    const [x, y] = badge.getAttribute('transform').match(/translate\(([-\d.]+) ([-\d.]+)\)/).slice(1).map(Number);
    // the stroke began at the photo's very foot: its number stands there, held whole above the edge
    expect(x).toBeCloseTo(400, -1);
    expect(y).toBeCloseTo(589, 0);
  });

  it('names a clue by its OpenStreetMap tag on its tag', () => {
    const state = withPhoto();
    state.addClue('tower', { click: { u: 0.25, v: 0.5 }, tag: 'man_made=water_tower' });
    const { root } = pane(state);
    expect(root.querySelector('.lm-tag-kind').textContent.trim()).toBe('Water tower');
  });

  it('lays a road’s surface on the photo in perspective, as wide as it is held', () => {
    const state = withPhoto();
    state.setHorizon({ v: 0.4, roll: 0 });
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.5, 0.98], [0.5, 0.8], [0.5, 0.6]] });
    const { root } = pane(state);
    expect(state.shapeOf(state.clues[0]).width).toBeGreaterThan(0);
    expect(root.querySelectorAll('.lm-road-surface').length).toBeGreaterThan(0);
    // its two edges, not the band's outline the photo's frame cuts
    expect(root.querySelectorAll('.lm-road-edge')).toHaveLength(2);
  });

  it('asks OpenStreetMap’s tags of a point from the ground, and of a traced element from above too', () => {
    const state = withPhoto();
    state.setTool('point');
    const { root, box } = pane(state);
    click(box, 200, 450);
    expect(root.querySelector('.lm-picker-more')).not.toBeNull();
    key(root.querySelector('.lm-picker'), 'Escape');
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    flushSync();
    const line = root.querySelector('.lm-drawn-hit');
    click(line, 400, 300);
    line.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, clientX: 400, clientY: 300 }));
    flushSync();
    // its form's kinds, and the same More precise… as from the ground: tags, a filter, a script
    expect([...root.querySelectorAll('.lm-kind')].map((b) => b.textContent.trim())).toEqual(['Road', 'Rail', 'Water']);
    expect(root.querySelector('.lm-picker-more')).not.toBeNull();
  });

  it('takes the double click the browser aims at the pane holding the pointer for the thing pressed', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.setFocus(null);
    const { root, box } = pane(state);
    // the press lands on the line; the double click, captured, on the pane itself
    click(root.querySelector('.lm-drawn-hit'), 400, 300);
    click(root.querySelector('.lm-drawn-hit'), 400, 300);
    box.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, clientX: 400, clientY: 300 }));
    flushSync();
    expect(state.focus).toBe('e1');
    expect(root.querySelector('.lm-picker-head').textContent).toBe('What is it?');
    kindButton(root, 'Rail').click();
    flushSync();
    expect(state.items[0].kind).toBe('rail');
    // a double click on nothing asks nothing
    click(box, 100, 100);
    box.dispatchEvent(new MouseEvent('dblclick', { bubbles: true, clientX: 100, clientY: 100 }));
    flushSync();
    expect(root.querySelector('.lm-picker')).toBeNull();
  });

  it('shows every corner of a long trace picked, small when crowded, with ghosts to add one and a double click to take one away', () => {
    const state = withPhoto();
    state.setMode('above');
    // a zigzag track, drawn by hand: thirty corners about ten pixels apart
    const track = Array.from({ length: 30 }, (_, i) => [0.1 + i * 0.012, 0.5 + (i % 2) * 0.01]);
    state.addDrawn({ how: 'frame', form: 'line', stroke: track, tidy: false });
    const { root, box } = pane(state);
    const corners = () => [...root.querySelectorAll('[data-handle="corner"]')];
    const count = state.items[0].trace.photo.length;
    expect(count).toBeGreaterThan(16);
    expect(corners()).toHaveLength(count);
    expect(corners()[0].classList.contains('small')).toBe(true);
    // a corner taken away by a double click, one edit
    const third = root.querySelector('[data-handle="corner"][data-index="2"]');
    press(third, 'pointerdown', Number(third.getAttribute('cx')), Number(third.getAttribute('cy')));
    press(box, 'pointerup', Number(third.getAttribute('cx')), Number(third.getAttribute('cy')));
    third.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.items[0].trace.photo).toHaveLength(count - 1);
    expect(root.querySelector('.lm-picker')).toBeNull();
    state.undo();
    expect(state.items[0].trace.photo).toHaveLength(count);
  });

  it('dots where traced roads meet, a press saying they only pass, and joins an end let go near a road', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.5, 0.1], [0.5, 0.9]], tidy: false });
    state.setFocus(null);
    const { root, box } = pane(state);
    const dot = () => root.querySelector('.lm-junction');
    expect(dot().getAttribute('data-junction')).toBe('e1+e2');
    expect(dot().getAttribute('transform')).toBe('translate(400.0 300.0)');
    expect(dot().textContent).toContain('+');
    expect(dot().querySelector('title').textContent).toBe('A crossroads: the map must have one here · press if they only pass');
    press(dot(), 'pointerdown', 400, 300);
    press(box, 'pointerup', 400, 300);
    expect(dot().classList.contains('pass')).toBe(true);
    expect(dot().textContent).toContain('×');
    // a third road drawn to stop just short of the first: its end is laid on it, a T
    drag(box, [
      [160, 120],
      [160, 200],
      [160, 290],
    ]);
    expect(state.items[2].trace.photo.at(-1)[1]).toBeCloseTo(0.5, 3);
    expect(state.junctions.map((one) => [one.id, one.kind])).toEqual([
      ['e1+e2', 'cross'],
      ['e1+e3', 'T'],
    ]);
  });

  it('joins a line’s end to another only after a drag, never on a plain click', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    const side = state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.4, 0.1], [0.4, 0.3]], tidy: false });
    // its end set 10 px short of the road, as a trace kept from before
    state.retrace(side.id, [[0.4, 0.1], [0.4, 0.5 - 10 / 600]]);
    const { root, box } = pane(state);
    const before = state.items[1].trace.photo.map((p) => [...p]);
    const hit = [...root.querySelectorAll('.lm-drawn-hit')].find((one) => one.getAttribute('data-clue') === side.id);
    press(hit, 'pointerdown', 320, 100);
    press(box, 'pointerup', 320, 100);
    expect(state.items[1].trace.photo).toEqual(before);
    // dragged a little and let go: its end is laid on the road
    press(hit, 'pointerdown', 320, 100);
    press(box, 'pointermove', 322, 106);
    press(box, 'pointerup', 322, 106);
    expect(state.items[1].trace.photo.at(-1)[1]).toBeCloseTo(0.5, 3);
  });

  it('dots both crossings of a road crossed twice by a winding one', () => {
    const state = withPhoto();
    state.setMode('above');
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.2, 0.2], [0.3, 0.8], [0.5, 0.2]], tidy: false });
    const { root } = pane(state);
    expect([...root.querySelectorAll('.lm-junction')].map((dot) => dot.getAttribute('data-junction'))).toEqual(['e1+e2', 'e1+e2#2']);
  });

  it('keeps the picked line’s tag off its first corners: the other way when there is room, else off the line', () => {
    const state = withPhoto();
    state.setMode('above');
    // a level road from the left edge: no room left of its start, so the tag moves above the line
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.5], [0.9, 0.5]], tidy: false });
    const { root } = pane(state);
    const tag = () => root.querySelector('.lm-tag');
    expect(tag().classList.contains('flip')).toBe(false);
    expect(tag().style.top).toBe('274px');
    // one starting mid-frame and running right: its tag stands left of the start, on the line's level
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.5, 0.3], [0.95, 0.3]], tidy: false });
    flushSync();
    expect(tag().classList.contains('flip')).toBe(true);
    expect(tag().style.top).toBe('180px');
    // one along the top, under the tool's pill: the tag goes under the line instead
    state.addDrawn({ how: 'frame', form: 'line', stroke: [[0.1, 0.06], [0.9, 0.07]], tidy: false });
    flushSync();
    expect(tag().classList.contains('flip')).toBe(false);
    expect(tag().style.top).toBe('62px');
  });

  it('adds a corner by dragging the ghost between two, one edit, on a ground clue as from above', () => {
    const state = withPhoto();
    state.addDrawn({ how: 'photo', form: 'line', stroke: [[0.2, 0.9], [0.8, 0.9]], tidy: false });
    const { root, box } = pane(state);
    const ghost = root.querySelector('[data-handle="ghost"]');
    expect(ghost.getAttribute('data-index')).toBe('0');
    expect(ghost.querySelector('title').textContent).toBe('Drag to add a corner here');
    const [x, y] = [Number(ghost.getAttribute('cx')), Number(ghost.getAttribute('cy'))];
    press(ghost, 'pointerdown', x, y);
    press(box, 'pointermove', x, y - 60);
    press(box, 'pointerup', x, y - 60);
    expect(state.clues[0].trace.photo).toEqual([
      [0.2, 0.9],
      [0.5, 0.8],
      [0.8, 0.9],
    ]);
    state.undo();
    expect(state.clues[0].trace.photo).toHaveLength(2);
    // a line keeps two corners: a double click on one of them takes nothing away
    const first = root.querySelector('[data-handle="corner"][data-index="0"]');
    first.dispatchEvent(new MouseEvent('dblclick', { bubbles: true }));
    flushSync();
    expect(state.clues[0].trace.photo).toHaveLength(2);
  });
});
