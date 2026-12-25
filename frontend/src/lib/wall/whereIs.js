/**
 * A position somebody typed or pasted for a place of the wall, in any form the app reads: decimal,
 * degrees and minutes, MGRS, UTM, a plus code, or the address of a map. Read on this machine.
 */
import { api } from '../api.js';
import { parseLatLon } from '../sheetRoles.js';

const inRange = (at) => Boolean(at) && Number.isFinite(at.lat) && Number.isFinite(at.lon) && Math.abs(at.lat) <= 90 && Math.abs(at.lon) <= 180;

/** `{ lat, lon }`, or an error that says what would be read. */
export async function readPosition(text) {
  const said = String(text ?? '').trim();
  let at = parseLatLon(said);
  if (!inRange(at) && /^https?:\/\//i.test(said)) at = await api.get(`/api/satellite/link?${new URLSearchParams({ url: said })}`).catch(() => null);
  if (!inRange(at)) at = await api.post('/api/geo/parse', { text: said }).catch(() => null);
  if (!inRange(at)) throw new Error('No position could be read from that. Try 50.4501, 30.5234, or the link of a map.');
  return { lat: at.lat, lon: at.lon };
}
