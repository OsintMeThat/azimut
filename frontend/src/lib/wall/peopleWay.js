/**
 * The way between two cards: the ties that lead from one to the other, and which of them is the
 * least sure, since what is concluded from a chain is worth no more than its weakest link.
 *
 * The shortest way wins, and among those the surest. What ended, waits for an answer, was ruled
 * out or belongs to the wall alone leads nowhere.
 */
import { LEVELS } from './cardFacts.js';

/** What a tie costs: one step each, and a little more the less sure it is. */
const COST = { 3: 0, 2: 1, 0: 2, 1: 3 };
/** From the weakest: a possible tie, one nobody rated, then the sure ones. */
const WEAKEST = [1, 0, 2, 3];
const leads = (tie) => tie.kind !== 'line' && !tie.past && !tie.waiting && tie.confidence !== -1;

/** `[{ tie, from, to }]` in the order they are walked, or null when nothing leads there. */
export function wayBetween(ties, from, to) {
  const next = new Map();
  const add = (a, b, tie) => { const list = next.get(a); if (list) list.push([b, tie]); else next.set(a, [[b, tie]]); };
  for (const tie of ties) {
    if (!leads(tie)) continue;
    add(tie.from, tie.to, tie);
    add(tie.to, tie.from, tie);
  }
  const best = new Map([[from, { steps: 0, cost: 0, by: null }]]);
  let edge = [from];
  while (edge.length && !best.has(to)) {
    const reached = new Map();
    for (const at of edge) {
      const here = best.get(at);
      for (const [other, tie] of next.get(at) ?? []) {
        if (best.has(other)) continue;
        const cost = here.cost + (COST[tie.confidence] ?? 2);
        if (!reached.has(other) || cost < reached.get(other).cost) reached.set(other, { steps: here.steps + 1, cost, by: { tie, from: at } });
      }
    }
    for (const [id, one] of reached) best.set(id, one);
    edge = [...reached.keys()];
  }
  if (!best.has(to) || from === to) return null;
  const steps = [];
  for (let at = to; at !== from; at = steps[0].from) {
    const { tie, from: before } = best.get(at).by;
    steps.unshift({ tie, from: before, to: at });
  }
  return steps;
}

/** The least sure tie of a way, and its level in words: `{ tie, word }`. */
export function weakestOf(steps) {
  const [weakest] = [...steps].sort((a, b) => WEAKEST.indexOf(a.tie.confidence) - WEAKEST.indexOf(b.tie.confidence));
  const { tie } = weakest;
  return { tie, word: tie.confidence ? LEVELS.find((level) => level.value === tie.confidence).label.toLowerCase() : 'not rated yet' };
}
