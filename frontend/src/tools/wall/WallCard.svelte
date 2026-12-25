<script>
  /**
   * The panel of what is picked on the wall: what is known of it, since when, and how.
   *
   * It floats over the right of the room and goes when nothing is picked. Each line is edited
   * where it stands and saved as it is left, through the wall's own acts, so Undo covers it.
   */
  import Icon from '../../components/Icon.svelte';
  import { loadEntityTypes } from '../../lib/entityTypes.svelte.js';
  import { loadRelationTypes } from '../../lib/relations.svelte.js';
  import { tieKey } from '../../lib/wall/cardActs.js';
  import { tieOf } from '../../lib/wall/cardFacts.js';
  import { knownWall } from '../../lib/wall/known.js';
  import ApartCard from './card/ApartCard.svelte';
  import EntityCard from './card/EntityCard.svelte';
  import ManyCard from './card/ManyCard.svelte';
  import TieCard from './card/TieCard.svelte';

  let { wall: held, canvas = null } = $props();

  /** It answers with all the case says of what is picked, whether the other end is on the wall or not. */
  const wall = $derived(knownWall(held));

  loadEntityTypes();
  loadRelationTypes();

  const picked = $derived(wall.state.sel);
  const entity = $derived(picked?.kind === 'entity' ? held.entity(picked.id) : null);
  const found = $derived(picked?.kind === 'link' || picked?.kind === 'statement' ? tieOf(wall.facts, picked.kind, picked.id) : null);
  /** A tie just turned into a statement reads as it was until the scene holds the new one. */
  const tie = $derived(found ?? picked?.was ?? null);
  /** Two sightings too far apart, by the ids of both. */
  const pair = $derived(picked?.kind === 'apart' ? picked.id.split(' ').map((id) => tieOf(wall.facts, 'statement', id)) : null);
  const several = $derived(wall.state.many.map((id) => held.entity(id)).filter(Boolean));
  const name = $derived(entity ? entity.label : tie ? 'A tie' : pair?.every(Boolean) ? 'Two sightings' : several.length > 1 ? `${several.length} cards` : '');

  $effect(() => {
    if (found && picked.was) picked.was = null;
  });

  function close() {
    wall.pick(null);
    if (wall.state.many.length) wall.pickMany([]);
  }
  function key(event) {
    // a field that gives up its own edit on Escape stops it there
    if (event.key !== 'Escape' || event.defaultPrevented) return;
    event.stopPropagation();
    close();
  }
</script>

{#if name}
  <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
  <aside class="wall-card" data-over="right" aria-label={name} onkeydown={key}>
    <button type="button" class="close" aria-label="Close" title="Close, Esc" onclick={close}><Icon name="x" size={14} /></button>
    <div class="inside">
      <!-- a list of one: a card that goes keeps the thing it was of, so that what it still has to save is written there -->
      {#if entity}{#each [entity] as one (one.id)}<EntityCard {wall} {canvas} entity={one} />{/each}
      {:else if tie}{#each [tie] as one (tieKey(one.id))}<TieCard {wall} {canvas} tie={one} />{/each}
      {:else if pair?.every(Boolean)}{#key picked.id}<ApartCard {wall} {canvas} {pair} />{/key}
      {:else}<ManyCard {wall} {canvas} entities={several} />{/if}
    </div>
  </aside>
{/if}

<style>
  .wall-card {
    position: absolute;
    z-index: 6;
    top: var(--wall-top, 12px);
    right: 12px;
    display: flex;
    width: min(336px, calc(100% - 24px));
    max-height: calc(100% - var(--wall-top, 12px) - 12px);
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    box-shadow: var(--shadow-2);
    color: var(--text-1);
    animation: motion-pop-in var(--motion-pop) var(--ease-out) backwards;
  }
  .inside {
    flex: 1;
    min-width: 0;
    /* The end of a long card scrolls clear of the compass in the window's corner. */
    padding: 13px 14px 56px;
    overflow: hidden auto;
    overscroll-behavior: contain;
    scrollbar-width: thin;
  }
  .inside :global(.part) { margin-top: 12px; }
  .inside :global(.part + .part) { padding-top: 11px; border-top: 1px solid var(--border); }
  .inside :global(.part.tail), .inside :global(.part.waiting) { padding-top: 0; border-top: 0; }
  .inside :global(.part.waiting) { border-top: 1px dashed var(--border-strong); padding-top: 9px; }
  .close {
    position: absolute;
    z-index: 1;
    top: 9px;
    right: 9px;
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border-radius: var(--r-sm);
    background: var(--bg-1);
    color: var(--text-2);
    cursor: pointer;
  }
  .close:hover { background: var(--bg-3); color: var(--text-1); }
</style>
