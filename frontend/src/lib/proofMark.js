/**
 * The Azimut mark a proof can carry beside its signature, in a corner of the page:
 * the logo (the north arrow) and the name after it, the logo alone, or the name alone.
 *
 * On for a new proof and a new template until it is turned off. A proof saved without
 * one has no `azimutMark` and draws as it always did. It is part of the look, so a
 * template carries it and a new slide keeps it, like the logo and the handle.
 *
 * It takes its corner and steps inward past whatever already sits there (the logo,
 * the handle), so turning it on never covers the analyst's own signature. In a
 * bottom corner it rides on the footer's last line, or just above the band when
 * the footer's words run along that same side. Dragged, it stays where it was let go,
 * over whatever is there. Its ink answers to what it sits on: the page's colour, or the
 * light one with a dark halo over a picture; `outline` makes that halo stronger, for
 * pale or busy ground.
 */
import { INK_ON_DARK, drawSignature, signatureWidth } from './brandMark.js';
import {
  BG, FOOTER_SIZE, SIG_MARGIN, footerBand, isLightColor, layoutPanels, normalizeAzimutMark,
} from './composer.js';

export { MARK_SHOWS, MARK_SIZE, markInCorner, newAzimutMark, normalizeAzimutMark } from './composer.js';
/** The ink a pale page takes, the app's own on its light theme. */
export const INK_ON_LIGHT = '#23262b';

/** The outline a mark has when nobody set one, as the slider shows it. */
export const MARK_OUTLINE = 0.5;

/**
 * The ink for a page of this colour, and the halo that keeps it readable over a picture:
 * as strong as `outline` says (0 to 1), and wider past the middle.
 */
export function markInk(bg, outline = null) {
  const pale = isLightColor(bg);
  const strength = outline ?? (pale ? 0.55 : 0.45);
  return {
    ink: pale ? INK_ON_LIGHT : INK_ON_DARK,
    halo: strength > 0 ? `rgba(${pale ? '255, 255, 255' : '0, 0, 0'}, ${strength})` : null,
    haloWidth: 1 + Math.max(0, (outline ?? 0) - MARK_OUTLINE) * 1.4,
  };
}

/** What `drawSignature` is asked to draw for each choice of what the mark shows. */
const PARTS = { both: { name: true, mark: true }, logo: { name: false, mark: true }, name: { name: true, mark: false } };
const partsOf = (mark) => PARTS[mark.show] ?? PARTS.both;
/**
 * The name alone is set like type of the mark's size: its letters as tall as the
 * capitals of a handle of that size beside it, rather than as tall as the arrow.
 */
export const NAME_ALONE = 0.82;
const drawnHeight = (mark) => (mark.show === 'name' ? mark.size * NAME_ALONE : mark.size);

/** How wide the mark is at its size, for what it shows. */
export function markWidth(mark) {
  return signatureWidth(drawnHeight(mark), { tight: true, ...partsOf(mark) });
}

const overlaps = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;

/**
 * Where the mark lands on a page `width` × `height`: `{ x, y, w, h }`.
 *
 * - `avoid`: the boxes already drawn there (the logo, the handle). The mark steps
 *   inward past each it would cover.
 * - `footer`: `{ lines, size, pad, align }` when the page prints a footer. A bottom
 *   corner sits on its last line, or above the band when the words run on its side.
 *
 * One dragged into place stays there and steps past nothing.
 */
export function markBox(mark, width, height, { avoid = [], footer = null } = {}) {
  const w = markWidth(mark);
  const h = mark.size;
  if (Number.isFinite(mark.xRatio) && Number.isFinite(mark.yRatio)) {
    return { x: mark.xRatio * Math.max(0, width - w), y: mark.yRatio * Math.max(0, height - h), w, h };
  }
  const right = mark.anchor.endsWith('r');
  const bottom = mark.anchor.startsWith('b');
  const gap = Math.max(8, Math.round(h * 0.4));
  let x = right ? width - SIG_MARGIN - w : SIG_MARGIN;
  let y = bottom ? height - SIG_MARGIN - h : SIG_MARGIN;
  if (bottom && footer?.lines > 0) {
    const band = footerBand(footer.size, footer.lines);
    const line = footerBand(footer.size);
    const sameSide = (footer.align === 'right') === right;
    y = sameSide
      ? height - footer.pad - band - gap - h
      : height - footer.pad - line / 2 - h / 2;
  }
  const box = { x, y, w, h };
  // Step past what is there, nearest first, until nothing is covered.
  const taken = avoid.filter(Boolean);
  for (let step = 0; step <= taken.length; step++) {
    const hit = taken.find((other) => overlaps(box, other));
    if (!hit) break;
    box.x = right ? hit.x - gap - w : hit.x + hit.w + gap;
  }
  box.x = Math.max(0, Math.min(width - w, box.x));
  box.y = Math.max(0, Math.min(height - h, box.y));
  return box;
}

/** Where a mark let go with its top left at (`x`, `y`) is, as a share of the room it has. */
export function markPlace(x, y, width, height, box) {
  const share = (at, room) => (room > 0 ? Math.min(1, Math.max(0, at / room)) : 0);
  return { xRatio: share(x, width - box.w), yRatio: share(y, height - box.h) };
}

/** Draw the mark into its box on a 2D canvas context. */
export function drawMark(ctx, mark, box, bg, { makePath } = {}) {
  const { ink, halo, haloWidth } = markInk(bg, mark.outline);
  return drawSignature(ctx, box.x + box.w, box.y + box.h / 2, {
    height: drawnHeight(mark), ink, halo, haloWidth, tight: true, ...partsOf(mark), makePath,
  });
}

/**
 * The mark as a Konva shape, for the composer and the template preview alike: it
 * draws through the same canvas code an export runs, and is pressed anywhere in its
 * box. Whoever lays it on a page says whether it can be dragged.
 */
export function markNode(Konva, mark, box, bg) {
  return new Konva.Shape({
    id: 'azimut-mark',
    x: box.x,
    y: box.y,
    width: box.w,
    height: box.h,
    sceneFunc: (context) => { drawMark(context._context, mark, { ...box, x: 0, y: 0 }, bg); },
    hitFunc: (context, shape) => {
      context.beginPath();
      context.rect(0, 0, box.w, box.h);
      context.closePath();
      context.fillStrokeShape(shape);
    },
  });
}

/**
 * Let the mark's `node` be dragged on a page `width` × `height`; `onPlace` is given
 * the mark where it was let go. `canDrag` is asked at each press.
 */
export function dragMark(node, mark, { width, height, canDrag = () => true, onPlace }) {
  node.on('pointerdown', () => node.draggable(canDrag()));
  node.on('dragend', () => {
    onPlace({ ...mark, ...markPlace(node.x(), node.y(), width, height, { w: node.width(), h: node.height() }) });
  });
}

/**
 * Lay the proof's mark on its page, last, beside the logo (`#sig-logo`) and the
 * handle (`#sig-text`) already drawn there. `footerLines` is how many lines the
 * footer prints. Nothing is added when the proof carries no mark.
 */
export function addMark(Konva, layer, proof, { width, height, pad, footerLines = 0 }) {
  const mark = normalizeAzimutMark(proof?.azimutMark);
  if (!mark) return null;
  const avoid = ['#sig-logo', '#sig-text']
    .map((id) => layer.findOne(id))
    .filter(Boolean)
    .map((node) => ({ x: node.x(), y: node.y(), w: node.width(), h: node.height() }));
  const footer = footerLines > 0
    ? { lines: footerLines, size: proof.footerSize ?? FOOTER_SIZE, pad, align: proof.footerAlign }
    : null;
  const box = markBox(mark, width, height, { avoid, footer });
  const node = markNode(Konva, mark, box, markGround(proof, box));
  layer.add(node);
  return node;
}

/** What the mark's ink has to read on: the page, or a dark ground when it lies over a picture. */
export function markGround(proof, box) {
  const panels = layoutPanels(proof.panels ?? [], proof.captionSize, proof.layout, proof.space);
  return panels.some((panel) => overlaps(box, panel)) ? BG : (proof.bg ?? BG);
}
