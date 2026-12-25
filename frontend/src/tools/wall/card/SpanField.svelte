<script>
  /**
   * When a tie holds, kept as the case's one date: since a day, until one when nobody knows
   * since when, some time in a month or a year.
   *
   * Saved as the field is left; what cannot be read stays typed with its reason. Under it, what
   * the tie will read as.
   */
  import DateField from '../../../components/DateField.svelte';
  import { dateText, isCoarse } from '../../../lib/wall/cardFacts.js';
  import { validateTemporalValue } from '../../../lib/timeline.js';

  let {
    /** The stored date: '', one day, or `A/B`. */
    value = '',
    /** Whether that day is the one it stopped, its start not known. */
    ends = false,
    /** 'span' for what holds, 'day' for what happened once (equipment lost, a sighting), 'bare' for a field. */
    mode = 'span',
    label = '',
    /** The tie in words, which the date completes under the field. */
    said = '',
    placeholder = '',
    /** `(when, { ends })`, once the field is left. */
    onsave = undefined,
    /** The same at each change that can be read, for a form with its own button. */
    onchange = undefined,
  } = $props();

  const WAYS = $derived({
    span: [{ id: 'since', label: 'Since' }, { id: 'until', label: 'Until' }, { id: 'in', label: 'Some time in' }],
    day: [{ id: 'on', label: 'On' }, { id: 'in', label: 'Some time in' }],
  }[mode]);
  const parts = $derived(String(value ?? '').split('/'));
  let way = $state(null);
  let start = $state(null);
  let end = $state(null);
  let ending = $state(false);
  let error = $state('');
  const stored = $derived(ends ? 'until' : !parts[1] && isCoarse(parts[0]) ? 'in' : mode === 'span' ? 'since' : 'on');
  const now = $derived(way ?? stored);
  const from = $derived(start ?? parts[0] ?? '');
  const to = $derived(now === 'since' ? end ?? parts[1] ?? '' : '');
  const next = $derived(to ? `${from}/${to}` : from);
  const stops = $derived(now === 'until' && Boolean(from));
  const touched = $derived(way !== null || start !== null || end !== null);
  const reads = $derived([from, to].every((part) => validateTemporalValue(part).valid) ? validateTemporalValue(next) : null);
  const changed = $derived(next !== (value ?? '') || stops !== Boolean(ends && value));
  const reading = $derived(mode !== 'bare' && (touched || onchange) && reads?.valid && next ? [said, dateText(next, { ends: stops, once: mode === 'day' })].filter(Boolean).join(', ') : '');

  function tell() {
    if (to && !from) error = 'Say since when first.';
    // a field that cannot be read has already said so under itself
    else error = !reads || reads.valid ? '' : reads.error;
    if (!error && reads?.valid && onchange) onchange(next || null, { ends: stops });
  }
  const set = (change) => {
    change();
    tell();
  };
  function turn(id) {
    way = id;
    if (id !== 'since') ending = false;
    // a day becomes the month it is in: the rest of it is what is not known
    if (id === 'in' && /^\d{4}-\d{2}-\d{2}/.test(from)) start = from.slice(0, 7);
    tell();
  }
  async function save() {
    if (!touched || !onsave) return;
    tell();
    if (error || !reads?.valid) return;
    if (changed) {
      try {
        await onsave(next || null, { ends: stops });
      } catch (e) {
        error = e.message;
        return;
      }
    }
    way = null;
    start = null;
    end = null;
    if (!to) ending = false;
  }
  const left = (event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) void save();
  };
  const key = (event) => {
    if (event.key === 'Enter' && event.target.tagName === 'INPUT') void save();
  };
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="span" onfocusout={left} onkeydown={key}>
  <div class="part" class:bare={mode === 'bare'}>
    {#if WAYS}
      <select class="way" aria-label={`${label || 'Date'}: how it is known`} value={now} onchange={(event) => turn(event.currentTarget.value)}>
        {#each WAYS as one (one.id)}<option value={one.id}>{one.label}</option>{/each}
      </select>
    {/if}
    <DateField value={from} calendar reading={false} label={label || { since: 'Since when', until: 'Until when', in: 'In which month or year', on: 'When' }[now]}
      placeholder={placeholder || { in: 'Mar 2026, or 2026', until: 'dd/mm/yyyy', on: 'no date' }[now] || 'not known'}
      onchange={(read) => set(() => (start = read))} />
    {#if now === 'since' && !ending && !to}
      <button type="button" class="until" disabled={!from} title="It stopped on a known day" onclick={() => (ending = true)}>Until…</button>
    {/if}
  </div>
  {#if now === 'since' && (ending || to)}
    <div class="part">
      <span class="word">Until</span>
      <DateField value={to} calendar reading={false} label="Until when" placeholder="still so" onchange={(read) => set(() => (end = read))} />
    </div>
  {/if}
  {#if error}<p class="bad" role="alert">{error}</p>{:else if reading}<p class="reads" dir="auto">{reading}</p>{/if}
</div>

<style>
  .span { display: grid; gap: 6px; font-size: var(--fs-sm); }
  .part { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: start; gap: 8px; }
  .part.bare { display: block; }
  .way { padding: 5px 16px 5px 0; border: 0; background: transparent; color: var(--text-2); font: inherit; font-size: var(--fs-xs); cursor: pointer; }
  .way:hover { color: var(--text-1); }
  .way option { background: var(--bg-2); color: var(--text-1); }
  .word { min-width: 52px; padding: 5px 4px; color: var(--text-2); font-size: var(--fs-xs); }
  .until { padding: 5px 2px; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .until:hover:not(:disabled) { color: var(--text-1); text-decoration: underline; }
  .until:disabled { color: var(--text-3); cursor: default; }
  .bad { margin: 0; color: var(--danger); font-size: var(--fs-xs); }
  .reads { margin: 0; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.4; }
</style>
