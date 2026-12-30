<script>
  /**
   * Files — the desktop view of the case's folders. The case sidebar's folder tree, opened
   * up into a Finder-style surface: navigate folders, rubber-band-select several
   * items at once, and drag the lot into a folder. Reads every saved artifact
   * (media, captures, notes, proofs, posts, places, sessions), not just media.
   *
   * The tree and the filing routing are the sidebar's own (lib/folderTree.js,
   * lib/filing.js); the selection math is pure and unit-tested (lib/gridSelect.js).
   */
  import { onDestroy, untrack } from 'svelte';
  import { api } from '../lib/api.js';
  import { fileUrl } from '../lib/fileUrl.js';
  import { caseState, reloadCase, toast, uiState } from '../lib/state.svelte.js';
  import { followCase } from '../lib/caseFollow.svelte.js';
  import {
    buildTree,
    subtreeCount,
    subtreeCountFrom,
    folderOf,
    flattenPaths,
    isInFolderSubtree,
  } from '../lib/folderTree.js';
  import { assignFolder, assignFolderBatch, renameEntity } from '../lib/filing.js';
  import { createNote } from '../lib/notes.js';
  import {
    gotoCapture,
    openEntity,
    openInTimeline,
    openNotebook,
    opensInFileManager,
    showInFolder,
  } from '../lib/navigate.js';
  import {
    inSubtree,
    leafOf,
    removeFolder,
    removeFolderPrompt,
    renameFolder,
    renamedPath,
    setWorkFolder,
    workFolder,
  } from '../lib/folders.js';
  import { openInOptions } from '../lib/openIn.js';
  import { markedWhole, markWhole } from '../lib/markToGeolocate.js';
  import { TOOL_LABELS } from '../lib/workspaces.js';
  import { typeChips } from '../lib/sidebarSearch.js';
  import { entityLabel } from '../lib/entityTypes.svelte.js';
  import { mediaKindOf } from '../lib/entityIcon.js';
  import { uploadFiles } from '../lib/mediaImport.js';
  import { createBookmark } from '../lib/bookmarks.js';
  import { listenForPaste, pasteImage, resolvePaste } from '../lib/clipboardPaste.js';
  import { marqueeRect, marqueeHits, toggleSelection } from '../lib/gridSelect.js';
  import { buildCatalogQuery, fetchAllEntities } from '../lib/catalog.js';
  import { matchesEntity } from '../lib/entitySearch.js';
  import { sortFileEntities } from '../lib/fileSort.js';
  import {
    deletedToast,
    deleteEntities,
    emptyTrash,
    entityDeletePrompt,
    formatSize,
    purgeGroup,
    readTrash,
    restoreGroup,
  } from '../lib/trash.js';
  import { createPagedList } from '../lib/pagedList.svelte.js';
  import { offerNote, withdrawNote } from '../lib/noteHere.svelte.js';
  import { onBackForward, settlePlace } from '../lib/backButton.js';
  import { anyOverlayOpen } from '../lib/overlayStack.js';
  import { spaceTarget, viewerItem } from '../lib/fileViewer.js';
  import { loadViewMode, saveViewMode } from '../lib/viewMode.js';
  import Icon from '../components/Icon.svelte';
  import SearchInput from '../components/SearchInput.svelte';
  import Modal from '../components/Modal.svelte';
  import ConfirmDialog from '../components/ConfirmDialog.svelte';
  import EntityDetails from '../components/EntityDetails.svelte';
  import MediaViewer from '../components/MediaViewer.svelte';
  import FolderSelect from '../components/FolderSelect.svelte';
  import PasteDialog from '../components/PasteDialog.svelte';
  import SourceDialog from '../components/SourceDialog.svelte';
  import NoCase from '../components/NoCase.svelte';

  /** The case as this tab follows it: what it lists is read again once it is in front. */
  const follow = followCase();

  const TYPE_ICON = {
    media: 'image', capture: 'satellite', note: 'note', proof: 'proof',
    post: 'post', place: 'pin', 'inspect-session': 'inspect', collage: 'grid', 'compare-session': 'compare',
    'horizon-view': 'horizon', 'horizon-find': 'search', 'landmark-search': 'viewCone', library: 'library', 'map-plate': 'plate', wall: 'wall', bookmark: 'link',
  };
  const VIDEO_EXTS = new Set(['mp4', 'mov', 'webm', 'mkv', 'avi', 'm4v']);

  // ── case data ──────────────────────────────────────────────────────────────
  // Bounded loading: a first page (200) off the catalog, not the whole graph on
  // open. A small case (incl. a 3–4 file one) fits one page, so the tree, search
  // and counts below are the full picture and everything filters in memory. A
  // large case loads more under the analyst's control ("Show more"); `summary`
  // gives the honest total. Re-read on case change or a save/delete elsewhere.
  const PAGE = 200;
  const pl = createPagedList({
    fetchPage: ({ query: serverQuery, cursor }) =>
      api.get(
        buildCatalogQuery(follow.id, {
          status: 'confirmed',
          query: serverQuery,
          folder: serverQuery && cwd ? cwd : undefined,
          unfiled: Boolean(serverQuery && showUnfiled),
          recursive: Boolean(serverQuery && cwd),
          limit: PAGE,
          cursor,
        })
      ),
  });
  const confirmed = $derived(pl.items);
  let summary = $state(null); // { total, by_type, by_status, by_folder, confirmed }
  const emptyTrashState = () => ({ groups: [], items: 0, size_bytes: 0 });
  let trashData = $state(emptyTrashState());
  let trashRun = 0;
  let loadedFor = null; // non-reactive: only the load effect reads/writes it
  $effect(() => {
    const id = follow.id;
    follow.rev;
    if (!id) {
      pl.clear();
      summary = null;
      trashData = emptyTrashState();
      showTrash = false;
      return;
    }
    if (id !== loadedFor) {
      loadedFor = id;
      pl.clear();
      showTrash = false;
      showUnfiled = false;
      // A case opens where the analyst is working, the way a save dialog does.
      cwd = caseState.current?.work_folder ?? '';
    }
    pl.reload();
    api
      .get(`/api/cases/${id}/catalog/summary`)
      .then((s) => (summary = s))
      .catch(() => (summary = null));
    loadTrash(id);
  });

  async function loadTrash(id) {
    const run = ++trashRun;
    try {
      const listed = await readTrash(id);
      if (run === trashRun && caseState.current?.id === id) trashData = listed;
    } catch {
      if (run === trashRun && caseState.current?.id === id) trashData = emptyTrashState();
    }
  }
  $effect(() => {
    pl.setQuery(query);
  });
  const tree = $derived(buildTree(caseState.current?.folders ?? [], confirmed));
  const allFolders = $derived(flattenPaths(tree));
  const unfiled = $derived(confirmed.filter((e) => !folderOf(e)));
  // Counts from the summary, which covers the whole case; the loaded page alone
  // undercounted every folder of a case past its first 200 items. Accepted rows only,
  // as Files lists them: a suggestion waits in the sidebar, under review.
  const filedCounts = $derived(summary?.confirmed?.by_folder ?? null);
  const countOf = (node) => (filedCounts ? subtreeCountFrom(node, filedCounts) : subtreeCount(node));
  const unfiledTotal = $derived(summary?.confirmed?.unfiled ?? unfiled.length);
  const working = $derived(caseState.current?.work_folder ?? null);

  // ── filters ─────────────────────────────────────────────────────────────────
  // A type, and what nothing points at yet: the same narrowing the sidebar's chips
  // and the Board's "Nothing linked yet" make, asked of the open folder and below.
  // Either one turns the view into a flat result list, as a search does, because a
  // folder tile cannot say how many of its items are of one type.
  let typeFilter = $state(null);
  let unlinkedOnly = $state(false);
  const filtering = $derived(Boolean(typeFilter || unlinkedOnly));
  const chips = $derived(typeChips(summary?.confirmed));
  const fl = createPagedList({
    fetchPage: ({ query: serverQuery, cursor }) =>
      api.get(
        buildCatalogQuery(follow.id, {
          status: 'confirmed',
          query: serverQuery,
          types: typeFilter ? [typeFilter] : null,
          unlinked: unlinkedOnly,
          folder: !showUnfiled && cwd ? cwd : undefined,
          unfiled: showUnfiled,
          recursive: Boolean(!showUnfiled && cwd),
          limit: PAGE,
          cursor,
        })
      ),
  });
  let filteredKey = null; // non-reactive: only the effect below reads/writes it
  $effect(() => {
    const id = follow.id;
    const key = filtering && id
      ? [id, typeFilter, unlinkedOnly, cwd, showUnfiled, follow.rev].join('|')
      : null;
    if (key === filteredKey) return;
    filteredKey = key;
    if (!key) fl.clear();
    else fl.reload();
  });
  $effect(() => {
    fl.setQuery(query);
  });
  const filteredRows = $derived(fl.serverMode ? fl.items : fl.items.filter((e) => matches(e)));
  function clearFilters() {
    typeFilter = null;
    unlinkedOnly = false;
  }

  function tileIcon(e) {
    if (e.type === 'media') {
      const kind = pathInfo.get(e.attrs?.path)?.kind ?? e.attrs?.kind;
      if (kind === 'video') return 'video';
      const ext = e.attrs?.path?.split('.').pop()?.toLowerCase();
      if (ext && VIDEO_EXTS.has(ext)) return 'video';
    }
    return TYPE_ICON[e.type] ?? 'file';
  }
  // Proofs keep their rendered PNG directly at attrs.path rather than in the
  // media thumbnail index. Use it as their preview, while spec-only proofs
  // continue to show the proof icon.
  const tileThumb = (e) => {
    const path = e.attrs?.path;
    if (e.type === 'proof' && typeof path === 'string' && /\.png$/i.test(path)) return path;
    if (e.type === 'compare-session' && typeof path === 'string' && /\.(png|gif)$/i.test(path)) return path;
    // a saved view's preview sits beside its spec
    if ((e.type === 'horizon-view' || e.type === 'map-plate') && typeof e.attrs?.thumb === 'string') return e.attrs.thumb;
    return pathInfo.get(path)?.thumbnail ?? null;
  };

  // ── navigation ──────────────────────────────────────────────────────────────
  let cwd = $state(''); // '' = root ("All")
  let showUnfiled = $state(false);
  let showTrash = $state(false);

  function nodeAt(path) {
    if (!path) return { path: '', children: tree, entities: [] };
    let nodes = tree,
      node = null;
    for (const seg of path.split('/')) {
      node = nodes.find((n) => n.name === seg);
      if (!node) return { path, children: [], entities: [] };
      nodes = node.children;
    }
    return node;
  }

  // Search stays inside the open folder and its subfolders. The root is the
  // one intentional exception: it represents every file.
  let query = $state('');
  const searching = $derived(!!query.trim());
  const total = $derived(
    searching && pl.serverMode ? pl.total : (summary?.total ?? confirmed.length)
  );
  // The server's own index, restated once in `lib/entitySearch.js` rather than
  // spelled out per tool: a bookmark's archived copy is a declared field, so it is
  // searchable here exactly as it is past one page.
  const matches = (e) => matchesEntity(e, query);

  // Sort the current view. The list headers use the same state as the grid
  // selector, so changing view does not silently change the order.
  let sort = $state('name');
  let sortDirection = $state('asc');
  let headerSort = $state(null);
  const SORTS = [
    { id: 'name', label: 'Name A–Z' },
    { id: 'type', label: 'Type' },
    { id: 'recent', label: 'Recent' },
  ];
  const LIST_SORTS = [
    { id: 'name', label: 'Name' },
    { id: 'type', label: 'Type' },
    { id: 'size', label: 'Size' },
    { id: 'recent', label: 'Added' },
  ];
  function onSortSelect(event) {
    sort = event.currentTarget.value;
    sortDirection = sort === 'recent' ? 'desc' : 'asc';
    headerSort = null;
  }
  function setHeaderSort(next) {
    if (headerSort === next) {
      sortDirection = sortDirection === 'asc' ? 'desc' : 'asc';
      return;
    }
    headerSort = next;
    sort = next;
    // Recent is useful in newest-first order; the other columns start low to
    // high, matching the first Name click requested for the list view.
    sortDirection = next === 'recent' ? 'desc' : 'asc';
  }
  function sortFolders(list) {
    if (sort !== 'name') return list;
    const out = [...list].sort((a, b) =>
      a.name.localeCompare(b.name, undefined, { numeric: true, sensitivity: 'base' })
    );
    return sortDirection === 'desc' ? out.reverse() : out;
  }
  function sortEntities(list) {
    return sortFileEntities(list, {
      sort,
      direction: sortDirection,
      sizeOf: (e) => pathInfo.get(e.attrs?.path)?.size ?? null,
    });
  }

  function sortOptionLabel(option) {
    if (option.id === 'name') return `Name ${sort === 'name' && sortDirection === 'desc' ? 'Z–A' : 'A–Z'}`;
    if (option.id === 'recent') return sort === 'recent' && sortDirection === 'asc' ? 'Oldest' : 'Recent';
    return option.label;
  }

  let completeFolderEntities = $state(null);
  let completeFolderLoading = $state(false);
  let completeFolderError = $state(false);
  let completeFolderRun = 0;

  // Query metadata only for rows this view can render. The backend reads the
  // SQLite media index, so opening Files never scans every media sidecar.
  let pathInfo = $state(new Map());
  $effect(() => {
    const id = follow.id;
    follow.rev;
    const rows = completeFolderEntities ?? confirmed;
    const paths = rows
      .filter((entity) => entity.type === 'media' || entity.type === 'capture')
      .map((entity) => entity.attrs?.path)
      .filter(Boolean);
    if (!id) {
      pathInfo = new Map();
      return;
    }
    loadThumbs(id, paths);
  });
  async function loadThumbs(id, paths) {
    try {
      const unique = [...new Set(paths)];
      const batches = [];
      for (let i = 0; i < unique.length; i += 500) {
        batches.push(
          api.post(`/api/cases/${id}/media/metadata`, { paths: unique.slice(i, i + 500) })
        );
      }
      const pages = await Promise.all(batches);
      if (caseState.current?.id !== id) return;
      const next = new Map();
      for (const item of pages.flat()) {
        next.set(item.path, {
          thumbnail: item.thumbnail,
          kind: item.kind,
          size: item.size,
        });
      }
      pathInfo = next;
    } catch {
      if (caseState.current?.id === id) pathInfo = new Map();
    }
  }

  const current = $derived(showUnfiled ? { path: '', children: [], entities: unfiled } : nodeAt(cwd));
  const searchScope = $derived(
    showUnfiled ? unfiled : cwd ? confirmed.filter((e) => isInFolderSubtree(e, cwd)) : confirmed
  );
  const visibleEntities = $derived(
    filtering ? filteredRows : searching ? searchScope.filter(matches) : current.entities
  );
  const completeVisibleEntities = $derived(
    completeFolderEntities === null || filtering
      ? visibleEntities
      : (searching ? completeFolderEntities.filter(matches) : completeFolderEntities)
  );
  // Every row a selection can name. List view renders the whole open folder, so
  // resolving selected ids against the first catalog page alone dropped every
  // row past 200: a delete silently spared them, and a move reported a count it
  // had not moved.
  const selectable = $derived(
    [...new Map([...confirmed, ...(completeFolderEntities ?? []), ...fl.items].map((e) => [e.id, e])).values()]
  );
  const narrowed = $derived(searching || filtering);
  const curFolders = $derived(narrowed ? [] : sortFolders(current.children));
  const curEntities = $derived(sortEntities(completeVisibleEntities));
  const entityOrder = $derived(curEntities.map((e) => e.id));
  const crumbs = $derived(cwd ? cwd.split('/') : []);
  // the Unfiled bucket shows as a tile at the root, even when empty (drop here
  // to unfile). Folder to create a new folder into on empty-space right-click.
  const showRootUnfiled = $derived(cwd === '' && !showUnfiled && !narrowed);
  const ctxParent = $derived(showUnfiled || narrowed ? '' : cwd);

  function openFolder(path) {
    showTrash = false;
    showUnfiled = false;
    cwd = path;
    if (searching && pl.serverMode) pl.reload();
    settlePlace('files', place(), { navigate: true });
  }
  function openUnfiled() {
    showTrash = false;
    showUnfiled = true;
    if (searching && pl.serverMode) pl.reload();
    settlePlace('files', place(), { navigate: true });
  }

  function openTrash() {
    showTrash = true;
    showUnfiled = false;
    cwd = '';
    query = '';
    settlePlace('files', place(), { navigate: true });
  }

  // Where Files is, in the address: each folder opened is a step Back retraces. A
  // folder renamed or removed under it only rewrites the step it is on.
  function place() {
    if (showTrash) return { view: 'trash' };
    if (showUnfiled) return { view: 'unfiled' };
    return { folder: cwd };
  }
  $effect(() => settlePlace('files', place()));
  // A folder renamed or removed since is not there to go back to; its nearest
  // surviving parent is.
  onDestroy(onBackForward('files', (to) => {
    if (to.view === 'trash') openTrash();
    else if (to.view === 'unfiled') openUnfiled();
    else {
      let folder = to.folder ?? '';
      while (folder && !allFolders.includes(folder)) folder = folder.split('/').slice(0, -1).join('/');
      openFolder(folder);
    }
    return true;
  }));

  // ── selection ────────────────────────────────────────────────────────────────
  let selected = $state([]);
  let anchor = null;
  let deleteShortcutPending = false;
  // clear the selection whenever the view changes
  $effect(() => {
    cwd;
    showUnfiled;
    showTrash;
    query;
    selected = [];
    anchor = null;
    viewingId = null;
  });

  // What is open or alone-selected here is what the topbar's Add event seats.
  $effect(() => {
    const id = viewing ?? infoEntityId ?? (selected.length === 1 ? selected[0] : null);
    offerNote('files', curEntities.find((e) => e.id === id) ?? null);
  });
  onDestroy(() => withdrawNote('files'));

  function onTileClick(e, id) {
    const r = toggleSelection(selected, id, { shift: e.shiftKey, meta: e.metaKey || e.ctrlKey }, entityOrder, anchor);
    selected = r.selected;
    anchor = r.anchor;
  }

  function onFilesKeydown(event) {
    if (viewing) return; // the viewer hears its own keys
    if (event.key === 'Escape' && ctx) {
      ctx = null;
      return;
    }
    if (event.key === ' ' && uiState.tool === 'files' && !event.repeat && !renaming && !anyOverlayOpen()) {
      const target = event.target;
      if (target instanceof Element && target.closest('button, a, input, textarea, select, [contenteditable]')) return;
      const id = spaceTarget(selected, anchor);
      if (id && viewerItems.some((item) => item.key === id)) {
        event.preventDefault();
        viewingId = id;
      }
      return;
    }
    if (event.key === 'F2' && uiState.tool === 'files' && selected.length === 1 && !renaming) {
      const entity = curEntities.find((e) => e.id === selected[0]);
      if (entity) {
        event.preventDefault();
        startRename({ kind: 'entity', entity });
      }
      return;
    }
    if (
      event.key !== 'Delete' ||
      event.repeat ||
      uiState.tool !== 'files' ||
      showTrash ||
      !selected.length ||
      confirmState ||
      deleteShortcutPending
    ) {
      return;
    }
    const target = event.target;
    if (
      target instanceof HTMLElement &&
      (target.matches('input, textarea, select') || target.isContentEditable)
    ) {
      return;
    }
    event.preventDefault();
    deleteShortcutPending = true;
    Promise.resolve(askDeleteEntities([...selected])).finally(() => {
      deleteShortcutPending = false;
    });
  }

  // ── marquee (rubber-band) ─────────────────────────────────────────────────────
  let gridEl = $state(null);
  let marquee = $state(null); // {left, top, width, height} in the grid's content space

  function onGridPointerDown(e) {
    if (e.button !== 0) return;
    // List view has no rubber-band; a click on empty space just clears.
    if (view === 'list') {
      if (!e.target.closest('.lrow')) {
        selected = [];
        anchor = null;
      }
      return;
    }
    if (e.target.closest('.tile')) return;
    const rect = gridEl.getBoundingClientRect();
    const additive = e.shiftKey || e.metaKey || e.ctrlKey;
    const base = additive ? [...selected] : [];
    if (!additive) {
      selected = [];
      anchor = null;
    }
    const at = (ev) => ({
      x: ev.clientX - rect.left + gridEl.scrollLeft,
      y: ev.clientY - rect.top + gridEl.scrollTop,
    });
    const start = at(e);
    const move = (ev) => {
      const cur = at(ev);
      const mr = marqueeRect(start.x, start.y, cur.x, cur.y);
      marquee = { left: mr.left, top: mr.top, width: mr.right - mr.left, height: mr.bottom - mr.top };
      selected = [...new Set([...base, ...marqueeHits(tileRects(rect), mr)])];
    };
    const up = () => {
      marquee = null;
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  function tileRects(gridRect) {
    return [...gridEl.querySelectorAll('.tile.entity')].map((el) => {
      const r = el.getBoundingClientRect();
      return {
        id: el.dataset.id,
        left: r.left - gridRect.left + gridEl.scrollLeft,
        top: r.top - gridRect.top + gridEl.scrollTop,
        right: r.right - gridRect.left + gridEl.scrollLeft,
        bottom: r.bottom - gridRect.top + gridEl.scrollTop,
      };
    });
  }

  // ── drag to move ──────────────────────────────────────────────────────────────
  let draggingIds = $state([]);
  const UNFILED = Symbol('unfiled'); // drop-target marker for the Unfiled bucket
  let dropTarget = $state(null); // a folder path, UNFILED, or '' for unfile

  function onTileDragStart(ev, id) {
    if (!selected.includes(id)) {
      selected = [id];
      anchor = id;
    }
    draggingIds = [...selected];
    ev.dataTransfer.effectAllowed = 'move';
    ev.dataTransfer.setData('text/plain', draggingIds.join(','));
  }

  async function dropInto(folder) {
    const ids = draggingIds;
    draggingIds = [];
    dropTarget = null;
    if (!ids.length) return;
    const ents = selectable.filter((e) => ids.includes(e.id));
    // no-op when dropped on the folder they already sit in
    if (ents.every((e) => (folderOf(e) ?? '') === folder)) return;
    try {
      await assignFolderBatch(caseState.current.id, ents, folder);
      await reloadCase();
      selected = [];
      toast(`Moved ${ents.length} item${ents.length > 1 ? 's' : ''}`, 'ok', 1600);
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  // ── folders ────────────────────────────────────────────────────────────────
  let newFolder = $state('');
  // create `leaf` under `parent` ('' = top level); the new path, or null
  async function createFolderAt(parent, leaf) {
    const name = (parent ? `${parent}/` : '') + leaf.trim();
    try {
      await api.post(`/api/cases/${caseState.current.id}/folders`, { name });
      await reloadCase();
      if (parent) expanded[parent] = true; // show where it went
      return name;
    } catch (e) {
      toast(e.message, 'danger');
      return null;
    }
  }
  function createFolder() {
    const leaf = newFolder.trim();
    if (!leaf) return;
    newFolder = '';
    createFolderAt(narrowed || showUnfiled ? '' : cwd, leaf);
  }

  // Removing a folder only clears the filing: the server unfiles every item
  // under it, the ones past the loaded page too, and no file is touched.
  function askDeleteFolder(path) {
    confirmState = {
      ...removeFolderPrompt(path, allFolders),
      action: async () => {
        await removeFolder(caseState.current.id, path);
        if (inSubtree(cwd, path)) cwd = '';
      },
    };
  }

  async function toggleWorkFolder(path) {
    try {
      await setWorkFolder(caseState.current.id, working === path ? null : path);
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  // ── rename (F2 or the menu) ─────────────────────────────────────────────────────
  // One field in place of the name, for an item or a folder. Enter or leaving the
  // field keeps it, Escape drops it.
  // A folder shows twice, in the tree rail and as a tile, so the field opens on the
  // one that was pressed (`inTree`): two fields would take focus from each other,
  // and losing focus keeps the name.
  let renaming = $state(null); // { kind: 'entity', id, value } | { kind: 'folder', path, value, inTree }
  let renameBusy = false;

  function startRename(target) {
    ctx = null;
    renaming = target.kind === 'folder'
      ? { kind: 'folder', path: target.path, value: leafOf(target.path), inTree: Boolean(target.inTree) }
      : { kind: 'entity', id: target.entity.id, value: target.entity.label };
  }

  async function commitRename() {
    const r = renaming;
    if (!r || renameBusy) return;
    renaming = null;
    const caseId = caseState.current.id;
    renameBusy = true;
    try {
      if (r.kind === 'folder') {
        if (r.value.includes('/')) {
          toast('A folder name cannot hold a slash', 'warn');
          return;
        }
        const target = renamedPath(r.path, r.value);
        if (!target) return;
        await renameFolder(caseId, r.path, target);
        if (inSubtree(cwd, r.path)) cwd = target + cwd.slice(r.path.length);
      } else {
        const entity = selectable.find((e) => e.id === r.id);
        if (!entity || !r.value.trim() || r.value.trim() === entity.label) return;
        await renameEntity(caseId, entity, r.value);
        await reloadCase();
      }
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      renameBusy = false;
    }
  }

  function onRenameKey(event) {
    // The field sits inside a tile whose Enter opens it, and the window's Delete
    // and F2 act on the selection: typing a name is none of those.
    event.stopPropagation();
    if (event.key === 'Enter') {
      event.preventDefault();
      commitRename();
    } else if (event.key === 'Escape') {
      event.preventDefault();
      event.stopPropagation();
      renaming = null;
    }
  }
  function focusSelect(node) {
    node.focus();
    node.select();
  }

  // ── delete (irreversible; spells out what it touches) ─────────────────────
  let confirmState = $state(null); // { title, message, detail, impact, confirmLabel, tone, icon, action }
  let confirmBusy = $state(false);

  async function runConfirm() {
    const s = confirmState;
    if (!s) return;
    confirmBusy = true;
    try {
      await s.action();
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      confirmBusy = false;
      confirmState = null;
    }
  }

  async function restoreTrashItem(group) {
    try {
      await restoreGroup(caseState.current.id, group.id);
      toast(`Restored “${group.label}”`, 'ok', 2200);
    } catch (e) {
      toast(e.message, 'danger');
    }
  }

  function askPurgeTrashItem(group) {
    confirmState = {
      title: 'Delete permanently?',
      message: `“${group.label}” will be gone for good.`,
      detail: 'The files will be deleted from disk.',
      confirmLabel: 'Delete permanently',
      tone: 'danger',
      icon: 'trash',
      action: async () => {
        await purgeGroup(caseState.current.id, group.id);
        await reloadCase();
      },
    };
  }

  function askEmptyFilesTrash() {
    const noun = trashData.items === 1 ? 'item' : 'items';
    confirmState = {
      title: 'Empty the trash?',
      message: `${trashData.items} ${noun} will be gone for good.`,
      detail: 'The files will be deleted from disk.',
      confirmLabel: 'Empty the trash',
      tone: 'danger',
      icon: 'trash',
      action: async () => {
        await emptyTrash(caseState.current.id);
        await reloadCase();
      },
    };
  }

  async function askDeleteEntities(ids) {
    const ents = selectable.filter((e) => ids.includes(e.id));
    if (!ents.length) return;
    // The dialog and the route are the trash's, shared with every other surface
    // that deletes several things at once, so one gesture keeps one wording.
    confirmState = {
      ...(entityDeletePrompt(caseState.current.id, ents)),
      action: async () => {
        const caseId = caseState.current.id;
        const result = await deleteEntities(caseId, ents.map((e) => e.id));
        await reloadCase();
        selected = [];
        deletedToast(caseId, result, ents[0].label);
      },
    };
  }

  // ── right-click ───────────────────────────────────────────────────────────────
  // Three menus, by what was pressed. An item (or the selection it is part of):
  // open it, take it to a tool, rename, move, date it, delete. A folder: open,
  // rename, add inside it, import into it, work in it, remove. Empty space: add
  // to the folder on screen. "New folder" and "New folder with selection" swap
  // the menu for a name field rather than opening a dialog.
  //
  // ctx: { x, y, kind: 'entity', ids }
  //    | { x, y, kind: 'folder', parent, isFolder, mode: 'menu' | 'name', withSelection }
  let ctx = $state(null);
  let ctxName = $state('');
  const MENU_W = 230;
  const MENU_H = 360;
  const ENTITY_MENU_H = 540; // a picture's menu, the longest of them
  /** Keep the menu on screen: a press near the right or bottom edge opens it inward. */
  function at(e, height = MENU_H) {
    return {
      x: Math.min(e.clientX, window.innerWidth - MENU_W - 8),
      y: Math.min(e.clientY, Math.max(8, window.innerHeight - height - 8)),
    };
  }
  function openCtx(e, parent, isFolder = false, inTree = false) {
    e.preventDefault();
    e.stopPropagation();
    ctx = { ...at(e), kind: 'folder', parent, isFolder, inTree, mode: 'menu', withSelection: null };
    ctxName = '';
  }
  function ctxNewFolder(withSelection = null) {
    ctx = { ...ctx, kind: 'folder', mode: 'name', withSelection };
    ctxName = '';
  }
  async function ctxCreate() {
    const leaf = ctxName.trim();
    const { parent = '', withSelection = null } = ctx ?? {};
    ctx = null;
    if (!leaf) return;
    const path = await createFolderAt(parent, leaf);
    if (path && withSelection?.length) {
      const ents = selectable.filter((e) => withSelection.includes(e.id));
      try {
        await assignFolderBatch(caseState.current.id, ents, path);
        await reloadCase();
        selected = [];
        toast(`Moved ${ents.length} item${ents.length > 1 ? 's' : ''} to ${leaf}`, 'ok', 1800);
      } catch (e) {
        toast(e.message, 'danger');
      }
    }
  }
  /** Close the menu, then act on what it was opened on. Read before closing:
   *  `ctxEntities` and `ctxOne` follow `ctx` and are empty once it is null. */
  function ctxRun(fn) {
    const held = { ...ctx, entities: ctxEntities, one: ctxOne };
    ctx = null;
    fn(held);
  }

  // right-click on a file tile: select it (unless it's part of the current
  // selection already) and open the file-specific menu instead.
  function openEntityCtx(e, entity) {
    e.preventDefault();
    e.stopPropagation();
    if (!selected.includes(entity.id)) {
      selected = [entity.id];
      anchor = entity.id;
    }
    ctx = { ...at(e, ENTITY_MENU_H), kind: 'entity', ids: [...selected] };
  }
  const ctxEntities = $derived(
    ctx?.kind === 'entity' ? selectable.filter((e) => ctx.ids.includes(e.id)) : []
  );
  const ctxOne = $derived(ctxEntities.length === 1 ? ctxEntities[0] : null);
  const ctxOpenIn = $derived(
    ctxOne && (ctxOne.type === 'media' || ctxOne.type === 'capture') && ctxOne.attrs?.path
      ? openInOptions({ path: ctxOne.attrs.path, kind: mediaKindOf(ctxOne), label: ctxOne.label })
      : []
  );
  // Files holds no origin for a file, so a frame of a video is offered and refused by
  // the server, calmly; a capture is known by its type and never offered.
  const markTarget = (entity) =>
    entity?.type === 'media' && entity.attrs?.path && ['image', 'video'].includes(mediaKindOf(entity))
      ? { path: entity.attrs.path, kind: mediaKindOf(entity) }
      : null;
  const ctxMark = $derived(markTarget(ctxOne));
  const onMap = (e) =>
    e?.type === 'capture' && Number.isFinite(Number(e.attrs?.lat)) && Number.isFinite(Number(e.attrs?.lon));

  function openEntityTile(entity) {
    if (viewerItems.some((item) => item.key === entity.id)) {
      viewingId = entity.id;
      return;
    }
    if (entity.type === 'note') {
      openNotebook(entity.id);
      return;
    }
    if (['compare-session', 'horizon-view', 'horizon-find', 'landmark-search', 'map-plate', 'wall', 'analysis-area', 'analysis-zones', 'analysis-follow-up', 'analysis-run'].includes(entity.type)) {
      openEntity(entity);
      return;
    }
    infoEntityId = entity.id;
  }
  function moveTo(ents) {
    if (ents.length) uiState.moving = ents;
  }
  /** The Add event bar, seated on the item: Files offers what is selected. */
  function addEvent(entity) {
    selected = [entity.id];
    anchor = entity.id;
    uiState.noting = true;
  }

  // ── import into a folder ────────────────────────────────────────────────────
  // The Media Library's import, filed where it was asked for. The origin is asked
  // once for the batch, as there.
  let importInput = $state(null);
  let importFolder = '';
  let pendingImport = $state(null); // { files, folder }
  let importBusy = $state(false);
  function pickImport(folder) {
    importFolder = folder ?? '';
    importInput?.click();
  }
  function onImportPicked(event) {
    const files = [...(event.currentTarget.files ?? [])];
    event.currentTarget.value = '';
    if (files.length) pendingImport = { files, folder: importFolder };
  }
  async function runImport(sourceUrl) {
    if (!pendingImport || importBusy) return;
    importBusy = true;
    const { files, folder } = pendingImport;
    const caseId = caseState.current.id;
    try {
      const { filed, duplicates, failed } = await uploadFiles(caseId, files, sourceUrl);
      for (const refusal of failed) toast(`${refusal.name}: ${refusal.message}`, 'danger');
      const astray = filed.filter((e) => (folderOf(e) ?? '') !== folder);
      if (astray.length) await assignFolderBatch(caseId, astray, folder);
      pendingImport = null;
      await reloadCase();
      if (filed.length) {
        toast(`${filed.length} file${filed.length > 1 ? 's' : ''} filed in ${folder ? leafOf(folder) : 'Unfiled'}`, 'ok');
        revealFiled(folder);
      }
      if (duplicates) toast(`${duplicates} duplicate${duplicates > 1 ? 's' : ''} skipped (same SHA-256)`, 'warn');
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      importBusy = false;
    }
  }

  // ── notes ────────────────────────────────────────────────────────────────
  let noteModal = $state(null); // { folder, title }
  let noteSaving = $state(false);
  function openNewNote(folder) {
    noteModal = { folder: folder ?? '', title: '' };
  }
  async function saveNote() {
    if (!noteModal || !noteModal.title.trim()) {
      toast('Title required', 'warn');
      return;
    }
    noteSaving = true;
    try {
      const note = await createNote(caseState.current.id, noteModal);
      await reloadCase();
      noteModal = null;
      openNotebook(note.id);
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      noteSaving = false;
    }
  }

  // ── bookmarks ────────────────────────────────────────────────────────────
  let bookmarkModal = $state(null); // { folder, title, url, notes }
  let bookmarkSaving = $state(false);
  function openNewBookmark(folder) {
    bookmarkModal = { folder: folder ?? '', title: '', url: '', notes: '' };
  }
  async function saveBookmark() {
    if (!bookmarkModal) return;
    bookmarkSaving = true;
    try {
      await createBookmark(caseState.current.id, bookmarkModal);
      await reloadCase();
      toast('Bookmark saved', 'ok', 1600);
      bookmarkModal = null;
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      bookmarkSaving = false;
    }
  }

  // ── paste ────────────────────────────────────────────────────────────────────
  /**
   * Ctrl+V files what the clipboard holds into the folder being looked at.
   *
   * The only surface here that had no way to take a file at all: its drag and drop
   * moves items between folders, so an image had to go through the Media grid and
   * be filed afterwards. A pasted screenshot and a pasted link now land already
   * filed, which is what this desktop is for.
   */
  let pasted = $state(null);
  let pasteBusy = $state(false);
  $effect(() => {
    if (uiState.tool !== 'files') return;
    return listenForPaste((payload) => {
      pasted ??= resolvePaste('files', payload, { folder: showUnfiled ? '' : cwd });
    });
  });

  /** Show the folder the paste landed in, so it is never filed out of sight. */
  function revealFiled(folder) {
    if (folder) openFolder(folder);
    else openUnfiled();
  }

  async function confirmPaste(resolved) {
    if (pasteBusy || !caseState.current) return;
    pasteBusy = true;
    const { kind, values, payload } = resolved;
    try {
      const caseId = caseState.current.id;
      if (kind === 'image') {
        const result = await pasteImage(caseId, {
          file: payload.file,
          title: values.title,
          sourceUrl: values.source,
        });
        // A duplicate is left where it already sits: the case keeps the copy it has,
        // and refiling it under the folder of this paste would move an item the
        // analyst filed on purpose the first time. A new one may have landed in the
        // work folder, so it is moved whenever the dialog said somewhere else.
        if (!result.duplicate && (values.folder ?? '') !== (folderOf(result.entity) ?? '')) {
          await assignFolder(caseId, result.entity, values.folder ?? '');
        }
        pasted = null;
        await reloadCase();
        if (result.duplicate) {
          toast('Already in the case (same SHA-256)', 'warn');
        } else {
          toast('Image filed', 'ok', 1600);
          revealFiled(values.folder);
        }
      } else {
        await createBookmark(caseId, { ...values, url: payload.url });
        pasted = null;
        await reloadCase();
        toast('Bookmark saved', 'ok', 1600);
        revealFiled(values.folder);
      }
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      pasteBusy = false;
    }
  }

  // ── tree rail ────────────────────────────────────────────────────────────────
  let expanded = $state({});
  const isExpanded = (p) => expanded[p] === true;
  function toggle(p) {
    expanded[p] = !isExpanded(p);
  }

  // ── details ────────────────────────────────────────────────────────────────
  let infoEntityId = $state(null);
  // The panel's fields wait for Save while its connections file themselves, so
  // Escape and the backdrop ask before throwing an edit away.
  let infoDirty = $state(false);
  let infoDiscarding = $state(false);

  function closeInfo() {
    if (infoDirty) infoDiscarding = true;
    else infoEntityId = null;
  }

  // View mode: small/large icon grids, plus a details list with columns. The
  // choice is remembered (lib/viewMode.js).
  let view = $state(loadViewMode('files', 'small'));
  function setView(next) {
    view = next;
    saveViewMode('files', next);
  }

  // ── viewer ───────────────────────────────────────────────────────────────────
  // A double press or Space opens a picture, video or sound full screen, and ←/→
  // walk the ones on screen (components/MediaViewer.svelte). The selection follows,
  // so the file last seen is the one picked once the viewer closes.
  let viewingId = $state(null);
  const viewerItems = $derived(
    (showTrash ? [] : curEntities).map((e) => viewerItem(e, tileThumb(e))).filter(Boolean),
  );
  // A file that left the view (moved, deleted) closes the viewer rather than
  // holding the keys for a viewer nobody sees.
  const viewing = $derived(viewingId && viewerItems.some((item) => item.key === viewingId) ? viewingId : null);
  function viewFile(id) {
    viewingId = id;
    selected = [id];
    anchor = id;
  }
  const dense = $derived(view === 'small');
  const VIEWS = [
    { id: 'small', label: 'Small', icon: 'grid' },
    { id: 'large', label: 'Large', icon: 'image' },
    { id: 'list', label: 'List', icon: 'note' },
  ];

  const tileSize = (e) => pathInfo.get(e.attrs?.path)?.size ?? null;
  function fmtSize(bytes) {
    if (bytes == null) return '—';
    if (bytes >= 1 << 30) return (bytes / (1 << 30)).toFixed(1) + ' GB';
    if (bytes >= 1 << 20) return (bytes / (1 << 20)).toFixed(1) + ' MB';
    if (bytes >= 1 << 10) return (bytes / (1 << 10)).toFixed(0) + ' KB';
    return bytes + ' B';
  }
  // Compact local timestamp (MM-DD HH:mm) from an entity's provenance.
  function fmtAdded(e) {
    const iso = e.provenance?.at;
    if (!iso) return '—';
    const d = new Date(iso);
    if (Number.isNaN(d.getTime())) return '—';
    const p = (n) => String(n).padStart(2, '0');
    return `${p(d.getMonth() + 1)}-${p(d.getDate())} ${p(d.getHours())}:${p(d.getMinutes())}`;
  }

  // An open folder must not show only its share of the first catalog page: a
  // folder of six whose rows sit past the case's first 200 opened on two and a
  // "Show more" for the whole case. Fetch the exact open folder (or Unfiled) in
  // every view. List view also sorts a search, so it fetches every descendant
  // folder then, or the whole case at the root; the grids search through `pl`.
  $effect(() => {
    const id = follow.id;
    follow.rev; // the folders change with it
    const folders = untrack(() => caseState.current?.folders ?? []);
    const needsCompleteList = !filtering && (
      searching ? view === 'list' : Boolean(cwd) || showUnfiled
    );
    if (!id || !needsCompleteList) {
      completeFolderRun += 1;
      completeFolderEntities = null;
      completeFolderLoading = false;
      completeFolderError = false;
      return;
    }

    const folderPaths = cwd && searching
      ? [cwd, ...folders.filter((path) => path.startsWith(`${cwd}/`))]
      : cwd
        ? [cwd]
        : [];
    const scopes = showUnfiled
      ? [{ unfiled: true }]
      : folderPaths.length
        ? folderPaths.map((folder) => ({ folder }))
        : [{}];
    const run = ++completeFolderRun;
    completeFolderEntities = null;
    completeFolderLoading = true;
    completeFolderError = false;

    Promise.all(
      scopes.map((scope) => fetchAllEntities(id, { status: 'confirmed', ...scope }))
    )
      .then((pages) => {
        if (run !== completeFolderRun) return;
        const seen = new Set();
        completeFolderEntities = pages.flat().filter((entity) => {
          if (seen.has(entity.id)) return false;
          seen.add(entity.id);
          return true;
        });
      })
      .catch(() => {
        if (run !== completeFolderRun) return;
        completeFolderError = true;
      })
      .finally(() => {
        if (run === completeFolderRun) completeFolderLoading = false;
      });
  });
</script>

<svelte:window onkeydown={onFilesKeydown} />

<div class="tool">
  <div class="tool-header">
    <span class="sub">Organize your folders</span>
    <div class="spacer"></div>
    {#if showTrash}
      {#if trashData.groups.length}
        <button class="btn btn-danger" onclick={askEmptyFilesTrash}>
          <Icon name="trash" size={14} /> Empty trash
        </button>
      {/if}
    {:else}
      <SearchInput
        bind:value={query}
        placeholder={cwd ? 'Search this folder…' : 'Search all files…'}
        width="160px"
      />
      {#if view !== 'list'}
        <select class="select sort-select" value={sort} onchange={onSortSelect} title="Sort order">
          {#each SORTS as s (s.id)}
          <option value={s.id}>{sortOptionLabel(s)}</option>
          {/each}
        </select>
      {/if}
      <div class="view-switch" role="group" aria-label="View">
        {#each VIEWS as v (v.id)}
          <button
            class="view-btn"
            class:active={view === v.id}
            title={`${v.label} view`}
            aria-pressed={view === v.id}
            onclick={() => setView(v.id)}
          >
            <Icon name={v.icon} size={14} /> {v.label}
          </button>
        {/each}
      </div>
      <span class="bar-sep"></span>
      <form class="new-folder" data-guide="files.new-folder" onsubmit={(e) => { e.preventDefault(); createFolder(); }}>
        <input class="input" placeholder="New folder…" bind:value={newFolder} />
        <button class="btn" type="submit" disabled={!newFolder.trim()}>
          <Icon name="folder" size={14} /> Add
        </button>
      </form>
    {/if}
  </div>

  {#if !caseState.current}
    <NoCase icon="folder" what="organize its files" />
  {:else}
    <div class="workbench">
      <!-- left: folder tree (navigation + drop targets) -->
      <aside class="tree-rail" data-guide="files.tree">
        <div
          class="trow"
          class:active={cwd === '' && !showUnfiled && !showTrash}
          class:dropping={dropTarget === ''}
          role="button"
          tabindex="0"
          onclick={() => openFolder('')}
          onkeydown={(e) => e.key === 'Enter' && openFolder('')}
          oncontextmenu={(e) => openCtx(e, '')}
          ondragover={(e) => { e.preventDefault(); dropTarget = ''; }}
          ondragleave={() => (dropTarget = dropTarget === '' ? null : dropTarget)}
          ondrop={(e) => { e.preventDefault(); dropInto(''); }}
        >
          <Icon name="layers" size={14} />
          <span class="tname">All</span>
          <span class="tcount">{summary?.by_status?.confirmed ?? confirmed.length}</span>
        </div>

        {#each tree as node (node.path)}
          {@render treeNode(node, 0)}
        {/each}

        <!-- Unfiled stays even when empty: a place to drop files back into -->
        <div
          class="trow"
          class:active={showUnfiled}
            class:dropping={dropTarget === UNFILED}
            role="button"
            tabindex="0"
            onclick={openUnfiled}
            onkeydown={(e) => e.key === 'Enter' && openUnfiled()}
            ondragover={(e) => { e.preventDefault(); dropTarget = UNFILED; }}
            ondragleave={() => (dropTarget = dropTarget === UNFILED ? null : dropTarget)}
            ondrop={(e) => { e.preventDefault(); dropInto(''); }}
          >
            <Icon name="file" size={14} />
            <span class="tname">Unfiled</span>
            <span class="tcount">{unfiledTotal}</span>
          </div>

        <div
          class="trow"
          class:active={showTrash}
          role="button"
          tabindex="0"
          onclick={openTrash}
          onkeydown={(e) => e.key === 'Enter' && openTrash()}
        >
          <Icon name="trash" size={14} />
          <span class="tname">Trash</span>
          <span class="tcount">{trashData.items}</span>
        </div>
      </aside>

      <!-- right: the desktop surface -->
      <section class="grid-pane">
        <div class="crumbs">
          <button class="crumb" onclick={() => openFolder('')}>All</button>
          {#if showTrash}
            <Icon name="chevronRight" size={12} />
            <span class="crumb here">Trash</span>
            <span class="trash-summary">{trashData.items} item{trashData.items === 1 ? '' : 's'} · {formatSize(trashData.size_bytes)}</span>
          {:else if showUnfiled}
            <Icon name="chevronRight" size={12} />
            <span class="crumb here">Unfiled</span>
          {:else}
            {#each crumbs as seg, i (i)}
              <Icon name="chevronRight" size={12} />
              {#if i === crumbs.length - 1}
                <span class="crumb here">{seg}</span>
              {:else}
                <button class="crumb" onclick={() => openFolder(crumbs.slice(0, i + 1).join('/'))}>{seg}</button>
              {/if}
            {/each}
          {/if}
          {#if cwd && !showUnfiled && !showTrash}
            <button
              class="work-toggle"
              data-guide="files.work"
              class:on={working === cwd}
              aria-pressed={working === cwd}
              title={working === cwd
                ? 'New files and saved work land here. Press to stop.'
                : 'Make this the work folder: new files and saved work land here'}
              onclick={() => toggleWorkFolder(cwd)}
            >
              <Icon name="pushpin" size={12} /> {working === cwd ? 'Work folder' : 'Work here'}
            </button>
          {/if}
          <div class="spacer"></div>
          {#if selected.length}
            <span class="sel-count">{selected.length} selected</span>
          {/if}
        </div>

        {#if !showTrash && chips.length > 1}
          <div class="filters" role="group" aria-label="Filters" data-guide="files.filters">
            <button class="chip" class:active={!typeFilter} onclick={() => (typeFilter = null)}>All</button>
            {#each chips as chip (chip.type)}
              <button
                class="chip"
                class:active={typeFilter === chip.type}
                aria-pressed={typeFilter === chip.type}
                onclick={() => (typeFilter = typeFilter === chip.type ? null : chip.type)}
              >
                {entityLabel(chip.type)}
                {#if !cwd && !showUnfiled}<span class="n">{chip.count}</span>{/if}
              </button>
            {/each}
            <span class="filters-sep"></span>
            <button
              class="chip"
              class:active={unlinkedOnly}
              aria-pressed={unlinkedOnly}
              title="In the case, and connected to nothing at all"
              onclick={() => (unlinkedOnly = !unlinkedOnly)}
            >
              Nothing linked yet
            </button>
            {#if filtering}
              <button class="clear" onclick={clearFilters}>Clear</button>
            {/if}
          </div>
        {/if}

        {#if showTrash}
          <div class="trash-pane">
            {#if trashData.groups.length}
              {#each trashData.groups as group (group.id)}
                <div class="trash-item">
                  <span class="trash-icon"><Icon name="trash" size={18} /></span>
                  <div class="trash-copy">
                    <strong>{group.label}</strong>
                    <span>
                      {group.item_count} item{group.item_count === 1 ? '' : 's'}
                      · {formatSize(group.size_bytes)}
                      · {group.type}
                    </span>
                  </div>
                  <button class="btn btn-sm" onclick={() => restoreTrashItem(group)}>
                    <Icon name="undo" size={13} /> Restore
                  </button>
                  <button
                    class="btn btn-danger btn-sm"
                    onclick={() => askPurgeTrashItem(group)}
                  >
                    <Icon name="trash" size={13} /> Delete permanently
                  </button>
                </div>
              {/each}
            {:else}
              <div class="grid-empty">
                <Icon name="trash" size={34} />
                <p>Trash is empty.</p>
              </div>
            {/if}
          </div>
        {:else if view === 'list'}
          <!-- Details list: rows with columns (Name · Type · Size · Added). -->
          <!-- svelte-ignore a11y_no_static_element_interactions -->
          <div
            class="list"
            bind:this={gridEl}
            onpointerdown={onGridPointerDown}
            oncontextmenu={(e) => openCtx(e, ctxParent)}
          >
            <div class="lrow lhead" role="row">
              {#each LIST_SORTS as column (column.id)}
                <button
                  class={`lhead-button lcol-${column.id === 'recent' ? 'added' : column.id}`}
                  class:active={headerSort === column.id}
                  type="button"
                  title={`Sort by ${column.label}`}
                  aria-label={`Sort by ${column.label}${headerSort === column.id ? `, ${sortDirection === 'asc' ? 'ascending' : 'descending'}` : ''}`}
                  onclick={() => setHeaderSort(column.id)}
                >
                  {column.label}
                  {#if headerSort === column.id}
                    <Icon name={sortDirection === 'asc' ? 'chevronUp' : 'chevronDown'} size={12} />
                  {/if}
                </button>
              {/each}
            </div>
            {#if completeFolderLoading}
              <div class="list-status" role="status">Loading all files in this folder…</div>
            {:else if completeFolderError}
              <div class="list-status error" role="status">Could not load the complete folder. Showing loaded items.</div>
            {/if}
            {#if !showUnfiled}
              {#each curFolders as node (node.path)}
                <div
                  class="lrow folder"
                  class:dropping={dropTarget === node.path}
                  role="button"
                  tabindex="0"
                  title={node.name}
                  ondblclick={() => openFolder(node.path)}
                  onkeydown={(e) => e.key === 'Enter' && openFolder(node.path)}
                  oncontextmenu={(e) => openCtx(e, node.path, true)}
                  ondragover={(e) => { e.preventDefault(); dropTarget = node.path; }}
                  ondragleave={() => (dropTarget = dropTarget === node.path ? null : dropTarget)}
                  ondrop={(e) => { e.preventDefault(); dropInto(node.path); }}
                >
                  <span class="lcol-name">
                    <Icon name="folder" size={15} />
                    {#if renaming?.kind === 'folder' && !renaming.inTree && renaming.path === node.path}
                      {@render renameField()}
                    {:else}
                      <span class="ltext">{node.name}</span>
                    {/if}
                    {#if working === node.path}<span class="work-pin" title="Work folder"><Icon name="pushpin" size={12} /></span>{/if}
                  </span>
                  <span class="lcol-type">folder</span>
                  <span class="lcol-size">—</span>
                  <span class="lcol-added">{countOf(node)} item{countOf(node) === 1 ? '' : 's'}</span>
                </div>
              {/each}
              {#if showRootUnfiled}
                <div
                  class="lrow folder"
                  class:dropping={dropTarget === UNFILED}
                  role="button"
                  tabindex="0"
                  title="Unfiled"
                  ondblclick={openUnfiled}
                  onkeydown={(e) => e.key === 'Enter' && openUnfiled()}
                  ondragover={(e) => { e.preventDefault(); dropTarget = UNFILED; }}
                  ondragleave={() => (dropTarget = dropTarget === UNFILED ? null : dropTarget)}
                  ondrop={(e) => { e.preventDefault(); dropInto(''); }}
                >
                  <span class="lcol-name"><Icon name="file" size={15} /><span class="ltext">Unfiled</span></span>
                  <span class="lcol-type">—</span>
                  <span class="lcol-size">—</span>
                  <span class="lcol-added">{unfiledTotal} item{unfiledTotal === 1 ? '' : 's'}</span>
                </div>
              {/if}
            {/if}
            {#each completeFolderLoading ? [] : curEntities as e (e.id)}
              <div
                class="lrow entity"
                class:selected={selected.includes(e.id)}
                data-id={e.id}
                draggable="true"
                role="button"
                tabindex="0"
                title={e.label}
                onclick={(ev) => onTileClick(ev, e.id)}
                ondblclick={() => openEntityTile(e)}
                onkeydown={(ev) => ev.key === 'Enter' && openEntityTile(e)}
                oncontextmenu={(ev) => openEntityCtx(ev, e)}
                ondragstart={(ev) => onTileDragStart(ev, e.id)}
                ondragend={() => { draggingIds = []; dropTarget = null; }}
              >
                <span class="lcol-name">
                  {#if tileThumb(e)}
                    <img class="lrow-thumb" src={fileUrl(caseState.current.id, tileThumb(e))} alt="" loading="lazy" />
                  {:else}
                    <Icon name={tileIcon(e)} size={15} />
                  {/if}
                  {#if renaming?.kind === 'entity' && renaming.id === e.id}
                    {@render renameField()}
                  {:else}
                    <span class="ltext">{e.label}</span>
                  {/if}
                </span>
                <span class="lcol-type">{e.type}</span>
                <span class="lcol-size">{fmtSize(tileSize(e))}</span>
                <span class="lcol-added">{fmtAdded(e)}</span>
              </div>
            {/each}
            {#if !completeFolderLoading && !curFolders.length && !curEntities.length && !showRootUnfiled}
              <div class="grid-empty">
                <Icon name="folder" size={34} />
                <p>
                  {#if filtering}Nothing here matches these filters.
                  {:else if searching}No files match “{query.trim()}”.
                  {:else if showUnfiled}Nothing unfiled.
                  {:else}This folder is empty. Drag items here, or right-click to add a subfolder or note.{/if}
                </p>
              </div>
            {/if}
          </div>
        {:else}
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div
          class="grid"
          class:dense
          bind:this={gridEl}
          onpointerdown={onGridPointerDown}
          oncontextmenu={(e) => openCtx(e, ctxParent)}
        >
          {#if !showUnfiled}
            {#each curFolders as node (node.path)}
              <div
                class="tile folder"
                class:dropping={dropTarget === node.path}
                role="button"
                tabindex="0"
                title={node.name}
                ondblclick={() => openFolder(node.path)}
                onkeydown={(e) => e.key === 'Enter' && openFolder(node.path)}
                oncontextmenu={(e) => openCtx(e, node.path, true)}
                ondragover={(e) => { e.preventDefault(); dropTarget = node.path; }}
                ondragleave={() => (dropTarget = dropTarget === node.path ? null : dropTarget)}
                ondrop={(e) => { e.preventDefault(); dropInto(node.path); }}
              >
                <div class="thumb folder-thumb"><Icon name="folder" size={dense ? 26 : 38} /></div>
                {#if renaming?.kind === 'folder' && !renaming.inTree && renaming.path === node.path}
                  {@render renameField()}
                {:else}
                  <span class="tile-name">{node.name}</span>
                {/if}
                {#if working === node.path}
                  <span class="tile-pin" title="Work folder: new files and saved work land here"><Icon name="pushpin" size={12} /></span>
                {/if}
                <span class="tile-sub">{countOf(node)} item{countOf(node) === 1 ? '' : 's'}</span>
              </div>
            {/each}

            {#if showRootUnfiled}
              <div
                class="tile folder"
                class:dropping={dropTarget === UNFILED}
                role="button"
                tabindex="0"
                title="Unfiled"
                ondblclick={openUnfiled}
                onkeydown={(e) => e.key === 'Enter' && openUnfiled()}
                ondragover={(e) => { e.preventDefault(); dropTarget = UNFILED; }}
                ondragleave={() => (dropTarget = dropTarget === UNFILED ? null : dropTarget)}
                ondrop={(e) => { e.preventDefault(); dropInto(''); }}
              >
                <div class="thumb folder-thumb unfiled"><Icon name="file" size={dense ? 26 : 38} /></div>
                <span class="tile-name">Unfiled</span>
                <span class="tile-sub">{unfiledTotal} item{unfiledTotal === 1 ? '' : 's'}</span>
              </div>
            {/if}
          {/if}

          {#if completeFolderLoading}
            <div class="list-status grid-status" role="status">Loading all files in this folder…</div>
          {:else if completeFolderError}
            <div class="list-status grid-status error" role="status">Could not load the complete folder. Showing loaded items.</div>
          {/if}
          {#each completeFolderLoading ? [] : curEntities as e (e.id)}
            <div
              class="tile entity"
              data-guide="files.tile"
              class:selected={selected.includes(e.id)}
              data-id={e.id}
              draggable="true"
              role="button"
              tabindex="0"
              title={e.label}
              onclick={(ev) => onTileClick(ev, e.id)}
              ondblclick={() => openEntityTile(e)}
              onkeydown={(ev) => ev.key === 'Enter' && openEntityTile(e)}
              oncontextmenu={(ev) => openEntityCtx(ev, e)}
              ondragstart={(ev) => onTileDragStart(ev, e.id)}
              ondragend={() => { draggingIds = []; dropTarget = null; }}
            >
              <div class="thumb">
                {#if tileThumb(e)}
                  <img src={fileUrl(caseState.current.id, tileThumb(e))} alt={e.label} loading="lazy" />
                {:else}
                  <Icon name={tileIcon(e)} size={dense ? 24 : 34} />
                {/if}
              </div>
              {#if renaming?.kind === 'entity' && renaming.id === e.id}
                {@render renameField()}
              {:else}
                <span class="tile-name">{e.label}</span>
              {/if}
              <span class="tile-sub">{e.type}</span>
              <button
                class="tile-info btn btn-ghost btn-sm"
                title="Details"
                onclick={(ev) => { ev.stopPropagation(); infoEntityId = e.id; }}
              >
                <Icon name="note" size={13} />
              </button>
            </div>
          {/each}

          {#if !completeFolderLoading && !curFolders.length && !curEntities.length && !showRootUnfiled}
            <div class="grid-empty">
              <Icon name="folder" size={34} />
              <p>
                {#if filtering}Nothing here matches these filters.
                {:else if searching}No files match “{query.trim()}”.
                {:else if showUnfiled}Nothing unfiled.
                {:else}This folder is empty. Drag items here, or right-click to add a subfolder or note.{/if}
              </p>
            </div>
          {/if}

          {#if marquee}
            <div
              class="marquee"
              style="left:{marquee.left}px; top:{marquee.top}px; width:{marquee.width}px; height:{marquee.height}px"
            ></div>
          {/if}
        </div>
        {/if}
        {#if !showTrash && filtering && fl.hasMore}
          <div class="show-more">
            <button class="btn" onclick={() => fl.loadMore()} disabled={fl.loading}>
              {fl.loading ? 'Loading…' : 'Show more'}
            </button>
            <span>Showing {fl.items.length} of {fl.total}</span>
          </div>
        {:else if !showTrash && !filtering && pl.hasMore && completeFolderEntities === null && !completeFolderLoading}
          <div class="show-more">
            <button class="btn" onclick={() => pl.loadMore()} disabled={pl.loading}>
              {pl.loading ? 'Loading…' : 'Show more'}
            </button>
            <span>Showing {confirmed.length} of {total}</span>
          </div>
        {/if}
      </section>
    </div>
  {/if}
</div>

<!-- the name, made editable in place (rename) -->
{#snippet renameField()}
  <!-- svelte-ignore a11y_autofocus -->
  <input
    class="input rename-field"
    aria-label="New name"
    bind:value={renaming.value}
    use:focusSelect
    onkeydown={onRenameKey}
    onblur={commitRename}
    onclick={(e) => e.stopPropagation()}
    ondblclick={(e) => e.stopPropagation()}
    onpointerdown={(e) => e.stopPropagation()}
  />
{/snippet}

<!-- one tree node + subtree (navigation + drop target) -->
{#snippet treeNode(node, depth)}
  <div
    class="trow"
    class:active={!showUnfiled && cwd === node.path}
    class:dropping={dropTarget === node.path}
    style="padding-left: {8 + depth * 14}px"
    role="button"
    tabindex="0"
    onclick={() => openFolder(node.path)}
    onkeydown={(e) => e.key === 'Enter' && openFolder(node.path)}
    oncontextmenu={(e) => openCtx(e, node.path, true, true)}
    ondragover={(e) => { e.preventDefault(); dropTarget = node.path; }}
    ondragleave={() => (dropTarget = dropTarget === node.path ? null : dropTarget)}
    ondrop={(e) => { e.preventDefault(); dropInto(node.path); }}
  >
    {#if node.children.length}
      <span
        class="tchevron"
        role="button"
        tabindex="0"
        title="Expand"
        onclick={(e) => { e.stopPropagation(); toggle(node.path); }}
        onkeydown={(e) => e.key === 'Enter' && (e.stopPropagation(), toggle(node.path))}
      >
        <Icon name={isExpanded(node.path) ? 'chevronDown' : 'chevronRight'} size={12} />
      </span>
    {:else}
      <span class="tchevron spacer-icon"></span>
    {/if}
    <Icon name={isExpanded(node.path) ? 'folderOpen' : 'folder'} size={14} />
    {#if renaming?.kind === 'folder' && renaming.inTree && renaming.path === node.path}
      {@render renameField()}
    {:else}
      <span class="tname">{node.name}</span>
    {/if}
    {#if working === node.path}
      <span class="work-pin" title="Work folder: new files and saved work land here"><Icon name="pushpin" size={12} /></span>
    {/if}
    <span class="tcount">{countOf(node)}</span>
  </div>
  {#if isExpanded(node.path)}
    {#each node.children as child (child.path)}
      {@render treeNode(child, depth + 1)}
    {/each}
  {/if}
{/snippet}

<!-- right-click menu: what can be done to what was pressed -->
{#if ctx}
  <div
    class="ctx-backdrop"
    role="presentation"
    onpointerdown={() => (ctx = null)}
    oncontextmenu={(e) => e.preventDefault()}
  ></div>
  <!-- svelte-ignore a11y_no_static_element_interactions -->
  <div class="ctx-menu" role="menu" tabindex="-1" data-guide="files.menu" style="left:{ctx.x}px; top:{ctx.y}px" onpointerdown={(e) => e.stopPropagation()}>
    {#if ctx.kind === 'entity'}
      <div class="ctx-head">{ctxOne ? ctxOne.label : `${ctxEntities.length} items`}</div>
      {#if ctxOne}
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => openEntity(held.one))}>
          <Icon name="external" size={14} /> Open
        </button>
        {#each ctxOpenIn as option (option.id)}
          <button class="ctx-item" role="menuitem" onclick={() => ctxRun(() => option.run())}>
            <Icon name={option.icon} size={14} /> Open in {TOOL_LABELS[option.id]}
          </button>
        {/each}
        {#if ctxMark}
          <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => markWhole(markTarget(held.one)))}>
            <Icon name={markedWhole(ctxMark.path) ? 'check' : 'pin'} size={14} /> {markedWhole(ctxMark.path) ? 'Marked to geolocate' : 'Mark to geolocate'}
          </button>
        {/if}
        <div class="ctx-sep"></div>
        <button class="ctx-item" role="menuitem" onclick={() => startRename({ kind: 'entity', entity: ctxOne })}>
          <Icon name="edit" size={14} /> Rename <kbd>F2</kbd>
        </button>
      {/if}
      <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => moveTo(held.entities))}>
        <Icon name="move" size={14} /> Move to…
      </button>
      <button class="ctx-item" role="menuitem" onclick={() => ctxNewFolder(ctx.ids)}>
        <Icon name="folder" size={14} /> New folder with {ctxOne ? 'this item' : 'these items'}
      </button>
      {#if !showUnfiled && ctxEntities.some((e) => folderOf(e))}
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => assignFolderBatch(caseState.current.id, held.entities, '').then(reloadCase).catch((e) => toast(e.message, 'danger')))}>
          <Icon name="folderMinus" size={14} /> Move to Unfiled
        </button>
      {/if}
      {#if ctxOne}
        <div class="ctx-sep"></div>
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => addEvent(held.one))}>
          <Icon name="eventAdd" size={14} /> Add event
        </button>
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => openInTimeline(held.one))}>
          <Icon name="clock" size={14} /> Show in Timeline
        </button>
        {#if onMap(ctxOne)}
          <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => gotoCapture(held.one))}>
            <Icon name="crosshair" size={14} /> Show on map
          </button>
        {/if}
        {#if (ctxOne.type === 'media' || ctxOne.type === 'capture') && ctxOne.attrs?.path && !opensInFileManager(ctxOne)}
          <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => showInFolder(held.one))}>
            <Icon name="folderOpen" size={14} /> Show in folder
          </button>
        {/if}
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => (infoEntityId = held.one.id))}>
          <Icon name="info" size={14} /> Details
        </button>
      {/if}
      <div class="ctx-sep"></div>
      <button class="ctx-item danger" role="menuitem" onclick={() => ctxRun((held) => askDeleteEntities(held.ids))}>
        <Icon name="trash" size={14} /> Delete
      </button>
    {:else if ctx.mode === 'name'}
      <div class="ctx-head">
        {ctx.withSelection ? 'New folder with the selection' : 'New folder'}{ctx.parent ? ` in ${leafOf(ctx.parent)}` : ''}
      </div>
      <form onsubmit={(e) => { e.preventDefault(); ctxCreate(); }}>
        <!-- svelte-ignore a11y_autofocus -->
        <input
          class="input"
          placeholder="Folder name…"
          bind:value={ctxName}
          autofocus
          onkeydown={(e) => e.key === 'Escape' && (ctx = null)}
        />
        <button class="btn btn-primary btn-sm" type="submit" disabled={!ctxName.trim()}>Create</button>
      </form>
    {:else}
      <div class="ctx-head">{ctx.parent ? leafOf(ctx.parent) : 'All'}</div>
      {#if ctx.isFolder && ctx.parent}
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => openFolder(held.parent))}>
          <Icon name="folderOpen" size={14} /> Open
        </button>
        <button class="ctx-item" role="menuitem" onclick={() => startRename({ kind: 'folder', path: ctx.parent, inTree: ctx.inTree })}>
          <Icon name="edit" size={14} /> Rename
        </button>
        <div class="ctx-sep"></div>
      {/if}
      <button class="ctx-item" role="menuitem" onclick={() => ctxNewFolder()}>
        <Icon name="folder" size={14} /> {ctx.isFolder && ctx.parent ? 'New subfolder' : 'New folder'}
      </button>
      <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => openNewNote(held.parent))}>
        <Icon name="note" size={14} /> New note
      </button>
      <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => openNewBookmark(held.parent))}>
        <Icon name="link" size={14} /> New bookmark
      </button>
      <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => pickImport(held.parent))}>
        <Icon name="upload" size={14} /> Import files here
      </button>
      {#if ctx.parent}
        <div class="ctx-sep"></div>
        <button class="ctx-item" role="menuitem" onclick={() => ctxRun((held) => toggleWorkFolder(held.parent))}>
          <Icon name="pushpin" size={14} /> {working === ctx.parent ? 'Stop working here' : 'Work in this folder'}
        </button>
      {/if}
      {#if ctx.isFolder && ctx.parent}
        <div class="ctx-sep"></div>
        <button class="ctx-item danger" role="menuitem" onclick={() => ctxRun((held) => askDeleteFolder(held.parent))}>
          <Icon name="folderMinus" size={14} /> Remove folder
        </button>
      {/if}
    {/if}
  </div>
{/if}

<input
  bind:this={importInput}
  type="file"
  multiple
  hidden
  onchange={onImportPicked}
/>
{#if pendingImport}
  <SourceDialog
    count={pendingImport.files.length}
    busy={importBusy}
    onconfirm={runImport}
    onclose={() => (pendingImport = null)}
  />
{/if}

<!-- delete confirmation (entities or a folder) -->
{#if confirmState}
  <ConfirmDialog
    title={confirmState.title}
    message={confirmState.message}
    detail={confirmState.detail}
    impact={confirmState.impact}
    restorable={confirmState.restorable}
    confirmLabel={confirmState.confirmLabel}
    tone={confirmState.tone}
    icon={confirmState.icon}
    busy={confirmBusy}
    onconfirm={runConfirm}
    oncancel={() => (confirmState = null)}
  />
{/if}

<!-- new-note modal (same shape the case sidebar uses) -->
{#if noteModal}
  <Modal title="New note" onclose={() => (noteModal = null)} width="580px">
    <label class="modal-label" for="fnote-title">Title</label>
    <input id="fnote-title" class="input" placeholder="Note title…" bind:value={noteModal.title} />

    <span class="modal-label" style="margin-top:10px">Folder</span>
    <FolderSelect bind:value={noteModal.folder} folders={allFolders} emptyLabel="Unfiled" fresh />

    <div class="modal-row">
      <div style="flex:1"></div>
      <button class="btn" onclick={() => (noteModal = null)}>Cancel</button>
      <button class="btn btn-primary" onclick={saveNote} disabled={noteSaving}>
        {noteSaving ? 'Saving…' : 'Create'}
      </button>
    </div>
  </Modal>
{/if}

<!-- new-bookmark modal: save a link to a web page (no screenshot) -->
{#if bookmarkModal}
  <Modal title="New bookmark" onclose={() => (bookmarkModal = null)} width="580px">
    <label class="modal-label" for="fbm-url">URL</label>
    <input id="fbm-url" class="input" placeholder="https://…" bind:value={bookmarkModal.url} />

    <label class="modal-label" for="fbm-title" style="margin-top:10px">Title</label>
    <input id="fbm-title" class="input" placeholder="Bookmark title…" bind:value={bookmarkModal.title} />

    <span class="modal-label" style="margin-top:10px">Folder</span>
    <FolderSelect bind:value={bookmarkModal.folder} folders={allFolders} emptyLabel="Unfiled" fresh />

    <label class="modal-label" for="fbm-notes" style="margin-top:10px">Notes</label>
    <textarea id="fbm-notes" class="textarea" rows="3" placeholder="Why this page matters…" bind:value={bookmarkModal.notes}></textarea>

    <div class="modal-row">
      <div style="flex:1"></div>
      <button class="btn" onclick={() => (bookmarkModal = null)}>Cancel</button>
      <button class="btn btn-primary" onclick={saveBookmark} disabled={bookmarkSaving}>
        {bookmarkSaving ? 'Saving…' : 'Save'}
      </button>
    </div>
  </Modal>
{/if}

<!-- Ctrl+V: a screenshot or a link, filed into the folder being looked at -->
{#if pasted}
  <PasteDialog
    resolved={pasted}
    folders={allFolders}
    busy={pasteBusy}
    onconfirm={confirmPaste}
    onclose={() => (pasted = null)}
  />
{/if}

<MediaViewer
  caseId={caseState.current?.id}
  items={viewerItems}
  current={viewing}
  onmove={viewFile}
  onclose={() => (viewingId = null)}
/>

<!-- details editor: the shared body, same as the sidebar and Media modal -->
{#if infoEntityId}
  <Modal title="Details" onclose={closeInfo} width="520px">
    <EntityDetails
      entityId={infoEntityId}
      bind:dirty={infoDirty}
      onclose={() => (infoEntityId = null)}
      ondeleted={() => (infoEntityId = null)}
    />
  </Modal>
{/if}

{#if infoDiscarding}
  <ConfirmDialog
    title="Discard changes?"
    message="This item has edits that Save has not taken."
    confirmLabel="Discard"
    icon="alert"
    onconfirm={() => { infoDiscarding = false; infoDirty = false; infoEntityId = null; }}
    oncancel={() => (infoDiscarding = false)}
  />
{/if}

<style>
  /* short of room, the words go first, then New folder takes a second row */
  .tool-header { flex-wrap: wrap; row-gap: 8px; }
  .tool-header .sub { flex: 1 1 0; min-width: 0; overflow: hidden; white-space: nowrap; text-overflow: ellipsis; }
  .tool-header .spacer { flex: 0 0 0; margin-left: -12px; }
  .spacer {
    flex: 1;
  }
  .new-folder {
    display: flex;
    gap: 6px;
  }
  .new-folder .input {
    width: 150px;
    font-size: var(--fs-sm);
  }
  /* The global .select is width:100%; without this the sort control balloons
     across the toolbar. Keep it sized to its content, like the Media bar. */
  .sort-select {
    width: auto;
    flex-shrink: 0;
    font-size: var(--fs-xs);
    padding: 4px 8px;
  }
  .bar-sep {
    width: 1px;
    align-self: stretch;
    margin: 4px 2px;
    background: var(--border);
    flex-shrink: 0;
  }
  .show-more {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 16px 0 4px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }

  /* right-click new-folder menu */
  .ctx-backdrop {
    position: fixed;
    inset: 0;
    z-index: 40;
  }
  .ctx-menu {
    position: fixed;
    z-index: 41;
    width: 230px;
    max-height: calc(100vh - 16px);
    overflow-y: auto;
    padding: 8px;
    background: var(--bg-1);
    border: 1px solid var(--border-strong);
    border-radius: var(--r);
    box-shadow: var(--shadow-2);
  }
  .ctx-head {
    font-size: var(--fs-xs);
    color: var(--text-3);
    margin: 2px 2px 6px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .ctx-menu form {
    display: flex;
    gap: 6px;
  }
  .ctx-menu .input {
    flex: 1;
    font-size: var(--fs-sm);
  }
  .ctx-item {
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    padding: 7px 8px;
    border-radius: var(--r-sm);
    color: var(--text-1);
    font-size: var(--fs-sm);
    text-align: left;
  }
  .ctx-item:hover {
    background: var(--bg-2);
  }
  .ctx-item > :global(svg) {
    color: var(--text-3);
    flex-shrink: 0;
  }
  .ctx-item.danger {
    color: var(--danger, #e5484d);
  }
  .ctx-item.danger > :global(svg) {
    color: inherit;
  }
  .ctx-item kbd {
    margin-left: auto;
    color: var(--text-3);
    font-family: inherit;
    font-size: var(--fs-xs);
  }
  .ctx-sep {
    height: 1px;
    margin: 6px 2px;
    background: var(--border);
  }

  /* new-note modal */
  .modal-label {
    display: block;
    font-size: var(--fs-xs);
    color: var(--text-3);
    margin: 8px 0 4px;
  }
  .modal-row {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 14px;
  }

  .workbench {
    flex: 1;
    min-height: 0;
    display: flex;
  }

  /* left tree rail */
  .tree-rail {
    width: 200px;
    flex-shrink: 0;
    border-right: 1px solid var(--border);
    background: var(--bg-1);
    overflow-y: auto;
    padding: 8px 6px;
  }
  .trow {
    display: flex;
    align-items: center;
    gap: 6px;
    width: 100%;
    padding: 6px 8px;
    border-radius: var(--r-sm);
    border: 1px solid transparent;
    color: var(--text-2);
    font-size: var(--fs-sm);
    cursor: pointer;
    text-align: left;
  }
  .trow:hover {
    background: var(--bg-2);
  }
  .trow.active {
    background: var(--bg-3);
    color: var(--text-1);
  }
  .trow.dropping {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .trow > :global(svg) {
    color: var(--text-3);
    flex-shrink: 0;
  }
  .tchevron {
    display: flex;
    width: 12px;
    flex-shrink: 0;
    color: var(--text-3);
  }
  .tchevron.spacer-icon {
    width: 12px;
  }
  .tname {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .tcount {
    color: var(--text-3);
    font-size: var(--fs-xs);
    font-weight: 600;
  }

  /* right desktop surface */
  .grid-pane {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
  }
  .crumbs {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 8px 16px;
    border-bottom: 1px solid var(--border);
    flex-shrink: 0;
  }
  .crumb {
    font-size: var(--fs-sm);
    color: var(--text-3);
    padding: 2px 4px;
    border-radius: var(--r-sm);
  }
  button.crumb:hover {
    color: var(--text-1);
    background: var(--bg-2);
  }
  .crumb.here {
    color: var(--text-1);
    font-weight: 600;
  }
  .crumbs > :global(svg) {
    color: var(--text-3);
  }
  .trash-summary {
    margin-left: 8px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .work-toggle {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    margin-left: 8px;
    padding: 2px 8px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    color: var(--text-3);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  .work-toggle:hover { color: var(--text-1); border-color: var(--border-strong); }
  .work-toggle.on { color: var(--accent); border-color: var(--accent); background: var(--accent-soft); }
  .work-pin,
  .tile-pin {
    display: inline-flex;
    flex-shrink: 0;
    color: var(--accent);
  }
  .tile-pin { position: absolute; top: 6px; left: 6px; }
  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 4px;
    padding: 8px 16px;
    border-bottom: 1px solid var(--border);
    flex-shrink: 0;
  }
  .filters .chip {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 2px 8px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-2);
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .filters .chip:hover { color: var(--text-1); border-color: var(--border-strong); }
  .filters .chip.active { color: var(--text-1); border-color: var(--accent); background: var(--accent-soft); }
  .filters .n { font-weight: 600; }
  .filters-sep { width: 1px; height: 14px; margin: 0 4px; background: var(--border); }
  .filters .clear { color: var(--text-3); font-size: var(--fs-xs); text-decoration: underline; }
  .filters .clear:hover { color: var(--text-1); }
  .rename-field {
    width: 100%;
    min-width: 0;
    padding: 2px 4px;
    font-size: var(--fs-xs);
  }
  .sel-count {
    font-size: var(--fs-xs);
    color: var(--accent);
    font-weight: 600;
  }

  .trash-pane {
    flex: 1;
    min-height: 0;
    overflow: auto;
    padding: 12px 14px;
  }
  .trash-item {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 12px;
    border-bottom: 1px solid var(--border);
  }
  .trash-icon {
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    flex: 0 0 auto;
    border-radius: var(--r-sm);
    background: var(--bg-2);
    color: var(--text-3);
  }
  .trash-copy {
    display: flex;
    flex: 1;
    min-width: 0;
    flex-direction: column;
    gap: 2px;
  }
  .trash-copy strong {
    overflow: hidden;
    color: var(--text-1);
    font-size: var(--fs-sm);
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .trash-copy span {
    color: var(--text-3);
    font-size: var(--fs-xs);
  }

  /* segmented view switch (Small · Large · List) */
  .view-switch {
    display: flex;
    gap: 2px;
    padding: 2px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-2);
    flex-shrink: 0;
  }
  .view-btn {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 3px 8px;
    border-radius: var(--r-sm);
    color: var(--text-3);
    font-size: var(--fs-xs);
    white-space: nowrap;
  }
  .view-btn:hover {
    color: var(--text-1);
  }
  .view-btn.active {
    background: var(--bg-3);
    color: var(--text-1);
  }

  /* details list view */
  .list {
    flex: 1;
    min-height: 0;
    overflow: auto;
    padding: 6px 8px 14px;
    user-select: none;
  }
  .lrow {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 120px 90px 110px;
    align-items: center;
    gap: 10px;
    padding: 6px 10px;
    border-radius: var(--r-sm);
    border: 1px solid transparent;
    font-size: var(--fs-sm);
    color: var(--text-2);
    cursor: pointer;
  }
  .lrow.lhead {
    position: sticky;
    top: 0;
    z-index: 1;
    background: var(--bg-1);
    color: var(--text-3);
    font-size: var(--fs-xs);
    text-transform: uppercase;
    letter-spacing: 0.06em;
    font-weight: 700;
    cursor: default;
    border-bottom: 1px solid var(--border);
    border-radius: 0;
  }
  .lhead-button {
    display: flex;
    align-items: center;
    min-width: 0;
    gap: 4px;
    padding: 0;
    border: 0;
    background: transparent;
    color: inherit;
    font: inherit;
    letter-spacing: inherit;
    text-align: left;
    text-transform: inherit;
    cursor: pointer;
  }
  .lhead-button:hover,
  .lhead-button.active {
    color: var(--text-1);
  }
  .lhead-button :global(svg) {
    flex-shrink: 0;
  }
  .list-status {
    padding: 5px 10px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .list-status.error {
    color: var(--danger);
  }
  .grid-status {
    grid-column: 1 / -1;
  }
  .lrow.entity:hover,
  .lrow.folder:hover {
    background: var(--bg-1);
  }
  .lrow.entity.selected {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  .lrow.dropping {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .lcol-name {
    display: flex;
    align-items: center;
    gap: 8px;
    min-width: 0;
    color: var(--text-1);
  }
  .lcol-name > :global(svg) {
    color: var(--text-3);
    flex-shrink: 0;
  }
  .lrow-thumb {
    width: 30px;
    height: 24px;
    flex: 0 0 auto;
    border-radius: var(--r-sm);
    object-fit: cover;
    background: var(--bg-2);
  }
  .ltext {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lcol-type,
  .lcol-size,
  .lcol-added {
    font-size: var(--fs-xs);
    color: var(--text-3);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .grid {
    position: relative;
    flex: 1;
    min-height: 0;
    overflow: auto;
    padding: 14px 16px;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(140px, 1fr));
    gap: 12px;
    align-content: start;
    user-select: none;
  }
  .grid.dense {
    grid-template-columns: repeat(auto-fill, minmax(96px, 1fr));
    gap: 8px;
  }

  .tile {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 4px;
    padding: 8px 6px;
    border-radius: var(--r);
    border: 1px solid transparent;
    position: relative;
    cursor: pointer;
  }
  .tile:hover {
    background: var(--bg-1);
  }
  .tile.folder:hover {
    border-color: var(--border-strong);
  }
  .tile.entity.selected {
    background: var(--accent-soft);
    border-color: var(--accent);
  }
  .tile.dropping {
    border-color: var(--accent);
    background: var(--accent-soft);
  }
  .thumb {
    width: 100%;
    aspect-ratio: 1 / 1;
    border-radius: var(--r-sm);
    background: var(--bg-2);
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--text-3);
    overflow: hidden;
  }
  .grid:not(.dense) .thumb {
    aspect-ratio: 4 / 3;
  }
  .thumb img {
    width: 100%;
    height: 100%;
    object-fit: cover;
  }
  .folder-thumb {
    background: transparent;
    color: var(--accent);
  }
  .folder-thumb.unfiled {
    color: var(--text-3);
  }
  .tile-name {
    font-size: var(--fs-xs);
    color: var(--text-1);
    max-width: 100%;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    text-align: center;
  }
  .tile-sub {
    font-size: 10px;
    color: var(--text-3);
  }
  .tile-info {
    position: absolute;
    top: 4px;
    right: 4px;
    opacity: 0;
    background: rgba(16, 16, 16, 0.6);
    backdrop-filter: blur(3px);
  }
  .tile.entity:hover .tile-info {
    opacity: 1;
  }

  .marquee {
    position: absolute;
    border: 1px solid var(--accent);
    background: var(--accent-soft);
    pointer-events: none;
    z-index: 3;
  }
  .grid-empty {
    grid-column: 1 / -1;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    padding: 48px 0;
    color: var(--text-3);
    font-size: var(--fs-sm);
  }
</style>
