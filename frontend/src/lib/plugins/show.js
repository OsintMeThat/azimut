/**
 * A tool put on screen in a given state for a plugin (`host.show(target)`), the way the
 * app's own navigation puts it there: the handoff the tool takes up (`uiState`), then
 * the tool, so the switch is an entry Back returns from (lib/backButton.js). Nothing is
 * pressed for the analyst, and a tool holding unsaved work asks before it moves, as it
 * does for any other way in.
 *
 * Every item is named as Azimut's HTTP API names it, and read through that API before
 * anything moves: a file by its case path, a proof, a Landmarks search by its name, a
 * lead or a place by its id. An unknown view, a missing item or a target that says too
 * little answers `{ shown: false, reason }`, and nothing moves. Never throws.
 *
 *   { view: 'media', path, at? }      the file in the Media viewer, under the plugins'
 *                                     panels; a video or a sound stands paused at `at`
 *                                     seconds. Any move to another tool closes it
 *   { view: 'inspect', path, at? }    the picture or the video in Inspect, a video at `at`
 *   { view: 'satellite', lat, lon, zoom?, source?, date? }
 *                                     the map there; `source` a provider id of
 *                                     `/api/satellite/providers`; `date` only with
 *                                     `esri-wayback`: a release number of
 *                                     `/api/satellite/wayback/releases`, or a day, which
 *                                     shows the last release published by then
 *   { view: 'landmarks', search }     a search the case keeps, by its name, opened with
 *                                     its heat and its spots
 *   { view: 'sun', lat, lon, when }   Sun and moon there: a day, a local time there
 *                                     (`2024-05-01T06:30`) or an instant with its offset
 *   { view: 'proof', name }           a proof opened in Geo Proof
 *   { view: 'geolocate', lead }       a lead of the scene being geolocated: the map on
 *                                     it, the scene's reference window open
 *   { view: 'geolocate', place }      a place of the case by its entity id: the map on it
 *   { view: 'note', note, line?, read? }
 *                                     a note of the Notebook by its id (`case` for the case
 *                                     notes) at a line counted from 0, read as its page
 *                                     (`read: true`) or to write in (`read: false`); with no
 *                                     `read`, the way the Notebook is set
 *   { view: 'library', library }      the Notebook read on a library's cover, by its id as
 *                                     `/api/cases/{case}/libraries` lists it, or `folders`
 *   { view: 'wall', name }            a wall of the case opened in Wall
 */
import { api } from '../api.js';
import { VIEWABLE_KINDS } from '../fileViewer.js';
import { goWithScene } from '../geolocating.svelte.js';
import { zoneAt } from '../localZone.js';
import { openEntity } from '../navigate.js';
import { dialogOpen } from '../overlayStack.js';
import { caseState, uiState } from '../state.svelte.js';
import { zonedFields } from '../timeline.js';
import { WAYBACK_ID } from '../wayback.js';
import { holdSeek } from '../../tools/inspect/handoff.js';
import { setReading } from '../notes/libraries.svelte.js';
import { noteEndpoint } from '../notes/noteDoc.svelte.js';

export const SHOW_VIEWS = Object.freeze(['media', 'inspect', 'satellite', 'landmarks', 'sun', 'proof', 'geolocate', 'note', 'library', 'wall']);

const finite = (value) => typeof value === 'number' && Number.isFinite(value);
const onEarth = (lat, lon) => finite(lat) && finite(lon) && Math.abs(lat) <= 90 && Math.abs(lon) <= 180;
const text = (value) => (typeof value === 'string' ? value.trim() : '');
const no = (reason) => ({ shown: false, reason });
const base = (caseId) => `/api/cases/${encodeURIComponent(caseId)}`;

/** A read that answers null for an item that is not there, and throws anything else. */
async function found(path) {
  try {
    return await api.get(path);
  } catch (error) {
    if (error?.status === 404) return null;
    throw error;
  }
}

/** The case open now, or null. */
function openCase() {
  return caseState.current?.id ?? null;
}

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const WALL = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(:\d{2}(\.\d+)?)?$/;
const ZONED = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2}(\.\d+)?)?(Z|[+-]\d{2}:?\d{2})$/i;
const pad = (value) => String(value).padStart(2, '0');

/**
 * `when` as Sun and moon takes it: the local day at the point and the local hour there
 * (`HH:MM`), or null hour for a bare day. An instant with an offset is read on the
 * point's own clock (`GET /api/geo/zone`). Null when `when` is none of the three.
 */
export async function localWhen(when, at, lookup = zoneAt) {
  const said = text(when);
  if (DAY.test(said)) return { date: said, time: null };
  const wall = WALL.exec(said);
  if (wall) return { date: wall[1], time: wall[2] };
  if (!ZONED.test(said)) return null;
  const instant = Date.parse(said);
  if (!Number.isFinite(instant)) return null;
  const zone = await lookup(at);
  if (!zone) return { error: 'the time zone at that point could not be read' };
  const local = zonedFields(instant, zone);
  return { date: `${local.year}-${pad(local.month)}-${pad(local.day)}`, time: `${pad(local.hour)}:${pad(local.minute)}` };
}

/** The Wayback release `date` names: its number, or the last one published by that day. */
async function waybackRelease(date) {
  const { releases = [] } = await api.get('/api/satellite/wayback/releases');
  const number = typeof date === 'number' ? date : /^\d+$/.test(text(date)) ? Number(text(date)) : null;
  if (number !== null) return releases.some((entry) => entry.release === number) ? number : undefined;
  if (!DAY.test(text(date))) return undefined;
  // newest first: the first one published on or before the day
  return releases.find((entry) => String(entry.date ?? '') <= text(date))?.release;
}

async function showMedia(target, into) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const path = text(target.path);
  if (!path) return no('a file is named by its case path, as /api/cases/{case}/media lists it');
  if (target.at != null && !(finite(target.at) && target.at >= 0)) return no('at is a number of seconds');
  const item = await found(`${base(caseId)}/media/item?path=${encodeURIComponent(path)}`);
  if (!item) return no(`no file at ${path} in this case`);
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  if (into === 'inspect') {
    if (item.kind !== 'image' && item.kind !== 'video') return no('Inspect opens pictures and videos');
    return () => {
      if (item.kind === 'video' && finite(target.at)) holdSeek(path, target.at);
      uiState.inspectPath = path;
      uiState.tool = 'inspect';
    };
  }
  if (!VIEWABLE_KINDS.has(item.kind)) return no('the viewer shows pictures, videos and sounds');
  const timed = (item.kind === 'video' || item.kind === 'audio') && finite(target.at);
  return () => {
    uiState.viewMedia = {
      path,
      forPlugin: true, // under the panel of the plugin that asked, not over it
      ...(timed ? { at: target.at } : {}),
      item: {
        path, kind: item.kind, title: item.title ?? null, filename: item.filename ?? path.split('/').pop(),
        thumbnail: item.thumbnail ?? null, thumb_state: item.thumb_state ?? null,
      },
    };
    uiState.tool = 'media';
  };
}

async function showSatellite(target) {
  const { lat, lon, zoom } = target;
  if (!onEarth(lat, lon)) return no('lat and lon name a point on Earth');
  if (zoom != null && !finite(zoom)) return no('zoom is a number');
  const source = target.source == null ? null : text(target.source);
  if (source === '') return no('source is a provider id, as /api/satellite/providers lists it');
  let release;
  if (source) {
    const providers = await api.get('/api/satellite/providers');
    if (!providers.some((provider) => provider.id === source)) return no(`no imagery source ${source} here; /api/satellite/providers lists them`);
  }
  if (target.date !== undefined && target.date !== null) {
    if (source !== WAYBACK_ID) {
      return no(`a date is taken with source ${WAYBACK_ID} only: a Sentinel day spends Copernicus quota, so the analyst picks it on the map`);
    }
    release = await waybackRelease(target.date);
    if (release === undefined) return no('no Wayback release by that number or published by that day');
  }
  return () => {
    uiState.gotoCoords = {
      lat,
      lon,
      ...(finite(zoom) ? { zoom: Math.min(22, Math.max(1, zoom)) } : {}),
      ...(source ? { provider: source } : {}),
      ...(release !== undefined ? { release } : {}),
    };
    uiState.tool = 'satellite';
  };
}

async function showLandmarks(target) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const name = text(target.search);
  if (!name) return no('a search is named as /api/cases/{case}/landmarks lists it');
  const kept = await found(`${base(caseId)}/landmarks/${encodeURIComponent(name)}`);
  if (!kept) return no(`no Landmarks search named ${name} in this case`);
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  return () => {
    uiState.openLandmarks = kept.name ?? name;
    uiState.tool = 'landmarks';
  };
}

async function showSun(target) {
  const { lat, lon } = target;
  if (!onEarth(lat, lon)) return no('lat and lon name a point on Earth');
  const local = await localWhen(target.when, { lat, lon });
  if (!local) return no('when is a day (2024-05-01), a local time there (2024-05-01T06:30) or an instant with its offset');
  if (local.error) return no(local.error);
  // as Coords & Sky hands it over (tools/coordinates/SkyPanel.svelte)
  return () => {
    uiState.gotoCoords = { lat, lon };
    uiState.skyAt = { lat, lon, date: local.date, ...(local.time ? { time: local.time } : {}) };
    uiState.tool = 'satellite';
  };
}

async function showProof(target) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const name = text(target.name);
  if (!name) return no('a proof is named as /api/cases/{case}/proofs lists it');
  if (!(await found(`${base(caseId)}/proofs/${encodeURIComponent(name)}`))) return no(`no proof named ${name} in this case`);
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  return () => {
    uiState.openProof = name;
    uiState.tool = 'proof';
  };
}

async function showGeolocate(target) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const lead = text(target.lead);
  const place = text(target.place);
  if (Boolean(lead) === Boolean(place)) return no('geolocate takes a lead id or a place id');
  if (lead) {
    const gathered = await api.get(`${base(caseId)}/geolocating/gathered`);
    if (!gathered?.geolocating) return no('no scene is being geolocated, and a lead belongs to one');
    const one = (gathered.leads ?? []).find((row) => row.id === lead);
    if (!one) return no(`no lead ${lead} on the scene being geolocated`);
    if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
    return () => goWithScene('satellite', { lat: one.lat, lon: one.lon }, gathered.geolocating);
  }
  const chain = await found(`${base(caseId)}/entities/${encodeURIComponent(place)}/chain`);
  const entity = chain?.entity;
  if (entity?.type !== 'place') return no(`no place ${place} in this case`);
  if (!onEarth(Number(entity.attrs?.lat), Number(entity.attrs?.lon))) return no('that place has no point to show');
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  // as the case's own Open of a place: the map flown there at its zoom and its turn
  return () => openEntity(entity, true);
}

async function showNote(target) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const note = text(target.note);
  if (!note) return no('a note is named by its id, or case for the case notes');
  const line = target.line ?? null;
  if (line !== null && !(Number.isInteger(line) && line >= 0)) return no('line counts the note\'s lines from 0');
  if (target.read !== undefined && typeof target.read !== 'boolean') return no('read is true (its page) or false (to write in)');
  // the case notes are read at /notes, the others at /notes/{id}
  if (!(await found(noteEndpoint(encodeURIComponent(caseId), note === 'case' ? null : encodeURIComponent(note))))) return no(`no note ${note} in this case`);
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  // as the app's own Open of a note (`navigate.openNotebook`), the Notebook read or written first
  return () => {
    if (typeof target.read === 'boolean') setReading({ read: target.read });
    const noteId = note === 'case' ? null : note;
    uiState.openNotebook = line === null ? { noteId } : { noteId, line };
    uiState.tool = 'notebook';
  };
}

async function showLibrary(target) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const library = text(target.library);
  if (!library) return no('a library is named by its id as /api/cases/{case}/libraries lists it, or folders');
  if (library !== 'folders') {
    const listed = await api.get(`${base(caseId)}/libraries`);
    if (!(listed?.items ?? []).some((item) => item.id === library)) return no(`no library ${library} in this case`);
  }
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  return () => {
    setReading({ read: true });
    uiState.openNotebook = { library };
    uiState.tool = 'notebook';
  };
}

async function showWall(target) {
  const caseId = openCase();
  if (!caseId) return no('no case is open');
  const name = text(target.name);
  if (!name) return no('a wall is named as /api/cases/{case}/walls lists it');
  const kept = await found(`${base(caseId)}/walls/${encodeURIComponent(name)}`);
  if (!kept) return no(`no wall named ${name} in this case`);
  if (caseState.current?.id !== caseId) return no('another case was opened meanwhile');
  return () => {
    uiState.openWall = kept.name ?? name;
    uiState.tool = 'wall';
  };
}

const SHOWERS = {
  media: (target) => showMedia(target, 'media'),
  inspect: (target) => showMedia(target, 'inspect'),
  satellite: showSatellite,
  landmarks: showLandmarks,
  sun: showSun,
  proof: showProof,
  geolocate: showGeolocate,
  note: showNote,
  library: showLibrary,
  wall: showWall,
};

/**
 * Put `target` on screen. Each view reads what it names first and answers the move to
 * make, the handoff and the tool in one step, or why it cannot. `moved` is told just
 * before the app moves, so the host can keep what the move makes the page do (a scroll
 * to the file) from passing for the analyst's own hand.
 */
export async function showTarget(target, { moved = () => {} } = {}) {
  try {
    if (!target || typeof target !== 'object') return no('show takes { view, … }');
    const shower = Object.hasOwn(SHOWERS, target.view) ? SHOWERS[target.view] : null;
    if (!shower) return no(`no view ${String(target.view)}; there are ${SHOW_VIEWS.join(', ')}`);
    const move = await shower(target);
    if (typeof move !== 'function') return move;
    if (dialogOpen()) return no('a dialog is open over the app');
    moved();
    move();
    return { shown: true };
  } catch (error) {
    return no(error?.message || String(error));
  }
}
