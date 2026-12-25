<script>
  /**
   * A unit was put under another command: since when, or was it a mistake?
   *
   * A wall read on a past day offers that day; on today the field stays empty, with the likely
   * days a press away, since a day filled in goes unread. A mistake corrects the tie itself, which
   * keeps the dates and the sources it had. The keyboard is in the date as the box opens: a day
   * typed and Enter move the unit. One moved already is only given its date (`later`).
   */
  import { onMount } from 'svelte';
  import DateField from '../../../components/DateField.svelte';
  import { validateTemporalValue } from '../../../lib/timeline.js';
  import { dayRead } from '../../../lib/wall/cardFacts.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import LikelyDays from '../card/LikelyDays.svelte';

  let {
    wall,
    /** The unit, the command it leaves and the one it goes to, by name; null for none. */
    unit, from = null, to = null,
    /** Whether the case dates where it stood: a move with no day would then not be read. */
    dated = false,
    /** Whether the tie it leaves is on this wall, and can be corrected from it. */
    here = true,
    /** It stands there already, with no date: this says since when. */
    later = false,
    /** Whether a date was typed and not used yet. */
    dirty = $bindable(false),
    onmove,
    /** The unit it was taken for by its name is another one: null when that cannot be. */
    onanother = null,
    onclose,
  } = $props();

  // svelte-ignore state_referenced_locally
  let when = $state(dayRead(wall));
  let busy = $state(false);
  let error = $state('');
  const readable = $derived(!when || validateTemporalValue(when).valid);
  const needed = $derived(Boolean(from) || dated || !to || later);

  /** An Enter meant for the box before this one files nothing here, on a day nobody has read. */
  let read = false;
  onMount(() => {
    const wait = setTimeout(() => (read = true), 400);
    return () => clearTimeout(wait);
  });
  function enter(event) {
    if (event.key !== 'Enter' || event.target.tagName !== 'INPUT' || !readable || event.repeat || !read) return;
    setTimeout(() => move({ when: when || null }));
  }

  async function other() {
    if (busy) return;
    busy = true;
    error = '';
    try {
      await onanother();
    } catch (e) {
      error = e.message;
    } finally {
      busy = false;
    }
  }
  async function move(how) {
    if (busy) return;
    if (!how.mistake && !how.when && needed) {
      error = later ? 'Say since when.' : from ? `Say since when${here ? `, or that it was never under ${from}` : ''}.` : 'Say since when: the case dates where it stood before.';
      return;
    }
    busy = true;
    error = '';
    try {
      await onmove(how);
      onclose();
    } catch (e) {
      error = e.message;
      busy = false;
    }
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="move" use:holdsKeys onkeydown={enter} oninput={() => (read = true)}>
  <p>
    {#if to}<b dir="auto">{unit}</b> under <b dir="auto">{to}</b>{:else}<b dir="auto">{unit}</b> leaves <b dir="auto">{from}</b>{/if}
  </p>
  {#if from && !here && !later}<p class="now">The case has it under <bdi>{from}</bdi>.</p>{/if}
  <div class="since"><span>Since</span><DateField value={when} calendar reading={false} label="Since when" placeholder={needed ? 'dd/mm/yyyy' : 'not known'} onchange={(next) => { when = next; dirty = Boolean(next); error = ''; }} /></div>
  <LikelyDays {wall} value={when} onpick={(day) => { when = day; error = ''; }} />
  {#if error}<p class="bad" role="alert">{error}</p>{/if}
  <div class="acts">
    <button type="button" class="btn btn-sm btn-primary" disabled={busy || !readable} onclick={() => move({ when: when || null })}>{later ? 'Set the date' : to ? 'Move it' : 'Take it out'}</button>
    {#if from && here && !later}<button type="button" class="btn btn-sm" disabled={busy} title="Corrects the tie, with no date. It keeps its sources" onclick={() => move({ mistake: true })}>It was never under {from}</button>{/if}
    {#if onanother}<button type="button" class="btn btn-sm" disabled={busy} title="It has the same name and is not the same unit" onclick={other}>Another {unit}</button>{/if}
  </div>
</div>

<style>
  .move { display: grid; gap: 9px; padding: 8px; font-size: var(--fs-sm); }
  p { margin: 0; overflow-wrap: anywhere; }
  .now { margin-top: -5px; color: var(--text-2); font-size: var(--fs-xs); }
  .since { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: start; gap: 8px; }
  .since span { padding-top: 5px; color: var(--text-2); font-size: var(--fs-xs); }
  .acts { display: flex; flex-wrap: wrap; gap: 6px; }
  .acts .btn { height: auto; min-height: 28px; text-align: start; white-space: normal; }
  .bad { color: var(--danger); font-size: var(--fs-xs); }
</style>
