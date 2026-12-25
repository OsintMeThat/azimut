/**
 * What letting go over somebody of the family tree means: over the top of their card a parent of
 * theirs, at its sides a partner, lower down a child. The same for a person dragged from the tree
 * and for a new one from the bar.
 */
const SIDE = 0.2;
const TOP = 0.36;
/** A card is taken for a little more than it is, so that its edges can be aimed at. */
const RIM = 12;

/** `{ rel: 'parent' | 'partner' | 'child', of, line }`, or null over nobody. `cards` are `[{ id, x, y, w, h }]`. */
export function kinAt(cards, x, y) {
  const card = cards.find((box) => x >= box.x - RIM && x <= box.x + box.w + RIM && y >= box.y - RIM && y <= box.y + box.h + RIM);
  if (!card) return null;
  const { x: left, y: top, w, h } = card;
  const [across, down] = [(x - left) / w, (y - top) / h];
  if (across < SIDE || across > 1 - SIDE) return { rel: 'partner', of: card.id, line: { x: across > 0.5 ? left + w + 6 : left - 9, y: top, w: 3, h } };
  if (down < TOP) return { rel: 'parent', of: card.id, line: { x: left, y: top - 9, w, h: 3 } };
  return { rel: 'child', of: card.id, line: { x: left, y: top + h + 6, w, h: 3 } };
}

/** Whether somebody of the tree may be tied so to another, by what it already says: `kin` is `readKin`'s. */
export function mayTie({ parents, partners, kids }, moving, { rel, of }) {
  if (moving === of) return false;
  if (rel === 'partner') return !partners.get(of)?.has(moving);
  const [parent, child] = rel === 'parent' ? [moving, of] : [of, moving];
  if (parents.get(child)?.some((row) => row.id === parent)) return false;
  // nobody is a parent of who they descend from
  const after = new Set([child]);
  for (const id of after) for (const kid of kids.get(id) ?? []) after.add(kid);
  return !after.has(parent);
}
