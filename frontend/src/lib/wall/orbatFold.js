/**
 * Which units an order of battle keeps folded.
 *
 * Nothing folds while the whole tree fits on screen at a size that reads. When it does not, the
 * smallest levels fold first, and of a level the calmest: nothing disputed, nothing new, few
 * losses. It stops as soon as the rest fits. What the analyst folded or opened stays so whatever
 * the room, and what a search, a gap or a turn of the day opened is open until it is folded again.
 *
 * The choice looks at everything the case dates, never at the day being read: turning the days
 * must not fold and unfold the wall under its reader. The family tree folds by the same rule.
 */
import { below, NEWS } from './orbatTree.js';

/** The smallest a wall is drawn and still read, as a zoom. */
export const READABLE = 0.7;

/** The room a canvas has for a tree, by steps: a window made a little narrower folds nothing. Null before it is measured. */
export function roomOf({ width, height } = {}) {
  const step = (size, least) => Math.max(least, Math.floor(size / 40) * 40);
  return width && height ? { w: step(width - 48, 480), h: step(height - 106, 320) } : null;
}

/** How high a unit stands: its rank, or when its size is not known, how much is under it. */
function stature(node) {
  if (node.rank !== null) return node.rank;
  let height = 0;
  for (const unit of node.units) height = Math.max(height, 1 + stature({ ...unit, rank: null }));
  return node.units.length ? Math.max(3, height) : 2;
}

/** The commands that may fold, the first to go first. A force never folds, nor a unit that is all it has. */
export function foldOrder(forest, lives) {
  let newest = -Infinity;
  for (const id of forest.nodes.keys()) for (const day of lives.get(id)?.turns ?? []) newest = Math.max(newest, day);
  const rows = [];
  for (const node of forest.nodes.values()) {
    if (!node.units.length || node.depth === 0) continue;
    const parent = node.parent && forest.nodes.get(node.parent);
    if (parent?.depth === 0 && parent.units.length === 1) continue;
    const row = { id: node.id, level: stature(node), restless: 0, lost: 0, at: rows.length };
    let news = false;
    let disputed = false;
    for (const unit of below(node)) {
      const life = lives.get(unit.id);
      if (!life) continue;
      row.lost += life.lost;
      disputed ||= life.disputed;
      news ||= life.turns.some((day) => day > newest - NEWS);
    }
    row.restless = Number(news) + Number(disputed);
    rows.push(row);
  }
  return rows.sort((a, b) => a.level - b.level || a.restless - b.restless || a.lost - b.lost || a.at - b.at).map((row) => row.id);
}

/**
 * The folded units, as a Set. `folds` is the wall's own (`true` folded, `false` opened by hand),
 * `opened` what was opened for the reader meanwhile, `order` what may fold by itself in turn, and
 * `fits(folded)` whether the wall drawn so is read whole.
 */
export function foldedOf({ order, folds = {}, opened = new Set(), fits }) {
  const byHand = new Set(Object.keys(folds).filter((id) => folds[id] === true && !opened.has(id)));
  if (fits(byHand)) return byHand;
  const turn = order.filter((id) => !(id in folds) && !opened.has(id));
  const upTo = (count) => new Set([...byHand, ...turn.slice(0, count)]);
  let [low, high] = [1, turn.length];
  while (low < high) {
    const middle = (low + high) >> 1;
    if (fits(upTo(middle))) high = middle;
    else low = middle + 1;
  }
  return upTo(Math.min(low, turn.length));
}

/** What to open so that a unit shows: every command above it that is folded. */
export function above(forest, id) {
  const out = [];
  for (let node = forest.nodes.get(forest.nodes.get(id)?.parent); node; node = forest.nodes.get(node.parent)) out.push(node.id);
  return out;
}
