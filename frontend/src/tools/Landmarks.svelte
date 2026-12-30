<script>
  /**
   * Landmarks: where a photo was taken, from the things it shows.
   *
   * Three columns, as Find's: the photo with the plan under it, the map with the area and the heat,
   * the steps with the results. The analyst draws what the photo shows (the road under the feet, a
   * building's foot, a minaret clicked), on the photo or on the plan, behind included, shapes it there by
   * hand, draws the area on the map and loads its map data on a press, the size said first. Every change
   * is then scored again in about a second. Look closer opens over it from the results. A frame seen
   * from above is traced as a map instead, the plan's place taken by its layout laid flat.
   *
   * The line between photo and map is dragged to share the width, the one between photo and plan to
   * share the height; the plan can take the photo's place, a column is enlarged by its own button (wide
   * enough, the photo and the plan then stand side by side), and the steps fold away; how it was left
   * is kept in this browser. The drawing keys work anywhere in the tool but the map: P, L, O, H put a
   * tool out, Esc puts it away, M turns the magnet, Ctrl+Z and Ctrl+Shift+Z take an edit back and do it
   * again. Searches are saved, opened and deleted from the header, named as the app names its documents.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import ConfirmDialog from '../components/ConfirmDialog.svelte';
  import PhotoDialog from './horizon/PhotoDialog.svelte';
  import DrawBar from './landmarks/DrawBar.svelte';
  import PhotoPane from './landmarks/PhotoPane.svelte';
  import Plan from './landmarks/Plan.svelte';
  import DrawAbovePreview from './landmarks/DrawAbovePreview.svelte';
  import PatternPanel from './landmarks/PatternPanel.svelte';
  import Steps from './landmarks/Steps.svelte';
  import MapLayers from './landmarks/MapLayers.svelte';
  import SearchesMenu from './landmarks/SearchesMenu.svelte';
  import LandmarksMap from './landmarks/LandmarksMap.svelte';
  import LookCloser from './landmarks/LookCloser.svelte';
  import ScriptEditor from './landmarks/ScriptEditor.svelte';
  import { createLandmarksState } from './landmarks/state.svelte.js';
  import { toolForKey } from '../lib/landmarks/draw.js';
  import { areaMiddle } from '../lib/landmarks/scaleGround.js';
  import { listenForPaste, pasteImage } from '../lib/clipboardPaste.js';
  import { api } from '../lib/api.js';
  import { touchesNothing } from '../lib/deleteImpact.js';
  import { RESTORABLE } from '../lib/trash.js';
  import { applyPrefs, caseState, prefs, reloadCase, toast, uiState } from '../lib/state.svelte.js';
  import { followCase } from '../lib/caseFollow.svelte.js';

  /** The case as this tab follows it: what it lists is read again once it is in front. */
  const follow = followCase();

  let {
    /** The search's state, made here unless a test hands one in. */
    search = createLandmarksState(),
  } = $props();
  // the tool keeps one search for its whole life: a prop handed in is read once
  const lm = untrack(() => search);

  const caseId = $derived(caseState.current?.id ?? null);

  // a case opened or left: the setup on screen belonged to the one before; and a case read
  // again (a search kept from another window or by a program) lists its searches again
  let shownCase;
  $effect(() => {
    const id = caseId;
    follow.rev;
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
  /** A pattern's photo is only looked at: it opens this share of the column, the list under it in full. */
  const PATTERN_SPLIT = 0.3;
  /** A ground photo is a reference: the sheet its plan is drawn on takes the rest of the column. */
  const SHEET_SPLIT = 0.36;
  /** Pixels kept under a wide photo fitted to its column, before the line between it and the plan. */
  const FOOT_PX = 14;
  /** The right column's two tabs, as Satellite's panel has its own: the search, and the map's layers. */
  const PANEL_TABS = [
    ['search', 'Search'],
    ['layers', 'Layers'],
  ];
  const clamp = (value, low, high, otherwise) => (Number.isFinite(value) ? Math.min(high, Math.max(low, value)) : otherwise);
  function remembered() {
    try {
      const kept = JSON.parse(globalThis.localStorage?.getItem(KEY) ?? 'null');
      return {
        share: clamp(kept?.share, 0.25, 0.75, 0.44),
        split: clamp(kept?.split, 0.2, 0.8, 0.52),
        sheet: clamp(kept?.sheet, 0.2, 0.8, SHEET_SPLIT),
        folded: Boolean(kept?.folded),
        swapped: Boolean(kept?.swapped),
        tab: PANEL_TABS.some(([id]) => id === kept?.tab) ? kept.tab : 'search',
      };
    } catch {
      return { share: 0.44, split: 0.52, sheet: SHEET_SPLIT, folded: false, swapped: false, tab: 'search' };
    }
  }
  const start = remembered();
  /** The right column's tab: the search's steps, or what the map data holds as layers. */
  let panelTab = $state(start.tab);
  let share = $state(start.share);
  let split = $state(start.split);
  /** The line between photo and list in a pattern, dragged apart from the one over the plan. */
  let patternSplit = $state(PATTERN_SPLIT);
  /** And the one between the photo and the sheet. */
  let sheetSplit = $state(start.sheet);
  let folded = $state(start.folded);
  /** Whether the plan stands in the photo's place, the photo under it. */
  let swapped = $state(start.swapped);
  /** The column enlarged, 'photo' or 'map', or null. */
  let big = $state(null);
  let columns = $state();
  let photoColumn = $state();
  let columnWidth = $state(0);
  let columnHeight = $state(0);
  /** A column wide for its height lays the photo and the plan side by side. */
  const sideBySide = $derived(columnWidth > 900 && columnWidth > columnHeight * 1.3);
  /** A pattern needs no photo: with none, its list takes the whole column. */
  const photoShown = $derived(lm.mode !== 'pattern' || Boolean(lm.picture));
  /**
   * The photo's share of the column's height: the one dragged, but never taller than a wide photo is at
   * the column's width, so the room it would leave black goes to the plan.
   */
  const splitNow = $derived(lm.mode === 'pattern' ? patternSplit : lm.mode === 'ground' ? sheetSplit : split);
  const photoShare = $derived.by(() => {
    if (sideBySide || swapped || !(lm.aspect > 0) || !(columnWidth > 0) || !(columnHeight > 0)) return splitNow;
    // a little room under it, so a stroke begun at the photo's very foot starts on the photo, not on the line
    return Math.min(splitNow, Math.max(0.2, (columnWidth / lm.aspect + FOOT_PX) / columnHeight));
  });
  function setSplit(value) {
    if (lm.mode === 'pattern') patternSplit = clamp(value, 0.2, 0.8, patternSplit);
    else if (lm.mode === 'ground') sheetSplit = clamp(value, 0.2, 0.8, sheetSplit);
    else split = clamp(value, 0.2, 0.8, split);
  }

  function keep() {
    try {
      globalThis.localStorage?.setItem(KEY, JSON.stringify({ share, split, sheet: sheetSplit, folded, swapped, tab: panelTab }));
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
    dragLine(event, (ev) => {
      setSplit(sideBySide ? (ev.clientX - bounds.left) / bounds.width : (ev.clientY - bounds.top) / bounds.height);
    });
  }
  function stepKey(event, which) {
    const across = which === 'share' || sideBySide;
    const back = across ? 'ArrowLeft' : 'ArrowUp';
    const on = across ? 'ArrowRight' : 'ArrowDown';
    const step = event.key === back ? -0.05 : event.key === on ? 0.05 : 0;
    if (!step) return;
    event.preventDefault();
    if (which === 'share') share = clamp(share + step, 0.25, 0.75, share);
    else setSplit(splitNow + step);
    keep();
  }
  /** The plan takes the photo's place, and the room it had. */
  function swap() {
    swapped = !swapped;
    keep();
  }

  /** Where the plan's scale ground is read from: the area's middle, else where the map lands (`openingFor`). */
  const groundAt = $derived.by(() => {
    const here = areaMiddle(lm.area);
    if (here) return here;
    const opening = lm.openingFor({ mapSync: prefs.mapSync, mapView: uiState.mapView });
    if (opening?.area) return areaMiddle(opening.area);
    return opening?.view ? { lat: opening.view.lat, lon: opening.view.lon } : null;
  });

  // -- the photo ----------------------------------------------------------------------------

  let choosing = $state(false);
  /** A photo picked while clues stand on another one, waiting for the analyst's word. */
  let swapping = $state(null);

  function takePicture(item) {
    if (lm.items.length && (item.path ?? item.url) !== (lm.picture?.path ?? lm.picture?.url)) swapping = item;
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

  /**
   * A photo pasted (Ctrl+V) while Landmarks is on screen: filed in the case as a paste and read, with the
   * address it came from when the clipboard says one (a Street View link is a sign the camera row reads).
   */
  $effect(() => {
    if (uiState.tool !== 'landmarks') return;
    return listenForPaste((payload) => {
      if (payload.kind === 'image') void pastePicture(payload);
    });
  });
  async function pastePicture({ file, sourceUrl = '' }) {
    const title = 'Pasted photo';
    if (!caseId) {
      takePicture({ url: URL.createObjectURL(file), kind: 'image', title, source: sourceUrl });
      return;
    }
    try {
      const answer = await pasteImage(caseId, { file, title, sourceUrl });
      if (!answer?.item?.path) throw new Error('The case did not keep the pasted photo.');
      takePicture({ path: answer.item.path, kind: 'image', title: answer.item.title || title, source: sourceUrl });
      toast(answer.duplicate ? 'Already in the case: the pasted photo' : 'Added to the case: the pasted photo');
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
      : !lm.picture?.path && !lm.items.length && lm.area.length < 3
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
      const left = lm.skipped.length;
      const named = answer?.name ?? lm.name;
      if (left) toast(`Saved as ${named}, without ${left === 1 ? 'one clue' : `${left} clues`} drawn over the horizon`, 'warn');
      else toast(`Saved as ${named}`, 'ok');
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

  let switchingRoads = false;
  /** Meta's roads on or off, for every area: kept first, since the app reads the setting to say what to load. */
  async function switchMetaRoads(on) {
    if (switchingRoads) return;
    switchingRoads = true;
    try {
      applyPrefs(await api.put('/api/settings/prefs', { landmarks_meta_roads: on }));
      lm.metaRoadsChanged();
    } catch (failure) {
      toast(failure.message || 'That choice could not be saved', 'danger');
    } finally {
      switchingRoads = false;
    }
  }

  /** Whether a key belongs to something else: a field typed in, the map, a dialog, the picker. */
  const elsewhere = (event) => Boolean(event.target?.closest?.('input, select, textarea, [contenteditable="true"], .lm-col.map, [role="dialog"], .lm-picker'));

  function onKey(event) {
    // the tool stays mounted under the others, and its keys are its own; Look closer has its own
    if (uiState.tool !== 'landmarks' || closerSpots) return;
    const mod = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (mod && key === 's') {
      event.preventDefault();
      askSave();
      return;
    }
    if (elsewhere(event) || event.defaultPrevented) return;
    if (mod && (key === 'z' || key === 'y')) {
      event.preventDefault();
      if (key === 'y' || event.shiftKey) lm.redo();
      else lm.undo();
      return;
    }
    if (!mod && !event.altKey && key === 'm' && lm.picture && lm.mode === 'above') {
      event.preventDefault();
      lm.setMagnet(!lm.magnet);
      return;
    }
    if (!mod && !event.altKey && toolForKey(event.key) && (lm.picture || lm.mode === 'ground')) {
      event.preventDefault();
      const tool = toolForKey(event.key);
      lm.setTool(lm.tool === tool ? null : tool);
      return;
    }
    if (event.key === 'Escape') {
      if (lm.tool) {
        lm.setTool(null);
        event.stopPropagation();
      } else if (big) {
        big = null;
        event.stopPropagation();
      }
    }
  }

  // -- look closer --------------------------------------------------------------------------

  /** The places Look closer was opened on, each with the clues asked about (`ids`), or null while it is shut. */
  let closerSpots = $state.raw(null);
  function lookCloser(spots, ids = null) {
    const list = Array.isArray(spots) ? spots : [];
    if (!list.length) return;
    closerSpots = ids?.length ? list.map((spot) => ({ ...spot, ids: [...ids] })) : list;
  }

  function enlarge(which) {
    big = big === which ? null : which;
  }
</script>

<svelte:window onkeydown={onKey} />

<div class="tool lm">
  <header class="tool-header lm-head">
    <h2>Landmarks</h2>
    <span class="badge info lm-beta" title="Still being tuned: check a place on the imagery before trusting it">Beta</span>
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
    {#if lm.picture}
      <button type="button" class="lm-file" onclick={() => (choosing = true)} title="Read another photo or frame" aria-label="Change the photo: {lm.picture.title}">
        <Icon name="image" size={13} /><span>{lm.picture.title}</span>
      </button>
    {/if}
    <span class="lm-gap"></span>
    <button type="button" class="btn btn-sm" disabled={!lm.picture && !lm.items.length && lm.area.length < 3 && lm.mode === 'ground'} onclick={askNew} title="Start again from another photo" aria-label="New search">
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
    <section class="lm-col photo" class:hidden={big === 'map'} class:big={big === 'photo'} aria-label="The photo and its plan">
      <DrawBar search={lm} {caseId} />
      <div
        bind:this={photoColumn}
        class="lm-panes"
        class:across={sideBySide}
        class:swapped
        class:alone={!photoShown}
        style:--split={photoShare}
        bind:clientWidth={columnWidth}
        bind:clientHeight={columnHeight}
      >
      <div class="lm-photo-slot" data-guide="landmarks.photo">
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
        aria-orientation={sideBySide ? 'vertical' : 'horizontal'}
        aria-label="Share the room between photo and plan"
        aria-valuenow={Math.round(splitNow * 100)}
        tabindex="0"
        onpointerdown={onSplitDown}
        onkeydown={(event) => stepKey(event, 'split')}
      ></div>
      <div class="lm-plan-slot" data-guide="landmarks.plan">
        {#if lm.mode === 'above'}
          <DrawAbovePreview search={lm} units={prefs.units} onswap={swap} {swapped} />
        {:else if lm.mode === 'pattern'}
          <PatternPanel search={lm} onchoose={() => (choosing = true)} />
        {:else}
          <Plan search={lm} units={prefs.units} onswap={swap} {swapped} {groundAt} />
        {/if}
      </div>
      </div>
      {#if lm.scripting}
        <ScriptEditor search={lm} />
      {/if}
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
    <section class="lm-col map" class:hidden={big === 'photo'} class:big={big === 'map'} aria-label="The map and the area" data-guide="landmarks.map">
      <LandmarksMap
        area={lm.area}
        onarea={(points) => lm.setArea(points)}
        result={lm.result}
        clues={lm.mode === 'pattern' ? [] : lm.sentItems}
        names={lm.mode === 'pattern' ? lm.listed : []}
        weaker={lm.weaker}
        above={lm.mode === 'above'}
        selected={lm.selected}
        onselect={(value) => lm.select(value)}
        laid={lm.laid}
        onlaid={(value) => lm.setLaid(value)}
        coverage={lm.coverage}
        prepared={lm.prepared}
        loadedId={lm.loadedId}
        features={lm.featureLayers}
        script={lm.scriptResult}
        lastArea={lm.lastArea}
        seenOn={lm.seenOn}
        onseen={(on) => lm.setSeen(on)}
        onview={(box) => lm.setMapView(box)}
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
      <aside class="lm-col steps" aria-label="Steps" data-guide="landmarks.steps">
        <div class="lm-tabs" role="tablist" aria-label="Landmarks panel">
          {#each PANEL_TABS as [id, label] (id)}
            <button
              type="button"
              class="lm-tab"
              class:on={panelTab === id}
              role="tab"
              aria-selected={panelTab === id}
              onclick={() => {
                panelTab = id;
                keep();
              }}>{label}</button
            >
          {/each}
        </div>
        <!-- both stay mounted, so a tab comes back as it was left -->
        <div class="lm-tab-body" hidden={panelTab !== 'search'}>
          <Steps search={lm} units={prefs.units} onlay={(value) => lm.setLaid(value)} onlookcloser={lookCloser}
            metaRoads={prefs.landmarksMetaRoads} onmetaroads={switchMetaRoads} />
        </div>
        <div class="lm-tab-body lm-layers-tab" hidden={panelTab !== 'layers'}>
          {#if !lm.areaOk}<p class="lm-tab-say">Draw the area to load what the map holds there.</p>{/if}
          <MapLayers search={lm} />
        </div>
      </aside>
    {/if}
  </div>
</div>

{#if closerSpots}
  <LookCloser
    mode={lm.mode}
    frameUrl={lm.frameUrl}
    picture={lm.picture}
    spots={closerSpots}
    result={lm.result}
    clues={lm.sentItems}
    checks={lm.checks}
    setCheck={(spot, clue, verdict) => lm.setCheck(spot, clue, verdict)}
    onclose={() => (closerSpots = null)}
  />
{/if}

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
    message="What is on screen is not saved."
    confirmLabel="Open it"
    icon="folderOpen"
    onconfirm={() => openSearch(opening)}
    oncancel={() => (opening = null)}
  />
{/if}

{#if newing}
  <ConfirmDialog
    title="Start a new search?"
    message="What is on screen is not saved."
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
  .lm-beta {
    flex: none;
    padding: 0 6px;
    font-size: 10.5px;
    line-height: 16px;
  }
  /* the photo read, pressed to read another */
  .lm-file {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    max-width: 320px;
    height: 28px;
    padding: 0 10px;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
    transition:
      border-color var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-file:hover {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lm-file span {
    overflow: hidden;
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
  .lm-panes {
    position: relative;
    display: flex;
    flex: 1;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }
  /* a pattern with no photo: its list alone */
  .lm-panes.alone .lm-photo-slot,
  .lm-panes.alone .lm-hsplit {
    display: none;
  }
  .lm-cols.folded .lm-col.photo {
    flex-basis: calc(100% * var(--share));
  }
  .lm-photo-slot {
    position: relative;
    flex: 0 0 calc((100% - 6px) * var(--split));
    min-width: 0;
    min-height: 0;
  }
  .lm-plan-slot {
    position: relative;
    flex: 1;
    min-width: 0;
    min-height: 0;
  }
  /* the plan in the photo's place: it takes the first share, the photo the rest */
  .lm-panes.swapped .lm-photo-slot {
    order: 3;
    flex: 1;
  }
  .lm-panes.swapped .lm-hsplit {
    order: 2;
  }
  .lm-panes.swapped .lm-plan-slot {
    order: 1;
    flex: 0 0 calc((100% - 6px) * var(--split));
  }
  /* wide enough: side by side */
  .lm-panes.across {
    flex-direction: row;
  }
  .lm-panes.across .lm-hsplit {
    cursor: col-resize;
    background: linear-gradient(to right, var(--bg-1) 2px, var(--border-strong) 2px 4px, var(--bg-1) 4px);
  }
  .lm-panes.across .lm-hsplit:hover,
  .lm-panes.across .lm-hsplit:focus-visible {
    background: linear-gradient(to right, var(--bg-1) 2px, var(--accent) 2px 4px, var(--bg-1) 4px);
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
  /* the search and the layers, one pair as Satellite's panel has it */
  .lm-tabs {
    position: sticky;
    top: 0;
    z-index: 2;
    display: flex;
    gap: 3px;
    margin: 10px 14px 0;
    padding: 3px;
    border: 1px solid var(--border);
    border-radius: var(--r-lg);
    background: var(--bg-0);
  }
  .lm-tab {
    flex: 1;
    padding: 5px 10px;
    border: none;
    border-radius: var(--r-md);
    background: none;
    color: var(--text-3);
    font: inherit;
    font-size: var(--fs-sm);
    font-weight: 500;
    line-height: 1.2;
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  .lm-tab:hover:not(.on) {
    color: var(--text-1);
    background: var(--bg-3);
  }
  .lm-tab.on {
    background: var(--bg-3);
    color: var(--text-1);
    box-shadow: var(--shadow-1);
  }
  .lm-tab:focus-visible {
    outline: 2px solid var(--accent);
    outline-offset: 1px;
  }
  .lm-layers-tab {
    padding: 4px 14px 14px;
  }
  .lm-tab-say {
    margin: 10px 0 0;
    color: var(--text-3);
    font-size: var(--fs-sm);
  }
  .lm-vsplit {
    flex: 0 0 6px;
    margin: 0 -3px;
    z-index: 5;
    cursor: col-resize;
    background: linear-gradient(to right, transparent 2px, var(--border) 2px 4px, transparent 4px);
  }
  /* a gutter of its own, so a stroke started at the photo's very foot is never taken for it */
  .lm-hsplit {
    flex: 0 0 6px;
    z-index: 5;
    cursor: row-resize;
    background: linear-gradient(to bottom, var(--bg-1) 2px, var(--border-strong) 2px 4px, var(--bg-1) 4px);
  }
  .lm-vsplit:hover,
  .lm-vsplit:focus-visible {
    outline: none;
    background: linear-gradient(to right, transparent 2px, var(--accent) 2px 4px, transparent 4px);
  }
  .lm-hsplit:hover,
  .lm-hsplit:focus-visible {
    outline: none;
    background: linear-gradient(to bottom, var(--bg-1) 2px, var(--accent) 2px 4px, var(--bg-1) 4px);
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
