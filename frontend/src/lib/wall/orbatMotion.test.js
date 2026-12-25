import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { createMotion } from './orbatMotion.js';

let frames;
let els;
let paths;
let motion;
const element = () => ({ style: {}, setAttribute(name, value) { this[name] = value; } });
const run = (time) => frames.splice(0).forEach((frame) => frame(time));
const boxes = (b) => [{ id: 'a', x: 0, y: 0 }, { id: 'b', ...b }];
const line = (points) => [{ id: 'b', from: 'a', to: 'b', points }];

beforeEach(() => {
  frames = [];
  vi.stubGlobal('requestAnimationFrame', (frame) => frames.push(frame));
  vi.stubGlobal('cancelAnimationFrame', () => { frames = []; });
  vi.stubGlobal('matchMedia', () => ({ matches: false }));
  els = { a: element(), b: element() };
  paths = { b: [element(), element()] };
  motion = createMotion({ card: (id) => els[id], lines: (id) => paths[id], lasts: 100 });
  motion.to(boxes({ x: 100, y: 0 }), line([[0, 10], [100, 10]]));
});
afterEach(() => vi.unstubAllGlobals());

describe('what moved travels', () => {
  it('starts from where it was and lands where it is, its line with it', () => {
    motion.to(boxes({ x: 200, y: 50 }), line([[0, 10], [200, 60]]));
    expect(els.b.style.transform).toBe('translate(100px, 0px)');
    expect(els.a.style.transform).toBeUndefined();
    run(0);
    run(50);
    expect(motion.at('b').x).toBeGreaterThan(100);
    expect(motion.at('b').x).toBeLessThan(200);
    expect(motion.way('b')[1][0]).toBeCloseTo(motion.at('b').x);
    run(100);
    expect(els.b.style.transform).toBe('translate(200px, 50px)');
    expect(paths.b[1].d).toBe('M0 10L200 60');
    expect(motion.moving).toBe(false);
  });

  it('turns on its way when the day moves on, from where it had got to', () => {
    motion.to(boxes({ x: 200, y: 0 }), []);
    run(0);
    run(50);
    const { x } = motion.at('b');
    motion.to(boxes({ x: 100, y: 0 }), []);
    expect(motion.at('b').x).toBe(x);
    run(0);
    run(100);
    expect(motion.at('b').x).toBe(100);
  });

  it('leaves out a line that takes another shape until the card has landed', () => {
    motion.to(boxes({ x: 200, y: 0 }), line([[0, 10], [50, 10], [200, 10]]));
    run(0);
    expect(paths.b[0].style.opacity).toBe('0');
    run(100);
    expect(paths.b[0].style.opacity).toBe('');
    expect(paths.b[0].d).toBe('M0 10L42 10Q50 10 58 10L200 10');
  });

  it('keeps it out when the same drawing is asked for again on the way', () => {
    const bent = line([[0, 10], [50, 10], [200, 10]]);
    motion.to(boxes({ x: 200, y: 0 }), bent);
    run(0);
    run(50);
    motion.to(boxes({ x: 200, y: 0 }), bent);
    expect(motion.at('b').x).toBeLessThan(200);
    expect(paths.b[0].style.opacity).toBe('0');
    run(0);
    run(100);
    expect([motion.at('b').x, paths.b[0].style.opacity]).toEqual([200, '']);
  });

  it('puts a line in place at once when neither end moved', () => {
    motion.to(boxes({ x: 100, y: 0 }), line([[0, 20], [100, 20]]));
    expect(paths.b[0].d).toBe('M0 20L100 20');
    expect(motion.moving).toBe(false);
  });

  it('puts everything in place at once when asked, and under reduced motion', () => {
    motion.to(boxes({ x: 200, y: 0 }), [], { now: true });
    expect([motion.at('b').x, motion.moving]).toEqual([200, false]);
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    motion.to(boxes({ x: 300, y: 0 }), []);
    expect([motion.at('b').x, motion.moving]).toEqual([300, false]);
  });
});
