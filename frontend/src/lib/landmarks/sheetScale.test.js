import { describe, expect, it } from 'vitest';
import { fromOffset, metresText, numberAt, placeText, SQUARE_PX, sheetLines, sheetStep, toOffset } from './sheetScale.js';

describe('the sheet’s squares', () => {
  it('lay every metre at one scale, ahead up the screen, read back the same', () => {
    expect(toOffset([10, 1000], 2)).toEqual({ x: 20, y: -2000 });
    expect(fromOffset({ x: 30, y: -40 }, 2)).toEqual([15, 20]);
    expect(fromOffset(toOffset([0, 0], 2), 2)).toEqual([0, 0]);
  });

  it('span a round number of metres, wide enough to see at any scale', () => {
    expect([0.02, 0.1, 0.5, 1, 3, 20].map(sheetStep)).toEqual([2000, 500, 100, 50, 10, 2]);
    for (let scale = 0.01; scale < 50; scale *= 1.3) {
      const step = sheetStep(scale);
      expect(step * scale).toBeGreaterThanOrEqual(SQUARE_PX * (1 - 1e-9));
      // never far coarser than asked: the next one down would be too tight
      expect(step * scale).toBeLessThanOrEqual(SQUARE_PX * 2.5 * (1 + 1e-9));
    }
  });

  it('are counted from the camera, every fifth line strong', () => {
    const { x, y } = sheetLines({ step: 10, scale: 3, eye: { x: 60, y: 200 }, width: 240, height: 230 });
    expect(x.map((line) => [line.metres, line.at])).toEqual([[-20, 0], [-10, 30], [0, 60], [10, 90], [20, 120], [30, 150], [40, 180], [50, 210], [60, 240]]);
    expect(x.filter((line) => line.strong).map((line) => line.metres)).toEqual([0, 50]);
    // ahead is up the screen, behind below the camera
    expect(y[0]).toEqual({ metres: -10, at: 230, strong: false });
    expect(y.at(-1)).toEqual({ metres: 60, at: 20, strong: false });
  });
});

describe('a line’s number', () => {
  it('stands a third of the way along it, clear of its ends and its middle', () => {
    expect(numberAt([[0, 0], [0, 90]])).toEqual([0, 30]);
    expect(numberAt([[0, 0], [0, 10], [0, 10], [80, 10]])).toEqual([20, 10]);
    expect(numberAt([[5, 5], [5, 5]])).toEqual([5, 5]);
  });
});

describe('a distance on the sheet', () => {
  it('is labelled round, in the analyst’s units', () => {
    expect([5, 50, 1000, 1500].map((metres) => metresText(metres))).toEqual(['5 m', '50 m', '1 km', '1.5 km']);
    expect(metresText(100, 'imperial')).toBe('328 ft');
  });

  it('says where a thing drawn stands: roughly how far, which way, behind, or under you', () => {
    expect(placeText([[0, 40]])).toBe('≈ 40 m, ahead');
    expect(placeText([[40, 40]])).toMatch(/^≈ .*, 45° right$/);
    expect(placeText([[0, -100]])).toMatch(/, behind$/);
    expect(placeText([[0, 0]])).toBe('under you');
    // a straight road has no corner near the camera: the line itself passes there
    expect(placeText([[1, -30], [2, 90]])).toBe('passes under you');
    expect(placeText([[12, -30], [12, 90]])).toBe('≈ 30 m, 22° right');
    expect(placeText([])).toBe('');
  });
});
