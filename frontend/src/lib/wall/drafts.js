/**
 * What was being written in a form of the panel when somebody pressed elsewhere. Another card took
 * the panel; back on this one, the form is there again as it was left. Kept until the app is closed
 * and filed nowhere: only its own button, or Enter, files a form.
 */
import { onDestroy } from 'svelte';

const kept = new Map();
const keyOf = (wall, id) => `${wall.state.caseId} ${wall.state.name} ${id}`;

/**
 * Called as a form of the card `id` opens. `held` answers what is written in it, with the `part`
 * it was, or null when nothing is worth keeping; the last form left on a card is the one kept.
 */
export function leavesDraft(wall, id, held) {
  let over = false;
  let gone = false;
  const keep = () => {
    const draft = over ? null : held();
    if (draft) kept.set(keyOf(wall, id), draft);
  };
  onDestroy(() => {
    gone = true;
    keep();
  });
  return {
    /** Being filed: what it files can take its card away before the answer is in. */
    filing() { over = true; },
    /** Refused, it is kept after all. */
    failed() {
      over = false;
      if (gone) keep();
    },
    /** Filed or given up. */
    close(then) {
      over = true;
      then?.();
    },
  };
}

/** The form left on a card, once. */
export function takeDraft(wall, id) {
  const draft = kept.get(keyOf(wall, id)) ?? null;
  kept.delete(keyOf(wall, id));
  return draft;
}
