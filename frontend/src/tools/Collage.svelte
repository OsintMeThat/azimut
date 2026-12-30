<script>
  import { onDestroy, untrack } from 'svelte';
  import { api, detailLine } from '../lib/api.js';
  import { fileUrl } from '../lib/fileUrl.js';
  import { caseState, uiState, reloadCase, toast } from '../lib/state.svelte.js';
  import { sharedMedia } from '../lib/caseLists.js';
  import { workDone } from '../lib/supportAsk.svelte.js';
  import {
    uid, initialQuad, quadFromCropRect, exportFrame, collageVideo, mediaOrigin, sourceStem, timecode,
    COLLAGE_DEFAULT_SIZE, COLLAGE_MAX_DIM,
  } from '../lib/inspect.js';
  import { BRUSH_DEFAULT, recrop } from '../lib/excludeBrush.js';
  import { shortClock, spanLabel } from '../lib/scenes.js';
  import { collageSpec, collageSignature, missingPieces, isFiled } from '../lib/inspectWork.svelte.js';
  import { exportBend } from '../lib/straighten.js';
  import { frameDuration } from '../lib/inspectPlayer.js';
  import { nextName } from '../lib/naming.js';
  import { lookupEntity } from '../lib/catalog.js';
  import { offerPuts, withdrawNote } from '../lib/noteHere.svelte.js';
  import PutInNote from '../components/PutInNote.svelte';
  import { collageOffer } from './inspect/frameNote.js';
  import { workFolder } from '../lib/folders.js';
  import { createAutosave } from '../lib/autosave.svelte.js';
  import { createHistory } from '../lib/history.js';
  import { deletedToast } from '../lib/trash.js';
  import { renderCollageThumb } from '../lib/collageThumb.js';
  import { foldTerms, foldText } from '../lib/textFold.js';
  import { timeAgo } from '../lib/analysisViews.js';
  import Icon from '../components/Icon.svelte';
  import BackButton from '../components/BackButton.svelte';
  import Modal from '../components/Modal.svelte';
  import ConfirmDialog from '../components/ConfirmDialog.svelte';
  import SearchInput from '../components/SearchInput.svelte';
  import CollageCanvas from './inspect/CollageCanvas.svelte';
  import CollageMenu from './inspect/CollageMenu.svelte';
  import CollageToolbar from './inspect/CollageToolbar.svelte';
  import CollageScene from './inspect/CollageScene.svelte';
  import CollagePreview from './inspect/CollagePreview.svelte';
  import PiecePicker from './inspect/PiecePicker.svelte';
  import CollageVideoRail from './inspect/CollageVideoRail.svelte';
  import PieceCropModal from './inspect/PieceCropModal.svelte';
  import SaveToCase from './inspect/SaveToCase.svelte';
  import NoCase from '../components/NoCase.svelte';
  import { shortcut } from '../lib/keys.js';

  // A collage lays out pieces from any number of files on one canvas: frames of a video
  // played in the rail under the canvas, or images already in the case. It is a document
  // of its own, saved as it is made (engine/inspectwork.py), and the picture it exports is media.

  let mediaList = $state([]);
  let collages = $state([]);
  let filters = $state([]);
  let loadedFor = $state(null);
  let listOpen = $state(false);
  let deleting = $state(null); // the collage row a delete is being confirmed for
  let exporting = $state(false);
  let exportFolder = $state('');
  let selectedIds = $state([]);
  let cropPieceNode = $state(null);
  let opening = $state(false);
  let query = $state('');

  // The list, narrowed by the search box: every word has to be in the name.
  const shownCollages = $derived.by(() => {
    const terms = foldTerms(query);
    if (!terms.length) return collages;
    return collages.filter((row) => {
      const title = foldText(row.title);
      return terms.every((term) => title.includes(term));
    });
  });

  const mediaPaths = $derived(new Set(mediaList.map((m) => m.path)));
  const images = $derived(mediaList.filter((m) => m.kind === 'image'));
  const videos = $derived(mediaList.filter((m) => m.kind === 'video'));
  // A work is listed under its file's name as the file has it now, whatever the
  // work itself is called.
  const fileTitles = $derived(new Map(mediaList.map((m) => [m.path, m.title || m.filename])));
  // What a picture of the case was made from: a frame saved from a video, read back to
  // the video and its instant, or a picture composed from pieces, such as a collage
  // straightened, read back to those pieces.
  const origins = $derived(new Map(mediaList.flatMap((m) => {
    const origin = mediaOrigin(m);
    return origin ? [[m.path, origin]] : [];
  })));

  // The open collage. `name` is the file it is saved under, absent until the
  // first piece makes it worth filing.
  const doc = $state({
    open: false,
    caseId: null,
    name: null,
    title: '',
    width: COLLAGE_DEFAULT_SIZE.width,
    height: COLLAGE_DEFAULT_SIZE.height,
    background: '#12141c',
    transparent: true,
    nodes: [],
    exported: null,
    // the frame its picture is cut to, canvas pixels (lib/collageCut.js), or none
    clip: null,
    // bent by hand along a level line (lib/straighten.js): Find then reads its picture as one
    straightened: false,
  });
  // The level line being drawn on the canvas to straighten the collage by, canvas pixels.
  let level = $state({ drawing: false, points: [] });
  // The frame being drawn over the collage to cut its picture to (lib/collageCut.js).
  let cut = $state({ editing: false, frame: null });
  // How close the canvas is looked at, which the toolbar's Fit puts back.
  let view = $state({ zoom: 1, x: 0, y: 0 });
  // Counts the collages opened, so each one gets its canvas, bar and panel afresh.
  let opened = $state(0);
  // The list of pieces the panel shows, Videos or Images, and a flash when the empty canvas points to it.
  let pickerTab = $state('videos');
  let pointed = $state(0);
  // The brush that paints, on a piece, what auto-stitch must not match on (lib/excludeBrush.js).
  let brush = $state({ on: false, size: BRUSH_DEFAULT, erase: false });
  // The pieces the last auto-stitch found no overlap for, outlined on the canvas until moved.
  let unstitched = $state([]);
  // Whether the view shows the pieces whole, as Fit would; the canvas knows, and fits them.
  let fitted = $state(true);
  let canvas = $state(null);
  let toolbar = $state(null);
  let docRun = 0;
  const blobs = new Set();

  // How many pieces of the collage each file gives it, which the lists say.
  const counts = $derived.by(() => {
    const out = new Map();
    for (const n of doc.nodes) out.set(n.save.path, (out.get(n.save.path) ?? 0) + 1);
    return out;
  });
  const lost = $derived(missingPieces(doc).length);
  const exportedPath = $derived(
    isFiled(doc.exported, collageSignature(doc), mediaPaths) ? doc.exported.path : null
  );
  // What the export will be, said beside the button that makes it.
  const output = $derived(doc.nodes.length ? exportFrame(doc.nodes, doc.clip) : null);
  const outputHint = $derived(
    output ? `Exports at ${output.width} × ${output.height} px${output.capped ? ', the size limit' : ''}.` : ''
  );
  // The video every piece comes from, said under the save: one instant, the stretch they
  // span, or the video alone when no piece kept its instant.
  const fromVideo = $derived.by(() => {
    const found = collageVideo(doc.nodes, (path) => origins.get(path) ?? null);
    if (!found) return null;
    const when = !found.times.length ? '' : found.from === found.to ? shortClock(found.from) : spanLabel(found.from, found.to);
    return { ...found, title: fileTitles.get(found.path) ?? found.path.split('/').pop(), when };
  });
  // Why the picture cannot be saved as the layout stands, if it cannot.
  const saveBlocked = $derived(
    !doc.nodes.length
      ? 'Add a piece first.'
      : lost
        ? `${lost} piece${lost === 1 ? '' : 's'} lost ${lost === 1 ? 'its' : 'their'} file. Remove ${lost === 1 ? 'it' : 'them'} to save.`
        : !output
          ? 'No piece lies in the cut. Move it or clear it.'
          : '',
  );

  // -- the video rail ------------------------------------------------------------------
  // The video the rail plays under the canvas, or beside it for a clip filmed upright: the
  // one the pieces come from as the collage opens, one picked in Videos, or the video of a
  // piece taken in hand. Its height, or its width beside the canvas, stays in this browser.
  let railPath = $state(null);
  let railUpright = $state(false);
  let railFolded = $state(false);
  const RAIL_KEY = 'azimut:collageRail';
  function storedRail() {
    try {
      const kept = JSON.parse(localStorage.getItem(RAIL_KEY) ?? 'null');
      return { bottom: Number(kept?.bottom) || 260, left: Number(kept?.left) || 240 };
    } catch {
      return { bottom: 260, left: 240 };
    }
  }
  const railSizes = $state(storedRail());
  $effect(() => {
    const kept = JSON.stringify({ bottom: railSizes.bottom, left: railSizes.left });
    try {
      localStorage.setItem(RAIL_KEY, kept);
    } catch {
      /* a private window keeps it for this visit only */
    }
  });
  const railSide = $derived(railUpright && !railFolded ? 'left' : 'bottom');
  const railVideo = $derived.by(() => {
    const item = railPath ? videos.find((m) => m.path === railPath) : null;
    return item ? { path: item.path, title: item.title || item.filename } : null;
  });
  // the collage's pieces cut from the rail's video, dots on its bar
  const railPieces = $derived(
    railPath ? doc.nodes.filter((n) => n.save.path === railPath && n.save.time != null).map((n) => ({ id: n.id, time: n.save.time })) : [],
  );
  const railSelected = $derived(selectedIds.length === 1 && railPieces.some((p) => p.id === selectedIds[0]) ? selectedIds[0] : null);
  // what Panorama is doing, said on its button
  let panoramaStep = $state('');

  /** The video the collage's pieces were last cut from, which the rail opens on. */
  function videoOfPieces(nodes) {
    const cut = nodes.filter((n) => n.save?.time != null && videos.some((v) => v.path === n.save.path));
    return cut.at(-1)?.save.path ?? null;
  }

  // A piece of another video taken in hand puts that video in the rail.
  $effect(() => {
    const ids = selectedIds;
    untrack(() => {
      if (ids.length !== 1) return;
      const node = doc.nodes.find((n) => n.id === ids[0]);
      if (node?.save.time == null || node.save.path === railPath) return;
      if (videos.some((v) => v.path === node.save.path)) railPath = node.save.path;
    });
  });

  function showVideo(item) {
    railPath = item.path;
    railFolded = false;
  }

  /** The empty canvas's ways in: the list of videos or of images, shown in the panel. */
  function showPieces(tab) {
    pickerTab = tab;
    pointed += 1;
  }

  // -- saving as it is made -----------------------------------------------------
  let savedSignature = $state(null);
  const signature = () => JSON.stringify(collageSpec(doc));

  async function writeCollage(opts) {
    if (!doc.open || opening) return;
    const sig = signature();
    if (sig === savedSignature) return;
    // An empty new collage is not worth a file yet.
    if (!doc.name && !doc.nodes.length) return;
    const run = docRun;
    const res = await api.post(
      `/api/cases/${doc.caseId}/collages`,
      { name: doc.name, title: doc.name ?? doc.title, spec: JSON.parse(sig) },
      opts,
    );
    if (run !== docRun) return;
    const first = !doc.name;
    doc.name = res.name;
    doc.title = res.title;
    savedSignature = sig;
    if (first) reloadCase(); // the sidebar lists the collage it just filed
  }

  const autosave = createAutosave({ write: () => writeCollage() });

  $effect(() => {
    const sig = signature();
    if (!doc.open || opening || sig === savedSignature) return;
    autosave.schedule();
  });

  $effect(() => {
    if (uiState.tool !== 'collage') autosave.flush();
  });
  $effect(() => () => autosave.flush());

  function onpagehide() {
    if (autosave.pending) writeCollage({ keepalive: true }).catch(() => {});
  }

  const status = $derived.by(() => {
    if (!doc.open || (!doc.name && !doc.nodes.length)) return '';
    if (autosave.state.status === 'error') return 'error';
    if (autosave.state.status === 'pending' || autosave.state.status === 'saving') return 'saving';
    return 'saved';
  });

  // -- the list's preview -------------------------------------------------------------
  // Drawn here from the pieces already on screen, once every piece is in and the
  // layout has settled, and filed beside the collage (engine/inspectwork.py). What
  // it was last drawn from is kept, so reopening an unchanged collage sends nothing.
  let thumbDrawnFrom = null;
  let thumbTimer = null;
  const thumbKey = () => JSON.stringify([doc.nodes.map((n) => [n.save, n.quad, !!n.missing]), doc.clip]);
  const piecesIn = () => doc.nodes.length > 0 && doc.nodes.every((n) => n.url || n.missing);

  /** Draw and file the preview now. Takes its own copy, so the collage can close meanwhile. */
  function sendThumb() {
    clearTimeout(thumbTimer);
    thumbTimer = null;
    if (!doc.open || !doc.name || !piecesIn()) return null;
    const key = thumbKey();
    if (key === thumbDrawnFrom) return null;
    const { caseId, name } = doc;
    const nodes = doc.nodes.map((n) => ({
      id: n.id, quad: n.quad.map(([x, y]) => [x, y]), url: n.url, w: n.w, h: n.h, missing: !!n.missing, save: n.save,
    }));
    const clip = doc.clip ? { ...doc.clip } : null;
    thumbDrawnFrom = key;
    return renderCollageThumb(nodes, { clip })
      .then((blob) => {
        if (!blob) return;
        const form = new FormData();
        form.append('file', blob, 'preview.png');
        return api.put(`/api/cases/${caseId}/collages/${encodeURIComponent(name)}/thumb`, form);
      })
      .then(() => {
        const shown = listOpen || !doc.open;
        if (shown && caseState.current?.id === caseId) refreshList(caseId);
      })
      .catch(() => {
        // A preview is a convenience: the list falls back to the outline, and the
        // next change draws it again.
        if (thumbDrawnFrom === key) thumbDrawnFrom = null;
      });
  }

  $effect(() => {
    const key = thumbKey();
    const ready = doc.open && !!doc.name && !opening && piecesIn();
    if (!ready || key === thumbDrawnFrom) return;
    clearTimeout(thumbTimer);
    thumbTimer = setTimeout(sendThumb, 1500);
  });
  $effect(() => () => {
    if (thumbTimer) sendThumb();
  });

  // -- undo / redo ------------------------------------------------------------------
  // Snapshots of the layout. A drag moves quads continuously; the debounced
  // capture collapses it into one entry.
  const history = createHistory();
  let canUndo = $state(false);
  let canRedo = $state(false);
  let restoring = false; // plain: suppresses capture while a snapshot is put back
  let held = 0; // plain: how many changes made in steps are under way (holdHistory)
  let historyTimer = null;
  const layoutSnapshot = () =>
    JSON.stringify({ width: doc.width, height: doc.height, nodes: doc.nodes, clip: doc.clip, straightened: doc.straightened });

  function syncHistory() {
    canUndo = history.canUndo;
    canRedo = history.canRedo;
  }

  function anchorHistory() {
    clearTimeout(historyTimer);
    history.reset(layoutSnapshot());
    syncHistory();
  }

  $effect(() => {
    const json = layoutSnapshot();
    if (restoring || held || !doc.open) return;
    clearTimeout(historyTimer);
    historyTimer = setTimeout(() => {
      history.push(json);
      syncHistory();
    }, 350);
  });

  // A change made in many steps, such as an auto-stitch whose pieces come back one by
  // one, is one undo: the layout before it is kept, nothing is recorded meanwhile, and
  // the release records what it made. A hold inside another, the stitch a Panorama ends
  // on, records nothing of its own: the outer one's undo takes the whole of it back.
  function holdHistory() {
    if (!doc.open) return () => {};
    clearTimeout(historyTimer);
    if (!held) {
      history.push(layoutSnapshot());
      syncHistory();
    }
    held += 1;
    let done = false;
    return () => {
      if (done) return;
      done = true;
      held -= 1;
      if (held || !doc.open) return;
      clearTimeout(historyTimer);
      history.push(layoutSnapshot());
      syncHistory();
    };
  }

  function applySnapshot(json) {
    restoring = true;
    const snap = JSON.parse(json);
    doc.width = snap.width;
    doc.height = snap.height;
    // The first step is kept as the collage opens, before its pieces have pixels: a
    // piece put back without them takes the ones on screen, drawn from the same recipe.
    const shown = new Map(doc.nodes.map((n) => [n.id, n]));
    doc.nodes = snap.nodes.map((n) => {
      const now = shown.get(n.id);
      const same = now?.url && !n.url && !n.missing && JSON.stringify(now.save) === JSON.stringify(n.save);
      return same ? { ...n, url: now.url, baseUrl: now.baseUrl, frameOps: now.frameOps ?? n.frameOps } : n;
    });
    doc.clip = snap.clip ?? null;
    doc.straightened = snap.straightened ?? false;
    selectedIds = [];
    unstitched = [];
    cut.editing = false;
    // outlast the capture debounce so the restore itself is not recorded
    setTimeout(() => (restoring = false), 400);
  }

  function undo() {
    const json = history.undo();
    if (json != null) applySnapshot(json);
    syncHistory();
  }

  function redo() {
    const json = history.redo();
    if (json != null) applySnapshot(json);
    syncHistory();
  }

  function onWindowKeydown(e) {
    if (uiState.tool !== 'collage' || !doc.open) return;
    // while the level line is drawn, or still shown, Ctrl+Z takes its last point back (CollageCanvas)
    if (level.drawing) return;
    if (level.points.length && !e.shiftKey && e.key.toLowerCase() === 'z') return;
    const t = e.target;
    if (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || t.isContentEditable) return;
    if (!(e.ctrlKey || e.metaKey)) return;
    const k = e.key.toLowerCase();
    if (k === 'z') { e.preventDefault(); e.shiftKey ? redo() : undo(); }
    else if (k === 'y') { e.preventDefault(); redo(); }
  }

  // -- the case ---------------------------------------------------------------------
  async function ensureOps() {
    if (filters.length) return;
    const ops = await api.get('/api/inspect/ops');
    filters = ops.filters.filter((f) => !['crop', 'rotate', 'remap'].includes(f.id));
  }

  async function refreshList(id = caseState.current?.id) {
    if (!id) return;
    try {
      collages = await api.get(`/api/cases/${id}/collages`);
    } catch {
      collages = [];
    }
  }

  /** `rev` is given when the case moved: the files are asked once with the other tools (lib/caseLists.js). */
  async function refresh(id = caseState.current?.id, rev = null) {
    if (!id) return;
    mediaList = rev == null ? await api.get(`/api/cases/${id}/media`) : await sharedMedia(id, rev);
    await refreshList(id);
  }

  $effect(() => {
    const id = caseState.current?.id;
    const rev = caseState.rev;
    if (id !== loadedFor) {
      loadedFor = id;
      mediaList = [];
      collages = [];
      autosave.flush().finally(() => {
        if (doc.caseId && doc.caseId !== caseState.current?.id) closeDoc();
      });
      if (id) {
        ensureOps();
        refresh(id, rev);
      }
    } else if (id) {
      refresh(id, rev).then(recheckOpenDoc);
    }
  });

  /** A delete or a rename elsewhere may concern the open collage, or a file one of its pieces uses. */
  function recheckOpenDoc() {
    if (!doc.open || opening) return;
    if (doc.name && !collages.some((c) => c.name === doc.name)) {
      autosave.cancel();
      toast(`The collage “${doc.title}” was deleted`, 'warn');
      closeDoc();
      return;
    }
    const gone = doc.nodes.filter((node) => !mediaPaths.has(node.save.path) && !node.missing);
    if (!gone.length) return;
    // A rename rewrites the saved collage to the file's new path and a delete does
    // not, so reading it back tells the two apart.
    if (doc.name && !autosave.pending) {
      openCollage(doc.name);
      return;
    }
    for (const node of gone) {
      node.missing = true;
      node.url = null;
    }
  }

  $effect(() => {
    if (uiState.tool === 'collage' && uiState.openCollage && caseState.current) {
      const name = uiState.openCollage;
      uiState.openCollage = null;
      openCollage(name);
    }
  });

  // -- opening ----------------------------------------------------------------------
  function closeDoc() {
    // A preview still waiting is drawn from the pieces as they are, so their
    // pixels are let go only once it has them.
    const drawing = thumbTimer ? sendThumb() : null;
    const urls = [...blobs];
    blobs.clear();
    Promise.resolve(drawing).finally(() => urls.forEach((url) => URL.revokeObjectURL(url)));
    thumbDrawnFrom = null;
    docRun += 1;
    Object.assign(doc, {
      open: false, caseId: null, name: null, title: '', ...COLLAGE_DEFAULT_SIZE,
      background: '#12141c', transparent: true, nodes: [], exported: null, clip: null, straightened: false,
    });
    Object.assign(level, { drawing: false, points: [] });
    Object.assign(cut, { editing: false, frame: null });
    Object.assign(view, { zoom: 1, x: 0, y: 0 });
    Object.assign(brush, { on: false, erase: false });
    unstitched = [];
    railPath = null;
    railFolded = false;
    railUpright = false;
    panoramaStep = '';
    opened += 1;
    savedSignature = null;
    selectedIds = [];
    cropPieceNode = null;
  }

  /** A collage whose save failed is held open, where the header says so and offers
   *  Retry, rather than dropped by whatever was about to replace it. */
  function heldUnsaved() {
    if (!autosave.unsaved) return false;
    toast('The collage could not be saved, so it stays open', 'warn');
    return true;
  }

  async function newCollage() {
    listOpen = false;
    await autosave.flush();
    if (heldUnsaved()) return;
    await refreshList();
    closeDoc();
    doc.open = true;
    doc.caseId = caseState.current.id;
    doc.title = nextName('collage', collages.map((c) => c.title));
    savedSignature = signature();
    anchorHistory();
  }

  async function openCollage(name) {
    listOpen = false;
    await autosave.flush();
    if (heldUnsaved()) return;
    await ensureOps();
    closeDoc();
    const run = docRun;
    const caseId = caseState.current.id;
    opening = true;
    try {
      // Which pieces lost their file is read off the media list, so it has to be in.
      if (!mediaList.length) await refresh(caseId);
      const saved = await api.get(`/api/cases/${caseId}/collages/${encodeURIComponent(name)}`);
      if (run !== docRun) return;
      const spec = saved.spec;
      Object.assign(doc, {
        open: true,
        caseId,
        name: saved.name,
        title: saved.title,
        width: spec.width ?? COLLAGE_DEFAULT_SIZE.width,
        height: spec.height ?? COLLAGE_DEFAULT_SIZE.height,
        background: spec.background ?? '#12141c',
        transparent: spec.transparent ?? true,
        exported: spec.exported ?? null,
        clip: spec.clip ?? null,
        straightened: spec.straightened ?? false,
        // Marked lost up front, so the preview key reads as it did when last drawn.
        nodes: (spec.nodes ?? []).map((n) => ({
          ...n, url: null, baseUrl: null, missing: !mediaPaths.has(n.save?.path),
        })),
      });
      savedSignature = signature();
      railPath = videoOfPieces(doc.nodes);
      if (collages.find((c) => c.name === saved.name)?.thumb) thumbDrawnFrom = thumbKey();
      anchorHistory();
      renderPieces(run);
    } catch (e) {
      if (run === docRun) toast(e.message, 'danger');
    } finally {
      if (run === docRun) opening = false;
    }
  }

  /**
   * Pixels for every piece of a reopened collage, a few at a time so the canvas
   * fills in as they land. `baseUrl` is the piece before its collage crop, which
   * is what the crop editor draws on; a piece whose file is gone keeps its place
   * and is marked, rather than dropped.
   */
  async function renderPieces(run) {
    const queue = [];
    for (const node of doc.nodes) {
      if (mediaPaths.has(node.save.path)) queue.push(node);
      else node.missing = true;
    }
    const next = async () => {
      while (queue.length) {
        const node = queue.shift();
        try {
          const frameOps = node.frameOps ?? node.save.ops ?? [];
          const baseUrl = await pieceUrl(node.save.path, node.save.time, frameOps);
          const url = node.crop ? await pieceUrl(node.save.path, node.save.time, node.save.ops) : baseUrl;
          if (run !== docRun) return;
          Object.assign(node, { baseUrl, url, frameOps });
        } catch {
          if (run === docRun) node.missing = true;
        }
      }
    };
    await Promise.all([next(), next(), next()]);
  }

  // -- pieces -----------------------------------------------------------------------
  async function pieceUrl(path, time, ops = []) {
    if (time == null && !ops.length) return fileUrl(doc.caseId, path);
    const res = await fetch(`/api/cases/${doc.caseId}/inspect/render-preview`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, time: time ?? null, ops }),
    });
    if (!res.ok) {
      let detail = 'render failed';
      try {
        detail = detailLine((await res.json()).detail) || detail;
      } catch {
        /* non-json */
      }
      throw new Error(detail);
    }
    const url = URL.createObjectURL(await res.blob());
    blobs.add(url);
    return url;
  }

  function imageSize(url) {
    return new Promise((resolve) => {
      const im = new Image();
      im.onload = () => resolve({ w: im.naturalWidth, h: im.naturalHeight });
      im.onerror = () => resolve({ w: 320, h: 240 });
      im.src = url;
    });
  }

  // A piece lands beside the last one, in a row at its height, and starts a row below it
  // once the canvas runs out; past the canvas's foot it falls back to a cascade at the top.
  function nextQuad(w, h) {
    const last = doc.nodes.at(-1);
    const cascade = () => {
      const off = 30 + (doc.nodes.length % 4) * 40;
      return initialQuad(w, h, doc.width * 0.5, off, off);
    };
    if (!last?.quad?.length) return cascade();
    const xs = last.quad.map(([x]) => x);
    const ys = last.quad.map(([, y]) => y);
    const box = { x0: Math.min(...xs), x1: Math.max(...xs), y0: Math.min(...ys), y1: Math.max(...ys) };
    const tall = Math.max(1, Math.round(box.y1 - box.y0));
    const wide = Math.max(1, Math.round((w / Math.max(1, h)) * tall));
    const GAP = 12;
    let x = box.x1 + GAP;
    let y = box.y0;
    if (x + wide > doc.width) {
      x = 30;
      y = box.y1 + GAP;
    }
    if (y < 0 || x < 0 || y + tall > doc.height || x + wide > doc.width) return cascade();
    return [[x, y], [x + wide, y], [x + wide, y + tall], [x, y + tall]];
  }

  // a frame of a video already on the collage, at the same instant
  const twinOf = (save) =>
    save.time == null
      ? null
      : doc.nodes.find((n) => n.save.path === save.path && n.save.time != null && Math.abs(n.save.time - save.time) < 1e-4) ?? null;

  /** Lay a piece on the collage. `blob` is its picture when the caller already drew it. */
  async function addPiece({ frameId, save, blob = null }) {
    const run = docRun;
    const twin = twinOf(save);
    if (twin) {
      // taken in hand rather than laid twice
      selectedIds = [twin.id];
      toast('This frame is already on the collage', 'info', 2500);
      return;
    }
    try {
      let url;
      if (blob) {
        url = URL.createObjectURL(blob);
        blobs.add(url);
      } else {
        url = await pieceUrl(save.path, save.time, save.ops);
      }
      const dim = await imageSize(url);
      if (run !== docRun) return;
      const node = {
        id: uid('nd'), frameId, url, baseUrl: url, w: dim.w, h: dim.h,
        frameOps: save.ops, crop: null, save, quad: nextQuad(dim.w, dim.h),
      };
      doc.nodes.push(node);
      selectedIds = [node.id];
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  // Panorama: the server picks the frames of the rail's A–B stretch, they go on the
  // collage in a row, in the order of the clip, and the collage is stitched in the pan's
  // projection. All of it is one Ctrl+Z.
  // A Panorama that ends without one puts the collage back as it was, and says why.
  async function makePanorama({ path, start, end, ops }) {
    if (panoramaStep || !doc.open) return;
    const run = docRun;
    const release = holdHistory();
    const before = layoutSnapshot();
    const fail = (why) => {
      applySnapshot(before);
      toast(`${why.charAt(0).toUpperCase()}${why.slice(1).replace(/\.$/, '')}. Nothing was added`, 'warn');
    };
    panoramaStep = 'Reading the pan…';
    try {
      const res = await api.post(`/api/cases/${doc.caseId}/inspect/panorama-frames`, { path, start, end });
      if (run !== docRun) return;
      const times = (res?.times ?? []).filter((time) => !twinOf({ path, time }));
      if ((res?.times ?? []).length < 2) {
        toast(res?.note || 'No panorama in this stretch', 'warn');
        return;
      }
      panoramaStep = times.length ? `Adding ${times.length} frame${times.length === 1 ? '' : 's'}…` : 'Stitching…';
      // drawn three at a time, laid in the clip's order
      const drawn = new Array(times.length).fill(null);
      let next = 0;
      const draw = async () => {
        while (next < times.length) {
          const i = next++;
          try {
            const url = await pieceUrl(path, times[i], ops);
            drawn[i] = { url, dim: await imageSize(url) };
          } catch {
            drawn[i] = null;
          }
        }
      };
      await Promise.all([draw(), draw(), draw()]);
      if (run !== docRun) return;
      const missed = drawn.filter((d) => !d).length;
      // the frames already on the collage count, as the stitch takes them too
      if (res.times.length - missed < 2) return fail('Too few frames of this stretch could be read');
      times.forEach((time, i) => {
        const got = drawn[i];
        if (!got) return;
        doc.nodes.push({
          id: uid('nd'), frameId: null, url: got.url, baseUrl: got.url, w: got.dim.w, h: got.dim.h,
          frameOps: ops, crop: null, save: { path, time, ops }, quad: nextQuad(got.dim.w, got.dim.h),
        });
      });
      selectedIds = [];
      panoramaStep = 'Stitching…';
      const note = [res.note, missed ? `${missed} frame${missed === 1 ? '' : 's'} could not be read` : '']
        .filter(Boolean)
        .join('. ');
      // the message's Undo takes the frames back with their stitch, as Ctrl+Z does
      const made = await toolbar?.stitchPan(note || null, undo);
      if (run === docRun && !(made?.placed >= 2)) fail(made?.why ?? 'The stitch did not answer');
    } catch (e) {
      if (run === docRun) fail(e.message);
    } finally {
      release();
      if (run === docRun) panoramaStep = '';
    }
  }

  // Re-render a piece with (or without) its crop, applied before the warp. The
  // crop is relative to the uncropped snapshot, so re-cropping never compounds.
  async function applyNodeCrop(node, crop) {
    try {
      const frameOps = node.frameOps ?? node.save?.ops ?? [];
      const ops = crop ? [...frameOps, { op: 'crop', params: crop }] : [...frameOps];
      const url = await pieceUrl(node.save.path, node.save.time, ops);
      const dim = await imageSize(url);
      // Keep the piece in place with the right proportions: back out to the
      // full-image quad, then project the new crop rectangle onto it.
      const prev = node.crop;
      const baseQuad = prev
        ? quadFromCropRect(node.quad, { x: -prev.x / prev.w, y: -prev.y / prev.h, w: 1 / prev.w, h: 1 / prev.h })
        : node.quad;
      node.quad = crop ? quadFromCropRect(baseQuad, crop) : baseQuad.map(([x, y]) => [x, y]);
      // the areas painted out of its stitch stay where they were on the picture
      if (node.exclude?.length) node.exclude = recrop(node.exclude, prev, crop);
      Object.assign(node, { url, w: dim.w, h: dim.h, crop, save: { ...node.save, ops } });
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  // Auto-stitch's panorama modes bake their warp into a piece's recipe, so the
  // piece is re-derived from it, crop-free: whatever it showed is baked in now.
  async function renderPiece(node, ops) {
    const url = await pieceUrl(node.save.path, node.save.time, ops);
    const dim = await imageSize(url);
    Object.assign(node, {
      url, baseUrl: url, w: dim.w, h: dim.h, frameOps: ops, crop: null, save: { ...node.save, ops },
    });
  }

  function requestCrop(node, clear = false) {
    if (node.missing) return;
    if (clear) applyNodeCrop(node, null);
    else cropPieceNode = node;
  }

  // -- naming -----------------------------------------------------------------------
  // The field follows the collage's name, and goes back to it whenever a typed one
  // is not taken: blank, refused, or abandoned with Escape.
  let titleField = $state('');
  $effect(() => {
    titleField = doc.title;
  });

  // A rename typed and left by clicking Close is still on its way when Close runs.
  let renaming = null;
  function commitTitle() {
    renaming = renameTo().finally(() => (renaming = null));
    return renaming;
  }

  async function renameTo() {
    const next = titleField.trim();
    if (!next || next === doc.title) {
      titleField = doc.title;
      return;
    }
    if (!doc.name) {
      doc.title = next; // the first save files it under this, numbered if taken
      return;
    }
    await autosave.flush();
    try {
      const res = await api.post(`/api/cases/${doc.caseId}/collages`, {
        name: doc.name, title: next, spec: collageSpec(doc),
      });
      doc.name = res.name;
      doc.title = res.title;
      savedSignature = signature();
      refreshList();
      reloadCase();
    } catch (e) {
      titleField = doc.title;
      toast(e.status === 409 ? 'Another collage already uses that name' : e.message, 'warn');
    }
  }

  function titleKey(e) {
    if (e.key === 'Enter') e.currentTarget.blur();
    else if (e.key === 'Escape') {
      titleField = doc.title;
      e.currentTarget.blur();
    }
  }

  // -- back to the list ---------------------------------------------------------------
  // Everything is saved as it is made, so closing only waits for the last write. A
  // write that failed keeps the collage open, where the header says so.
  async function closeCollage() {
    await renaming;
    await autosave.flush();
    if (heldUnsaved()) return;
    closeDoc();
    query = '';
    await refreshList();
  }

  // -- export and delete ------------------------------------------------------------
  /** The picture filed in the case: `{ duplicate, entity, item }` as the server answers. */
  async function composeCollage({ name, folder, note }) {
    exportFolder = folder ?? '';
    const signatureNow = collageSignature(doc);
    // Always a transparent PNG of just the pieces, trimmed to their bounds within the
    // cut and at the sharpest piece's own resolution, however small it sits on the canvas.
    const f = exportFrame(doc.nodes, doc.clip);
    if (!f) throw new Error('No piece lies in the cut. Move it or clear it');
    const at = ([x, y]) => [(x - f.minX) * f.scale, (y - f.minY) * f.scale];
    const nodes = doc.nodes.map((n) => ({ src: n.save, quad: n.quad.map(at) }));
    const { clip } = doc;
    const res = await api.post(`/api/cases/${doc.caseId}/inspect/compose`, {
      width: f.width, height: f.height, background: null, nodes, folder, label: name, notes: note,
      // the frame the picture is cut to, in its own pixels
      ...(clip ? { clip: { x: at([clip.x, clip.y])[0], y: at([clip.x, clip.y])[1], w: clip.w * f.scale, h: clip.h * f.scale } } : {}),
      // the saved collage this is the export of, so its picture opens it again
      ...(doc.name ? { collage: doc.name } : {}),
    });
    if (res?.item?.path) doc.exported = { path: res.item.path, signature: signatureNow };
    await reloadCase();
    await refresh();
    return res;
  }

  async function exportCollage({ name, folder, note }) {
    exporting = true;
    try {
      const res = await composeCollage({ name, folder, note });
      const dupe = res?.duplicate ? '. It matched media already in the case, which was renamed' : '';
      toast(`Saved “${name}” to the case${dupe}`, 'ok');
      workDone();
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      exporting = false;
    }
  }

  // -- into the note pinned beside ----------------------------------------------------
  // "This collage" cites the saved picture while the collage still reads as it did;
  // otherwise it is saved first under its own name and the last folder.
  async function fileForNote() {
    if (exportedPath) {
      const entity = await lookupEntity(doc.caseId, 'path', exportedPath);
      if (entity) return { entity, fresh: false };
    }
    if (!doc.nodes.length) throw new Error('Add a piece first');
    if (lost) throw new Error('A piece lost its file. Remove it first');
    const res = await composeAsNamed();
    return { entity: res?.entity ?? null, fresh: !res?.duplicate };
  }

  /** The picture saved as the layout stands, under the collage's name and the last folder. */
  async function composeAsNamed() {
    if (exporting) throw new Error('The collage is being saved. Try again in a moment');
    exporting = true;
    try {
      return await composeCollage({ name: doc.title, folder: exportFolder || (workFolder() ? '' : null), note: null });
    } finally {
      exporting = false;
    }
  }

  /** Mark to geolocate's save: the picture's path once it is in the case. */
  async function savePicture() {
    const path = (await composeAsNamed())?.item?.path;
    if (!path) throw new Error('The collage could not be saved');
    return path;
  }

  const noteCollage = collageOffer({ title: () => doc.title, file: fileForNote });
  offerPuts('collage', () => (doc.open && doc.nodes.length && !lost ? [noteCollage] : []));
  onDestroy(() => withdrawNote('collage'));

  // Straighten: every piece bent along the level line by the same column shifts, as the whole collage
  // would bend (lib/straighten.js), so the seams a stitch matched stay matched. Each bent piece is a new
  // file in the case, named after the collage and the piece, and takes that piece's place, in the same
  // order; Ctrl+Z puts the pieces back.
  const pieceName = (node, title) => {
    const own = sourceStem(mediaList.find((m) => m.path === node.save.path) ?? { path: node.save.path });
    // a piece straightened before keeps its own name, not the collage's twice
    const stem = own.startsWith(`${title} `) ? own.slice(title.length + 1) : own;
    return `${title} ${node.save.time == null ? stem : `${timecode(node.save.time)} ${stem}`}`;
  };

  async function straightenCollage() {
    const f = exportFrame(doc.nodes);
    const bend = exportBend(level.points, f);
    if (!bend) return;
    if (bend.height > COLLAGE_MAX_DIM) {
      toast('The bend would make the picture too tall. Draw the line across more of the collage', 'warn');
      return;
    }
    const title = `${doc.title} straightened`;
    const run = docRun;
    const { caseId } = doc;
    try {
      const res = await api.post(`/api/cases/${caseId}/inspect/straighten`, {
        width: f.width, height: bend.height, bend: bend.shifts, folder: null,
        nodes: doc.nodes.map((n) => ({
          src: n.save,
          quad: n.quad.map(([x, y]) => [(x - f.minX) * f.scale, (y - f.minY) * f.scale + bend.pad]),
          label: pieceName(n, title),
        })),
      });
      if (run !== docRun) return;
      // where each bent piece lies on the canvas: its box on the bent picture, back in canvas pixels
      const canvasAt = (x, y) => [f.minX + x / f.scale, f.minY + (y - bend.pad) / f.scale];
      doc.nodes = res.pieces.map(({ item, box: [left, top, right, bottom] }) => {
        const url = fileUrl(caseId, item.path);
        const [x0, y0] = canvasAt(left, top);
        const [x1, y1] = canvasAt(right, bottom);
        return {
          id: uid('nd'), frameId: null, url, baseUrl: url, w: right - left, h: bottom - top, frameOps: [], crop: null,
          save: { path: item.path, time: null, ops: [] }, quad: [[x0, y0], [x1, y0], [x1, y1], [x0, y1]],
        };
      });
      doc.straightened = true;
      selectedIds = [];
      unstitched = [];
      Object.assign(level, { drawing: false, points: [] });
      await reloadCase();
      await refresh();
      const n = res.pieces.length;
      toast(`Straightened ${n === 1 ? 'the piece' : `the ${n} pieces`}. Ctrl+Z puts ${n === 1 ? 'it' : 'them'} back`, 'ok');
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  async function deleteCollage(row) {
    deleting = null;
    const caseId = caseState.current.id;
    try {
      if (doc.name === row.name) {
        autosave.cancel();
        closeDoc();
      }
      const result = await api.del(`/api/cases/${caseId}/collages/${encodeURIComponent(row.name)}`);
      await refreshList();
      await reloadCase();
      deletedToast(caseId, result, row.title);
    } catch (e) {
      toast(e.message, 'danger');
    }
  }
</script>

<svelte:window onkeydown={onWindowKeydown} {onpagehide} />

{#snippet filedMark(row)}
  {#if row.filed}
    <span class="filed" title="Its picture is in the case"><Icon name="check" size={10} /></span>
  {/if}
{/snippet}

{#snippet list(grid = false)}
  {#if collages.length}
    <div class={grid ? 'cards' : 'rows'}>
      {#each shownCollages as row (row.name)}
        {@const meta = `${row.pieces} piece${row.pieces === 1 ? '' : 's'}${timeAgo(row.updated_at) ? ` · ${timeAgo(row.updated_at)}` : ''}`}
        {#if grid}
          <div class="card" class:current={row.name === doc.name}>
            <button class="card-open" onclick={() => openCollage(row.name)}>
              <span class="card-preview"><CollagePreview {row} caseId={caseState.current?.id} iconSize={28} /></span>
              <span class="card-foot">
                <span class="row-title">{row.title}</span>
                {@render filedMark(row)}
              </span>
              <span class="row-meta">{meta}</span>
            </button>
            <button class="btn btn-ghost btn-xs card-delete" onclick={() => (deleting = row)} aria-label="Delete collage" title="Delete collage">
              <Icon name="trash" size={14} />
            </button>
          </div>
        {:else}
          <div class="row" class:current={row.name === doc.name}>
            <button class="row-open" onclick={() => openCollage(row.name)}>
              <span class="row-preview"><CollagePreview {row} caseId={caseState.current?.id} iconSize={15} /></span>
              <span class="row-title">{row.title}</span>
              {@render filedMark(row)}
              <span class="row-meta">{meta}</span>
            </button>
            <button class="btn btn-ghost btn-xs" onclick={() => (deleting = row)} aria-label="Delete collage" title="Delete collage">
              <Icon name="trash" size={14} />
            </button>
          </div>
        {/if}
      {/each}
    </div>
    {#if !shownCollages.length}
      <p class="hint">No collage has “{query.trim()}” in its name.</p>
    {/if}
  {/if}
{/snippet}

{#snippet search()}
  {#if collages.length > 1}
    <SearchInput bind:value={query} placeholder="Search collages…" width="100%" />
  {/if}
{/snippet}

<div class="tool">
  {#if doc.open}
    <div class="tool-header">
      <BackButton label="Collages" title="Save and go back to the list" onclick={closeCollage} />
      <input
        class="input title-input"
        bind:value={titleField}
        onblur={commitTitle}
        onkeydown={titleKey}
        maxlength="200"
        aria-label="Collage name"
      />
      {#if status === 'saving'}
        <span class="status">Saving…</span>
      {:else if status === 'saved'}
        <span class="status"><Icon name="check" size={12} /> Saved</span>
      {:else if status === 'error'}
        <span class="status error" title={autosave.state.error}><Icon name="alert" size={12} /> Not saved</span>
        <button class="btn btn-ghost btn-xs" onclick={() => autosave.flush()}>Retry</button>
      {/if}
      <div class="spacer"></div>
      <button class="btn btn-ghost btn-sm" title={shortcut('Undo (Ctrl+Z)')} disabled={!canUndo} onclick={undo}>
        <Icon name="undo" size={15} />
      </button>
      <button class="btn btn-ghost btn-sm" title={shortcut('Redo (Ctrl+Shift+Z / Ctrl+Y)')} disabled={!canRedo} onclick={redo}>
        <Icon name="redo" size={15} />
      </button>
      <button class="btn btn-sm" onclick={() => { query = ''; refreshList(); listOpen = true; }} title="Open another collage">
        <Icon name="folderOpen" size={14} /> Open
      </button>
      <button class="btn btn-sm" onclick={newCollage} title="Start an empty canvas">
        <Icon name="plus" size={14} /> New
      </button>
    </div>
  {/if}

  {#if !caseState.current}
    <NoCase icon="grid" what="lay out a collage" />
  {:else if !doc.open}
    <div class="start">
      <div class="start-col">
        <div class="start-head">
          <div>
            <h3>Collages</h3>
            <p>Lay out frames and images on one canvas, then save the picture to the case.</p>
          </div>
          <button class="btn btn-primary" onclick={newCollage}><Icon name="plus" size={15} /> New collage</button>
        </div>
        {#if opening}
          <span class="spinner" aria-label="Opening"></span>
        {:else}
          {@render search()}
          {@render list(true)}
        {/if}
      </div>
    </div>
  {:else}
    {#key opened}
      <div class="workspace" class:upright={railVideo && railSide === 'left'}>
        <div class="stage">
          <CollageToolbar
            bind:this={toolbar}
            collage={doc}
            bind:selectedIds
            {renderPiece}
            bind:level
            straighten={straightenCollage}
            bind:view
            bind:brush
            bind:unstitched
            bind:cut
            hold={holdHistory}
            fit={() => canvas?.fitPieces()}
            {fitted}
          />
          <div class="viewer" data-guide="collage.canvas">
            <CollageCanvas
              bind:this={canvas}
              collage={doc}
              bind:selectedIds
              {requestCrop}
              bind:level
              bind:view
              bind:brush
              bind:unstitched
              bind:fitted
              bind:cut
            />
            {#if panoramaStep}
              <!-- a Panorama under way holds the canvas, as a failed one puts it back -->
              <div class="pan-working" role="status" data-testid="panorama-working">
                <div class="pan-working-card">
                  <span class="spinner" aria-hidden="true"></span>
                  <span>{panoramaStep}</span>
                </div>
              </div>
            {/if}
            {#if !doc.nodes.length && !opening && !panoramaStep}
              <div class="empty-canvas">
                <div class="ways-in">
                  <Icon name="layers" size={26} />
                  {#if railVideo && !railFolded}
                    <p>Add frames from the video {railSide === 'left' ? 'beside' : 'below'}, or make a panorama of a pan between A and B</p>
                  {:else}
                    <p>Add frames from a video, or pictures</p>
                  {/if}
                  <div class="ways">
                    {#if videos.length}
                      <button class="btn btn-sm" onclick={() => showPieces('videos')}><Icon name="video" size={14} /> Videos</button>
                    {/if}
                    <button class="btn btn-sm" onclick={() => showPieces('images')}><Icon name="image" size={14} /> Images</button>
                  </div>
                </div>
              </div>
            {/if}
          </div>
        </div>
        {#if railVideo}
          <CollageVideoRail
            caseId={doc.caseId}
            video={railVideo}
            {filters}
            pieces={railPieces}
            selected={railSelected}
            busy={panoramaStep}
            side={railSide}
            bind:upright={railUpright}
            bind:size={railSizes[railSide]}
            bind:folded={railFolded}
            onadd={addPiece}
            onpanorama={makePanorama}
            onpick={(id) => (selectedIds = [id])}
          />
        {/if}
        <aside class="panel">
          <div class="top">
            <div data-guide="collage.save">
              <SaveToCase
                fold
                defaultName={doc.title}
                filedPath={exportedPath}
                busy={exporting}
                blocked={saveBlocked}
                hint={outputHint}
                bind:folder={exportFolder}
                onsave={exportCollage}
              >
                <PutInNote offer={noteCollage} class="btn btn-sm" role="button" />
              </SaveToCase>
            </div>
            {#if doc.nodes.length}
              <CollageScene
                caseId={doc.caseId}
                name={doc.name}
                video={fromVideo ? { path: fromVideo.path, times: fromVideo.times } : null}
                picture={doc.exported?.path ?? null}
                current={exportedPath}
                blocked={saveBlocked}
                save={savePicture}
              />
            {/if}
            {#if fromVideo}
              <p class="from" title={`Every piece is cut from ${fromVideo.title}`}>
                <Icon name="video" size={13} />
                <span class="from-words">From <span class="from-file">{fromVideo.title}</span></span>
                {#if fromVideo.when}<span class="from-when">{fromVideo.when}</span>{/if}
              </p>
            {/if}
          </div>
          <section class="block pieces" class:pointed={pointed > 0} data-guide="collage.add">
            {#key pointed}<span class="flash" aria-hidden="true"></span>{/key}
            <div class="section-head"><span><Icon name="plus" size={14} /> Add pieces</span></div>
            <PiecePicker
              caseId={doc.caseId}
              {videos}
              {images}
              inRail={railPath}
              {counts}
              onvideo={showVideo}
              onadd={addPiece}
              bind:tab={pickerTab}
            />
          </section>
          <section class="block selection" aria-label="Selected">
            <CollageMenu collage={doc} bind:selectedIds {requestCrop} {fileTitles} />
          </section>
        </aside>
      </div>
    {/key}
  {/if}

  {#if cropPieceNode}
    <PieceCropModal
      node={cropPieceNode}
      onapply={(crop) => { applyNodeCrop(cropPieceNode, crop); cropPieceNode = null; }}
      onclose={() => (cropPieceNode = null)}
    />
  {/if}

  {#if listOpen}
    <Modal title="Collages" width="480px" onclose={() => (listOpen = false)}>
      {#if collages.length}
        <div class="modal-list">
          {@render search()}
          {@render list()}
        </div>
      {:else}
        <p class="hint">No collage saved in this case yet.</p>
      {/if}
    </Modal>
  {/if}

  {#if deleting}
    <ConfirmDialog
      title="Delete this collage?"
      message={`“${deleting.title}” goes to the Trash.`}
      detail="A picture already saved from it stays in Media."
      impact={{ caseId: caseState.current?.id, named: [{ tool: 'collage', name: deleting.name }] }}
      confirmLabel="Delete"
      tone="danger"
      icon="trash"
      onconfirm={() => deleteCollage(deleting)}
      oncancel={() => (deleting = null)}
    />
  {/if}
</div>

<style>
  .tool {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .tool-header {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 14px 16px 12px;
    border-bottom: 1px solid var(--border);
    flex-shrink: 0;
  }
  .title-input {
    width: 260px;
  }
  .status {
    display: flex;
    align-items: center;
    gap: 4px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .status.error {
    color: var(--danger);
  }
  .spacer {
    flex: 1;
  }
  /* The whole panel scrolls and the column sits centred in it, so the wheel works
     over the margins and the scrollbar stays on the edge. */
  .start {
    flex: 1;
    min-height: 0;
    overflow: auto;
  }
  .start-col {
    display: flex;
    flex-direction: column;
    gap: 16px;
    max-width: 720px;
    margin: 0 auto;
    padding: 24px 20px;
  }
  .start-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
  }
  .start-head h3 {
    font-size: var(--fs-md);
    font-weight: 700;
    margin: 0 0 4px;
  }
  .start-head p {
    margin: 0;
    color: var(--text-3);
    font-size: var(--fs-sm);
  }
  .rows {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .row {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .row-open {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 10px;
    min-width: 0;
    padding: 6px 11px 6px 6px;
    text-align: left;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-2);
    color: var(--text-2);
  }
  .row-open:hover,
  .row.current .row-open {
    border-color: var(--accent);
  }
  .row-title {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .row-meta {
    color: var(--text-3);
    font-size: var(--fs-xs);
    white-space: nowrap;
  }
  .modal-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }
  .row-preview {
    flex-shrink: 0;
    width: 56px;
    height: 38px;
    border-radius: var(--r-sm);
    overflow: hidden;
  }
  /* The start page has the room to show what each collage holds. */
  .cards {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(200px, 1fr));
    gap: 12px;
  }
  .card {
    position: relative;
  }
  .card-open {
    display: flex;
    flex-direction: column;
    gap: 4px;
    width: 100%;
    height: 100%;
    padding: 0 0 9px;
    text-align: left;
    border: 1px solid var(--border);
    border-radius: var(--r-md);
    background: var(--bg-2);
    color: var(--text-2);
    overflow: hidden;
  }
  .card-open:hover,
  .card.current .card-open {
    border-color: var(--accent);
  }
  .card-preview {
    display: block;
    aspect-ratio: 16 / 10;
    min-height: 0;
    border-bottom: 1px solid var(--border);
    margin-bottom: 4px;
  }
  .card-foot {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    padding: 0 10px;
  }
  .card-open .row-meta {
    padding: 0 10px;
  }
  .card-delete {
    position: absolute;
    top: 6px;
    right: 6px;
    background: var(--bg-1);
    opacity: 0;
  }
  .card:hover .card-delete,
  .card-delete:focus-visible {
    opacity: 1;
  }
  /* Its picture is in the case: a small mark, since the list is about the layouts. */
  .filed {
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 15px;
    height: 15px;
    border-radius: 50%;
    background: var(--ok-soft);
    color: var(--ok);
  }
  .spinner {
    align-self: center;
    width: 24px;
    height: 24px;
    border: 3px solid var(--border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.7s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  /* The canvas with the video's rail under it, or beside it for a clip filmed upright,
     and the panel on the right the whole height. */
  .workspace {
    flex: 1;
    min-height: 0;
    display: grid;
    grid-template-columns: minmax(0, 1fr) auto;
    grid-template-rows: minmax(0, 1fr) auto;
    grid-template-areas: 'stage panel' 'rail panel';
  }
  .workspace.upright {
    grid-template-columns: auto minmax(0, 1fr) auto;
    grid-template-rows: minmax(0, 1fr);
    grid-template-areas: 'rail stage panel';
  }
  .workspace > :global([data-testid='collage-rail']) {
    grid-area: rail;
  }
  /* The canvas and the bar over it, for what acts on the whole collage. */
  .stage {
    grid-area: stage;
    min-width: 0;
    min-height: 0;
    display: flex;
    flex-direction: column;
  }
  .viewer {
    position: relative;
    flex: 1;
    min-height: 0;
    display: flex;
    background: var(--bg-0);
    overflow: hidden;
  }
  .pan-working {
    position: absolute;
    inset: 0;
    z-index: 20;
    display: grid;
    place-items: center;
    background: color-mix(in srgb, var(--bg-0) 30%, transparent);
  }
  .pan-working-card {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 20px;
    border-radius: var(--r-lg);
    background: color-mix(in srgb, var(--bg-1) 92%, transparent);
    border: 1px solid var(--border);
    box-shadow: var(--shadow-1);
    color: var(--text-2);
  }
  /* An empty canvas says how pieces come in, and leads there. */
  .empty-canvas {
    position: absolute;
    inset: 0;
    display: grid;
    place-items: center;
    padding: 20px;
    pointer-events: none;
  }
  .ways-in {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    padding: 22px 28px 20px;
    border-radius: var(--r-lg);
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
    border: 1px solid var(--border);
    box-shadow: var(--shadow-1);
    color: var(--text-3);
    text-align: center;
    pointer-events: auto;
  }
  .ways-in p {
    margin: 0 0 2px;
    color: var(--text-1);
    font-size: var(--fs-md);
    font-weight: 600;
  }
  .ways {
    display: flex;
    gap: 8px;
  }
  /* The panel: the save always on top, the pieces taking what room there is, and the
     piece in hand at the foot, where nothing pushes it. */
  .panel {
    grid-area: panel;
    width: 320px;
    flex-shrink: 0;
    border-left: 1px solid var(--border);
    background: var(--bg-1);
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow: auto;
  }
  .top {
    flex: none;
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 14px 14px 12px;
    border-bottom: 1px solid var(--border);
  }
  .from {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .from :global(svg) {
    flex: none;
    color: var(--text-3);
  }
  .from-words {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .from-file {
    color: var(--text-1);
    font-weight: 600;
  }
  .from-when {
    flex: none;
    color: var(--text-2);
    font-variant-numeric: tabular-nums;
  }
  .from-when::before {
    content: '·';
    margin-right: 6px;
    color: var(--text-3);
  }
  .block {
    display: flex;
    flex-direction: column;
    gap: 8px;
    padding: 12px 14px;
  }
  .pieces {
    position: relative;
    flex: 1 1 auto;
    min-height: 190px;
  }
  .selection {
    flex: none;
    border-top: 1px solid var(--border);
    background: color-mix(in srgb, var(--bg-0) 35%, var(--bg-1));
  }
  /* Pointed to from the empty canvas: the block lights up once. */
  .flash {
    position: absolute;
    inset: 4px;
    border-radius: var(--r-md);
    pointer-events: none;
    opacity: 0;
  }
  .pointed .flash {
    animation: point 0.9s var(--ease);
  }
  @keyframes point {
    0%,
    40% {
      opacity: 1;
      box-shadow: inset 0 0 0 2px var(--accent);
    }
    100% {
      opacity: 0;
      box-shadow: inset 0 0 0 2px var(--accent);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .pointed .flash {
      animation: none;
    }
  }
  .section-head {
    display: flex;
    align-items: center;
    font-weight: 600;
    font-size: var(--fs-sm);
  }
  .section-head span {
    display: flex;
    align-items: center;
    gap: 6px;
  }
  .hint {
    color: var(--text-3);
    font-size: var(--fs-sm);
    margin: 0;
  }
</style>
