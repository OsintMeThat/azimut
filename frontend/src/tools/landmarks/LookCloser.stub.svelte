<script>
  /** Stands in for LookCloser in tests: no map, the props it was opened with, one answer and a way out. */
  let { spots = [], result = null, clues = [], checks = [], setCheck = () => {}, onclose = () => {}, mode = 'ground', frameUrl = null, picture = null } = $props();
</script>

<div class="closer-stub" data-spots={spots.length} data-ids={spots[0]?.ids?.join(',') ?? ''} data-clues={clues.length} data-checks={checks.length} data-result={String(Boolean(result))} data-mode={mode} data-frame={frameUrl ?? ''} data-picture={picture?.path ?? ''}>
  <button type="button" onclick={() => setCheck(spots[0], clues[0]?.id, 'yes')}>Yes</button>
  <button type="button" onclick={onclose}>Close</button>
</div>
