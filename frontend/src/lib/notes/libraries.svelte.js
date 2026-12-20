/**
 * The case's libraries as the Notebook holds them (`api/libraries.py`), and the reading
 * choices kept in this browser.
 *
 * Every library of the case is read at once: they are shelves and note ids, small. A change
 * made while arranging shows at once and is saved whole a moment later, one save at a time
 * per library, the last state winning, so a run of drops is one or two writes.
 *
 * What is on screen is never lost to the server: each changed library is kept, with the case
 * it belongs to, until a save of that very state is answered. A save that fails keeps it, says
 * so, and the next change or the next read saves it again; a read of the case keeps what waits
 * to be saved, and a read answered after a save (an older revision) never brings back what the
 * save replaced. A case switched while a save runs still saves its library to its own case.
 */
import { api } from '../api.js';
import { body } from './libraries.js';

export const libraryState = $state({
  caseId: '',
  items: [],
  loaded: false,
  error: '',
  /** Ids of the libraries changed and not yet saved, or being saved. */
  saving: [],
  /** The last save that failed, said by the cover, or ''. */
  saveError: '',
});

export const SAVE_DELAY = 450;
/** By library id: the state to save and its case, until a save of it is answered. */
const unsaved = new Map();
const timers = new Map();
const running = new Set();

function said() {
  libraryState.saving = [...new Set([...unsaved.keys(), ...running])];
}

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
    const shown = new Map(libraryState.items.map((item) => [item.id, item]));
    libraryState.items = (result.items ?? []).map((item) => {
      const waits = unsaved.get(item.id);
      if (waits?.caseId === caseId) return waits.library;
      // a read answered after a save holds an older revision: what is shown is newer
      const mine = shown.get(item.id);
      return mine && Number(mine.revision ?? 0) > Number(item.revision ?? 0) ? mine : item;
    });
    libraryState.error = '';
    // what a failed save left is saved again with this read
    for (const [id, waits] of unsaved) if (waits.caseId === caseId && !timers.has(id) && !running.has(id)) void save(id);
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
  const next = { ...library, updated_at: new Date().toISOString() };
  if (libraryState.caseId === caseId) {
    const at = libraryState.items.findIndex((item) => item.id === library.id);
    if (at >= 0) libraryState.items[at] = next;
    else libraryState.items = [next, ...libraryState.items];
  }
  unsaved.set(library.id, { caseId, library: next });
  said();
  clearTimeout(timers.get(library.id));
  timers.set(library.id, setTimeout(() => { timers.delete(library.id); void save(library.id); }, SAVE_DELAY));
}

/** Save now whatever waits (leaving the Notebook, switching case). */
export function flushLibraries() {
  for (const [id, timer] of timers) {
    clearTimeout(timer);
    timers.delete(id);
    void save(id);
  }
}

async function save(id) {
  if (running.has(id)) return; // its end saves what changed meanwhile
  const waits = unsaved.get(id);
  if (!waits) { said(); return; }
  running.add(id);
  said();
  try {
    const saved = await api.put(`/api/cases/${waits.caseId}/libraries/${id}`, body(waits.library));
    libraryState.saveError = '';
    // saved as it is shown, unless it changed again meanwhile
    if (unsaved.get(id) === waits) {
      unsaved.delete(id);
      if (libraryState.caseId === waits.caseId) {
        const at = libraryState.items.findIndex((item) => item.id === id);
        if (at >= 0) libraryState.items[at] = saved;
      }
    }
  } catch (error) {
    libraryState.saveError = `${waits.library.title}: ${error.message}`;
    running.delete(id);
    said();
    return;
  } finally {
    running.delete(id);
  }
  // a change made while it was saved: saved in its turn, unless its own wait is still running
  if (unsaved.has(id) && !timers.has(id)) void save(id);
  said();
}

/** Delete a library to the Trash; returns what the delete answered, for the Undo toast. */
export async function deleteLibrary(caseId, id) {
  clearTimeout(timers.get(id));
  timers.delete(id);
  unsaved.delete(id);
  const result = await api.del(`/api/cases/${caseId}/libraries/${id}`);
  if (libraryState.caseId === caseId) libraryState.items = libraryState.items.filter((item) => item.id !== id);
  said();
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
 * The library a case opens on (`folders` until one is chosen), and the note last read in each library.
 */
export function readPlace(caseId) {
  const all = readJson(CURRENT, {});
  const kept = all[caseId] ?? {};
  return {
    library: typeof kept.library === 'string' ? kept.library : 'folders',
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
