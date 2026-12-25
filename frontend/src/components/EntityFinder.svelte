<script>
  /**
   * Find one thing in the case to attach, among the types a connector accepts.
   *
   * A source can be a file, a map capture, a proof, a web page, a note or another
   * claim, and one list of all of them read as everything the case holds. So the
   * kinds the case actually has are chips above the list, each with its count, and
   * every row says what it is: its picture when it has one, its type, the kind of
   * file, its folder and the day it came in. The newest come first when asked, which
   * is where the source being cited usually is.
   *
   * Enter takes the marked row, and none is marked until something is typed or an arrow
   * pressed: a list just opened has been read by nobody.
   */
  import { api } from '../lib/api.js';
  import { buildCatalogQuery } from '../lib/catalog.js';
  import { entityIcon } from '../lib/entityIcon.js';
  import { entitySearchMatches } from '../lib/entitySearch.js';
  import { entityLabel } from '../lib/entityTypes.svelte.js';
  import { fileUrl } from '../lib/fileUrl.js';
  import { folderOf } from '../lib/folderTree.js';
  import { tick } from 'svelte';
  import Icon from './Icon.svelte';

  let {
    caseId,
    /** The types the connector accepts. */
    types = [],
    /** Ids already attached, left out of the list. */
    exclude = [],
    /** `-created` for newest first, or '' for the catalog's own order. */
    order = '',
    placeholder = 'Search the case…',
    label = 'Search the case',
    /** What is typed, for a caller that offers to file it when the case has none. */
    query = $bindable(''),
    onpick,
    /** Enter on a name nothing in the case has. */
    onnone,
    onclose,
    /** Drawn in place of the list, while what is typed is no name of the case's. */
    instead = null,
  } = $props();

  const PAGE = 30;
  let kind = $state('');
  let mediaKind = $state('');
  let rows = $state([]);
  let more = $state(false);
  let loading = $state(false);
  /** The case did not answer: what it holds by that name is not known. */
  let failed = $state(false);
  /** The marked row, -1 while nobody chose one. */
  let active = $state(-1);
  /** Enter pressed while the answer to what was typed is still on its way. */
  let entered = false;
  let summary = $state(null);
  let input = $state();
  let seq = 0;

  $effect(() => {
    if (!caseId) return;
    let live = true;
    api.get(`/api/cases/${caseId}/catalog/summary`)
      .then((body) => { if (live) summary = body; })
      .catch(() => {});
    return () => { live = false; };
  });

  /** The kinds worth a chip: the accepted types this case holds any of. */
  const kinds = $derived(
    types
      .map((type) => ({ type, label: entityLabel(type), count: Number(summary?.by_type?.[type] ?? 0) }))
      .filter((entry) => entry.count > 0)
  );

  const hidden = $derived(new Set(exclude));
  const shown = $derived(rows.filter((entity) => !hidden.has(entity.id)));

  $effect(() => {
    const term = query.trim();
    const wanted = kind ? [kind] : types;
    if (!caseId || !wanted.length || instead) return;
    const mine = ++seq;
    entered = false;
    if (!term) active = -1;
    loading = true;
    failed = false;
    api
      .get(buildCatalogQuery(caseId, { types: wanted, query: term || undefined, limit: PAGE, order, previews: true,
        ...(kind === 'media' && mediaKind ? { attr: 'kind', value: mediaKind } : {}),
      }))
      .then((page) => {
        if (mine !== seq) return;
        rows = page.items ?? [];
        more = Boolean(page.next_cursor);
        active = term ? 0 : -1;
        loading = false;
        if (entered) enter();
      })
      .catch(() => {
        if (mine !== seq) return;
        rows = [];
        loading = false;
        failed = true;
      });
  });

  // once more after the menu around it has moved to the end of the page: a field moved is blurred
  $effect(() => {
    const field = input;
    field?.focus();
    void tick().then(() => field?.isConnected && field.focus());
  });

  const day = (at) => {
    const date = new Date(at ?? '');
    return Number.isNaN(date.getTime())
      ? ''
      : date.toLocaleDateString('en-GB', { day: 'numeric', month: 'short', year: 'numeric' });
  };

  /** What a row is, in a few words: its type, the kind of file, where it is filed
   *  and when it came in. */
  function describe(entity) {
    const kindOfFile = entity.type === 'media' ? entity.attrs?.kind : '';
    const folder = folderOf(entity);
    return [
      entityLabel(entity.type),
      kindOfFile && kindOfFile !== 'file' ? kindOfFile : '',
      folder ? `in ${folder}` : '',
      day(entity.provenance?.at) ? `added ${day(entity.provenance?.at)}` : '',
    ].filter(Boolean).join(' · ');
  }

  function reason(entity) {
    if (!query.trim()) return null;
    const match = entitySearchMatches(entity, query)[0];
    return match && match.field !== 'label' ? match : null;
  }

  function pick(entity) {
    if (entity) onpick?.(entity);
  }

  function enter() {
    // the rows on screen answer to what was typed before
    entered = loading && Boolean(query.trim());
    if (entered || failed) return;
    if (!shown.length && query.trim()) onnone?.();
    else pick(shown[active]);
  }

  function onkeydown(event) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!shown.length) return;
      const step = event.key === 'ArrowDown' ? 1 : -1;
      active = active < 0 ? (step > 0 ? 0 : shown.length - 1) : (active + step + shown.length) % shown.length;
      input?.closest('.finder')?.querySelectorAll('[role="option"]')[active]?.scrollIntoView?.({ block: 'nearest' });
    } else if (event.key === 'Enter') {
      event.preventDefault();
      event.stopPropagation();
      enter();
    } else if (event.key === 'Escape' && onclose) {
      event.preventDefault();
      event.stopPropagation();
      onclose();
    }
  }
</script>

<div class="finder">
  <div class="search">
    <Icon name="search" size={13} />
    <input
      bind:this={input}
      type="search"
      dir="auto"
      autocomplete="off"
      aria-label={label}
      {placeholder}
      bind:value={query}
      {onkeydown}
    />
  </div>

  {#if instead}{@render instead()}{:else}
  {#if kinds.length > 1}
    <div class="kinds" role="group" aria-label="Kinds">
      <button class:on={!kind} aria-pressed={!kind} onclick={() => { kind = ''; mediaKind = ''; }}>All</button>
      {#each kinds as entry (entry.type)}
        <button class:on={kind === entry.type} aria-pressed={kind === entry.type} onclick={() => { kind = kind === entry.type ? '' : entry.type; mediaKind = ''; }}>
          {entry.label}<em>{entry.count}</em>
        </button>
      {/each}
    </div>
  {/if}

  {#if types.includes('media') && (!kind || kind === 'media')}
    <div class="kinds formats" role="group" aria-label="Media format">
      {#each [['image', 'Images'], ['video', 'Videos'], ['audio', 'Audio'], ['file', 'Other files']] as [value, name]}
        <button class:on={mediaKind === value} aria-pressed={mediaKind === value} onclick={() => { kind = 'media'; mediaKind = mediaKind === value ? '' : value; }}>{name}</button>
      {/each}
    </div>
  {/if}

  <ul class="rows" role="listbox" aria-label={label}>
    {#each shown as entity, index (entity.id)}
      {@const why = reason(entity)}
      <li
        role="option"
        aria-selected={index === active}
        class:active={index === active}
        onpointermove={() => { if (active >= 0) active = index; }}
        onpointerdown={(event) => { event.preventDefault(); pick(entity); }}
      >
        <span class="picture">
          {#if entity.thumb}
            <img src={entity.thumb.startsWith('data:') ? entity.thumb : fileUrl(caseId, entity.thumb)} alt="" loading="lazy" />
          {:else}
            <Icon name={entityIcon(entity)} size={14} />
          {/if}
        </span>
        <span class="text">
          <span class="name" dir="auto">{entity.label}</span>
          <small>{describe(entity)}{#if why} · <span dir="auto">{why.label}: {why.value}</span>{/if}</small>
        </span>
      </li>
    {:else}
      <li class="none">
        {#if loading}Searching…
        {:else if failed}The case could not be searched. Type again to retry.
        {:else if query.trim()}Nothing here by that name{kind ? ` among the ${entityLabel(kind).toLowerCase()} kind` : ''}
        {:else}Nothing of this kind in the case yet{/if}
      </li>
    {/each}
    {#if more && shown.length}
      <li class="none">More below these {shown.length}: type a few letters to narrow</li>
    {/if}
  </ul>
  {/if}
</div>

<style>
  .finder { display: flex; flex-direction: column; gap: 8px; min-width: 0; min-height: 0; max-height: inherit; }
  .search {
    display: flex; flex: 0 0 auto; align-items: center; gap: 8px; padding: 8px 10px; min-height: 36px; box-sizing: border-box;
    border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-3);
  }
  .search:focus-within { border-color: var(--accent); }
  .search input { flex: 1; min-width: 0; border: 0; background: none; color: var(--text-1); font: inherit; font-size: var(--fs-sm); outline: none; }
  .kinds { display: flex; flex: 0 0 auto; flex-wrap: wrap; gap: 6px; }
  .kinds button {
    display: inline-flex; align-items: center; gap: 5px; padding: 4px 9px; min-height: 28px;
    border: 1px solid var(--border); border-radius: 999px; background: none;
    color: var(--text-2); font-size: var(--fs-xs); cursor: pointer;
  }
  .kinds button.on { border-color: var(--accent); color: var(--text-1); background: var(--accent-soft); }
  .kinds em { color: var(--text-3); font-style: normal; font-size: 10px; }
  .rows { max-height: 300px; min-height: 0; overflow: auto; overscroll-behavior: contain; margin: 0; padding: 0; list-style: none; }
  .rows li {
    display: grid; grid-template-columns: 48px minmax(0, 1fr); align-items: center; gap: 10px;
    padding: 7px 6px; border-radius: var(--r-sm); cursor: pointer; color: var(--text-2);
  }
  .rows li:not(.none):hover, .rows li.active { background: var(--bg-3); color: var(--text-1); }
  .rows li.none { display: block; padding: 10px; color: var(--text-3); font-size: var(--fs-xs); text-align: center; cursor: default; }
  .picture {
    width: 48px; height: 36px; display: grid; place-items: center; overflow: hidden;
    border-radius: 3px; background: var(--bg-2); color: var(--text-3);
  }
  .picture img { width: 100%; height: 100%; object-fit: cover; }
  .text { display: grid; min-width: 0; }
  .name { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: var(--fs-sm); }
  .text small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-3); font-size: var(--fs-xs); }
</style>
