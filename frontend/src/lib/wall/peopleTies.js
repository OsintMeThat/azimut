/**
 * The ties drawn between the cards of the People wall, on one day: which of them hold then, what
 * is written on each, and the curve it follows.
 *
 * A tie of the case comes twice: undated, as a link, and dated, as statements. `day.js` says
 * which holds; this module only keeps those whose two ends are on the wall, turns each the way
 * its verb reads, and adds what ended before that day, what waits for an answer and the wall's
 * own lines.
 */
import { dayWords, isCoarse, spanText, spanWords } from './cardFacts.js';
import { heldAll, heldAt, historyOf, isoOf, kitAt, dayOf, placesAt, sightingsOf, STATES, sureness } from './day.js';
import { coreOf, isPlaced } from './peopleCards.js';
import { lineWords } from './words.js';

/** Ties that say how a file or a statement was made, never who is who. */
const LEFT_OUT = new Set(['derived-from', 'depends-on', 'about', 'joins', 'at', 'cites', 'contradicts']);
/** Ties read the same from either end: no arrow. */
const BOTH_WAYS = new Set(['associated-with', 'partner-of', 'same-site-as', 'same-image-as']);
const RULED_OUT = -1;

/** The statement saying a tie of that type, `{ states, rule }`, or null when no statement can. */
export function statedAs(type) {
  const found = Object.entries(STATES).find(([, rule]) => rule.link === type);
  return found ? { states: found[0], rule: found[1] } : null;
}
const verbOf = (states) => STATES[states]?.link ?? states;

/**
 * When a tie that is over held: "2009 to 2018", or its days when a year says too little and `raw`,
 * its own date, says more. One that gave way to another ends the year that one began (`next`, its
 * day): the case says "in 2012", never that the last of 2011 was its end.
 */
export function pastYears(since, until, raw = '', next = null) {
  const year = (day) => (day === null ? null : isoOf(day).slice(0, 4));
  if (until === null) return '';
  const end = year(next ?? until);
  if (since === null) return `until ${end}`;
  if (year(since) !== end) return `${year(since)} to ${end}`;
  return isCoarse(raw.split('/')[0]) ? year(since) : spanText(since, until);
}
/** When something was seen somewhere: "seen 14 Nov 2025, 19:40". */
export function seenWords({ day, raw }) {
  if (day === null) return 'seen at';
  const hour = /T(\d{2}:\d{2})/.exec(raw ?? '')?.[1];
  return `seen ${dayWords(raw, day)}${hour ? `, ${hour}` : ''}`;
}

/**
 * The ties to draw: `[{ key, kind, id, type, from, to, words, own, confidence, waiting, disputed,
 * past, seen, side, since, until, both }]`. `past` is over by that day and drawn faint, `seen` a
 * sighting, `own` the words an analyst gave it. `show` holds `{ waiting, past, dates, sure }`.
 */
export function tiesAt({ facts, spec, day, show = {}, picked = null }) {
  const scene = facts.scene ?? {};
  const onWall = new Set(Object.keys(spec.people.cards).filter((id) => scene.entities?.[id] && isPlaced(spec.people.cards[id])));
  const free = new Set(spec.people.free.filter(isPlaced).map((card) => card.id));
  const hidden = new Set(spec.people.hidden);
  const unsure = new Set(show.sure ?? []);
  const out = [];
  const known = new Map();
  /** What holds that day for one thing and one kind of tie, asked once. */
  const held = (states, subject) => {
    const key = `${states} ${subject}`;
    if (!known.has(key)) {
      const { one, several } = STATES[states];
      const at = several ? placesAt(facts, subject, day) : one ? [heldAt(facts, states, subject, day)].filter(Boolean) : heldAll(facts, states, subject, day);
      const list = one ? at.flatMap((entry) => [entry, ...entry.rivals.filter((rival) => rival.subject === subject).map((rival) => ({ ...rival, disputed: true }))]) : at;
      known.set(key, new Map(list.map((entry) => [entry.statement ?? entry.link, entry])));
    }
    return known.get(key);
  };
  const add = (tie) => {
    if (hidden.has(tie.id) && tie.id !== picked) return;
    if (tie.kind !== 'line' && !tie.waiting && tie.id !== picked && unsure.has(tie.confidence)) return;
    out.push({ waiting: false, disputed: false, past: false, seen: false, side: 0, since: null, until: null, ...tie, both: BOTH_WAYS.has(tie.type) });
  };
  /** A tie's words, with its days once everything is asked for. */
  const said = (words, when) => [words, show.dates && spanWords(when)].filter(Boolean).join(', ');
  /** What was over by that day, the last of each kind between two cards. */
  const over = new Map();
  const ended = (tie, pair) => {
    if (tie.id === picked) return add(tie);
    const last = over.get(pair);
    if (!last || (last.until ?? -Infinity) < tie.until) over.set(pair, tie);
  };
  /** The pairs drawn as holding, so what ended between them is not said again. */
  const current = new Set();
  const between = (from, to) => from && to && from !== to && onWall.has(from) && onWall.has(to);

  const link = (row, waiting) => {
    if (LEFT_OUT.has(row.type) || !between(row.from, row.to)) return;
    const base = { key: row.id, kind: 'link', id: row.id, type: row.type, from: row.from, to: row.to, words: lineWords(row.type, row.nature), own: row.nature ?? null, waiting, confidence: sureness(row.confidence) };
    const dated = statedAs(row.type);
    if (waiting || !dated || base.confidence === RULED_OUT) return add(base);
    const entry = held(dated.states, row[dated.rule.subject]).get(row.id);
    if (entry) {
      current.add(`${dated.states} ${row.from} ${row.to}`);
      add({ ...base, disputed: entry.disputed });
    } else if (row.id === picked) add({ ...base, past: true });
  };
  for (const row of scene.links ?? []) if (row.status !== 'suggested') link(row, false);
  if (show.waiting !== false) for (const row of facts.waiting.links) link(row, true);

  /** When each statement of a tie one has one of at a time gave way to the next. */
  const lasted = new Map();
  const spans = (states, subject) => {
    const key = `${states} ${subject}`;
    if (!lasted.has(key)) lasted.set(key, new Map(historyOf(facts, states, subject).filter((row) => row.to !== null && row.statement).map((row) => [row.statement, row.to])));
    return lasted.get(key);
  };

  const kits = new Map();
  const claim = (row, waiting) => {
    const rule = STATES[row.states];
    if (!rule || rule.target === 'value') return;
    const target = row[rule.target];
    if (!between(row.about, target)) return;
    const type = verbOf(row.states);
    const [from, to] = rule.subject === 'to' ? [target, row.about] : [row.about, target];
    const days = { since: dayOf(row.when?.start), until: dayOf(row.when?.end) };
    const own = row.value ?? null;
    const words = lineWords(type, own);
    const base = { key: row.id, kind: 'statement', id: row.id, type, from, to, waiting, confidence: sureness(row.confidence), words: said(words, row.when), own, ...days, approx: Boolean(row.when?.approx) };
    if (rule.moment) {
      if (waiting) add({ ...base, seen: true, words: seenWords({ day: days.since, raw: row.when?.raw }) });
      return;
    }
    if (row.states === 'equipped-with' && !waiting) {
      // twenty sightings of one model are one line, and what it has that day
      const key = `${row.about} ${target}`;
      if (kits.has(key)) return;
      const kit = kitAt(facts, row.about, day).find((entry) => entry.type === target);
      kits.set(key, true);
      if (kit) add({ ...base, id: kit.statements.at(-1), key, words: kit.lost ? `lost ${kit.lost}${kit.seen ? ` of ${kit.seen}` : ''}` : `has ${kit.seen ?? ''}`.trim() });
      return;
    }
    if (waiting) return add(base);
    if (base.confidence === RULED_OUT) {
      if ((base.since === null || base.since <= day) && (base.until === null || day <= base.until)) add(base);
      return;
    }
    const pair = `${row.states} ${from} ${to}`;
    const entry = held(row.states, row.about).get(row.id);
    if (entry) {
      current.add(pair);
      if (rule.both) current.add(`${row.states} ${to} ${from}`);
      return add({ ...base, disputed: entry.disputed });
    }
    // it says when it stopped, or another took its place
    const gave = days.until === null && rule.one ? spans(row.states, row.about).get(row.id) ?? null : null;
    const until = days.until ?? gave;
    if (until !== null && until < day) ended({ ...base, until, past: true, words: [words, pastYears(days.since, until, row.when?.raw, gave === null ? null : gave + 1)].filter(Boolean).join(', ') }, pair);
    else if (row.id === picked) add({ ...base, past: true });
  };
  for (const row of scene.statements ?? []) if (row.status !== 'suggested') claim(row, false);
  if (show.waiting !== false) for (const row of facts.waiting.statements) claim(row, true);

  if (show.past !== false) for (const [pair, tie] of over) if (!current.has(pair)) add(tie);

  // somewhere seen is one line however many times it was, and says the last of them
  const places = new Map();
  for (const id of onWall) {
    for (const at of sightingsOf(facts, id)) {
      if (!between(id, at.target) || at.day === null || at.day > day) continue;
      const key = `${id} ${at.target}`;
      const had = places.get(key);
      if (had && at.statement !== picked) had.times += 1;
      else places.set(key, { at, id, times: (had?.times ?? 0) + 1 });
    }
  }
  for (const { at, id, times } of places.values()) {
    const past = (at.until ?? at.since) < day;
    if (past && show.past === false && at.statement !== picked) continue;
    const words = `${seenWords(at)}${times > 1 ? `, ${times} times` : ''}`;
    add({ key: at.statement, kind: 'statement', id: at.statement, type: 'seen-at', from: id, to: at.target, words, confidence: at.confidence, disputed: at.disputed, since: at.since, until: at.until, past, seen: true });
  }

  const there = (id) => onWall.has(id) || free.has(id);
  for (const line of spec.people.lines) {
    if (there(line.from) && there(line.to)) add({ key: line.id, kind: 'line', id: line.id, type: null, from: line.from, to: line.to, words: line.text || (line.side > 0 ? 'speaks for' : line.side < 0 ? 'speaks against' : ''), side: line.side, confidence: null });
  }
  return out;
}

// -- the curves --------------------------------------------------------------------------

const middle = (box) => ({ x: box.x + box.w / 2, y: box.y + box.h / 2 });

/** How far along a line from a point, in shares of `(dx, dy)`, a box is behind it: 0 when it does not cross it. */
function past(box, at, dx, dy, air) {
  let [enter, leave] = [0, Infinity];
  for (const [from, step, low, high] of [[at.x, dx, box.x - air, box.x + box.w + air], [at.y, dy, box.y - air, box.y + box.h + air]]) {
    if (Math.abs(step) < 1e-6) {
      if (from < low || from > high) return 0;
      continue;
    }
    const [a, b] = [(low - from) / step, (high - from) / step];
    enter = Math.max(enter, Math.min(a, b));
    leave = Math.min(leave, Math.max(a, b));
  }
  return leave > enter && leave < Infinity ? leave : 0;
}

/** Where a line leaving a card toward a point crosses its edge, `air` outside it: under a disc, the edge of the name there. */
export function rim(core, toward, air = 5) {
  const at = middle(core);
  const [dx, dy] = [toward.x - at.x, toward.y - at.y];
  const far = Math.hypot(dx, dy) || 1;
  if (core.round) {
    const share = Math.max((core.w / 2 + air) / far, core.name ? Math.min(1, past(core.name, at, dx, dy, air)) : 0);
    return { x: at.x + dx * share, y: at.y + dy * share };
  }
  const share = Math.min((core.w / 2 + air) / (Math.abs(dx) || 1e-6), (core.h / 2 + air) / (Math.abs(dy) || 1e-6));
  return { x: at.x + dx * share, y: at.y + dy * share };
}

const tenth = (value) => Math.round(value * 10) / 10;
const BOW = 34;

/**
 * The curve of a tie between two cores, bowed `lane` steps aside so that several ties between the
 * same two cards are told apart: `{ d, p, q, c, angle }`.
 */
export function curve(from, to, lane = 0) {
  const [a, b] = [middle(from), middle(to)];
  const length = Math.hypot(b.x - a.x, b.y - a.y) || 1;
  const bow = lane * BOW + Math.min(16, length * 0.045);
  const c = { x: (a.x + b.x) / 2 - ((b.y - a.y) / length) * bow * 2, y: (a.y + b.y) / 2 + ((b.x - a.x) / length) * bow * 2 };
  const p = rim(from, c);
  const q = rim(to, c, 7);
  return {
    d: `M${tenth(p.x)} ${tenth(p.y)}Q${tenth(c.x)} ${tenth(c.y)} ${tenth(q.x)} ${tenth(q.y)}`,
    p, q, c, angle: Math.round((Math.atan2(q.y - c.y, q.x - c.x) * 180) / Math.PI),
  };
}

export function along({ p, q, c }, share) {
  const rest = 1 - share;
  return { x: rest * rest * p.x + 2 * share * rest * c.x + share * share * q.x, y: rest * rest * p.y + 2 * share * rest * c.y + share * share * q.y };
}

/** Which lane each tie takes: alone in the middle, several spread about it. */
export function lanes(ties) {
  const pairs = new Map();
  for (const tie of ties) {
    const pair = tie.from < tie.to ? `${tie.from} ${tie.to}` : `${tie.to} ${tie.from}`;
    const list = pairs.get(pair);
    if (list) list.push(tie);
    else pairs.set(pair, [tie]);
  }
  const out = new Map();
  for (const list of pairs.values()) {
    list.forEach((tie, i) => {
      const lane = i - (list.length - 1) / 2;
      // the same side whichever way it reads
      out.set(tie.key, tie.from < tie.to ? lane : -lane);
    });
  }
  return out;
}

const CELL = 240;

/** Boxes filed by where they are, so that what stands in a spot is asked of its neighbours only. */
function gridOf(boxes) {
  const cells = new Map();
  /** Every square of the ground a box touches, until `visit` answers true. */
  const over = (box, visit) => {
    for (let i = Math.floor(box.x / CELL); i <= Math.floor((box.x + box.w) / CELL); i += 1) {
      for (let j = Math.floor(box.y / CELL); j <= Math.floor((box.y + box.h) / CELL); j += 1) if (visit(i * 100003 + j)) return true;
    }
    return false;
  };
  const put = (box) => void over(box, (key) => { const list = cells.get(key); if (list) list.push(box); else cells.set(key, [box]); });
  for (const box of boxes) put(box);
  return {
    put,
    /** How much of a box lies over what stands there. */
    under(box) {
      const met = new Set();
      over(box, (key) => { for (const other of cells.get(key) ?? []) met.add(other); return false; });
      let sum = 0;
      for (const other of met) sum += Math.max(0, Math.min(box.x + box.w, other.x + other.w) - Math.max(box.x, other.x)) * Math.max(0, Math.min(box.y + box.h, other.y + other.h) - Math.max(box.y, other.y));
      return sum;
    },
    /** Whether something stands there, `from` and `to` being let through. */
    taken: (box, from = null, to = null) => over(box, (key) => cells.get(key)?.some((other) => box.x < other.x + other.w && box.x + box.w > other.x && box.y < other.y + other.h && box.y + box.h > other.y
      && (from === null || (other.id !== from && other.id !== to)))),
  };
}

/** How many lanes aside a line goes round a card, the least first, to either side. */
const ROUND = [1.6, -1.6, 2.4, -2.4, 3.2, -3.2, 4.2, -4.2, 5.4, -5.4];
/** Room left between a line and a card it passes, and how often along the line that is looked at. */
const AIR = 6;
const PACE = 40;

/**
 * The ties whose line would run under a card that is not one of its two, and how many lanes aside
 * each goes to pass beside it: `Map(key → lanes)`. A line that nothing frees is left as it was.
 */
export function detours(ties, boxes, laneOf) {
  const grid = gridOf(boxes.values());
  const out = new Map();
  for (const tie of ties) {
    const [a, b] = [boxes.get(tie.from), boxes.get(tie.to)];
    if (!a || !b) continue;
    const [from, to] = [coreOf(a), coreOf(b)];
    const lane = laneOf.get(tie.key) ?? 0;
    const crossed = (aside) => {
      const route = curve(from, to, lane + aside);
      const steps = Math.max(4, Math.min(60, Math.ceil((Math.hypot(route.c.x - route.p.x, route.c.y - route.p.y) + Math.hypot(route.q.x - route.c.x, route.q.y - route.c.y)) / PACE)));
      for (let i = 1; i < steps; i += 1) {
        const at = along(route, i / steps);
        if (grid.taken({ x: at.x - AIR, y: at.y - AIR, w: AIR * 2, h: AIR * 2 }, tie.from, tie.to)) return true;
      }
      return false;
    };
    if (!crossed(0)) continue;
    // a short line is never bent into a loop
    const most = Math.hypot(b.x + b.w / 2 - a.x - a.w / 2, b.y + b.h / 2 - a.y - a.h / 2) * 0.45;
    const aside = ROUND.find((one) => Math.abs(one) * BOW <= most && !crossed(one));
    if (aside) out.set(tie.key, aside);
  }
  return out;
}

/** More letters than this on a line would hide the two cards the tie is between. */
const LONG = 17;

/** The words of a tie as they are written on it: one line, or two of about the same length, broken after a comma sooner than elsewhere. */
export function linesOf(words) {
  if (words.length <= LONG) return [words];
  let best = null;
  for (let at = words.indexOf(' '); at > 0; at = words.indexOf(' ', at + 1)) {
    const [first, last] = [words.slice(0, at), words.slice(at + 1)];
    const cost = Math.max(first.length, last.length) - (first.endsWith(',') ? 7 : 0);
    if (!best || cost < best.cost) best = { cost, lines: [first, last] };
  }
  return best?.lines ?? [words];
}

const WORDS_MOST = 290;
/** The room a tie's words take on the wall, with how sure it is and what answers a proposal: `{ w, h }`. */
export function wordRoom(tie, lines = linesOf(tie.words)) {
  const letters = Math.max(...lines.map((line) => line.length));
  return { w: Math.min(WORDS_MOST, letters * 6 + (tie.waiting ? 92 : tie.confidence ? 50 : 24)), h: lines.length > 1 ? 35 : 22 };
}

const SHARES = [0.5, 0.42, 0.58, 0.34, 0.66, 0.26, 0.74, 0.18, 0.82];

/** Where the words of each tie sit along it, clear of the cards and of each other when they can be. `sizeOf` answers how large they are, `{ w, h }`. */
export function seats(routes, boxes, sizeOf) {
  const cards = gridOf(boxes);
  const words = gridOf([]);
  const asked = routes.map((route) => {
    const { w, h } = sizeOf(route);
    const box = (share) => { const at = along(route, share); return { x: at.x - w / 2, y: at.y - h / 2, w, h }; };
    return { key: route.key, box, clear: SHARES.filter((one) => !cards.taken(box(one))) };
  });
  // those with the fewest places to go choose first: the words of a long line can still slide along it
  asked.sort((a, b) => a.clear.length - b.clear.length);
  const least = (shares, hides) => shares.map((one) => ({ one, by: hides(one) })).reduce((best, at) => (at.by < best.by - 1 ? at : best)).one;
  const out = new Map();
  for (const { key, box, clear } of asked) {
    // over other words sooner than over a card, whose words they would seem to be
    const share = clear.find((one) => !words.taken(box(one)))
      ?? (clear.length ? least(clear, (one) => words.under(box(one))) : least(SHARES, (one) => cards.under(box(one))));
    words.put(box(share));
    out.set(key, share);
  }
  return out;
}

/** What speaks for and against a theory on this wall. */
export function weighed(id, lines) {
  let [pro, con] = [0, 0];
  for (const line of lines) {
    if (line.from !== id && line.to !== id) continue;
    if (line.side > 0) pro += 1;
    else if (line.side < 0) con += 1;
  }
  return { pro, con };
}
