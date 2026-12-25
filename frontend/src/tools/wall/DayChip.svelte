<script>
  /**
   * Which day the wall says, over any of its readings, whenever that is not today: what was true
   * in 2016 must never be taken for now.
   */
  import Icon from '../../components/Icon.svelte';
  import { dayText } from '../../lib/wall/cardFacts.js';
  import { dayOf, today } from '../../lib/wall/day.js';

  let { wall } = $props();

  const day = $derived(wall.state.peek ?? dayOf(wall.state.spec.day));
  const then = $derived(day !== null && day !== today());
</script>

{#if then}
  <div class="then" data-over="top">
    <Icon name="clock" size={13} />
    <span role="status">On <b>{dayText(day)}</b></span>
    <button type="button" onclick={() => wall.setDay(null)}>Back to today</button>
  </div>
{/if}

<style>
  .then {
    position: absolute;
    z-index: 25;
    top: calc(var(--wall-top, 12px) - 2px);
    left: 50%;
    display: flex;
    align-items: center;
    gap: 7px;
    height: 30px;
    padding: 0 5px 0 11px;
    transform: translateX(-50%);
    border: 1px solid color-mix(in srgb, var(--accent) 55%, var(--border));
    border-radius: 99px;
    background: color-mix(in srgb, var(--accent) 12%, var(--bg-1));
    box-shadow: var(--shadow-1);
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }
  .then > :global(svg) {
    color: var(--accent);
  }
  button {
    height: 22px;
    padding: 0 9px;
    border-radius: 99px;
    color: var(--accent);
    font-size: var(--fs-xs);
    font-weight: 600;
    cursor: pointer;
  }
  button:hover {
    background: color-mix(in srgb, var(--accent) 18%, transparent);
  }
</style>
