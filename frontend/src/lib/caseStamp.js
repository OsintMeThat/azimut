/**
 * Which state of a case this window read (the server's `engine/saves/gate.py`).
 *
 * A case takes a new stamp each time another person's save is brought into it. Every write this
 * window sends names the stamp it read the case with, and the server refuses one from before: an
 * editor sends a whole note or a whole composition, which would undo what came in.
 */
export const STAMP_HEADER = 'X-Azimut-Case-Stamp';

const held = new Map();

/** The case was just read whole, every tool afresh, with this stamp ("" for one never joined). */
export const holdStamp = (caseId, stamp) => held.set(caseId, stamp || 'none');

/** The stamp to send with a write to a case, or undefined for one this window never opened. */
export const heldStamp = (caseId) => held.get(caseId);

/** Whether a case just read again is another state of it than the one this window works on. */
export const movedOn = (caseId, stamp) => held.has(caseId) && held.get(caseId) !== (stamp || 'none');
