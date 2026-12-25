// @vitest-environment happy-dom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createCarry } from './carry.svelte.js';

let frames;
let camera;
let released;
let carry;
const pointer = (type, x, y, more = {}) => Object.assign(new Event(type), { button: 0, pointerType: 'mouse', clientX: x, clientY: y, ...more });
const move = (x, y) => window.dispatchEvent(pointer('pointermove', x, y));
const letGo = (x, y) => window.dispatchEvent(pointer('pointerup', x, y));
const BOX = { id: 'b1', x: 100, y: 100, w: 200, h: 60 };
const aim = vi.fn((x) => (x > 400 ? { kind: 'under', parent: 'b2' } : null));
const land = vi.fn();
const take = (event = pointer('pointerdown', 150, 120)) => carry.take(event, BOX, { what: 'unit', aim, land });

beforeEach(() => {
  frames = [];
  vi.stubGlobal('requestAnimationFrame', (run) => frames.push(run));
  vi.stubGlobal('cancelAnimationFrame', () => { frames = []; });
  let [x, y] = [0, 0];
  camera = {
    width: 1000, height: 600, panBy: vi.fn((dx, dy) => { x += dx; y += dy; }),
    toWorld: (at, down) => ({ x: at - x, y: down - y }), toScreen: (at, down) => ({ x: at + x, y: down + y }),
  };
  released = vi.fn();
  carry = createCarry({ camera: () => camera, hold: () => released });
  aim.mockClear();
  land.mockClear();
});
afterEach(() => vi.unstubAllGlobals());

describe('something of the wall in the hand', () => {
  it('stays a click until it moves', () => {
    take();
    move(151, 121);
    expect(carry.held).toBe(null);
    letGo(151, 121);
    expect([carry.slid, land.mock.calls.length]).toEqual([false, 0]);
  });

  it('follows the hand by where it was taken, and lands where it was aimed', () => {
    take();
    move(300, 200);
    expect(carry.held).toMatchObject({ what: 'unit', id: 'b1', dx: 50, dy: 20, x: 300, y: 200, drop: null });
    move(500, 200);
    expect(carry.held.drop).toEqual({ kind: 'under', parent: 'b2' });
    letGo(500, 200);
    expect(land).toHaveBeenCalledWith({ kind: 'under', parent: 'b2' }, { x: 500, y: 200 });
    expect([carry.held, carry.slid, released.mock.calls.length]).toEqual([null, true, 1]);
    // the hand is empty: nothing follows it any more
    move(600, 300);
    expect(carry.held).toBe(null);
  });

  it('goes back where it was when it is let go over nothing, or with Escape', () => {
    take();
    move(300, 200);
    letGo(300, 200);
    take();
    move(500, 200);
    window.dispatchEvent(Object.assign(new Event('keydown'), { key: 'Escape' }));
    expect(carry.held).toBe(null);
    letGo(500, 200);
    expect(land).not.toHaveBeenCalled();
    expect(released).toHaveBeenCalledTimes(2);
  });

  it('brings the wall along near an edge', () => {
    take();
    move(990, 300);
    frames.splice(0).forEach((run) => run(0));
    expect(camera.panBy).toHaveBeenCalled();
    expect(camera.panBy.mock.calls[0][0]).toBeLessThan(0);
    expect(carry.held.x).toBeGreaterThan(990);
    letGo(990, 300);
  });

  it('never brings the wall further than what is drawn, nor faster than it can be followed', () => {
    let whole = { x: 0, y: 0, w: 3000, h: 400 };
    carry = createCarry({ camera: () => camera, hold: () => released, whole: () => whole });
    take();
    move(4000, 300);
    frames.splice(0).forEach((run) => run(0));
    expect(camera.panBy.mock.calls).toEqual([[-16, 0]]);
    whole = { ...whole, w: 800 };
    frames.splice(0).forEach((run) => run(0));
    expect(camera.panBy).toHaveBeenCalledTimes(1);
    letGo(990, 300);
  });

  it('is left to a finger, which pans the wall', () => {
    take(pointer('pointerdown', 150, 120, { pointerType: 'touch' }));
    move(500, 200);
    expect(carry.held).toBe(null);
  });
});
