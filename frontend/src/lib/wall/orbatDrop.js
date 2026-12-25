/**
 * What letting go of a dragged unit means, by where the pointer is.
 *
 * On another unit it goes under it; near the edge of one it goes beside it, where the line
 * shows; in a force's zone it goes straight under the force; among those under no command it is
 * taken out of its own; on open ground it is a force of its own. A force let go at the edge of
 * another stands before or after it. Never under itself, nor under anything it commands.
 */
import { below } from './orbatTree.js';

/** The part of a card, at each end, that means "beside" rather than "under". */
const EDGE = 0.24;

const holds = (box, x, y) => x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h;

/** What of an order of battle is under a point: `{ card }`, `{ zone }`, or null for the ground. */
export function thingAt(drawing, x, y) {
  for (const card of drawing.cards.values()) if (holds(card, x, y)) return { card };
  const zone = drawing.zones.find((each) => holds(each, x, y));
  return zone ? { zone } : null;
}

/**
 * `{ kind: 'under' | 'beside' | 'order' | 'loose' | 'force', parent, next, line }`, or null where
 * letting go changes nothing. `parent` is the command it goes to, null for none; `next` the unit it
 * goes before (null for last), or for a force's `order` the force it stands before; `line` where to
 * draw the mark. `loose` is where "Under no command" is offered while nothing stands there.
 */
export function dropAt(drawing, forest, unit, x, y, { loose = null } = {}) {
  const node = forest.nodes.get(unit);
  // a turn of the days took it off the wall while it was in hand
  if (!node) return null;
  const own = new Set([unit, ...[...below(node)].map((each) => each.id)]);
  for (const card of drawing.cards.values()) {
    if (!holds(card, x, y)) continue;
    if (own.has(card.id)) return null;
    const along = card.big ? (x - card.x) / card.w : (y - card.y) / card.h;
    if (along < EDGE || along > 1 - EDGE) return beside(drawing, forest, node, card, along > 0.5);
    return card.id === node.parent ? null : { kind: 'under', parent: card.id, next: null, line: null };
  }
  const force = node.depth === 0;
  // between two forces is the edge of one of them
  const air = force ? 12 : 0;
  const zone = drawing.zones.find((each) => holds({ x: each.x - air, y: each.y - air, w: each.w + 2 * air, h: each.h + 2 * air }, x, y));
  const nowhere = { parent: null, next: null, line: null };
  if (zone?.loose || (loose && holds(loose, x, y))) return node.parent === null && !force ? null : { kind: 'loose', ...nowhere };
  if (!zone) return force ? null : { kind: 'force', ...nowhere };
  if (zone.id === unit || own.has(zone.id)) return null;
  const order = force && edgeOf(drawing, forest, unit, zone, x, y);
  if (order) return order.stays ? null : order;
  return zone.id === node.parent ? null : { kind: 'under', parent: zone.id, next: null, line: null };
}

/** Where a force let go near the edge of another stands, or null in the middle of it. */
function edgeOf(drawing, forest, unit, zone, x, y) {
  // small forces are stacked: before one is over it
  const stacked = drawing.zones.some((each) => each !== zone && each.x === zone.x && each.w === zone.w);
  const along = stacked ? (y - zone.y) / zone.h : (x - zone.x) / zone.w;
  if (along >= EDGE && along <= 1 - EDGE) return null;
  const after = along > 0.5;
  const ids = forest.forces.map((force) => force.id);
  const at = ids.indexOf(zone.id) + (after ? 1 : 0);
  if (ids[at] === unit || ids[at - 1] === unit) return { stays: true };
  const line = stacked
    ? { x: zone.x, y: zone.y + (after ? zone.h + 12 : -12) - 1.5, w: zone.w, h: 3 }
    : { x: zone.x + (after ? zone.w + 12 : -12) - 1.5, y: zone.y, w: 3, h: zone.h };
  return { kind: 'order', parent: null, next: ids[at] ?? null, line };
}

function beside(drawing, forest, node, card, after) {
  const other = forest.nodes.get(card.id);
  const siblings = (other.parent ? forest.nodes.get(other.parent).units : forest.loose).map((each) => each.id).filter((id) => id !== node.id);
  const at = siblings.indexOf(card.id) + (after ? 1 : 0);
  const next = siblings[at] ?? null;
  const same = other.parent === node.parent;
  if (same) {
    const now = (other.parent ? forest.nodes.get(other.parent).units : forest.loose).map((each) => each.id);
    if ((now[now.indexOf(node.id) + 1] ?? null) === next) return null;
  }
  const line = card.big
    ? { x: card.x + (after ? card.w + 8 : -8) - 1.5, y: card.y, w: 3, h: card.h }
    : { x: card.x, y: card.y + (after ? card.h + 4 : -4) - 1.5, w: card.w, h: 3 };
  return { kind: 'beside', parent: other.parent, next, line, same };
}

/** A command's units in order once `unit` stands before `next` (last with none). */
export function orderWith(forest, parent, unit, next) {
  const ids = (parent ? forest.nodes.get(parent)?.units ?? [] : forest.loose).map((each) => each.id).filter((id) => id !== unit);
  const at = next === null ? ids.length : ids.indexOf(next);
  ids.splice(at < 0 ? ids.length : at, 0, unit);
  return ids;
}
