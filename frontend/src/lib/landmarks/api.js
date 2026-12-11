/**
 * The app's Landmarks routes (api/landmarks.py), and the shapes they take.
 *
 * Estimating an area's data is free: the app counts tiles and reads its cache, no network. Loading it
 * is the analyst's press, and the one call here that reaches the network through the app. Scoring
 * reads what was loaded, so a clue edited is scored again in about a second.
 */
import { api as http } from '../api.js';

const base = (caseId) => `/api/cases/${encodeURIComponent(caseId)}/landmarks`;

/** An area as the routes take it, `[lat, lon]` corners to a millionth, from `{ lat, lon }` or pairs. */
export function areaJson(area) {
  const pairs = (area ?? []).map((p) => (Array.isArray(p) ? [Number(p[0]), Number(p[1])] : [Number(p?.lat), Number(p?.lon)]));
  return pairs.filter(([lat, lon]) => Number.isFinite(lat) && Number.isFinite(lon)).map(([lat, lon]) => [Math.round(lat * 1e6) / 1e6, Math.round(lon * 1e6) / 1e6]);
}

/** An area kept as pairs, drawn as the map takes it, `{ lat, lon }`. */
export function areaPoints(area) {
  return areaJson(area).map(([lat, lon]) => ({ lat, lon }));
}

/** The area's limits (api/landmarks.py): its corners, its least ground, its widest reach either way. */
export const AREA_CORNERS_MAX = 100;
export const AREA_MIN_M2 = 1e4;
export const AREA_SPAN_MAX_M = 120_000;
const EARTH_M_PER_DEGREE = (Math.PI / 180) * 6_371_008.8;

/** Why the routes would refuse an area, in plain words, or '' when they take it. */
export function areaProblem(area) {
  const pairs = areaJson(area);
  if (pairs.length < 3) return 'Draw at least three corners';
  if (pairs.length > AREA_CORNERS_MAX) return `Keep the area to ${AREA_CORNERS_MAX} corners`;
  const lats = pairs.map(([lat]) => lat);
  const lons = pairs.map(([, lon]) => lon);
  const lat0 = (Math.min(...lats) + Math.max(...lats)) / 2;
  const lon0 = (Math.min(...lons) + Math.max(...lons)) / 2;
  // laid flat about its middle, as the app lays it (engine/landmarks/grid.py `local`)
  const xy = pairs.map(([lat, lon]) => [(lon - lon0) * EARTH_M_PER_DEGREE * Math.cos((lat0 * Math.PI) / 180), (lat - lat0) * EARTH_M_PER_DEGREE]);
  const xs = xy.map(([x]) => x);
  const ys = xy.map(([, y]) => y);
  if (Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys)) > AREA_SPAN_MAX_M) {
    return `The area is too wide: keep it within ${AREA_SPAN_MAX_M / 1000} km either way`;
  }
  const m2 = Math.abs(xy.reduce((sum, [x, y], i) => sum + x * xy.at(i - 1)[1] - xy.at(i - 1)[0] * y, 0)) / 2;
  if (m2 < AREA_MIN_M2) return 'The area is too small: draw one of a hectare at least';
  return '';
}

/** The states a loading is in (engine/landmarks/data.py `status`): running until it ends in one of the others. */
export const LOADED = new Set(['done']);
export const FAILED = new Set(['failed']);
export const STOPPED = new Set(['cancelled']);
export const loadingEnded = (state) => LOADED.has(state) || FAILED.has(state) || STOPPED.has(state);

/** Two significant figures: a distance moved a little reaches as far as it did. */
const coarse = (n) => (Number.isFinite(n) && n > 0 ? Number(n.toPrecision(2)) : 0);

/**
 * What of the data's needs (`{ clues }`, `{ pattern }`, `{ kinds, elements }` or `{ kinds }`) moves what an
 * area loads: each clue's kind, what it is named by, its band and how far it reaches (coarsely: its
 * distance, or its drawing's farthest point), a pattern's things and its radius, the kinds and names of the
 * elements traced from above, or the kinds. A clue nudged weighs nothing again.
 */
export function needsSignature(needs = {}) {
  // the kinds the layers list shows beside the clues or a pattern's things: they move the load too
  const shown = (needs.clues || needs.pattern) && needs.kinds?.length ? { shown: [...needs.kinds].sort() } : null;
  if (needs.clues) {
    // the camera they were laid with moves how far the map is read: a lens or a height let searched, or said
    const camera = needs.laid_with
      ? [needs.laid_with.search_lens, needs.laid_with.search_height, coarse(needs.laid_with.fov_deg), coarse(needs.laid_with.eye_height_m), needs.laid_with.eye]
      : null;
    const clues = needs.clues
      .map((clue) => [
        clue.kind,
        clue.tag ?? clue.filter ?? clue.query ?? '',
        clue.band ?? '',
        coarse(clue.distance_m),
        coarse(Math.max(0, ...(clue.shape?.points ?? []).map(([x, y]) => Math.hypot(x, y)))),
      ])
      .sort((a, b) => JSON.stringify(a).localeCompare(JSON.stringify(b)));
    return camera || shown ? { clues, ...(camera ? { camera } : {}), ...shown } : clues;
  }
  if (needs.pattern) {
    return {
      items: needs.pattern.items.map((item) => [item.kind, item.tag ?? item.filter ?? item.query ?? '']).sort(),
      radius: coarse(needs.pattern.radius_m),
      pairs: (needs.pattern.pairs ?? []).map((pair) => coarse(pair.within_m ?? pair.beyond_m)),
      ...shown,
    };
  }
  // from above, the elements traced: their kinds and what names them, never where they lie
  if (needs.elements) {
    return { kinds: [...(needs.kinds ?? [])].sort(), elements: needs.elements.map((one) => [one.kind, one.tag ?? one.filter ?? one.query ?? '']).sort() };
  }
  return { kinds: [...(needs.kinds ?? [])].sort() };
}

/**
 * The part of the area the map shows as the routes read it, `south,west,north,east`, or null for a view that
 * is no box (`{ south, west, north, east }` in degrees, a turned map's enclosing box).
 */
export function viewParam(view) {
  const box = cleanView(view);
  return box ? [box.south, box.west, box.north, box.east].map((v) => String(Math.round(v * 1e6) / 1e6)).join(',') : null;
}

/** A view kept on the earth: south under north and west of east, clamped to the poles and the date line; null when it is no box. */
export function cleanView(view) {
  const [south, west, north, east] = [view?.south, view?.west, view?.north, view?.east].map(Number);
  if (![south, west, north, east].every(Number.isFinite)) return null;
  const box = { south: Math.max(-90, south), west: Math.max(-180, west), north: Math.min(90, north), east: Math.min(180, east) };
  return box.south < box.north && box.west < box.east ? box : null;
}

/** The routes, over the app's fetch wrapper (or a stand-in in tests). */
export function createLandmarksApi(api = http) {
  return {
    /**
     * How much an area's data weighs for what is asked of it (`needs`: the clues, a pattern, or kinds with
     * the elements traced from above, the kinds, tags and reach read off them on the app's side), and how
     * much is cached: `{ tiles, cached,
     * megabytes, too_big, reason, sources, res_m, reach_m, detail_m, detail_zoom, lost, lacks }`, `lacks`
     * what the area loaded as `prepared` lacks for them. No network.
     */
    estimate: (area, needs = {}, prepared = null) => api.post('/api/landmarks/estimate', { area: areaJson(area), ...needs, ...(prepared ? { prepared } : {}) }),
    /** Starts loading an area's data for what is asked of it: `{ id, state, tiles, done, megabytes, missing }`, the same id when loaded already. */
    prepare: (area, needs = {}) => api.post('/api/landmarks/prepare', { area: areaJson(area), ...needs }),
    /** How the loading goes. */
    status: (id) => api.get(`/api/landmarks/prepare/${encodeURIComponent(id)}`),
    /** Stops it. */
    cancel: (id) => api.post(`/api/landmarks/prepare/${encodeURIComponent(id)}/cancel`, {}),
    /** Stops every Overpass query running, those inside a score or a pattern search included: `{ stopped }`. */
    cancelQueries: () => api.post('/api/landmarks/overpass/cancel', { run: 'all' }),
    /** Scores the clues over a loaded area: the Result JSON. */
    score: (body) => api.post('/api/landmarks/score', body),
    /** Searches a frame seen from above over a loaded area (`{ prepared, area, pattern }`): the above Result, its `view` said. */
    above: (body) => api.post('/api/landmarks/above', body),
    /** Reads the frame from above where the analyst clicked on the heat (the search's body and `{ lat, lon }`): one spot, `here` the point. */
    aboveAt: (body) => api.post('/api/landmarks/above/at', body),
    /** Searches a loaded area for things that stand together (`{ prepared, area, items, radius_m, pairs? }`): a Result as a score's. */
    pattern: (body) => api.post('/api/landmarks/pattern', body),
    /** What a case picture's file says for a search from above (a drone's original): `{ suggest, … }`, `{}` when nothing. No network. */
    aboveMeta: (caseId, path) => api.get(`/api/landmarks/above/meta?case=${encodeURIComponent(caseId)}&picture=${encodeURIComponent(path)}`),
    /**
     * Every feature of a kind (`{ kind }`) or a tag (`{ tag }`) the loaded area holds, as GeoJSON with how
     * many in all (`count`), whether only the first came (`truncated`) and their `source`; with a `view`
     * (`{ south, west, north, east }`), only those meeting it, `in_view` their count. No network.
     */
    features: (id, query, view = null) => {
      const at = view ? viewParam(view) : null;
      // a script outgrows a URL: it goes in a body, the same FeatureCollection back
      return query.query
        ? api.post(`/api/landmarks/features/${encodeURIComponent(id)}`, { query: query.query, ...(at ? { view: at } : {}) })
        : api.get(`/api/landmarks/features/${encodeURIComponent(id)}?${new URLSearchParams({ ...query, ...(at ? { view: at } : {}) })}`);
    },
    /** Where the map is thin, per tile: `{ tiles, says }`. */
    coverage: (id) => api.get(`/api/landmarks/coverage/${encodeURIComponent(id)}`),
    /**
     * The roads Meta and Microsoft detected that OpenStreetMap lacks, in the loaded area: GeoJSON lines with
     * their `origin`, the nearest the middle first, `{ count, truncated, credits }`. 409 before the area is
     * loaded. No network.
     */
    seen: (id, view = null) => {
      const at = view ? viewParam(view) : null;
      return api.get(`/api/landmarks/seen/${encodeURIComponent(id)}${at ? `?view=${at}` : ''}`);
    },
    /** The searches a case keeps, newest first. */
    list: (caseId) => api.get(base(caseId)),
    read: (caseId, name) => api.get(`${base(caseId)}/${encodeURIComponent(name)}`),
    /** A new search, named after its `title` past the names the case has taken. */
    create: (caseId, body) => api.post(base(caseId), body),
    save: (caseId, name, body) => api.put(`${base(caseId)}/${encodeURIComponent(name)}`, body),
    remove: (caseId, name) => api.del(`${base(caseId)}/${encodeURIComponent(name)}`),
    /** What the photo's file says of its lens (Horizon's route): `{ width, height, focal35_mm? }`. */
    facts: (caseId, path) => api.get(`/api/horizon/photo?case=${encodeURIComponent(caseId)}&path=${encodeURIComponent(path)}`),
  };
}

export const landmarksApi = createLandmarksApi();

/** A frame of a case's video the browser cannot play, read by the app (Inspect's route), as a blob. */
export async function frameBlob(caseId, path, time, fetcher = (...args) => fetch(...args)) {
  const response = await fetcher(`/api/cases/${encodeURIComponent(caseId)}/inspect/render-preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path, time, ops: [] }),
  });
  if (!response.ok) throw new Error('The app could not read this frame.');
  return response.blob();
}

// -- what an area's data weighs, in words -----------------------------------------------------------

/** A weight as the Map data step says it: "12 MB", "under 1 MB". */
export const megabytesText = (mb) => (!(mb > 0) ? '' : mb < 1 ? 'under 1 MB' : `${Math.round(mb)} MB`);

/** Each source still to fetch with its weight: "OpenStreetMap 30 MB · ESA WorldCover 2 MB"; '' when nothing is. */
export function sourcesText(sources) {
  return Object.values(sources ?? {})
    .filter((one) => one?.megabytes > 0 && one.label)
    .sort((a, b) => b.megabytes - a.megabytes)
    .map((one) => `${one.label} ${megabytesText(one.megabytes)}`)
    .join(' · ');
}

/** What a big area read coarser leaves out, from `lost` (kind: words): "A big area, read coarser: tracks, streams are left out." */
export function lostText(answer) {
  const words = Object.values(answer?.lost ?? {}).filter((one) => typeof one === 'string' && one);
  if (!words.length || !(answer?.detail_zoom < 14)) return '';
  return `A big area, read coarser: ${words.join(', ')} ${words.length === 1 ? 'is' : 'are'} left out.`;
}

/**
 * What the area loaded lacks for the clues as they are now, in words (`lacks`: kinds, a farther reach,
 * Overture's towers), '' when it lacks nothing a load gives; a country pack is offered on its own.
 */
export function lacksText(lacks, kindLabel = (kind) => kind, { pattern = false } = {}) {
  if (!lacks?.any) return '';
  const parts = [];
  if (lacks.kinds?.length) parts.push(lacks.kinds.map(kindLabel).join(', '));
  if (lacks.reach_m > 0) parts.push(`ground farther out, to ${lacks.reach_m >= 1000 ? `${Math.round(lacks.reach_m / 100) / 10} km` : `${Math.round(lacks.reach_m)} m`}`);
  if ((lacks.tags ?? []).some((one) => one.needs === 'overture_base')) parts.push('Overture’s towers and minarets');
  return parts.length ? `The ${pattern ? 'things' : 'clues'} now need ${parts.join(', ')}.` : '';
}
