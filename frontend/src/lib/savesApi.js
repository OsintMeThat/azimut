/**
 * Save online, as the server answers it (`src/azimut/api/saves.py`, `savejoin.py`, `saveplaces.py`).
 * One function per route, and `followRun` for the ones that start a run.
 */
import { api } from './api.js';

const of = (caseId, tail = '') => `/api/cases/${encodeURIComponent(caseId)}/online${tail}`;

// -- the case's own saves ---------------------------------------------------------------------
/** `opened` says the case was just opened, when a place on the network is asked too if the analyst ticked it. */
export const readOnline = (caseId, { opened = false, ...options } = {}) =>
  api.get(of(caseId, opened ? '?opened=true' : ''), options);
export const lookOnline = (caseId) => api.post(of(caseId, '/look'), {});
/** `place` is where this case goes for its first save, when not where the others do. */
export const startSave = (caseId, password = null, place = null) => api.post(of(caseId, '/save'), { password: password || null, place });
/** This case alone, whole and under a new password, to another place it is followed in from then on. */
export const shareCase = (caseId, place, password) => api.post(of(caseId, '/share'), { place, password });
export const readContents = (caseId) => api.get(of(caseId, '/contents'));
export const cancelSave = (caseId) => api.post(of(caseId, '/cancel'), {});
export const readSaves = (caseId) => api.get(of(caseId, '/history'));
export const openOlderSave = (caseId, save) => api.post(of(caseId, '/open'), { save });
export const changeSavePassword = (caseId, password) => api.put(of(caseId, '/password'), { password });
export const watchSaves = (caseId, watch) => api.put(of(caseId, '/watch'), { watch });
export const moveSavePlace = (caseId, place) => api.put(of(caseId, '/place'), place);
export const stopSaving = (caseId) => api.del(of(caseId));

// -- somebody else's work ---------------------------------------------------------------------
export const getTheirs = (caseId) => api.post(of(caseId, '/get'), {});
export const prepareJoin = (caseId) => api.post(of(caseId, '/join'), {});
export const applyJoin = (caseId, plan, choices) => api.post(of(caseId, '/join/apply'), { plan, choices });
export const joinPictureUrl = (caseId, plan, choice, side) =>
  of(caseId, `/join/${encodeURIComponent(plan)}/picture/${encodeURIComponent(choice)}/${side}`);

// -- the places, and a case brought back --------------------------------------------------------
export const readPlaces = () => api.get('/api/saves/places');
export const choosePlace = (place) => api.put('/api/saves/place', place);
export const setSavePreferences = (body) => api.put('/api/saves/preferences', body);
/** The token of a GitHub account or organisation, '' to forget it. */
export const setSaveToken = (owner, token) => api.put('/api/saves/github/token', { owner, token });
/** Whether a place can be used, without choosing it: `{ kind, path, repo, token, reading }`. A token is
 *  kept once GitHub answers with it. */
export const checkPlace = (place) => api.post('/api/saves/place/check', place);
export const lookInPlace = (place = null) => api.post('/api/saves/look', { place });
export const unlockSaved = (vault, password, place = null) =>
  api.post('/api/saves/unlock', { vault, password: password || null, place });
export const bringSaved = (vault, save) => api.post('/api/saves/bring', { vault, save });
export const readRun = (runId) => api.get(`/api/saves/runs/${encodeURIComponent(runId)}`);
export const cancelRun = (runId) => api.post(`/api/saves/runs/${encodeURIComponent(runId)}/cancel`, {});

/** Read a run until it ends, saying each step to `step`. Answers the ended run; `signal` only stops
 *  the reading, never the run. */
export async function followRun(run, { step = () => {}, signal, every = 250 } = {}) {
  let now = run;
  step(now);
  while (now.state === 'running' && !signal?.aborted) {
    await new Promise((resolve) => setTimeout(resolve, every));
    if (signal?.aborted) break;
    now = await readRun(now.id);
    step(now);
  }
  return now;
}
