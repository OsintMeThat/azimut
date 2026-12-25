/**
 * A wall where one card holds most of the ties, laid out as a table: that one in the middle, the
 * others round it on four sides, those tied to each other side by side, and what is only tied to
 * one of them behind that one. The lines from the middle then run clear of the cards.
 */

/** Between two cards of a side, two lots of it, and the words of a tie and its cards. */
const AIR = 36;
const LOT = 64;
const LEAD = 14;
/** The least room between the middle card and a side, for the words of its ties. */
const ROUND = { x: 250, y: 190 };
/** How much wider than tall the part of a screen a wall is read in is. */
const ROOM = 1.8;
const SIDES = ['top', 'bottom', 'left', 'right'];
const flat = (side) => side === 'top' || side === 'bottom';
const KIND = { person: 0, unit: 1, organization: 2, asset: 3, place: 4, account: 5, chip: 6, picture: 7, doc: 8, theory: 9, note: 9 };

const long = (card, side) => (flat(side) ? card.w : card.h);
const deep = (card, side) => (flat(side) ? card.h : card.w);
const sum = (list) => list.reduce((all, value) => all + value, 0);

/** The orders of a few things, or null when they are too many to be tried one by one. */
function orders(list) {
  if (list.length > 6) return null;
  if (list.length < 2) return [list];
  return list.flatMap((one, i) => orders([...list.slice(0, i), ...list.slice(i + 1)]).map((rest) => [one, ...rest]));
}

/** Those tied to each other near each other: the order that asks for the least line. */
function inOrder(ids, links) {
  const own = links.filter(({ from, to }) => ids.includes(from) && ids.includes(to));
  if (!own.length) return ids;
  const cost = (order) => {
    const at = new Map(order.map((id, i) => [id, i]));
    return sum(own.map(({ from, to }) => Math.abs(at.get(from) - at.get(to)) ** 1.5));
  };
  const all = orders(ids);
  if (all) return all.reduce((best, order) => { const now = cost(order); return !best || now < best.cost - 1e-9 ? { order, cost: now } : best; }, null).order;
  let best = ids;
  let least = cost(best);
  for (let pass = 0; pass < 6; pass += 1) {
    let better = false;
    for (let i = 0; i < best.length; i += 1) for (let j = 0; j < best.length; j += 1) {
      if (i === j) continue;
      const next = [...best];
      next.splice(j, 0, ...next.splice(i, 1));
      const now = cost(next);
      if (now < least - 1e-9) { [best, least, better] = [next, now, true]; }
    }
    if (!better) break;
  }
  return best;
}

/** One lot laid along a side: where each of its cards is from its start, how long it is and how deep. */
function strip(lot, side, { byId, room }) {
  const spots = new Map();
  const gap = (a, b) => {
    const words = room(a, b);
    return words ? Math.max(AIR, (flat(side) ? words.w : words.h) + LEAD * 2) : AIR;
  };
  let at = 0;
  let depth = 0;
  lot.front.forEach((id, i) => {
    if (i) at += gap(lot.front[i - 1], id);
    const card = byId.get(id);
    spots.set(id, { along: at + long(card, side) / 2, out: 0 });
    at += long(card, side);
    depth = Math.max(depth, deep(card, side));
  });
  let [start, end] = [0, at];
  // one that holds several behind it stands at the back of its row: its lines then pass over its neighbours
  const holds = new Map();
  for (const { by } of lot.behind[0] ?? []) for (const id of by) holds.set(id, (holds.get(id) ?? 0) + 1);
  for (const [id, many] of holds) if (many > 2 && spots.has(id)) spots.get(id).out = depth - deep(byId.get(id), side);
  for (const row of lot.behind) {
    // behind the ones they are tied to, and clear of each other
    const asked = row.map(({ id, by }) => ({ id, by, want: sum(by.map((one) => spots.get(one).along)) / by.length, words: Math.max(0, ...by.map((one) => { const words = room(id, one); return words ? (flat(side) ? words.h : words.w) : 0; })) })).sort((a, b) => a.want - b.want || (a.id < b.id ? -1 : 1));
    let edge = -Infinity;
    for (const one of asked) {
      const half = long(byId.get(one.id), side) / 2;
      one.at = Math.max(one.want, edge + half);
      edge = one.at + half + AIR;
    }
    const over = sum(asked.map(({ at: now, want }) => now - want)) / asked.length;
    const aside = Math.max(...asked.flatMap(({ by, at: now }) => by.map((one) => Math.abs(now - over - spots.get(one).along))));
    const out = depth + Math.max(AIR, Math.max(...asked.map(({ words }) => words)) + LEAD * 2, aside * 0.2);
    for (const one of asked) {
      const half = long(byId.get(one.id), side) / 2;
      spots.set(one.id, { along: one.at - over, out });
      [start, end] = [Math.min(start, one.at - over - half), Math.max(end, one.at - over + half)];
    }
    depth = out + Math.max(...asked.map(({ id }) => deep(byId.get(id), side)));
  }
  for (const spot of spots.values()) spot.along -= start;
  return { spots, long: end - start, deep: depth };
}

/** Some cards row after row behind those already `placed`, each with the ones it hangs `by`. */
function rowsBehind(ids, placed, next, first) {
  const rows = [];
  let left = ids;
  while (left.length) {
    let row = left.map((id) => ({ id, by: next.get(id).filter((other) => placed.has(other)) })).filter(({ by }) => by.length);
    // of the group, and tied to none of it
    if (!row.length) row = left.map((id) => ({ id, by: first }));
    for (const { id } of row) placed.add(id);
    left = left.filter((id) => !placed.has(id));
    rows.push(row);
  }
  return rows;
}

/**
 * What goes side by side: each group, then what is left tied together once the middle card is
 * lifted. `front` is the row nearest the middle, `behind` the rows after it, `alone` whether it
 * takes a side of its own.
 */
function lotsOf(ids, hub, next, links, byId, groups) {
  const out = [];
  const seen = new Set([hub]);
  const near = (id) => next.get(id).includes(hub);
  const add = (lot, kind, alone = false) => {
    const first = lot.filter(near);
    const front = inOrder(first.length ? first : lot, links);
    const placed = new Set(front);
    out.push({ ids: lot, front, behind: rowsBehind(lot.filter((id) => !placed.has(id)), placed, next, front), kind, alone });
  };
  for (const group of groups) {
    const lot = group.filter((id) => id !== hub);
    for (const id of lot) seen.add(id);
    // the frame of the middle card's own group reaches from the middle to them: nobody else stands there
    if (lot.length) add(lot, -1, lot.length < group.length);
  }
  for (const id of ids) {
    if (seen.has(id)) continue;
    const lot = [id];
    seen.add(id);
    for (let i = 0; i < lot.length; i += 1) for (const other of next.get(lot[i])) if (!seen.has(other)) {
      seen.add(other);
      lot.push(other);
    }
    // what only somebody of a group is tied to stands behind that group
    const host = lot.some(near) ? null : out.find((one) => one.ids.some((mine) => lot.some((it) => next.get(it).includes(mine))));
    if (host) {
      host.behind.push(...rowsBehind(lot, new Set(host.ids), next, host.front));
      host.ids = [...host.ids, ...lot];
    } else add(lot, lot.length > 1 ? -1 : KIND[byId.get(id).shape] ?? 8);
  }
  return out;
}

/** The cards round `hub`, whose middle is at 0,0. `groups` are lists of ids to be kept side by side. */
export function table(cards, links, hub, groups = []) {
  const byId = new Map(cards.map((card) => [card.id, card]));
  const next = new Map(cards.map((card) => [card.id, []]));
  const rooms = new Map();
  for (const { from, to, room } of links) {
    next.get(from).push(to);
    next.get(to).push(from);
    rooms.set(`${from} ${to}`, room).set(`${to} ${from}`, room);
  }
  const told = { byId, room: (a, b) => rooms.get(`${a} ${b}`) };
  const lots = lotsOf([...byId.keys()], hub, next, links, byId, groups);
  for (const lot of lots) {
    const [lying, standing] = [strip(lot, 'top', told), strip(lot, 'left', told)];
    lot.on = { top: lying, bottom: lying, left: standing, right: standing };
  }
  lots.sort((a, b) => b.ids.length - a.ids.length || a.kind - b.kind || (a.ids[0] < b.ids[0] ? -1 : 1));

  const lotOf = new Map(lots.flatMap(({ ids }, i) => ids.map((id) => [id, i])));
  /** Ties from one lot to another, which a group cuts in two. */
  const between = links.filter(({ from, to }) => from !== hub && to !== hub && lotOf.get(from) !== lotOf.get(to)).map(({ from, to }) => ({ from: lotOf.get(from), to: lotOf.get(to) }));

  const middle = byId.get(hub);
  const at = lots.map(() => null);
  const measured = () => {
    const length = { top: 0, bottom: 0, left: 0, right: 0 };
    const depth = { top: 0, bottom: 0, left: 0, right: 0 };
    const kinds = new Set();
    const many = { top: 0, bottom: 0, left: 0, right: 0 };
    let shared = 0;
    lots.forEach((lot, i) => {
      const side = at[i];
      if (!side) return;
      const { long: along, deep: out } = lot.on[side];
      const alone = lot.kind >= 0;
      length[side] += along + (length[side] ? (alone && kinds.has(`${side} ${lot.kind}`) ? AIR : LOT) : 0);
      depth[side] = Math.max(depth[side], out);
      many[side] += 1;
      if (alone) kinds.add(`${side} ${lot.kind}`);
    });
    const inner = { w: Math.max(length.top, length.bottom, middle.w + ROUND.x * 2), h: Math.max(length.left, length.right, middle.h + ROUND.y * 2) };
    const [w, h] = [inner.w + depth.left + depth.right + AIR * 2, inner.h + depth.top + depth.bottom + AIR * 2];
    lots.forEach(({ alone }, i) => { if (alone && at[i]) shared += many[at[i]] - 1; });
    const apart = between.filter(({ from, to }) => at[from] && at[to] && at[from] !== at[to]).length;
    const spare = Math.abs(length.top - length.bottom) + Math.abs(length.left - length.right);
    return { inner, length, cost: Math.max(w / ROOM, h) + 0.12 * (w / ROOM + h) + spare * 0.04 + kinds.size * 30 + apart * 60 + shared * 5000 };
  };
  const tried = (i, side) => { const had = at[i]; at[i] = side; const { cost } = measured(); at[i] = had; return cost; };
  const least = (i) => SIDES.map((side) => ({ side, cost: tried(i, side) })).reduce((best, one) => (one.cost < best.cost - 1e-6 ? one : best));
  lots.forEach((lot, i) => { at[i] = least(i).side; });
  for (let pass = 0; pass < 12; pass += 1) {
    let better = false;
    let now = measured().cost;
    for (let i = 0; i < lots.length; i += 1) {
      const best = least(i);
      if (best.cost < now - 1e-6) { [at[i], now, better] = [best.side, best.cost, true]; }
    }
    for (let i = 0; i < lots.length; i += 1) for (let j = i + 1; j < lots.length; j += 1) {
      if (at[i] === at[j]) continue;
      [at[i], at[j]] = [at[j], at[i]];
      const { cost } = measured();
      if (cost < now - 1e-6) [now, better] = [cost, true];
      else [at[i], at[j]] = [at[j], at[i]];
    }
    if (!better) break;
  }

  const { inner } = measured();
  const out = new Map([[hub, { x: -middle.w / 2, y: -middle.h / 2 }]]);
  for (const side of SIDES) {
    const mine = lots.filter((_, i) => at[i] === side);
    if (!mine.length) continue;
    const here = between.filter(({ from, to }) => at[from] === side && at[to] === side);
    // the larger lots in the middle of the side, those of a kind next to each other, those tied nearer still
    let order = [];
    mine.forEach((lot) => { if (lot.kind < 0 && order.length % 2) order.unshift(lot); else order.push(lot); });
    if (here.length) order = inOrder(order.map((lot) => lots.indexOf(lot)), here).map((i) => lots[i]);
    const gaps = order.slice(1).map((lot, i) => (lot.kind >= 0 && lot.kind === order[i].kind ? AIR : LOT));
    const length = sum(order.map((lot) => lot.on[side].long)) + sum(gaps);
    const spare = Math.min(28, Math.max(0, ((flat(side) ? inner.w : inner.h) - length) / Math.max(1, gaps.length)));
    let along = -(length + spare * gaps.length) / 2;
    order.forEach((lot, i) => {
      for (const [id, spot] of lot.on[side].spots) {
        const card = byId.get(id);
        const mid = along + spot.along;
        const edge = (flat(side) ? inner.h : inner.w) / 2 + AIR + spot.out;
        out.set(id, flat(side) ? { x: mid - card.w / 2, y: side === 'top' ? -edge - card.h : edge } : { x: side === 'left' ? -edge - card.w : edge, y: mid - card.h / 2 });
      }
      along += lot.on[side].long + (gaps[i] ?? 0) + spare;
    });
  }
  return cards.map((card) => ({ ...card, ...out.get(card.id) }));
}
