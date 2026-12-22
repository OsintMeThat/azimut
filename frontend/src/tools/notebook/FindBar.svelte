<script>
  /**
   * Find in the note open (Ctrl+F): the words typed, how many places hold them and which one
   * shows. Enter goes to the next, Shift+Enter to the one before, Escape closes and gives the
   * keys back to the note. What finds them is the Notebook's: the text in Write, the page in Read.
   */
  import { untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';

  let { query = $bindable(''), count = 0, at = -1, onnext = () => {}, onprev = () => {}, onclose = () => {} } = $props();

  let field = $state(null);
  // opened again while open (Ctrl+F twice): the words selected to type over
  export function focus() {
    field?.focus();
    field?.select();
  }
  $effect(() => { if (field) untrack(focus); });

  const said = $derived(!query.trim() ? '' : count ? `${at + 1} of ${count >= 5000 ? '5000+' : count}` : 'None');

  function keys(event) {
    if (event.key === 'Enter') { event.preventDefault(); if (event.shiftKey) onprev(); else onnext(); }
    else if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); onclose(); }
  }
</script>

<div class="find-bar" role="search" aria-label="Find in the note">
  <Icon name="search" size={14} />
  <input bind:this={field} bind:value={query} onkeydown={keys} placeholder="Find in the note" aria-label="Find in the note"
    spellcheck="false" autocomplete="off" />
  <span class="said" class:none={said === 'None'} role="status">{said}</span>
  <button type="button" class="step" title="The one before (Shift+Enter)" aria-label="Previous match" disabled={!count} onclick={() => onprev()}>
    <Icon name="chevronUp" size={14} /></button>
  <button type="button" class="step" title="The next one (Enter)" aria-label="Next match" disabled={!count} onclick={() => onnext()}>
    <Icon name="chevronDown" size={14} /></button>
  <button type="button" class="step" title="Close (Esc)" aria-label="Close the search" onclick={() => onclose()}><Icon name="x" size={14} /></button>
</div>

<style>
  .find-bar {
    position: absolute; top: 10px; right: 18px; z-index: 5; display: flex; align-items: center; gap: 6px; padding: 5px 6px 5px 10px;
    border: 1px solid var(--border); border-radius: var(--r-lg); background: var(--bg-2); box-shadow: var(--shadow-2); color: var(--text-3);
  }
  input { width: 220px; border: none; background: none; color: var(--text-1); font: inherit; font-size: var(--fs-sm); outline: none; }
  .said { min-width: 56px; color: var(--text-2); font-size: var(--fs-xs); font-variant-numeric: tabular-nums; text-align: right; }
  .said.none { color: var(--warn); }
  .step { display: inline-grid; place-items: center; width: 24px; height: 24px; border: none; border-radius: var(--r-md); background: none; color: var(--text-2); cursor: pointer; }
  .step:hover:not(:disabled) { background: var(--bg-3); color: var(--text-1); }
  .step:disabled { opacity: .4; cursor: default; }
</style>
