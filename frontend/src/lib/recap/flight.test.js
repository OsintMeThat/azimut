import { describe, expect, it, vi } from 'vitest';
import world from '../plate/world.json';
import { approach, drawFlight, fills, loadFlight, nameCorner, pageAt } from './flight.js';
import { PAGE, overlaps } from './page.js';
import { FURNITURE, place, recorder } from './plan.fixture.js';
import { recapTimeline, stageAt } from './timeline.js';

/** The way down of the animated recap map: real ground from its first frames to its last, never a hole in it. */

const view = (lat, lon, zoom) => ({ lat, lon, zoom, bearing: 0 });
const way = (lat, lon, zoom, country = '') => approach(world, [place(1, lat, lon, '', { country })], view(lat, lon, zoom));
const YEMEN = [15.9, 45.17, 12.4];
/** A country of each kind: wide, tiny, over the 180th meridian, islands, far north. */
const SOMEWHERE = [YEMEN, [48.5, 37.8, 11], [49.8, 6.1, 13], [31.4, 34.35, 10.7], [-16.8, 179.9, 10, 'Fiji'], [36.4, 25.4, 12, 'Greece'],
  [-41.3, 174.8, 13, 'New Zealand'], [70.2, 68.2, 9, 'Russia'], [39, -98, 14], [-33.5, -70.6, 12]];
const FLIGHT = Array.from({ length: 61 }, (_, i) => i / 60);

describe('the way', () => {
  it('starts on the country whole and ends on the map\'s own view, never climbing', () => {
    for (const [lat, lon, zoom, country] of SOMEWHERE) {
      const { from, to, at } = way(lat, lon, zoom, country);
      expect(at(0).zoom).toBeCloseTo(from.zoom, 6);
      expect([at(1).lat, at(1).lon, at(1).zoom].map((one) => one.toFixed(6))).toEqual([to.lat, to.lon, to.zoom].map((one) => one.toFixed(6)));
      const zooms = FLIGHT.map((fly) => at(fly).zoom);
      zooms.forEach((one, i) => { if (i) expect(one, `${lat}, ${lon} at ${i}`).toBeGreaterThanOrEqual(zooms[i - 1] - 1e-6); });
    }
  });

  it('starts on the name and the dot of a country the outlines do not have, no other lit for it', () => {
    for (const [country, lat, lon] of [['Singapore', 1.3, 103.82], ['Comoros', -11.6, 43.3], ['Monaco', 43.735, 7.42]]) {
      const down = way(lat, lon, 13, country);
      expect([down.region.homes, down.region.names], country).toEqual([[], [country]]);
      expect(down.views.length).toBeLessThanOrEqual(7);
      // the ground of its neighbours, not the spot alone
      expect(down.from.zoom).toBeLessThan(8);
    }
  });

  it('is none at sea, or for a map about as wide as its country', () => {
    expect(way(0, -30, 10)).toBeNull();
    expect(approach(null, [place(1, 15.9, 45.17)], view(...YEMEN))).toBeNull();
    expect(way(15.9, 45.17, 5)).toBeNull();
  });
});

describe('its tiles', () => {
  it('fill the picture at every moment, in a few pages', () => {
    for (const [lat, lon, zoom, country] of SOMEWHERE) {
      const { at, views, to } = way(lat, lon, zoom, country);
      expect(views.length).toBeLessThanOrEqual(7);
      const pages = [...views, to].map((one) => ({ view: one }));
      for (const fly of FLIGHT) expect(pages.some((page) => fills(pageAt(page, at(fly)))), `${lat}, ${lon} at ${fly}`).toBe(true);
    }
  });

  it('are the background\'s own, a bounded number, the map\'s ground the last page', async () => {
    const { makeCanvas } = recorder();
    const loadTile = vi.fn(async () => ({ close() {} }));
    const final = makeCanvas(PAGE.width, PAGE.height);
    const down = way(...YEMEN);
    const { pages, asked } = await loadFlight(down, 'satellite', { loadTile, final, makeCanvas });
    expect(pages).toHaveLength(down.views.length + 1);
    expect(pages.at(-1)).toEqual({ view: down.to, canvas: final });
    expect(asked).toBe(loadTile.mock.calls.length);
    expect(asked).toBeLessThanOrEqual(120);
    expect(new Set(loadTile.mock.calls.map(([provider]) => provider))).toEqual(new Set(['esri-world-imagery']));
    // none deeper than the map's own
    expect(Math.max(...loadTile.mock.calls.map(([, { z }]) => z))).toBeLessThanOrEqual(Math.round(down.to.zoom + 1));
  });

  it('leave the map\'s ground alone when one of them does not come, and ask for no more', async () => {
    const { makeCanvas } = recorder();
    const final = makeCanvas(PAGE.width, PAGE.height);
    let count = 0;
    const holed = await loadFlight(way(...YEMEN), 'satellite', { loadTile: async () => ((count += 1) === 3 ? null : { close() {} }), final, makeCanvas });
    expect(holed.pages.map((one) => one.canvas)).toEqual([final]);
    expect(holed.asked).toBeLessThan(40);
  });
});

describe('a moment of it', () => {
  const down = way(...YEMEN);
  const timeline = recapTimeline([1]);
  const draw = (pages, stage) => {
    const { makeCanvas } = recorder();
    const [canvas, soft] = [makeCanvas(PAGE.width, PAGE.height), makeCanvas(PAGE.width, PAGE.height)];
    drawFlight(canvas.getContext('2d'), down, stage, { world, pages, soft, taken: FURNITURE });
    const of = (op) => canvas.calls.filter((one) => one.op === op);
    return { canvas, pictures: of('drawImage'), words: of('fillText').map((one) => one.args[0]), outlines: of('lineTo').length };
  };
  const pagesOf = (views) => { const { makeCanvas } = recorder(); return views.map((one) => ({ view: one, canvas: makeCanvas(1200, 675) })); };
  const whole = pagesOf([...down.views, down.to]);

  it('is the country and its name before the way down', () => {
    const { pictures, words, outlines } = draw(whole, stageAt(timeline, 0));
    expect(pictures).toHaveLength(0);
    expect(words).toContain('Yemen');
    expect(outlines).toBeGreaterThan(100);
  });

  it('shows ground over the whole picture as soon as it starts, the country gone before the end', () => {
    const early = draw(whole, stageAt(timeline, 1, 0.2));
    const { args: [, x, y, w, h], alpha } = early.pictures[0];
    expect([x <= 0, y <= 0, x + w >= PAGE.width, y + h >= PAGE.height]).toEqual([true, true, true, true]);
    expect(alpha).toBeGreaterThan(0.1);
    expect(early.outlines).toBeGreaterThan(100);
    const late = draw(whole, stageAt(timeline, 1, 0.6));
    expect([late.pictures[0].alpha, late.outlines]).toEqual([1, 0]);
  });

  it('gives way to the map where it stands, with no page to fly over', () => {
    const alone = pagesOf([down.to]);
    for (const k of [0.3, 0.5, 0.9]) {
      const { pictures, outlines } = draw(alone, stageAt(timeline, 1, k));
      expect(pictures.map((one) => one.args.slice(1))).toEqual([[0, 0, PAGE.width, PAGE.height]]);
      expect(outlines).toBeGreaterThan(100);
    }
  });
});

it('names the country in a corner nothing signs or credits', () => {
  for (const taken of [FURNITURE, [{ x: 20, y: 748, w: 260, h: 112 }], [{ x: 20, y: 748, w: 260, h: 112 }, { x: 20, y: 20, w: 260, h: 34 }]]) {
    const box = nameCorner(400, taken);
    expect(taken.some((one) => overlaps(box, one))).toBe(false);
  }
});
