<script>
  /**
   * From above, the plan's place: the traced layout laid flat, live, as the search will read it
   * (`lib/landmarks/above/`): straight down the frame as it is, oblique its far side opened out by the
   * tilt. No eye and no rings: the layout seen from straight above, its scale bar saying the metres the
   * search will try, a north arrow when the turn is known. A press on a traced thing picks it.
   *
   * Under it, what is said of the frame: how the camera looked (straight down, or oblique with its tilt
   * or the horizon drawn), the lens, the drone's height or a scale typed, the way the frame's top faced;
   * then the thing picked: its kind, its width on the ground for a line, its tidying, delete.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import KindPicker from './KindPicker.svelte';
  import { kindOf } from '../../lib/landmarks/clues.js';
  import { elementJson, elementText, kindsFor, VIEWS } from '../../lib/landmarks/draw.js';
  import { fitPreview, widthRho } from '../../lib/landmarks/above/pattern.js';
  import { groundQuad } from '../../lib/landmarks/above/rectify.js';
  import { rangeText } from '../../lib/landmarks/sketch/edit.js';

  let {
    /** The search (state.svelte.js). */
    search,
    units = 'metric',
    /** Asked to swap the preview with the photo, and whether it stands in the photo's place. */
    onswap = null,
    swapped = false,
  } = $props();

  let width = $state(0);
  let height = $state(0);
  let outerWidth = $state(0);
  let outerHeight = $state(0);
  let asking = $state(null);

  const read = $derived(search.aboveRead);
  const above = $derived(search.above);
  const fit = $derived(read.laid && width > 0 && height > 0 ? fitPreview(read.laid, { width, height }, 34) : null);
  const toPx = ([x, y]) => ({ x: fit.x0 + x * fit.scale, y: fit.y0 - y * fit.scale });
  const path = (pts) => pts.map((p) => `${p.x.toFixed(1)},${p.y.toFixed(1)}`).join(' ');
  /** The frame's footprint on the ground, faint. */
  const quad = $derived(read.cam && fit ? groundQuad(read.cam).quad.map(toPx) : null);
  const index = $derived(new Map(search.items.map((one, i) => [one.id, i + 1])));
  const shown = $derived(
    (read.laid?.elements ?? []).map((laidOut) => {
      const element = search.items.find((one) => one.id === laidOut.id);
      const rho = element && read.cam ? widthRho(read.cam, elementJson(element)) : null;
      return { ...laidOut, n: index.get(laidOut.id), colour: kindOf(laidOut.kind)?.colour, band: rho && fit ? rho * fit.scale : 0, pieces: laidOut.pieces.map((piece) => piece.map(toPx)) };
    })
  );

  /** The scale bar: a round number of pixels, and the metres it spans at both ends of the scale searched. */
  const BAR_PX = 80;
  const bar = $derived(read.scale && fit ? rangeText((BAR_PX / fit.scale) * read.scale.low, (BAR_PX / fit.scale) * read.scale.high, units) : '');

  const picked = $derived(search.items.find((one) => one.id === search.focus) ?? null);

  const number = (value) => (value === '' || value === null || value === undefined || !Number.isFinite(Number(value)) ? null : Number(value));
  const tilt = $derived(above.tilt_deg ?? 30);

  function setRange(key, which, value) {
    const now = key === 'scale' ? [above.scale?.metres_per_px_min ?? null, above.scale?.metres_per_px_max ?? null] : (above.height_m ?? [null, null]);
    const next = [...now];
    next[which] = number(value);
    if (next[0] === null && next[1] === null) return void search.setAbove({ [key]: null });
    const [a, b] = [next[0] ?? next[1], next[1] ?? next[0]];
    search.setAbove(key === 'scale' ? { scale: { metres_per_px_min: a, metres_per_px_max: b } } : { height_m: [a, b] });
  }

  function setTurn(key, value) {
    const said = number(value);
    if (key === 'deg' && said === null) return void search.setAbove({ turn: null });
    const now = above.turn ?? { deg: 0, give_deg: 10 };
    search.setAbove({ turn: { ...now, [key]: said ?? now[key] } });
  }

  function askKind(event) {
    const bounds = event.currentTarget.closest('.ap').getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    asking = { x: own.left - bounds.left - 14, y: own.top - bounds.top - 72 };
  }

  function onPick(event) {
    const hit = event.target?.closest?.('[data-element]');
    search.setFocus(hit ? hit.getAttribute('data-element') : null);
  }
</script>

<div class="ap dark-surface" role="group" aria-label="The layout seen from straight above" bind:clientWidth={outerWidth} bind:clientHeight={outerHeight}>
  <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
  <div class="ap-field" bind:clientWidth={width} bind:clientHeight={height} onclick={onPick}>
    {#if fit && width > 0}
      <svg {width} {height} aria-hidden="true">
        {#if quad}<polygon class="ap-quad" points={path(quad)} />{/if}
        {#each shown as one (one.id)}
          {@const on = one.id === search.focus}
          <g class="ap-el" class:on style:--kind={one.colour}>
            {#each one.pieces as piece, i (i)}
              {#if one.shape === 'polygon'}
                <polygon class="ap-shape fill" data-element={one.id} points={path(piece)} />
              {:else}
                {#if one.band > 2}<polyline class="ap-band" points={path(piece)} stroke-width={one.band} />{/if}
                <polyline class="ap-shape" points={path(piece)} />
                <polyline class="ap-hit" data-element={one.id} points={path(piece)} />
              {/if}
            {/each}
            {#if one.pieces[0]?.length}
              {@const at = one.pieces[0][Math.floor((one.pieces[0].length - 1) / 2)]}
              <g class="ap-badge" data-element={one.id} transform="translate({at.x.toFixed(1)} {at.y.toFixed(1)})">
                <circle r={on ? 9 : 7.5} />
                <text text-anchor="middle" dy="3.4">{one.n}</text>
              </g>
            {/if}
          </g>
        {/each}
      </svg>
    {/if}

    {#if above.turn}
      <div class="ap-north" title="North, from the way the frame's top faced" aria-label="North">
        <svg width="26" height="26" viewBox="-13 -13 26 26" aria-hidden="true">
          <g transform="rotate({-above.turn.deg})">
            <path d="M0,-10 L4,3 L0,0.5 L-4,3 Z" />
          </g>
        </svg>
        <span>N</span>
      </div>
    {/if}
    {#if onswap}
      <button type="button" class="ap-swap" onclick={onswap} title={swapped ? 'Put the photo back on top' : 'Put the layout on top'} aria-label={swapped ? 'Put the photo back on top' : 'Put the layout on top'}
        ><Icon name="swap" size={13} /></button
      >
    {/if}

    {#if !search.items.length}
      <p class="ap-empty">Seen from above, the frame is a map: trace its roads and houses.</p>
    {:else if read.error}
      <p class="ap-say bad" role="status">{read.error}</p>
    {:else if bar}
      <div class="ap-scale" title="What the search tries, from the smallest scale to the largest">
        <span class="ap-scale-bar" style:width="{BAR_PX}px"></span>
        <span>{bar}</span>
      </div>
    {/if}
  </div>

  <div class="ap-bar">
    {#if search.aboveSaid}<p class="ap-said">{search.aboveSaid}</p>{/if}
    {#if read.scale?.says?.length && !read.error}<p class="ap-note">{read.scale.says.join(' ')}</p>{/if}
    <div class="ap-row">
      <div class="ap-seg" role="group" aria-label="How the camera looked">
        {#each VIEWS as view (view.id)}
          <button type="button" class:on={above.view === view.id} aria-pressed={above.view === view.id} title={view.title} onclick={() => search.setAbove(view.id === 'oblique' && above.tilt_deg === null && !above.horizon ? { view: 'oblique', tilt_deg: tilt } : { view: view.id })}>{view.label}</button>
        {/each}
      </div>
      {#if above.view === 'oblique'}
        {#if above.horizon}
          <span class="ap-field-say" title="The tilt is read from the horizon drawn on the frame">Tilt from the horizon</span>
          <button type="button" class="ap-x" title="Let the horizon go: the tilt it gave stays" aria-label="Let the horizon go" onclick={() => search.setHorizon(null)}><Icon name="x" size={11} /></button>
        {:else}
          <label class="ap-tilt" title="How far from straight down the camera looked">
            <span>Tilt</span>
            <input
              type="range"
              min="0"
              max="80"
              step="1"
              value={tilt}
              onpointerdown={() => search.beginGesture()}
              onpointerup={() => search.endGesture()}
              oninput={(event) => search.setAbove({ tilt_deg: Number(event.currentTarget.value) })}
              onchange={() => search.endGesture()}
              aria-label="Tilt from straight down in degrees"
            />
            <span class="mono">{Math.round(tilt)}°</span>
          </label>
        {/if}
      {/if}
    </div>
    <div class="ap-row">
      <label class="ap-in" title="The lens's width, degrees across the frame: none said, a drone's usual 70°">
        <span>Lens</span>
        <input class="input mono" type="number" min="5" max="150" step="1" placeholder="70" value={above.lens?.hfov_deg ?? ''} onchange={(event) => search.setAbove({ lens: number(event.currentTarget.value) ? { hfov_deg: number(event.currentTarget.value) } : null })} aria-label="Lens width in degrees" />°
      </label>
      <span class="ap-in" title="The drone's height over the ground, a range">
        <span>Height</span>
        <input class="input mono" type="number" min="1" step="5" placeholder="min" value={above.height_m?.[0] ?? ''} onchange={(event) => setRange('height_m', 0, event.currentTarget.value)} aria-label="Lowest height in metres" />–<input
          class="input mono"
          type="number"
          min="1"
          step="5"
          placeholder="max"
          value={above.height_m?.[1] ?? ''}
          onchange={(event) => setRange('height_m', 1, event.currentTarget.value)}
          aria-label="Highest height in metres"
        />m
      </span>
      <span class="ap-in" title="Or the metres a pixel spans at the frame's middle, a range">
        <span>or</span>
        <input class="input mono" type="number" min="0.005" step="0.01" placeholder="min" value={above.scale?.metres_per_px_min ?? ''} onchange={(event) => setRange('scale', 0, event.currentTarget.value)} aria-label="Fewest metres per pixel" />–<input
          class="input mono"
          type="number"
          min="0.005"
          step="0.01"
          placeholder="max"
          value={above.scale?.metres_per_px_max ?? ''}
          onchange={(event) => setRange('scale', 1, event.currentTarget.value)}
          aria-label="Most metres per pixel"
        />m/px
      </span>
      <span class="ap-in" title="The compass way the frame's top faced, give or take">
        <span>Facing</span>
        <input class="input mono" type="number" min="0" max="359" step="1" placeholder="any" value={above.turn?.deg ?? ''} onchange={(event) => setTurn('deg', event.currentTarget.value)} aria-label="Facing in degrees" />°
        {#if above.turn}±<input class="input mono" type="number" min="0" max="180" step="1" value={above.turn.give_deg} onchange={(event) => setTurn('give_deg', event.currentTarget.value)} aria-label="Facing give in degrees" />°{/if}
      </span>
    </div>

    {#if picked}
      {@const kind = kindOf(picked.kind)}
      <div class="ap-row ap-picked" style:--kind={kind?.colour}>
        <button type="button" class="ap-who" onclick={askKind} title="Change what it is" aria-label="Element {index.get(picked.id)}: {kind?.label}, change what it is">
          <span class="ap-n">{index.get(picked.id)}</span>
          <KindGlyph kind={picked.kind} size={14} />
          <span>{kind?.label}</span>
          <Icon name="chevronDown" size={11} />
        </button>
        <span class="ap-where">{elementText(picked)}</span>
        {#if picked.form === 'line'}
          <label class="ap-in" title="What it measures across on the ground, if known">
            <input class="input mono" type="number" min="0.5" max="200" step="0.5" placeholder="?" value={picked.width_m ?? ''} onchange={(event) => search.updateClue(picked.id, { width_m: number(event.currentTarget.value) })} aria-label="Width on the ground in metres" />m wide
          </label>
        {/if}
        {#if picked.raw}
          <div class="ap-seg" role="group" aria-label="Tidied or as drawn">
            <button type="button" class:on={picked.smart} aria-pressed={picked.smart} title="Straightened or squared" onclick={() => search.setTidy(picked.id, true)}>Tidied</button>
            <button type="button" class:on={!picked.smart} aria-pressed={!picked.smart} title="Kept as the hand drew it" onclick={() => search.setTidy(picked.id, false)}>As drawn</button>
          </div>
        {/if}
        <span class="ap-gap"></span>
        <button type="button" class="ap-x" onclick={() => search.removeClue(picked.id)} title="Delete it (Delete)" aria-label="Delete element {index.get(picked.id)}"><Icon name="trash" size={13} /></button>
      </div>
    {/if}
  </div>

  {#if asking && picked}
    <KindPicker
      x={asking.x}
      y={asking.y}
      width={outerWidth}
      height={outerHeight}
      heading="What is it?"
      current={picked.kind}
      only={kindsFor(picked.form)}
      onpick={(kind) => {
        asking = null;
        search.updateClue(picked.id, { kind });
      }}
      onclose={() => (asking = null)}
    />
  {/if}
</div>

<style>
  .ap {
    position: relative;
    display: flex;
    flex-direction: column;
    width: 100%;
    height: 100%;
    min-height: 0;
    background: #0d1014;
    color: var(--text-1);
  }
  .ap-field {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: hidden;
  }
  .ap-field svg {
    position: absolute;
    inset: 0;
  }
  .ap-quad {
    fill: rgba(255, 255, 255, 0.025);
    stroke: rgba(255, 255, 255, 0.18);
    stroke-width: 1;
    stroke-dasharray: 4 4;
  }
  .ap-shape {
    fill: none;
    stroke: var(--kind);
    stroke-width: 2.5;
    stroke-linejoin: round;
    stroke-linecap: round;
    cursor: pointer;
  }
  .ap-shape.fill {
    fill: color-mix(in srgb, var(--kind) 20%, transparent);
    stroke-width: 1.75;
  }
  .ap-el:not(.on) .ap-shape {
    opacity: 0.75;
  }
  .ap-el.on .ap-shape {
    stroke-width: 3.25;
  }
  .ap-band {
    fill: none;
    stroke: var(--kind);
    stroke-linecap: round;
    stroke-linejoin: round;
    opacity: 0.22;
    pointer-events: none;
  }
  .ap-hit {
    fill: none;
    stroke: transparent;
    stroke-width: 14;
    cursor: pointer;
  }
  .ap-badge {
    cursor: pointer;
  }
  .ap-badge circle {
    fill: var(--kind);
    stroke: #0d1014;
    stroke-width: 2;
  }
  .ap-el.on .ap-badge circle {
    stroke: #fff;
  }
  .ap-badge text {
    fill: #111;
    font-size: 10.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .ap-north {
    position: absolute;
    top: 10px;
    left: 10px;
    display: grid;
    justify-items: center;
    color: rgba(255, 255, 255, 0.7);
    font-size: 9.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .ap-north path {
    fill: rgba(255, 255, 255, 0.85);
  }
  .ap-swap {
    position: absolute;
    top: 8px;
    right: 8px;
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border: none;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 90%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-2);
    cursor: pointer;
  }
  .ap-swap:hover {
    color: var(--text-1);
  }
  .ap-empty,
  .ap-say {
    position: absolute;
    left: 50%;
    bottom: 14px;
    max-width: calc(100% - 32px);
    margin: 0;
    padding: 5px 12px;
    border-radius: var(--r-md);
    transform: translateX(-50%);
    background: rgba(11, 13, 16, 0.75);
    color: var(--text-2);
    font-size: var(--fs-xs);
    text-align: center;
    pointer-events: none;
  }
  .ap-say.bad {
    color: var(--warn);
  }
  .ap-scale {
    position: absolute;
    left: 12px;
    bottom: 12px;
    display: grid;
    gap: 3px;
    color: var(--text-2);
    font-family: var(--font-mono);
    font-size: 10.5px;
    pointer-events: none;
  }
  .ap-scale-bar {
    height: 5px;
    border: 1.5px solid rgba(255, 255, 255, 0.7);
    border-top: none;
  }
  .ap-bar {
    display: flex;
    flex-direction: column;
    gap: 7px;
    padding: 8px 10px 9px;
    border-top: 1px solid var(--border);
    background: var(--bg-1);
  }
  .ap-said {
    margin: 0;
    color: var(--accent);
    font-size: var(--fs-xs);
  }
  .ap-note {
    margin: 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .ap-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 12px;
  }
  .ap-picked {
    padding-top: 7px;
    border-top: 1px solid var(--border);
    box-shadow: inset 3px 0 0 var(--kind, transparent);
    margin-left: -10px;
    padding-left: 10px;
  }
  .ap-gap {
    flex: 1;
  }
  .ap-seg {
    display: inline-flex;
  }
  .ap-seg button {
    height: 26px;
    padding: 0 10px;
    border: 1px solid var(--border);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .ap-seg button + button {
    margin-left: -1px;
  }
  .ap-seg button:first-child {
    border-radius: 13px 0 0 13px;
  }
  .ap-seg button:last-child {
    border-radius: 0 13px 13px 0;
  }
  .ap-seg button:hover {
    color: var(--text-1);
  }
  .ap-seg button.on {
    position: relative;
    border-color: var(--accent);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .ap-tilt,
  .ap-in {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .ap-tilt input {
    width: 120px;
    accent-color: var(--accent);
  }
  .ap-in input {
    width: 58px;
    height: 24px;
    padding: 2px 5px;
    font-size: var(--fs-xs);
  }
  .ap-field-say {
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .ap-x {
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
  .ap-x:hover {
    color: var(--danger);
    background: var(--danger-soft);
  }
  .ap-who {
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
  .ap-who span:not(.ap-n) {
    color: var(--text-1);
    font-weight: 600;
  }
  .ap-n {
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
  .ap-where {
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
</style>
