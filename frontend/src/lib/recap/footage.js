/**
 * The pictures of a recap map with its scenes: what the video itself shows at each place,
 * before any drawing on it. The first panel of the proof cut from the video when the case
 * holds one, else the frame of the video at the place's moment, drawn by the app. All of
 * it comes from the case: nothing here reaches the network.
 */
import { loadCasePicture } from '../proofSheet.js';

/** How wide a picture is decoded: past the largest a map shows. */
const WIDTH = 800;

/** The video's frame at `time`, in seconds, as the app cuts it: decoded, `width` wide. */
export async function loadFrame(caseId, video, time, width = WIDTH) {
  const res = await fetch(`/api/cases/${encodeURIComponent(caseId)}/inspect/render-preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ path: video, time, ops: [], format: 'jpeg' }),
  });
  if (!res.ok) throw new Error(`HTTP ${res.status}`);
  return createImageBitmap(await res.blob(), { resizeWidth: width, resizeQuality: 'high' });
}

/**
 * `(place)` → its picture decoded, or null for none, of the places of `video`
 * (`recapMap.recapPlaces`). Each is read once: a map drawn again for another choice takes
 * it as it is.
 */
export function footageLoader(caseId, video, { panel = loadCasePicture, frame = loadFrame } = {}) {
  const read = new Map();
  const load = async ({ footage, at }) => {
    const kept = footage ? await panel(caseId, footage, WIDTH).catch(() => null) : null;
    if (kept || !video || !Number.isFinite(at)) return kept;
    return frame(caseId, video, at, WIDTH).catch(() => null);
  };
  return (place) => {
    const key = `${place.footage ?? ''}@${place.at ?? ''}`;
    if (!read.has(key)) read.set(key, load(place).then((picture) => { if (!picture) read.delete(key); return picture; }));
    return read.get(key);
  };
}
