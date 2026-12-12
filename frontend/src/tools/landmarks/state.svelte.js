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
import { areaJson, areaPoints, areaProblem, cleanView, FAILED, landmarksApi, LOADED, loadingEnded, STOPPED, viewParam } from '../../lib/landmarks/api.js';
import { canBeSure, fileLens, followDot, fovRange, GROUND_KINDS, isDrawn, kindOf, MAX_CLUES, neededKinds, newClue, noneOf, READ_LENS } from '../../lib/landmarks/clues.js';
import {
  aboveJson,
  cleanAbove,
  DEFAULT_TILT,
  cleanCamera,
  cleanTool,
  clueJson,
  cluesFromJson,
  DEFAULT_ABOVE,
  DEFAULT_CAMERA,
  cleanFitted,
  EYES,
  fittedFor,
  eyeFor,
  foundElements,
  fromFile,
  fromFileText,
  kindsFor,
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
import { needsSignature } from '../../lib/landmarks/api.js';
import { namedOf, namingPatch } from '../../lib/landmarks/named.js';
import { cleanNone, EMPTY, SCALE_ONLY, scaleRange, toRequest, UNSOUGHT } from '../../lib/landmarks/above/pattern.js';
import { readKey } from '../../lib/landmarks/spots.js';
import { frameJunctions, joinedEnds, meetsOthers, nextWord, saidFor, withWord } from '../../lib/landmarks/above/junctions.js';
import { fileUrl } from '../../lib/fileUrl.js';
import { cleanFacing } from '../../lib/horizon/find.js';
import { cleanZoom } from '../../lib/horizon/hints.js';
import { fovFromFocal35 } from '../../lib/horizon/camera.js';

/** The ways a clue or an element is named more closely than its kind, one at a time (`named.js`). */
const NAMINGS = ['tag', 'filter', 'query'];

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

/**
 * A lens as kept: the zoom words ticked, whether the file's own is used, the lens the search read that the
 * analyst took (`read`, degrees across), and whether the search tries lenses (`search`): it does while none
 * of the others says a lens, unless the analyst said it should not (then any lens, each bearing loose).
 */
export function cleanLens(lens) {
  const read = Math.round(Number(lens?.read));
  const file = Boolean(lens?.file);
  const zoom = cleanZoom(lens?.zoom ?? []);
  const taken = !file && read >= READ_LENS[0] && read <= READ_LENS[1] ? read : null;
  return { zoom, file, read: taken, search: (lens?.search ?? true) !== false && !file && !zoom.length && !taken };
}

/** Whether a lens is said: the file's, a zoom word ticked, or one the search read. Else any lens, or the search's tries. */
export const lensKnown = (lens) => Boolean(lens?.file || lens?.zoom?.length || lens?.read);

/**
 * Whether a picture looks like Street View, and why: its name or its source says so, or it is as wide as a
 * browser's view (a dashcam's 16:9 is not, nor are most screenshots pasted from a feed).
 */
export const STREET_ASPECT = [1.9, 2.2];
export function streetReason(picture, aspect) {
  if (!picture) return '';
  const wide = aspect >= STREET_ASPECT[0] && aspect < STREET_ASPECT[1];
  const named = /street ?view|google maps|maps\.google\.|google\.[a-z.]+\/maps/i.test(`${picture.title ?? ''} ${picture.source ?? ''}`);
  if (named) return 'its name says so';
  if (wide) return 'as wide as a browser’s view';
  return '';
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

/**
 * The kinds an item is read as on the map, each `{ kind }`: its own, an empty outline's what it rules out, none
 * for a vehicle (it gives the scale alone).
 */
const kindsOfItem = (one) =>
  one.kind === EMPTY ? noneOf(one.none).kinds.map((kind) => ({ kind })) : SCALE_ONLY.includes(one.kind) ? [] : [one];

/** A pasted filter on an address (`addr:housenumber`, `addr:street`...): read as a building's script. */
const ADDRESS = /["']?addr:/;
/** The script a pasted filter on an address is read with: every node, way and relation it names in the area. */
const addressQuery = (filter) => `nwr${filter}({{bbox}});\nout center;`;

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
  let lens = $state.raw(cleanLens(null));
  /**
   * The script editor, open: `{ query, kind, onuse }`, `onuse({ kind, query })` what Use as a thing does
   * (a pattern's thing added, or the clue the kind picker asked about named by it); null when closed.
   */
  let scripting = $state.raw(null);
  /** What the last script run gave, drawn on the map while the editor is open: `{ elements, style }`. */
  let scriptResult = $state.raw(null);
  /** A score stopped by the analyst, said until the next one starts. */
  let scoreStopped = $state(false);
  /** The things a pasted Overpass query named, offered first in the kind picker from the ground. */
  let queryThings = $state.raw([]);
  /** The picture the analyst said is not Street View, by its key: the offer stays away for it. */
  let streetSaidNo = $state(null);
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
  /** The last loading that came in: read on while another, for a new clue's kinds, is on its way or was stopped. */
  let lastLoaded = $state.raw(null);
  let loadError = $state('');
  let result = $state.raw(null);
  let scoring = $state(false);
  let error = $state('');
  /** What the map and the results light together (theirs to say what). */
  let selected = $state.raw(null);
  /**
   * From above, the frame read where the analyst clicked on the heat (`readHere`): `{ key, of, spot, error }`,
   * `of` the result it was read on, `spot` null while it is read. It stands while its key is the one picked.
   */
  let here = $state.raw(null);
  let hereSeq = 0;
  const hereNow = $derived(here && result && here.of === result && selected === here.key ? here : null);
  /** The result on show, with the place read where the analyst clicked (`here`), or why it could not be (`here_error`). */
  const shownResult = $derived(
    hereNow?.spot ? { ...result, here: hereNow.spot } : hereNow?.error ? { ...result, here_error: hereNow.error } : result
  );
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
  /**
   * The kinds the Map data layers show on the map, whatever the photo holds (the eyes under Map data): loaded
   * with the map data, never searched. For this sitting only, not saved.
   */
  let layerKinds = $state.raw([]);
  /** The roads seen from space on the map: null follows the default, on once the area holds some. */
  let seenOn = $state(null);
  /** The part of the area the map shows, `{ south, west, north, east }`: a kind too many to draw at once follows it. */
  let mapView = $state.raw(null);
  let viewTimer = null;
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
  // everything in a frame from above said traced: its houses are read too, so those untraced count; an empty
  // outline reads what it rules out
  const kinds = $derived(neededKinds(mode === 'above' ? [...items.flatMap(kindsOfItem), ...(above.complete ? [{ kind: 'buildings' }] : [])] : items));
  /** The kinds the layers show that the search does not read: loaded beside it, never searched. */
  const shownOnly = $derived(layerKinds.filter((kind) => !kinds.includes(kind)));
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
  /**
   * The loading the search reads for this area: the one asked once it is in, else the last one in. What is
   * loaded stays usable when a new clue asks for a kind it lacks: the score goes on, the engine saying the
   * clue whose data is not here, until the analyst loads what it needs.
   */
  const loadedNow = $derived(
    prepared && LOADED.has(prepared.state) && prepared.key === areaKey ? prepared : lastLoaded?.key === areaKey ? lastLoaded : null
  );
  /** Whether the area's map data is loaded: the search can run, though a new clue's kind may lack. */
  const ready = $derived(Boolean(loadedNow));
  /** Whether it holds every kind the clues name. */
  const complete = $derived(ready && kinds.every((kind) => loadedNow.kinds.includes(kind)));
  /** What a stroke on the photo is read through. */
  const view = $derived(viewOf({ camera, fov, aspect }));
  /**
   * The clues as the routes take them, which the score, the map and the results read. While the search
   * tries lenses or heights, a drawn clue goes with the give the analyst set, not the one an unsure lens
   * widens it to: the search reads it again through each lens it tries.
   */
  const searchesCamera = $derived(lens.search || camera.eye === 'unknown');
  const readClues = $derived(clues.map((clue) => clueJson(clue, fov, view, { kept: searchesCamera })));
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
  /**
   * How the drawn shapes were laid (api/landmarks.py `LaidWithIn`): the lens they were read through (the
   * middle of the range), its projection, the eye's height and what it stood on, and which of the two the
   * search is to try. One object for the score, the estimate and the load alike: the score tries what it is
   * let try, and the map is read as far as those tries lay the shapes (a camera said, a small margin).
   */
  const laidWith = $derived.by(() => {
    const searchLens = lens.search;
    const searchHeight = camera.eye === 'unknown';
    return {
      fov_deg: Math.round(((fov.min + fov.max) / 2) * 100) / 100,
      projection: fov.projection === 'panorama' ? 'panorama' : 'camera',
      eye_height_m: camera.eye_height_m,
      eye: searchHeight ? 'standing' : camera.eye,
      search_lens: searchLens,
      search_height: searchHeight,
    };
  });
  const scoreBody = $derived(
    !ready
      ? null
      : mode === 'pattern'
        ? together.items.some((one) => !one.off)
          ? { prepared: loadedNow.id, area: areaJson(area), ...togetherRequest(together), ...(checksSent.length ? { checks: checksSent } : {}) }
          : null
      : mode === 'above'
        ? searched.elements.length && aboveRead.scale
          ? { prepared: loadedNow.id, area: areaJson(area), pattern: toRequest(searched), ...(checksSent.length ? { checks: checksSent } : {}) }
          : null
        : sent.length
          ? {
              prepared: loadedNow.id,
              area: areaJson(area),
              clues: sent,
              laid_with: laidWith,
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

  // the lens goes with the camera: a preset that ticks one (Street View's wide) is taken back whole
  const snapshot = () => ({ clues, camera, lens, above, together });
  const sameAs = (a, b) => a.clues === b.clues && a.camera === b.camera && a.lens === b.lens && a.above === b.above && a.together === b.together;

  /** Before an edit: what stood is kept to go back to, unless a drag is under way (it keeps its start). */
  function record() {
    if (gesture) return;
    past = [...past.slice(1 - UNDO_DEPTH), snapshot()];
    future = [];
  }

  function restore(to) {
    clues = to.clues;
    camera = to.camera;
    if (to.lens) lens = to.lens;
    above = to.above;
    together = to.together;
    if (!items.some((one) => one.id === focus)) focus = items.at(-1)?.id ?? null;
    touched();
  }

  /** The elements traced from above edited as one: kept to go back to first. */
  function editAbove(elements) {
    record();
    // a word on lines that meet goes with a line that goes, so a line drawn later under its id inherits none
    above = { ...above, elements, junctions: saidFor(above.junctions, elements) };
    touched();
  }

  /** A pattern edited: kept to go back to first. */
  function editTogether(next) {
    record();
    together = next;
    touched();
  }

  /** A traced line with its ends laid onto the lines of its kind they stop within reach of. */
  function withEndsJoined(element) {
    if (!meetsOthers({ ...element, off: false })) return element;
    const others = above.elements.filter((one) => one.id !== element.id);
    const points = joinedEnds(element.trace.photo, element.kind, others, frame);
    return points === element.trace.photo || JSON.stringify(points) === JSON.stringify(element.trace.photo) ? element : { ...element, trace: { photo: points } };
  }

  /** Where the lines traced from above meet, as the search will read them, with the analyst's word on each. */
  const junctionsNow = $derived(mode === 'above' ? frameJunctions(above.elements, frame, above.junctions) : []);

  /** What is said of a frame seen from above changed, its traced elements kept as they are. */
  function sayAbove(patch) {
    const said = cleanAbove({ ...aboveJson(above), ...patch, elements: [] });
    const next = { ...said, elements: above.elements };
    if (JSON.stringify(aboveJson(next)) === JSON.stringify(aboveJson(above))) return;
    record();
    above = next;
    touched();
  }

  /**
   * An element's patch: a kind its form takes (a tag read as a kind its form does not take leaves the kind
   * as it was), what names it more closely (a tag, a filter or a query, the last said standing), whether the
   * map may lack it, a width on the frame (a share of its width) or on the ground.
   */
  function patchedElement(element, said) {
    const patch = namingPatch(said);
    const next = { ...element };
    // any change the analyst makes says they looked at it: no longer the app's find (`{ found: false }` only that)
    delete next.found;
    if (patch.kind && kindsFor(element.form).includes(patch.kind)) next.kind = patch.kind;
    if (NAMINGS.some((key) => key in patch)) {
      for (const key of NAMINGS) delete next[key];
      Object.assign(next, namedOf(patch));
    }
    if ('mapped' in patch) {
      if (patch.mapped === 'maybe') next.mapped = 'maybe';
      else delete next.mapped;
    }
    // a vehicle gives the scale alone and an empty outline rules out: named by nothing more, never missing
    // from a map that does not hold it
    if (UNSOUGHT.includes(next.kind)) {
      for (const key of [...NAMINGS, 'mapped']) delete next[key];
    }
    // what an empty outline rules out: no building until said otherwise; another kind says nothing of it
    if (next.kind === EMPTY) next.none = cleanNone('none' in patch ? patch.none : next.none);
    else delete next.none;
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
  function patched(clue, said) {
    // a tag, a filter or a query named lets the other two go
    const patch = namingPatch(said);
    const next = { ...clue, ...patch };
    for (const key of ['tag', 'filter', 'query', 'floors', 'height_m']) if (next[key] === null) delete next[key];
    // storeys and a height are a building's alone
    if (next.kind !== 'buildings') {
      delete next.floors;
      delete next.height_m;
    }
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
    scoreStopped = false;
    try {
      const answer = await (body.pattern ? api.above(body) : body.items ? api.pattern(body).then(asScored) : api.score(body));
      // the clues changed meanwhile: the next answer is theirs
      if (mine === scoreSeq && !again) {
        result = answer;
        scoredKey = key;
        error = '';
        // a country pack still read for the area: what it holds comes in a moment, searched then
        if (answer?.reading) {
          later(() => {
            if (result !== answer || scoredKey !== key) return;
            scoredKey = '';
            scheduleScore(0);
          }, READING_AGAIN_MS);
        }
      }
    } catch (failure) {
      // the data read before was let go for the load under way (the app keeps room for one more): the
      // score follows once it is in, nothing said wrong meanwhile
      if (lostToLoad(failure, body.prepared)) {
        if (mine === scoreSeq) error = '';
      } else if (mine === scoreSeq && !again) error = failure?.message || 'The clues could not be scored';
    } finally {
      inFlight = false;
      if (again) {
        again = false;
        void score();
      } else if (mine === scoreSeq) scoring = false;
    }
  }

  /**
   * Whether an answer says the loading it read is gone while another is under way (the app lets the one
   * before go to make room, `409`): it is then no longer read, and what follows waits for the new one.
   */
  function lostToLoad(failure, id) {
    if (failure?.status !== 409 || !loading) return false;
    if (lastLoaded?.id === id) lastLoaded = null;
    return true;
  }

  /**
   * A score under way stopped by the analyst: the scripts it runs are stopped on the app's side (every
   * Overpass query, `{ run: "all" }`) and its answer, when it comes, is dropped. The next edit scores again.
   */
  async function stopScoring() {
    if (!scoring) return;
    scoreSeq += 1;
    again = false;
    scoring = false;
    scoreStopped = true;
    try {
      await api.cancelQueries?.();
    } catch {
      // nothing ran on the app's side, or it stopped already: the answer is dropped all the same
    }
  }

  /**
   * The frame read from above where the analyst clicked on the heat, on the body the result on show was asked
   * with: picked at once, its answer standing as the picked spot. A newer click, another pick or a new result
   * drops it, and an answer that comes after.
   */
  async function readHere(key, at) {
    let body = null;
    try {
      body = scoredKey ? JSON.parse(scoredKey) : null;
    } catch {
      body = null;
    }
    if (!result || !body?.pattern || !api.aboveAt) return;
    const of = result;
    const mine = ++hereSeq;
    here = { key, of, spot: null, error: '' };
    selected = key;
    try {
      const spot = await api.aboveAt({ ...body, lat: at.lat, lon: at.lon });
      if (mine !== hereSeq || result !== of) return;
      here = spot && typeof spot === 'object' && Array.isArray(spot.ground) ? { key, of, spot, error: '' } : { key, of, spot: null, error: 'Nothing could be read there' };
    } catch (failure) {
      if (mine !== hereSeq || result !== of) return;
      here = { key, of, spot: null, error: failure?.message || 'Nothing could be read there' };
    }
  }

  // -- the area's data -------------------------------------------------------------------

  /**
   * What the area's data is read for, as estimate and prepare take it: the clues switched on, or the
   * pattern's things with its radius, the kinds, tags and reach read off them on the app's side; from
   * above, the kinds traced. Nothing asked reads every kind.
   */
  const needs = $derived(
    withShown(
      mode === 'pattern'
        ? together.items.some((one) => !one.off)
          ? { pattern: togetherRequest(together) }
          : {}
        : mode === 'above'
          ? searched.elements.length
            ? { kinds, elements: toRequest(searched).elements }
            : { kinds }
          : sent.length
            ? { clues: sent, laid_with: laidWith }
            : {}
    )
  );
  /** What is read with the kinds the layers show beside it: a load asked for nothing reads every kind already. */
  function withShown(asked) {
    if (!shownOnly.length || !Object.keys(asked).length) return asked;
    return { ...asked, kinds: [...new Set([...(asked.kinds ?? []), ...shownOnly])] };
  }
  /** Whether the data loaded holds the kinds the clues name and those the layers show. */
  const loadedAll = $derived(complete && shownOnly.every((kind) => loadedNow.kinds.includes(kind)));
  /** What of the needs moves the load: each clue's kind, name and how far it reaches, coarsely, so a drag does not weigh it again. */
  const needsKey = $derived(JSON.stringify(needsSignature(needs)));
  /** The area loaded for this area, whose id an estimate names to say what it lacks. */
  const loadedHere = $derived(loadedNow?.id ?? null);

  function scheduleEstimate() {
    const key = `${areaKey}|${needsKey}|${loadedHere ?? ''}`;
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
      const answer = await api.estimate(area, needs, loadedHere);
      if (mine !== estimateSeq) return;
      estimate = answer;
      estimatedKey = key;
      // all of it is cached already: loading it fetches nothing, so it needs no press
      if (!loadedAll && !loading && answer?.tiles > 0 && answer.cached >= answer.tiles && !answer.too_big) void prepare();
    } catch (failure) {
      if (mine === estimateSeq) estimate = { error: failure?.message || 'The size could not be estimated' };
    } finally {
      if (mine === estimateSeq) estimating = false;
    }
  }

  /** Loads the area's data for the kinds the clues name: the press. */
  async function prepare() {
    if (!areaOk || loading) return;
    const asked = { key: areaKey, kinds: [...new Set([...kinds, ...shownOnly])] };
    loadError = '';
    pollMisses = 0;
    try {
      const answer = await api.prepare(area, needs);
      prepared = { ...answer, ...asked };
      // what the map showed was the area before's; the same area's stays while more of it loads
      if (lastLoaded?.key !== areaKey) {
        coverage = null;
        featureData = new Map();
      }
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
        carryScore(lastLoaded, prepared);
        lastLoaded = prepared;
        if (coverageOn) void readCoverage();
        readFeatures();
        scheduleScore(0);
        // weighed again against what is loaded now: what a new clue would lack is said from here on
        scheduleEstimate();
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

  /**
   * A load that only brought more to show (the layers' kinds) over the same area: the answer on show was read
   * from data holding every kind the search reads, so it stands for the new loading rather than being
   * searched again.
   */
  function carryScore(before, now) {
    if (!result || !scoredKey || !before || before.key !== now.key || before.id === now.id) return;
    if (!kinds.every((kind) => before.kinds.includes(kind) && now.kinds.includes(kind))) return;
    const scored = JSON.parse(scoredKey);
    if (scored?.prepared !== before.id) return;
    scoredKey = JSON.stringify({ ...scored, prepared: now.id });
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
    const id = loadedNow.id;
    if (coverage?.id === id) return;
    try {
      const answer = await api.coverage(id);
      if (loadedNow?.id === id) coverage = { ...answer, id };
    } catch (failure) {
      if (loadedNow?.id === id) loadError = failure?.message || 'Where the map is thin could not be read';
    }
  }

  // -- what the map shows of a clue's kind ----------------------------------------------------

  /** The kinds and tags the eyes ask for, each once, with the colour of the first clue asking: `{ key, kind, tag, colour, ids }`. */
  const eyeLayers = $derived.by(() => {
    const out = new Map();
    for (const one of items) {
      if (!eyes.includes(one.id)) continue;
      // an empty outline's eye shows what it rules out, the area's buildings or roads
      for (const looked of one.kind === EMPTY ? kindsOfItem(one) : [one]) {
        const key = featureKey(looked);
        if (out.has(key)) out.get(key).ids.push(one.id);
        else out.set(key, { key, kind: looked.kind, tag: looked.tag ?? null, filter: looked.filter ?? null, query: looked.query ?? null, ids: [one.id] });
      }
    }
    // the kinds the Map data layers show, each once, a clue's eye on the same kind sharing it
    for (const kind of layerKinds) {
      const key = `kind:${kind}`;
      if (!out.has(key)) out.set(key, { key, kind, tag: null, filter: null, query: null, ids: [] });
    }
    return [...out.values()];
  });

  /** What a layer says while its features are on their way, and before the area's data is loaded. */
  const READING = Object.freeze({ status: 'reading' });
  const WAITING = Object.freeze({ status: 'waiting' });
  /** What a layer of a kind the loaded data lacks says: the weight of the load that brings it, once weighed. */
  const lackingNow = $derived(Object.freeze({ status: 'lacking', megabytes: Number(estimate?.lacks?.megabytes) > 0 ? Number(estimate.lacks.megabytes) : null }));
  /** How long an answer that is not final (a pack being read, a pack wanted) waits before it is asked again. */
  const FEATURES_AGAIN_MS = 4000;
  /** How long a search made while a country pack is read for the area waits before it is made again. */
  const READING_AGAIN_MS = 4000;
  /** How long the map rests on a view before what it shows of a dense kind is read for it. */
  const VIEW_MS = 300;

  /**
   * The layers the map shows: the eyes' kinds and tags with what is read of each. Built afresh only when one
   * of those changes, so an edit to a clue (a drag, a radius step) never sends the map its features again.
   */
  let shownLayers = [];
  const featureLayersNow = $derived.by(() => {
    const next = eyeLayers.map((layer) => ({
      ...layer,
      data: !ready ? WAITING : !loadedNow.kinds.includes(layer.kind) ? lackingNow : (featureData.get(`${loadedNow.id}|${layer.key}`) ?? READING),
    }));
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

  /**
   * Reads what the eyes ask for and the loaded area holds, each once per loading unless its answer was not
   * final. A kind too many to draw over the whole area at once (its first answer cut) is dense: from then on
   * it is read for the part of the area the map shows, again each time the map settles elsewhere, what was
   * drawn staying until the new answer comes.
   */
  function readFeatures() {
    if (!ready || !api.features) return;
    const id = loadedNow.id;
    const here = mapView ? viewParam(mapView) : null;
    for (const layer of eyeLayers) {
      // a kind the loaded data lacks is said so, not read: its features come with the next load
      if (!loadedNow.kinds.includes(layer.kind)) continue;
      const key = `${id}|${layer.key}`;
      const kept = featureData.get(key);
      const dense = kept?.status === 'done' && kept.dense;
      if (dense) {
        if (!here || kept.view === here || kept.asking === here) continue;
        setFeatures(key, { ...kept, asking: here });
      } else {
        if (kept && (kept.status !== 'done' || kept.final)) continue;
        if (kept && Date.now() - kept.at < FEATURES_AGAIN_MS) continue;
        if (!kept) setFeatures(key, READING);
      }
      const asked = dense ? here : null;
      const query = layer.query ? { query: layer.query } : layer.filter ? { filter: layer.filter } : layer.tag ? { tag: layer.tag } : { kind: layer.kind };
      api.features(id, query, asked ? mapView : null).then(
        (answer) => {
          if (loadedNow?.id !== id) return;
          // the map moved on while this view was read: the next answer stands
          if (asked && featureData.get(key)?.asking !== asked) return;
          const read = cleanFeatures(answer);
          const final = finalAnswer(read);
          const nowDense = Boolean(asked) || read.truncated;
          setFeatures(key, { status: 'done', ...read, final, at: Date.now(), dense: nowDense, view: asked, asking: null });
          if (!final) later(readFeatures, FEATURES_AGAIN_MS);
          // cut over the whole area: read again for what the map shows
          else if (nowDense && !asked && mapView) readFeatures();
        },
        (failure) => {
          // let go for the load under way: read again from the new one once it is in
          if (lostToLoad(failure, id)) return;
          if (loadedNow?.id !== id) return;
          // a view that failed leaves what was drawn, to be asked again with the next move
          if (asked) {
            const now = featureData.get(key);
            if (now?.asking === asked) setFeatures(key, { ...now, asking: null });
            return;
          }
          setFeatures(key, { status: 'failed', error: failure?.message || 'could not be read', features: [] });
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
      if (adopt && (told?.panorama?.degrees > 0 || told?.focal35_mm > 0) && !lens.zoom.length) lens = { ...lens, file: true, read: null };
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
      // an eye of unknown height is kept beside the lens, the camera holding the height it was read at
      lens: { ...cleanLens(lens), fov, aspect: Math.round(aspect * 1e4) / 1e4, facing, ...(camera.eye === 'unknown' ? { eye: 'unknown' } : {}) },
      clues: clues.map((clue) => clueJson(clue, fov, view, { kept: true })).filter(Boolean),
      camera: camera.eye === 'unknown' ? { ...camera, eye: 'standing' } : camera,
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
    lens = cleanLens(null);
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
    lastLoaded = null;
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
    // the script editor, its results and a pasted query's things were this search's: none outlives it
    scripting = null;
    scriptResult = null;
    queryThings = [];
    streetSaidNo = null;
    scoreStopped = false;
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
    /** Whether the lens is said (the file's, a zoom word, or one the search read); unknown, the search tries lenses. */
    get lensKnown() {
      return lensKnown(lens);
    },
    /** What the search is let try of the camera: the lens, the eye's height. */
    get searched() {
      return { lens: lens.search, eye: camera.eye === 'unknown' };
    },
    /** What the search read of what it tried at the best place, `{ fov_deg?, eye_height_m? }`, or null. */
    get fitted() {
      return mode === 'ground' ? fittedFor(result?.spots?.[0]?.fitted, { lens: lens.search, eye: camera.eye === 'unknown' }) : null;
    },
    /**
     * Why the picture may be Street View or a dashcam, '' when it does not look like one, when Street View
     * is already picked, or once the analyst said no: offered, never taken without asking.
     */
    get streetLike() {
      if (mode !== 'ground' || camera.eye === 'vehicle' || streetSaidNo === pictureKey(picture)) return '';
      return streetReason(picture, aspect);
    },
    /** The analyst said the picture is not Street View: the offer goes for this picture. */
    notStreet() {
      streetSaidNo = pictureKey(picture);
    },
    /**
     * What the search read taken as said: the lens about its degrees, the eye at the camera whose height
     * it is (or that height typed). One undo step for both.
     */
    useFitted(read) {
      const said = cleanFitted(read);
      if (!said) return;
      const lensNext = said.fov_deg ? cleanLens({ read: said.fov_deg }) : lens;
      let cameraNext = camera;
      if (said.eye_height_m) {
        const { eye, metres } = eyeFor(said.eye_height_m);
        cameraNext = cleanCamera({ ...camera, eye, eye_height_m: metres });
      }
      if (JSON.stringify(lensNext) === JSON.stringify(lens) && JSON.stringify(cameraNext) === JSON.stringify(camera)) return;
      record();
      lens = lensNext;
      camera = cameraNext;
      touched();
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
    /** Whether the area's map data is loaded, a new clue's kind perhaps not yet: the search runs on it. */
    get ready() {
      return ready;
    },
    /** Whether the loaded data holds every kind the clues name. */
    get complete() {
      return complete;
    },
    /** The loading the search reads, by id, or null: its counts are the tag picker's. */
    get loadedId() {
      return loadedNow?.id ?? null;
    },
    /** The clues, elements or things whose kind the loaded data lacks, by id: they wait for the next load. */
    get waiting() {
      // a vehicle is never loaded: it waits for nothing; an empty outline waits for what it rules out
      return ready ? items.filter((one) => kindsOfItem(one).some(({ kind }) => !loadedNow.kinds.includes(kind))).map((one) => one.id) : [];
    },
    get loadError() {
      return loadError;
    },
    /** The kinds the clues name that the data loaded for this area leaves out. */
    get unloaded() {
      return ready ? kinds.filter((kind) => !loadedNow.kinds.includes(kind)) : [];
    },
    /** Whether the loading for this area was stopped, or failed. */
    get stopped() {
      return Boolean(prepared) && STOPPED.has(prepared.state) && prepared.key === areaKey;
    },
    get failed() {
      return Boolean(prepared) && FAILED.has(prepared.state) && prepared.key === areaKey;
    },
    /** The answer on show; from above, with the frame read where the analyst clicked (`here`) while it is picked. */
    get result() {
      return shownResult;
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
      // a click read on a result no longer on show picks nothing
      return readKey(selected)?.list === 'here' && !hereNow ? null : selected;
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
    /** The kinds the data loaded for this area holds, none before it is loaded. */
    get loadedKinds() {
      return ready ? loadedNow.kinds : [];
    },
    /** The kinds the Map data layers show on the map, whatever the photo holds. */
    get layerKinds() {
      return layerKinds;
    },
    /** The kinds the layers show that the data loaded lacks: they come with the next load. */
    get layersLacking() {
      return ready ? shownOnly.filter((kind) => !loadedNow.kinds.includes(kind)) : [];
    },
    /** Shows a kind on the map from the Map data layers, or stops: a kind not loaded is weighed for the next load. */
    toggleLayer(kind) {
      if (!GROUND_KINDS.some((one) => one.id === kind)) return;
      layerKinds = layerKinds.includes(kind) ? layerKinds.filter((one) => one !== kind) : [...layerKinds, kind];
      scheduleEstimate();
      readFeatures();
    },
    /** Every layer on, the roads seen from space with them, or every one off. */
    showAllLayers(on) {
      layerKinds = on ? GROUND_KINDS.map((one) => one.id) : [];
      seenOn = Boolean(on);
      scheduleEstimate();
      readFeatures();
    },
    /** Whether the roads seen from space are asked on the map: null follows the default. */
    get seenOn() {
      return seenOn;
    },
    setSeen(on) {
      seenOn = Boolean(on);
    },
    /** The part of the area the map shows, `{ south, west, north, east }`, or null before the map settles. */
    get mapView() {
      return mapView;
    },
    /** The map settled on another view: the kinds too many to draw at once are read for it, a moment after. */
    setMapView(bounds) {
      const next = cleanView(bounds);
      if (!next || (mapView && viewParam(next) === viewParam(mapView))) return;
      mapView = next;
      if (viewTimer) cancel(viewTimer);
      viewTimer = later(() => {
        viewTimer = null;
        readFeatures();
      }, VIEW_MS);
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
      return coverageOn && ready && coverage?.id === loadedNow.id ? coverage : null;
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
    /** The area of the case's newest search, where the map lands while this one has none and no other map tab has looked anywhere. */
    get lastArea() {
      return lastArea;
    },
    /**
     * Where the plan's ground is read while this search has no area, in the order the map lands
     * (`lib/map/sharedView.js` `ledElsewhere`): `{ view }`, where another map tab looks while they share one
     * camera (`mapSync`), else `{ area }`, the case's last one, else this map's own shared camera, else null.
     */
    openingFor({ mapSync = false, mapView = null } = {}) {
      const shared = mapSync && Number.isFinite(mapView?.lat) && Number.isFinite(mapView?.lon) ? { view: mapView } : null;
      if (shared && mapView.by !== 'landmarks') return shared;
      if (lastArea.length >= 3) return { area: lastArea };
      return shared;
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
            // where a paste came from, which may say it is a Street View capture
            ...(item.source ? { source: String(item.source) } : {}),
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
        lens = cleanLens(null);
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
    /** The lens said, an edit an undo takes back. */
    setLens(next) {
      const said = cleanLens(next);
      if (JSON.stringify(said) === JSON.stringify(lens)) return;
      record();
      lens = said;
      touched();
    },
    setFacing(words) {
      facing = cleanFacing(words);
      touched();
    },

    // -- the clues
    // -- a pattern
    /** A thing added to the pattern: one of the kinds, or an OpenStreetMap tag under its kind. */
    addThing(kind, { tag = null, filter = null, query = null } = {}) {
      if (together.items.length >= ITEMS_MAX) return null;
      // never the id a look at the imagery still names, so a new thing inherits no answer
      const item = cleanItem({ kind, tag, filter, query }, [...together.items, ...checks.map((check) => ({ id: check.clue }))]);
      if (!item) return null;
      editTogether({ ...together, items: [...together.items, item] });
      focus = item.id;
      return item;
    },
    /**
     * A pasted Overpass query read as things (`/api/landmarks/filters/parse`): in a pattern, its things
     * and pairs take the pattern's place, one undo step; from the ground, they wait in the kind picker to be
     * clicked where the photo shows them. Answers the things taken and those left out, `{ taken, left }`.
     */
    takeQuery(parsed) {
      const things = Array.isArray(parsed?.things) ? parsed.things : [];
      const left = (Array.isArray(parsed?.skipped) ? parsed.skipped : []).map((one) => ({ text: String(one?.text ?? ''), why: String(one?.why ?? '') }));
      const usable = [];
      for (const thing of things) {
        if (kindOf(thing?.kind)) usable.push(thing);
        // an address stands on a house: read as a script, which reads the addresses a filter's index leaves out
        else if (ADDRESS.test(thing?.filter ?? '')) usable.push({ ...thing, kind: 'buildings', tag: null, filter: null, query: addressQuery(thing.filter) });
        else left.push({ text: thing?.filter ?? thing?.tag ?? '', why: 'it reads as none of the eight kinds: run it with Script…' });
      }
      if (mode !== 'pattern') {
        queryThings = usable.slice(0, ITEMS_MAX).map((thing) => ({ kind: thing.kind, ...namedOf(thing), label: String(thing.label || thing.name || '') }));
        return { taken: queryThings.length, left };
      }
      const items = [];
      const ids = new Map();
      for (const thing of usable.slice(0, ITEMS_MAX)) {
        const item = cleanItem({ kind: thing.kind, ...namedOf(thing) }, [...items, ...checks.map((check) => ({ id: check.clue }))]);
        if (!item) continue;
        ids.set(thing.id, item.id);
        items.push(item);
      }
      if (!items.length) return { taken: 0, left };
      const pairs = (Array.isArray(parsed?.pairs) ? parsed.pairs : []).filter((pair) => ids.has(pair?.a) && ids.has(pair?.b)).map((pair) => ({ ...pair, a: ids.get(pair.a), b: ids.get(pair.b) }));
      editTogether(cleanTogether({ ...together, items, pairs }));
      focus = items[0].id;
      return { taken: items.length, left };
    },
    /** The things a pasted query named, waiting in the kind picker for a click on the photo. */
    get queryThings() {
      return queryThings;
    },
    /** The script editor, or null: `{ query, kind, onuse }`. */
    get scripting() {
      return scripting;
    },
    /** Opens the script editor on a query (or none), what Use as a thing does said by `onuse`. */
    openScript({ query = '', kind = null, onuse = null } = {}) {
      scripting = { query: String(query ?? ''), kind, onuse };
    },
    closeScript() {
      scripting = null;
      scriptResult = null;
    },
    /** What a script run gave, drawn on the map: `{ elements, style }`, or null to clear it. */
    get scriptResult() {
      return scriptResult;
    },
    setScriptResult(answer) {
      scriptResult = answer?.elements ? { elements: answer.elements, style: Array.isArray(answer.style) ? answer.style : [] } : null;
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
      const clue = { ...newClue(taken(), kind, at), ...namedOf(at) };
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
    addDrawn({ how, form, stroke, kind = null, tidy = true, tag = null, filter = null, query = null, tolerance = null }) {
      if (mode === 'above') {
        if (above.elements.length >= 60 || form === 'point' || !(stroke?.length >= 2)) return null;
        const made = newElement(above.elements, { form, stroke, kind, tidy, frame, view: above.view, tag, filter, query });
        // a line's end released near another line of its kind is laid onto it: a T drawn is a T read
        const element = meetsOthers(made) ? { ...made, trace: { photo: joinedEnds(made.trace.photo, made.kind, above.elements, frame) } } : made;
        editAbove([...above.elements, element]);
        focus = element.id;
        return element;
      }
      if (clues.length >= MAX_CLUES || !stroke?.length) return null;
      const drawn = newDrawn(taken(), { how, form, stroke, kind, tidy, view, tolerance });
      if (!drawn) return null;
      const clue = { ...drawn, ...namedOf({ tag, filter, query }) };
      edit([...clues, clue]);
      focus = clue.id;
      return clue;
    },
    /**
     * What the app found on the frame from above (`POST /api/landmarks/trace` op `find`) added as elements
     * marked found, in one edit an undo takes back; those still marked found from a reading before go
     * (`replace`), the analyst's own and those they touched stay. Says how many were added.
     */
    addFound(found, { replace = true } = {}) {
      if (mode !== 'above') return 0;
      const next = foundElements(above.elements, found, { replace });
      const added = next.filter((one) => one.found).length;
      if (!added && next.length === above.elements.length) return 0;
      editAbove(next);
      return added;
    },
    /**
     * Where the lines traced from above meet: `[{ id, kind, at, elements, state }]` (`above/junctions.js`),
     * `at` in shares of the frame. Empty from the ground and in a pattern.
     */
    get junctions() {
      return junctionsNow;
    },
    /** A junction pressed: lines read or said to meet only pass, and the other way round; one edit. */
    sayJunction(id) {
      const junction = junctionsNow.find((one) => one.id === id);
      if (!junction || junction.elements.length < 2) return;
      sayAbove({ junctions: withWord(above.junctions, junction, nextWord(junction.state)) });
    },
    /**
     * A traced line's ends laid onto a line of its kind they were let go within reach of, as a drag ends:
     * part of the drag's own edit.
     */
    joinEnds(id) {
      const element = above.elements.find((one) => one.id === id);
      if (mode !== 'above' || element?.form !== 'line') return;
      const joined = withEndsJoined(element);
      if (joined !== element) editAbove(above.elements.map((one) => (one.id === id ? joined : one)));
    },
    /** A clicked clue dragged on the photo. */
    moveClue(id, click) {
      edit(clues.map((clue) => (clue.id === id && !clue.side ? { ...clue, click: { u: Math.min(1, Math.max(0, click.u)), v: Math.min(1, Math.max(0, click.v)) } } : clue)));
    },
    updateClue(id, patch) {
      if (mode === 'above') editAbove(above.elements.map((one) => (one.id === id ? patchedElement(one, patch) : one)));
      else if (mode === 'pattern') editTogether({ ...together, items: together.items.map((one) => (one.id === id ? (cleanItem({ ...one, ...namingPatch(patch) }, together.items.filter((other) => other.id !== id)) ?? one) : one)) });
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
      if (mode === 'above') editAbove(next(above.elements).map((one) => (one.id === id ? withEndsJoined(one) : one)));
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
    /**
     * Where the eye stood ('standing', 'vehicle', 'roof', 'drone', 'unknown'), a drone's height typed. A
     * camera that says its lens (Street View's wide one) ticks it, unless the file says the lens.
     */
    setEye(eye, metres = null) {
      // another chip's height is not the drone's: its own, typed, or its default
      const next = cleanCamera({ ...camera, eye, eye_height_m: metres ?? (eye === camera.eye ? camera.eye_height_m : null) });
      const wants = EYES.find((one) => one.id === next.eye)?.lens;
      const lensNext = wants && !lens.file ? cleanLens({ zoom: wants }) : lens;
      if (JSON.stringify(next) === JSON.stringify(camera) && JSON.stringify(lensNext) === JSON.stringify(lens)) return;
      record();
      camera = next;
      lens = lensNext;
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
    /** A spot or a place picked, by its key (`lib/landmarks/spots.js`); a click on the heat from above (`hereKey`) is read there. */
    select(value) {
      const read = readKey(value);
      if (read?.list === 'here') return void readHere(value, read.at);
      hereSeq += 1;
      here = null;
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
    stopScoring,
    /** Whether more places tie at the best level than are shown: a reading at the first is one among them. */
    get bestTied() {
      return Boolean(result?.tied);
    },
    /** Whether the analyst stopped the last score before its answer came. */
    get scoreStopped() {
      return scoreStopped;
    },
    /** Whether the score asked runs a script (a clue or a thing named by a query): it may take a while, and can be stopped. */
    get scoreRunsScripts() {
      const listed = scoreBody?.clues ?? scoreBody?.items ?? scoreBody?.pattern?.elements ?? [];
      return listed.some((one) => Boolean(one?.query));
    },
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
      camera = cleanCamera(kept?.lens?.eye === 'unknown' ? { ...kept?.camera, eye: 'unknown' } : kept?.camera);
      checks = cleanChecks(kept?.checks);
      mode = ['above', 'pattern'].includes(kept?.mode) ? kept.mode : 'ground';
      const keptAbove = cleanAbove(kept?.above);
      above = { ...keptAbove, junctions: saidFor(keptAbove.junctions, keptAbove.elements) };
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
      for (const timer of [scoreTimer, estimateTimer, pollTimer, viewTimer]) if (timer) cancel(timer);
      scoreTimer = estimateTimer = pollTimer = viewTimer = null;
    },
  };
}

