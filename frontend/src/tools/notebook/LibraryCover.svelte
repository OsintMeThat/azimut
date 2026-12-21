<script>
  /**
   * A library's cover: who it is for, what it holds, Start reading, and its shelves, each
   * a card listing its notes in the order they are read. Notes written since the library
   * was made and on none of its shelves wait in To file, to be shelved or left out.
   *
   * **Arrange** turns the cover into the place a library is built: the case's notes and
   * folders on the right, to drag onto a shelf (a folder becomes a shelf that follows it),
   * shelves dragged to reorder, notes dragged between shelves or off one, names changed in
   * place. Nothing in the case's folders moves, and every change is saved as it is made
   * (`lib/notes/libraries.svelte.js`). Folders, the library the folders make, is read here
   * and not arranged: Make a library starts one from it.
   */
  import Icon from '../../components/Icon.svelte';
  import FloatingMenu from '../../components/FloatingMenu.svelte';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { toast } from '../../lib/state.svelte.js';
  import { foldText } from '../../lib/textFold.js';
  import {
    COLOURS, MAX_DEPTH, MAX_SHELVES, childFolders, clone, deepIds, duration, findShelf, fitShelves, folderShelf, foldedSaid, isInside, leaf,
    minutes, moveShelf, newShelfId, nextColour, putOn, readingOrder, shelfCount, shelfIds, shelfTitles, takeOff, walk,
  } from '../../lib/notes/libraries.js';

  let {
    caseId, library, rows = [], folders, paths = [], known = null, titles, toFile = [], last = null, arranging = false,
    saveError = '',
    onopen = () => {}, onchange = () => {}, onarrange = () => {}, onexport = () => {}, onfromfolders = () => {},
  } = $props();

  let expanded = $state({});
  let showAllToFile = $state(false);
  let filter = $state('');
  let openFolders = $state({});
  let shelfMenu = $state(null); // { id, anchor }
  let renaming = $state(null); // shelf id, or 'title' / 'description'
  let renameValue = $state('');
  let fresh = $state(null); // a shelf just made, to name at once

  const built = $derived(Boolean(library?.builtIn));
  const byId = $derived(new Map(rows.map((row) => [row.id, row])));
  const order = $derived(readingOrder(library, folders, known));
  const words = $derived(order.reduce((sum, { id }) => sum + (byId.get(id)?.words ?? 0), 0));
  const pictures = $derived(order.reduce((sum, { id }) => sum + (byId.get(id)?.pictures ?? 0), 0));
  const onShelf = $derived(new Map(order.map(({ id, shelf }) => [id, shelf])));
  const hero = $derived(order.map(({ id }) => byId.get(id)?.cover).filter(Boolean).filter((one, at, all) => all.indexOf(one) === at).slice(0, 7));
  const toFileGroups = $derived.by(() => {
    const groups = new Map();
    for (const id of toFile) {
      const folder = byId.get(id)?.folder ?? '';
      if (!groups.has(folder)) groups.set(folder, []);
      groups.get(folder).push(id);
    }
    return [...groups].sort(([a], [b]) => a.localeCompare(b, undefined, { numeric: true }));
  });

  // -- changes -----------------------------------------------------------------------------------

  /** Change a copy of the library and hand it up to be shown and saved; `undo` offers it back. */
  function edit(change, said = '', undo = false) {
    if (built) return;
    const before = library;
    const next = clone(library);
    if (change(next) === false) return;
    onchange(next);
    if (said) toast(said, 'info', undo ? 7000 : 3200, undo ? { label: 'Undo', onClick: () => onchange(before) } : null);
  }

  /** A name field just shown takes the keys, its words selected to type over. */
  function focusNow(node) {
    const timer = setTimeout(() => { node.focus(); node.select(); }, 0);
    return { destroy: () => clearTimeout(timer) };
  }

  function startRename(what, value) {
    renaming = what;
    renameValue = value;
  }

  function commitRename() {
    const what = renaming;
    const value = renameValue.trim();
    renaming = null;
    if (!what || !value) return;
    edit((next) => {
      if (what === 'title') next.title = value;
      else if (what === 'description') next.description = value;
      else {
        const hit = findShelf(next, what);
        if (!hit || hit.shelf.name === value) return false;
        hit.shelf.name = value;
      }
    });
  }

  function cannotHold(parent) {
    return parent ? 'Shelves nest four deep at most' : `A library holds ${MAX_SHELVES} shelves at most`;
  }

  function newShelf(inside = null) {
    if (shelfCount(library) >= MAX_SHELVES) { toast(cannotHold(null), 'warn'); return; }
    const id = newShelfId();
    edit((next) => {
      const parent = inside ? findShelf(next, inside) : null;
      if (parent && parent.depth + 1 >= MAX_DEPTH) return false;
      const shelf = { id, name: 'New shelf', colour: parent?.shelf.colour ?? nextColour(next), follows: null, notes: [], hidden: [], shelves: [] };
      (parent ? parent.shelf.shelves : next.shelves).push(shelf);
    });
    fresh = id;
  }

  $effect(() => {
    if (!fresh || !findShelf(library, fresh)) return;
    const id = fresh;
    fresh = null;
    startRename(id, 'New shelf');
  });

  function shelfName(id) {
    return findShelf(library, id)?.shelf.name ?? 'the shelf';
  }

  // -- drag and drop -----------------------------------------------------------------------------

  let drag = null; // { kind: 'note' | 'folder' | 'shelf', id, path, from }
  let marked = $state(null); // { key, how }: what the pointer would drop on, and where

  function dragStart(event, what) {
    if (!arranging || built) return;
    drag = what;
    try { event.dataTransfer.setData('text/plain', what.id ?? what.path ?? ''); } catch { /* some browsers refuse; the drag goes on */ }
    event.dataTransfer.effectAllowed = 'copyMove';
    event.stopPropagation();
  }

  function dragEnd() {
    drag = null;
    marked = null;
  }

  /** Where a drop would land under the pointer, or null. */
  function target(event) {
    if (!drag) return null;
    const at = event.target.closest?.('[data-drop]');
    if (!at) return null;
    if (at.dataset.drop === 'new') return drag.kind === 'shelf' ? null : { kind: 'new', key: 'new', how: 'into' };
    const shelfId = at.dataset.shelf;
    if (drag.kind === 'shelf') {
      const box = event.target.closest('[data-box]');
      if (!box || box.dataset.box === drag.id || isInside(library, drag.id, box.dataset.box)) return null;
      const rect = box.getBoundingClientRect();
      const wide = box.dataset.wide === '1';
      const after = wide ? event.clientX > rect.left + rect.width / 2 : event.clientY > rect.top + rect.height / 2;
      return { kind: 'shelf', shelf: box.dataset.box, after, key: `box:${box.dataset.box}`, how: wide ? (after ? 'right' : 'left') : (after ? 'after' : 'before') };
    }
    const row = event.target.closest('[data-row]');
    if (row && drag.kind === 'note' && row.dataset.shelf === shelfId) {
      const rect = row.getBoundingClientRect();
      const after = event.clientY > rect.top + rect.height / 2;
      return { kind: 'row', shelf: shelfId, ref: row.dataset.row, after, key: `row:${shelfId}:${row.dataset.row}`, how: after ? 'after' : 'before' };
    }
    return { kind: 'into', shelf: shelfId, key: `box:${shelfId}`, how: 'into' };
  }

  function dragOver(event) {
    const hit = target(event);
    if (!hit) { marked = null; return; }
    event.preventDefault();
    event.dataTransfer.dropEffect = event.ctrlKey || event.metaKey ? 'copy' : 'move';
    if (marked?.key !== hit.key || marked?.how !== hit.how) marked = { key: hit.key, how: hit.how };
  }

  function drop(event) {
    const hit = target(event);
    const what = drag;
    marked = null;
    drag = null;
    if (!hit || !what) return;
    event.preventDefault();
    land(what, hit, event.ctrlKey || event.metaKey);
  }

  /** A note, a folder or a shelf put where a drop or the Put menu says; returns the shelf it landed on, or ''. */
  function land(what, hit, copy = false) {
    if (what.kind === 'shelf') {
      edit((next) => moveShelf(next, what.id, hit.shelf, hit.after) || false);
      return '';
    }
    if (what.kind === 'folder') {
      let folded = -1;
      edit((next) => {
        const room = MAX_SHELVES - shelfCount(next);
        const parent = hit.kind === 'new' ? null : findShelf(next, hit.shelf);
        if (hit.kind !== 'new' && !parent) return false;
        if (room <= 0 || (parent && parent.depth + 1 >= MAX_DEPTH)) { toast(cannotHold(parent), 'warn'); return false; }
        const made = [folderShelf(what.path, parent?.shelf.colour ?? nextColour(next), paths)];
        folded = fitShelves(made, folders, { depth: parent ? parent.depth + 1 : 0, room });
        (parent ? parent.shelf.shelves : next.shelves).push(...made);
      });
      if (folded < 0) return '';
      const said = `${leaf(what.path)} is a shelf now. Notes written in that folder land on it.`;
      toast(folded ? `${said} ${foldedSaid(folded)}` : said, 'info', folded ? 7000 : 3200);
      return leaf(what.path);
    }
    const title = titles.get(what.id) ?? 'The note';
    const elsewhere = onShelf.get(what.id);
    let landed = '';
    edit((next) => {
      let shelf;
      if (hit.kind === 'new') {
        shelf = { id: newShelfId(), name: 'New shelf', colour: nextColour(next), follows: null, notes: [], hidden: [], shelves: [] };
        next.shelves.push(shelf);
        fresh = shelf.id;
      } else {
        shelf = findShelf(next, hit.shelf)?.shelf;
      }
      if (!shelf) return false;
      if (what.from && !copy && what.from !== shelf.id) {
        const from = findShelf(next, what.from);
        if (from) takeOff(from.shelf, what.id, folders);
      }
      putOn(shelf, what.id, folders, hit.kind === 'row' ? hit.ref : null, hit.after);
      landed = shelf.name;
    });
    if (!what.from && landed) {
      const also = elsewhere && elsewhere.name !== landed ? ` It is also on ${elsewhere.name}.` : '';
      toast(`${title} is on ${landed}.${also}`, 'info', 3200);
    }
    return landed;
  }

  // -- the Put menu: what a drag does, from the keyboard ---------------------------------------

  let putMenu = $state(null); // { what: { kind: 'note' | 'folder', id, path, from }, anchor, open }

  function openPut(event, what, open = false) {
    if (!arranging || built) return;
    event.preventDefault();
    event.stopPropagation();
    putMenu = putMenu?.anchor === event.currentTarget ? null : { what, anchor: event.currentTarget, open };
  }

  function putInto(shelfId) {
    const { what, anchor } = putMenu;
    putMenu = null;
    const landed = land(what, shelfId ? { kind: 'into', shelf: shelfId } : { kind: 'new' });
    if (landed && what.from) toast(`${titles.get(what.id) ?? 'The note'} is on ${landed} now.`, 'info', 3200);
    if (anchor?.isConnected) anchor.focus();
  }

  /** Every shelf, its depth with it, for the Put menu. */
  const everyShelf = $derived.by(() => {
    const out = [];
    walk(library?.shelves, (shelf, depth) => out.push({ shelf, depth }));
    return out;
  });

  /** A menu's items take the keys: the first one focused, the arrows, Home and End move between them. */
  function menuKeys(node) {
    const items = () => [...node.querySelectorAll('[role="menuitem"]')];
    const timer = setTimeout(() => items()[0]?.focus(), 0);
    const key = (event) => {
      const all = items();
      const at = all.indexOf(document.activeElement);
      const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[event.key];
      if (to === undefined || !all.length) return;
      event.preventDefault();
      all[(to + all.length) % all.length].focus();
    };
    node.addEventListener('keydown', key);
    return { destroy: () => { clearTimeout(timer); node.removeEventListener('keydown', key); } };
  }

  /** Arrow keys instead of a drag: a note up or down its shelf. */
  function rowKeys(event, shelfId, id) {
    if (!arranging || built || !event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
    event.preventDefault();
    edit((next) => {
      const shelf = findShelf(next, shelfId)?.shelf;
      if (!shelf) return false;
      const ids = shelfIds(shelf, folders, known);
      const at = ids.indexOf(id);
      const to = event.key === 'ArrowUp' ? at - 1 : at + 1;
      if (at < 0 || to < 0 || to >= ids.length) return false;
      putOn(shelf, id, folders, ids[to], event.key === 'ArrowDown');
    });
  }

  /** Where a drop on this key would land ('into', 'before', 'after', 'left', 'right'), or ''. */
  function mark(key) {
    return marked?.key === key ? marked.how : '';
  }

  // -- the case's notes, to drag from ------------------------------------------------------------

  const drawerHits = $derived.by(() => {
    const words = foldText(filter.trim());
    if (!words) return null;
    return rows.filter((row) => foldText(`${row.title} ${row.folder ?? ''}`).includes(words))
      .sort((a, b) => a.title.localeCompare(b.title, undefined, { numeric: true })).slice(0, 150);
  });
  const deepFolderCount = (path) => rows.filter((row) => row.folder === path || String(row.folder ?? '').startsWith(`${path}/`)).length;
</script>

<svelte:window ondragend={dragEnd} />

{#snippet row(id, shelf, index, said)}
  {@const how = mark(`row:${shelf.id}:${id}`)}
  <li class="row" class:mark-before={how === 'before'} class:mark-after={how === 'after'} data-row={id} data-shelf={shelf.id}
    draggable={arranging && !built ? 'true' : undefined}
    ondragstart={(event) => dragStart(event, { kind: 'note', id, from: shelf.id })}>
    {#if arranging && !built}<span class="grip" aria-hidden="true"><Icon name="grip" size={12} /></span>{:else}<span class="num">{index + 1}</span>{/if}
    <button type="button" class="row-title" draggable="false" title={titles.get(id)} onclick={() => onopen(id, shelf.id)}
      onkeydown={(event) => rowKeys(event, shelf.id, id)}>{said}</button>
    <span class="row-time">{minutes(rows.find((one) => one.id === id)?.words)} min</span>
    {#if arranging && !built}
      <button type="button" class="row-off" title="Put on another shelf" aria-label={`Put ${titles.get(id)} on another shelf`} aria-haspopup="menu"
        onclick={(event) => openPut(event, { kind: 'note', id, from: shelf.id })}><Icon name="move" size={12} /></button>
      <button type="button" class="row-off off" title="Off the shelf, still in the case" aria-label={`Take ${titles.get(id)} off ${shelf.name}`}
        onclick={() => edit((next) => { const hit = findShelf(next, shelf.id); if (hit) takeOff(hit.shelf, id, folders); }, 'Off the shelf. It stays in the case.', true)}>
        <Icon name="x" size={12} /></button>
    {/if}
  </li>
{/snippet}

{#snippet rowsOf(shelf, limit)}
  {@const ids = shelfIds(shelf, folders, known)}
  {@const said = shelfTitles(ids.map((id) => titles.get(id) ?? 'Note'))}
  <ol class="rows" data-drop="into" data-shelf={shelf.id}>
    {#each ids.slice(0, limit) as id, index (id)}{@render row(id, shelf, index, said[index])}{/each}
    {#if arranging && !built && !ids.length && !shelf.shelves?.length}<li class="empty-drop">Drop notes here</li>{/if}
  </ol>
{/snippet}

{#snippet inner(shelf, open)}
  {@const how = mark(`box:${shelf.id}`)}
  <section class="inner" class:mark-into={how === 'into'} class:mark-before={how === 'before'} class:mark-after={how === 'after'}
    data-box={shelf.id} data-drop="into" data-shelf={shelf.id}>
    <!-- svelte-ignore a11y_no_static_element_interactions (the shelf's menu moves it from the keyboard) -->
    <div class="inner-head" draggable={arranging && !built ? 'true' : undefined}
      ondragstart={(event) => dragStart(event, { kind: 'shelf', id: shelf.id })}>
      <Icon name={shelf.follows ? 'folder' : 'library'} size={13} />
      {#if renaming === shelf.id}
        <input class="input rename" bind:value={renameValue} maxlength="120" use:focusNow aria-label="Shelf name" onblur={commitRename}
          onkeydown={(event) => { if (event.key === 'Enter') commitRename(); if (event.key === 'Escape') renaming = null; }} />
      {:else}
        <span class="inner-name" title={shelf.follows ? `Follows the folder ${shelf.follows}` : ''}>{shelf.name}</span>
      {/if}
      <span class="count">{deepIds(shelf, folders, known).length}</span>
      {#if arranging && !built}
        <button type="button" class="icon" title="Shelf" aria-label={`${shelf.name}: shelf actions`}
          onclick={(event) => (shelfMenu = { id: shelf.id, anchor: event.currentTarget })}><Icon name="more" size={13} /></button>
      {/if}
    </div>
    {#if open}{@render rowsOf(shelf, Infinity)}{/if}
    {#each shelf.shelves ?? [] as one (one.id)}{@render inner(one, open)}{/each}
  </section>
{/snippet}

{#snippet card(shelf, index)}
  {@const ids = deepIds(shelf, folders, known)}
  {@const own = shelfIds(shelf, folders, known).length}
  {@const open = arranging || Boolean(expanded[shelf.id])}
  {@const limit = open ? Infinity : shelf.shelves?.length ? 4 : 7}
  {@const hidden = Math.max(0, own - limit) + (open ? 0 : (shelf.shelves ?? []).reduce((sum, one) => sum + deepIds(one, folders, known).length, 0))}
  {@const shots = ids.map((id) => byId.get(id)?.cover).filter(Boolean).filter((one, at, all) => all.indexOf(one) === at).slice(0, 4)}
  {@const how = mark(`box:${shelf.id}`)}
  <article class="shelf" class:mark-into={how === 'into'} class:mark-left={how === 'left'} class:mark-right={how === 'right'}
    style:--c={shelf.colour} data-box={shelf.id} data-wide="1" data-drop="into" data-shelf={shelf.id}>
    <header class="shelf-cover">
      {#if shots.length}<div class="shots">{#each shots as shot (shot)}<img src={fileUrl(caseId, shot)} alt="" draggable="false" loading="lazy" />{/each}</div>{/if}
      <div class="veil"></div>
      <!-- svelte-ignore a11y_no_static_element_interactions (the shelf's menu moves it from the keyboard) -->
      <div class="shelf-top" draggable={arranging && !built ? 'true' : undefined} ondragstart={(event) => dragStart(event, { kind: 'shelf', id: shelf.id })}>
        {#if arranging && !built}<span class="grip" title="Drag to move the shelf"><Icon name="grip" size={14} /></span>{/if}
        <span class="shelf-num">{String(index + 1).padStart(2, '0')}</span>
        {#if renaming === shelf.id}
          <input class="input rename big" bind:value={renameValue} maxlength="120" use:focusNow aria-label="Shelf name" onblur={commitRename}
            onkeydown={(event) => { if (event.key === 'Enter') commitRename(); if (event.key === 'Escape') renaming = null; }} />
        {:else}
          <h3 class="shelf-name">{shelf.name}</h3>
        {/if}
        {#if arranging && !built}
          <button type="button" class="icon" title="Shelf" aria-label={`${shelf.name}: shelf actions`}
            onclick={(event) => (shelfMenu = { id: shelf.id, anchor: event.currentTarget })}><Icon name="more" size={15} /></button>
        {/if}
      </div>
      <p class="shelf-said">
        <span>{ids.length} note{ids.length === 1 ? '' : 's'} · {duration(ids.reduce((sum, id) => sum + (byId.get(id)?.words ?? 0), 0))}</span>
        {#if shelf.follows}<span class="follows" title="New notes in this folder land here on their own"><Icon name="folder" size={11} /> follows {leaf(shelf.follows)}</span>{/if}
      </p>
    </header>
    <div class="shelf-body">
      {@render rowsOf(shelf, limit)}
      {#each shelf.shelves ?? [] as one (one.id)}{@render inner(one, open)}{/each}
      {#if !arranging && (hidden > 0 || expanded[shelf.id])}
        <button type="button" class="more" onclick={() => (expanded[shelf.id] = !expanded[shelf.id])}>{expanded[shelf.id] ? 'Fold' : `Show all ${ids.length}`}</button>
      {/if}
    </div>
  </article>
{/snippet}

{#snippet folderNode(path, depth)}
  {#each rows.filter((one) => one.id !== 'case' && (one.folder ?? '') === path).sort((a, b) => a.title.localeCompare(b.title, undefined, { numeric: true })) as one (one.id)}
    {@render drawerNote(one, false)}
  {/each}
  {#each childFolders(paths, path) as folder (folder)}
    <div class="folder">
      <div class="folder-line">
        <button type="button" class="folder-head" draggable="true" title="Drag the folder to make a shelf that follows it"
          aria-expanded={Boolean(openFolders[folder])} ondragstart={(event) => dragStart(event, { kind: 'folder', path: folder })}
          onclick={() => (openFolders[folder] = !openFolders[folder])}>
          <Icon name={openFolders[folder] ? 'chevronDown' : 'chevronRight'} size={12} /><Icon name="folder" size={14} />
          <span>{leaf(folder)}</span><span class="count">{deepFolderCount(folder)}</span>
        </button>
        <button type="button" class="folder-put" title="Make a shelf that follows it" aria-label={`Make a shelf that follows ${leaf(folder)}`}
          aria-haspopup="menu" onclick={(event) => openPut(event, { kind: 'folder', path: folder })}><Icon name="plus" size={12} /></button>
      </div>
      {#if openFolders[folder]}<div class="folder-body">{@render folderNode(folder, depth + 1)}</div>{/if}
    </div>
  {/each}
{/snippet}

{#snippet drawerNote(one, withFolder)}
  {@const on = onShelf.get(one.id)}
  <button type="button" class="drawer-note" draggable="true" title={`${one.title}: drag it onto a shelf, or press to pick one`} aria-haspopup="menu"
    ondragstart={(event) => dragStart(event, { kind: 'note', id: one.id })} onclick={(event) => openPut(event, { kind: 'note', id: one.id })}>
    <Icon name="note" size={13} /><span class="drawer-title">{one.title}</span>
    {#if withFolder}<small>{leaf(one.folder) || 'Top level'}</small>{/if}
    {#if on}<i class="dot" style:--c={on.colour} title={`On ${on.name}`}></i>{/if}
  </button>
{/snippet}

<div class="cover-wrap" class:arranging>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="cover" ondragover={dragOver} ondrop={drop}>
    <section class="hero">
      {#if hero.length}<div class="hero-shots" style:--n={hero.length}>{#each hero as shot (shot)}<img src={fileUrl(caseId, shot)} alt="" draggable="false" />{/each}</div>{/if}
      <div class="hero-veil"></div>
      <div class="hero-text">
        <p class="eyebrow"><Icon name={built ? 'folder' : 'library'} size={13} /> {built ? 'The folders of the case' : 'Library'}</p>
        {#if renaming === 'title'}
          <input class="input rename title" bind:value={renameValue} maxlength="120" use:focusNow aria-label="Library name" onblur={commitRename}
            onkeydown={(event) => { if (event.key === 'Enter') commitRename(); if (event.key === 'Escape') renaming = null; }} />
        {:else if arranging && !built}
          <button type="button" class="title editable" title="Rename" onclick={() => startRename('title', library.title)}>{library.title}</button>
        {:else}
          <h2 class="title">{library?.title}</h2>
        {/if}
        {#if renaming === 'description'}
          <input class="input rename description" bind:value={renameValue} maxlength="500" use:focusNow aria-label="Who this library is for"
            onblur={commitRename} onkeydown={(event) => { if (event.key === 'Enter') commitRename(); if (event.key === 'Escape') renaming = null; }} />
        {:else if arranging && !built}
          <button type="button" class="description editable" title="Say who it is for" onclick={() => startRename('description', library.description ?? '')}>
            {library.description || 'Who it is for, in a line.'}</button>
        {:else if library?.description}
          <p class="description">{library.description}</p>
        {/if}
        <p class="stats">
          <span><b>{(library?.shelves ?? []).length}</b> shel{(library?.shelves ?? []).length === 1 ? 'f' : 'ves'}</span>
          <span><b>{order.length}</b> note{order.length === 1 ? '' : 's'}</span>
          <span><b>{words >= 1000 ? `${Math.round(words / 1000)}k` : words}</b> words</span>
          <span>about <b>{duration(words)}</b> of reading</span>
          {#if pictures}<span><b>{pictures}</b> picture{pictures === 1 ? '' : 's'}</span>{/if}
          {#if !built}<span class="edition" class:public={library.edition === 'public'}><Icon name="lock" size={11} /> {library.edition === 'public' ? 'Public' : 'Internal'} edition</span>{/if}
        </p>
        <div class="actions">
          {#if order.length}
            <button type="button" class="btn btn-primary" onclick={() => onopen(order[0].id, order[0].shelf.id)}><Icon name="play" size={14} /> Start reading</button>
          {/if}
          {#if last && byId.has(last)}
            <button type="button" class="btn" title="Where you stopped" onclick={() => onopen(last, onShelf.get(last)?.id ?? null)}>Resume · {titles.get(last)}</button>
          {/if}
          {#if built}
            <button type="button" class="btn" title="A library of your own, a shelf per folder to start with" onclick={() => onfromfolders()}>
              <Icon name="library" size={14} /> Make a library from them</button>
          {:else}
            <button type="button" class="btn" class:on={arranging} onclick={() => onarrange(!arranging)} data-guide="notebook.arrange">
              <Icon name={arranging ? 'check' : 'grid'} size={14} /> {arranging ? 'Done' : 'Arrange'}</button>
            <button type="button" class="btn" title="The whole library as a website in a zip" data-guide="notebook.library-export" onclick={() => onexport()}><Icon name="download" size={14} /> Export</button>
          {/if}
        </div>
      </div>
    </section>

    {#if saveError}<p class="save-error" role="alert"><Icon name="alert" size={13} /> Not saved: {saveError}</p>{/if}

    {#if arranging && !built}
      <p class="arrange-said"><Icon name="grid" size={16} /> Drag notes and whole folders onto shelves, and shelves to reorder them. Your folders stay as they are, and each change is saved.</p>
    {/if}

    {#if toFile.length}
      <section class="to-file" aria-label="To file" data-guide="notebook.to-file">
        <header>
          <Icon name="inbox" size={15} /><b>To file</b><span class="pill">{toFile.length}</span>
          <span class="said">new since {new Date(library.created_at).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })}, on no shelf</span>
          <span class="spacer"></span>
          {#if arranging}<span class="said">Drag them onto a shelf or press one, or leave them out.</span>
          {:else}<button type="button" class="btn btn-sm" onclick={() => onarrange(true)}><Icon name="grid" size={13} /> Arrange</button>{/if}
        </header>
        {#each toFileGroups.slice(0, arranging || showAllToFile ? toFileGroups.length : 3) as [folder, ids] (folder)}
          {@const whole = folder && (folders.get(folder) ?? []).every((id) => ids.includes(id))}
          <div class="group">
            <div class="group-head" draggable={arranging && folder ? 'true' : undefined} title={arranging && folder ? 'Drag the folder to make a shelf that follows it' : ''}
              ondragstart={(event) => dragStart(event, { kind: 'folder', path: folder })}>
              <Icon name="folder" size={13} /><span class="group-name">{folder || 'Top level'}</span><span class="count">{ids.length}</span>
              {#if whole}<span class="tag">New folder</span>{/if}
              <span class="spacer"></span>
              {#if arranging && folder}
                <button type="button" class="link" aria-haspopup="menu" onclick={(event) => openPut(event, { kind: 'folder', path: folder })}>Make a shelf</button>
              {/if}
              <button type="button" class="link" title="They stay in the case, out of this library"
                onclick={() => edit((next) => { next.left_out = [...new Set([...(next.left_out ?? []), ...ids])]; }, 'Left out of this library. They stay in the case.', true)}>Leave out</button>
            </div>
            <div class="chips">
              {#each ids as id (id)}
                <button type="button" class="chip" draggable={arranging ? 'true' : 'false'} title={titles.get(id)} aria-haspopup={arranging ? 'menu' : undefined}
                  ondragstart={(event) => dragStart(event, { kind: 'note', id })}
                  onclick={(event) => (arranging ? openPut(event, { kind: 'note', id }, true) : onopen(id, null))}>{titles.get(id)}</button>
              {/each}
            </div>
          </div>
        {/each}
        {#if !arranging && !showAllToFile && toFileGroups.length > 3}
          <button type="button" class="more" onclick={() => (showAllToFile = true)}>Show the other {toFileGroups.length - 3} folders</button>
        {/if}
      </section>
    {/if}

    <section class="shelves" data-guide="notebook.shelves">
      {#each library?.shelves ?? [] as shelf, index (shelf.id)}{@render card(shelf, index)}{/each}
      {#if arranging && !built}
        <button type="button" class="new-shelf" class:mark-into={mark('new') === 'into'} data-drop="new" data-guide="notebook.new-shelf" onclick={() => newShelf()}>
          <Icon name="plus" size={20} /><span>New shelf</span><small>or drop a note or a folder here</small></button>
      {/if}
      {#if !library?.shelves?.length && !arranging}
        <p class="empty">{built ? 'No note yet.' : 'No shelf yet. Arrange to add some.'}</p>
      {/if}
    </section>
  </div>

  {#if arranging && !built}
    <aside class="drawer" aria-label="Case notes" data-guide="notebook.drawer">
      <p class="drawer-head"><b>Case notes</b><span class="count">{rows.filter((one) => one.id !== 'case').length}</span></p>
      <p class="drawer-said">Drag a note, or a whole folder, onto a shelf, or press it to pick one. Your folders stay as they are.</p>
      <label class="filter"><Icon name="search" size={13} /><input bind:value={filter} placeholder="Filter the notes" aria-label="Filter the notes" /></label>
      <div class="drawer-list">
        {#if drawerHits}
          {#each drawerHits as one (one.id)}{@render drawerNote(one, true)}{:else}<p class="said">No note.</p>{/each}
        {:else}
          {@render folderNode('', 0)}
        {/if}
      </div>
    </aside>
  {/if}
</div>

{#if shelfMenu}
  {@const hit = findShelf(library, shelfMenu.id)}
  {#if hit}
    {@const at = hit.list.indexOf(hit.shelf)}
    <FloatingMenu anchor={shelfMenu.anchor} align="end" width={250} label="Shelf actions" onclose={() => (shelfMenu = null)}>
      <div use:menuKeys>
      <button type="button" class="menu-item" role="menuitem" onclick={() => { const id = shelfMenu.id; shelfMenu = null; startRename(id, hit.shelf.name); }}>
        <Icon name="edit" size={14} /> Rename</button>
      <div class="swatches" role="group" aria-label="Colour">
        {#each COLOURS as colour (colour)}
          <button type="button" class="swatch" class:on={colour === hit.shelf.colour} style:--c={colour} aria-label={`Colour ${colour}`}
            onclick={() => { const id = shelfMenu.id; shelfMenu = null; edit((next) => { const one = findShelf(next, id)?.shelf; if (one) one.colour = colour; }); }}></button>
        {/each}
      </div>
      {#if hit.depth + 1 < MAX_DEPTH}
        <button type="button" class="menu-item" role="menuitem" onclick={() => { const id = shelfMenu.id; shelfMenu = null; newShelf(id); }}>
          <Icon name="plus" size={14} /> Add a shelf inside</button>
      {/if}
      {#if at > 0}
        <button type="button" class="menu-item" role="menuitem" onclick={() => { const id = shelfMenu.id; shelfMenu = null; edit((next) => moveShelf(next, id, hit.list[at - 1].id) || false); }}>
          <Icon name="chevronLeft" size={14} /> Move before {hit.list[at - 1].name}</button>
      {/if}
      {#if at < hit.list.length - 1}
        <button type="button" class="menu-item" role="menuitem" onclick={() => { const id = shelfMenu.id; shelfMenu = null; edit((next) => moveShelf(next, id, hit.list[at + 1].id, true) || false); }}>
          <Icon name="chevronRight" size={14} /> Move after {hit.list[at + 1].name}</button>
      {/if}
      {#if hit.shelf.follows}
        <button type="button" class="menu-item" role="menuitem" title="It keeps the notes it has, and no new one lands on it"
          onclick={() => { const id = shelfMenu.id; shelfMenu = null; edit((next) => { const one = findShelf(next, id)?.shelf; if (!one) return false; one.notes = shelfIds(one, folders, known); one.follows = null; one.hidden = []; }, 'It keeps its notes and stops following the folder.'); }}>
          <Icon name="folderMinus" size={14} /> Stop following {leaf(hit.shelf.follows)}</button>
      {/if}
      <div class="sep" role="presentation"></div>
      <button type="button" class="menu-item danger" role="menuitem"
        onclick={() => { const id = shelfMenu.id; const name = shelfName(id); shelfMenu = null; edit((next) => { const one = findShelf(next, id); if (!one) return false; one.list.splice(one.list.indexOf(one.shelf), 1); }, `${name} deleted. Its notes stay in the case.`, true); }}>
        <Icon name="trash" size={14} /> Delete the shelf</button>
      </div>
    </FloatingMenu>
  {/if}
{/if}

{#if putMenu}
  {@const what = putMenu.what}
  {@const room = what.kind === 'folder' ? MAX_DEPTH - 1 : MAX_DEPTH}
  <FloatingMenu anchor={putMenu.anchor} width={260} label={what.kind === 'folder' ? 'Make a shelf' : 'Put on a shelf'} onclose={() => (putMenu = null)}>
    <div use:menuKeys>
      {#if putMenu.open}
        <button type="button" class="menu-item" role="menuitem" onclick={() => { const id = what.id; putMenu = null; onopen(id, null); }}>
          <Icon name="book" size={14} /> Read it</button>
        <div class="sep" role="presentation"></div>
      {/if}
      <p class="menu-head">{what.kind === 'folder' ? `A shelf following ${leaf(what.path)}, inside` : what.from ? 'Move it to' : 'Put it on'}</p>
      {#each everyShelf as { shelf, depth } (shelf.id)}
        {#if shelf.id !== what.from && depth < room}
          <button type="button" class="menu-item" role="menuitem" style:padding-left={`${10 + depth * 14}px`} onclick={() => putInto(shelf.id)}>
            <i class="dot" style:--c={shelf.colour}></i><span class="menu-name">{shelf.name}</span></button>
        {/if}
      {/each}
      <button type="button" class="menu-item" role="menuitem" onclick={() => putInto(null)}>
        <Icon name="plus" size={14} /> {what.kind === 'folder' ? 'Its own shelf' : 'A new shelf'}</button>
    </div>
  </FloatingMenu>
{/if}

<style>
  .cover-wrap { flex: 1; min-height: 0; display: grid; grid-template-columns: minmax(0, 1fr); }
  .cover-wrap.arranging { grid-template-columns: minmax(0, 1fr) 320px; }
  .cover { min-height: 0; overflow: auto; padding-bottom: 40px; }

  .hero { position: relative; overflow: hidden; border-bottom: 1px solid var(--border); }
  .hero-shots { position: absolute; inset: 0; display: grid; grid-template-columns: repeat(var(--n), 1fr); gap: 2px; filter: grayscale(.45) brightness(.5); }
  .hero-shots img { width: 100%; height: 100%; min-width: 0; object-fit: cover; }
  .hero-veil {
    position: absolute; inset: 0;
    background: linear-gradient(90deg, var(--bg-0) 0%, color-mix(in srgb, var(--bg-0) 88%, transparent) 42%, color-mix(in srgb, var(--bg-0) 40%, transparent) 100%),
      linear-gradient(0deg, var(--bg-0) 0%, transparent 55%);
  }
  .hero-text { position: relative; padding: 34px 40px 26px; max-width: 880px; display: flex; flex-direction: column; align-items: flex-start; }
  .eyebrow { display: flex; align-items: center; gap: 6px; margin: 0; color: var(--accent); font-size: 11px; font-weight: 650; letter-spacing: .09em; text-transform: uppercase; }
  .title { margin: 10px 0 6px; padding: 0; border: none; background: none; color: var(--text-1); font: inherit; font-family: var(--read-serif); font-size: 2.4rem; font-weight: 600; line-height: 1.1; text-align: left; }
  .description { margin: 0 0 14px; padding: 0; border: none; background: none; color: var(--text-2); font: inherit; font-family: var(--read-serif); font-size: var(--fs-lg); text-align: left; max-width: 640px; }
  .editable { cursor: text; border-radius: var(--r-md); }
  .editable:hover { box-shadow: 0 0 0 1px var(--border); }
  .rename.title { font-size: 1.6rem; height: auto; margin: 8px 0; width: min(560px, 100%); }
  .rename.description { width: min(640px, 100%); margin-bottom: 12px; }
  .stats { display: flex; flex-wrap: wrap; align-items: center; gap: 6px 16px; margin: 0 0 18px; color: var(--text-2); font-size: var(--fs-sm); }
  .stats b { color: var(--text-1); font-weight: 650; }
  .edition { display: inline-flex; align-items: center; gap: 4px; padding: 1px 8px; border: 1px solid color-mix(in srgb, var(--internal) 45%, transparent); border-radius: 999px; color: var(--internal); font-size: var(--fs-xs); }
  .edition.public { color: var(--ok); border-color: color-mix(in srgb, var(--ok) 45%, transparent); }
  .actions { display: flex; flex-wrap: wrap; gap: 8px; }
  .actions .btn.on { color: var(--accent); border-color: color-mix(in srgb, var(--accent) 60%, transparent); background: var(--accent-soft); }

  .save-error { display: flex; align-items: center; gap: 6px; margin: 14px 40px 0; color: var(--danger); font-size: var(--fs-sm); }
  .arrange-said {
    display: flex; align-items: center; gap: 10px; margin: 16px 40px 0; padding: 10px 14px; border: 1px solid color-mix(in srgb, var(--accent) 40%, transparent);
    border-radius: var(--r-lg); background: var(--accent-soft); color: var(--text-1); font-size: var(--fs-sm);
  }
  .arrange-said :global(svg) { color: var(--accent); flex: none; }

  .to-file { margin: 16px 40px 0; padding: 12px 14px; border: 1px dashed color-mix(in srgb, var(--accent) 55%, transparent); border-radius: var(--r-lg); display: flex; flex-direction: column; gap: 8px; }
  .to-file header { display: flex; align-items: center; gap: 8px; color: var(--accent); font-size: var(--fs-sm); }
  .to-file header b { color: var(--text-1); }
  .said { color: var(--text-3); font-size: var(--fs-xs); }
  .spacer { flex: 1; }
  .pill { display: inline-grid; place-items: center; min-width: 20px; height: 18px; padding: 0 6px; border-radius: 999px; background: var(--accent); color: #1a1307; font-size: 11px; font-weight: 700; }
  .group { padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-1); }
  .group-head { display: flex; align-items: center; gap: 7px; color: var(--text-2); font-size: var(--fs-xs); }
  .group-head[draggable='true'] { cursor: grab; }
  .group-name { color: var(--text-1); font-weight: 550; }
  .tag { padding: 1px 7px; border-radius: 999px; background: color-mix(in srgb, var(--info) 18%, transparent); color: var(--info); font-size: 10px; font-weight: 650; letter-spacing: .05em; text-transform: uppercase; }
  .link { border: none; background: none; color: var(--text-2); font: inherit; font-size: var(--fs-xs); text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
  .chips { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 8px; }
  .chip {
    max-width: 420px; padding: 4px 9px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-2); color: var(--text-1);
    font: inherit; font-size: var(--fs-xs); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer;
  }
  .chip:hover { background: var(--bg-3); }
  .arranging .chip { cursor: grab; }

  .shelves { display: grid; grid-template-columns: repeat(auto-fill, minmax(300px, 1fr)); gap: 16px; padding: 20px 40px 0; align-items: start; }
  .shelf { position: relative; border: 1px solid var(--border); border-radius: 10px; background: var(--bg-1); overflow: hidden; }
  .shelf:hover { border-color: color-mix(in srgb, var(--text-3) 60%, transparent); }
  .shelf-cover {
    position: relative; min-height: 104px; display: flex; flex-direction: column; justify-content: flex-end; padding: 12px 14px 10px;
    background: linear-gradient(135deg, color-mix(in srgb, var(--c) 32%, var(--bg-1)), var(--bg-1) 72%);
  }
  .shelf-cover::before { content: ''; position: absolute; inset: 0 0 auto; height: 3px; background: var(--c); z-index: 2; }
  .shots { position: absolute; inset: 0; display: flex; gap: 1px; }
  .shots img { flex: 1; min-width: 0; object-fit: cover; filter: grayscale(.35) brightness(.6); }
  .veil { position: absolute; inset: 0; background: linear-gradient(0deg, var(--bg-1) 6%, color-mix(in srgb, var(--bg-1) 55%, transparent) 60%, transparent); }
  .shelf-top { position: relative; z-index: 1; display: flex; align-items: baseline; gap: 8px; }
  .arranging .shelf-top { cursor: grab; }
  .shelf-num { color: var(--c); font-family: var(--read-serif); font-size: var(--fs-sm); font-weight: 700; }
  .shelf-name { flex: 1; min-width: 0; margin: 0; font-family: var(--read-serif); font-size: 1.3rem; font-weight: 600; line-height: 1.2; }
  .rename.big { flex: 1; min-width: 0; }
  .shelf-said { position: relative; z-index: 1; display: flex; flex-wrap: wrap; gap: 4px 8px; margin: 4px 0 0; color: var(--text-2); font-size: var(--fs-xs); }
  .follows { display: inline-flex; align-items: center; gap: 4px; color: var(--text-3); }
  .shelf-body { padding: 4px 6px 8px; }
  .arranging .shelf-body { max-height: 440px; overflow: auto; }
  .rows { list-style: none; margin: 0; padding: 0; min-height: 4px; }
  .row { position: relative; display: flex; align-items: center; gap: 8px; padding: 1px 8px; border-radius: var(--r-md); }
  .row:hover { background: var(--bg-2); }
  .arranging .row { cursor: grab; }
  .num { flex: none; width: 18px; color: var(--text-3); font-size: var(--fs-xs); text-align: right; font-variant-numeric: tabular-nums; }
  .grip { flex: none; display: inline-flex; color: var(--text-3); }
  .row-title {
    flex: 1; min-width: 0; padding: 4px 0; border: none; background: none; color: var(--text-1); font: inherit; font-size: var(--fs-sm);
    text-align: left; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; cursor: pointer;
  }
  .row-time { flex: none; color: var(--text-3); font-size: var(--fs-xs); }
  .row-off { flex: none; display: inline-flex; padding: 3px; border: none; border-radius: var(--r-sm); background: none; color: var(--text-3); cursor: pointer; opacity: 0; }
  .row:hover .row-off, .row:focus-within .row-off { opacity: 1; }
  .row-off:hover { color: var(--text-1); }
  .row-off.off:hover { color: var(--danger); }
  .inner { margin-top: 4px; border-top: 1px solid var(--border); }
  .inner .inner { margin-left: 12px; border-top: none; }
  .inner-head { display: flex; align-items: center; gap: 7px; padding: 6px 8px; color: var(--text-2); font-size: var(--fs-xs); }
  .arranging .inner-head { cursor: grab; }
  .inner-name { flex: 1; min-width: 0; color: var(--text-1); font-weight: 550; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .count { flex: none; color: var(--text-3); font-size: var(--fs-xs); font-variant-numeric: tabular-nums; }
  .icon { display: inline-grid; place-items: center; width: 26px; height: 26px; border: none; border-radius: var(--r-md); background: none; color: var(--text-2); cursor: pointer; }
  .icon:hover { background: var(--bg-3); color: var(--text-1); }
  .more { display: block; width: 100%; margin-top: 2px; padding: 6px 10px; border: none; border-radius: var(--r-md); background: none; color: var(--text-2); font: inherit; font-size: var(--fs-xs); text-align: left; cursor: pointer; }
  .more:hover { background: var(--bg-2); color: var(--text-1); }
  .empty-drop { margin: 6px; padding: 12px; border: 1px dashed var(--border); border-radius: var(--r-md); color: var(--text-3); font-size: var(--fs-xs); text-align: center; list-style: none; }
  .new-shelf {
    display: grid; place-items: center; align-content: center; gap: 4px; min-height: 160px; border: 1.5px dashed var(--border); border-radius: 10px;
    background: none; color: var(--text-2); font: inherit; cursor: pointer;
  }
  .new-shelf small { color: var(--text-3); font-size: var(--fs-xs); }
  .new-shelf:hover { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
  .empty { grid-column: 1 / -1; padding: 30px; border: 1px dashed var(--border); border-radius: 10px; color: var(--text-2); text-align: center; }

  /* where a drop lands */
  .shelf.mark-into, .inner.mark-into, .new-shelf.mark-into { box-shadow: inset 0 0 0 2px var(--accent); }
  .new-shelf.mark-into { border-color: var(--accent); color: var(--accent); background: var(--accent-soft); }
  .row.mark-before::before, .row.mark-after::after { content: ''; position: absolute; left: 6px; right: 6px; height: 2px; border-radius: 2px; background: var(--accent); z-index: 3; }
  .row.mark-before::before { top: -1px; }
  .row.mark-after::after { bottom: -1px; }
  .shelf.mark-left { box-shadow: -5px 0 0 -1px var(--accent); }
  .shelf.mark-right { box-shadow: 5px 0 0 -1px var(--accent); }
  .inner.mark-before { box-shadow: 0 -2px 0 0 var(--accent); }
  .inner.mark-after { box-shadow: 0 2px 0 0 var(--accent); }

  .drawer { min-height: 0; display: flex; flex-direction: column; border-left: 1px solid var(--border); background: var(--bg-1); }
  .drawer-head { display: flex; align-items: center; gap: 8px; margin: 0; padding: 14px 14px 2px; font-size: var(--fs-sm); }
  .drawer-said { margin: 6px 14px 10px; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.5; }
  .filter { display: flex; align-items: center; gap: 7px; margin: 0 10px 8px; padding: 0 9px; height: 30px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-2); color: var(--text-3); }
  .filter input { flex: 1; min-width: 0; border: none; background: none; color: var(--text-1); font: inherit; font-size: var(--fs-sm); outline: none; }
  .drawer-list { flex: 1; overflow: auto; padding: 0 6px 20px; }
  .folder-head {
    display: flex; align-items: center; gap: 6px; width: 100%; padding: 5px 6px; border: none; border-radius: var(--r-md); background: none;
    color: var(--text-1); font: inherit; font-size: var(--fs-sm); text-align: left; cursor: grab;
  }
  .folder-head span:first-of-type { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .folder-head:hover, .drawer-note:hover { background: var(--bg-2); }
  .folder-body { padding-left: 14px; }
  .drawer-note {
    display: flex; align-items: center; gap: 7px; width: 100%; padding: 4px 6px 4px 8px; border: none; border-radius: var(--r-md); background: none;
    color: var(--text-2); font: inherit; font-size: var(--fs-xs); text-align: left; cursor: grab;
  }
  .folder-line { display: flex; align-items: center; }
  .folder-line .folder-head { flex: 1; min-width: 0; }
  .folder-put { flex: none; display: inline-flex; padding: 4px; border: none; border-radius: var(--r-sm); background: none; color: var(--text-3); cursor: pointer; opacity: 0; }
  .folder-line:hover .folder-put, .folder-put:focus-visible { opacity: 1; }
  .folder-put:hover { color: var(--text-1); background: var(--bg-2); }
  .drawer-title { flex: 1; min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .drawer-note small { max-width: 110px; color: var(--text-3); white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .dot { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--c); }

  .menu-item {
    display: flex; align-items: center; gap: 8px; width: 100%; padding: 7px 10px; border: none; border-radius: var(--r-md); background: none;
    color: var(--text-1); font: inherit; font-size: var(--fs-sm); text-align: left; cursor: pointer;
  }
  .menu-item:hover { background: var(--bg-3); }
  .menu-item.danger { color: var(--danger); }
  .menu-head { margin: 4px 10px 2px; color: var(--text-3); font-size: var(--fs-xs); }
  .menu-name { min-width: 0; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
  .swatches { display: flex; gap: 6px; padding: 6px 10px 8px; }
  .swatch { width: 20px; height: 20px; padding: 0; border: 2px solid transparent; border-radius: 50%; background: var(--c); cursor: pointer; }
  .swatch.on { border-color: var(--text-1); }
  .sep { height: 1px; margin: 6px 4px; background: var(--border); }
  button:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
</style>
