<script>
  /** What stands for a thing in a row: its picture or its crest, a unit's symbol when it has neither. */
  import { sideOf } from '../../../lib/wall/cardFacts.js';
  import { isUnit } from '../../../lib/wall/peopleCards.js';
  import Face from '../Face.svelte';
  import UnitSymbol from '../UnitSymbol.svelte';

  let {
    entity, size = 28,
    /** The wall it is on, which says whose unit it is; none away from one. */
    wall = null,
  } = $props();

  const symbol = $derived(!entity?.picture && isUnit(entity, wall?.state.spec));
</script>

{#if symbol}
  <span class="look" style:--size="{size}px" aria-hidden="true"><UnitSymbol side={wall ? sideOf(wall.facts, wall.state.spec, entity.id, wall.day) ?? 'unknown' : 'unknown'} arm={entity.attrs?.arm ?? null} echelon={entity.attrs?.echelon ?? null} size={Math.round(size * 1.3)} /></span>
{:else}<Face {entity} {size} />{/if}

<style>
  /* the frame is drawn with room for the size above it: let out of its box, it lines up with the faces */
  .look { display: grid; flex: none; place-content: center; width: var(--size); height: var(--size); }
  .look :global(svg) { overflow: visible; }
</style>
