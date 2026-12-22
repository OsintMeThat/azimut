<script>
  /**
   * One card of Look closer: the imagery where a clue should stand from a place, small. Its outline
   * in the clue's colour, the drawing laid there dashed, a faint ray from the place, the place's number,
   * the clue's glyph, and the answer given. The tiles are the app's own (`/api/tiles`), free imagery
   * only, and load as the card scrolls into view. From above, the frame itself is laid over them at the
   * place's pose (`drawFrame`), as see-through as the sheet's slider says, and a match's word sits under it.
   */
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import { kindColour } from '../../lib/landmarks/laid.js';
  import { CARD_IMAGERY, canvasSize, cardPicture, drawFrame, FRAME_OPACITY, frameBounds, tileSrc } from '../../lib/landmarks/closer.js';

  let {
    /** A card of the route (`lib/landmarks/closer.js` `readCards`). */
    card,
    /** The place it looks from, `{ lat, lon, heading }`. */
    spot = null,
    /** The place's number, as Results shows it. */
    rank = 1,
    /** The clue, as the score took it. */
    clue = null,
    /** 'yes', 'no' or null. */
    answer = null,
    /** Whether it is the card on show. */
    on = false,
    title = '',
    /** From above: the frame to lay, `{ image, spot }`, how much of it shows, and whether it shows. */
    frame = null,
    frameOpacity = FRAME_OPACITY,
    frameShown = true,
    /** An icon in the glyph's corner, for a card that is no clue (a frame from above). */
    icon = null,
    /** A match's word, `{ text, ok }`, or null. */
    note = null,
    onpick = () => {},
  } = $props();

  /** The pixels a card's frame is drawn at, its longer side. */
  const FRAME_CARD_PX = 360;
  const bounds = $derived(frame ? frameBounds(frame.spot) : null);
  const picture = $derived(cardPicture(card, spot, { overlay: bounds }));
  const frameSize = $derived(bounds ? canvasSize(bounds, FRAME_CARD_PX) : null);
  let frameEl = $state(null);

  $effect(() => {
    const canvas = frameEl;
    const laid = frame;
    const box = bounds;
    const size = frameSize;
    if (!canvas || !laid || !box || !size) return;
    canvas.width = size.width;
    canvas.height = size.height;
    drawFrame(canvas, laid.image, laid.spot, { bounds: box });
  });
  const colour = $derived(kindColour(clue?.kind));
  const pct = (share) => `${(share * 100).toFixed(3)}%`;
</script>

<button
  type="button"
  class="cc"
  class:on
  class:yes={answer === 'yes'}
  class:no={answer === 'no'}
  aria-current={on ? 'true' : undefined}
  aria-label={title}
  {title}
  style:--kind={colour}
  onclick={onpick}
>
  <span class="cc-ground">
    {#each picture.tiles as tile (tile.key)}
      <img
        src={tileSrc(CARD_IMAGERY, tile)}
        alt=""
        loading="lazy"
        draggable="false"
        style:left={pct(tile.left)}
        style:top={pct(tile.top)}
        style:width={pct(tile.width)}
        style:height={pct(tile.height)}
      />
    {/each}
    {#if frame && picture.overlay}
      <canvas
        class="cc-frame"
        bind:this={frameEl}
        style:left={pct(picture.overlay.left)}
        style:top={pct(picture.overlay.top)}
        style:width={pct(picture.overlay.width)}
        style:height={pct(picture.overlay.height)}
        style:opacity={frameShown ? frameOpacity : 0}
      ></canvas>
    {/if}
    <svg viewBox="0 0 {picture.width} {picture.height}" preserveAspectRatio="none" aria-hidden="true">
      {#if picture.ray}
        <line class="cc-ray" x1={picture.ray.from.x} y1={picture.ray.from.y} x2={picture.ray.to.x} y2={picture.ray.to.y} />
      {/if}
      <polygon class="cc-casing" points={picture.outline} />
      <polygon class="cc-outline" points={picture.outline} />
      {#if picture.shape?.kind === 'polygon'}
        <polygon class="cc-shape" points={picture.shape.points} />
      {:else if picture.shape}
        <polyline class="cc-shape" points={picture.shape.points} />
      {/if}
      {#if picture.eye}
        <circle class="cc-eye" cx={picture.eye.x} cy={picture.eye.y} r="3" />
      {/if}
    </svg>
  </span>
  <span class="cc-rank">{rank}</span>
  <span class="cc-kind">
    {#if icon}<Icon name={icon} size={12} />{:else}<KindGlyph kind={clue?.kind} size={13} stroke={2} />{/if}
  </span>
  {#if note}
    <span class="cc-note" class:ok={note.ok}>{note.text}</span>
  {/if}
  {#if answer}
    <span class="cc-answer" aria-hidden="true"><Icon name={answer === 'yes' ? 'check' : 'x'} size={12} /></span>
  {/if}
</button>

<style>
  .cc {
    position: relative;
    display: block;
    width: 100%;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: #1b1f24;
    overflow: hidden;
    cursor: pointer;
    aspect-ratio: 4 / 3;
  }
  .cc:hover {
    border-color: color-mix(in srgb, var(--text-1) 35%, transparent);
  }
  .cc:focus-visible {
    outline: none;
    box-shadow: 0 0 0 2px var(--accent);
  }
  .cc.on {
    border-color: var(--kind);
    box-shadow: 0 0 0 2px var(--kind);
  }
  .cc-ground {
    position: absolute;
    inset: 0;
  }
  .cc-ground img {
    position: absolute;
    max-width: none;
    user-select: none;
    pointer-events: none;
  }
  .cc-frame {
    position: absolute;
    pointer-events: none;
  }
  .cc-note {
    position: absolute;
    left: 5px;
    bottom: 5px;
    padding: 1px 6px;
    border-radius: 9px;
    background: rgba(11, 13, 16, 0.78);
    color: var(--danger);
    font-size: 10.5px;
    font-weight: 600;
  }
  .cc-note.ok {
    color: var(--ok);
  }
  .cc-ground svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    overflow: visible;
  }
  .cc-casing {
    fill: none;
    stroke: #0b0d10;
    stroke-opacity: 0.55;
    stroke-width: 3.5;
    vector-effect: non-scaling-stroke;
  }
  .cc-outline {
    fill: var(--kind);
    fill-opacity: 0.1;
    stroke: var(--kind);
    stroke-width: 1.6;
    vector-effect: non-scaling-stroke;
  }
  .cc-shape {
    fill: none;
    stroke: #f4f1ea;
    stroke-width: 1.4;
    stroke-dasharray: 4 3;
    vector-effect: non-scaling-stroke;
  }
  .cc-ray {
    stroke: #e8eef7;
    stroke-opacity: 0.55;
    stroke-width: 1;
    stroke-dasharray: 3 3;
    vector-effect: non-scaling-stroke;
  }
  .cc-eye {
    fill: #e8eef7;
    stroke: #0b0d10;
    stroke-width: 1.5;
    vector-effect: non-scaling-stroke;
  }
  .cc-rank,
  .cc-kind,
  .cc-answer {
    position: absolute;
    display: grid;
    place-items: center;
    border-radius: 50%;
    box-shadow: 0 0 0 1.5px rgba(11, 13, 16, 0.7);
  }
  .cc-rank {
    top: 5px;
    left: 5px;
    width: 18px;
    height: 18px;
    background: #e8eef7;
    color: #0b0d10;
    font-size: 10.5px;
    font-weight: 700;
  }
  .cc-kind {
    top: 5px;
    right: 5px;
    width: 20px;
    height: 20px;
    background: rgba(11, 13, 16, 0.72);
    color: var(--kind);
  }
  .cc-answer {
    right: 5px;
    bottom: 5px;
    width: 18px;
    height: 18px;
    color: #0b0d10;
  }
  .cc.yes .cc-answer {
    background: var(--ok);
  }
  .cc.no .cc-answer {
    background: var(--danger);
  }
  .cc.yes,
  .cc.no {
    opacity: 0.82;
  }
  .cc.yes.on,
  .cc.no.on,
  .cc.yes:hover,
  .cc.no:hover {
    opacity: 1;
  }
</style>
