/**
 * How the two ends of an arrow, a line or a curve are drawn in Geo Proof: nothing, a
 * filled or an open arrow, a dot or a bar, each end its own.
 *
 * Stored as `heads: { start, end }`, and only when it is not what the mark's kind
 * draws on its own, so a proof from before it reads and saves as it did. The filled
 * arrow is Konva's; the others are laid over the same line, their size following its
 * width like the arrow's.
 */

/** What an end can be, with its drawing on a 26 × 14 button, the end on the right. */
export const LINE_ENDS = [
  { id: 'none', label: 'Plain', path: 'M3 7h20' },
  { id: 'arrow', label: 'Arrow', path: 'M3 7h12', solid: 'M23 7 14 2.5v9L23 7Z' },
  { id: 'open', label: 'Open arrow', path: 'M3 7h20M16 2l7 5-7 5' },
  { id: 'dot', label: 'Dot', path: 'M3 7h14', solid: 'M23.5 7a3.5 3.5 0 1 1-7 0 3.5 3.5 0 0 1 7 0Z' },
  { id: 'bar', label: 'Bar', path: 'M3 7h20M23 2v10' },
];
const IDS = new Set(LINE_ENDS.map((one) => one.id));

/** The kinds that have two ends to draw. */
export const ENDED = new Set(['arrow', 'line', 'curve']);

/** The ends a kind is drawn with when a mark says nothing: an arrow points where it was drawn to. */
export const defaultEnds = (kind) => ({ start: 'none', end: kind === 'arrow' ? 'arrow' : 'none' });

/** A mark's two ends, anything unreadable read as its kind's own. */
export function endsOf(shape) {
  const own = defaultEnds(shape?.kind);
  const of = (side) => (IDS.has(shape?.heads?.[side]) ? shape.heads[side] : own[side]);
  return { start: of('start'), end: of('end') };
}

/** The `heads` a mark of this kind is stored with for these ends: none for its kind's own. */
export function headsFor(kind, ends) {
  const own = defaultEnds(kind);
  const heads = { start: ends.start ?? own.start, end: ends.end ?? own.end };
  return heads.start === own.start && heads.end === own.end ? {} : { heads };
}

/**
 * The way each end points, in radians, out of the line. `tension` are Konva's own
 * control points for a line bent through more than two points, null for a straight one.
 */
export function endAngles(points, tension = null) {
  const n = points.length;
  const away = (tipX, tipY, candidates) => {
    for (const [x, y] of candidates) {
      if (Math.hypot(tipX - x, tipY - y) > 1e-9) return Math.atan2(tipY - y, tipX - x);
    }
    return 0;
  };
  const bent = tension?.length >= 4;
  return {
    start: away(points[0], points[1], [
      ...(bent ? [[tension[0], tension[1]]] : []), [points[2], points[3]],
    ]),
    end: away(points[n - 2], points[n - 1], [
      ...(bent ? [[tension[tension.length - 2], tension[tension.length - 1]]] : []), [points[n - 4], points[n - 3]],
    ]),
  };
}

/** Trace an end on `ctx`, its tip at the origin pointing along +x. Returns whether it is filled. */
function trace(ctx, id, size, width) {
  if (id === 'dot') {
    ctx.arc(0, 0, size * 0.36, 0, Math.PI * 2, false);
    ctx.closePath();
    return true;
  }
  if (id === 'open') {
    const back = size * 0.95 + width * 0.6;
    ctx.moveTo(-back, back * 0.62);
    ctx.lineTo(0, 0);
    ctx.lineTo(-back, -back * 0.62);
    return false;
  }
  const half = size * 0.6 + width * 0.5;
  ctx.moveTo(0, -half);
  ctx.lineTo(0, half);
  return false;
}

const OURS = new Set(['open', 'dot', 'bar']);

/** Draw the ends Konva has none of over the line it just drew, never dashed. */
function drawEnds(ctx, shape, ends) {
  const points = shape.points();
  if (points.length < 4) return;
  const bent = shape.tension() !== 0 && points.length > 4;
  const angles = endAngles(points, bent ? shape.getTensionPoints() : null);
  const dashed = shape.dashEnabled();
  if (dashed) {
    shape.attrs.dashEnabled = false;
    ctx.setLineDash([]);
  }
  for (const side of ['start', 'end']) {
    if (!OURS.has(ends[side])) continue;
    const at = side === 'start' ? 0 : points.length - 2;
    ctx.save();
    ctx.beginPath();
    ctx.translate(points[at], points[at + 1]);
    ctx.rotate(angles[side]);
    const filled = trace(ctx, ends[side], shape.pointerWidth(), shape.strokeWidth());
    ctx.restore();
    if (filled) ctx.fillStrokeShape(shape);
    else ctx.strokeShape(shape);
  }
  if (dashed) shape.attrs.dashEnabled = true;
}

/**
 * What a `Konva.Arrow` is given to draw these ends, `size` being an arrow head's in the
 * line's own pixels.
 */
export function endAttrs(ends, size) {
  const plain = ends.start === 'none' && ends.end === 'none';
  return {
    pointerLength: plain ? 0 : size,
    pointerWidth: plain ? 0 : size,
    pointerAtBeginning: ends.start === 'arrow',
    pointerAtEnding: plain || ends.end === 'arrow',
    ...(OURS.has(ends.start) || OURS.has(ends.end) ? {
      sceneFunc(ctx, shape) {
        shape._sceneFunc(ctx);
        drawEnds(ctx, shape, ends);
      },
    } : {}),
  };
}
