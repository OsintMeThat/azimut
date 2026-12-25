<script>
  /**
   * Two sightings of one thing, too far apart for the time between them: what says each, side by
   * side, and which of the two holds.
   */
  import Icon from '../../../components/Icon.svelte';
  import MediaViewer from '../../../components/MediaViewer.svelte';
  import { toast } from '../../../lib/state.svelte.js';
  import { apartKey, apartWords, tooFarApart } from '../../../lib/wall/apart.js';
  import { holdOne } from '../../../lib/wall/cardActs.js';
  import { sourcesOf, whenText } from '../../../lib/wall/cardFacts.js';
  import { isOn, putter } from '../../../lib/wall/known.js';
  import Face from '../Face.svelte';
  import SourceCard from './SourceCard.svelte';

  let { wall, canvas = null, /** The two, as `tieOf` reads them. */ pair } = $props();

  const key = $derived(apartKey(pair[0].id, pair[1].id));
  const who = $derived(wall.entity(pair[0].subject));
  const found = $derived(tooFarApart(wall.facts, pair[0].subject).find((one) => one.key === key) ?? null);
  /** The earlier first, whichever way round the key names them. */
  const both = $derived(found && pair[0].id !== found.one ? [pair[1], pair[0]] : pair);
  const capital = (text) => text.charAt(0).toUpperCase() + text.slice(1);

  let viewing = $state(null);
  let busy = $state(false);

  async function settle(go, after) {
    busy = true;
    try {
      await go();
      after();
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      busy = false;
    }
  }
  const hold = (one, other) => settle(() => holdOne(wall, one, other), () => wall.pick('statement', one.id));
  const later = () => settle(
    () => wall.edit('Left two sightings as they are', (spec) => { spec.show.apart = [...(spec.show.apart ?? []), key]; }),
    () => wall.pick(null),
  );
  /** The places of the two with no card yet, put beside who was seen there. */
  const missing = $derived([...new Set(pair.map((one) => one.target))].filter((id) => !isOn(wall, id)));
  const put = $derived(missing.length ? putter(wall, canvas, who?.id) : null);
  function open() {
    const { id } = who; // picked, this card and its two sightings are gone
    wall.pick('entity', id);
    canvas?.reveal?.(id);
  }
</script>

<header>
  {#if who}<button type="button" class="who" aria-label={`Open the card of ${who.label}`} onclick={open}><Face entity={who} size={44} /></button>{/if}
  <h2><b dir="auto">{wall.nameOf(pair[0].subject)}</b>{#if found}<small>{capital(apartWords(found))}</small>{/if}</h2>
</header>

{#each both as one, i (one.id)}
  {@const sources = sourcesOf(wall.facts, one)}
  <section class="part" aria-label={`Seen at ${wall.nameOf(one.target)}`}>
    <button type="button" class="where" title="See how it is known" onclick={() => wall.pick('statement', one.id)}><b dir="auto">{wall.nameOf(one.target)}</b><small>{capital(whenText(one.when, { on: true }))}</small></button>
    {#if sources.length}<ul>{#each sources as source (source.id)}<SourceCard caseId={wall.state.caseId} {source} onview={(item) => (viewing = item)} />{/each}</ul>
    {:else}<p>No source.</p>{/if}
    <button type="button" class="btn btn-sm" disabled={busy} title="The other is kept, as contradicted by this one" onclick={() => hold(one, both[1 - i])}><Icon name="check" size={13} />This one holds</button>
  </section>
{/each}

<footer>{#if put}<button type="button" class="btn btn-sm" onclick={() => put(...missing).catch((e) => toast(e.message, 'danger'))}><Icon name="pin" size={13} />{missing.length > 1 ? 'Put both places on the wall' : `Put ${wall.nameOf(missing[0])} on the wall`}</button>{/if}<button type="button" class="btn btn-sm btn-ghost" disabled={busy} title="Both stay, and the gaps no longer list them" onclick={later}>Cannot tell yet</button></footer>
{#if viewing}<MediaViewer caseId={wall.state.caseId} items={[viewing]} current={viewing.key} onclose={() => (viewing = null)} />{/if}

<style>
  header { display: flex; align-items: flex-start; gap: 10px; padding-inline-end: 24px; }
  .who { flex: none; padding: 0; border-radius: var(--r-md); cursor: pointer; }
  .who:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  h2 { flex: 1; min-width: 0; margin: 0; padding-top: 2px; font-size: 0.95rem; font-weight: 600; line-height: 1.35; overflow-wrap: anywhere; }
  h2 small { display: block; color: var(--text-2); font-size: var(--fs-sm); font-weight: 400; }
  .part { display: grid; gap: 8px; justify-items: start; }
  .where { display: grid; padding: 0; text-align: start; cursor: pointer; }
  .where b { color: var(--text-1); font-size: var(--fs-sm); font-weight: 600; overflow-wrap: anywhere; }
  .where:hover b { text-decoration: underline; }
  .where small { color: var(--text-2); font-size: var(--fs-xs); }
  ul { display: grid; gap: 8px; width: 100%; margin: 0; padding: 0; }
  p { margin: 0; color: var(--text-3); font-size: var(--fs-xs); }
  footer { display: flex; flex-wrap: wrap; gap: 6px; margin-top: 12px; padding-top: 12px; border-top: 1px solid var(--border); }
</style>
