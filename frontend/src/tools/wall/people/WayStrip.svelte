<script>
  /**
   * The way between two cards, told in words at the foot of the wall while it is lit on it
   * (`lib/wall/peopleWay.js`), and its least sure tie, which is what the whole of it is worth.
   */
  import Icon from '../../../components/Icon.svelte';
  import { weakestOf } from '../../../lib/wall/peopleWay.js';

  let {
    /** The two ends, by name. */
    from,
    to,
    /** `[{ tie, from, to }]`, or null when nothing leads there. */
    steps,
    /** The name of a card. */
    nameOf,
    /** Show a card, or pick a tie. */
    onshow,
    onpick,
    onclose,
  } = $props();

  const weakest = $derived(steps && weakestOf(steps));
</script>

<div class="way" data-over="bottom" role="region" aria-label="The way from {from} to {to}">
  {#if steps}
    <ol>
      <li><button type="button" class="who" dir="auto" onclick={() => onshow(steps[0].from)}>{nameOf(steps[0].from)}</button></li>
      {#each steps as { tie, from: at, to: next } (tie.key)}
        <li>
          <button type="button" class="tie" class:weak={tie === weakest.tie && steps.length > 1} title="{nameOf(tie.from)} {tie.words} {nameOf(tie.to)}" onclick={() => onpick(tie)}>
            {#if !tie.both && tie.from !== at}<Icon name="chevronLeft" size={11} />{/if}<span dir="auto">{tie.words}</span>{#if !tie.both && tie.from === at}<Icon name="chevronRight" size={11} />{/if}
          </button>
          <button type="button" class="who" dir="auto" onclick={() => onshow(next)}>{nameOf(next)}</button>
        </li>
      {/each}
    </ol>
    <p>{steps.length === 1 ? 'Tied directly' : `${steps.length} ties. The weakest`}: “<bdi>{weakest.tie.words}</bdi>”, {weakest.word}.</p>
  {:else}
    <p class="none">Nothing on this wall leads from <b dir="auto">{from}</b> to <b dir="auto">{to}</b> on this day.</p>
  {/if}
  <button type="button" class="close" title="Put the way out (Esc)" aria-label="Put the way out" onclick={onclose}><Icon name="x" size={14} /></button>
</div>

<style>
  .way {
    position: absolute;
    z-index: 20;
    bottom: 14px;
    left: 50%;
    /* clear of the panel of what is picked, where there is room for both */
    max-width: clamp(440px, calc(100% - 716px), 820px);
    padding: 9px 38px 9px 13px;
    transform: translateX(-50%);
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 96%, transparent);
    box-shadow: var(--shadow-1);
    font-size: var(--fs-sm);
  }
  ol {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 3px 2px;
    max-height: 104px;
    margin: 0;
    padding: 0;
    overflow-y: auto;
    list-style: none;
  }
  li {
    display: flex;
    align-items: center;
    gap: 2px;
    min-width: 0;
  }
  li button {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    min-width: 0;
    padding: 2px 6px;
    border-radius: var(--r-sm);
    cursor: pointer;
  }
  li button:hover {
    background: var(--bg-3);
  }
  .who {
    color: var(--text-1);
    font-weight: 600;
  }
  .tie {
    color: var(--text-2);
  }
  .weak {
    color: var(--accent);
  }
  p {
    margin: 4px 6px 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .none {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .close {
    position: absolute;
    top: 7px;
    right: 7px;
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border-radius: var(--r-sm);
    color: var(--text-3);
    cursor: pointer;
  }
  .close:hover {
    background: var(--bg-3);
    color: var(--text-1);
  }
</style>
