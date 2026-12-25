<script>
  /**
   * What says otherwise, in two answers: which source, and what it says instead. It files the
   * opposing statement over the same days and the contradiction between the two.
   */
  import { addContrary, tieKey } from '../../../lib/wall/cardActs.js';
  import { STATES } from '../../../lib/wall/day.js';
  import { leavesDraft } from '../../../lib/wall/drafts.js';
  import { enterFiles, holdsKeys } from '../../../lib/wall/keys.js';
  import { untrack } from 'svelte';
  import PickOne from './PickOne.svelte';
  import SourcePick from './SourcePick.svelte';

  let { wall, tie, /** What it held when somebody pressed elsewhere. */ draft = null, onclose } = $props();

  const rule = $derived(STATES[tie.states]);
  /** What the source may name instead, as a question of this tie. */
  const ELSE = {
    'part-of': ['It is under another unit', ['organization']],
    'led-by': ['Somebody else leads it', ['person']],
    'based-at': ['It is somewhere else', ['place', 'structure']],
    'member-of': ['It belongs somewhere else', ['organization']],
    'parent-of': ['Somebody else is the parent', ['person']],
    'partner-of': ['The partner is somebody else', ['person']],
    'associated-with': ['It is somebody else', ['person', 'organization']],
    owns: ['Somebody else owns it', ['person', 'organization']],
    uses: ['Somebody else uses it', ['person', 'organization']],
    'equipped-with': ['It is another unit’s', ['organization']],
  };
  const NONE = { 'part-of': 'It is under no unit', 'led-by': 'Nobody leads it', 'based-at': 'It has no base' };
  /** The same of a place, by what it is to them: there may be no known home, but a workplace is one of several. */
  const PLACED = {
    home: ['They live somewhere else', 'Nobody knows where they live'],
    work: ['They work somewhere else', null],
    site: ['Its site is somewhere else', null],
  };
  const placed = $derived(tie.states === 'based-at' ? PLACED[tie.nature] : null);
  const other = $derived(ELSE[tie.states] && [placed?.[0] ?? ELSE[tie.states][0], ELSE[tie.states][1]]);
  const nobody = $derived(placed ? placed[1] : NONE[tie.states]);

  const was = untrack(() => draft ?? {});
  let source = $state(was.source ?? null);
  let says = $state(was.says ?? null);
  let named = $state(was.named ?? '');
  /** What was typed in the box of who it is instead, and is not chosen yet. */
  let typed = $state(was.typed ?? '');
  let error = $state('');
  let busy = $state(false);
  let picking = $state(false);
  let elseButton = $state();

  const ready = $derived(says && (rule.target !== 'value' || says.denies || named.trim()));
  const left = untrack(() => leavesDraft(wall, tieKey(tie.id), () => (says || source || typed ? $state.snapshot({ part: 'contrary', source, says, named, typed }) : null)));
  async function file() {
    if (!ready || busy) return;
    busy = true;
    error = '';
    left.filing();
    try {
      await addContrary(wall, tie, { source: source?.id ?? null, says: says.value === undefined ? says : { value: named.trim() } });
      left.close(onclose);
    } catch (e) {
      left.failed();
      error = e.message;
    } finally {
      busy = false;
    }
  }
</script>

<!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
<section class="contrary" aria-label="What says otherwise" use:holdsKeys onkeydown={enterFiles(file)}>
  <h4>What does it say?</h4>
  <div class="choices" role="group" aria-label="What it says instead">
    <button type="button" class:on={says?.denies} aria-pressed={Boolean(says?.denies)} onclick={() => (says = { denies: true })}>This is wrong</button>
    {#if rule.target === 'value'}
      <button type="button" class:on={says?.value !== undefined} aria-pressed={says?.value !== undefined} onclick={() => (says = { value: '' })}>Another name</button>
    {:else if other}
      <button type="button" class:on={says?.other} aria-pressed={Boolean(says?.other)} bind:this={elseButton} onclick={() => (picking = true)}>
        {#if says?.other}<bdi>{says.other.label}</bdi>{:else}{other[0]}…{#if typed}{' '}<bdi>{typed}</bdi>{/if}{/if}
      </button>
    {/if}
    {#if nobody}
      <button type="button" class:on={says?.none} aria-pressed={Boolean(says?.none)} onclick={() => (says = { none: true })}>{nobody}</button>
    {/if}
  </div>
  {#if says?.value !== undefined}<input class="input" type="text" dir="auto" aria-label="The name it gives" placeholder="The name it gives" bind:value={named} />{/if}
  <SourcePick caseId={wall.state.caseId} {source} exclude={[tie.id, ...tie.cites]} words="Which source says so?" onpick={(picked) => (source = picked)} />
  {#if error}<p class="bad" role="alert">{error}</p>{/if}
  <div class="acts">
    <button type="button" class="btn btn-sm btn-primary" disabled={!ready || busy} title={ready ? undefined : 'Say what it says first'} onclick={file}>Add it</button>
    <button type="button" class="btn btn-sm btn-ghost" onclick={() => left.close(onclose)}>Cancel</button>
  </div>
</section>

{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={elseButton} types={other[1]} exclude={[tie.subject, tie.target].filter(Boolean)} label={other[0]} bind:query={typed}
    onpick={(picked) => (says = { other: picked })} onclose={() => (picking = false)} />
{/if}

<style>
  .contrary { display: grid; gap: 8px; padding: 10px; border: 1px solid color-mix(in srgb, var(--warn) 45%, var(--border)); border-radius: var(--r-md); }
  h4 { margin: 0; font-size: var(--fs-xs); font-weight: 600; color: var(--text-2); }
  .choices { display: grid; gap: 4px; }
  .choices button { padding: 6px 9px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-1); font-size: var(--fs-sm); text-align: start; cursor: pointer; }
  .choices button:hover { background: var(--bg-3); }
  .choices button.on { border-color: var(--accent); background: var(--accent-soft); }
  .input { width: 100%; }
  .acts { display: flex; gap: 6px; }
  .bad { margin: 0; color: var(--danger); font-size: var(--fs-xs); }
</style>
