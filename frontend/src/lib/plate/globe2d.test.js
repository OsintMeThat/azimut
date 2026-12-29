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
    // Srinagar, Gilgit and Aksai Chin, Laayoune, Abyei, Iturup
    for (const [lon, lat] of [[74.8, 34.08], [74.3, 35.9], [79.4, 35.1], [-13.2, 27.15], [28.43, 9.6], [147.35, 44.8]]) {
      const area = areaAt(world, lon, lat);
      expect(world.disputed, `${lon}, ${lat}`).toContain(area);
      expect(area.n).toBeUndefined();
    }
  });
});

describe('each country drawn whole, whoever holds the ground', () => {
  const PLACES = [
    ['Ukraine', 34.10, 44.95, 'Simferopol'], ['Ukraine', 33.53, 44.60, 'Sevastopol'],
    ['Ukraine', 34.17, 44.50, 'Yalta'], ['Ukraine', 36.40, 45.35, 'Kerch'],
    ['Ukraine', 37.80, 48.00, 'Donetsk'], ['Ukraine', 39.31, 48.57, 'Luhansk'],
    ['Ukraine', 37.55, 47.10, 'Mariupol'], ['Ukraine', 35.37, 46.85, 'Melitopol'],
    ['Georgia', 41.02, 43.00, 'Sukhumi'], ['Georgia', 43.97, 42.23, 'Tskhinvali'],
    ['Moldova', 29.60, 46.84, 'Tiraspol'], ['Cyprus', 33.32, 35.33, 'Kyrenia'],
    ['Cyprus', 33.90, 35.15, 'Famagusta'], ['Somalia', 44.06, 9.56, 'Hargeisa'],
    ['Azerbaijan', 46.75, 39.82, 'Stepanakert'],
    ['Syria', 35.77, 33.267, 'Majdal Shams'], ['Syria', 35.69, 32.99, 'Katzrin'],
    ['Syria', 35.70, 32.78, 'Fiq'], ['Syria', 35.82, 33.126, 'Quneitra'],
    ['Palestine', 34.467, 31.502, 'Gaza City'], ['Palestine', 34.306, 31.34, 'Khan Younis'],
    ['Palestine', 34.244, 31.297, 'Rafah'], ['Palestine', 34.536, 31.535, 'Beit Hanoun'],
    ['Palestine', 35.20, 31.90, 'Ramallah'],
    // with an outline of their own
    ['Kosovo', 21.16, 42.66, 'Pristina'], ['Taiwan', 121.5, 25.03, 'Taipei'],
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

  it('keeps the towns next to Gaza and to the Golan in their own country', () => {
    const near = [
      ['Israel', 34.597, 31.525, 'Sderot'], ['Israel', 34.497, 31.473, 'Nahal Oz'], ['Israel', 34.492, 31.424, 'Be\'eri'],
      ['Israel', 34.541, 31.571, 'Netiv HaAsara'], ['Egypt', 34.238, 31.282, 'Rafah, in Egypt'],
      ['Israel', 35.57, 33.212, 'Kiryat Shmona'], ['Israel', 35.652, 33.239, 'Dan'], ['Israel', 35.639, 32.779, 'Ein Gev'],
      ['Israel', 35.658, 33.196, 'Kfar Szold'], ['Israel', 35.648, 33.124, 'Gonen'], ['Syria', 35.694, 33.248, 'Banias'],
      ['Lebanon', 35.747, 33.34, 'Shebaa'], ['Jordan', 35.68, 32.654, 'Umm Qais'],
    ];
    expect(near.map(([, lon, lat, town]) => [areaAt(world, lon, lat)?.n, town])).toEqual(near.map(([country, , , town]) => [country, town]));
  });

  it('leaves nothing between them, nor gives any ground there to two', () => {
    const held = (lon, lat) => [...world.countries, ...world.disputed].filter((area) => ringsOf(area, world.scale).reduce((hit, ring) => hit !== ring.reduce((odd, [xi, yi], i) => {
      const [xj, yj] = ring.at(i - 1);
      return (yi > lat) !== (yj > lat) && lon < ((xj - xi) * (lat - yi)) / (yj - yi) + xi ? !odd : odd;
    }, false), false)).map((area) => area.n);
    // round Gaza, its shore apart, then round the Golan
    for (const [west, south, east, north] of [[34.303, 31.003, 34.8, 31.35], [35.4, 32.603, 36.2, 33.6]]) {
      for (let lon = west; lon < east; lon += 0.017) for (let lat = south; lat < north; lat += 0.017) {
        expect(held(lon, lat), `${lon}, ${lat}`).toHaveLength(1);
      }
    }
  });

  it('holds none of the states those areas declared as a country', () => {
    const names = world.countries.map((country) => country.n).join(' ');
    expect(names).not.toMatch(/Northern Cyprus|Somaliland|Abkhazia|Ossetia|Transnistria|Artsakh/);
  });
});
