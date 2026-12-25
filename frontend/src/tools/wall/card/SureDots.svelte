<script>
  /** How sure, as the wall draws it on a tie: three dots, or a cross for what is ruled out. */
  import { LEVELS } from '../../../lib/wall/cardFacts.js';
  let { value = null } = $props();
  const level = $derived(LEVELS.find((one) => one.value === value));
</script>

<span class="dots" role="img" aria-label={level?.label ?? 'Not rated'} title={level?.label ?? 'Not rated'}>
  {#if value === -1}<i class="cross"></i>{:else}{#each [1, 2, 3] as step (step)}<i class:on={(value ?? 0) >= step}></i>{/each}{/if}
</span>

<style>
  .dots { display: inline-flex; flex: none; align-items: center; justify-content: center; gap: 2px; width: 22px; height: 1em; }
  i { width: 5px; height: 5px; border-radius: 50%; box-shadow: inset 0 0 0 1px var(--text-3); }
  i.on { background: var(--text-1); box-shadow: none; }
  .cross { width: 10px; height: 10px; border-radius: 0; box-shadow: none; background:
    linear-gradient(45deg, transparent 43%, var(--danger) 43% 57%, transparent 57%), linear-gradient(-45deg, transparent 43%, var(--danger) 43% 57%, transparent 57%); }
</style>
