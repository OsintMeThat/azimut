<script>
  /** A kind of clue as its glyph (lib/landmarks/clues.js `KINDS`), drawn in the colour around it. */
  import { kindOf } from '../../lib/landmarks/clues.js';

  let { kind, size = 16, stroke = 1.7 } = $props();

  const glyph = $derived(kindOf(kind)?.glyph ?? '');
</script>

<svg
  class="lm-glyph"
  viewBox="0 0 24 24"
  width={size}
  height={size}
  fill="none"
  stroke="currentColor"
  stroke-width={stroke}
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"
>
  <path d={glyph} />
</svg>

<style>
  .lm-glyph {
    flex: none;
    display: block;
  }
</style>
