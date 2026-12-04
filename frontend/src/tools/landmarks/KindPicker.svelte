<script>
  /**
   * What is here: the eight kinds in two rows (or those `only` allows), each its glyph in its colour and
   * its name, opened where the photo was clicked. A number key picks the kind it shows, Escape or a press
   * elsewhere closes.
   */
  import { onMount } from 'svelte';
  import KindGlyph from './KindGlyph.svelte';
  import { KINDS } from '../../lib/landmarks/clues.js';

  let {
    /** Where it opens in the pane, pixels: the point clicked. */
    x = 0,
    y = 0,
    /** The pane's size, so it opens inside it. */
    width = 0,
    height = 0,
    /** What it asks, above the kinds. */
    heading = 'What is here?',
    /** The kind on show, when it changes one. */
    current = null,
    /** The kinds offered, by id, when not all of them are. */
    only = null,
    onpick = () => {},
    onclose = () => {},
  } = $props();

  const W = 244;
  const H = 128;
  const offered = $derived(only ? KINDS.filter((kind) => only.includes(kind.id)) : KINDS);
  let box = $state();

  // beside the point, turned inward near the pane's edges
  const left = $derived(Math.max(8, Math.min(x + 14, (width || x + W + 22) - W - 8)));
  const top = $derived(Math.max(8, Math.min(y - H / 2, (height || y + H) - H - 8)));

  onMount(() => {
    box?.querySelector('button')?.focus({ preventScroll: true });
  });

  function onKey(event) {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      onclose();
      return;
    }
    const n = Number(event.key);
    if (Number.isInteger(n) && n >= 1 && n <= offered.length) {
      event.preventDefault();
      event.stopPropagation();
      onpick(offered[n - 1].id);
    }
  }

  function onWindowPointer(event) {
    if (box && !box.contains(event.target)) onclose();
  }
</script>

<svelte:window onpointerdown={onWindowPointer} />

<div
  bind:this={box}
  class="lm-picker"
  style:left="{left}px"
  style:top="{top}px"
  role="dialog"
  tabindex="-1"
  aria-label={heading}
  onkeydown={onKey}
>
  <p class="lm-picker-head">{heading}</p>
  <div class="lm-picker-kinds" role="group">
    {#each offered as kind, index (kind.id)}
      <button
        type="button"
        class="lm-kind"
        class:on={current === kind.id}
        style:--kind={kind.colour}
        title="{kind.title} ({index + 1})"
        onclick={() => onpick(kind.id)}
      >
        <span class="lm-kind-mark"><KindGlyph kind={kind.id} size={18} /></span>
        <span class="lm-kind-name">{kind.label}</span>
      </button>
    {/each}
  </div>
</div>

<style>
  .lm-picker {
    position: absolute;
    z-index: 6;
    width: 244px;
    padding: 8px;
    border-radius: var(--r-lg);
    background: color-mix(in srgb, var(--bg-1) 96%, transparent);
    box-shadow:
      0 0 0 1px var(--border-strong),
      var(--shadow-2);
    outline: none;
    animation: lm-pop var(--motion-pop) var(--ease-out);
  }
  @keyframes lm-pop {
    from {
      opacity: 0;
      transform: translateY(var(--motion-shift));
    }
  }
  .lm-picker-head {
    margin: 0 2px 6px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-picker-kinds {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 4px;
  }
  .lm-kind {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    min-width: 0;
    padding: 7px 2px 5px;
    border: 1px solid transparent;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      border-color var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-kind:hover,
  .lm-kind:focus-visible {
    outline: none;
    background: color-mix(in srgb, var(--kind) 14%, transparent);
    border-color: color-mix(in srgb, var(--kind) 45%, transparent);
    color: var(--text-1);
  }
  .lm-kind.on {
    border-color: var(--kind);
    color: var(--text-1);
  }
  .lm-kind-mark {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: color-mix(in srgb, var(--kind) 18%, transparent);
    color: var(--kind);
  }
  .lm-kind-name {
    max-width: 100%;
    overflow: hidden;
    font-size: 11px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
</style>
