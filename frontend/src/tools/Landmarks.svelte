<script>
  /**
   * Landmarks: where a photo was taken, from the things it shows.
   *
   * Three columns, as Find's: the photo with the plan under it, the map with the area and the heat,
   * the steps with the results. The analyst clicks what the photo shows (a road, a church, a wood), says
   * on the plan how far each stands, draws the area on the map and loads its map data on a press, the
   * size said first. Every change to a clue is then scored again in about a second.
   *
   * The line between photo and map is dragged to share the width, the one between photo and plan to
   * share the height, a column is enlarged by its own button, and the steps fold away; how it was left
   * is kept in this browser. Searches are saved, opened and deleted from the header, named as the app
   * names its documents.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import ConfirmDialog from '../components/ConfirmDialog.svelte';
  import PhotoDialog from './horizon/PhotoDialog.svelte';
  import PhotoPane from './landmarks/PhotoPane.svelte';
  import Plan from './landmarks/Plan.svelte';
  import Steps from './landmarks/Steps.svelte';
  import SearchesMenu from './landmarks/SearchesMenu.svelte';
  import LandmarksMap from './landmarks/LandmarksMap.svelte';
  import { createLandmarksState } from './landmarks/state.svelte.js';
  import { clueJson } from '../lib/landmarks/clues.js';
  import { api } from '../lib/api.js';
  import { touchesNothing } from '../lib/deleteImpact.js';
  import { RESTORABLE } from '../lib/trash.js';
  import { caseState, prefs, reloadCase, toast, uiState } from '../lib/state.svelte.js';

  let {
    /** The search's state, made here unless a test hands one in. */
    search = createLandmarksState(),
  } = $props();
  // the tool keeps one search for its whole life: a prop handed in is read once
  const lm = untrack(() => search);

  const caseId = $derived(caseState.current?.id ?? null);
  /** The clues as the routes take them, which the map and the results read. */
  const sent = $derived(lm.clues.map((clue) => clueJson(clue, lm.fov)));

  // a case opened or left: the setup on screen belonged to the one before
  let shownCase;
  $effect(() => {
    const id = caseId;
    untrack(() => {
      if (shownCase !== undefined && shownCase !== id) lm.clear();
      shownCase = id;
      void lm.refresh(id);
    });
  });
  onDestroy(() => lm.dispose());

  // a search opened from elsewhere in the app (Files, the sidebar), by its name
  $effect(() => {
    const asked = uiState.openLandmarks;
    if (!asked || !caseId) return;
    untrack(() => {
      uiState.openLandmarks = null;
      askOpen(asked);
    });
  });

  // -- the layout -------------------------------------------------------------------------

  const KEY = 'azimut.landmarks.layout';
  const STEPS_W = 340;
  const clamp = (value, low, high, otherwise) => (Number.isFinite(value) ? Math.min(high, Math.max(low, value)) : otherwise);
  function remembered() {
    try {
      const kept = JSON.parse(globalThis.localStorage?.getItem(KEY) ?? 'null');
      return { share: clamp(kept?.share, 0.25, 0.75, 0.44), split: clamp(kept?.split, 0.3, 0.8, 0.56), folded: Boolean(kept?.folded) };
    } catch {
      return { share: 0.44, split: 0.56, folded: false };
    }
  }
  const start = remembered();
  let share = $state(start.share);
  let split = $state(start.split);
  let folded = $state(start.folded);
  /** The column enlarged, 'photo' or 'map', or null. */
  let big = $state(null);
  let columns = $state();
  let photoColumn = $state();

  function keep() {
    try {
      globalThis.localStorage?.setItem(KEY, JSON.stringify({ share, split, folded }));
    } catch {
      // the layout comes back as it starts, which is all a refused storage costs
    }
  }

  function dragLine(event, read) {
    event.preventDefault();
    const move = (ev) => read(ev);
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
      keep();
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }
  function onShareDown(event) {
    const bounds = columns.getBoundingClientRect();
    dragLine(event, (ev) => (share = clamp((ev.clientX - bounds.left) / (bounds.width - (folded ? 0 : STEPS_W)), 0.25, 0.75, share)));
  }
  function onSplitDown(event) {
    const bounds = photoColumn.getBoundingClientRect();
    dragLine(event, (ev) => (split = clamp((ev.clientY - bounds.top) / bounds.height, 0.3, 0.8, split)));
  }
  function stepKey(event, which) {
    const back = which === 'share' ? 'ArrowLeft' : 'ArrowUp';
    const on = which === 'share' ? 'ArrowRight' : 'ArrowDown';
    const step = event.key === back ? -0.05 : event.key === on ? 0.05 : 0;
    if (!step) return;
    event.preventDefault();
    if (which === 'share') share = clamp(share + step, 0.25, 0.75, share);
    else split = clamp(split + step, 0.3, 0.8, split);
    keep();
  }

  // -- the photo ----------------------------------------------------------------------------

  let choosing = $state(false);
  /** A photo picked while clues stand on another one, waiting for the analyst's word. */
  let swapping = $state(null);

  function takePicture(item) {
    if (lm.clues.length && (item.path ?? item.url) !== (lm.picture?.path ?? lm.picture?.url)) swapping = item;
    else lm.setPicture(item, caseId);
  }

  function pickCase(item) {
    choosing = false;
    takePicture({ path: item.path, kind: item.kind, title: item.title || item.filename });
  }

  /** A file from this computer: added to the case when one is open, kept in this browser when not. */
  async function pickFile(file) {
    choosing = false;
    const kind = file.type.startsWith('video/') ? 'video' : file.type.startsWith('image/') ? 'image' : '';
    if (!kind) {
      toast('Only a photo or a video can be read', 'danger');
      return;
    }
    if (!caseId) {
      takePicture({ url: URL.createObjectURL(file), kind, title: file.name });
      return;
    }
    try {
      const form = new FormData();
      form.append('file', file);
      const answer = await api.post(`/api/cases/${encodeURIComponent(caseId)}/media/upload`, form);
      if (!answer?.item?.path) throw new Error('The case did not keep the file.');
      takePicture({ path: answer.item.path, kind, title: answer.item.title || file.name });
      toast(answer.duplicate ? `Already in the case: ${file.name}` : `Added to the case: ${file.name}`);
      reloadCase();
    } catch (failure) {
      toast(failure.message, 'danger');
    }
  }

  // -- the searches the case keeps ------------------------------------------------------------

  /** Why the setup cannot be saved now, '' when it can. */
  const saveProblem = $derived(
    !caseId
      ? 'Open a case first'
      : !lm.picture?.path && !lm.clues.length && lm.area.length < 3
        ? 'Nothing to keep yet'
        : lm.area.length >= 3 && lm.areaProblem
          ? lm.areaProblem
          : ''
  );
  let saving = $state(false);
  /** A first save onto a name another search holds, waiting for the analyst's word. */
  let replacing = $state(null);
  /** A search asked for while the setup on screen is kept by none. */
  let opening = $state(null);
  let newing = $state(false);
  let removing = $state(null);
  let askingRemove = null;

  function askSave() {
    if (saveProblem || saving) return;
    const typed = lm.name.trim();
    // a first save may take an existing search's name, once asked; a rename onto one the app refuses
    const taken = typed && !lm.bound && lm.list.some((row) => row.name.toLowerCase() === typed.toLowerCase());
    if (taken) replacing = typed;
    else void save();
  }

  async function save() {
    replacing = null;
    saving = true;
    try {
      const answer = await lm.save(caseId);
      toast(`Saved as ${answer?.name ?? lm.name}`, 'ok');
    } catch (failure) {
      toast(failure.message || 'The search could not be saved', 'danger');
    } finally {
      saving = false;
    }
  }

  function askOpen(name) {
    if (lm.dirty && name !== lm.bound) opening = name;
    else void openSearch(name);
  }

  async function openSearch(name) {
    opening = null;
    try {
      const kept = await lm.open(caseId, name);
      if (kept?.picture_here === false) toast('Its photo is no longer in the case', 'warn');
    } catch (failure) {
      toast(failure.message || 'The search could not be opened', 'danger');
    }
  }

  function askNew() {
    if (lm.dirty) newing = true;
    else lm.clear();
  }

  // One press sends a search to the Trash, unless something else in the case leans on it: then the
  // dialog says what first.
  async function askRemove(name) {
    if (!caseId || askingRemove) return;
    askingRemove = name;
    try {
      const target = { caseId, named: [{ tool: 'landmarks', name }] };
      if (await touchesNothing(target)) await remove(name);
      else removing = { name, target };
    } finally {
      askingRemove = null;
    }
  }

  async function remove(name) {
    removing = null;
    try {
      await lm.remove(caseId, name);
      toast('Search moved to the Trash', 'ok');
    } catch (failure) {
      toast(failure.message || 'The search could not be deleted', 'danger');
    }
  }

  function onKey(event) {
    // the tool stays mounted under the others, and its keys are its own
    if (uiState.tool !== 'landmarks') return;
    if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') {
      event.preventDefault();
      askSave();
      return;
    }
    if (event.key === 'Escape' && big && !event.defaultPrevented) {
      big = null;
      event.stopPropagation();
    }
  }

  function enlarge(which) {
    big = big === which ? null : which;
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="tool lm">
  <header class="tool-header lm-head">
    <h2>Landmarks</h2>
    {#if caseId}
      <input
        class="input title-input"
        value={lm.name}
        oninput={(event) => lm.setName(event.currentTarget.value)}
        onkeydown={(event) => event.key === 'Enter' && event.currentTarget.blur()}
        maxlength="68"
        aria-label="Search name"
        placeholder="Name (optional)"
        title="Left empty, the app names it on the first save"
      />
    {/if}
    {#if lm.picture}<span class="lm-file" title={lm.picture.title}>{lm.picture.title}</span>{/if}
    <span class="lm-gap"></span>
    <button type="button" class="btn btn-sm" disabled={!lm.picture && !lm.clues.length && lm.area.length < 3} onclick={askNew} title="Start again from another photo" aria-label="New search">
      <Icon name="plus" size={13} /><span>New</span>
    </button>
    <button
      type="button"
      class="btn btn-sm"
      disabled={Boolean(saveProblem) || saving}
      aria-busy={saving}
      onclick={askSave}
      title={saveProblem || 'Keep this search in the case (Ctrl+S)'}
      aria-label="Save the search"
    >
      <Icon name="save" size={13} /><span>Save</span>
    </button>
    <SearchesMenu searches={lm.list} current={lm.bound} {caseId} onopen={askOpen} onremove={askRemove} />
    <button
      type="button"
      class="btn btn-ghost btn-sm"
      onclick={() => {
        folded = !folded;
        keep();
      }}
      aria-expanded={!folded}
      title={folded ? 'Show the steps' : 'Hide the steps'}
      aria-label={folded ? 'Show the steps' : 'Hide the steps'}
    >
      <Icon name={folded ? 'chevronLeft' : 'chevronRight'} size={15} />
    </button>
  </header>

  <div class="lm-cols" bind:this={columns} style:--share={share} class:folded>
    <section
      bind:this={photoColumn}
      class="lm-col photo"
      class:hidden={big === 'map'}
      class:big={big === 'photo'}
      style:--split={split}
      aria-label="The photo and its plan"
    >
      <div class="lm-photo-slot">
        <PhotoPane search={lm} {caseId} onchoose={() => (choosing = true)} />
        <button
          type="button"
          class="lm-big"
          onclick={() => enlarge('photo')}
          title={big === 'photo' ? 'Back to the three columns (Esc)' : 'Enlarge the photo and the plan'}
          aria-label={big === 'photo' ? 'Back to the three columns' : 'Enlarge the photo and the plan'}
        >
          <Icon name={big === 'photo' ? 'minimize' : 'maximize'} size={13} />
        </button>
      </div>
      <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
      <div
        class="lm-hsplit"
        role="separator"
        aria-orientation="horizontal"
        aria-label="Share the height between photo and plan"
        aria-valuenow={Math.round(split * 100)}
        tabindex="0"
        onpointerdown={onSplitDown}
        onkeydown={(event) => stepKey(event, 'split')}
      ></div>
      <div class="lm-plan-slot">
        <Plan search={lm} units={prefs.units} />
      </div>
    </section>
    {#if !big}
      <!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
      <div
        class="lm-vsplit"
        role="separator"
        aria-orientation="vertical"
        aria-label="Share the width between photo and map"
        aria-valuenow={Math.round(share * 100)}
        tabindex="0"
        onpointerdown={onShareDown}
        onkeydown={(event) => stepKey(event, 'share')}
      ></div>
    {/if}
    <section class="lm-col map" class:hidden={big === 'photo'} class:big={big === 'map'} aria-label="The map and the area">
      <LandmarksMap
        area={lm.area}
        onarea={(points) => lm.setArea(points)}
        result={lm.result}
        clues={sent}
        selected={lm.selected}
        onselect={(value) => lm.select(value)}
        laid={lm.laid}
        onlaid={(value) => lm.setLaid(value)}
        coverage={lm.coverage}
        prepared={lm.prepared}
      />
      <button
        type="button"
        class="lm-big map"
        onclick={() => enlarge('map')}
        title={big === 'map' ? 'Back to the three columns (Esc)' : 'Enlarge the map'}
        aria-label={big === 'map' ? 'Back to the three columns' : 'Enlarge the map'}
      >
        <Icon name={big === 'map' ? 'minimize' : 'maximize'} size={13} />
      </button>
    </section>
    {#if !folded}
      <aside class="lm-col steps" aria-label="Steps">
        <Steps search={lm} {sent} units={prefs.units} onlay={(value) => lm.setLaid(value)} />
      </aside>
    {/if}
  </div>
</div>

{#if choosing}
  <PhotoDialog {caseId} current={lm.picture?.path ?? null} onpick={pickCase} onfile={pickFile} onclose={() => (choosing = false)} />
{/if}

{#if swapping}
  <ConfirmDialog
    title="Read another photo?"
    message="The clues on this one go with it."
    confirmLabel="Read the other one"
    icon="image"
    onconfirm={() => {
      const item = swapping;
      swapping = null;
      lm.setPicture(item, caseId);
    }}
    oncancel={() => {
      // a file this browser was about to read is let go
      if (swapping?.url?.startsWith('blob:')) URL.revokeObjectURL(swapping.url);
      swapping = null;
    }}
  />
{/if}

{#if replacing}
  <ConfirmDialog
    title="Replace this search?"
    message={`This one takes the place of “${replacing}”.`}
    confirmLabel="Replace"
    icon="save"
    onconfirm={save}
    oncancel={() => (replacing = null)}
  />
{/if}

{#if opening}
  <ConfirmDialog
    title="Open this search?"
    message="The photo, its clues and the area on screen are kept by no search."
    confirmLabel="Open it"
    icon="folderOpen"
    onconfirm={() => openSearch(opening)}
    oncancel={() => (opening = null)}
  />
{/if}

{#if newing}
  <ConfirmDialog
    title="Start a new search?"
    message="The photo, its clues and the area on screen are kept by no search."
    confirmLabel="Start a new one"
    icon="plus"
    onconfirm={() => {
      newing = false;
      lm.clear();
    }}
    oncancel={() => (newing = false)}
  />
{/if}

{#if removing}
  <ConfirmDialog
    title="Delete this search?"
    message={`“${removing.name}” goes to the Trash.`}
    impact={removing.target}
    restorable={RESTORABLE}
    confirmLabel="Delete"
    icon="trash"
    onconfirm={() => remove(removing.name)}
    oncancel={() => (removing = null)}
  />
{/if}

<style>
  .lm {
    position: relative;
    background: var(--bg-0);
  }
  .lm-head h2 {
    margin: 0;
    white-space: nowrap;
  }
  .lm-file {
    min-width: 0;
    overflow: hidden;
    color: var(--text-3);
    font-size: var(--fs-xs);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lm-gap {
    flex: 1;
  }
  .lm-cols {
    position: relative;
    isolation: isolate;
    flex: 1;
    min-height: 0;
    display: flex;
  }
  .lm-col {
    position: relative;
    min-width: 0;
    min-height: 0;
  }
  .lm-col.photo {
    display: flex;
    flex: 0 0 calc((100% - 340px) * var(--share));
    flex-direction: column;
  }
  .lm-cols.folded .lm-col.photo {
    flex-basis: calc(100% * var(--share));
  }
  .lm-photo-slot {
    position: relative;
    flex: 0 0 calc((100% - 6px) * var(--split));
    min-height: 0;
  }
  .lm-plan-slot {
    position: relative;
    flex: 1;
    min-height: 0;
  }
  .lm-col.map {
    flex: 1;
  }
  .lm-col.big {
    flex: 1 1 auto;
  }
  .lm-col.hidden {
    display: none;
  }
  .lm-col.steps {
    flex: 0 0 340px;
    overflow-y: auto;
    border-left: 1px solid var(--border);
    background: var(--bg-1);
  }
  .lm-vsplit {
    flex: 0 0 6px;
    margin: 0 -3px;
    z-index: 5;
    cursor: col-resize;
    background: linear-gradient(to right, transparent 2px, var(--border) 2px 4px, transparent 4px);
  }
  .lm-hsplit {
    flex: 0 0 6px;
    margin: -3px 0;
    z-index: 5;
    cursor: row-resize;
    background: linear-gradient(to bottom, transparent 2px, #22272e 2px 4px, transparent 4px);
  }
  .lm-vsplit:hover,
  .lm-vsplit:focus-visible {
    outline: none;
    background: linear-gradient(to right, transparent 2px, var(--accent) 2px 4px, transparent 4px);
  }
  .lm-hsplit:hover,
  .lm-hsplit:focus-visible {
    outline: none;
    background: linear-gradient(to bottom, transparent 2px, var(--accent) 2px 4px, transparent 4px);
  }
  .lm-big {
    position: absolute;
    bottom: 10px;
    right: 10px;
    z-index: 5;
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border: none;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-2);
    cursor: pointer;
  }
  .lm-big.map {
    bottom: 34px;
  }
  .lm-big:hover {
    color: var(--text-1);
  }
</style>
