import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { besideTie, createPlaces } from './peoplePlaces.svelte.js';

let frames;
let now;
beforeEach(() => {
  frames = [];
  now = 0;
  vi.stubGlobal('requestAnimationFrame', (go) => frames.push(go));
  vi.stubGlobal('cancelAnimationFrame', () => (frames = []));
  vi.stubGlobal('performance', { now: () => now });
});
afterEach(() => vi.unstubAllGlobals());
/** Let a second go by, a frame at a time. */
function pass(ms = 1000) {
  for (let i = 0; i < ms / 16 && frames.length; i += 1) {
    now += 16;
    for (const go of frames.splice(0)) go(now);
  }
}
const at = (spots) => new Map(Object.entries(spots));

describe('where the cards are drawn', () => {
  it('puts the first ones there at once, and lets a moved one travel', () => {
    const places = createPlaces();
    places.settle(at({ a: { x: 0, y: 0 } }), { now: true });
    expect(places.of('a')).toEqual({ x: 0, y: 0 });
    places.settle(at({ a: { x: 100, y: 0 } }));
    pass(48);
    expect(places.of('a').x).toBeGreaterThan(5);
    expect(places.of('a').x).toBeLessThan(95);
    pass();
    expect(places.of('a')).toEqual({ x: 100, y: 0 });
    expect(frames).toEqual([]);
  });

  it('brings a new one out of the card that brought it', () => {
    const places = createPlaces();
    places.settle(at({ a: { x: 40, y: 40 } }), { now: true });
    places.settle(at({ a: { x: 40, y: 40 }, b: { x: 300, y: 0 } }), { from: (id) => (id === 'b' ? { x: 40, y: 40 } : null) });
    expect(places.of('b')).toEqual({ x: 40, y: 40 });
    pass();
    expect(places.of('b')).toEqual({ x: 300, y: 0 });
  });

  it('follows the hand, and forgets a card taken off', () => {
    const places = createPlaces();
    places.settle(at({ a: { x: 0, y: 0 }, b: { x: 9, y: 9 } }), { now: true });
    places.carry([['a', { x: 7, y: 3 }]]);
    expect(places.of('a')).toEqual({ x: 7, y: 3 });
    places.settle(at({ a: { x: 7, y: 3 } }));
    expect(places.of('b')).toBe(null);
    expect(frames).toEqual([]);
  });

  it('moves at once when the system asks for less motion', () => {
    vi.stubGlobal('matchMedia', () => ({ matches: true }));
    const places = createPlaces();
    places.settle(at({ a: { x: 0, y: 0 } }), { now: true });
    places.settle(at({ a: { x: 500, y: 0 } }));
    expect(places.of('a')).toEqual({ x: 500, y: 0 });
  });
});

describe('where a tie is worded', () => {
  const card = (x, y = 300) => ({ x, y, w: 130, h: 160 });
  it('beside the card the line came to, away from the other, and inside the window', () => {
    const view = { w: 1366, h: 768 };
    expect(besideTie(card(200), card(500), view)).toEqual({ x: 644, y: 300 });
    expect(besideTie(card(900), card(500), view)).toEqual({ x: 194, y: 300 });
    // low on the screen it slides up beside the card
    expect(besideTie(card(200), card(500, 560), view)).toEqual({ x: 644, y: 350 });
    // no room beyond it: on its other side, else under the two
    expect(besideTie(card(700), card(1200), view)).toEqual({ x: 894, y: 300 });
    expect(besideTie(card(20), card(220, 340), { w: 500, h: 768 }).y).toBe(514);
  });
});
