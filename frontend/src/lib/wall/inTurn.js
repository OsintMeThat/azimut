/**
 * What is typed on a card is saved one thing at a time, and to its end whatever becomes of the card:
 * another one picked, or this one shut, takes nothing away.
 */
const saving = new Set();
/** The last act asked of each thing. */
const last = new Map();

function follow(run) {
  saving.add(run);
  const landed = () => saving.delete(run);
  run.then(landed, landed);
  return run;
}

/** Whether something typed is still on its way to the case, and the wait for what is. */
export const isSaving = () => saving.size > 0;
export const allSaved = () => Promise.allSettled([...saving]);

/**
 * The saves of one field, one after the other. A field left again while its last save is on its way
 * is saved once more after it, so that nothing typed meanwhile is lost, nor filed twice. `save` is
 * told whether it is the first of them.
 */
export function inTurn(save) {
  let going = null;
  let again = false;
  return function run() {
    if (going) {
      again = true;
      return going;
    }
    going = follow((async () => {
      try {
        let first = true;
        do {
          again = false;
          await save(first);
          first = false;
        } while (again);
      } finally {
        going = null;
      }
    })());
    return going;
  };
}

/** Do `go` once what was asked before of the thing called `key` is done, refused or not. */
export function afterLast(key, go) {
  const before = last.get(key);
  const run = follow(before ? before.then(() => go(), () => go()) : (async () => go())());
  last.set(key, run);
  const landed = () => { if (last.get(key) === run) last.delete(key); };
  run.then(landed, landed);
  return run;
}
