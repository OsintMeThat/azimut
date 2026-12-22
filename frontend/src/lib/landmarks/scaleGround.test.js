import { describe, expect, it } from 'vitest';
import { areaMiddle, cleanTurn, GAUGES, gaugesAt, GROUND_TILES_MAX, groundTiles, groundZoom, tileMetres } from './scaleGround.js';
import { worldPixel } from './closer.js';

const parse = (matrix) => matrix.slice(7, -1).split(' ').map(Number);
const apply = ([a, b, c, d, e, f], [u, v]) => [a * u + c * v + e, b * u + d * v + f];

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

  it('offers a car, a house and a pitch at their true sizes, those that read at the scale side by side', () => {
    expect(GAUGES.map(({ id, w, h }) => [id, w, h])).toEqual([['car', 1.8, 4.5], ['house', 10, 10], ['pitch', 64, 100]]);
    const sheet = { width: 800, height: 600 };
    // close up, the pitch would hide the sheet; stepped back, the car is a speck
    expect(gaugesAt(5, sheet).map((one) => one.id)).toEqual(['car', 'house']);
    expect(gaugesAt(0.8, sheet).map((one) => one.id)).toEqual(['house', 'pitch']);
    expect(gaugesAt(0.01, sheet)).toEqual([]);
    const [car, house] = gaugesAt(5, sheet);
    expect(car).toMatchObject({ x: 0, w: 9, h: 22.5 });
    // clear of the one before and of its word
    expect(house.x).toBeGreaterThan(car.x + car.w);
    expect(house).toMatchObject({ w: 50, h: 50 });
  });
});
