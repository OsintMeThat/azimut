<script>
  /**
   * A new library: its name, and what it starts from. Empty, to shelve by hand; the case's
   * folders, one shelf following each; or a copy of the library open. The notes never move.
   */
  import { untrack } from 'svelte';
  import Modal from '../../components/Modal.svelte';
  import { MAX_TITLE } from '../../lib/notes/libraries.js';

  let { copyOf = null, start: first = 'empty', busy = false, oncreate = () => {}, onclose = () => {} } = $props();

  let name = $state('New library');
  let start = $state(untrack(() => first));

  function create() {
    if (busy) return;
    oncreate({ name: name.trim() || 'New library', start });
  }
</script>

<Modal title="New library" {onclose} width="520px">
  <form class="new-library" onsubmit={(event) => { event.preventDefault(); create(); }}>
    <label class="field">Name
      <!-- svelte-ignore a11y_autofocus -->
      <input class="input" bind:value={name} maxlength={MAX_TITLE} autofocus onfocus={(event) => event.currentTarget.select()} />
    </label>
    <fieldset class="starts">
      <legend>Starts from</legend>
      <label class="start"><input type="radio" bind:group={start} value="empty" /><b>Nothing</b><span>Add shelves, then drag notes onto them.</span></label>
      <label class="start"><input type="radio" bind:group={start} value="folders" /><b>The folders</b><span>A shelf for each folder, which gets its new notes.</span></label>
      {#if copyOf}
        <label class="start"><input type="radio" bind:group={start} value="copy" /><b>A copy of {copyOf.title}</b><span>Its shelves, to change.</span></label>
      {/if}
    </fieldset>
    <p class="said">The notes stay where they are. A library only shelves them.</p>
    <div class="buttons">
      <button type="button" class="btn" onclick={() => onclose()}>Cancel</button>
      <button type="submit" class="btn btn-primary" disabled={busy}>Create</button>
    </div>
  </form>
</Modal>

<style>
  .new-library { display: flex; flex-direction: column; gap: 14px; }
  .field { display: flex; flex-direction: column; gap: 6px; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  .field .input { font-weight: 400; }
  .starts { display: flex; flex-direction: column; gap: 6px; margin: 0; padding: 0; border: none; }
  legend { margin-bottom: 6px; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  .start {
    display: grid; grid-template-columns: 20px 1fr; column-gap: 8px; padding: 9px 11px; border: 1px solid var(--border);
    border-radius: var(--r-lg); cursor: pointer;
  }
  .start:has(input:checked) { border-color: color-mix(in srgb, var(--accent) 70%, transparent); background: var(--accent-soft); }
  .start input { grid-row: span 2; margin: 3px 0 0; accent-color: var(--accent); }
  .start b { font-size: var(--fs-sm); }
  .start span { color: var(--text-2); font-size: var(--fs-xs); }
  .said { margin: 0; color: var(--text-3); font-size: var(--fs-xs); }
  .buttons { display: flex; justify-content: flex-end; gap: 8px; }
</style>
