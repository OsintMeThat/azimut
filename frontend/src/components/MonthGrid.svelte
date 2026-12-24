<script>
  /**
   * One month of days, drawn in the panel it belongs to.
   *
   * `<input type="date">` was the obvious answer and the wrong one: its calendar
   * is browser chrome, so it opens at the browser's size, in the browser's
   * locale, and *over* the page — which in a panel docked to the right edge of
   * the window means half of it outside the window, and a date reading
   * `12/09/2026` in an app that writes `2026-09-12` everywhere else.
   *
   * So the month is drawn here, in flow: it pushes the rows under it down rather
   * than floating over them, which is the whole of why it cannot be clipped. The
   * arithmetic is `lib/calendar.js`, and the extension's panel draws the same
   * grid from its own copy of it.
   *
   * A far day is typed in the line above the days, or reached through the heading,
   * which opens the months of the year and then the years. A field that is typed in
   * itself leaves the line out (`typed`).
   *
   * The month on screen lives here rather than in the field above: mounted when
   * it opens, it starts on the day it holds every time instead of where it was
   * left.
   */
  import Icon from './Icon.svelte';
  import MonthCells from './MonthCells.svelte';
  import {
    WEEKDAYS,
    monthDays,
    monthLabel,
    monthOf,
    monthOutOfRange,
    outOfRange,
    shiftMonth,
    today as todayOf,
  } from '../lib/calendar.js';
  import { LOOSE_DAY_HINT, readDay } from '../lib/looseDate.js';

  let {
    /** The day it opens on and marks, `YYYY-MM-DD`, or '' for none. A `YYYY-MM`
     *  opens that month without marking a day in it. */
    value = '',
    /** Bounds, either of which may be empty for "no bound". */
    min = '',
    max = '',
    /** Names the grid for a reader that cannot see the field beside it. */
    label = 'Date',
    /** Whether the day can be taken back out, for a field that means "and no
     *  further" as much as it means a date. */
    clearable = false,
    /** One more answer beside Today that is not a day, `{ label, title, pressed, onclick }`. */
    also = null,
    /** Whether a day can be typed here, for a calendar no typed field stands beside. */
    typed = true,
    /** Called with the chosen day, or '' when it is cleared. */
    onpick,
  } = $props();

  let cursor = $state('');
  let text = $state('');
  /** Why Enter took nothing, until the text changes. */
  let refused = $state('');
  /** What the box draws: 'days', or the 'month' or 'year' cells its heading opens. */
  let depth = $state('days');
  let year = $state(0);

  const today = $derived(todayOf());
  const month = $derived(cursor || monthOf(value));
  const cells = $derived(monthDays(month));
  const read = $derived(readDay(text, { min, max }));
  const marked = $derived(read.value || value);
  const canGoBack = $derived(!monthOutOfRange(shiftMonth(month, -1), min, max));
  const canGoOn = $derived(!monthOutOfRange(shiftMonth(month, 1), min, max));

  /** The month follows the day as it is typed, so it is seen before Enter takes it. */
  function type(event) {
    text = event.currentTarget.value;
    refused = '';
    if (!read.value) return;
    cursor = monthOf(read.value);
    depth = 'days';
  }

  function enter(event) {
    if (event.key !== 'Enter') return;
    event.preventDefault();
    if (read.value) onpick?.(read.value);
    else refused = read.error;
  }

  function months() {
    year = Number(month.slice(0, 4));
    depth = 'month';
  }

  function jump(iso) {
    if (depth === 'year') {
      year = Number(iso);
      depth = 'month';
    } else {
      cursor = iso;
      depth = 'days';
    }
  }
</script>

<div class="cal" role="group" aria-label="{label} calendar">
  {#if typed}
    <input
      class="input typed"
      type="text"
      autocomplete="off"
      spellcheck="false"
      placeholder="dd/mm/yyyy"
      aria-label="{label}, typed"
      aria-invalid={Boolean(refused)}
      title={LOOSE_DAY_HINT}
      value={text}
      oninput={type}
      onkeydown={enter}
    />
    {#if refused}<p class="refused" role="alert">{refused}</p>{/if}
  {/if}
  {#if depth === 'days'}
    <div class="head">
      <button
        type="button"
        class="step"
        disabled={!canGoBack}
        aria-label="Previous month" title="Previous month"
        onclick={() => (cursor = shiftMonth(month, -1))}
      >
        <Icon name="chevronLeft" size={12} />
      </button>
      <button type="button" class="month" title="Pick a month or a year" onclick={months}>{monthLabel(month)}</button>
      <button
        type="button"
        class="step"
        disabled={!canGoOn}
        aria-label="Next month" title="Next month"
        onclick={() => (cursor = shiftMonth(month, 1))}
      >
        <Icon name="chevronRight" size={12} />
      </button>
    </div>

    <div class="week">
      {#each WEEKDAYS as day, i (i)}<span>{day}</span>{/each}
    </div>

    <div class="days">
      {#each cells as cell (cell.iso)}
        <button
          type="button"
          class="day"
          class:out={!cell.inMonth}
          class:on={cell.iso === marked}
          class:today={cell.iso === today}
          disabled={outOfRange(cell.iso, min, max)}
          aria-current={cell.iso === marked ? 'date' : undefined}
          title={cell.iso}
          onclick={() => onpick?.(cell.iso)}
        >{cell.day}</button>
      {/each}
    </div>
  {:else}
    <MonthCells
      {depth}
      bind:year
      value={depth === 'month' ? month : String(year)}
      {min}
      {max}
      onpick={jump}
      onyears={() => (depth = 'year')}
    />
  {/if}

  <div class="acts">
    {#if also}
      <button type="button" class="act" title={also.title} aria-pressed={!!also.pressed} onclick={also.onclick}>{also.label}</button>
    {/if}
    <button
      type="button"
      class="act"
      disabled={outOfRange(today, min, max)}
      onclick={() => onpick?.(today)}
    >Today</button>
    {#if clearable}
      <button type="button" class="act" disabled={!value} onclick={() => onpick?.('')}>Clear</button>
    {/if}
  </div>
</div>

<style>
  /* in flow, never over: the row under it moves down, and nothing can push it
     past an edge it would be cut at */
  .cal {
    display: flex;
    flex-direction: column;
    gap: 3px;
    padding: 5px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-2);
  }
  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }
  .typed {
    padding: 3px 6px;
    font-size: 11px;
    font-variant-numeric: tabular-nums;
  }
  .typed[aria-invalid='true'] {
    border-color: var(--warn);
  }
  .refused {
    margin: 0;
    color: var(--warn);
    font-size: 10px;
    line-height: 1.35;
  }
  .month {
    padding: 1px 6px;
    border-radius: var(--r-sm);
    font-size: 10px;
    font-weight: 600;
    color: var(--text-1);
    cursor: pointer;
  }
  .month:hover {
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
  .step:disabled {
    opacity: 0.3;
    cursor: default;
  }
  .week,
  .days {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 1px;
  }
  .week span {
    text-align: center;
    font-size: 9px;
    color: var(--text-3);
  }
  .day {
    padding: 2px 0;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: 10px;
    font-variant-numeric: tabular-nums;
    cursor: pointer;
  }
  .day:hover:not(:disabled) {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .day.out {
    color: var(--text-3);
    opacity: 0.5;
  }
  .day.today {
    box-shadow: inset 0 0 0 1px var(--border-strong);
  }
  .day.on {
    background: var(--accent-soft);
    color: var(--accent);
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .day:disabled {
    opacity: 0.25;
    cursor: default;
  }
  .acts {
    display: flex;
    justify-content: flex-end;
    gap: 4px;
  }
  .act {
    padding: 2px 7px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-2);
    color: var(--text-2);
    font-size: 10px;
    cursor: pointer;
  }
  .act:hover:not(:disabled) {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .act[aria-pressed='true'] {
    border-color: var(--accent);
    color: var(--text-1);
  }
  .act:disabled {
    opacity: 0.4;
    cursor: default;
  }
</style>
