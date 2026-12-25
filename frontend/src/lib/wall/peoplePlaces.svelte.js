/**
 * Where each card is drawn at this moment, between where it was and where the wall keeps it.
 *
 * A card dragged follows the hand; one moved by Undo, Tidy or another tab travels there, its ties
 * with it, in the time it takes to see which went where. Reduced motion puts it there at once.
 * One loop moves everything and stops when nothing does. `tick` is what a drawing reads to follow.
 */
const SPEED = 13;
const calm = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

export function createPlaces() {
  let tick = $state(0);
  const at = new Map();
  const goals = new Map();
  let frame = 0;
  let last = 0;

  function step(now) {
    frame = 0;
    const share = 1 - Math.exp(-Math.min(0.05, (now - last) / 1000) * SPEED);
    last = now;
    for (const [id, goal] of goals) {
      const spot = at.get(id);
      if (!spot || Math.abs(goal.x - spot.x) + Math.abs(goal.y - spot.y) < 0.6) {
        at.set(id, goal);
        goals.delete(id);
      } else at.set(id, { x: spot.x + (goal.x - spot.x) * share, y: spot.y + (goal.y - spot.y) * share });
    }
    tick += 1;
    if (goals.size) frame = requestAnimationFrame(step);
  }

  return {
    get tick() { return tick; },
    /** Whether a card is still on its way. Asked with `tick`. */
    get moving() { return goals.size > 0; },
    /** Where a card is now. */
    of: (id) => at.get(id) ?? null,
    /** Where the wall keeps its cards: a new one appears there, or comes from where `from(id)` says. */
    settle(wanted, { now = false, from = null } = {}) {
      let changed = false;
      for (const id of [...at.keys()]) {
        if (wanted.has(id)) continue;
        at.delete(id);
        goals.delete(id);
        changed = true;
      }
      const still = now || calm();
      for (const [id, goal] of wanted) {
        const spot = at.get(id) ?? from?.(id) ?? null;
        const there = spot && spot.x === goal.x && spot.y === goal.y;
        if (there && at.has(id) && !goals.has(id)) continue;
        changed = true;
        if (there || !spot || still) {
          at.set(id, { x: goal.x, y: goal.y });
          goals.delete(id);
        } else {
          if (!at.has(id)) at.set(id, { x: spot.x, y: spot.y });
          goals.set(id, { x: goal.x, y: goal.y });
        }
      }
      if (goals.size && !frame) {
        last = performance.now();
        frame = requestAnimationFrame(step);
      }
      if (changed) tick += 1;
    },
    /** Put cards somewhere at once: they are in the hand. */
    carry(spots) {
      for (const [id, spot] of spots) {
        at.set(id, spot);
        goals.delete(id);
      }
      tick += 1;
    },
    stop() {
      cancelAnimationFrame(frame);
      frame = 0;
      goals.clear();
    },
  };
}

/** How wide the box is that asks how two cards are tied, and how tall between two people. */
export const WORDS_WIDTH = 292;
const WORDS_TALL = 410;

/**
 * Where that box opens, in the window: beside the card the line came to, on the side away from the
 * other one, so that both are still seen while their tie is worded. `from` and `to` are the two
 * cards in the window's pixels, `view` its `{ w, h }`. Answers the point its corner goes to.
 */
export function besideTie(from, to, view, gap = 14) {
  const right = to.x + to.w + gap;
  const left = to.x - gap - WORDS_WIDTH;
  const [onRight, onLeft] = [right + WORDS_WIDTH <= view.w - 8, left >= 8];
  const forward = to.x + to.w / 2 >= from.x + from.w / 2;
  // low on the screen it slides up beside the card rather than jump above it
  const y = Math.max(8, Math.min(to.y, view.h - 8 - WORDS_TALL));
  if (forward ? onRight : onRight && !onLeft) return { x: right, y };
  if (onLeft) return { x: left, y };
  return { x: Math.max(8, Math.min(right, view.w - 8 - WORDS_WIDTH)), y: Math.max(from.y + from.h, to.y + to.h) + gap };
}
