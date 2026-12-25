/**
 * What letting go of a dragged unit means, by where the pointer is.
 *
 * On another unit it goes under it; near the edge of one it goes beside it, where the line
 * shows; in a force's zone it goes straight under the force; on open ground it is taken out of
 * its command. Never under itself, nor under anything it commands.
 */
import { below } from './orbatTree.js';

/** The part of a card, at each end, that means "beside" rather than "under". */
const EDGE = 0.24;

const holds = (box, x, y) => x >= box.x && x <= box.x + box.w && y >= box.y && y <= box.y + box.h;

/**
 * `{ kind: 'under' | 'beside' | 'out', parent, next, line }`, or null where letting go changes
 * nothing. `parent` is the command it goes to, null for none; `next` the unit it goes before
 * (null for last); `line` where to draw the mark between two cards.
 */
export function dropAt(drawing, forest, unit, x, y) {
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
  const zone = drawing.zones.find((each) => holds(each, x, y));
  if (!zone) return node.parent === null ? null : { kind: 'out', parent: null, next: null, line: null };
  if (zone.loose) return node.parent === null ? null : { kind: 'out', parent: null, next: null, line: null };
  if (zone.id === unit || zone.id === node.parent) return null;
  return own.has(zone.id) ? null : { kind: 'under', parent: zone.id, next: null, line: null };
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
