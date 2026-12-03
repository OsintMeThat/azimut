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
 */
import { areaJson, areaPoints, areaProblem, FAILED, landmarksApi, LOADED, loadingEnded, STOPPED } from '../../lib/landmarks/api.js';
import { canBeSure, clueJson, cluesFromJson, fileLens, fovRange, MAX_CLUES, neededKinds, newClue } from '../../lib/landmarks/clues.js';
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

/** A lens as kept: the zoom words ticked, and whether the file's own is used. */
export function cleanLens(lens) {
  return { zoom: cleanZoom(lens?.zoom ?? []), file: Boolean(lens?.file) };
}

/** The places a search keeps of its answer (engine/landmarks/searches.py `SPOTS_KEPT`). */
export const SPOTS_KEPT = 5;

/** What a search keeps of its answer: how many clues, the most any place matched, the first places. */
export function summaryOf(result) {
  if (!result || !Number.isFinite(result.of)) return null;
  const spots = (result.spots ?? []).slice(0, SPOTS_KEPT).map(({ lat, lon, heading, matched, of }) => ({ lat, lon, heading: heading ?? null, matched, of }));
  const best = Math.min(result.of, Math.max(0, result.levels?.[0]?.matched ?? 0, ...spots.map((spot) => spot.matched ?? 0)));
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
  let coverage = $state.raw(null);
  /** The search's name as the header shows it, the name it is kept under, and what was kept. */
  let name = $state('');
  let bound = $state(null);
  let savedKey = $state(null);
  let list = $state.raw([]);
  /** The clues the result on show was scored with. */
  let scoredKey = $state('');

  const aspect = $derived(size?.width > 0 && size?.height > 0 ? size.width / size.height : keptAspect > 0 ? keptAspect : 16 / 9);
  /** What the file says of the lens: a stitched panorama's span, or its focal as degrees across. */
  const said = $derived(fileLens(facts, facts?.focal35_mm > 0 ? fovFromFocal35(facts.focal35_mm, aspect) : null));
  const fov = $derived(fovRange(lens, { aspect, file: said }));
  const areaKey = $derived(JSON.stringify(areaJson(area)));
  const kinds = $derived(neededKinds(clues));
  const areaOk = $derived(area.length >= 3 && !areaProblem(area));
  const loading = $derived(Boolean(prepared) && !loadingEnded(prepared.state));
  const ready = $derived(
    Boolean(prepared) && LOADED.has(prepared.state) && prepared.key === areaKey && kinds.every((kind) => prepared.kinds.includes(kind))
  );
  const scoreBody = $derived(
    ready && clues.length
      ? { prepared: prepared.id, area: areaJson(area), clues: clues.map((clue) => clueJson(clue, fov)), ...(facing.length ? { facing } : {}) }
      : null
  );
  /** What the analyst set, as words they chose: the file's lens landing later changes no clue of theirs. */
  const setupKey = $derived(JSON.stringify({ picture: pictureKey(picture), at: picture?.at ?? 0, lens, facing, clues, area: areaJson(area), laid }));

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

  // -- scoring ---------------------------------------------------------------------------

  function scheduleScore(wait = RESCORE_MS) {
    if (scoreTimer) cancel(scoreTimer);
    scoreTimer = null;
    if (!scoreBody) {
      // nothing to score: an answer on its way is about clues that are gone
      if (!clues.length) {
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
    if (key === scoredKey && result) return;
    const mine = ++scoreSeq;
    inFlight = true;
    scoring = true;
    try {
      const answer = await api.score(body);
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

  /** After anything the search depends on changed. */
  function touched({ areaMoved = false } = {}) {
    if (areaMoved && loading && prepared.key !== areaKey) void stopLoading();
    scheduleEstimate();
    scheduleScore();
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
      clues: clues.map((clue) => clueJson(clue, fov)),
      area: kept,
      laid,
      summary: summaryOf(result),
    };
  }

  async function refresh(caseId) {
    if (!caseId) {
      list = [];
      return list;
    }
    try {
      const rows = await api.list(caseId);
      list = Array.isArray(rows) ? rows : (rows?.searches ?? []);
    } catch {
      list = [];
    }
    return list;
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
    /** Whether what is on screen differs from what the case keeps of it. */
    get dirty() {
      return Boolean(picture || clues.length || area.length) && setupKey !== savedKey;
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
      if (!same) {
        clues = [];
        focus = null;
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
    addClue(kind, at = {}) {
      if (clues.length >= MAX_CLUES) return null;
      const clue = newClue(clues, kind, at);
      clues = [...clues, clue];
      focus = clue.id;
      touched();
      return clue;
    },
    moveClue(id, click) {
      clues = clues.map((clue) => (clue.id === id && !clue.side ? { ...clue, click: { u: Math.min(1, Math.max(0, click.u)), v: Math.min(1, Math.max(0, click.v)) } } : clue));
      touched();
    },
    updateClue(id, patch) {
      clues = clues.map((clue) => {
        if (clue.id !== id) return clue;
        const next = { ...clue, ...patch };
        if (!canBeSure(next.kind)) next.sure = false;
        return next;
      });
      touched();
    },
    removeClue(id) {
      const at = clues.findIndex((clue) => clue.id === id);
      if (at < 0) return;
      clues = clues.filter((clue) => clue.id !== id);
      if (focus === id) focus = clues[Math.min(at, clues.length - 1)]?.id ?? null;
      touched();
    },
    setFocus(id) {
      focus = clues.some((clue) => clue.id === id) ? id : null;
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
      // the clues are read back through the lens they were saved with, so their shapes land where they were
      const saved = kept?.lens?.fov;
      const through = saved?.min > 0 && saved?.max > 0 ? { min: saved.min, max: saved.max, projection: saved.projection === 'panorama' ? 'panorama' : 'camera' } : fov;
      clues = cluesFromJson(kept?.clues, through);
      focus = clues[0]?.id ?? null;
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

