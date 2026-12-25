/**
 * What *Bring a case back* says of the cases in a place and of their saves
 * (`components/saves/BringCase.svelte`).
 */
import { runShare, sizeSaid, whenSaid } from './saveWords.js';

export const rowName = (row) => (row.known && row.name ? row.name : 'A locked case');

/** "2 saves, the last one Friday 09:10 by Heron", and first that the case is here already. */
export function rowSaves(row, now) {
  const here = row.cases?.length ? 'On this computer. ' : '';
  const by = !here && row.known && row.by ? ` by ${row.by}` : '';
  const when = whenSaid(row.last_at, now);
  return `${here}${row.saves === 1 ? `1 save, ${when}` : `${row.saves} saves, the last one ${when}`}${by}`;
}

/** Whether a save can be brought back now: readable here, and its files all landed. */
export const ready = (save) => Boolean(save?.readable && save?.arrived);

/** The save picked first: the latest that can be brought back, else the latest. */
export const firstPick = (saves) => (saves.find(ready) ?? saves[0])?.id ?? '';

/** What stands at the end of a save's line. */
export function saveNote(save, latest) {
  if (!save.readable) return save.azimut ? `made with Azimut ${save.azimut}` : 'made with a newer Azimut';
  if (!save.arrived) return 'still arriving';
  return save.id === latest ? 'the latest' : '';
}

/** Why the picked save cannot be brought back, and what to do, or ''. */
export function notReady(save, place) {
  if (!save || ready(save)) return '';
  if (!save.readable) {
    return `This save was made with ${save.azimut ? `Azimut ${save.azimut}` : 'a newer Azimut'}. Update Azimut to open it.`;
  }
  return `This save has not finished arriving. Let ${place || 'the drive'} catch up, then look again.`;
}

/** What to say of the latest save when an older one had to be picked first, or ''. */
export function latestSaid(saves) {
  const [latest] = saves;
  if (!latest || ready(latest) || !saves.some(ready)) return '';
  if (!latest.readable) return `The latest was made with ${latest.azimut ? `Azimut ${latest.azimut}` : 'a newer Azimut'}. Update Azimut to open it.`;
  return 'The latest is still arriving.';
}

/** Where the case lands. An older save, or a case already here, is a copy of its own. */
export function landing(save, saves, here) {
  return save?.id === saves[0]?.id && !here
    ? 'Lands beside your other cases.'
    : 'Lands beside your other cases, as a separate copy.';
}

/** What a case on its way is doing: "Fetching its files, 214 MB of 412 MB". */
export function bringingSaid(run) {
  if (run?.stage === 'fetching' && run.total) {
    return `Fetching its files, ${sizeSaid(Math.min(run.done, run.total))} of ${sizeSaid(run.total)}`;
  }
  return run?.stage === 'fetching' ? 'Fetching its files' : 'Opening the case';
}

/** How far it is, 0 to 1, or null when only that it goes on is known. */
export function bringingShare(run) {
  return run?.stage === 'fetching' ? runShare(run) : null;
}
