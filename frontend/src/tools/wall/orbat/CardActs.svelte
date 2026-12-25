<script>
  /**
   * What is done from a card of a tree without opening anything: add one over, beside or under it,
   * change it, see all that can be done with it, fold or open what is under it, read what is
   * proposed for it. The buttons come with the pointer or the keyboard; a folded branch keeps its
   * count in sight.
   */
  import Icon from '../../../components/Icon.svelte';

  let {
    name,
    /** The card has the Tab key, and its small buttons with it. */
    active = false,
    picked = false,
    /** `[{ where: 'over' | 'beside' | 'under', label, title }]` */
    adds = [],
    /** `{ folded, title, count, lost, news, disputed }`, null when nothing is under it. */
    branch = null,
    waiting = [],
    onadd,
    /** Opens its panel, and all that can be done with it. */
    onedit,
    onmenu,
    onfold,
    onwaiting,
  } = $props();

  const tab = $derived(active ? 0 : -1);
</script>

<div class="acts" class:picked>
  {#each adds as add (add.where)}
    <button type="button" class="plus {add.where}" tabindex={tab} title={add.title} aria-label="{add.title}: {name}" onclick={(event) => onadd(add.where, event)}><Icon name="plus" size={12} />{add.label}</button>
  {/each}
  <span class="tools">
    <button type="button" tabindex={tab} title="Change it" aria-label="Change {name}" onclick={onedit}><Icon name="edit" size={13} /></button>
    <button type="button" tabindex={tab} title="More" aria-label="More on {name}" aria-haspopup="menu" onclick={onmenu}><Icon name="more" size={15} /></button>
  </span>
  {#if waiting.length}
    <button type="button" class="waiting" tabindex={tab} title={waiting.map((one) => one.text).join('\n')} onclick={onwaiting}>{waiting.length} proposed</button>
  {/if}
  {#if branch}
    <button type="button" class="fold" class:folded={branch.folded} tabindex={tab} title={branch.title} aria-label="{branch.folded ? 'Unfold' : 'Fold'} {name}" aria-expanded={!branch.folded} onclick={onfold}>
      {#if branch.folded}<span>{branch.count}</span>{#if branch.lost}<em>{branch.lost} lost</em>{/if}{#if branch.news || branch.disputed}<i class:argued={branch.disputed}></i>{/if}{/if}<Icon name={branch.folded ? 'chevronDown' : 'chevronUp'} size={12} />
    </button>
  {/if}
</div>

<style>
  .acts { display: contents; }
  .acts > button {
    position: absolute;
    z-index: 3;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 1px solid var(--border-strong);
    border-radius: 99px;
    background: var(--bg-3);
    color: var(--text-1);
    line-height: 1;
    cursor: pointer;
  }
  .acts > button:hover { border-color: transparent; background: var(--accent); color: var(--accent-text); }
  .acts > .plus {
    gap: 3px;
    height: 22px;
    padding: 0 8px 0 5px;
    border-radius: var(--r-md);
    font-size: 11px;
    font-weight: 600;
    white-space: nowrap;
    opacity: 0;
    scale: var(--fine, 1);
    transform: scale(0.6);
    transition: opacity 0.14s, transform 0.2s var(--ease-out);
    pointer-events: none;
  }
  :global([data-box]:hover) .plus,
  :global([data-box]:focus-within) .plus,
  .picked .plus { opacity: 1; transform: none; pointer-events: auto; }
  .plus :global(svg) { color: var(--accent); }
  .plus:hover :global(svg) { color: inherit; }
  .plus.under { bottom: -12px; left: 50%; translate: -50%; transform-origin: top; }
  .plus.over { top: -12px; left: 50%; translate: -50%; transform-origin: bottom; }
  .plus.beside { top: calc(50% - 11px); left: calc(100% - 8px); transform-origin: left; }
  .tools {
    position: absolute;
    z-index: 3;
    top: 4px;
    right: 4px;
    display: flex;
    gap: 1px;
    padding: 1px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: var(--bg-1);
    scale: var(--fine, 1);
    transform-origin: top right;
    opacity: 0;
    transition: opacity 0.14s;
    pointer-events: none;
  }
  .tools button { display: grid; place-items: center; width: 24px; height: 24px; border-radius: var(--r-sm); color: var(--text-2); cursor: pointer; }
  .tools button:hover { background: var(--bg-3); color: var(--text-1); }
  :global([data-box]:hover) .tools,
  :global([data-box]:has(:focus-visible)) .tools { opacity: 1; pointer-events: auto; }
  .acts > .fold { right: 10px; bottom: -10px; gap: 5px; height: 20px; padding: 0 5px; font-size: 11px; font-weight: 650; }
  .acts > .fold.folded { padding: 0 5px 0 8px; }
  .fold:not(.folded) { opacity: 0; pointer-events: none; }
  :global([data-box]:hover) .fold,
  :global([data-box]:focus-within) .fold,
  .picked .fold { opacity: 1; pointer-events: auto; }
  em { color: var(--danger); font-style: normal; font-weight: 600; }
  .fold:hover em { color: inherit; }
  i { width: 7px; height: 7px; border-radius: 50%; background: var(--info); }
  i.argued { background: var(--warn); }
  .acts > .waiting { top: -10px; right: 66px; height: 20px; padding: 0 8px; border-style: dashed; font-size: 11px; }
</style>
