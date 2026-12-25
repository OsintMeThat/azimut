<script>
  /**
   * Add a unit or somebody: one the case holds, or a new one by its name. A unit's name says its
   * size and kind by itself ("54th Mechanized Brigade"), and what was read off it is shown
   * before it is filed.
   *
   * Enter files what was typed; the arrows choose one of the case instead. The box stays open
   * for the next one, so a brigade is typed in one go. A list pasted is read with its indents and
   * shown as it will be filed, before it is.
   */
  import { tick } from 'svelte';
  import EntityFinder from '../../../components/EntityFinder.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { fetchAllEntities } from '../../../lib/catalog.js';
  import { fold, rankOf, readArm, readEchelon } from '../../../lib/wall/echelon.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { linesIn, textOf } from '../../../lib/wall/lines.js';
  import { linesWords } from '../../../lib/wall/orbatLines.js';
  import { unitKind } from '../../../lib/wall/symbols.js';
  import UnitSymbol from '../UnitSymbol.svelte';
  import LinesRead from './LinesRead.svelte';

  let {
    caseId,
    /** 'organization' | 'person' */
    type = 'organization',
    title = '',
    exclude = [],
    side = null,
    /** What the case's list may have changed with: anything new here has it read again. */
    fresh = null,
    placeholder = type === 'person' ? 'A name' : 'A name, like 54th Mechanized Brigade',
    onadd,
    /** What a pasted list does: `{ held(lines), add(lines, held, onstep) }`; null for a box that asks for one. */
    lists = null,
    /** Whether something is typed or pasted and not filed yet. */
    dirty = $bindable(false),
    onclose = null,
    /** What else the answer needs, over the field. */
    children,
  } = $props();

  let box = $state();
  const types = $derived([type, fresh].slice(0, 1));
  let query = $state('');
  let choosing = $state(false);
  let busy = $state(false);
  let error = $state('');
  let last = $state('');
  const typed = $derived(query.trim());
  $effect(() => { dirty = Boolean(typed) || pasted !== null; });
  const arm = $derived(type === 'organization' ? readArm(typed) : null);
  const echelon = $derived(type === 'organization' ? readEchelon(typed) : null);
  const kind = $derived(unitKind(arm, echelon));

  async function add(what) {
    if (busy) return;
    busy = true;
    error = '';
    try {
      await onadd(what);
      names = null;
      last = what.label;
      query = '';
      choosing = false;
    } catch (e) {
      error = e.message;
    } finally {
      busy = false;
    }
  }
  const attrs = $derived({ ...(arm ? { arm } : {}), ...(echelon ? { echelon } : {}) });
  const make = () => add({ label: typed, attrs });
  /** The case's names, read once for as long as nothing here changed: most names typed are new. */
  let names = null;
  $effect(() => { void fresh; names = null; });
  /**
   * The one of the case that Enter takes by its very name, or null for a new one. Each battalion
   * has its A Company, so a small unit of another command is another unit; a larger one is asked
   * about, as moved.
   */
  async function takes(label, said) {
    const name = fold(label);
    names ??= fetchAllEntities(caseId, { types: [type] }).catch(() => ((names = null), []));
    const known = (await names).filter((row) => name && fold(row.label) === name && row.status !== 'suggested' && !exclude.includes(row.id));
    if (!known.length) return null;
    const here = (await lists?.held([{ label, attrs: said, under: null }]).catch(() => null))?.[0]?.id;
    const small = said.echelon && rankOf(said.echelon) < rankOf('regiment');
    return here ?? (known.length === 1 && !small ? known[0].id : null);
  }
  /** What Enter would take, said under the list before it is pressed. */
  let taken = $state.raw(null);
  $effect(() => {
    const [label, said] = [typed, attrs];
    taken = null;
    if (!label) return undefined;
    let still = true;
    const wait = setTimeout(() => void takes(label, said).then((id) => { if (still) taken = id; }), 200);
    return () => { still = false; clearTimeout(wait); };
  });
  /** Enter files what was typed. The list on screen may still be on its way: the case is asked. */
  let entering = false;
  async function enter() {
    if (entering || busy) return;
    entering = true;
    const [label, said] = [typed, attrs];
    try {
      const id = await takes(label, said);
      await add({ ...(id ? { id } : {}), label, attrs: said });
    } finally {
      entering = false;
    }
  }

  // -- a list ------------------------------------------------------------------------------------

  /** The text pasted, null while names are typed one by one. */
  let pasted = $state.raw(null);
  let changing = $state(false);
  let held = $state.raw([]);
  let done = $state(0);
  const lines = $derived(pasted === null ? null : linesIn(pasted, [type]));
  $effect(() => {
    held = [];
    if (!lines) return undefined;
    let still = true;
    lists.held(lines).then((found) => { if (still) held = found; }, () => {});
    return () => { still = false; };
  });
  const hand = (what) => void tick().then(() => box?.querySelector(what)?.focus({ preventScroll: true }));
  function paste(event) {
    if (!lists || pasted !== null) return;
    const text = textOf(event.clipboardData);
    if (!linesIn(text, [type])) return;
    event.preventDefault();
    event.stopPropagation();
    query = '';
    error = '';
    pasted = text;
    hand('.go');
  }
  function leave() {
    pasted = null;
    changing = false;
    error = '';
    hand('input');
  }
  async function addAll() {
    if (busy || !lines) return;
    busy = true;
    error = '';
    done = 0;
    const all = lines;
    try {
      // the same answer the box shows, or the one still on its way
      await lists.add(all, held.length ? held : await lists.held(all), (count) => (done = count));
      names = null;
      last = `${all.length} ${type === 'person' ? 'people' : 'units'}`;
      leave();
    } catch (e) {
      error = e.message;
    } finally {
      busy = false;
    }
  }

  function key(event) {
    if (pasted !== null) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') choosing = true;
    else if (event.key === 'Enter' && typed && event.target.tagName === 'INPUT') {
      // the finder would take its first row, near enough by name and the wrong one
      if (choosing && event.currentTarget.querySelector('[role="option"][aria-selected="true"]')) return;
      event.preventDefault();
      event.stopPropagation();
      void enter();
    }
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="add" bind:this={box} use:holdsKeys onkeydowncapture={key} onpastecapture={paste} oninput={() => (choosing = false)}>
  {#if title}<h3>{title}</h3>{/if}
  {#if pasted !== null}
    <p class="how">{type === 'person' ? 'What is indented is a child of the line above it.' : 'What is indented goes under the line above it.'}</p>
    {#if changing || !lines}
      <textarea class="input" rows="9" spellcheck="false" aria-label="The list" bind:value={pasted}></textarea>
    {:else}
      <LinesRead {lines} {held} {side} />
    {/if}
    <div class="acts">
      <button type="button" class="btn btn-sm btn-primary go" disabled={busy || !lines} onclick={addAll}>{busy ? `Adding ${Math.min(done + 1, lines?.length ?? 1)} of ${lines?.length ?? 1}` : lines ? linesWords(lines, held, type) : 'Add'}</button>
      <button type="button" class="btn btn-sm btn-ghost" disabled={busy} onclick={() => { changing = !changing; hand(changing ? 'textarea' : '.go'); }}>{changing ? 'Read it again' : 'Change it'}</button>
      <button type="button" class="btn btn-sm btn-ghost" disabled={busy} onclick={leave}>Cancel</button>
    </div>
    {#if !lines}<p class="how">Two names or more, one a line.</p>{/if}
  {:else}
  {@render children?.()}
  <EntityFinder {caseId} {types} {exclude} label={title || (type === 'person' ? 'Add somebody' : 'Add a unit')} {placeholder} bind:query onpick={(entity) => add({ id: entity.id, label: entity.label, attrs })} {onclose} />
  {#if typed}
    {#if taken && !choosing}<p class="how">Enter takes the one the case has.</p>{/if}
    <button type="button" class="new" disabled={busy} onclick={make}>
      {#if type === 'organization'}<UnitSymbol side={side ?? 'unknown'} {arm} {echelon} size={34} />{:else}<span class="who"><Icon name="user" size={16} /></span>{/if}
      <span class="what"><span>New: <b dir="auto">{typed}</b></span>{#if type === 'organization'}<small>{kind || 'Its size and kind are set on its card'}</small>{/if}</span>
      {#if !taken && !choosing}<span class="key" title="Enter"><Icon name="enter" size={13} /></span>{/if}
    </button>
  {/if}
  {/if}
  {#if error}<p class="bad" role="alert">{error}</p>{:else if last && onclose}<p class="done" role="status">Added <bdi>{last}</bdi>. Type the next one, or close.</p>{/if}
</div>

<style>
  .add { display: flex; flex-direction: column; gap: 7px; min-height: 0; padding: 6px; }
  h3 { margin: 2px 2px 0; font-size: var(--fs-sm); font-weight: 600; }
  .new {
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 6px 8px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: var(--bg-2);
    color: var(--text-1);
    text-align: start;
    cursor: pointer;
  }
  .new:hover:not(:disabled) { background: var(--bg-3); }
  .who { display: grid; place-items: center; width: 34px; height: 34px; border-radius: 50%; background: var(--bg-3); color: var(--text-2); }
  .what { display: grid; flex: 1; min-width: 0; font-size: var(--fs-sm); }
  .what > span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { color: var(--text-2); font-size: var(--fs-xs); }
  .key { display: grid; color: var(--text-3); }
  p { margin: 0 2px; font-size: var(--fs-xs); }
  .bad { color: var(--danger); }
  .how { color: var(--text-2); }
  textarea { min-height: 120px; resize: vertical; font-family: var(--font-mono, monospace); font-size: var(--fs-xs); white-space: pre; tab-size: 4; }
  .acts { display: flex; flex-wrap: wrap; gap: 6px; }
  .done { color: var(--text-2); }
</style>
