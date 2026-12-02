<script>
  /**
   * The analyst's own fonts, offered in Geo Proof's and the proof templates' font
   * menus after the shipped faces.
   *
   * Imported here once, from TrueType or OpenType files, and kept for every case. The
   * server groups the files into families, so a family is listed once with its faces,
   * a sample line drawn in it. Removing one never blocks: a proof set in it keeps its
   * name and the system font stands in until it is imported again. The settings
   * backup carries the whole library.
   */
  import Icon from '../../components/Icon.svelte';
  import ConfirmDialog from '../../components/ConfirmDialog.svelte';
  import { fontLibrary, ownFontFamily } from '../../lib/fontLibrary.svelte.js';
  import { FONT_HELP as HELP } from '../../lib/fontHelp.js';
  import { toast } from '../../lib/state.svelte.js';
  import { carriesOutsideFiles } from '../../lib/drag.js';

  const SAMPLE = 'Sphinx of black quartz, judge my vow 0123';

  let files = $state();
  let busy = $state(false);
  let progress = $state(null);
  let report = $state(null);
  let over = $state(false);
  /** The family a remove asks about. */
  let removing = $state(null);

  $effect(() => { fontLibrary.load(); });

  const plural = (count, word) => `${count} ${word}${count === 1 ? '' : 's'}`;

  async function bring(list) {
    if (!list?.length || busy) return;
    busy = true; report = null; progress = null;
    try {
      report = await fontLibrary.importFiles([...list], (sent, total) => { progress = { sent, total }; });
      const added = report.added.length;
      toast(added ? `${plural(added, 'font')} added` : 'No new fonts', added ? 'ok' : 'info');
    } catch (error) {
      toast(`Could not import the fonts: ${error.message}`, 'danger', 5000);
    } finally {
      busy = false; progress = null;
    }
  }
  function picked(event) {
    const list = [...(event.currentTarget.files ?? [])];
    event.currentTarget.value = '';
    bring(list);
  }
  function dropped(event) {
    if (!carriesOutsideFiles(event)) return;
    event.preventDefault();
    over = false;
    bring(event.dataTransfer?.files);
  }
  async function remove(family) {
    removing = null;
    try {
      await fontLibrary.remove([family.id]);
      toast(`${family.family} removed`, 'ok');
    } catch (error) { toast(error.message, 'danger'); }
  }
</script>

<section class="group" data-guide="settings.fonts-import">
  <h3>Fonts</h3>
  <p class="note">Your own fonts for Geo Proof and proof templates, kept on this computer for every case.</p>
  <p class="note">Use a font only if its licence lets you publish pictures set in it.</p>
  <div class="drop" class:over role="region" aria-label="Drop fonts here"
    ondragover={(event) => { if (!carriesOutsideFiles(event)) return; event.preventDefault(); over = true; }}
    ondragleave={() => (over = false)} ondrop={dropped}>
    <Icon name="upload" size={16} />
    <span>Drop fonts here, or</span>
    <button class="btn btn-sm" disabled={busy} onclick={() => files?.click()} title={HELP.importFiles}>Import files</button>
    <input type="file" multiple hidden bind:this={files} onchange={picked} title={HELP.importFiles}
      accept=".ttf,.otf,font/ttf,font/otf" />
    <small>TrueType or OpenType files (.ttf, .otf), 20 MB a file.</small>
  </div>
  {#if progress}<p class="note" role="status">Importing {progress.sent} of {progress.total}…</p>
  {:else if busy}<p class="note" role="status">Reading the files…</p>{/if}
  {#if report}
    <div class="report" role="status">
      <span>{report.added.length} added</span>
      {#if report.already}<span>{report.already} already there</span>{/if}
      {#if report.skipped.length}
        <details>
          <summary title={HELP.skipped}>{report.skipped.length} skipped</summary>
          <ul>{#each report.skipped as item, index (index)}<li><b>{item.name}</b>: {item.reason}</li>{/each}</ul>
        </details>
      {/if}
      <button class="btn btn-ghost btn-sm" aria-label="Close the report" title={HELP.closeReport}
        onclick={() => (report = null)}><Icon name="x" size={12} /></button>
    </div>
  {/if}
</section>

<section class="group" data-guide="settings.fonts-library">
  {#if !fontLibrary.families.length}
    <p class="no-fonts">No fonts yet. Import some, and they show under Your fonts in every proof's font menu.</p>
  {/if}
  <ul class="families">
    {#each fontLibrary.families as family (family.id)}
      <li class="family" aria-label={`Font ${family.family}`}>
        <div class="named">
          <b>{family.family}</b>
          <span class="count" title={`${HELP.faces}: ${family.faces.map((face) => face.subfamily).join(', ')}`}>
            {plural(family.faces.length, 'face')}</span>
        </div>
        <p class="sample" style:font-family={`"${ownFontFamily(family.id)}", system-ui, sans-serif`}>{SAMPLE}</p>
        <button class="btn btn-ghost btn-sm" title={HELP.remove} aria-label={`Remove ${family.family}`}
          onclick={() => (removing = family)}><Icon name="trash" size={12} /></button>
      </li>
    {/each}
  </ul>
</section>

{#if removing}
  <ConfirmDialog title={`Remove ${removing.family}?`}
    message={`${removing.faces.length === 1 ? 'Its face leaves' : `Its ${removing.faces.length} faces leave`} your library. Proofs set in it keep its name and show in the system font until you import it again.`}
    confirmLabel="Remove" tone="danger"
    onconfirm={() => remove(removing)}
    oncancel={() => (removing = null)} />
{/if}

<style>
  .drop { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 14px; border: 1px dashed var(--border);
    border-radius: var(--r-md, 6px); color: var(--text-2); }
  .drop.over { border-color: var(--accent); background: var(--accent-soft); }
  .drop small { flex-basis: 100%; color: var(--text-3); }
  .report { display: flex; flex-wrap: wrap; align-items: flex-start; gap: 10px; margin-top: 8px; color: var(--text-2); font-size: var(--fs-xs); }
  .report details { flex-basis: 100%; }
  .report ul { margin: 4px 0 0; padding-left: 16px; max-height: 140px; overflow-y: auto; }
  .report button { margin-left: auto; }
  .no-fonts { color: var(--text-3); font-size: var(--fs-sm); }
  .families { display: grid; gap: 6px; margin: 0; padding: 0; list-style: none; }
  .family { display: grid; grid-template-columns: minmax(140px, 220px) 1fr auto; align-items: center; gap: 12px;
    padding: 8px 10px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); }
  .named { display: grid; gap: 2px; min-width: 0; }
  .named b { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; color: var(--text-1); }
  .count { color: var(--text-3); font-size: var(--fs-xs); }
  .sample { margin: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; font-size: 18px; color: var(--text-1); }
</style>
