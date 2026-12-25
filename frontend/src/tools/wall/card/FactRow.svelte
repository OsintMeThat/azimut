<script>
  /**
   * One line of a card, "Led by Radko Vescar, since 14 Mar 2026", unfolded in place into how it
   * is known. The arrow beside the name goes to that card, or puts it on the wall when it has none.
   */
  import Icon from '../../../components/Icon.svelte';
  import { tieKey } from '../../../lib/wall/cardActs.js';
  import { leadOf, many, noneOf, sourcesOf, tieOf, whenText } from '../../../lib/wall/cardFacts.js';
  import { relationReading } from '../../../lib/relations.svelte.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { isOn, putter } from '../../../lib/wall/known.js';
  import KnowHow from './KnowHow.svelte';
  import Look from './Look.svelte';
  import SureDots from './SureDots.svelte';
  import TieActs from './TieActs.svelte';
  import TieTurn from './TieTurn.svelte';

  let {
    wall, canvas = null,
    /** A row of `rowsOf`. */
    row,
    /** Under a heading that already says what the tie is, the lead is left out. */
    bare = false,
    open = false, ontoggle,
  } = $props();

  const tie = $derived(tieOf(wall.facts, row.kind, row.id));
  const other = $derived(row.other ? wall.entity(row.other) : null);
  const name = $derived(row.other ? wall.nameOf(row.other) || other?.label || 'Somebody no longer in the case' : '');
  const words = $derived(row.states ? leadOf(row) : { lead: capital(relationReading(row.type, row.way)), after: row.nature ?? '' });
  const sources = $derived(tie ? sourcesOf(wall.facts, tie) : []);
  const small = $derived([words.after, whenText(tie?.when)].filter(Boolean).join(', '));

  function capital(text) {
    return String(text).replace(/^(is|was|has|are) /, '').replace(/^./, (letter) => letter.toUpperCase());
  }
  const on = $derived(Boolean(other) && isOn(wall, row.other));
  const put = $derived(other && !on ? putter(wall, canvas, tie?.subject === row.other ? tie.target : tie?.subject) : null);
  function go() {
    if (put) return void put(row.other).catch((e) => toast(e.message, 'danger'));
    const { other: id } = row;
    wall.pick('entity', id);
    canvas?.reveal?.(id);
  }
</script>

<div class="fact" class:open>
  <div class="line">
    <button type="button" class="press" aria-expanded={open} onclick={ontoggle}>
      {#if other}<Look {wall} entity={other} size={26} />{:else}<span class="nobody" aria-hidden="true">?</span>{/if}
      <span class="says">
        <span class="top">
          {#if row.other}{#if !bare || words.lead !== leadOf({ ...row, nature: null }).lead}<span class="lead">{words.lead}</span>{' '}{/if}<b dir="auto">{name}</b>
          {:else}<b class="nil">{noneOf(row.states, row.nature)}</b>{/if}
        </span>
        {#if small || row.disputed}<span class="small">{small}{#if row.disputed}<em>{small ? ', ' : ''}disputed</em>{/if}</span>{/if}
      </span>
      <SureDots value={row.confidence || null} />
      {#if row.states}<span class="count" class:zero={!sources.length} title={sources.length ? many(sources.length, 'source') : 'No source'}>{sources.length}<Icon name="paperclip" size={11} /></span>{/if}
      <span class="fold" class:open><Icon name="chevronRight" size={13} /></span>
    </button>
    {#if on || put}<button type="button" class="go" aria-label={put ? `Put ${name} on the wall` : `Open the card of ${name}`} title={put ? 'Put it on the wall' : 'Open its card'} onclick={go}><Icon name={put ? 'plus' : 'arrowRight'} size={13} /></button>{/if}
  </div>
  {#if open && tie}
    <!-- on another day the line may be another tie: nothing half written of the first goes on it,
         and a list of one keeps the tie it was of for what is still to be saved -->
    {#each [tie] as one (tieKey(one.id))}
      <div class="more">
        <TieTurn {wall} tie={one} />
        <KnowHow {wall} tie={one} />
        <TieActs {wall} tie={one} />
      </div>
    {/each}
  {/if}
</div>

<style>
  .fact { border-radius: var(--r-md); }
  .fact.open { margin: 2px -6px 6px; padding: 0 6px; background: color-mix(in srgb, var(--bg-3) 45%, transparent); }
  .line { display: flex; align-items: center; }
  .press { display: flex; flex: 1; align-items: center; gap: 8px; min-width: 0; min-height: 36px; padding: 4px 0; text-align: start; cursor: pointer; }
  .says { display: grid; flex: 1; min-width: 0; line-height: 1.3; }
  .top { overflow: hidden; color: var(--text-2); font-size: var(--fs-sm); text-overflow: ellipsis; white-space: nowrap; }
  .open .top { white-space: normal; overflow-wrap: anywhere; }
  .top b { color: var(--text-1); font-weight: 600; }
  .top b.nil { color: var(--text-2); font-weight: 500; }
  .small { overflow: hidden; color: var(--text-2); font-size: var(--fs-xs); text-overflow: ellipsis; white-space: nowrap; }
  .small em { color: var(--warn); font-style: normal; }
  .nobody { display: grid; flex: none; place-items: center; width: 26px; height: 26px; border: 1px dashed var(--border-strong); border-radius: 50%; color: var(--text-3); font-size: 12px; }
  .count { display: inline-flex; flex: none; align-items: center; justify-content: flex-end; gap: 2px; min-width: 24px; color: var(--text-2); font-size: var(--fs-xs); font-variant-numeric: tabular-nums; }
  .count.zero { color: var(--text-3); }
  .fold { display: grid; flex: none; color: var(--text-3); transition: transform var(--motion-pop) var(--ease-out); }
  .fold.open { transform: rotate(90deg); }
  .press:hover .top b { text-decoration: underline; text-decoration-color: var(--border-strong); text-underline-offset: 3px; }
  .press:focus-visible, .go:focus-visible { outline: 2px solid var(--accent); outline-offset: -1px; border-radius: var(--r-sm); }
  .go { display: grid; flex: none; place-items: center; width: 24px; height: 30px; margin-inline-end: -5px; color: var(--text-3); cursor: pointer; }
  .go:hover { color: var(--text-1); }
  .more { display: grid; gap: 10px; padding: 6px 0 10px; }
</style>
