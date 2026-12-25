// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { around, createCamera, touch } from './camera.svelte.js';

let room;
let host;
let frames;
let reduced;

const boxed = (el, box) => {
  el.getBoundingClientRect = () => ({ ...box, right: box.left + box.width, bottom: box.top + box.height });
  for (const [key, value] of [['clientWidth', box.width], ['clientHeight', box.height]]) Object.defineProperty(el, key, { value, configurable: true });
};
const wheelAt = (init) => {
  const event = new Event('wheel', { cancelable: true });
  return Object.assign(event, { deltaMode: 0, deltaX: 0, deltaY: 0, clientX: 0, clientY: 0, ...init });
};
const pointer = (type, id, x, y) => Object.assign(new Event(type), { pointerId: id, clientX: x, clientY: y });
/** Play every frame asked for, one 16 ms step at a time. */
const play = () => {
  let now = performance.now();
  for (let turn = 0; frames.length && turn < 400; turn += 1) {
    now += 16;
    frames.splice(0).forEach((run) => run(now));
  }
};

beforeEach(() => {
  frames = [];
  reduced = false;
  vi.stubGlobal('requestAnimationFrame', (run) => frames.push(run));
  vi.stubGlobal('cancelAnimationFrame', () => {});
  vi.stubGlobal('matchMedia', () => ({ matches: reduced }));
  room = document.createElement('div');
  room.setAttribute('data-wall-room', '');
  host = document.createElement('div');
  room.append(host);
  document.body.append(room);
  boxed(host, { left: 100, top: 50, width: 1000, height: 600 });
});
afterEach(() => {
  room.remove();
  vi.unstubAllGlobals();
});

function camera(options) {
  const made = createCamera(() => host, options);
  made.watch(host);
  return made;
}

describe('the wall camera', () => {
  it('zooms at the pointer: the point under it stays there', () => {
    const at = camera();
    const before = at.toWorld(400, 300);
    host.dispatchEvent(wheelAt({ deltaY: -120, wheelDeltaY: 120, clientX: 400, clientY: 300 }));
    play();
    expect(at.k).toBeGreaterThan(1);
    expect(at.toWorld(400, 300).x).toBeCloseTo(before.x, 5);
    expect(at.toWorld(400, 300).y).toBeCloseTo(before.y, 5);
  });

  it('pans with two fingers and zooms with a pinch on a touchpad', () => {
    const at = camera();
    host.dispatchEvent(wheelAt({ deltaX: 30, deltaY: 12 }));
    expect([at.x, at.y, at.k]).toEqual([-30, -12, 1]);
    host.dispatchEvent(wheelAt({ deltaY: -4, ctrlKey: true, clientX: 600, clientY: 350 }));
    expect(at.k).toBeGreaterThan(1);
  });

  it('fits a box in the part no panel covers, and never closer than reads well', () => {
    const at = camera();
    const panel = document.createElement('aside');
    panel.dataset.over = 'right';
    boxed(panel, { left: 800, top: 50, width: 300, height: 600 });
    room.append(panel);
    at.fit({ x: 0, y: 0, w: 1400, h: 200 }, null, { now: true });
    const left = at.toScreen(0, 0).x;
    const right = at.toScreen(1400, 0).x;
    expect(left).toBeCloseTo(24, 5);
    expect(right).toBeCloseTo(676, 5);
    at.fit({ x: 0, y: 0, w: 50, h: 50 }, null, { now: true });
    expect(at.k).toBeLessThan(1.2);
  });

  it('reads a box too tall for the screen from its top', () => {
    const at = camera();
    at.fit({ x: 0, y: 0, w: 400, h: 9000 }, {l: 0, t: 0, r: 0, b: 0}, { now: true, least: 0.6 });
    expect(at.k).toBe(0.6);
    expect(at.toScreen(0, 0).y).toBe(24);
  });

  it('reveals with the least move, and not at all what is already clear', () => {
    const at = camera();
    at.reveal({ x: 100, y: 100, w: 50, h: 50 }, null, { now: true });
    expect([at.x, at.y]).toEqual([0, 0]);
    at.reveal({ x: 1100, y: 100, w: 100, h: 50 }, null, { now: true });
    expect([at.x, at.y]).toEqual([-224, 0]);
  });

  it('pans from a press, clicks when it never moved, and pinches with a second finger', () => {
    const at = camera();
    const onclick = vi.fn();
    at.drag(pointer('pointerdown', 1, 300, 300), { onclick });
    window.dispatchEvent(pointer('pointerup', 1, 301, 300));
    expect(onclick).toHaveBeenCalledTimes(1);
    at.drag(pointer('pointerdown', 1, 300, 300), { onclick });
    window.dispatchEvent(pointer('pointermove', 1, 340, 320));
    expect([at.x, at.y]).toEqual([40, 20]);
    at.drag(pointer('pointerdown', 2, 440, 320));
    window.dispatchEvent(pointer('pointermove', 2, 540, 320));
    expect(at.k).toBeCloseTo(2, 5);
    window.dispatchEvent(pointer('pointerup', 2, 540, 320));
    window.dispatchEvent(pointer('pointerup', 1, 340, 320));
    expect(onclick).toHaveBeenCalledTimes(1);
  });

  it('says the zoom a box is whole at, clear of a panel over the wall', () => {
    const at = camera();
    const box = { x: 0, y: 0, w: 2000, h: 300 };
    const free = at.zoomFor(box);
    expect(free).toBeCloseTo((1000 - 48) / 2000, 1);
    const panel = document.createElement('div');
    panel.setAttribute('data-over', 'left');
    boxed(panel, { left: 100, top: 50, width: 340, height: 600 });
    room.append(panel);
    expect(at.zoomFor(box)).toBeLessThan(free - 0.1);
  });

  it('lands at once when the system asks for reduced motion', () => {
    reduced = true;
    const at = camera();
    at.zoomBy(1.2);
    expect(at.k).toBeCloseTo(1.2, 5);
    expect(frames).toHaveLength(0);
  });

  it('keeps where it looked whatever the size of the window', () => {
    const at = camera();
    at.panBy(-300, -120);
    const place = at.place();
    boxed(host, { left: 0, top: 0, width: 1400, height: 900 });
    const again = camera();
    expect(again.restore(place)).toBe(true);
    expect(again.toWorld(700, 450)).toEqual({ x: 800, y: 420 });
    expect(again.restore({})).toBe(false);
  });

  it('says whether a box is wholly in sight, clear of the panels', () => {
    const at = camera();
    const seen = at.visible(0);
    expect(at.sees({ x: seen.x + 200, y: seen.y + 200, w: 60, h: 60 })).toBe(true);
    expect(at.sees({ x: seen.x + seen.w - 20, y: seen.y + 200, w: 60, h: 60 })).toBe(false);
    expect(at.sees(null)).toBe(false);
  });
});

describe('boxes', () => {
  it('are gathered and compared', () => {
    expect(around([{ x: 0, y: 0, w: 10, h: 10 }, { x: 30, y: -5, w: 10, h: 10 }], 5)).toEqual({ x: -5, y: -10, w: 50, h: 25 });
    expect(around([])).toBe(null);
    expect(touch({ x: 0, y: 0, w: 10, h: 10 }, { x: 15, y: 0, w: 5, h: 5 })).toBe(false);
    expect(touch({ x: 0, y: 0, w: 10, h: 10 }, { x: 15, y: 0, w: 5, h: 5 }, 6)).toBe(true);
  });
});
