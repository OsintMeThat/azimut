<script>
  /**
   * What is here: the eight kinds in two rows (or those `only` allows), each its glyph in its colour and
   * its name, opened where the photo was clicked. A number key picks the kind it shows, Escape or a press
   * elsewhere closes.
   *
   * With `tags`, **More precise…** (or a letter typed) opens OpenStreetMap's own words under them: a
   * search over the catalogue, grouped, each tag with how many the loaded area holds ("Water tower · 3
   * here"). A tag the area holds a few times tells the most and is marked so; one it holds nowhere is
   * dimmed, since it can only count against every place. The kinds stay the simple way.
   *
   * Beside the tags, **Filter** takes an Overpass tag filter (`[shop][name~"^BLA",i]`, a number compared,
   * a tag missing), checked as it is typed with how many the area holds, and a query pasted from Overpass
   * Turbo; **Script…** opens the script editor. Things a pasted query named wait at the top (`fromQuery`).
   */
  import { onMount, tick } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import { GROUND_KINDS, KINDS } from '../../lib/landmarks/clues.js';
  import { countText, GEOMETRY_OF, groupTags, humanTag, rareness, readCatalogue, readCounts, ROWS_MAX, searchTags } from '../../lib/landmarks/tags.js';
  import { cleanTag } from '../../lib/landmarks/draw.js';
  import { overpassApi } from '../../lib/landmarks/overpass.js';
  import { itemName } from '../../lib/landmarks/named.js';
  import QueryPaste from './QueryPaste.svelte';

  let {
    /** Where it opens in the pane, pixels: the point clicked. */
    x = 0,
    y = 0,
    /** The pane's size, so it opens inside it. */
    width = 0,
    height = 0,
    /** Whether it stays inside the pane (the photo clips what passes its edge); else it may stand over what is round it, kept on screen. */
    bounded = true,
    /** What it asks, above the kinds. */
    heading = 'What is here?',
    /** The kind on show, when it changes one. */
    current = null,
    /** The tag on show, when it changes one. */
    currentTag = null,
    /** The kinds offered, by id, when not all of them are. */
    only = null,
    /** Whether OpenStreetMap's tags are offered under the kinds. */
    tags = false,
    /**
     * The form of the clue the tag is for ('point', 'line', 'polygon'): the tags its geometry takes; null
     * for a pattern's thing, which may be of any geometry.
     */
    form = 'point',
    /** The loading of the area, by id, whose counts the tags show; none before the data is loaded. */
    prepared = null,
    /** What reads the tags (lib/landmarks/tags.js), handed in by tests. */
    read = { catalogue: readCatalogue, counts: readCounts },
    onpick = () => {},
    /** A tag picked: its catalogue entry; or a filter, a script or a pasted query's thing: `{ kind, filter | query | tag }`. */
    onpicktag = () => {},
    onclose = () => {},
    /** The search, for a pasted query to fill (state.svelte.js); none hides the paste. */
    search = null,
    /** The things a pasted query named, offered first: `{ kind, tag | filter, label }`. */
    fromQuery = [],
    /** Asked to open the script editor; none hides it. */
    onscript = null,
    /** The routes a filter is checked and counted by, handed in by tests. */
    filters = overpassApi,
    /** How long the typing rests before a filter is checked, milliseconds. */
    waitMs = 300,
  } = $props();

  /** Tags or a filter, in the precise view. */
  let way = $state('tags');
  let filterText = $state('');
  let filterSaid = $state.raw(null);
  let filterCount = $state.raw(null);
  let pasting = $state(false);
  let filterTimer = null;
  let filterSeq = 0;
  $effect(() => {
    const text = filterText.trim();
    clearTimeout(filterTimer);
    filterSaid = null;
    filterCount = null;
    if (way !== 'filter' || !text) return;
    filterTimer = setTimeout(async () => {
      const mine = ++filterSeq;
      try {
        const said = await filters.checkFilter(text);
        if (mine !== filterSeq) return;
        filterSaid = said;
        if (said?.ok && prepared) {
          const counted = await filters.countFilter(prepared, said.filter).catch(() => null);
          if (mine === filterSeq) filterCount = counted;
        }
      } catch (failure) {
        if (mine === filterSeq) filterSaid = { ok: false, error: failure?.message || 'could not be checked' };
      }
    }, waitMs);
    return () => clearTimeout(filterTimer);
  });
  /** A filter that reads, as the picker hands it on: its kind the one it reads as, refused when its shape is not the clue's. */
  const filterEntry = $derived.by(() => {
    if (!filterSaid?.ok) return null;
    const entry = { filter: filterSaid.filter, label: filterSaid.name || filterSaid.filter, kind: filterSaid.kind ?? null, readsAs: filterSaid.kind ?? null, geometry: filterSaid.geometry ?? null };
    return { ...entry, refused: entry.geometry ? misfit(entry) : '' };
  });

  const W = 268;
  const WIDE = 300;
  // a vehicle is offered only where it is asked for: traced from above
  const offered = $derived(only ? KINDS.filter((kind) => only.includes(kind.id)) : GROUND_KINDS);
  let box = $state();
  let boxHeight = $state(128);
  let precise = $state(false);
  let query = $state('');
  let input = $state();
  let entries = $state.raw([]);
  /** Every tag the catalogue and the area name, whatever their geometry: a tag typed is looked up there. */
  let known = $state.raw([]);
  let note = $state('');
  /** What a country pack would add here, in a line, while none is on this computer for the area. */
  let offer = $state('');
  let reading = $state(false);

  const w = $derived(precise ? WIDE : W);
  /** Where the pane stands on screen, for a picker free to stand past its edges. */
  let pane = $state(null);
  // beside the point, turned inward near the pane's edges
  const left = $derived(Math.max(8, Math.min(x + 14, (width || x + w + 22) - w - 8)));
  const top = $derived.by(() => {
    const wanted = y - Math.min(boxHeight, 140) / 2;
    if (!bounded && pane) {
      // kept on screen: its foot over the window's, its head under the window's top
      const lowest = (globalThis.innerHeight || 0) - 8 - pane.top - boxHeight;
      return Math.max(8 - pane.top, Math.min(wanted, lowest));
    }
    return Math.max(8, Math.min(wanted, (height || y + boxHeight) - boxHeight - 8));
  });

  onMount(() => {
    pane = box?.offsetParent?.getBoundingClientRect?.() ?? null;
    box?.querySelector('button')?.focus({ preventScroll: true });
  });

  /** The tags a clue of this form can name: a line's lines, an outline's areas, a point anything that stands; any for a pattern. */
  const fits = (entry) => !form || !entry.geometry || (form === 'point' ? entry.geometry !== 'line' : entry.geometry === GEOMETRY_OF[form]);
  /** Why a tag cannot be this clue's, in a line, or ''. */
  const misfit = (entry) => (fits(entry) ? '' : `${entry.label} is ${entry.geometry === 'line' ? 'a line' : entry.geometry === 'area' ? 'an outline' : 'a point'}: draw it as one`);

  async function openPrecise(first = '') {
    precise = true;
    query = first;
    await tick();
    input?.focus({ preventScroll: true });
    if (entries.length || reading) return;
    reading = true;
    try {
      const [all, here] = await Promise.all([read.catalogue(), read.counts(prepared)]);
      const counted = new Map(here.entries.map((entry) => [entry.tag, entry]));
      // once the area answered, a tag it does not list is one it holds nowhere
      const merged = all.map((entry) => counted.get(entry.tag) ?? (here.read ? { ...entry, count: 0 } : entry));
      for (const entry of here.entries) if (!all.some((one) => one.tag === entry.tag)) merged.push(entry);
      known = merged;
      entries = merged.filter(fits);
      offer = here.pack?.state === 'none' && here.pack.offer ? `Any other tag: ${here.pack.offer} has them all, under Map data.` : '';
      // one line under the list: the pack's offer says what the area's note would
      note = offer ? '' : here.note || (prepared ? '' : 'Load the map data to see how many the area holds.');
    } finally {
      reading = false;
    }
  }

  const counted = $derived(entries.some((entry) => Number.isFinite(entry.count)));
  /** What the list shows: a search typed ranked flat; none typed, the tags the area holds by group (or the first of the catalogue). */
  const shown = $derived.by(() => {
    if (query.trim()) return { flat: searchTags(entries, query).slice(0, ROWS_MAX), groups: [] };
    const base = counted ? entries.filter((entry) => entry.count > 0) : entries;
    const ordered = [...base].sort((a, b) => (rareness(a) === 'rare' ? 0 : 1) - (rareness(b) === 'rare' ? 0 : 1));
    return { flat: [], groups: groupTags(ordered.slice(0, ROWS_MAX)) };
  });
  /**
   * A `key=value` typed outside the list on show: the catalogue's own entry when it names it (its kind the
   * one the engine reads it as, refused when its geometry is not the clue's), else taken as it is, for a
   * country pack to read.
   */
  const typed = $derived.by(() => {
    const tag = cleanTag(query);
    if (!tag || entries.some((entry) => entry.tag === tag)) return null;
    const entry = known.find((one) => one.tag === tag);
    if (entry) return { ...entry, refused: misfit(entry) };
    return { tag, label: humanTag(tag), group: '', kind: null, readsAs: null, geometry: null, synonyms: [], source: '', refused: '' };
  });
  const empty = $derived(!reading && !typed && !shown.flat.length && !shown.groups.length);

  function onKey(event) {
    if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (precise && query) query = '';
      else onclose();
      return;
    }
    if (event.target === input) {
      if (event.key === 'Enter') {
        const first = typed ?? shown.flat[0] ?? shown.groups[0]?.entries[0];
        if (first && !first.refused) {
          event.preventDefault();
          onpicktag(first);
        }
      }
      return;
    }
    // typing in a field (the filter, a pasted query) is the field's own: no digit picks a kind, no letter searches
    if (event.target?.closest?.('input, textarea, select')) return;
    const n = Number(event.key);
    if (Number.isInteger(n) && n >= 1 && n <= offered.length) {
      event.preventDefault();
      event.stopPropagation();
      onpick(offered[n - 1].id);
      return;
    }
    // a letter typed asks for a tag by its name
    if (tags && event.key.length === 1 && /\p{L}/u.test(event.key) && !event.ctrlKey && !event.metaKey && !event.altKey) {
      event.preventDefault();
      event.stopPropagation();
      void openPrecise(event.key);
    }
  }

  function onWindowPointer(event) {
    if (box && !box.contains(event.target)) onclose();
  }

  const kindColour = (id) => KINDS.find((kind) => kind.id === id)?.colour ?? 'var(--text-2)';
</script>

<svelte:window onpointerdown={onWindowPointer} />

<div
  bind:this={box}
  bind:offsetHeight={boxHeight}
  class="lm-picker"
  class:precise
  style:left="{left}px"
  style:top="{top}px"
  style:width="{w}px"
  role="dialog"
  tabindex="-1"
  aria-label={heading}
  onkeydown={onKey}
>
  <p class="lm-picker-head">{heading}</p>
  <div class="lm-picker-kinds" role="group">
    {#each offered as kind, index (kind.id)}
      <button
        type="button"
        class="lm-kind"
        class:on={current === kind.id && !currentTag}
        style:--kind={kind.colour}
        title="{kind.title} ({index + 1})"
        onclick={() => onpick(kind.id)}
      >
        <span class="lm-kind-mark"><KindGlyph kind={kind.id} size={18} /></span>
        <span class="lm-kind-name">{kind.label}</span>
      </button>
    {/each}
  </div>
  {#if fromQuery.length}
    <div class="lm-picker-query" role="group" aria-label="From the query pasted">
      {#each fromQuery as thing, i (i)}
        <button type="button" class="lm-picker-chip" style:--kind={kindColour(thing.kind)} onclick={() => onpicktag(thing)} title="From the query pasted">
          <KindGlyph kind={thing.kind} size={12} /><span>{thing.label || itemName(thing, thing.kind)}</span>
        </button>
      {/each}
    </div>
  {/if}
  {#if tags}
    {#if !precise}
      <button type="button" class="lm-picker-more" onclick={() => openPrecise()} title="OpenStreetMap’s own words: a water tower, a school, a mosque">
        <Icon name="search" size={12} /><span>More precise…</span><span class="lm-picker-more-say">OSM tags</span>
      </button>
    {:else}
      <div class="lm-picker-ways" role="tablist" aria-label="How it is named">
        <button type="button" role="tab" aria-selected={way === 'tags'} class:on={way === 'tags'} onclick={() => (way = 'tags')}>Tags</button>
        <button type="button" role="tab" aria-selected={way === 'filter'} class:on={way === 'filter'} onclick={() => (way = 'filter')} title="An Overpass tag filter, as Overpass Turbo writes it">Filter</button>
        {#if onscript}
          <button type="button" onclick={() => onscript()} title="A whole Overpass query, guided or written by hand">Script…</button>
        {/if}
      </div>
    {/if}
    {#if precise && way === 'filter'}
      <div class="lm-picker-filter">
        <input class="input mono" bind:value={filterText} placeholder={'[shop][name~"^BLA",i]'} aria-label="Overpass filter" spellcheck="false" />
        {#if filterSaid && !filterSaid.ok}
          <p class="lm-picker-quiet bad" role="alert">{filterSaid.error}{Number.isFinite(filterSaid.at) ? ` (at ${filterSaid.at + 1})` : ''}</p>
        {:else if filterEntry}
          <p class="lm-picker-quiet">{filterSaid.says}</p>
          {#if filterCount}<p class="lm-picker-quiet">{Number(filterCount.count).toLocaleString('en-US')} in the area{filterCount.note ? ` · ${filterCount.note}` : ''}</p>{/if}
          {#if filterEntry.refused}<p class="lm-picker-quiet">{filterEntry.refused}.</p>{/if}
          <button type="button" class="lm-picker-use" disabled={Boolean(filterEntry.refused)} onclick={() => onpicktag(filterEntry)}>Use this filter</button>
        {:else if !filterText.trim()}
          <p class="lm-picker-quiet">Tags in brackets, a value, a pattern with ,i, a number compared: [building][height&gt;20].</p>
        {/if}
        {#if search}
          {#if pasting}
            <QueryPaste {search} api={filters} onclose={() => (pasting = false)} />
          {:else}
            <button type="button" class="lm-picker-link" onclick={() => (pasting = true)}>Paste an Overpass query…</button>
          {/if}
        {/if}
      </div>
    {:else if precise}
      <div class="lm-picker-search">
        <Icon name="search" size={12} />
        <input bind:this={input} bind:value={query} type="search" placeholder="A water tower, or key=value" aria-label="Search OpenStreetMap tags" spellcheck="false" />
      </div>
      <div class="lm-picker-list" role="listbox" aria-label="OpenStreetMap tags">
        {#if reading}
          <p class="lm-picker-quiet">Reading the tags…</p>
        {:else if empty}
          <p class="lm-picker-quiet">{query.trim() ? 'No tag goes by that name.' : entries.length ? 'The area holds none of these yet.' : 'No tags to offer here yet.'}</p>
        {/if}
        {#snippet row(entry)}
          {@const rare = rareness(entry)}
          <button
            type="button"
            role="option"
            aria-selected={currentTag === entry.tag}
            class="lm-tag-row {rare ?? ''}"
            class:on={currentTag === entry.tag}
            title="{entry.tag}{entry.source ? ` · ${entry.source}` : ''}{rare === 'rare' ? ' · rare here, so it tells more' : rare === 'none' ? ' · none mapped here: it would count against every place' : ''}"
            onclick={() => onpicktag(entry)}
          >
            <span class="lm-tag-glyph" style:color={kindColour(entry.kind)}>{#if entry.kind}<KindGlyph kind={entry.kind} size={13} />{:else}<Icon name="tag" size={12} />{/if}</span>
            <span class="lm-tag-label">{entry.label}</span>
            {#if countText(entry)}<span class="lm-tag-count">{countText(entry)}</span>{/if}
          </button>
        {/snippet}
        {#if typed}
          <button
            type="button"
            role="option"
            aria-selected="false"
            class="lm-tag-row typed"
            disabled={Boolean(typed.refused)}
            title={typed.refused || (typed.group ? `${typed.tag}${typed.source ? ` · ${typed.source}` : ''}` : `Search for ${typed.tag} as OpenStreetMap writes it: a country pack holds it`)}
            onclick={() => onpicktag(typed)}
          >
            <span class="lm-tag-glyph"><Icon name="tag" size={12} /></span>
            <span class="lm-tag-label" class:mono={!typed.group}>{typed.group ? typed.label : typed.tag}</span>
            <span class="lm-tag-count">{typed.refused ? 'not this shape' : typed.group ? countText(typed) || typed.tag : 'as typed'}</span>
          </button>
          {#if typed.refused}<p class="lm-picker-quiet">{typed.refused}.</p>{/if}
        {/if}
        {#each shown.flat as entry (entry.tag)}
          {@render row(entry)}
        {/each}
        {#each shown.groups as group (group.group)}
          <p class="lm-picker-group">{group.group}</p>
          {#each group.entries as entry (entry.tag)}
            {@render row(entry)}
          {/each}
        {/each}
      </div>
      {#if note}<p class="lm-picker-note">{note}</p>{/if}
      {#if offer}<p class="lm-picker-note offer"><Icon name="download" size={11} />{offer}</p>{/if}
    {/if}
  {/if}
</div>

<style>
  .lm-picker {
    position: absolute;
    z-index: 6;
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 8px;
    border-radius: var(--r-lg);
    background: color-mix(in srgb, var(--bg-1) 97%, transparent);
    box-shadow:
      0 0 0 1px var(--border-strong),
      var(--shadow-2);
    outline: none;
    animation: lm-pop var(--motion-pop) var(--ease-out);
  }
  @keyframes lm-pop {
    from {
      opacity: 0;
      transform: translateY(var(--motion-shift));
    }
  }
  .lm-picker-ways {
    display: flex;
    gap: 2px;
  }
  .lm-picker-ways button,
  .lm-picker-use,
  .lm-picker-link {
    height: 24px;
    padding: 0 8px;
    border: 1px solid transparent;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .lm-picker-ways button.on {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lm-picker-use {
    justify-self: start;
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lm-picker-use:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .lm-picker-link {
    justify-self: start;
    padding: 0;
    text-decoration: underline;
    text-decoration-color: var(--border-strong);
  }
  .lm-picker-quiet.bad {
    color: var(--danger);
  }
  .lm-picker-filter {
    display: grid;
    gap: 6px;
  }
  .lm-picker-filter input {
    width: 100%;
    height: 28px;
    font-size: 12px;
  }
  .lm-picker-query {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
  }
  .lm-picker-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 24px;
    padding: 0 8px;
    border: 1px solid color-mix(in srgb, var(--kind) 45%, var(--border));
    border-radius: 999px;
    background: transparent;
    color: var(--text-1);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .lm-picker-chip :global(svg) {
    color: var(--kind);
  }
  .lm-picker-head {
    margin: 0 2px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .lm-picker-kinds {
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    gap: 4px;
  }
  .lm-kind {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    min-width: 0;
    padding: 7px 2px 5px;
    border: 1px solid transparent;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      border-color var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-kind:hover,
  .lm-kind:focus-visible {
    outline: none;
    background: color-mix(in srgb, var(--kind) 14%, transparent);
    border-color: color-mix(in srgb, var(--kind) 45%, transparent);
    color: var(--text-1);
  }
  .lm-kind.on {
    border-color: var(--kind);
    color: var(--text-1);
  }
  .lm-kind-mark {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: color-mix(in srgb, var(--kind) 18%, transparent);
    color: var(--kind);
  }
  .lm-kind-name {
    max-width: 100%;
    overflow: hidden;
    font-size: 11px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-picker-more {
    display: flex;
    align-items: center;
    gap: 7px;
    white-space: nowrap;
    text-align: left;
    height: 30px;
    padding: 0 9px;
    border: none;
    border-top: 1px solid var(--border);
    border-radius: 0 0 var(--r-md) var(--r-md);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .lm-picker-more:hover,
  .lm-picker-more:focus-visible {
    outline: none;
    background: color-mix(in srgb, var(--text-1) 6%, transparent);
  }
  .lm-picker-more :global(svg) {
    color: var(--text-2);
  }
  .lm-picker-more-say {
    margin-left: auto;
    color: var(--text-3);
  }
  .lm-picker-search {
    display: flex;
    align-items: center;
    gap: 7px;
    height: 30px;
    padding: 0 9px;
    border-radius: var(--r-md);
    background: var(--bg-0);
    box-shadow: inset 0 0 0 1px var(--border);
    color: var(--text-2);
  }
  .lm-picker-search:focus-within {
    box-shadow: inset 0 0 0 1px var(--accent);
  }
  .lm-picker-search input {
    flex: 1;
    min-width: 0;
    border: none;
    outline: none;
    background: transparent;
    color: var(--text-1);
    font: inherit;
    font-size: var(--fs-xs);
  }
  .lm-picker-list {
    display: flex;
    flex-direction: column;
    max-height: 232px;
    overflow-y: auto;
    margin: 0 -4px;
    padding: 0 4px;
  }
  .lm-picker-group {
    margin: 8px 6px 3px;
    color: var(--text-3);
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
  .lm-picker-group:first-child {
    margin-top: 2px;
  }
  .lm-tag-row {
    display: flex;
    flex: none;
    align-items: center;
    gap: 8px;
    height: 28px;
    padding: 0 8px;
    border: none;
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    font-size: var(--fs-xs);
    text-align: left;
    cursor: pointer;
  }
  .lm-tag-row:hover:not(:disabled),
  .lm-tag-row:focus-visible {
    outline: none;
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-tag-row:disabled {
    color: var(--text-3);
    cursor: default;
  }
  .lm-tag-row.on {
    background: var(--accent-soft);
  }
  .lm-tag-glyph {
    display: grid;
    flex: none;
    place-items: center;
    width: 16px;
  }
  .lm-tag-label {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-tag-count {
    flex: none;
    color: var(--text-2);
    font-variant-numeric: tabular-nums;
  }
  /* a few in the area: what tells the most, in the same green the clue list says rare in */
  .lm-tag-row.rare .lm-tag-count {
    color: var(--ok);
    font-weight: 600;
  }
  .lm-tag-row.none {
    color: var(--text-3);
  }
  .lm-tag-row.none .lm-tag-count {
    color: var(--text-3);
  }
  .lm-picker-quiet,
  .lm-picker-note {
    margin: 4px 6px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .lm-picker-note {
    margin: 0 2px;
  }
  .lm-picker-note.offer {
    display: flex;
    align-items: flex-start;
    gap: 6px;
    color: var(--text-2);
  }
  .lm-picker-note.offer :global(svg) {
    flex: none;
    margin-top: 2px;
  }
</style>
