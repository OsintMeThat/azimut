<script>
  /** Several cards at once: who they are, what ties them, and one tie given to all of them. */
  import FloatingMenu from '../../../components/FloatingMenu.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { join } from '../../../lib/wall/cardActs.js';
  import { many, rowsOf, tieOf } from '../../../lib/wall/cardFacts.js';
  import { offersFor } from '../../../lib/wall/cardOffers.js';
  import { holdsKeys } from '../../../lib/wall/keys.js';
  import { sentence } from '../../../lib/wall/words.js';
  import { relationReading } from '../../../lib/relations.svelte.js';
  import Face from '../Face.svelte';
  import PickOne from './PickOne.svelte';

  let { wall, canvas = null, entities } = $props();

  const ids = $derived(new Set(entities.map((entity) => entity.id)));
  const between = $derived.by(() => {
    const found = new Map();
    for (const entity of entities) for (const row of rowsOf(wall.facts, entity.id, wall.day)) if (row.way === 'out' && ids.has(row.other)) found.set(row.id, row);
    return [...found.values()].map((row) => tieOf(wall.facts, row.kind, row.id)).filter(Boolean);
  });
  /** What every one of them may be tied to. */
  const offers = $derived.by(() => {
    const [first, ...rest] = [...new Set(entities.map((entity) => entity.type))];
    const open = rest.map((type) => new Set(offersFor(type).map((offer) => offer.id)));
    return offersFor(first).filter((offer) => open.every((set) => set.has(offer.id)));
  });

  let button = $state();
  let menu = $state(false);
  let offer = $state(null);

  const says = (tie) => (tie.states ? sentence(tie.states, wall.nameOf(tie.subject), wall.nameOf(tie.target), { ...tie, value: tie.nature }) : `${wall.nameOf(tie.subject)} ${relationReading(tie.type)} ${wall.nameOf(tie.target)}`);
  async function tieAll(other) {
    const { states, way } = offer;
    offer = null;
    try {
      await wall.together(`Tied ${entities.length} cards to ${other.label}`, async (wall) => {
        let end = other;
        if (!end.id) {
          const made = await wall.addEntity({ type: other.type, label: other.label });
          end = { id: made.id, label: other.label, type: other.type };
        }
        for (const entity of entities) if (entity.id !== end.id) await join(wall, { states, way, id: entity.id, other: end });
      });
    } catch (e) {
      toast(e.message, 'danger');
    }
  }
</script>

<header><h2>{many(entities.length, 'card')} picked</h2></header>
<section class="part">
  <ul>
    {#each entities as entity (entity.id)}
      <li><button type="button" onclick={() => { wall.pick('entity', entity.id); canvas?.reveal?.(entity.id); }}><Face {entity} size={26} /><span dir="auto">{entity.label}</span></button></li>
    {/each}
  </ul>
</section>
{#if between.length}
  <section class="part">
    <h3>Between them</h3>
    <ul>{#each between as tie (tie.id)}<li><button type="button" onclick={() => wall.pick(tie.kind, tie.id)}><span dir="auto">{says(tie)}</span></button></li>{/each}</ul>
  </section>
{/if}
{#if offers.length}
  <section class="part"><button type="button" class="btn btn-sm" bind:this={button} aria-haspopup="menu" onclick={() => (menu = !menu)}><Icon name="link" size={13} />Tie them all to…</button></section>
{/if}
{#if menu}
  <FloatingMenu anchor={button} width={236} label="Tie them all to" onclose={() => (menu = false)}>
    <div use:holdsKeys>{#each offers as one (one.id)}<button type="button" class="fm-item" role="menuitem" onclick={() => { menu = false; offer = one; }}><span class="fm-grow">{one.label}</span></button>{/each}</div>
  </FloatingMenu>
{:else if offer}
  <PickOne caseId={wall.state.caseId} anchor={button} types={offer.types} exclude={[...ids]} label={offer.asks} placeholder="Search, or type a new name…" onpick={tieAll} onclose={() => (offer = null)} />
{/if}

<style>
  header { padding-inline-end: 24px; }
  h2 { margin: 0; font-size: 1rem; font-weight: 650; }
  h3 { margin: 0 0 4px; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  ul { display: grid; margin: 0; padding: 0; list-style: none; }
  li button { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 32px; padding: 3px 0; font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  li span { min-width: 0; overflow-wrap: anywhere; }
  li button:hover > span:last-child { text-decoration: underline; }
</style>
