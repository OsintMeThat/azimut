/**
 * Look closer: the analyst's own eye on the imagery where the engine says a clue should stand.
 *
 * The map lacks what the imagery shows (an antenna in neither OpenStreetMap nor Overture). So for the
 * best places the sheet asks the app where each clue the map could not settle should stand from there
 * (`POST /api/landmarks/closer`, engine/landmarks/closer.py): its wedge between the distances it is
 * looked for at, or its drawing laid at the place's heading and loosened by its give. The analyst looks
 * at the imagery there and answers yes, no, or skips; each answer is a check `{ lat, lon, clue, verdict }`
 * the store keeps and the score counts (yes found, no against).
 *
 * Everything here is pure: which clues to ask at which place and in what order, the keyboard, the
 * answers read back off the store's checks, and where a card's tiles and outline sit on its picture.
 *
 * **From above** (a drone frame found as a map, engine/landmarks/above.py) a card is a place, and the
 * frame itself is laid on the imagery at its pose: each place's `ground` matrix takes the frame's shares
 * to the ground, so the frame is drawn through a fine mesh of triangles (`drawFrame`; one pair when the
 * frame looks straight down and the matrix is affine) onto a canvas whose pixels run with the map's.
 * One answer judges the whole frame there: one check `{ lat, lon, clue: FRAME_CHECK, verdict }` at the
 * place, where the score's own rule (a check settles its clue within 60 m, yes found, no against) reads
 * it as every traced element found or the frame not lying there. A press matches the frame against the
 * imagery too (`/api/landmarks/above/verify`) and says how many points agree.
 */
import { api as http } from '../api.js';
import { capital, clueName, distanceWords } from './explain.js';
import { facingLabel } from '../map/turnRing.js';
import { layAt } from './above/pattern.js';
import { laidAs } from './laid.js';

/** The most cards one look takes (closer.py `CARDS_MAX`). */
export const CARDS_MAX = 60;
/** The most places one look is asked about (closer.py `SPOTS_MAX`). */
export const SPOTS_MAX = 30;
/** How near a check stands to a place to be its answer there, metres: the store's same place (`CHECK_SAME_M`). */
export const CHECK_NEAR_M = 5;
/** The free imagery a card's picture is drawn from: no quota is spent on a sheet of small pictures. */
export const CARD_IMAGERY = 'esri-world-imagery';
/** The share of a card's box left round its outline on the picture. */
export const CARD_PAD = 0.08;
/** The shape of a card's picture, width over height. */
export const CARD_ASPECT = 4 / 3;

const TILE = 256;
const EARTH_M = 6_371_008.8;
const RAD = Math.PI / 180;

/** The route, over the app's fetch wrapper (or a stand-in in tests). */
export function createCloserApi(api = http) {
  return {
    /** Where each clue should stand from each place: `{ cards, left_out, more }`. */
    cards: (body) => api.post('/api/landmarks/closer', body),
    /** A frame from above matched against the imagery at a place: `{ fits, inliers, moved_m, ground, frame }`. */
    verify: (body) => api.post('/api/landmarks/above/verify', body),
  };
}

export const closerApi = createCloserApi();

// -- what to look for, and where ------------------------------------------------------------

/**
 * A clue's state at a place, as the result says it: 'found', 'against', 'unknown' or 'checked'. A
 * result without states reads a clue matched as found and any other as unknown.
 */
export function stateOf(spot, id) {
  const said = (spot?.clues ?? []).find((one) => one?.id === id);
  if (!said) return 'unknown';
  if (['found', 'against', 'unknown', 'checked'].includes(said.state)) return said.state;
  return said.ok ? 'found' : 'unknown';
}

/** The order clues are asked in at a place: what the map could not say first, then what it says against, then what it found. */
const ASKED_FIRST = { unknown: 0, checked: 0, against: 1, found: 2 };

/**
 * The clues to look for at a place, ids in the order they are asked: every clue said seen, those the map
 * could not tell first, then those it says against, then those it found (the map can be wrong either way:
 * confirm, don't just trust it). A clue already checked stays, so its answer can be read and changed.
 *
 * A place opened on given clues (`spot.ids`, a place one clue short asked about the clue it misses) asks
 * those alone, in that order, whatever the map said there: such a place carries no states of its own.
 * An id naming no clue, or a clue said none that way, is left out.
 */
export function cluesToLook(spot, clues = []) {
  if (Array.isArray(spot?.ids)) {
    const known = new Map((clues ?? []).filter((clue) => clue?.id && clue.seen !== false).map((clue) => [clue.id, clue]));
    return [...new Set(spot.ids)].filter((id) => known.has(id));
  }
  return (clues ?? [])
    .map((clue, order) => ({ clue, order, state: stateOf(spot, clue?.id) }))
    .filter(({ clue, state }) => clue?.id && clue.seen !== false && state in ASKED_FIRST)
    .sort((a, b) => ASKED_FIRST[a.state] - ASKED_FIRST[b.state] || a.order - b.order)
    .map(({ clue }) => clue.id);
}

/**
 * A place's number as Results shows it: its own `rank` when it carries one, else its place among `all`
 * (the result's spots) when it is one of them, else its place in the sheet's list.
 */
export function rankOf(spot, index, all = null) {
  if (Number.isInteger(spot?.rank) && spot.rank > 0) return spot.rank;
  const found = (all ?? []).findIndex((one) => one === spot || (one?.lat === spot?.lat && one?.lon === spot?.lon && one?.heading === spot?.heading));
  return found >= 0 ? found + 1 : index + 1;
}

/**
 * What the sheet asks the route: `{ body, asked }`. `body` holds the clues as the score took them and the
 * places, best first, each with the clues to look for there, until `most` cards are asked; `asked` is the
 * index in `spots` of each place sent, the card's `spot` read back through it. A place with nothing to
 * look for, or no heading to look from, is not sent.
 */
export function lookBody(spots = [], clues = [], { most = CARDS_MAX } = {}) {
  const sent = [];
  const asked = [];
  let budget = most;
  for (const [index, spot] of (spots ?? []).entries()) {
    if (budget <= 0 || sent.length >= SPOTS_MAX) break;
    if (!Number.isFinite(spot?.lat) || !Number.isFinite(spot?.lon) || !Number.isFinite(spot?.heading)) continue;
    const ids = cluesToLook(spot, clues).slice(0, budget);
    if (!ids.length) continue;
    sent.push({ lat: spot.lat, lon: spot.lon, heading: spot.heading, ids });
    asked.push(index);
    budget -= ids.length;
  }
  return { body: sent.length ? { clues, spots: sent } : null, asked };
}

/**
 * What the sheet asks the route, one ask or several: a plan drawn from memory is off its own way at each
 * place, so each place asks with the plan as the map has it there (`laidAs`). `[{ body, asked }]`.
 */
export function lookBodies(spots = [], clues = [], { most = CARDS_MAX } = {}) {
  if (!(spots ?? []).some((spot) => spot?.drawn)) {
    const one = lookBody(spots, clues, { most });
    return one.body ? [one] : [];
  }
  const out = [];
  let budget = most;
  for (const [index, spot] of spots.entries()) {
    if (budget <= 0 || out.length >= SPOTS_MAX) break;
    const one = lookBody([spot], laidAs(clues, spot.drawn), { most: budget });
    if (!one.body) continue;
    out.push({ body: one.body, asked: [index] });
    budget -= one.body.spots[0].ids.length;
  }
  return out;
}

/** The route's cards, each with the place it was asked from (`at`, its index in the sheet's spots). */
export function readCards(answer, asked = []) {
  return (answer?.cards ?? [])
    .filter((card) => Number.isInteger(card?.spot) && asked[card.spot] !== undefined && Array.isArray(card.bbox))
    .map((card, index) => ({ ...card, at: asked[card.spot], key: `${asked[card.spot]}:${card.clue}:${index}` }));
}

// -- the answers -----------------------------------------------------------------------------

function metres(a, b) {
  const x = (b.lon - a.lon) * RAD * EARTH_M * Math.cos(((a.lat + b.lat) / 2) * RAD);
  const y = (b.lat - a.lat) * RAD * EARTH_M;
  return Math.hypot(x, y);
}

/** The check an answer makes: `{ lat, lon, clue, verdict }`, a verdict 'yes' or 'no'. */
export function checkOf(spot, clue, verdict) {
  return { lat: spot.lat, lon: spot.lon, clue, verdict };
}

/** The answer kept for a clue at a place: the nearest check of that clue within `CHECK_NEAR_M`, else null.
 * The store keeps one check per clue and place, and takes it back there (`setCheck(spot, clue, null)`). */
export function answerOf(checks = [], spot, clue) {
  let best = null;
  let bestM = CHECK_NEAR_M;
  for (const check of checks ?? []) {
    if (check?.clue !== clue || (check.verdict !== 'yes' && check.verdict !== 'no')) continue;
    const m = metres(spot, check);
    if (m <= bestM) {
      best = check.verdict;
      bestM = m;
    }
  }
  return best;
}

/** How many cards have each answer: `{ yes, no, open }`. */
export function tally(answers = []) {
  const yes = answers.filter((one) => one === 'yes').length;
  const no = answers.filter((one) => one === 'no').length;
  return { yes, no, open: answers.length - yes - no };
}

// -- the keyboard ----------------------------------------------------------------------------

/** What a key does on the sheet: 'yes', 'no', 'skip', 'back', 'blink', 'drawing' or null. Never with a modifier held. */
export function keyAction(event) {
  if (!event || event.ctrlKey || event.metaKey || event.altKey) return null;
  switch (event.key) {
    case 'y':
    case 'Y':
      return 'yes';
    case 'n':
    case 'N':
      return 'no';
    case 'ArrowRight':
      return 'skip';
    case 'ArrowLeft':
      return 'back';
    case 'b':
    case 'B':
      return 'blink';
    case 'd':
    case 'D':
      return 'drawing';
    default:
      return null;
  }
}

/** Fields a key is not typed into: a slider or a box keeps the sheet's keys. */
const NOT_TYPED = new Set(['range', 'checkbox', 'radio', 'button']);

/** Whether a key pressed there is someone typing, which the sheet leaves alone. */
export function typing(target) {
  const tag = target?.tagName;
  if (tag === 'INPUT') return !NOT_TYPED.has(String(target.type ?? '').toLowerCase());
  return Boolean(target?.isContentEditable) || tag === 'TEXTAREA' || tag === 'SELECT';
}

/**
 * The card after an act, from `cursor` among `total`: an answer or a skip moves on (to `total` past the
 * last, where the sheet says it is done), back steps one back.
 */
export function step(cursor, action, total) {
  if (action === 'back') return Math.max(0, Math.min(cursor, total) - 1);
  if (action === 'yes' || action === 'no' || action === 'skip') return Math.min(total, cursor + 1);
  return cursor;
}

/** Where the sheet opens: the first card not answered, else the first. */
export function firstOpen(answers = []) {
  const open = answers.findIndex((one) => one !== 'yes' && one !== 'no');
  return open < 0 ? 0 : open;
}

/** "12 of 25": the card on show among all of them. */
export function progressLine(cursor, total) {
  return total ? `${Math.min(cursor + 1, total)} of ${total}` : '';
}

// -- the words -------------------------------------------------------------------------------

/** The question a card asks: "Do you see the tower in the outline?" */
export function question(card, clues = []) {
  const clue = (clues ?? []).find((one) => one?.id === card?.clue);
  return `Do you see ${clueName(clue, clues)} in the outline?`;
}

/** Where a card looks from: "Spot 3, facing 212° SW · 150 m to 4 km away". */
export function whereLine(card, spot, rank, units = 'metric') {
  const facing = Number.isFinite(spot?.heading) ? `, facing ${facingLabel(spot.heading)}` : '';
  const [near, far] = card?.reach_m ?? [];
  const reach = Number.isFinite(far)
    ? ` · ${near > 0 ? `${distanceWords(near, units)} to ` : 'up to '}${distanceWords(far, units)} away`
    : '';
  return `Spot ${rank}${facing}${reach}`;
}

/** What a done sheet says: "9 yes, 3 no, 13 left open." */
export function doneLine({ yes, no, open }) {
  const parts = [`${yes} yes`, `${no} no`];
  if (open) parts.push(`${open} left open`);
  return `${capital(parts.join(', '))}.`;
}

// -- a card's picture --------------------------------------------------------------------------

/** World pixels of a point at `zoom`, 256-pixel tiles. */
export function worldPixel(lat, lon, zoom) {
  const scale = TILE * 2 ** zoom;
  const clamped = Math.max(-85.0511287798, Math.min(85.0511287798, lat));
  const sin = Math.sin(clamped * RAD);
  return {
    x: ((lon + 180) / 360) * scale,
    y: (0.5 - Math.log((1 + sin) / (1 - sin)) / (4 * Math.PI)) * scale,
  };
}

/**
 * Where everything sits on a card's picture: the card's box at its zoom, padded by `pad` of its size and
 * widened to `aspect`, as `{ width, height, tiles, overlay, outline, shape, eye, ray }` in the picture's own pixels.
 * Each tile `{ key, z, x, y, left, top, size }` is placed in shares of the picture (0 to 1), so a picture
 * of any size lays them; `outline` and `shape` are SVG points; `eye` is the place when it is on the
 * picture, else null; `ray` runs from the place to the outline's middle. `overlay`, given a box
 * `{ south, west, north, east }` (a frame laid from above), is where it sits, in shares like a tile.
 */
export function cardPicture(card, spot, { aspect = CARD_ASPECT, pad = CARD_PAD, overlay = null } = {}) {
  const zoom = Math.round(Number(card?.zoom) || 0);
  const [south, west, north, east] = card.bbox;
  const nw = worldPixel(north, west, zoom);
  const se = worldPixel(south, east, zoom);
  let width = Math.max(1, se.x - nw.x);
  let height = Math.max(1, se.y - nw.y);
  const margin = Math.max(width, height) * pad;
  width += 2 * margin;
  height += 2 * margin;
  if (width / height < aspect) width = height * aspect;
  else height = width / aspect;
  const left = (nw.x + se.x) / 2 - width / 2;
  const top = (nw.y + se.y) / 2 - height / 2;
  const count = 2 ** zoom;
  const tiles = [];
  for (let ty = Math.floor(top / TILE); ty <= Math.floor((top + height) / TILE); ty += 1) {
    if (ty < 0 || ty >= count) continue;
    for (let tx = Math.floor(left / TILE); tx <= Math.floor((left + width) / TILE); tx += 1) {
      const x = ((tx % count) + count) % count;
      tiles.push({ key: `${zoom}/${x}/${ty}/${tx}`, z: zoom, x, y: ty, left: (tx * TILE - left) / width, top: (ty * TILE - top) / height, width: TILE / width, height: TILE / height });
    }
  }
  const at = ([lat, lon]) => {
    const p = worldPixel(lat, lon, zoom);
    return { x: p.x - left, y: p.y - top };
  };
  const points = (list) => (list ?? []).map((p) => at(p)).map(({ x, y }) => `${round(x)},${round(y)}`).join(' ');
  const eyeAt = spot && Number.isFinite(spot.lat) && Number.isFinite(spot.lon) ? at([spot.lat, spot.lon]) : null;
  const eye = eyeAt && eyeAt.x >= 0 && eyeAt.x <= width && eyeAt.y >= 0 && eyeAt.y <= height ? eyeAt : null;
  const middle = Array.isArray(card.centre) ? at(card.centre) : null;
  let laid = null;
  if (overlay) {
    const a = at([overlay.north, overlay.west]);
    const b = at([overlay.south, overlay.east]);
    laid = { left: a.x / width, top: a.y / height, width: (b.x - a.x) / width, height: (b.y - a.y) / height };
  }
  return {
    width: round(width),
    height: round(height),
    tiles,
    overlay: laid,
    outline: points(card.polygon),
    shape: card.shape?.points?.length ? { kind: card.shape.kind, points: points(card.shape.points) } : null,
    eye,
    ray: eyeAt && middle ? { from: eyeAt, to: middle } : null,
  };
}

const round = (value) => Math.round(value * 10) / 10;

/** A tile of the app's tile route (`/api/tiles`), which keeps the imagery's own cache and credit. */
export function tileSrc(provider, { z, x, y }) {
  return `/api/tiles/${encodeURIComponent(provider)}/${z}/${x}/${y}`;
}

/** The map's frame on a card: its box, `{ north, south, east, west }`, as the map fits it. */
export function cardBounds(card) {
  const [south, west, north, east] = card.bbox;
  return { south, west, north, east };
}

// -- from above: the frame laid on the imagery --------------------------------------------------

/** The one check a frame from above is answered with, at its place: the whole frame, not one element. */
export const FRAME_CHECK = 'frame';
/** Cells a side of the mesh an oblique frame is drawn through (one when the frame looks straight down). */
export const MESH_CELLS = 12;
/** The longer side of the frame drawn on the map, pixels. */
export const FRAME_PX = 1600;
/** How much of the frame shows over the imagery until the analyst slides it. */
export const FRAME_OPACITY = 0.75;
/** The zooms a card is read at (closer.py `ZOOM_MIN`, `ZOOM_MAX`), and its box's pixels (`CARD_PX`). */
export const ZOOM_RANGE = [10, 18];
const CARD_PX = 256;

/** The deepest whole zoom at which a box this wide and high fits `CARD_PX` pixels (closer.py `zoom_for`). */
export function zoomFor(lat, widthM, heightM) {
  const span = Math.max(widthM, heightM, 1);
  const perPixel = 156543.03392 * Math.cos(lat * RAD); // metres a pixel at zoom 0
  const want = Math.floor(Math.log2((perPixel * CARD_PX) / span));
  return Math.min(ZOOM_RANGE[1], Math.max(ZOOM_RANGE[0], want));
}

const finiteRow = (row) => Array.isArray(row) && row.length === 3 && row.every(Number.isFinite);

/** Whether a place found from above carries a pose to lay its frame by. */
export function hasPose(spot) {
  return (
    Number.isFinite(spot?.lat) &&
    Number.isFinite(spot?.lon) &&
    Array.isArray(spot?.ground) &&
    spot.ground.length === 3 &&
    spot.ground.every(finiteRow) &&
    Array.isArray(spot?.frame_uv) &&
    spot.frame_uv.length === 4
  );
}

/** Whether a pose's matrix is affine (a frame looking straight down): its mesh is then exact with one cell. */
export const isAffine = (ground) => Math.abs(ground[2][0]) < 1e-12 && Math.abs(ground[2][1]) < 1e-12;

/**
 * The frame's mesh laid on the ground: `cells` a side over its laid quad (`frame_uv`, corners top left,
 * top right, bottom right, bottom left), each vertex `{ uv, at }`, `at` its `{ lat, lon }` or null past
 * the horizon; `size` vertices a side.
 */
export function frameMesh(spot, cells = isAffine(spot.ground) ? 1 : MESH_CELLS) {
  const [tl, tr, br, bl] = spot.frame_uv;
  const points = [];
  for (let j = 0; j <= cells; j += 1) {
    const t = j / cells;
    for (let i = 0; i <= cells; i += 1) {
      const s = i / cells;
      const u = (1 - t) * ((1 - s) * tl[0] + s * tr[0]) + t * ((1 - s) * bl[0] + s * br[0]);
      const v = (1 - t) * ((1 - s) * tl[1] + s * tr[1]) + t * ((1 - s) * bl[1] + s * br[1]);
      points.push({ uv: [u, v], at: layAt(spot, [u, v]) });
    }
  }
  return { size: cells + 1, points };
}

/** The box `{ south, west, north, east }` a frame lands in at a place, or null when it does not land. */
export function frameBounds(spot, mesh = frameMesh(spot)) {
  const at = mesh.points.map((p) => p.at).filter(Boolean);
  if (!at.length) return null;
  const lats = at.map((p) => p.lat);
  const lons = at.map((p) => p.lon);
  return { south: Math.min(...lats), west: Math.min(...lons), north: Math.max(...lats), east: Math.max(...lons) };
}

function cornersOf(spot) {
  return spot.frame_uv.map((uv) => layAt(spot, uv)).filter(Boolean).map(({ lat, lon }) => [lat, lon]);
}

/**
 * The cards from above: one a place, in the order given, its outline the laid frame, at most `most`.
 * A place without a pose is left out.
 */
export function aboveCards(spots = [], { most = CARDS_MAX } = {}) {
  const out = [];
  for (const [index, spot] of (spots ?? []).entries()) {
    if (out.length >= most) break;
    if (!hasPose(spot)) continue;
    const box = frameBounds(spot);
    if (!box) continue;
    // the laid frame's corners, top left first, as the search gave them, else as the pose lays them
    const polygon = Array.isArray(spot.frame) && spot.frame.length === 4 ? spot.frame : cornersOf(spot);
    const middle = (box.south + box.north) / 2;
    const wide = metres({ lat: middle, lon: box.west }, { lat: middle, lon: box.east });
    const high = metres({ lat: box.south, lon: box.west }, { lat: box.north, lon: box.west });
    out.push({
      spot: index,
      at: index,
      key: `above:${index}`,
      clue: FRAME_CHECK,
      above: true,
      polygon,
      centre: [(box.south + box.north) / 2, (box.west + box.east) / 2],
      bbox: [box.south, box.west, box.north, box.east],
      zoom: zoomFor((box.south + box.north) / 2, wide, high),
      shape: null,
    });
  }
  return out;
}

/** The affine `[a, b, c, d, e, f]` (canvas `setTransform`) taking three points onto three others, or null. */
export function affineOf([s0, s1, s2], [d0, d1, d2]) {
  const det = (s1[0] - s0[0]) * (s2[1] - s0[1]) - (s2[0] - s0[0]) * (s1[1] - s0[1]);
  if (Math.abs(det) < 1e-12) return null;
  const solve = (k) => {
    const p = ((d1[k] - d0[k]) * (s2[1] - s0[1]) - (d2[k] - d0[k]) * (s1[1] - s0[1])) / det;
    const q = ((s1[0] - s0[0]) * (d2[k] - d0[k]) - (s2[0] - s0[0]) * (d1[k] - d0[k])) / det;
    return [p, q, d0[k] - p * s0[0] - q * s0[1]];
  };
  const [a, c, e] = solve(0);
  const [b, d, f] = solve(1);
  return [a, b, c, d, e, f];
}

/**
 * The frame laid at a place, drawn onto `canvas`, whose pixels cover `bounds` (the frame's box unless
 * said) and run with the map's (Web Mercator). Each mesh cell is two triangles, each drawn by the affine
 * that takes its corners on the frame to theirs on the canvas, clipped a hair wide so no seam shows.
 * False when there is nothing to draw on or with.
 */
export function drawFrame(canvas, image, spot, { mesh = null, bounds = null } = {}) {
  const ctx = canvas?.getContext?.('2d');
  const iw = image?.naturalWidth || image?.width;
  const ih = image?.naturalHeight || image?.height;
  if (!ctx || !(iw > 0) || !(ih > 0) || !hasPose(spot)) return false;
  const laid = mesh ?? frameMesh(spot);
  const box = bounds ?? frameBounds(spot, laid);
  if (!box) return false;
  const nw = worldPixel(box.north, box.west, 20);
  const se = worldPixel(box.south, box.east, 20);
  const sx = canvas.width / Math.max(se.x - nw.x, 1e-9);
  const sy = canvas.height / Math.max(se.y - nw.y, 1e-9);
  const onCanvas = (at) => {
    const p = worldPixel(at.lat, at.lon, 20);
    return [(p.x - nw.x) * sx, (p.y - nw.y) * sy];
  };
  const { size, points } = laid;
  const src = points.map((p) => [p.uv[0] * iw, p.uv[1] * ih]);
  const dst = points.map((p) => (p.at ? onCanvas(p.at) : null));
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  for (let j = 0; j + 1 < size; j += 1) {
    for (let i = 0; i + 1 < size; i += 1) {
      const a = j * size + i;
      const cell = [a, a + 1, a + size + 1, a + size];
      for (const tri of [[cell[0], cell[1], cell[2]], [cell[0], cell[2], cell[3]]]) {
        if (tri.some((k) => !dst[k])) continue;
        drawTriangle(ctx, image, iw, ih, tri.map((k) => src[k]), tri.map((k) => dst[k]));
      }
    }
  }
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  return true;
}

function drawTriangle(ctx, image, iw, ih, src, dst) {
  const m = affineOf(src, dst);
  if (!m) return;
  const cx = (dst[0][0] + dst[1][0] + dst[2][0]) / 3;
  const cy = (dst[0][1] + dst[1][1] + dst[2][1]) / 3;
  const grown = dst.map(([x, y]) => [x + Math.sign(x - cx) * 0.6, y + Math.sign(y - cy) * 0.6]);
  ctx.save();
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.beginPath();
  ctx.moveTo(grown[0][0], grown[0][1]);
  ctx.lineTo(grown[1][0], grown[1][1]);
  ctx.lineTo(grown[2][0], grown[2][1]);
  ctx.closePath();
  ctx.clip();
  ctx.setTransform(m[0], m[1], m[2], m[3], m[4], m[5]);
  const x0 = Math.max(0, Math.floor(Math.min(...src.map((p) => p[0]))) - 1);
  const y0 = Math.max(0, Math.floor(Math.min(...src.map((p) => p[1]))) - 1);
  const x1 = Math.min(iw, Math.ceil(Math.max(...src.map((p) => p[0]))) + 1);
  const y1 = Math.min(ih, Math.ceil(Math.max(...src.map((p) => p[1]))) + 1);
  if (x1 > x0 && y1 > y0) ctx.drawImage(image, x0, y0, x1 - x0, y1 - y0, x0, y0, x1 - x0, y1 - y0);
  ctx.restore();
}

/** The pixels a frame's canvas takes for a box at most `longest` a side, its shape the box's on the map. */
export function canvasSize(bounds, longest = FRAME_PX) {
  const nw = worldPixel(bounds.north, bounds.west, 20);
  const se = worldPixel(bounds.south, bounds.east, 20);
  const w = Math.max(se.x - nw.x, 1e-9);
  const h = Math.max(se.y - nw.y, 1e-9);
  const k = longest / Math.max(w, h);
  return { width: Math.max(1, Math.round(w * k)), height: Math.max(1, Math.round(h * k)) };
}

/**
 * The frame on a map: one image laid over the box it fills, under the shapes the surfaces draw, its
 * opacity and its blink the analyst's. `show(url, bounds)`, `opacity(share)`, `visible(on)`, `destroy()`.
 */
export function frameLayer(engine, { id = 'landmarks-frame' } = {}) {
  const map = engine?.impl;
  let made = false;
  let alpha = FRAME_OPACITY;
  let on = true;
  const under = () => (map.getStyle?.()?.layers ?? []).find((layer) => String(layer.id).startsWith('sfc-'))?.id;
  const corners = ({ south, west, north, east }) => [
    [west, north],
    [east, north],
    [east, south],
    [west, south],
  ];
  return {
    show(url, bounds) {
      if (!map || !url || !bounds) return false;
      const coordinates = corners(bounds);
      const source = made ? map.getSource?.(id) : null;
      if (source?.updateImage) source.updateImage({ url, coordinates });
      else {
        if (map.getLayer?.(id)) map.removeLayer(id);
        if (map.getSource?.(id)) map.removeSource(id);
        map.addSource(id, { type: 'image', url, coordinates });
        map.addLayer({ id, type: 'raster', source: id, paint: { 'raster-opacity': alpha, 'raster-fade-duration': 0 } }, under());
        made = true;
      }
      map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
      return true;
    },
    opacity(share) {
      alpha = Math.max(0, Math.min(1, Number(share) || 0));
      if (made && map.getLayer?.(id)) map.setPaintProperty(id, 'raster-opacity', alpha);
    },
    visible(shown) {
      on = Boolean(shown);
      if (made && map.getLayer?.(id)) map.setLayoutProperty(id, 'visibility', on ? 'visible' : 'none');
    },
    destroy() {
      if (!map || !made) return;
      try {
        if (map.getLayer?.(id)) map.removeLayer(id);
        if (map.getSource?.(id)) map.removeSource(id);
      } catch {
        /* the map went first */
      }
      made = false;
    },
  };
}

/** The question a card from above asks. */
export const ABOVE_QUESTION = 'Does the frame fit the imagery here?';

/** Where a frame lies: "Spot 3 · top faces 212° SW · about 85 m up · 5 of 7 found". */
export function aboveWhere(spot, rank, units = 'metric') {
  const parts = [`Spot ${rank}`];
  if (Number.isFinite(spot?.turn)) parts.push(`top faces ${facingLabel(spot.turn)}`);
  if (Number.isFinite(spot?.height_m) && spot.height_m > 0) parts.push(`about ${distanceWords(spot.height_m, units)} up`);
  if (Number.isFinite(spot?.found) && Number.isFinite(spot?.of)) parts.push(`${spot.found} of ${spot.of} found`);
  return parts.join(' · ');
}

/** What a match against the imagery said, in a line; '' before one. */
export function matchLine(match) {
  if (!match) return '';
  if (match.error) return match.error;
  if (match.asking) return 'Matching the frame against the imagery…';
  const answer = match.answer;
  if (!answer) return '';
  const points = `${answer.inliers} matching ${answer.inliers === 1 ? 'point' : 'points'}`;
  if (!answer.fits) return `Doesn't fit the imagery (${points}).`;
  const moved = Number.isFinite(answer.moved_m) && answer.moved_m >= 1 ? `, ${Math.round(answer.moved_m)} m off` : '';
  return `Fits the imagery: ${points}${moved}.`;
}

/**
 * What a match asks the app: the case, the picture (a video at its moment) and the place's pose; null
 * when the picture is not a file of the case, which is the only kind the app can read.
 */
export function verifyBody(caseId, picture, spot) {
  if (!caseId || !picture?.path || !hasPose(spot)) return null;
  const time = picture.kind === 'video' ? Math.max(0, Number(picture.at ?? picture.time) || 0) : null;
  return {
    case: caseId,
    picture: picture.path,
    ...(time === null ? {} : { time }),
    spot: { lat: spot.lat, lon: spot.lon, ground: spot.ground, frame_uv: spot.frame_uv },
  };
}
