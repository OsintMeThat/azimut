/**
 * The recap map of a video thread: the places of the video on one 16:9 picture, for the
 * recap's post, in place of the proofs sheet.
 *
 * **What it shows.** Each place a small dot on its exact spot, all of one colour, and a
 * label with the number `#scenes` gives it and its time in the video. Places too near one
 * another for the map's zoom are shown apart in a loupe. A small locator says which
 * country this is, and the towns of the bundled gazetteer are named on the ground, or
 * pointed at past its edge. A scale bar; the credit of all it draws, always; and, when
 * asked, a dashed line joining the places in the video's order, the analyst's signature
 * and the Azimut mark. No title: the post is its legend. No north arrow either: the map
 * is always north up. With `scenes`, a picture of each place's footage stands round the
 * map, tied to its spot.
 *
 * **How it is made.** Laid out first as plain data (`recap/layout.js`, `recap/scenes.js`),
 * then drawn from that plan (`recap/draw.js`) on its grounds, the background's tiles
 * asked of the app and laid side by side (`recap/ground.js`). The signature and the mark
 * are drawn as a proof draws them (`lib/composer.js` `signatureBox`, `lib/proofMark.js`),
 * from the analyst's default proof style, the mark small in the top right corner.
 *
 * **Local first.** Nothing here reaches the network unless `loadTile` is given: the
 * preview is drawn first on a plain ground, and the tiles come once the analyst asks.
 * The towns, the countries and the pictures come with the app and the case.
 *
 * The full picture is 1600 × 900, as the sheet, a JPEG under Bluesky's 1 MB; the preview
 * is the same page drawn smaller, its ground asked at the zoom that size needs.
 */
import { distance } from './plate/geo.js';
import { plateCredits } from './plate/credits.js';
import {
  SIG_MARGIN, SIG_TEXT_SIZE, anchoredPos, newSignature, newSignatureText, normalizeAzimutMark, markInCorner, newAzimutMark,
  signatureBox, signaturePairPositions,
} from './composer.js';
import { drawMark, markBox } from './proofMark.js';
import { labelCoords } from './naming.js';
import { postFingerprint } from './post.js';
import { momentTime, sortMoments } from './scenes.js';
import { drawPlan } from './recap/draw.js';
import { BACKGROUNDS, MAX_TILE_ZOOM, defaultCanvas, drawGround, groundDepth, hasAppTile, loadAppTile } from './recap/ground.js';
import { groupKey, mapPlan, middleOf, spreadOf } from './recap/layout.js';
import { MARGIN, PAGE, TYPE } from './recap/page.js';
import { MOST_SCENES, scenesPlan } from './recap/scenes.js';

export { BACKGROUNDS, MOST_SCENES, loadAppTile, hasAppTile };

export const MAP_WIDTH = PAGE.width;
export const MAP_HEIGHT = PAGE.height;
/** Bluesky takes a picture up to 1 MB (`lib/videoLimits.js`), with room to spare, as the sheet. */
export const MAP_MAX_BYTES = 950_000;
export const MAP_TYPE = 'image/jpeg';
const QUALITIES = [0.9, 0.82, 0.74, 0.66];

export const BACKGROUND_NAMES = Object.freeze({ satellite: 'Satellite', map: 'Map' });
/** How far apart the places must stand for a map to tell them apart, in metres. */
export const MIN_SPREAD = 30;

/** What a map starts on: the satellite ground, no pictures, no line, signature and mark as the proofs. */
export const DEFAULT_MAP_OPTIONS = Object.freeze({ background: 'satellite', scenes: false, line: false, signature: false, mark: false });

/** The options as a draft keeps them, anything unknown read as the default. */
export function mapOptions(value = {}) {
  const given = value && typeof value === 'object' ? value : {};
  return {
    background: Object.hasOwn(BACKGROUNDS, given.background) ? given.background : DEFAULT_MAP_OPTIONS.background,
    scenes: given.scenes === true,
    line: given.line === true,
    signature: given.signature === true,
    mark: given.mark === true,
  };
}

/** A place's time as its label prints it: its first moment, the rest counted, `0:18–0:49 +1`, or '' for the whole video. */
export function placeTime(moments) {
  const timed = sortMoments((moments ?? []).filter((one) => Number.isFinite(one?.start)));
  if (!timed.length) return '';
  return timed.length > 1 ? `${momentTime(timed[0])} +${timed.length - 1}` : momentTime(timed[0]);
}

/** The first moment of the video a place is in, or null. */
function momentOf(slide) {
  const first = sortMoments((slide.moments ?? []).filter((one) => Number.isFinite(one?.start)))[0];
  return first ? { start: first.start, end: Number.isFinite(first.end) ? first.end : null } : null;
}

/** The instant of the video that shows a place: the middle of its first moment, else the first frame its proof was cut at. */
function instantOf(slide) {
  const first = momentOf(slide);
  if (first) return Number.isFinite(first.end) ? (first.start + first.end) / 2 : first.start;
  const at = slide.row?.at?.[0];
  return Number.isFinite(at) ? at : null;
}

/**
 * The places a thread's slides pin (`videoThread.videoSlides`), each its conclusion's
 * point, numbered as `#scenes` numbers them: `{ number, name, time, lon, lat, country,
 * footage, hides, held, at, moment }`. `country` is the one the case knows, `footage` the
 * first panel of the proof cut from the video, `hides` what the proof hides of it and
 * `held` whether the video's own frames must stay out (`engine/scenes.footage_shown`),
 * `at` the instant that shows it, and `moment` the first passage it is in, `{ start, end
 * }`, null for a proof with no time in the video. A slide with no point to pin keeps its
 * number and is left off the map.
 */
export function recapPlaces(slides) {
  return (slides ?? []).flatMap((slide, i) => {
    const point = (slide?.row?.points ?? []).find((one) => Number.isFinite(one?.lat) && Number.isFinite(one?.lon));
    if (!point) return [];
    return [{
      number: i + 1, name: slide.name, time: placeTime(slide.moments), lon: point.lon, lat: point.lat,
      // the case says a place as its region and its country, "Al Jawf, Yemen"
      country: String(slide.row?.place ?? '').split(', ').at(-1),
      footage: slide.row?.footage ?? null, hides: slide.row?.footage_hides ?? null, held: slide.row?.footage_held === true,
      at: instantOf(slide), moment: momentOf(slide),
    }];
  });
}

/**
 * Whether these places can go on a map: `{ ok: true }`, or `{ ok: false, why }`, `why`
 * being `none` (no place to pin), `one` (a single place) or `close` (all within
 * `MIN_SPREAD` metres, which a map cannot tell apart). With their pictures round it, one
 * place is enough (`scenesFit`).
 */
export function recapFit(places) {
  const list = places ?? [];
  if (!list.length) return { ok: false, why: 'none' };
  if (new Set(list.map((one) => labelCoords(one))).size < 2) return { ok: false, why: 'one' };
  if (spreadOf(list) < MIN_SPREAD) return { ok: false, why: 'close' };
  return { ok: true };
}

/** Whether the map can carry a picture of each place: `why` is `none` or `many` when it cannot. */
export function scenesFit(places) {
  const list = places ?? [];
  if (!list.length) return { ok: false, why: 'none' };
  return list.length > MOST_SCENES ? { ok: false, why: 'many' } : { ok: true };
}

/**
 * What the recap can show of these places for its options: `scenes`, `map`, or null when
 * neither can be drawn and the sheet stands in. A video that has since grown past the
 * places a map can carry pictures of keeps its map, without them.
 */
export function mapKind(places, options) {
  if (mapOptions(options).scenes && scenesFit(places).ok) return 'scenes';
  return recapFit(places).ok ? 'map' : null;
}

/** Raised with a change to what a map draws, so one made before it is made again. */
export const DRAWING = 1;

/**
 * What a map or an animation of these places and choices is made of, as a short key kept
 * beside its file: the choices, each place's number, time, point and country, its picture
 * and what its proof hides of it when the map has its scenes, and the drawing itself. A
 * file kept with another key, or none, is of something else and is made again.
 */
export function recapKey(places, options) {
  const wanted = mapOptions(options);
  const scenes = mapKind(places, wanted) === 'scenes';
  const each = (places ?? []).map((one) => [
    one.number, one.time, one.lon, one.lat, one.country, ...(scenes ? [one.footage, one.at, one.hides, one.held, one.moment] : []),
  ]);
  return postFingerprint(JSON.stringify([DRAWING, wanted, each]));
}

/**
 * The bottom corner the scale takes: the left one, unless the signature stands there
 * and leaves the right one free.
 */
export function scaleCorner(signed = { logo: null, text: null }) {
  const taken = new Set([signed.logo, signed.text].filter(Boolean).map((one) => one.anchor ?? 'br'));
  return taken.has('bl') && !taken.has('br') ? 'br' : 'bl';
}

/**
 * The signature and the mark the map carries, or null for each: the signature where the
 * analyst's proof style puts it, the mark as that style draws it, small in the top right
 * corner whatever corner the proofs give it.
 */
export function signing(options, { style = null, logo = null, handle = '' } = {}) {
  const wanted = mapOptions(options);
  const sign = wanted.signature
    ? {
        logo: logo ? (style?.signature ?? newSignature()) : null,
        text: handle?.trim() ? (style?.signatureText ?? newSignatureText()) : null,
      }
    : { logo: null, text: null };
  const mark = wanted.mark ? markInCorner(normalizeAzimutMark(style?.azimutMark) ?? newAzimutMark(), 'tr') : null;
  return { logo: sign.logo, text: sign.text, mark };
}

/** The credit the map prints: its background's, as a plate words it, and the towns' when it names some. */
export function recapCredit(options, providers = [], towns = null) {
  const plate = { elements: [{ kind: 'map', basemap: BACKGROUNDS[mapOptions(options).background], overlays: [], layers: [] }] };
  const ground = plateCredits(plate, { providers }) || 'Imagery credits';
  return towns ? `${ground} · Towns ${towns}` : ground;
}

const CREDIT_STEP = 21;
/** The credit's lines and where they stand, the last at the foot of the page: broken between its parts when long. */
export function creditLines(text, measure, most = PAGE.width * 0.62) {
  const lines = [''];
  for (const part of text.split(' · ')) {
    const longer = lines.at(-1) ? `${lines.at(-1)} · ${part}` : part;
    if (lines.at(-1) && measure(longer, TYPE.credit) > most) lines.push(part); else lines[lines.length - 1] = longer;
  }
  const w = Math.max(...lines.map((line) => measure(line, TYPE.credit)));
  const y = PAGE.height - 13 - (lines.length - 1) * CREDIT_STEP;
  return { lines, step: CREDIT_STEP, x: PAGE.width - MARGIN, y, box: { x: PAGE.width - MARGIN - w, y: y - 16, w, h: lines.length * CREDIT_STEP } };
}

/**
 * Where the signature and the mark stand, laid out as on a proof over the credit's
 * lines: `{ logo, handle, mark }`, each its box or null, a proof's margin above them.
 */
export function signBoxes(signed, { logo = null, handle = '', measure, foot = 0 }) {
  const width = PAGE.width;
  const height = PAGE.height - foot;
  const size = signed.text?.size ?? SIG_TEXT_SIZE;
  const natural = logo ? [logo.naturalWidth || logo.width, logo.naturalHeight || logo.height] : null;
  const logoBox = signed.logo && natural ? signatureBox(signed.logo, width, height, natural) : null;
  const words = signed.text ? handle.trim() : '';
  const wide = words ? { w: measure(words, `bold ${size}px Inter, sans-serif`), h: size * 1.2 } : null;
  const pair = logoBox && wide ? signaturePairPositions(signed.logo, signed.text, width, height, logoBox, wide.w, wide.h) : null;
  const logoAt = logoBox ? { x: 0, y: 0, ...(pair?.logo ?? logoBox) } : null;
  const handleAt = wide ? { ...(pair?.handle ?? anchoredPos(signed.text, width, height, wide.w, wide.h)), ...wide } : null;
  const mark = signed.mark ? markBox(signed.mark, width, height, { avoid: [logoAt, handleAt] }) : null;
  return { logo: logoAt, handle: handleAt, mark };
}

/** The signature and the mark drawn in their boxes, as a proof draws them. */
function drawSigning(ctx, signed, boxes, { logo = null, handle = '', background = 'satellite' }) {
  if (boxes.logo) {
    ctx.save();
    ctx.globalAlpha = signed.logo.opacity ?? 1;
    ctx.drawImage(logo, boxes.logo.x, boxes.logo.y, boxes.logo.w, boxes.logo.h);
    ctx.restore();
  }
  if (boxes.handle) {
    const size = signed.text.size ?? SIG_TEXT_SIZE;
    ctx.save();
    ctx.globalAlpha = signed.text.opacity ?? 1;
    ctx.font = `bold ${size}px Inter, sans-serif`;
    ctx.textBaseline = 'top';
    ctx.textAlign = 'left';
    // a dark halo, so a white handle reads on bright ground
    ctx.lineWidth = Math.max(2, size * 0.14);
    ctx.strokeStyle = 'rgba(0, 0, 0, 0.55)';
    ctx.lineJoin = 'round';
    ctx.strokeText(handle.trim(), boxes.handle.x, boxes.handle.y);
    ctx.fillStyle = signed.text.color ?? '#ffffff';
    ctx.fillText(handle.trim(), boxes.handle.x, boxes.handle.y);
    ctx.restore();
  }
  // over the map as over a proof's picture: the light ink and its dark halo, the dark one on the drawn map
  if (boxes.mark) drawMark(ctx, signed.mark, boxes.mark, background === 'map' ? '#ffffff' : '#14171c');
}

/** The widest a map's ground reaches past its places, in degrees at the least: the nearest town may lie past its edge. */
const AROUND = 2;
/** The box of the towns a map of these places may name or point at, as the app's gazetteer asks it, or null for none. */
export function townsBox(places) {
  if (!places?.length) return null;
  const lats = places.map((one) => one.lat);
  const mid = (Math.min(...lats) + Math.max(...lats)) / 2;
  const turn = Math.max(0.05, Math.cos((mid * Math.PI) / 180));
  const lons = places.map((one) => one.lon).sort((a, b) => a - b);
  // the short way round: the widest gap between two places is the side the map leaves out
  let [gap, west, east] = [lons[0] + 360 - lons.at(-1), lons[0], lons.at(-1)];
  for (let i = 1; i < lons.length; i += 1) if (lons[i] - lons[i - 1] > gap) [gap, west, east] = [lons[i] - lons[i - 1], lons[i], lons[i - 1] + 360];
  const pad = Math.max(AROUND, (Math.max(...lats) - Math.min(...lats)) * 0.8, (east - west) * turn * 0.7);
  const wrap = (lon) => ((((lon + 180) % 360) + 360) % 360) - 180;
  const all = east - west + (pad / turn) * 2 >= 360;
  return {
    west: all ? -180 : wrap(west - pad / turn), east: all ? 180 : wrap(east + pad / turn),
    south: Math.max(-90, Math.min(...lats) - pad), north: Math.min(90, Math.max(...lats) + pad),
  };
}

/** The most points the app's gazetteer is asked the nearest towns of, at once. */
const MOST_NEAR = 200;
/**
 * The towns round these places from the app's own gazetteer, the largest first: `{ towns,
 * attribution }`. The largest of the ground round them, for the map to name, with those
 * nearest their middle, for it to point at, and nearest each place whose country the case
 * does not know, whatever their size.
 */
export async function recapTowns(places, get) {
  const box = townsBox(places);
  if (!box) return { towns: [], attribution: null };
  const [lon, lat] = middleOf(places);
  const near = [{ lon, lat }, ...places.filter((one) => !one.country)].slice(0, MOST_NEAR);
  const query = [
    ...Object.entries(box).map(([key, value]) => `${key}=${value.toFixed(4)}`), 'limit=60',
    ...near.map((one) => `near=${one.lat.toFixed(4)},${one.lon.toFixed(4)}`),
  ].join('&');
  const answer = await get(`/api/geo/towns?${query}`);
  return { towns: Array.isArray(answer?.towns) ? answer.towns : [], attribution: answer?.attribution ?? null };
}

/** How near a town must be to say which country a place is in, in metres. */
const SAME_COUNTRY = 60_000;
/** The places with their country said, where the case does not know it, by the nearest town. */
export function inCountry(places, towns = []) {
  return places.map((place) => {
    if (place.country) return place;
    let near = null;
    for (const town of towns) {
      const away = distance([place.lon, place.lat], [town.lon, town.lat]);
      if (away <= SAME_COUNTRY && (!near || away < near.away)) near = { away, country: town.country };
    }
    return { ...place, country: near?.country ?? '' };
  });
}

/** A way to measure words on a canvas of its own, so a plan is laid out by the type it is drawn in. */
function measuring(makeCanvas) {
  const ctx = makeCanvas(8, 8).getContext('2d');
  return (text, font) => {
    ctx.font = font;
    return ctx.measureText(text).width;
  };
}

/** How near its imagery's end a ground must be asked before the end is looked for, as a tile zoom. */
const LOOK_FROM = 17;

/**
 * The map laid out, as plain data: its plan (`recap/layout.js`), its credit and where it
 * is signed. `hasTile` finds how deep the imagery goes under the grounds asked closest,
 * so none is drawn from pixels it does not have; without it, the deepest is taken.
 */
export async function planRecapMap(places, options, {
  providers = [], style = null, logo = null, handle = '', towns = null, world = null, pictures = new Map(), hasTile = null, measure,
  signal = undefined,
}) {
  const wanted = mapOptions(options);
  const kind = mapKind(places, wanted);
  const signed = signing(wanted, { style, logo, handle });
  // the plain map names its own towns
  const named = wanted.background === 'map' ? [] : towns?.towns ?? [];
  const said = inCountry(places, towns?.towns ?? []);
  const lay = (depth, credit) => {
    const lines = creditLines(credit, measure);
    const foot = PAGE.height - lines.box.y - SIG_MARGIN / 2;
    const boxes = signBoxes(signed, { logo, handle, measure, foot });
    const plan = (kind === 'scenes' ? scenesPlan : mapPlan)(said, {
      measure, world, towns: named, line: wanted.line, depth, pictures,
      furniture: [lines.box, boxes.logo, boxes.handle, boxes.mark].filter(Boolean),
      scaleRight: scaleCorner(signed) === 'br', creditTop: foot,
    });
    return { plan, credit: lines, signed, boxes };
  };
  const full = recapCredit(wanted, providers, named.length ? towns?.attribution : null);
  const known = new Map();
  const depth = (group) => known.get(groupKey(group)) ?? MAX_TILE_ZOOM;
  let laid = lay(depth, full);
  if (hasTile) {
    // the closest grounds first asked how deep they go, then laid out again within it
    for (const { group, view } of [{ group: said, view: laid.plan.view }, ...laid.plan.loupes]) {
      if (view.zoom + 1 < LOOK_FROM || known.has(groupKey(group))) continue;
      known.set(groupKey(group), await groundDepth([view.lon, view.lat], wanted.background, hasTile, signal));
    }
    if ([...known.values()].some((zoom) => zoom < MAX_TILE_ZOOM)) laid = lay(depth, full);
  }
  // no town named, no town credited
  if (named.length && !laid.plan.towns.length && !laid.plan.pointers.length) laid.credit = creditLines(recapCredit(wanted, providers), measure);
  return { ...laid, depth, background: wanted.background, places: said };
}

/** The countries' outlines, loaded with the first map drawn. */
let outlines = null;
const readWorld = () => (outlines ??= import('./plate/world.json').then((module) => module.default ?? module, () => { outlines = null; return null; }));

/**
 * Everything the map of `places` is drawn with, ready at `width` × `height`: laid out, its
 * grounds and its pictures loaded. Answers `{ plan, places, background, world, ground,
 * loupes, pictures, taken, depth, paint, missing, asked }`, `paint(ctx, more)` drawing it on
 * a context of that size, `more` being what `draw.drawPlan` takes for a moment of its
 * animation, and `taken` the boxes of what signs and credits it.
 *
 * - `options`: `mapOptions`'s.
 * - `providers`: `/api/satellite/providers`, for the background's credit; `towns`:
 *   `recapTowns`'s answer.
 * - `loadTile(provider, tile)`: a tile's picture, or leave it out for a plain ground;
 *   `hasTile(provider, tile)`: whether the ground has pixels of its own there.
 * - `loadPicture(place)`: a place's footage, decoded, or null, for a map with its scenes.
 * - `style`, `logo`, `handle`: the analyst's default proof style, logo and handle.
 * - `signal`: stops it at the next tile.
 */
export async function prepareRecapMap(places, options, {
  width = MAP_WIDTH,
  height = MAP_HEIGHT,
  loadTile = null,
  hasTile = null,
  loadPicture = null,
  world = undefined,
  makeCanvas = defaultCanvas,
  signal = undefined,
  ...deps
} = {}) {
  const wanted = mapOptions(options);
  const pictures = new Map();
  if (loadPicture && mapKind(places, wanted) === 'scenes') {
    await Promise.all(places.map(async (place) => {
      const picture = await Promise.resolve(loadPicture(place)).catch(() => null);
      if (picture) pictures.set(place.number, picture);
    }));
  }
  const outline = world === undefined ? await readWorld() : world;
  const laid = await planRecapMap(places, wanted, {
    ...deps, world: outline, pictures, hasTile: loadTile ? hasTile : null, measure: measuring(makeCanvas), signal,
  });
  const { plan, background } = laid;
  const scale = width / MAP_WIDTH;
  const depth = laid.depth(places);
  const main = await drawGround(plan.view, background, width, height, { loadTile, makeCanvas, maxZoom: depth, signal });
  const loupes = [];
  for (const loupe of plan.loupes) {
    loupes.push(await drawGround(loupe.view, background, Math.round(loupe.size.w * scale), Math.round(loupe.size.h * scale), {
      loadTile, makeCanvas, frame: { width: loupe.size.w, height: loupe.size.h }, maxZoom: laid.depth(loupe.group), signal,
    }));
  }
  const whole = {
    background, ground: main.canvas, loupes: loupes.map((one) => one.canvas), pictures, world: outline, credit: laid.credit,
    sign: (on) => drawSigning(on, laid.signed, laid.boxes, { logo: deps.logo, handle: deps.handle ?? '', background }),
  };
  const grounds = [main, ...loupes];
  return {
    ...whole, plan, depth, places: laid.places,
    taken: [laid.credit.box, laid.boxes.logo, laid.boxes.handle, laid.boxes.mark].filter(Boolean),
    paint(ctx, more = {}) {
      ctx.save();
      ctx.scale(scale, height / MAP_HEIGHT);
      drawPlan(ctx, plan, { ...whole, ...more });
      ctx.restore();
    },
    missing: grounds.reduce((sum, one) => sum + one.missing, 0),
    asked: grounds.reduce((sum, one) => sum + one.asked, 0),
  };
}

/** Draw the map of `places` on a canvas of `width` × `height` (the picture's shape), as `prepareRecapMap` takes it. */
export async function drawRecapMap(places, options, { width = MAP_WIDTH, height = MAP_HEIGHT, makeCanvas = defaultCanvas, ...deps } = {}) {
  const { paint, plan, missing, asked } = await prepareRecapMap(places, options, { ...deps, width, height, makeCanvas });
  const canvas = makeCanvas(width, height);
  paint(canvas.getContext('2d'));
  return { canvas, plan, missing, asked };
}

/** A canvas as a picture file, whether the page holds it or not. */
export function encode(canvas, type, quality) {
  if (typeof canvas.convertToBlob === 'function') return canvas.convertToBlob({ type, quality });
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error('the map could not be encoded'))), type, quality),
  );
}

/** The full map as a JPEG under `MAP_MAX_BYTES`, the quality lowered a step at a time. */
export async function buildRecapMap(places, options, deps = {}) {
  const drawn = await drawRecapMap(places, options, { ...deps, width: MAP_WIDTH, height: MAP_HEIGHT });
  let blob = null;
  for (const quality of QUALITIES) {
    blob = await encode(drawn.canvas, MAP_TYPE, quality);
    if (blob.size <= MAP_MAX_BYTES) break;
  }
  return { blob, missing: drawn.missing, asked: drawn.asked };
}

/** The preview's size: small, its ground a dozen tiles or so. */
export const PREVIEW_WIDTH = 480;
export const PREVIEW_HEIGHT = 270;

/** A small map to look at before it is made: a URL to show it, and `revoke()` to let it go. */
export async function recapMapPreview(places, options, deps = {}) {
  const drawn = await drawRecapMap(places, options, { ...deps, width: PREVIEW_WIDTH, height: PREVIEW_HEIGHT });
  const blob = await encode(drawn.canvas, MAP_TYPE, 0.86);
  const url = URL.createObjectURL(blob);
  return { url, missing: drawn.missing, revoke: () => URL.revokeObjectURL(url) };
}
