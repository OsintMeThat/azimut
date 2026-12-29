<script>
  /**
   * What opens under the save button: one thing to do, in words, with the pictures it is about.
   * Which one follows the button (`buttonWords`): the first save and its password, what changed
   * since, a save going, what somebody else saved, or the saves there are. The rest (another
   * password, sharing this case alone, looking on GitHub as the case opens, stopping) waits behind
   * *Options*.
   */
  import { onMount, tick } from 'svelte';
  import { anyUnsaved } from '../../lib/backButton.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { api } from '../../lib/api.js';
  import { openStorageSettings } from '../../lib/navigate.js';
  import { ownerOf, savesTokenLink } from '../../lib/savePlacesHelp.js';
  import { getIt, openJoin, openOlder, refreshSaves, saveNow, saves, shareNow, stopRun } from '../../lib/saves.svelte.js';
  import { checkPlace, moveSavePlace, readContents, readSaves } from '../../lib/savesApi.js';
  import {
    buttonWords, capital, changeWords, contentWords, placeSaid, runShare, saveLabel, saveLine, savedWords, sentence, stageWords, troubleAsks,
    whenSaid, whoSaid, wholeWords,
  } from '../../lib/saveWords.js';
  import { appInfo, uiState } from '../../lib/state.svelte.js';
  import BusyLabel from '../BusyLabel.svelte';
  import ExportFolderPicker from '../ExportFolderPicker.svelte';
  import Icon from '../Icon.svelte';
  import SaveOptions from './SaveOptions.svelte';
  import SavePassword from './SavePassword.svelte';
  import SavePictures from './SavePictures.svelte';
  import SavePlaces from './SavePlaces.svelte';
  import SaveToken from './SaveToken.svelte';

  let { onclose } = $props();

  const caseId = saves.caseId;
  let panel = $state(null);
  /** Gone to from the main thing: '' | 'place' (first save, elsewhere) | 'share' | 'token' | 'moved' | 'older' | 'options'. */
  let side = $state('');
  /** Where this case goes by itself, once chosen: its first save, or the share being prepared. */
  let own = $state(null);
  /** What a share would send, once read. */
  let whole = $state(null);
  /** The repository a token is asked for, and where the panel goes back to. */
  let wanted = $state(null);
  let token = $state('');
  let password = $state('');
  let busy = $state(false);
  let refused = $state('');
  let moving = $state(false);
  let repo = $state('');
  /** What an open tool holds and has not filed: it is in no file yet, so no save can carry it. */
  let unfiled = $state(false);
  let covers = $state([]);
  let older = $state(null);
  let olderFailed = $state('');

  const now = $derived(saves.state);
  const place = $derived(now?.place ?? null);
  const run = $derived(saves.run);
  const words = $derived(buttonWords(now, { run }));
  const theirs = $derived(now?.theirs ?? null);
  const due = $derived(now?.due ?? null);
  const who = $derived(theirs ? whoSaid(theirs, now?.me) : '');
  const asks = $derived(now?.error ? troubleAsks(now.error, place) : '');
  /** Nothing can go there before the analyst does something about it. */
  const blocked = $derived(['place', 'token'].includes(asks));
  /** Where the next press sends. */
  const target = $derived((now?.linked && side !== 'share') || !own ? place : own);
  const ended = $derived.by(() => {
    const last = saves.ended ?? (now?.run?.state === 'failed' ? now.run : null);
    return last && ['save', 'share', 'get'].includes(last.kind) ? last : null;
  });
  /** How the last run ended is said on the main thing, and where a share is prepared if it was one. */
  const endedHere = $derived(ended && (!side || (side === 'share' && ended.kind === 'share')) ? ended : null);
  const failure = $derived(refused || (endedHere?.state === 'failed' ? endedHere.error : ''));
  const wantsToken = $derived(Boolean(failure) && side !== 'token' && troubleAsks(failure, target) === 'token');
  const view = $derived.by(() => {
    if (run) return 'run';
    if (!now) return 'reading';
    if (side) return side;
    if (asks === 'password') return 'password';
    if (words?.act === 'first') return place ? 'first' : 'place';
    return words?.act ?? 'reading';
  });
  const lower = (words) => words.charAt(0).toLowerCase() + words.slice(1);
  const thumbs = (said) => (said?.pictures ?? []).map((one) => (one.startsWith('data:') ? one : fileUrl(caseId, one)));
  const pictures = $derived.by(() => {
    if (view === 'first') return covers;
    if (view === 'save') return thumbs(due);
    return ['get', 'join', 'mine-first'].includes(view) ? thumbs(theirs?.changes) : [];
  });
  const listed = $derived(view === 'older' || (view === 'saved' && place?.kind === 'folder'));

  /** The keyboard goes on from the panel, unless a field in it already has it. */
  async function intoPanel() {
    await tick();
    if (panel && !panel.contains(document.activeElement)) panel.focus({ preventScroll: true });
  }

  onMount(() => {
    unfiled = anyUnsaved();
    if (!saves.run) void refreshSaves();
    void intoPanel();
    return () => (saves.ended = null);
  });

  // the pictures of a case not saved yet: a few of its own, small
  $effect(() => {
    if (view !== 'first' || covers.length) return;
    api.get(`/api/cases/${encodeURIComponent(caseId)}/media/page?limit=24&collected_only=true`)
      .then(({ items }) => (covers = items.filter((one) => one.thumbnail).slice(0, 5).map((one) => fileUrl(caseId, one.thumbnail))))
      .catch(() => {});
  });

  $effect(() => {
    if (side !== 'share' || whole) return;
    readContents(caseId).then((said) => (whole = said)).catch(() => {}); // the press says no size, and sends all the same
  });

  // the saves there are, read once per save made: a folder's by itself, GitHub's on its press
  const last = $derived(now?.last?.id ?? '');
  $effect(() => {
    if (!listed || !last) return;
    older = null;
    olderFailed = '';
    let gone = false;
    readSaves(caseId)
      .then((said) => !gone && (older = said.saves))
      .catch((error) => !gone && (olderFailed = sentence(error.message)));
    return () => (gone = true);
  });

  /** Do one thing, and say here why it could not be done. */
  async function attempt(work) {
    refused = '';
    try {
      return await work();
    } catch (error) {
      refused = sentence(error?.message || 'It did not work');
      return null;
    }
  }
  /** One of these at a time. A save or *Get it* holds it to its end, so what stops one goes round it. */
  async function act(work) {
    if (busy) return null;
    busy = true;
    try {
      return await attempt(work);
    } finally {
      busy = false;
    }
  }

  async function save() {
    const given = password || null;
    const done = await act(() => saveNow(given, now?.linked ? null : $state.snapshot(own)));
    if (done) password = '';
    if (done?.state === 'done') own = null;
  }
  async function share() {
    const done = await act(() => shareNow($state.snapshot(own), password));
    if (done) password = '';
    if (done?.state === 'done') [side, own] = ['', null];
  }
  /** A token GitHub takes, for the repository that asked for one. */
  function askToken() {
    wanted = { repo: target.repo, back: side };
    token = '';
    go('token');
  }
  const renew = () => act(async () => {
    await checkPlace({ kind: 'github', repo: wanted.repo, token: token.trim() });
    [token, saves.ended] = ['', null];
    side = wanted.back;
    await refreshSaves({ look: Boolean(now?.linked) });
  });
  const get = () => act(getIt);
  const follow = (path) => act(async () => {
    moving = false;
    await moveSavePlace(caseId, path);
    side = '';
    await refreshSaves({ look: true });
  });
  async function chosen() {
    side = '';
    await refreshSaves();
    await intoPanel();
  }
  /** This case alone goes there. */
  async function alone(one) {
    own = one;
    if (side === 'place') side = '';
    await intoPanel();
  }
  function go(where) {
    refused = '';
    if (where === 'share') own = null;
    side = where;
    void intoPanel();
  }
  function settings() {
    onclose?.();
    openStorageSettings();
  }
  function update() {
    onclose?.();
    [uiState.settingsTab, uiState.tool] = ['system', 'settings'];
  }
</script>

{#snippet to()}
  <span class="to">To
    {#if view === 'first'}
      <button type="button" class="quiet" data-guide="saves.place" title="{target?.where}. Press to send this case elsewhere" onclick={() => go('place')}>{target?.name}</button>
    {:else if view === 'share'}
      <button type="button" class="quiet" title="{own?.where}. Press to choose another place" onclick={() => (own = null)}>{own?.name}</button>
    {:else}
      <span title={place?.where}>{place?.name}</span>
    {/if}
  </span>
{/snippet}

{#snippet open()}
  {#if unfiled}<p class="small">Work an open tool has not saved yet stays out.</p>{/if}
{/snippet}

{#snippet list()}
  {#if olderFailed}
    <p class="refused in-list" role="alert">{olderFailed}</p>
  {:else if older}
    <ul class="past">
      {#each older as one, k (one.id)}
        {@const by = one.mine ? '' : whoSaid(one, now?.me)}
        {@const opening = saves.opening?.save === one.id}
        <li>
          <span class="when">{by ? `${capital(by)}, ` : ''}{whenSaid(one.at)}
            <em>{#if !one.readable}Made with Azimut {one.azimut}{:else if !one.arrived}Still arriving{:else}{saveLine(one)}{/if}</em>
          </span>
          <span class="strip">{#each (one.pictures ?? []).slice(0, 3) as url, n (n)}<img src={url} alt="" />{/each}</span>
          {#if one.readable && one.arrived && !(k === 0 && one.here)}
            <button class="btn btn-ghost btn-sm" title="Open this save as a case of its own, beside this one"
                    disabled={Boolean(saves.opening)} aria-busy={opening} onclick={() => attempt(() => openOlder(one.id))}>
              <BusyLabel busy={opening} text={saves.opening?.run?.total ? `${Math.floor(runShare(saves.opening.run) * 100)}%` : 'Opening'}>Open beside</BusyLabel>
            </button>
          {/if}
        </li>
      {/each}
    </ul>
  {:else}
    <p class="small in-list" role="status"><BusyLabel busy text="Reading the saves" /></p>
  {/if}
{/snippet}

<div class="panel" role="dialog" aria-label="Saves online" tabindex="-1" bind:this={panel} data-guide="saves.panel">
  <SavePictures {pictures} height={view === 'first' ? 122 : 108} />
  <div class="in">
    {#if side && view !== 'run' && (place || side !== 'place')}
      <button class="back" title="Back" onclick={() => go('')}><Icon name="chevronLeft" size={14} /> Back</button>
    {/if}

    {#if view === 'run'}
      <h3>{{ save: 'Saving', share: 'Sharing', get: 'Getting it' }[run.kind] ?? 'Putting together'}</h3>
      <p role="status">{stageWords(run, run.to || place?.name)}</p>
      <div class="bar" aria-hidden="true"><i style:transform="scaleX({runShare(run) ?? 0})"></i></div>
      <div class="end">
        <span class="to">You can go on working.</span>
        <button class="btn" title={['save', 'share'].includes(run.kind) ? 'Stop here; what went already serves the next time' : 'Stop, and change nothing here'}
                onclick={() => attempt(stopRun)}>Stop</button>
      </div>

    {:else if view === 'reading'}
      {#if saves.failed}
        <h3>The saves could not be read</h3>
        <p>{sentence(saves.failed)}</p>
        <div class="end"><span></span><button class="btn" title="Read them again" onclick={() => refreshSaves()}>Try again</button></div>
      {:else}
        <p role="status"><BusyLabel busy text="Looking at what changed" /></p>
      {/if}

    {:else if view === 'place'}
      {#if place}
        <h3>Save this case elsewhere</h3>
        <p>This one alone: the others still go to {place.name}.
          <button type="button" class="quiet" title="Open Settings, where the place for all cases is chosen" onclick={settings}>Change it for all</button></p>
        <div class="places"><SavePlaces forCase except={place.where} onchosen={alone} /></div>
      {:else}
        <h3>Where should your cases be saved?</h3>
        <p>Chosen once, for every case. Each is locked apart, with a password of its own.</p>
        <div class="places"><SavePlaces onchosen={chosen} /></div>
      {/if}

    {:else if view === 'first'}
      <h3>Save this case online</h3>
      <p>{contentWords(now.contents?.entries)}, with every link.</p>
      <form onsubmit={(event) => { event.preventDefault(); void save(); }}>
        <div data-guide="saves.password"><SavePassword bind:password /></div>
        <p class="small stays">{wholeWords(now.contents)}</p>
        <p class="small">Exports, the Trash and Scout’s files stay on this computer.</p>
        {@render open()}
        <div class="end">
          {@render to()}
          <button class="btn btn-primary" type="submit" data-guide="saves.press" title="Send the whole case, locked with this password" disabled={!password || busy}>
            {saveLabel(now.contents?.bytes)}
          </button>
        </div>
      </form>

    {:else if view === 'share'}
      <h3>Share this case</h3>
      {#if !own}
        <p>It goes alone to a place of its own, under a new password. Your other cases stay where they are.</p>
        <div class="places"><SavePlaces forCase except={place?.where} onchosen={alone} /></div>
      {:else}
        {#if whole}<p>{contentWords(whole.entries)}, with every link.</p>{/if}
        <form onsubmit={(event) => { event.preventDefault(); void share(); }}>
          <SavePassword bind:password label="A new password, for this share" warning="Give it to the others yourself. It opens none of the saves made so far." />
          <p class="small stays">{wholeWords(whole)}</p>
          <p class="small">The saves made so far stay {placeSaid(place?.name)}, and the next ones go to the new place.</p>
          {#if theirs}<p class="small">What {who} saved since is not in it: get that first if it should be.</p>{/if}
          {@render open()}
          <div class="end">
            {@render to()}
            <button class="btn btn-primary" type="submit" title="Send the whole case there, locked with this password" disabled={!password || busy}>
              {saveLabel(whole?.bytes, 'Share')}
            </button>
          </div>
        </form>
      {/if}

    {:else if view === 'token'}
      <h3>GitHub needs a token</h3>
      <p>For <span class="path">{wanted.repo}</span></p>
      <form onsubmit={(event) => { event.preventDefault(); if (token.trim()) void renew(); }}>
        <SaveToken owner={ownerOf(wanted.repo)} {busy} bind:token />
        <div class="end">
          <span><a href={savesTokenLink(wanted.repo)} target="_blank" rel="noopener noreferrer" title="Open github.com with its permission filled in">New token</a></span>
          <button class="btn btn-primary" type="submit" title="Ask GitHub, and keep it if it answers" disabled={!token.trim() || busy} aria-busy={busy}>
            <BusyLabel {busy} text="Asking GitHub">Check</BusyLabel>
          </button>
        </div>
      </form>

    {:else if view === 'password'}
      <h3>Its password, once more</h3>
      <p>This computer does not hold it any more. Nothing in the save changes.</p>
      <form onsubmit={(event) => { event.preventDefault(); void save(); }}>
        <SavePassword bind:password known />
        <div class="end">
          {@render to()}
          <button class="btn btn-primary" type="submit" title="Unlock the saves on this computer, then save" disabled={!password || busy}>Save</button>
        </div>
      </form>

    {:else if view === 'save'}
      <h3>{now.together ? 'Both versions, in one case' : now.last?.mine ? `Since ${whenSaid(now.last.at)}` : `Since what ${whoSaid(now.last, now.me)} saved`}</h3>
      <p>{changeWords(due)}.</p>
      {#if !blocked}
        {@render open()}
        <div class="end">
          {@render to()}
          <button class="btn btn-primary" data-guide="saves.press" title="Send what changed" disabled={busy} onclick={save}>{saveLabel(due?.bytes)}</button>
        </div>
      {/if}

    {:else if view === 'mine-first'}
      <h3>{capital(who)} saved {whenSaid(theirs.at)}, while you worked</h3>
      <p>Yours goes beside it. Nothing is replaced.</p>
      <p class="small">Yours: {lower(changeWords(due))}.</p>
      {@render open()}
      <div class="end">
        {@render to()}
        <button class="btn btn-primary" title="Save your version beside the other" disabled={busy} onclick={save}>Save mine too</button>
      </div>

    {:else if view === 'get'}
      <h3>From {who}, {whenSaid(theirs.at)}</h3>
      <p>{changeWords(theirs.changes) || 'Nothing new in the case'}{theirs.saves > 1 ? `, in ${theirs.saves} saves` : ''}.</p>
      <div class="end">
        <span class="to">You changed nothing since</span>
        <button class="btn btn-primary" title="Bring it into this case" disabled={busy} onclick={get}>Get it</button>
      </div>

    {:else if view === 'join'}
      <h3>{capital(who)} worked on it too</h3>
      <p>{changeWords(theirs.changes) || 'Nothing new in the case'}. Both versions are saved.</p>
      <div class="end">
        <span></span>
        <button class="btn btn-primary" title="Choose what to keep where you both changed the same thing" disabled={busy} onclick={() => act(openJoin)}>Put together</button>
      </div>

    {:else if view === 'newer'}
      <h3>Made with Azimut {theirs.azimut}</h3>
      <p>{capital(who)} saved it {whenSaid(theirs.at)}. This is Azimut {appInfo.version}: update it to get that save.</p>
      <div class="end">
        <span></span>
        <button class="btn btn-primary" title="Open Settings where Azimut is updated" onclick={update}>Update Azimut</button>
      </div>

    {:else if view === 'arriving'}
      <h3>{capital(who)}’s save is still arriving</h3>
      <p>{place?.name} has not brought all of it yet.</p>
      <div class="end">
        <span></span>
        <button class="btn" title="See whether it is all there now" disabled={saves.looking} aria-busy={saves.looking}
                onclick={() => refreshSaves({ look: true })}>
          <BusyLabel busy={saves.looking} text="Looking">Look again</BusyLabel>
        </button>
      </div>

    {:else if view === 'moved'}
      <h3>Where are its saves now?</h3>
      <p>They were in <span class="path" title={place?.where}>{place?.where}</span></p>
      {#if place?.kind === 'github'}
        <form onsubmit={(event) => { event.preventDefault(); void follow({ kind: 'github', repo: repo.trim() }); }}>
          <label class="lab" for="saves-moved">Repository</label>
          <input id="saves-moved" class="input" bind:value={repo} placeholder="your-account/azimut-cases" spellcheck="false"
                 autocomplete="off" title="Its new name on GitHub" />
          <div class="end"><span></span><button class="btn btn-primary" type="submit" title="Follow them there" disabled={!repo.trim() || busy}>Follow them</button></div>
        </form>
      {:else}
        <div class="end"><span></span><button class="btn btn-primary" title="Pick the folder that holds them now" disabled={busy} onclick={() => (moving = true)}>Choose the folder</button></div>
      {/if}

    {:else if view === 'older'}
      <h3>Saves of this case</h3>

    {:else if view === 'options'}
      <SaveOptions {caseId} state={now} onmoved={() => go('moved')} onshare={() => go('share')} onsettings={settings} onstopped={onclose} />

    {:else if ended?.state === 'done' && ended.kind === 'save'}
      <h3>Saved</h3>
      <p role="status">{savedWords(ended.result, place?.name)}</p>
      {#if place?.kind === 'folder' && place.name !== place.path.split(/[\\/]/).at(-1)}
        <p class="small">Its own app sends them on, so leave this computer on until it has.</p>
      {/if}

    {:else if ended?.state === 'done' && ended.kind === 'share'}
      <h3>Shared</h3>
      <p role="status">{savedWords(ended.result, place?.name)}</p>
      <p>The others press Bring a case back, then Another place, with <span class="path">{place?.where}</span> and the password.</p>

    {:else if ended?.state === 'done'}
      <h3>You have it all</h3>
      <p role="status">{changeWords(ended.result?.changes) || 'Everything came'}{ended.result?.changes ? ', all in this case' : ''}.</p>

    {:else}
      <h3>Everything is saved</h3>
      <p>{capital(placeSaid(place?.name))}, {whenSaid(now.last?.at)}{now.last?.mine ? '' : `, by ${whoSaid(now.last, now.me)}`}.</p>
    {/if}

    {#if refused}<p class="refused" role="alert">{refused}</p>
    {:else if view !== 'run' && endedHere?.state === 'failed'}
      <p class="refused" role="alert">{{ save: 'It was not saved.', share: 'It was not shared.' }[ended.kind] ?? 'It was not brought in.'} {sentence(ended.error)}</p>
    {:else if view !== 'run' && endedHere?.state === 'cancelled'}
      <p class="small told" role="status">Stopped. {{ save: 'What went already serves the next save.', share: 'The case is where it was, and what went already serves the next time.' }[ended.kind] ?? 'Nothing changed here.'}</p>
    {/if}
    {#if now?.error && !run && !side && asks !== 'password'}
      <p class="refused" role="alert">{sentence(now.error)}</p>
      <div class="end">
        <span></span>
        {#if asks === 'place'}
          <button class="btn btn-primary" title="Say where this case's saves are now" onclick={() => go('moved')}>Choose it again</button>
        {:else if asks === 'token'}
          <button class="btn btn-primary" title="Give Azimut a token GitHub takes" onclick={askToken}>Paste a token</button>
        {:else}
          <button class="btn" title="Look there once more" disabled={saves.looking} aria-busy={saves.looking} onclick={() => refreshSaves({ look: true })}>
            <BusyLabel busy={saves.looking} text="Looking">Look again</BusyLabel>
          </button>
        {/if}
      </div>
    {:else if wantsToken && view !== 'run'}
      <div class="end">
        <span></span>
        <button class="btn" title="Give Azimut a token GitHub takes" onclick={askToken}>Paste a token</button>
      </div>
    {/if}
  </div>

  {#if listed}{@render list()}{/if}

  {#if now?.linked && !run && !side && view !== 'password'}
    <div class="foot">
      {#if !listed}<button title="See every save, and open one beside this case" onclick={() => go('older')}>Older saves</button>{/if}
      {#if place?.kind === 'github' && view !== 'arriving'}
        <button title="Ask GitHub for new saves" disabled={saves.looking} aria-busy={saves.looking} onclick={() => refreshSaves({ look: true })}>
          <BusyLabel busy={saves.looking} text="Looking">Look for new saves</BusyLabel>
        </button>
      {/if}
      <button class="right" data-guide="saves.options" title="The password, the place, and stopping" onclick={() => go('options')}>Options</button>
    </div>
  {/if}
</div>

{#if moving}
  <ExportFolderPicker title="Where its saves are now" confirmLabel="They are here" current={place?.path ?? ''}
                      onpick={(path) => follow({ kind: 'folder', path })} onclose={() => (moving = false)} />
{/if}

<style>
  .panel {
    max-height: calc(100vh - var(--topbar-h) - 16px);
    overflow: auto;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-md);
    background: var(--bg-1);
    box-shadow: var(--shadow-2);
    color: var(--text-1);
    animation: motion-pop-in var(--motion-pop) var(--ease-out) backwards;
  }
  .panel:focus {
    outline: none;
  }
  .in {
    padding: 15px 17px 16px;
  }
  h3 {
    font-size: var(--fs-lg);
    font-weight: 600;
    letter-spacing: -0.005em;
    overflow-wrap: anywhere;
  }
  p {
    margin-top: 3px;
    color: var(--text-2);
    font-size: var(--fs-sm);
    line-height: 1.5;
    overflow-wrap: anywhere;
  }
  .small {
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .stays {
    margin-top: 13px;
    padding-top: 12px;
    border-top: 1px solid var(--border);
  }
  .told {
    margin-top: 12px;
  }
  .refused {
    margin-top: 12px;
    color: var(--danger);
  }
  .lab {
    display: block;
    margin: 14px 0 5px;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .path {
    font-family: var(--font-mono);
    font-size: 0.92em;
  }
  .places {
    margin-top: 12px;
  }
  .end {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-top: 16px;
  }
  .end > span {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-2);
    font-size: var(--fs-sm);
  }
  .quiet {
    color: var(--text-1);
    text-decoration: underline;
    text-decoration-color: var(--border-strong);
    text-underline-offset: 3px;
  }
  .quiet:hover {
    text-decoration-color: currentColor;
  }
  .back {
    display: flex;
    align-items: center;
    gap: 3px;
    margin: -4px 0 8px -4px;
    padding: 2px 6px 2px 2px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .back:hover {
    color: var(--text-1);
    background: var(--bg-3);
  }
  .bar {
    height: 3px;
    margin-top: 12px;
    overflow: hidden;
    background: var(--bg-3);
  }
  .bar i {
    display: block;
    height: 100%;
    background: var(--accent);
    transform-origin: left;
    transition: transform 240ms linear;
  }
  .past {
    max-height: 262px;
    margin: 0;
    padding: 5px 0 7px;
    overflow: auto;
    border-top: 1px solid var(--border);
    list-style: none;
  }
  .past li {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 94px 90px;
    align-items: center;
    gap: 10px;
    padding: 7px 10px 7px 17px;
  }
  .past .btn {
    justify-self: end;
  }
  .strip {
    display: flex;
    justify-content: flex-end;
    gap: 2px;
  }
  .strip img {
    width: 30px;
    height: 22px;
    object-fit: cover;
  }
  .when {
    font-size: var(--fs-sm);
    line-height: 1.4;
  }
  .when em {
    display: block;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-style: normal;
  }
  .in-list {
    margin: 0;
    padding: 12px 17px 14px;
    border-top: 1px solid var(--border);
  }
  .foot {
    display: flex;
    gap: 4px;
    padding: 5px 9px;
    border-top: 1px solid var(--border);
  }
  .foot button {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 4px 8px;
    border-radius: var(--r-sm);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .foot button:hover:not(:disabled) {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .foot .right {
    margin-left: auto;
  }
</style>
