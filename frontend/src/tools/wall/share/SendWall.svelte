<script>
  /**
   * A wall as a file to pass on. What leaves and what is kept back is listed from the file
   * itself, and again at each change, before anything is written.
   */
  import ExportFolderPicker from '../../../components/ExportFolderPicker.svelte';
  import Icon from '../../../components/Icon.svelte';
  import { api } from '../../../lib/api.js';
  import { destinationLabel, readDestinations } from '../../../lib/exportDest.js';
  import { revealPlates } from '../../../lib/plateExport.js';
  import { toast } from '../../../lib/state.svelte.js';
  import { workDone } from '../../../lib/supportAsk.svelte.js';
  import { endsText, formatsFor, keepsFor, keptAtFirst, leftText, NOT_FOUND, sizeText } from '../../../lib/wall/share.js';
  import { many } from '../../../lib/wall/cardFacts.js';

  let { wall, onclose } = $props();

  const NAMED = 'azimut.wall.sender';
  const lastSender = () => { try { return localStorage.getItem(NAMED) ?? ''; } catch { return ''; } };

  let format = $state('wall');
  let version = $state('5.5.1');
  let keep = $state(keptAtFirst());
  let sender = $state(lastSender());
  let word = $state('');
  let told = $state(null);
  let heard = $state(false);
  let error = $state('');
  let saving = $state(false);
  let destination = $state(null);
  let picking = $state(false);
  let others = $state(false);

  const formats = $derived(formatsFor(wall.state.scene));
  const keeps = $derived(keepsFor(wall.state.scene, heard));
  const near = $derived(formats.filter((one) => !one.other || others || one.id === format));
  const at = $derived(`/api/cases/${encodeURIComponent(wall.state.caseId)}/walls/${encodeURIComponent(wall.state.name)}/send`);
  const body = $derived({ format, version, keep: { ...keep } });

  $effect(() => {
    readDestinations().then((dirs) => (destination ??= dirs.views), () => {});
  });

  let turn = 0;
  $effect(() => {
    const [path, asks] = [`${at}/preview`, body];
    const mine = ++turn;
    // what was moved a moment ago is saved before it is listed
    wall.retrySave().catch(() => {}).then(() => api.post(path, asks)).then(
      (answer) => { if (mine === turn) [told, heard, error] = [answer, answer.heard, '']; },
      (e) => { if (mine === turn) [told, error] = [null, e.message]; },
    );
  });

  async function save() {
    if (saving) return;
    saving = true;
    const { caseId } = wall.state;
    try {
      try { localStorage.setItem(NAMED, sender.trim()); } catch { /* this browser keeps nothing */ }
      const done = await api.post(at, { ...body, sender: sender.trim(), word: word.trim() });
      toast(`${done.file} saved in ${destinationLabel(destination ?? '')}`, 'ok', 5200, {
        label: 'Show',
        onClick: () => revealPlates(caseId).catch((e) => toast(e.message, 'warn')),
      });
      workDone();
      onclose?.();
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      saving = false;
    }
  }
</script>

<div class="send">
  <div class="how">
    <div role="radiogroup" aria-label="Kind of file">
      {#each near as one (one.id)}
        <button type="button" role="radio" aria-checked={format === one.id} class="kind" class:on={format === one.id} onclick={() => (format = one.id)}>
          <Icon name={one.icon} size={17} />
          <span><strong>{one.label}</strong><small>{one.hint}</small></span>
        </button>
      {/each}
    </div>
    {#if !others && near.length < formats.length}
      <button type="button" class="more" onclick={() => (others = true)}><Icon name="chevronDown" size={13} /> For other programs</button>
    {/if}
    {#if format === 'gedcom'}
      <label class="version">Version
        <select class="select" bind:value={version}>
          <option value="5.5.1">5.5.1, read by all of them</option>
          <option value="7.0">7.0, the newest</option>
        </select>
      </label>
    {/if}
    <h4>Keep to yourself</h4>
    {#each keeps as one (one.id)}
      <label class="keep">
        <input type="checkbox" bind:checked={keep[one.id]} />
        <span>{one.label}<small>{one.hint}</small></span>
      </label>
    {/each}
    {#if keep.identifiers || keep.homes || keep.witnesses}<p class="limits">{NOT_FOUND}</p>{/if}
  </div>

  <div class="what">
    <div class="seen" aria-live="polite">
      {#if error}
        <p class="none">{error}</p>
      {:else if !told}
        <p class="none">Reading the wall…</p>
      {:else if told.table}
        <div class="sheet">
          <table>
            <thead><tr>{#each told.table.columns as column, i (i)}<th>{column}</th>{/each}</tr></thead>
            <tbody>
              {#each told.table.rows as row, i (i)}<tr>{#each row as cell, j (j)}<td dir="auto">{cell}</td>{/each}</tr>{/each}
            </tbody>
          </table>
          {#if told.table.total > told.table.rows.length}<p class="rest">{told.table.total - told.table.rows.length} more lines in the file</p>{/if}
          {#if !told.table.total}<p class="none">This wall has none to list.</p>{/if}
        </div>
      {:else}
        <article class="pack">
          <header>
            <Icon name="wall" size={26} />
            <div><strong dir="auto">{told.title}</strong><small>{told.file} · {sizeText(told.bytes)}</small></div>
          </header>
          <div class="lists">
            <section>
              <h4>Inside</h4>
              {#each told.inside as row (row.what)}
                {#if row.names.length}
                  <details>
                    <summary title="Say which"><Icon name="check" size={13} />{row.count} {row.what}<span class="fold"><Icon name="chevronRight" size={12} /></span></summary>
                    <ul>{#each row.names as name, i (i)}<li dir="auto">{name}</li>{/each}</ul>
                  </details>
                {:else}
                  <p><Icon name="check" size={13} />{row.count} {row.what}</p>
                {/if}
              {/each}
              {#if told.ended}<p title="The newer ones are not on this wall, and are not named"><Icon name="clock" size={13} />{endsText(told.ended)}</p>{/if}
            </section>
            <section>
              <h4>Left out</h4>
              {#each told.left as row (row.what)}
                <p><Icon name="eyeOff" size={13} /><span class="what-of">{row.what}{row.count > 1 ? ` (${row.count})` : ''}</span></p>
              {:else}
                <p class="quiet">Nothing</p>
              {/each}
            </section>
          </div>
          {#if format === 'wall' || format === 'gedcom'}
            <div class="words">
              <label>From<input class="input" bind:value={sender} maxlength="120" placeholder="Optional" autocomplete="off" /></label>
              {#if format === 'wall'}<label>A word for the reader<input class="input" bind:value={word} maxlength="2000" placeholder="Optional" autocomplete="off" /></label>{/if}
            </div>
          {/if}
        </article>
      {/if}
    </div>
    {#if told?.loses}<p class="loses">{told.loses}</p>{/if}
    {#if told?.table && (told.left.length || told.ended)}
      <p class="loses">{[told.left.length && `Left out: ${leftText(told.left)}.`, told.ended && `${endsText(told.ended)}.`].filter(Boolean).join(' ')}</p>
    {/if}
    <footer>
      <span class="where">
        Saved in <span title={destination || undefined}>{destinationLabel(destination ?? '')}</span>
        <button type="button" class="btn btn-ghost btn-sm" onclick={() => (picking = true)}>Change</button>
      </span>
      <span class="room"></span>
      <span class="quiet">{told?.table ? many(told.table.total, 'line') : 'Nothing is sent: you get a file to pass on'}</span>
      <button type="button" class="btn btn-primary" disabled={saving || !told || (told.table && !told.table.total)} onclick={save}>{saving ? 'Saving…' : 'Save the file'}</button>
    </footer>
  </div>
</div>

{#if picking}
  <ExportFolderPicker kind="views" current={destination ?? ''} onclose={() => (picking = false)} onchosen={(path) => (destination = path)} />
{/if}

<style>
  .send {
    display: grid;
    flex: 1;
    grid-template-columns: 290px minmax(0, 1fr);
    gap: 18px;
    min-height: 0;
  }
  .how {
    min-height: 0;
    padding-right: 4px;
    overflow-y: auto;
  }
  .kind {
    display: flex;
    align-items: center;
    gap: 12px;
    width: 100%;
    margin-bottom: 6px;
    padding: 9px 11px;
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    background: var(--bg-2);
    color: var(--text-2);
    text-align: left;
    cursor: pointer;
  }
  .kind > :global(svg) {
    flex: none;
  }
  .kind:hover {
    border-color: var(--border-strong);
  }
  .kind.on {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .kind strong {
    display: block;
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .kind small,
  .keep small,
  .limits {
    display: block;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.35;
  }
  .limits {
    margin: 10px 0 0;
  }
  .more {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 4px 2px;
    border: 0;
    background: none;
    color: var(--text-2);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .more:hover {
    color: var(--text-1);
  }
  .version {
    display: grid;
    gap: 4px;
    margin: 6px 0 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  h4 {
    margin: 16px 0 8px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  .keep {
    display: grid;
    grid-template-columns: 16px minmax(0, 1fr);
    gap: 9px;
    margin-bottom: 10px;
    color: var(--text-1);
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  .keep input {
    margin: 2px 0 0;
  }
  .what {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }
  .seen {
    display: grid;
    flex: 1;
    min-height: 0;
    overflow: auto;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-0);
  }
  .none {
    margin: auto;
    padding: 24px;
    color: var(--text-2);
    font-size: var(--fs-sm);
    text-align: center;
  }
  .sheet {
    min-width: 0;
  }
  table {
    width: 100%;
    border-collapse: collapse;
    font-size: var(--fs-xs);
  }
  th {
    position: sticky;
    top: 0;
    padding: 8px 10px;
    border-bottom: 1px solid var(--border-strong);
    background: var(--bg-2);
    color: var(--text-1);
    font-weight: 600;
    text-align: left;
    white-space: nowrap;
  }
  td {
    max-width: 260px;
    padding: 6px 10px;
    border-bottom: 1px solid var(--border);
    color: var(--text-2);
    line-height: 1.35;
    vertical-align: top;
  }
  td:first-child {
    color: var(--text-1);
  }
  .rest {
    margin: 0;
    padding: 10px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .pack {
    align-self: center;
    justify-self: center;
    width: min(560px, calc(100% - 32px));
    margin: 18px 0;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-lg);
    background: var(--bg-1);
    box-shadow: var(--shadow-1);
  }
  .pack header {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 16px 18px;
    border-bottom: 1px solid var(--border);
    background: linear-gradient(120deg, var(--accent-soft), transparent);
    color: var(--accent);
  }
  .pack header div {
    min-width: 0;
  }
  .pack header strong {
    display: block;
    color: var(--text-1);
    font-size: var(--fs-lg);
    font-weight: 650;
    overflow-wrap: anywhere;
  }
  .pack header small {
    color: var(--text-2);
    font-family: var(--font-mono);
    font-size: var(--fs-xs);
    overflow-wrap: anywhere;
  }
  .lists {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 18px;
    padding: 0 18px 12px;
  }
  .lists p,
  summary {
    display: flex;
    align-items: center;
    gap: 8px;
    margin: 0 0 6px;
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  .lists p :global(svg),
  summary :global(svg) {
    flex: none;
    color: var(--text-2);
  }
  .lists section:first-child :global(svg) {
    color: var(--ok);
  }
  .lists section:first-child .fold :global(svg) {
    color: var(--text-3);
  }
  .what-of {
    display: inline-block;
  }
  .what-of::first-letter {
    text-transform: uppercase;
  }
  .fold {
    display: flex;
    transition: transform var(--motion-hover) var(--ease);
  }
  details[open] .fold {
    transform: rotate(90deg);
  }
  summary {
    cursor: pointer;
    list-style: none;
  }
  summary::-webkit-details-marker {
    display: none;
  }
  summary:hover {
    text-decoration: underline;
    text-decoration-color: var(--text-3);
    text-underline-offset: 3px;
  }
  .lists ul {
    max-height: 150px;
    margin: 0 0 8px 21px;
    padding: 0;
    overflow-y: auto;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.6;
    list-style: none;
  }
  .words {
    display: grid;
    grid-template-columns: 1fr 1.6fr;
    gap: 12px;
    padding: 12px 18px 16px;
    border-top: 1px solid var(--border);
  }
  .words label {
    display: grid;
    gap: 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .loses {
    margin: 8px 0 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  footer {
    display: flex;
    flex: none;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    padding-top: 12px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .where {
    display: flex;
    align-items: center;
    gap: 5px;
    min-width: 0;
  }
  .where > span {
    max-width: 220px;
    overflow: hidden;
    color: var(--text-1);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .room {
    flex: 1;
  }
  .quiet {
    color: var(--text-2);
  }
  @media (max-width: 760px) {
    .send {
      grid-template-columns: minmax(0, 1fr);
      overflow-y: auto;
    }
    .seen {
      min-height: 260px;
    }
    .lists,
    .words {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
