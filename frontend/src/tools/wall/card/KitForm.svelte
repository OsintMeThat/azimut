<script>
  /** Equipment seen with a unit, or lost by it: which model, how many, on what day, says what. */
  import Icon from '../../../components/Icon.svelte';
  import { validateTemporalValue } from '../../../lib/timeline.js';
  import { addSource, countKit } from '../../../lib/wall/cardActs.js';
  import { CONDITIONS, dayRead, lossWords, sameLosses, sourcesOf } from '../../../lib/wall/cardFacts.js';
  import { leavesDraft } from '../../../lib/wall/drafts.js';
  import { enterFiles, holdsKeys } from '../../../lib/wall/keys.js';
  import { untrack } from 'svelte';
  import AlreadyCounted from './AlreadyCounted.svelte';
  import LikelyDays from './LikelyDays.svelte';
  import PickOne from './PickOne.svelte';
  import SourcePick from './SourcePick.svelte';
  import SpanField from './SpanField.svelte';

  let { wall, unit, /** What it held when somebody pressed elsewhere. */ draft = null, ondone, onclose } = $props();

  const { was, of } = untrack(() => ({ was: draft ?? {}, of: unit }));
  let model = $state(was.model ?? null);
  let source = $state(was.source ?? null);
  let count = $state('count' in was ? was.count : 1);
  let condition = $state(was.condition ?? null);
  let when = $state(was.when ?? untrack(() => dayRead(wall)));
  /** The date typed when it cannot be read: nothing is filed over it. */
  let unread = $state.raw(was.unread ?? null);
  /** Something is typed for how many, and it is no number: the field then reads as empty. */
  let noNumber = $state(false);
  let error = $state('');
  let busy = $state(false);
  let picking = $state(false);
  let modelButton = $state();
  let typed = $state(was.typed ?? '');
  /** The loss it may be the same as, once Add was pressed. */
  let same = $state(null);
  const wrongCount = $derived(noNumber || (count !== null && count !== undefined && !(Number.isInteger(count) && count > 0)));
  const ready = $derived(model && !wrongCount && !unread && validateTemporalValue(when).valid);
  const again = $derived(model?.id ? sameLosses(wall.facts, unit, model.id, condition, when)[0] ?? null : null);

  const left = untrack(() => leavesDraft(wall, of, () => (model || typed || source || condition ? $state.snapshot({ part: 'kit', model, source, count, condition, when, unread, typed }) : null)));
  async function run(go) {
    if (busy) return;
    busy = true;
    error = '';
    left.filing();
    try {
      await go();
      left.close(ondone);
    } catch (e) {
      left.failed();
      error = e.message;
    } finally {
      busy = false;
    }
  }
  const tally = () => run(() => countKit(wall, unit, { model, count: count ?? null, condition, when: when || null, cites: source ? [source.id] : [] }));
  function file() {
    if (!model) picking = true;
    if (!ready) return;
    if (again) same = again;
    else void tally();
  }
  const cite = () => run(() => (source ? addSource(wall, same, source.id) : Promise.resolve()));
  // the question is about what was typed: changed, it is asked again
  $effect(() => {
    void [model, condition, when, count, unread, noNumber];
    same = null;
  });
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<section class="kit" aria-label="Equipment seen or lost" use:holdsKeys onkeydown={enterFiles(file)}>
  <div class="pair">
    <input class="input" type="number" min="1" step="1" aria-label="How many" title="How many, empty when nobody counted" placeholder="?" bind:value={count} oninput={(event) => (noNumber = Boolean(event.currentTarget.validity?.badInput))} aria-invalid={wrongCount} />
    <button type="button" class="who" class:set={model} bind:this={modelButton} onclick={() => (picking = true)}>{#if model}<bdi>{model.label}</bdi>{:else if typed}<bdi>{typed}</bdi>{:else}Which model?{/if}<Icon name="chevronDown" size={12} /></button>
  </div>
  <div class="ways" role="group" aria-label="In what state">
    {#each CONDITIONS as state (state.id)}<button type="button" class:on={condition === state.id} class:lost={state.id} aria-pressed={condition === state.id} onclick={() => (condition = state.id)}>{state.label}</button>{/each}
  </div>
  <SpanField mode="day" value={when} typed={unread} onchange={(next, more) => { when = next ?? ''; ({ unread } = more); }} />
  <LikelyDays {wall} cites={source ? [source] : []} value={when} since={false} onpick={(day) => { when = day; unread = null; }} />
  <SourcePick caseId={wall.state.caseId} {source} words="Seen where? A photo, a video, a proof" onpick={(picked) => (source = picked)} />
  {#if !when && !unread}<p class="note">With no date it counts from the start.</p>{/if}
  {#if error}<p class="bad" role="alert">{error}</p>{/if}
  {#if same}
    <AlreadyCounted words={lossWords({ ...same, when: same.when?.raw }, model.label)} from={sourcesOf(wall.facts, same)[0]?.label} {busy} onsame={cite} onother={tally} />
  {/if}
  <div class="acts">
    {#if !same}<button type="button" class="btn btn-sm btn-primary" disabled={!ready || busy} title={!model ? 'Pick the model first' : wrongCount ? 'How many is a whole number, or nothing' : unread ? 'The date cannot be read' : undefined} onclick={file}>Add</button>{/if}
    <button type="button" class="btn btn-sm btn-ghost" onclick={() => left.close(onclose)}>Cancel</button>
  </div>
</section>

{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={modelButton} types={['equipment-type']} label="Which model" placeholder="Search, or type a model…" bind:query={typed} onpick={(picked) => (model = picked)} onclose={() => (picking = false)} />
{/if}

<style>
  .kit { display: grid; gap: 8px; margin: 6px 0; padding: 10px; border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-2); }
  .pair { display: grid; grid-template-columns: 58px minmax(0, 1fr); gap: 6px; }
  .who { display: flex; align-items: center; gap: 6px; min-width: 0; padding: 4px 9px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); color: var(--text-2); font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .who.set { color: var(--text-1); }
  .who bdi { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .who :global(svg) { flex: none; margin-inline-start: auto; }
  .ways { display: grid; grid-template-columns: repeat(4, 1fr); overflow: hidden; border: 1px solid var(--border); border-radius: var(--r-sm); }
  .ways button { padding: 5px 2px; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .ways button + button { border-inline-start: 1px solid var(--border); }
  .ways button:hover { background: var(--bg-3); }
  .ways button.on { background: var(--bg-3); box-shadow: inset 0 -2px 0 var(--accent); color: var(--text-1); font-weight: 600; }
  .ways button.on.lost { box-shadow: inset 0 -2px 0 var(--danger); }
  .acts { display: flex; gap: 6px; }
  .note { margin: 0; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.4; }
  .bad { margin: 0; color: var(--danger); font-size: var(--fs-xs); }
</style>
