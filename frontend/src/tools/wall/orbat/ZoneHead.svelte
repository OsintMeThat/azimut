<script>
  /**
   * A force's zone and what is written at its head: its crest, its name that day, what it holds
   * in all, and whose side it is on. The side is this wall's own: the same army is a friend on
   * one wall and nobody's on another.
   */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { sumOf } from '../../../lib/wall/orbatCards.js';
  import { SIDES } from '../../../lib/wall/spec.js';
  import Face from '../Face.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';

  let { card = null, all = null, side = null, loose = false, empty = false, /** How wide it is drawn. */ w = 0, picked = false, aimed = false, show, onpick, onside, onadd, onmenu } = $props();

  /** A letter of the name, and what stands beside it at the head: the crest, the side, the menu. */
  const LETTER = 9.2;
  const TAKEN = 178;

  let button = $state();
  let open = $state(false);
  const named = $derived(SIDES.find((one) => one.id === side)?.label ?? 'Side');
  const sum = $derived(sumOf(loose ? null : all, show.kit));
  /** Too long for one line beside its buttons, its name takes two. */
  const long = $derived(Boolean(card) && card.name.length * LETTER > w - TAKEN);
  const under = $derived(show.lead && card?.leader ? card.leader.label : '');
</script>

<section class="zone" class:loose class:picked class:aimed style:--of={side ? `var(--side-${side})` : 'var(--text-3)'} aria-label={loose ? 'Under no command' : card.name}>
  <header>
    {#if loose}
      <h3>Under no command</h3><small>{sum}</small>
    {:else}
      <button type="button" class="who" aria-pressed={picked} oncontextmenu={onmenu} onclick={onpick}>
        <Face entity={card.entity} size={38} />
        <span class="names" class:long>
          <span class="name" class:gone={card.gone} dir="auto" title={long ? card.name : undefined}>{card.name}</span>
          <small dir="auto">{[card.ended, sum, under].filter(Boolean).join(' · ')}</small>
        </span>
      </button>
      <span class="tools">
      <button type="button" class="side" bind:this={button} aria-haspopup="menu" aria-expanded={open} title="Whose side it is on, on this wall" onclick={() => (open = !open)}>{named}<Icon name="chevronDown" size={11} /></button>
      <button type="button" class="more" title="More" aria-label="More on {card.name}" aria-haspopup="menu" onclick={onmenu}><Icon name="more" size={14} /></button>
      </span>
    {/if}
  </header>
  {#if empty}
    <button type="button" class="btn btn-sm first" onclick={onadd}><Icon name="plus" size={13} />Add its first unit</button>
  {/if}
</section>

{#if open}
  <FloatingMenu anchor={button} width={170} align="end" label="Whose side it is on" onclose={() => (open = false)}>
    {#each SIDES as one (one.id)}
      <button type="button" class="fm-item" role="menuitemradio" aria-checked={side === one.id} onclick={() => { open = false; onside(one.id); }}>
        <UnitSymbol side={one.id} size={24} /><span class="fm-grow">{one.label}</span>{#if side === one.id}<Icon name="check" size={13} />{/if}
      </button>
    {/each}
  </FloatingMenu>
{/if}

<style>
  .zone {
    width: 100%;
    height: 100%;
    border: 1px solid color-mix(in srgb, var(--of) 26%, transparent);
    border-top: 2px solid var(--of);
    border-radius: 8px;
    background: linear-gradient(180deg, color-mix(in srgb, var(--of) 14%, var(--bg-0)), color-mix(in srgb, var(--of) 3%, color-mix(in srgb, var(--bg-0) 74%, transparent)) 260px);
  }
  .loose { border-style: dashed; }
  .picked { outline: 2px solid var(--accent); outline-offset: 2px; }
  .aimed { outline: 3px solid var(--accent); outline-offset: 2px; }
  header { position: relative; display: flex; align-items: center; height: 58px; padding: 8px 10px 0 12px; }
  /* beside the name, so that the line under it has the whole width of a narrow force */
  .tools { position: absolute; top: 11px; right: 8px; display: flex; gap: 2px; }
  .loose header { display: grid; align-content: center; gap: 1px; }
  .who { display: flex; flex: 1; align-items: center; gap: 10px; min-width: 0; padding: 2px; border-radius: var(--r-md); color: var(--text-1); text-align: start; cursor: pointer; }
  .names { display: grid; flex: 1; min-width: 0; gap: 1px; }
  h3, .name { margin: 0; overflow: hidden; font-size: 17px; font-weight: 650; line-height: 1.3; letter-spacing: -0.01em; text-overflow: ellipsis; white-space: nowrap; }
  h3 { font-size: 14px; }
  .name { max-width: calc(100% - 104px); }
  .long .name {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    font-size: 14.5px;
    line-height: 1.14;
    overflow-wrap: anywhere;
    white-space: normal;
  }
  .who:hover .name { text-decoration: underline; text-decoration-thickness: 1px; text-underline-offset: 3px; }
  .name.gone { text-decoration: line-through; }
  small { overflow: hidden; color: var(--text-2); font-size: 12px; line-height: 1.3; text-overflow: ellipsis; white-space: nowrap; }
  .side, .more { display: flex; flex: none; align-items: center; gap: 3px; height: 24px; padding: 0 7px; border: 1px solid transparent; border-radius: 99px; color: var(--text-2); font-size: 11.5px; cursor: pointer; }
  .side { border-color: color-mix(in srgb, var(--of) 45%, transparent); }
  .side:hover, .more:hover { background: var(--bg-3); color: var(--text-1); }
  .more { padding: 0 5px; }
  .first { margin: 8px 16px; }
  :global(.far) .name { font-size: 24px; }
  /* from afar its name alone is read, over the room of both lines */
  :global(.far) .long .name { max-width: calc(100% - 84px); font-size: 20px; line-height: 1.06; }
  :global(.far) .long small { display: none; }
  :global(.far) h3 { font-size: 20px; }
</style>
