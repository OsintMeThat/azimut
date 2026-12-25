<script>
  /** The card of one tie or one dated statement: who with whom, and how it is known. */
  import Icon from '../../../components/Icon.svelte';
  import { isRatable, relationReading } from '../../../lib/relations.svelte.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { entityLabel } from '../../../lib/entityTypes.svelte.js';
  import { change, keep, refuse } from '../../../lib/wall/cardActs.js';
  import { endWords, leadOf, noneOf, whenText } from '../../../lib/wall/cardFacts.js';
  import { isOn, putter } from '../../../lib/wall/known.js';
  import { MAYBE_SAME } from '../../../lib/wall/peopleOffers.js';
  import { sentence } from '../../../lib/wall/words.js';
  import KitEdit from './KitEdit.svelte';
  import KnowHow from './KnowHow.svelte';
  import Look from './Look.svelte';
  import TieActs from './TieActs.svelte';
  import TieReading from './TieReading.svelte';
  import MergeSubjects from '../../../components/MergeSubjects.svelte';

  let { wall, canvas = null, tie } = $props();

  const subject = $derived(wall.entity(tie.subject));
  const target = $derived(tie.target ? wall.entity(tie.target) : null);
  const lower = (text) => text.charAt(0).toLowerCase() + text.slice(1);
  /** The words between the two names. */
  const between = $derived.by(() => {
    if (!tie.states) return relationReading(tie.type, 'out');
    if (tie.states === 'named') return 'called';
    if (tie.states === 'ended') return lower(endWords({ condition: tie.condition, target: tie.target, attrs: subject?.attrs }));
    if (!tie.target) return lower(noneOf(tie.states, tie.nature));
    return lower(leadOf({ states: tie.states, way: 'out', nature: tie.nature }).lead);
  });
  const waiting = $derived(tie.status === 'suggested');
  /** It draws a line that can be left out: both its ends are cards. */
  const drawn = $derived(wall.state.spec.view === 'people' && !wall.state.spec.people.hidden.includes(tie.id) && [tie.subject, tie.target].every((id) => id && isOn(wall, id)));
  /** A tie that only says the two may be one: settled here, whichever way it goes. */
  const maybeSame = $derived(tie.nature === MAYBE_SAME && subject && target && tie.confidence !== -1);
  let merging = $state(false);
  async function merged({ merge, survivor }) {
    merging = false;
    const gone = survivor.id === subject.id ? target : subject;
    await wall.joined({ merge, survivor: survivor.id, other: gone.id, label: `Made ${gone.label} and ${survivor.label} one` });
    wall.pick('entity', survivor.id);
    toast(`${gone.label} and ${survivor.label} are one card now, on every wall.`, 'ok', 8000, { label: 'Undo', onClick: () => wall.undo() });
  }
  const told = (promise) => promise.catch((e) => toast(e.message, 'danger'));
  function go(id) {
    if (!isOn(wall, id)) return void told(putter(wall, canvas, id === tie.subject ? tie.target : tie.subject)(id));
    wall.pick('entity', id);
    canvas?.reveal?.(id);
  }
  function hide() {
    wall.pick(null);
    void wall.edit('Hid a tie', (spec) => { spec.people.hidden.push(tie.id); });
  }
</script>

{#snippet end(entity)}
  {@const on = isOn(wall, entity.id)}
  <button type="button" class="end" aria-label={on ? `Open the card of ${entity.label}` : `Put ${entity.label} on the wall`} title={on ? 'Open its card' : 'Put it on the wall'}
    disabled={!on && !putter(wall, canvas)} onclick={() => go(entity.id)}><Look {wall} {entity} size={44} /></button>
{/snippet}

<header>
  {#if subject}{@render end(subject)}{/if}
  <h2>
    {#if tie.states === 'equipped-with'}{sentence(tie.states, wall.nameOf(tie.subject), target?.label ?? '', tie)}
    {:else}<b dir="auto">{wall.nameOf(tie.subject) || 'Somebody'}</b> <span>{#if tie.target && tie.states !== 'ended'}<TieReading {wall} {tie} words={between} />{:else}{between}{/if}</span>{#if tie.value || tie.target}{' '}<b dir="auto">{tie.value ?? (wall.nameOf(tie.target) || 'somebody no longer in the case')}</b>{/if}{/if}
    {#if tie.when}<small>{whenText(tie.when, { on: ['equipped-with', 'ended', 'seen-at'].includes(tie.states) })}</small>{/if}
  </h2>
  {#if target}{@render end(target)}{/if}
</header>

{#if waiting}
  <section class="part waiting">
    <p>Proposed{tie.by ? ` by ${tie.by}` : ''}, not kept yet.</p>
    <button type="button" class="btn btn-sm btn-primary" onclick={() => told(keep(wall, tie))}><Icon name="check" size={13} />Keep</button>
    <button type="button" class="btn btn-sm" onclick={() => told(refuse(wall, tie).then(() => wall.pick(null)))}>Drop</button>
  </section>
{/if}

{#if maybeSame}
  <section class="part same">
    <p>Are they the same {entityLabel(target.type).toLowerCase()}?</p>
    <button type="button" class="btn btn-sm btn-primary" title="Everything said of either is then said of one" onclick={() => (merging = true)}>Make them one…</button>
    <button type="button" class="btn btn-sm" title="Kept as ruled out" onclick={() => told(change(wall, tie, { confidence: -1 }))}>No, they are two</button>
  </section>
{/if}

<section class="part">
  {#if tie.states || isRatable(tie.type)}<h3>How do we know?</h3>{/if}
  {#if tie.states === 'equipped-with'}<div class="kit"><KitEdit {wall} {tie} /></div>{/if}
  <KnowHow {wall} {tie} />
</section>

<footer>
  <TieActs {wall} {tie} onremoved={() => wall.pick(null)} />
  {#if drawn}<button type="button" class="hide" title="The case keeps it" onclick={hide}>Leave it out of this wall</button>{/if}
</footer>
{#if merging}<MergeSubjects caseId={wall.state.caseId} entity={subject} initialOther={target} onclose={() => (merging = false)} onmerged={(result) => told(merged(result))} />{/if}

<style>
  header { display: flex; align-items: flex-start; gap: 10px; padding-inline-end: 24px; }
  .end { flex: none; padding: 0; border-radius: var(--r-md); cursor: pointer; }
  .end:disabled { cursor: default; }
  .end:hover:enabled { filter: brightness(1.12); }
  .end:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  h2 { flex: 1; min-width: 0; margin: 0; padding-top: 2px; color: var(--text-1); font-size: 0.95rem; font-weight: 600; line-height: 1.35; overflow-wrap: anywhere; }
  h2 span { color: var(--text-2); font-weight: 500; }
  h2 small { display: block; color: var(--text-2); font-size: var(--fs-xs); font-weight: 400; }
  h3 { margin: 0 0 9px; font-size: var(--fs-sm); font-weight: 600; }
  .kit { margin-bottom: 10px; }
  .waiting { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; padding: 9px; border: 1px dashed var(--border-strong); border-radius: var(--r-md); }
  .waiting p { width: 100%; margin: 0; font-size: var(--fs-sm); }
  .same { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }
  .same p { width: 100%; margin: 0; font-size: var(--fs-sm); }
  footer { display: grid; gap: 6px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--border); }
  .hide { justify-self: start; padding: 0; color: var(--text-3); font-size: var(--fs-xs); cursor: pointer; }
  .hide:hover { color: var(--text-1); text-decoration: underline; }
</style>
