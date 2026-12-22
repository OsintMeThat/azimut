/**
 * The scenes What's new draws rather than photographs (whatsNew.json, a page's `scene`):
 * their names, the pictures they stand on (`src/assets/news`, credited in
 * guide/photos/CREDITS.md) and the clock they run on. components/NewsScene.svelte plays
 * them; each is a component of components/news.
 */

/** Every scene, and the pictures it shows. */
export const SCENES = {
  scout: ['boneyard-map', 'boneyard-photo'],
  'add-scout': [],
  sketch: ['boneyard-map', 'boneyard-photo'],
  library: ['boneyard-map', 'boneyard-photo', 'boneyard-transports', 'boneyard-rows'],
  signed: ['boneyard-map', 'boneyard-photo'],
  also: ['boneyard-map'],
};

/** The canvas every scene is laid out on, scaled to the room it is given. */
export const CANVAS = { w: 1000, h: 456 };

/** How long a scene takes to fade out before it starts over. */
export const LEAVE_MS = 420;

/**
 * A scene's clock. `cues` are `[ms, name]`: how long after the one before it each comes.
 * `on(name)` says whether it has come, `during(name, until)` whether it has and `until`
 * has not. Once the last has come the scene leaves, and `turn` counts its goings round.
 * With `calm`, for a reader who asked for less motion, every cue has come and nothing moves.
 *
 * Called while its component is set up, since it keeps its timers there.
 */
export function sceneClock(cues, calm) {
  const place = new Map(cues.map(([, name], i) => [name, i]));
  let at = $state(-1);
  let turn = $state(0);
  let leaving = $state(false);

  $effect(() => {
    if (calm()) return;
    void turn;
    at = -1;
    leaving = false;
    let timer = 0;
    const wait = (i) => {
      timer = setTimeout(() => {
        if (i < cues.length) {
          at = i;
          wait(i + 1);
        } else turn += 1;
      }, i < cues.length ? cues[i][0] : LEAVE_MS);
      if (i === cues.length) leaving = true;
    };
    wait(0);
    return () => clearTimeout(timer);
  });

  const reached = (name) => {
    const i = place.get(name);
    if (i === undefined) throw new Error(`no cue ${name}`);
    return calm() || at >= i;
  };
  return {
    on: reached,
    during: (name, until) => reached(name) && !reached(until),
    get turn() {
      return turn;
    },
    get leaving() {
      return leaving;
    },
  };
}

/** The move that puts the point (`x`, `y`) of a map drawn on the canvas at its middle, `zoom` near, `aside` px to the right. */
export const centred = (x, y, zoom, aside = 0) =>
  `translate(${((CANVAS.w + aside) / 2 - x * zoom).toFixed(1)}px, ${(CANVAS.h / 2 - y * zoom).toFixed(1)}px) scale(${zoom})`;
