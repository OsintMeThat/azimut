<script>
  /**
   * A web source for the pinned note: a link pasted or typed, looked up in the case and cited,
   * kept as a bookmark or downloaded (`LinkOffers.svelte`).
   */
  import { sourceAddress, lookupSource } from '../lib/notes/sources.js';
  import { holdsKeys } from '../lib/wall/keys.js';
  import FloatingMenu from './FloatingMenu.svelte';
  import LinkOffers from './LinkOffers.svelte';

  let { caseId, anchor, onpick = () => {}, onclose = () => {}, lookup = lookupSource } = $props();

  let typed = $state('');
  let offers = $state();
  const address = $derived(sourceAddress(typed));

  function key(event) {
    if (event.key !== 'Enter' || !address) return;
    event.preventDefault();
    offers?.take();
  }
</script>

<FloatingMenu {anchor} width={320} label="A source" role="dialog" align="end" {onclose}>
  <div class="source" use:holdsKeys>
    <input class="input" type="url" bind:value={typed} onkeydown={key}
      placeholder="Paste a link" aria-label="Link to cite" spellcheck="false" />
    {#if address}<LinkOffers bind:this={offers} {caseId} {address} {lookup} where="Cite it in the note" {onpick} />
    {:else}<p class="said">{typed.trim() ? 'A link starts with http:// or https://' : 'Looked up in the case first, so nothing is filed twice.'}</p>{/if}
  </div>
</FloatingMenu>

<style>
  .source { display: flex; flex-direction: column; gap: 4px; padding: 4px; }
  .source .input { width: 100%; box-sizing: border-box; margin-bottom: 2px; }
  .said { margin: 2px 6px; color: var(--text-3); font-size: var(--fs-xs); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
