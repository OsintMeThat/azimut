/**
 * Bringing a saved case back (`components/saves/BringCase.svelte`): whether the dialog shows, and
 * the run that brings the case, which goes on when the dialog is put away.
 */
import { bringSaved, cancelRun, followRun } from './savesApi.js';
import { openCase, refreshCaseList, toast } from './state.svelte.js';

export const bring = $state({
  open: false,
  /** The run bringing a case, as the server answers it, or null. */
  run: null,
  /** The case being brought: its name and its pictures, for a dialog opened again meanwhile. */
  name: '',
  cover: [],
  /** The place looked in last instead of the analyst's own, as the server takes one, or null: a
   *  shared repository is not typed again each time the dialog opens. */
  elsewhere: null,
});

export function openBringCase() {
  bring.open = true;
}

/** Put the dialog away. A case on its way goes on, and says so when it is here. */
export function closeBringCase() {
  bring.open = false;
  if (bring.run?.state === 'running') toast(`“${bring.name}” is still coming. It will say when it is here.`);
}

/** Open a case brought back, or leave it in the list when the analyst keeps the one open. */
async function show(caseId) {
  await refreshCaseList();
  return openCase(caseId);
}

/**
 * Bring one save back and follow it to its end. Answers the ended run: `done` once the case is
 * open, or in the list when the dialog was put away meanwhile. A second press is the same one.
 */
export function startBringing(vault, save, said) {
  going ??= bringOne(vault, save, said).finally(() => (going = null));
  return going;
}

/** The case being brought, from the press to its end. */
let going = null;

async function bringOne(vault, save, { name, cover = [] }) {
  bring.name = name;
  bring.cover = cover;
  bring.run = await bringSaved(vault, save);
  let run = bring.run;
  try {
    run = await followRun(run, { step: (now) => { bring.run = now; } });
  } catch (error) {
    // the server stopped answering: what the run became is not known, so it is said as it is
    run = { ...bring.run, state: 'failed', error: error.message };
    bring.run = run;
  }
  const here = bring.open;
  if (run.state === 'done') {
    const { case_id: id, name: landed } = run.result;
    if (here) {
      bring.open = false;
      await show(id);
    } else {
      await refreshCaseList();
      toast(`“${landed}” is back`, 'ok', null, { label: 'Open', onClick: () => openCase(id) });
    }
    bring.run = null;
  } else if (run.state === 'cancelled') {
    bring.run = null;
  } else if (!here) {
    toast(`“${name}” could not be brought back: ${run.error}`, 'danger');
    bring.run = null;
  }
  return run;
}

export async function stopBringing() {
  if (bring.run?.state !== 'running') return;
  await cancelRun(bring.run.id);
}

/** The failed run, put away: its dialog goes back to the choice. */
export function forgetBringing() {
  if (bring.run?.state !== 'running') bring.run = null;
}
