<script>
  /** The two phrases a tie ends with, as every card does: off this wall, or out of the case. */
  import Icon from '../../../components/Icon.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { remove, shutCard } from '../../../lib/wall/cardActs.js';
  import { takeTieOff, tieDrawn } from '../../../lib/wall/takeOff.js';

  let {
    wall, tie,
    /** At the foot of the tie's own card; else under its line on another card, where "this tie" is said. */
    foot = false,
  } = $props();

  /** Its card goes with it: closed first, it would forget which tie it was. */
  const drop = () => remove(wall, tie).then(() => { if (foot) shutCard(wall, tie); }).catch((e) => toast(e.message, 'danger'));
</script>

<div class:foot>
  {#if !foot}<span>This tie:</span>{/if}
  {#if tieDrawn(wall, tie)}<button type="button" class={foot ? 'btn btn-sm' : ''} title="It stays in the case" onclick={() => takeTieOff(wall, tie)}>{#if foot}<Icon name="eyeOff" size={13} />{/if}Take off this wall</button>{/if}
  <button type="button" class={foot ? 'btn btn-sm btn-ghost btn-danger' : 'off'} title="Undo brings it back" onclick={drop}>{#if foot}<Icon name="trash" size={13} />{/if}Delete from the case</button>
</div>

<style>
  div { display: flex; flex-wrap: wrap; gap: 4px 14px; }
  div.foot { gap: 6px; }
  span { color: var(--text-3); font-size: var(--fs-xs); }
  button:not(.btn) { padding: 0; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  button:not(.btn):hover { color: var(--text-1); text-decoration: underline; }
  .off:hover { color: var(--danger); }
</style>
