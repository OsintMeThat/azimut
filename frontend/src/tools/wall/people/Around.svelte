<script>
  /** What a card is tied to and that is not on this wall: bring in one, some, or all of it. */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import { api } from '../../../lib/api.js';
  import { entityLabel } from '../../../lib/entityTypes.svelte.js';
  import Icon from '../../../components/Icon.svelte';
  import Face from '../Face.svelte';

  let { caseId, card, at, onWall, onbring, onclose } = $props();

  let items = $state.raw(null);
  let more = $state(false);
  let failed = $state('');
  $effect(() => {
    let live = true;
    api.get(`/api/cases/${encodeURIComponent(caseId)}/walls/around/${encodeURIComponent(card.id)}`)
      .then((body) => { if (live) { items = body.items ?? []; more = Boolean(body.truncated); } }, (error) => { if (live) failed = error.message; });
    return () => (live = false);
  });
  const left = $derived((items ?? []).filter((entity) => !onWall.has(entity.id)));
  $effect(() => {
    // the last one brought in: nothing left to say
    if (items?.length && !left.length) onclose();
  });
</script>

<FloatingMenu {at} width={280} role="dialog" label="Tied to {card.name}, not on this wall" column {onclose}>
  <div class="fm-head">Tied to {card.name}</div>
  <div class="rows">
    {#each left as entity (entity.id)}
      <button type="button" class="fm-item" title="Put it on the wall" onclick={() => onbring([entity.id])}>
        <Face {entity} size={24} /><span class="fm-grow" dir="auto">{entity.label}</span><small>{entityLabel(entity.type)}</small>
      </button>
    {:else}
      <p class="fm-note" role="status">{failed || (items ? 'Everything it is tied to is on the wall.' : 'Looking…')}</p>
    {/each}
    {#if more}<p class="fm-note">Only the first ones are listed.</p>{/if}
  </div>
  {#if left.length > 1}
    <div class="fm-sep" role="separator"></div>
    <button type="button" class="fm-item all" onclick={() => onbring(left.map((entity) => entity.id))}><Icon name="plus" size={14} /><span class="fm-grow">Bring in all {left.length}</span></button>
  {/if}
</FloatingMenu>

<style>
  .rows {
    flex: 1;
    min-height: 40px;
    overflow-y: auto;
  }
  small {
    flex: none;
    color: var(--text-3);
    font-size: 11px;
  }
  .all {
    flex: none;
    color: var(--accent);
  }
</style>
