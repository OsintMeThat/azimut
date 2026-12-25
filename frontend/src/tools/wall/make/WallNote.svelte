<script>
  /**
   * A note of a drawn reading: words that are only this wall's, on the card it is about or on its
   * own. Pressed, it is written in; dragged, it is put on another card or on the ground.
   */
  import Icon from '../../../components/Icon.svelte';
  import Note from '../people/Note.svelte';

  let {
    text,
    writing = false,
    active = false,
    faded = false,
    onpress = null, onmenu = null,
    onwrite, ondone, ondelete,
  } = $props();

  /** Typed in, it grows over what is under it; the wall makes room once it is done. */
  let tall = $state(0);
  const grow = (event) => { tall = event.target.scrollHeight + 28; };
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="wall-note" class:writing class:faded style:min-height={writing && tall ? `${tall}px` : null} oninput={grow}>
  {#if writing}
    <Note free={{ kind: 'note', text }} editing ondone={(words) => { tall = 0; ondone(words); }} />
  {:else}
    <button type="button" class="paper" data-card tabindex={active ? 0 : -1} aria-label="Note: {text}" title="Click to write in it. Drag it onto what it is about" onpointerdown={onpress} oncontextmenu={onmenu} onclick={onwrite}>
      <Note free={{ kind: 'note', text }} />
    </button>
    {#if ondelete}<button type="button" class="off" tabindex={active ? 0 : -1} title="Delete this note" aria-label="Delete this note" onclick={ondelete}><Icon name="x" size={12} /></button>{/if}
  {/if}
</div>

<style>
  .wall-note {
    position: relative;
    display: flex;
    width: 100%;
    min-height: 100%;
    border-radius: 3px;
    box-shadow: var(--shadow-1);
  }
  .writing {
    z-index: 4;
    box-shadow: 0 0 0 2px var(--accent), var(--shadow-2);
  }
  .writing > :global(*) { flex: 1; min-width: 0; height: auto; }
  .faded { opacity: 0.35; }
  .paper { display: block; width: 100%; border-radius: inherit; text-align: start; cursor: grab; }
  .paper:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  .off { position: absolute; top: 3px; right: 3px; display: grid; place-items: center; width: 22px; height: 22px; border-radius: var(--r-sm); color: #2b2618; opacity: 0; cursor: pointer; }
  .off:hover { background: rgba(0, 0, 0, 0.12); }
  .wall-note:hover .off, .wall-note:focus-within .off { opacity: 0.75; }
</style>
