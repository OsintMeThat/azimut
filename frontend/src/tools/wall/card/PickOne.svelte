<script>
  /**
   * Find somebody or something in the case, or file what was typed when it is not there yet.
   *
   * Under the button that opened it, over the wall. `onpick` gets an entity, or
   * `{ type, label }` for one to file first (`cardActs.join` does both).
   */
  import EntityFinder from '../../../components/EntityFinder.svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { entityLabel } from '../../../lib/entityTypes.svelte.js';

  let {
    caseId,
    anchor,
    /** The types it may be; the first is what a typed name files. */
    types,
    /** Types a typed name may be filed as, none when it must exist already. */
    make = types.slice(0, 1),
    exclude = [],
    order = '',
    label,
    placeholder = 'Search the case…',
    /** One more answer above the list: `{ label, icon, run }`. */
    also = [],
    onpick,
    onclose,
  } = $props();

  let query = $state('');
  const typed = $derived(query.trim());
  const pick = (what) => {
    onpick(what);
    onclose?.();
  };
</script>

<FloatingMenu {anchor} width={320} role="dialog" {label} column {onclose}>
  <div class="pick">
    {#each also as act (act.label)}
      <button type="button" class="fm-item" onclick={() => { onclose?.(); act.run(); }}><Icon name={act.icon} size={14} /><span class="fm-grow">{act.label}</span></button>
    {/each}
    <EntityFinder {caseId} {types} {exclude} {order} {label} {placeholder} bind:query onpick={pick} onnone={() => make.length && pick({ type: make[0], label: typed })} {onclose} />
    {#if typed}
      {#each make as type (type)}
        <button type="button" class="fm-item new" onclick={() => pick({ type, label: typed })}>
          <Icon name="plus" size={14} /><span class="fm-grow">New {entityLabel(type).toLowerCase()} “<bdi>{typed}</bdi>”</span>
        </button>
      {/each}
    {/if}
  </div>
</FloatingMenu>

<style>
  .pick { display: flex; flex-direction: column; gap: 6px; min-height: 0; padding: 5px; }
  .new { border-top: 1px solid var(--border); border-radius: 0; }
</style>
