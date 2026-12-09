import { describe, expect, it } from 'vitest';
import { areaMiddle, cleanTurn, GAUGES, GROUND_TILES_MAX, groundTiles, groundZoom, tileMetres } from './scaleGround.js';
import { LINEAR_KNEE, linearScale, pxPerMetre, toOffset, fromOffset } from './planScale.js';
import { worldPixel } from './closer.js';

const parse = (matrix) => matrix.slice(7, -1).split(' ').map(Number);
const apply = ([a, b, c, d, e, f], [u, v]) => [a * u + c * v + e, b * u + d * v + f];

describe('the plan at true scale', () => {
  it('lays every distance at one scale, read back the same', () => {
    const scale = linearScale(2);
    expect(scale.knee).toBe(LINEAR_KNEE);
    expect(pxPerMetre(scale)).toBeCloseTo(2, 9);
    expect(toOffset([0, 10], scale).y).toBeCloseTo(-20, 6);
    expect(toOffset([0, 1000], scale).y).toBeCloseTo(-2000, 3);
    const [x, y] = fromOffset({ x: 30, y: -40 }, scale);
    expect(x).toBeCloseTo(15, 6);
    expect(y).toBeCloseTo(20, 6);
  });
});

describe('the scale ground', () => {
  const centre = { lat: 37.9687, lon: 37.5155 };
  const eye = { x: 200, y: 150 };

  it('picks the tiles whose pixels match the plan’s', () => {
    // a metre two pixels wide wants tiles about half a metre a pixel
    const z = groundZoom(centre.lat, 2);
    expect(tileMetres(centre.lat, z)).toBeGreaterThan(0.3);
    expect(tileMetres(centre.lat, z)).toBeLessThan(0.8);
    expect(groundZoom(centre.lat, 1e6)).toBe(19);
    expect(groundZoom(centre.lat, 1e-9)).toBe(3);
  });

  it('lays the ground’s middle under the eye, a metre of it as many pixels as the plan’s', () => {
    const tiles = groundTiles({ centre, pxPerMetre: 2, eye, width: 400, height: 300 });
    expect(tiles.length).toBeGreaterThan(0);
    expect(tiles.length).toBeLessThanOrEqual(GROUND_TILES_MAX);
    const { z } = tiles[0];
    const g = worldPixel(centre.lat, centre.lon, z);
    const home = tiles.find((tile) => tile.key === `${z}/${Math.floor(g.x / 256)}/${Math.floor(g.y / 256)}`);
    const m = parse(home.matrix);
    const [sx, sy] = apply(m, [g.x - Math.floor(g.x / 256) * 256, g.y - Math.floor(g.y / 256) * 256]);
    expect(sx).toBeCloseTo(eye.x, 1);
    expect(sy).toBeCloseTo(eye.y, 1);
    // north up: a tile pixel is its metres times the plan's pixels a metre, across and down
    expect(m[0]).toBeCloseTo(tileMetres(centre.lat, z) * 2, 3);
    expect(m[1]).toBeCloseTo(0, 6);
    expect(m[3]).toBeCloseTo(tileMetres(centre.lat, z) * 2, 3);
    expect(home.src).toBe(`/api/tiles/esri-world-imagery/${z}/${home.x}/${home.y}`);
  });

  it('turns the ground: facing east, the east lies ahead', () => {
    const [tile] = groundTiles({ centre, turn: 90, pxPerMetre: 2, eye, width: 400, height: 300 });
    const [a, b] = parse(tile.matrix);
    expect(a).toBeCloseTo(0, 6);
    // a step east goes up the screen
    expect(b).toBeLessThan(0);
  });

  it('moves the ground’s middle off the eye by its offset, in metres', () => {
    const tiles = groundTiles({ centre, offset: [10, 20], pxPerMetre: 2, eye, width: 400, height: 300 });
    const { z } = tiles[0];
    const g = worldPixel(centre.lat, centre.lon, z);
    const home = tiles.find((tile) => tile.key === `${z}/${Math.floor(g.x / 256)}/${Math.floor(g.y / 256)}`);
    const [sx, sy] = apply(parse(home.matrix), [g.x - Math.floor(g.x / 256) * 256, g.y - Math.floor(g.y / 256) * 256]);
    expect(sx).toBeCloseTo(eye.x + 20, 1);
    expect(sy).toBeCloseTo(eye.y - 40, 1);
  });

  it('lays nothing without a middle, and steps back a zoom rather than ask too many tiles', () => {
    expect(groundTiles({ centre: null, pxPerMetre: 2, eye, width: 400, height: 300 })).toEqual([]);
    const wide = groundTiles({ centre, pxPerMetre: 0.0001, eye, width: 4000, height: 3000 });
    expect(wide.length).toBeLessThanOrEqual(GROUND_TILES_MAX);
  });

  it('reads an area’s middle, and holds a turn to whole degrees round the compass', () => {
    expect(areaMiddle([{ lat: 1, lon: 2 }, { lat: 3, lon: 2 }, { lat: 3, lon: 6 }])).toEqual({ lat: 2, lon: 4 });
    expect(areaMiddle([{ lat: 1, lon: 2 }])).toBeNull();
    expect(cleanTurn(-15)).toBe(345);
    expect(cleanTurn(372.4)).toBe(12);
  });

  it('offers a car, a house, a road and a pitch at their true sizes', () => {
    const size = (id) => {
      const pts = GAUGES.find((one) => one.id === id).points;
      const xs = pts.map(([x]) => x);
      const ys = pts.map(([, y]) => y);
      return [Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)].map((n) => Math.round(n * 10) / 10);
    };
    expect(size('house')).toEqual([10, 10]);
    expect(size('car')[1]).toBe(4.5);
    expect(size('road')[0]).toBe(7);
    expect(size('pitch')).toEqual([100, 64]);
  });
});
