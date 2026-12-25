<script>
  /** A unit's symbol: the frame says whose, the mark what kind, the sign above how big. */
  import { symbolMarkup, SYMBOL_BOX } from '../../lib/wall/symbols.js';

  let {
    /** 'friend' | 'hostile' | 'neutral' | 'unknown' */
    side = 'unknown',
    /** An `arm` key, or null: an empty frame. */
    arm = null,
    /** A size as the case writes it, read by `lib/wall/echelon.js`; one it does not know draws no sign. */
    echelon = null,
    /** False dashes the frame: suspected, not seen. */
    sure = true,
    /** True bars it: destroyed or disbanded. */
    gone = false,
    /** Its square, in pixels. */
    size = 48,
  } = $props();

  const PAINT = { line: 'var(--of)', ground: 'var(--ground)', sign: 'var(--text-1)', cut: 'var(--text-1)' };
  // our own geometry and nothing else: a side, an arm and an echelon only choose among it
  const drawn = $derived(symbolMarkup({ side, arm, echelon, sure, gone, size }, PAINT));
</script>

<svg
  class="unit-symbol"
  style:--of="var(--side-{['friend', 'hostile', 'neutral'].includes(side) ? side : 'unknown'})"
  width={size}
  height={size}
  viewBox={SYMBOL_BOX}
  aria-hidden="true">{@html drawn}</svg
>

<style>
  .unit-symbol {
    --ground: color-mix(in srgb, var(--of) 24%, var(--bg-0));
    display: block;
    flex: none;
  }
  :global([data-theme='light']) .unit-symbol {
    --ground: color-mix(in srgb, var(--of) 18%, #fff);
  }
</style>
