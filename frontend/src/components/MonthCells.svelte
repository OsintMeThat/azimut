<script>
  /**
   * The twelve months of a year, or a page of twelve years: a press in place of
   * walking there one month at a time.
   *
   * `MonthGrid` opens it from its heading, and `DateBuilder` for an answer no deeper
   * than a month or a year. It draws no box of its own: it stands in theirs.
   */
  import Icon from './Icon.svelte';
  import { monthOutOfRange, yearMonths, yearOutOfRange, yearPage } from '../lib/calendar.js';

  let {
    depth = 'month',
    /** The year on show, or the one its page of years is drawn round. */
    year = $bindable(),
    /** The cell marked, `YYYY-MM` or `YYYY`. */
    value = '',
    min = '',
    max = '',
    /** Called with the cell pressed, `YYYY-MM` or `YYYY`. */
    onpick,
    /** Makes the year above the months a button, to go to the years. */
    onyears = null,
  } = $props();

  const step = $derived(depth === 'month' ? 1 : 12);
  const cells = $derived(depth === 'month' ? yearMonths(year) : yearPage(year).map((iso) => ({ iso, label: iso })));
  const title = $derived(depth === 'month' ? String(year) : `${cells[0].iso}–${cells.at(-1).iso}`);
  const refused = $derived(depth === 'month' ? monthOutOfRange : yearOutOfRange);
  const beyond = (by) => (depth === 'month' ? [String(year + by)] : yearPage(year + by)).every((one) => yearOutOfRange(one, min, max));
  const before = $derived(depth === 'month' ? 'Previous year' : 'Earlier years');
  const after = $derived(depth === 'month' ? 'Next year' : 'Later years');
</script>

<div class="head">
  <button type="button" class="step" disabled={beyond(-step)} aria-label={before} title={before} onclick={() => (year -= step)}>
    <Icon name="chevronLeft" size={12} />
  </button>
  {#if depth === 'month' && onyears}
    <button type="button" class="title" title="Pick a year" onclick={onyears}>{title}</button>
  {:else}
    <span class="title">{title}</span>
  {/if}
  <button type="button" class="step" disabled={beyond(step)} aria-label={after} title={after} onclick={() => (year += step)}>
    <Icon name="chevronRight" size={12} />
  </button>
</div>
<div class="cells">
  {#each cells as cell (cell.iso)}
    <button type="button" class="cell" class:on={cell.iso === value} title={cell.iso} disabled={refused(cell.iso, min, max)}
      onclick={() => onpick?.(cell.iso)}>{cell.label}</button>
  {/each}
</div>

<style>
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .title {
    padding: 1px 6px;
    border-radius: var(--r-sm);
    font-size: 10px;
    font-weight: 600;
    color: var(--text-1);
    font-variant-numeric: tabular-nums;
  }
  button.title {
    cursor: pointer;
  }
  button.title:hover {
    background: var(--bg-3);
  }
  .step {
    display: grid;
    place-items: center;
    width: 18px;
    height: 18px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    cursor: pointer;
  }
  .step:hover:not(:disabled) {
    color: var(--text-1);
    background: var(--bg-3);
  }
  .cells {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 2px;
  }
  .cell {
    padding: 4px 0;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: 10px;
    font-variant-numeric: tabular-nums;
    cursor: pointer;
  }
  .cell:hover:not(:disabled) {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .cell.on {
    background: var(--accent-soft);
    color: var(--accent);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .step:disabled,
  .cell:disabled {
    opacity: 0.3;
    cursor: default;
  }
</style>
