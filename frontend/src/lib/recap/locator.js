/**
 * Where in the world the recap map is: its country drawn among its neighbours, the spot
 * marked, its name under it. The world is Map plate's bundled one (`lib/plate/world.json`,
 * Natural Earth), seen from above the country as Map plate's globe is
 * (`lib/plate/globe2d.js`) but close enough for the country to fill the box, so no tile
 * and no network are needed and no country is cut by the 180th meridian.
 *
 * A country is whole, whoever holds the ground, and an area whose status is open is drawn
 * apart, in no country's colour, as on that globe. One the outlines do not have, as
 * Singapore or Malta, is a name and the spot: no other country stands for it.
 */
import { areaAt, orthographic, ringsOf } from '../plate/globe2d.js';

const RAD = Math.PI / 180;
/** The least and the most of the world a locator shows either side of its middle, from top to bottom, in degrees. */
const [LEAST, MOST] = [3.5, 40];
/** Nearer for a country with a piece as small as Gaza, which the spot's dot would hide: so many times its size, and no less than this. */
const [ROUND_A_PIECE, NEAREST] = [2.4, 1.2];
/** The most round islands far from any land, as in the Pacific: the whole face of the globe across the box. */
const GLOBE = 0.8;
/** How far from the spot a country's outline still frames it, in degrees: its far islands do not. */
const REACH = 28;

/** How far an outline goes, in degrees. */
const sizeOf = (ring) => {
  const [lons, lats] = [ring.map(([lon]) => lon), ring.map(([, lat]) => lat)];
  return Math.hypot(Math.max(...lons) - Math.min(...lons), Math.max(...lats) - Math.min(...lats));
};
/** How far one goes to be known at a glance, as New Zealand and not New Caledonia. */
const A_LAND = 6;

/** The world's name for a country where it differs from the case's (`engine/countries.py`). */
const WORLD_NAMES = Object.freeze({
  'Czechia': 'Czech Republic',
  'DR Congo': 'Democratic Republic of the Congo',
  'Timor-Leste': 'East Timor',
  'French Southern Territories': 'French Southern and Antarctic Lands',
  'China': "People's Republic of China",
  'Bahamas': 'The Bahamas',
  'Gambia': 'The Gambia',
  'United States': 'United States of America',
});
const CASE_NAMES = Object.fromEntries(Object.entries(WORLD_NAMES).map(([own, world]) => [world, own]));
/** Ground a case names after the country holding it, as the geocoder does, and whose it is: the Golan is Syria's. */
const HELD = Object.freeze({ Israel: 'Syria' });

const vector = ([lon, lat]) => [Math.cos(lat * RAD) * Math.cos(lon * RAD), Math.cos(lat * RAD) * Math.sin(lon * RAD), Math.sin(lat * RAD)];
const lonLat = ([x, y, z]) => [Math.atan2(y, x) / RAD, Math.atan2(z, Math.hypot(x, y)) / RAD];
/** The middle of some points on the sphere, whichever side of the 180th meridian each is. */
export function between(points) {
  const sum = points.map(vector).reduce((a, b) => a.map((value, i) => value + b[i]), [0, 0, 0]);
  return lonLat(sum);
}

/** What stands `x` right and `y` down of a view centred on `lon0`, `lat0`, on a globe of radius 1. */
function unproject(lat0, lon0, x, y) {
  const up = -y;
  const rho = Math.hypot(x, up);
  if (rho < 1e-9) return [lon0, lat0];
  const c = Math.asin(Math.min(1, rho));
  const [sin0, cos0] = [Math.sin(lat0 * RAD), Math.cos(lat0 * RAD)];
  const lat = Math.asin(Math.cos(c) * sin0 + (up * Math.sin(c) * cos0) / rho) / RAD;
  const lon = lon0 + Math.atan2(x * Math.sin(c), rho * cos0 * Math.cos(c) - up * sin0 * Math.sin(c)) / RAD;
  return [lon, lat];
}

/**
 * The country a point stands in: the one it is said to be in, else the area of the
 * world's outline it falls in, which also has the last word on ground another country
 * holds. `{ name, area }`, either null when it is not known: a disputed area has an
 * outline and no name of its own, and a country too small for the world's outline a name
 * alone, whatever the ground round it.
 */
export function countryOf(world, point, told = '') {
  // the ground is looked at only where it has a say
  const area = told && !HELD[told] ? null : areaAt(world, point.lon, point.lat);
  if (told && (!area?.n || HELD[told] !== area.n)) return { name: told, area: world?.countries.find((one) => one.n === (WORLD_NAMES[told] ?? told)) ?? null };
  return { name: area?.n ? CASE_NAMES[area.n] ?? area.n : null, area };
}

/**
 * What a locator shows for these places: `{ lat, lon, half, homes, names, spot, outline }`,
 * the view's middle, the half height of the world it shows, the countries picked out and
 * their names, the middle of the places, and what it frames: the points of those countries'
 * outlines near enough and the places. `aspect` is its box's width over its height.
 */
export function locatorRegion(world, places, { aspect = 1.25 } = {}) {
  const spot = between(places.map((one) => [one.lon, one.lat]));
  const found = places.map((one) => countryOf(world, one, one.country));
  const homes = [...new Set(found.map((one) => one.area).filter(Boolean))];
  const names = [...new Set(found.map((one) => one.name).filter(Boolean))];
  const project = orthographic(spot[1], spot[0]);
  const near = Math.sin(REACH * RAD);
  const outline = places.map((one) => [one.lon, one.lat]);
  const points = outline.map(([lon, lat]) => project(lon, lat));
  for (const home of homes) {
    for (const ring of ringsOf(home, world.scale)) {
      for (const [lon, lat] of ring) {
        const at = project(lon, lat);
        if (!at[2] || Math.hypot(at[0], at[1]) > near) continue;
        points.push(at);
        outline.push([lon, lat]);
      }
    }
  }
  const xs = points.map(([x]) => x);
  const ys = points.map(([, y]) => y);
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const [lon, lat] = unproject(spot[1], spot[0], (x0 + x1) / 2, (y0 + y1) / 2);
  const piece = Math.min(...homes.flatMap((home) => ringsOf(home, world.scale).map(sizeOf)));
  const least = Math.min(LEAST, Math.max(NEAREST, piece * ROUND_A_PIECE));
  // from here on as the half height of the box over the earth's radius
  let half = Math.min(Math.sin(MOST * RAD), Math.max(Math.sin(least * RAD), ((y1 - y0) / 2) * 1.16, ((x1 - x0) / 2 / aspect) * 1.12));
  // islands alone in the sea say nothing: wider until some land a reader knows stands well inside
  const from = orthographic(lat, lon);
  let shore = Infinity;
  for (const area of world?.countries ?? []) {
    for (const ring of ringsOf(area, world.scale)) {
      if (sizeOf(ring) < A_LAND) continue;
      for (const [a, b] of ring) {
        const [x, y, seen] = from(a, b);
        if (seen) shore = Math.min(shore, Math.max(Math.abs(y), Math.abs(x) / aspect));
      }
    }
  }
  if (shore > half * 0.9) half = Math.min(GLOBE, shore * 1.9);
  return { lat, lon, half, homes, names, spot, outline };
}

/** Where the ground lands in a locator's box, in the page's pixels: `(lon, lat)` → `[x, y, seen]`. */
function globeIn(region, box) {
  const project = orthographic(region.lat, region.lon);
  const per = box.h / 2 / region.half;
  return (lon, lat) => {
    const [x, y, seen] = project(lon, lat);
    return [box.x + box.w / 2 + x * per, box.y + box.h / 2 + y * per, seen];
  };
}

/** Where a point of the ground lands in a locator's box, in the page's pixels. */
export const locate = (region, box, [lon, lat]) => globeIn(region, box)(lon, lat).slice(0, 2);

/**
 * The locator's ground in `box`: the sea, the land, the countries of the map picked
 * out, the borders, `width` wide. `colours`: `sea`, `land`, `home`, `border`. `place` is
 * where the ground lands, the globe's own unless it is seen flat as a map: `(lon, lat,
 * last)` → `[x, y, seen]`, `last` where the point before it on its outline did.
 */
export function drawLocatorGround(ctx, box, { world, region, colours, width = 1.5, place = globeIn(region, box) }) {
  ctx.save();
  ctx.beginPath();
  ctx.rect(box.x, box.y, box.w, box.h);
  ctx.clip();
  ctx.fillStyle = colours.sea;
  ctx.fillRect(box.x, box.y, box.w, box.h);
  ctx.lineJoin = 'round';
  const trace = (area) => {
    ctx.beginPath();
    let seen = false;
    for (const ring of ringsOf(area, world.scale)) {
      let last = null;
      for (const [lon, lat] of ring) {
        const at = place(lon, lat, last);
        seen = seen || at[2];
        if (last) ctx.lineTo(at[0], at[1]); else ctx.moveTo(at[0], at[1]);
        last = at;
      }
      ctx.closePath();
    }
    return seen;
  };
  const paint = (area) => {
    if (!trace(area)) return;
    ctx.fillStyle = region.homes.includes(area) ? colours.home : colours.land;
    ctx.fill();
    ctx.stroke();
  };
  ctx.strokeStyle = colours.border;
  ctx.lineWidth = width;
  for (const country of world?.countries ?? []) paint(country);
  ctx.setLineDash([3, 3]);
  for (const area of world?.disputed ?? []) paint(area);
  ctx.setLineDash([]);
  ctx.restore();
}
