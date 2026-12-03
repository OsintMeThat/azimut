<script>
  /**
   * The plan under the photo: the ground seen from above, the eye at the bottom, the photo's centre
   * line straight up. Each clue is a ray at its bearing, widened by what the lens leaves unsure, or a
   * wedge for a thing off the frame; its dot slides along its own ray only and snaps to the band it is
   * let go in (near, mid, far). The rings are bands, evenly spaced, not a scale: the plan is a sketch.
   *
   * The clue picked is edited in the bar under the plan: its band, a measured distance, none that way,
   * sure (water only), and for a building or a field an outline drawn about its dot, for a road or water
   * a line drawn across the plan.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import KindPicker from './KindPicker.svelte';
  import {
    alongRay,
    BAND_RADIUS,
    bandAt,
    BANDS,
    canBeSure,
    clueAngles,
    clueDirection,
    clueRadius,
    kindOf,
    MAX_SHAPE_POINTS,
    MEASURED_MAX,
    planMetres,
    planPoint,
    PLAN_REACH,
    RINGS,
    roughDistance,
    shapeDrawn,
    sideOf,
    snapped,
    whereText,
  } from '../../lib/landmarks/clues.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
  } = $props();

  let field = $state();
  /** The plan's own size, the bar under it included: the kind picker opens inside it. */
  let outerWidth = $state(0);
  let outerHeight = $state(0);
  let width = $state(0);
  let height = $state(0);
  /** A dot in the hand: `{ id, radius }`. */
  let dragging = $state(null);
  /** A shape being drawn for a clue: `{ id, kind, points }`, in plan units. */
  let drawing = $state(null);
  let hover = $state(null);
  /** The kind picker, open to change the picked clue's kind. */
  let asking = $state(null);

  const eye = $derived({ x: width / 2, y: Math.max(40, height - 28) });
  const R = $derived(Math.max(30, Math.min((eye.y - 16) / PLAN_REACH, (width / 2 - 14) / PLAN_REACH)));
  const toPx = (p) => ({ x: eye.x + p.x * R, y: eye.y - p.y * R });
  const fromPx = (p) => ({ x: (p.x - eye.x) / R, y: (eye.y - p.y) / R });
  /** How far down the plan reaches behind the eye, plan units. */
  const behindRoom = $derived(Math.max(0.05, (height - eye.y - 10) / R));

  const fmt = (n) => n.toFixed(1);
  /** A wedge from the eye between two directions, out to `radius`. */
  function wedge(from, to, radius = PLAN_REACH) {
    const steps = Math.max(2, Math.ceil(Math.abs(to - from) / 3));
    const points = [toPx({ x: 0, y: 0 })];
    for (let i = 0; i <= steps; i += 1) points.push(toPx(planPoint(from + ((to - from) * i) / steps, radius)));
    return `M${points.map((p) => `${fmt(p.x)},${fmt(p.y)}`).join('L')}Z`;
  }
  const line = (points) => points.map((p) => `${fmt(p.x)},${fmt(p.y)}`).join(' ');

  const clues = $derived(
    search.clues.map((clue, index) => {
      const kind = kindOf(clue.kind);
      const direction = clueDirection(clue, search.fov);
      const side = clue.side ? sideOf(clue.side) : null;
      const span = side ? side.wedge : null;
      const slack = side ? 0 : clueAngles(clue.click?.u ?? 0.5, search.fov).slack;
      const behind = Math.abs(direction) > 100;
      // a dot measured past the plan's edge is drawn at it
      const radius = dragging?.id === clue.id ? dragging.radius : Math.min(PLAN_REACH, clueRadius(clue));
      const shown = behind ? Math.min(radius, behindRoom) : radius;
      return { clue, kind, n: index + 1, direction, span: span ?? [direction - slack, direction + slack], behind, radius, dot: toPx(planPoint(direction, shown)) };
    })
  );

  const focused = $derived(clues.find((one) => one.clue.id === search.focus) ?? null);
  const fovHalf = $derived({ min: Math.min(search.fov.min, 170) / 2, max: Math.min(search.fov.max, 170) / 2 });

  /** A shape on the plan, in pixels: an outline about its clue's dot, a line where it was drawn. */
  function shapePx(one, shape) {
    if (!shape?.points?.length) return [];
    if (shape.kind === 'polygon') {
      const centre = planPoint(one.direction, one.radius);
      return shape.points.map(([dx, dy]) => toPx({ x: centre.x + dx, y: centre.y + dy }));
    }
    return shape.points.map(([x, y]) => toPx({ x, y }));
  }

  // -- the hand ---------------------------------------------------------------------------

  function local(event) {
    const bounds = field.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  }

  function onPointerDown(event) {
    if (event.button > 0) return;
    const at = local(event);
    if (drawing) {
      event.preventDefault();
      addPoint(fromPx(at));
      return;
    }
    const target = event.target?.closest?.('[data-clue]');
    if (!target) return;
    const id = target.getAttribute('data-clue');
    search.setFocus(id);
    const one = clues.find((c) => c.clue.id === id);
    if (!target.hasAttribute('data-dot') || !one || one.behind) return;
    event.preventDefault();
    field.setPointerCapture?.(event.pointerId);
    dragging = { id, radius: one.radius, moved: false };
  }

  function onPointerMove(event) {
    const at = local(event);
    hover = drawing ? fromPx(at) : null;
    if (!dragging) return;
    const one = clues.find((c) => c.clue.id === dragging.id);
    if (!one) return;
    dragging = { ...dragging, radius: alongRay(fromPx(at), one.direction), moved: true };
  }

  function onPointerUp() {
    if (!dragging) return;
    const was = dragging;
    dragging = null;
    if (was.moved) search.updateClue(was.id, snapped(was.radius));
  }

  // -- drawing a shape ----------------------------------------------------------------------

  function startDrawing() {
    const one = focused;
    const shape = one?.kind?.shape;
    if (!shape) return;
    drawing = { id: one.clue.id, kind: shape, points: [] };
    field?.focus?.({ preventScroll: true });
  }

  function addPoint(p) {
    if (!drawing) return;
    const one = clues.find((c) => c.clue.id === drawing.id);
    if (!one) return;
    if (drawing.kind === 'polygon') {
      // a press on the first corner closes the outline
      const first = drawing.points[0];
      const centre = planPoint(one.direction, one.radius);
      if (first && drawing.points.length >= 3) {
        const a = toPx({ x: centre.x + first[0], y: centre.y + first[1] });
        const b = toPx(p);
        if (Math.hypot(a.x - b.x, a.y - b.y) < 9) return finishDrawing();
      }
      drawing = { ...drawing, points: [...drawing.points, [p.x - centre.x, p.y - centre.y]] };
    } else {
      drawing = { ...drawing, points: [...drawing.points, [p.x, p.y]] };
    }
    if (drawing.points.length >= MAX_SHAPE_POINTS) finishDrawing();
  }

  function finishDrawing() {
    const was = drawing;
    drawing = null;
    hover = null;
    if (!was) return;
    const round = (v) => Math.round(v * 1e4) / 1e4;
    const shape = { kind: was.kind, points: was.points.map(([x, y]) => [round(x), round(y)]) };
    if (shapeDrawn(shape)) search.updateClue(was.id, { shape });
  }

  function onKey(event) {
    if (event.target?.closest?.('input')) return;
    if (drawing && event.key === 'Enter') {
      event.preventDefault();
      finishDrawing();
    } else if (drawing && event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      drawing = null;
      hover = null;
    } else if (!drawing && (event.key === 'Delete' || event.key === 'Backspace') && search.focus) {
      event.preventDefault();
      search.removeClue(search.focus);
    }
  }

  // a clue gone or another picked lets the drawing go
  $effect(() => {
    if (drawing && search.focus !== drawing.id) {
      drawing = null;
      hover = null;
    }
  });

  // -- the bar ---------------------------------------------------------------------------------

  const measured = $derived(focused && Number.isFinite(focused.clue.distance_m) ? Math.round(focused.clue.distance_m) : '');

  function setMeasured(value) {
    if (!focused) return;
    const metres = Number(value);
    const distance = value === '' || !(metres > 0) ? null : Math.min(MEASURED_MAX, metres);
    search.updateClue(focused.clue.id, distance === null ? { distance_m: null } : { distance_m: distance, band: bandAt(distance) });
  }

  function changeKind(kind) {
    const one = focused;
    asking = null;
    if (!one) return;
    const keepsShape = kindOf(one.clue.kind)?.shape === kindOf(kind)?.shape;
    search.updateClue(one.clue.id, { kind, ...(keepsShape ? {} : { shape: null }), ...(canBeSure(kind) ? {} : { sure: false }) });
  }

  function askKind(event) {
    const bounds = event.currentTarget.closest('.lm-plan').getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    asking = { x: own.left - bounds.left - 14, y: own.top - bounds.top - 72 };
  }

  const drawLabel = (shape) => (shape === 'polygon' ? 'Outline' : 'Line');
  /** A ring's distance, round as it is: "300 m", "2 km". */
  const ringText = (metres) => (units !== 'metric' ? roughDistance(metres, units).replace('≈ ', '') : metres < 1000 ? `${metres} m` : `${metres / 1000} km`);
</script>

<div class="lm-plan dark-surface" role="group" aria-label="The plan: how far each clue stands" bind:clientWidth={outerWidth} bind:clientHeight={outerHeight}>
  <p class="lm-plan-say"><span class="lm-plan-name">Plan</span>A sketch, not to scale.</p>

  <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
  <div
    bind:this={field}
    class="lm-plan-field"
    class:drawing={Boolean(drawing)}
    bind:clientWidth={width}
    bind:clientHeight={height}
    tabindex="0"
    role="application"
    aria-label="The ground seen from above, the eye at the bottom"
    onpointerdown={onPointerDown}
    onpointermove={onPointerMove}
    onpointerup={onPointerUp}
    onpointerleave={() => (hover = null)}
    ondblclick={() => drawing && finishDrawing()}
    onkeydown={onKey}
  >
    {#if width > 0 && height > 0}
      <svg {width} {height} aria-hidden="true">
        <defs>
          <radialGradient id="lm-plan-glow" cx="50%" cy="100%" r="90%">
            <stop offset="0%" stop-color="rgba(255,255,255,0.06)" />
            <stop offset="100%" stop-color="rgba(255,255,255,0)" />
          </radialGradient>
        </defs>
        <rect class="lm-glow" {width} {height} fill="url(#lm-plan-glow)" />

        <!-- what the photo sees: the lens at both ends of its range -->
        <path class="lm-fov" d={wedge(-fovHalf.max, fovHalf.max, 1)} />
        <path class="lm-fov inner" d={wedge(-fovHalf.min, fovHalf.min, 1)} />
        {#each [-fovHalf.max, fovHalf.max] as edge (edge)}
          {@const end = toPx(planPoint(edge, 1))}
          <line class="lm-fov-edge" x1={eye.x} y1={eye.y} x2={end.x} y2={end.y} />
        {/each}

        <!-- the bands: rings, not a scale -->
        {#each RINGS as ring (ring.metres)}
          {@const at = toPx(planPoint(76, ring.radius))}
          <circle class="lm-ring" class:outer={ring.radius === 1} cx={eye.x} cy={eye.y} r={ring.radius * R} />
          <text class="lm-ring-say" x={at.x + 4} y={at.y - 3}>{ringText(ring.metres)}</text>
        {/each}
        {#each BANDS as band (band.id)}
          {@const at = toPx(planPoint(-76, BAND_RADIUS[band.id]))}
          <text class="lm-band-say" x={at.x} y={at.y - 3} text-anchor="middle">{band.label}</text>
        {/each}
        <line class="lm-horizon" x1="0" x2={width} y1={eye.y} y2={eye.y} />

        <!-- each clue: its wedge, its ray, its shape, its dot -->
        {#each clues as one (one.clue.id)}
          {@const on = one.clue.id === search.focus}
          {@const end = toPx(planPoint(one.direction, one.behind ? behindRoom : PLAN_REACH))}
          <g class="lm-clue" class:on class:none={one.clue.seen === false} style:--kind={one.kind?.colour}>
            <path class="lm-wedge" d={wedge(one.span[0], one.span[1], one.behind ? behindRoom : PLAN_REACH)} />
            <line class="lm-ray" x1={eye.x} y1={eye.y} x2={end.x} y2={end.y} />
            <line class="lm-ray-hit" data-clue={one.clue.id} x1={eye.x} y1={eye.y} x2={end.x} y2={end.y} />
            {#if one.clue.shape && drawing?.id !== one.clue.id}
              {@const pts = shapePx(one, one.clue.shape)}
              {#if one.clue.shape.kind === 'polygon'}
                <polygon class="lm-shape" data-clue={one.clue.id} points={line(pts)} />
              {:else}
                <polyline class="lm-shape line" data-clue={one.clue.id} points={line(pts)} />
              {/if}
            {/if}
            <g class="lm-dot" class:fixed={one.behind} data-clue={one.clue.id} data-dot="" transform="translate({fmt(one.dot.x)} {fmt(one.dot.y)})">
              {#if one.clue.sure}<circle class="lm-dot-sure" r={on ? 14.5 : 12.5} />{/if}
              <circle class="lm-dot-fill" r={on ? 10.5 : 8.5} />
              <text text-anchor="middle" dy="3.6">{one.n}</text>
            </g>
            {#if dragging?.id === one.clue.id}
              <text class="lm-dot-say" x={one.dot.x + 15} y={one.dot.y + 4}>{roughDistance(planMetres(dragging.radius), units)}</text>
            {:else if Number.isFinite(one.clue.distance_m)}
              <text class="lm-dot-say" x={one.dot.x + 14} y={one.dot.y + 4}>{roughDistance(one.clue.distance_m, units).replace('≈ ', '')}</text>
            {/if}
          </g>
        {/each}

        {#if drawing}
          {@const one = clues.find((c) => c.clue.id === drawing.id)}
          {#if one}
            {@const pts = shapePx(one, drawing)}
            {@const rubber = hover ? toPx(hover) : null}
            <g class="lm-drawing" style:--kind={one.kind?.colour}>
              {#if pts.length}
                <polyline points={line(rubber ? [...pts, rubber] : pts)} />
                {#each pts as p, index (index)}
                  <circle cx={p.x} cy={p.y} r={index === 0 && drawing.kind === 'polygon' ? 5 : 3} />
                {/each}
              {/if}
            </g>
          {/if}
        {/if}

        <g class="lm-eye" transform="translate({fmt(eye.x)} {fmt(eye.y)})">
          <path d="M0,-11 L5,-3 L-5,-3 Z" />
          <circle r="4.5" />
        </g>
      </svg>
    {/if}
    {#if !search.clues.length}
      <p class="lm-plan-empty">Each clue shows here, seen from above.</p>
    {/if}
  </div>

  {#if drawing}
    <div class="lm-plan-bar drawing" style:--kind={focused?.kind?.colour}>
      <span class="lm-plan-hint">
        {drawing.kind === 'polygon' ? 'Click its corners about the dot.' : 'Click along its line.'} Enter to finish, Esc to stop.
      </span>
      <span class="lm-gap"></span>
      <button type="button" class="btn btn-sm btn-primary" disabled={drawing.points.length < (drawing.kind === 'polygon' ? 3 : 2)} onclick={finishDrawing}>Done</button>
      <button type="button" class="btn btn-sm btn-ghost" onclick={() => (drawing = null)}>Cancel</button>
    </div>
  {:else if focused}
    {@const clue = focused.clue}
    {@const shape = focused.kind?.shape}
    <div class="lm-plan-bar" style:--kind={focused.kind?.colour}>
      <div class="lm-plan-row">
        <button type="button" class="lm-who" onclick={askKind} title="Change what it is" aria-label="Clue {focused.n}: {focused.kind?.label}, change what it is">
          <span class="lm-who-n">{focused.n}</span>
          <KindGlyph kind={clue.kind} size={14} />
          <span>{focused.kind?.label}</span>
          <Icon name="chevronDown" size={11} />
        </button>
        <span class="lm-where">{whereText(clue, search.fov)}</span>
        <span class="lm-gap"></span>
        <button type="button" class="lm-x" onclick={() => search.removeClue(clue.id)} title="Delete this clue (Delete)" aria-label="Delete clue {focused.n}">
          <Icon name="trash" size={13} />
        </button>
      </div>
      <div class="lm-plan-row">
        <div class="lm-pills" role="group" aria-label="How far it stands">
          {#each BANDS as band (band.id)}
            {@const on = !Number.isFinite(clue.distance_m) && clue.band === band.id}
            <button type="button" class:on aria-pressed={on} title={band.title} onclick={() => search.updateClue(clue.id, { band: band.id, distance_m: null })}>{band.label}</button>
          {/each}
        </div>
        <label class="lm-measured" title="A distance measured on a map or from a known size, in metres">
          <input
            class="input mono"
            type="number"
            min="1"
            max={MEASURED_MAX}
            step="10"
            placeholder="Measured"
            value={measured}
            onchange={(event) => setMeasured(event.currentTarget.value)}
            aria-label="Measured distance in metres"
          />
          <span>m</span>
        </label>
        <div class="lm-pills" role="group" aria-label="What it says">
          <button
            type="button"
            class:on={clue.seen === false}
            aria-pressed={clue.seen === false}
            title="Counts only where the map is complete"
            onclick={() => search.updateClue(clue.id, { seen: clue.seen === false })}>None that way</button
          >
          {#if canBeSure(clue.kind)}
            <button
              type="button"
              class:on={clue.sure}
              aria-pressed={clue.sure}
              title="Places with no water there are ruled out"
              onclick={() => search.updateClue(clue.id, { sure: !clue.sure })}>Sure</button
            >
          {/if}
        </div>
        {#if shape}
          <div class="lm-pills" role="group" aria-label={shape === 'polygon' ? 'Its outline' : 'Its line'}>
            <button type="button" title={shape === 'polygon' ? 'Draw its outline about the dot' : 'Draw its line across the plan'} onclick={startDrawing}>
              <Icon name={shape === 'polygon' ? 'polygon' : 'line'} size={12} />{clue.shape ? `Redraw` : drawLabel(shape)}
            </button>
            {#if clue.shape}
              <button type="button" title="Take the {shape === 'polygon' ? 'outline' : 'line'} away" aria-label="Take the {shape === 'polygon' ? 'outline' : 'line'} away" onclick={() => search.updateClue(clue.id, { shape: null })}>
                <Icon name="x" size={11} />
              </button>
            {/if}
          </div>
        {/if}
      </div>
    </div>
  {:else if search.clues.length}
    <div class="lm-plan-bar quiet">
      <span class="lm-plan-hint">Pick a clue to say how far it stands.</span>
    </div>
  {/if}

  {#if asking && focused}
    <KindPicker x={asking.x} y={asking.y} width={outerWidth} height={outerHeight} heading="What is it?" current={focused.clue.kind} onpick={changeKind} onclose={() => (asking = null)} />
  {/if}
</div>

<style>
  .lm-plan {
    position: relative;
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-height: 0;
    background: #0d1014;
    color: var(--text-1);
  }
  .lm-plan-say {
    position: absolute;
    top: 9px;
    left: 12px;
    z-index: 2;
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin: 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
    pointer-events: none;
  }
  .lm-plan-name {
    color: var(--text-2);
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.06em;
    text-transform: uppercase;
  }
  .lm-plan-field {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: hidden;
    outline: none;
    touch-action: none;
    user-select: none;
  }
  .lm-plan-field:focus-visible {
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lm-plan-field.drawing {
    cursor: crosshair;
  }
  .lm-plan-field svg {
    position: absolute;
    inset: 0;
  }
  .lm-fov {
    fill: rgba(255, 255, 255, 0.028);
  }
  .lm-fov.inner {
    fill: rgba(255, 255, 255, 0.035);
  }
  .lm-fov-edge {
    stroke: rgba(255, 255, 255, 0.14);
    stroke-width: 1;
  }
  .lm-ring {
    fill: none;
    stroke: rgba(255, 255, 255, 0.1);
    stroke-width: 1;
    stroke-dasharray: 2 4;
  }
  .lm-ring.outer {
    stroke: rgba(255, 255, 255, 0.16);
    stroke-dasharray: none;
  }
  .lm-ring-say {
    fill: rgba(255, 255, 255, 0.42);
    font-family: var(--font-mono);
    font-size: 10px;
  }
  .lm-band-say {
    fill: rgba(255, 255, 255, 0.3);
    font-size: 9.5px;
    font-weight: 600;
    letter-spacing: 0.08em;
    text-transform: uppercase;
  }
  .lm-horizon {
    stroke: rgba(255, 255, 255, 0.08);
    stroke-width: 1;
  }
  .lm-wedge {
    fill: var(--kind);
    opacity: 0.07;
    transition: opacity var(--motion-hover) var(--ease);
  }
  .lm-clue.on .lm-wedge {
    opacity: 0.16;
  }
  .lm-ray {
    stroke: var(--kind);
    stroke-width: 1.25;
    opacity: 0.5;
  }
  .lm-clue.on .lm-ray {
    stroke-width: 2;
    opacity: 0.95;
  }
  .lm-clue.none .lm-ray {
    stroke-dasharray: 4 4;
  }
  .lm-ray-hit {
    stroke: transparent;
    stroke-width: 12;
    cursor: pointer;
  }
  .lm-shape {
    fill: var(--kind);
    fill-opacity: 0.16;
    stroke: var(--kind);
    stroke-width: 1.5;
    stroke-linejoin: round;
    cursor: pointer;
  }
  .lm-shape.line {
    fill: none;
    stroke-width: 2.5;
    stroke-linecap: round;
  }
  .lm-clue:not(.on) .lm-shape {
    opacity: 0.6;
  }
  .lm-dot {
    cursor: grab;
  }
  .lm-dot.fixed {
    cursor: pointer;
  }
  .lm-dot-fill {
    fill: var(--kind);
    stroke: #0d1014;
    stroke-width: 2;
  }
  .lm-clue.on .lm-dot-fill {
    stroke: #fff;
  }
  .lm-clue.none .lm-dot-fill {
    fill: #0d1014;
    stroke: var(--kind);
    stroke-dasharray: 3 2;
  }
  .lm-dot text {
    fill: #111;
    font-size: 10.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .lm-clue.none .lm-dot text {
    fill: var(--kind);
  }
  /* said sure: a second ring */
  .lm-dot-sure {
    fill: none;
    stroke: var(--kind);
    stroke-width: 1.5;
  }
  .lm-dot-say {
    fill: var(--text-1);
    font-family: var(--font-mono);
    font-size: 10.5px;
    paint-order: stroke;
    stroke: #0d1014;
    stroke-width: 3px;
    pointer-events: none;
  }
  .lm-drawing polyline {
    fill: none;
    stroke: var(--kind);
    stroke-width: 2;
    stroke-dasharray: 5 4;
  }
  .lm-drawing circle {
    fill: var(--kind);
    stroke: #0d1014;
    stroke-width: 1.5;
  }
  .lm-eye path {
    fill: rgba(255, 255, 255, 0.85);
  }
  .lm-eye circle {
    fill: #fff;
    stroke: #0d1014;
    stroke-width: 2;
  }
  .lm-plan-empty {
    position: absolute;
    left: 50%;
    top: 46%;
    margin: 0;
    transform: translate(-50%, -50%);
    color: var(--text-3);
    font-size: var(--fs-sm);
    white-space: nowrap;
    pointer-events: none;
  }
  .lm-plan-bar {
    display: flex;
    flex-direction: column;
    gap: 7px;
    padding: 8px 10px 9px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
    box-shadow: inset 3px 0 0 var(--kind, transparent);
  }
  .lm-plan-bar.drawing,
  .lm-plan-bar.quiet {
    flex-direction: row;
    align-items: center;
    gap: 6px;
  }
  .lm-plan-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 10px;
    min-width: 0;
  }
  .lm-plan-hint {
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-plan-bar.quiet .lm-plan-hint {
    color: var(--text-3);
  }
  .lm-gap {
    flex: 1;
  }
  .lm-who {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    height: 26px;
    padding: 0 8px 0 3px;
    border: 1px solid var(--border);
    border-radius: 999px;
    background: transparent;
    color: var(--kind);
    font: inherit;
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .lm-who:hover {
    border-color: color-mix(in srgb, var(--kind) 50%, var(--border));
  }
  .lm-who span:not(.lm-who-n) {
    color: var(--text-1);
    font-weight: 600;
  }
  .lm-who :global(svg[data-icon]) {
    color: var(--text-2);
  }
  .lm-who-n {
    display: grid;
    place-items: center;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--kind);
    color: #111;
    font-size: 11px;
    font-weight: 700;
  }
  .lm-where {
    color: var(--text-2);
    font-size: var(--fs-xs);
    white-space: nowrap;
  }
  .lm-x {
    display: grid;
    place-items: center;
    width: 26px;
    height: 26px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    cursor: pointer;
  }
  .lm-x:hover {
    color: var(--danger);
    background: var(--danger-soft);
  }
  .lm-pills {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .lm-pills button {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 26px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: 13px;
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      border-color var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-pills button:hover {
    color: var(--text-1);
    border-color: var(--border-strong);
  }
  .lm-pills button.on {
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .lm-measured {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .lm-measured input {
    width: 92px;
    height: 26px;
    padding: 2px 8px;
    font-size: var(--fs-xs);
  }
</style>
