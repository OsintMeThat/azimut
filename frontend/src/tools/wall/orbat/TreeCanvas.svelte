<script>
  /**
   * The canvas both trees of the wall are drawn on: the order of battle and the family.
   *
   * It is given boxes already laid out and the lines between them, and does the rest: the camera
   * and where this wall left it, drawing only what is on screen, walking what moved to its new
   * place, and the keyboard. What a box or a line looks like is the reading's own (`card`,
   * `line`), as is what a key does to it.
   */
  import { onMount, tick, untrack } from 'svelte';
  import { around, createCamera, touch } from '../../../lib/wall/camera.svelte.js';
  import { openingOf } from '../../../lib/wall/opening.js';
  import { createMotion } from '../../../lib/wall/orbatMotion.js';
  import { pathOf } from '../../../lib/wall/orbatLayout.js';
  import { nextCard } from '../../../lib/wall/peopleCards.js';

  let {
    wall,
    /** Which of the wall's cameras it keeps: 'orbat' or 'family'. */
    part,
    label,
    /** `[{ id, x, y, w, h }]`: cards, the zones they stand in (`zone`), and what only goes with them (`aside`); one `over` is drawn over the others. */
    boxes = [],
    /** `[{ id, from, to, points }]` */
    lines = [],
    /** The whole drawing, `{ x, y, w, h }`. */
    whole = null,
    /** The card the keyboard is on when nothing is picked. */
    first = null,
    /** The box it opens on when the whole is too large to be read. */
    start = first,
    card,
    zone,
    line,
    over,
    children,
    /** Cards lit for a moment: `Map(id → stamp)`, a new stamp lighting one again. */
    lit = new Map(),
    /** `onkey(event, id)`: a key pressed on a card, or on the ground with no id. Answers whether it took it. */
    onkey = () => false,
    onground = () => {},
    /** Something is in hand: what the cards offer on the way stays out of it. */
    busy = false,
    /** A panel of the room stands beside the wall. */
    panel = false,
    /** How far the buttons of a card stand out at its right, on the screen. */
    out = 0,
    /** What the ground answers besides a drag: `ondblclick`, `oncontextmenu`, `ondragover`, `ondrop`. */
    ...ground
  } = $props();

  let host = $state();
  const look = createCamera(() => host, { min: 0.1, max: 2.4 });
  export const camera = look;

  const els = new Map();
  const paths = new Map();
  const motion = createMotion({ card: (id) => els.get(id), lines: (id) => paths.get(id) });

  // -- what is on screen ---------------------------------------------------------------------

  /** Looked at again only once the camera has gone a way, not at each of its steps. */
  const STEP = 200;
  const patch = $derived(`${Math.floor(look.x / STEP)} ${Math.floor(look.y / STEP)} ${Math.round(Math.log2(look.k) * 6)} ${look.width} ${look.height}`);
  const seen = $derived.by(() => {
    void patch;
    return untrack(() => look.visible(2 * STEP));
  });
  const chosen = $derived(wall.state.sel?.kind === 'entity' ? wall.state.sel.id : null);
  const isCard = (box) => !box.zone && !box.aside;
  let focused = $state(null);
  /** One card at a time takes the Tab key; the arrows go from there. */
  const active = $derived.by(() => {
    const here = new Set(boxes.filter(isCard).map((box) => box.id));
    return [focused, chosen, first].find((id) => id && here.has(id)) ?? boxes.find(isCard)?.id ?? null;
  });
  const cards = $derived(boxes.filter((box) => !box.zone && (box.id === active || touch(box, seen) || touch({ ...box, ...motion.at(box.id) }, seen))));
  const zones = $derived(boxes.filter((box) => box.zone));
  const ways = $derived.by(() => {
    const drawn = new Set(cards.map((box) => box.id));
    return lines.filter((each) => drawn.has(each.to) || drawn.has(each.from) || crosses(each.points, seen));
  });
  function crosses(points, view) {
    const xs = points.map((point) => point[0]);
    const ys = points.map((point) => point[1]);
    const [x, y] = [Math.min(...xs), Math.min(...ys)];
    return touch({ x, y, w: Math.max(...xs) - x, h: Math.max(...ys) - y }, view);
  }

  /** What is pressed on a card keeps a size a hand can press, as far as the card allows. */
  const fine = $derived(Math.round(Math.max(1, Math.min(1.7, 0.95 / look.k)) * 10) / 10);

  // -- where each is drawn -------------------------------------------------------------------

  function held(node, box) {
    const at = motion.at(box.id) ?? box;
    node.style.transform = `translate(${at.x}px, ${at.y}px)`;
    els.set(box.id, node);
    return { destroy: () => els.get(box.id) === node && els.delete(box.id) };
  }
  function drawn(node, way) {
    node.setAttribute('d', pathOf(motion.way(way.id) ?? way.points));
    if (!paths.has(way.id)) paths.set(way.id, new Set());
    paths.get(way.id).add(node);
    return {
      destroy() {
        const own = paths.get(way.id);
        own?.delete(node);
        if (own && !own.size) paths.delete(way.id);
      },
    };
  }
  let began = false;
  /** What this drawing holds that the one before did not: it arrives rather than appears. */
  let known = new Set();
  let fresh = $state.raw(new Set());
  $effect.pre(() => {
    const ids = new Set(boxes.map((box) => box.id));
    untrack(() => {
      const added = [...ids].filter((id) => !known.has(id));
      fresh = known.size && added.length < 40 ? new Set(added) : new Set();
      known = ids;
    });
  });
  $effect(() => {
    const [to, along] = [boxes, lines];
    untrack(() => motion.to(to, along, { now: !began }));
    began = began || to.length > 0;
  });
  onMount(() => () => motion.stop());

  // -- the camera ----------------------------------------------------------------------------

  let placed = false;
  let touched = false;
  /** The whole of it is in view: it is kept so while it grows, for as long as it can be read. */
  let entire = false;
  const READABLE = 0.42;
  /** A card open beside it covers some of the wall for a while: it is not made smaller for that. */
  const keeps = () => entire && !chosen && whole && look.zoomFor(whole) >= READABLE;
  let beside = false;
  $effect(() => {
    const turned = panel !== beside;
    beside = panel;
    if (!whole || !placed) return;
    untrack(() => void tick().then(() => {
      if (!entire || chosen || (look.sees(whole) && !turned)) return;
      if (!keeps()) return void (entire = false);
      touched = true;
      look.fit(whole);
    }));
  });
  /** How far the wall stepped aside for a panel, to come back once it is shut. */
  let aside = 0;
  $effect(() => {
    const opens = panel;
    untrack(() => void tick().then(() => {
      if (!placed || entire || !whole) return;
      if (!opens) {
        if (aside) look.panBy(-aside, 0, { now: false });
        aside = 0;
        return;
      }
      const cover = look.covered().l + 24;
      aside = Math.max(0, Math.min(cover, cover - look.toScreen(whole.x, 0).x));
      if (aside) look.panBy(aside, 0, { now: false });
    }));
  });
  /** Opened with no place kept, it goes on finding its place while the case is still coming in. */
  let settling = 0;
  const COMING = 2000;
  $effect(() => {
    if (!look.width || !look.height || !whole || (placed && !settling)) return;
    untrack(() => {
      if (!placed) {
        placed = true;
        // a place kept from when the wall held other cards may show none of these
        if (look.restore(wall.state.spec.camera?.[part]) && boxes.some((box) => isCard(box) && touch(box, look.visible()))) return void (entire = look.sees(whole));
        settling = performance.now();
      }
      if (performance.now() - settling < COMING) open([start]);
      else settling = 0;
    });
  });
  // where it looks is kept with the wall once a hand has moved it
  $effect(() => {
    if (look.moving || !touched || !placed) return;
    untrack(() => {
      touched = false;
      const at = look.place();
      const kept = wall.state.spec.camera?.[part];
      if (kept?.x !== at.x || kept?.y !== at.y || kept?.k !== at.k) wall.look((spec) => { spec.camera[part] = at; });
    });
  });

  const boxesOf = (ids) => boxes.filter((box) => ids.includes(box.id));
  /** See the whole of it, or some cards. */
  export function fit(ids = null, options = {}) {
    entire = !ids;
    look.fit(ids ? around(boxesOf(ids), 12) : whole, null, options);
  }
  /** See some of it at the size it is read at, or the whole when that can be read. */
  export function open(ids) {
    const { width, height } = look;
    if (!whole || !width || !height) return;
    look.restore(openingOf({ whole, on: around(boxesOf(ids), 12) ?? whole, size: { width, height }, covered: look.covered() }));
    entire = look.sees(whole);
  }
  /** Bring cards in view, closer when they could not be read from where one stands. */
  export function reveal(ids, options = {}) {
    settling = 0;
    const box = around(boxesOf(ids));
    if (!box) return;
    aside = 0;
    entire = entire && look.k >= 0.55;
    look.reveal(box, null, { ...(look.k < 0.55 ? { at: 0.8 } : {}), ...options });
  }
  /** Bring what was just added in view, unless the whole is. */
  export function follow(ids) {
    if (!keeps()) reveal(ids);
  }
  /** Where a box stands in the window, for what opens beside it. */
  export function placeOf(id) {
    return els.get(id)?.getBoundingClientRect() ?? null;
  }
  export function focus(id = active) {
    focused = id;
    void tick().then(() => els.get(id)?.querySelector('[data-card]')?.focus({ preventScroll: true }));
  }
  /** A box over the wall was shut: the keyboard goes back to a card, unless something else took it. */
  export function regain(id) {
    void tick().then(() => { if (document.activeElement === document.body) focus(id && els.has(id) ? id : active); });
  }
  /** Zoom from outside, as the bar's buttons do. */
  export function zoom(factor) {
    settling = 0;
    [touched, entire] = [true, false];
    look.zoomBy(factor);
  }

  // what is picked anywhere is brought clear of the panel that opens on it
  $effect(() => {
    const id = chosen;
    if (!id || !placed) return;
    untrack(() => void tick().then(() => {
      const box = boxes.find((each) => each.id === id);
      if (box && !box.zone) look.reveal({ ...box, w: box.w + out / look.k });
    }));
  });

  // -- hands and keys ------------------------------------------------------------------------

  function press(event) {
    // a finger moves the wall wherever it lands; a mouse takes hold of the ground, or of anything with its wheel
    const thing = event.target.closest?.('button, input, [data-box], [data-grip]');
    if (event.pointerType !== 'touch' && (event.button === 2 || (event.button === 0 && thing))) return;
    if (event.button === 1) event.preventDefault();
    touched = true;
    settling = 0;
    look.drag(event, { onclick: () => !thing && onground(), onend: (moved) => { if (moved) [entire, aside] = [false, 0]; } });
  }

  const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  function key(event) {
    if (event.defaultPrevented || event.target.closest?.('input, textarea, select, [contenteditable]')) return;
    settling = 0;
    const id = event.target.closest?.('[data-box]')?.dataset.box ?? null;
    if (onkey(event, id)) return void event.preventDefault();
    if (event.ctrlKey || event.metaKey || event.altKey) return;
    if (event.key === '0' || event.key.toLowerCase() === 'f') {
      event.preventDefault();
      touched = true;
      fit();
    } else if (id && ARROWS[event.key]) {
      event.preventDefault();
      const from = boxes.find((box) => box.id === id);
      const next = from && nextCard(from, boxes.filter(isCard), ARROWS[event.key]);
      if (!next) return;
      look.reveal(next);
      focus(next.id);
    } else if (look.key(event)) {
      [touched, entire] = [true, false];
    }
  }
</script>

<!-- the ground takes the keyboard so that the arrows can move over a wall with nothing picked -->
<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div class="tree" class:far={look.k < 0.52} class:tiny={look.k < 0.26} class:busy role="application" aria-label={label} tabindex="0" bind:this={host} use:look.watch
  {...ground} onpointerdown={press} onwheel={() => { [touched, entire] = [true, false]; settling = 0; }} onkeydown={key} onfocusin={(event) => (focused = event.target.closest?.('[data-box]')?.dataset.box ?? focused)}>
  <div class="world" style:transform={look.transform} style:will-change={look.moving ? 'transform' : null} style:--fine={fine}>
    {#each zones as box (box.id)}
      <div class="spot" data-zone={box.id} use:held={box} style:width="{box.w}px" style:height="{box.h}px">{@render zone(box)}</div>
    {/each}
    <svg class="lines" width="1" height="1" aria-hidden="true">
      {#each ways as way (way.id)}{@render line(way, drawn)}{/each}
    </svg>
    {#each cards as box (box.id)}
      <div class="spot" class:fresh={fresh.has(box.id)} class:up={box.id === chosen} class:over={box.over} data-box={box.aside ? null : box.id} use:held={box} style:width="{box.w}px" style:height="{box.h}px">{@render card(box, box.id === active)}{#key lit.get(box.id)}{#if lit.has(box.id)}<span class="lit"></span>{/if}{/key}</div>
    {/each}
    {@render over?.()}
  </div>
  {@render children?.()}
</div>

<style>
  .tree {
    position: absolute;
    inset: 0;
    overflow: hidden;
    outline: none;
    touch-action: none;
    user-select: none;
    cursor: grab;
  }
  .tree:active {
    cursor: grabbing;
  }
  /* so far away that a name is a few pixels: the shapes alone, which move a whole army at once */
  .tiny :global(.words),
  .tiny :global(.left) {
    display: none;
  }
  .tiny :global(.card) {
    box-shadow: none;
    transition: none;
  }
  .busy :global(.plus),
  .busy :global(.tools),
  .busy :global(.next),
  .busy :global(.fold:not(.folded)) {
    visibility: hidden;
  }
  .tree:focus-visible {
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .world {
    position: absolute;
    top: 0;
    left: 0;
    width: 0;
    height: 0;
    transform-origin: 0 0;
  }
  .spot {
    position: absolute;
    top: 0;
    left: 0;
  }
  /* its buttons stand out over the next card */
  .spot.up,
  .spot:not([data-zone]):hover,
  .spot:not([data-zone]):focus-within {
    z-index: 3;
  }
  .spot.over {
    z-index: 6;
  }
  .spot.fresh {
    animation: motion-fade-in 0.42s var(--ease-out) backwards;
  }
  .lit {
    position: absolute;
    inset: 0;
    border-radius: var(--r-lg);
    pointer-events: none;
    animation: lit 1.9s var(--ease-out) forwards;
  }
  @keyframes lit {
    0%, 55% { box-shadow: 0 0 0 3px var(--accent); }
    100% { box-shadow: 0 0 0 9px transparent; }
  }
  .lines {
    position: absolute;
    top: 0;
    left: 0;
    overflow: visible;
    pointer-events: none;
  }
</style>
