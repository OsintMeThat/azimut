<script>
  /** The contour lines a wall lies on, drawn once and again when the theme turns. */
  import { contours } from '../../lib/wall/ground.js';
  import { uiState } from '../../lib/state.svelte.js';

  const [WIDTH, HEIGHT] = [1920, 1080];
  let sheet = $state(null);
  let lines;

  $effect(() => {
    void uiState.theme;
    const ctx = sheet?.getContext?.('2d');
    if (!ctx) return;
    lines ??= contours(WIDTH, HEIGHT);
    ctx.clearRect(0, 0, WIDTH, HEIGHT);
    ctx.strokeStyle = getComputedStyle(sheet).color;
    for (const { strong, segments } of lines) {
      ctx.globalAlpha = strong ? 1 : 0.5;
      ctx.lineWidth = strong ? 1.15 : 0.9;
      ctx.beginPath();
      for (let i = 0; i < segments.length; i += 4) {
        ctx.moveTo(segments[i], segments[i + 1]);
        ctx.lineTo(segments[i + 2], segments[i + 3]);
      }
      ctx.stroke();
    }
  });
</script>

<canvas bind:this={sheet} width={WIDTH} height={HEIGHT} aria-hidden="true"></canvas>

<style>
  canvas {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    object-fit: cover;
    pointer-events: none;
    color: rgba(255, 255, 255, 0.075);
  }
  :global([data-theme='light']) canvas {
    color: rgba(60, 52, 34, 0.12);
  }
</style>
