/**
 * A saved case's pictures as a mosaic: cut in tiles and shuffled while the case is locked, each
 * tile on its way home once the password has opened it. Only the arithmetic; the drawing is
 * `components/saves/CoverMosaic.svelte`.
 */

/** A number for a word, so the same case is always shuffled the same way. */
export function seedOf(word) {
  let seed = 7;
  for (const letter of String(word ?? '')) seed = (seed * 31 + letter.charCodeAt(0)) % 2147483647;
  return seed || 7;
}

/** The numbers under `count` in an order the seed decides. */
export function shuffled(count, seed) {
  const order = Array.from({ length: count }, (_, k) => k);
  let at = seed % 2147483647 || 7;
  for (let k = count - 1; k > 0; k -= 1) {
    at = (at * 16807) % 2147483647;
    const other = Math.floor((at / 2147483647) * (k + 1));
    [order[k], order[other]] = [order[other], order[k]];
  }
  return order;
}

/** Where each picture stands: one large and four small from five up, else one row of them. */
export function coverBoxes(count, width, height, gap = 2) {
  if (count < 1) return [];
  if (count < 5) {
    const each = (width - gap * (count - 1)) / count;
    return Array.from({ length: count }, (_, k) => ({ x: k * (each + gap), y: 0, w: each, h: height }));
  }
  const large = Math.round(width * 0.44);
  const [w, h] = [(width - large - gap * 2) / 2, (height - gap) / 2];
  return [
    { x: 0, y: 0, w: large, h: height },
    ...Array.from({ length: 4 }, (_, k) => ({ x: large + gap + (k % 2) * (w + gap), y: (k >> 1) * (h + gap), w, h })),
  ];
}

/** The part of a picture that fills a box, centred. */
export function filling(picture, box) {
  const scale = Math.max(box.w / picture.width, box.h / picture.height);
  const [w, h] = [box.w / scale, box.h / scale];
  return { x: (picture.width - w) / 2, y: (picture.height - h) / 2, w, h };
}

/** How far one tile has gone, 0 to 1, when the whole is at `t`: the left ones leave first. */
export function tileProgress(column, columns, t) {
  const gone = Math.min(1, Math.max(0, (t - (column / columns) * 0.45) / 0.55));
  return gone * gone * (3 - 2 * gone);
}
