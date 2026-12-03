/**
 * The places a Landmarks result names, as the list and the map pick them, and
 * what a press on one does beyond the tool.
 *
 * One selection between the list and the map, as a key: `s:<index>` a spot of the
 * result, `n:<index>` a place of its "all but one". A bare number is read as a
 * spot, for a caller that keeps an index.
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

/** A selection read back: `{ list: 'spots' | 'near', index }`, or null. */
export function readKey(key) {
  if (Number.isInteger(key) && key >= 0) return { list: 'spots', index: key };
  const match = typeof key === 'string' ? /^([sn]):(\d+)$/.exec(key) : null;
  if (!match) return null;
  return { list: match[1] === 's' ? 'spots' : 'near', index: Number(match[2]) };
}

/** The place a key picks in a result, `{ list, index, place }`, or null when it picks nothing there. */
export function picked(result, key) {
  const read = readKey(key);
  if (!read || !result) return null;
  const place = (read.list === 'spots' ? result.spots : result.all_but_one)?.[read.index];
  return place && Number.isFinite(place.lat) && Number.isFinite(place.lon) ? { ...read, place } : null;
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
