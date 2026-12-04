<script>
  /**
   * Export OSA: one proof from Geo Proof's ⋯ menu, or the whole case from the case
   * menu. Saves `<name>.osa.json`, or with files the `.osa.zip` holding them. An export
   * is signed with Settings › Publishing's account handle, so without one the dialog
   * says where it is set, field by field, and offers the way there.
   */
  import Icon from './Icon.svelte';
  import Modal from './Modal.svelte';
  import { prefs, toast, uiState } from '../lib/state.svelte.js';
  import { OSA_COPY, SIGNATURE_FIELD, exportOsa, leftOutSaid } from '../lib/osaExport.js';

  /** `proof` is the saved proof's name, empty for the whole case; `name` names the file. */
  let { caseId, proof = '', name = '', stale = false, onclose } = $props();

  let files = $state(false);
  let busy = $state(false);
  let error = $state('');
  const author = $derived(String(prefs.signatureHandle ?? '').trim());

  async function run() {
    if (busy || !author) return;
    busy = true;
    error = '';
    try {
      const { file, leftOut } = await exportOsa(caseId, { proof, files, name });
      if (leftOut) toast(`Saving ${file} · ${leftOutSaid(leftOut)}`, 'warn', 7000);
      else toast(`Saving ${file}`, 'ok', 3000);
      onclose?.();
    } catch (failure) {
      error = failure.message || 'Could not export';
    } finally {
      busy = false;
    }
  }

  function openSettings() {
    onclose?.();
    uiState.settingsTab = 'publishing';
    uiState.tool = 'settings';
  }
</script>

<Modal title={OSA_COPY.title} {onclose}>
  <p class="osa-lead">{proof ? OSA_COPY.proofLead : OSA_COPY.caseLead}</p>
  {#if author}
    <p class="osa-signed">Signed <strong>{author}</strong></p>
  {:else}
    <div class="osa-setup" role="note">
      <p><Icon name="info" size={13} /> {OSA_COPY.unsigned}</p>
      <ol class="osa-path">
        {#each SIGNATURE_FIELD as step (step)}<li>{step}</li>{/each}
      </ol>
      <button type="button" class="btn btn-sm" title={OSA_COPY.openSettingsHelp} onclick={openSettings}>
        {OSA_COPY.openSettings}
      </button>
    </div>
  {/if}
  <label class="osa-files" title={OSA_COPY.withFilesHelp}>
    <input type="checkbox" bind:checked={files} title={OSA_COPY.withFilesHelp} />
    {OSA_COPY.withFiles}
  </label>
  {#if files}<p class="osa-note">{OSA_COPY.filesNote}</p>{/if}
  {#if stale}<p class="osa-note">{OSA_COPY.stale}</p>{/if}
  {#if error}<p class="osa-error" role="alert">{error}</p>{/if}
  <div class="osa-actions">
    <button type="button" class="btn" title="Close without exporting" onclick={onclose} disabled={busy}>Cancel</button>
    <button type="button" class="btn btn-primary" title="Save the OSA export" onclick={run} disabled={busy || !author}>
      {busy ? 'Exporting…' : 'Export'}
    </button>
  </div>
</Modal>

<style>
  .osa-lead {
    margin: 0 0 12px;
    color: var(--text-2);
    font-size: var(--fs-sm);
    line-height: 1.45;
  }
  .osa-signed {
    margin: 0 0 10px;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .osa-setup {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 8px;
    margin: 0 0 12px;
    padding: 10px 12px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-2);
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .osa-setup p {
    display: flex;
    align-items: center;
    gap: 6px;
    margin: 0;
  }
  .osa-path {
    display: flex;
    flex-wrap: wrap;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
    color: var(--text-1);
  }
  .osa-path li + li::before {
    content: '›';
    margin-right: 4px;
    color: var(--text-3);
  }
  .osa-files {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 10px 0 4px;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .osa-note {
    margin: 0 0 6px;
    color: var(--text-3);
    font-size: var(--fs-xs);
    line-height: 1.45;
  }
  .osa-error {
    margin: 8px 0 0;
    color: var(--danger, #e5484d);
    font-size: var(--fs-xs);
  }
  .osa-actions {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 16px;
  }
</style>
