<script>
  /**
   * Import geolocations: the preview of a `.osa.json` or a `.osa.zip` dropped on the
   * Media Library or picked with its Import (`lib/osaImport.js`, `api/osaimports.py`).
   *
   * One row per event: who answers for it, where its footage stands, and what importing
   * it would do. An event lands as leads to check on its file's scene, never as a proof.
   * Footage only linked downloads on the analyst's press, one event at a time; footage no
   * link reaches is attached from the computer. A place its own authors ruled out comes
   * unticked. Closing without importing leaves nothing behind.
   *
   * Import lands the analyst on what it brought: one event, and Inspect opens on its
   * scene, geolocated, its pill listing their geolocation (`geolocateInInspect`), at the
   * first second their proof shows when it says one (`at`). Several, or some left out,
   * and the dialog stays on what landed, each with Open doing the same, and what was left
   * out with why.
   */
  import { onDestroy } from 'svelte';
  import Icon from './Icon.svelte';
  import Modal from './Modal.svelte';
  import {
    attachOsaFootage,
    commitOsa,
    discardOsa,
    fetchOsaFootage,
    footageWords,
    outcomeWords,
    sourceOf,
    stageOsa,
  } from '../lib/osaImport.js';
  import { geolocateInInspect, readSceneQueue } from '../lib/geolocating.svelte.js';
  import { toast } from '../lib/state.svelte.js';

  let { caseId, file, onclose = () => {}, ondone = () => {} } = $props();

  let token = $state('');
  let preview = $state(null);
  let error = $state('');
  let ticks = $state({});
  // per event: `{ percent }` while its footage downloads, `{ items }` to pick one, `{ error }`
  let pending = $state({});
  let busy = $state(false);
  let done = false;
  // the commit's answer, `{ landed, left }`, once the dialog stays on what it did
  let finished = $state(null);
  let opening = $state('');

  const rows = $derived(preview?.events ?? []);
  const ticked = $derived(rows.filter((row) => row.ready && ticks[row.id]));
  // one download a footage: two events filmed in one clip share it
  const linked = $derived(
    [...new Map(
      rows
        .filter((row) => row.footage?.state === 'linked' && !(pending[row.id] && 'percent' in pending[row.id]))
        .map((row) => [row.footage.source, row]),
    ).values()],
  );

  // an event ticks by its own default the first time it is ready, and keeps the analyst's tick after
  const wasReady = new Set();
  function take(next) {
    const kept = { ...ticks };
    for (const row of next.events) {
      if (!row.ready) kept[row.id] = false;
      else if (!wasReady.has(row.id)) kept[row.id] = row.ticked;
      if (row.ready) wasReady.add(row.id);
      else wasReady.delete(row.id);
    }
    ticks = kept;
    preview = next;
  }

  async function start() {
    try {
      const staged = await stageOsa(caseId, file);
      token = staged.token;
      take(staged.preview);
    } catch (e) {
      error = e.message;
    }
  }
  void start();

  async function download(row) {
    const url = row.footage?.links?.[0];
    if (!url || pending[row.id]) return;
    await fetchFor(row, url, null);
  }

  async function fetchFor(row, url, index) {
    pending = { ...pending, [row.id]: { percent: 0 } };
    try {
      const result = await fetchOsaFootage(caseId, token, { source: row.footage.source, url, index }, {
        onprogress: (percent) => (pending = { ...pending, [row.id]: { percent: percent ?? 0 } }),
      });
      if (result.multi) {
        pending = { ...pending, [row.id]: { items: result.items ?? [], url } };
        return;
      }
      if (result.needs_auth) {
        pending = { ...pending, [row.id]: { error: 'This post needs a sign-in: attach the file instead' } };
        return;
      }
      const { [row.id]: _gone, ...rest } = pending;
      pending = rest;
      if (result.preview) take(result.preview);
    } catch (e) {
      pending = { ...pending, [row.id]: { error: e.message } };
    }
  }

  /** Download every linked footage once, one after the other. */
  async function downloadAll() {
    for (const row of linked) {
      // an earlier download may have brought this one's footage too
      const now = rows.find((one) => one.id === row.id);
      if (now?.footage?.state === 'linked') await download(now);
    }
  }

  let attaching = $state(null);
  let picker = $state();
  function askFile(row) {
    attaching = row;
    picker?.click();
  }
  async function attach(event) {
    const chosen = event.currentTarget.files?.[0];
    event.currentTarget.value = '';
    const row = attaching;
    attaching = null;
    if (!chosen || !row) return;
    try {
      const answer = await attachOsaFootage(caseId, token, row.footage.source, chosen);
      const { [row.id]: _gone, ...rest } = pending;
      pending = rest;
      take(answer.preview);
    } catch (e) {
      pending = { ...pending, [row.id]: { error: e.message } };
    }
  }

  async function bring() {
    if (busy || !ticked.length) return;
    busy = true;
    try {
      const answer = await commitOsa(caseId, token, ticked.map((row) => row.id));
      done = true;
      void readSceneQueue(caseId);
      ondone(answer);
      // one event landed whole: straight to it
      if (answer.landed.length === 1 && !answer.left.length && (await openLanded(answer.landed[0]))) return;
      finished = answer;
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      busy = false;
    }
  }

  /** Geolocate a landed event's scene in Inspect, and close. False when the server refused. */
  async function openLanded(item) {
    if (opening) return false;
    opening = item.event;
    try {
      await geolocateInInspect(caseId, { video: item.video, id: item.scene }, { time: item.at });
      onclose();
      return true;
    } catch (e) {
      toast(e.message, 'danger');
      return false;
    } finally {
      opening = '';
    }
  }

  function close() {
    if (token && !done) void discardOsa(caseId, token).catch(() => {});
    done = true;
    onclose();
  }
  onDestroy(() => {
    if (token && !done) void discardOsa(caseId, token).catch(() => {});
  });

  const head = $derived.by(() => {
    const doc = preview?.document;
    if (!doc) return file?.name ?? '';
    const tool = [doc.producer?.tool, doc.producer?.version].filter(Boolean).join(' ');
    return [doc.name || file?.name, tool, `${doc.events} event${doc.events === 1 ? '' : 's'}`].filter(Boolean).join(' · ');
  });
  const who = (row) => {
    if (!row.tool) return row.authors?.[0] ?? '';
    const said = sourceOf(row.tool, row.authors ?? []);
    return [`From ${said.tool}`, said.authors[0] ?? ''].filter(Boolean).join(' · ');
  };
  const titleOf = (event) => rows.find((row) => row.id === event)?.title || 'Untitled';
  const leadCount = (item) => `${item.leads?.length ?? 0} lead${item.leads?.length === 1 ? '' : 's'}`;
  const brings = (row) =>
    [`${row.leads} lead${row.leads === 1 ? '' : 's'}`, row.pictures ? `${row.pictures} proof picture${row.pictures === 1 ? '' : 's'}` : '']
      .filter(Boolean)
      .join(' · ');
</script>

<Modal title="Import geolocations" onclose={close} width="620px">
  <div class="osa" data-testid="osa-import">
    <p class="head" dir="auto">{head}</p>
    {#if preview?.document?.newer}
      <p class="note">Made with a newer OSA: what Azimut does not read is kept.</p>
    {/if}
    {#if finished}
      {#if finished.landed.length}
        <p class="sum">{finished.landed.length} geolocation{finished.landed.length === 1 ? '' : 's'} to check</p>
        <ul class="rows">
          {#each finished.landed as item (item.event)}
            <li class="row" data-testid="osa-landed">
              <div class="body">
                <span class="title" dir="auto">{titleOf(item.event)}</span>
                <span class="who">{leadCount(item)}</span>
              </div>
              <button type="button" class="btn btn-xs" disabled={!!opening} title="Geolocate it in Inspect" onclick={() => openLanded(item)}>Open</button>
            </li>
          {/each}
        </ul>
      {/if}
      {#if finished.left.length}
        <p class="sum">{finished.left.length} left out</p>
        <ul class="rows">
          {#each finished.left as item, at (item.event || `left-${at}`)}
            <li class="row off" data-testid="osa-left">
              <div class="body">
                <span class="title" dir="auto">{titleOf(item.event)}</span>
                <span class="outcome refuted">{item.reason}</span>
              </div>
            </li>
          {/each}
        </ul>
      {/if}
    {:else if error}
      <p class="error" role="alert">{error}</p>
    {:else if !preview}
      <p class="note">Reading…</p>
    {:else if !rows.length}
      <p class="note">This file holds no geolocation.</p>
    {:else}
      <ul class="rows">
        {#each rows as row, at (row.id || `row-${at}`)}
          {@const wait = pending[row.id]}
          <li class="row" class:off={!row.ready} data-testid="osa-row">
            <input
              type="checkbox"
              aria-label={`Import ${row.title}`}
              disabled={!row.ready}
              checked={!!ticks[row.id] && row.ready}
              onchange={(e) => (ticks = { ...ticks, [row.id]: e.currentTarget.checked })}
            />
            <div class="body">
              <span class="title" dir="auto">{row.title || 'Untitled'}</span>
              {#if who(row)}<span class="who" dir="auto">{who(row)}</span>{/if}
              {#if row.leads}<span class="who">{brings(row)}</span>{/if}
              {#if row.footage}
                <span class="footage">
                  <Icon name={row.footage.kind === 'video' ? 'video' : 'image'} size={11} />
                  {footageWords(row.footage)}
                  {#if row.footage.state === 'linked'}
                    <a href={row.footage.links[0]} target="_blank" rel="noopener noreferrer" class="link" dir="auto">{row.footage.links[0]}</a>
                  {/if}
                </span>
              {/if}
              {#if wait?.items}
                <span class="pick">
                  This post holds several files:
                  {#each wait.items as item (item.index)}
                    <button type="button" class="btn btn-xs" onclick={() => fetchFor(row, wait.url, item.index)}>{item.index} · {item.kind ?? 'file'}</button>
                  {/each}
                </span>
              {/if}
              {#if wait?.error}<span class="error">{wait.error}</span>{/if}
              <span class="outcome" class:refuted={row.refuted}>
                {[outcomeWords(row), row.refuted ? 'Ruled out by its authors' : '', row.graphic ? 'Graphic' : ''].filter(Boolean).join(' · ')}
              </span>
            </div>
            <div class="acts">
              {#if row.footage?.state === 'linked'}
                <button type="button" class="btn btn-xs" disabled={!!wait && 'percent' in wait}
                  title="Download it into the import, not yet into the case" onclick={() => download(row)}>
                  {wait && 'percent' in wait ? `${Math.round(wait.percent)}%` : 'Download'}
                </button>
              {/if}
              {#if row.footage && ['linked', 'none'].includes(row.footage.state)}
                <button type="button" class="btn btn-ghost btn-xs" title="Attach the file from this computer" onclick={() => askFile(row)}>Attach…</button>
              {/if}
            </div>
          </li>
        {/each}
      </ul>
      <p class="note">Each becomes a lead to check, never a proof.</p>
    {/if}
    <input type="file" hidden bind:this={picker} onchange={attach} accept="image/*,video/*" />
    <div class="buttons">
      {#if finished}
        <span class="spacer"></span>
        <button type="button" class="btn" onclick={close}>Close</button>
      {:else}
        {#if linked.length > 1}
          <button type="button" class="btn" onclick={downloadAll} title="Download each linked footage, one after the other">Download linked ({linked.length})</button>
        {/if}
        <span class="spacer"></span>
        <button type="button" class="btn btn-ghost" onclick={close}>Cancel</button>
        <button type="button" class="btn btn-primary" disabled={busy || !ticked.length} onclick={bring}>
          Import {ticked.length || ''}
        </button>
      {/if}
    </div>
  </div>
</Modal>

<style>
  .osa {
    display: flex;
    flex-direction: column;
    gap: 10px;
    font-size: var(--fs-sm);
  }
  .head {
    margin: 0;
    color: var(--text-2);
  }
  .sum {
    margin: 0;
    font-weight: 600;
  }
  .note {
    margin: 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .error {
    color: var(--danger);
    font-size: var(--fs-xs);
  }
  .rows {
    display: flex;
    flex-direction: column;
    gap: 4px;
    margin: 0;
    padding: 0;
    list-style: none;
    max-height: 52vh;
    overflow-y: auto;
  }
  .row {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    padding: 6px 8px;
    border: 1px solid var(--border);
    border-radius: 6px;
  }
  .row.off .title {
    color: var(--text-3);
  }
  .row input {
    margin-top: 3px;
  }
  .body {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }
  .title {
    font-weight: 600;
    overflow-wrap: anywhere;
  }
  .who,
  .footage,
  .outcome,
  .pick {
    color: var(--text-3);
    font-size: var(--fs-xs);
    display: inline-flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
  }
  .outcome.refuted {
    color: var(--warn, var(--text-2));
  }
  .link {
    max-width: 260px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .acts {
    display: flex;
    flex-direction: column;
    gap: 4px;
    align-items: flex-end;
  }
  .buttons {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .spacer {
    flex: 1;
  }
</style>
