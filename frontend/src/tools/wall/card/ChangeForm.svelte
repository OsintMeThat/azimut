<script>
  /**
   * What a day changed and no other card carries: a new name, or the end of a unit, a company.
   * `kind` is 'named' or 'ended'.
   */
  import Icon from '../../../components/Icon.svelte';
  import { validateTemporalValue } from '../../../lib/timeline.js';
  import { endUnit, rename } from '../../../lib/wall/cardActs.js';
  import { dayRead, endWords } from '../../../lib/wall/cardFacts.js';
  import { untrack } from 'svelte';
  import LikelyDays from './LikelyDays.svelte';
  import PickOne from './PickOne.svelte';
  import SourcePick from './SourcePick.svelte';
  import SpanField from './SpanField.svelte';

  let { wall, id, kind, ondone, onclose } = $props();

  let named = $state('');
  let how = $state('disbanded');
  let into = $state(null);
  let when = $state(untrack(() => dayRead(wall)));
  let source = $state(null);
  let error = $state('');
  let busy = $state(false);
  let picking = $state(false);
  let button = $state();
  const plain = $derived(endWords({ attrs: wall.entity(id)?.attrs }));
  const ready = $derived(validateTemporalValue(when).valid && (kind === 'named' ? named.trim() && when : how !== 'merged' || into));

  async function file() {
    if (!ready || busy) return;
    busy = true;
    error = '';
    const cites = source ? [source.id] : [];
    try {
      if (kind === 'named') await rename(wall, id, { value: named.trim(), when, cites });
      else await endUnit(wall, id, { destroyed: how === 'destroyed', into: how === 'merged' ? into : null, when: when || null, cites });
      ondone?.();
    } catch (e) {
      error = e.message;
    } finally {
      busy = false;
    }
  }
</script>

<section class="change" aria-label={kind === 'named' ? 'A new name' : 'How it ended'}>
  {#if kind === 'named'}
    <!-- svelte-ignore a11y_autofocus -->
    <input class="input" type="text" dir="auto" autofocus aria-label="Its new name" placeholder="Its new name" bind:value={named} onkeydown={(event) => event.key === 'Enter' && file()} />
  {:else}
    <div class="ways" role="group" aria-label="How it ended">
      <button type="button" class:on={how === 'disbanded'} aria-pressed={how === 'disbanded'} onclick={() => (how = 'disbanded')}>{plain}</button>
      <button type="button" class:on={how === 'destroyed'} aria-pressed={how === 'destroyed'} onclick={() => (how = 'destroyed')}>Destroyed</button>
      <button type="button" class:on={how === 'merged'} aria-pressed={how === 'merged'} bind:this={button} onclick={() => { how = 'merged'; picking = true; }}>{#if into}Into <bdi>{into.label}</bdi>{:else}Merged into…{/if}</button>
    </div>
  {/if}
  <SpanField mode="day" label={kind === 'named' ? 'Since when' : 'When'} value={when} placeholder={kind === 'named' ? 'since when' : 'no date'} onchange={(next) => (when = next ?? '')} />
  <LikelyDays {wall} cites={source ? [source] : []} value={when} since={kind === 'named'} onpick={(day) => (when = day)} />
  <SourcePick caseId={wall.state.caseId} {source} onpick={(picked) => (source = picked)} />
  {#if error}<p class="bad" role="alert">{error}</p>{/if}
  <div class="acts">
    <button type="button" class="btn btn-sm btn-primary" disabled={!ready || busy} title={kind === 'named' && !when ? 'Say since when it is called so' : undefined} onclick={file}><Icon name="check" size={13} />Add</button>
    <button type="button" class="btn btn-sm btn-ghost" onclick={onclose}>Cancel</button>
  </div>
</section>
{#if picking}
  <PickOne caseId={wall.state.caseId} anchor={button} types={['organization']} exclude={[id]} label="Merged into" onpick={(picked) => (into = picked)} onclose={() => (picking = false)} />
{/if}

<style>
  .change { display: grid; gap: 8px; margin: 6px 0; padding: 10px; border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-2); }
  .input { width: 100%; }
  .ways { display: flex; flex-wrap: wrap; gap: 4px; }
  .ways button { padding: 4px 9px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-1); font-size: var(--fs-xs); cursor: pointer; }
  .ways button.on { border-color: var(--accent); background: var(--accent-soft); }
  .acts { display: flex; gap: 6px; }
  .bad { margin: 0; color: var(--danger); font-size: var(--fs-xs); }
</style>
