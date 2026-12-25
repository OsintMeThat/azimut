<script>
  /**
   * Hand a wall over, or bring one in. With no wall open (the list of walls), it only brings
   * one in, onto a new wall.
   */
  import Modal from '../../components/Modal.svelte';
  import { ignorePasteTarget } from '../../lib/clipboardPaste.js';
  import BringWall from './share/BringWall.svelte';
  import SendWall from './share/SendWall.svelte';

  let {
    wall,
    /** The canvas on screen, to show what came (`fit`). */
    canvas = null,
    /** 'send' | 'bring' */
    start = 'send',
    onclose,
  } = $props();

  const open = $derived(Boolean(wall.state.name));
  // svelte-ignore state_referenced_locally
  let turned = $state(start);
  const side = $derived(open ? turned : 'bring');

  let bring = $state();
  /** What is pasted outside a field is for here, not for the wall behind. */
  function paste(event) {
    if (ignorePasteTarget(event.target)) return;
    event.stopPropagation();
    bring?.paste(event);
  }
</script>

<svelte:window onpastecapture={paste} />

<Modal title={open ? 'Share this wall' : 'Bring in a wall'} width="min(1080px, calc(100vw - 48px))" {onclose}>
  <div class="share">
    {#if open}
      <div class="sides" role="tablist" aria-label="Send or bring in">
        <button type="button" role="tab" id="share-send" aria-controls="share-panel" aria-selected={side === 'send'} class:on={side === 'send'} onclick={() => (turned = 'send')}>Send</button>
        <button type="button" role="tab" id="share-bring" aria-controls="share-panel" aria-selected={side === 'bring'} class:on={side === 'bring'} onclick={() => (turned = 'bring')}>Bring in</button>
      </div>
    {/if}
    <div class="panel" id="share-panel" role={open ? 'tabpanel' : undefined} aria-labelledby={open ? `share-${side}` : undefined}>
      {#if side === 'send'}
        <SendWall {wall} {onclose} />
      {:else}
        <BringWall bind:this={bring} {wall} {canvas} {onclose} />
      {/if}
    </div>
  </div>
</Modal>

<style>
  .share {
    display: flex;
    flex-direction: column;
    gap: 14px;
    height: min(640px, calc(100vh - 170px));
    min-height: 0;
  }
  .sides {
    display: flex;
    align-self: flex-start;
    flex: none;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-0);
  }
  .sides button {
    padding: 5px 16px;
    border: 0;
    border-radius: var(--r-sm);
    background: none;
    color: var(--text-2);
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .sides button:hover {
    color: var(--text-1);
  }
  .sides button.on {
    background: var(--bg-3);
    color: var(--text-1);
    font-weight: 600;
  }
  .panel {
    display: flex;
    flex: 1;
    flex-direction: column;
    min-height: 0;
  }
</style>
