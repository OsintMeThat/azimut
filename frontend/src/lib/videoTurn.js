/**
 * One video at a time on the machine: a Map plate played, or a thread's recap map
 * animated. Drawing its frames fills the page and making it fills the processor, so the
 * second asked waits for the first, whichever it is.
 */

/** The video being made: settled once it is over, null when there is none. */
let making = null;

/**
 * Waits for its turn, and answers what ends it, to call whatever became of the video.
 * `waiting()` is called when another is being made; `signal` gives the wait up, which throws.
 */
export async function videoTurn({ signal = undefined, waiting = () => {} } = {}) {
  while (making) {
    waiting();
    let stop;
    const stopped = new Promise((_, reject) => {
      stop = () => reject(new DOMException('the wait was stopped', 'AbortError'));
      if (signal?.aborted) stop(); else signal?.addEventListener('abort', stop, { once: true });
    });
    try {
      await Promise.race([making, stopped]);
    } finally {
      signal?.removeEventListener('abort', stop);
    }
  }
  let end;
  const mine = new Promise((resolve) => { end = resolve; });
  making = mine;
  return () => {
    if (making === mine) making = null;
    end();
  };
}
