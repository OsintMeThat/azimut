<script>
  /** What can be done to a tie as a whole: name somebody else in it, or take it out of the case. */
  import { toast } from '../../../lib/state.svelte.js';
  import { correct, remove } from '../../../lib/wall/cardActs.js';
  import { endsFor } from '../../../lib/wall/cardOffers.js';
  import { STATES } from '../../../lib/wall/day.js';
  import PickOne from './PickOne.svelte';

  let { wall, tie, onremoved = () => {} } = $props();

  let button = $state();
  let picking = $state(false);
  const types = $derived(tie.states && tie.target && STATES[tie.states].link ? endsFor(wall.entity(tie.subject)?.type, tie.states, 'out') : []);

  async function told(promise, then = () => {}) {
    try {
      await promise;
      then();
    } catch (e) {
      toast(e.message, 'danger');
    }
  }
</script>

<div class="tie-acts">
  {#if types.length}<button type="button" bind:this={button} title="The dates and the sources stay" onclick={() => (picking = true)}>Not {wall.nameOf(tie.target)}? Change it</button>{/if}
  <button type="button" class="off" title="Undo brings it back" onclick={() => told(remove(wall, tie), onremoved)}>Remove this tie</button>
</div>
{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={button} {types} exclude={[tie.subject, tie.target]} label="Who or what it is instead" onpick={(other) => told(correct(wall, tie, other))} onclose={() => (picking = false)} />
{/if}

<style>
  .tie-acts { display: flex; flex-wrap: wrap; justify-content: space-between; gap: 4px 12px; }
  button { overflow: hidden; max-width: 100%; padding: 0; color: var(--text-3); font-size: var(--fs-xs); text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
  button:hover { color: var(--text-1); text-decoration: underline; }
  .off:hover { color: var(--danger); }
</style>
