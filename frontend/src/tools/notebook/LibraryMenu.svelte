<script>
  /**
   * Which library the Notebook reads the case in: Folders, which the case's folders make,
   * and each library the analyst made, the one open ticked. Each of the analyst's can be
   * duplicated, renamed in place or deleted (a second press confirms; the Trash gives it
   * back). New library starts another.
   */
  import Icon from '../../components/Icon.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import { FOLDERS, MAX_TITLE } from '../../lib/notes/libraries.js';

  let {
    libraries = [], current = FOLDERS, countOf = () => 0, guide = undefined,
    onpick = () => {}, onnew = () => {}, onduplicate = () => {}, onrename = () => {}, ondelete = () => {},
  } = $props();

  let anchor = $state(null);
  let renaming = $state(null); // { id, value }
  let deleting = $state(null);

  const shown = $derived(libraries.find((one) => one.id === current) ?? libraries.find((one) => one.id === FOLDERS));

  function close() {
    anchor = null;
    renaming = null;
    deleting = null;
  }

  function saved(when) {
    if (!when) return '';
    const day = new Date(when);
    return Number.isNaN(day.getTime()) ? '' : `saved ${day.toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}`;
  }

  function said(one) {
    if (one.builtIn) return 'Your folders, as they are';
    const shelves = (one.shelves ?? []).length;
    const notes = countOf(one);
    const parts = [`${shelves} ${shelves === 1 ? 'shelf' : 'shelves'}`, `${notes} note${notes === 1 ? '' : 's'}`, one.edition === 'public' ? 'public' : 'internal', saved(one.updated_at)];
    return parts.filter(Boolean).join(' · ');
  }

  function commit() {
    const value = renaming?.value.trim();
    const one = libraries.find((item) => item.id === renaming?.id);
    renaming = null;
    if (one && value && value !== one.title) onrename(one, value.slice(0, MAX_TITLE));
  }
</script>

<button type="button" class="btn btn-sm switch" aria-haspopup="menu" aria-expanded={Boolean(anchor)} data-guide={guide}
  title="The libraries of this case: each its own order to read the notes in"
  onclick={(event) => (anchor = anchor ? null : event.currentTarget)}>
  <Icon name="library" size={15} /><span>{shown?.title ?? 'Folders'}</span><Icon name="chevronDown" size={13} />
</button>

{#if anchor}
  <FloatingMenu {anchor} width={420} label="Libraries" onclose={close}>
    <p class="head">Libraries of this case</p>
    {#each libraries as one (one.id)}
      <div class="row" class:on={one.id === current}>
        {#if renaming?.id === one.id}
          <div class="main">
            <Icon name="edit" size={15} />
            <!-- svelte-ignore a11y_autofocus -->
            <input class="input name-field" bind:value={renaming.value} maxlength={MAX_TITLE} aria-label="Library name" autofocus
              onkeydown={(event) => { if (event.key === 'Enter') commit(); if (event.key === 'Escape') { event.stopPropagation(); renaming = null; } }}
              onblur={commit} />
          </div>
        {:else}
          <button type="button" class="main" role="menuitemradio" aria-checked={one.id === current} onclick={() => { close(); onpick(one.id); }}>
            <Icon name={one.id === current ? 'check' : one.builtIn ? 'folder' : 'library'} size={15} />
            <span class="title">{one.title}</span>
            <span class="said">{said(one)}</span>
          </button>
          {#if !one.builtIn}
            <div class="acts" class:keep={deleting === one.id}>
              {#if deleting === one.id}
                <button type="button" class="btn btn-sm danger" onclick={() => { close(); ondelete(one); }}>Delete it</button>
              {:else}
                <button type="button" class="icon" title="Duplicate" aria-label={`Duplicate ${one.title}`} onclick={() => { close(); onduplicate(one); }}>
                  <Icon name="copy" size={14} /></button>
                <button type="button" class="icon" title="Rename" aria-label={`Rename ${one.title}`} onclick={() => (renaming = { id: one.id, value: one.title })}>
                  <Icon name="edit" size={14} /></button>
                <button type="button" class="icon danger" title="Delete the library, its notes stay" aria-label={`Delete ${one.title}`}
                  onclick={() => (deleting = one.id)}><Icon name="trash" size={14} /></button>
              {/if}
            </div>
          {/if}
        {/if}
      </div>
    {/each}
    <div class="sep" role="presentation"></div>
    <button type="button" class="action accent" role="menuitem" onclick={() => { close(); onnew(); }}><Icon name="plus" size={15} /> New library</button>
  </FloatingMenu>
{/if}

<style>
  .switch { gap: 6px; font-weight: 600; max-width: 280px; }
  .switch span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .switch :global(svg:first-child) { color: var(--accent); }
  .head { margin: 4px 8px 6px; color: var(--text-3); font-size: 10.5px; font-weight: 650; letter-spacing: .08em; text-transform: uppercase; }
  .row { display: flex; align-items: center; border-radius: var(--r-md); }
  .row:hover { background: var(--bg-3); }
  .main {
    flex: 1; min-width: 0; display: grid; grid-template-columns: 20px 1fr; column-gap: 8px; align-items: center; padding: 7px 8px;
    border: none; background: none; color: var(--text-1); font: inherit; text-align: left; cursor: pointer;
  }
  .main :global(svg) { grid-row: span 2; color: var(--text-3); }
  .row.on .main :global(svg) { color: var(--accent); }
  .title { font-weight: 600; font-size: var(--fs-sm); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .said { color: var(--text-3); font-size: var(--fs-xs); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .name-field { grid-row: span 2; height: 28px; }
  .acts { display: flex; gap: 2px; padding-right: 6px; opacity: 0; }
  .row:hover .acts, .row:focus-within .acts, .acts.keep { opacity: 1; }
  .icon { display: inline-grid; place-items: center; width: 26px; height: 26px; border: none; border-radius: var(--r-md); background: none; color: var(--text-2); cursor: pointer; }
  .icon:hover { background: var(--bg-2); color: var(--text-1); }
  .icon.danger:hover, .danger { color: var(--danger); }
  .sep { height: 1px; margin: 6px 4px; background: var(--border); }
  .action {
    display: flex; align-items: center; gap: 8px; width: 100%; padding: 8px 10px; border: none; border-radius: var(--r-md);
    background: none; color: var(--text-1); font: inherit; font-size: var(--fs-sm); text-align: left; cursor: pointer;
  }
  .action:hover { background: var(--bg-3); }
  .action.accent { color: var(--accent); font-weight: 600; }
</style>
