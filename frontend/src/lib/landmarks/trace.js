/**
 * Tracing assist: the app reads the picture itself (api/landmarks_trace.py, OpenCV on the analyst's own
 * machine, nothing sent anywhere) and hands back a suggestion the drawing tools keep or drop.
 *
 * - `snapLine`: a stroke laid on the edge it follows (the magnet). The stroke as drawn comes back beside
 *   it as `raw`, so an undo, or Alt held while drawing (`magnetic`), keeps the hand's own line.
 * - `wand`: a click inside a field or on a roof turned into its outline, within a colour tolerance.
 * - `cut`: the thing a rough box or loop holds, cut from its background.
 * - `horizon`: the horizon from the edges converging on it (a road's two sides), in the sketch's terms
 *   (`{ v, roll, give }`, sketch/ground.js), with the segments it was read from.
 * - `tracks`: seen from above, the centre lines of light tracks, as lines to accept.
 * - `find`: seen from above, everything the frame shows (roads and tracks, water, buildings, trees, fields)
 *   as the elements the search takes (`{ found: [{ kind, shape, width? }], by, counts, reader }`), read by
 *   the frame reader when it is on this machine (`reader`, downloaded on a press), else by colour.
 *
 * Points are `[u, v]` shares of the frame (v down), as the photo pane draws them. Every answer is
 * `{ shape, suggestions?, says? }`: `shape` null when the app found nothing, and `says` why in a line the
 * pane can show. A picture only this browser reads (no case path) cannot be traced, and says so.
 */
import { api as http } from '../api.js';
import { lineShape, tidyLine } from './sketch/line.js';
import { cleanPoints } from './sketch/plane.js';

/** The most points a stroke or a region takes (engine/landmarks/trace.py `STROKE_MAX`). */
export const STROKE_MAX = 500;
/** The wand's tolerance, grey levels either way of the clicked colour (engine `TOLERANCE`). */
export const TOLERANCE = { min: 1, max: 128, standard: 24 };
/** How long the wand and the cut wait for the slider or the box to settle before asking, milliseconds. */
export const WAIT_MS = 150;
/** Answers kept for the ops that read the whole frame the same way each time. */
const KEPT_MAX = 8;

/** What a trace says when the picture is not a case file. */
export const NOT_A_CASE_FILE = 'Only a picture in the case can be traced: add it to the case first.';

const clamp01 = (n) => Math.min(1, Math.max(0, n));

/** Bends a line drawn on the photo must keep through the magnet: at least this many, as tidied. */
const BENDS_WORTH = 2;

/** The hand's shiver on the photo, a share of its height: about three pixels of a 1080-row frame. */
const PHOTO_SHIVER = 0.003;

/** The bends a line drawn on the photo holds, its shiver smoothed away, in the photo's own proportions (sketch `lineShape`). */
export function photoBends(points, aspect = 16 / 9) {
  const drawn = cleanPoints(points).map(([u, v]) => [u * aspect, v]);
  return lineShape(tidyLine(drawn, { tolerance: PHOTO_SHIVER })?.points ?? drawn)?.bends?.length ?? 0;
}

/**
 * Whether the magnet may lay a line on the picture's edges: not when the hand drew bends (a zigzag, a
 * winding track) the snapped line would straighten, since the bends are what the line says.
 */
export function snapKeepsBends(raw, snapped, aspect = 16 / 9) {
  const drawn = photoBends(raw, aspect);
  return drawn < BENDS_WORTH || photoBends(snapped, aspect) * 2 > drawn;
}

// -- everything a frame from above shows ------------------------------------------------------------------

/** A drone's usual lens when none is said, degrees across (engine/landmarks/above.py `DEFAULT_HFOV_DEG`). */
const DRONE_HFOV = 70;

/**
 * What a frame seen straight down measures across on the ground, metres, from what the analyst said of
 * the search from above (`{ view, scale, height_m, lens, frame }`): its metres per pixel, or the drone's
 * height and its lens (a drone's usual when unsaid). Null when nothing is said, or the frame is oblique.
 */
export function acrossOf(pattern) {
  const width = Number(pattern?.frame?.width);
  if (!(width > 0) || (pattern?.view ?? 'nadir') !== 'nadir') return null;
  const scale = pattern.scale;
  if (scale?.metres_per_px_min > 0 && scale?.metres_per_px_max > 0) return Math.sqrt(scale.metres_per_px_min * scale.metres_per_px_max) * width;
  const [low, high] = Array.isArray(pattern.height_m) ? pattern.height_m.map(Number) : [];
  if (!(low > 0 && high > 0)) return null;
  const lens = pattern.lens ?? {};
  const across = lens.hfov_deg > 0 ? lens.hfov_deg : lens.focal35_mm > 0 ? (2 * Math.atan(18 / lens.focal35_mm) * 180) / Math.PI : DRONE_HFOV;
  return 2 * Math.sqrt(low * high) * Math.tan((across * Math.PI) / 360);
}

/** What each thing found is called, one and many (engine/landmarks/frameread.py `CAPS`). */
const FOUND_WORDS = {
  paved: ['road', 'roads'],
  track: ['track', 'tracks'],
  building: ['building', 'buildings'],
  water: ['water', 'waters'],
  trees: ['wood', 'woods'],
  field: ['field', 'fields'],
};

/** What a reading found, in a line: "Found 2 roads, 1 track and 6 buildings: keep, fix or delete each." */
export function foundText(said, added = null) {
  const counts = said?.counts ?? {};
  const parts = Object.entries(FOUND_WORDS)
    .filter(([what]) => counts[what] > 0)
    .map(([what, [one, many]]) => `${counts[what]} ${counts[what] === 1 ? one : many}`);
  const total = Object.values(counts).reduce((sum, n) => sum + (Number(n) || 0), 0);
  if (!parts.length) return said?.says ?? 'Nothing clear enough to trace was found.';
  const list = parts.length > 1 ? `${parts.slice(0, -1).join(', ')} and ${parts.at(-1)}` : parts[0];
  const room = added !== null && added < total ? ` Only ${added} fit beside your own traces.` : '';
  const how = said?.reader_failed
    ? ' The frame reader failed on this frame, so it was read by colour.'
    : said?.by === 'colour'
      ? ' By colour only: the frame reader also finds buildings, tracks and water.'
      : '';
  return `Found ${list}: keep, fix or delete each.${room}${how}`;
}

/** The frame reader as the pane offers it: what it is, where it comes from, and that it is free. */
export const readerTitle = (reader) =>
  `Downloads IGN's land-cover model once from Hugging Face, ${reader?.megabytes ?? 98} MB, free (Etalab licence). It reads buildings and water too.`;

/** Whether a press should offer the reader: read by colour, and the reader neither here nor on its way. */
export const offersReader = (said, reader) => said?.by === 'colour' && ['none', 'failed'].includes(reader?.state);

/** A download under way, in a line: "Downloading the frame reader… 45%". */
export function readerProgress(reader) {
  const { bytes = 0, total = 0 } = reader?.progress ?? {};
  return total > 0 ? `Downloading the frame reader… ${Math.min(100, Math.round((bytes / total) * 100))}%` : 'Downloading the frame reader…';
}

/** Whether the magnet pulls this stroke: switched on, and Alt not held. */
export const magnetic = (on, event) => Boolean(on) && !event?.altKey;

/**
 * What the route needs of the picture: the case, the file's path in it, and a video's moment to the
 * millisecond. Null for a file only this browser reads.
 */
export function traceTarget(caseId, picture) {
  if (!caseId || !picture?.path) return null;
  const target = { case: caseId, picture: picture.path };
  if (picture.kind === 'video') target.time = Math.max(0, Math.round((Number(picture.at) || 0) * 1000) / 1000);
  return target;
}

/** A point as the route takes it, `[u, v]` inside the frame, from a pair or `{ u, v }`; null when not one. */
export function cleanPoint(point) {
  const [u, v] = Array.isArray(point) ? [Number(point[0]), Number(point[1])] : [Number(point?.u), Number(point?.v)];
  return Number.isFinite(u) && Number.isFinite(v) ? [clamp01(u), clamp01(v)] : null;
}

/** Points as the route takes them: finite, inside the frame, `max` at most, kept evenly with both ends. */
export function cleanStroke(points, max = STROKE_MAX) {
  const clean = (points ?? []).map(cleanPoint).filter(Boolean);
  if (clean.length <= max) return clean;
  return Array.from({ length: max }, (_, k) => clean[Math.round((k * (clean.length - 1)) / (max - 1))]);
}

/** A box `[u0, v0, u1, v1]` from two opposite corners either way round, or null. */
export function cleanBox(box) {
  if (!Array.isArray(box) || box.length !== 4) return null;
  const [u0, v0, u1, v1] = box.map(Number);
  if (![u0, v0, u1, v1].every(Number.isFinite)) return null;
  return [clamp01(Math.min(u0, u1)), clamp01(Math.min(v0, v1)), clamp01(Math.max(u0, u1)), clamp01(Math.max(v0, v1))];
}

/** `{ box }` or `{ region }` for the ops that may be kept to part of the frame; empty for all of it. */
function area({ box = null, region = null } = {}) {
  const ring = cleanStroke(region);
  if (ring.length >= 3) return { region: ring };
  const cleaned = cleanBox(box);
  return cleaned ? { box: cleaned } : {};
}

const failed = (error) => ({ shape: null, says: error?.message || 'The app could not trace this.', failed: true });

/**
 * The tracing calls over the app's fetch wrapper (or a stand-in in tests). Each resolves to the route's
 * answer, never throws (a failure is `{ shape: null, says, failed: true }`); the wand and the cut wait
 * `wait` ms and resolve null when a newer ask of theirs replaced them; the horizon and tracks are kept
 * per picture and area, since the same frame always answers the same.
 */
export function createTracer({ api = http, wait = WAIT_MS } = {}) {
  const kept = new Map();
  const pending = new Map();

  const ask = (target, body) => (target ? api.post('/api/landmarks/trace', { ...target, ...body }).catch(failed) : Promise.resolve({ shape: null, says: NOT_A_CASE_FILE }));

  /** The newest ask in a lane, after `wait` ms of quiet; the one it replaced resolves null. */
  function settled(lane, target, body) {
    const before = pending.get(lane);
    if (before) {
      clearTimeout(before.timer);
      before.resolve(null);
    }
    return new Promise((resolve) => {
      const timer = setTimeout(() => {
        pending.delete(lane);
        ask(target, body).then(resolve);
      }, wait);
      pending.set(lane, { timer, resolve });
    });
  }

  /** One answer per picture and area, the oldest let go past `KEPT_MAX`; a failure is not kept. */
  function once(target, body) {
    const key = JSON.stringify([target, body]);
    if (kept.has(key)) return kept.get(key);
    const answer = ask(target, body).then((said) => {
      if (said?.failed) kept.delete(key);
      return said;
    });
    if (target) {
      kept.set(key, answer);
      if (kept.size > KEPT_MAX) kept.delete(kept.keys().next().value);
    }
    return answer;
  }

  return {
    /**
     * A stroke laid on the edge it follows: `{ shape, raw, says? }`, `raw` the stroke as sent (an outline
     * `closed`, its ring, the shape then a polygon), for an undo to go back to.
     */
    async snapLine(target, stroke, { closed = false } = {}) {
      const points = cleanStroke(stroke, closed ? STROKE_MAX - 1 : STROKE_MAX);
      const raw = { kind: closed ? 'polygon' : 'line', points };
      if (points.length < 2) return { shape: null, raw, says: 'Too short to snap: draw it longer.' };
      const said = await ask(target, { op: 'snap', stroke: closed ? [...points, points[0]] : points });
      if (!said?.shape || !closed) return { ...said, raw };
      const ring = said.shape.points.slice();
      const [first, last] = [ring[0], ring.at(-1)];
      if (ring.length > 3 && Math.hypot(first[0] - last[0], first[1] - last[1]) < 1e-3) ring.pop();
      return { ...said, shape: { kind: 'polygon', points: ring }, raw };
    },
    /** The region round a click within `tolerance` of its colour, as an outline. */
    wand(target, point, tolerance = TOLERANCE.standard) {
      const at = cleanPoint(point);
      if (!at) return Promise.resolve({ shape: null, says: 'Click inside the thing to outline.' });
      const level = Math.min(TOLERANCE.max, Math.max(TOLERANCE.min, Number(tolerance) || TOLERANCE.standard));
      return settled('wand', target, { op: 'wand', point: at, tolerance: level });
    },
    /** The thing a box (`[u0, v0, u1, v1]`) or a loop drawn round it holds, as an outline. */
    cut(target, { box = null, stroke = null } = {}) {
      const loop = cleanStroke(stroke);
      const cleaned = cleanBox(box);
      if (loop.length < 3 && !cleaned) return Promise.resolve({ shape: null, says: 'Draw round the thing first.' });
      return settled('cut', target, loop.length >= 3 ? { op: 'cut', stroke: loop } : { op: 'cut', box: cleaned });
    },
    /** The horizon from converging edges, in a box or a region drawn round a road when one is given. */
    horizon: (target, where) => once(target, { op: 'horizon', ...area(where) }),
    /** Light tracks' centre lines seen from above, in a box or a region when one is given. */
    tracks: (target, where) => once(target, { op: 'tracks', ...area(where) }),
    /**
     * Everything the frame shows seen from above, `acrossM` what it measures across on the ground when
     * known. Asked afresh each time: the reader may have come in between.
     */
    find(target, { acrossM = null } = {}) {
      const across = Number(acrossM);
      return ask(target, { op: 'find', ...(Number.isFinite(across) && across > 0 && across <= 100000 ? { across_m: across } : {}) });
    },
    /** The frame reader: how it stands (`get`), downloaded on a press (`download`), stopped (`stop`). */
    reader: {
      get: () => api.get('/api/landmarks/reader').catch(failed),
      download: () => api.post('/api/landmarks/reader', {}).catch(failed),
      stop: () => api.post('/api/landmarks/reader/cancel', {}).catch(failed),
    },
    /** Stops what waits to be asked (the pane closing): each resolves null. */
    cancel() {
      for (const { timer, resolve } of pending.values()) {
        clearTimeout(timer);
        resolve(null);
      }
      pending.clear();
    },
  };
}
