<script>
  /**
   * Find or add: type a name, and Enter does the obvious (`lib/wall/peopleFind.js`). What is on
   * the wall is shown, what the case holds is put on it, and a name nobody has becomes a card of
   * the kind it looks like, or of the one pressed. A name entered leaves the field at once and is
   * filed in its turn, so that the next one can be typed over it.
   *
   * Used by the bar, and at a point of the People wall where a tie was let go or the ground was
   * double-pressed (`floating` false: the list is then always open under the field, which takes the
   * keyboard as it opens). Rows of the case can also be dragged onto the wall.
   */
  import { onDestroy, onMount, untrack } from 'svelte';
  import Icon from '../../../components/Icon.svelte';
  import { api } from '../../../lib/api.js';
  import { buildCatalogQuery } from '../../../lib/catalog.js';
  import { entityLabel, typeIcon } from '../../../lib/entityTypes.svelte.js';
  import { toast } from '../../../lib/state.svelte.js';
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
    /** `({ kind: 'here' | 'case' | 'new' | 'many' | 'note', … }, words)` (`peopleFind.offers`), `words` as they were typed. Answers a promise: refused, the name is given back. */
    onpick,
    onclose = null,
    /** Called with `{ waiting, typed }`, the names not filed yet, when the box goes. Answers true when another field takes them (`focus`). */
    onrest = null,
  } = $props();

  let query = $state(untrack(() => initial));
  let open = $state(false);
  /** The row Enter takes: the first once something is typed, none before, so that a stray Enter adds nobody. */
  let active = $state(untrack(() => (initial.trim() ? 0 : -1)));
  let found = $state.raw([]);
  /** The case could not be asked what it holds. */
  let failed = $state(false);
  let onWall = $state.raw([]);
  /** The names entered and not filed yet, the one on its way first. Plain, for `onDestroy`: a state is read there as it was before its last change. */
  let queue = [];
  /** The same, for what is shown. */
  let waiting = $state.raw([]);
  function queued(next) {
    queue = next;
    waiting = next;
  }
  let input = $state();
  let box = $state();
  let seq = 0;
  /** The name `found` answers. */
  let foundFor = null;
  const id = $props.id();

  $effect(() => { written = Boolean(query.trim()) || waiting.length > 0; });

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

  /** Take the keyboard, and what another field left behind (`onrest`). */
  export function focus(rest = null) {
    input?.focus();
    input?.select();
    start();
    if (!rest) return;
    for (const words of rest.waiting) enter(words, () => rowOf(words));
    query = rest.typed;
    if (query) typed();
  }
  onMount(() => { if (!floating) start(); });
  /** At a point of the wall it is what is typed in next, whatever held the keyboard. */
  const holds = (node) => (floating ? undefined : holdsKeys(node));

  /** What the case holds by a name and the wall does not. Throws when it cannot be asked: a name it may hold is not filed as new unsaid. */
  async function search(term) {
    if (!caseId || term.includes('\n')) return [];
    const types = takes.filter((type) => type !== 'note' || term);
    const page = await api.get(buildCatalogQuery(caseId, { types, query: term || undefined, limit: 40, order: term ? undefined : '-created', previews: true }));
    const held = new Set(onWall.map((entity) => entity.id));
    const rest = (page.items ?? []).filter((entity) => !held.has(entity.id));
    // with nothing typed, who comes before what: people and units, then what is theirs, then files
    if (!term) rest.sort((a, b) => types.indexOf(a.type) - types.indexOf(b.type));
    return rest.slice(0, 12).map((entity) => ({ ...entity, picture: entity.thumb ?? null }));
  }
  /** The same for what is typed now, `delay` after the last letter. */
  async function look(delay = 0) {
    const turn = ++seq;
    const term = query.trim();
    await new Promise((done) => setTimeout(done, delay));
    if (turn !== seq) return;
    const answer = await search(term).catch(() => null);
    // not asked, Enter asks again before it files (`foundFor`)
    if (turn === seq) [found, foundFor, failed] = [answer ?? [], answer && term, !answer];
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

  const take = (row, { type = null } = {}) => enter(query, () => (type ? { ...row, ...entityFor(row.label, type) } : row));
  /** What Enter takes for a name, as the wall and the case are once its turn comes. */
  async function rowOf(words, at = 0) {
    onWall = here();
    const answer = await search(words.trim());
    if (gone) return null;
    const list = offers({ query: words, here: onWall, found: answer, takes, notes: takes.includes('note') });
    return list[Math.min(at, list.length - 1)];
  }

  const notAdded = (names) => toast(`Not added: ${names.map((words) => words.trim().split('\n')[0]).join(', ')}.`, 'danger');
  let turn = Promise.resolve();
  let filing = false;
  let gone = false;
  /** One more to file, `pick` answering the row it is. The field is free for the next one at once. */
  function enter(words, pick) {
    queued([...queue, words]);
    seq += 1; // what was being looked for is this one's
    query = '';
    active = -1;
    open = false;
    [found, foundFor] = [[], null];
    // whatever becomes of one, the next is filed
    turn = turn.then(() => fileOne(words, pick)).catch((error) => { if (!gone) toast(error.message, 'danger'); });
    return turn;
  }
  async function fileOne(words, pick) {
    if (gone) return;
    let row = null;
    try {
      row = await pick();
      if (gone) return;
      filing = true;
      if (row) await onpick(row, words);
    } catch (error) {
      if (filing || !gone) toast(error.message, 'danger');
      row = null;
    } finally {
      filing = false;
      queued(queue.slice(1));
    }
    if (gone) return;
    if (!row && words.trim()) {
      // nothing it could be, or refused: it is given back, unless the next name is there by now
      if (query || queue.length) notAdded([words]);
      else query = words;
    }
    if (queue.length) return;
    onWall = here();
    // the next one is being typed already
    if (query) return void typed();
    if (!row || row.kind === 'here' || !floating) return void close();
    await look();
    if (gone || query || queue.length) return;
    input?.focus();
    open = true;
  }
  onDestroy(() => {
    gone = true;
    seq += 1; // nothing more is looked for
    const rest = { waiting: queue.slice(filing ? 1 : 0), typed: query };
    if (!onrest?.(rest) && rest.waiting.length) notAdded(rest.waiting);
  });

  function onkeydown(event) {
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
      const [words, at] = [query, active];
      if (at < 0) return;
      const known = foundFor === words.trim() || words.includes('\n');
      const row = rows[now];
      // nothing to take of it: why is said under the field
      if (known && !row) return;
      // one behind another may be the same name again: what it is then is asked in its turn
      void enter(words, known && (at > 0 || !queue.length) ? () => row : () => rowOf(words, at));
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
  <div class="field" class:busy={waiting.length > 0}>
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
      {#if failed}<p class="hint" role="status">The case could not be searched. It may hold this name already.</p>{/if}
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
