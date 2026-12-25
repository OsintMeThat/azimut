/**
 * Cards and lines travelling from where they were drawn to where they are drawn now.
 *
 * The layout says where everything is at once; this starts what moved from its old place and
 * walks it over, cards and the lines between them on one clock, so a line never lets go of its
 * card. A line that takes another shape on the way is left out until the cards have landed. It
 * touches only what moved, and nothing travels under reduced motion.
 */
import { pathOf } from './orbatLayout.js';

const LASTS = 420;
const NEAR = 0.5;
const ease = (t) => 1 - (1 - t) ** 3;
const between = (a, b, t) => a + (b - a) * t;
const calm = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
const apart = (a, b) => Math.abs(a.x - b.x) > NEAR || Math.abs(a.y - b.y) > NEAR;
const alike = (a, b) => a.length === b.length;
const same = (a, b) => alike(a, b) && a.every(([x, y], i) => Math.abs(x - b[i][0]) + Math.abs(y - b[i][1]) <= NEAR);

/** `card(id)` and `lines(id)` find what is drawn now: an element, and the paths of a line. */
export function createMotion({ card, lines, lasts = LASTS }) {
  /** Where each thing is drawn at this moment, on a journey included. */
  let boxes = new Map();
  let ways = new Map();
  let trip = null;
  let frame = 0;

  const putCard = (id, at) => {
    boxes.set(id, at);
    const el = card(id);
    if (el) el.style.transform = `translate(${at.x}px, ${at.y}px)`;
  };
  const putLine = (id, points, shown = true) => {
    ways.set(id, points);
    for (const el of lines(id) ?? []) {
      el.setAttribute('d', pathOf(points));
      el.style.opacity = shown ? '' : '0';
    }
  };

  function draw(t) {
    for (const { id, from, to } of trip.cards) putCard(id, { x: between(from.x, to.x, t), y: between(from.y, to.y, t) });
    for (const { id, from, to } of trip.lines) putLine(id, to.map(([x, y], i) => [between(from[i][0], x, t), between(from[i][1], y, t)]));
  }
  function land() {
    draw(1);
    for (const { id, to } of trip.late) putLine(id, to);
    trip = null;
  }
  function step(now) {
    frame = 0;
    trip.start ??= now;
    const t = Math.min(1, (now - trip.start) / lasts);
    if (t >= 1) return land();
    draw(ease(t));
    frame = requestAnimationFrame(step);
  }

  /**
   * Go to a new drawing: `drawn` the cards (`{ id, x, y }`), `edges` the lines (`{ id, from, to,
   * points }`, its ends two of the cards). What was not there is put in place at once; `now`
   * does so for everything.
   */
  function to(drawn, edges, { now = false } = {}) {
    cancelAnimationFrame(frame);
    frame = 0;
    const next = { cards: [], lines: [], late: [] };
    const away = new Set();
    const held = new Map();
    for (const { id, x, y } of drawn) {
      const from = boxes.get(id);
      if (from && apart(from, { x, y })) {
        next.cards.push({ id, from, to: { x, y } });
        away.add(id);
        held.set(id, from);
      } else {
        held.set(id, { x, y });
      }
    }
    boxes = held;
    const before = ways;
    ways = new Map();
    for (const { id, from: start, to: end, points } of edges) {
      const from = before.get(id);
      ways.set(id, points);
      if (from && same(from, points)) {
        putLine(id, points);
      } else if (!away.has(start) && !away.has(end)) {
        putLine(id, points);
      } else if (from && alike(from, points)) {
        next.lines.push({ id, from, to: points });
      } else {
        next.late.push({ id, to: points });
        putLine(id, points, false);
      }
    }
    trip = next.cards.length ? next : null;
    if (!trip) return;
    if (now || calm()) return land();
    draw(0);
    frame = requestAnimationFrame(step);
  }

  return {
    to,
    /** Where a card or a line is drawn at this moment, or undefined. */
    at: (id) => boxes.get(id),
    way: (id) => ways.get(id),
    get moving() { return trip !== null; },
    stop() {
      cancelAnimationFrame(frame);
      trip = null;
    },
  };
}
