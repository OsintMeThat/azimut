<script>
  /**
   * Find somebody or something in the case, or file what was typed when it is not there yet.
   *
   * Under the button that opened it, over the wall. `onpick` gets an entity, or
   * `{ type, label }` for one to file first (`cardActs.join` does both). Among sources, the address
   * of a page is taken as the link it is: cited when the case has it, else kept or downloaded.
   */
  import EntityFinder from '../../../components/EntityFinder.svelte';
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import LinkOffers from '../../../components/LinkOffers.svelte';
  import { entityLabel } from '../../../lib/entityTypes.svelte.js';
  import { sourceAddress } from '../../../lib/notes/sources.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';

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
    /** Whether an address typed here is a page to cite. */
    links = false,
    /** One more answer above the list: `{ label, icon, run }`. */
    also = [],
    /** What is typed, for a form that keeps what it holds. */
    query = $bindable(''),
    onpick,
    onclose,
  } = $props();

  const typed = $derived(query.trim());
  const address = $derived(links ? sourceAddress(query) : null);
  let offers = $state();
  let busy = $state('');
  let error = $state('');

  function pick(what) {
    query = '';
    onpick(what);
    onclose?.();
  }
  /** A page becomes an item of the case first, which is then the one picked. */
  async function cite(offer) {
    if (busy) return;
    busy = offer.busy ?? 'Keeping the link…';
    error = '';
    try {
      const { text } = await offer.put();
      const [, id, label] = /\[\[entity:([^|\]]+)\|([^\]]*)/.exec(text) ?? [];
      if (id) pick({ id, label });
    } catch (e) {
      error = e.message;
    } finally {
      busy = '';
    }
  }
  /** While an address is typed there is no list, so its Enter is answered here. */
  function key(event) {
    if (!address || event.key !== 'Enter' || event.target.tagName !== 'INPUT') return;
    event.preventDefault();
    event.stopPropagation();
    offers?.take();
  }
</script>

{#snippet page()}
  {#if error}<p class="fm-note bad" role="alert">{error}</p>{/if}
  {#if busy}<p class="fm-note" role="status">{busy}</p>
  {:else}<div><LinkOffers bind:this={offers} {caseId} {address} onpick={cite} /></div>{/if}
{/snippet}

<FloatingMenu {anchor} width={320} role="dialog" {label} column stays={Boolean(typed)} {onclose}>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="pick" use:holdsKeys={false} onkeydowncapture={key}>
    {#each also as act (act.label)}
      <button type="button" class="fm-item" onclick={() => { onclose?.(); act.run(); }}><Icon name={act.icon} size={14} /><span class="fm-grow">{act.label}</span></button>
    {/each}
    <EntityFinder {caseId} {types} {exclude} {order} {label} {placeholder} bind:query onpick={pick} onnone={() => make.length && pick({ type: make[0], label: typed })} {onclose} instead={address ? page : null} />
    {#if typed && !address}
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
  .bad { color: var(--danger); }
</style>
