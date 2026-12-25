<script>
  /**
   * Add a unit or somebody: one the case holds, or a new one by its name. A unit's name says its
   * size and kind by itself ("54th Mechanized Brigade"), and what was read off it is shown
   * before it is filed.
   *
   * Enter files what was typed; the arrows choose one of the case instead. The box stays open
   * for the next one, so a brigade is typed in one go.
   */
  import { onMount, tick } from 'svelte';
  import EntityFinder from '../../../components/EntityFinder.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { fold, readArm, readEchelon } from '../../../lib/wall/echelon.js';
  import { unitKind } from '../../../lib/wall/symbols.js';
  import UnitSymbol from '../UnitSymbol.svelte';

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
    onclose = null,
    /** What else the answer needs, over the field. */
    children,
  } = $props();

  let box = $state();
  // a floating box moves to the end of the page once made, and lets go of the hand on its way
  onMount(() => void tick().then(() => box?.querySelector('input')?.focus({ preventScroll: true })));

  const types = $derived([type, fresh].slice(0, 1));
  let query = $state('');
  let choosing = $state(false);
  let busy = $state(false);
  let error = $state('');
  let last = $state('');
  const typed = $derived(query.trim());
  const arm = $derived(type === 'organization' ? readArm(typed) : null);
  const echelon = $derived(type === 'organization' ? readEchelon(typed) : null);
  const kind = $derived(unitKind(arm, echelon));

  async function add(what) {
    if (busy) return;
    busy = true;
    error = '';
    try {
      await onadd(what);
      last = what.label;
      query = '';
      choosing = false;
    } catch (e) {
      error = e.message;
    } finally {
      busy = false;
    }
  }
  const make = () => add({ label: typed, attrs: { ...(arm ? { arm } : {}), ...(echelon ? { echelon } : {}) } });

  function key(event) {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') choosing = true;
    else if (event.key === 'Enter' && typed && event.target.tagName === 'INPUT') {
      // the finder would take its first row, near enough by name and the wrong one
      const row = event.currentTarget.querySelector('[role="option"][aria-selected="true"] .name');
      if (row && (choosing || fold(row.textContent) === fold(typed))) return;
      event.preventDefault();
      event.stopPropagation();
      void make();
    }
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="add" bind:this={box} onkeydowncapture={key} oninput={() => (choosing = false)}>
  {#if title}<h3>{title}</h3>{/if}
  {@render children?.()}
  <EntityFinder {caseId} {types} {exclude} label={title || (type === 'person' ? 'Add somebody' : 'Add a unit')} {placeholder} bind:query onpick={(entity) => add({ id: entity.id, label: entity.label })} {onclose} />
  {#if typed}
    <button type="button" class="new" disabled={busy} onclick={make}>
      {#if type === 'organization'}<UnitSymbol side={side ?? 'unknown'} {arm} {echelon} size={34} />{:else}<span class="who"><Icon name="user" size={16} /></span>{/if}
      <span class="what"><span>New: <b dir="auto">{typed}</b></span>{#if type === 'organization'}<small>{kind || 'Its size and kind are set on its card'}</small>{/if}</span>
      <span class="key" title="Enter"><Icon name="enter" size={13} /></span>
    </button>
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
  .done { color: var(--text-2); }
</style>
