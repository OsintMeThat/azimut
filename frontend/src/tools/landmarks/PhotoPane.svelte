<script>
  /**
   * The photo of a Landmarks search, and the clues clicked on it.
   *
   * A click on the photo asks what is there (the eight kinds) and puts a numbered clue at that point,
   * in its kind's colour. A clue is dragged to move it, pressed to pick it (its bearing line shows,
   * and the plan below edits it), double-pressed to change its kind, and Delete takes the one picked
   * away. A thing off the frame is added from the bar at the bottom: left, behind or right. The lens
   * the bearings are read through is ticked at the top, in Find's words, or as the file says it.
   *
   * The wheel looks closer about the pointer and a drag moves the photo once closer; 0 fits it again.
   * A video is read at one moment, chosen with the slider under it: the browser draws it, or the app
   * when the browser cannot play it.
   */
  import { onDestroy } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import KindPicker from './KindPicker.svelte';
  import { api } from '../../lib/api.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { frameBlob } from '../../lib/landmarks/api.js';
  import { canBeSure, kindOf, SIDES, whereText } from '../../lib/landmarks/clues.js';
  import { toggleZoom, ZOOMS } from '../../lib/horizon/hints.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** The open case, which the photo is read from. */
    caseId = null,
    /** Asked to choose the photo. */
    onchoose = () => {},
  } = $props();

  const ZOOM_MAX = 8;
  /** Pixels a press may travel and still be a click. */
  const CLICK_PX = 4;

  let box = $state();
  let width = $state(0);
  let height = $state(0);
  let zoom = $state(1);
  let pan = $state({ x: 0, y: 0 });
  /** The press under way: a pan, or a clue dragged. */
  let press = null;
  /** The kind picker, open where it was asked: `{ x, y, click?, side?, change? }`. */
  let asking = $state(null);
  let loaded = $state(false);
  let failed = $state('');

  const picture = $derived(search.picture);
  const src = $derived(picture ? (picture.url ?? (caseId && picture.path ? fileUrl(caseId, picture.path) : null)) : null);

  // -- where the photo lies -----------------------------------------------------------------

  const rect = $derived.by(() => {
    const aspect = search.aspect;
    if (!(aspect > 0) || !(width > 0) || !(height > 0)) return null;
    const fitW = Math.min(width, height * aspect);
    const fitH = fitW / aspect;
    const w = fitW * zoom;
    const h = fitH * zoom;
    return { x: width / 2 - w / 2 + pan.x, y: height / 2 - h / 2 + pan.y, w, h };
  });
  const toScreen = (p) => ({ x: rect.x + p.u * rect.w, y: rect.y + p.v * rect.h });
  const toPhoto = (x, y) => ({ u: (x - rect.x) / rect.w, v: (y - rect.y) / rect.h });
  const inside = (p) => p.u >= 0 && p.u <= 1 && p.v >= 0 && p.v <= 1;

  function local(event) {
    const bounds = box.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  }

  function fit() {
    zoom = 1;
    pan = { x: 0, y: 0 };
  }

  // -- a video at a moment ------------------------------------------------------------------

  let video = $state();
  let duration = $state(0);
  let fps = $state(25);
  /** A frame the app drew, for a video the browser cannot play: null while the browser draws it. */
  let still = $state(null);
  let stillUrl = null;
  let frameTimer = null;
  let frameAsked = 0;

  function dropStill() {
    if (stillUrl) URL.revokeObjectURL(stillUrl);
    stillUrl = null;
  }
  onDestroy(() => {
    dropStill();
    clearTimeout(frameTimer);
  });

  // a new picture fits, and is said loaded once it shows; a frame still on its way for the one
  // before is dropped, so it can never show over this one
  let shownSrc = null;
  $effect(() => {
    const now = src;
    if (now === shownSrc) return;
    shownSrc = now;
    fit();
    loaded = false;
    failed = '';
    asking = null;
    frameAsked += 1;
    clearTimeout(frameTimer);
    dropStill();
    still = null;
    duration = 0;
  });

  function onVideoMeta() {
    if (!video) return;
    if (!(video.videoWidth > 0)) return void fallBack();
    duration = Number.isFinite(video.duration) ? video.duration : 0;
    search.setSize({ width: video.videoWidth, height: video.videoHeight });
    const at = Math.min(picture?.at ?? 0, duration || 0);
    if (Math.abs(video.currentTime - at) > 0.01) video.currentTime = at;
    loaded = true;
  }

  /** The browser cannot play it: the app reads its frames. */
  async function fallBack() {
    if (still !== null || !caseId || !picture?.path) {
      failed = 'This browser cannot play this video.';
      return;
    }
    still = '';
    try {
      const probe = await api.get(`/api/cases/${encodeURIComponent(caseId)}/inspect/probe?path=${encodeURIComponent(picture.path)}`);
      duration = probe?.duration || 0;
      fps = probe?.fps || fps;
      if (probe?.width > 0 && probe?.height > 0) search.setSize({ width: probe.width, height: probe.height });
      await readStill(picture.at ?? 0);
    } catch (failure) {
      failed = failure?.message || 'The app could not read this video.';
    }
  }

  async function readStill(at) {
    const mine = ++frameAsked;
    try {
      const blob = await frameBlob(caseId, picture.path, at);
      if (mine !== frameAsked) return;
      dropStill();
      stillUrl = URL.createObjectURL(blob);
      still = stillUrl;
      loaded = true;
    } catch (failure) {
      if (mine === frameAsked) failed = failure?.message || 'The app could not read this frame.';
    }
  }

  function setMoment(at) {
    search.setFrame(at);
    if (still !== null) {
      clearTimeout(frameTimer);
      frameTimer = setTimeout(() => readStill(at), 200);
    } else if (video) video.currentTime = at;
  }

  // a search opened at another moment shows it
  $effect(() => {
    const at = picture?.at ?? 0;
    if (picture?.kind !== 'video' || !video || still !== null || !loaded) return;
    if (Math.abs(video.currentTime - at) > 0.05) video.currentTime = at;
  });

  const clock = (seconds) => {
    const whole = Math.max(0, seconds || 0);
    const m = Math.floor(whole / 60);
    const s = (whole - m * 60).toFixed(1).padStart(4, '0');
    return `${m}:${s}`;
  };

  // -- clicks, drags and the wheel ------------------------------------------------------------

  /** Whether a press lands on the pane's own controls, which take it. */
  const onControls = (event) => Boolean(event.target?.closest?.('button, input, .lm-picker, .lm-chip'));

  function onWheel(event) {
    if (!rect || onControls(event)) return;
    event.preventDefault();
    const at = local(event);
    const before = toPhoto(at.x, at.y);
    const unit = event.deltaMode === 1 ? 0.05 : event.ctrlKey ? 0.01 : 0.0015;
    const next = Math.min(ZOOM_MAX, Math.max(1, zoom * Math.exp(-(event.deltaY || event.deltaX) * unit)));
    const w = (rect.w / zoom) * next;
    const h = (rect.h / zoom) * next;
    pan = { x: at.x - before.u * w - (width / 2 - w / 2), y: at.y - before.v * h - (height / 2 - h / 2) };
    zoom = next;
    if (zoom === 1) pan = { x: 0, y: 0 };
  }

  function onPointerDown(event) {
    if (!rect || event.button > 0 || onControls(event)) return;
    event.preventDefault();
    box.focus?.({ preventScroll: true });
    box.setPointerCapture?.(event.pointerId);
    const at = local(event);
    const marker = event.target?.closest?.('[data-clue]');
    if (marker) {
      const id = marker.getAttribute('data-clue');
      search.setFocus(id);
      press = { drag: id, from: at, moved: false };
      return;
    }
    press = { pan: true, from: at, start: { ...pan }, moved: false };
  }

  function onPointerMove(event) {
    if (!press) return;
    const at = local(event);
    const dx = at.x - press.from.x;
    const dy = at.y - press.from.y;
    if (!press.moved && Math.hypot(dx, dy) < CLICK_PX) return;
    press.moved = true;
    if (press.drag) {
      search.moveClue(press.drag, toPhoto(at.x, at.y));
      return;
    }
    if (zoom > 1) pan = { x: press.start.x + dx, y: press.start.y + dy };
  }

  function onPointerUp(event) {
    if (!press) return;
    const was = press;
    press = null;
    if (was.moved || was.drag) return;
    const at = local(event);
    const point = toPhoto(at.x, at.y);
    if (!inside(point)) {
      search.setFocus(null);
      return;
    }
    asking = { x: at.x, y: at.y, click: point };
  }

  function onDoubleClick(event) {
    const marker = event.target?.closest?.('[data-clue]');
    if (!marker) return;
    const at = local(event);
    asking = { x: at.x, y: at.y, change: marker.getAttribute('data-clue') };
  }

  function askOff(side, event) {
    const bounds = box.getBoundingClientRect();
    const own = event.currentTarget.getBoundingClientRect();
    asking = { x: own.left - bounds.left, y: own.top - bounds.top - 70, side };
  }

  function picked(kind) {
    const was = asking;
    asking = null;
    if (!was) return;
    if (was.change) {
      const clue = search.clues.find((one) => one.id === was.change);
      const keepsShape = clue && kindOf(clue.kind)?.shape === kindOf(kind)?.shape;
      search.updateClue(was.change, { kind, ...(keepsShape ? {} : { shape: null }), ...(canBeSure(kind) ? {} : { sure: false }) });
      search.setFocus(was.change);
    } else if (was.side) search.addClue(kind, { side: was.side });
    else search.addClue(kind, { click: was.click });
    box?.focus?.({ preventScroll: true });
  }

  function onKey(event) {
    if (event.target?.closest?.('input, select, textarea')) return;
    if ((event.key === 'Delete' || event.key === 'Backspace') && search.focus) {
      event.preventDefault();
      search.removeClue(search.focus);
    } else if (event.key === '0') fit();
    else if (event.key === 'Escape' && search.focus) {
      event.stopPropagation();
      search.setFocus(null);
    }
  }

  // -- what is drawn ----------------------------------------------------------------------------

  const numbered = $derived(search.clues.map((clue, index) => ({ clue, n: index + 1, kind: kindOf(clue.kind) })));
  const onPhoto = $derived(numbered.filter((one) => !one.clue.side));
  const offFrame = $derived(Object.fromEntries(SIDES.map((side) => [side.id, numbered.filter((one) => one.clue.side === side.id)])));
  const focused = $derived(numbered.find((one) => one.clue.id === search.focus) ?? null);
  const focusAt = $derived(focused && !focused.clue.side && rect ? toScreen(focused.clue.click) : null);
  const askingHeading = $derived(
    asking?.change ? 'What is it?' : asking?.side ? `Off the frame, ${asking.side}: what is there?` : 'What is here?'
  );
  /** The lens the file says, as its chip reads: a stitched panorama's span, or a focal's degrees. */
  const fileChip = $derived.by(() => {
    const said = search.fileLens;
    if (!said) return null;
    const degrees = Math.round(said.fov);
    return said.projection === 'panorama'
      ? { label: `Panorama · ${degrees}°`, title: `A panorama Azimut stitched, ${degrees}° across` }
      : { label: `File · ${degrees}°`, title: `The lens the file says, ${degrees}° across` };
  });
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  bind:this={box}
  class="lm-photo dark-surface"
  class:grab={zoom > 1}
  bind:clientWidth={width}
  bind:clientHeight={height}
  tabindex="0"
  role="application"
  aria-label="The photo: click what it shows"
  onwheel={onWheel}
  onpointerdown={onPointerDown}
  onpointermove={onPointerMove}
  onpointerup={onPointerUp}
  ondblclick={onDoubleClick}
  onkeydown={onKey}
>
  {#if !picture}
    <div class="lm-photo-empty">
      <span class="lm-photo-empty-mark"><Icon name="image" size={22} /></span>
      <p>Add the photo you want to place.</p>
      <button type="button" class="btn btn-primary btn-sm" onclick={onchoose}><Icon name="image" size={14} />Choose a photo</button>
    </div>
  {:else}
    {#if rect && src}
      {#if picture.kind === 'video' && still === null}
        <video
          bind:this={video}
          class="lm-media"
          style:left="{rect.x}px"
          style:top="{rect.y}px"
          style:width="{rect.w}px"
          style:height="{rect.h}px"
          {src}
          preload="auto"
          muted
          playsinline
          onloadedmetadata={onVideoMeta}
          onerror={fallBack}
        ></video>
      {:else if picture.kind === 'video'}
        {#if still}
          <img class="lm-media" style:left="{rect.x}px" style:top="{rect.y}px" style:width="{rect.w}px" style:height="{rect.h}px" src={still} alt="" draggable="false" />
        {/if}
      {:else}
        <img
          class="lm-media"
          style:left="{rect.x}px"
          style:top="{rect.y}px"
          style:width="{rect.w}px"
          style:height="{rect.h}px"
          {src}
          alt=""
          draggable="false"
          onload={(event) => {
            search.setSize({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight });
            loaded = true;
          }}
          onerror={() => (failed = 'The photo could not be read.')}
        />
      {/if}
    {/if}

    {#if rect}
      <svg class="lm-marks" {width} {height} aria-hidden="true">
        {#if focusAt}
          <line
            class="lm-bearing"
            x1={focusAt.x}
            x2={focusAt.x}
            y1={Math.max(0, rect.y)}
            y2={Math.min(height, rect.y + rect.h)}
            stroke={focused.kind?.colour}
          />
        {/if}
        {#each onPhoto as one (one.clue.id)}
          {@const at = toScreen(one.clue.click)}
          {@const on = one.clue.id === search.focus}
          <g
            class="lm-marker"
            class:on
            class:none={one.clue.seen === false}
            data-clue={one.clue.id}
            transform="translate({at.x.toFixed(1)} {at.y.toFixed(1)})"
            style:--kind={one.kind?.colour}
          >
            {#if on}<circle class="lm-marker-halo" r="15" />{/if}
            <circle class="lm-marker-dot" r={on ? 11 : 9.5} />
            <text text-anchor="middle" dy="3.8">{one.n}</text>
          </g>
        {/each}
      </svg>
    {/if}

    {#if focused && focusAt}
      <div
        class="lm-tag"
        class:flip={focusAt.x > width - 200}
        style:left="{focusAt.x}px"
        style:top="{focusAt.y}px"
        style:--kind={focused.kind?.colour}
      >
        <KindGlyph kind={focused.clue.kind} size={13} />
        <span>{focused.kind?.label}</span>
        <span class="lm-tag-where">{whereText(focused.clue, search.fov)}</span>
      </div>
    {/if}

    {#each SIDES as side (side.id)}
      {#if offFrame[side.id].length}
        <div class="lm-off {side.id}" aria-label="Off the frame, {side.id}">
          {#each offFrame[side.id] as one (one.clue.id)}
            <button
              type="button"
              class="lm-chip"
              class:on={one.clue.id === search.focus}
              class:none={one.clue.seen === false}
              style:--kind={one.kind?.colour}
              title="{one.kind?.label}, off the frame {side.id}"
              aria-label="Clue {one.n}: {one.kind?.label}, off the frame {side.id}"
              onclick={() => search.setFocus(one.clue.id)}
              ondblclick={(event) => {
                const bounds = box.getBoundingClientRect();
                asking = { x: event.clientX - bounds.left, y: event.clientY - bounds.top, change: one.clue.id };
              }}
            >
              <Icon name={side.id === 'left' ? 'chevronLeft' : side.id === 'right' ? 'chevronRight' : 'chevronDown'} size={11} />
              <span class="lm-chip-n">{one.n}</span>
              <KindGlyph kind={one.clue.kind} size={13} />
            </button>
          {/each}
        </div>
      {/if}
    {/each}

    <div class="lm-top">
      <div class="lm-bar" role="group" aria-label="The lens" title="None ticked: any lens">
        <span class="lm-bar-name">Lens</span>
        {#if fileChip}
          <button
            type="button"
            class:on={search.lens.file}
            aria-pressed={search.lens.file}
            title={fileChip.title}
            onclick={() => search.setLens({ zoom: [], file: !search.lens.file })}>{fileChip.label}</button
          >
        {/if}
        {#each ZOOMS as word (word.id)}
          {@const on = !search.lens.file && search.lens.zoom.includes(word.id)}
          <button
            type="button"
            class:on
            aria-pressed={on}
            title={word.title}
            onclick={() => search.setLens({ zoom: toggleZoom(search.lens.file ? [] : search.lens.zoom, word.id), file: false })}>{word.label}</button
          >
        {/each}
      </div>
      <span class="lm-gap"></span>
      <button type="button" class="lm-bar lm-change" onclick={onchoose} title="Read another photo or frame" aria-label="Change the photo">
        <Icon name="image" size={13} /><span>Change</span>
      </button>
    </div>

    <div class="lm-bottom">
      <div class="lm-bar" role="group" aria-label="Off the frame">
        <span class="lm-bar-name">Off the frame</span>
        {#each SIDES as side (side.id)}
          <button type="button" title="Something {side.id === 'behind' ? 'behind the camera' : `off to the ${side.id}`}" onclick={(event) => askOff(side.id, event)}>
            <Icon name={side.id === 'left' ? 'chevronLeft' : side.id === 'right' ? 'chevronRight' : 'chevronDown'} size={12} />{side.label}
          </button>
        {/each}
      </div>
      {#if picture.kind === 'video'}
        <div class="lm-bar lm-moment" role="group" aria-label="The moment read">
          <input
            type="range"
            min="0"
            max={Math.max(duration, 0.01)}
            step={1 / (fps || 25)}
            value={picture.at ?? 0}
            disabled={!(duration > 0)}
            oninput={(event) => setMoment(Number(event.currentTarget.value))}
            aria-label="The moment of the video the clues are read on"
          />
          <span class="mono">{clock(picture.at)}</span>
        </div>
      {/if}
      {#if zoom > 1}
        <button type="button" class="lm-bar lm-fit" onclick={fit} title="Show the whole photo (0)">×{zoom.toFixed(1)} Fit</button>
      {/if}
    </div>

    {#if !search.clues.length && loaded}
      <p class="lm-hint">Click what the photo shows: a road, a church, a wood.</p>
    {/if}
    {#if failed}
      <p class="lm-note bad">{failed}</p>
    {:else if !loaded}
      <p class="lm-note">Opening…</p>
    {/if}

    {#if asking}
      <KindPicker
        x={asking.x}
        y={asking.y}
        {width}
        {height}
        heading={askingHeading}
        current={asking.change ? (search.clues.find((one) => one.id === asking.change)?.kind ?? null) : null}
        onpick={picked}
        onclose={() => (asking = null)}
      />
    {/if}
  {/if}
</div>

<style>
  .lm-photo {
    position: relative;
    width: 100%;
    height: 100%;
    overflow: clip;
    background: #0b0d10;
    outline: none;
    cursor: crosshair;
    touch-action: none;
    user-select: none;
  }
  .lm-photo:focus-visible {
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lm-photo.grab {
    cursor: grab;
  }
  .lm-media {
    position: absolute;
    max-width: none;
    object-fit: fill;
    pointer-events: none;
  }
  .lm-marks {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .lm-bearing {
    stroke-width: 1.5;
    stroke-dasharray: 5 5;
    opacity: 0.75;
    pointer-events: none;
  }
  .lm-marker {
    cursor: grab;
  }
  .lm-marker-dot {
    fill: var(--kind);
    stroke: #0b0d10;
    stroke-width: 2;
  }
  .lm-marker-halo {
    fill: none;
    stroke: #fff;
    stroke-width: 2;
    opacity: 0.9;
  }
  .lm-marker text {
    fill: #111;
    font-size: 11px;
    font-weight: 700;
    pointer-events: none;
  }
  /* none that way: a ring, the number in its colour */
  .lm-marker.none .lm-marker-dot {
    fill: rgba(11, 13, 16, 0.82);
    stroke: var(--kind);
    stroke-dasharray: 3 2;
  }
  .lm-marker.none text {
    fill: var(--kind);
  }
  .lm-tag {
    position: absolute;
    z-index: 3;
    display: flex;
    align-items: center;
    gap: 6px;
    max-width: 260px;
    padding: 3px 9px 3px 7px;
    border-radius: 999px;
    transform: translate(20px, -50%);
    background: rgba(11, 13, 16, 0.84);
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--kind) 55%, transparent);
    color: var(--kind);
    font-size: var(--fs-xs);
    white-space: nowrap;
    pointer-events: none;
  }
  .lm-tag.flip {
    transform: translate(calc(-100% - 20px), -50%);
  }
  .lm-tag span:not(.lm-tag-where) {
    color: #e8e8e8;
    font-weight: 600;
  }
  .lm-tag-where {
    color: #b9b9b9;
  }
  /* things off the frame, along the edge they stand past */
  .lm-off {
    position: absolute;
    z-index: 2;
    display: flex;
    gap: 6px;
  }
  .lm-off.left,
  .lm-off.right {
    top: 50%;
    flex-direction: column;
    transform: translateY(-50%);
  }
  .lm-off.left {
    left: 10px;
  }
  .lm-off.right {
    right: 10px;
  }
  .lm-off.behind {
    left: 50%;
    bottom: 56px;
    transform: translateX(-50%);
  }
  .lm-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 26px;
    padding: 0 8px 0 5px;
    border: none;
    border-radius: 999px;
    background: rgba(11, 13, 16, 0.84);
    box-shadow: 0 0 0 1.5px var(--kind);
    color: var(--kind);
    font: inherit;
    font-size: 11px;
    font-weight: 700;
    cursor: pointer;
    transition: box-shadow var(--motion-hover) var(--ease);
  }
  .lm-chip.on {
    box-shadow:
      0 0 0 1.5px var(--kind),
      0 0 0 4px rgba(255, 255, 255, 0.85);
  }
  .lm-chip.none {
    box-shadow: 0 0 0 1.5px color-mix(in srgb, var(--kind) 55%, transparent);
    opacity: 0.85;
  }
  .lm-chip-n {
    color: #e8e8e8;
  }
  .lm-top,
  .lm-bottom {
    position: absolute;
    left: 10px;
    right: 10px;
    z-index: 4;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    pointer-events: none;
  }
  .lm-top {
    top: 10px;
  }
  /* clear of the column's enlarge button, bottom right */
  .lm-bottom {
    bottom: 10px;
    right: 48px;
  }
  .lm-gap {
    flex: 1;
  }
  .lm-bar {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding: 3px;
    border: none;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    pointer-events: auto;
  }
  .lm-bar-name {
    padding: 0 6px 0 5px;
    color: var(--text-3);
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
  .lm-bar button,
  button.lm-bar {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 26px;
    padding: 0 8px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  button.lm-bar {
    padding: 0 10px 0 8px;
    height: 32px;
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
  }
  .lm-bar button:hover,
  button.lm-bar:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-bar button.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .lm-moment {
    gap: 8px;
    padding: 3px 10px;
    flex: 1;
    min-width: 160px;
    max-width: 360px;
  }
  .lm-moment input {
    flex: 1;
    min-width: 0;
    accent-color: var(--accent);
  }
  .lm-moment .mono {
    color: var(--text-1);
  }
  .lm-hint {
    position: absolute;
    left: 50%;
    top: 50%;
    z-index: 2;
    max-width: calc(100% - 48px);
    margin: 0;
    padding: 6px 12px;
    border-radius: 999px;
    transform: translate(-50%, -50%);
    background: rgba(11, 13, 16, 0.78);
    color: #dcdcdc;
    font-size: var(--fs-sm);
    text-align: center;
    pointer-events: none;
    animation: lm-fade var(--motion-pop) var(--ease-out);
  }
  @keyframes lm-fade {
    from {
      opacity: 0;
    }
  }
  .lm-note {
    position: absolute;
    left: 50%;
    top: 50%;
    margin: 0;
    transform: translate(-50%, -50%);
    color: var(--text-2);
    font-size: var(--fs-sm);
    pointer-events: none;
  }
  .lm-note.bad {
    color: var(--danger);
  }
  .lm-photo-empty {
    position: absolute;
    inset: 0;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: 12px;
    color: var(--text-2);
    cursor: default;
  }
  .lm-photo-empty p {
    margin: 0;
  }
  .lm-photo-empty-mark {
    display: grid;
    place-items: center;
    width: 46px;
    height: 46px;
    border-radius: 50%;
    background: var(--bg-2);
    color: var(--text-2);
  }
</style>
