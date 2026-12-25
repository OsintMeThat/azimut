/**
 * The Azimut lockup drawn on a canvas, for exports that sign their pictures.
 *
 * The same two flanks as `components/Logo.svelte` and the same seven letter paths
 * as `components/Wordmark.svelte`, laid out as the app's top-left corner shows
 * them: the mark 27 px high, 11 px of air, then AZIMUT 13 px high.
 * `components/brandAssets.test.js` holds them together.
 */

export const MARK = Object.freeze({
  west: 'M12 1.8 5.8 21.4 12 16.4Z',
  east: 'M12 1.8 18.2 21.4 12 16.4Z',
});

/** Each letter's path and its shift along the line, in wordmark units; the M's shoulders bevelled, as in Wordmark.svelte. */
export const LETTERS = Object.freeze([
  { d: 'M0 100 25 0h13.3l25 100', dx: 0 },
  { d: 'M13 69h37.3', dx: 0 },
  { d: 'M0 7.5h58L0 92.5h58', dx: 96.3 },
  { d: 'M0 0v100', dx: 193.3 },
  { d: 'M0 100V0l38 58 38-58v100', dx: 232.3, join: 'bevel' },
  { d: 'M0 0v69a31 31 0 0 0 62 0V0', dx: 347.3 },
  { d: 'M0 7.5h58M29 7.5V100', dx: 430.3 },
]);

/** The wordmark's box, stroke included: `viewBox="-7.5 -7.5 503.3 115"`. */
const WORD_BOX = { x: -7.5, y: -7.5, width: 503.3, height: 115 };
/** The app's corner, in CSS px: mark, gap, wordmark. */
const MARK_SIZE = 27;
const GAP = 11;
const WORD_HEIGHT = 13;
/** The air the mark's 24-unit square leaves either side of its flanks. */
const MARK_AIR = 5.8;
/** The gap of a tight lockup, in the same units: the mark's air dropped too. */
const TIGHT_GAP = 5;

/**
 * Where the lockup's parts sit, in units of a 27 px high mark: the corner's own
 * layout, or a `tight` one for a signature set small beside words, where the
 * corner's air reads as a hole between the mark and the name.
 */
function layout(tight) {
  if (!tight) return { air: 0, mark: MARK_SIZE, gap: GAP };
  const air = (MARK_AIR / 24) * MARK_SIZE;
  return { air, mark: MARK_SIZE - 2 * air, gap: TIGHT_GAP };
}

export const INK_ON_DARK = '#e3e3e3';
export const AMBER = '#e8a33d';

/** The width of the mark's flanks in its 24-unit square, the air either side taken off. */
const FLANKS = 24 - 2 * MARK_AIR;

/**
 * How wide the lockup is when drawn `height` px high. Without its `name`, the mark
 * alone, as wide as its flanks; without its `mark`, the name alone, `height` tall.
 */
export function signatureWidth(height, { tight = false, name = true, mark: arrow = true } = {}) {
  if (!name) return (FLANKS / 24) * height;
  if (!arrow) return (height * WORD_BOX.width) / WORD_BOX.height;
  const { mark, gap } = layout(tight);
  return (mark + gap + (WORD_HEIGHT * WORD_BOX.width) / WORD_BOX.height) * (height / MARK_SIZE);
}

/**
 * Draw the lockup with its right edge at `right`, centred on `middle`. Without its
 * `name`, the mark alone, its flanks from edge to edge; without its `mark`, the name
 * alone, `height` tall. A `halo` colour rings every stroke first, so the lockup
 * still reads over a picture; `haloWidth` widens it.
 *
 * Nothing is drawn where the canvas has no `Path2D` to trace the paths with,
 * so a signature never costs an export its picture.
 *
 * @returns {number} the width drawn, 0 when nothing was
 */
export function drawSignature(ctx, right, middle, {
  height, ink = INK_ON_DARK, makePath, tight = false, name = true, mark: arrow = true, halo = null, haloWidth = 1,
} = {}) {
  const pathOf = makePath ?? (typeof Path2D === 'function' ? (d) => new Path2D(d) : null);
  if (!pathOf || !(height > 0)) return 0;
  const unit = height / MARK_SIZE;
  const { air, mark, gap } = name ? layout(tight) : { air: (MARK_AIR / 24) * MARK_SIZE };
  const width = signatureWidth(height, { tight, name, mark: arrow });
  const left = right - width;
  if (!arrow) {
    // the name alone, its box `height` tall
    const scale = height / WORD_BOX.height;
    ctx.save();
    ctx.translate(left - WORD_BOX.x * scale, middle - height / 2 - WORD_BOX.y * scale);
    ctx.scale(scale, scale);
    strokeLetters(ctx, pathOf, ink, halo, haloWidth);
    ctx.restore();
    return width;
  }
  ctx.save();
  // The mark: a 24-unit viewBox drawn MARK_SIZE px square, its side air hanging out when tight.
  ctx.translate(left - air * unit, middle - height / 2);
  ctx.scale(height / 24, height / 24);
  if (halo) {
    ctx.strokeStyle = halo;
    ctx.lineWidth = 2.4 * haloWidth;
    ctx.lineJoin = 'round';
    ctx.stroke(pathOf(MARK.west));
    ctx.stroke(pathOf(MARK.east));
  }
  ctx.fillStyle = ink;
  ctx.fill(pathOf(MARK.west));
  ctx.fillStyle = AMBER;
  ctx.fill(pathOf(MARK.east));
  ctx.restore();
  if (!name) return width;

  ctx.save();
  const wordScale = (WORD_HEIGHT * unit) / WORD_BOX.height;
  ctx.translate(left + (mark + gap) * unit - WORD_BOX.x * wordScale, middle - (WORD_HEIGHT * unit) / 2 - WORD_BOX.y * wordScale);
  ctx.scale(wordScale, wordScale);
  strokeLetters(ctx, pathOf, ink, halo, haloWidth);
  ctx.restore();
  return width;
}

/** The same lockup as SVG markup, for a picture kept as vectors: its right edge at `right`, centred on `middle`. */
export function signatureMarkup(right, middle, { height, ink = INK_ON_DARK } = {}) {
  const unit = height / MARK_SIZE;
  const left = right - signatureWidth(height);
  const word = (WORD_HEIGHT * unit) / WORD_BOX.height;
  const at = (value) => Math.round(value * 1000) / 1000;
  const letters = LETTERS.map(({ d, dx, join }) => `<path d="${d}" transform="translate(${dx} 0)"${join ? ` stroke-linejoin="${join}"` : ''}/>`).join('');
  return `<g transform="translate(${at(left)} ${at(middle - height / 2)}) scale(${at(height / 24)})"><path d="${MARK.west}" fill="${ink}"/><path d="${MARK.east}" fill="${AMBER}"/></g>`
    + `<g transform="translate(${at(left + (MARK_SIZE + GAP) * unit - WORD_BOX.x * word)} ${at(middle - (WORD_HEIGHT * unit) / 2 - WORD_BOX.y * word)}) scale(${at(word)})" fill="none" stroke="${ink}" stroke-width="15">${letters}</g>`;
}

/** The seven letter paths, in wordmark units: the halo under all of them first, then the ink. */
function strokeLetters(ctx, pathOf, ink, halo, haloWidth = 1) {
  const letters = (strokeStyle, lineWidth, join) => {
    ctx.strokeStyle = strokeStyle;
    ctx.lineWidth = lineWidth;
    ctx.lineCap = join === 'round' ? 'round' : 'butt';
    ctx.lineJoin = join;
    for (const letter of LETTERS) {
      ctx.save();
      ctx.lineJoin = join === 'miter' && letter.join ? letter.join : join;
      ctx.translate(letter.dx, 0);
      ctx.stroke(pathOf(letter.d));
      ctx.restore();
    }
  };
  if (halo) letters(halo, 15 + 24 * haloWidth, 'round');
  letters(ink, 15, 'miter');
}
