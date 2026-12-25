<script>
  /**
   * How two cards are tied, asked where the line was let go: the readings the case knows for the
   * two, or words of one's own, and since when if it is known. Pressing a reading files the tie;
   * Enter files what was typed, or the row the arrows are on, and nothing before either. With words
   * in it a press elsewhere leaves it open: Escape is what lets them go.
   *
   * A sighting, and a tie that would stand beside a dated one, ask for their day before they are
   * filed (`needs`). The card of a tie opens the same box to say it otherwise.
   */
  import { tick, untrack } from 'svelte';
  import DateField from '../../../components/DateField.svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { parseLooseDate } from '../../../lib/looseDate.js';
  import { isoOf, today } from '../../../lib/wall/day.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { tieOffers } from '../../../lib/wall/peopleOffers.js';
  import { WORDS_WIDTH } from '../../../lib/wall/peoplePlaces.svelte.js';

  let {
    /** The two ends: `{ id, type, label }`, `type` null for a note or a theory. */
    from,
    to,
    /** What already ties them. */
    ties = [],
    at,
    /** Whether to ask since when. A tie that keeps its days is not asked again. */
    since = true,
    /** The tie has days or sources to keep: a reading the case keeps no date for is refused. */
    dated = false,
    /** The day it opens with: the one the wall is read at, when it is not today. */
    day = '',
    /** What was typed before the case refused it: `{ text, when }`. */
    again = null,
    /** `(reading)` → 'seen' or 'dated' when it cannot be filed without a day, else ''. */
    needs = (reading) => (reading.moment ? 'seen' : ''),
    /** `({ reading, when })`, or `{ held }` for one that is there already. */
    onpick,
    /** Given, the two cards may be said to be one and the same. */
    onsame = null,
    /** Given, one row turns the tie round. */
    onturn = null,
    onclose,
  } = $props();

  const id = $props.id();
  let text = $state(untrack(() => again?.text ?? ''));
  let when = $state(untrack(() => again?.when ?? day));
  /** A day somebody typed is never dropped; the one it opened with may be. */
  let typed = $state(untrack(() => Boolean(again?.when)));
  /** The row Enter files: none until something is typed or an arrow pressed. */
  let active = $state(untrack(() => (again?.text ? 0 : -1)));
  /** The row under the pointer: pressed it is filed, Enter does not take it. */
  let over = $state(-1);
  /** The reading that waits for its day, and why. */
  let waiting = $state.raw(null);
  const loose = $derived(!from.type || !to.type);
  /** Words that may be written of the other card, by what it is. */
  const SUCH = { person: 'brother of, owes money to…', organization: 'works for, founded…', place: 'works at, visited…', vehicle: 'drives, rents…' };
  /** The case has no tie of its own between two such things: there is nothing to pick, and no day to keep. */
  const bare = $derived(!loose && !tieOffers({ from, to, ties, same: Boolean(onsame) }).rows.length);
  const placeholder = $derived(bare ? 'Write how they are tied' : !loose && SUCH[to.type] ? `Pick, or write it: ${SUCH[to.type]}` : 'Pick, or write it');
  const offers = $derived(tieOffers({ from, to, text, ties, loose, same: Boolean(onsame) }));
  const count = $derived(offers.rows.length + (offers.own ? 1 : 0));
  const now = $derived(Math.min(active, count - 1));
  /** The row the day is asked for. */
  const about = $derived(offers.rows[over >= 0 ? over : now] ?? null);
  /** Why the day typed cannot be read, which its field says. */
  const unread = $derived(Boolean(when) && Boolean(parseLooseDate(when).error));
  const undatable = (row) => !loose && !row.dated && !row.held && row.kind !== 'merge' && (dated || (typed && Boolean(when)));

  function pick(row) {
    if (!row || undatable(row)) return;
    if (row.held) return onpick({ held: row.held });
    if (row.kind === 'merge') return onsame();
    if (unread) return void document.getElementById(`${id}-since`)?.focus();
    const reading = { ...row };
    const why = loose || when || !since ? '' : needs(reading);
    if (why) return void ask(reading, why);
    onpick({ reading, when: (row.dated !== false && when) || null, text });
  }
  const ownRow = $derived(offers.own && { ...offers.own, dated: offers.own.kind === 'case' });
  async function ask(reading, why) {
    waiting = { reading, why };
    await tick();
    document.getElementById(`${id}-day`)?.focus();
  }
  const file = () => when && !unread && onpick({ reading: waiting.reading, when, text });
  function key(event) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      active = !count ? -1 : now < 0 ? (event.key === 'ArrowDown' ? 0 : count - 1) : (now + (event.key === 'ArrowDown' ? 1 : -1) + count) % count;
    } else if (event.key === 'Enter') {
      event.preventDefault();
      enter();
    }
  }
  function enter() {
    if (now >= 0) pick(now < offers.rows.length ? offers.rows[now] : ownRow);
  }
  /** Enter in the day files what was typed or picked; with neither, the words are what is missing. */
  function dayKey(event) {
    if (event.key !== 'Enter' || event.target.tagName !== 'INPUT') return;
    event.preventDefault();
    if (waiting) file();
    else if (now >= 0) enter();
    else document.getElementById(`${id}-words`)?.focus();
  }
</script>

<FloatingMenu {at} width={WORDS_WIDTH} role="dialog" label="How they are tied" column stays={Boolean(text.trim() || (typed && when))} {onclose}>
  <div class="box" use:holdsKeys>
  <p class="who"><b dir="auto">{from.label}</b><span aria-hidden="true">…</span><b dir="auto">{to.label}</b></p>
  {#if waiting}
    <div class="which">
      <p class="asked"><b>{waiting.reading.words}</b>{waiting.why === 'seen' ? 'On which day?' : 'Since which day? The case already dates one like it.'}</p>
      <!-- Enter files it from the field -->
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div onkeydown={dayKey}>
        <DateField id="{id}-day" value={when} label={waiting.why === 'seen' ? 'Seen on' : 'Since'} placeholder={waiting.why === 'seen' ? 'dd/mm/yyyy, with the hour if known' : 'dd/mm/yyyy'} calendar onchange={(value) => (when = value)} />
      </div>
      {#if waiting.why === 'dated'}
        <button type="button" class="fm-item" title="It holds today; when it began is not known" onclick={() => onpick({ reading: waiting.reading, when: `${isoOf(today())}~` })}>
          <span class="fm-grow">By today, start not known</span>
        </button>
      {/if}
      <div class="ends">
        <button type="button" class="btn btn-ghost btn-sm" onclick={() => { waiting = null; active = text.trim() ? 0 : -1; }}>Back</button>
        <button type="button" class="btn btn-primary btn-sm" disabled={!when || unread} title={when ? '' : 'Give a day first'} onclick={file}>File it</button>
      </div>
    </div>
  {:else}
    <input id="{id}-words" class="input" bind:value={text} oninput={() => (active = text.trim() ? 0 : -1)} onkeydown={key} maxlength="200" aria-label="How they are tied, in your words"
      {placeholder} autocomplete="off" />
    <div class="rows" class:bare role="listbox" tabindex="-1" aria-label="Ways to tie them" onpointerleave={() => (over = -1)}>
      {#each offers.rows as row, i (row.id)}
        {#if row.id === 'same' && i}<div class="fm-sep" role="separator"></div>{/if}
        <button type="button" class="fm-item" class:active={i === now} role="option" aria-selected={i === now} disabled={undatable(row)}
          title={row.held ? 'Already on the wall: show it' : undatable(row) ? 'The case keeps no date for this one' : row.title ?? ''} onpointermove={() => (over = i)} onclick={() => pick(row)}>
          {#if loose}<span class="sign s{row.side}" aria-hidden="true"></span>{/if}
          <span class="fm-grow">{row.words}</span>
          {#if row.typed}<small dir="auto" title="Kept on the tie as you wrote it">“{row.typed}”</small>{/if}
          {#if row.held}<Icon name="check" size={13} />{:else if i === now}<Icon name="enter" size={13} />{/if}
        </button>
      {/each}
      {#if offers.own}
        <button type="button" class="fm-item own" class:active={now === offers.rows.length} role="option" aria-selected={now === offers.rows.length}
          disabled={undatable(ownRow)} title={undatable(ownRow) ? 'A line of this wall keeps no date' : ''} onpointermove={() => (over = offers.rows.length)} onclick={() => pick(ownRow)}>
          <span class="fm-grow" dir="auto">{offers.own.words}</span>
          <small>{offers.own.kind === 'case' ? 'your words' : 'this wall only'}</small>
          {#if now === offers.rows.length}<Icon name="enter" size={13} />{/if}
        </button>
        {#if !loose && !bare && offers.own.kind === 'wall'}
          <p class="fm-note">The case has no such tie between these two: it stays a line of this wall.</p>
        {/if}
      {/if}
    </div>
    {#if bare}<p class="fm-note">The case has no tie of its own between these two: what you write stays a line of this wall.</p>{/if}
    {#if onturn}
      <div class="fm-sep" role="separator"></div>
      <button type="button" class="fm-item" onclick={onturn}><Icon name="swap" size={13} /><span class="fm-grow">Turn it round</span></button>
    {/if}
    {#if since && !loose && !bare}
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div class="since" onkeydown={dayKey}>
        <span>{about?.moment ? 'Seen on' : 'Since'}</span>
        <DateField id="{id}-since" value={when} label={about?.moment ? 'Seen on which day' : 'Since when'} placeholder="dd/mm/yyyy, if known" calendar onchange={(value) => { when = value; typed = Boolean(value); }} />
      </div>
    {/if}
  {/if}
  </div>
</FloatingMenu>

<style>
  .box {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
  }
  .who {
    display: flex;
    gap: 6px;
    margin: 4px 8px 8px;
    color: var(--text-3);
    font-size: var(--fs-sm);
  }
  .who b {
    overflow: hidden;
    color: var(--text-1);
    font-weight: 600;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .input {
    flex: none;
    width: auto;
    margin: 0 4px 5px;
  }
  .rows {
    flex: 1;
    min-height: 60px;
    overflow-y: auto;
  }
  .rows.bare {
    flex: none;
    min-height: 0;
  }
  .active:not(:disabled) {
    background: var(--bg-3);
  }
  .rows small {
    flex: none;
    max-width: 55%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-3);
    font-size: 11px;
  }
  .sign {
    flex: none;
    width: 16px;
    height: 3px;
    border-radius: 2px;
    background: var(--text-3);
  }
  .s1 {
    background: var(--ok);
  }
  .s-1 {
    background: var(--danger);
  }
  .since {
    display: grid;
    grid-template-columns: auto minmax(0, 1fr);
    align-items: start;
    gap: 8px;
    flex: none;
    margin-top: 5px;
    padding: 8px 6px 4px 8px;
    border-top: 1px solid var(--border);
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .since > span {
    line-height: 31px;
  }
  .which {
    display: grid;
    gap: 8px;
    padding: 0 8px 6px;
  }
  .asked {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-sm);
    line-height: 1.45;
  }
  .asked b {
    display: block;
    color: var(--text-1);
    font-weight: 600;
  }
  .ends {
    display: flex;
    justify-content: flex-end;
    gap: 6px;
  }
</style>
