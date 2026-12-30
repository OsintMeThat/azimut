<script>
  /**
   * The selection editor for any artifact (docs/UI.md §4): preview, provenance,
   * the derivation chain, and an inline title/notes/folder editor with the
   * open/delete actions. One body, two homes — the case sidebar's Details
   * section and the Media Library's info modal both render this, so the two can
   * never drift apart again.
   *
   * Driven by an entity id: the live entity is derived from the open case, so a
   * reload after Save (or a folder move) shows the fresh object with no prop
   * juggling. Clicking a chain row walks the details to that entity in place.
   */
  import { api } from '../lib/api.js';
  import { fileUrl } from '../lib/fileUrl.js';
  import { caseState, fmtCoords, reloadCase, toast, uiState } from '../lib/state.svelte.js';
  import { buildTree, flattenPaths, folderOf } from '../lib/folderTree.js';
  import { assignFolder as fileEntity } from '../lib/filing.js';
  import {
    entityFamily,
    entityFields,
    entityIdentityLabel,
    entityIdentityPlaceholder,
    entityLabel,
    hasImageGallery,
    loadEntityTypes,
  } from '../lib/entityTypes.svelte.js';
  import { entityIcon } from '../lib/entityIcon.js';
  import { confidenceLine, countLines, noteLines } from '../lib/tally.js';
  import {
    loadRelationTypes,
    relatableTypes,
    relationAction,
    saveRelation,
  } from '../lib/relations.svelte.js';
  import {
    openEntity,
    opensInFileManager,
    showInFolder,
    gotoCapture,
    gotoPoint,
    ENTITY_TOOL,
  } from '../lib/navigate.js';
  import { pollWhile } from '../lib/poll.js';
  import { canStateSource, sourceProblem } from '../lib/statedSource.js';
  import { deletedToast, FILE_BACKED, RESTORABLE } from '../lib/trash.js';
  import { postTarget, proofPostLines } from '../lib/post.js';
  import { verifyLinks } from '../lib/maplinks.js';
  import Icon from './Icon.svelte';
  import SubjectActions from './SubjectActions.svelte';
  import ConfirmDialog from './ConfirmDialog.svelte';
  import FolderSelect from './FolderSelect.svelte';
  import AttrFields from './AttrFields.svelte';
  import ClaimConnections from './ClaimConnections.svelte';
  import ClaimReferences from './ClaimReferences.svelte';
  import RelationList from './RelationList.svelte';
  import RelationPicker from './RelationPicker.svelte';
  import EntityImages from './EntityImages.svelte';
  import EntityTime from './EntityTime.svelte';
  import EntitySummary from './EntitySummary.svelte';
  import NoteCitations from './NoteCitations.svelte';
  import ShownIn from './ShownIn.svelte';
  import { SEEN_TYPES } from '../lib/proofSeen.js';
  import { citeInNote } from '../lib/notes/noteDock.svelte.js';
  import { followCase } from '../lib/caseFollow.svelte.js';

  const follow = followCase(); // held still while the tool it stands in is hidden

  let {
    entityId,
    onclose,
    ondeleted,
    previewActions,
    // Whether the fields hold edits Save has not taken. Read by the hosts that can
    // be closed out from under the panel — a modal answers Escape and its backdrop,
    // and throwing a half-typed field away without a word is not a close.
    dirty = $bindable(false),
  } = $props();

  // Chain rows walk the details to another entity in place; that override sticks
  // until the host selects a different entity, when it clears back to the prop.
  let walkedId = $state(null);
  let lastProp; // seeded on the first effect run
  $effect(() => {
    if (entityId !== lastProp) {
      lastProp = entityId;
      walkedId = null;
    }
  });
  const currentId = $derived(walkedId ?? entityId);

  // The entity and its derivation chain come from the bounded chain endpoint
  // (Step 5), not the whole graph: fetched for the selected/walked id and
  // refetched after a reload, guarded so a stale response can't overwrite a
  // newer selection.
  let chainData = $state(null); // { entity, sources, lost, dependents, empty }
  let chainSeq = 0;
  const entity = $derived(chainData?.entity ?? null);
  const chain = $derived(chainData);

  $effect(() => {
    const id = currentId;
    const cid = follow.id;
    follow.rev; // refetch after a save / delete / folder move
    const mySeq = ++chainSeq;
    if (!id || !cid) {
      chainData = null;
      return;
    }
    api
      .get(`/api/cases/${cid}/entities/${id}/chain`)
      .then((c) => { if (mySeq === chainSeq) chainData = c; })
      .catch(() => { if (mySeq === chainSeq) chainData = null; });
  });

  const allFolders = $derived(flattenPaths(buildTree(caseState.current?.folders ?? [], [])));

  // Every type gets the title/notes editor — a list of which ones did was a list
  // that drifted: none of the hand-made types were on it, so a claim created on the
  // board opened with a title nobody could correct. A capture and a media commit
  // through their own tool's route, which writes the sidecar; everything else
  // patches the entity.

  // ── resolved listing item (media/satellite) + editable fields ──────────────
  let infoData = $state(null);
  // Where the capture's imagery can be checked outside the app: its point at its Wayback
  // release, or on its Sentinel pass's day, as a printed note's sources list it.
  const verify = $derived(
    entity?.type === 'capture' && infoData
      ? verifyLinks({
          provider: infoData.provider,
          lat: infoData.lat,
          lon: infoData.lon,
          zoom: infoData.zoom,
          day: infoData.imagery_date ? `${infoData.imagery_date}${infoData.imagery_exact === false ? '~' : ''}` : '',
        })
      : [],
  );
  let infoLoading = $state(false);
  let infoTitle = $state('');
  let infoNotes = $state('');
  let infoFolder = $state('');
  // Only ever shown for a file the analyst brought in: an origin the bytes cannot
  // state, and that the import may have gone past without anyone typing.
  let infoSource = $state('');
  let infoSaving = $state(false);
  let seededId = null; // the id whose fields are currently loaded
  let seededFields = 0; // declared fields the registry knew when they were loaded

  // The declared fields of this type (ONTOLOGY §2), edited through AttrFields and
  // committed with Save like the title and the notes. Only declared keys are held
  // here, so a save can never disturb the geometry or sidecar keys a tool wrote.
  let infoAttrs = $state({});

  // What was on screen when the fields were last seeded or saved. Everything above
  // waits for Save while the connections file themselves, so the panel has to be
  // able to say whether closing it would lose anything.
  let baseline = $state(null);

  function snapshot() {
    baseline = {
      title: infoTitle,
      notes: infoNotes,
      folder: infoFolder,
      source: infoSource,
      attrs: { ...infoAttrs },
    };
  }

  function changed() {
    if (!baseline) return false;
    if (infoTitle !== baseline.title) return true;
    if (infoNotes !== baseline.notes) return true;
    if (infoFolder !== baseline.folder) return true;
    if (infoSource !== baseline.source) return true;
    const keys = new Set([...Object.keys(baseline.attrs), ...Object.keys(infoAttrs)]);
    for (const key of keys) {
      if ((baseline.attrs[key] ?? null) !== (infoAttrs[key] ?? null)) return true;
    }
    return false;
  }

  // Plain (untracked) mirror of the same answer: the seeding effect below has to
  // ask "has anything been typed" without subscribing to every keystroke.
  let dirtyNow = false;

  $effect(() => {
    dirty = changed();
    dirtyNow = dirty;
  });

  // Every entity uses the same three readings. Keeping profile fields out of
  // Connections also means Time can be opened without walking past unrelated rows.
  let tab = $state('info');
  $effect(() => {
    currentId; // a different entity opens on its own terms
    tab = 'info';
  });


  // The resolved item when there is one, and the entity's own pointer otherwise: a
  // file action must not disappear because the browse index read came back empty.
  const detailsFilePath = $derived(
    infoData?.path ??
      (entity?.type === 'capture' || entity?.type === 'media' ? entity.attrs?.path : null)
  );
  // A document, a scan, a spreadsheet: no preview above, no tool to reopen it in,
  // so the one action that helps is the folder it sits in.
  const inFileManager = $derived(opensInFileManager(entity));

  // A file the analyst brought in gets a Source field; one a tool fetched or made
  // shows the origin it recorded, as a fact, in the rows above.
  const sourceEditable = $derived(entity?.type === 'media' && canStateSource(infoData));
  const sourceIssue = $derived(sourceEditable ? sourceProblem(infoSource) : '');

  $effect(() => {
    const e = entity;
    follow.rev; // re-resolve preview/metadata after a reload…
    if (!e) {
      infoData = null;
      seededId = null;
      return;
    }
    const firstSeed = seededId !== e.id; // …but only re-seed fields on a new selection
    const fields = entityFields(e.type);
    // The vocabulary is fetched, so it can land *after* this panel opened — most
    // visibly when the first request failed and the retry this component fires lands
    // a moment later. Seeding is keyed on the entity, so without this the declared
    // fields would render "Unknown" over an entity that holds a radius, a plate or a
    // grade. Only when none were seeded yet, and only over an untouched panel: a
    // late registry must never land on top of what the analyst has already typed.
    const lateRegistry = !firstSeed && seededFields === 0 && fields.length > 0 && !dirtyNow;
    if (firstSeed || lateRegistry) {
      seededId = e.id;
      seededFields = fields.length;
      if (firstSeed) {
        infoTitle = e.label ?? '';
        infoNotes = e.attrs?.notes ?? '';
        infoFolder = folderOf(e) ?? '';
        infoSource = '';
        infoData = null;
      }
      infoAttrs = Object.fromEntries(fields.map((f) => [f.key, e.attrs?.[f.key] ?? null]));
      snapshot();
    }
    resolve(e, firstSeed);
  });

  /** The file behind an entity, with everything the sidecar holds.
   *
   *  A media file is read one at a time: the metadata dumps this panel shows
   *  (EXIF, video fields) are hundreds of rows each and are deliberately kept out
   *  of the browse index, so asking for the whole list would neither carry them
   *  nor be cheap. A capture still comes off the satellite list, which is small
   *  and has no per-item read.
   *
   *  ``quiet`` re-reads without the loading banner: the enrichment poll below
   *  calls this every 1.5s, and flashing "Loading…" at someone reading the panel
   *  would look like a fault rather than a background job finishing. */
  async function resolve(e, seedFields, quiet = false) {
    const path = e.attrs?.path;
    if (!path || (e.type !== 'media' && e.type !== 'capture')) {
      infoData = null;
      return;
    }
    const cid = caseState.current.id;
    if (!quiet) infoLoading = true;
    try {
      const found =
        e.type === 'media'
          ? await api.get(`/api/cases/${cid}/media/item?path=${encodeURIComponent(path)}`)
          : (await api.get(`/api/cases/${cid}/satellite`)).find((m) => m.path === path);
      if (seededId !== e.id) return; // selection moved on mid-fetch
      infoData = found ?? null;
      if (infoData && seedFields) {
        infoTitle = infoData.title ?? e.label ?? '';
        infoNotes = infoData.notes ?? infoNotes;
        infoSource = canStateSource(infoData) ? (infoData.source?.url ?? '') : '';
        // the sidecar is what the fields now hold, so it is what they are compared
        // against — otherwise the panel would open already reading as edited
        snapshot();
      }
    } catch {
      // a failed quiet re-read keeps what is on screen: the panel is being read,
      // and blanking it because one poll missed would lose the analyst's place
      if (!quiet) infoData = null;
    } finally {
      infoLoading = false;
    }
  }

  // Enrichment runs in a job, so a file opened moments after its import has no
  // metadata to show yet. The Media Library's own poll covers the modal it hosts,
  // but this body also lives in the case sidebar, where nothing else is watching:
  // import, switch to Satellite, open the file from the sidebar, and the EXIF
  // section would sit empty until something unrelated reloaded the case. The file
  // itself reports the job's state, so poll on that and stop when it settles.
  const enriching = $derived(
    infoData?.enrich_state === 'queued' || infoData?.enrich_state === 'running'
  );

  $effect(() => {
    if (!enriching || !entity) return;
    return pollWhile(() => enriching, () => resolve(entity, false, true), 1500);
  });

  // Connections have their own explicit composer. They are graph statements, not
  // unsaved text fields, so waiting on the panel-wide Save made the Add action feel
  // broken and let a mention masquerade as a relation.
  let connectionComposer = $state(null); // 'relation' | 'mention' | null
  let connectionSaving = $state(false);
  loadRelationTypes();
  loadEntityTypes();
  const relationTargetTypes = $derived(
    entity ? relatableTypes(entity, 'relation') : []
  );
  const mentionTargetTypes = $derived(
    entity ? relatableTypes(entity, 'mention') : []
  );
  const canRelate = $derived(relationTargetTypes.length > 0);
  const canMention = $derived(mentionTargetTypes.length > 0);
  const relationTargetHint = $derived(
    `Relate this to: ${relationTargetTypes.map(entityLabel).join(', ')}.`
  );
  const mentionTargetHint = $derived(
    `Mentions connect this with: ${mentionTargetTypes.map(entityLabel).join(', ')}.`
  );
  const declaredFields = $derived(entity ? entityFields(entity.type) : []);
  const identityLabel = $derived(entity ? entityIdentityLabel(entity.type) : 'Title');
  const identityPlaceholder = $derived(
    entity ? entityIdentityPlaceholder(entity.type) : 'What to call it'
  );

  /**
   * The point this entity sits on, for the types that carry one.
   *
   * Read off `lat`/`lon` rather than off the `coords` string the map save wrote:
   * that string only exists when a tool minted it, so a place promoted from a
   * sheet column held its point and showed nothing. Reading the pair also renders
   * it in the format the analyst chose, where the stored string is frozen decimal
   * degrees. The string is still the fallback, for a record that has one and no pair.
   */
  const coordText = $derived(
    fmtCoords(entity?.attrs?.lat, entity?.attrs?.lon) || entity?.attrs?.coords || ''
  );
  const ordinaryRelations = $derived(
    (chain?.relations ?? []).filter((row) => relationAction(row.link.type) === 'relation')
  );
  const mentionRelations = $derived(
    (chain?.relations ?? []).filter((row) => relationAction(row.link.type) === 'mention')
  );
  const claimRelations = $derived(
    (chain?.relations ?? []).filter((row) => relationAction(row.link.type) === 'claim')
  );
  const hasRelations = $derived(Boolean(chain?.relations?.length));
  const lineageCount = $derived(
    (chain?.sources?.length ?? 0) +
      (chain?.lost?.length ?? 0) +
      (chain?.dependents?.length ?? 0)
  );
  const lineageLabel = $derived(
    entity?.type === 'inspect-session' ? 'Depends on & used by' : 'Made from & used by'
  );

  // Where the chain puts this entity (ONTOLOGY §3). Its own request, and only once
  // the Connections tab is on screen: the walk reaches further than the chain's one hop,
  // and the panel opens on Info, so clicking through a list of rows never pays for it.
  let placement = $state(null); // { points, truncated }
  let placeSeq = 0;
  const placedPoints = $derived(placement?.points ?? []);

  $effect(() => {
    const id = currentId;
    const cid = follow.id;
    const wanted = tab === 'connections';
    follow.rev; // a save can add or drop a panel, and with it a point
    const mySeq = ++placeSeq;
    if (!id || !cid || !wanted) {
      placement = null;
      return;
    }
    api
      .get(`/api/cases/${cid}/entities/${id}/placement`)
      .then((p) => { if (mySeq === placeSeq) placement = p; })
      .catch(() => { if (mySeq === placeSeq) placement = null; });
  });

  /**
   * What the statements about this entity come to (`engine/tally.py`).
   *
   * The panel already lists the claims pointing here; it never added them up, so
   * *how many of these were destroyed* was a question the analyst answered by reading
   * four rows and doing the arithmetic. Read on the same terms as the placement
   * beside it — its own request, only once Connections is on screen, and re-read
   * after a save, since editing a statement changes what the case says.
   *
   * Over the whole case rather than any filter: this is a fact about the row, and a
   * number that quietly obeyed a narrowing set on another screen would be a different
   * number under the same words. 404 means nothing states anything about it, which is
   * an ordinary answer here rather than an error.
   */
  let stated = $state(null);
  let statedSeq = 0;

  $effect(() => {
    const id = currentId;
    const cid = follow.id;
    const wanted = tab === 'connections';
    follow.rev;
    const mySeq = ++statedSeq;
    if (!id || !cid || !wanted) {
      stated = null;
      return;
    }
    api
      .get(`/api/cases/${cid}/entities/${id}/tally`)
      .then((row) => { if (mySeq === statedSeq) stated = row; })
      .catch(() => { if (mySeq === statedSeq) stated = null; });
  });

  /** The condition and confidence words, from the served registry rather than a list
   *  kept here, exactly as the Board's own tally reads them. */
  const claimReads = $derived.by(() => {
    const reads = {};
    for (const field of entityFields('claim')) {
      for (const option of field.options ?? []) reads[option.value] = option.label;
    }
    return (value) => reads[value] ?? value;
  });

  /** One point, written the way every other coordinate row in this panel writes one. */
  function pointText(point) {
    return fmtCoords(point.lat, point.lon);
  }

  $effect(() => {
    currentId; // a different entity means a different subject
    connectionComposer = null;
  });

  /** Follow a connection or a lineage row, keeping unsaved fields.
   *
   *  Walking replaces what the panel is showing, so it loses a half-typed field
   *  exactly the way closing does — and this one used to happen on a single click
   *  with nothing said. */
  let pendingWalk = $state(null);

  function walkTo(id) {
    if (dirty) pendingWalk = id;
    else walkedId = id;
  }

  /**
   * The entity already holding the identifier this one is being renamed onto.
   *
   * The create form has warned about this since it shipped; renaming did not, and
   * renaming is the half where it actually happens — an account filed as a bare
   * handle gets its `@` typed in a week later, and the case quietly holds the same
   * profile twice. Same route, same comparison (`entities.identity_key`), and it
   * warns rather than refusing for the same reason it does there: merging is not
   * shipped, so a refusal would leave the value nowhere to go.
   */
  let twin = $state(null);
  $effect(() => {
    const label = infoTitle.trim();
    const kind = entity?.type;
    const caseId = caseState.current?.id;
    // Unchanged is not a duplicate, and `ignore` covers the rest: an entity is never
    // its own twin, however the label is spelled on the way through.
    if (!label || !kind || !caseId || entityFamily(kind) !== 'identifier') {
      twin = null;
      return;
    }
    let live = true;
    const timer = setTimeout(() => {
      api
        .get(
          `/api/cases/${caseId}/entities/twin?${new URLSearchParams({
            type: kind,
            label,
            ignore: entity.id,
          })}`
        )
        .then((body) => {
          if (live) twin = body.entity ?? null;
        })
        .catch(() => {
          if (live) twin = null;
        });
    }, 250);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  });

  /** Accept a proposal from here as well as from the board: a suggestion is often
   *  read before it is settled, and the panel is where it is read. Its suggested
   *  relations are confirmed with it, which is the API's own invariant. */
  let confirming = $state(false);

  async function confirmEntity() {
    if (!entity || confirming) return;
    confirming = true;
    try {
      await api.patch(`/api/cases/${caseState.current.id}/entities/${entity.id}`, {
        status: 'confirmed',
      });
      await reloadCase();
      toast('Confirmed', 'ok', 1600);
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      confirming = false;
    }
  }

  async function addConnection(choice) {
    if (!entity || connectionSaving) return;
    connectionSaving = true;
    try {
      await saveRelation(caseState.current.id, entity.id, choice);
      await reloadCase();
      toast(connectionComposer === 'mention' ? 'Mention added' : 'Relation added', 'ok', 1600);
      connectionComposer = null;
    } catch (e) {
      toast(e.message, 'danger');
      throw e; // keep the composer open so the selection is not lost
    } finally {
      connectionSaving = false;
    }
  }

  /**
   * A place says how tightly it is pinned once (ONTOLOGY §2).
   *
   * A radius is a circle and a footprint is the shape itself, the map draws one of
   * them, and the store refuses to hold both — so a radius typed over a traced shape
   * is a request to drop the shape. It is somebody's traced work, so it is asked for
   * rather than quietly overwritten on the way past.
   *
   * Only when this panel is what changed one of them, which is the same reading the
   * store takes: a place written before the rule holds both, and saving its notes is
   * not the moment to make anyone choose.
   */
  const precisionClash = $derived(
    entity?.type === 'place' &&
      Boolean(infoAttrs.radius_m) &&
      Boolean(infoAttrs.footprint) &&
      (infoAttrs.radius_m !== baseline?.attrs?.radius_m ||
        infoAttrs.footprint !== baseline?.attrs?.footprint)
  );
  let dropping = $state(false);

  function askSave() {
    if (precisionClash) dropping = true;
    else saveInfo();
  }

  async function saveInfo() {
    if (!entity || infoSaving) return;
    infoSaving = true;
    const cid = caseState.current.id;
    try {
      // A capture and a media are saved through their own tool's route, which
      // writes the sidecar and carries the title and the notes only. Neither type
      // declares fields, so nothing is dropped here — and `tests/test_entities.py`
      // fails the day one does, rather than letting a typed field vanish on Save.
      if (entity.type === 'capture') {
        await api.patch(`/api/cases/${cid}/satellite`, {
          path: entity.attrs.path, title: infoTitle, notes: infoNotes,
        });
      } else if (entity.type === 'media') {
        await api.patch(`/api/cases/${cid}/media`, {
          path: entity.attrs.path, title: infoTitle.trim(), notes: infoNotes,
          // Sent only where it can be stated, so a Save on a download or a
          // derivative never asks the route to touch what a tool recorded.
          ...(sourceEditable ? { source_url: infoSource.trim() } : {}),
        });
      } else {
        await api.patch(`/api/cases/${cid}/entities/${entity.id}`, {
          label: infoTitle.trim() || entity.label,
          // The backend merges attrs, so sending the declared fields beside the
          // notes leaves every other key the tool wrote exactly where it was.
          attrs: { notes: infoNotes.trim(), ...infoAttrs },
        });
      }
      if ((infoFolder.trim() || '') !== (folderOf(entity) ?? '')) {
        await fileEntity(cid, entity, infoFolder.trim());
      }
      await reloadCase();
      snapshot(); // what is on screen is now what the case holds
      toast('Saved', 'ok', 1600);
    } catch (e) {
      toast(e.message, 'danger');
    } finally {
      infoSaving = false;
    }
  }

  // ── delete everywhere (recoverable from the case trash) ───────────────────
  let confirmState = $state(null);
  let confirmBusy = $state(false);

  function askDeleteEverywhere() {
    const e = entity;
    if (!e) return;
    // The authoritative plan is the backend's; the dialog asks it what the delete
    // touches rather than mirroring the whole graph client-side.
    confirmState = {
      title: 'Delete everywhere?',
      message: `“${e.label}” will be removed from the case and its tool.`,
      detail: FILE_BACKED.has(e.type)
        ? 'Moves the item and its files to the case trash.'
        : 'Moves the item to the case trash.',
      impact: { caseId: caseState.current.id, ids: [e.id] },
      restorable: RESTORABLE,
      action: async () => {
        const caseId = caseState.current.id;
        const result = await api.del(`/api/cases/${caseId}/entities/${e.id}`);
        await reloadCase();
        deletedToast(caseId, result, e.label);
        ondeleted?.();
      },
    };
  }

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

  function fmtSize(bytes) {
    if (bytes == null) return '';
    if (bytes >= 1 << 30) return (bytes / (1 << 30)).toFixed(1) + ' GB';
    if (bytes >= 1 << 20) return (bytes / (1 << 20)).toFixed(1) + ' MB';
    if (bytes >= 1 << 10) return (bytes / (1 << 10)).toFixed(0) + ' KB';
    return bytes + ' B';
  }

  /** The pair EXIF or a video probe carried, read on the same terms as every other
   *  coordinate in this panel. */
  function gpsText(gps) {
    return fmtCoords(gps?.lat, gps?.lon);
  }
</script>

{#if entity}
  <div class="ed">
    {#if infoLoading}
      <div class="info-loading">Loading…</div>
    {/if}

    <EntitySummary caseId={caseState.current.id} {entity} {onclose} />

    <div class="ed-tabs" role="tablist" aria-label="Details sections">
      <button
        class="ed-tab" class:on={tab === 'info'} role="tab" aria-selected={tab === 'info'}
        title="Identity, profile and file metadata"
        onclick={() => (tab = 'info')}
      >Info</button>
      <button
        class="ed-tab" class:on={tab === 'connections'} role="tab" aria-selected={tab === 'connections'}
        title="Relations, claims and lineage"
        onclick={() => (tab = 'connections')}
      >Connections</button>
      <button
        class="ed-tab" class:on={tab === 'time'} role="tab" aria-selected={tab === 'time'}
        title="Dates and dated claims"
        onclick={() => (tab = 'time')}
      >Time</button>
    </div>

    {#if chainData?.merged_from}
      <p class="merged-notice" role="status"><bdi>{chainData.merged_from.label}</bdi> · Merged into <bdi>{entity.label}</bdi></p>
    {/if}
    {#if tab === 'info'}
    <SubjectActions caseId={caseState.current.id} {entity} {twin} disabled={dirty || infoSaving} onchanged={(saved) => {
      seededId = null;
      chainData = { ...chainData, entity: saved };
      if (saved.id !== currentId) walkedId = saved.id;
    }} />
    {#if infoData?.kind === 'image' && infoData.thumbnail}
      <div class="info-preview">
        <img src={fileUrl(caseState.current.id, infoData.path)} alt={entity.label} />
      </div>
    {:else if infoData?.kind === 'video'}
      <div class="info-preview">
        <!-- svelte-ignore a11y_media_has_caption -->
        <video src={fileUrl(caseState.current.id, infoData.path)} controls preload="metadata"></video>
      </div>
    {:else if entity.type === 'capture' && entity.attrs?.path}
      <div class="info-preview">
        <img src={fileUrl(caseState.current.id, entity.attrs.path)} alt={entity.label} />
      </div>
    {/if}

    {#if previewActions}
      <div class="info-preview-actions">
        {@render previewActions()}
      </div>
    {/if}

    <!-- A proposal says so where it is read, and carries the click that settles it.
         Filtering the board to the suggestions only to have to guess which panel
         accepts one is where this review stopped being a review. -->
    {#if entity.provenance?.status === 'suggested'}
      <div class="suggested-bar">
        <Icon name="info" size={13} />
        <span>A tool proposed this. Nobody has confirmed it.</span>
        <button class="btn btn-sm" disabled={confirming} onclick={confirmEntity}>
          {confirming ? 'Confirming…' : 'Confirm'}
        </button>
      </div>
    {/if}

    {#if hasImageGallery(entity.type)}
      <EntityImages {entity} />
    {/if}

    <label class="modal-label" for="ed-title">{identityLabel}</label>
    <input
      id="ed-title"
      class="input"
      dir="auto"
      bind:value={infoTitle}
      placeholder={coordText || identityPlaceholder}
    />

    {#if twin}
      <p class="twin">
        This case already holds
        <button class="twin-open" onclick={() => walkTo(twin.id)}>{twin.label}</button>. On an
        identifier the value is the identity, so this would be a second record of one thing.
      </p>
    {/if}

    <div class="info-rows">
      <div class="info-row"><span class="info-k">Type</span><span>{entity.type}</span></div>
      {#if entity.provenance?.by}
        <div class="info-row"><span class="info-k">Created by</span><span>{entity.provenance.by}</span></div>
      {/if}
      {#if entity.provenance?.at}
        <div class="info-row"><span class="info-k">Created</span><span class="mono">{entity.provenance.at.slice(0, 10)}</span></div>
      {/if}
      <!-- Where a post about this proof went out, as Post was told (`api/drafts.py`). A
           record of the post, not a source: it says nothing of where the proof came from. -->
      {#if entity.type === 'proof' && Array.isArray(entity.attrs?.posted)}
        {#each proofPostLines(entity.attrs.posted) as one, i (i)}
          <div class="info-row posted">
            <span class="info-k">Posted</span>
            <span>{`on ${postTarget(one.site).label}`}{#if one.day}{` · ${one.day}`}{/if}{#if one.url}{' · '}<a
              class="mono src" href={one.url} target="_blank" rel="noreferrer" title="Open the post">{one.url.replace(/^https:\/\//, '')}</a>{/if}</span>
          </div>
        {/each}
      {/if}
      {#if entity.type === 'media' && infoData}
        <div class="info-row"><span class="info-k">Kind</span><span>{infoData.kind}</span></div>
        <div class="info-row"><span class="info-k">Size</span><span>{fmtSize(infoData.size)}</span></div>
        {#if infoData.sha256}
          <div class="info-row"><span class="info-k">SHA-256</span><span class="mono hash" title={infoData.sha256}>{infoData.sha256}</span></div>
        {/if}
        {#if infoData.source?.title}
          <div class="info-row"><span class="info-k">Title</span><span>{infoData.source.title}</span></div>
        {/if}
        {#if infoData.source?.uploader}
          <div class="info-row"><span class="info-k">Uploader</span><span>{infoData.source.uploader}</span></div>
        {/if}
        {#if infoData.source?.upload_date}
          <div class="info-row"><span class="info-k">Published</span><span class="mono">{infoData.source.upload_date}</span></div>
        {/if}
        {#if infoData.source?.duration}
          <div class="info-row"><span class="info-k">Duration</span><span>{infoData.source.duration}s</span></div>
        {/if}
        <!-- What a tool fetched, read as a fact. A file whose origin is the
             analyst's to state carries it as a field below instead. -->
        {#if !sourceEditable && (infoData.source?.webpage_url ?? infoData.source?.url)}
          <div class="info-row">
            <span class="info-k">Source</span>
            <a class="mono src" href={infoData.source.webpage_url ?? infoData.source.url} target="_blank" rel="noreferrer">
              {infoData.source.webpage_url ?? infoData.source.url}
            </a>
          </div>
        {/if}
        {#if infoData.source?.description}
          <div class="info-row"><span class="info-k">Description</span><span class="description">{infoData.source.description}</span></div>
        {/if}
      {:else if entity.type === 'capture'}
        {#if infoData?.provider_label}
          <div class="info-row"><span class="info-k">Provider</span><span>{infoData.provider_label}</span></div>
        {/if}
        {#if entity.attrs?.zoom != null}
          <div class="info-row"><span class="info-k">Zoom</span><span>z{entity.attrs.zoom}</span></div>
        {/if}
        {#if infoData?.fetched_at}
          <div class="info-row"><span class="info-k">Captured</span><span class="mono">{infoData.fetched_at.slice(0, 10)}</span></div>
        {/if}
        {#if infoData?.imagery_date}
          <div class="info-row"><span class="info-k">Imagery</span><span class="mono">{infoData.imagery_date}</span></div>
        {/if}
        {#if verify.length}
          <div class="info-row">
            <span class="info-k">Verify on</span>
            <span>{#each verify as link, at (link.url)}{#if at}, {/if}<a class="src" href={link.url} target="_blank" rel="noreferrer">{link.label}</a>{/each}</span>
          </div>
        {/if}
        {#if infoData?.source_url}
          <div class="info-row">
            <span class="info-k">Source page</span>
            <a class="mono src" href={infoData.source_url} target="_blank" rel="noreferrer">
              {infoData.source_url}
            </a>
          </div>
        {/if}
      {:else if entity.type === 'bookmark' && entity.attrs?.url}
        <div class="info-row">
          <span class="info-k">URL</span>
          <a class="mono src" href={entity.attrs.url} target="_blank" rel="noreferrer">{entity.attrs.url}</a>
        </div>
        <!-- When the page was seen, stamped by whatever filed it. Under Info because
             it reports the save rather than the analyst's judgement, and absent on a
             bookmark typed by hand — nothing was fetched. -->
        {#if entity.attrs.fetched_at}
          <div class="info-row">
            <span class="info-k">Fetched</span>
            <span class="mono">{entity.attrs.fetched_at.slice(0, 10)}</span>
          </div>
        {/if}
      {/if}
      {#if coordText}
        <div class="info-row"><span class="info-k">Coords</span><span class="mono">{coordText}</span></div>
      {/if}
    </div>

    {#if declaredFields.length}
      <AttrFields
        type={entity.type}
        bind:values={infoAttrs}
        exclude={entity.type === 'claim' ? ['when', 'when_zone', 'time_role', 'confidence', 'method', 'verbatim'] : []}
      />
    {/if}

    {#if infoData?.kind === 'image' && (infoData.taken_at || infoData.gps || Object.keys(infoData.exif ?? {}).length)}
      <details class="metadata-details">
        <summary>EXIF metadata <span>{Object.keys(infoData.exif ?? {}).length}</span></summary>
        <div class="exif-rows">
          {#if infoData.taken_at}
            <div class="info-row"><span class="info-k">Captured</span><span class="mono">{infoData.taken_at}</span></div>
          {/if}
          {#if infoData.gps}
            <div class="info-row"><span class="info-k">GPS</span><span class="mono">{gpsText(infoData.gps)}</span></div>
          {/if}
          {#each Object.entries(infoData.exif ?? {}) as [key, value] (key)}
            <div class="info-row"><span class="info-k">{key}</span><span class="exif-value">{value}</span></div>
          {/each}
        </div>
      </details>
    {/if}

    {#if infoData?.kind === 'video' && Object.keys(infoData.video_metadata ?? {}).length}
      <details class="metadata-details">
        <summary>Video metadata <span>{Object.keys(infoData.video_metadata).length}</span></summary>
        <div class="exif-rows">
          {#if infoData.taken_at}
            <div class="info-row"><span class="info-k">Captured</span><span class="mono">{infoData.taken_at}</span></div>
          {/if}
          {#if infoData.gps}
            <div class="info-row"><span class="info-k">GPS</span><span class="mono">{gpsText(infoData.gps)}</span></div>
          {/if}
          {#each Object.entries(infoData.video_metadata) as [key, value] (key)}
            <div class="info-row"><span class="info-k">{key}</span><span class="exif-value">{value}</span></div>
          {/each}
        </div>
      </details>
    {/if}

    {#if sourceEditable}
      <label class="modal-label" for="ed-source">Source URL</label>
      <input
        id="ed-source"
        class="input"
        placeholder="https://…"
        bind:value={infoSource}
      />
      <p class="field-help">Where you got this file. Recorded as stated, not as fetched.</p>
    {/if}

    <label class="modal-label" for="ed-notes">Notes</label>
    <textarea id="ed-notes" class="textarea" rows="3" dir="auto" bind:value={infoNotes} placeholder="Add observations, links, context…"></textarea>

    <span class="modal-label">Folder</span>
    <FolderSelect bind:value={infoFolder} folders={allFolders} emptyLabel="Unfiled" />
    {/if}

    {#if tab === 'connections'}
      <div class="case-layout">
        <NoteCitations caseId={caseState.current.id} entityId={entity.id} onopened={() => onclose?.()} />
        {#if canRelate || canMention || claimRelations.length || hasRelations || lineageCount || placedPoints.length}
          <section class="connections">
            <div class="card-head connections-head"><h3>Connections</h3></div>

            {#if SEEN_TYPES.includes(entity.type)}<ShownIn caseId={caseState.current.id} entityId={entity.id} />{/if}

            <!-- Read off the chain rather than stored: the label says what the rows
                 offer, and each row names what placed it, because the relation to the
                 point differs per row — a video was placed there by a proof, a proof
                 by the capture it composes. -->
            {#if placedPoints.length}
              <div class="connection-group">
                <div class="connection-head"><h4>On the map</h4></div>
                <div class="placed-items">
                  {#each placedPoints as point (`${point.lat},${point.lon}`)}
                    <div class="placed-item">
                      <span class="mono placed-point">{pointText(point)}</span>
                      {#if point.via}
                        <button
                          class="placed-via"
                          title={`Open ${point.via.label}`}
                          onclick={() => walkTo(point.via.id)}
                        >
                          <Icon name={entityIcon(point.via)} size={12} />
                          <span>via {point.via.label}</span>
                        </button>
                      {/if}
                      <button
                        class="btn btn-ghost btn-sm act"
                        title={`Show ${pointText(point)} on the map`}
                        aria-label={`Show ${pointText(point)} on the map`}
                        onclick={() => gotoPoint(Number(point.lat), Number(point.lon))}
                      >
                        <Icon name="crosshair" size={12} />
                      </button>
                    </div>
                  {/each}
                  {#if placement?.truncated}
                    <p class="placed-more">More points than this panel lists</p>
                  {/if}
                </div>
              </div>
            {/if}

            {#if canRelate || ordinaryRelations.length}
              <div class="connection-group">
                <div class="connection-head">
                  <h4>Relations</h4>
                  {#if canRelate}
                  <button
                    class="btn btn-ghost btn-sm"
                    class:on={connectionComposer === 'relation'}
                    title={relationTargetHint}
                    onclick={() => (connectionComposer = connectionComposer === 'relation' ? null : 'relation')}
                  >Add relation</button>
                  {/if}
                </div>
                <RelationList
                  caseId={caseState.current.id}
                  relations={ordinaryRelations}
                  subjectType={entity.type}
                  subject={entity}
                  actionFilter="relation"
                  onwalk={(target) => walkTo(target.id)}
                  onchanged={reloadCase}
                />
                {#if connectionComposer === 'relation'}
                  <RelationPicker
                    subjectType={entity.type}
                    subject={entity}
                    subjectId={entity.id}
                    action="relation"
                    expanded
                    busy={connectionSaving}
                    oncommit={addConnection}
                    oncancel={() => (connectionComposer = null)}
                  />
                {/if}
              </div>
            {/if}

            {#if canMention || mentionRelations.length}
              <div class="connection-group">
                <div class="connection-head">
                  <h4>Mentions</h4>
                  {#if canMention}
                  <button
                    class="btn btn-ghost btn-sm"
                    class:on={connectionComposer === 'mention'}
                    title={mentionTargetHint}
                    onclick={() => (connectionComposer = connectionComposer === 'mention' ? null : 'mention')}
                  >Add mention</button>
                  {/if}
                </div>
                <RelationList
                  caseId={caseState.current.id}
                  relations={mentionRelations}
                  subjectType={entity.type}
                  subject={entity}
                  actionFilter="mention"
                  onwalk={(target) => walkTo(target.id)}
                  onchanged={reloadCase}
                />
                {#if connectionComposer === 'mention'}
                <RelationPicker
                  subjectType={entity.type}
                  subject={entity}
                  subjectId={entity.id}
                  action="mention"
                  expanded
                  busy={connectionSaving}
                  oncommit={addConnection}
                  oncancel={() => (connectionComposer = null)}
                />
                {/if}
              </div>
            {/if}

            {#if entity.type === 'claim'}
              <div class="connection-group claim-editor">
                <ClaimConnections
                  caseId={caseState.current.id}
                  claim={entity}
                  relations={claimRelations}
                  onwalk={(target) => walkTo(target.id)}
                  onchanged={reloadCase}
                />
              </div>
            {:else if claimRelations.length}
              <!-- The events that name it. Adding one is the summary's, above the tabs,
                   where it can be reached from whichever tab is open. -->
              <div class="connection-group">
                <div class="connection-head">
                  <h4>Events</h4>
                </div>
                <!-- What those statements come to, above the statements themselves.
                     The rows were always here; adding them up by reading four of them
                     was the arithmetic this line does. Only where a statement is
                     *about* this entity: a place reached by `at` and a source reached
                     by `cites` are listed below without being counted, because
                     neither says how many of anything. -->
                {#if stated?.statements || stated?.refuted}
                  {@const lines = countLines(stated, claimReads)}
                  {@const notes = noteLines(stated)}
                  {@const sure = confidenceLine(stated, claimReads)}
                  <div class="stated">
                    {#if lines.length}
                      <p class="stated-sum">
                        {#each lines as line (line.value)}<span>{line.text}</span>{/each}
                      </p>
                    {/if}
                    <p class="stated-notes">
                      {stated.statements}
                      {stated.statements === 1 ? 'claim' : 'claims'}
                      {#if sure}<span>· {sure}</span>{/if}
                      {#each notes as note (note)}<span>· {note}</span>{/each}
                    </p>
                  </div>
                {/if}
                <ClaimReferences
                  relations={claimRelations}
                  onwalk={(target) => walkTo(target.id)}
                />
              </div>
            {/if}

            {#if lineageCount}
          <details class="lineage-card">
            <summary>
              <span class="card-icon"><Icon name="layers" size={14} /></span>
              <span class="lineage-title">{lineageLabel}</span>
              <span class="lineage-count">{lineageCount}</span>
            </summary>
            <div class="lineage-columns">
              {#if chain.sources.length || chain.lost.length}
                <div class="lineage-group">
                  <h4>{entity.type === 'inspect-session' ? 'Depends on' : 'Made from'}</h4>
                  <div class="lineage-items">
                    {#each chain.sources as { entity: src, type } (src.id)}
                      <button class="lineage-item" onclick={() => walkTo(src.id)}>
                        <Icon name={entityIcon(src)} size={12} />
                        <span>{src.label}</span>
                        {#if type === 'depends-on'}
                          <small title="This view needs that item">needs</small>
                        {/if}
                      </button>
                    {/each}
                    {#each chain.lost as lost (lost.path)}
                      <div class="lineage-item gone" title={`Deleted on ${lost.at?.slice(0, 10) ?? 'an unknown date'}${lost.sha256 ? ` · sha256 ${lost.sha256}` : ''}`}>
                        <Icon name="alert" size={12} />
                        <span>{lost.label ?? lost.path}</span>
                        <small>deleted</small>
                      </div>
                      {#if lost.source_url}
                        <a class="lineage-source mono" href={lost.source_url} target="_blank" rel="noreferrer">{lost.source_url}</a>
                      {/if}
                    {/each}
                  </div>
                </div>
              {/if}
              {#if chain.dependents.length}
                <div class="lineage-group">
                  <h4>Used by</h4>
                  <div class="lineage-items">
                    {#each chain.dependents as { entity: dep, type } (dep.id)}
                      <button class="lineage-item" onclick={() => walkTo(dep.id)}>
                        <Icon name={entityIcon(dep)} size={12} />
                        <span>{dep.label}</span>
                        {#if type === 'depends-on'}
                          <small class="warn" title="Deleting this item also deletes that one">goes with it</small>
                        {/if}
                      </button>
                    {/each}
                  </div>
                </div>
              {/if}
            </div>
          </details>
            {/if}
          </section>
        {/if}

        {#if !canRelate && !canMention && !claimRelations.length && !hasRelations && !lineageCount && !placedPoints.length}
          <div class="case-card empty-card">
            <Icon name="link" size={16} />
            <p>No connections yet.</p>
          </div>
        {/if}
      </div>
    {/if}

    {#if tab === 'time'}
      <EntityTime caseId={caseState.current.id} {entity} {onclose} />
    {/if}

    <div class="details-actions">
      {#if detailsFilePath && inFileManager}
        <!-- Nothing here can display it, and the browser's answer is a download:
             a second copy in Downloads, worked on outside the case. -->
        <button
          class="btn btn-ghost btn-sm"
          title="Open the folder this file is in"
          onclick={() => showInFolder(entity)}
        >
          <Icon name="folderOpen" size={13} /> Show in folder
        </button>
      {:else if detailsFilePath}
        <a class="btn btn-ghost btn-sm" href={fileUrl(caseState.current.id, detailsFilePath)} target="_blank" rel="noreferrer">
          <Icon name="external" size={13} /> Open file
        </a>
      {/if}
      {#if entity.type === 'bookmark' && entity.attrs?.url}
        <a class="btn btn-ghost btn-sm" href={entity.attrs.url} target="_blank" rel="noreferrer">
          <Icon name="external" size={13} /> Open link
        </a>
      {/if}
      <!-- The archived copy is typed in Connections, so it needs somewhere to be
           read: a field only ever written is a field nobody trusts. -->
      {#if entity.type === 'bookmark' && entity.attrs?.archive_url}
        <a class="btn btn-ghost btn-sm" href={entity.attrs.archive_url} target="_blank" rel="noreferrer">
          <Icon name="external" size={13} /> Open archived copy
        </a>
      {/if}
      {#if (ENTITY_TOOL[entity.type] && !inFileManager) || entity.type === 'note'}
        <button class="btn btn-ghost btn-sm" onclick={() => { openEntity(entity); onclose?.(); }}>
          <Icon name="arrowRight" size={13} /> {entity.type === 'note' ? 'Open note' : 'Open in tool'}
        </button>
      {/if}
      {#if entity.type === 'capture' && entity.attrs?.lat != null}
        <button class="btn btn-ghost btn-sm" onclick={() => { gotoCapture(entity); onclose?.(); }}>
          <Icon name="crosshair" size={13} /> Go to coords
        </button>
      {/if}
      {#if entity.type !== 'note'}
        <button
          class="btn btn-ghost btn-sm"
          title="Put it in the note being written, at its cursor"
          onclick={() => { citeInNote(entity, { tool: uiState.tool }); toast('Cited in the note', 'ok', 1600); }}
        >
          <Icon name="at" size={13} /> Cite in note
        </button>
      {/if}
      <!-- Offered wherever an entity is read, which is the point: the panel opens off
           a row, a map mark and a media tile alike, and every one of them is a place
           somebody wants to ask *what is this connected to*. The drawing answers that
           and no list can. -->
      <button
        class="btn btn-ghost btn-sm"
        title="Draw it in the graph, with what it is connected to"
        onclick={() => {
          uiState.openGraphEntity = entity.id;
          uiState.tool = 'graph';
          onclose?.();
        }}
      >
        <Icon name="graph" size={13} /> In the graph
      </button>
    </div>
    <div class="details-actions">
      <button
        class="btn btn-ghost btn-sm del"
        title="Delete this item and its case files"
        onclick={askDeleteEverywhere}
      >
        <Icon name="trash" size={13} /> Delete
      </button>
      <div style="flex:1"></div>
      {#if sourceIssue}<span class="save-problem">{sourceIssue}</span>{/if}
      <button
        class="btn btn-primary btn-sm"
        onclick={askSave}
        disabled={infoSaving || Boolean(sourceIssue)}
      >
        {infoSaving ? 'Saving…' : 'Save'}
      </button>
    </div>
  </div>
{/if}

{#if dropping}
  <ConfirmDialog
    title="Drop the traced shape?"
    message="A place holds either a radius or a footprint, and the radius draws a circle."
    detail="The shape traced on the map is removed."
    confirmLabel="Drop the shape"
    icon="alert"
    onconfirm={() => {
      dropping = false;
      infoAttrs = { ...infoAttrs, footprint: null };
      saveInfo();
    }}
    oncancel={() => (dropping = false)}
  />
{/if}

{#if pendingWalk}
  <ConfirmDialog
    title="Discard changes?"
    message="This item has edits that Save has not taken."
    detail="Following the connection replaces what is on screen."
    confirmLabel="Discard"
    icon="alert"
    onconfirm={() => { walkedId = pendingWalk; pendingWalk = null; }}
    oncancel={() => (pendingWalk = null)}
  />
{/if}

{#if confirmState}
  <ConfirmDialog
    title={confirmState.title}
    message={confirmState.message}
    detail={confirmState.detail}
    impact={confirmState.impact}
    restorable={confirmState.restorable}
    confirmLabel="Delete everywhere"
    tone="default"
    icon="trash"
    busy={confirmBusy}
    onconfirm={runConfirm}
    oncancel={() => (confirmState = null)}
  />
{/if}

<style>
  .ed {
    font-size: var(--fs-sm);
  }
  /* The same warning the create dialog carries, worded and styled the same: one
     duplicate identifier reads one way whether it was typed into a new row or into
     an existing one. */
  .twin {
    margin: 8px 0 0;
    color: var(--warn);
    font-size: var(--fs-xs);
    line-height: 1.5;
  }
  .field-help {
    margin: 5px 0 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .save-problem {
    align-self: center;
    color: var(--warn);
    font-size: var(--fs-xs);
  }
  .twin-open {
    padding: 0;
    border: 0;
    background: none;
    color: inherit;
    font: inherit;
    text-decoration: underline;
    cursor: pointer;
  }
  .ed-tabs {
    display: flex;
    gap: 2px;
    margin: 10px 0 8px;
    border-bottom: 1px solid var(--border);
  }
  .ed-tab {
    padding: 5px 10px;
    background: none;
    border: none;
    border-bottom: 2px solid transparent;
    color: var(--text-3);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .ed-tab.on {
    color: var(--text-1);
    border-bottom-color: var(--accent);
  }
  .modal-label {
    display: block;
    font-size: var(--fs-xs);
    color: var(--text-3);
    margin: 8px 0 4px;
  }
  .details-actions {
    display: flex;
    align-items: center;
    gap: 4px;
    flex-wrap: wrap;
    margin-top: 8px;
  }
  .details-actions .del {
    color: var(--danger);
  }
  .info-loading {
    font-size: var(--fs-sm);
    color: var(--text-3);
    padding: 6px 0;
  }
  /* the same hairline the relation rows and the board use for a machine's reading */
  .suggested-bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px;
    margin-bottom: 10px;
    padding: 7px 9px;
    border-left: 2px solid color-mix(in srgb, var(--accent) 55%, transparent);
    border-radius: var(--r-sm);
    background: var(--bg-2);
    color: var(--text-2);
    font-size: var(--fs-xs);
  }
  .suggested-bar span {
    flex: 1;
    min-width: 0;
  }
  .info-preview {
    border-radius: var(--r);
    overflow: hidden;
    background: var(--bg-2);
    margin-bottom: 14px;
    max-height: 240px;
    display: flex;
    align-items: center;
    justify-content: center;
  }
  .info-preview img,
  .info-preview video {
    max-width: 100%;
    max-height: 240px;
    object-fit: contain;
    display: block;
  }
  .info-preview-actions {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    gap: 6px;
    margin: -6px 0 14px;
  }
  .info-rows {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }
  .info-row {
    display: flex;
    gap: 10px;
    font-size: var(--fs-sm);
    align-items: baseline;
    min-width: 0;
  }
  .info-k {
    color: var(--text-3);
    font-size: var(--fs-xs);
    min-width: 68px;
    flex-shrink: 0;
  }
  .hash {
    font-size: 11px;
    word-break: break-all;
    color: var(--text-2);
  }
  .src {
    font-size: var(--fs-xs);
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .description {
    flex: 1;
    min-width: 0;
    font-size: var(--fs-xs);
    color: var(--text-2);
    white-space: pre-wrap;
    word-break: break-word;
    max-height: 8.5em;
    overflow-y: auto;
  }
  .metadata-details {
    margin-top: 12px;
    border-top: 1px solid var(--border);
    padding-top: 8px;
  }
  .metadata-details summary {
    cursor: pointer;
    color: var(--text-2);
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .metadata-details summary span {
    color: var(--text-3);
    font-size: var(--fs-xs);
    font-weight: 400;
  }
  .exif-rows {
    display: flex;
    flex-direction: column;
    gap: 6px;
    margin-top: 8px;
  }
  .exif-rows .info-k {
    min-width: 120px;
    overflow-wrap: anywhere;
  }
  .exif-value {
    min-width: 0;
    overflow-wrap: anywhere;
  }
  .textarea {
    width: 100%;
    resize: vertical;
  }

  /* Case groups fields, connections and lineage without nesting every row in a card. */
  .case-layout {
    display: grid;
    gap: 10px;
    margin-top: 10px;
  }
  .case-card {
    min-width: 0;
    padding: 12px;
    border: 1px solid var(--border);
    border-radius: var(--r);
    background: var(--bg-2);
  }
  .card-head {
    display: flex;
    align-items: center;
    gap: 9px;
    margin-bottom: 8px;
  }
  .card-icon {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    flex: 0 0 auto;
    border-radius: var(--r-sm);
    background: var(--bg-3);
    color: var(--text-2);
  }
  .card-head h3,
  .lineage-group h4,
  .empty-card p {
    margin: 0;
  }
  .card-head h3 {
    color: var(--text-1);
    font-size: var(--fs-sm);
    font-weight: 600;
  }
  .connections {
    min-width: 0;
    padding-top: 2px;
  }
  .connections-head {
    margin-bottom: 5px;
  }
  .connection-group {
    padding: 7px 0;
    border-top: 1px solid var(--border);
  }
  .connection-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 6px;
    min-height: 28px;
  }
  .connection-head h4 {
    margin: 0;
    color: var(--text-2);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  .connection-head .on {
    color: var(--accent);
  }
  /* The sum sits above the statements it is made of: the figure reads first because
     it is the answer, and what it left out sits directly under it rather than in a
     tooltip — a total that hides its uncounted and ruled-out statements is right and
     misleading at once. */
  .stated {
    margin: 2px 0 8px;
  }
  .stated-sum {
    display: flex;
    flex-wrap: wrap;
    gap: 4px 10px;
    margin: 0;
    color: var(--text-1);
    font-variant-numeric: tabular-nums;
  }
  .stated-notes {
    margin: 2px 0 0;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
  .stated-notes span {
    margin-left: 4px;
  }
  /* One row per point: the coordinate reads first because it is what the row is
     for, the attribution second, the map action last — the same order the relation
     rows put a name, its reading and its controls in. */
  .placed-items {
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding-top: 4px;
  }
  .placed-item {
    display: flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
  }
  .placed-point {
    font-size: var(--fs-xs);
  }
  .placed-via {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
    padding: 0;
    border: 0;
    background: none;
    color: var(--text-3);
    font: inherit;
    font-size: 10px;
    cursor: pointer;
  }
  .placed-via:hover {
    color: var(--text-1);
  }
  .placed-via span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .placed-item .act {
    margin-left: auto;
    flex: none;
  }
  .placed-more {
    margin: 2px 0 0;
    color: var(--text-3);
    font-size: 10px;
  }
  .lineage-card {
    padding: 0;
    border-top: 1px solid var(--border);
  }
  .lineage-card summary {
    display: flex;
    align-items: center;
    gap: 9px;
    padding: 9px 0;
    color: var(--text-2);
    cursor: pointer;
    list-style: none;
  }
  .lineage-card summary::-webkit-details-marker {
    display: none;
  }
  .lineage-title {
    flex: 1;
    font-weight: 600;
  }
  .lineage-count {
    padding: 1px 6px;
    border-radius: 999px;
    background: var(--bg-3);
    color: var(--text-3);
    font-size: 10px;
  }
  .lineage-columns {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
    gap: 12px;
    padding: 0 0 8px;
  }
  .lineage-group h4 {
    margin-bottom: 6px;
    color: var(--text-3);
    font-size: var(--fs-xs);
    font-weight: 600;
  }
  .lineage-items {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }
  .lineage-item {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    min-width: 0;
    max-width: 100%;
    padding: 5px 7px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-1);
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    text-align: left;
  }
  button.lineage-item {
    cursor: pointer;
  }
  button.lineage-item:hover {
    border-color: var(--border-strong);
    color: var(--text-1);
  }
  .lineage-item span {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .lineage-item small {
    color: var(--text-3);
    font-size: 10px;
  }
  .lineage-item small.warn {
    color: var(--danger);
  }
  .lineage-item.gone {
    color: var(--text-3);
  }
  .lineage-source {
    display: block;
    width: 100%;
    overflow: hidden;
    color: var(--text-3);
    font-size: 10px;
    text-overflow: ellipsis;
    white-space: nowrap;
  }
  .empty-card {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    min-height: 80px;
    color: var(--text-3);
    font-size: var(--fs-xs);
  }
</style>
