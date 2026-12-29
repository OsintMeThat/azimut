<script>
  /**
   * Where cases are saved: the drives whose own app keeps a folder on this computer, a folder of
   * the analyst's, or a private GitHub repository. Read on this computer alone; GitHub is asked at
   * the press that checks it.
   *
   * In Settings › Storage a choice is kept as it is made, and the name on the saves, the reminder
   * and the GitHub tokens follow it. With `onchosen` (the save panel) nothing is kept before *Use
   * this place*. With `forCase` it is for one case alone: the place is handed to `onchosen` once it
   * can be used, and where the other cases go does not change. `reading` only looks there for a
   * saved case, and `except` leaves out the place it is in already.
   */
  import { onMount } from 'svelte';
  import { checkPlace, choosePlace, readPlaces, setSavePreferences, setSaveToken } from '../../lib/savesApi.js';
  import {
    SAVES_DRIVE_STEPS, SAVES_FIELDS, SAVES_FREE, SAVES_INVITED_STEPS, SAVES_ORGANISATIONS, SAVES_REPO, SAVES_SHARED,
    SAVES_SHARED_STEPS, SAVES_SIGNUP, SAVES_STEPS, newSavesRepositoryLink, ownerOf, savesTokenLink,
  } from '../../lib/savePlacesHelp.js';
  import { refreshSaves } from '../../lib/saves.svelte.js';
  import { sentence, troubleAsks } from '../../lib/saveWords.js';
  import BusyLabel from '../BusyLabel.svelte';
  import ExportFolderPicker from '../ExportFolderPicker.svelte';
  import Icon from '../Icon.svelte';
  import SaveToken from './SaveToken.svelte';

  let { onchosen = null, forCase = false, reading = false, except = '' } = $props();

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
  let replacing = $state(false);
  let me = $state('');
  let picking = $state(false);
  let busy = $state(false);
  let refused = $state('');
  let checked = $state(''); // what GitHub answered, when it is a yes
  // the arrows only walk through the list: a folder is asked for on a press
  let pressed = false;

  const drives = $derived((held?.places ?? []).filter((one) => !except || one.path !== except));
  const chosen = $derived(held?.chosen ?? null);
  const tokens = $derived(held?.github?.tokens ?? []);
  const owner = $derived(repo.includes('/') ? ownerOf(repo) : '');
  const same = (one) => one.owner.toLowerCase() === owner.toLowerCase();
  const kept = $derived(tokens.find(same) ?? null);
  const others = $derived(picked === GITHUB && kept ? tokens.filter((one) => !same(one)) : tokens);
  const usable = $derived(
    picked === GITHUB ? Boolean(repo.trim() && (token.trim() || kept)) : picked === FOLDER ? Boolean(path) : Boolean(picked),
  );
  const repoSaid = $derived(forCase ? SAVES_FIELDS.shared : SAVES_FIELDS.repo);
  /** The walk to a folder, in the words of what it is for. */
  const walk = $derived(reading ? ['Look in a folder', 'Look here'] : forCase ? ['Where to save this case', 'Save it here'] : ['Where to save your cases', 'Save them here']);
  const useTitle = $derived(
    reading ? 'See the cases saved there' : picked === GITHUB ? `Ask GitHub, and save ${forCase ? 'this case' : 'cases'} there if it answers`
      : forCase ? 'This case alone goes there' : 'Save cases there from now on',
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
      const said = await readPlaces();
      if (forCase) [held, picked] = [said, elsewhere(said)];
      else take(said);
      // Offered, not kept: a drive that is here, or what works with nothing installed.
      if (onchosen && !picked) picked = drives.find((one) => one.found)?.id ?? GITHUB;
    } catch (error) {
      failed = sentence(error.message);
    }
  }
  onMount(read);

  /** Where one case goes by itself is the analyst's to say: only the kind is offered, the one used already. */
  function elsewhere(said) {
    if (said.chosen) return said.chosen.kind === 'github' ? GITHUB : FOLDER;
    return said.github.tokens.length ? GITHUB : '';
  }

  async function act(work) {
    if (busy) return;
    busy = true;
    refused = '';
    checked = '';
    try {
      await work();
    } catch (error) {
      refused = sentence(error.message);
      // the token kept is no good there: its field is what comes next
      if (picked === GITHUB && kept && troubleAsks(error.message, { kind: GITHUB }) === 'token') replacing = true;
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

  /** The server asks GitHub with the token typed, and keeps it on a yes. */
  const useGitHub = () => act(async () => {
    const place = { kind: 'github', repo: repo.trim() };
    const answer = await checkPlace({ ...place, token: token.trim(), reading });
    held = { ...held, github: { ...held.github, tokens: answer.tokens } };
    [token, replacing] = ['', false];
    if (forCase) return onchosen(answer.place);
    await keep(place);
    checked = sentence(answer.sentence);
  });
  const useFolder = (where) => act(async () => {
    const place = { kind: 'folder', path: where };
    if (forCase) return onchosen((await checkPlace({ ...place, reading })).place);
    await keep(place);
  });
  /** Another token for an account or organisation, '' to forget it. Answers whether it was kept. */
  async function setToken(whose, typed) {
    let done = false;
    await act(async () => {
      held = await setSaveToken(whose, typed);
      done = true;
    });
    return done;
  }

  function use() {
    if (picked === GITHUB) void useGitHub();
    else void useFolder(picked === FOLDER ? path : drives.find((one) => one.id === picked).path);
  }

  function pick(id) {
    picked = id;
    refused = '';
    checked = '';
    replacing = false;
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
           title={off ? 'Not on this computer' : reading ? `Look in ${name}` : `Save ${forCase ? 'this case' : 'cases'} in ${name}`} onchange={() => pick(id)} />
    <span class="name">{name}</span>
    <span class="where" class:mono>{words}</span>
  </label>
{/snippet}

{#snippet steps(all)}
  <ol>{#each all as step, k (k)}<li>{step}</li>{/each}</ol>
{/snippet}

{#snippet newToken()}
  <a href={savesTokenLink(repo)} target="_blank" rel="noopener noreferrer" title="Open github.com with its permission filled in">New token</a>
{/snippet}

{#if failed}
  <p class="refused" role="alert">{failed} <button class="btn btn-sm" title="Read them again" onclick={read}>Try again</button></p>
{:else if !held}
  <p class="small" role="status"><BusyLabel busy text="Looking for your drives" /></p>
{:else}
  <div class="all" class:asking={onchosen}>
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div role="radiogroup" tabindex="-1" aria-label={reading ? 'Where to look' : forCase ? 'Where this case goes' : 'Where cases are saved'}
         onpointerdown={() => (pressed = true)} onkeydown={(event) => (pressed = event.key === ' ')}>
      {#each drives as one (one.id)}
        {@render row(one.id, one.name, one.found ? one.path : 'not on this computer', { mono: one.found, off: !one.found })}
      {/each}
      {@render row(FOLDER, 'Another folder', path || 'a disk, a NAS, any synced folder', { mono: Boolean(path) })}
      {#if picked === FOLDER}
        <div class="more">
          <button type="button" class="btn btn-sm" title="Walk to the folder" disabled={busy} onclick={() => (picking = true)}>{path ? 'Change…' : 'Choose…'}</button>
        </div>
      {/if}
      {@render row(GITHUB, 'GitHub', chosen?.kind === 'github' && !forCase ? chosen.repo : 'a private repository, nothing to install', { mono: chosen?.kind === 'github' && !forCase })}
    </div>

    {#if picked === GITHUB}
      <form class="more" onsubmit={(event) => { event.preventDefault(); if (usable) use(); }}>
        <label for="{uid}-repo">Repository</label>
        <input id="{uid}-repo" class="input" bind:value={repo} placeholder={forCase ? 'the-organisation/its-repository' : `your-account/${SAVES_REPO}`} spellcheck="false" autocomplete="off"
               maxlength="300" title={repoSaid} aria-describedby="{uid}-repo-said" />
        <p class="hint" id="{uid}-repo-said">{repoSaid}</p>
        <div class="token"><SaveToken {owner} {kept} {busy} bind:token bind:replacing onforget={onchosen ? null : () => setToken(kept.owner, '')} /></div>
        {#if !forCase}
          <details open={!kept && !onchosen}>
            <summary title="The repository and the token, step by step">How to make them</summary>
            {@render steps(SAVES_STEPS)}
            <p class="links">
              <a href={SAVES_SIGNUP} target="_blank" rel="noopener noreferrer" title="Open github.com to make an account">Sign up</a>
              <a href={newSavesRepositoryLink(repo)} target="_blank" rel="noopener noreferrer" title="Open github.com with the name and Private filled in">New repository</a>
              {@render newToken()}
            </p>
            <p class="hint">{SAVES_FREE}</p>
          </details>
        {/if}
        {#if reading}
          <details>
            <summary title="The token it takes, step by step">When somebody shared it with you</summary>
            {@render steps(SAVES_INVITED_STEPS)}
            <p class="links">{@render newToken()}</p>
          </details>
        {:else}
          <details>
            <summary title="Share a case with somebody, step by step">For two or three</summary>
            <p class="hint">{SAVES_SHARED}</p>
            {@render steps(SAVES_SHARED_STEPS)}
            <p class="links">
              <a href={SAVES_ORGANISATIONS} target="_blank" rel="noopener noreferrer" title="Open github.com where an organisation is made">Organizations</a>
              {#if forCase}{@render newToken()}{/if}
            </p>
          </details>
        {/if}
        {#if !onchosen}
          <div class="acts">
            <button class="btn btn-sm" type="submit" title="Ask GitHub, and save cases there if it answers" disabled={!usable || busy} aria-busy={busy}>
              <BusyLabel {busy} text="Asking GitHub">Check</BusyLabel>
            </button>
          </div>
        {/if}
      </form>
    {/if}

    {#if picked && picked !== GITHUB && (!onchosen || forCase) && !reading}
      <details>
        <summary title="Share a case with somebody, step by step">For two or three</summary>
        {@render steps(SAVES_DRIVE_STEPS)}
      </details>
    {/if}

    {#if refused || amiss}<p class="refused" role="alert">{refused || amiss}</p>
    {:else if checked}<p class="good" role="status"><Icon name="check" size={13} /> {checked}</p>{/if}

    {#if onchosen}
      <div class="end">
        <button type="button" class="btn btn-primary" title={useTitle}
                disabled={!usable || busy} aria-busy={busy} onclick={use}>
          <BusyLabel {busy} text={picked === GITHUB ? 'Asking GitHub' : 'Choosing'}>{reading ? 'Look there' : 'Use this place'}</BusyLabel>
        </button>
      </div>
    {:else}
      {#if others.length}
        <div class="tokens">
          {#each others as one (one.owner)}
            <SaveToken owner={one.owner} kept={one} {busy} onkeep={(typed) => setToken(one.owner, typed)} onforget={() => setToken(one.owner, '')} />
          {/each}
        </div>
      {/if}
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
  <ExportFolderPicker title={walk[0]} confirmLabel={walk[1]} {reading} current={path} onpick={folder} onclose={() => (picking = false)} />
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
  .token {
    margin-top: 8px;
  }
  .tokens {
    margin-top: 12px;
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
