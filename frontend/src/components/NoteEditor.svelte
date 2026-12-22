<script>
  /**
   * One note, written in place (`lib/notes/liveMarkdown.js`), on the shared copy
   * of it (`lib/notes/noteDoc.svelte.js`). The Notebook shows it wide, the panel
   * beside the tools `compact`.
   *
   * `where` names the editor to `lib/notes/noteDock.svelte.js`, so "Cite in note"
   * from Details lands at this cursor while it is the one being written in.
   *
   * A note can include another as a chapter (`/` Include a note); `notes` are the
   * case's notes as the home lists them, which a chapter is drawn from. A
   * `template` is written with guidance lines of its own and no chapters.
   *
   * Without `tools` around it (the note in the extension's panel), a picture offers
   * no Open in… and a coordinate no way to the map, since there is none to open.
   *
   * `/` › Cover page writes the first page at the top and turns Look › Cover to
   * Your own page: through `oncover` where a Look is shown, else here, beside the
   * note. The picture picker offers the app's logo, the analyst's and their
   * signature beside the case's pictures (`lib/notes/reportParts.js`).
   *
   * The page is shown drawn or as the raw Markdown, one choice for every editor of
   * the browser (`lib/notes/noteMode.svelte.js`): a toggle ends the toolbar, and
   * Ctrl+Shift+M switches it from anywhere in the editor.
   *
   * The selection bubble's Link field asks the case what it holds at an address
   * (`lookup`, nothing fetched) and can file the page as a bookmark (`bookmark`), the
   * same two calls a pasted link makes. The citation card, on a chip or a written link,
   * reads the same lookup and the item a chip cites (`source`). The toolbar's + opens
   * the insert menu.
   *
   * `/` › Interactive map asks what a map shows (`NoteMapPicker.svelte`) and puts it at
   * the cursor the way a tool's put lands, Undo included (`lib/notes/mapPut.js`).
   *
   * `/` › Post from X or Bluesky asks for a link or a post the case holds
   * (`NotePostPicker.svelte`) and puts its block at the cursor (`editor/postBlock.js`).
   *
   * A table is a grid (`lib/notes/editor/tableGrid.js`): `/` › Table asks its size or
   * reads a file, a pasted spreadsheet becomes one, and while a cell is picked a
   * tool's picture lands in it. An empty picture cell whose row names a video and a
   * time opens Inspect there, the note beside it, so the frame's Put in comes back.
   */
  import { onDestroy, onMount, untrack } from 'svelte';
  import { Compartment, EditorState, Transaction } from '@codemirror/state';
  import { EditorView } from '@codemirror/view';
  import { redo, undo, undoDepth } from '@codemirror/commands';
  import { api } from '../lib/api.js';
  import { toast, reloadCase, prefs, uiState } from '../lib/state.svelte.js';
  import { foldText } from '../lib/textFold.js';
  import { mediaReference, entityReference, remoteImageUrls } from '../lib/markdown.js';
  import { createBookmark, describeBookmark } from '../lib/bookmarks.js';
  import { openerFor } from '../lib/notes/openers.js';
  import '../lib/notes/openersLoaded.js';
  import { canStateSourceOf, lookupSource, sourceItem, statePostedOf, stateSourceOf } from '../lib/notes/sources.js';
  import { gotoPoint } from '../lib/navigate.js';
  import { droppedMedia, carriesMedia } from '../lib/drag.js';
  import { CALLOUTS, calloutMarkdown } from '../lib/notes/callouts.js';
  import { CHART_STARTER, DIAGRAM_STARTER, SLASH_COMMANDS, slashInsert, uploadedImage } from '../lib/notes/syntax.js';
  import { BUILT_IN_PICTURES, builtInLine } from '../lib/notes/reportParts.js';
  import { ownCover, readLook, writeLook } from '../lib/notes/look.js';
  import { noteMode } from '../lib/notes/noteMode.svelte.js';
  import { differing, editNote, takeBack } from '../lib/notes/noteDoc.svelte.js';
  import { offerWriter, openInDock } from '../lib/notes/noteDock.svelte.js';
  import {
    captionAt, heldRange, holdCell, holdRange, insertAtCursor, insertCover, insertInclude, jumpToLine, noteExtensions, openTablePicker, startChart,
    startDiagram,
    placeInCell, placeText, releaseCell, releaseRange, resizePicture, setLinePrefix, setNoteCase, setNoteMode, takeBackRange,
    toggleWrap,
  } from '../lib/notes/liveMarkdown.js';
  import { holdSeek } from '../tools/inspect/handoff.js';
  import { startCompletion } from '@codemirror/autocomplete';
  import { mapOffer } from '../lib/notes/mapPut.js';
  import { EMPTY_INFOGRAPHIC } from '../lib/notes/editor/infographicText.js';
  import { replaceBlock } from '../lib/notes/editor/infographicBlock.js';
  import { followSource, heldBack } from '../lib/notes/editor/follow.js';
  import { panelGrid } from '../lib/notes/editor/panelRows.js';
  import { starterFor } from '../lib/notes/editor/infographicPanels.js';
  import { putInNote } from '../lib/notes/putInNote.svelte.js';
  import NoteMapPicker from './NoteMapPicker.svelte';
  import NotePostPicker from './NotePostPicker.svelte';
  import { readPosts } from '../lib/notes/postCards.js';
  import { keepRead } from '../lib/notes/editor/postBlock.js';
  import { postBlockText } from '../lib/notes/editor/postText.js';
  import DataPicker from './DataPicker.svelte';
  import SheetMapDialog from './SheetMapDialog.svelte';
  import Icon from './Icon.svelte';
  import FloatingMenu from './FloatingMenu.svelte';
  import Modal from './Modal.svelte';
  import SearchInput from './SearchInput.svelte';
  import { openInsertMenu } from '../lib/notes/liveMarkdown.js';
  import { findIn } from '../lib/notes/find.js';

  let {
    doc,
    caseId,
    entities = [],
    redirects = {},
    compact = false,
    where = '',
    placeholder = 'Write here. Type @ to cite something from the case.',
    onopen = () => {},
    onready = () => {},
    /** Who keeps the text, when it is not a note (a template being edited from Settings). */
    onchange = null,
    /** The case's notes, as `notes/index` lists them: what a chapter shows and what Include offers. */
    notes = [],
    /** Open a note by its id (`case` for the case notes), from a chapter's Open. */
    onnote = null,
    template = false,
    /** Whether the app's tools are around the note, to open what it cites in. */
    tools = true,
    /** Called just before text from outside lands (a put, a citation, text that waited), so a surface showing its pages shows the text. */
    onarrive = () => {},
    /** Turn Look › Cover to Your own page, once `/` › Cover page wrote one; null to have the editor write the look itself. */
    oncover = null,
    /** Told the stretch selected, `{ from, to }` in the editor's offsets, or null once nothing is (the Notebook's To Post). */
    onselect = null,
    /** Open the infographic builder beside the note: `{ from, panel }`, the block's offset and the panel pressed (or null). */
    oninfographic = null,
  } = $props();

  let host = $state(null);
  let view = null;
  const editable = new Compartment();
  let calloutAnchor = $state(null);
  let pictureOpen = $state(false);
  let pictureQuery = $state('');
  let picker = $state(null);
  let uploading = $state(false);
  let including = $state(false);
  let mapping = $state(false);
  /** Whether `/` › Post from X or Bluesky is asking which post. */
  let posting = $state(false);
  /** The source picker a figure asked for: `{ anchor, current, onpick }` and the note as it was then, or null. */
  let dataPick = $state(null);
  /** A map card asking for a layer made from a sheet: `{ onmade, onupdated }`. */
  let sheetMapping = $state(null);
  let includeQuery = $state('');
  let fetchedNotes = $state(null);

  /** Whether this editor was written in since it opened: a put lands at its cursor then, at the end else. */
  let wrote = false;
  const readOnly = $derived(Boolean(doc?.elsewhere) || !doc?.loaded || Boolean(doc?.error));
  const remote = $derived(doc?.loaded ? remoteImageUrls(doc.text) : []);
  /** What the picture picker lists: the case's pictures, and its proofs, which print as one. */
  const PICTURE_TYPES = new Set(['media', 'capture', 'proof']);
  const pictures = $derived(entities
    .filter((entity) => PICTURE_TYPES.has(entity.type) && entity.attrs?.path)
    .filter((entity) => foldText(`${entity.label} ${entity.attrs?.folder ?? ''}`).includes(foldText(pictureQuery.trim())))
    .sort((a, b) => a.label.localeCompare(b.label))
    .slice(0, 80));
  /** Who signs, as Settings › Publishing keeps it: what `{name}` shows, and whether the logo and the signature are set. */
  const identity = $derived({
    name: prefs.reportName, role: prefs.reportRole, organisation: prefs.reportOrganisation,
    logo: prefs.logoSet, signature: prefs.signatureSet, rev: prefs.picturesRev,
  });
  const BUILT_IN_ICONS = { logo: 'brand', 'my-logo': 'image', 'my-signature': 'edit' };
  /** The three pictures of the app's, beside the case's, found by the same words. */
  const builtIns = $derived(BUILT_IN_PICTURES
    .filter((picture) => foldText(picture.label).includes(foldText(pictureQuery.trim())))
    .map((picture) => ({ ...picture, missing: Boolean(picture.setting) && !identity[picture.setting] })));

  // what Include offers: every note of the case but this one
  const ownId = $derived(doc?.noteId ?? 'case');
  const includable = $derived((notes.length ? notes : fetchedNotes ?? [])
    .filter((row) => row.id !== ownId)
    .filter((row) => foldText(`${row.title} ${row.folder ?? ''}`).includes(foldText(includeQuery.trim()))));

  const handlers = {
    change: (text) => {
      if (onchange) onchange(text);
      else if (doc) editNote(doc, text);
    },
    open: (entity) => onopen(entity),
    note: (id) => {
      if (onnote) onnote(id);
      else {
        const entity = entities.find((item) => item.id === id);
        if (entity) onopen(entity);
      }
    },
    include: () => openIncludes(),
    get point() { return tools ? gotoPoint : null; },
    picture: () => { pictureOpen = true; },
    map: () => { if (caseId && !template) mapping = true; },
    post: () => { if (caseId && !template) posting = true; },
    cover: () => writeCover(),
    upload: () => picker?.click(),
    image: (file) => upload(file),
    url: (url, from, to) => offerBookmark(url, from, to),
    // the Link field and the citation card ask the case what it holds at an address, and can file one as a bookmark; nothing is fetched
    get lookup() { return template || !caseId ? null : (url, words) => lookupSource(caseId, url, { words, note: ownId }); },
    get bookmark() { return template || !caseId ? null : (url, title, facts) => fileBookmark(url, title, facts); },
    // who put a bookmarked post up and when, for an address that names neither
    get describe() { return template || !caseId ? null : (id, facts) => describeFiled(id, facts); },
    // what the case knows of the item a chip cites, for the citation card
    get source() { return template || !caseId ? null : (id) => sourceItem(caseId, id, { note: ownId }); },
    media: (event, at) => dropMedia(event, at),
    opener: (entity) => (template || !tools ? null : openerFor(entity)),
    /** Whether a record cited opens in the case: not without the app's tools around the note, where a citation card offers its page alone. */
    get inCase() { return tools; },
    sourceable: (entity) => (template || !caseId ? false : canStateSourceOf(caseId, entity)),
    stateSource: (entity, url) => stateSourceOf(caseId, entity, url),
    get statePosted() { return template || !caseId ? null : (entity, url) => statePostedOf(caseId, entity, url); },
    table: () => newTable(),
    chart: () => newChart(),
    diagram: () => newDiagram(),
    /** The note being written, which a chart is drawn in the look of and whose tables its rows are copied from. */
    get noteId() { return template || !doc ? '' : (doc.noteId ?? 'case'); },
    get infographic() { return oninfographic && !template && caseId ? (at) => oninfographic(at) : null; },
    /** A figure's *Change…*: the source picker under its press (`components/DataPicker.svelte`). */
    get pickData() { return template || !caseId || readOnly ? null : (request) => { dataPick = { ...request, noteText: view?.state.doc.toString() ?? '' }; }; },
    /** A map card's Layers › From a sheet…: the sheet dialog over the note (`components/SheetMapDialog.svelte`). */
    get sheetMap() { return template || !caseId || readOnly ? null : (request) => { sheetMapping = request; }; },
    /** `/` › Infographic: a starter made of the note's own tables and maps, then the builder on it. */
    newInfographic: () => newInfographic(),
    tableToast: (message, actions = [], kind = 'info') => toast(message, kind, actions.length ? 8000 : 4000, actions.length ? actions : null),
    /** The note a picked cell belongs to, shared by every editor showing it. */
    get noteKey() { return noteKey(); },
    get cutFrame() { return template || !tools || !caseId ? null : cutFrame; },
  };

  function noteKey() {
    return template || !caseId || !doc ? null : `${caseId}:${doc.noteId ?? 'case'}`;
  }

  /** `/` › Table: its size asked on the drawn page; the raw Markdown gets the two columns it always had. */
  function newTable() {
    if (!view || readOnly) return;
    if (noteMode.mode !== 'markdown') {
      openTablePicker(view);
      return;
    }
    const head = view.state.selection.main.head;
    const line = view.state.doc.lineAt(head);
    const command = SLASH_COMMANDS.find((item) => item.id === 'table');
    const made = slashInsert({ ...command, action: undefined }, { before: line.text.slice(0, head - line.from) });
    view.dispatch({ changes: { from: head, insert: made.text }, selection: { anchor: head + made.cursor }, userEvent: 'input.complete' });
  }

  /** `/` › Chart: a table picked by its picture on the drawn page; the raw Markdown gets the block to fill. */
  function newChart() {
    if (!view || readOnly) return;
    if (noteMode.mode !== 'markdown') {
      startChart(view);
      return;
    }
    const head = view.state.selection.main.head;
    const line = view.state.doc.lineAt(head);
    const made = slashInsert({ block: CHART_STARTER }, { before: line.text.slice(0, head - line.from) });
    view.dispatch({ changes: { from: head, insert: made.text }, selection: { anchor: head + made.cursor }, userEvent: 'input.complete' });
  }

  /** `/` › Diagram: the gallery of kinds on the drawn page, each a form to fill; the raw Markdown gets Mermaid to edit. */
  function newDiagram() {
    if (!view || readOnly) return;
    if (noteMode.mode !== 'markdown') {
      startDiagram(view);
      return;
    }
    const head = view.state.selection.main.head;
    const line = view.state.doc.lineAt(head);
    const made = slashInsert({ block: DIAGRAM_STARTER }, { before: line.text.slice(0, head - line.from) });
    view.dispatch({ changes: { from: head, insert: made.text }, selection: { anchor: head + made.cursor }, userEvent: 'input.complete' });
  }

  /**
   * `/` › Infographic: with tables in the note, a starter page of its key figures, its main
   * chart, a donut and its map, each made from the note's own rows by the chart's kind picker
   * (`editor/infographicPanels.js`); else an empty page saying how to fill it. Never numbers
   * the note does not hold.
   */
  async function newInfographic() {
    if (!view || readOnly) return;
    const at = view.state.selection.main.head;
    let text = EMPTY_INFOGRAPHIC;
    if (caseId && !template) {
      try {
        const noteId = doc?.noteId && doc.noteId !== 'case' ? doc.noteId : '';
        text = await starterFor({ caseId, noteId, text: view.state.doc.toString() });
      } catch {
        // the empty page, its guidance saying how to fill it
      }
    }
    if (!view || readOnly) return;
    view.dispatch({ selection: { anchor: Math.min(at, view.state.doc.length) } });
    insertAtCursor(view, text, { block: true });
    if (oninfographic) oninfographic({ from: Math.min(at, view.state.doc.length), panel: null });
  }

  /** An empty picture cell's Cut a frame: Inspect at the row's time, this note beside it for the frame's Put in. */
  function cutFrame({ entity, time }) {
    const path = entity?.attrs?.path;
    if (!path || !caseId) return;
    if (where !== 'dock') openInDock(caseId, doc?.noteId ?? null);
    holdSeek(path, time);
    uiState.inspectPath = path;
    uiState.tool = 'inspect';
  }

  onMount(() => {
    view = new EditorView({
      parent: host,
      state: EditorState.create({
        doc: doc?.text ?? '',
        extensions: [
          noteExtensions({ handlers, placeholder, readOnly, editable, template, mode: noteMode.mode }),
          EditorView.updateListener.of(selected),
          // the column words are written in, which the guide's films frame (`lib/guide.js`)
          EditorView.contentAttributes.of({ 'data-guide': 'notebook.text' }),
        ],
      }),
    });
    view.dispatch({ effects: setNoteCase.of({ caseId, noteId: doc?.noteId ?? null, entities, redirects, notes, identity }) });
    view.contentDOM.addEventListener('focus', () => { wrote = true; });
    onready(api_);
  });
  onDestroy(() => {
    view?.destroy();
    view = null;
  });

  /** The stretch selected, said only when it changed: a cursor that moves selects nothing. */
  let selection = null;
  function selected(update) {
    if (!onselect || (!update.selectionSet && !update.docChanged)) return;
    const { from, to } = update.state.selection.main;
    const now = from === to ? null : { from, to };
    if (now?.from === selection?.from && now?.to === selection?.to) return;
    selection = now;
    onselect(now);
  }

  // The text changed outside this editor: read from disk, ticked from the To-do, appended,
  // or typed in the other editor showing the same note. Only the stretch that differs is
  // replaced, so the cursor and the drawing stay where they were. It never enters this
  // editor's history: Undo takes back what was typed here, and an Undo that took back the
  // note's own loading would empty it, and the empty note would be saved.
  $effect(() => {
    const text = doc?.text ?? '';
    if (!view || !doc?.loaded) return;
    untrack(() => {
      const change = differing(view.state.doc.toString(), text);
      if (change) view.dispatch({ changes: change, annotations: Transaction.addToHistory.of(false) });
    });
  });
  $effect(() => {
    const info = { caseId, noteId: doc?.noteId ?? null, entities, redirects, notes, identity };
    if (view) view.dispatch({ effects: setNoteCase.of(info) });
  });
  $effect(() => {
    const locked = readOnly;
    if (view) view.dispatch({ effects: editable.reconfigure([EditorState.readOnly.of(locked), EditorView.editable.of(!locked)]) });
  });
  // drawn or raw Markdown: switched in place, the text, the cursor and the history stay
  $effect(() => {
    const mode = noteMode.mode;
    if (view) setNoteMode(view, mode);
  });

  /** Ctrl+Shift+M switches the page, from the note or from its toolbar. */
  function modeKey(event) {
    if (!(event.ctrlKey || event.metaKey) || !event.shiftKey || event.altKey || event.key.toLowerCase() !== 'm') return;
    event.preventDefault();
    noteMode.toggle();
  }
  $effect(() => {
    if (!where || !doc) return;
    return offerWriter(where, (text) => arrive(text));
  });

  /** What the Notebook and the panel drive this editor with. */
  const api_ = {
    insert: (text, options) => arrive(text, options),
    jump: (line, options) => view && jumpToLine(view, line, options),
    /** Every place the words stand in the note, accents and case aside (`lib/notes/find.js`): Ctrl+F. */
    findAll: (words) => (view ? findIn(view.state.doc.toString(), words) : []),
    /** A stretch selected and brought to the middle of the view, as a search shows what it found. */
    reveal: (from, to) => {
      if (!view) return;
      const end = view.state.doc.length;
      view.dispatch({ selection: { anchor: Math.min(from, end), head: Math.min(to, end) }, effects: EditorView.scrollIntoView(Math.min(from, end), { y: 'center' }) });
    },
    /** The line at the top of what shows, counted from 0, `below` pixels down: where Read opens the page. */
    topLine: (below = 0) => {
      if (!view) return 0;
      const block = view.lineBlockAtHeight(Math.max(0, view.scrollDOM.scrollTop + below));
      return view.state.doc.lineAt(Math.min(block.from, view.state.doc.length)).number - 1;
    },
    /** Size, place or caption a picture from the Page pane: its line there, what it shows, `{ width }`, `{ align }` or `{ caption }`. */
    resize: (line, ref, changes) => Boolean(view && !readOnly && resizePicture(view, line, ref, changes)),
    focus: () => view?.focus(),
    // -- what a tool puts in the note (`lib/notes/putInNote.svelte.js`) --
    /** Whether the editor is still on screen. */
    alive: () => Boolean(view),
    /**
     * Hold where a put lands: the cell picked in a table for a picture, else the cursor when the
     * note was written in this visit, its end else. Null when it cannot be written.
     */
    spot: ({ picture = false } = {}) => {
      if (!view || readOnly) return null;
      const cell = picture ? holdCell(view, noteKey()) : null;
      return cell ?? holdRange(view, wrote ? view.state.selection.main.head : view.state.doc.length);
    },
    release: (spot) => view && (typeof spot === 'object' && spot ? releaseCell(view, spot) : releaseRange(view, spot)),
    /** Put `text` where `spot` now is, light it, and answer what landed for Undo. */
    place: (spot, text, options) => {
      if (!view || readOnly) return null;
      onarrive();
      if (!view) return null;
      if (typeof spot === 'object' && spot) return placeInCell(view, spot, text, noteKey(), options);
      const held = heldRange(view, spot);
      releaseRange(view, spot);
      return held ? placeText(view, held.from, text, options) : null;
    },
    /** Open the caption of the picture that just landed; a picture in a table's cell has none. */
    caption: (landed, options) => {
      if (landed?.cell) return Promise.resolve(false);
      const held = view && landed ? heldRange(view, landed.id) : null;
      return held ? captionAt(view, held.from + (landed.text.length - landed.text.replace(/^\n+/, '').length), options) : Promise.resolve(false);
    },
    takeBack: (landed) => Boolean(view && takeBackRange(view, landed)),
    /** The note as the editor holds it now. */
    text: () => view?.state.doc.toString() ?? '',
    /**
     * Replace `from`–`to` with `insert` as one change, its own Undo step, when that stretch
     * still reads `expected`: the infographic builder's edits. Answers whether it landed.
     */
    replace: (from, to, insert, expected) => Boolean(view && !readOnly && replaceBlock(view, from, to, insert, expected)),
    /** Take back the last change, or make it again, as Ctrl+Z and Ctrl+Shift+Z in the note would: the builder over the note in the extension's panel. */
    undo: () => Boolean(view && !readOnly && undo(view)),
    redo: () => Boolean(view && !readOnly && redo(view)),
    /** Whether there is a change to take back. */
    canUndo: () => Boolean(view && !readOnly && undoDepth(view.state) > 0),
    /** The editor's theme classes, for a block's card drawn outside it: an infographic's map panel in the builder. */
    themeClasses: () => view?.themeClasses ?? '',
    /** A panel's rows of an infographic as a grid in the builder, written through the note (`editor/panelRows.js`). */
    panelGrid: (box, options) => (view ? panelGrid(view, box, options) : null),
    /** Every copy of a source's rows in the note brought up to `rows`, one step Undo takes back (`editor/follow.js`). */
    follow: (origin, rows) => Boolean(view && !readOnly && followSource(view, origin, rows)),
    /** Whether Undo kept an older copy of that source than `rows`. */
    heldBack: (origin, rows) => Boolean(view && heldBack(view, origin, rows)),
    /** *From a sheet…* for a map outside the note's own blocks (an infographic's map panel), null when the note cannot. */
    get sheetMap() { return handlers.sheetMap; },
    /** Write the cover page at the top, unless there is one: Look › Cover was turned to Your own page. */
    cover: () => Boolean(view && !readOnly && insertCover(view, { focus: false })),
  };

  /** The map asked for, put at the cursor as a tool's put lands there. */
  function putMap(request) {
    mapping = false;
    if (!view || readOnly) return;
    void putInNote(mapOffer({ caseId, request }), { target: { caseId, noteId: doc?.noteId ?? null, title: '', editor: api_ } });
  }

  /**
   * `/` › Post from X or Bluesky: the block goes in at once. Posts the case keeps are drawn;
   * pasted links are read now, on this press, and named by their kept posts once read.
   */
  async function putPosts({ ids = [], links = [] }) {
    posting = false;
    if (!view || readOnly) return;
    insertAtCursor(view, postBlockText({ ids, links }), { block: true });
    if (!links.length) return;
    const results = await readPosts({ caseId, links });
    if (view) keepRead(view, results);
  }

  /** `/` › Cover page: the page at the top, and the look that prints it alone on page 1. */
  async function writeCover() {
    if (!view || readOnly) return;
    insertCover(view);
    if (oncover) { oncover(); return; }
    if (!caseId || !doc || template) return;
    try {
      const noteId = doc.noteId ?? null;
      await writeLook(caseId, noteId, ownCover(await readLook(caseId, noteId)));
    } catch (error) {
      toast(`Look not saved: ${error.message}`, 'warn');
    }
  }

  /** Text from outside the editor, at its cursor: the surface shows the text first. */
  function arrive(text, options) {
    if (!view || readOnly) return;
    onarrive();
    insert(text, options);
  }

  function insert(text, { block } = {}) {
    if (!view || readOnly) return;
    insertAtCursor(view, text, { block: block ?? text.startsWith('[[media:') });
  }

  function wrap(mark) { if (view && !readOnly) toggleWrap(view, mark); }
  function prefix(value) { if (view && !readOnly) setLinePrefix(view, value); }
  function cite() {
    if (!view || readOnly) return;
    insertAtCursor(view, '@');
    // the space insertAtCursor adds after a chip has no place after a bare @
    const head = view.state.selection.main.head;
    if (view.state.sliceDoc(head - 1, head) === ' ') view.dispatch({ changes: { from: head - 1, to: head }, selection: { anchor: head - 1 } });
    startCompletion(view);
  }
  function slash() {
    if (view && !readOnly) openInsertMenu(view);
  }
  function callout(kind) {
    calloutAnchor = null;
    prefix(`${calloutMarkdown(kind)}`);
  }

  /** The note picker. The Notebook hands its list over; the panel beside the tools asks for one. */
  function openIncludes() {
    includeQuery = '';
    including = true;
    if (!notes.length && caseId) {
      api.get(`/api/cases/${caseId}/notes/index`)
        .then((result) => { fetchedNotes = result.items ?? []; })
        .catch((error) => toast(`Could not list the notes: ${error.message}`, 'warn'));
    }
  }

  function pickInclude(row) {
    including = false;
    if (view && !readOnly) insertInclude(view, row.id);
  }

  function pickBuiltIn(picture) {
    pictureOpen = false;
    pictureQuery = '';
    insert(builtInLine(picture.id), { block: true });
  }

  function pickPicture(entity) {
    pictureOpen = false;
    pictureQuery = '';
    insert(entity.attrs?.kind === 'video' ? entityReference(entity) : mediaReference(entity), { block: entity.attrs?.kind !== 'video' });
  }

  async function upload(file) {
    if (!file || !file.type?.startsWith('image/') || uploading) return;
    uploading = true;
    try {
      const form = new FormData();
      form.append('file', file, file.name || 'pasted-image.png');
      const result = await api.post(`/api/cases/${caseId}/media/upload`, form);
      await reloadCase();
      insert(uploadedImage(caseId, result.item, result.entity), { block: true });
      toast(result.duplicate ? 'Image linked from case media' : 'Image added to case media', 'ok', 1800);
    } catch (error) {
      toast(`Image not added: ${error.message}`, 'danger');
    } finally {
      uploading = false;
    }
  }

  function chosenFile(event) {
    const file = event.currentTarget.files?.[0];
    event.currentTarget.value = '';
    if (file) upload(file);
  }

  /**
   * A pasted link, looked up in the case: an item already filed for it is offered to
   * cite in its place, else a bookmark named from the address. Nothing is fetched.
   */
  async function offerBookmark(url, from, to) {
    let answer = null;
    try {
      answer = await lookupSource(caseId, url);
    } catch { /* named from its address below, as before the case could be asked */ }
    const swap = (entity) => {
      if (view && view.state.sliceDoc(from, to) === url) {
        view.dispatch({ changes: { from, to, insert: entityReference(entity) } });
      } else insert(entityReference(entity));
    };
    const [found] = answer?.found ?? [];
    if (found) {
      toast(`Already in the case as “${found.label}”`, 'info', 6000, { label: 'Cite it', onClick: () => swap(found) });
      return;
    }
    toast('Link pasted', 'info', 6000, {
      label: 'Bookmark it',
      onClick: async () => {
        const entity = await fileBookmark(url, answer?.title);
        if (entity) swap(entity);
      },
    });
  }

  /** A page filed as a bookmark of the case, named from what the case read off its address, else its host and path. Nothing is fetched. */
  async function fileBookmark(url, title = '', facts = {}) {
    let name = title || url;
    if (!title) {
      try {
        const parsed = new URL(url);
        name = `${parsed.hostname.replace(/^www\./, '')}${parsed.pathname === '/' ? '' : parsed.pathname}`.slice(0, 120);
      } catch { /* the address itself */ }
    }
    try {
      const entity = await createBookmark(caseId, { title: name, url, ...facts });
      await reloadCase();
      toast(`Bookmark “${name}” filed`, 'ok', 2200);
      return entity;
    } catch (error) {
      toast(error.message, 'danger');
      return null;
    }
  }

  /** Who put a bookmarked post up and when, written on its bookmark from the Link field. */
  async function describeFiled(id, facts) {
    try {
      const entity = await describeBookmark(caseId, id, facts);
      await reloadCase();
      toast('Saved on the bookmark', 'ok', 2200);
      return entity;
    } catch (error) {
      toast(error.message, 'danger');
      return null;
    }
  }

  /** Files dragged from the media library land as pictures where they are dropped. */
  function dropMedia(event, at) {
    if (!carriesMedia(event)) return false;
    const dropped = droppedMedia(event);
    const byPath = new Map(entities.filter((entity) => entity.attrs?.path).map((entity) => [entity.attrs.path, entity]));
    const found = dropped.map((item) => byPath.get(item.attrs.path)).filter(Boolean);
    if (!found.length || !view) return false;
    view.dispatch({ selection: { anchor: at } });
    for (const entity of found) insert(entity.attrs?.kind === 'video' ? entityReference(entity) : mediaReference(entity), { block: true });
    return true;
  }
</script>

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div class="note-editor" class:compact onkeydown={modeKey}>
  <div class="toolbar" role="toolbar" aria-label="Formatting" data-guide="notebook.toolbar">
    <button type="button" class="tb" title="Heading" aria-label="Heading" disabled={readOnly} onclick={() => prefix('## ')}>H</button>
    <button type="button" class="tb strong" title="Bold (Ctrl+B)" aria-label="Bold" disabled={readOnly} onclick={() => wrap('**')}>B</button>
    <button type="button" class="tb em" title="Italic (Ctrl+I)" aria-label="Italic" disabled={readOnly} onclick={() => wrap('*')}>I</button>
    <span class="rule" role="presentation"></span>
    <button type="button" class="tb" title="Bulleted list" aria-label="Bulleted list" disabled={readOnly} onclick={() => prefix('- ')}><Icon name="list" size={14} /></button>
    <button type="button" class="tb" title="Numbered list" aria-label="Numbered list" disabled={readOnly} onclick={() => prefix('1. ')}><Icon name="numbered" size={14} /></button>
    <button type="button" class="tb" title="To-do" aria-label="To-do" disabled={readOnly} onclick={() => prefix('- [ ] ')}><Icon name="check" size={14} /></button>
    <button type="button" class="tb" title="Callout: confirmed, unverified, lead…" aria-label="Callout" aria-haspopup="menu"
      disabled={readOnly} onclick={(event) => (calloutAnchor = calloutAnchor ? null : event.currentTarget)}><Icon name="quote" size={14} /></button>
    <span class="rule" role="presentation"></span>
    <button type="button" class="tb" title="Cite a case item (@)" aria-label="Cite a case item" disabled={readOnly} onclick={cite} data-guide="notebook.cite"><Icon name="at" size={14} /></button>
    <button type="button" class="tb" title="Put in a case picture" aria-label="Put in a case picture" class:on={pictureOpen} disabled={readOnly}
      data-guide="notebook.picture" onclick={() => (pictureOpen = !pictureOpen)}><Icon name="image" size={14} /></button>
    <button type="button" class="tb" title="Insert a heading, a picture, a table, a map… (/)" aria-label="Insert a block" disabled={readOnly} onclick={slash}><Icon name="plus" size={14} /></button>
    <span class="rule" role="presentation"></span>
    <div class="mode" role="radiogroup" aria-label="How the page is shown">
      <button type="button" class="tb" class:on={noteMode.mode === 'drawn'} role="radio" aria-checked={noteMode.mode === 'drawn'}
        title="Drawn, as it reads (Ctrl+Shift+M switches)" aria-label="Drawn" onclick={() => noteMode.set('drawn')}><Icon name="eye" size={14} /></button>
      <button type="button" class="tb code" class:on={noteMode.mode === 'markdown'} role="radio" aria-checked={noteMode.mode === 'markdown'}
        title="Markdown, the raw text (Ctrl+Shift+M switches)" aria-label="Markdown" onclick={() => noteMode.set('markdown')}>&lt;/&gt;</button>
    </div>
    {#if uploading}<span class="busy">Adding the image…</span>{/if}
    <input type="file" accept="image/*" hidden bind:this={picker} onchange={chosenFile} />
    {#if pictureOpen}
      <div class="picture-menu" role="dialog" aria-label="Case pictures">
        <!-- svelte-ignore a11y_autofocus -->
        <input class="input" bind:value={pictureQuery} placeholder="Find a picture…" autofocus
          onkeydown={(event) => { if (event.key === 'Escape') pictureOpen = false; }} />
        <div class="picture-list">
          {#each builtIns as picture (picture.id)}
            <button type="button" class="picture-row built-in" title={picture.missing ? picture.unset : 'From this computer, never a case file'}
              onclick={() => pickBuiltIn(picture)}>
              <Icon name={BUILT_IN_ICONS[picture.id]} size={13} /><span>{picture.label}</span>
              {#if picture.missing}<small>Not set</small>{/if}
            </button>
          {/each}
          {#if builtIns.length && pictures.length}<div class="picture-sep" role="presentation"></div>{/if}
          {#each pictures as entity (entity.id)}
            <button type="button" class="picture-row" data-guide={entity.type === 'proof' ? 'notebook.picture-proof' : undefined}
              onclick={() => pickPicture(entity)}>
              <Icon name={entity.attrs?.kind === 'video' ? 'video' : 'image'} size={13} /><span>{entity.label}</span>
              {#if entity.attrs?.folder}<small>{entity.attrs.folder}</small>{/if}
            </button>
          {/each}
          {#if !pictures.length && !builtIns.length}<p class="none">No matching picture.</p>{/if}
        </div>
        <button type="button" class="btn btn-ghost btn-sm" onclick={() => { pictureOpen = false; picker?.click(); }}>
          <Icon name="upload" size={13} /> From a file</button>
      </div>
    {/if}
  </div>

  {#if doc?.elsewhere}
    <div class="banner">
      <Icon name="external" size={13} /><span>Open in another tab, so it is read-only here.</span>
      <button type="button" class="btn btn-sm" onclick={() => takeBack(doc)}>Edit here</button>
    </div>
  {:else if doc?.error}
    <div class="banner warn"><Icon name="alert" size={13} /><span>Could not open this note: {doc.error}</span></div>
  {:else if remote.length}
    <div class="banner warn" title={remote.join('\n')}>
      <Icon name="alert" size={13} />
      <span>{remote.length === 1 ? 'An image here comes' : `${remote.length} images here come`} from the web, so its host is contacted each time the note opens.</span>
    </div>
  {/if}

  <div class="page" bind:this={host} data-guide="notebook.write"></div>
</div>

{#if including}
  <Modal title="Include a note" onclose={() => { including = false; view?.focus(); }} width="520px" align="top">
    <p class="include-said">It prints as a chapter, in this note's look.</p>
    <SearchInput bind:value={includeQuery} placeholder="Find a note…" width="100%" />
    <div class="include-list">
      {#each includable as row (row.id)}
        <button type="button" class="include-row" onclick={() => pickInclude(row)}>
          <span class="include-name"><Icon name="note" size={13} /> {row.title}{#if row.folder}<small>{row.folder}</small>{/if}</span>
          {#if row.excerpt}<span class="include-excerpt">{row.excerpt}</span>{/if}
        </button>
      {/each}
      {#if !includable.length}<p class="none">{fetchedNotes === null && !notes.length ? 'Reading the notes…' : 'No other note to include.'}</p>{/if}
    </div>
  </Modal>
{/if}

{#if mapping}
  <NoteMapPicker {caseId} onclose={() => { mapping = false; view?.focus(); }} onput={putMap} />
{/if}

{#if posting}
  <NotePostPicker {caseId} onclose={() => { posting = false; view?.focus(); }}
    onlinks={(links) => putPosts({ links })} onposts={(ids) => putPosts({ ids })} />
{/if}

{#if sheetMapping}
  <SheetMapDialog {caseId}
    onmade={(row) => { const asked = sheetMapping; sheetMapping = null; void reloadCase(); asked?.onmade?.(row); }}
    onupdated={(answer) => { const asked = sheetMapping; sheetMapping = null; void reloadCase(); asked?.onupdated?.(answer); }}
    onclose={() => { sheetMapping = null; view?.focus(); }} />
{/if}

{#if dataPick}
  <DataPicker {caseId} noteId={ownId} noteText={dataPick.noteText} anchor={dataPick.anchor} current={dataPick.current ?? ''} seed={dataPick.seed ?? null}
    own={Boolean(dataPick.own)}
    onpick={(choice) => { const asked = dataPick; dataPick = null; asked?.onpick?.(choice); }}
    onclose={() => { dataPick = null; }} />
{/if}

{#if calloutAnchor}
  <FloatingMenu anchor={calloutAnchor} width={300} label="Callouts" onclose={() => (calloutAnchor = null)}>
    {#each CALLOUTS as item (item.kind)}
      <button type="button" class="fm-item" onclick={() => callout(item.kind)}>
        <span class="swatch" style:background={item.colour}></span><span class="fm-grow">{item.label}</span><small>{item.hint}</small>
      </button>
    {/each}
  </FloatingMenu>
{/if}

<style>
  .note-editor { display: flex; flex-direction: column; min-height: 0; height: 100%; position: relative; }
  .toolbar {
    display: flex; align-items: center; gap: 2px; padding: 4px 10px; border-bottom: 1px solid var(--border);
    position: relative; flex-wrap: wrap; background: var(--bg-1);
  }
  .note-editor:not(.compact) .toolbar { justify-content: center; }
  .tb {
    min-width: 28px; height: 26px; border: 1px solid transparent; border-radius: var(--r-sm); background: none;
    color: var(--text-2); cursor: pointer; display: inline-flex; align-items: center; justify-content: center; font: inherit;
    font-size: var(--fs-sm);
  }
  .tb:hover:not(:disabled) { background: var(--bg-3); color: var(--text-1); }
  .tb.on { color: var(--accent); border-color: var(--border); }
  .tb:disabled { opacity: 0.4; cursor: default; }
  .tb.strong { font-weight: 700; }
  .tb.code { font-family: var(--font-mono); font-size: 11px; padding: 0 6px; }
  .mode { display: inline-flex; gap: 2px; }
  .tb.em { font-style: italic; font-family: var(--font-sans); }
  .rule { width: 1px; height: 16px; background: var(--border); margin: 0 4px; }
  .busy { margin-left: 8px; color: var(--text-3); font-size: var(--fs-xs); }
  .picture-menu {
    position: absolute; top: calc(100% + 4px); z-index: 30; width: min(340px, 90vw); left: 50%; transform: translateX(-50%);
    background: var(--bg-2); border: 1px solid var(--border-strong); border-radius: var(--r-lg); box-shadow: var(--shadow-2);
    padding: 8px; display: flex; flex-direction: column; gap: 6px;
  }
  .compact .picture-menu { left: 8px; transform: none; }
  .picture-list { max-height: 260px; overflow: auto; display: flex; flex-direction: column; }
  .picture-row {
    display: flex; align-items: center; gap: 8px; padding: 5px 6px; border: none; background: none; color: var(--text-1);
    text-align: left; cursor: pointer; border-radius: var(--r-sm); font: inherit; font-size: var(--fs-sm);
  }
  .picture-row:hover { background: var(--bg-3); }
  .picture-row span { flex: 1; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .picture-row small, .none { color: var(--text-3); font-size: var(--fs-xs); }
  .picture-sep { height: 1px; margin: 4px 2px; background: var(--border); flex: none; }
  /* the app's logo prints dark on the white page: on the dark theme the editor draws it light */
  :global(:root:not([data-theme='light']) .cm-block img.builtin-logo) { filter: invert(1) hue-rotate(180deg); }
  /* the analyst's logo and signature are of any colour, dark ink most often: drawn on the paper they print on */
  :global(:root:not([data-theme='light']) .cm-block img:is(.builtin-my-logo, .builtin-my-signature)) {
    background: #fff; padding: 6px; border-radius: 4px; box-sizing: border-box;
  }
  .banner {
    display: flex; align-items: center; gap: 8px; padding: 6px 14px; font-size: var(--fs-sm); color: var(--text-2);
    background: var(--info-soft); border-bottom: 1px solid var(--border);
  }
  .banner.warn { background: color-mix(in srgb, var(--warn) 12%, transparent); }
  .banner span { flex: 1; }
  .page { flex: 1; min-height: 0; overflow: hidden; }
  .page :global(.cm-editor) { height: 100%; }
  .compact .page { --note-pad: 14px 0 30vh; --note-gutter: 14px; --note-size: 14px; --note-width: none; }
  /* a narrow note has no margin for the +: the toolbar's + and / open the same menu */
  .compact .page :global(.cm-insert-plus) { display: none; }
  .swatch { width: 10px; height: 10px; border-radius: 2px; flex: none; }
  .include-said { margin: 0 0 10px; color: var(--text-3); font-size: var(--fs-xs); }
  .include-list { display: flex; flex-direction: column; gap: 2px; max-height: 340px; overflow: auto; margin-top: 8px; }
  .include-row {
    display: flex; flex-direction: column; gap: 2px; padding: 7px 8px; border: none; border-radius: var(--r-sm); background: none;
    color: var(--text-1); text-align: left; cursor: pointer; font: inherit; font-size: var(--fs-sm);
  }
  .include-row:hover, .include-row:focus-visible { background: var(--bg-3); }
  .include-name { display: inline-flex; align-items: center; gap: 6px; font-weight: 600; }
  .include-name small { font-weight: 400; margin-left: 4px; }
  .include-excerpt { color: var(--text-2); font-size: var(--fs-xs); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  small { color: var(--text-3); font-size: var(--fs-xs); }
</style>
