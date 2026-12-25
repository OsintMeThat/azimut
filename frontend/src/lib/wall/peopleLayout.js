/**
 * Tidying a wall: cards near what they are tied to, none over another, on even lines.
 *
 * What was placed by hand is not touched: only the cards in `movable` move, around the rest. The
 * same wall tidied twice gives the same drawing, since nothing here is drawn from chance
 * (`graph.js` settles the ties, this module gives the cards their size and their air).
 */
import { arrangeClusters } from '../graph.js';
import { around, touch } from './camera.svelte.js';

const GRID = 8;
const AIR = 44;
/** From the Graph's dots, 130 apart when tied, to cards. */
const WIDE = 2.05;
const TALL = 1.55;
const grid = (value) => Math.round(value / GRID) * GRID;

/** Move cards apart until none touches another; the fixed ones hold their ground. */
export function spread(boxes, fixed, air = AIR) {
  const list = boxes.map((box) => ({ ...box }));
  for (let pass = 0; pass < 90; pass += 1) {
    let clear = true;
    for (let i = 0; i < list.length; i += 1) {
      for (let j = i + 1; j < list.length; j += 1) {
        const [a, b] = [list[i], list[j]];
        const [still, held] = [fixed.has(a.id), fixed.has(b.id)];
        if ((still && held) || !touch(a, b, air - 1)) continue;
        clear = false;
        const dx = a.x + a.w / 2 - b.x - b.w / 2;
        const dy = a.y + a.h / 2 - b.y - b.h / 2;
        const outX = (a.w + b.w) / 2 + air - Math.abs(dx);
        const outY = (a.h + b.h) / 2 + air - Math.abs(dy);
        const axis = outX < outY ? 'x' : 'y';
        const way = (axis === 'x' ? dx || (i % 2 ? 1 : -1) : dy || (j % 2 ? 1 : -1)) > 0 ? 1 : -1;
        const push = (axis === 'x' ? outX : outY) + 0.5;
        if (!still) a[axis] += way * push * (held ? 1 : 0.5);
        if (!held) b[axis] -= way * push * (still ? 1 : 0.5);
      }
    }
    if (clear) break;
  }
  return list;
}

/** How far the middles of two tied cards stand: room for a card and the words between them. */
const REACH = 212;
/** A room is wider than it is tall, and so is a card's line of words. */
const LANDSCAPE = 1.28;
/** How much wider than tall the part of a screen a wall is read in is. */
const ROOM = 2.2;
/** Between two lots with nothing to do with each other. */
const LOT = 84;

/**
 * A drawing nothing holds in place, turned so that its long side lies flat and brought to where
 * tied cards stand `REACH` apart: the closer they are, the larger they are read. `Map(id → middle)`.
 */
function settle(seats, links) {
  const points = [...seats.values()];
  const mean = (values) => values.reduce((sum, value) => sum + value, 0) / values.length;
  const [cx, cy] = [mean(points.map((p) => p.x)), mean(points.map((p) => p.y))];
  let [xx, xy, yy] = [0, 0, 0];
  for (const { x, y } of points) {
    xx += (x - cx) ** 2;
    xy += (x - cx) * (y - cy);
    yy += (y - cy) ** 2;
  }
  // two cards are a line: it lies flat as any other
  const lean = 0.5 * Math.atan2(2 * xy, xx - yy);
  const [cos, sin] = [Math.cos(lean), Math.sin(lean)];
  const flat = new Map([...seats].map(([id, { x, y }]) => [id, { x: (x - cx) * cos + (y - cy) * sin, y: (y - cy) * cos - (x - cx) * sin }]));
  const spans = links.map(({ from, to }) => Math.hypot(flat.get(from).x - flat.get(to).x, flat.get(from).y - flat.get(to).y)).sort((a, b) => a - b);
  const share = spans.length ? REACH / Math.max(1, spans[Math.floor(spans.length / 2)]) : TALL;
  return new Map([...flat].map(([id, { x, y }]) => [id, { x: x * share * LANDSCAPE, y: y * share }]));
}

/** What is tied together, one way or another: lists of ids, the largest first. */
function families(ids, links) {
  const next = new Map(ids.map((id) => [id, []]));
  for (const { from, to } of links) {
    next.get(from).push(to);
    next.get(to).push(from);
  }
  const seen = new Set();
  const out = [];
  for (const id of ids) {
    if (seen.has(id)) continue;
    const family = [id];
    seen.add(id);
    for (let i = 0; i < family.length; i += 1) for (const other of next.get(family[i])) if (!seen.has(other)) {
      seen.add(other);
      family.push(other);
    }
    out.push(family);
  }
  return out.sort((a, b) => b.length - a.length);
}

/**
 * Cards nothing holds in place: each lot tied together settled on its own, then the lots set in
 * lines as wide as a room is, so that what has nothing to do with the rest does not push it away.
 */
function laidFree(cards, links, seats) {
  const byId = new Map(cards.map((card) => [card.id, card]));
  const lots = families([...byId.keys()], links).map((ids) => {
    const own = new Set(ids);
    const middles = settle(new Map(ids.map((id) => [id, seats.get(id)])), links.filter((link) => own.has(link.from)));
    const boxes = spread(ids.map((id) => {
      const card = byId.get(id);
      return { ...card, x: middles.get(id).x - card.w / 2, y: middles.get(id).y - card.h / 2 };
    }), new Set());
    return { boxes, ...around(boxes) };
  });
  // as wide as leaves it the largest once it is all in sight
  let best = null;
  let sum = 0;
  for (const lot of lots) {
    sum += lot.w + (sum ? LOT : 0);
    const rows = inRows(lots, sum);
    if (!best || rows.size < best.size) best = rows;
  }
  return best.at.flatMap(({ lot, x, y }) => lot.boxes.map((box) => ({ ...box, x: box.x - lot.x + x, y: box.y - lot.y + y })));
}

/** Lots set in lines no wider than `most`: where each goes, and how large a room they ask for. */
function inRows(lots, most) {
  const at = [];
  let [x, y, tallest, widest] = [0, 0, 0, 0];
  for (const lot of lots) {
    if (x && x + lot.w > most) {
      x = 0;
      y += tallest + LOT;
      tallest = 0;
    }
    at.push({ lot, x, y });
    x += lot.w + LOT;
    tallest = Math.max(tallest, lot.h);
    widest = Math.max(widest, x - LOT);
  }
  return { at, size: Math.max(widest / ROOM, y + tallest) };
}

/**
 * Where the movable cards go: `Map(id → { x, y })`. `cards` are boxes with an id, `ties` pairs of
 * ids. Cards tied to nothing are set in rows under the rest.
 */
export function tidy(cards, ties, movable) {
  if (!movable.size) return new Map();
  // by id, so the drawing does not hang on the order they came in
  const all = [...cards].sort((a, b) => (a.id < b.id ? -1 : 1));
  const fixed = new Set(all.filter((card) => !movable.has(card.id)).map((card) => card.id));
  const degree = new Map(all.map((card) => [card.id, 0]));
  const seen = new Set();
  const links = [];
  for (const { from, to } of ties) {
    if (!degree.has(from) || !degree.has(to) || from === to) continue;
    const pair = from < to ? `${from} ${to}` : `${to} ${from}`;
    if (seen.has(pair)) continue;
    seen.add(pair);
    links.push({ from, to });
    degree.set(from, degree.get(from) + 1);
    degree.set(to, degree.get(to) + 1);
  }
  const pins = new Map(all.filter((card) => fixed.has(card.id)).map((card) => [card.id, { x: (card.x + card.w / 2) / WIDE, y: (card.y + card.h / 2) / TALL }]));
  const nodes = all.map((card) => ({ id: card.id, type: card.shape, family: card.shape, degree: degree.get(card.id) }));
  const seats = new Map(arrangeClusters(nodes, links, pins).map((seat) => [seat.id, seat]));
  // the untied go in rows of their own
  const tied = all.filter((card) => fixed.has(card.id) || degree.get(card.id) > 0);
  const middle = (card) => ({ ...card, x: seats.get(card.id).x * WIDE - card.w / 2, y: seats.get(card.id).y * TALL - card.h / 2 });
  const placed = !tied.length ? [] : fixed.size ? spread(tied.map((card) => (fixed.has(card.id) ? card : middle(card))), fixed) : laidFree(tied, links, seats);
  const out = new Map();
  for (const box of placed) if (!fixed.has(box.id)) out.set(box.id, { x: grid(box.x), y: grid(box.y) });

  const loose = all.filter((card) => !fixed.has(card.id) && !degree.get(card.id));
  if (loose.length) {
    const left = placed.length ? Math.min(...placed.map((box) => box.x)) : 0;
    const room = Math.sqrt(ROOM * loose.reduce((sum, card) => sum + (card.w + AIR) * (card.h + AIR), 0));
    const right = Math.max(placed.length ? Math.max(...placed.map((box) => box.x + box.w)) : 0, left + Math.max(1000, room));
    let x = left;
    let y = placed.length ? Math.max(...placed.map((box) => box.y + box.h)) + 72 : 0;
    let tallest = 0;
    for (const card of loose) {
      if (x > left && x + card.w > right) {
        x = left;
        y += tallest + AIR;
        tallest = 0;
      }
      out.set(card.id, { x: grid(x), y: grid(y) });
      x += card.w + AIR;
      tallest = Math.max(tallest, card.h);
    }
  }
  return out;
}
