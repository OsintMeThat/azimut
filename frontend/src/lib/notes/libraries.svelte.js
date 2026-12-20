/**
 * The case's libraries as the Notebook holds them (`api/libraries.py`), and the reading
 * choices kept in this browser.
 *
 * Every library of the case is read at once: they are shelves and note ids, small. A change
 * made while arranging shows at once and is saved whole a moment later, one save at a time
 * per library, the last state winning, so a run of drops is one or two writes. A save that
 * fails says so and keeps the library as it is on screen, to be saved by the next change.
 */
import { api } from '../api.js';
import { body } from './libraries.js';

export const libraryState = $state({
  caseId: '',
  items: [],
  loaded: false,
  error: '',
  /** Ids of the libraries with a save under way or waiting. */
  saving: [],
  /** The last save that failed, said by the cover, or ''. */
  saveError: '',
});

const SAVE_DELAY = 450;
const timers = new Map();
const running = new Map();
const waiting = new Map();

export async function loadLibraries(caseId) {
  if (!caseId) return;
  if (libraryState.caseId !== caseId) {
    libraryState.caseId = caseId;
    libraryState.items = [];
    libraryState.loaded = false;
  }
  try {
    const result = await api.get(`/api/cases/${caseId}/libraries`);
    if (libraryState.caseId !== caseId) return;
    // a library being saved keeps what is on screen: the answer would undo the last drops
    const pending = new Set(libraryState.saving);
    const kept = new Map(libraryState.items.map((item) => [item.id, item]));
    libraryState.items = (result.items ?? []).map((item) => (pending.has(item.id) && kept.has(item.id) ? kept.get(item.id) : item));
    libraryState.error = '';
  } catch (error) {
    if (libraryState.caseId === caseId) libraryState.error = error.message;
  } finally {
    if (libraryState.caseId === caseId) libraryState.loaded = true;
  }
}

export function libraryById(id) {
  return libraryState.items.find((item) => item.id === id) ?? null;
}

/** Make a library; it is listed first and returned once the case keeps it. */
export async function createLibrary(caseId, library) {
  const made = await api.post(`/api/cases/${caseId}/libraries`, body(library));
  if (libraryState.caseId === caseId) libraryState.items = [made, ...libraryState.items.filter((item) => item.id !== made.id)];
  return made;
}

/** Show a library as changed now, and save it whole a moment later. */
export function changeLibrary(caseId, library) {
  if (!library?.id || library.builtIn) return;
  const at = libraryState.items.findIndex((item) => item.id === library.id);
  const next = { ...library, updated_at: new Date().toISOString() };
  if (at >= 0) libraryState.items[at] = next;
  else libraryState.items = [next, ...libraryState.items];
  if (!libraryState.saving.includes(library.id)) libraryState.saving = [...libraryState.saving, library.id];
  clearTimeout(timers.get(library.id));
  timers.set(library.id, setTimeout(() => { timers.delete(library.id); void save(caseId, library.id); }, SAVE_DELAY));
}

/** Save now whatever waits (leaving the Notebook, switching case). */
export function flushLibraries() {
  for (const [id, timer] of timers) {
    clearTimeout(timer);
    timers.delete(id);
    void save(libraryState.caseId, id);
  }
}

async function save(caseId, id) {
  if (running.has(id)) { waiting.set(id, caseId); return; }
  const library = libraryById(id);
  if (!library || libraryState.caseId !== caseId) { done(id); return; }
  const task = api.put(`/api/cases/${caseId}/libraries/${id}`, body(library))
    .then((saved) => {
      libraryState.saveError = '';
      // what the server said of it, unless it changed again meanwhile
      if (!waiting.has(id) && !timers.has(id) && libraryState.caseId === caseId) {
        const at = libraryState.items.findIndex((item) => item.id === id);
        if (at >= 0) libraryState.items[at] = saved;
      }
    })
    .catch((error) => { libraryState.saveError = `${library.title}: ${error.message}`; })
    .finally(() => {
      running.delete(id);
      if (waiting.has(id)) {
        const next = waiting.get(id);
        waiting.delete(id);
        void save(next, id);
      } else if (!timers.has(id)) done(id);
    });
  running.set(id, task);
  await task;
}

function done(id) {
  libraryState.saving = libraryState.saving.filter((one) => one !== id);
}

/** Delete a library to the Trash; returns what the delete answered, for the Undo toast. */
export async function deleteLibrary(caseId, id) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  const result = await api.del(`/api/cases/${caseId}/libraries/${id}`);
  if (libraryState.caseId === caseId) libraryState.items = libraryState.items.filter((item) => item.id !== id);
  done(id);
  return result;
}

// -- kept in this browser: which library a case opens on, and how a note reads -----------------

const CURRENT = 'azimut.notebook.library';
const READING = 'azimut.notebook.reading';

function readJson(key, fallback) {
  try {
    const value = JSON.parse(localStorage.getItem(key) ?? 'null');
    return value && typeof value === 'object' ? value : fallback;
  } catch {
    return fallback;
  }
}

function keepJson(key, value) {
  try {
    localStorage.setItem(key, JSON.stringify(value));
  } catch { /* kept for this visit only */ }
}

/**
 * The library a case opens on (`folders` until one is chosen), whether its home is the
 * Notebook's cards rather than that library's cover, and the note last read in each library.
 */
export function readPlace(caseId) {
  const all = readJson(CURRENT, {});
  const kept = all[caseId] ?? {};
  return {
    library: typeof kept.library === 'string' ? kept.library : 'folders',
    cards: kept.cards === true,
    last: kept.last && typeof kept.last === 'object' ? kept.last : {},
  };
}

export function keepPlace(caseId, place) {
  if (!caseId) return;
  const all = readJson(CURRENT, {});
  all[caseId] = { ...(all[caseId] ?? {}), ...place };
  keepJson(CURRENT, all);
}

const READING_DEFAULT = { read: false };
/** Whether the Notebook is read (its libraries) or written (its cards and notes), kept in this browser. */
export const reading = $state({ ...READING_DEFAULT, read: readJson(READING, {}).read === true });

export function setReading(patch) {
  reading.read = patch.read === true;
  keepJson(READING, { read: reading.read });
}
