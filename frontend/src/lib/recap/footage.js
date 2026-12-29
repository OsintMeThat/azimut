/**
 * The pictures of a recap map with its scenes: what the video itself shows at each place,
 * before any drawing on it. The first panel of the proof cut from the video when the case
 * holds one, else the frame of the video at the place's moment, drawn by the app. All of
 * it comes from the case: nothing here reaches the network.
 *
 * What the proof blurs, covers or crops is hidden here too (`recap/hidden.js`), and a proof
 * that hides something is never stood for by the video's own frame: where its picture
 * cannot be drawn hidden, the place has none.
 */
import { konvaBlur } from '../proofBlur.js';
import { loadCasePicture } from '../proofSheet.js';
import { shownPicture } from './hidden.js';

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

/** A proof's footage with what the proof hides of it hidden (`hides`), `width` wide at most. */
export async function loadShown(caseId, path, hides, width = WIDTH) {
  // Geo Proof's own blur, loaded for the proofs that need it
  const [picture, { default: Konva }] = await Promise.all([loadCasePicture(caseId, path), import('konva')]);
  try {
    return shownPicture(picture, hides, { width, blur: konvaBlur(Konva) });
  } finally {
    picture.close?.();
  }
}

/**
 * `(place)` → its picture decoded, or null for none, of the places of `video`
 * (`recapMap.recapPlaces`). Each is read once: a map drawn again for another choice takes
 * it as it is.
 */
export function footageLoader(caseId, video, { panel = loadCasePicture, shown = loadShown, frame = loadFrame } = {}) {
  const read = new Map();
  const load = async ({ footage, hides, held, at }) => {
    const own = hides ? () => shown(caseId, footage, hides, WIDTH) : () => panel(caseId, footage, WIDTH);
    const kept = footage ? await own().catch(() => null) : null;
    if (kept || hides || held || !video || !Number.isFinite(at)) return kept;
    return frame(caseId, video, at, WIDTH).catch(() => null);
  };
  return (place) => {
    const key = JSON.stringify([place.footage, place.hides, place.held, place.at]);
    if (!read.has(key)) read.set(key, load(place).then((picture) => { if (!picture) read.delete(key); return picture; }));
    return read.get(key);
  };
}
