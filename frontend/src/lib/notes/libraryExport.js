/**
 * A library out as a zipped website (`api/libraries.py`, `engine/libraryexport.py`): the
 * check, which lays every page out and says what the zip will hold, then the export, each a
 * job followed until it ends and stopped when the dialog closes. The Mermaid diagrams are
 * drawn here, as for a note's HTML export, from the fences the check lists.
 */
import { api } from '../api.js';
import { asSvg, drawDiagrams } from '../notesExport.js';

export const POLL_MS = 700;

const root = (caseId, libraryId) => `/api/cases/${encodeURIComponent(caseId)}/libraries/${encodeURIComponent(libraryId)}/export`;
const pause = (ms) => new Promise((resolve) => { setTimeout(resolve, ms); });

/**
 * Follow a job until it ends: `onjob` hears its id at once (to stop it), `onprogress` each
 * `{ done, total, stage }`. Answers its last state; `stopped()` true ends the following early.
 */
export async function follow(caseId, libraryId, job, { onjob = () => {}, onprogress = () => {}, stopped = () => false, wait = pause } = {}) {
  let state = job;
  onjob(state.id);
  if (state.progress) onprogress(state.progress);
  while (state.status === 'running' && !stopped()) {
    await wait(POLL_MS);
    if (stopped()) break;
    state = await api.get(`${root(caseId, libraryId)}/${state.id}`);
    if (state.progress) onprogress(state.progress);
  }
  return state;
}

/** What the zip would hold for these choices: `{ edition, outside, pictures }`. */
export async function checkLibrary(caseId, libraryId, choices, hooks = {}) {
  const job = await api.post(`${root(caseId, libraryId)}/check`, choices);
  return follow(caseId, libraryId, job, hooks);
}

/** Write the zip, the diagrams the check listed drawn first. */
export async function exportLibrary(caseId, libraryId, choices, fences, hooks = {}) {
  const diagrams = fences?.length ? await drawDiagrams(fences, { toPng: asSvg }) : {};
  const job = await api.post(root(caseId, libraryId), { ...choices, diagrams });
  return follow(caseId, libraryId, job, hooks);
}

/** Stop a job; a job already over answers nothing worth saying. */
export function stopJob(caseId, libraryId, jobId) {
  if (!jobId) return Promise.resolve(null);
  return api.post(`${root(caseId, libraryId)}/${jobId}/cancel`).catch(() => null);
}

/**
 * Stop a job and wait until the server let it go: it holds the one heavy job's place until its
 * page in hand is done, and a check or an export asked for meanwhile would be refused (409).
 */
export async function settleJob(caseId, libraryId, jobId, { wait = pause, tries = 120 } = {}) {
  if (!jobId) return;
  await stopJob(caseId, libraryId, jobId);
  for (let tried = 0; tried < tries; tried++) {
    let state = null;
    try {
      state = await api.get(`${root(caseId, libraryId)}/${jobId}`);
    } catch {
      return;
    }
    if (state?.status !== 'running') return;
    await wait(POLL_MS);
  }
}

/** Bytes said as a person would: "820 KB", "48 MB", "1.2 GB". */
export function weight(bytes) {
  const value = Number(bytes) || 0;
  if (value < 1e6) return `${Math.max(1, Math.round(value / 1e3))} KB`;
  if (value < 1e9) return `${Math.round(value / 1e6)} MB`;
  return `${(value / 1e9).toFixed(1)} GB`;
}
