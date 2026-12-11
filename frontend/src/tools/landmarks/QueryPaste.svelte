<script>
  /**
   * A query pasted from Overpass Turbo, read as things and pairs (`/api/landmarks/filters/parse`): in a
   * pattern they take its place, from the ground they wait in the kind picker to be clicked on the photo.
   * What it could not map is listed with why, as is what the analyst does instead (draw the area it names).
   */
  import Icon from '../../components/Icon.svelte';
  import { overpassApi } from '../../lib/landmarks/overpass.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** The routes, handed in by tests. */
    api = overpassApi,
    onclose = () => {},
  } = $props();

  let text = $state('');
  let reading = $state(false);
  let said = $state.raw(null);
  let failed = $state('');

  async function read() {
    if (!text.trim() || reading) return;
    reading = true;
    failed = '';
    try {
      const parsed = await api.parseQuery(text);
      const taken = search.takeQuery(parsed);
      said = { ...taken, notes: Array.isArray(parsed?.notes) ? parsed.notes : [] };
    } catch (failure) {
      failed = failure?.message || 'The query could not be read';
    } finally {
      reading = false;
    }
  }

  const pattern = $derived(search.mode === 'pattern');
</script>

<div class="qp" role="group" aria-label="Paste an Overpass query">
  <textarea class="input mono" bind:value={text} rows="5" spellcheck="false" aria-label="The Overpass query" placeholder={'nwr["amenity"="place_of_worship"]({{bbox}});\nnwr["man_made"="water_tower"](around:300);'}></textarea>
  <div class="qp-row">
    <button type="button" class="btn btn-sm" disabled={!text.trim() || reading} onclick={read}><Icon name="clipboard" size={12} />{reading ? 'Reading…' : 'Read it'}</button>
    <button type="button" class="btn btn-sm btn-ghost" onclick={onclose}>Close</button>
  </div>
  {#if failed}<p class="qp-bad" role="alert">{failed}</p>{/if}
  {#if said}
    <p class="qp-say" role="status">
      {said.taken
        ? pattern
          ? `The pattern is now the query's ${said.taken} thing${said.taken === 1 ? '' : 's'}, in place of what it held (Ctrl+Z brings it back).`
          : `${said.taken} thing${said.taken === 1 ? '' : 's'} offered first in the kind picker: click where the photo shows each.`
        : 'Nothing in it could be read as a thing.'}
    </p>
    {#each said.notes as note, i (i)}<p class="qp-quiet">{note}</p>{/each}
    {#if said.left.length}
      <p class="qp-quiet">Left out:</p>
      <ul class="qp-left">
        {#each said.left as one, i (i)}<li><span class="mono">{one.text}</span>{one.why ? `: ${one.why}` : ''}</li>{/each}
      </ul>
    {/if}
  {/if}
</div>

<style>
  .qp {
    display: grid;
    gap: 6px;
  }
  .qp textarea {
    width: 100%;
    min-height: 88px;
    padding: 6px 8px;
    font-size: 12px;
    resize: vertical;
  }
  .qp-row {
    display: flex;
    gap: 6px;
  }
  .qp-say,
  .qp-quiet,
  .qp-bad {
    margin: 0;
    font-size: var(--fs-xs);
  }
  .qp-quiet {
    color: var(--text-3);
  }
  .qp-bad {
    color: var(--danger);
  }
  .qp-left {
    margin: 0;
    padding-left: 16px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
</style>
