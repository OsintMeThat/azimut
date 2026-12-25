<script>
  /** How many, and in what state, of a statement about equipment. */
  import { toast } from '../../../lib/state.svelte.js';
  import { recount } from '../../../lib/wall/cardActs.js';
  import { CONDITIONS } from '../../../lib/wall/cardFacts.js';
  import InlineText from './InlineText.svelte';

  let { wall, tie } = $props();

  function count(text) {
    const next = text === '' ? null : Number(text);
    if (next !== null && !(Number.isInteger(next) && next > 0)) throw new Error('A whole number, or nothing when nobody counted.');
    return recount(wall, tie, { count: next });
  }
</script>

<div class="counted">
  <InlineText value={tie.count === null ? '' : String(tie.count)} label="How many" placeholder="?" onsave={count} />
  <div class="ways" role="group" aria-label="In what state">
    {#each CONDITIONS as state (state.id)}
      <button type="button" class:on={(tie.condition ?? null) === state.id} aria-pressed={(tie.condition ?? null) === state.id}
        onclick={() => recount(wall, tie, { condition: state.id }).catch((e) => toast(e.message, 'danger'))}>{state.label}</button>
    {/each}
  </div>
</div>

<style>
  .counted { display: grid; grid-template-columns: 46px minmax(0, 1fr); align-items: center; gap: 8px; }
  .ways { display: grid; grid-template-columns: repeat(4, 1fr); overflow: hidden; border: 1px solid var(--border); border-radius: var(--r-sm); }
  .ways button { padding: 4px 1px; color: var(--text-2); font-size: 11px; cursor: pointer; }
  .ways button + button { border-inline-start: 1px solid var(--border); }
  .ways button.on { background: var(--bg-3); color: var(--text-1); font-weight: 600; }
</style>
