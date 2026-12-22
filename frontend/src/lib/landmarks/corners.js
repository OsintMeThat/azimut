/**
 * A drawn shape's corners edited by hand, the same way on the photo, on the plan and on the layout seen
 * from above: a corner dragged, a corner added by dragging the ghost between two, a corner taken away by
 * a double click on it. Pure over lists of points, whatever their units: the panes say where they stand
 * on screen and hand back the points in their own.
 */

/** The fewest corners a shape keeps: a line two, an outline three. */
export const LEAST = Object.freeze({ line: 2, polygon: 3 });

/** Two corners closer than this on screen, pixels, are crowded: their handles shrink so the shape shows. */
export const CORNER_ROOM = 12;
/** A side shorter than this on screen, pixels, has no ghost: there is no room to grab one between its ends. */
export const GHOST_ROOM = 28;

/** Whether a corner can be taken away: the shape keeps its fewest. */
export const canRemove = (points, form) => (points?.length ?? 0) > (LEAST[form] ?? 1);

/** The points with a corner put after the `after`th one (after the last, on an outline's closing side). */
export function withCorner(points, after, point) {
  const list = (points ?? []).map((one) => [...one]);
  if (!(after >= 0 && after < list.length) || !Array.isArray(point)) return list;
  list.splice(after + 1, 0, [...point]);
  return list;
}

/** The points without the `index`th corner, or null when the shape would keep too few. */
export function withoutCorner(points, index, form) {
  if (!canRemove(points, form) || !(index >= 0 && index < points.length)) return null;
  return points.filter((_, i) => i !== index).map((one) => [...one]);
}

/** Whether any two corners in a row stand closer on screen than `room` pixels. */
export const crowded = (pts, room = CORNER_ROOM) => pts.some((p, i) => i > 0 && p && pts[i - 1] && Math.hypot(p.x - pts[i - 1].x, p.y - pts[i - 1].y) < room);

/**
 * Where a shape's ghosts stand on screen, `{ x, y, after }`: the middle of each side long enough to grab one
 * from, an outline's closing side too. `pts` are the corners on screen in order, null for one not shown.
 */
export function ghostsOf(pts, closed, room = GHOST_ROOM) {
  const out = [];
  const sides = closed ? pts.length : pts.length - 1;
  for (let i = 0; i < sides; i += 1) {
    const a = pts[i];
    const b = pts[(i + 1) % pts.length];
    if (!a || !b || Math.hypot(b.x - a.x, b.y - a.y) < room) continue;
    out.push({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2, after: i });
  }
  return out;
}

/** The middle of the `after`th side, in the points' own units: where a ghost's corner is put first. */
export function sideMiddle(points, after) {
  const a = points[after];
  const b = points[(after + 1) % points.length];
  return a && b ? [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2] : null;
}

/** The hover a corner's handle says, and a ghost's. */
export const CORNER_TITLE = 'Drag this corner · double-click to take it away';
export const GHOST_TITLE = 'Drag to add a corner here';

/**
 * What a double click on a drawn thing does, from what the press before it landed on: a corner taken away
 * (`{ remove: id, index }`), or the thing asked what it is (`{ ask: id }`); null on nothing. The browser
 * may aim a double click at the pane that held the pointer, so the press's own target says it.
 */
export function doubleClickOn(pressed) {
  if (!pressed?.id) return null;
  if (pressed.handle === 'corner' && Number.isInteger(pressed.index)) return { remove: pressed.id, index: pressed.index };
  return { ask: pressed.id };
}

/** How long after a press a double click still counts as the press's, milliseconds. */
export const DOUBLE_MS = 700;

/** What a press landed on, read off its target: `{ id, handle, index, at }`, or null on nothing drawn. */
export function pressedOn(target, { attr = 'data-clue', now = Date.now() } = {}) {
  const handle = target?.closest?.('[data-handle]');
  const marker = target?.closest?.(`[${attr}]`);
  const id = handle?.getAttribute?.(attr) ?? marker?.getAttribute?.(attr) ?? null;
  if (!id) return null;
  const index = Number(handle?.getAttribute?.('data-index'));
  return { id, handle: handle?.getAttribute?.('data-handle') ?? null, index: Number.isInteger(index) ? index : null, at: now };
}

/** The press a double click is about, while it is recent enough: else null. */
export const recentPress = (pressed, now = Date.now()) => (pressed && now - pressed.at <= DOUBLE_MS ? pressed : null);
