<script>
  /**
   * How do we know? Under a tie: how sure, since when, the reasoning, the sources with whose
   * hand each comes from, and what says otherwise beside them.
   *
   * An undated tie shows the same fields as a dated one. The first date or source given to it
   * files the statement it becomes (`lib/wall/cardActs.js`); nothing here says so, since nothing
   * else changes for the analyst.
   */
  import Icon from '../../../components/Icon.svelte';
  import MediaViewer from '../../../components/MediaViewer.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { addSource, change, dropSource, tieKey } from '../../../lib/wall/cardActs.js';
  import { endsOnly, handsOf, handsText, sourcesOf, tieOf, whenText } from '../../../lib/wall/cardFacts.js';
  import { WORDS_FOR } from '../../../lib/wall/cardOffers.js';
  import { STATES } from '../../../lib/wall/day.js';
  import { takeDraft } from '../../../lib/wall/drafts.js';
  import { sentence } from '../../../lib/wall/words.js';
  import { untrack } from 'svelte';
  import Contrary from './Contrary.svelte';
  import InlineText from './InlineText.svelte';
  import LikelyDays from './LikelyDays.svelte';
  import SourceBox from './SourceBox.svelte';
  import SourceCard from './SourceCard.svelte';
  import SpanField from './SpanField.svelte';
  import SureDots from './SureDots.svelte';
  import Sureness from './Sureness.svelte';

  let { wall, tie } = $props();

  const caseId = $derived(wall.state.caseId);
  const sources = $derived(sourcesOf(wall.facts, tie));
  const hands = $derived(handsText(sources));
  const repeated = $derived(handsOf(sources).shared.length > 0);
  const against = $derived(tie.against.map((id) => tieOf(wall.facts, 'statement', id)).filter(Boolean));
  const once = $derived(['equipped-with', 'ended', 'seen-at'].includes(tie.states));
  /** What cannot say so: this very tie, what it cites already, and what stands against it. */
  const uncitable = $derived([tie.id, ...tie.cites, ...tie.against]);
  /** One that only says this is wrong, rather than what is so instead. */
  const denies = (other) => other.confidence === -1 && other.target === tie.target;

  /** The tie a source is being found for: the box may be answered once another is picked. */
  let sourcing = $state.raw(null);
  /** What says otherwise, being written: `{ draft }`, what somebody left there or null. */
  let contrary = $state.raw(untrack(() => { const draft = takeDraft(wall, tieKey(tie.id)); return draft && { draft }; }));
  let viewing = $state(null);
  let adder = $state();

  const save = (patch) => change(wall, tie, patch);
  /** The day it stopped is said only where it is one, so that every other date is kept as it was. */
  const dated = (when, { ends }) => save({ when, ...(ends || endsOnly(tie.when) ? { ends } : {}) });
  async function tell(promise) {
    try {
      return await promise;
    } catch (e) {
      toast(e.message, 'danger');
    }
  }
  const add = (of) => (source) => tell(addSource(wall, of, source.id));
  const said = (claim) => sentence(claim.states, wall.nameOf(claim.subject), STATES[claim.states].target === 'value' ? claim.value : claim.target ? wall.nameOf(claim.target) || 'another' : '', { ...claim, value: claim.nature });
</script>

<div class="how">
  <Sureness value={tie.confidence} onsave={(confidence) => save({ confidence })} />

  {#if WORDS_FOR[tie.states] && tie.target}
    <div class="named"><span>In what way</span><InlineText value={tie.nature ?? ''} label="In what way" placeholder={WORDS_FOR[tie.states]} onsave={(nature) => save({ nature })} /></div>
  {/if}

  {#if tie.states}
    <SpanField value={tie.when?.raw ?? ''} ends={endsOnly(tie.when)} mode={once ? 'day' : 'span'} said={said(tie)} onsave={dated} />
    {#if !tie.when}<LikelyDays {wall} cites={tie.cites} hour={tie.states === 'seen-at'} since={!once} onpick={(when) => tell(save({ when }))} />{/if}

    {#if tie.kind === 'statement'}
      <InlineText lines={1} value={tie.method ?? ''} label="Why it is believed" placeholder="Why you believe it" onsave={(method) => save({ method: method || null })} />
    {/if}

    {#if hands}<p class="hands" class:repeated>{hands}</p>{/if}
    {#if tie.verbatim || (tie.kind === 'statement' && sources.length)}
      <div class="quote"><InlineText lines={1} value={tie.verbatim ?? ''} label="Its words" placeholder="Its words, as written" onsave={(verbatim) => save({ verbatim: verbatim || null })} /></div>
    {/if}
    {#if sources.length}
      <ul class="sources" aria-label="Sources">
        {#each sources as source (source.id)}
          <SourceCard {caseId} {source} onview={(item) => (viewing = item)} onremove={() => tell(dropSource(wall, tie, source.id))} />
        {/each}
      </ul>
    {:else}
      <p class="none">Nothing says yet how this is known.</p>
    {/if}

    {#each against as other (other.id)}
      {@const from = sourcesOf(wall.facts, other)}
      <section class="against" aria-label="What says otherwise">
        <button type="button" class="other" title="Open it" onclick={() => wall.pick('statement', other.id)}>
          <span class="lead">{!denies(other) ? 'Says otherwise' : from.length ? 'A source denies it' : 'Said to be wrong, no source yet'}</span>
          {#if !denies(other)}<span dir="auto">{said(other)}</span>{/if}
          <small>{whenText(other.when, { on: once })}</small>
          {#if other.confidence !== -1}<SureDots value={other.confidence} />{/if}
        </button>
        {#if from.length}
          <ul class="sources">
            {#each from as source (source.id)}<SourceCard {caseId} {source} onview={(item) => (viewing = item)} onremove={() => tell(dropSource(wall, other, source.id))} />{/each}
          </ul>
        {/if}
      </section>
    {/each}

    {#if contrary}
      <Contrary {wall} {tie} draft={contrary.draft} onclose={() => (contrary = null)} />
    {:else}
      <div class="acts">
        <button type="button" class="btn btn-sm" bind:this={adder} aria-haspopup="dialog" onclick={() => (sourcing = tie)}><Icon name="paperclip" size={13} />Add a source</button>
        <button type="button" class="btn btn-sm btn-ghost" onclick={() => (contrary = { draft: null })}>Something says otherwise</button>
      </div>
    {/if}
  {/if}
</div>

{#if sourcing}
  <SourceBox {caseId} anchor={adder} exclude={uncitable} label="Add a source" onpick={add(sourcing)} onclose={() => (sourcing = null)} />
{/if}
{#if viewing}<MediaViewer {caseId} items={[viewing]} current={viewing.key} onclose={() => (viewing = null)} />{/if}

<style>
  .how { display: grid; gap: 10px; min-width: 0; font-size: var(--fs-sm); }
  .named { display: grid; grid-template-columns: auto minmax(0, 1fr); align-items: baseline; gap: 10px; }
  .named > span { color: var(--text-2); font-size: var(--fs-xs); }
  .hands { margin: 0; color: var(--text-2); font-size: var(--fs-xs); text-align: end; }
  .hands.repeated { color: var(--warn); }
  .quote { padding-inline-start: 9px; border-inline-start: 2px solid var(--border-strong); color: var(--text-1); }
  .sources { display: grid; gap: 8px; margin: 0; padding: 0; }
  .none { margin: 0; color: var(--text-2); font-size: var(--fs-xs); }
  .against { display: grid; gap: 8px; padding: 9px; border: 1px solid color-mix(in srgb, var(--warn) 45%, var(--border)); border-radius: var(--r-md); }
  .other { display: flex; flex-wrap: wrap; align-items: center; gap: 2px 8px; color: var(--text-1); font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .other .lead { width: 100%; color: var(--warn); font-size: var(--fs-xs); font-weight: 600; }
  .other small { color: var(--text-2); font-size: var(--fs-xs); }
  .other:hover span[dir] { text-decoration: underline; }
  .acts { display: flex; flex-wrap: wrap; gap: 6px; }
</style>
