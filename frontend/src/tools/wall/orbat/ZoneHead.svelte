<script>
  /**
   * A force's zone and what is written at its head: its crest, its name that day, what it holds
   * in all, and whose side it is on. The side is this wall's own: the same army is a friend on
   * one wall and nobody's on another. The head is taken hold of to move the whole force, and at the
   * foot of its units the next one is added.
   */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { sumOf } from '../../../lib/wall/orbatCards.js';
  import { SIDES } from '../../../lib/wall/spec.js';
  import Face from '../Face.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';

  let { card = null, all = null, side = null, loose = false, /** How wide it is drawn, and how far down its next unit is added. */ w = 0, foot = 0, picked = false, aimed = false, faded = false, show, onpress = null, onpick, onside, onadd, onmenu, oncrest } = $props();

  /** A letter of the name, and what stands beside it at the head: the crest, the side, the menu. */
  const LETTER = 9.2;
  const TAKEN = 168;

  let button = $state();
  let open = $state(false);
  const named = $derived(SIDES.find((one) => one.id === side)?.label ?? 'Side');
  const sum = $derived(sumOf(loose ? null : all, show.kit) || (card.gone ? '' : 'No unit yet'));
  /** Too long for one line beside its buttons, its name takes two. */
  const long = $derived(Boolean(card) && card.name.length * LETTER > w - TAKEN);
  /** Its buttons stand in one line where there is the room for it. */
  const wide = $derived(w >= 480);
  const under = $derived(show.lead && card?.leader ? card.leader.label : '');
</script>

<section class="zone" class:loose class:wide class:picked class:aimed class:faded style:--of={side ? `var(--side-${side})` : 'var(--text-3)'} aria-label={loose ? 'Under no command' : card.name}>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <header data-grip={loose ? null : ''} onpointerdown={onpress}>
    {#if loose}
      <h3>Under no command</h3><small>{sum}</small>
    {:else}
      <button type="button" class="who" aria-pressed={picked} title={long ? card.name : 'Click to change it. Drag it to move the whole force'} oncontextmenu={onmenu} onclick={onpick}>
        <Face entity={card.entity} size={46} />
        <span class="names" class:long>
          <span class="name" class:gone={card.gone} dir="auto">{card.name}</span>
          <small dir="auto">{[card.ended, sum, under].filter(Boolean).join(' · ')}</small>
        </span>
      </button>
      {#if !card.entity?.picture}<button type="button" class="crest" title="Add its crest" aria-label="Add the crest of {card.name}" onclick={oncrest}><Icon name="plus" size={11} /></button>{/if}
      <span class="tools" class:inline={wide}>
      <button type="button" class="side" bind:this={button} aria-haspopup="menu" aria-expanded={open} title="Whose side it is on, on this wall" onclick={() => (open = !open)}>{named}<Icon name="chevronDown" size={11} /></button>
      <span class="acts">
      <button type="button" class="act" title="Change it" aria-label="Change {card.name}" onclick={onpick}><Icon name="edit" size={14} /></button>
      <button type="button" class="act" title="More" aria-label="More on {card.name}" aria-haspopup="menu" onclick={onmenu}><Icon name="more" size={15} /></button>
      </span></span>
    {/if}
  </header>
  <button type="button" class="next" style:top="{foot}px" aria-label={loose ? 'Add a unit under no command' : `Add a unit under ${card.name}`} onclick={onadd}><Icon name="plus" size={13} />Add a unit</button>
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
    position: relative;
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
  .faded { opacity: 0.4; }
  header { position: relative; display: flex; align-items: center; height: 60px; padding: 7px 10px 0 12px; cursor: grab; }
  /* beside the name, so that the line under it has the whole width of a narrow force */
  .tools { position: absolute; top: 7px; right: 8px; display: grid; justify-items: end; gap: 1px; scale: min(var(--fine, 1), 1.12); transform-origin: top right; }
  .tools.inline { top: 12px; display: flex; align-items: center; gap: 4px; scale: var(--fine, 1); }
  .acts { display: flex; }
  .loose header { display: grid; align-content: center; gap: 1px; cursor: default; }
  .who { display: flex; flex: 1; align-items: center; gap: 10px; min-width: 0; padding: 2px; border-radius: var(--r-md); color: var(--text-1); text-align: start; cursor: pointer; }
  .names { display: grid; flex: 1; min-width: 0; gap: 1px; }
  h3, .name { margin: 0; overflow: hidden; font-size: 17px; font-weight: 650; line-height: 1.3; letter-spacing: -0.01em; text-overflow: ellipsis; white-space: nowrap; }
  h3 { font-size: 14px; }
  .name { max-width: calc(100% - 84px); }
  .names small { max-width: calc(100% - 58px); }
  .wide .name, .wide .names small { max-width: calc(100% - 132px * var(--fine, 1)); }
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
  .side, .act { display: flex; flex: none; align-items: center; gap: 3px; height: 25px; padding: 0 8px; border: 1px solid transparent; border-radius: 99px; color: var(--text-1); font-size: 11.5px; cursor: pointer; }
  .side { border-color: color-mix(in srgb, var(--of) 45%, transparent); }
  .side:hover, .act:hover { background: var(--bg-3); }
  .act { justify-content: center; width: 26px; padding: 0; border-radius: var(--r-sm); }
  .crest { position: absolute; bottom: 0; left: 46px; display: grid; place-items: center; width: 18px; height: 18px; border: 1px solid var(--border-strong); border-radius: 50%; background: var(--bg-3); color: var(--accent); cursor: pointer; }
  .crest:hover { border-color: transparent; background: var(--accent); color: var(--accent-text); }
  .next {
    position: absolute;
    right: 16px;
    left: 16px;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    height: 34px;
    border: 1px dashed var(--border-strong);
    border-radius: var(--r-md);
    color: var(--text-2);
    font-size: 12.5px;
    cursor: pointer;
    transition: border-color var(--motion-hover) var(--ease), color var(--motion-hover) var(--ease);
  }
  .next:hover { border-color: var(--accent); background: var(--accent-soft); color: var(--text-1); }
  :global(.far) .name { font-size: 24px; }
  :global(.far) .next { font-size: 20px; }
  /* from afar its name alone is read, over the room of both lines */
  :global(.far) .long .name { font-size: 20px; line-height: 1.06; }
  :global(.far) .long small { display: none; }
  :global(.far) h3 { font-size: 20px; }
</style>
