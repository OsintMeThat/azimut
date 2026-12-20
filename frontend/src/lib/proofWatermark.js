/**
 * Watermarks over a proof: words, or the analyst's logo from Settings → Publishing,
 * as many as wanted. Each one is repeated across the whole page, which a crop cannot
 * take off, or laid once where it is dragged.
 *
 * Part of the look, like the signature: a template carries them and a new slide keeps
 * them. A proof without any saves exactly as it did. They are drawn last, over the
 * pictures, the marks and the signature, into the layer the export reads, and never on
 * somebody else's published picture.
 */

/** How many one proof holds. Past a few dozen nothing more is readable anyway. */
export const WATERMARK_MAX = 50;
export const WATERMARK_TEXT_MAX = 80;

/** Each setting's default and its bounds, the server's (`api/templates.ProofWatermark`) too. */
export const WATERMARK_SIZE = { initial: 48, min: 10, max: 400 };
export const WATERMARK_OPACITY = { initial: 0.25, min: 0.05, max: 1 };
export const WATERMARK_ANGLE = { initial: -30, min: -90, max: 90 };
export const WATERMARK_SPACING = { initial: 2, min: 0.3, max: 6 };
export const WATERMARK_COLOR = '#ffffff';

/** The most copies one repeated watermark draws: past it, they spread further apart. */
export const TILE_MAX = 2500;

export const WATERMARK_KINDS = [
  { id: 'text', label: 'Text' },
  { id: 'logo', label: 'Logo' },
];

/** What the watermark settings say on hover, one clause each (`proofWatermark.test.js`). */
export const WATERMARK_HELP = {
  add: 'Lays words or your logo over the proof, as many as you want',
  kind: 'Words you type, or your logo from Settings → Publishing',
  text: 'The words the watermark prints',
  repeat: 'Repeat fills the page, so a crop cannot remove it; Once sits where you drag it',
  size: 'How tall the words or the logo stand',
  opacity: 'How much of the picture shows through',
  angle: 'How far the watermark is turned',
  spacing: 'The room between two copies',
  colour: 'The colour of the words',
  remove: 'Removes this watermark',
};

const ID = /^[A-Za-z0-9_-]{1,40}$/;

const clamp = (value, lo, hi) => Math.max(lo, Math.min(hi, value));
const bounded = (value, { initial, min, max }) => (Number.isFinite(value) ? clamp(value, min, max) : initial);

function color(value) {
  const text = typeof value === 'string' ? value.trim().toLowerCase() : '';
  return /^#[0-9a-f]{6}$/.test(text) ? text : WATERMARK_COLOR;
}

function freshId() {
  return `w${Math.random().toString(36).slice(2, 10)}`;
}

/** A new watermark: words or the logo, repeated across the page, faint and turned. */
export function newWatermark({ kind = 'text', text = '' } = {}) {
  return {
    id: freshId(),
    kind: kind === 'logo' ? 'logo' : 'text',
    text: String(text ?? '').slice(0, WATERMARK_TEXT_MAX),
    color: WATERMARK_COLOR,
    opacity: WATERMARK_OPACITY.initial,
    size: WATERMARK_SIZE.initial,
    angle: WATERMARK_ANGLE.initial,
    tile: true,
    spacing: WATERMARK_SPACING.initial,
    x: 0.5,
    y: 0.5,
  };
}

/** One watermark as stored, or null for something that is not one. */
export function normalizeWatermark(mark) {
  if (!mark || typeof mark !== 'object' || Array.isArray(mark)) return null;
  return {
    id: typeof mark.id === 'string' && ID.test(mark.id) ? mark.id : '',
    kind: mark.kind === 'logo' ? 'logo' : 'text',
    text: typeof mark.text === 'string' ? mark.text.slice(0, WATERMARK_TEXT_MAX) : '',
    color: color(mark.color),
    opacity: bounded(mark.opacity, WATERMARK_OPACITY),
    size: bounded(mark.size, WATERMARK_SIZE),
    angle: bounded(mark.angle, WATERMARK_ANGLE),
    tile: mark.tile !== false,
    spacing: bounded(mark.spacing, WATERMARK_SPACING),
    x: Number.isFinite(mark.x) ? clamp(mark.x, 0, 1) : 0.5,
    y: Number.isFinite(mark.y) ? clamp(mark.y, 0, 1) : 0.5,
  };
}

/**
 * A proof's watermarks as stored: what is not one is dropped, the list stops at
 * WATERMARK_MAX, and each keeps an id of its own (a missing or repeated one is given
 * one from its place, so the same list always reads the same).
 */
export function normalizeWatermarks(list) {
  if (!Array.isArray(list)) return [];
  const taken = new Set();
  const out = [];
  for (const raw of list) {
    if (out.length >= WATERMARK_MAX) break;
    const mark = normalizeWatermark(raw);
    if (!mark) continue;
    if (!mark.id || taken.has(mark.id)) {
      let n = out.length + 1;
      while (taken.has(`w${n}`)) n++;
      mark.id = `w${n}`;
    }
    taken.add(mark.id);
    out.push(mark);
  }
  return out;
}

/** What a watermark's row is called in a list: its words, or Logo. */
export function watermarkName(mark) {
  if (mark.kind === 'logo') return 'Logo';
  return mark.text.trim() || 'No words yet';
}

/**
 * Where a repeated watermark's copies stand, around the page's centre in the frame
 * its angle turns: rows a copy and a gap apart, every other one shifted half a step
 * like bricks, one copy on the centre, as many as cover the page's corners whichever
 * way it is turned. Spread further apart when that would take more than TILE_MAX.
 *
 * `itemW` × `itemH` is one copy; the gap is `spacing` times its height.
 */
export function tileCenters(width, height, itemW, itemH, spacing) {
  const gap = Math.max(0, spacing) * itemH;
  let stepX = Math.max(1, itemW + gap);
  let stepY = Math.max(1, itemH + gap);
  const reach = Math.hypot(width, height) / 2 + Math.max(itemW, itemH);
  let cols = Math.ceil(reach / stepX) + 1;
  let rows = Math.ceil(reach / stepY);
  // Rounding up adds a row or a column, so spreading is asked again until it fits.
  for (let tries = 0; tries < 8 && (2 * cols + 1) * (2 * rows + 1) > TILE_MAX; tries++) {
    const k = Math.sqrt(((2 * cols + 1) * (2 * rows + 1)) / TILE_MAX) * 1.02;
    stepX *= k;
    stepY *= k;
    cols = Math.ceil(reach / stepX) + 1;
    rows = Math.ceil(reach / stepY);
  }
  const out = [];
  for (let r = -rows; r <= rows; r++) {
    const shift = Math.abs(r) % 2 ? stepX / 2 : 0;
    for (let c = -cols; c <= cols; c++) out.push({ x: c * stepX + shift, y: r * stepY });
  }
  return out;
}

/** The logo's size at the watermark's height. */
function logoSize(mark, logo) {
  const nw = logo?.naturalWidth || logo?.width || 1;
  const nh = logo?.naturalHeight || logo?.height || 1;
  return [mark.size * (nw / nh), mark.size];
}

const fontOf = (mark, face) => `bold ${mark.size}px ${face}`;

/** A repeated watermark: one shape that draws every copy, clipped to the page, never in the way of a press. */
function tileNode(Konva, mark, { width, height, face, logo }) {
  return new Konva.Shape({
    id: `wm-${mark.id}`,
    x: 0, y: 0, width, height,
    opacity: mark.opacity,
    listening: false,
    sceneFunc(context) {
      const ctx = context._context ?? context;
      ctx.save();
      ctx.beginPath();
      ctx.rect(0, 0, width, height);
      ctx.clip();
      ctx.translate(width / 2, height / 2);
      ctx.rotate((mark.angle * Math.PI) / 180);
      if (mark.kind === 'logo') {
        const [w, h] = logoSize(mark, logo);
        for (const at of tileCenters(width, height, w, h, mark.spacing)) {
          ctx.drawImage(logo, at.x - w / 2, at.y - h / 2, w, h);
        }
      } else {
        const words = mark.text.trim();
        ctx.font = fontOf(mark, face);
        ctx.fillStyle = mark.color;
        ctx.textAlign = 'center';
        ctx.textBaseline = 'middle';
        const w = ctx.measureText(words).width;
        for (const at of tileCenters(width, height, w, mark.size, mark.spacing)) ctx.fillText(words, at.x, at.y);
      }
      ctx.restore();
    },
  });
}

/** A watermark laid once: its centre at its place on the page, turned about it. */
function onceNode(Konva, mark, { width, height, face, logo }) {
  const at = { x: mark.x * width, y: mark.y * height };
  const node = mark.kind === 'logo'
    ? new Konva.Image({ image: logo, width: logoSize(mark, logo)[0], height: logoSize(mark, logo)[1] })
    : new Konva.Text({
        text: mark.text.trim(), fontSize: mark.size, fontStyle: 'bold', fontFamily: face,
        fill: mark.color, wrap: 'none',
      });
  node.setAttrs({
    id: `wm-${mark.id}`, ...at, rotation: mark.angle, opacity: mark.opacity,
    offsetX: node.width() / 2, offsetY: node.height() / 2,
  });
  return node;
}

/**
 * The nodes a proof's watermarks draw, in their order, each with the watermark it is:
 * `[{ mark, node }]`. One with nothing to show (no words, or the logo while none is
 * saved) draws nothing. `face` is the proof's font stack; `logo` the analyst's picture.
 */
export function watermarkNodes(Konva, watermarks, { width, height, face, logo = null }) {
  const out = [];
  for (const mark of normalizeWatermarks(watermarks)) {
    if (mark.kind === 'logo' ? !logo : !mark.text.trim()) continue;
    const node = mark.tile
      ? tileNode(Konva, mark, { width, height, face, logo })
      : onceNode(Konva, mark, { width, height, face, logo });
    out.push({ mark, node });
  }
  return out;
}

/** Where a watermark laid once stands, as a share of the page, from where its centre was dropped. */
export function watermarkPlace(x, y, width, height) {
  return {
    x: Math.round(clamp(width > 0 ? x / width : 0.5, 0, 1) * 10_000) / 10_000,
    y: Math.round(clamp(height > 0 ? y / height : 0.5, 0, 1) * 10_000) / 10_000,
  };
}
