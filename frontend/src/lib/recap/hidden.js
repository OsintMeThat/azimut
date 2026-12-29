/**
 * A scene's footage as its proof lets it be seen: the part its crop or its cut keeps, and
 * every blur box and filled box of the proof over it (`engine/scenes.footage_shown`). The
 * blur is Geo Proof's own (`lib/proofBlur.js`), worked out on the picture at its full size and
 * stronger.
 *
 * It answers a picture that hides all of it, or it throws: nobody is handed one that hides
 * a part, and the place then goes without a picture.
 */
import { blurredBox, createBlurCache } from '../proofBlur.js';
import { blurPatch, fitSurfaceCut, normalizeSourceCrop, normalizeSurfaceAngle } from '../proofSurface.js';
import { defaultCanvas } from './ground.js';

const RAD = Math.PI / 180;
/** How much harder than Geo Proof a map blurs: at Geo Proof's strength a plate boxed tight can still be guessed. */
export const HARDER = 2.5;
/** What shows where a cut picture has none. */
const EMPTY = '#14161a';

/**
 * `picture` as the proof shows it, on a canvas at most `width` wide. `hides` is the row's
 * `footage_hides`, `{ size, crop, cut, rotation, boxes }`, in the pixels of a picture of that
 * `size`; `blur(imageData, radius)` blurs pixels in place (`proofBlur.konvaBlur`).
 */
export function shownPicture(picture, hides, { width, blur, makeCanvas = defaultCanvas }) {
  const size = [picture.width, picture.height];
  // a file replaced since the proof was saved: its boxes say nothing of this one
  if (size.some((side, i) => Math.abs(side - hides.size?.[i]) > 1 || !Number.isFinite(hides.size?.[i]))) {
    throw new Error('the picture is not the one the proof was drawn on');
  }
  const crop = normalizeSourceCrop(hides.crop, size);
  const cut = crop ? null : fitSurfaceCut(hides.cut, size);
  if ((hides.crop && !crop && !covers(hides.crop, size)) || (hides.cut && !crop && !cut)) throw new Error('the part the proof shows cannot be read');
  const part = cut ?? crop ?? { x: 0, y: 0, w: size[0], h: size[1] };
  const scale = Math.min(1, width / part.w);
  const canvas = makeCanvas(Math.max(1, Math.round(part.w * scale)), Math.max(1, Math.round(part.h * scale)));
  const ctx = canvas.getContext('2d');
  ctx.fillStyle = EMPTY;
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.scale(canvas.width / part.w, canvas.height / part.h);
  ctx.translate(-part.x, -part.y);
  if (cut) {
    // a cut is square to the page, measured from the middle of its turned picture
    ctx.rotate(normalizeSurfaceAngle(hides.rotation) * RAD);
    ctx.translate(-size[0] / 2, -size[1] / 2);
  }
  ctx.imageSmoothingQuality = 'high';
  ctx.drawImage(picture, 0, 0);
  // a box ends on a whole pixel of the canvas or past it, so none is half shown
  const spare = 1 / scale;
  const patches = createBlurCache({ blur, makeCanvas });
  const from = crop ?? { x: 0, y: 0 };
  // the blurs first: each lays the picture down again, and would show under a cover
  for (const box of hides.boxes.filter((one) => one.kind === 'blur')) {
    const own = { x: box.x - from.x, y: box.y - from.y, w: box.w, h: box.h, rotation: box.rotation };
    if (!blurPatch(own, size, crop)) continue; // off the part shown
    const blurred = blurredBox(patches, own, { img: picture, sourceNatural: size, crop }, HARDER);
    if (!blurred) throw new Error('what the proof blurs cannot be blurred');
    ctx.save();
    ctx.translate(box.x, box.y);
    ctx.rotate(box.rotation * RAD);
    ctx.beginPath();
    ctx.rect(-spare, -spare, box.w + 2 * spare, box.h + 2 * spare);
    ctx.clip();
    ctx.translate(blurred.dx, blurred.dy);
    ctx.rotate(blurred.turn * RAD);
    ctx.drawImage(blurred.image, 0, 0, blurred.w, blurred.h);
    ctx.restore();
  }
  for (const box of hides.boxes.filter((one) => one.kind !== 'blur')) {
    ctx.save();
    ctx.translate(box.x, box.y);
    ctx.rotate(box.rotation * RAD);
    ctx.fillStyle = box.color;
    ctx.beginPath();
    if (box.shape === 'ellipse') ctx.ellipse(0, 0, box.w / 2 + spare, box.h / 2 + spare, 0, 0, 2 * Math.PI);
    else ctx.rect(-spare, -spare, box.w + 2 * spare, box.h + 2 * spare);
    ctx.fill();
    ctx.restore();
  }
  return canvas;
}

/** Whether a crop keeps the whole picture, which reads as none. */
const covers = (crop, [w, h]) => crop.x <= 0.5 && crop.y <= 0.5 && crop.x + crop.w >= w - 0.5 && crop.y + crop.h >= h - 0.5;
