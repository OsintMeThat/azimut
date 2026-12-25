<script>
  /**
   * Add a unit or somebody: one the case holds, or a new one by its name. A unit's name says its
   * size and kind by itself ("54th Mechanized Brigade"), and what was read off it is shown
   * before it is filed.
   *
   * Enter files what was typed; the arrows choose one of the case instead. The field is free for
   * the next name at once and each waits its turn to be filed, so a brigade is typed in one go; a
   * name that was refused comes back in the field. A list pasted is read with its indents and shown
   * as it will be filed, before it is.
   */
  import { onDestroy, tick } from 'svelte';
  import EntityFinder from '../../../components/EntityFinder.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { fetchAllEntities } from '../../../lib/catalog.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { fold, rankOf, readArm, readEchelon } from '../../../lib/wall/echelon.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { linesIn, textOf, whyNoList } from '../../../lib/wall/lines.js';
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
    /** Files `{ id?, label, attrs }`. It answers false when nothing was added after all, 'last' when the box has nothing more to ask. */
    onadd,
    /** What a pasted list does: `{ held(lines), add(lines, held, onstep) }`, `add` answering as `onadd` does; null for a box that asks for one. */
    lists = null,
    /** Whether something is typed or pasted and not filed yet. */
    dirty = $bindable(false),
    /** Whether a name entered is on its way to the case. */
    filing = $bindable(false),
    /** Out of sight, with all that is typed in it. */
    aside = false,
    onclose = null,
    /** What else the answer needs, over the field. */
    children,
  } = $props();

  let box = $state();
  const types = $derived([type, fresh].slice(0, 1));
  let query = $state('');
  let choosing = $state(false);
  /** A list on its way to the case. */
  let listing = $state(false);
  let error = $state('');
  let last = $state('');
  /** The names entered and not filed yet, each with what the box asked for when it was. */
  let waiting = $state.raw([]);
  const typed = $derived(query.trim());
  $effect(() => { dirty = Boolean(typed) || pasted !== null || (waiting.length > 0 && !filing); });
  const arm = $derived(type === 'organization' ? readArm(typed) : null);
  const echelon = $derived(type === 'organization' ? readEchelon(typed) : null);
  const kind = $derived(unitKind(arm, echelon));

  /** File a name in its turn; the field is free for the next one. */
  function add(what) {
    waiting = [...waiting, { ...what, was: query, to: onadd, not: exclude }];
    query = '';
    choosing = false;
    hand('input');
    return file();
  }
  let filed = Promise.resolve();
  const file = () => (filing ? filed : (filed = fileAll()));
  async function fileAll() {
    filing = true;
    error = '';
    let more;
    try {
      while (waiting.length && !gone) {
        const [{ id, label, attrs: said, asks, to, not }] = waiting;
        const known = asks ? await takes(label, said, not) : id;
        if (gone) throw new Error(`${label} was not added: its wall was left first.`);
        more = await to({ ...(known ? { id: known } : {}), label, attrs: said });
        names = null;
        last = more === false ? '' : label;
        waiting = waiting.slice(1);
      }
    } catch (e) {
      const [{ was }, ...rest] = waiting;
      if (gone) toast(e.message, 'danger');
      error = e.message;
      // the one refused is corrected where it was typed, unless the next is being typed there
      if (!query) [query, waiting] = [was, rest];
    } finally {
      filing = false;
    }
    if (error) leaving = false;
    else if (leaving || (more === 'last' && !typed && pasted === null)) onclose?.();
  }
  let leaving = false;
  /** Shut the box, once what was entered is filed. */
  export function close() {
    query = '';
    if (filing || listing) leaving = true;
    else onclose?.();
  }
  // the wall it was adding to is gone, or drawn otherwise: what still waits is said, not filed elsewhere
  let gone = false;
  onDestroy(() => {
    gone = true;
    const left = waiting.slice(filing ? 1 : 0).map((one) => one.label);
    if (left.length) toast(`Not added: ${left.join(', ')}.`, 'danger');
  });

  let pressed = 0;
  const PAUSE = 700;
  /** Once nobody is typing in the field: a question asked then takes no key of the next name. */
  export async function rests() {
    while (typed && !gone && Date.now() - pressed < PAUSE) await new Promise((done) => setTimeout(done, 60));
  }

  const attrs = $derived({ ...(arm ? { arm } : {}), ...(echelon ? { echelon } : {}) });
  /** The case's names, read once for as long as nothing here changed: most names typed are new. */
  let names = null;
  $effect(() => { void fresh; names = null; });
  /**
   * The one of the case that Enter takes by its very name, or null for a new one. Each battalion
   * has its A Company, so a small unit of another command is another unit; a larger one is asked
   * about, as moved.
   */
  async function takes(label, said, not = exclude) {
    const name = fold(label);
    names ??= fetchAllEntities(caseId, { types: [type] });
    // asked again next time: with no answer, a name the case has would be filed twice
    names.catch(() => (names = null));
    const known = (await names).filter((row) => name && fold(row.label) === name && row.status !== 'suggested' && !not.includes(row.id));
    if (!known.length) return null;
    const here = (await lists?.held([{ label, attrs: said, under: null }]))?.[0]?.id;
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
    const wait = setTimeout(() => void takes(label, said).then((id) => { if (still) taken = id; }, () => {}), 200);
    return () => { still = false; clearTimeout(wait); };
  });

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
    if (pasted !== null) return;
    const text = textOf(event.clipboardData);
    // a field of one line would run them together
    if (text.split(/\r\n?|\n/).filter((line) => line.trim()).length < 2) return;
    event.preventDefault();
    event.stopPropagation();
    if (!lists) return void (error = 'One name at a time here.');
    error = '';
    pasted = text;
    changing = !linesIn(text, [type]);
    hand(changing ? 'textarea' : '.go');
  }
  function leave() {
    pasted = null;
    changing = false;
    error = '';
    hand('input');
  }
  async function addAll() {
    if (listing || !lines) return;
    listing = true;
    error = '';
    done = 0;
    const all = lines;
    try {
      await filed;
      const known = await lists.held(all);
      if (gone) return void toast('The list was not added: its wall was left first.', 'danger');
      const more = await lists.add(all, known, (count) => (done = count));
      names = null;
      last = `${all.length} ${type === 'person' ? 'people' : 'units'}`;
      leave();
      if (leaving || (more === 'last' && !typed)) onclose?.();
    } catch (e) {
      error = e.message;
    } finally {
      listing = false;
    }
  }

  function key(event) {
    if (pasted !== null || event.isComposing) return;
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') choosing = true;
    else if (event.key === 'Enter' && typed && event.target.tagName === 'INPUT') {
      // the finder would take its first row, near enough by name and the wrong one
      if (choosing && event.currentTarget.querySelector('[role="option"][aria-selected="true"]')) return;
      event.preventDefault();
      event.stopPropagation();
      void add({ label: typed, attrs, asks: true });
    }
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="add" class:aside bind:this={box} use:holdsKeys onkeydowncapture={key} onpastecapture={paste} oninput={() => { choosing = leaving = false; pressed = Date.now(); }}>
  {#if title}<h3>{title}</h3>{/if}
  {#if pasted !== null}
    <p class="how">{type === 'person' ? 'What is indented is a child of the line above it.' : 'What is indented goes under the line above it.'}</p>
    {#if changing || !lines}
      <textarea class="input" rows="9" spellcheck="false" aria-label="The list" bind:value={pasted}></textarea>
    {:else}
      <LinesRead {lines} {held} {side} />
    {/if}
    <div class="acts">
      <button type="button" class="btn btn-sm btn-primary go" disabled={listing || !lines} onclick={addAll}>{listing ? `Adding ${Math.min(done + 1, lines?.length ?? 1)} of ${lines?.length ?? 1}` : lines ? linesWords(lines, held, type) : 'Add'}</button>
      <button type="button" class="btn btn-sm btn-ghost" disabled={listing || !lines} onclick={() => { changing = !changing; hand(changing ? 'textarea' : '.go'); }}>{changing ? 'Read it again' : 'Change it'}</button>
      <button type="button" class="btn btn-sm btn-ghost" disabled={listing} onclick={leave}>Cancel</button>
    </div>
    {#if !lines}<p class="how" role="status">{whyNoList(pasted)}</p>{/if}
  {:else}
  {@render children?.()}
  <EntityFinder {caseId} {types} {exclude} label={title || (type === 'person' ? 'Add somebody' : 'Add a unit')} {placeholder} bind:query onpick={(entity) => add({ id: entity.id, label: entity.label, attrs })} onclose={onclose && close} />
  {#if typed}
    {#if taken && !choosing}<p class="how">Enter takes the one the case has.</p>{/if}
    <button type="button" class="new" onclick={() => add({ label: typed, attrs })}>
      {#if type === 'organization'}<UnitSymbol side={side ?? 'unknown'} {arm} {echelon} size={34} />{:else}<span class="who"><Icon name="user" size={16} /></span>{/if}
      <span class="what"><span>New: <b dir="auto">{typed}</b></span>{#if type === 'organization'}<small>{kind || 'Its size and kind are set on its card'}</small>{/if}</span>
      {#if !taken && !choosing}<span class="key" title="Enter"><Icon name="enter" size={13} /></span>{/if}
    </button>
  {/if}
  {/if}
  {#if error}
    <p class="bad" role="alert">{error}</p>
    {#if waiting.length}<p class="how">Not added yet: <bdi>{waiting.map((one) => one.label).join(', ')}</bdi>. <button type="button" class="btn btn-xs" onclick={file}>Try again</button></p>{/if}
  {:else if waiting.length > 1}<p class="done" role="status">Adding {waiting.length} names…</p>
  {:else if last && onclose}<p class="done" role="status">Added <bdi>{last}</bdi>. Type the next one, or close.</p>{/if}
</div>

<style>
  .add { display: flex; flex-direction: column; gap: 7px; min-height: 0; padding: 6px; }
  .aside { display: none; }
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
