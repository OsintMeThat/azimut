/**
 * A tilted view of the map filed as a capture, for a plugin (`host.map.capture`).
 *
 * Only Satellite draws one, as its own Capture does over the relief: while it is mounted
 * it seats the function that does (`seatViewCapture`). The host checks the camera asked
 * for, opens Satellite as the app's navigation does, waits for that seat and hands it the
 * camera. The picture is the map's own drawing, filed with the provenance Satellite
 * records for every tilted capture, in the case that is open: a plugin names the case it
 * means, so a capture never lands in another. A plugin that may give up meanwhile hands a
 * `before`, asked once the picture is drawn: anything but true files nothing.
 */
import { caseState, uiState } from '../state.svelte.js';
import { closeUnderPlugins, dialogOpen } from '../overlayStack.js';

/** What a plugin may ask for: a camera leaning over the relief, a frame of sensible size. */
export const VIEW_LIMITS = Object.freeze({
  zoomMin: 3,
  zoomMax: 20,
  pitchMin: 1,
  pitchMax: 85,
  sideMin: 200,
  sideMax: 2400,
});
/** How long Satellite may take to open and seat its capture. */
export const SEAT_WAIT_MS = 15_000;

let seat = null;

/**
 * Satellite's capture of a view, seated while it is mounted: `fn(view)` files the view
 * and resolves Azimut's answer, or throws what stopped it. Answers the function that
 * takes the seat back.
 */
export function seatViewCapture(fn) {
  seat = fn;
  return () => {
    if (seat === fn) seat = null;
  };
}

const finite = (value) => typeof value === 'number' && Number.isFinite(value);

/** How far apart two cameras may stand and still be one view: pixels, zoom, degrees. */
const SAME = { px: 20, zoom: 0.25, deg: 1.5 };
/** How far from the point asked for the relief may leave a view, and still show it: a quarter
 *  of a frame's height, a slope in front of the point having brought its middle nearer. */
const LANDED = { px: 170, zoom: 1, deg: 1.5 };

const turn = (a, b) => Math.abs(((a - b + 540) % 360) - 180);

/** Whether `now` looks at the point `at` does, the same way, within `room`. */
function near(at, now, room) {
  const degrees = (room.px * 360) / (256 * 2 ** at.zoom);
  return (
    Math.abs(at.lat - now.lat) <= degrees &&
    turn(at.lon, now.lon) <= degrees &&
    Math.abs(at.zoom - now.zoom) <= room.zoom &&
    turn(at.bearing, now.bearing) <= room.deg
  );
}

/**
 * Whether the map's camera is still where it stood. What moves a map without a hand on it
 * (a place opened, a search, another plugin) shows nowhere else.
 */
export function sameView(stood, now) {
  return near(stood, now, SAME) && Math.abs(stood.pitch - now.pitch) <= SAME.deg;
}

/**
 * Whether a camera set over the relief shows what was asked. It never lands on the very
 * view: the middle of the picture is where its ray meets the ground, and one that would
 * stand in a slope leans less until it is clear.
 */
export function landedOn(asked, now) {
  return near(asked, now, LANDED) && now.pitch > 0 && now.pitch <= asked.pitch + LANDED.deg;
}

/** `test()` true within `ms`, checked every `every` ms. */
export async function until(test, ms, every = 100) {
  const end = Date.now() + ms;
  while (!test()) {
    if (Date.now() >= end) return false;
    await new Promise((resolve) => setTimeout(resolve, every));
  }
  return true;
}

/**
 * The camera a plugin asked for, checked: `{ view }` or `{ reason }`. `bearing` is the
 * app's, as `host.map.show` takes it; `provider` an imagery source's id or the one shown.
 */
export function checkedView(ask) {
  const { lat, lon, zoom, bearing = 0, pitch, provider = null, width = 1200, height = 675, caseId = null } = ask ?? {};
  const L = VIEW_LIMITS;
  if (!finite(lat) || !finite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) return { reason: 'no point to look at' };
  if (!finite(zoom) || zoom < L.zoomMin || zoom > L.zoomMax) return { reason: `a zoom from ${L.zoomMin} to ${L.zoomMax}` };
  if (!finite(pitch) || pitch < L.pitchMin || pitch > L.pitchMax) {
    return { reason: `a tilt from ${L.pitchMin} to ${L.pitchMax} degrees; a flat view is stitched from tiles` };
  }
  if (!finite(bearing)) return { reason: 'a bearing in degrees' };
  if (![width, height].every((side) => Number.isInteger(side) && side >= L.sideMin && side <= L.sideMax)) {
    return { reason: `a frame from ${L.sideMin} to ${L.sideMax} pixels a side` };
  }
  if (provider !== null && (typeof provider !== 'string' || !provider)) return { reason: 'an imagery source by its id' };
  if (caseId !== null && typeof caseId !== 'string') return { reason: 'a case by its id' };
  return { view: { lat, lon, zoom, bearing: ((bearing % 360) + 360) % 360, pitch, provider, width, height, caseId } };
}

/**
 * File a tilted view of the map for a plugin: `{ filed: true, path, entity, reused }`, or
 * `{ filed: false, reason }`. Never throws. `moved` tells the host it moved the app;
 * `before` is the plugin's last word, asked just before the picture is filed.
 */
export async function captureView(ask, { moved = () => {}, wait = SEAT_WAIT_MS, before = null } = {}) {
  const { view, reason } = checkedView(ask);
  if (!view) return { filed: false, reason };
  const open = caseState.current?.id ?? null;
  if (!open) return { filed: false, reason: 'no case is open' };
  if (view.caseId && view.caseId !== open) return { filed: false, reason: 'another case is open' };
  if (dialogOpen()) return { filed: false, reason: 'a dialog is open' };
  moved();
  closeUnderPlugins();
  uiState.tool = 'satellite';
  if (!(await until(() => seat !== null, wait))) return { filed: false, reason: 'the map did not open' };
  if ((caseState.current?.id ?? null) !== open) return { filed: false, reason: 'another case is open' };
  try {
    const answer = await seat({ ...view, caseId: open, before });
    const entity = answer?.entity?.id;
    if (typeof answer?.path !== 'string' || typeof entity !== 'string') {
      return { filed: false, reason: 'the capture was filed, but could not be found' };
    }
    return { filed: true, path: answer.path, entity, reused: Boolean(answer.reused) };
  } catch (error) {
    return { filed: false, reason: error?.message || String(error) };
  }
}
