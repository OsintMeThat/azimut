<script>
  /**
   * The library beside an open note: its shelves as a tree, the note open marked, the
   * shelves above it opened. One press opens a note where it stands; the library's name
   * goes back to its cover, and so does To file when notes wait to be shelved.
   */
  import { tick } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import { deepIds, shelfIds, shelfPath, shelfTitles } from '../../lib/notes/libraries.js';

  let {
    library, folders, titles, known = null, note = null, shelf = null, toFile = 0,
    oncover = () => {}, onopen = () => {},
  } = $props();

  let opened = $state({});
  let nav = $state(null);

  // the shelves above the note open, each time the note or its shelf changes
  $effect(() => {
    const id = shelf;
    if (!id || !library) return;
    for (const above of shelfPath(library, id)) opened[above.id] = true;
  });

  // the note open in view in the tree, once drawn
  $effect(() => {
    void note; void shelf;
    tick().then(() => nav?.querySelector('.leaf.on')?.scrollIntoView({ block: 'nearest' }));
  });

  function count(one) {
    return deepIds(one, folders, known).length;
  }
</script>

{#snippet branch(one, depth)}
  {@const ids = shelfIds(one, folders, known)}
  {@const said = shelfTitles(ids.map((id) => titles.get(id) ?? 'Note'))}
  {@const open = Boolean(opened[one.id])}
  <div class="branch" style:--c={one.colour} style:--d={depth}>
    <button type="button" class="shelf" aria-expanded={open} onclick={() => (opened[one.id] = !open)}>
      <Icon name={open ? 'chevronDown' : 'chevronRight'} size={12} />
      {#if depth === 0}<i class="dot" aria-hidden="true"></i>{/if}
      <span class="name">{one.name}</span>
      <span class="count">{count(one)}</span>
    </button>
    {#if open}
      {#each ids as id, index (id)}
        <button type="button" class="leaf" class:on={id === note && one.id === shelf} title={titles.get(id) ?? ''}
          aria-current={id === note && one.id === shelf ? 'page' : undefined} onclick={() => onopen(id, one.id)}>{said[index]}</button>
      {/each}
      {#each one.shelves ?? [] as inner (inner.id)}{@render branch(inner, depth + 1)}{/each}
    {/if}
  </div>
{/snippet}

<nav class="library-tree" aria-label="Library" bind:this={nav}>
  <button type="button" class="cover" title="The library's cover" onclick={() => oncover()}>
    <Icon name="library" size={15} /><span>{library?.title ?? 'Library'}</span>
  </button>
  {#if toFile}
    <button type="button" class="to-file" title="Notes written since this library was made, on none of its shelves" onclick={() => oncover()}>
      <Icon name="inbox" size={13} /><span>To file</span><span class="pill">{toFile}</span>
    </button>
  {/if}
  {#each library?.shelves ?? [] as one (one.id)}{@render branch(one, 0)}{/each}
  {#if !library?.shelves?.length}<p class="empty">No shelf yet. Arrange the library from its cover.</p>{/if}
</nav>

<style>
  .library-tree {
    flex: 0 0 264px; min-width: 0; overflow: auto; padding: 0 6px 24px; border-right: 1px solid var(--border);
    background: var(--bg-1); display: flex; flex-direction: column; gap: 1px;
  }
  .cover {
    position: sticky; top: 0; z-index: 1; display: flex; align-items: center; gap: 8px; width: 100%; margin: 0 0 4px;
    padding: 12px 8px 8px; border: none; background: var(--bg-1); color: var(--text-1); font: inherit; font-weight: 650;
    font-size: var(--fs-md); text-align: left; cursor: pointer;
  }
  .cover span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .cover :global(svg) { color: var(--accent); flex: none; }
  .cover:hover { color: var(--accent); }
  .to-file {
    display: flex; align-items: center; gap: 7px; margin: 0 2px 8px; padding: 6px 9px; border: 1px dashed color-mix(in srgb, var(--accent) 50%, transparent);
    border-radius: var(--r-md); background: var(--accent-soft); color: var(--accent); font: inherit; font-size: var(--fs-xs); cursor: pointer;
  }
  .to-file .pill { margin-left: auto; }
  .pill {
    display: inline-grid; place-items: center; min-width: 18px; height: 17px; padding: 0 5px; border-radius: 999px;
    background: var(--accent); color: #1a1307; font-size: 10.5px; font-weight: 700;
  }
  .shelf {
    display: flex; align-items: center; gap: 6px; width: 100%; padding: 5px 8px 5px calc(6px + var(--d) * 12px); border: none;
    border-radius: var(--r-md); background: none; color: var(--text-1); font: inherit; font-size: var(--fs-sm); font-weight: 600;
    text-align: left; cursor: pointer;
  }
  .branch .branch .shelf { font-weight: 500; color: var(--text-2); }
  .shelf:hover, .leaf:hover { background: var(--bg-2); }
  .shelf :global(svg) { color: var(--text-3); flex: none; }
  .dot { flex: none; width: 7px; height: 7px; border-radius: 50%; background: var(--c); }
  .name { flex: 1; min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .count { color: var(--text-3); font-size: var(--fs-xs); font-weight: 400; font-variant-numeric: tabular-nums; }
  .leaf {
    display: block; width: 100%; padding: 4px 8px 4px calc(26px + var(--d) * 12px); border: none; border-left: 2px solid transparent;
    border-radius: var(--r-md); background: none; color: var(--text-2); font: inherit; font-size: var(--fs-sm); text-align: left;
    white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer;
  }
  .leaf.on { background: var(--accent-soft); color: var(--text-1); border-left-color: var(--accent); }
  .empty { margin: 8px; color: var(--text-3); font-size: var(--fs-xs); }
  .shelf:focus-visible, .leaf:focus-visible, .cover:focus-visible, .to-file:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
</style>
