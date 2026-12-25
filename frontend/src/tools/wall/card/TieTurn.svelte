<script>
  /**
   * What stands first on a tie that is opened: what it became from a day on, or a name it got wrong.
   * The first keeps the days of the one before, the second puts one right where it stands.
   */
  import { toast } from '../../../lib/state.svelte.js';
  import { correct } from '../../../lib/wall/cardActs.js';
  import { endsFor, nextOf } from '../../../lib/wall/cardOffers.js';
  import { STATES } from '../../../lib/wall/day.js';
  import PickOne from './PickOne.svelte';
  import TieForm from './TieForm.svelte';

  let { wall, tie } = $props();

  let button = $state();
  let picking = $state(false);
  /** What the tie becomes, asked as it was when the form was opened: the tie may change under it. */
  let changing = $state.raw(null);
  const types = $derived(tie.states && tie.target && STATES[tie.states].link ? endsFor(wall.entity(tie.subject)?.type, tie.states, 'out') : []);
  const next = $derived(tie.confidence === -1 || tie.status === 'suggested' ? null : nextOf(wall.entity(tie.subject)?.type, tie));

  /** The tie the box was opened on, whatever is picked by the time it is answered. */
  const fix = (of) => (other) => correct(wall, of, other).catch((e) => toast(e.message, 'danger'));
</script>

{#if changing}
  <TieForm {wall} id={changing.id} offer={changing.offer} ondone={() => (changing = null)} onclose={() => (changing = null)} />
{:else if next || types.length}
  <div class="turn">
    {#if next}<button type="button" title={`${wall.nameOf(tie.target)} stays until then`} onclick={() => (changing = { id: tie.subject, offer: next.offer })}>{next.words}</button>{/if}
    {#if types.length}<button type="button" bind:this={button} title="The dates and the sources stay" onclick={() => (picking = true)}>Wrong name? Correct it</button>{/if}
  </div>
{/if}
{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={button} {types} exclude={[tie.subject, tie.target]} label="Who or what it is instead" onpick={fix(tie)} onclose={() => (picking = false)} />
{/if}

<style>
  .turn { display: flex; flex-wrap: wrap; gap: 4px 14px; }
  button { padding: 0; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  button:hover { color: var(--text-1); text-decoration: underline; }
</style>
