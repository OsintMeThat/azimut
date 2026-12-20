<script>
  /**
   * A library out as a website in a zip, to hand to someone whole: they unzip it and open
   * index.html from the disk, no internet needed (`engine/libraryexport.py`).
   *
   * The dialog checks first, which lays every page out the way the export will: how many
   * pages and pictures, the zip's weight for both picture sizes, the internal passages, what
   * a page warns about and any note that could not be laid out. A change of edition, or of
   * what becomes of the notes cited from outside the library, checks again; the picture size
   * only changes the weight said. Export draws the diagrams the check listed and writes a new
   * file in the notes' export folder. Closing the dialog stops whatever runs.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import Modal from '../../components/Modal.svelte';
  import { checkLibrary, exportLibrary, settleJob, stopJob, weight } from '../../lib/notes/libraryExport.js';
  import { revealExports } from '../../lib/notesExport.js';

  let { caseId, library, onclose = () => {}, onedition = () => {} } = $props();

  let edition = $state(untrack(() => (library?.edition === 'public' ? 'public' : 'internal')));
  let outside = $state('text');
  let pictures = $state('screen');
  let phase = $state('checking'); // checking | ready | exporting | done | failed
  let check = $state(null);
  let progress = $state(null);
  let error = $state('');
  let written = $state(null);
  let showWarnings = $state(false);
  let job = '';
  let turn = 0;
  let closed = false;
  /** The job stopped last, until the server let it go: the next one waits for it. */
  let settling = Promise.resolve();

  function letGo() {
    const stopping = job;
    job = '';
    settling = settling.then(() => settleJob(caseId, library.id, stopping));
    return settling;
  }

  const stopped = (mine) => () => closed || mine !== turn;

  async function runCheck() {
    const mine = ++turn;
    phase = 'checking';
    check = null;
    progress = null;
    error = '';
    try {
      await letGo();
      if (mine !== turn || closed) return;
      const end = await checkLibrary(caseId, library.id, { edition, outside, pictures }, {
        onjob: (id) => { if (mine === turn) job = id; },
        onprogress: (said) => { if (mine === turn) progress = said; },
        stopped: stopped(mine),
      });
      if (mine !== turn || closed) return;
      job = '';
      if (end.status !== 'done') { phase = 'failed'; error = end.message || 'The check stopped.'; return; }
      check = end;
      phase = 'ready';
    } catch (failure) {
      if (mine !== turn || closed) return;
      phase = 'failed';
      error = failure.message;
    }
  }

  // checked again for an edition or a choice of the notes from outside; the picture size is said from the same check
  $effect(() => {
    void edition; void outside;
    untrack(() => void runCheck());
  });

  async function write() {
    if (phase !== 'ready' || !check) return;
    const mine = ++turn;
    phase = 'exporting';
    progress = null;
    error = '';
    if (edition !== library.edition) onedition(edition);
    try {
      await settling;
      if (mine !== turn || closed) return;
      const end = await exportLibrary(caseId, library.id, { edition, outside, pictures }, check.diagrams ?? [], {
        onjob: (id) => { if (mine === turn) job = id; },
        onprogress: (said) => { if (mine === turn) progress = said; },
        stopped: stopped(mine),
      });
      if (mine !== turn || closed) return;
      job = '';
      if (end.status !== 'done') { phase = end.status === 'cancelled' ? 'ready' : 'failed'; error = end.message || ''; return; }
      written = end;
      phase = 'done';
    } catch (failure) {
      if (mine !== turn || closed) return;
      phase = 'failed';
      error = failure.message;
    }
  }

  function stop() {
    turn += 1;
    void letGo();
    phase = check ? 'ready' : 'failed';
    if (!check) error = 'Stopped.';
  }

  function close() {
    closed = true;
    void stopJob(caseId, library.id, job);
    onclose();
  }
  onDestroy(() => { closed = true; void stopJob(caseId, library.id, job); });

  const zip = $derived(check?.zip_bytes ? check.zip_bytes[pictures] : 0);
  const internalSaid = $derived(!check ? '' : !check.internal ? 'No internal passage in these notes.'
    : edition === 'public' ? `${check.internal} internal passage${check.internal === 1 ? '' : 's'} left out.`
      : `${check.internal} internal passage${check.internal === 1 ? '' : 's'} kept, in a marked box. For the team only.`);
  const working = $derived(phase === 'checking' || phase === 'exporting');
  const stage = $derived(progress ? `${progress.stage ?? (phase === 'checking' ? 'Checking the pages' : 'Writing the pages')}… ${progress.done ?? 0} of ${progress.total ?? '?'}`
    : phase === 'checking' ? 'Checking the pages…' : 'Drawing the diagrams…');
  const percent = $derived(progress?.total ? Math.min(100, Math.round((100 * (progress.done ?? 0)) / progress.total)) : 0);
</script>

<Modal title={`Export ${library?.title ?? 'the library'}`} onclose={close} width="600px">
  <div class="library-export">
    <p class="lead">A website in a zip: whoever gets it opens index.html from the disk, no internet needed.</p>

    <div class="row">
      <span class="name">Edition</span>
      <div class="seg" role="group" aria-label="Edition">
        <button type="button" class:on={edition === 'internal'} aria-pressed={edition === 'internal'} disabled={phase === 'exporting'}
          onclick={() => (edition = 'internal')}>Internal</button>
        <button type="button" class:on={edition === 'public'} aria-pressed={edition === 'public'} disabled={phase === 'exporting'}
          onclick={() => (edition = 'public')}>Public</button>
      </div>
      <span class="said">{internalSaid}</span>
    </div>

    <div class="row">
      <span class="name">Notes it cites from outside</span>
      <div class="seg" role="group" aria-label="Notes cited from outside the library">
        <button type="button" class:on={outside === 'text'} aria-pressed={outside === 'text'} disabled={phase === 'exporting'}
          title="Their names stay, with no link" onclick={() => (outside = 'text')}>As words</button>
        <button type="button" class:on={outside === 'annex'} aria-pressed={outside === 'annex'} disabled={phase === 'exporting'}
          title="Each one a page at the end, so every link leads somewhere" onclick={() => (outside = 'annex')}>As an appendix</button>
      </div>
      {#if check && outside === 'annex'}<span class="said">{check.appendix} note{check.appendix === 1 ? '' : 's'} added at the end.</span>{/if}
    </div>

    <div class="row">
      <span class="name">Pictures</span>
      <div class="seg" role="group" aria-label="Pictures">
        <button type="button" class:on={pictures === 'screen'} aria-pressed={pictures === 'screen'} disabled={phase === 'exporting'}
          title="Sized for a screen: a much lighter zip" onclick={() => (pictures = 'screen')}>Screen size</button>
        <button type="button" class:on={pictures === 'full'} aria-pressed={pictures === 'full'} disabled={phase === 'exporting'}
          title="As the HTML report keeps them" onclick={() => (pictures = 'full')}>Full size</button>
      </div>
    </div>

    {#if check && phase !== 'checking'}
      <p class="sum"><Icon name="download" size={14} />
        <span><b>{check.pages}</b> page{check.pages === 1 ? '' : 's'}{check.appendix && outside === 'annex' ? ` and ${check.appendix} in the appendix` : ''}
          · <b>{check.pictures?.count ?? 0}</b> picture{check.pictures?.count === 1 ? '' : 's'} · about <b>{weight(zip)}</b></span></p>
      {#if check.left_out}
        <p class="warn"><Icon name="alert" size={13} /> {check.left_out} note{check.left_out === 1 ? '' : 's'} could not be laid out: {check.left_out === 1 ? 'its page says' : 'their pages say'} so, and the list below says why.</p>
      {/if}
      {#if check.warnings?.total}
        <button type="button" class="link" aria-expanded={showWarnings} onclick={() => (showWarnings = !showWarnings)}>
          {check.warnings.total} thing{check.warnings.total === 1 ? '' : 's'} to look at, as a page's check says them</button>
        {#if showWarnings}
          <ul class="warnings">
            {#each check.warnings.notes ?? [] as note (note.note)}
              {#each note.warnings ?? [] as warning, index (index)}<li><b>{note.title}</b>: {warning.text}</li>{/each}
              {#if note.more}<li class="more">{note.title}: {note.more} more</li>{/if}
            {/each}
          </ul>
        {/if}
      {/if}
    {/if}

    {#if working}
      <div class="progress" role="status"><span>{stage}</span><div class="bar"><i style:width={`${percent}%`}></i></div></div>
    {/if}
    {#if phase === 'failed' && error}<p class="warn" role="alert"><Icon name="alert" size={13} /> {error}</p>{/if}

    {#if phase === 'done' && written}
      <p class="done" role="status"><Icon name="check" size={15} />
        <span>Written: <b>{written.file}</b>, {written.folder === 'exports' ? "in the case's exports" : `in ${written.folder}`} · {weight(written.bytes)}</span></p>
    {/if}

    <div class="buttons">
      <span class="note">Every export is a new file. Nothing is sent.</span>
      {#if phase === 'done'}
        <button type="button" class="btn" onclick={() => revealExports(caseId).catch(() => {})}><Icon name="folder" size={14} /> Open the folder</button>
        <button type="button" class="btn btn-primary" onclick={close}>Close</button>
      {:else if working}
        <button type="button" class="btn" onclick={stop}>Stop</button>
      {:else}
        <button type="button" class="btn" onclick={close}>Cancel</button>
        {#if phase === 'failed'}<button type="button" class="btn" onclick={() => runCheck()}>Check again</button>{/if}
        <button type="button" class="btn btn-primary" disabled={phase !== 'ready'} onclick={write}><Icon name="download" size={14} /> Export</button>
      {/if}
    </div>
  </div>
</Modal>

<style>
  .library-export { display: flex; flex-direction: column; gap: 14px; }
  .lead { margin: 0; color: var(--text-2); font-size: var(--fs-sm); }
  .row { display: grid; grid-template-columns: 170px auto; align-items: center; gap: 4px 12px; }
  .name { color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; }
  .said { grid-column: 2; color: var(--text-3); font-size: var(--fs-xs); }
  .seg { display: inline-flex; justify-self: start; border: 1px solid var(--border); border-radius: var(--r-md); overflow: hidden; }
  .seg button { padding: 4px 11px; border: none; border-left: 1px solid var(--border); background: var(--bg-1); color: var(--text-2); font: inherit; font-size: var(--fs-xs); cursor: pointer; }
  .seg button:first-child { border-left: none; }
  .seg button:hover:not(.on, :disabled) { background: var(--bg-3); color: var(--text-1); }
  .seg button.on { background: var(--bg-3); color: var(--text-1); font-weight: 600; box-shadow: inset 0 -2px 0 var(--accent); }
  .seg button:disabled { cursor: default; }
  .sum { display: flex; align-items: center; gap: 8px; margin: 0; padding: 10px 12px; border: 1px solid var(--border); border-radius: var(--r-lg); background: var(--bg-1); font-size: var(--fs-sm); color: var(--text-2); }
  .sum b { color: var(--text-1); }
  .sum :global(svg) { color: var(--accent); flex: none; }
  .warn { display: flex; align-items: flex-start; gap: 6px; margin: 0; color: var(--warn); font-size: var(--fs-xs); }
  .warn :global(svg) { flex: none; margin-top: 1px; }
  .link { align-self: flex-start; padding: 0; border: none; background: none; color: var(--text-2); font: inherit; font-size: var(--fs-xs); text-decoration: underline; text-underline-offset: 3px; cursor: pointer; }
  .warnings { max-height: 180px; overflow: auto; margin: 0; padding: 8px 10px 8px 26px; border: 1px solid var(--border); border-radius: var(--r-md); color: var(--text-2); font-size: var(--fs-xs); }
  .warnings b { color: var(--text-1); font-weight: 600; }
  .more { color: var(--text-3); }
  .progress { display: flex; flex-direction: column; gap: 6px; color: var(--text-2); font-size: var(--fs-xs); }
  .bar { height: 6px; border-radius: 999px; background: var(--bg-3); overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--accent); transition: width .3s; }
  .done { display: flex; align-items: center; gap: 8px; margin: 0; color: var(--text-1); font-size: var(--fs-sm); overflow-wrap: anywhere; }
  .done :global(svg) { color: var(--ok); flex: none; }
  .buttons { display: flex; align-items: center; gap: 8px; }
  .note { flex: 1; color: var(--text-3); font-size: var(--fs-xs); }
</style>
