import { describe, expect, it } from 'vitest';
import { openingOf, READ } from './opening.js';

const size = { width: 1366, height: 700 };
/** What the canvas shows from there, in the wall's own units. */
const seen = ({ x, y, k }) => ({ l: x - size.width / 2 / k, t: y - size.height / 2 / k, r: x + size.width / 2 / k, b: y + size.height / 2 / k });

describe('where a tree is first looked at', () => {
  it('shows it whole when its names can be read so', () => {
    const at = openingOf({ whole: { x: 0, y: 0, w: 1200, h: 500 }, size });
    expect(at.k).toBeGreaterThan(1);
    expect([at.x, at.y]).toEqual([600, expect.closeTo(250, 5)]);
    // three cards do not fill a screen
    expect(openingOf({ whole: { x: 0, y: 0, w: 200, h: 100 }, size }).k).toBe(1.12);
  });

  it('is never smaller than reading asks, and starts on the first force', () => {
    const whole = { x: 0, y: 0, w: 6000, h: 2400 };
    const at = openingOf({ whole, on: { x: 0, y: 0, w: 2600, h: 2400 }, size });
    expect(at.k).toBe(READ);
    expect(13.5 * at.k).toBeGreaterThan(11);
    // its corner is in sight, a little air about it and no more
    expect(seen(at).l).toBeCloseTo(-24 / READ, 5);
    expect(seen(at).t).toBeCloseTo(-24 / READ, 5);
  });

  it('centres somebody in a tree too wide, and leaves no empty side', () => {
    const whole = { x: -2000, y: 0, w: 4000, h: 1400 };
    const middle = openingOf({ whole, on: { x: 300, y: 500, w: 100, h: 100 }, size });
    expect(middle.x).toBeCloseTo(350, 5);
    const last = openingOf({ whole, on: { x: 1900, y: 1300, w: 100, h: 100 }, size });
    expect(seen(last).r).toBeCloseTo(2000 + 24 / READ, 5);
    expect(seen(last).b).toBeCloseTo(1400 + 24 / READ, 5);
  });

  it('reads at another size where names are drawn larger', () => {
    const whole = { x: 0, y: 0, w: 6000, h: 2400 };
    expect(openingOf({ whole, size, least: 0.71 }).k).toBe(0.71);
    expect(openingOf({ whole: { x: 0, y: 0, w: 1700, h: 500 }, size, least: 0.71 }).k).toBeCloseTo((1366 - 48) / 1700, 5);
  });

  it('keeps clear of the panels over it', () => {
    const whole = { x: 0, y: 0, w: 6000, h: 2400 };
    const at = openingOf({ whole, on: { x: 0, y: 0, w: 2600, h: 2400 }, size, covered: { l: 0, t: 60, r: 0, b: 80 } });
    expect(seen(at).t).toBeCloseTo(-84 / READ, 5);
  });
});
