<script>
  /**
   * *Bring a case back*: the cases saved in the chosen place, or in another folder somebody
   * shared; the password of a locked one; then its name, its pictures and its saves, and the one
   * picked comes back beside the other cases. Opened from the case switcher and from what a tool
   * shows with no case, mounted once by the switcher (`lib/bringCase.svelte.js`).
   */
  import { onMount } from 'svelte';
  import { bring, closeBringCase, forgetBringing, startBringing, stopBringing } from '../../lib/bringCase.svelte.js';
  import { bringingSaid, bringingShare, firstPick, landing, latestSaid, notReady, ready, rowName, rowSaves, saveNote } from '../../lib/bringWords.js';
  import { loadEntityTypes } from '../../lib/entityTypes.svelte.js';
  import { contentWords, sentence, whenSaid } from '../../lib/saveWords.js';
  import { lookInPlace, readPlaces, unlockSaved } from '../../lib/savesApi.js';
  import { openCase, uiState } from '../../lib/state.svelte.js';
  import BusyLabel from '../BusyLabel.svelte';
  import ExportFolderPicker from '../ExportFolderPicker.svelte';
  import Icon from '../Icon.svelte';
  import Modal from '../Modal.svelte';
  import CoverMosaic from './CoverMosaic.svelte';
  import SavePlaces from './SavePlaces.svelte';

  const [WIDTH, COVER] = [480, 150];
  /** How many cases show their pictures in the list: the server keeps eight open at once. */
  const PREVIEWS = 6;

  /** place: choosing where cases are saved · list · lock: its password · saves: which one. */
  let step = $state('list');
  /** The folder looked in instead of the chosen place, as the server takes one, or null. */
  let elsewhere = $state(null);
  let place = $state(null); // the place just read, as the server says it
  let rows = $state(null); // the cases in it, null until read
  let looking = $state(false);
  let trouble = $state(''); // why the place could not be read
  let previews = $state({}); // vault -> its pictures, for those this computer opens by itself
  let row = $state(null); // the case picked
  let password = $state('');
  let opened = $state(null); // that case once open: { name, cover, saves }
  let wasLocked = $state(false); // its pictures come together rather than being there at once
  let opening = $state(false);
  let refused = $state('');
  let picked = $state('');
  let picking = $state(false); // choosing another folder

  const running = $derived(bring.run?.state === 'running');
  const failed = $derived(bring.run?.state === 'failed' ? bring.run.error : '');
  const save = $derived(opened?.saves.find((one) => one.id === picked) ?? null);
  const here = $derived(row?.cases ?? []);
  const share = $derived(bringingShare(bring.run));
  /** Why the picked save cannot come, else what is said of a latest one that cannot. */
  const blocked = $derived(notReady(save, place?.name) || (opened ? latestSaid(opened.saves) : ''));
  const arriving = $derived(Boolean(opened) && opened.saves.some((one) => one.readable && !one.arrived));

  let turn = 0;
  /** What opened the case picked, kept while its saves are shown, so they can be looked at again. */
  let given = null;

  onMount(() => {
    void loadEntityTypes();
    if (!bring.run) void start();
    return () => (turn += 1);
  });

  async function start() {
    const mine = (turn += 1);
    looking = true;
    try {
      const places = await readPlaces();
      if (mine !== turn) return;
      if (!places.chosen) step = 'place';
      else await look();
    } catch (error) {
      if (mine === turn) trouble = sentence(error.message);
    } finally {
      looking = false;
    }
  }

  async function look() {
    const mine = (turn += 1);
    [looking, trouble, rows, previews, step] = [true, '', null, {}, 'list'];
    try {
      const found = await lookInPlace(elsewhere);
      if (mine !== turn) return;
      [place, rows] = [found.place, found.cases];
      // one case, and locked: its password is all there is to ask
      if (rows.length === 1 && !rows[0].known && !rows[0].cases.length) choose(rows[0]);
      else void preview(mine);
    } catch (error) {
      if (mine === turn) trouble = sentence(error.message);
    } finally {
      if (mine === turn) looking = false;
    }
  }

  /** The pictures of the cases this computer has the key of, one after the other. A folder only:
   *  on GitHub each one is asked of the network, and nothing was pressed for it. */
  async function preview(mine) {
    if (place?.kind !== 'folder') return;
    for (const one of rows.filter((found) => found.known).slice(0, PREVIEWS)) {
      try {
        const said = await unlockSaved(one.vault, null, elsewhere);
        if (mine !== turn) return;
        previews[one.vault] = said.cover;
      } catch {
        /* it opens, or says why, when it is pressed */
      }
    }
  }

  function choose(one) {
    [row, password, refused, opened] = [one, '', '', null];
    if (one.known) void open();
    else step = 'lock';
  }

  async function open(event) {
    event?.preventDefault();
    if (opening || (step === 'lock' && !password)) return;
    const mine = (turn += 1);
    [opening, refused] = [true, ''];
    if (step !== 'saves') given = step === 'lock' ? password : null;
    try {
      const said = await unlockSaved(row.vault, given, elsewhere);
      if (mine !== turn) return;
      wasLocked = step === 'lock';
      opened = said;
      picked = firstPick(said.saves);
      password = '';
      step = 'saves';
    } catch (error) {
      if (mine !== turn) return;
      // a key this computer no longer holds: the password is asked for
      if (error.status === 403 && step !== 'lock') step = 'lock';
      else if (error.status === 403) refused = 'That password does not open this case. Ask whoever saved it, or try an older one.';
      else refused = sentence(error.message);
    } finally {
      opening = false;
    }
  }

  function back() {
    turn += 1;
    given = null;
    [row, opened, refused, opening, step] = [null, null, '', false, 'list'];
  }

  async function bringBack() {
    if (!ready(save) || running) return;
    refused = '';
    try {
      await startBringing(row.vault, save.id, { name: opened.name, cover: $state.snapshot(opened.cover) });
    } catch (error) {
      refused = sentence(error.message);
    }
  }

  async function openHere(caseId) {
    closeBringCase();
    await openCase(caseId);
  }

  function update() {
    closeBringCase();
    [uiState.settingsTab, uiState.tool] = ['system', 'settings'];
  }

  function lookIn(path) {
    [picking, elsewhere] = [false, { kind: 'folder', path }];
    void look();
  }

  function lookInChosen() {
    elsewhere = null;
    void look();
  }

  /** What a step puts the keyboard on, once the one before it is gone. */
  const focus = (node) => queueMicrotask(() => node.focus({ preventScroll: true }));
  const needsUpdate = (text) => /update azimut/i.test(text);
</script>

{#snippet troubled(text, calm = false)}
  <div class="refused" class:calm role={calm ? undefined : 'alert'}><span>{text}</span>
    {#if needsUpdate(text)}
      <button class="btn btn-sm" type="button" title="Open Settings where Azimut is updated" onclick={update}>Update Azimut</button>
    {:else if arriving && text === blocked}
      <button class="btn btn-sm" type="button" title="See whether it has arrived" disabled={opening} onclick={() => open()}>Look again</button>
    {/if}
  </div>
{/snippet}

<Modal title="Bring a case back" bare width="{WIDTH}px" onclose={closeBringCase}>
  {#if bring.run}
    {#if bring.cover.length}<CoverMosaic pictures={bring.cover} open moving={false} width={WIDTH} height={COVER} />{/if}
    <div class="in">
      <h3 dir="auto">{bring.name}</h3>
      {#if failed}
        {@render troubled(sentence(failed))}
        <div class="end">
          <span></span>
          <button class="btn" title="Put this window away" onclick={() => { forgetBringing(); closeBringCase(); }}>Close</button>
          <!-- svelte-ignore a11y_autofocus -->
          <button class="btn btn-primary" title="Go back to its saves" use:focus
                  onclick={() => { forgetBringing(); if (!opened) void start(); }}>Try again</button>
        </div>
      {:else}
        <p role="status">{bringingSaid(bring.run)}</p>
        <div class="bar" role="progressbar" aria-label="How much has come" aria-valuemin="0" aria-valuemax="100"
             aria-valuenow={share === null ? undefined : Math.round(share * 100)}>
          <i style:transform="scaleX({share ?? 0})"></i>
        </div>
        <div class="end">
          <span>You can close this, it goes on.</span>
          <button class="btn" title="Stop, and leave nothing of it here" onclick={stopBringing}>Stop</button>
          <button class="btn" title="Go on working while the case comes" use:focus onclick={closeBringCase}>Close</button>
        </div>
      {/if}
    </div>
  {:else if step === 'place'}
    <div class="in">
      <h3>Bring a case back</h3>
      <p>Say where your cases are saved, or the folder somebody shared with you.</p>
      <div class="places"><SavePlaces onchosen={() => { elsewhere = null; void look(); }} /></div>
      <div class="end">
        <button class="btn btn-ghost left" title="Look in one folder without choosing it for your own saves" onclick={() => (picking = true)}>
          Look in one folder…
        </button>
        <span></span>
        <button class="btn" title="Put this window away" onclick={closeBringCase}>Cancel</button>
      </div>
    </div>
  {:else if step === 'list'}
    <div class="in list">
      <h3>Bring a case back</h3>
      {#if rows}
        <p>{rows.length ? `Saved in ${place.name}.` : `No case is saved in ${place.name} yet.`}</p>
      {:else if looking}
        <p role="status"><BusyLabel busy text="Looking for your saved cases" /></p>
      {/if}
      {#if trouble}{@render troubled(trouble)}{/if}
      {#if rows && !rows.length}
        <p class="small">On the computer that holds the case, press Save online beside its name and let it finish sending.</p>
      {/if}
      {#if rows?.length}
        <ul>
          {#each rows as one, k (one.vault)}
            <li>
              <button class="case" title={one.known ? 'See its saves' : 'Give its password'} disabled={opening}
                      onclick={() => choose(one)} {@attach (node) => (k === 0 ? focus(node) : undefined)}>
                <span class="thumb">
                  <CoverMosaic seed={one.vault} pictures={(previews[one.vault] ?? []).slice(0, 1)} open={Boolean(previews[one.vault]?.length)}
                               moving={false} width={78} height={52} columns={9} rows={6} />
                </span>
                <span class="what">
                  <b dir="auto">{rowName(one)}</b>
                  <small>{rowSaves(one)}</small>
                </span>
              </button>
              {#if one.cases.length}
                <button class="btn btn-sm" title="Open the case that is on this computer" onclick={() => openHere(one.cases[0])}>Open</button>
              {/if}
            </li>
          {/each}
        </ul>
      {/if}
      {#if refused}{@render troubled(refused)}{/if}
      <div class="end">
        <button class="btn btn-ghost left" title="Look in a folder somebody shared, or on another disk" onclick={() => (picking = true)}>
          Another folder…
        </button>
        {#if elsewhere}
          <button class="btn btn-ghost" title="Look where your own cases are saved" onclick={lookInChosen}>Your place</button>
        {/if}
        <span></span>
        {#if trouble || (rows && !rows.length)}
          <button class="btn" title="Look there again" disabled={looking} onclick={look}>Look again</button>
        {/if}
        <button class="btn" title="Put this window away" onclick={closeBringCase}>Close</button>
      </div>
    </div>
  {:else}
    {#if step === 'lock' || opened?.cover.length}
      <CoverMosaic seed={row.vault} pictures={opened?.cover ?? []} open={step === 'saves'} moving={wasLocked} width={WIDTH} height={COVER} />
    {/if}
    {#if step === 'lock'}
      <form class="in" onsubmit={open}>
        <h3>A locked case</h3>
        <p>In {place.name}. {rowSaves(row)}.</p>
        <label class="lab" for="bring-password">Its password</label>
        <input id="bring-password" class="input" type="password" autocomplete="off" title="The password chosen when this case was first saved"
               bind:value={password} oninput={() => (refused = '')} aria-invalid={Boolean(refused)} use:focus />
        {#if refused}{@render troubled(refused)}{/if}
        <div class="end">
          <button type="button" class="btn btn-ghost left" title="See the cases saved there" onclick={back}><Icon name="chevronLeft" size={14} /> All cases</button>
          <span></span>
          <button type="button" class="btn" title="Put this window away" onclick={closeBringCase}>Cancel</button>
          <button class="btn btn-primary" title="Open it with this password" disabled={!password || opening} aria-busy={opening}>
            <BusyLabel busy={opening} text="Opening">Open</BusyLabel>
          </button>
        </div>
      </form>
    {:else}
      <div class="in">
        <div data-guide="bring.case">
          <h3 dir="auto">{opened.name}</h3>
          <p>{contentWords(save?.contents ?? {})}</p>
        </div>
        <div class="saves" data-guide="bring.saves" role="radiogroup" aria-label="Which save">
          {#each opened.saves as one (one.id)}
            <label class:off={!ready(one)} title={ready(one) ? 'Bring the case back as it was then' : notReady(one, place.name)}>
              <input type="radio" name="bring-save" value={one.id} bind:group={picked} />
              <span>{whenSaid(one.at)}{one.by ? `, ${one.by}` : ''}</span>
              <em>{saveNote(one, opened.saves[0].id)}</em>
            </label>
          {/each}
        </div>
        {#if refused}{@render troubled(refused)}
        {:else if blocked}{@render troubled(blocked, ready(save))}{/if}
        {#if ready(save)}<p class="small lands">{landing(save, opened.saves, here.length)}</p>{/if}
        <div class="end">
          <button class="btn btn-ghost left" title="See the cases saved there" onclick={back}><Icon name="chevronLeft" size={14} /> All cases</button>
          <span></span>
          {#if here.length}
            <button class="btn" title="Open the case that is on this computer" onclick={() => openHere(here[0])}>Open the one here</button>
          {:else}
            <button class="btn" title="Put this window away" onclick={closeBringCase}>Cancel</button>
          {/if}
          <button class="btn btn-primary" title="Make it a case on this computer" disabled={!ready(save)} data-guide="bring.go" use:focus onclick={bringBack}>Bring it back</button>
        </div>
      </div>
    {/if}
  {/if}
</Modal>

{#if picking}
  <ExportFolderPicker title="Look in a folder" confirmLabel="Look here" reading onpick={lookIn} onclose={() => (picking = false)} />
{/if}

<style>
  .in { display: block; min-height: 0; padding: 16px 18px 16px; overflow: auto; }
  h3 { margin: 0; font-size: var(--fs-lg); font-weight: 650; letter-spacing: -0.005em; overflow-wrap: anywhere; }
  p { margin: 3px 0 0; color: var(--text-2); font-size: var(--fs-sm); line-height: 1.5; }
  .small { color: var(--text-2); font-size: 0.76rem; }
  .lands { margin-top: 12px; }
  .refused { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-top: 10px; color: var(--danger); font-size: var(--fs-sm); line-height: 1.5; }
  .refused.calm { color: var(--text-1); }
  .refused .btn { flex: none; }
  .lab { display: block; margin: 15px 0 5px; color: var(--text-2); font-size: 0.76rem; }
  .places { margin-top: 14px; }

  ul { list-style: none; margin: 12px -18px 0; padding: 0; max-height: 330px; overflow: auto; border-top: 1px solid var(--border); }
  li { display: flex; align-items: center; gap: 10px; padding-right: 18px; border-bottom: 1px solid var(--border); }
  li:hover { background: var(--bg-2); }
  .case { display: flex; flex: 1; align-items: center; gap: 13px; min-width: 0; padding: 9px 0 9px 18px; text-align: left; }
  .case:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; }
  .thumb { flex: none; width: 78px; }
  .what { min-width: 0; }
  .what b { display: block; overflow: hidden; font-size: var(--fs-md); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  .what small { display: block; margin-top: 1px; color: var(--text-2); font-size: 0.76rem; line-height: 1.4; }

  .saves { display: grid; max-height: 208px; margin: 12px -18px 0; padding: 0 18px; overflow: auto; }
  .saves label { display: flex; align-items: center; gap: 10px; padding: 5px 0; color: var(--text-2); font-size: var(--fs-sm); cursor: pointer; }
  .saves label:has(input:checked), .saves label:hover { color: var(--text-1); }
  .saves input { margin: 0; accent-color: var(--accent); }
  .saves em { margin-left: auto; color: var(--text-2); font-size: 0.76rem; font-style: normal; }
  .saves .off span { opacity: 0.7; }

  .bar { height: 3px; margin-top: 14px; background: var(--bg-3); overflow: hidden; }
  .bar i { display: block; height: 100%; background: var(--accent); transform-origin: 0 0; transition: transform 240ms linear; }

  .end { display: flex; align-items: center; gap: 8px; margin-top: 17px; }
  .end span { flex: 1; color: var(--text-2); font-size: 0.76rem; }
  .end .left { margin-left: -13px; }
</style>
