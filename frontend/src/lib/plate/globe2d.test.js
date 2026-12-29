import { describe, expect, it } from 'vitest';
import { areaAt, orthographic, ringsOf } from './globe2d.js';
import world from './world.json';

describe('the globe a locator is drawn as', () => {
  it('stands the map\'s middle in its own middle, the far side on the rim', () => {
    const project = orthographic(48, 31);
    const [x, y, seen] = project(31, 48);
    expect(Math.abs(x) + Math.abs(y)).toBeLessThan(1e-9);
    expect(seen).toBe(true);
    const far = project(-149, -48);
    expect(far[2]).toBe(false);
    expect(Math.hypot(far[0], far[1])).toBeCloseTo(1, 6);
    // north is up
    expect(project(31, 60)[1]).toBeLessThan(0);
  });

  it('knows the country a point stands in from Natural Earth\'s, and none at sea', () => {
    expect(world.source).toMatch(/Natural Earth/);
    expect(areaAt(world, 30.52, 50.45)?.n).toBe('Ukraine');
    expect(areaAt(world, 2.35, 48.85)?.n).toBe('France');
    expect(areaAt(world, 37.6, 55.75)?.n).toBe('Russia');
    expect(areaAt(world, -30, 30)).toBe(null);
    expect(areaAt(null, 0, 0)).toBe(null);
  });

  it('picks out an area whose status is open itself, never the country holding it', () => {
    // Srinagar, Gilgit and Aksai Chin, Laayoune, the Golan, Abyei, Iturup
    for (const [lon, lat] of [[74.8, 34.08], [74.3, 35.9], [79.4, 35.1], [-13.2, 27.15], [35.75, 33.0], [28.43, 9.6], [147.35, 44.8]]) {
      const area = areaAt(world, lon, lat);
      expect(world.disputed, `${lon}, ${lat}`).toContain(area);
      expect(area.n).toBeUndefined();
    }
  });
});

describe('the borders the United Nations recognises', () => {
  const PLACES = [
    ['Ukraine', 34.10, 44.95, 'Simferopol'], ['Ukraine', 33.53, 44.60, 'Sevastopol'],
    ['Ukraine', 34.17, 44.50, 'Yalta'], ['Ukraine', 36.40, 45.35, 'Kerch'],
    ['Ukraine', 37.80, 48.00, 'Donetsk'], ['Ukraine', 39.31, 48.57, 'Luhansk'],
    ['Ukraine', 37.55, 47.10, 'Mariupol'], ['Ukraine', 35.37, 46.85, 'Melitopol'],
    ['Georgia', 41.02, 43.00, 'Sukhumi'], ['Georgia', 43.97, 42.23, 'Tskhinvali'],
    ['Moldova', 29.60, 46.84, 'Tiraspol'], ['Cyprus', 33.32, 35.33, 'Kyrenia'],
    ['Cyprus', 33.90, 35.15, 'Famagusta'], ['Somalia', 44.06, 9.56, 'Hargeisa'],
    ['Azerbaijan', 46.75, 39.82, 'Stepanakert'],
  ];

  it.each(PLACES)('puts in %s what another holds or runs: %f, %f, %s', (country, lon, lat) => {
    const area = areaAt(world, lon, lat);
    expect(world.countries).toContain(area);
    expect(area.n).toBe(country);
  });

  it('draws no line across Ukraine: one outline, and nobody else\'s inside it', () => {
    const ukraine = world.countries.find((country) => country.n === 'Ukraine');
    expect(ukraine.r).toHaveLength(1);
    const own = ringsOf(ukraine, world.scale)[0];
    const border = new Set(own.map(String));
    const within = ([x, y]) => own.reduce((hit, [xi, yi], index) => {
      const [xj, yj] = own.at(index - 1);
      return (yi > y) !== (yj > y) && x < ((xj - xi) * (y - yi)) / (yj - yi) + xi ? !hit : hit;
    }, false);
    for (const area of [...world.countries, ...world.disputed]) {
      if (area === ukraine) continue;
      const crossing = ringsOf(area, world.scale).flat().filter((point) => !border.has(String(point)) && within(point));
      expect(crossing, area.n).toEqual([]);
    }
  });

  it('holds none of the states those areas declared as a country', () => {
    const names = world.countries.map((country) => country.n).join(' ');
    expect(names).not.toMatch(/Northern Cyprus|Somaliland|Abkhazia|Ossetia|Transnistria|Artsakh/);
  });
});
