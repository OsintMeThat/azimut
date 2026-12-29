/**
 * The recap map's page: its size, the colours and the type every part of it is drawn in,
 * and the boxes its parts are laid out with. A box is `{ x, y, w, h }` in the picture's
 * own pixels, 1600 × 900, whatever size it is drawn at.
 */
import { SIG_MARGIN } from '../composer.js';

export const PAGE = Object.freeze({ width: 1600, height: 900 });
/** How far the page's furniture stands from its edges: a proof's margin for its signature. */
export const MARGIN = SIG_MARGIN;

/** The one colour of every place, whatever its scene's own on the strip. */
export const SPOT = '#e8352b';
export const PAPER = '#ffffff';
export const INK = '#16191d';

export const FONT = 'Inter, sans-serif';
/** The type of each kind of words, as a canvas takes it. */
export const TYPE = Object.freeze({
  number: `700 30px ${FONT}`,
  time: `600 27px ${FONT}`,
  town: `600 23px ${FONT}`,
  scale: `600 21px ${FONT}`,
  credit: `400 16px ${FONT}`,
  country: `700 21px ${FONT}`,
});

/** The width of the frame round a loupe or a picture. */
export const FRAME = 2.5;

/** What the marks drawn straight on the ground are written in, and the halo under them. */
export const GROUND_INK = Object.freeze({
  satellite: Object.freeze({ ink: '#ffffff', halo: 'rgba(8, 11, 15, 0.72)' }),
  map: Object.freeze({ ink: '#23282e', halo: 'rgba(255, 255, 255, 0.92)' }),
});

export const overlaps = (a, b, gap = 0) =>
  a.x < b.x + b.w + gap && b.x < a.x + a.w + gap && a.y < b.y + b.h + gap && b.y < a.y + a.h + gap;

/** How much of `a` lies under `b`, in square pixels. */
export const shared = (a, b) =>
  Math.max(0, Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x)) * Math.max(0, Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y));

/** A box grown by `by` on every side. */
export const grown = (box, by) => ({ x: box.x - by, y: box.y - by, w: box.w + by * 2, h: box.h + by * 2 });
export const middle = (box) => [box.x + box.w / 2, box.y + box.h / 2];
export const contains = (box, [x, y]) => x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h;
/** The point of a box nearest to `at`. */
export const nearest = (box, [x, y]) => [Math.min(Math.max(x, box.x), box.x + box.w), Math.min(Math.max(y, box.y), box.y + box.h)];

const side = (a, b, c) => (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0]);
/** Whether the segments `a`–`b` and `c`–`d` cross. */
export const crosses = (a, b, c, d) => {
  // most stand well apart: told by their ends alone
  if (Math.max(a[0], b[0]) < Math.min(c[0], d[0]) || Math.max(c[0], d[0]) < Math.min(a[0], b[0])
    || Math.max(a[1], b[1]) < Math.min(c[1], d[1]) || Math.max(c[1], d[1]) < Math.min(a[1], b[1])) return false;
  return side(a, b, c) * side(a, b, d) < 0 && side(c, d, a) * side(c, d, b) < 0;
};

/** Whether the segment `a`–`b` goes through the box. */
export function through(a, b, box) {
  if (Math.max(a[0], b[0]) < box.x || Math.min(a[0], b[0]) > box.x + box.w || Math.max(a[1], b[1]) < box.y || Math.min(a[1], b[1]) > box.y + box.h) return false;
  if (contains(box, a) || contains(box, b)) return true;
  const [tl, tr, br, bl] = [[box.x, box.y], [box.x + box.w, box.y], [box.x + box.w, box.y + box.h], [box.x, box.y + box.h]];
  return crosses(a, b, tl, br) || crosses(a, b, tr, bl);
}

/** A line as small boxes along it, for words to keep off. */
export function beads([a, b]) {
  const steps = Math.max(1, Math.round(Math.hypot(b[0] - a[0], b[1] - a[1]) / 14));
  return Array.from({ length: steps }, (_, i) => ({ x: a[0] + ((b[0] - a[0]) * i) / steps - 5, y: a[1] + ((b[1] - a[1]) * i) / steps - 5, w: 10, h: 10 }));
}

/** How far a part that starts at `from` and ends at `to` is at `k`, 0 to 1, slowing down as it lands. */
export function within(k, from, to) {
  const at = Math.min(1, Math.max(0, (k - from) / (to - from)));
  return 1 - (1 - at) ** 3;
}
