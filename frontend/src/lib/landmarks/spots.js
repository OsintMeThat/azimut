/**
 * The places a Landmarks result names, as the list and the map pick them, and
 * what a press on one does beyond the tool.
 *
 * One selection between the list and the map, as a key: `s:<index>` a spot of the
 * result, `n:<index>` a place of its "all but one", `h:<lat>,<lon>` the frame read
 * from above where the analyst clicked on the heat (the result's `here` once
 * read there). A bare number is read as a spot, for a caller that keeps an index.
 *
 * A place worth a closer look goes on as a lead when the case is geolocating a
 * scene, numbered in the scene's colour, where the Geolocating pill and the map
 * find it again; with no scene held, it opens in Satellite instead.
 */
import { dropLead, geolocating } from '../geolocating.svelte.js';
import { openMapAt } from '../navigate.js';
import { caseState, toast } from '../state.svelte.js';

/** The key of a spot, by its index in `spots`. */
export const spotKey = (index) => `s:${index}`;
/** The key of a place one clue short, by its index in `all_but_one`. */
export const nearKey = (index) => `n:${index}`;
/** The key of the frame read where the analyst clicked on the heat, by the point clicked. */
export const hereKey = (lat, lon) => `h:${Number(lat).toFixed(7)},${Number(lon).toFixed(7)}`;

/** A selection read back: `{ list: 'spots' | 'near', index }`, `{ list: 'here', index: 0, at }` for a click read; or null. */
export function readKey(key) {
  if (Number.isInteger(key) && key >= 0) return { list: 'spots', index: key };
  if (typeof key !== 'string') return null;
  const here = /^h:(-?\d{1,3}(?:\.\d+)?),(-?\d{1,3}(?:\.\d+)?)$/.exec(key);
  if (here) {
    const at = { lat: Number(here[1]), lon: Number(here[2]) };
    return Math.abs(at.lat) <= 90 && Math.abs(at.lon) <= 180 ? { list: 'here', index: 0, at } : null;
  }
  const match = /^([sn]):(\d+)$/.exec(key);
  if (!match) return null;
  return { list: match[1] === 's' ? 'spots' : 'near', index: Number(match[2]) };
}

/** Whether a place read where the analyst clicked is the one read at `at` (the route keeps 7 decimals). */
const readAt = (place, at) => Math.abs(Number(place?.here?.lat) - at.lat) < 1e-6 && Math.abs(Number(place?.here?.lon) - at.lon) < 1e-6;

/** The place a key picks in a result, `{ list, index, place }`, or null when it picks nothing there (a click not read yet). */
export function picked(result, key) {
  const read = readKey(key);
  if (!read || !result) return null;
  if (read.list === 'here') {
    const place = result.here;
    return place && readAt(place, read.at) && Number.isFinite(place.lat) && Number.isFinite(place.lon) ? { ...read, place } : null;
  }
  const place = (read.list === 'spots' ? result.spots : result.all_but_one)?.[read.index];
  return place && Number.isFinite(place.lat) && Number.isFinite(place.lon) ? { ...read, place } : null;
}

/** How far apart, in screen pixels, two numbered spots stand before the lesser one is thinned to a dot. */
export const SPOT_GAP = 26;

/**
 * The spots too close on screen to a better one to carry their number, by index: the list is ranked, so the
 * first ones keep theirs; the one picked (`keep`) always does. `points` are screen points, null for a spot
 * not on the map.
 */
export function crowded(points, gap = SPOT_GAP, keep = -1) {
  const order = [...points.keys()];
  if (keep >= 0 && keep < points.length) order.unshift(...order.splice(keep, 1));
  const shown = [];
  const thin = new Set();
  for (const index of order) {
    const at = points[index];
    if (!at) continue;
    if (shown.some((other) => Math.hypot(other.x - at.x, other.y - at.y) < gap)) thin.add(index);
    else shown.push(at);
  }
  return thin;
}

/** The zoom a place opens at in Satellite: close enough to read a building. */
export const LOOK_ZOOM = 17;

/** Whether the open case is geolocating a scene, so a place can go on as its lead. */
export function leadsOpen() {
  const caseId = caseState.current?.id ?? null;
  return Boolean(caseId && geolocating.caseId === caseId && geolocating.scene);
}

/** What the press on a place says, by whether a scene is held: `{ label, title, icon }`. */
export function leadAction() {
  return leadsOpen()
    ? { label: 'Add as lead', title: 'Drop a lead here for the scene being geolocated', icon: 'pin' }
    : { label: 'Open in Satellite', title: 'Look at this place in Satellite', icon: 'external' };
}

/**
 * A place as a lead of the scene being geolocated, or opened in Satellite when none is: the press
 * behind `leadAction`. Answers the lead dropped, or null.
 */
export async function leadOrOpen(place) {
  if (!place || !Number.isFinite(place.lat) || !Number.isFinite(place.lon)) return null;
  const at = { lat: place.lat, lon: place.lon };
  if (!leadsOpen()) {
    openMapAt('satellite', { ...at, zoom: LOOK_ZOOM });
    return null;
  }
  try {
    const lead = await dropLead(caseState.current.id, at);
    toast(Number.isInteger(lead?.n) ? `Lead ${lead.n} added to the scene` : 'Lead added to the scene', 'ok', null, {
      label: 'Show',
      onClick: () => openMapAt('satellite', { ...at, zoom: LOOK_ZOOM }),
    });
    return lead;
  } catch (e) {
    toast(`Could not add the lead: ${e.message}`, 'danger');
    return null;
  }
}
