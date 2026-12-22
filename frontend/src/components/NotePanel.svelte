<script>
  /**
   * The note in the extension's side panel (`lib/notes/panel.js`): the app's own note,
   * framed beside any site. Its bar picks the case and the note, and shows the note
   * or, in its place, the PDF it prints to (Write | Page, `NotePages`). What the
   * extension sends from a page (the page cited, a passage quoted, a capture) is put
   * in through the seam every tool uses (`putInNote`), so it lands with the same
   * light, toast and Undo; while the pages show, the text comes back first.
   *
   * Mounted in place of the app (`main.js`, `SidePanel.svelte`): a panel has no rail and
   * no tools. A plugin beside the page has a tab next to it there; the note then stays
   * mounted while the plugin is `shown` in its place, its case picked from the tabs. The
   * extension names the case, else the one last open in the app; and the note, else
   * the one pinned to the side in the app, else Case notes. Another case picked in
   * the bar shows the note pinned for it the same way.
   *
   * The bar also holds the note's Look, set as the Notebook sets it, and Add: what the
   * browser tab in front can give (its map, its page, the words selected there), asked
   * of the extension when the menu opens and done by it, then a source to cite as the
   * note on the side offers. What the extension does comes back as a put.
   *
   * What the Notebook offers around a note reaches the panel three ways. A press on an
   * infographic slides its builder over the note (`InfographicBuilder`, its page drawn at
   * the top), each gesture one Undo, with *Back to the note*. The bar's Ready to publish?
   * badge opens the same panel over the note (`notebook/ReadyBadge.svelte`). And **Open
   * in Azimut** opens the note in the Notebook in a tab of its own, for Export, Editions
   * and What changed: a press in the frame opens a tab without the extension's help.
   */
  import { flushSync, onDestroy, onMount, untrack } from 'svelte';
  import { fetchAllEntities } from '../lib/catalog.js';
  import { caseState, initSession, openCase, toast } from '../lib/state.svelte.js';
  import { loadEntityTypes } from '../lib/entityTypes.svelte.js';
  import { buildHash, splitHash } from '../lib/hash.js';
  import { CASE_NOTES, flush, openNote, releaseNote } from '../lib/notes/noteDoc.svelte.js';
  import { dockNote } from '../lib/notes/noteDock.svelte.js';
  import { keepPageView, readPageView } from '../lib/notes/pageView.js';
  import { pinNote, pinnedNote, putInNote } from '../lib/notes/putInNote.svelte.js';
  import { coverChoice, normaliseLook, ownCover, readLook, writeLook } from '../lib/notes/look.js';
  import { askTab, receivePuts, receiveTab, runTab, tellPanel } from '../lib/notes/panel.js';
  import { panelOffer } from '../lib/notes/panelPuts.js';
  import { takePut } from '../lib/plugins/page.js';
  import { quotePreview, tabHost } from '../lib/notes/panelTab.js';
  import AddSource from './AddSource.svelte';
  import CasePicker from './CasePicker.svelte';
  import FloatingMenu from './FloatingMenu.svelte';
  import Icon from './Icon.svelte';
  import NoteEditor from './NoteEditor.svelte';
  import NotePages from './NotePages.svelte';
  import NotePicker from './NotePicker.svelte';
  import NoteSaved from './NoteSaved.svelte';
  import Toasts from './Toasts.svelte';
  import InfographicBuilder from '../tools/notebook/InfographicBuilder.svelte';
  import LookControl from '../tools/notebook/LookControl.svelte';
  import ReadyBadge from '../tools/notebook/ReadyBadge.svelte';
  import ViewModes from '../tools/notebook/ViewModes.svelte';

  /** How long the Add menu waits for the extension to say what the tab is, before it offers to allow it. */
  const TAB_WAIT = 1000;
  const UNREAD = { access: 'closed', url: '', title: '', selection: '', post: false };

  /** `shown`: the note is on screen. `cased`: its bar holds the case, else the tabs above do. */
  let { shown = true, cased = true } = $props();

  const asked = splitHash(location.hash).params;

  let started = $state(false);
  let noteId = $state(null);
  let doc = $state(null);
  let editor = $state(null);
  let entities = $state([]);
  let picking = $state(null);
  let casing = $state(null);
  // the note's pages in place of its text, as last left in this browser
  let page = $state(readPageView('panel'));
  // how the note prints, as the Notebook keeps it: read with the note, set from the bar's Look
  let look = $state(null);
  let lookWrites = 0;
  // the Add menu: its opener, what the tab in front said (null until it does), and the source asked for
  let adding = $state(null);
  let sourcing = $state(null);
  let tab = $state(null);
  let waiting;
  // the infographic builder over the note: `{ from, panel, opened }` while it is open, null else
  let builder = $state(null);

  const caseId = $derived(caseState.current?.id ?? '');
  const title = $derived(noteId ? entities.find((entity) => entity.id === noteId)?.label ?? 'Note' : 'Case notes');

  loadEntityTypes();
  initSession(asked.get('case') || null)
    .catch((error) => toast(`Could not open this case: ${error?.message ?? 'case not found'}`, 'danger', 8000))
    .finally(() => { started = true; });

  $effect(() => {
    const id = caseId;
    caseState.rev;
    if (!id) {
      entities = [];
      return;
    }
    let live = true;
    fetchAllEntities(id).then((list) => { if (live) entities = list; }).catch(() => {});
    return () => { live = false; };
  });

  // The note asked for in the address, once its case is open. It names a note of the
  // case the panel opened on: another case picked since shows the note pinned for it.
  let askedNote = asked.get('note') ?? '';
  $effect(() => {
    const id = caseId;
    untrack(() => {
      if (!id) { if (doc) openIn('', null); return; }
      if (doc?.caseId === id) return;
      const note = askedNote;
      askedNote = '';
      openIn(id, note === CASE_NOTES ? null : note || dockNote(id));
    });
  });
  onDestroy(() => {
    clearTimeout(waiting);
    if (doc) void releaseNote(doc);
  });

  // the look of the note shown, read with it
  $effect(() => {
    const id = caseId;
    const key = noteId;
    look = null;
    if (!id || !doc) return;
    let live = true;
    untrack(() => readLook(id, key))
      .then((value) => { if (live) look = value; })
      .catch(() => { if (live) look = normaliseLook(null); });
    return () => { live = false; };
  });

  /** A look picked in the bar: shown at once, kept beside the note. */
  async function changeLook(next) {
    const id = caseId;
    const key = noteId;
    const mine = ++lookWrites;
    look = next;
    try {
      const saved = await writeLook(id, key, next);
      if (mine === lookWrites && id === caseId && noteId === key) look = saved;
    } catch (error) {
      toast(`Look not saved: ${error.message}`, 'danger');
    }
  }

  /** Turned to Your own page, a note with no cover gets one at its top, so what page 1 prints is there to write. */
  function pickLook(next) {
    if (coverChoice(next) === 'own' && coverChoice(look) !== 'own') editor?.cover();
    void changeLook(next);
  }

  /** `/` › Cover page wrote the page: the look prints it alone on page 1. */
  function coverWritten() {
    if (look && coverChoice(look) !== 'own') void changeLook(ownCover(look));
  }

  function openIn(id, note) {
    const previous = doc;
    builder = null;
    doc = id ? openNote(id, note) : null;
    noteId = id ? note ?? null : null;
    editor = null;
    if (previous) void releaseNote(previous);
    if (id) keepPlace(id, noteId);
  }

  /** The note shown, in the address, so a reload of the panel opens it again. Not a step Back retraces. */
  function keepPlace(id, note) {
    const params = splitHash(location.hash).params;
    params.set('case', id);
    params.set('note', note ?? CASE_NOTES);
    history.replaceState(history.state, '', `${location.pathname}${location.search}${buildHash('notebook', params)}`);
  }

  function pick(id) {
    picking = null;
    if (caseId) openIn(caseId, id && id !== CASE_NOTES ? id : null);
  }

  /** Another case, in place: the note shown is written first, then the case opened shows its own. */
  async function pickCase(id) {
    casing = null;
    if (!id || id === caseId) return;
    const leaving = doc;
    try {
      if (leaving) await flush(leaving);
      if (leaving?.saveError) {
        toast(`The note is not saved, so this case stays open: ${leaving.saveError}`, 'danger', 8000);
        return;
      }
      await openCase(id);
    } catch (error) {
      toast(`Could not open this case: ${error?.message ?? 'case not found'}`, 'danger', 8000);
    }
  }

  /** The cases listed under the tabs' own button, picked here so the note shown is written first. */
  export function askCase(anchor) {
    picking = null;
    casing = casing ? null : anchor;
  }

  function setPage(on) {
    page = on;
    keepPageView('panel', on);
  }

  /** Back to the text, drawn before what lands in it or is gone to there: the pages and the builder make way. */
  function toWrite() {
    if (!page && !builder) return;
    builder = null;
    if (page) setPage(false);
    flushSync();
  }

  function jump(line, options) {
    toWrite();
    editor?.jump(line, options);
  }

  // this note is the one a put from the extension writes to
  $effect(() => {
    if (!caseId || !doc || !editor) return;
    return pinNote({ caseId, noteId, title, editor });
  });

  // What the panel holds, said to the extension's page: a note once it can be written
  // to, none without a case. Nothing while a note is still being read.
  const holding = $derived.by(() => {
    if (!started) return undefined;
    if (!caseId || !doc || doc.error) return null;
    if (!doc.loaded || !editor) return undefined;
    return { caseId, noteId, title };
  });
  let told = '';
  $effect(() => {
    const note = holding;
    if (note === undefined) return;
    const said = JSON.stringify(note);
    if (said === told) return;
    told = said;
    tellPanel(note);
  });

  onMount(() => {
    const gone = () => tellPanel(null);
    window.addEventListener('pagehide', gone);
    const stop = receivePuts(put);
    const stopTab = receiveTab((said) => {
      clearTimeout(waiting);
      tab = said;
    });
    return () => {
      window.removeEventListener('pagehide', gone);
      stop();
      stopTab();
    };
  });

  // whether the page in front is a map the extension can capture: the extension asks the app's own map sites
  const isMap = $derived(tab?.access === 'open' && tab.map === true);
  const host = $derived(tab?.access === 'open' ? tabHost(tab.url) : '');

  /** Open the Add menu, and ask what the tab in front is. No answer in time leaves the first part offering to allow it. */
  function openAdding(anchor) {
    if (adding) { closeAdding(); return; }
    sourcing = null;
    tab = null;
    adding = anchor;
    askTab();
    clearTimeout(waiting);
    waiting = setTimeout(() => { if (tab === null) tab = UNREAD; }, TAB_WAIT);
  }

  function closeAdding() {
    clearTimeout(waiting);
    adding = null;
  }

  /** An item of the tab's part: the extension does it, and what it brings comes back as a put. */
  function fromTab(action) {
    runTab(action);
    closeAdding();
  }

  function askSource() {
    const anchor = adding;
    closeAdding();
    sourcing = anchor;
  }

  /** What a source asked for here is put in as every tool's offer is. */
  function addSource(offer) {
    sourcing = null;
    void putInNote(offer);
  }

  /**
   * The case's records read again, before what was filed for a put lands, so its chip
   * or picture is drawn at once. Read here rather than on the case's reload, which
   * would draw the note again after the picture's caption field opened, and close it.
   */
  async function refresh() {
    const id = caseId;
    const list = await fetchAllEntities(id);
    if (id === caseId) entities = list;
  }

  /** A put from the extension, made here and put in the note shown: `{ ok, error? }`. */
  async function put(sent) {
    // a capture a plugin asked for is the plugin's
    if (takePut(sent)) return { ok: true };
    const id = caseId;
    if (!id || !pinnedNote()) return { ok: false, error: 'No note is open in the panel' };
    // its banner offers Edit here, which takes it back
    if (doc?.elsewhere) return { ok: false, error: 'This note is open in another tab' };
    const offer = panelOffer(id, sent, { reload: refresh });
    let problem = '';
    const landed = await putInNote({
      ...offer,
      put: async (options) => {
        try {
          return await offer.put(options);
        } catch (error) {
          problem = error?.message ?? '';
          throw error;
        }
      },
    });
    return landed ? { ok: true } : { ok: false, error: problem || 'Nothing was put in the note' };
  }

  // -- the infographic builder, over the note --------------------------------------
  /** An infographic pressed, or one just made by `/`: `{ from, panel }`, the block's offset and the panel pressed. */
  function openBuilder(at) {
    builder = { ...at, opened: (builder?.opened ?? 0) + 1 };
  }

  // a note taken by another tab can no longer be written from here
  $effect(() => { if (doc?.elsewhere) untrack(() => { builder = null; }); });

  // the keyboard follows the builder over the note, unless a card it opened took it
  let sheet = $state(null);
  $effect(() => {
    const over = sheet;
    if (!over) return;
    const frame = requestAnimationFrame(() => {
      if (!over.contains(document.activeElement)) over.querySelector('.ib-bar button')?.focus();
    });
    return () => cancelAnimationFrame(frame);
  });

  /** Whether the builder's Undo has a change of the note to take back. */
  const canUndo = $derived.by(() => {
    void doc?.text;
    return Boolean(builder && editor?.canUndo?.());
  });

  const TYPING = 'textarea, select, [contenteditable="true"], input:not([type="checkbox"]):not([type="radio"]):not([type="range"]):not([type="color"])';
  /** Ctrl+Z and Ctrl+Shift+Z over the builder, outside a field, take back and make again the note's last change. */
  function sheetKey(event) {
    if (!(event.ctrlKey || event.metaKey) || event.altKey || event.target?.closest?.(TYPING)) return;
    const key = event.key.toLowerCase();
    if (key !== 'z' && key !== 'y') return;
    event.preventDefault();
    if (key === 'y' || event.shiftKey) editor?.redo?.();
    else editor?.undo?.();
  }

  // -- Open in Azimut -----------------------------------------------------------------
  /**
   * The note in the Notebook, in a tab of its own: its Export, Editions and What changed.
   * The tab is opened inside the press, then sent to the note once it is written; the
   * panel then shows the note taken there, with Edit here to take it back.
   */
  async function openInAzimut() {
    const opened = window.open('', '_blank');
    if (!opened) {
      toast('The browser refused a new tab. Allow pop-ups for Azimut', 'warn', 8000);
      return;
    }
    if (doc) await flush(doc);
    opened.location.href = `${location.pathname}${location.search}${buildHash('notebook', { case: caseId, note: noteId ?? CASE_NOTES, solo: '1' })}`;
  }

  /** A chip pressed in the panel opens what it cites on the web, when it is a page. */
  function openSource(entity) {
    const address = [entity?.attrs?.url, entity?.attrs?.source_url].find((value) => typeof value === 'string' && /^https?:\/\//i.test(value));
    if (address) window.open(address, '_blank', 'noopener');
  }
</script>

<div class="note-panel" hidden={!shown}>
  {#if caseId && doc}
    <header class="panel-bar">
      <div class="where">
        {#if cased}
          <button type="button" class="case" title="Pick the case shown here" aria-haspopup="menu" onclick={(event) => askCase(event.currentTarget)}>
            <span>{caseState.current?.name}</span><Icon name="chevronDown" size={11} />
          </button>
          <span class="slash" aria-hidden="true">/</span>
        {/if}
        <button type="button" class="which" title="Pick the note shown here" aria-haspopup="menu"
          onclick={(event) => { casing = null; picking = picking ? null : event.currentTarget; }}>
          <span>{title}</span><Icon name="chevronDown" size={12} />
        </button>
        <NoteSaved {doc} />
      </div>
      <div class="acts">
        <ReadyBadge {caseId} {noteId} {title} {doc} {editor} onexport={openInAzimut} ongo={jump} />
        <span class="spacer"></span>
        <LookControl {look} onchange={pickLook} {entities} disabled={!look} text={doc?.text ?? ''} />
        <ViewModes {page} inPlace onchange={setPage} />
        <button type="button" class="btn btn-ghost btn-sm add" title="Add from the tab in front, or cite a source" aria-haspopup="menu"
          aria-label="Add" aria-expanded={Boolean(adding)} onclick={(event) => openAdding(event.currentTarget)}>
          <Icon name="plus" size={14} /><span>Add</span></button>
        <button type="button" class="btn btn-ghost btn-sm open" title="Open this note in Azimut, in a tab: Export, Editions, What changed"
          aria-label="Open in Azimut" onclick={openInAzimut}>
          <Icon name="external" size={14} /><span>Open in Azimut</span></button>
      </div>
    </header>
    <NotePages {page} {caseId} {noteId} {title} {doc} {entities} {look} onjump={jump}>
      {#key doc}
        <NoteEditor {doc} {caseId} {entities} compact tools={false} onopen={openSource} onnote={pick} oncover={coverWritten}
          oninfographic={openBuilder} onready={(handle) => (editor = handle)} onarrive={toWrite}
          placeholder="Write as you read. Type @ to cite, / for more." />
      {/key}
    </NotePages>
    {#if builder && editor && doc.loaded}
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div class="panel-sheet" bind:this={sheet} onkeydown={sheetKey}>
        {#key builder.opened}
          <InfographicBuilder {caseId} {noteId} text={doc.text} {editor} from={builder.from} panel={builder.panel}
            back="Back to the note" preview tools={false} bar={builderBar} onclose={() => (builder = null)} />
        {/key}
      </div>
    {/if}
  {:else if started}
    <p class="none"><Icon name="note" size={28} />
      <span>Open a case in Azimut, or pick one in the extension's map panel, then open the note again.</span></p>
  {/if}
</div>

{#if picking}
  <NotePicker {caseId} anchor={picking} current={noteId} onpick={pick} onclose={() => (picking = null)} />
{/if}

{#if casing}
  <CasePicker anchor={casing} current={caseId} onpick={pickCase} onclose={() => (casing = null)} />
{/if}

{#if adding}
  <FloatingMenu anchor={adding} width={260} align="end" label="Add to this note" onclose={closeAdding}>
    {#if tab === null}
      <p class="fm-note" role="status">Reading the tab…</p>
    {:else if tab.access === 'open'}
      <div class="fm-head">From this tab{host ? ` · ${host}` : ''}</div>
      {#if isMap}
        <button type="button" class="fm-item" role="menuitem" title="Capture this map as a picture: draw its area on the page" onclick={() => fromTab('capture')}>
          <Icon name="camera" size={13} /><span class="fm-grow">This map<small>Draw the area to capture</small></span></button>
      {/if}
      <button type="button" class="fm-item" role="menuitem" title={tab.post ? 'Cite this post in the note' : 'Cite this page in the note'} onclick={() => fromTab('cite')}>
        <Icon name="link" size={13} /><span class="fm-grow">{tab.post ? 'This post' : 'This page'}<small>{host}</small></span></button>
      <button type="button" class="fm-item" role="menuitem" disabled={!tab.selection}
        title={tab.selection ? 'Quote the words selected, linked to the passage' : 'Select words on the page to quote them'} onclick={() => fromTab('quote')}>
        <Icon name="quote" size={13} /><span class="fm-grow">The passage selected<small>{tab.selection ? quotePreview(tab.selection) : 'Select words on the page to quote them'}</small></span></button>
    {:else if tab.access === 'closed'}
      <div class="fm-head">From this tab</div>
      <button type="button" class="fm-item" role="menuitem" title="Asked once: Azimut reads a page only when you add from it" onclick={() => fromTab('allow')}>
        <Icon name="unlock" size={13} /><span class="fm-grow">Allow Azimut on this tab…<small>Asked once: Azimut reads a page only when you add from it</small></span></button>
    {:else}
      <p class="fm-note">Nothing to add from this tab</p>
    {/if}
    <div class="fm-sep" role="separator"></div>
    <button type="button" class="fm-item" role="menuitem" title="Cite a web page or a post, found in the case or kept" onclick={askSource}>
      <Icon name="link" size={13} /><span class="fm-grow">A source…</span></button>
  </FloatingMenu>
{/if}

{#if sourcing}
  <AddSource {caseId} anchor={sourcing} onpick={addSource} onclose={() => (sourcing = null)} />
{/if}

{#snippet builderBar()}
  <button type="button" class="btn btn-ghost btn-sm" title="Undo the last change to the note (Ctrl+Z)" aria-label="Undo" disabled={!canUndo}
    onclick={() => editor?.undo()}><Icon name="undo" size={14} /></button>
  <NoteSaved {doc} />
{/snippet}

<Toasts />

<style>
  .note-panel {
    position: relative; height: 100%; display: flex; flex-direction: column; min-height: 0; background: var(--bg-1); container-type: inline-size;
  }
  .note-panel[hidden] { display: none; }
  /* the builder over the whole panel, its bar in place of the panel's */
  .panel-sheet {
    position: absolute; inset: 0; z-index: 20; display: flex; flex-direction: column; min-height: 0; background: var(--bg-1);
    box-shadow: -8px 0 24px rgba(0, 0, 0, .25); animation: sheet-in 200ms var(--ease);
  }
  @keyframes sheet-in { from { transform: translateX(100%); } }
  @media (prefers-reduced-motion: reduce) { .panel-sheet { animation: none; } }
  .panel-sheet > :global(.ib) { flex: 1; border-left: none; }
  .panel-bar {
    display: flex; align-items: center; gap: 4px 6px; min-height: 38px; padding: 4px 10px; border-bottom: 1px solid var(--border);
  }
  /* where the note is, then what can be done with it: one row, two in a narrow panel */
  .where { flex: 1 1 auto; display: flex; align-items: center; gap: 4px; min-width: 0; }
  .acts { flex: none; display: flex; align-items: center; gap: 4px; }
  .acts .spacer { display: none; }
  .case, .which {
    display: inline-flex; align-items: center; min-width: 0; padding: 4px 6px; border: none; border-radius: var(--r-sm);
    background: none; font: inherit; font-size: var(--fs-sm); cursor: pointer;
  }
  .case { flex: 0 1 auto; max-width: 40%; gap: 3px; color: var(--text-3); }
  .which { gap: 6px; color: var(--text-1); font-weight: 600; }
  .case span, .which span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .case :global(svg), .which :global(svg) { flex: none; }
  .case:hover, .which:hover { background: var(--bg-3); }
  .case:hover { color: var(--text-1); }
  .slash { flex: none; color: var(--text-3); }
  .add, .open { display: inline-flex; align-items: center; gap: 4px; flex: none; }
  /* short of room on one row: Open in Azimut is its arrow, the Ready badge its count, the Look its brush and word */
  @container (max-width: 1000px) { .open span, .panel-bar :global(.ready-badge:not(.clear) .ready-words) { display: none; } }
  @container (max-width: 900px) { .panel-bar :global(.look-open .current) { display: none; } }
  /* a narrow panel: the case and the note on their own row, the actions under them */
  @container (max-width: 560px) {
    .panel-bar { flex-wrap: wrap; padding-bottom: 5px; }
    .where, .acts { flex: 1 1 100%; }
    .acts .spacer { display: block; flex: 1; }
  }
  @container (min-width: 381px) and (max-width: 560px) { .panel-bar :global(.ready-badge:not(.clear) .ready-words) { display: inline; } }
  @container (max-width: 380px) { .add span { display: none; } }
  @container (max-width: 340px) { .panel-bar { padding-left: 6px; padding-right: 6px; } .panel-bar :global(.look-open .word) { display: none; } }
  /* two lines to an item of the tab's part: what it does, then what it holds */
  .fm-grow small { display: block; margin-top: 1px; color: var(--text-3); font-size: 11px; line-height: 1.3; white-space: normal; overflow-wrap: anywhere; }
  .none {
    display: flex; flex-direction: column; align-items: center; justify-content: center; gap: 10px; height: 100%; margin: 0;
    padding: 0 28px; color: var(--text-3); text-align: center; line-height: 1.5;
  }
</style>
