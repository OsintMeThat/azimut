/**
 * The scale ground: real imagery laid faintly under the plan at true scale, so a drawn house or road can be
 * sized against the ground's own. It is a reference only. It stands anywhere (centred on the area's middle
 * until dragged), turned any way, and moves no clue: the clues stay in the eye's frame.
 *
 * The plan's frame is the engine's: the eye at (0, 0), +y ahead, +x right, metres. The ground's middle
 * (`centre`, a latitude and longitude) sits at the plan point `offset`, and `turn` is the compass bearing
 * the plan's "ahead" points to on the ground (0 north, 90 east). Each Web Mercator tile is laid through one
 * affine matrix, plan pixels being linear while the ground is shown (`planScale.js` `linearScale`).
 */
import { tileSrc, worldPixel } from './closer.js';

const RAD = Math.PI / 180;
const TILE = 256;
const EARTH_CIRCUMFERENCE = 40_075_016.686;
/** The imagery the ground is read from: free, the one Look closer reads. */
export const GROUND_IMAGERY = 'esri-world-imagery';
/** The finest and coarsest tiles the ground asks for: past the finest, its tiles are magnified. */
export const GROUND_ZOOM = [3, 19];
/** The most tiles one view lays: a zoom too fine for the field steps back until it fits. */
export const GROUND_TILES_MAX = 48;

/** Metres a tile pixel spans at `lat`, zoom `z`. */
export const tileMetres = (lat, z) => (EARTH_CIRCUMFERENCE * Math.cos(lat * RAD)) / (TILE * 2 ** z);

/** The tile zoom whose pixels match the plan's: `pxPerMetre` screen pixels a metre, at `lat`. */
export function groundZoom(lat, pxPerMetre) {
  const z = Math.round(Math.log2((EARTH_CIRCUMFERENCE * Math.cos(lat * RAD) * Math.max(1e-9, pxPerMetre)) / TILE));
  return Math.min(GROUND_ZOOM[1], Math.max(GROUND_ZOOM[0], z));
}

/**
 * The tiles that cover the plan's field, each `{ key, src, matrix }`: `matrix` the SVG transform laying the
 * tile's 256 × 256 picture on screen. `eye` is the eye on screen (pixels), `pxPerMetre` the plan's scale,
 * `width` and `height` the field.
 */
export function groundTiles({ centre, offset = [0, 0], turn = 0, pxPerMetre, eye, width, height, provider = GROUND_IMAGERY }) {
  if (!centre || !Number.isFinite(centre.lat) || !Number.isFinite(centre.lon) || !(pxPerMetre > 0) || !(width > 0) || !(height > 0)) return [];
  let z = groundZoom(centre.lat, pxPerMetre);
  for (; z >= GROUND_ZOOM[0]; z -= 1) {
    const laid = tilesAt(z, { centre, offset, turn, pxPerMetre, eye, width, height, provider });
    if (laid) return laid;
  }
  return [];
}

function tilesAt(z, { centre, offset, turn, pxPerMetre, eye, width, height, provider }) {
  const g = worldPixel(centre.lat, centre.lon, z);
  const mpp = tileMetres(centre.lat, z);
  const cos = Math.cos(turn * RAD);
  const sin = Math.sin(turn * RAD);
  // a world pixel to the screen: east and north from the middle, turned into the plan, laid at its scale
  const toScreen = (mx, my) => {
    const east = (mx - g.x) * mpp;
    const north = -(my - g.y) * mpp;
    const x = east * cos - north * sin + offset[0];
    const y = east * sin + north * cos + offset[1];
    return { x: eye.x + x * pxPerMetre, y: eye.y - y * pxPerMetre };
  };
  // and back, for the field's corners: which tiles they span
  const toWorld = ({ x: sx, y: sy }) => {
    const x = (sx - eye.x) / pxPerMetre - offset[0];
    const y = -(sy - eye.y) / pxPerMetre - offset[1];
    const east = x * cos + y * sin;
    const north = -x * sin + y * cos;
    return { x: g.x + east / mpp, y: g.y - north / mpp };
  };
  const corners = [
    { x: 0, y: 0 },
    { x: width, y: 0 },
    { x: 0, y: height },
    { x: width, y: height },
  ].map(toWorld);
  const count = 2 ** z;
  const [x0, x1] = [Math.floor(Math.min(...corners.map((c) => c.x)) / TILE), Math.floor(Math.max(...corners.map((c) => c.x)) / TILE)];
  const [y0, y1] = [Math.max(0, Math.floor(Math.min(...corners.map((c) => c.y)) / TILE)), Math.min(count - 1, Math.floor(Math.max(...corners.map((c) => c.y)) / TILE))];
  // too many for one view: the caller steps back a zoom
  if ((x1 - x0 + 1) * (y1 - y0 + 1) > GROUND_TILES_MAX) return null;
  const origin = toScreen(0, 0);
  const across = toScreen(1, 0);
  const down = toScreen(0, 1);
  const [a, b] = [across.x - origin.x, across.y - origin.y];
  const [c, d] = [down.x - origin.x, down.y - origin.y];
  const tiles = [];
  for (let ty = y0; ty <= y1; ty += 1) {
    for (let tx = x0; tx <= x1; tx += 1) {
      const at = toScreen(tx * TILE, ty * TILE);
      const x = ((tx % count) + count) % count;
      const r = (n) => Math.round(n * 1e4) / 1e4;
      tiles.push({ key: `${z}/${tx}/${ty}`, z, x, y: ty, src: tileSrc(provider, { z, x, y: ty }), matrix: `matrix(${r(a)} ${r(b)} ${r(c)} ${r(d)} ${r(at.x)} ${r(at.y)})` });
    }
  }
  return tiles;
}

/** The middle of an area, `[{ lat, lon }]`, or null. */
export function areaMiddle(points) {
  const list = (points ?? []).filter((p) => Number.isFinite(p?.lat) && Number.isFinite(p?.lon));
  if (list.length < 3) return null;
  const lats = list.map((p) => p.lat);
  const lons = list.map((p) => p.lon);
  return { lat: (Math.min(...lats) + Math.max(...lats)) / 2, lon: (Math.min(...lons) + Math.max(...lons)) / 2 };
}

/**
 * The gauges laid near the eye to size a drawing against, in the plan's frame (metres): a house's foot, a
 * road's width, a car, a pitch. Each `{ id, label, title, points, at }`, `at` where its name goes.
 */
export const GAUGES = [
  {
    id: 'car',
    label: 'Car',
    title: 'A car, 4.5 m long',
    points: [[-5.9, 2], [-4.1, 2], [-4.1, 6.5], [-5.9, 6.5]],
    at: [-5, 7.4],
  },
  {
    id: 'house',
    label: 'House',
    title: 'A house, 10 by 10 m',
    points: [[-22, 4], [-12, 4], [-12, 14], [-22, 14]],
    at: [-17, 15],
  },
  {
    id: 'road',
    label: 'Road',
    title: 'A road, 7 m wide',
    points: [[6, 0], [13, 0], [13, 40], [6, 40]],
    at: [9.5, 41],
  },
  {
    id: 'pitch',
    label: 'Pitch',
    title: 'A football pitch, 100 by 64 m',
    points: [[-126, 20], [-26, 20], [-26, 84], [-126, 84]],
    at: [-76, 85],
  },
];
/** The gauges shown until the analyst switches one. */
export const GAUGES_ON = ['car', 'house', 'road'];

/** A turn held to 0–360, whole degrees. */
export const cleanTurn = (deg) => ((Math.round(Number(deg) || 0) % 360) + 360) % 360;
