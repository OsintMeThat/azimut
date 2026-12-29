/**
 * The way down of the animated recap map: the country in the locator's colours, filling
 * the page, then one flight to the places' ground, the background's own tiles showing
 * over the drawn country from its start.
 *
 * The camera is a map view all along (`plate/geo.js`), and Map plate's `flight` is its
 * way. The country is drawn flat on that view, as its tiles are, so the two agree while
 * one fades into the other. The tiles are a few pages, each the ground as the camera sees
 * it at one height, so one of them always fills the picture; the next comes in over it with
 * soft edges and in its tone, so the ground sharpens from its middle and no edge shows.
 *
 * Without one of those pages there is no flight: the country gives way to the places'
 * ground where it stands.
 */
import { fromWorld, project, toWorld } from '../plate/geo.js';
import { flight } from '../plate/tween.js';
import { drawDot, haloText, LOCATOR_INK } from './draw.js';
import { defaultCanvas, drawGround } from './ground.js';
import { drawLocatorGround, locatorRegion } from './locator.js';
import { MARGIN, PAGE, TYPE, overlaps } from './page.js';

const WHOLE_PAGE = Object.freeze({ x: 0, y: 0, w: PAGE.width, h: PAGE.height });
const RAD = Math.PI / 180;
/** How many zooms two pages of tiles stand apart, and the most pages: a longer way spreads them. */
const APART = 1.2;
const MOST_PAGES = 7;
/** How much wider than what the camera sees a page is, as a share of it. */
const SPARE = 1.05;
/** How wide a page is drawn, in pixels: the first and the last, seen while the camera is slow, and the ones it rushes past. */
const [SLOW_WIDTH, FAST_WIDTH] = [1200, 800];

const smooth = (x) => { const t = Math.min(1, Math.max(0, x)); return t * t * (3 - 2 * t); };

/** The view that shows a locator's countries whole on the page, seen flat, no closer than the locator shows them. */
function countryView(region) {
  const [middle] = toWorld(region.spot, 0);
  const world = toWorld([180, 0], 0)[0];
  const points = region.outline.map((one) => {
    const [x, y] = toWorld(one, 0);
    return [x - Math.round((x - middle) / world) * world, y];
  });
  const [xs, ys] = [points.map(([x]) => x), points.map(([, y]) => y)];
  const [x0, x1, y0, y1] = [Math.min(...xs), Math.max(...xs), Math.min(...ys), Math.max(...ys)];
  const [lon, lat] = fromWorld([(x0 + x1) / 2, (y0 + y1) / 2], 0);
  // as much ground as the locator shows, from top to bottom
  const asLocator = (PAGE.height * Math.PI * Math.cos(lat * RAD)) / (512 * region.half);
  const zoom = Math.log2(Math.min((PAGE.width * 0.86) / (x1 - x0), (PAGE.height * 0.82) / (y1 - y0), asLocator));
  return { lat, lon: ((lon + 540) % 360) - 180, zoom, bearing: 0 };
}

/** How far down a flight its camera reaches `zoom`: it only ever goes down. */
function flownTo(at, zoom) {
  let [low, high] = [0, 1];
  for (let i = 0; i < 24; i += 1) {
    const middle = (low + high) / 2;
    if (at(middle).zoom < zoom) low = middle; else high = middle;
  }
  return low;
}

/** The view that holds all the camera sees from `start` to `end` of the way down: it drifts as it goes. */
function seenBetween(at, start, end) {
  const world = toWorld([180, 0], 0)[0];
  const [middle] = toWorld([at(start).lon, 0], 0);
  const [left, top, right, bottom] = Array.from({ length: 9 }, (_, i) => at(start + ((end - start) * i) / 8)).reduce((box, view) => {
    const [x, y] = toWorld([view.lon, view.lat], 0);
    const near = x - Math.round((x - middle) / world) * world;
    const [w, h] = [PAGE.width, PAGE.height].map((one) => (one * SPARE) / 2 ** (view.zoom + 1));
    return [Math.min(box[0], near - w), Math.min(box[1], y - h), Math.max(box[2], near + w), Math.max(box[3], y + h)];
  }, [Infinity, Infinity, -Infinity, -Infinity]);
  const [lon, lat] = fromWorld([(left + right) / 2, (top + bottom) / 2], 0);
  return { lat, lon: ((lon + 540) % 360) - 180, zoom: Math.log2(Math.min(PAGE.width / (right - left), PAGE.height / (bottom - top))), bearing: 0 };
}

/**
 * The flight from the country of these places to `to`, the map's own view, or null when
 * no country is known to start from: `{ region, from, to, at(fly), views }`, `at` being the
 * camera `fly` of the way down and `views` what each page of tiles shows, the highest
 * first. A country with no outline of its own starts it with its name and the spot.
 */
export function approach(world, places, to) {
  if (!world?.countries?.length) return null;
  const region = locatorRegion(world, places, { aspect: PAGE.width / PAGE.height });
  if (!region.homes.length && !region.names.length) return null;
  const from = countryView(region);
  const down = to.zoom - from.zoom;
  // a map nearly as wide as its country has no way to fly
  if (down < 0.8) return null;
  const at = flight(from, to, PAGE);
  const count = Math.min(MOST_PAGES, Math.ceil(down / APART));
  const stops = Array.from({ length: count + 1 }, (_, i) => (i === count ? 1 : flownTo(at, from.zoom + (down * i) / count)));
  const views = stops.slice(1).map((stop, i) => seenBetween(at, i ? stops[i] : 0, stop));
  return { region, from, to, at, views };
}

/**
 * The pages of tiles of the way down, the places' own ground `final` last, each `{ view,
 * canvas }`, with how many tiles were asked; `pages` holds `final` alone when a tile of the
 * others did not come. Each page takes the tone the next one has on the ground they share:
 * from one zoom to another, imagery is not made of the same pictures. `signal` stops it.
 */
export async function loadFlight(way, background, { loadTile, maxZoom, final, makeCanvas = defaultCanvas, signal = undefined }) {
  const last = { view: way.to, canvas: final };
  const pages = [];
  let asked = 0;
  for (const [i, view] of way.views.entries()) {
    const width = i === 0 || i === way.views.length - 1 ? SLOW_WIDTH : FAST_WIDTH;
    const ground = await drawGround(view, background, width, Math.round((width * PAGE.height) / PAGE.width), { loadTile, makeCanvas, maxZoom, signal });
    asked += ground.asked;
    pages.push({ view, canvas: ground.canvas });
    if (ground.missing) {
      for (const { canvas } of pages) canvas.width = 0;
      return { pages: [last], asked };
    }
  }
  pages.push(last);
  for (let i = pages.length - 2; i >= 0; i -= 1) matchTone(pages[i], pages[i + 1], makeCanvas);
  return { pages, asked };
}

/** Where a page of tiles lands in the picture as `view` sees it: its box, and its scale. */
export function pageAt(page, view) {
  const [cx, cy] = project(view, PAGE, [page.view.lon, page.view.lat]);
  const scale = 2 ** (view.zoom - page.view.zoom);
  return { x: cx - (PAGE.width / 2) * scale, y: cy - (PAGE.height / 2) * scale, w: PAGE.width * scale, h: PAGE.height * scale, scale };
}

/** Whether a page's box fills the picture. */
export const fills = ({ x, y, w, h }) => x <= 0.5 && y <= 0.5 && x + w >= PAGE.width - 0.5 && y + h >= PAGE.height - 0.5;

/** The colour a box of a canvas comes to seen from very far, `[r, g, b]`, or null when it cannot be read. */
function toneOf(canvas, box, makeCanvas) {
  const small = makeCanvas(16, 9);
  const ctx = small.getContext('2d', { willReadFrequently: true });
  const per = canvas.width / PAGE.width;
  ctx.drawImage(canvas, box.x * per, box.y * per, box.w * per, box.h * per, 0, 0, 16, 9);
  const data = ctx.getImageData(0, 0, 16, 9)?.data;
  if (!data?.length) return null;
  const sum = [0, 0, 0];
  for (let i = 0; i < data.length; i += 4) for (let j = 0; j < 3; j += 1) sum[j] += data[i + j];
  return sum.map((one) => one / (data.length / 4));
}

/** How far a page's colours are moved to meet the next one's, a channel at a time. */
const [DOWN, UP] = [0.6, 1.5];
/** Moves a page to the tone of the next one down, over the ground they share. */
function matchTone(page, next, makeCanvas) {
  const own = toneOf(page.canvas, pageAt(next, page.view), makeCanvas);
  const wanted = toneOf(next.canvas, WHOLE_PAGE, makeCanvas);
  if (!own || !wanted) return;
  const by = own.map((one, i) => Math.min(UP, Math.max(DOWN, wanted[i] / Math.max(1, one))));
  const ctx = page.canvas.getContext('2d');
  ctx.save();
  for (const [operation, value] of [['multiply', (one) => Math.min(1, one)], ['color-dodge', (one) => 1 - 1 / Math.max(1, one)]]) {
    ctx.globalCompositeOperation = operation;
    ctx.fillStyle = `rgb(${by.map((one) => Math.round(255 * value(one))).join(', ')})`;
    ctx.fillRect(0, 0, page.canvas.width, page.canvas.height);
  }
  ctx.restore();
}

/** How wide the soft edge of a page of tiles is, as a share of it: none left once it fills the picture. */
const softness = (scale) => 0.42 * Math.min(1, Math.max(0, (1 - scale) / 0.5));

/** Draws a page of tiles where it stands with its edges softened, on a canvas of its own, `soft`, the size of the picture. */
function softPage(soft, canvas, box, edge, scale) {
  const ctx = soft.getContext('2d');
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.globalCompositeOperation = 'source-over';
  ctx.clearRect(0, 0, soft.width, soft.height);
  ctx.scale(scale, scale);
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(canvas, box.x, box.y, box.w, box.h);
  ctx.globalCompositeOperation = 'destination-in';
  for (const [x0, y0, x1, y1] of [[box.x, 0, box.x + box.w, 0], [0, box.y, 0, box.y + box.h]]) {
    const fade = ctx.createLinearGradient(x0, y0, x1, y1);
    // eased at both ends, so neither shows as a line
    for (const [at, alpha] of [[0, 0], [0.25, 0.16], [0.5, 0.5], [0.75, 0.84], [1, 1]]) {
      fade.addColorStop(at * edge, `rgba(0, 0, 0, ${alpha})`);
      fade.addColorStop(1 - at * edge, `rgba(0, 0, 0, ${alpha})`);
    }
    ctx.fillStyle = fade;
    ctx.fillRect(0, 0, PAGE.width, PAGE.height);
  }
  ctx.restore();
}

/** The corner the country's name takes: the locator's own, or the first one free of what signs and credits the map. */
export function nameCorner(width, taken) {
  const [h, x0, x1] = [64, MARGIN + 8, PAGE.width - MARGIN - 8 - width];
  const [y0, y1] = [MARGIN + 8, PAGE.height - MARGIN - 8 - h];
  const corners = [{ x: x0, y: y1 }, { x: x0, y: y0 }, { x: x1, y: y0 }, { x: x1, y: y1 }].map((one) => ({ ...one, w: width, h }));
  return corners.find((one) => !taken.some((box) => overlaps(one, box, 12))) ?? corners[0];
}

const NAME = TYPE.country.replace(/\d+px/, '58px');

/** Where the outlines land on a flat view, each point the near way round from the one before it: no outline is cut by the 180th meridian. */
function flatOn(view) {
  const [cx, cy] = toWorld([view.lon, view.lat], view.zoom);
  const size = 512 * 2 ** view.zoom;
  return (lon, lat, last) => {
    const [x, y] = toWorld([lon, lat], view.zoom);
    const near = last ? last[0] - PAGE.width / 2 : 0;
    const dx = x - cx;
    return [PAGE.width / 2 + dx - Math.round((dx - near) / size) * size, PAGE.height / 2 + y - cy, true];
  };
}

/** The pages of tiles as `view` sees them: the last one to fill the picture, then each that is large enough over it. */
function drawPages(ctx, pages, view, soft, scale) {
  const boxes = pages.map((page) => pageAt(page, view));
  const under = Math.max(0, boxes.findLastIndex(fills));
  for (const [i, box] of boxes.entries()) {
    if (i < under) continue;
    const alpha = i === under ? 1 : smooth((box.scale - 0.4) / 0.3);
    if (alpha <= 0) continue;
    const edge = i === under ? 0 : softness(box.scale);
    ctx.save();
    ctx.globalAlpha *= alpha;
    if (edge > 0.001) {
      softPage(soft, pages[i].canvas, box, edge, scale);
      ctx.drawImage(soft, 0, 0, PAGE.width, PAGE.height);
    } else {
      ctx.imageSmoothingQuality = 'high';
      ctx.drawImage(pages[i].canvas, box.x, box.y, box.w, box.h);
    }
    ctx.restore();
  }
}

/**
 * The ground of a moment of the flight, drawn over the whole page: the pages of tiles, the
 * country over them for as long as it shows, its dot and its name. `stage` is
 * `timeline.stageAt`'s; `pages` is `loadFlight`'s; `soft` a canvas the size of the picture
 * to work on, `scale` its pixels a page's; `taken` the boxes of what signs and credits the
 * map, which the name keeps off.
 */
export function drawFlight(ctx, way, stage, { world, background = 'satellite', pages, soft, scale = 1, taken = [] }) {
  // with the places' own ground alone there is no way to fly over: one picture gives way to the other
  const flies = pages.length > 1;
  const view = flies ? way.at(stage.fly) : way.from;
  const shown = flies ? stage.ground : stage.fly;
  const ink = LOCATOR_INK[background];
  if (shown < 1) drawLocatorGround(ctx, WHOLE_PAGE, { world, region: way.region, colours: ink, width: 2, place: flatOn(view) });
  if (shown > 0) {
    ctx.save();
    ctx.globalAlpha = shown;
    drawPages(ctx, pages, flies ? view : way.to, soft, scale);
    ctx.restore();
  }
  const spot = stage.spot * (flies ? 1 : 1 - shown);
  if (spot > 0) {
    const [x, y] = project(view, PAGE, way.region.spot);
    ctx.save();
    ctx.globalAlpha = spot;
    drawDot(ctx, { x, y }, 1.7 + (1 - stage.spot) * 0.9);
    ctx.restore();
  }
  const name = way.region.names.slice(0, 2).join(' · ');
  if (stage.name > 0 && name) {
    ctx.save();
    ctx.globalAlpha = stage.name;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'alphabetic';
    ctx.font = NAME;
    const box = nameCorner(ctx.measureText(name).width, taken);
    haloText(ctx, name, box.x, box.y + 52, { font: NAME, ink: ink.name, halo: ink.halo, width: 12 });
    ctx.restore();
  }
}
