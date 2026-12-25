<script>
  /**
   * Find or add: type a name, and Enter does the obvious (`lib/wall/peopleFind.js`). What is on
   * the wall is shown, what the case holds is put on it, and a name nobody has becomes a card of
   * the kind it looks like, or of the one pressed.
   *
   * Used by the bar, and at a point of the People wall where a tie was let go or the ground was
   * double-pressed (`floating` false: the list is then always open under the field, which takes the
   * keyboard as it opens). Rows of the case can also be dragged onto the wall.
   */
  import { onMount, untrack } from 'svelte';
  import Icon from '../../../components/Icon.svelte';
  import { api } from '../../../lib/api.js';
  import { buildCatalogQuery } from '../../../lib/catalog.js';
  import { entityLabel, typeIcon } from '../../../lib/entityTypes.svelte.js';
  import { entityFor } from '../../../lib/wall/peopleCards.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { textOf } from '../../../lib/wall/lines.js';
  import { heldOf, offers, whyNone } from '../../../lib/wall/peopleFind.js';
  import Face from '../Face.svelte';
  import LinesRead from '../orbat/LinesRead.svelte';

  let {
    caseId,
    /** What this reading of the wall may hold. */
    takes = [],
    /** The entities already on it: a function, asked when the field is used. */
    here = () => [],
    placeholder = 'Find or add',
    label = 'Find or add on the wall',
    floating = true,
    /** What it opens with: text dropped or pasted on the wall. */
    initial = '',
    /** Whether a name is typed in it: what it stands in then stays through a press elsewhere. */
    written = $bindable(false),
    /** What the case already holds of a pasted list, line by line, or null for a reading that finds it by itself. */
    held = (lines) => heldOf(caseId, lines),
    /** `({ kind: 'here' | 'case' | 'new' | 'many' | 'note', … })` (`peopleFind.offers`), answers a promise. */
    onpick,
    onclose = null,
  } = $props();

  let query = $state(untrack(() => initial));
  let open = $state(false);
  /** The row Enter takes: the first once something is typed, none before, so that a stray Enter adds nobody. */
  let active = $state(untrack(() => (initial.trim() ? 0 : -1)));
  let found = $state.raw([]);
  let onWall = $state.raw([]);
  let busy = $state(false);
  let input = $state();
  let box = $state();
  let seq = 0;
  let looking = Promise.resolve();
  const id = $props.id();

  $effect(() => { written = Boolean(query.trim()); });

  const shown = $derived(open || !floating);
  const rows = $derived(offers({ query, here: onWall, found, takes, notes: takes.includes('note') }));
  const now = $derived(Math.min(active, rows.length - 1));
  const why = $derived(whyNone(query, { notes: takes.includes('note') }));

  const list = $derived(rows[0]?.kind === 'many' ? rows[0].lines : null);
  /** The names of a pasted list, which a field of one line would run together. */
  const names = $derived(query.includes('\n') ? list?.map((line) => line.label) ?? query.split('\n').map((line) => line.trim()).filter(Boolean) : null);
  let known = $state.raw([]);
  $effect(() => {
    known = [];
    if (!list || !held) return;
    let live = true;
    untrack(() => held(list)).then((answer) => live && (known = answer), () => {});
    return () => (live = false);
  });

  export function focus() {
    input?.focus();
    input?.select();
    start();
  }
  onMount(() => { if (!floating) start(); });
  /** At a point of the wall it is what is typed in next, whatever held the keyboard. */
  const holds = (node) => (floating ? undefined : holdsKeys(node));

  /** What the case holds by that name. Kept as a promise: an Enter that comes first waits for it. */
  function look(delay = 0) {
    const turn = ++seq;
    const term = query.trim();
    const types = takes.filter((type) => type !== 'note' || term);
    looking = new Promise((done) => setTimeout(done, delay)).then(async () => {
      if (turn !== seq || !caseId || term.includes('\n')) return;
      try {
        const page = await api.get(buildCatalogQuery(caseId, { types, query: term || undefined, limit: 40, order: term ? undefined : '-created', previews: true }));
        if (turn !== seq) return;
        const held = new Set(onWall.map((entity) => entity.id));
        const rest = (page.items ?? []).filter((entity) => !held.has(entity.id));
        // with nothing typed, who comes before what: people and units, then what is theirs, then files
        if (!term) rest.sort((a, b) => types.indexOf(a.type) - types.indexOf(b.type));
        found = rest.slice(0, 12).map((entity) => ({ ...entity, picture: entity.thumb ?? null }));
      } catch {
        // a new card can still be made
        if (turn === seq) found = [];
      }
    });
    return looking;
  }

  function start() {
    if (open) return;
    open = true;
    onWall = here();
    void look();
  }
  function close() {
    open = false;
    active = query.trim() ? 0 : -1;
  }
  function typed() {
    open = true;
    active = query.trim() ? 0 : -1;
    onWall = here();
    void look(140);
  }

  async function take(row, { type = null } = {}) {
    if (!row || busy) return;
    busy = true;
    try {
      const going = onpick(type ? { ...row, ...entityFor(row.label, type) } : row);
      query = '';
      active = -1;
      await going;
    } finally {
      busy = false;
    }
    if (row.kind === 'here' || !floating) return void close();
    onWall = here();
    await look();
    // the next name can be typed at once
    input?.focus();
    open = true;
  }

  async function onkeydown(event) {
    // the key that comes to this field, pressed again in it, is not the start of a name
    if (event.key === '/' && !query) return void event.preventDefault();
    // a list is taken or let go whole: a letter starts another name in its place
    const letter = event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;
    if (names && (letter || event.key === 'Backspace' || event.key === 'Delete')) {
      event.preventDefault();
      query = letter ? event.key.trim() : '';
      return void typed();
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      start();
      if (event.key === 'ArrowDown') active = now + 1 < rows.length ? now + 1 : 0;
      else active = now > 0 ? now - 1 : rows.length - 1;
      document.getElementById(`${id}-${active}`)?.scrollIntoView({ block: 'nearest' });
    } else if (event.key === 'Enter') {
      event.preventDefault();
      const wanted = query;
      const at = active;
      if (at < 0) return;
      await looking;
      if (wanted === query) void take(rows[Math.min(at, rows.length - 1)]);
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      if (query && floating) {
        query = '';
        typed();
      } else {
        close();
        input?.blur();
        onclose?.();
      }
    }
  }

  // a card pressed on the wall keeps the focus in the field, whose list would then stay over it
  $effect(() => {
    if (!floating || !open) return;
    const away = (event) => { if (!box?.contains(event.target)) close(); };
    window.addEventListener('pointerdown', away, true);
    return () => window.removeEventListener('pointerdown', away, true);
  });
  function onfocusout(event) {
    if (floating && !box?.contains(event.relatedTarget)) close();
  }
  function pasted(event) {
    // several lines pasted are several names, where a field would join them into one
    const text = textOf(event.clipboardData);
    if (!/\n./.test(text.trim())) {
      if (!names) return;
      event.preventDefault();
      query = text.trim();
      return void typed();
    }
    event.preventDefault();
    // the first line keeps its indent: it says what the others are under
    query = text.replace(/^(?:[^\S\n]*\n)+|\s+$/g, '');
    typed();
  }

  const told = (row) => (row.kind === 'here' ? 'On the wall' : row.kind === 'case' ? 'In the case' : 'New');
  const heads = $derived(rows.map((row, i) => (i && told(rows[i - 1]) === told(row) ? null : row.kind === 'case' && !query.trim() ? 'In the case, not on this wall' : told(row))));
</script>

<div class="find" class:floating role="search" bind:this={box} {onfocusout} use:holds>
  <div class="field" class:busy>
    <Icon name={floating ? 'search' : 'plus'} size={14} />
    <input bind:this={input} bind:value={() => (names ? `${names[0]} and ${names.length - 1} more` : query), (value) => (query = value)} readonly={Boolean(names)} {placeholder} aria-label={label} type="text" role="combobox" autocomplete="off" spellcheck="false"
      aria-expanded={shown} aria-controls="{id}-list" aria-activedescendant={shown && now >= 0 ? `${id}-${now}` : undefined}
      onpointerdown={start} oninput={typed} onpaste={pasted} {onkeydown} />
    {#if floating && !query}<kbd>/</kbd>{/if}
  </div>
  {#if shown}
    <div class="offers" id="{id}-list" role="listbox" aria-label={label}>
      {#if floating && !query.trim()}<p class="hint" role="presentation">Type a name: a person, a unit, an account, a plate, coordinates…</p>{/if}
      {#if why}<p class="hint" role="status">{why}</p>{/if}
      {#each rows as row, i (row.key)}
        {#if heads[i]}<div class="head" role="presentation">{heads[i]}</div>{/if}
        {#if row.kind === 'here' || row.kind === 'case'}
          <button type="button" class="row" class:active={i === now} id="{id}-{i}" role="option" aria-selected={i === now} tabindex="-1"
            draggable={row.kind === 'case' && floating} ondragstart={(event) => event.dataTransfer.setData('text/plain', row.entity.id)}
            title={row.kind === 'case' ? 'Put it on the wall' : 'Show it'} onclick={() => take(row)}>
            <Face entity={row.entity} size={26} />
            <span class="name" dir="auto">{row.entity.label}</span>
            <span class="type">{entityLabel(row.entity.type)}</span>
            <Icon name={row.kind === 'case' ? 'plus' : 'arrowRight'} size={13} />
          </button>
        {:else if row.unknown}
          <button type="button" class="row" class:active={i === now} id="{id}-{i}" role="option" aria-selected={i === now} tabindex="-1"
            title="Somebody seen and not named yet: rename the card once you know" onclick={() => take(row)}>
            <span class="glyph"><strong>?</strong></span>
            <span class="name">Somebody unknown</span><span class="type">Named later</span><Icon name="enter" size={13} />
          </button>
        {:else if row.kind === 'new'}
          <button type="button" class="row" class:active={i === now} id="{id}-{i}" role="option" aria-selected={i === now} tabindex="-1"
            onclick={() => take(row)}>
            <span class="glyph"><Icon name={typeIcon(row.type)} size={15} /></span>
            <span class="name">{entityLabel(row.type)} <strong dir="auto">{row.label}</strong></span>
            <Icon name="enter" size={13} />
          </button>
          {#if row.others.length}
            <div class="others" role="group" aria-label="As something else">
              {#each row.others.slice(0, 7) as type (type)}
                <button type="button" class="as" title="New {entityLabel(type).toLowerCase()} “{row.label}”" onclick={() => take(row, { type })}>
                  <Icon name={typeIcon(type)} size={12} />{entityLabel(type)}
                </button>
              {/each}
            </div>
          {/if}
        {:else if row.kind === 'many'}
          <button type="button" class="row" class:active={i === now} id="{id}-{i}" role="option" aria-selected={i === now} tabindex="-1" onclick={() => take(row)}>
            <span class="glyph"><Icon name="stack" size={15} /></span>
            <span class="name">Add these {row.lines.length}</span><Icon name="enter" size={13} />
          </button>
          <div class="read"><LinesRead lines={row.lines} held={known} /></div>
        {:else}
          <button type="button" class="row" class:active={i === now} id="{id}-{i}" role="option" aria-selected={i === now} tabindex="-1"
            title="Only on this wall, never a fact of the case" onclick={() => take(row)}>
            <span class="glyph"><Icon name="note" size={15} /></span>
            <span class="name">Note <strong dir="auto">{row.text}</strong></span><Icon name="enter" size={13} />
          </button>
        {/if}
      {/each}
    </div>
  {/if}
</div>

<style>
  .find {
    position: relative;
    min-width: 0;
  }
  .field {
    display: flex;
    align-items: center;
    gap: 7px;
    height: 32px;
    padding: 0 9px;
    border-radius: var(--r-sm);
    color: var(--text-3);
  }
  .field:focus-within {
    color: var(--text-2);
  }
  .field :global(svg) {
    flex: none;
  }
  input {
    flex: 1;
    min-width: 0;
    height: 100%;
    border: 0;
    outline: none;
    background: transparent;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  input::placeholder {
    color: var(--text-3);
  }
  kbd {
    padding: 0 5px;
    border: 1px solid var(--border);
    border-radius: 3px;
    color: var(--text-3);
    font: 10px var(--font-mono);
    line-height: 15px;
  }
  .offers {
    max-height: 380px;
    overflow-y: auto;
    padding: 5px;
  }
  .floating .offers {
    position: absolute;
    z-index: 5;
    top: calc(100% + 7px);
    left: -1px;
    width: max(100%, 330px);
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-1);
    box-shadow: var(--shadow-2);
  }
  .head {
    margin: 6px 8px 3px;
    color: var(--text-3);
    font-size: 10.5px;
    font-weight: 600;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 9px;
    width: 100%;
    min-height: 34px;
    padding: 4px 8px;
    border-radius: var(--r-sm);
    color: var(--text-1);
    font-size: var(--fs-sm);
    text-align: left;
    cursor: pointer;
  }
  .read {
    margin: 2px 4px 4px;
  }
  .row.active,
  .row:hover {
    background: var(--bg-3);
  }
  .row > :global(svg) {
    flex: none;
    color: var(--text-3);
    opacity: 0;
  }
  .row.active > :global(svg),
  .row:hover > :global(svg) {
    opacity: 1;
  }
  .glyph {
    display: grid;
    flex: none;
    place-items: center;
    width: 26px;
    height: 26px;
    border-radius: var(--r-sm);
    background: var(--accent-soft);
    color: var(--accent);
  }
  .name {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .type {
    flex: none;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .others {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    padding: 3px 8px 6px 43px;
  }
  .as {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 2px 7px;
    border: 1px solid var(--border);
    border-radius: 99px;
    color: var(--text-2);
    font-size: 11px;
    cursor: pointer;
  }
  .as:hover,
  .as:focus-visible {
    border-color: var(--border-strong);
    background: var(--bg-3);
    color: var(--text-1);
  }
  .hint {
    margin: 4px 8px 6px;
    color: var(--text-3);
    font-size: var(--fs-xs);
    line-height: 1.4;
  }
</style>
