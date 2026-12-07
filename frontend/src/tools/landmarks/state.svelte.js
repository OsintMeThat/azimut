/**
 * Landmarks: what the analyst sets up and what the app answers.
 *
 * The photo (a case picture, or a frame of a case video at a moment), the lens it was taken with as
 * Find's zoom words say it or as the file says it, the clues clicked on it, the area drawn on the map.
 * Then the area's map data: estimated for free a moment after the area or the kinds change, loaded
 * by the analyst's press (the only step that reaches the network), followed until it is in. Once it
 * is, every change to a clue, the lens or the area is scored again a moment later. The app scores
 * one at a time, so one request at most is on its way: changes made meanwhile wait for it, then go as
 * one, and the answer to clues changed since is dropped, so the heat never steps back. An area whose
 * data is all cached already is loaded with no press, since nothing is fetched.
 *
 * Searches are kept in the case under a name, as the app names its documents: the name is the file's,
 * given by the app on the first save when the analyst gives none, and a save under another name
 * renames the one kept.
 *
 * Clues are clicked or drawn (`lib/landmarks/clues.js`), on the photo or on the plan, with the tool out
 * (`tool`). The camera says how a stroke on the photo lands on the ground: the horizon, the eye's height.
 * Every edit to the clues or the camera can be taken back and done again (`undo`, `redo`); a drag is one
 * edit (`beginGesture`, `endGesture`). The analyst's own looks at the imagery (`checks`, from Look
 * closer) go with every score and are kept with the search.
 *
 * A frame seen from above (`mode` "above") is a map: its layout is traced on it as elements (`above`,
 * `lib/landmarks/draw.js`), the view, tilt or horizon, lens, height, scale and turn said beside them,
 * and the area is searched for it (`POST /api/landmarks/above`) in place of the clues. A drone's own
 * file may say much of it first (`aboveMeta`).
 */
import { areaJson, areaPoints, areaProblem, FAILED, landmarksApi, LOADED, loadingEnded, STOPPED } from '../../lib/landmarks/api.js';
import { canBeSure, fileLens, followDot, fovRange, isDrawn, MAX_CLUES, neededKinds, newClue } from '../../lib/landmarks/clues.js';
import {
  aboveJson,
  cleanAbove,
  DEFAULT_TILT,
  cleanCamera,
  cleanTag,
  cleanTool,
  clueJson,
  cluesFromJson,
  DEFAULT_ABOVE,
  DEFAULT_CAMERA,
  fromFile,
  fromFileText,
  kindsFor,
  lensCost as lensCostOf,
  newDrawn,
  newElement,
  redrawn,
  redrawnElement,
  retraced,
  shapeOf,
  snappedTo,
  takesEdge,
  viewOf,
  WIDTH_SHARE_MAX,
  withEdge,
} from '../../lib/landmarks/draw.js';
import { camera as aboveCamera, trace as aboveTrace } from '../../lib/landmarks/above/rectify.js';
import { onEye } from '../../lib/landmarks/sketch/clue.js';
import { cleanFeatures, featureKey } from '../../lib/landmarks/features.js';
import { asScored, cleanItem, cleanTogether, DEFAULT_TOGETHER, ITEMS_MAX, togetherRequest } from '../../lib/landmarks/together.js';
import { scaleRange, toRequest } from '../../lib/landmarks/above/pattern.js';
import { fileUrl } from '../../lib/fileUrl.js';
import { cleanFacing } from '../../lib/horizon/find.js';
import { cleanZoom } from '../../lib/horizon/hints.js';
import { fovFromFocal35 } from '../../lib/horizon/camera.js';

/** How long after a change the clues are scored again. */
export const RESCORE_MS = 400;
/** How long after the area or the kinds change their data is estimated again. */
export const ESTIMATE_MS = 500;
/** How often a loading is asked how it goes. */
export const POLL_MS = 800;
/** How many times a loading's question may go unanswered in a row, each wait twice the last, before it is said. */
export const POLL_TRIES = 3;
/** What a search is called on its first save when the analyst names none: the app numbers it past the names taken. */
export const NAME_PREFIX = 'Landmarks';
/** How many edits can be taken back. */
export const UNDO_DEPTH = 100;
/** The most looks at the imagery a search keeps (api/landmarks.py `CHECKS_MAX`). */
export const CHECKS_MAX = 200;
/** What a look from above is about: the whole frame laid at a place, not one clue. */
export const FRAME_CHECK = 'frame';
/** Two looks this near, metres, for the same clue, are the same look: the later one stands. */
export const CHECK_SAME_M = 5;
const VERDICTS = new Set(['yes', 'no']);
const EARTH_M_PER_DEGREE = (Math.PI / 180) * 6_371_008.8;

/** Looks at the imagery as kept: `{ lat, lon, clue, verdict }`, the odd ones left out. */
export function cleanChecks(list) {
  const out = [];
  for (const one of Array.isArray(list) ? list : []) {
    const lat = Number(one?.lat);
    const lon = Number(one?.lon);
    if (!Number.isFinite(lat) || !Number.isFinite(lon) || Math.abs(lat) > 90 || Math.abs(lon) > 180) continue;
    if (typeof one.clue !== 'string' || !one.clue || !VERDICTS.has(one.verdict)) continue;
    out.push({ lat: Math.round(lat * 1e6) / 1e6, lon: Math.round(lon * 1e6) / 1e6, clue: one.clue, verdict: one.verdict });
  }
  return out.slice(-CHECKS_MAX);
}

/** Metres between two places close together, flat. */
function apart(a, b) {
  const x = (a.lon - b.lon) * EARTH_M_PER_DEGREE * Math.cos((((a.lat + b.lat) / 2) * Math.PI) / 180);
  return Math.hypot(x, (a.lat - b.lat) * EARTH_M_PER_DEGREE);
}

/** A lens as kept: the zoom words ticked, and whether the file's own is used. */
export function cleanLens(lens) {
  return { zoom: cleanZoom(lens?.zoom ?? []), file: Boolean(lens?.file) };
}

/** The places a search keeps of its answer (engine/landmarks/searches.py `SPOTS_KEPT`). */
export const SPOTS_KEPT = 5;

/**
 * What a search keeps of its answer: how many clues, the most any place matched, the first places. A
 * search from above counts its traced elements found, and its spots face their turn.
 */
export function summaryOf(result) {
  if (!result || !Number.isFinite(result.of)) return null;
  const spots = (result.spots ?? []).slice(0, SPOTS_KEPT).map((spot) => ({
    lat: spot.lat,
    lon: spot.lon,
    heading: spot.heading ?? spot.turn ?? null,
    matched: spot.matched ?? spot.found ?? 0,
    of: spot.of ?? result.of,
    against: Number.isFinite(spot.against) ? spot.against : null,
  }));
  const best = Math.min(result.of, Math.max(0, result.levels?.[0]?.matched ?? result.levels?.[0]?.found ?? 0, ...spots.map((spot) => spot.matched)));
  return { of: result.of, best, spots };
}

/** How a kept search ended, as its card says it (a summary or a row): "4 of 5 clues match", "not scored". */
export function summaryText(said) {
  if (!Number.isFinite(said?.of) || !said.of) return 'not scored';
  if (!said.best) return 'no place matches';
  return `${said.best} of ${said.of} clues match`;
}

/** A picture as a search keeps it, a video's still by its time; none for a file only this browser reads. */
function pictureJson(picture) {
  if (!picture?.path) return null;
  return {
    path: picture.path,
    kind: picture.kind,
    time: picture.kind === 'video' ? Math.round((picture.at ?? 0) * 1000) / 1000 : null,
    title: picture.title ?? '',
  };
}

/** What a picture is told apart by: its path in the case, or the address of a file read in this browser. */
const pictureKey = (picture) => picture?.path ?? picture?.url ?? null;

export function createLandmarksState({
  api = landmarksApi,
  later = setTimeout,
  cancel = clearTimeout,
  dropUrl = (url) => URL.revokeObjectURL(url),
} = {}) {
  /** `{ path, url, kind: 'image' | 'video', at, title }`, or null: `url` for a file read in this browser. */
  let picture = $state.raw(null);
  /** The picture's own size in pixels, once it is shown. */
  let size = $state.raw(null);
  /** Its width over its height as a kept search says it, until the picture shows. */
  let keptAspect = $state(null);
  /** What the file says (Horizon's photo route). */
  let facts = $state.raw(null);
  let lens = $state.raw({ zoom: [], file: false });
  /** The compass directions the photo may face (Find's words), none for any. */
  let facing = $state.raw([]);
  let clues = $state.raw([]);
  /** The clue edited on the photo and the plan, by id. */
  let focus = $state(null);
  /** `{ lat, lon }` corners, as the map draws them. */
  let area = $state.raw([]);
  let estimate = $state.raw(null);
  let estimating = $state(false);
  /** The loading asked: the route's answer, with the area (`key`) and the kinds it was asked for. */
  let prepared = $state.raw(null);
  let loadError = $state('');
  let result = $state.raw(null);
  let scoring = $state(false);
  let error = $state('');
  /** What the map and the results light together (theirs to say what). */
  let selected = $state.raw(null);
  /** The plan laid by hand on the map, `{ lat, lon, heading }`. */
  let laid = $state.raw(null);
  let coverageOn = $state(false);
  /** Whether the heat draws its weaker tiers too: off, the top tier alone, so the imagery shows. */
  let weaker = $state(false);
  let coverage = $state.raw(null);
  /** The search's name as the header shows it, the name it is kept under, and what was kept. */
  let name = $state('');
  let bound = $state(null);
  let savedKey = $state(null);
  let list = $state.raw([]);
  /** The area of the case's newest search that has one, `{ lat, lon }` corners, where the map opens with none of its own. */
  let lastArea = $state.raw([]);
  let lastAreaOf = '';
  /** The clues the result on show was scored with. */
  let scoredKey = $state('');
  /** How a stroke on the photo lands on the ground: the horizon or none (level), the eye and its height. */
  let camera = $state.raw(DEFAULT_CAMERA);
  /** The analyst's looks at the imagery: `{ lat, lon, clue, verdict }`. */
  let checks = $state.raw([]);
  /** The tool out ('point', 'line', 'outline', 'horizon'), or none. */
  let tool = $state(null);
  /** The road whose other edge the next line drawn on the photo is, by id, or null. */
  let edging = $state(null);
  /** Whether a stroke on the photo is laid on the edges the picture shows (lib/landmarks/trace.js). */
  let magnet = $state(true);
  /** From the ground (clues), from above (a frame traced as a map), or a pattern (things that stand together, no camera). */
  let mode = $state('ground');
  /** A pattern's things, how close they all stand and the pairs held nearer (`lib/landmarks/together.js`). */
  let together = $state.raw(DEFAULT_TOGETHER);
  /** What is said and traced of a frame seen from above (`lib/landmarks/draw.js` `cleanAbove`). */
  let above = $state.raw(DEFAULT_ABOVE);
  /** What the picture's file says for a search from above, and what of it was taken, in a line. */
  let aboveMeta = $state.raw(null);
  let aboveSaid = $state('');
  let metaSeq = 0;
  /** The case the picture is read from, and the frame on show of a video as an image's address. */
  let caseOf = $state(null);
  let caught = $state(null);
  /** The frame's size as a kept search says it, until the picture shows. */
  let keptFrame = $state.raw(null);
  /** The clues whose kind or tag the map shows, by id (the eye on a clue's row): for this sitting only, not saved. */
  let eyes = $state.raw([]);
  /** What the map data holds of each kind or tag asked, by `${prepared}|${key}`: `{ status, …cleanFeatures }`. */
  let featureData = $state.raw(new Map());
  /** Edits that can be taken back, and edits taken back that can be done again: `{ clues, camera }`. */
  let past = $state.raw([]);
  let future = $state.raw([]);
  /** What stood when a drag began: the drag is one edit. */
  let gesture = null;

  const aspect = $derived(size?.width > 0 && size?.height > 0 ? size.width / size.height : keptAspect > 0 ? keptAspect : 16 / 9);
  /** What the file says of the lens: a stitched panorama's span, or its focal as degrees across. */
  const said = $derived(fileLens(facts, facts?.focal35_mm > 0 ? fovFromFocal35(facts.focal35_mm, aspect) : null));
  const fov = $derived(fovRange(lens, { aspect, file: said }));
  const areaKey = $derived(JSON.stringify(areaJson(area)));
  /** What is clicked and drawn now: the clues from the ground, the traced elements from above. */
  const items = $derived(mode === 'above' ? above.elements : mode === 'pattern' ? together.items : clues);
  const kinds = $derived(neededKinds(items));
  /** The frame's size in pixels, as a search from above reads its scale. */
  const frame = $derived(size ? { width: size.width, height: size.height } : (keptFrame ?? { width: Math.round(1000 * aspect), height: 1000 }));
  /** The pattern a search from above keeps and lays flat (`lib/landmarks/above/pattern.js` reads it), every element in it. */
  const pattern = $derived({ ...aboveJson(above), frame });
  /** The elements switched off: drawn, kept, left out of the search. */
  const offIds = $derived(new Set(above.elements.filter((one) => one.off).map((one) => one.id)));
  /** The pattern the search from above is asked with: the elements switched on. */
  const searched = $derived(offIds.size ? { ...pattern, elements: pattern.elements.filter((one) => !offIds.has(one.id)) } : pattern);
  /**
   * The pattern laid flat, as the preview draws it and the search will read it: `{ cam, laid, scale,
   * error }`, `error` the words the engine would refuse it with (no tilt for an oblique frame, a horizon
   * under the centre, nothing that says a scale).
   */
  const aboveRead = $derived.by(() => {
    if (mode !== 'above') return { cam: null, laid: null, scale: null, error: '' };
    try {
      const cam = aboveCamera(pattern);
      const laid = aboveTrace(pattern, cam);
      try {
        // the scale is read from what the search will be asked with: an element switched off says nothing
        const on = { ...laid, elements: laid.elements.filter((one) => !offIds.has(one.id)) };
        return { cam, laid, scale: scaleRange(searched, cam, on), error: '' };
      } catch (failure) {
        return { cam, laid, scale: null, error: above.elements.length ? failure.message : '' };
      }
    } catch (failure) {
      return { cam: null, laid: null, scale: null, error: failure.message };
    }
  });
  const areaOk = $derived(area.length >= 3 && !areaProblem(area));
  const loading = $derived(Boolean(prepared) && !loadingEnded(prepared.state));
  const ready = $derived(
    Boolean(prepared) && LOADED.has(prepared.state) && prepared.key === areaKey && kinds.every((kind) => prepared.kinds.includes(kind))
  );
  /** What a stroke on the photo is read through. */
  const view = $derived(viewOf({ camera, fov, aspect }));
  /** The clues as the routes take them, which the score, the map and the results read. */
  const readClues = $derived(clues.map((clue) => clueJson(clue, fov, view)));
  /** The clues the score is asked with: those laying something on the ground, switched on. */
  const sent = $derived(readClues.filter((one) => one && !one.off));
  /** The clues a stroke over the horizon lays nothing of on the ground: neither scored nor kept. */
  const skipped = $derived(clues.filter((_, i) => !readClues[i]).map((clue) => clue.id));
  /** The looks at the imagery for clues still there. */
  /** The looks at the imagery a score carries: for clues still there, or from above, the frame's own. */
  const checksSent = $derived(
    mode === 'above'
      ? checks.filter((check) => check.clue === FRAME_CHECK)
      : checks.filter((check) => items.some((one) => one.id === check.clue))
  );
  const scoreBody = $derived(
    !ready
      ? null
      : mode === 'pattern'
        ? together.items.some((one) => !one.off)
          ? { prepared: prepared.id, area: areaJson(area), ...togetherRequest(together), ...(checksSent.length ? { checks: checksSent } : {}) }
          : null
      : mode === 'above'
        ? searched.elements.length && aboveRead.scale
          ? { prepared: prepared.id, area: areaJson(area), pattern: toRequest(searched), ...(checksSent.length ? { checks: checksSent } : {}) }
          : null
        : sent.length
          ? {
              prepared: prepared.id,
              area: areaJson(area),
              clues: sent,
              ...(facing.length ? { facing } : {}),
              ...(checksSent.length ? { checks: checksSent } : {}),
            }
          : null
  );
  /** What the analyst set, as words they chose: the file's lens landing later changes no clue of theirs. */
  const setupKey = $derived(JSON.stringify({ picture: pictureKey(picture), at: picture?.at ?? 0, lens, facing, clues, camera, checks, mode, above: aboveJson(above), together, area: areaJson(area), laid }));

  let scoreTimer = null;
  let estimateTimer = null;
  let pollTimer = null;
  let scoreSeq = 0;
  /** Whether a score is on its way, and whether the clues changed since it was asked. */
  let inFlight = false;
  let again = false;
  let pollMisses = 0;
  let estimateSeq = 0;
  let factsSeq = 0;
  let estimatedKey = '';

  // -- edits, taken back and done again ------------------------------------------------------

  const snapshot = () => ({ clues, camera, above, together });
  const sameAs = (a, b) => a.clues === b.clues && a.camera === b.camera && a.above === b.above && a.together === b.together;

  /** Before an edit: what stood is kept to go back to, unless a drag is under way (it keeps its start). */
  function record() {
    if (gesture) return;
    past = [...past.slice(1 - UNDO_DEPTH), snapshot()];
    future = [];
  }

  function restore(to) {
    clues = to.clues;
    camera = to.camera;
    above = to.above;
    together = to.together;
    if (!items.some((one) => one.id === focus)) focus = items.at(-1)?.id ?? null;
    touched();
  }

  /** The elements traced from above edited as one: kept to go back to first. */
  function editAbove(elements) {
    record();
    above = { ...above, elements };
    touched();
  }

  /** A pattern edited: kept to go back to first. */
  function editTogether(next) {
    record();
    together = next;
    touched();
  }

  /** What is said of a frame seen from above changed, its traced elements kept as they are. */
  function sayAbove(patch) {
    const said = cleanAbove({ ...aboveJson(above), ...patch, elements: [] });
    const next = { ...said, elements: above.elements };
    if (JSON.stringify(aboveJson(next)) === JSON.stringify(aboveJson(above))) return;
    record();
    above = next;
    touched();
  }

  /** An element's patch: a kind its form takes, a width on the frame (a share of its width) or on the ground. */
  function patchedElement(element, patch) {
    const next = { ...element };
    if (patch.kind && kindsFor(element.form).includes(patch.kind)) next.kind = patch.kind;
    if ('width' in patch) next.width = patch.width > 0 ? Math.min(WIDTH_SHARE_MAX, Number(patch.width)) : null;
    if ('width_m' in patch) next.width_m = Number(patch.width_m) > 0 ? Math.round(Number(patch.width_m) * 10) / 10 : null;
    if (next.kind !== element.kind && next.raw && next.smart) return redrawnElement(next, true, frame, above.view);
    return next;
  }

  async function readMeta(caseId, path) {
    const mine = ++metaSeq;
    aboveMeta = null;
    if (!api.aboveMeta || !caseId || !path) return;
    try {
      const told = await api.aboveMeta(caseId, path);
      if (mine !== metaSeq) return;
      aboveMeta = told && typeof told === 'object' ? told : null;
      // a drone's picture picked while reading from above: its file speaks as on going above
      if (mode === 'above') takeFile();
    } catch {
      if (mine === metaSeq) aboveMeta = null;
    }
  }

  /**
   * The ids a new clue may not take: the clues', and those the looks at the imagery name, so a clue drawn
   * after one was deleted never inherits its looks.
   */
  const taken = () => [...clues, ...checks.map((check) => ({ id: check.clue }))];

  /** A drawn line moved off the eye stops being stood on; one the analyst said the eye stands on, never moved under it, stays. */
  function stillOnEye(before, after) {
    if (!before.on_eye) return after;
    const was = shapeOf(before, view);
    const now = shapeOf(after, view);
    return onEye(was) && !onEye(now) ? { ...after, on_eye: false } : after;
  }

  /** What the drone's file says, taken while nothing was said yet, and said in a line. */
  function takeFile() {
    const suggest = aboveMeta?.suggest;
    if (!suggest || !Object.keys(suggest).length || !untold()) return;
    above = { ...cleanAbove({ ...aboveJson(above), ...fromFile(suggest), elements: [] }), elements: above.elements };
    aboveSaid = fromFileText(suggest);
    touched();
  }

  /** Whether nothing was said of a frame from above yet, so a file's word may fill it. */
  const untold = () => JSON.stringify({ ...aboveJson(above), elements: [] }) === JSON.stringify(DEFAULT_ABOVE);

  function forget() {
    past = [];
    future = [];
    gesture = null;
  }

  /** Clues edited as one: kept to go back to first. */
  function edit(next) {
    record();
    clues = next;
    touched();
  }

  /** A clue's patch: a clicked clue's outline moves with its dot, a plan stroke is tidied again for a new kind. */
  function patched(clue, patch) {
    const next = { ...clue, ...patch };
    if (!canBeSure(next.kind)) next.sure = false;
    if (next.how === 'click') return 'shape' in patch ? next : followDot(clue, next, fov);
    if (next.how === 'plan' && patch.kind && patch.kind !== clue.kind && next.raw && next.smart) return redrawn(next, true);
    return next;
  }

  // -- scoring ---------------------------------------------------------------------------

  function scheduleScore(wait = RESCORE_MS) {
    if (scoreTimer) cancel(scoreTimer);
    scoreTimer = null;
    if (!scoreBody) {
      // nothing to score: an answer on its way is about clues that are gone
      if (!items.length) {
        scoreSeq += 1;
        again = false;
        result = null;
        scoring = false;
        scoredKey = '';
      }
      return;
    }
    scoreTimer = later(() => {
      scoreTimer = null;
      void score();
    }, wait);
  }

  /**
   * Scores the clues now, unless the answer on show is already theirs. While a score is on its way the
   * ask waits for it (the app scores one at a time) and goes with the clues as they are then.
   */
  async function score() {
    if (inFlight) {
      again = true;
      return;
    }
    const body = scoreBody;
    if (!body) return;
    const key = JSON.stringify(body);
    if (key === scoredKey && result) {
      // back to what was scored (an undo while a score was out): nothing is on its way any more
      scoring = false;
      return;
    }
    const mine = ++scoreSeq;
    inFlight = true;
    scoring = true;
    try {
      const answer = await (body.pattern ? api.above(body) : body.items ? api.pattern(body).then(asScored) : api.score(body));
      // the clues changed meanwhile: the next answer is theirs
      if (mine === scoreSeq && !again) {
        result = answer;
        scoredKey = key;
        error = '';
      }
    } catch (failure) {
      if (mine === scoreSeq && !again) error = failure?.message || 'The clues could not be scored';
    } finally {
      inFlight = false;
      if (again) {
        again = false;
        void score();
      } else if (mine === scoreSeq) scoring = false;
    }
  }

  // -- the area's data -------------------------------------------------------------------

  function scheduleEstimate() {
    const key = `${areaKey}|${kinds.join(',')}`;
    if (!areaOk) {
      if (estimateTimer) cancel(estimateTimer);
      estimateTimer = null;
      estimateSeq += 1;
      estimate = null;
      estimating = false;
      estimatedKey = '';
      return;
    }
    if (key === estimatedKey) return;
    if (estimateTimer) cancel(estimateTimer);
    estimateTimer = later(() => {
      estimateTimer = null;
      void readEstimate(key);
    }, ESTIMATE_MS);
  }

  async function readEstimate(key) {
    const mine = ++estimateSeq;
    estimating = true;
    try {
      const answer = await api.estimate(area, kinds);
      if (mine !== estimateSeq) return;
      estimate = answer;
      estimatedKey = key;
      // all of it is cached already: loading it fetches nothing, so it needs no press
      if (!ready && !loading && answer?.tiles > 0 && answer.cached >= answer.tiles && !answer.too_big) void prepare();
    } catch (failure) {
      if (mine === estimateSeq) estimate = { error: failure?.message || 'The size could not be estimated' };
    } finally {
      if (mine === estimateSeq) estimating = false;
    }
  }

  /** Loads the area's data for the kinds the clues name: the press. */
  async function prepare() {
    if (!areaOk || loading) return;
    const asked = { key: areaKey, kinds: [...kinds] };
    loadError = '';
    pollMisses = 0;
    try {
      const answer = await api.prepare(area, asked.kinds);
      prepared = { ...answer, ...asked };
      coverage = null;
      // what the map showed was the area before's
      featureData = new Map();
      follow();
    } catch (failure) {
      loadError = failure?.message || 'The map data could not be loaded';
    }
  }

  function follow() {
    if (pollTimer) cancel(pollTimer);
    pollTimer = null;
    if (!prepared) return;
    if (loadingEnded(prepared.state)) {
      if (LOADED.has(prepared.state)) {
        if (coverageOn) void readCoverage();
        readFeatures();
        scheduleScore(0);
      } else if (FAILED.has(prepared.state)) loadError = prepared.error || prepared.reason || 'The map data could not be loaded';
      return;
    }
    const id = prepared.id;
    pollTimer = later(async () => {
      pollTimer = null;
      try {
        const answer = await api.status(id);
        if (prepared?.id !== id) return;
        pollMisses = 0;
        prepared = { ...prepared, ...answer };
        follow();
      } catch (failure) {
        if (prepared?.id !== id || !loading) return;
        pollMisses += 1;
        // a question gone unanswered is asked again, a little later each time, before it is said
        if (pollMisses < POLL_TRIES) follow();
        else {
          prepared = { ...prepared, state: 'failed' };
          loadError = failure?.message || 'The loading could not be followed';
        }
      }
    }, POLL_MS * 2 ** pollMisses);
  }

  /** Stops a loading: what came in stays cached. */
  async function stopLoading() {
    if (!prepared || !loading) return;
    const id = prepared.id;
    if (pollTimer) cancel(pollTimer);
    pollTimer = null;
    prepared = { ...prepared, state: 'cancelled' };
    try {
      await api.cancel(id);
    } catch {
      // the loading ends on its own; nothing waits for it here
    }
  }

  async function readCoverage() {
    if (!ready) return;
    const id = prepared.id;
    if (coverage?.id === id) return;
    try {
      const answer = await api.coverage(id);
      if (prepared?.id === id) coverage = { ...answer, id };
    } catch (failure) {
      if (prepared?.id === id) loadError = failure?.message || 'Where the map is thin could not be read';
    }
  }

  // -- what the map shows of a clue's kind ----------------------------------------------------

  /** The kinds and tags the eyes ask for, each once, with the colour of the first clue asking: `{ key, kind, tag, colour, ids }`. */
  const eyeLayers = $derived.by(() => {
    const out = new Map();
    for (const one of items) {
      if (!eyes.includes(one.id)) continue;
      const key = featureKey(one);
      if (out.has(key)) out.get(key).ids.push(one.id);
      else out.set(key, { key, kind: one.kind, tag: one.tag ?? null, ids: [one.id] });
    }
    return [...out.values()];
  });

  /** What a layer says while its features are on their way, and before the area's data is loaded. */
  const READING = Object.freeze({ status: 'reading' });
  const WAITING = Object.freeze({ status: 'waiting' });
  /** How long an answer that is not final (a pack being read, a pack wanted) waits before it is asked again. */
  const FEATURES_AGAIN_MS = 4000;

  /**
   * The layers the map shows: the eyes' kinds and tags with what is read of each. Built afresh only when one
   * of those changes, so an edit to a clue (a drag, a radius step) never sends the map its features again.
   */
  let shownLayers = [];
  const featureLayersNow = $derived.by(() => {
    const next = eyeLayers.map((layer) => ({ ...layer, data: ready ? (featureData.get(`${prepared.id}|${layer.key}`) ?? READING) : WAITING }));
    const same =
      next.length === shownLayers.length &&
      next.every((one, i) => one.key === shownLayers[i].key && one.data === shownLayers[i].data && one.ids.join() === shownLayers[i].ids.join());
    if (!same) shownLayers = next;
    return shownLayers;
  });

  function setFeatures(key, value) {
    const next = new Map(featureData);
    next.set(key, value);
    featureData = next;
  }

  /**
   * Whether an answer stands for good: features, or none on the map here. An empty answer with another word
   * (a country pack being read, one wanted) is asked again a little later, and whenever a pack lands.
   */
  const finalAnswer = (read) => read.total > 0 || !read.note || /^None on the map here/i.test(read.note);

  /** Reads what the eyes ask for and the loaded area holds, each once per loading unless its answer was not final. */
  function readFeatures() {
    if (!ready || !api.features) return;
    const id = prepared.id;
    for (const layer of eyeLayers) {
      const key = `${id}|${layer.key}`;
      const kept = featureData.get(key);
      if (kept && (kept.status !== 'done' || kept.final)) continue;
      if (kept && Date.now() - kept.at < FEATURES_AGAIN_MS) continue;
      if (!kept) setFeatures(key, READING);
      const query = layer.tag ? { tag: layer.tag } : { kind: layer.kind };
      api.features(id, query).then(
        (answer) => {
          if (prepared?.id !== id) return;
          const read = cleanFeatures(answer);
          const final = finalAnswer(read);
          setFeatures(key, { status: 'done', ...read, final, at: Date.now() });
          if (!final) later(readFeatures, FEATURES_AGAIN_MS);
        },
        (failure) => {
          if (prepared?.id === id) setFeatures(key, { status: 'failed', error: failure?.message || 'could not be read', features: [] });
        }
      );
    }
  }

  /** After anything the search depends on changed. */
  function touched({ areaMoved = false } = {}) {
    if (areaMoved && loading && prepared.key !== areaKey) void stopLoading();
    scheduleEstimate();
    scheduleScore();
    // a kind or a tag changed under an eye is read for it
    readFeatures();
  }

  // -- the photo ---------------------------------------------------------------------------

  async function readFacts(caseId, path, { adopt = true } = {}) {
    const mine = ++factsSeq;
    try {
      const told = await api.facts(caseId, path);
      if (mine !== factsSeq) return;
      facts = told ?? null;
      // a new photo's lens is the file's, when it says one, until the analyst ticks the zoom
      if (adopt && (told?.panorama?.degrees > 0 || told?.focal35_mm > 0) && !lens.zoom.length) lens = { ...lens, file: true };
    } catch {
      if (mine === factsSeq) facts = null;
    }
  }

  // -- saving ------------------------------------------------------------------------------

  /**
   * What a save sends (api/landmarks.py `SearchIn`). The lens keeps what the clues were read through,
   * the range and the picture's shape, so a search opened again lays its shapes where they were drawn;
   * the facing rides with it, as said about the photo.
   */
  function body() {
    const kept = area.length >= 3 ? areaJson(area) : null;
    return {
      picture: pictureJson(picture),
      lens: { ...cleanLens(lens), fov, aspect: Math.round(aspect * 1e4) / 1e4, facing },
      clues: clues.map((clue) => clueJson(clue, fov, view, { kept: true })).filter(Boolean),
      camera,
      checks,
      mode,
      above: { ...aboveJson(above), frame },
      ...(together.items.length ? { pattern: together } : {}),
      area: kept,
      laid,
      summary: summaryOf(result),
    };
  }

  async function refresh(caseId) {
    if (!caseId) {
      list = [];
      lastArea = [];
      lastAreaOf = '';
      return list;
    }
    try {
      const rows = await api.list(caseId);
      list = Array.isArray(rows) ? rows : (rows?.searches ?? []);
    } catch {
      list = [];
    }
    void readLastArea(caseId);
    return list;
  }

  /** How many of the newest searches are read for an area, at most. */
  const LAST_AREA_TRIES = 5;

  /** The area of the newest search that has one, read from the case once the list changes (no network). */
  async function readLastArea(caseId) {
    const names = list.slice(0, LAST_AREA_TRIES).map((row) => row.name);
    const key = `${caseId}|${names.join('|')}`;
    if (key === lastAreaOf) return;
    lastAreaOf = key;
    for (const name of names) {
      try {
        const kept = await api.read(caseId, name);
        if (lastAreaOf !== key) return;
        const points = areaPoints(kept?.area);
        if (points.length >= 3) {
          lastArea = points;
          return;
        }
      } catch {
        if (lastAreaOf !== key) return;
      }
    }
    lastArea = [];
  }

  /** A picture let go: the file this browser was reading is let go with it. */
  function letGo(before, after = null) {
    if (before?.url && before.url !== after?.url && before.url.startsWith('blob:')) dropUrl(before.url);
  }

  /** Everything let go: a new search. */
  function clear() {
    for (const timer of [scoreTimer, estimateTimer, pollTimer]) if (timer) cancel(timer);
    scoreTimer = estimateTimer = pollTimer = null;
    scoreSeq += 1;
    again = false;
    estimateSeq += 1;
    factsSeq += 1;
    if (loading) void api.cancel(prepared.id).catch(() => {});
    letGo(picture);
    picture = null;
    size = null;
    facts = null;
    keptAspect = null;
    lens = { zoom: [], file: false };
    facing = [];
    clues = [];
    focus = null;
    eyes = [];
    featureData = new Map();
    camera = DEFAULT_CAMERA;
    checks = [];
    edging = null;
    mode = 'ground';
    above = DEFAULT_ABOVE;
    together = DEFAULT_TOGETHER;
    aboveMeta = null;
    aboveSaid = '';
    metaSeq += 1;
    caseOf = null;
    caught = null;
    keptFrame = null;
    forget();
    area = [];
    estimate = null;
    estimating = false;
    prepared = null;
    loadError = '';
    result = null;
    scoring = false;
    error = '';
    selected = null;
    laid = null;
    coverage = null;
    name = '';
    bound = null;
    savedKey = null;
    scoredKey = '';
    estimatedKey = '';
  }

  return {
    get picture() {
      return picture;
    },
    get size() {
      return size;
    },
    get facts() {
      return facts;
    },
    get lens() {
      return lens;
    },
    get facing() {
      return facing;
    },
    get fov() {
      return fov;
    },
    /** What the file says of the lens, `{ projection, fov }`, or null. */
    get fileLens() {
      return said;
    },
    get aspect() {
      return aspect;
    },
    get clues() {
      return clues;
    },
    /** The clues as the routes take them (the Clue JSON V2), which the map and the results read. */
    get sent() {
      return sent;
    },
    get camera() {
      return camera;
    },
    /** What a stroke on the photo is read through (`lib/landmarks/draw.js` `viewOf`). */
    get view() {
      return view;
    },
    /** Where a clue stands on the plan, metres, or null for a clicked clue with no outline. */
    shapeOf(clue) {
      return shapeOf(clue, view);
    },
    get checks() {
      return checks;
    },
    get tool() {
      return tool;
    },
    get edging() {
      return edging;
    },
    get magnet() {
      return magnet;
    },
    /**
     * What no lens costs each point on the photo, degrees either way, while none is ticked; 0 with one. The
     * camera row and the coach both say this figure.
     */
    get lensCost() {
      if (lens.file || lens.zoom.length) return 0;
      const us = [];
      for (const clue of clues) {
        if (clue.how === 'click' && clue.click) us.push(clue.click.u);
        if (clue.how === 'photo' && clue.trace?.photo) for (const [u] of clue.trace.photo) us.push(Math.min(1, Math.max(0, u)));
      }
      return lensCostOf(us, fov);
    },
    get canUndo() {
      return past.length > 0;
    },
    get canRedo() {
      return future.length > 0;
    },
    /** 'ground' or 'above'. */
    get mode() {
      return mode;
    },
    /** What is said and traced of a frame seen from above. */
    get above() {
      return above;
    },
    /** A pattern: `{ items, radius_m, pairs }`. */
    get together() {
      return together;
    },
    /** What is clicked and drawn now: the clues from the ground, the elements from above. */
    get items() {
      return items;
    },
    /** The pattern a search from above sends, the frame's size included. */
    get pattern() {
      return pattern;
    },
    /** What the map and Look closer read of what was clicked or traced: the clues as sent, or the traced elements as the route takes them. */
    get sentItems() {
      return mode === 'above' ? searched.elements : mode === 'pattern' ? togetherRequest(together).items : sent;
    },
    /**
     * Every clue in the list's order, as the coach and the results number and name them: as sent, or for
     * one laying nothing on the ground, its id and kind alone.
     */
    get listed() {
      if (mode === 'above') return pattern.elements;
      if (mode === 'pattern') return together.items;
      return clues.map((clue, i) => readClues[i] ?? { id: clue.id, kind: clue.kind, how: clue.how, shape: null });
    },
    /** The ids of the clues left out of the score and the save: drawn over the horizon, nothing on the ground. */
    get skipped() {
      return mode === 'above' ? [] : skipped;
    },
    /** The pattern laid flat: `{ cam, laid, scale, error }`. */
    get aboveRead() {
      return aboveRead;
    },
    /** What the picture's file says for a search from above, `{ suggest, … }`, or null. */
    get aboveMeta() {
      return aboveMeta;
    },
    /** What was taken from the file, in a line ("From the file: drone at 120 m, facing 212°"), or ''. */
    get aboveSaid() {
      return aboveSaid;
    },
    /** The horizon on show: the ground's camera's, or the frame's from above. */
    get horizonNow() {
      return mode === 'above' ? above.horizon : camera.horizon;
    },
    /**
     * The image on screen as an address, for Look closer to lay it on the imagery: the case's picture, a
     * file this browser reads, or a video's moment as the photo pane caught it.
     */
    get frameUrl() {
      if (!picture) return null;
      if (picture.kind === 'video') return caught;
      return picture.url ?? (caseOf && picture.path ? fileUrl(caseOf, picture.path) : null);
    },
    get focus() {
      return focus;
    },
    get focused() {
      return clues.find((clue) => clue.id === focus) ?? null;
    },
    get area() {
      return area;
    },
    get areaOk() {
      return areaOk;
    },
    get areaProblem() {
      return area.length >= 3 ? areaProblem(area) : '';
    },
    get kinds() {
      return kinds;
    },
    get estimate() {
      return estimate;
    },
    get estimating() {
      return estimating;
    },
    get prepared() {
      return prepared;
    },
    get loading() {
      return loading;
    },
    get ready() {
      return ready;
    },
    get loadError() {
      return loadError;
    },
    /** The kinds the clues name that the data loaded for this area leaves out. */
    get unloaded() {
      if (!prepared || !LOADED.has(prepared.state) || prepared.key !== areaKey) return [];
      return kinds.filter((kind) => !prepared.kinds.includes(kind));
    },
    /** Whether the loading for this area was stopped, or failed. */
    get stopped() {
      return Boolean(prepared) && STOPPED.has(prepared.state) && prepared.key === areaKey;
    },
    get failed() {
      return Boolean(prepared) && FAILED.has(prepared.state) && prepared.key === areaKey;
    },
    get result() {
      return result;
    },
    get scoring() {
      return scoring;
    },
    /** Whether the result on show was scored before the last change, or for data no longer loaded. */
    get stale() {
      return Boolean(result) && (!scoreBody || JSON.stringify(scoreBody) !== scoredKey);
    },
    get error() {
      return error;
    },
    get selected() {
      return selected;
    },
    get laid() {
      return laid;
    },
    /** The clues whose kind or tag the map shows, by id. */
    get eyes() {
      return eyes;
    },
    /**
     * What the map shows of the kinds and tags asked: `{ key, kind, tag, ids, data }`, `data` the features
     * read (`{ status, features, total, truncated, source }`), or `{ status: 'waiting' }` before the map
     * data is loaded.
     */
    get featureLayers() {
      return featureLayersNow;
    },
    /**
     * A country pack landed for the area, or was removed: what the map shows of a tag and the score are read
     * again, since a tag the tiles lack reads from the pack now, or no more.
     */
    packChanged() {
      featureData = new Map();
      scoredKey = '';
      readFeatures();
      scheduleScore(0);
    },
    /** The map shows every feature of a clue's kind or tag in the area, or stops showing it. */
    toggleEye(id) {
      if (!items.some((one) => one.id === id)) return;
      eyes = eyes.includes(id) ? eyes.filter((one) => one !== id) : [...eyes, id];
      readFeatures();
    },
    get weaker() {
      return weaker;
    },
    setWeaker(on) {
      weaker = Boolean(on);
    },
    get coverageOn() {
      return coverageOn;
    },
    /** What the map draws of where the map is thin: only while it is asked for. */
    get coverage() {
      return coverageOn && ready && coverage?.id === prepared.id ? coverage : null;
    },
    get name() {
      return name;
    },
    get bound() {
      return bound;
    },
    get list() {
      return list;
    },
    /** The area of the case's newest search, where the map opens while this one has none. */
    get lastArea() {
      return lastArea;
    },
    /**
     * Where the map opens while this search has no area: `{ area }`, the case's last one, else `{ view }`,
     * the camera the other map tabs share while they share one (`mapSync`), else null.
     */
    openingFor({ mapSync = false, mapView = null } = {}) {
      if (lastArea.length >= 3) return { area: lastArea };
      return mapSync && Number.isFinite(mapView?.lat) && Number.isFinite(mapView?.lon) ? { view: mapView } : null;
    },
    /** Whether what is on screen differs from what the case keeps of it. */
    get dirty() {
      return Boolean(picture || items.length || area.length) && setupKey !== savedKey;
    },
    /** The body a save sends. */
    body,

    // -- the photo
    /**
     * A picture or video to read: one of the case's (`path`), or a file this browser reads (`url`).
     * Its clues go with the one before.
     */
    setPicture(item, caseId) {
      const before = picture;
      const same = pictureKey(before) !== null && pictureKey(before) === pictureKey(item);
      const named = item?.path ?? item?.url ?? '';
      picture = pictureKey(item)
        ? {
            path: item.path ?? null,
            url: item.path ? null : item.url,
            kind: item.kind === 'video' ? 'video' : 'image',
            at: Number(item.at) || 0,
            title: item.title || item.filename || named.split('/').pop(),
          }
        : null;
      letGo(before, picture);
      caseOf = caseId ?? null;
      if (!same) {
        // a pattern needs no photo: one changed beside it keeps the pattern, its looks and its undo
        const keeping = mode === 'pattern';
        clues = [];
        focus = keeping ? focus : null;
        eyes = keeping ? eyes.filter((id) => together.items.some((one) => one.id === id)) : [];
        camera = DEFAULT_CAMERA;
        checks = keeping ? checks.filter((check) => together.items.some((one) => one.id === check.clue)) : [];
        edging = null;
        above = DEFAULT_ABOVE;
        aboveSaid = '';
        caught = null;
        keptFrame = null;
        if (picture?.path && picture.kind === 'image' && caseId) void readMeta(caseId, picture.path);
        else {
          metaSeq += 1;
          aboveMeta = null;
        }
        if (keeping) {
          // what an undo brings back is the pattern's alone: the photo before's clues and camera stay gone
          const bare = (one) => ({ ...one, clues: [], camera: DEFAULT_CAMERA, above: DEFAULT_ABOVE });
          past = past.map(bare);
          future = future.map(bare);
          gesture = null;
        } else forget();
        // a new photo starts with the line out (the road the eye stands on says the most, or the frame's roads
        // from above); a pattern is not drawn, so nothing is armed there
        tool = picture && !keeping ? 'line' : null;
        size = null;
        facts = null;
        lens = { zoom: [], file: false };
        factsSeq += 1;
        if (picture?.path && caseId) void readFacts(caseId, picture.path);
      }
      touched();
    },
    /** The picture's own size, once it shows. */
    setSize(next) {
      if (!(next?.width > 0 && next?.height > 0)) return;
      if (size?.width === next.width && size?.height === next.height) return;
      size = { width: next.width, height: next.height };
      touched();
    },
    /** The moment of a video the clues are read on. */
    setFrame(at) {
      if (picture?.kind !== 'video') return;
      picture = { ...picture, at: Math.max(0, Number(at) || 0) };
    },
    setLens(next) {
      lens = cleanLens(next);
      touched();
    },
    setFacing(words) {
      facing = cleanFacing(words);
      touched();
    },

    // -- the clues
    // -- a pattern
    /** A thing added to the pattern: one of the kinds, or an OpenStreetMap tag under its kind. */
    addThing(kind, { tag = null } = {}) {
      if (together.items.length >= ITEMS_MAX) return null;
      // never the id a look at the imagery still names, so a new thing inherits no answer
      const item = cleanItem({ kind, tag }, [...together.items, ...checks.map((check) => ({ id: check.clue }))]);
      if (!item) return null;
      editTogether({ ...together, items: [...together.items, item] });
      focus = item.id;
      return item;
    },
    /** How close everything in the pattern stands, metres. */
    setRadius(metres) {
      const next = cleanTogether({ ...together, radius_m: metres });
      if (next.radius_m !== together.radius_m) editTogether({ ...together, radius_m: next.radius_m });
    },
    /** Two things held nearer than the rest: `{ a, b, within_m }`, added, changed (by its place) or let go (null). */
    setPair(index, pair) {
      const list = [...together.pairs];
      if (pair === null) list.splice(index, 1);
      else {
        const next = { ...list[index], ...pair };
        // a pair is two things: one side made the other is no change, never a pair let go unasked
        if (!next.a || !next.b || next.a === next.b) return;
        list[index] = next;
      }
      editTogether(cleanTogether({ ...together, pairs: list }));
    },
    addPair() {
      const [a, b] = together.items;
      if (!a || !b) return;
      editTogether(cleanTogether({ ...together, pairs: [...together.pairs, { a: a.id, b: b.id, within_m: Math.min(together.radius_m, 200) }] }));
    },

    /** A clue clicked on the photo (`click`), or off the frame on a `side`, an OpenStreetMap `tag` said with it. */
    addClue(kind, at = {}) {
      if (clues.length >= MAX_CLUES) return null;
      const tag = cleanTag(at.tag);
      const clue = { ...newClue(taken(), kind, at), ...(tag ? { tag } : {}) };
      edit([...clues, clue]);
      focus = clue.id;
      return clue;
    },
    /**
     * A stroke drawn on the photo (`how` 'photo', `[u, v]` shares) or the plan (`how` 'plan', metres) made a
     * clue: a 'point', a 'line' or a 'polygon', tidied unless `tidy` is false (Alt held), its kind the one
     * a shape is taken for unless said. A line drawn from the photo's foot near the middle is the one the
     * eye stands on.
     */
    addDrawn({ how, form, stroke, kind = null, tidy = true, tag = null, tolerance = null }) {
      if (mode === 'above') {
        if (above.elements.length >= 60 || form === 'point' || !(stroke?.length >= 2)) return null;
        const element = newElement(above.elements, { form, stroke, kind, tidy, frame, view: above.view });
        editAbove([...above.elements, element]);
        focus = element.id;
        return element;
      }
      if (clues.length >= MAX_CLUES || !stroke?.length) return null;
      const drawn = newDrawn(taken(), { how, form, stroke, kind, tidy, view, tolerance });
      if (!drawn) return null;
      const clue = cleanTag(tag) ? { ...drawn, tag: cleanTag(tag) } : drawn;
      edit([...clues, clue]);
      focus = clue.id;
      return clue;
    },
    /** A clicked clue dragged on the photo. */
    moveClue(id, click) {
      edit(clues.map((clue) => (clue.id === id && !clue.side ? { ...clue, click: { u: Math.min(1, Math.max(0, click.u)), v: Math.min(1, Math.max(0, click.v)) } } : clue)));
    },
    updateClue(id, patch) {
      if (mode === 'above') editAbove(above.elements.map((one) => (one.id === id ? patchedElement(one, patch) : one)));
      else if (mode === 'pattern') editTogether({ ...together, items: together.items.map((one) => (one.id === id ? (cleanItem({ ...one, ...patch }, together.items.filter((other) => other.id !== id)) ?? one) : one)) });
      else edit(clues.map((clue) => (clue.id === id ? patched(clue, patch) : clue)));
    },
    /**
     * A drawn clue's shape set on the plan, metres: held there from now on, the photo showing where it
     * would stand. Its trace and its raw stroke go, since they no longer say it.
     */
    reshape(id, points) {
      edit(
        clues.map((clue) => {
          if (clue.id !== id || !isDrawn(clue)) return clue;
          const now = shapeOf(clue, view);
          if (!now) return clue;
          const shape = { ...now, points: points.map(([x, y]) => [Math.round(x * 10) / 10, Math.round(y * 10) / 10]) };
          return stillOnEye(clue, { ...clue, how: 'plan', form: shape.kind, shape, trace: null, raw: null });
        })
      );
    },
    /**
     * A clue drawn on the photo, its trace edited there (shares of the photo), a road's other edge too when
     * given: it is read again through the camera.
     */
    retrace(id, photo, edge = null) {
      if (mode === 'above') return void editAbove(above.elements.map((one) => (one.id === id ? retraced(one, photo) : one)));
      const copy = (points) => points.map(([u, v]) => [u, v]);
      edit(
        clues.map((clue) =>
          clue.id === id && clue.how === 'photo' ? stillOnEye(clue, { ...clue, trace: { ...clue.trace, photo: copy(photo), ...(edge ? { edge: copy(edge) } : {}) }, raw: null }) : clue
        )
      );
    },
    /** The next line drawn on the photo is this road's other edge (null to stop waiting for it). */
    setEdging(id) {
      edging = takesEdge(clues.find((clue) => clue.id === id)) ? id : null;
    },
    /** A road drawn on the photo given its other edge (`[u, v]` shares): read as its centre line and width. */
    setEdge(id, stroke) {
      edging = null;
      if (!stroke?.length || stroke.length < 2) return;
      edit(clues.map((clue) => (clue.id === id && takesEdge(clue) ? withEdge(clue, stroke) : clue)));
    },
    /**
     * A clue drawn on the photo laid on the picture's edges, an edit of its own an undo takes back to the
     * stroke as drawn. Only while the stroke it was read from (`from`) is still the clue's: an answer
     * landing after the clue was edited, undone or deleted is dropped. Says whether it was taken.
     */
    snapTo(id, points, { from = null, part = 'photo' } = {}) {
      const clue = items.find((one) => one.id === id);
      if (!(clue?.how === 'photo' || clue?.how === 'frame') || !(points?.length >= 2) || (from && clue.trace?.[part] !== from)) return false;
      if (part === 'edge' && !clue.trace?.edge) return false;
      const next = (list) => list.map((one) => (one.id === id ? snappedTo(one, points, part) : one));
      if (mode === 'above') editAbove(next(above.elements));
      else edit(next(clues));
      return true;
    },
    /** A road's other edge let go: the road is read from its one line again. */
    dropEdge(id) {
      edit(clues.map((clue) => (clue.id === id && clue.trace?.edge ? { ...clue, trace: { photo: clue.trace.photo } } : clue)));
    },
    /** A drawn clue tidied, or kept as drawn, while its raw stroke is still here. */
    setTidy(id, on) {
      if (mode === 'above') {
        editAbove(above.elements.map((one) => (one.id === id && one.raw && one.smart !== Boolean(on) ? redrawnElement(one, Boolean(on), frame, above.view) : one)));
        return;
      }
      edit(clues.map((clue) => (clue.id === id && clue.raw && clue.smart !== Boolean(on) ? redrawn(clue, Boolean(on)) : clue)));
    },
    /**
     * A clue or a traced element switched off (left out of the search, still drawn and kept) or on again:
     * an edit an undo takes back, so the score follows at once either way.
     */
    setOff(id, off) {
      if (!items.some((one) => one.id === id && Boolean(one.off) !== Boolean(off))) return;
      const flip = (one) => {
        if (one.id !== id) return one;
        const next = { ...one };
        if (off) next.off = true;
        else delete next.off;
        return next;
      };
      if (mode === 'above') editAbove(above.elements.map(flip));
      else if (mode === 'pattern') editTogether({ ...together, items: together.items.map(flip) });
      else edit(clues.map(flip));
    },
    removeClue(id) {
      const at = items.findIndex((one) => one.id === id);
      if (at < 0) return;
      if (mode === 'above') editAbove(above.elements.filter((one) => one.id !== id));
      else if (mode === 'pattern') editTogether({ ...together, items: together.items.filter((one) => one.id !== id), pairs: together.pairs.filter((pair) => pair.a !== id && pair.b !== id) });
      else edit(clues.filter((clue) => clue.id !== id));
      if (focus === id) focus = items[Math.min(at, items.length - 1)]?.id ?? null;
    },
    setFocus(id) {
      focus = items.some((one) => one.id === id) ? id : null;
    },

    // -- the camera
    /**
     * The horizon, `{ v, roll }` on the photo, or null for a level camera. From above, it tilts the frame:
     * an oblique view read from it.
     */
    setHorizon(horizon) {
      if (mode === 'above') {
        if (horizon) sayAbove({ horizon: { v: horizon.v, roll: horizon.roll ?? 0 }, view: 'oblique' });
        else {
          // the tilt the horizon gave stays, set by hand from now on, so the frame stays oblique and readable
          const read = aboveRead.cam ? Math.round((aboveRead.cam.tilt * 180) / Math.PI) : null;
          sayAbove({ horizon: null, ...(above.view === 'oblique' ? { tilt_deg: read ?? above.tilt_deg ?? DEFAULT_TILT } : {}) });
        }
        return;
      }
      const next = cleanCamera({ ...camera, horizon });
      if (JSON.stringify(next) === JSON.stringify(camera)) return;
      record();
      camera = next;
      touched();
    },
    /** Where the eye stood ('standing', 'vehicle', 'roof', 'drone'), a drone's height typed. */
    setEye(eye, metres = null) {
      // another chip's height is not the drone's: its own, typed, or its default
      const next = cleanCamera({ ...camera, eye, eye_height_m: metres ?? (eye === camera.eye ? camera.eye_height_m : null) });
      if (JSON.stringify(next) === JSON.stringify(camera)) return;
      record();
      camera = next;
      touched();
    },

    // -- from above
    /**
     * From the ground or from above. Going above with nothing said yet takes what the drone's file says
     * (its view, tilt, turn, height and lens), and says so in a line.
     */
    setMode(next) {
      const now = ['above', 'pattern'].includes(next) ? next : 'ground';
      if (now === mode) return;
      const was = mode;
      mode = now;
      focus = null;
      edging = null;
      if (now === 'above' && (tool === 'point' || !tool)) tool = 'line';
      // a pattern is listed, not drawn
      if (now === 'pattern') tool = null;
      else if (was === 'pattern' && !tool && picture) tool = 'line';
      // a result answers the mode it was asked in: the other's, and any answer on its way, go
      scoreSeq += 1;
      again = false;
      result = null;
      scoredKey = '';
      scoring = false;
      selected = null;
      if (now === 'above') takeFile();
      touched();
    },
    /** What is said of the frame from above: `view`, `tilt_deg`, `horizon`, `lens`, `height_m`, `scale`, `turn`. */
    setAbove(patch) {
      sayAbove(patch ?? {});
      if (patch && Object.keys(patch).some((key) => ['view', 'tilt_deg', 'turn', 'height_m', 'lens'].includes(key))) aboveSaid = '';
    },
    /** A video's moment on show, caught as an image's address by the photo pane (null to let it go). */
    setShot(url) {
      caught = url ?? null;
    },

    // -- the hand
    setTool(id) {
      tool = cleanTool(id);
      // from above, everything is traced: nothing stands alone to click; a pattern is not drawn at all
      if ((mode === 'above' && tool === 'point') || mode === 'pattern') tool = null;
      if (tool !== 'line') edging = null;
    },
    setMagnet(on) {
      magnet = Boolean(on);
    },
    /** A drag begins: whatever it changes is one edit. */
    beginGesture() {
      gesture = snapshot();
    },
    /** A drag ends: kept to go back to when it changed something. */
    endGesture() {
      const start = gesture;
      gesture = null;
      if (!start || sameAs(start, snapshot())) return;
      past = [...past.slice(1 - UNDO_DEPTH), start];
      future = [];
    },
    undo() {
      if (!past.length) return;
      gesture = null;
      future = [...future, snapshot()];
      const to = past.at(-1);
      past = past.slice(0, -1);
      restore(to);
    },
    redo() {
      if (!future.length) return;
      gesture = null;
      past = [...past, snapshot()];
      const to = future.at(-1);
      future = future.slice(0, -1);
      restore(to);
    },

    // -- looks at the imagery
    /**
     * The analyst looked at the imagery where `clue` (an id) should stand from `spot` (`{ lat, lon }`):
     * 'yes' it is there, 'no' it is not, null to take the look back. A look at the same place for the
     * same clue stands in place of the one before.
     */
    setCheck(spot, clue, verdict) {
      const id = typeof clue === 'string' ? clue : clue?.id;
      const lat = Number(spot?.lat);
      const lon = Number(spot?.lon);
      if (!id || !Number.isFinite(lat) || !Number.isFinite(lon)) return;
      const here = { lat, lon };
      const others = checks.filter((check) => check.clue !== id || apart(check, here) > CHECK_SAME_M);
      checks = VERDICTS.has(verdict) ? cleanChecks([...others, { lat, lon, clue: id, verdict }]) : others;
      touched();
    },
    /** The look at the imagery for a clue from a spot, or null. */
    checkAt(spot, clue) {
      const id = typeof clue === 'string' ? clue : clue?.id;
      return checks.find((check) => check.clue === id && apart(check, spot) <= CHECK_SAME_M) ?? null;
    },

    // -- the map
    setArea(points) {
      const before = areaKey;
      area = areaPoints(points);
      touched({ areaMoved: before !== areaKey });
    },
    select(value) {
      selected = value ?? null;
    },
    setLaid(value) {
      laid = value ?? null;
    },
    setCoverage(on) {
      coverageOn = Boolean(on);
      if (coverageOn) void readCoverage();
    },
    prepare,
    stopLoading,
    score,

    // -- the case
    setName(value) {
      name = String(value ?? '');
    },
    refresh,
    /**
     * Keeps the setup in the case: under the name typed, under the one it is kept under, or under the
     * name the app gives a first save, numbered past the names taken (the Trash's too). A name typed
     * over the one kept renames it in place (`old`): the name is the file's. What changes while the
     * save is on its way stays unsaved.
     */
    async save(caseId) {
      const typed = name.trim();
      const sent = body();
      const sentKey = setupKey;
      const before = bound;
      let answer;
      if (!typed && !before) answer = await api.create(caseId, { ...sent, title: NAME_PREFIX });
      else if (before && typed && typed !== before) answer = await api.save(caseId, typed, { ...sent, old: before });
      else answer = await api.save(caseId, typed || before, sent);
      bound = answer?.name ?? (typed || before);
      if (name.trim() === typed) name = bound;
      savedKey = sentKey;
      await refresh(caseId);
      return answer;
    },
    /** Opens a search the case keeps, in place of the setup on screen. */
    async open(caseId, which) {
      const kept = await api.read(caseId, which);
      clear();
      const shot = kept?.picture;
      if (shot?.path) {
        picture = { path: shot.path, url: null, kind: shot.kind === 'video' ? 'video' : 'image', at: Number(shot.time) || 0, title: shot.title || shot.path.split('/').pop() };
        void readFacts(caseId, shot.path, { adopt: false });
      }
      keptAspect = kept?.lens?.aspect > 0 ? Number(kept.lens.aspect) : null;
      lens = cleanLens(kept?.lens);
      facing = cleanFacing(kept?.lens?.facing);
      laid = kept?.laid ?? null;
      camera = cleanCamera(kept?.camera);
      checks = cleanChecks(kept?.checks);
      mode = ['above', 'pattern'].includes(kept?.mode) ? kept.mode : 'ground';
      above = cleanAbove(kept?.above);
      together = cleanTogether(kept?.pattern);
      const sides = kept?.above?.frame;
      keptFrame = sides?.width > 0 && sides?.height > 0 ? { width: Math.round(sides.width), height: Math.round(sides.height) } : null;
      caseOf = caseId;
      if (shot?.path && shot.kind !== 'video') void readMeta(caseId, shot.path);
      // the clues are read back through the lens they were saved with, so their shapes land where they were
      const saved = kept?.lens?.fov;
      const through = saved?.min > 0 && saved?.max > 0 ? { min: saved.min, max: saved.max, projection: saved.projection === 'panorama' ? 'panorama' : 'camera' } : fov;
      clues = cluesFromJson(kept?.clues, viewOf({ camera, fov: through, aspect }));
      focus = items[0]?.id ?? null;
      tool = null;
      area = areaPoints(kept?.area);
      bound = kept?.name ?? which;
      name = bound;
      savedKey = setupKey;
      touched();
      return kept;
    },
    async remove(caseId, which) {
      await api.remove(caseId, which);
      // the search on screen is kept by none now, and its name waits in the Trash
      if (bound === which) {
        bound = null;
        savedKey = null;
        name = '';
      }
      await refresh(caseId);
    },
    clear,
    dispose() {
      for (const timer of [scoreTimer, estimateTimer, pollTimer]) if (timer) cancel(timer);
      scoreTimer = estimateTimer = pollTimer = null;
    },
  };
}

