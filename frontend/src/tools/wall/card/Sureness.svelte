<script>
  /** How sure the analyst is, in one press; the level pressed again goes back to not rated. */
  import { LEVELS } from '../../../lib/wall/cardFacts.js';
  import { toast } from '../../../lib/state.svelte.js';

  let { value = null, onsave } = $props();

  let wanted = $state(undefined);
  const shown = $derived(wanted === undefined ? value : wanted);

  async function press(level) {
    const next = shown === level ? null : level;
    wanted = next;
    try {
      await onsave(next);
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      wanted = undefined;
    }
  }
</script>

<div class="sure" role="group" aria-label="How sure">
  {#each LEVELS as level (level.value)}
    <button type="button" class:on={shown === level.value} class:out={level.value === -1} aria-pressed={shown === level.value}
      title={shown === level.value ? 'Press again to leave it unrated' : undefined} onclick={() => press(level.value)}>{level.label}</button>
  {/each}
</div>

<style>
  .sure { display: grid; grid-template-columns: repeat(4, 1fr); overflow: hidden; border: 1px solid var(--border); border-radius: var(--r-sm); }
  button { min-height: 26px; padding: 3px 4px; color: var(--text-2); font-size: var(--fs-xs); white-space: nowrap; cursor: pointer; }
  button + button { border-inline-start: 1px solid var(--border); }
  button:hover { background: var(--bg-3); color: var(--text-1); }
  button.on { background: var(--bg-3); box-shadow: inset 0 -2px 0 var(--accent); color: var(--text-1); font-weight: 600; }
  button.on.out { box-shadow: inset 0 -2px 0 var(--danger); }
  button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
</style>
