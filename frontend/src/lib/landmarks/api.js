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
export const AREA_SPAN_MAX_M = 60_000;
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

/** The routes, over the app's fetch wrapper (or a stand-in in tests). */
export function createLandmarksApi(api = http) {
  return {
    /** How much an area's data weighs and how much is cached: `{ tiles, cached, megabytes, too_big, reason }`. No network. */
    estimate: (area, kinds) => api.post('/api/landmarks/estimate', { area: areaJson(area), kinds }),
    /** Starts loading an area's data: `{ id, state, tiles, done, megabytes, missing }`. */
    prepare: (area, kinds) => api.post('/api/landmarks/prepare', { area: areaJson(area), kinds }),
    /** How the loading goes. */
    status: (id) => api.get(`/api/landmarks/prepare/${encodeURIComponent(id)}`),
    /** Stops it. */
    cancel: (id) => api.post(`/api/landmarks/prepare/${encodeURIComponent(id)}/cancel`, {}),
    /** Scores the clues over a loaded area: the Result JSON. */
    score: (body) => api.post('/api/landmarks/score', body),
    /** Searches a frame seen from above over a loaded area (`{ prepared, area, pattern }`): the above Result, its `view` said. */
    above: (body) => api.post('/api/landmarks/above', body),
    /** Searches a loaded area for things that stand together (`{ prepared, area, items, radius_m, pairs? }`): a Result as a score's. */
    pattern: (body) => api.post('/api/landmarks/pattern', body),
    /** What a case picture's file says for a search from above (a drone's original): `{ suggest, … }`, `{}` when nothing. No network. */
    aboveMeta: (caseId, path) => api.get(`/api/landmarks/above/meta?case=${encodeURIComponent(caseId)}&picture=${encodeURIComponent(path)}`),
    /**
     * Every feature of a kind (`{ kind }`) or a tag (`{ tag }`) the loaded area holds, as GeoJSON with how
     * many in all (`count`), whether only the first came (`truncated`) and their `source`. No network.
     */
    features: (id, query) => api.get(`/api/landmarks/features/${encodeURIComponent(id)}?${new URLSearchParams(query)}`),
    /** Where the map is thin, per tile: `{ tiles, says }`. */
    coverage: (id) => api.get(`/api/landmarks/coverage/${encodeURIComponent(id)}`),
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
