<script>
  /**
   * A feature of the analyst's own layer, edited on the map where it was pressed: the
   * layer editor's own sheet, on the card. Each field saves as it is set, so closing the
   * card, by its cross, a press elsewhere on the map or Escape, loses nothing. It takes the
   * keyboard as it opens, and gives it to the map as it closes. The layer's
   * editor stays shut; Open the layer goes there with the feature picked.
   *
   * What opens it, and the session it edits through, are in `lib/map/personalLayers.svelte.js`.
   */
  import { untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import LayerFeatureSheet from './LayerFeatureSheet.svelte';
  import { LAYER_HELP as HELP } from '../../lib/map/layerHelp.js';
  import { openMapCard } from '../../lib/map/mapCard.js';

  let {
    /** The map's engine. */
    engine,
    /** `{ at, offset }`: where the card hangs. */
    spot,
    controller,
    title = '',
    onclose,
    /** Hand the feature to the layer's editor. */
    onlayer = null,
    onremove = null,
    ondeleteplace = null,
    onfollowed = null,
    /** Stands in for the map's own card in tests. */
    openCard = openMapCard,
  } = $props();

  let node = $state(null);
  let held = null;

  $effect(() => {
    if (!node || !engine?.impl) return;
    const card = node, map = engine.impl;
    held = openCard(map, { ...spot, element: card, className: 'added-layer-card layer-quick', maxWidth: '348px', onclose });
    card.focus({ preventScroll: true });
    return () => {
      // a card its cross closed has left the page already, the focus gone with it
      const holds = document.activeElement === document.body || card.contains(document.activeElement);
      held?.remove();
      held = null;
      if (holds) map.getCanvas?.()?.focus({ preventScroll: true });
    };
  });

  // a marker given another position takes its card along
  const point = $derived(controller.selected?.geometry.type === 'Point' ? controller.selected.geometry.coordinates : null);
  $effect(() => { if (point) held?.move(point); });

  // removed from the layer, or not in it any more
  $effect(() => { if (!controller.loading && !controller.selected) untrack(() => onclose()); });

  function onkeydown(event) {
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    event.stopPropagation();
    // a field saves as it is left
    if (node.contains(document.activeElement)) document.activeElement.blur();
    onclose();
  }
</script>

<!-- the map's card takes the inner element with it, so an outer one stays for the page -->
<div hidden>
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <div class="quick-edit" role="dialog" aria-label="Edit feature" tabindex="-1" bind:this={node} {onkeydown}>
    <div class="scroll">
      <LayerFeatureSheet {controller} quick {onfollowed} {ondeleteplace} {onremove} />
    </div>
    <footer>
      <button type="button" class="foot" disabled={!controller.canUndo} title={HELP.quickUndo} onclick={() => controller.undo()}>
        <Icon name="undo" size={12} /> Undo
      </button>
      <span class="saved" aria-live="polite">{controller.pending ? 'Saving…' : controller.formChanged ? 'Not saved yet' : `Saved in ${title || 'the layer'}`}</span>
      {#if onlayer}
        <button type="button" class="foot" title={HELP.quickLayer} onclick={onlayer}><Icon name="layers" size={12} /> Open the layer</button>
      {/if}
    </footer>
  </div>
</div>

<style>
  .quick-edit { width: 300px; outline: none; }
  .scroll { max-height: min(430px, max(180px, 100vh - 340px)); margin: 0 -6px 0 0; padding-right: 6px; overflow-y: auto; overscroll-behavior: contain; }
  footer { display: flex; align-items: center; gap: 8px; margin-top: 8px; padding-top: 7px; border-top: 1px solid var(--border); font-size: 10.5px; }
  .foot { display: inline-flex; align-items: center; gap: 4px; flex: none; height: 22px; padding: 0 6px; border-radius: var(--r-sm); color: var(--text-2); cursor: pointer; }
  .foot:first-child { margin-left: -6px; }
  .foot:hover:not(:disabled) { background: var(--bg-3); color: var(--text-1); }
  .foot:disabled { color: var(--text-3); opacity: .55; cursor: default; }
  .saved { flex: 1; min-width: 0; overflow: hidden; color: var(--text-3); text-align: center; text-overflow: ellipsis; white-space: nowrap; }
</style>
