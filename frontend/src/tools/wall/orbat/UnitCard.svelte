<script>
  /**
   * One unit of the order of battle, as the case has it on the day read: its symbol, the name it
   * had, who led it, what it had and lost. What is not sure is dashed, what is gone is barred,
   * and what is only proposed carries its own Keep and Drop.
   *
   * Around the card, the few things done from it: add a unit under it, change it, see the rest,
   * open or fold what is under it.
   */
  import Icon from '../../../components/Icon.svelte';
  import { many } from '../../../lib/wall/cardFacts.js';
  import { readAloud, strengthWords } from '../../../lib/wall/orbatCards.js';
  import Face from '../Face.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';
  import CardActs from './CardActs.svelte';

  /** Over it and beside it are in its menu: one button is enough to go on. */
  const ADDS = [{ where: 'under', label: 'Unit', title: 'Add a unit under it' }];

  let {
    /** `cardOf` (`lib/wall/orbatCards.js`). */
    card,
    big = false,
    /** A card with room for one line of name. */
    short = false,
    side = null,
    /** What it has with all under it, and what is under it alone (`readOut`). */
    all,
    folded = false,
    /** Whether anything stands under it that day. */
    holds = false,
    picked = false,
    /** One of the wall's cards takes the Tab key at a time, and its small buttons with it. */
    active = false,
    /** Where it is, when the wall shows it: a place's name, or '' when nobody knows. */
    site = null,
    show = { lead: true, kit: true, crest: true },
    /** What was proposed about it, `[{ text }]`. */
    waiting = [],
    /** What else is said, in words. */
    doubts = [],
    faded = false,
    aimed = false,
    oncard,
    onpress,
    onmenu,
    onfold,
    onadd,
    onwaiting,
    onkeep,
    ondrop,
  } = $props();

  const tab = $derived(active ? 0 : -1);
  const offered = $derived(card.offer);
  const strength = $derived(show.kit ? strengthWords(all) : '');
  const role = $derived(card.leader?.attrs?.role ?? '');
  const lead = $derived(card.leader ? card.leader.label : card.leaderless ? 'No known leader' : '');
  /** One line says what matters most; a tall card has room for who and how much. */
  const lines = $derived.by(() => {
    if (card.gone) return [{ text: card.ended, lost: true }];
    if (short && offered) return [];
    if (big) return [show.lead && lead && { text: lead, after: role }, strength ? { strength: true } : (!lead || !show.lead) && card.kind && { text: card.kind }].filter(Boolean);
    if (strength) return [{ strength: true }];
    if (!card.sure) return [{ text: 'Not confirmed' }];
    if (show.lead && lead) return [{ text: lead }];
    return card.kind ? [{ text: card.kind }] : [];
  });
  const left = $derived.by(() => {
    const { seen, since } = all;
    return show.kit && seen && !card.gone ? Math.max(0, 1 - since / seen) : null;
  });
  /** The leader's picture fills the end of the card. */
  const shot = $derived(big && show.lead && !card.gone && Boolean(card.leader?.picture));
  const under = $derived(all.inside);
  const branch = $derived(holds ? {
    folded, count: under.units, lost: under.lost, news: under.news, disputed: under.disputed,
    title: folded
      ? `Show the ${many(under.units, 'unit')} under it${under.lost ? `, ${under.lost} lost` : ''}${under.news ? ', something new' : ''}${under.disputed ? ', something disputed' : ''}`
      : 'Fold what is under it',
  } : null);
</script>

<div class="unit" class:big class:short class:portrait={shot} class:asked={offered} class:unsure={!card.sure || offered} class:gone={card.gone} class:picked class:faded class:aimed style:--of={side ? `var(--side-${side})` : 'var(--text-3)'}>
  <button type="button" class="card" data-card tabindex={tab} aria-label={readAloud({ ...card, seen: all.seen, lost: all.lost }, folded ? under : null)} aria-pressed={picked}
    title={doubts.join('. ') || null} onclick={oncard} onpointerdown={onpress} oncontextmenu={onmenu}>
    {#if card.isUnit}
      <span class="symbol"><UnitSymbol side={side ?? 'unknown'} arm={card.arm} echelon={card.echelon} sure={card.sure && !offered} gone={card.gone} size={big ? 62 : short ? 44 : 50} /></span>
    {:else}
      <span class="crest"><Face entity={card.entity} size={big ? 44 : 34} /></span>
    {/if}
    <span class="words">
      <b dir="auto">{card.name}</b>
      {#each lines as line, i (i)}
        <span class="line" class:lost={line.lost}>
          {#if line.strength}{#if all.seen !== null}{all.seen} seen{/if}{#if all.lost}{#if all.seen !== null}<i>·</i>{/if}<em>{all.lost} lost</em>{/if}
          {:else}<span dir="auto">{line.text}</span>{#if line.after}<i>·</i><span class="after" dir="auto">{line.after}</span>{/if}{/if}
        </span>
      {/each}
      {#if site !== null}<span class="line site"><Icon name="pin" size={11} /><span dir="auto">{site || 'Base unknown'}</span></span>{/if}
    </span>
    {#if show.crest && card.isUnit && card.entity?.picture}<span class="patch"><Face entity={card.entity} size={big ? 26 : 24} /></span>{/if}
    {#if big && show.lead && card.leader && !card.gone}
      {#if shot}<span class="chief"><Face entity={card.leader} fill /></span>{:else}<span class="chief small"><Face entity={card.leader} size={34} /></span>{/if}
    {/if}
    {#if left !== null}<span class="left" title="{Math.max(0, all.seen - all.since)} left of the {all.seen} last seen"><i style:width="{left * 100}%"></i></span>{/if}
  </button>

  {#if doubts.length || card.loop}
    <span class="mark" title={card.loop ? 'It ends up under itself. The wall cuts the ring here.' : doubts.join('. ')}>!</span>
  {:else if card.news}
    <span class="mark new" title="Changed in the last month"></span>
  {/if}

  {#if offered}
    <span class="answers">
      <button type="button" class="yes" tabindex={tab} title="Keep: {offered.text}" aria-label="Keep {card.name}: {offered.text}" onclick={onkeep}><Icon name="check" size={13} /></button>
      <button type="button" tabindex={tab} title="Drop this proposal" aria-label="Drop {card.name}: {offered.text}" onclick={ondrop}><Icon name="x" size={13} /></button>
    </span>
  {/if}
  <CardActs name={card.name} {active} {picked} adds={offered ? [] : ADDS} {branch} waiting={offered ? [] : waiting} {onadd} onedit={oncard} {onmenu} {onfold} {onwaiting} />
</div>

<style>
  .unit {
    position: relative;
    width: 100%;
    height: 100%;
  }
  .card {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    gap: 4px;
    width: 100%;
    padding: 0 9px 0 5px;
    overflow: hidden;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-2);
    box-shadow: var(--shadow-1);
    color: var(--text-1);
    text-align: start;
    cursor: pointer;
    transition: border-color var(--motion-hover) var(--ease), opacity 0.3s;
  }
  .card:hover {
    border-color: color-mix(in srgb, var(--of) 70%, transparent);
  }
  .card:focus-visible,
  .picked > .card {
    outline: 2px solid var(--accent);
    outline-offset: 2px;
  }
  .aimed > .card {
    outline: 3px solid var(--accent);
    outline-offset: 3px;
  }
  .faded > .card {
    opacity: 0.35;
  }
  .unsure > .card {
    border-style: dashed;
    border-color: color-mix(in srgb, var(--of) 55%, transparent);
    background: color-mix(in srgb, var(--bg-2) 82%, transparent);
  }
  .gone > .card {
    background: color-mix(in srgb, var(--bg-2) 74%, transparent);
  }
  .gone > .card > :global(*) {
    opacity: 0.62;
  }
  .crest {
    margin: 0 5px 0 4px;
  }
  .words {
    display: grid;
    flex: 1;
    min-width: 0;
    gap: 2px;
  }
  .big .words {
    z-index: 1;
  }
  b {
    display: -webkit-box;
    overflow: hidden;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    font-size: 13.5px;
    font-weight: 600;
    line-height: 1.2;
    overflow-wrap: anywhere;
    /* room for the tails of a "y", which the clamp would cut */
    padding-bottom: 0.18em;
    margin-bottom: -0.18em;
  }
  .short b {
    -webkit-line-clamp: 1;
    line-clamp: 1;
  }
  .short.asked b {
    -webkit-line-clamp: 2;
    line-clamp: 2;
    font-size: 12.5px;
  }
  .gone b {
    text-decoration: line-through;
    text-decoration-thickness: 1px;
  }
  .line {
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
    color: var(--text-2);
    font-size: 11.8px;
    line-height: 1.3;
    white-space: nowrap;
  }
  .line > span {
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .line .after {
    flex: 1;
    min-width: 0;
  }
  .line i {
    font-style: normal;
  }
  .line em,
  .line.lost {
    color: var(--danger);
    font-style: normal;
  }
  .site :global(svg) {
    flex: none;
    color: var(--graph-place);
  }
  .patch {
    flex: none;
  }
  .chief {
    position: absolute;
    top: 0;
    right: 0;
    bottom: 0;
    width: 76px;
    mask-image: linear-gradient(90deg, transparent 4%, #000 56%);
  }
  .chief.small {
    position: static;
    width: auto;
    mask-image: none;
  }
  .portrait .words {
    padding-right: 58px;
  }
  .portrait .patch {
    position: absolute;
    z-index: 2;
    right: 5px;
    bottom: 6px;
  }
  .left {
    position: absolute;
    right: 0;
    bottom: 0;
    left: 0;
    height: 3px;
    background: color-mix(in srgb, var(--text-1) 14%, transparent);
  }
  .left i {
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0;
    background: var(--of);
    opacity: 0.85;
    transition: width 0.5s var(--ease-out);
  }

  .mark {
    position: absolute;
    top: -7px;
    left: -7px;
    display: grid;
    place-items: center;
    width: 17px;
    height: 17px;
    border-radius: 50%;
    background: var(--warn);
    color: var(--bg-0);
    font-size: 12px;
    font-weight: 800;
    line-height: 1;
  }
  .mark.new {
    top: -4px;
    left: -4px;
    width: 9px;
    height: 9px;
    background: var(--info);
    box-shadow: 0 0 0 2px var(--bg-0);
  }

  .answers button {
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border: 1px solid var(--border-strong);
    border-radius: 99px;
    background: var(--bg-3);
    color: var(--text-1);
    cursor: pointer;
  }
  .answers {
    position: absolute;
    z-index: 3;
    top: 50%;
    right: 8px;
    display: flex;
    gap: 5px;
    transform: translateY(-50%);
  }
  .answers .yes {
    border-color: transparent;
    background: var(--ok);
    color: #10160f;
  }
  .answers button:not(.yes):hover {
    border-color: var(--danger);
    color: var(--danger);
  }
  .asked .words {
    padding-right: 58px;
  }

  /* read from afar: the names and the symbols, nothing smaller */
  :global(.far) .line,
  :global(.far) .patch,
  :global(.far) .chief.small {
    display: none;
  }
  :global(.far) b {
    font-size: 19px;
    line-height: 1.12;
  }
</style>
