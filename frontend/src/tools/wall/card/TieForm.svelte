<script>
  /**
   * Say one more thing of a card: who or where, since when if it is known, and what says so.
   *
   * A place always asks what it is to them, since somewhere they were seen once is not where
   * they live. Said against something that already holds, it asks whether that changed or whether
   * a source disagrees: the two are not filed the same way.
   */
  import Icon from '../../../components/Icon.svelte';
  import { validateTemporalValue } from '../../../lib/timeline.js';
  import { addContrary, join } from '../../../lib/wall/cardActs.js';
  import { dayRead, dayText, dayWords, isCoarse, noneOf, spanOf, standsFor, tieOf } from '../../../lib/wall/cardFacts.js';
  import { noPlace, placeWays, WORDS_FOR } from '../../../lib/wall/cardOffers.js';
  import { heldAll, STATES } from '../../../lib/wall/day.js';
  import { leavesDraft } from '../../../lib/wall/drafts.js';
  import { enterFiles, holdsKeys } from '../../../lib/wall/keys.js';
  import { sentence } from '../../../lib/wall/words.js';
  import { tick, untrack } from 'svelte';
  import LikelyDays from './LikelyDays.svelte';
  import PickOne from './PickOne.svelte';
  import SourcePick from './SourcePick.svelte';
  import SpanField from './SpanField.svelte';

  let {
    wall, id,
    /** One of `offersFor`; `kind` names the `placeWays` it is already known to be. */
    offer,
    /** What it held when somebody pressed elsewhere (`lib/wall/drafts.js`). */
    draft = null,
    /** Called once it is filed. */
    ondone, onclose,
  } = $props();

  /** As it opened: by the time it closes, the panel may be another card's. */
  const { was, of, asked } = untrack(() => ({ was: draft ?? {}, of: id, asked: offer }));
  let other = $state(was.other ?? null);
  let none = $state(was.none ?? false);
  let kind = $state(was.kind ?? asked.kind ?? null);
  let words = $state(was.words ?? '');
  let how = $state(was.how ?? 'changed');
  let when = $state(was.when ?? untrack(() => dayRead(wall)));
  let ends = $state(was.ends ?? false);
  /** The date typed when it cannot be read: nothing is filed over it. */
  let unread = $state.raw(was.unread ?? null);
  let source = $state(was.source ?? null);
  let busy = $state(false);
  let error = $state('');
  let picking = $state(false);
  /** What was typed in the box above and answered nothing yet: closed on it, the box keeps it. */
  let typed = $state(was.typed ?? '');
  /** Whether Enter or the button was pressed with something still to say. */
  let pressed = $state(false);
  let button = $state();
  let node = $state();

  const label = $derived(wall.nameOf(id));
  const inward = $derived(offer.way === 'in');
  const type = $derived(wall.entity(id)?.type);
  const ways = $derived(offer.states === 'based-at' ? placeWays(inward ? other?.type : type) : null);
  /** The words of an answer that there is none, where the case can say so. */
  const nobody = $derived(inward || !STATES[offer.states].one || (ways && !noPlace(type)) ? '' : noneOf(offer.states, ways ? noPlace(type) : null));
  const place = $derived(ways?.find((way) => way.id === kind) ?? null);
  const states = $derived(place?.states ?? offer.states);
  const value = $derived(ways ? place?.value ?? null : words.trim() || null);
  const rule = $derived(STATES[states]);

  /** Whose answer it changes: the card's own, or, read from the other end, that of who is named. */
  const subject = $derived(inward ? other?.id : id);
  const target = $derived(inward ? id : other?.id);
  const against = $derived(ways && !place ? null : standsFor(wall.facts, states, subject, wall.day, ways ? value : null));
  const held = $derived(against?.held ?? null);
  const heldName = $derived(held ? (held.target ? wall.nameOf(held.target) : noneOf(states, held.value)) : '');
  /** The same tie, said already on that day: opened rather than filed twice. */
  const said = $derived.by(() => {
    if (!target || !subject || rule.moment || (ways && !place)) return null;
    if (rule.one) return held?.target === target ? held : null;
    return heldAll(wall.facts, states, subject, wall.day).find((one) => one.target === target) ?? null;
  });
  const disagrees = $derived(Boolean(held) && !said && how === 'otherwise');
  const readable = $derived(!unread && validateTemporalValue(when).valid);
  const sentenceSo = $derived(other || none ? sentence(states, inward ? other.label : label, none ? '' : inward ? label : other.label, { value }) : '');
  const before = $derived(when && held && !ends ? spanOf(when)?.[0] : null);

  /** What is still to be said, in the order it is asked. */
  const lacks = $derived.by(() => {
    if (!other && !none) return typed ? `“${typed}” is not chosen yet` : ways ? 'Say which place first' : 'Say who first';
    if (ways && !place) return 'Say what the place is to them';
    if (disagrees) return '';
    if (!readable) return 'The date cannot be read';
    if (when) return '';
    if (rule.moment) return 'Say when';
    if (none) return 'Say since when';
    return against ? 'Say since when' : '';
  });

  $effect(() => {
    if (button && !untrack(() => other || none)) picking = true;
  });
  const left = untrack(() => leavesDraft(wall, of, () => (other || none || typed || words.trim() || source
    ? { ...$state.snapshot({ part: 'tie', other, none, kind, words, how, when, ends, unread, source, typed }), offer: asked } : null)));

  /** Named, the hand goes to what is asked next, from which Enter files it: since when, where somebody holds it. */
  async function chosen(who) {
    other = who;
    none = false;
    await tick();
    const next = ['[role="radiogroup"]:not(:has([aria-checked="true"])) button', held && !said && '.when input', 'input'].map((one) => one && node?.querySelector(one)).find(Boolean);
    next?.focus();
    next?.select?.();
  }

  async function file() {
    pressed = true;
    if (lacks || busy) return;
    if (said) {
      wall.pick(said.statement ? 'statement' : 'link', said.statement ?? said.link);
      return;
    }
    busy = true;
    error = '';
    left.filing();
    try {
      if (disagrees) {
        const tie = tieOf(wall.facts, held.statement ? 'statement' : 'link', held.statement ?? held.link);
        await addContrary(wall, tie, { source: source?.id ?? null, says: none ? { none: true } : { other: inward ? { id, label } : other } });
      } else {
        await join(wall, { states, way: offer.way, id, other: none ? null : other, when: when || null, ends, value, cites: source ? [source.id] : [] });
      }
      left.close(ondone);
    } catch (e) {
      left.failed();
      error = e.message;
    } finally {
      busy = false;
    }
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<section class="tie-form" aria-label={offer.asks} bind:this={node} use:holdsKeys={false} onkeydown={enterFiles(file)}>
  <h4>{offer.asks}</h4>
  <button type="button" class="who" class:set={other || none} bind:this={button} aria-haspopup="dialog" onclick={() => (picking = true)}>
    {#if other}<bdi>{other.label}</bdi>{#if !other.id}<small>new</small>{/if}{:else if none}{noneOf(states, value)}{:else if typed}<bdi>{typed}</bdi><small>not chosen yet</small>{:else}Pick or type a name{/if}
    <Icon name="chevronDown" size={12} />
  </button>

  {#if ways && (other || !inward) && !none}
    <div class="ways" role="radiogroup" aria-label="What the place is to them">
      {#each ways as way (way.id)}<button type="button" role="radio" aria-checked={kind === way.id} class:on={kind === way.id} onclick={() => (kind = way.id)}>{way.label}</button>{/each}
    </div>
  {:else if WORDS_FOR[states] && !none}
    <input class="input" type="text" dir="auto" maxlength="200" aria-label="In what way" placeholder={WORDS_FOR[states]} bind:value={words} />
  {/if}

  {#if said}
    <p class="note">The case says so already.</p>
  {:else if other || none}
    {#if held}
      <div class="ways" role="radiogroup" aria-label="Against what is known">
        <button type="button" role="radio" aria-checked={how === 'changed'} class:on={how === 'changed'} onclick={() => (how = 'changed')}>It changed</button>
        <button type="button" role="radio" aria-checked={how === 'otherwise'} class:on={how === 'otherwise'} onclick={() => (how = 'otherwise')}>A source says otherwise</button>
      </div>
    {/if}
    {#if disagrees}
      <p class="note">{heldName} stays, with this beside it: two answers over the same days.</p>
    {:else}
      <div class="when"><SpanField mode={rule.moment ? 'day' : 'span'} value={when} {ends} typed={unread} said={sentenceSo} placeholder={rule.moment ? '14 Mar 2026 09:20' : ''} onchange={(next, more) => { when = next ?? ''; ({ ends, unread } = more); }} /></div>
      <LikelyDays {wall} cites={source ? [source] : []} value={when} hour={rule.moment} since={!rule.moment} onpick={(day) => { when = day; ends = false; unread = null; }} />
      {#if held}
        <p class="note">{#if before}{heldName} until {isCoarse(when.split('/')[0]) ? dayWords(when, before) : dayText(before - 1)}.{:else}Since when? {heldName} holds until then.{/if}</p>
      {:else if against && !when}
        <p class="note">The case knows it on other days: say since when.</p>
      {/if}
    {/if}
    <SourcePick caseId={wall.state.caseId} {source} onpick={(picked) => (source = picked)} />
  {/if}

  {#if error}<p class="bad" role="alert">{error}</p>{:else if pressed && lacks}<p class="note" role="status">{lacks}.</p>{/if}
  <div class="acts">
    <button type="button" class="btn btn-sm btn-primary" disabled={Boolean(lacks) || busy} title={lacks || undefined} onclick={file}>{said ? 'Open it' : 'Add'}</button>
    <button type="button" class="btn btn-sm btn-ghost" onclick={() => left.close(onclose)}>Cancel</button>
  </div>
</section>

{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={button} types={offer.types} exclude={[id]} label={offer.asks} placeholder="Search, or type a new name…"
    also={nobody ? [{ label: nobody, icon: 'x', run: () => { none = true; other = null; kind = ways ? noPlace(type) : null; } }] : []}
    bind:query={typed} onpick={chosen} onclose={() => (picking = false)} />
{/if}

<style>
  .tie-form { display: grid; gap: 8px; margin: 4px 0 8px; padding: 10px; border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-2); }
  h4 { margin: 0; font-size: var(--fs-sm); font-weight: 600; }
  .who { display: flex; align-items: center; gap: 6px; min-height: 30px; padding: 4px 9px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); color: var(--text-2); font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .who.set { color: var(--text-1); }
  .who bdi { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .who small { color: var(--text-3); font-size: var(--fs-xs); }
  .who :global(svg) { flex: none; margin-inline-start: auto; color: var(--text-3); }
  .who:hover { border-color: var(--border-strong); }
  .ways { display: flex; flex-wrap: wrap; gap: 4px; }
  .ways button { padding: 4px 9px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-1); font-size: var(--fs-xs); cursor: pointer; }
  .ways button:hover { border-color: var(--border-strong); }
  .ways button.on { border-color: var(--accent); background: var(--accent-soft); }
  .note { margin: 0; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.4; }
  .acts { display: flex; gap: 6px; }
  .bad { margin: 0; color: var(--danger); font-size: var(--fs-xs); }
</style>
