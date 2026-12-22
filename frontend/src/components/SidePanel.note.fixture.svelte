<script>
  /** The note, as the side panel's test needs it: what it was told, and the case asked of it. */
  let { shown = true, cased = true } = $props();
  let asked = $state(0);
  export function askCase() {
    asked += 1;
  }
</script>

<div class="stub-note" data-shown={shown} data-cased={cased} data-asked={asked}></div>
