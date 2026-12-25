/**
 * The camera over a wall: where the canvas is looked at from, and every way of moving it.
 *
 *   const camera = createCamera(() => host, { min: 0.2, max: 2.4 });
 *   <div bind:this={host} use:camera.watch onpointerdown={camera.drag} style:touch-action="none">
 *     <div class="world" class:moving={camera.moving} style:transform={camera.transform}>
 *
 * A world point is drawn at `x + wx * k`. `watch` follows the canvas's size and takes the wheel
 * (a mouse zooms at the pointer, two fingers pan, a pinch zooms, `lib/wheelGesture.js`); `drag`
 * pans, and a second finger turns it into a pinch. `fit` and `reveal` travel there, or land at
 * once when the system asks for reduced motion.
 *
 * What lies over the canvas is kept clear by itself: a panel of the room carrying
 * `data-over="left | right | top | bottom"` counts as covered, unless `insets` are given.
 * Boxes are `{ x, y, w, h }` in world units, insets `{ l, t, r, b }` in pixels.
 */
import { readWheel } from '../wheelGesture.js';

/** Pixels a press may wander and still be a click. */
export const CLICK_SLOP = 4;
/** Nothing is fitted larger than this: three cards do not fill a screen. */
const FIT_MOST = 1.12;
const AIR = 24;
/** How fast it travels: the share of the way left after a second is e^-speed. */
const TRAVEL = 11;
const NOTCH = 20;

const clamp = (value, low, high) => Math.max(low, Math.min(high, value));
const calm = () => typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;

export function createCamera(host, { min = 0.2, max = 2.4 } = {}) {
  let x = $state(0);
  let y = $state(0);
  let k = $state(1);
  let width = $state(0);
  let height = $state(0);
  /** A hand or a journey is on it: the world is drawn on its own layer meanwhile. */
  let moving = $state(false);

  let goal = null;
  let frame = 0;
  let last = 0;
  let rest = 0;

  const origin = () => host()?.getBoundingClientRect() ?? { left: 0, top: 0 };

  function stop() {
    goal = null;
    cancelAnimationFrame(frame);
    frame = 0;
  }
  /** Text is drawn sharp again a moment after the last move. */
  function settle() {
    clearTimeout(rest);
    rest = setTimeout(() => (moving = pointers.size > 0 || goal !== null), 140);
  }

  function step(now) {
    frame = 0;
    if (!goal) return;
    const share = 1 - Math.exp(-Math.min(0.05, (now - last) / 1000) * goal.speed);
    last = now;
    x += (goal.x - x) * share;
    y += (goal.y - y) * share;
    k += (goal.k - k) * share;
    if (Math.abs(goal.x - x) + Math.abs(goal.y - y) < 0.4 && Math.abs(goal.k - k) < 0.0015) {
      ({ x, y, k } = goal);
      goal = null;
      settle();
      return;
    }
    frame = requestAnimationFrame(step);
  }

  /** Put the camera somewhere at once, or travel there. */
  function go(to, { now = false, speed = TRAVEL } = {}) {
    moving = true;
    if (now || calm()) {
      stop();
      ({ x, y, k } = to);
      settle();
      return;
    }
    goal = { ...to, speed };
    if (frame) return;
    last = performance.now();
    frame = requestAnimationFrame(step);
  }

  /** What the room's panels cover of the canvas, by side. */
  function covered() {
    const out = { l: 0, t: 0, r: 0, b: 0 };
    const el = host();
    const box = el?.getBoundingClientRect();
    for (const panel of el?.closest('[data-wall-room]')?.querySelectorAll('[data-over]') ?? []) {
      const at = panel.getBoundingClientRect();
      if (!at.width || !at.height) continue;
      if (panel.dataset.over === 'left') out.l = Math.max(out.l, at.right - box.left);
      if (panel.dataset.over === 'right') out.r = Math.max(out.r, box.right - at.left);
      if (panel.dataset.over === 'top') out.t = Math.max(out.t, at.bottom - box.top);
      if (panel.dataset.over === 'bottom') out.b = Math.max(out.b, box.bottom - at.top);
    }
    return out;
  }

  /** The zoom a box is whole on screen at, clear of the panels. */
  function zoomFor(box, over = covered()) {
    const wide = Math.max(60, width - over.l - over.r - 2 * AIR);
    const tall = Math.max(60, height - over.t - over.b - 2 * AIR);
    return Math.min(wide / Math.max(1, box.w), tall / Math.max(1, box.h));
  }

  /**
   * Bring a box whole on screen, never closer than `most` nor further than `least`: a box too
   * tall for it is then read from its top.
   */
  function fit(box, insets = null, { now = false, most = FIT_MOST, least = min } = {}) {
    if (!box || !(width && height)) return;
    const over = insets ?? covered();
    const wide = Math.max(60, width - over.l - over.r - 2 * AIR);
    const tall = Math.max(60, height - over.t - over.b - 2 * AIR);
    const scale = clamp(zoomFor(box, over), Math.max(min, least), Math.min(max, most));
    const spare = (room, size) => (room - size * scale) / 2;
    go({
      k: scale,
      x: over.l + AIR + spare(wide, box.w) - box.x * scale,
      y: over.t + AIR + Math.max(0, spare(tall, box.h)) - box.y * scale,
    }, { now });
  }

  /** Move just enough for a box to be clear of the edges and the panels; with `at`, centre it at that zoom. */
  function reveal(box, insets = null, { at = null, now = false } = {}) {
    if (!box || !(width && height)) return;
    const over = insets ?? covered();
    const from = goal ?? { x, y, k };
    const scale = at === null ? from.k : clamp(at, min, max);
    const line = (start, size, low, high, begin) => {
      const middle = (low + high) / 2 - (start + size / 2) * scale;
      if (at !== null || size * scale > high - low) return middle;
      return begin + Math.max(0, low - (start * scale + begin)) - Math.max(0, (start + size) * scale + begin - high);
    };
    const to = {
      k: scale,
      x: line(box.x, box.w, over.l + AIR, width - over.r - AIR, from.x),
      y: line(box.y, box.h, over.t + AIR, height - over.b - AIR, from.y),
    };
    if (to.x !== from.x || to.y !== from.y || to.k !== from.k) go(to, { now });
  }

  /** Whether a box is whole on screen, clear of the panels. */
  function sees(box) {
    if (!box || !(width && height)) return false;
    const over = covered();
    return box.x * k + x >= over.l && box.y * k + y >= over.t && (box.x + box.w) * k + x <= width - over.r && (box.y + box.h) * k + y <= height - over.b;
  }

  /** Zoom by a factor about a point of the canvas in pixels, its middle when none is given. */
  function zoomBy(factor, at = null, { now = false } = {}) {
    const px = at?.x ?? width / 2;
    const py = at?.y ?? height / 2;
    const next = clamp((goal?.k ?? k) * factor, min, max);
    // from where it is drawn, so the point under the pointer stays there all the way
    go({ k: next, x: px - ((px - x) / k) * next, y: py - ((py - y) / k) * next }, { now, speed: NOTCH });
  }

  function panBy(dx, dy, { now = true } = {}) {
    const from = goal ?? { x, y, k };
    go({ k: from.k, x: from.x + dx, y: from.y + dy }, { now, speed: NOTCH });
  }

  const memory = { pad: 0 };
  function wheel(event) {
    const read = readWheel(event, memory);
    if (!read) return;
    event.preventDefault();
    if (read.kind === 'pan') return panBy(read.dx, read.dy);
    const box = origin();
    const at = { x: event.clientX - box.left, y: event.clientY - box.top };
    zoomBy(read.factor, at, { now: Math.abs(Math.log(read.factor)) < 0.06 });
  }

  const pointers = new Map();
  let held = null;
  function hold() {
    const [a, b] = [...pointers.values()];
    const box = origin();
    held = { x, y, k, ax: a.x, ay: a.y };
    if (b) Object.assign(held, { far: Math.hypot(b.x - a.x, b.y - a.y) || 1, mx: (a.x + b.x) / 2 - box.left, my: (a.y + b.y) / 2 - box.top });
  }

  /**
   * Pan from a press on the ground; a second finger pinches. `onclick(event)` runs instead when
   * the press never moved, `onend` once every finger is up.
   */
  function drag(event, { onclick = null, onend = null } = {}) {
    pointers.set(event.pointerId, { x: event.clientX, y: event.clientY });
    if (pointers.size > 2) return void pointers.delete(event.pointerId);
    stop();
    hold();
    if (pointers.size === 2) return;
    let moved = false;
    const move = (e) => {
      if (!pointers.has(e.pointerId)) return;
      pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      const [a, b] = [...pointers.values()];
      if (!moved && !b && Math.hypot(a.x - held.ax, a.y - held.ay) < CLICK_SLOP) return;
      moved = true;
      moving = true;
      if (!b) {
        x = held.x + a.x - held.ax;
        y = held.y + a.y - held.ay;
        return;
      }
      if (!held.far) return hold();
      const box = origin();
      const next = clamp((held.k * Math.hypot(b.x - a.x, b.y - a.y)) / held.far, min, max);
      x = (a.x + b.x) / 2 - box.left - ((held.mx - held.x) / held.k) * next;
      y = (a.y + b.y) / 2 - box.top - ((held.my - held.y) / held.k) * next;
      k = next;
    };
    const up = (e) => {
      if (!pointers.delete(e.pointerId)) return;
      if (pointers.size) return hold();
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      window.removeEventListener('pointercancel', up);
      held = null;
      settle();
      if (!moved && e.type === 'pointerup') onclick?.(e);
      onend?.(moved);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
    window.addEventListener('pointercancel', up);
  }

  const ARROWS = { ArrowLeft: [1, 0], ArrowRight: [-1, 0], ArrowUp: [0, 1], ArrowDown: [0, -1] };
  /** The keys of the canvas: = and -, the arrows. A reading that creates takes + first. Answers whether it took the key. */
  function key(event) {
    if (event.ctrlKey || event.metaKey || event.altKey) return false;
    const arrow = ARROWS[event.key];
    if (arrow) panBy(arrow[0] * (event.shiftKey ? 240 : 80), arrow[1] * (event.shiftKey ? 240 : 80), { now: false });
    else if (event.key === '+' || event.key === '=') zoomBy(1.2);
    else if (event.key === '-') zoomBy(1 / 1.2);
    else return false;
    event.preventDefault();
    return true;
  }

  /** The canvas's own size and its wheel, as an action on it. A canvas made larger keeps its middle. */
  function watch(node) {
    const measure = () => {
      const next = { width: node.clientWidth, height: node.clientHeight };
      if (width && height && !goal && next.width && next.height) {
        x += (next.width - width) / 2;
        y += (next.height - height) / 2;
      }
      ({ width, height } = next);
    };
    ({ clientWidth: width, clientHeight: height } = node);
    const sizes = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure);
    sizes?.observe(node);
    node.addEventListener('wheel', wheel, { passive: false });
    return {
      destroy() {
        sizes?.disconnect();
        node.removeEventListener('wheel', wheel);
        clearTimeout(rest);
        stop();
      },
    };
  }

  return {
    get x() { return x; },
    get y() { return y; },
    get k() { return k; },
    get width() { return width; },
    get height() { return height; },
    get moving() { return moving; },
    get transform() { return `translate(${x}px, ${y}px) scale(${k})`; },
    /** A point of the window (`clientX`, `clientY`) in world units. */
    toWorld(clientX, clientY) {
      const box = origin();
      return { x: (clientX - box.left - x) / k, y: (clientY - box.top - y) / k };
    },
    /** A world point in pixels of the canvas. */
    toScreen: (wx, wy) => ({ x: x + wx * k, y: y + wy * k }),
    /** The part of the world on screen, with some slack around it in pixels. */
    visible: (slack = 0) => ({ x: (-x - slack) / k, y: (-y - slack) / k, w: (width + 2 * slack) / k, h: (height + 2 * slack) / k }),
    /** Where it looks, whatever the size of the window: what a wall keeps of it. */
    place: () => ({ x: Math.round((width / 2 - (goal?.x ?? x)) / (goal?.k ?? k)), y: Math.round((height / 2 - (goal?.y ?? y)) / (goal?.k ?? k)), k: Math.round((goal?.k ?? k) * 1000) / 1000 }),
    /** Look again where `place` said. Answers whether it could. */
    restore(place) {
      if (![place?.x, place?.y, place?.k].every(Number.isFinite) || !(width && height)) return false;
      const scale = clamp(place.k, min, max);
      go({ k: scale, x: width / 2 - place.x * scale, y: height / 2 - place.y * scale }, { now: true });
      return true;
    },
    covered, fit, reveal, sees, zoomFor, zoomBy, panBy, wheel, drag, key, watch, stop,
  };
}

/** The box round some boxes, with air about them, or null for none. */
export function around(boxes, air = 0) {
  let [left, top, right, bottom] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const box of boxes) {
    left = Math.min(left, box.x);
    top = Math.min(top, box.y);
    right = Math.max(right, box.x + box.w);
    bottom = Math.max(bottom, box.y + box.h);
  }
  if (left === Infinity) return null;
  return { x: left - air, y: top - air, w: right - left + 2 * air, h: bottom - top + 2 * air };
}

/** Whether two boxes touch, `near` apart or closer. */
export const touch = (a, b, near = 0) =>
  a.x < b.x + b.w + near && a.x + a.w + near > b.x && a.y < b.y + b.h + near && a.y + a.h + near > b.y;
