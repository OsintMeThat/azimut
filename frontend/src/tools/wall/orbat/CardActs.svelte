<script>
  /**
   * What is done from a card of a tree without opening anything: add one over, beside or under it,
   * fold or open what is under it, read what is proposed for it. The buttons come with the pointer
   * or the keyboard; a folded branch keeps its count in sight.
   */
  import Icon from '../../../components/Icon.svelte';

  let {
    name,
    /** The card has the Tab key, and its small buttons with it. */
    active = false,
    picked = false,
    /** `[{ where: 'over' | 'beside' | 'under', title }]` */
    adds = [],
    /** `{ folded, title, count, lost, news, disputed }`, null when nothing is under it. */
    branch = null,
    waiting = [],
    onadd,
    onfold,
    onwaiting,
  } = $props();

  const tab = $derived(active ? 0 : -1);
</script>

<div class="acts" class:picked>
  {#each adds as add (add.where)}
    <button type="button" class="plus {add.where}" tabindex={tab} title={add.title} aria-label="{add.title}: {name}" onclick={(event) => onadd(add.where, event)}><Icon name="plus" size={12} /></button>
  {/each}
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
  button {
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
  button:hover { border-color: transparent; background: var(--accent); color: var(--accent-text); }
  .plus {
    width: 21px;
    height: 21px;
    opacity: 0;
    transform: scale(0.6);
    transition: opacity 0.14s, transform 0.2s var(--ease-out);
    pointer-events: none;
  }
  :global([data-box]:hover) .plus,
  :global([data-box]:focus-within) .plus,
  .picked .plus { opacity: 1; transform: none; pointer-events: auto; }
  .under { bottom: -11px; left: calc(50% - 10.5px); }
  .over { top: -11px; left: calc(50% - 10.5px); }
  .beside { top: calc(50% - 10.5px); right: -11px; }
  .fold { right: 10px; bottom: -10px; gap: 5px; height: 20px; padding: 0 5px; font-size: 11px; font-weight: 650; }
  .fold.folded { padding: 0 5px 0 8px; }
  .fold:not(.folded) { opacity: 0; pointer-events: none; }
  :global([data-box]:hover) .fold,
  :global([data-box]:focus-within) .fold,
  .picked .fold { opacity: 1; pointer-events: auto; }
  em { color: var(--danger); font-style: normal; font-weight: 600; }
  .fold:hover em { color: inherit; }
  i { width: 7px; height: 7px; border-radius: 50%; background: var(--info); }
  i.argued { background: var(--warn); }
  .waiting { top: -10px; right: 10px; height: 20px; padding: 0 8px; border-style: dashed; font-size: 11px; }
</style>
