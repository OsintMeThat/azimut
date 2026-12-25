/**
 * Where a tree of the wall is first looked at: whole when its names can be read so, else on its
 * first force or its first person, as large as reading asks. The whole of it is one press away.
 */

/** The least a wall opens at, as a zoom: a card's name is 13.5 px at 1, and 11 px here. */
export const READ = 0.82;
const MOST = 1.12;
const AIR = 24;

/** One axis: what fits is centred; past that `on` is brought in, from its start when it is too long itself, with no empty side. */
function along(whole, on, low, free) {
  if (whole.size <= free) return low + (free - whole.size) / 2 - whole.from;
  const wanted = on.size <= free ? low + (free - on.size) / 2 - on.from : low - on.from;
  return Math.max(low + free - whole.from - whole.size, Math.min(low - whole.from, wanted));
}

/**
 * `{ x, y, k }` for `camera.restore`: the point of the wall in the middle of the canvas, and the
 * zoom. `whole` and `on` are boxes of the wall, `size` the canvas in pixels, `covered` what the
 * panels take of each side, `least` the zoom its names read at where they are not a tree's.
 */
export function openingOf({ whole, on = whole, size, covered = { l: 0, t: 0, r: 0, b: 0 }, least = READ }) {
  const wide = Math.max(60, size.width - covered.l - covered.r - 2 * AIR);
  const tall = Math.max(60, size.height - covered.t - covered.b - 2 * AIR);
  const k = Math.max(least, Math.min(MOST, wide / Math.max(1, whole.w), tall / Math.max(1, whole.h)));
  const x = along({ from: whole.x * k, size: whole.w * k }, { from: on.x * k, size: on.w * k }, covered.l + AIR, wide);
  const y = along({ from: whole.y * k, size: whole.h * k }, { from: on.y * k, size: on.h * k }, covered.t + AIR, tall);
  return { x: (size.width / 2 - x) / k, y: (size.height / 2 - y) / k, k };
}
