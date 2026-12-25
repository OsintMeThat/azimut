<script>
  /**
   * Where cases are saved: the drives whose own app keeps a folder on this computer, a folder of
   * the analyst's, or a private GitHub repository. Read on this computer alone; GitHub is asked at
   * the press that checks it.
   *
   * In Settings › Storage a choice is kept as it is made, and the name on the saves and the
   * reminder follow it. With `onchosen` (the save panel, *Bring a case back*) nothing is kept
   * before *Use this place*, whose answer it is handed.
   */
  import { onMount } from 'svelte';
  import { checkSaveRepository, choosePlace, readPlaces, setSavePreferences, setSaveToken } from '../../lib/savesApi.js';
  import {
    SAVES_DRIVE_SHARED, SAVES_FIELDS, SAVES_FREE, SAVES_ORGANISATIONS, SAVES_REPO, SAVES_SHARED, SAVES_SHARED_STEPS, SAVES_SIGNUP,
    SAVES_STEPS, newSavesRepositoryLink, savesTokenLink,
  } from '../../lib/savePlacesHelp.js';
  import { refreshSaves } from '../../lib/saves.svelte.js';
  import { sentence } from '../../lib/saveWords.js';
  import BusyLabel from '../BusyLabel.svelte';
  import ExportFolderPicker from '../ExportFolderPicker.svelte';
  import Icon from '../Icon.svelte';

  let { onchosen = null } = $props();

  const uid = $props.id();
  const FOLDER = 'folder';
  const GITHUB = 'github';
  const REMINDERS = [[3, '3 days'], [7, 'a week'], [0, 'never']];

  let held = $state(null);
  let failed = $state('');
  let picked = $state('');
  /** The analyst's own folder, once picked. */
  let path = $state('');
  let repo = $state('');
  let token = $state('');
  let me = $state('');
  let picking = $state(false);
  let busy = $state(false);
  let refused = $state('');
  let checked = $state(''); // what GitHub answered, when it is a yes
  // the arrows only walk through the list: a folder is asked for on a press
  let pressed = false;

  const drives = $derived(held?.places ?? []);
  const chosen = $derived(held?.chosen ?? null);
  const tokenKept = $derived(Boolean(held?.github?.token?.set));
  const usable = $derived(
    picked === GITHUB ? Boolean(repo.trim() && (token.trim() || tokenKept)) : picked === FOLDER ? Boolean(path) : Boolean(picked),
  );
  /** The one chosen no longer answers, and it is still the one picked. */
  const amiss = $derived(chosen && !chosen.ready && picked === rowOf(held) && !refused ? sentence(chosen.error) : '');

  const driveAt = (all, where) => all.find((one) => one.found && one.path === where)?.id;
  function rowOf(said) {
    if (!said?.chosen) return '';
    return said.chosen.kind === 'github' ? GITHUB : driveAt(said.places, said.chosen.path) ?? FOLDER;
  }

  function take(said) {
    held = said;
    me = said.me;
    picked = rowOf(said);
    if (said.chosen?.kind === 'folder' && picked === FOLDER) path = said.chosen.path;
    if (said.github.repo) repo = said.github.repo;
  }

  async function read() {
    failed = '';
    try {
      take(await readPlaces());
      // Offered, not kept: a drive that is here, or what works with nothing installed.
      if (onchosen && !picked) picked = drives.find((one) => one.found)?.id ?? GITHUB;
    } catch (error) {
      failed = sentence(error.message);
    }
  }
  onMount(read);

  async function act(work) {
    if (busy) return;
    busy = true;
    refused = '';
    checked = '';
    try {
      await work();
    } catch (error) {
      refused = sentence(error.message);
    } finally {
      busy = false;
    }
  }

  /** Keep a place, and tell whoever asked. */
  async function keep(place) {
    const said = await choosePlace(place);
    take(said);
    if (onchosen) onchosen(said);
    else void refreshSaves();
  }

  /** The token is kept apart from the choice, and first: GitHub is asked with it. */
  async function keepToken() {
    const typed = token.trim();
    if (!typed) return;
    held = { ...held, github: (await setSaveToken(typed)).github };
    token = '';
  }

  const useGitHub = () => act(async () => {
    await keepToken();
    const answer = await checkSaveRepository(repo.trim());
    if (!answer.ok) throw new Error(answer.sentence);
    await keep({ kind: 'github', repo: repo.trim() });
    checked = sentence(answer.sentence);
  });
  const useFolder = (where) => act(() => keep({ kind: 'folder', path: where }));
  const forget = () => act(async () => {
    held = { ...held, ...(await setSaveToken('')) };
  });

  function use() {
    if (picked === GITHUB) void useGitHub();
    else void useFolder(picked === FOLDER ? path : drives.find((one) => one.id === picked).path);
  }

  function pick(id) {
    picked = id;
    refused = '';
    checked = '';
    if (id === FOLDER && !path) picking = pressed;
    else if (!onchosen && id !== GITHUB) use();
  }

  function folder(where) {
    picking = false;
    path = where;
    if (!onchosen) void useFolder(where);
  }

  async function prefer(body) {
    try {
      held = await setSavePreferences(body);
      me = held.me;
      void refreshSaves();
    } catch (error) {
      refused = sentence(error.message);
    }
  }
</script>

{#snippet row(id, name, words, { mono = false, off = false } = {})}
  <label class="place" class:off title={off ? `Its app is not on this computer; it shows here once it is` : words}>
    <input type="radio" name="{uid}-place" value={id} checked={picked === id} disabled={off || busy}
           title={off ? 'Not on this computer' : `Save cases in ${name}`} onchange={() => pick(id)} />
    <span class="name">{name}</span>
    <span class="where" class:mono>{words}</span>
  </label>
{/snippet}

{#if failed}
  <p class="refused" role="alert">{failed} <button class="btn btn-sm" title="Read them again" onclick={read}>Try again</button></p>
{:else if !held}
  <p class="small" role="status"><BusyLabel busy text="Looking for your drives" /></p>
{:else}
  <div class="all" class:asking={onchosen}>
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div role="radiogroup" tabindex="-1" aria-label="Where cases are saved" onpointerdown={() => (pressed = true)} onkeydown={(event) => (pressed = event.key === ' ')}>
      {#each drives as one (one.id)}
        {@render row(one.id, one.name, one.found ? one.path : 'not on this computer', { mono: one.found, off: !one.found })}
      {/each}
      {@render row(FOLDER, 'Another folder', path || 'a disk, a NAS, any synced folder', { mono: Boolean(path) })}
      {#if picked === FOLDER}
        <div class="more">
          <button type="button" class="btn btn-sm" title="Walk to the folder" disabled={busy} onclick={() => (picking = true)}>{path ? 'Change…' : 'Choose…'}</button>
        </div>
      {/if}
      {@render row(GITHUB, 'GitHub', chosen?.kind === 'github' ? chosen.repo : 'a private repository, nothing to install', { mono: chosen?.kind === 'github' })}
    </div>

    {#if picked === GITHUB}
      <form class="more" onsubmit={(event) => { event.preventDefault(); if (usable) use(); }}>
        <label for="{uid}-repo">Repository</label>
        <input id="{uid}-repo" class="input" bind:value={repo} placeholder="your-account/{SAVES_REPO}" spellcheck="false" autocomplete="off"
               maxlength="300" title={SAVES_FIELDS.repo} aria-describedby="{uid}-repo-said" />
        <p class="hint" id="{uid}-repo-said">{SAVES_FIELDS.repo}</p>
        <label for="{uid}-token">Token</label>
        <input id="{uid}-token" class="input" type="password" bind:value={token} spellcheck="false" autocomplete="new-password" maxlength="256"
               placeholder={tokenKept ? `kept here ${held.github.token.hint}` : 'github_pat_…'} title={SAVES_FIELDS.token}
               aria-describedby="{uid}-token-said" />
        <p class="hint" id="{uid}-token-said">{tokenKept ? 'Kept on this computer. Paste a new one to replace it.' : SAVES_FIELDS.token}</p>
        <details open={!tokenKept && !onchosen}>
          <summary title="The repository and the token, step by step">How to make them</summary>
          <ol>{#each SAVES_STEPS as step, k (k)}<li>{step}</li>{/each}</ol>
          <p class="links">
            <a href={SAVES_SIGNUP} target="_blank" rel="noopener noreferrer" title="Open github.com to make an account">Sign up</a>
            <a href={newSavesRepositoryLink(repo)} target="_blank" rel="noopener noreferrer" title="Open github.com with the name and Private filled in">New repository</a>
            <a href={savesTokenLink(repo)} target="_blank" rel="noopener noreferrer" title="Open github.com with its permission filled in">New token</a>
          </p>
          <p class="hint">{SAVES_FREE}</p>
        </details>
        <details>
          <summary title="Share the saves with somebody">For two or three</summary>
          <p class="hint">{SAVES_SHARED}</p>
          <ol>{#each SAVES_SHARED_STEPS as step, k (k)}<li>{step}</li>{/each}</ol>
          <p class="links"><a href={SAVES_ORGANISATIONS} target="_blank" rel="noopener noreferrer" title="Open github.com where an organisation is made">Organizations</a></p>
        </details>
        {#if !onchosen}
          <div class="acts">
            <button class="btn btn-sm" type="submit" title="Ask GitHub, and save cases there if it answers" disabled={!usable || busy} aria-busy={busy}>
              <BusyLabel {busy} text="Asking GitHub">Check</BusyLabel>
            </button>
            {#if tokenKept}<button class="btn btn-ghost btn-sm" type="button" title="Remove the token from this computer" disabled={busy} onclick={forget}>Forget the token</button>{/if}
          </div>
        {/if}
      </form>
    {/if}

    {#if picked && picked !== GITHUB && !onchosen}
      <details>
        <summary title="Share the saves with somebody">For two or three</summary>
        <p class="hint">{SAVES_DRIVE_SHARED}</p>
      </details>
    {/if}

    {#if refused || amiss}<p class="refused" role="alert">{refused || amiss}</p>
    {:else if checked}<p class="good" role="status"><Icon name="check" size={13} /> {checked}</p>{/if}

    {#if onchosen}
      <div class="end">
        <button type="button" class="btn btn-primary" title={picked === GITHUB ? 'Ask GitHub, and save cases there if it answers' : 'Save cases there from now on'}
                disabled={!usable || busy} aria-busy={busy} onclick={use}>
          <BusyLabel {busy} text={picked === GITHUB ? 'Asking GitHub' : 'Choosing'}>Use this place</BusyLabel>
        </button>
      </div>
    {:else}
      <div class="mine">
        <label for="{uid}-me">Your name on the saves</label>
        <input id="{uid}-me" class="input" bind:value={me} maxlength="60" placeholder="optional" autocomplete="off" spellcheck="false"
               title="Tells your saves from somebody else's when two people share a case" onchange={() => prefer({ me: me.trim() })} />
        <label for="{uid}-remind">Remind me after</label>
        <select id="{uid}-remind" class="select" value={held.remind} title="How long work may wait before the button says so"
                onchange={(event) => prefer({ remind: Number(event.currentTarget.value) })}>
          {#each REMINDERS as [days, said] (days)}<option value={days}>{said}</option>{/each}
        </select>
      </div>
    {/if}
  </div>
{/if}

{#if picking}
  <ExportFolderPicker title="Where to save your cases" confirmLabel="Save them here" current={path} onpick={folder} onclose={() => (picking = false)} />
{/if}

<style>
  .all {
    max-width: 622px;
  }
  .place {
    display: grid;
    grid-template-columns: 16px 132px minmax(0, 1fr);
    align-items: center;
    gap: 0 12px;
    min-height: 34px;
    color: var(--text-1);
    font-size: var(--fs-md);
    cursor: pointer;
  }
  .place input {
    margin: 0;
    accent-color: var(--accent);
  }
  .where {
    overflow: hidden;
    color: var(--text-2);
    font-size: var(--fs-sm);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .place:hover:not(.off) .where {
    color: var(--text-1);
  }
  .mono {
    font-family: var(--font-mono);
    font-size: var(--fs-xs);
  }
  .off {
    cursor: default;
  }
  .off .name,
  .off .where {
    color: var(--text-3);
  }
  .more {
    padding: 2px 0 8px 28px;
  }
  .more label {
    display: block;
    margin: 8px 0 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .hint,
  .small {
    margin-top: 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
    line-height: 1.5;
  }
  details {
    margin-top: 10px;
  }
  summary {
    width: fit-content;
    color: var(--text-1);
    font-size: var(--fs-sm);
    cursor: pointer;
  }
  ol {
    display: grid;
    gap: 7px;
    margin: 9px 0 0;
    padding-left: 18px;
    color: var(--text-2);
    font-size: var(--fs-sm);
    line-height: 1.5;
  }
  .links {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 16px;
    margin-top: 9px;
    font-size: var(--fs-sm);
  }
  .acts {
    display: flex;
    gap: 6px;
    margin-top: 12px;
  }
  .refused,
  .good {
    margin-top: 8px;
    font-size: var(--fs-sm);
    line-height: 1.5;
    overflow-wrap: anywhere;
  }
  .refused {
    color: var(--danger);
  }
  .good {
    display: flex;
    align-items: baseline;
    gap: 6px;
    color: var(--ok);
  }
  .end {
    display: flex;
    justify-content: flex-end;
    margin-top: 14px;
  }
  .mine {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    margin-top: 12px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
    color: var(--text-1);
    font-size: var(--fs-sm);
  }
  .mine .input {
    width: 140px;
    margin-right: 16px;
  }
  .mine .select {
    width: 120px;
  }
  /* in a panel the path goes under the name */
  .asking .place {
    grid-template-columns: 16px minmax(0, 1fr);
    padding: 6px 0;
  }
  .asking .where {
    grid-column: 2;
  }
</style>
