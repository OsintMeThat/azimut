<script>
  /**
   * A day, typed or picked from a calendar.
   *
   * The field takes a day however it is written (`lib/looseDate.js`) and hands it on
   * once, on Enter or when it is left: what listens saves, reads a source again or
   * redraws a map, so a half-typed day must not reach it. The button at its end opens
   * the month under it, in the panel (`MonthGrid.svelte`).
   *
   * What it shows between two edits is `value` alone, so a day the owner refused is
   * never left on screen as if it were kept. A text it cannot read stays, `invalid`: a
   * dialog waits for it rather than go on with the day before it.
   */
  import Icon from './Icon.svelte';
  import MonthGrid from './MonthGrid.svelte';
  import { LOOSE_DAY_HINT, friendlyDate, readDay } from '../lib/looseDate.js';

  let {
    /** The day being shown, `YYYY-MM-DD`, or '' for none. */
    value = '',
    /** What an empty field means, said until it is typed in. */
    placeholder = 'Any day',
    /** Bounds, either of which may be empty for "no bound". */
    min = '',
    max = '',
    /** Names the field for a reader that cannot see the label beside it. */
    label = 'Date',
    /** Whether the day can be taken back out, for a field that means "and no
     *  further" as much as it means a date. */
    clearable = false,
    /** Whether it holds a text that is no day, for the dialog's own button. */
    invalid = $bindable(false),
    /** Called with the chosen day, or '' when it is cleared. */
    onpick,
  } = $props();

  let open = $state(false);
  let focused = $state(false);
  /** What is being typed, null between two edits. */
  let draft = $state(null);
  let refused = $state('');

  // A day set from elsewhere, or another field's, replaces what was being typed.
  $effect.pre(() => {
    void value;
    draft = null;
    refused = '';
  });

  $effect(() => { invalid = Boolean(refused); });

  function settle() {
    if (draft === null) return;
    const read = readDay(draft, { min, max });
    if (read.error) {
      refused = read.error;
      return;
    }
    draft = null;
    if (read.value === value || (!read.value && !clearable)) return;
    onpick?.(read.value);
  }

  function key(event) {
    if (event.key === 'Enter') {
      event.preventDefault();
      settle();
    } else if (event.key === 'Escape' && draft !== null) {
      // the first Escape gives the day back, the next one is the panel's
      event.stopPropagation();
      draft = null;
      refused = '';
    }
  }

  function pick(iso) {
    draft = null;
    refused = '';
    open = false;
    onpick?.(iso);
  }
</script>

<div class="day-picker">
  <div class="field-with-act" class:warn={refused}>
    <input
      class="input"
      type="text"
      autocomplete="off"
      spellcheck="false"
      placeholder={focused ? 'dd/mm/yyyy' : placeholder}
      aria-label={label}
      aria-invalid={Boolean(refused)}
      title={LOOSE_DAY_HINT}
      value={draft ?? friendlyDate(value)}
      oninput={(event) => {
        draft = event.currentTarget.value;
        refused = '';
      }}
      onkeydown={key}
      onfocus={() => (focused = true)}
      onblur={() => {
        focused = false;
        settle();
      }}
    />
    <button
      type="button"
      class="field-act"
      class:on={open}
      aria-expanded={open}
      aria-label="{label}, on a calendar"
      title="Pick on a calendar"
      onclick={() => (open = !open)}
    >
      <Icon name="calendar" size={12} />
    </button>
  </div>
  {#if refused}<p class="refused" role="alert">{refused}</p>{/if}

  {#if open}
    <MonthGrid {value} {min} {max} {label} {clearable} typed={false} onpick={pick} />
  {/if}
</div>

<style>
  .day-picker {
    display: flex;
    flex: 1;
    min-width: 0;
    flex-direction: column;
    gap: 4px;
  }
  .input {
    padding: 3px 6px;
    font-size: 11px;
    font-variant-numeric: tabular-nums;
  }
  .field-act {
    width: 22px;
  }
  .refused {
    margin: 0;
    color: var(--warn);
    font-size: 10px;
    line-height: 1.35;
  }
</style>
