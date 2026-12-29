import { describe, expect, it, vi } from 'vitest';
import world from '../plate/world.json';
import { between, countryOf, drawLocatorGround, locate, locatorRegion } from './locator.js';

/** Where in the world a recap map is, from the bundled outlines alone. */

const RAD = Math.PI / 180;
const half = (region) => Math.asin(region.half) / RAD;
const region = (lat, lon, country = '') => locatorRegion(world, [{ lat, lon, country }]);

describe('the country', () => {
  it('is the one the case says, else the one the point falls in', () => {
    expect(countryOf(world, { lon: 45.2, lat: 15.9 }).name).toBe('Yemen');
    expect(countryOf(world, { lon: 45.2, lat: 15.9 }, 'Saudi Arabia').name).toBe('Saudi Arabia');
    // the case's name for a country, not the outline's
    expect(countryOf(world, { lon: 23.6, lat: -2.9 }).name).toBe('DR Congo');
    expect(countryOf(world, { lon: -98, lat: 39 }, 'United States').area.n).toBe('United States of America');
  });

  it('is not said for a disputed area nor at sea', () => {
    const disputed = countryOf(world, { lon: 74.8, lat: 34.08 }); // Srinagar
    expect(disputed.area).toBeTruthy();
    expect(disputed.name).toBeNull();
    expect(countryOf(world, { lon: -30, lat: 0 })).toEqual({ name: null, area: null });
  });
});

describe('the view', () => {
  it('takes Ukraine whole, Crimea and the Donbas in its colour', () => {
    for (const [lat, lon] of [[44.95, 34.1], [44.6, 33.53], [48, 37.8], [48.57, 39.31], [50.45, 30.52]]) {
      const ukraine = region(lat, lon);
      expect(ukraine.names).toEqual(['Ukraine']);
      expect(ukraine.homes.map((home) => home.n)).toEqual(['Ukraine']);
      // its south coast stands inside, wherever the spot is
      const [, y] = locate(ukraine, { x: 0, y: 0, w: 236, h: 188 }, [34.0, 44.4]);
      expect(y).toBeLessThan(188);
    }
  });

  it('frames the country whole, its spot inside', () => {
    const yemen = region(15.9, 45.17);
    expect(yemen.names).toEqual(['Yemen']);
    const box = { x: 100, y: 50, w: 236, h: 188 };
    for (const corner of [[42.6, 16.4], [52.2, 15.6], [43.4, 12.6], [52, 19]]) {
      const [x, y] = locate(yemen, box, corner);
      expect([x > 100, x < 336, y > 50, y < 238], String(corner)).toEqual([true, true, true, true]);
    }
    expect(half(yemen)).toBeLessThan(8);
  });

  it('leaves out a country\'s far islands and keeps a small one readable', () => {
    // France from Paris: Europe, not Guiana
    expect(half(region(48.85, 2.35))).toBeLessThan(12);
    expect(half(region(49.8, 6.1))).toBeCloseTo(3.5, 5);
    // the largest is held to what an inset can show
    expect(half(region(61, 90))).toBeLessThanOrEqual(40.001);
  });

  it('widens round islands until some land a reader knows stands inside', () => {
    const seen = (one, [lon, lat]) => {
      const [x, y] = locate(one, { x: 0, y: 0, w: 236, h: 188 }, [lon, lat]);
      return x > 0 && x < 236 && y > 0 && y < 188;
    };
    expect(seen(region(-11.6, 43.3, 'Comoros'), [40, -13])).toBe(true); // Mozambique
    expect(seen(region(19.7, -155.5, 'United States'), [-120, 38])).toBe(true); // California
    expect(seen(region(-16.8, 179.9, 'Fiji'), [146, -20])).toBe(true); // Queensland
  });

  it('says what it frames, a country\'s far islands apart', () => {
    const { outline } = region(48.85, 2.35);
    expect(outline[0]).toEqual([2.35, 48.85]);
    expect(Math.min(...outline.map(([lon]) => lon))).toBeGreaterThan(-10);
    expect(outline.length).toBeGreaterThan(50);
  });

  it('is drawn on its globe, or where it is told the ground lands', () => {
    const drawn = (more) => {
      const at = [];
      const ctx = new Proxy({}, { get: (target, key) => target[key] ?? ((...args) => { if (key === 'moveTo' || key === 'lineTo') at.push(args); }), set: (target, key, value) => { target[key] = value; return true; } });
      const box = { x: 0, y: 0, w: 236, h: 188 };
      drawLocatorGround(ctx, box, { world, region: region(15.9, 45.17), colours: { sea: '#000', land: '#111', home: '#fff', border: '#222' }, ...more });
      return at;
    };
    const place = vi.fn((lon, lat, last) => [lon, lat, !last || last[2]]);
    const flat = drawn({ place });
    expect(flat).toHaveLength(drawn().length);
    expect(flat.slice(0, 3)).toEqual(place.mock.calls.slice(0, 3).map(([lon, lat]) => [lon, lat]));
    // each point knows where the one before it landed, the first of a ring none
    expect([place.mock.calls[0][2], place.mock.calls[1][2]]).toEqual([null, [flat[0][0], flat[0][1], true]]);
  });

  it('names both countries of a map over a border', () => {
    const both = locatorRegion(world, [{ lat: 31.8, lon: 35.9 }, { lat: 33.5, lon: 36.3 }]);
    expect(both.names).toEqual(['Jordan', 'Syria']);
  });
});

it('finds the middle of places on either side of the 180th meridian', () => {
  const [lon, lat] = between([[179, 0], [-179, 0]]);
  expect(Math.abs(lon)).toBeCloseTo(180, 6);
  expect(lat).toBeCloseTo(0, 6);
});
