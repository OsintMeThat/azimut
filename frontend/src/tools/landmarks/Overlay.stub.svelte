<script>
  /** Stands in, in Landmarks' map tests, for what draws the case's layers and saved work over a real map. */
  let { layers = [], items = [], interactive = true, active = true } = $props();
</script>

<div class="overlay-stub" data-layers={layers.length} data-items={items.length} data-interactive={String(interactive)} data-active={String(active)}></div>
