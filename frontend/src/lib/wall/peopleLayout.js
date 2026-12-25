/**
 * Tidying a wall: cards near what they are tied to, none over another nor over the words of a tie,
 * on even lines.
 *
 * What was placed by hand is not touched: only the cards in `movable` move, around the rest. The
 * same wall tidied twice gives the same drawing, since nothing here is drawn from chance
 * (`graph.js` settles the ties, this module gives the cards their size and their air).
 */
import { arrangeClusters } from '../graph.js';
import { around, touch } from './camera.svelte.js';
import { frameOf, PLACE_DISC } from './peopleCards.js';
import { table } from './peopleTable.js';
import { wordRoom } from './peopleTies.js';

const GRID = 8;
const AIR = 44;
/** From the Graph's dots, 130 apart when tied, to cards. */
const WIDE = 2.05;
const TALL = 1.55;
const grid = (value) => Math.round(value / GRID) * GRID;

/** Between the words of a tie and each of its two cards: room for the line to be seen, and its arrow. */
const LEAD = 14;
/** Between the words of a tie and a card that is none of its two. */
const WORDS_AIR = 10;
/** Past this many cards times ties, words only keep their two cards apart and no other out of their way. */
const CROWD = 200000;

/** The room of a tie's words as they are drawn when the whole wall is looked at, a step larger than near by. */
const roomFor = (tie) => { const { w, h } = wordRoom(tie); return { w: w * 1.25, h: h * 1.25 }; };

/** Where the line of a tie starts from in a card: its middle, or the mark of a place. */
const heart = (box) => ({ x: box.x + box.w / 2, y: box.y + (box.shape === 'place' ? PLACE_DISC : box.h) / 2 });
/** How far along a line leaving a card its words are clear of that card. */
function clearOf(box, from, ux, uy, { w, h }) {
  const aside = (ux > 0 ? box.x + box.w - from.x : from.x - box.x) + w / 2 + LEAD;
  const along = (uy > 0 ? box.y + box.h - from.y : from.y - box.y) + h / 2 + LEAD;
  return Math.min(aside / Math.abs(ux), along / Math.abs(uy));
}

/**
 * Two tied cards stand far enough apart for the words between them, on the line that joins them.
 * Answers null when one moved, else the box the words take.
 */
function partForWords(a, b, room, still, held) {
  const [from, to] = [heart(a), heart(b)];
  const [dx, dy] = [to.x - from.x, to.y - from.y];
  const far = Math.hypot(dx, dy) || 1;
  const [ux, uy] = [dx / far || 1e-6, dy / far || 1e-6];
  const [out, into] = [clearOf(a, from, ux, uy, room), clearOf(b, to, -ux, -uy, room)];
  const short = out + into - far;
  if (short > 1 && !(still && held)) {
    const [mine, theirs] = still ? [0, 1] : held ? [1, 0] : [0.5, 0.5];
    a.x -= ux * short * mine;
    a.y -= uy * short * mine;
    b.x += ux * short * theirs;
    b.y += uy * short * theirs;
    return null;
  }
  // half way between the two, on the side the line bows to
  const at = (out + far - into) / 2;
  const bow = Math.min(16, far * 0.045);
  return { x: from.x + ux * at - uy * bow - room.w / 2, y: from.y + uy * at + ux * bow - room.h / 2, ...room };
}

/** A card pushed off what lies on it, by the shorter way out. */
function off(box, thing, air) {
  const [dx, dy] = [box.x + box.w / 2 - thing.x - thing.w / 2, box.y + box.h / 2 - thing.y - thing.h / 2];
  const [outX, outY] = [(box.w + thing.w) / 2 + air - Math.abs(dx), (box.h + thing.h) / 2 + air - Math.abs(dy)];
  if (outX < outY) box.x += dx < 0 ? -outX : outX;
  else box.y += dy < 0 ? -outY : outY;
}

/**
 * Move cards apart until none touches another, the fixed ones holding their ground. With `ties`
 * (`{ from, to, room }`) the words between two cards have their room too, and no card lies on them.
 */
export function spread(boxes, fixed, air = AIR, ties = []) {
  const list = boxes.map((box) => ({ ...box }));
  const byId = new Map(list.map((box) => [box.id, box]));
  const between = ties.map(({ from, to, room, leaf }) => ({ a: byId.get(from), b: byId.get(to), room, leaf: byId.get(leaf) })).filter(({ a, b, room }) => a && b && room);
  const crowded = between.length * list.length > CROWD;
  const passes = between.length && list.length <= 500 ? 200 : 90;
  for (let pass = 0; pass < passes; pass += 1) {
    let clear = true;
    // at the end the cards alone are looked at: none is left over another
    const said = [];
    if (pass < passes * 0.45) for (const { a, b, room, leaf } of between) {
      const words = partForWords(a, b, room, fixed.has(a.id), fixed.has(b.id));
      if (!words) {
        clear = false;
        continue;
      }
      if (crowded) continue;
      for (const box of list) {
        if (box === a || box === b || fixed.has(box.id) || !touch(box, words, WORDS_AIR)) continue;
        clear = false;
        off(box, words, WORDS_AIR + 1);
      }
      // two ties of one card fan out: the words of the one push the far card of the other
      for (const other of said) {
        if (!touch(words, other.words, 4)) continue;
        for (const [mine, theirs] of [[{ words, leaf }, other], [other, { words }]]) {
          if (!mine.leaf || fixed.has(mine.leaf.id)) continue;
          clear = false;
          const at = { ...mine.words };
          off(at, theirs.words, 6);
          mine.leaf.x += at.x - mine.words.x;
          mine.leaf.y += at.y - mine.words.y;
        }
      }
      said.push({ words, leaf });
    }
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

/** Which side of the line from a to b a point is on. */
const aside = (a, b, { x, y }) => (b.x - a.x) * (y - a.y) - (b.y - a.y) * (x - a.x);
const cross = ([a, b], [c, d]) => aside(a, b, c) * aside(a, b, d) < 0 && aside(c, d, a) * aside(c, d, b) < 0;
/** Whether the line from a to b passes over a box. */
function passes([a, b], box) {
  let [enter, leave] = [0, 1];
  for (const [from, step, low, high] of [[a.x, b.x - a.x, box.x, box.x + box.w], [a.y, b.y - a.y, box.y, box.y + box.h]]) {
    if (Math.abs(step) < 1e-6) {
      if (from < low || from > high) return false;
      continue;
    }
    const [one, two] = [(low - from) / step, (high - from) / step];
    [enter, leave] = [Math.max(enter, Math.min(one, two)), Math.min(leave, Math.max(one, two))];
  }
  return enter < leave;
}
/** How hard a drawing is to read: how large it is, the more so for each line crossed, hidden by a card, or card in a group it is not of. */
function hard(boxes, links, groups) {
  const byId = new Map(boxes.map((box) => [box.id, box]));
  const lines = links.map(({ from, to }) => ({ from, to, line: [heart(byId.get(from)), heart(byId.get(to))] }));
  let tangle = 0;
  lines.forEach(({ from, to, line }, i) => {
    for (const box of boxes) if (box.id !== from && box.id !== to && passes(line, box)) tangle += 2;
    for (let j = i + 1; j < lines.length; j += 1) {
      const other = lines[j];
      if (other.from !== from && other.from !== to && other.to !== from && other.to !== to && cross(line, other.line)) tangle += 1;
    }
  });
  for (const ids of groups) {
    const frame = frameOf(ids.map((id) => byId.get(id)));
    for (const box of boxes) if (!ids.includes(box.id) && touch(box, frame, 0)) tangle += 6;
  }
  const { w, h } = around(boxes);
  return Math.max(w / ROOM, h) * (1 + 0.06 * tangle);
}

/** The table is kept when it is plainly the easier of the two to read. */
const PLAINLY = 0.9;
/** From this many ties up, a card may be the one the others are set round. */
const HUB = 7;
/** The one card a lot is about: the one with the most ties, when it has many. */
function hubOf(ids, links) {
  const ties = new Map(ids.map((id) => [id, 0]));
  for (const { from, to } of links) for (const id of [from, to]) ties.set(id, ties.get(id) + 1);
  const most = ids.reduce((best, id) => (ties.get(id) > ties.get(best) || (ties.get(id) === ties.get(best) && id < best) ? id : best));
  return ties.get(most) >= HUB ? most : null;
}

/** Cards tied together, nothing holding them in place, each near what it is tied to. */
function drawnFree(cards, links) {
  if (cards.length === 1) return cards.map((card) => ({ ...card, x: 0, y: 0 }));
  const degree = new Map(cards.map((card) => [card.id, 0]));
  for (const { from, to } of links) for (const id of [from, to]) degree.set(id, degree.get(id) + 1);
  const seats = new Map(arrangeClusters(cards.map((card) => ({ id: card.id, type: card.shape, family: card.shape, degree: Math.max(1, degree.get(card.id)) })), links).map((seat) => [seat.id, seat]));
  const middles = settle(new Map(cards.map(({ id }) => [id, seats.get(id)])), links);
  return spread(cards.map((card) => ({ ...card, x: middles.get(card.id).x - card.w / 2, y: middles.get(card.id).y - card.h / 2 })), new Set(), AIR, links);
}

/** Cards by their ties, each group drawn on its own first, then set among the rest as one large card. */
function drawnByGroup(cards, links, groups) {
  if (!groups.length) return drawnFree(cards, links);
  const byId = new Map(cards.map((card) => [card.id, card]));
  const held = new Map();
  const insides = groups.map((ids, i) => {
    const own = new Set(ids);
    const id = `group ${i}`;
    for (const one of ids) held.set(one, id);
    const boxes = laidFree(ids.map((one) => byId.get(one)), links.filter(({ from, to }) => own.has(from) && own.has(to)), []);
    const frame = frameOf(boxes);
    return { id, shape: 'group', boxes, frame, w: frame.w, h: frame.h };
  });
  const pairs = new Map();
  for (const link of links) {
    const [from, to] = [held.get(link.from) ?? link.from, held.get(link.to) ?? link.to];
    const pair = from < to ? `${from} ${to}` : `${to} ${from}`;
    if (from !== to && !pairs.has(pair)) pairs.set(pair, { ...link, from, to, leaf: held.get(link.leaf) ?? link.leaf });
  }
  const whole = [...cards.filter(({ id }) => !held.has(id)), ...insides.map(({ id, shape, w, h }) => ({ id, shape, w, h, x: 0, y: 0 }))];
  const at = new Map((whole.length > 1 ? drawnFree(whole, [...pairs.values()]) : whole).map((box) => [box.id, box]));
  return [...cards.filter(({ id }) => !held.has(id)).map(({ id }) => at.get(id)), ...insides.flatMap(({ id, boxes, frame }) => boxes.map((box) => ({ ...box, x: box.x - frame.x + at.get(id).x, y: box.y - frame.y + at.get(id).y })))];
}

/** One lot, drawn both ways: every card near what it is tied to, or all of them round the one with the most ties. The easier to read is kept. */
function laidLot(cards, links, groups) {
  const drawn = drawnByGroup(cards, links, groups);
  const hub = hubOf(cards.map(({ id }) => id), links);
  if (!hub) return drawn;
  const round = table(cards, links, hub, groups);
  return hard(round, links, groups) < hard(drawn, links, groups) * PLAINLY ? round : drawn;
}

/**
 * Cards nothing holds in place: each lot tied or grouped together on its own, then the lots set in
 * lines as wide as a room is, so that what has nothing to do with the rest does not push it away.
 */
function laidFree(cards, links, groups) {
  const byId = new Map(cards.map((card) => [card.id, card]));
  const together = groups.flatMap((ids) => ids.slice(1).map((id) => ({ from: ids[0], to: id })));
  const lots = families([...byId.keys()], [...links, ...together]).map((ids) => {
    const own = new Set(ids);
    const boxes = laidLot(ids.map((id) => byId.get(id)), links.filter(({ from }) => own.has(from)), groups.filter(([id]) => own.has(id)));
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
 * The drawing made with nothing held, brought to where the cards placed by hand stand: on the one
 * the others are set round when it is one of them, else on them all. What then lies over one gives way.
 */
function roundHeld(cards, links, groups, fixed) {
  const drawn = laidFree(cards, links, groups);
  const was = new Map(cards.map((card) => [card.id, card]));
  const held = drawn.filter(({ id }) => fixed.has(id));
  const hub = hubOf(cards.map(({ id }) => id), links);
  const on = fixed.has(hub) ? held.filter(({ id }) => id === hub) : held;
  const off = (axis) => on.reduce((sum, box) => sum + was.get(box.id)[axis] - box[axis], 0) / on.length;
  const [dx, dy] = [off('x'), off('y')];
  const boxes = drawn.map((box) => (fixed.has(box.id) ? was.get(box.id) : { ...box, x: box.x + dx, y: box.y + dy }));
  return held.length > 1 ? spread(boxes, fixed, AIR) : boxes;
}

/** Cards laid out among those placed by hand. */
function aroundHeld(cards, links, groups, fixed) {
  const degree = new Map(cards.map((card) => [card.id, 0]));
  for (const { from, to } of links) for (const id of [from, to]) degree.set(id, degree.get(id) + 1);
  const pins = new Map(cards.filter(({ id }) => fixed.has(id)).map((card) => [card.id, { x: (card.x + card.w / 2) / WIDE, y: (card.y + card.h / 2) / TALL }]));
  const seats = new Map(arrangeClusters(cards.map((card) => ({ id: card.id, type: card.shape, family: card.shape, degree: Math.max(1, degree.get(card.id)) })), links, pins).map((seat) => [seat.id, seat]));
  const drawn = spread(cards.map((card) => (fixed.has(card.id) ? card : { ...card, x: seats.get(card.id).x * WIDE - card.w / 2, y: seats.get(card.id).y * TALL - card.h / 2 })), fixed, AIR, links);
  // a few cards brought to a wall already laid out only find their place in it
  if (fixed.size * 2 > cards.length) return drawn;
  const round = roundHeld(cards, links, groups, fixed);
  return hard(round, links, groups) < hard(drawn, links, groups) * PLAINLY ? round : drawn;
}

/**
 * Where the movable cards go: `Map(id → { x, y })`. `cards` are boxes with an id, `ties` pairs of
 * ids, `groups` those framed together (`{ of }`). Cards tied to nothing are set in rows under the rest.
 */
export function tidy(cards, ties, movable, framed = []) {
  if (!movable.size) return new Map();
  // by id, so the drawing does not hang on the order they came in
  const all = [...cards].sort((a, b) => (a.id < b.id ? -1 : 1));
  const fixed = new Set(all.filter((card) => !movable.has(card.id)).map((card) => card.id));
  const degree = new Map(all.map((card) => [card.id, 0]));
  const pairs = new Map();
  const links = [];
  for (const tie of ties) {
    const { from, to } = tie;
    if (!degree.has(from) || !degree.has(to) || from === to) continue;
    const pair = from < to ? `${from} ${to}` : `${to} ${from}`;
    const room = tie.words ? roomFor(tie) : null;
    const met = pairs.get(pair);
    if (met) {
      // several are drawn side by side, so their words stand one over the other
      if (room) met.room = met.room ? { w: Math.max(met.room.w, room.w), h: met.room.h + room.h } : room;
      continue;
    }
    pairs.set(pair, { from, to, room });
    links.push(pairs.get(pair));
    degree.set(from, degree.get(from) + 1);
    degree.set(to, degree.get(to) + 1);
  }
  // of two tied cards the one with fewer ties is the one to swing round the other
  for (const link of links) link.leaf = degree.get(link.from) < degree.get(link.to) ? link.from : link.to;
  const groups = framed.map(({ of }) => of.filter((id) => degree.has(id)).sort()).filter((ids) => ids.length > 1);
  const grouped = new Set(groups.flat());
  // those tied to nothing and in no group go in rows of their own
  const tied = all.filter((card) => fixed.has(card.id) || degree.get(card.id) > 0 || grouped.has(card.id));
  const placed = !tied.length ? [] : fixed.size ? aroundHeld(tied, links, groups, fixed) : laidFree(tied, links, groups);
  const out = new Map();
  for (const box of placed) if (!fixed.has(box.id)) out.set(box.id, { x: grid(box.x), y: grid(box.y) });

  const loose = all.filter((card) => !fixed.has(card.id) && !degree.get(card.id) && !grouped.has(card.id));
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
