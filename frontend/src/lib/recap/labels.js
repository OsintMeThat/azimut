/**
 * Where the recap map's labels go. Each label belongs to an anchor, the box of a dot or
 * of a group's outline, and stands beside it, or further off on a leader when its
 * neighbours leave no room. No label covers another, a dot, or anything already laid on
 * the page, as long as there is room for it anywhere near, and none ends nearer to another
 * place's dot than to its own while a nearer spot is free.
 *
 * Every label tries the same places round its anchor, near ones first, and takes the
 * cheapest given where the others stand; a few rounds of it settle. Pure and
 * deterministic: the same places always give the same map.
 */
import { crosses, grown, middle, nearest, overlaps, through } from './page.js';

/** How far from its anchor a label stands without a leader, in pixels. */
export const BESIDE = 8;
const STEPS = [30, 48, 70, 96, 126, 160, 200, 250, 310];
const AWAY_TURNS = Array.from({ length: 16 }, (_, i) => i * 22.5);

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

/** Every place a label tries, near ones first: `{ box, cost, flip, leader }`. */
const candidates = (item, bounds) => [...beside(item), ...STEPS.flatMap((step) => AWAY_TURNS.map((turn) => away(item, step, turn)))]
  .filter(({ box }) => box.x >= bounds.x && box.y >= bounds.y && box.x + box.w <= bounds.x + bounds.w && box.y + box.h <= bounds.y + bounds.h);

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
  const tries = items.map((item) => candidates(item, bounds).map((one) => {
    let cost = one.cost;
    const own = gap(one.box, item.anchor);
    let stray = 0;
    for (const box of taken) if (overlaps(one.box, box, APART)) cost += HARD;
    for (const dot of dots) {
      if (dot.id !== item.id) stray = Math.max(stray, own - gap(one.box, dot.box));
      if (overlaps(one.box, dot.box, dot.id === item.id ? 0 : CLEAR)) cost += HARD;
      else if (one.leader && dot.id !== item.id && through(...one.leader, grown(dot.box, 3))) cost += CROSS;
    }
    if (stray > 0) cost += STRAY + stray;
    if (one.leader) for (const box of taken) if (through(...one.leader, box)) cost += CROSS;
    for (const [a, b] of lines) if (through(a, b, one.box)) cost += LINE;
    return { ...one, cost };
  }));
  const chosen = tries.map((list) => list.reduce((best, one) => (!best || one.cost < best.cost ? one : best), null));
  const against = (one, at) => {
    let cost = one.cost;
    chosen.forEach((other, index) => {
      if (index === at || !other) return;
      if (overlaps(one.box, other.box, APART)) cost += HARD;
      if (other.leader && through(...other.leader, one.box)) cost += CROSS;
      if (one.leader && through(...one.leader, other.box)) cost += CROSS;
      if (one.leader && other.leader && crosses(...one.leader, ...other.leader)) cost += CROSS;
    });
    return cost;
  };
  let costs = [];
  for (let round = 0; round < 12; round += 1) {
    let moved = false;
    tries.forEach((list, at) => {
      let best = null;
      for (const one of list) {
        if (best && one.cost >= best.cost) continue;
        const cost = against(one, at);
        if (!best || cost < best.cost - 1e-6) best = { one, cost };
      }
      if (best && best.one !== chosen[at]) {
        // only a real gain moves a label, so two never swap for ever
        if (against(chosen[at], at) - best.cost > 1e-6) {
          chosen[at] = best.one;
          moved = true;
        }
      }
    });
    costs = chosen.map((one, at) => (one ? against(one, at) : HARD));
    if (!moved) break;
  }
  return {
    labels: chosen.map((one, at) => ({ id: items[at].id, box: one?.box ?? null, flip: one?.flip ?? false, leader: one?.leader ?? null })),
    clear: costs.every((cost) => cost < HARD),
    cost: costs.reduce((sum, cost) => sum + cost, 0),
  };
}
