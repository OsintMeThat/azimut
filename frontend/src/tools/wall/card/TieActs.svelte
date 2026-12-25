<script>
  /**
   * What can be done to a tie as a whole: say what it became, put right a name it got wrong, leave
   * it out of this wall or take it out of the case.
   */
  import Icon from '../../../components/Icon.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { correct, remove } from '../../../lib/wall/cardActs.js';
  import { endsFor, nextOf } from '../../../lib/wall/cardOffers.js';
  import { STATES } from '../../../lib/wall/day.js';
  import { takeTieOff, tieDrawn } from '../../../lib/wall/takeOff.js';
  import PickOne from './PickOne.svelte';
  import TieForm from './TieForm.svelte';

  let {
    wall, tie,
    /** At the foot of the tie's own card; else under its line on another card, where "this tie" is said. */
    foot = false,
  } = $props();

  let button = $state();
  let picking = $state(false);
  /** What the tie becomes, asked as it was when the form was opened: the tie may change under it. */
  let changing = $state.raw(null);
  const types = $derived(tie.states && tie.target && STATES[tie.states].link ? endsFor(wall.entity(tie.subject)?.type, tie.states, 'out') : []);
  const next = $derived(tie.confidence === -1 || tie.status === 'suggested' ? null : nextOf(wall.entity(tie.subject)?.type, tie));
  const told = (promise) => promise.catch((e) => toast(e.message, 'danger'));

  /** Its card goes with it: closed first, it would forget which tie it was. */
  const drop = () => told(remove(wall, tie).then(() => { if (foot) wall.pick(null); }));
  /** The tie the box was opened on, whatever is picked by the time it is answered. */
  const fix = (of) => (other) => told(correct(wall, of, other));
</script>

{#if changing}
  <TieForm {wall} id={changing.id} offer={changing.offer} ondone={() => (changing = null)} onclose={() => (changing = null)} />
{:else if next || types.length}
  <div class="right">
    {#if next}<button type="button" title={`${wall.nameOf(tie.target)} stays until then`} onclick={() => (changing = { id: tie.subject, offer: next.offer })}>{next.words}</button>{/if}
    {#if types.length}<button type="button" bind:this={button} title="The dates and the sources stay" onclick={() => (picking = true)}>Wrong name? Correct it</button>{/if}
  </div>
{/if}
<div class="leave" class:foot>
  {#if !foot}<span>This tie:</span>{/if}
  {#if tieDrawn(wall, tie)}<button type="button" class={foot ? 'btn btn-sm' : ''} title="It stays in the case" onclick={() => takeTieOff(wall, tie)}>{#if foot}<Icon name="eyeOff" size={13} />{/if}Take off this wall</button>{/if}
  <button type="button" class={foot ? 'btn btn-sm btn-ghost btn-danger' : 'off'} title="Undo brings it back" onclick={drop}>{#if foot}<Icon name="trash" size={13} />{/if}Delete from the case</button>
</div>
{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={button} {types} exclude={[tie.subject, tie.target]} label="Who or what it is instead" onpick={fix(tie)} onclose={() => (picking = false)} />
{/if}

<style>
  div { display: flex; flex-wrap: wrap; gap: 4px 14px; }
  .leave.foot { gap: 6px; }
  .leave span { color: var(--text-3); font-size: var(--fs-xs); }
  button:not(.btn) { padding: 0; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  button:not(.btn):hover { color: var(--text-1); text-decoration: underline; }
  .off:hover { color: var(--danger); }
</style>
