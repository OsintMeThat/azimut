/**
 * Where the recap map's labels go. Each label belongs to an anchor, the box of a dot or
 * of a group's outline, and stands beside it, or further off on a leader when its
 * neighbours leave no room. No label covers another, a dot, or anything already laid on
 * the page, as long as there is room for it anywhere near, and none ends nearer to another
 * place's dot than to its own while a nearer spot is free.
 *
 * Every label tries the same places round its anchor, near ones first, and takes the
 * cheapest given where the others stand; a few rounds of it settle. What a place costs is
 * reckoned only as far as it can still be the cheapest, so a crowd takes no longer than a
 * press can wait. Pure and deterministic: the same places always give the same map.
 */
import { crosses, grown, middle, nearest, overlaps, through } from './page.js';

/** How far from its anchor a label stands without a leader, in pixels. */
export const BESIDE = 8;
const STEPS = [30, 48, 70, 96, 126, 160, 200, 250, 310];
const AWAY_TURNS = Array.from({ length: 16 }, (_, i) => i * 22.5);
/** Past this many labels, half the turns and a few rounds: a crowd is laid out as fast as a few. */
export const CROWD = 40;
/** Past this many the page has no room for them all: half the steps too, and two rounds. */
const FULL = 100;
const half = (list) => list.filter((_, i) => i % 2 === 0);
const ALL = { steps: STEPS, turns: AWAY_TURNS, rounds: 12 };
const FEWER = { steps: STEPS, turns: half(AWAY_TURNS), rounds: 3 };
const FEWEST = { steps: half(STEPS), turns: half(AWAY_TURNS), rounds: 2 };

const HARD = 1e6; // covering something, or off the page
const CROSS = 3e4; // a leader over another leader, a dot or a label
const LINE = 60; // over a line drawn on the map
// nearer to another place's dot than to its own: more than a spot over three lines
// costs, so a label only strays there when every nearer spot is taken
const STRAY = 200;

const CLEAR = 5; // round a dot
const APART = 7; // between two labels

/**
 * The places right beside an anchor, no leader needed: at its right, at its left, over
 * and under it, then its corners. The number always stands next to the anchor, so a label
 * running to the left is turned round (`flip`): its time first, its number last.
 */
function beside({ anchor, w, h, slip }) {
  const [cx, cy] = middle(anchor);
  const [right, left] = [anchor.x + anchor.w, anchor.x - w];
  const [over, under] = [anchor.y - h, anchor.y + anchor.h];
  const near = 3;
  return [
    { x: right + BESIDE, y: cy - h / 2, cost: 0 }, { x: left - BESIDE, y: cy - h / 2, cost: 5, flip: true },
    { x: cx - slip / 2, y: over - BESIDE, cost: 8 }, { x: cx - slip / 2, y: under + BESIDE, cost: 8 },
    { x: cx + slip / 2 - w, y: over - BESIDE, cost: 11, flip: true }, { x: cx + slip / 2 - w, y: under + BESIDE, cost: 11, flip: true },
    { x: right + near, y: over - near, cost: 14 }, { x: right + near, y: under + near, cost: 14 },
    { x: left - near, y: over - near, cost: 17, flip: true }, { x: left - near, y: under + near, cost: 17, flip: true },
  ].map(({ x, y, cost, flip = false }) => ({ box: { x, y, w, h }, cost, flip, leader: null }));
}

/** A label's box on a leader, `distance` from its anchor, turned `degrees` from straight right. */
function away({ anchor, w, h }, distance, degrees) {
  const [cx, cy] = middle(anchor);
  const [dx, dy] = [Math.cos((degrees * Math.PI) / 180), Math.sin((degrees * Math.PI) / 180)];
  // past the diagonal a side stands fully clear, so the label slides round the anchor
  const pull = (value) => Math.max(-1, Math.min(1, value * 1.42));
  const box = {
    x: cx + pull(dx) * (anchor.w / 2 + w / 2) + dx * distance - w / 2,
    y: cy + pull(dy) * (anchor.h / 2 + h / 2) + dy * distance - h / 2,
    w, h,
  };
  return { box, cost: 40 + distance * 1.2, flip: dx < -0.3, leader: [[cx, cy], nearest(box, [cx, cy])] };
}

/** How far apart two boxes stand, 0 when they touch. */
const gap = (a, b) => Math.hypot(Math.max(0, a.x - b.x - b.w, b.x - a.x - a.w), Math.max(0, a.y - b.y - b.h, b.y - a.y - a.h));

/** How far a box goes from a point: a circle round the point that holds it whole. */
const reachOf = (box, [x, y]) => Math.hypot(Math.max(x - box.x, box.x + box.w - x), Math.max(y - box.y, box.y + box.h - y));

/** Every place a label tries, near ones first: `{ box, cost, flip, leader, reach }`. */
const candidates = (item, bounds, { steps, turns }) => [...beside(item), ...steps.flatMap((step) => turns.map((turn) => away(item, step, turn)))]
  .filter(({ box }) => box.x >= bounds.x && box.y >= bounds.y && box.x + box.w <= bounds.x + bounds.w && box.y + box.h <= bounds.y + bounds.h)
  .map((one) => ({ ...one, reach: reachOf(one.box, middle(item.anchor)), least: one.cost }))
  .sort((a, b) => a.cost - b.cost);

/**
 * Lay out `items`, each `{ id, anchor, w, h, slip }`, `slip` the width its number takes,
 * inside `bounds`:
 *
 * - `dots`: the boxes of every mark, each `{ box, id }`, its own label's `id` or none.
 * - `taken`: the boxes nothing may cover (the furniture, the loupes).
 * - `lines`: segments a label had better not hide (the line in video order, the loupes' links).
 *
 * Answers `{ labels: [{ id, box, flip, leader }], clear, cost }`, `leader` its two ends or
 * null, and `clear` false when one had to cover something.
 */
export function placeLabels(items, { bounds, dots = [], taken = [], lines = [] }) {
  const effort = items.length > FULL ? FEWEST : items.length > CROWD ? FEWER : ALL;
  const tries = items.map((item) => candidates(item, bounds, effort));
  const middles = items.map((item) => middle(item.anchor));
  const apart = (a, b) => Math.hypot(a[0] - b[0], a[1] - b[1]);
  // each label's marks, the nearest first, so a place looks no farther than it reaches
  const around = middles.map((own) => dots.map((dot) => ({ dot, away: apart(own, middle(dot.box)) - Math.hypot(dot.box.w, dot.box.h) / 2 }))
    .sort((a, b) => a.away - b.away));
  const between = middles.map((own) => middles.map((other) => apart(own, other)));
  /** What a place costs whatever the other labels do, reckoned the first time it is looked at. */
  const alone = (one, at) => {
    if (one.alone !== undefined) return one.alone;
    const item = items[at];
    let cost = one.cost;
    const own = gap(one.box, item.anchor);
    let stray = 0;
    for (const box of taken) if (overlaps(one.box, box, APART)) cost += HARD;
    for (const { dot, away: far } of around[at]) {
      if (far > one.reach + own + CLEAR) break;
      if (dot.id !== item.id) stray = Math.max(stray, own - gap(one.box, dot.box));
      if (overlaps(one.box, dot.box, dot.id === item.id ? 0 : CLEAR)) cost += HARD;
      else if (one.leader && dot.id !== item.id && through(...one.leader, grown(dot.box, 3))) cost += CROSS;
    }
    if (stray > 0) cost += STRAY + stray;
    if (one.leader) for (const box of taken) if (through(...one.leader, box)) cost += CROSS;
    for (const [a, b] of lines) if (through(a, b, one.box)) cost += LINE;
    one.alone = cost;
    return cost;
  };
  /** The cheapest of a label's places by `price`, `from` unless one gains on it. */
  const cheapest = (list, price, from = null) => {
    let [best, least] = [from, from ? price(from, Infinity) : Infinity];
    for (const one of list) {
      // the least it can cost, as far as is known: those left in the list cost more
      if (one.least >= least) break;
      if (one.alone >= least) continue;
      const cost = price(one, least);
      // only a real gain moves a label, so two never swap for ever
      if (cost < least - 1e-6 || !best) [best, least] = [one, cost];
    }
    return best;
  };
  const chosen = tries.map((list, at) => cheapest(list, (one) => alone(one, at)));
  /** What a place costs beside the other labels, given up once it is past `most`. */
  const against = (one, at, most = Infinity) => {
    let cost = alone(one, at);
    for (let index = 0; index < chosen.length && cost < most; index += 1) {
      const other = chosen[index];
      if (index === at || !other || between[at][index] > one.reach + other.reach + APART) continue;
      if (overlaps(one.box, other.box, APART)) cost += HARD;
      if (other.leader && through(...other.leader, one.box)) cost += CROSS;
      if (one.leader && through(...one.leader, other.box)) cost += CROSS;
      if (one.leader && other.leader && crosses(...one.leader, ...other.leader)) cost += CROSS;
    }
    return cost;
  };
  // how many moves there were when each label last chose: with none since, it would choose the same
  const seen = items.map(() => -1);
  let moves = 0;
  for (let round = 0; round < effort.rounds; round += 1) {
    const before = moves;
    // what is known by now of each place's cost puts the hopeless ones last
    if (round < 3) {
      for (const list of tries) {
        for (const one of list) one.least = one.alone ?? one.cost;
        list.sort((a, b) => a.least - b.least);
      }
    }
    tries.forEach((list, at) => {
      if (!chosen[at] || seen[at] === moves) return;
      const best = cheapest(list, (one, most) => against(one, at, most), chosen[at]);
      if (best !== chosen[at]) {
        chosen[at] = best;
        moves += 1;
      }
      seen[at] = moves;
    });
    if (moves === before) break;
  }
  const costs = chosen.map((one, at) => (one ? against(one, at) : HARD));
  return {
    labels: chosen.map((one, at) => ({ id: items[at].id, box: one?.box ?? null, flip: one?.flip ?? false, leader: one?.leader ?? null })),
    clear: costs.every((cost) => cost < HARD),
    cost: costs.reduce((sum, cost) => sum + cost, 0),
  };
}
