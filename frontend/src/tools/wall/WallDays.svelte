<script>
  /**
   * The bar of days at the foot of the wall: when things changed, and the day the wall is read at.
   *
   * Dragged, played, typed or stepped from one change to the next, it moves the three readings
   * alike. Nothing is written while the hand is on it (`peekDay`); the day it is left on is the
   * wall's own, and its right end is today. A month or a year typed is read on its last day, and
   * says so. Tinted while the day is another than today: what was true then is never taken for
   * now. A reading with nothing dated has no bar, and no foot either once it is read today.
   */
  import { onDestroy, untrack } from 'svelte';
  import DateField from '../../components/DateField.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import Icon from '../../components/Icon.svelte';
  import { dayText, isCoarse, many, spanOf as periodOf } from '../../lib/wall/cardFacts.js';
  import { isoOf, today } from '../../lib/wall/day.js';
  import { formatTemporalValue } from '../../lib/timeline.js';
  import { around, changesOf, marksOf, spanOf, stepsOf, ticksOf } from '../../lib/wall/days.js';

  let { wall } = $props();

  // -- what is dated ---------------------------------------------------------------------------

  /** What decides which changes are told: the reading, its forces, its family, its cards. */
  const spec = $derived.by(() => {
    const { orbat, family, people } = wall.state.spec;
    return { orbat: $state.snapshot(orbat), family: $state.snapshot(family), people: { cards: Object.fromEntries(Object.keys(people.cards).map((id) => [id, true])) } };
  });
  const changes = $derived(changesOf(wall.facts, spec, wall.state.spec.view));
  const now = today();
  const span = $derived(changes.length ? spanOf(changes, now) : null);
  const steps = $derived(stepsOf(changes));
  const day = $derived(wall.day);
  const onToday = $derived(wall.state.peek === null && !wall.state.spec.day);

  let width = $state(0);
  const at = (value) => (span ? Math.max(0, Math.min(1, (value - span.from) / (span.to - span.from))) * width : 0);
  const marks = $derived(span && width ? marksOf(changes, span, width) : []);
  const ticks = $derived(span && width ? ticksOf(span, width) : []);
  const beside = $derived(around(steps, day));
  /** The words over the bar: what changed that day, else the last change before it. */
  const here = $derived(changes.filter((change) => change.day === day));
  const before = $derived(changes.filter((change) => change.day < day).at(-1) ?? null);
  const titleOf = (mark) => {
    const lines = mark.changes.slice(0, 6).map((change) => `${change.on}: ${change.text}`);
    return [...lines, mark.changes.length > 6 && `and ${many(mark.changes.length - 6, 'more', 'more')}`].filter(Boolean).join('\n');
  };
  const kindOf = (mark) => {
    const kinds = new Set(mark.changes.map((change) => change.kind));
    return kinds.has('tie') ? 'tie' : kinds.has('birth') ? 'birth' : kinds.has('death') ? 'death' : kinds.has('loss') ? 'loss' : 'count';
  };

  // -- going to a day ----------------------------------------------------------------------------

  /** The right end of the bar is today, whatever day it stands for. */
  const dayAt = (x) => (span ? Math.round(span.from + (Math.max(0, Math.min(width, x)) / width) * (span.to - span.from)) : now);
  const go = (value) => {
    stop();
    asked = null;
    wall.setDay(value === null || (span && value >= span.to) || value === now ? null : value);
  };
  /** What was typed and the day it was read as, so that "2016" stays "2016" in the field. */
  let asked = $state.raw(null);
  function typed(raw) {
    if (!raw) return go(null);
    const [first, last] = periodOf(raw);
    stop();
    const then = first <= now && now <= last ? null : last;
    asked = { raw, day: then ?? now, wall: wall.state.name };
    wall.setDay(then);
  }
  const kept = $derived(asked && asked.day === day && asked.wall === wall.state.name ? asked.raw : null);
  const reading = $derived.by(() => {
    if (onToday) return 'Today';
    if (kept && isCoarse(kept)) return `At the end of ${formatTemporalValue(kept).label}`;
    return `${here.length ? many(here.length, 'change') : 'No change'} that day`;
  });

  let track = $state();
  let dragging = $state(false);
  const SNAP = 6;
  function drag(event) {
    if (event.button !== 0) return;
    event.preventDefault();
    stop();
    dragging = true;
    const left = track.getBoundingClientRect().left;
    let x = event.clientX - left;
    let frame = 0;
    const show = () => {
      frame = 0;
      const near = changes.reduce((best, change) => (Math.abs(at(change.day) - x) < Math.abs(at(best.day) - x) ? change : best), changes[0]);
      wall.peekDay(Math.abs(at(near.day) - x) <= SNAP ? near.day : dayAt(x));
    };
    const move = (e) => {
      x = e.clientX - left;
      frame ||= requestAnimationFrame(show);
    };
    const end = () => {
      cancelAnimationFrame(frame);
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', end);
      window.removeEventListener('pointercancel', end);
      show();
      cancelAnimationFrame(frame);
      dragging = false;
      go(x >= width - 2 ? null : wall.state.peek);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
    show();
    track.querySelector('[role="slider"]')?.focus({ preventScroll: true });
  }
  const MOVES = { ArrowLeft: -1, ArrowDown: -1, ArrowRight: 1, ArrowUp: 1, PageDown: -30, PageUp: 30 };
  function key(event) {
    if (event.key === 'Home') go(span.from);
    else if (event.key === 'End') go(null);
    else if (MOVES[event.key]) go(Math.max(span.from, Math.min(span.to, day) + MOVES[event.key]));
    else return;
    event.preventDefault();
    event.stopPropagation();
  }

  // -- playing it --------------------------------------------------------------------------------

  let playing = $state(false);
  let frame = 0;
  let timer = 0;
  /** The whole bar in this long, a breath on each change besides. */
  const WHOLE = 16000;
  const calm = () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false;
  function stop() {
    cancelAnimationFrame(frame);
    clearTimeout(timer);
    playing = false;
  }
  function pause() {
    stop();
    go(wall.state.peek ?? (onToday ? null : day));
  }
  function play() {
    const rest = steps.filter((step) => step > day);
    // from its end it starts again
    let from = onToday || !rest.length ? span.from : day;
    const left = steps.filter((step) => step > from);
    const hold = Math.max(0.35, Math.min(1.3, 9 / Math.max(1, left.length))) * 1000;
    playing = true;
    wall.peekDay(from);
    const over = () => { stop(); go(null); };
    if (calm()) {
      const jump = () => {
        const next = left.shift();
        if (next === undefined) return over();
        wall.peekDay(next);
        timer = setTimeout(jump, 1300);
      };
      timer = setTimeout(jump, 600);
      return;
    }
    const perDay = WHOLE / (span.to - span.from);
    let last = performance.now();
    let held = 0;
    const tick = (time) => {
      const passed = Math.min(64, time - last);
      last = time;
      if (held > 0) held -= passed;
      else {
        from += passed / perDay;
        if (left.length && from >= left[0]) {
          from = left.shift();
          held = hold;
        }
        if (from >= span.to) return over();
        if (Math.floor(from) !== wall.state.peek) wall.peekDay(Math.floor(from));
      }
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
  }
  // a wall changed under the bar, or left, lets go of it
  $effect(() => {
    void wall.state.name;
    void wall.state.spec.view;
    return () => untrack(() => {
      if (!playing) return;
      stop();
      wall.peekDay(null);
    });
  });
  onDestroy(() => {
    if (wall.state.peek !== null) wall.peekDay(null);
    stop();
  });

  // -- what a change names -------------------------------------------------------------------------

  let more = $state.raw(null);
  function pick(change) {
    more = null;
    if (playing) pause();
    if (change.statement) wall.pick('statement', change.statement);
    else wall.pick('entity', change.subject);
  }
</script>

{#if span || !onToday}
  <section class="days" class:then={!onToday} aria-label="Days" data-guide="wall.days">
    {#if span}
    <button type="button" class="play" title={playing ? 'Pause' : 'Play the days'} aria-label={playing ? 'Pause' : 'Play the days'} onclick={() => (playing ? pause() : play())}><Icon name={playing ? 'pause' : 'play'} size={16} /></button>
    <div class="steps">
      <button type="button" title="The change before" aria-label="The change before" disabled={beside.before === null} onclick={() => go(beside.before)}><Icon name="chevronLeft" size={16} /></button>
      <button type="button" title="The change after" aria-label="The change after" disabled={beside.after === null} onclick={() => go(beside.after)}><Icon name="chevronRight" size={16} /></button>
    </div>
    {/if}
    <div class="when">
      <DateField value={kept ?? isoOf(day)} day="period" calendar reading={false} label="Day the wall is read at" onchange={typed} />
      <small>{reading}</small>
    </div>
    <div class="middle">
      <p class="said" aria-live={playing || dragging ? 'off' : 'polite'}>
        {#if here.length}
          {#each here.slice(0, 2) as change (change.text)}<button type="button" class="told" dir="auto" onclick={() => pick(change)}>{#if change.loose}<span class="loose">{change.on}</span>{/if}<bdi>{change.text}</bdi></button>{/each}
          {#if here.length > 2}<button type="button" class="told rest" onclick={(event) => (more = event.currentTarget)}>+{here.length - 2}</button>{/if}
        {:else if before}
          <button type="button" class="told last" title="Go to that day" onclick={() => go(before.day)}><span>{before.on}</span><bdi>{before.text}</bdi></button>
        {:else}
          <span class="none">{span ? `Nothing dated before ${changes[0].on}` : 'Nothing dated here'}</span>
        {/if}
      </p>
      {#if span}
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div class="track" class:dragging bind:this={track} bind:clientWidth={width} onpointerdown={drag}>
        <span class="rail"><i style:width="{at(day)}px"></i></span>
        {#each ticks as tick (tick.day)}<span class="tick" class:strong={tick.strong} style:left="{at(tick.day)}px">{tick.label}</span>{/each}
        {#each marks as mark (mark.day)}
          <button type="button" class="mark {kindOf(mark)}" class:past={mark.day <= day} class:now={mark.changes.some((change) => change.day === day)} tabindex="-1" style:left="{mark.x}px" title={titleOf(mark)}
            aria-label="{mark.changes[0].on}: {mark.changes[0].text}{mark.changes.length > 1 ? `, and ${mark.changes.length - 1} more` : ''}" onclick={() => go(mark.day)}></button>
        {/each}
        <span class="handle" role="slider" tabindex="0" style:left="{at(day)}px" aria-label="Day" aria-valuemin={span.from} aria-valuemax={span.to} aria-valuenow={Math.min(span.to, Math.max(span.from, day))}
          aria-valuetext={[onToday ? 'Today' : dayText(day), ...here.map((change) => change.text)].join('. ')} onkeydown={key}></span>
      </div>
      {/if}
    </div>
    <button type="button" class="back" class:idle={onToday} disabled={onToday} onclick={() => go(null)}>Back to today</button>
  </section>
{/if}

{#if more && here.length > 2}
  <FloatingMenu anchor={more} width={340} label="Changes of {dayText(day)}" onclose={() => (more = null)}>
    {#each here.slice(2) as change (change.text)}<button type="button" class="fm-item" role="menuitem" onclick={() => pick(change)}><bdi>{change.text}</bdi></button>{/each}
  </FloatingMenu>
{/if}

<style>
  .days {
    display: flex;
    flex: none;
    align-items: stretch;
    height: 78px;
    /* the corner is Scout's: its bubble rests there, and would cover the last days */
    padding-right: 80px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
  }
  .days.then {
    border-top-color: color-mix(in srgb, var(--accent) 55%, var(--border));
    background: color-mix(in srgb, var(--accent) 12%, var(--bg-1));
  }
  .then small { color: var(--text-1); font-weight: 550; }
  .play {
    display: grid;
    flex: none;
    place-items: center;
    width: 38px;
    height: 38px;
    margin: auto 4px auto 14px;
    border-radius: 50%;
    background: var(--accent);
    color: var(--accent-text);
    cursor: pointer;
  }
  .play:hover { background: var(--accent-hover); }
  .when {
    display: grid;
    flex: none;
    align-content: center;
    gap: 3px;
    width: 160px;
    padding: 0 8px;
  }
  /* what it could not read is said in the place of what it reads */
  .when:has(:global(input[aria-invalid='true'])) small { display: none; }
  small { padding-left: 2px; color: var(--text-2); font-size: var(--fs-xs); }
  .middle { display: flex; flex: 1; flex-direction: column; min-width: 0; padding: 0 10px 0 8px; }
  .said {
    display: flex;
    flex: none;
    align-items: center;
    gap: 14px;
    height: 28px;
    margin: 0;
    overflow: hidden;
    font-size: var(--fs-sm);
  }
  .told {
    min-width: 0;
    overflow: hidden;
    color: var(--text-1);
    font-size: inherit;
    font-weight: 550;
    text-overflow: ellipsis;
    white-space: nowrap;
    cursor: pointer;
  }
  .told:hover { text-decoration: underline; text-underline-offset: 3px; }
  .rest { flex: none; color: var(--text-2); }
  .loose { color: var(--text-3); font-weight: 400; }
  .last { color: var(--text-3); font-weight: 400; }
  .last span,
  .loose { margin-right: 8px; font-variant-numeric: tabular-nums; }
  .none { color: var(--text-3); }
  .track { position: relative; flex: 1; cursor: ew-resize; touch-action: none; }
  .rail {
    position: absolute;
    top: 11px;
    right: 0;
    left: 0;
    height: 3px;
    border-radius: 2px;
    background: var(--bg-3);
    pointer-events: none;
  }
  .rail i { display: block; height: 100%; border-radius: 2px; background: color-mix(in srgb, var(--accent) 55%, var(--bg-3)); }
  .tick {
    position: absolute;
    top: 28px;
    color: var(--text-3);
    font-size: 10.5px;
    white-space: nowrap;
    transform: translateX(-50%);
    pointer-events: none;
  }
  .tick.strong { color: var(--text-2); font-weight: 600; }
  .mark {
    position: absolute;
    top: 7px;
    width: 11px;
    height: 11px;
    margin-left: -5.5px;
    border: 2px solid var(--bg-1);
    border-radius: 50%;
    background: var(--text-3);
    cursor: pointer;
    transition: transform var(--motion-hover) var(--ease);
  }
  /* the hand needs more than the eye */
  .mark::after { position: absolute; inset: -7px -3px; content: ''; }
  .mark:hover { z-index: 2; transform: scale(1.35); }
  .mark.past { background: var(--text-1); }
  .mark.loss,
  .mark.death { background: color-mix(in srgb, var(--danger) 55%, var(--bg-3)); }
  .mark.loss.past,
  .mark.death.past { background: var(--danger); }
  .mark.count { width: 9px; height: 9px; margin: 1px 0 0 -4.5px; background: var(--text-3); }
  .mark.birth.past { background: var(--ok); }
  .mark.now { z-index: 2; box-shadow: 0 0 0 2px var(--accent); }
  .handle {
    position: absolute;
    z-index: 3;
    top: 0;
    width: 0;
    height: 25px;
    outline: none;
    pointer-events: none;
  }
  .handle::before {
    position: absolute;
    top: 0;
    left: -1px;
    width: 2px;
    height: 25px;
    border-radius: 1px;
    background: var(--accent);
    content: '';
  }
  .handle::after {
    position: absolute;
    top: -3px;
    left: -5px;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--accent);
    box-shadow: 0 0 0 2px var(--bg-1);
    content: '';
  }
  .handle:focus-visible::after { box-shadow: 0 0 0 2px var(--bg-1), 0 0 0 4px var(--accent); }
  .steps { display: flex; flex: none; align-items: center; }
  .steps button { display: grid; place-items: center; width: 28px; height: 30px; border-radius: var(--r-md); color: var(--text-2); cursor: pointer; }
  .steps button:hover:not(:disabled) { background: var(--bg-3); color: var(--text-1); }
  .steps button:disabled { color: var(--text-3); opacity: 0.55; cursor: default; }
  .back {
    flex: none;
    height: 30px;
    margin: auto 0;
    padding: 0 12px;
    border: 1px solid color-mix(in srgb, var(--accent) 60%, transparent);
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--accent) 16%, var(--bg-1));
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
    white-space: nowrap;
    cursor: pointer;
  }
  .back:hover { background: color-mix(in srgb, var(--accent) 30%, var(--bg-1)); }
  /* its place is kept: the track never changes width under the hand that leaves today */
  .back.idle { visibility: hidden; }
</style>
