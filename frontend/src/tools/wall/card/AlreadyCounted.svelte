<script>
  /**
   * The same loss is often reported twice: is this one new, or another source of one already
   * counted? Asked before it is counted, with what is known of the first.
   */
  let {
    /** The loss counted already: "3 × T-90M destroyed, 22 May 2026" (`lossWords`). */
    words,
    /** What it rests on, by name. */
    from = null,
    busy = false,
    onsame, onother,
  } = $props();
</script>

<div class="asks" role="group" aria-label="Already counted?">
  <p><b>Already counted?</b> <span dir="auto">{words}{#if from}, from <bdi>{from}</bdi>{/if}.</span></p>
  <div class="acts">
    <button type="button" class="btn btn-sm" disabled={busy} title="Your source is added to that loss" onclick={onsame}>The same one</button>
    <button type="button" class="btn btn-sm" disabled={busy} title="Counted as well" onclick={onother}>Another one</button>
  </div>
</div>

<style>
  .asks { display: grid; gap: 7px; padding: 8px 9px; border: 1px solid color-mix(in srgb, var(--accent) 45%, var(--border)); border-radius: var(--r-sm); background: var(--accent-soft); }
  p { margin: 0; font-size: var(--fs-xs); line-height: 1.45; }
  .acts { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
