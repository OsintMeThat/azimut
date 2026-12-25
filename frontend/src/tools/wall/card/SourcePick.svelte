<script>
  /** What says so: one source of the case, picked under a button that then names it. */
  import Icon from '../../../components/Icon.svelte';
  import SourceBox from './SourceBox.svelte';

  let { caseId, source = null, exclude = [], words = 'What says so? A post, a photo, a witness', onpick } = $props();

  let button = $state();
  let open = $state(false);
</script>

<div class="source">
  <button type="button" class="btn btn-sm from" bind:this={button} aria-haspopup="dialog" onclick={() => (open = true)}>
    <Icon name="paperclip" size={13} />{#if source}<bdi>{source.label}</bdi>{:else}{words}{/if}
  </button>
  {#if source}<button type="button" class="btn btn-sm btn-ghost" aria-label="No source" title="No source" onclick={() => onpick(null)}><Icon name="x" size={12} /></button>{/if}
</div>
{#if open}
  <SourceBox {caseId} anchor={button} {exclude} label={words} {onpick} onclose={() => (open = false)} />
{/if}

<style>
  .source { display: flex; gap: 4px; min-width: 0; }
  .from { flex: 1; justify-content: flex-start; min-width: 0; overflow: hidden; }
  .from bdi { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
</style>
