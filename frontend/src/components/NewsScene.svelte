<script>
  /**
   * A What's new page drawn as a scene (lib/newsScene.svelte.js): one of components/news,
   * laid out on a canvas of one size and scaled whole to the room it is given, so nothing
   * in it is measured. It plays over and over; a reader who asked for less motion (`calm`) sees
   * its last picture, still. A scene is a picture, the page's words carry what it says, so
   * it is hidden from a screen reader, all but the last page, whose words are in it.
   */
  import { CANVAS } from '../lib/newsScene.svelte.js';
  import AddScout from './news/AddScout.svelte';
  import Also from './news/Also.svelte';
  import Library from './news/Library.svelte';
  import Scout from './news/Scout.svelte';
  import Signed from './news/Signed.svelte';
  import Sketch from './news/Sketch.svelte';

  let { page, calm = false } = $props();

  const DRAWN = { scout: Scout, 'add-scout': AddScout, sketch: Sketch, library: Library, signed: Signed, also: Also };
  const Drawn = $derived(DRAWN[page.scene]);

  let width = $state(0);
  let height = $state(0);
  const scale = $derived(Math.min((width || CANVAS.w) / CANVAS.w, (height || CANVAS.h) / CANVAS.h));
  const left = $derived(((width || CANVAS.w) - CANVAS.w * scale) / 2);
</script>

<div class="scene" class:calm class:fades={page.scene !== 'also'} aria-hidden={page.scene === 'also' ? undefined : 'true'} bind:clientWidth={width} bind:clientHeight={height}>
  {#if Drawn}
    <div class="canvas" style:width="{CANVAS.w}px" style:height="{CANVAS.h}px" style:transform="translateX({left}px) scale({scale})">
      <Drawn {page} {calm} />
    </div>
  {/if}
</div>

<style>
  .scene {
    position: relative;
    width: 100%;
    height: 100%;
    overflow: hidden;
    background: #0b0e12;
  }
  /* into the card's own ground, so a bright map does not end on a hard edge */
  .fades::after {
    content: '';
    position: absolute;
    inset: auto 0 0;
    z-index: 40;
    height: 18%;
    background: linear-gradient(transparent, var(--bg-1));
    pointer-events: none;
  }
  .canvas {
    position: absolute;
    left: 0;
    top: 0;
    transform-origin: 0 0;
    font-size: 14px;
    line-height: 1.5;
    color: #f3f3f1;
  }

  /* What several scenes draw: a take, which fades in, and out before it starts over */
  .canvas :global(.take) {
    position: absolute;
    inset: 0;
    animation: take-in 0.4s ease backwards;
    transition: opacity 0.4s ease;
  }
  .canvas :global(.take.leaving) {
    opacity: 0;
  }
  /* the ground from above, 2000 × 900, moved and brought nearer */
  .canvas :global(.ground) {
    position: absolute;
    left: 0;
    top: 0;
    width: 2000px;
    height: 900px;
    transform-origin: 0 0;
    transition: transform 2.6s cubic-bezier(0.5, 0.05, 0.2, 1);
  }
  .canvas :global(.ground > *) {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    overflow: visible;
  }
  /* a line drawn from its first point to its last (pathLength 1) */
  .canvas :global(.stroke) {
    stroke-dasharray: 1;
    stroke-dashoffset: 1;
    fill-opacity: 0;
    transition:
      stroke-dashoffset 1.1s cubic-bezier(0.6, 0, 0.2, 1),
      fill-opacity 0.6s ease 0.6s;
  }
  .canvas :global(.stroke.on) {
    stroke-dashoffset: 0;
    fill-opacity: 1;
  }
  .canvas :global(.pop) {
    opacity: 0;
    transform: scale(0.4);
    transform-box: fill-box;
    transform-origin: center;
    transition:
      opacity 0.3s,
      transform 0.5s cubic-bezier(0.3, 1.6, 0.5, 1);
  }
  .canvas :global(.pop.on) {
    opacity: 1;
    transform: none;
  }
  /* a few words naming what the scene is showing */
  .canvas :global(.caption) {
    position: absolute;
    z-index: 30;
    padding: 6px 14px;
    border-radius: 99px;
    border: 1px solid rgba(255, 255, 255, 0.18);
    background: rgba(12, 12, 12, 0.86);
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    opacity: 0;
    transform: translateY(8px);
    transition:
      opacity 0.4s var(--ease),
      transform 0.4s var(--ease);
  }
  .canvas :global(.caption.on) {
    opacity: 1;
    transform: none;
  }
  .canvas :global(.caption b) {
    margin-right: 6px;
    color: var(--accent);
  }

  /* a reader who asked for less motion: the last picture, still */
  .calm :global(*),
  .calm :global(*::before),
  .calm :global(*::after) {
    animation: none !important;
    transition: none !important;
  }

  @keyframes take-in {
    from {
      opacity: 0;
    }
  }
</style>
