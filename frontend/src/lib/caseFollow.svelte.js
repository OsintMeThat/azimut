/**
 * The open case as one tool follows it.
 *
 * Tools stay mounted once visited, hidden behind the one in front, and every write reads the
 * case again (`caseState.rev`). Each hidden tool used to read its lists again at once, ahead
 * of what the analyst was waiting for. Followed here, a hidden tool reads them when it comes
 * back to the front, once however many writes went by, and not at all when none did.
 *
 * What keeps an open document safe while hidden (a file deleted under an autosave, a rename
 * to carry over) goes on following `caseState.rev` itself.
 */
import { getContext, setContext } from 'svelte';
import { caseState, uiState } from './state.svelte.js';

const HOST = Symbol('the tool a component stands in');

/** Say which tool the components below stand in (components/ToolHost.svelte). */
export const hostTool = (tool) => setContext(HOST, tool);

/**
 * Read while a component is set up. `id` is the open case, the same value for as long as the
 * same case is open: `caseState.current` is a new object at every reading, so an effect
 * asking it for its id runs again each time. `rev` is its revision, held while the tool this
 * component stands in is hidden; another case is never held back. Outside a tool (the
 * sidebar, a window of its own) nothing is held.
 */
export function followCase() {
  const tool = getContext(HOST) ?? null;
  const id = $derived(caseState.current?.id);
  let seen; // the last revision let through, and the case it was read for
  let seenOf;
  const rev = $derived.by(() => {
    const now = id;
    if (seen === undefined || now !== seenOf || tool === null || uiState.tool === tool) {
      seen = caseState.rev;
      seenOf = now;
    }
    return seen;
  });
  return {
    get id() {
      return id;
    },
    get rev() {
      return rev;
    },
  };
}
