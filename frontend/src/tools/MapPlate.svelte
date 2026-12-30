<script>
  /**
   * Map plates: a page laid out round the case's maps, for a report, a print or a post.
   *
   * A plate opens on the house layout (a title, the map, a legend, an inset, the
   * scale, the north and the credits) over the ground the Map is looking at, with the
   * layers switched on there. Everything on it is moved and resized by the hand, and
   * set in the inspector; the plate saves itself. A plate draws the case's layers by
   * name, so it is what they are when it is opened, and a tracked layer is drawn as it
   * stood on the plate's day, which the bar under the page moves and plays.
   *
   * On a plate played through its days, what is added on the map (labels, arrows,
   * zones…) belongs to the day it was made on: the next day starts without it, and
   * brings it back by a press when it should stay. So a video shows each day's
   * annotations, and only those.
   *
   * A day can hold steps, played after it in order (the strip over the date bar).
   * What is added while a step is shown belongs to that step, over what the day
   * shows; a video stands on a step, and the step runs as long as its clip. So one
   * day can play several videos one after another, each beside its place. The end of
   * the bar says what the video plays, its days, its slides and its length, as the
   * export counts them (`clip.playSaid`).
   *
   * A day or a step after the first keeps the framing before it until its map bar's
   * "Map stays where it was" is unticked; then its maps are framed for it alone.
   * With the video's transitions on, the MP4 goes from one to the next by a fade, the
   * maps moving to their new framing, and what is new fading in or drawn.
   *
   * A template is the same page with the data taken out. A plate can be kept as one,
   * and a new plate opened from one; Settings lists them too, and editing one opens
   * it here, over the Map's ground.
   *
   * Round the page, the list and the inspector are widened by their edge and put
   * away from the header, and kept so (`lib/plate/layout.svelte.js`). Focus (F) gives
   * the page the whole screen: the app's bars step aside and the panels come back
   * over the page when called. A plate opens in a tab of its own, on another screen,
   * and is only ever edited in one tab at a time (`lib/plate/oneTab.js`).
   */
  import { onDestroy, tick, untrack } from 'svelte';
  import Icon from '../components/Icon.svelte';
  import BackButton from '../components/BackButton.svelte';
  import NoCase from '../components/NoCase.svelte';
  import Modal from '../components/Modal.svelte';
  import ConfirmDialog from '../components/ConfirmDialog.svelte';
  import FloatingMenu from '../components/FloatingMenu.svelte';
  import PlatePage from './plate/PlatePage.svelte';
  import PlateElements from './plate/PlateElements.svelte';
  import PlateInspector from './plate/PlateInspector.svelte';
  import PlateExportDialog from './plate/PlateExportDialog.svelte';
  import PlateSteps from './plate/PlateSteps.svelte';
  import PlateAdd from './plate/PlateAdd.svelte';
  import PlateContextMenu from './plate/PlateContextMenu.svelte';
  import PanelEdge from '../components/PanelEdge.svelte';
  import PlateDays from './plate/PlateDays.svelte';
  import { api } from '../lib/api.js';
  import { createAutosave } from '../lib/autosave.svelte.js';
  import { caseState, deleteTemplate, prefs, reloadCase, saveTemplate, toast, uiState } from '../lib/state.svelte.js';
  import { followCase } from '../lib/caseFollow.svelte.js';
  import { workDone } from '../lib/supportAsk.svelte.js';
  import { myLogoUrl } from '../lib/myLogo.js';
  import { offerPuts, withdrawNote } from '../lib/noteHere.svelte.js';
  import { mapOffer } from '../lib/notes/mapPut.js';
  import {
    faceCredits, figureName, figureScale, pageOffer, sheetOffer, sheetRefusal, slideCaption, slidesRefusal, stepsOffer,
  } from './plate/plateNote.js';
  import { plateFiled, platePostAbout } from './plate/platePost.js';
  import { startPost } from './post/start.js';
  import { fileUrl } from '../lib/fileUrl.js';
  import { touchesNothing } from '../lib/deleteImpact.js';
  import { RESTORABLE } from '../lib/trash.js';
  import { addedLayers } from '../lib/map/addedLayersState.svelte.js';
  import { categoryColour } from '../lib/map/addedLayers.js';
  import { NEW_COLOUR, badgeImage, personalMarkerImage } from '../lib/map/addedLayer.js';
  import { layerPalette } from '../lib/map/layerPalette.svelte.js';
  import { MARKER_PIXELS, drawMarker, drawOwnMarker, isBadge, ownMarkerSide } from '../lib/map/markerGlyphs.js';
  import { layerIconUrl, loadPicture, readyPicture } from '../lib/map/ownIcons.js';
  import symbols from '../lib/map/layerSymbols.json';
  import { asOf, hasHistory, isTracked, momentLabel, momentNow, stateAt } from '../lib/map/layerHistory.js';
  import { revealPlates } from '../lib/plateExport.js';
  import '../lib/plateFontFaces.js';
  import { creditParts, plateCredits } from '../lib/plate/credits.js';
  import { canvasBlob, composePage, copyPage, evolutionSheet, postExport, QUALITIES, release, scaleFor, scaleForWidth, stagedPictures, videoSize } from '../lib/plate/exportPlate.js';
  import { KIND_LABELS, focusApart, PAPERS, longDay, MAP_KINDS, MAX_MAPS, MAX_STEPS, ON_THE_GROUND, PX_PER_MM, SIGNATURE, THEMES, TOO_MANY_MAPS, TOO_MANY_STEPS, facesOf, mapCount, inLook, addStep, pickedDays, skippedDays, beatKey, beatKeys, bornAt, currentStep, dayOf, framedAs, framingOf, followsFraming,
    duplicatedStep, fromTemplate, hasSteps, houseLayout, labelBox, listedOf, mainMap, mapsFirst, movedStep, newId, onPaper, pageSize, placeOf, settleOn, shownOn, stepsOf, SYMBOL, templateOf, textMeasurer,
    transitionsOf, unsettled, withoutMaps, withoutStep, restacked, stepOf, bornOn } from '../lib/plate/page.js';
  import { TWEEN_FPS, changes, playedTransit, transitionInto as transitionIntoBeat, transitionPlan, tweenFrames } from '../lib/plate/tween.js';
  import { defaultSize } from '../lib/plate/words.js';
  import { FIRST_SECONDS, MOST_BEATS, STILL_SAID, beatClips, beats, boundSeconds, captionOf, clipRange, daySeconds, gifPoster, isGif, linkedMedia, plateSeconds, playDays, playSaid, posterKey, posterOf, totalSeconds, videoDays } from '../lib/plate/clip.js';
  import { legendRows } from '../lib/plate/legend.js';
  import { numbered, pasted, placeLabels, tableRows } from '../lib/plate/arrange.js';
  import { drawOver, pictureKey } from '../lib/plate/draw.js';
  import { inFrame, project, scaleRatio } from '../lib/plate/geo.js';
  import { WAYBACK_ID } from '../lib/wayback.js';
  import { CLOUDLESS_ID } from '../lib/plate/cloudless.js';
  import { SENTINEL_ID } from '../lib/plate/sentinelPass.js';
  import { endExport, exportShare, exportSays, plateExport, startExport, stopExport } from '../lib/plate/exportRun.svelte.js';
  import { videoTurn } from '../lib/videoTurn.js';
  import { countryAt } from '../lib/plate/spotlight.js';
  import { PLAIN_GROUNDS } from '../lib/plate/plainBasemap.js';
  import { BLOCK_ADDS, block } from '../lib/plate/design.js';
  import { FORMATS, GALLERY, formatPage, readyTemplate, relaid } from '../lib/plate/gallery.js';
  import { annotationsLayer } from '../lib/plate/toLayer.js';
  import { countFeatures } from '../lib/plate/counts.js';
  import { hiddenName, isDated, keptMoments, keptOf, withHidden } from '../lib/plate/kept.js';
  import { byDay, byHour, dayPart, daysPlayed, hasHours, momentsAs, timed, withHours } from '../lib/plate/hours.js';
  import { SEQUENCES, withSequence } from '../lib/plate/sequences.js';
  import { formatCoords, formatMGRS } from '../lib/coords.js';
  import NewPlateDialog from './plate/NewPlateDialog.svelte';
  import TemplateSketch from './plate/TemplateSketch.svelte';
  import { inspectorWidth, layout, listWidth, saveLayout, togglePanel } from '../lib/plate/layout.svelte.js';
  import { imagerySaid, layersDayOf } from '../lib/plate/source.js';
  import { comparisonOnPlate, lostSaid, pairOnComparison, sideDay } from '../lib/plate/fromCompare.js';
  import { angleBoxes, anglesOf } from '../lib/plate/angles.js';
  import PlateLayers from './plate/PlateLayers.svelte';
  import PlateLayerPage from './plate/PlateLayerPage.svelte';
  import PlateFromCase from './plate/PlateFromCase.svelte';
  import { createPlateSentinel } from './plate/plateSentinel.svelte.js';
  import { plateTabs } from '../lib/plate/oneTab.js';
  import { buildHash, readSolo, splitHash } from '../lib/hash.js';
  import { settlePlace } from '../lib/backButton.js';
  import { followFullscreen } from '../lib/fullscreen.js';
  import { overlayHoldsKeys } from '../lib/overlayStack.js';

  /** The case as this tab follows it: what it lists is read again once it is in front. */
  const follow = followCase();

  const caseId = $derived(caseState.current?.id ?? null);
  $effect(() => addedLayers.load(caseId, follow.rev));
  $effect(() => layerPalette.load(caseId));
  const rows = $derived(addedLayers.rows);

  /** `{ name, title, spec, caseId }` of the open plate, `{ template: { id, name }, title, spec }` of a template, or null. */
  let plate = $state(null);
  /** Bumped when another plate opens, so the page starts afresh rather than keeping the last one's camera. */
  let opened = $state(0);
  let titleField = $state('');
  let selection = $state([]);
  const selected = $derived(selection.at(-1) ?? '');
  let framing = $state('');
  let placing = $state(null);
  /** The symbol set last, which the next one placed takes: its marker, colour and size. */
  let lastSymbol = $state({ ...SYMBOL, colour: null });
  let views = $state({});
  let plates = $state([]);
  let templates = $state([]);
  let providers = $state([]);
  let relief = $state(null);
  let releases = $state([]);
  /** The years of Sentinel-2 cloudless, newest first, each with its credit and licence. */
  let years = $state([]);
  let exporting = $state(false);
  let exportPreview = $state('');
  /** The day an export is drawing, ahead of the plate's own. */
  let exportTime = $state(null);
  /** The days a played export's legend speaks for, so it stays still from frame to frame. */
  let legendDays = $state(null);
  let naming = $state(null);
  let renaming = $state(null);
  let playing = $state(false);
  /** The day and the step the play is on, `{ day, step }`: shown, never written into the plate until it stops. */
  let playBeat = $state(null);
  /** The step an export is drawing, with its day. */
  let exportStep = $state(null);
  let speed = $state(1);
  let loop = $state(false);
  let ghosts = $state(false);
  /** The elements whose words run past their box, each with the height it needs when known (`drawPage`). */
  let overflow = $state(new Map());
  let menu = $state(null);
  let templateMenu = $state(null);
  /** The right-click menu open, `{ at, title, items }` (`PlateContextMenu`). */
  let contextMenu = $state(null);
  /** Whether New plate's dialog is open. */
  let creating = $state(false);
  /** The button the Add panel opens under, while it is open. */
  let adding = $state(null);
  /** Add › From the case, open: `{ anchor }`. */
  let fromCase = $state(null);
  /** One layer of one map on a page of its own in the inspector's place, `{ map, name }`: let go once that map is no longer the one picked. */
  let layerPage = $state(null);
  $effect(() => {
    if (layerPage && (selection.length !== 1 || selection[0] !== layerPage.map)) layerPage = null;
  });
  const layerMap = $derived(layerPage ? plate?.spec?.elements.find((element) => element.id === layerPage.map && element.kind === 'map') ?? null : null);
  let addButton = $state(null);
  let focusAdd = $state(null);
  /** The page alone, the panels called back over it one by one. Never kept: it is a moment. */
  let focus = $state(false);
  let floating = $state({ list: false, inspector: false });
  /** The play bar's height, which the panels floating in focus stop above. */
  let barHeight = $state(0);
  let barWidth = $state(0);
  /**
   * Under this width, the play bar sets the day's steps under the days rather than beside them:
   * past it, the steps keep about the room they had before the line saying what the video plays.
   */
  const NARROW_BAR = 1100;
  /** Under this width, the play bar leaves out the line saying what the video plays, so the days and slides keep their room. */
  const SAID_BAR = 640;
  /** What focus hands the screen to. */
  let toolEl = $state(null);
  const handles = new Map();
  let images = $state(new Map());

  // What the plate offers to draw its maps on, read once: the free grounds, and Sentinel-2
  // once a Copernicus account is set up, whose quota a map spends only once it is picked.
  const OFFERED = ['esri-world-imagery', WAYBACK_ID, CLOUDLESS_ID, SENTINEL_ID, 'osm', 'opentopomap'];
  const PICTURE_NAMES = { [WAYBACK_ID]: 'World Imagery Wayback, dated', [CLOUDLESS_ID]: "Sentinel-2 cloudless, a year's mosaic",
    [SENTINEL_ID]: 'Sentinel-2, one dated pass' };
  const grounds = $derived([...PLAIN_GROUNDS,
    ...providers.filter((entry) => OFFERED.includes(entry.id) && !entry.needs_key).map((entry) => [entry.id, PICTURE_NAMES[entry.id] ?? entry.label ?? entry.id])]);
  let asked = false;
  $effect(() => {
    if (uiState.tool !== 'plate' || asked) return;
    asked = true;
    api.get('/api/satellite/providers').then((list) => { providers = Array.isArray(list) ? list : []; }, () => {});
    api.get('/api/terrain/sources').then((info) => { relief = info; }, () => {});
    api.get('/api/satellite/cloudless/years').then((answer) => { years = answer?.years ?? []; }, () => {});
  });
  /** The Wayback releases, read when a map is first set on one: the dates a dated ground offers. Read once; a failure lets the next ask try again. */
  let releasesRead = null;
  function readReleases() {
    releasesRead ??= api.get('/api/satellite/wayback/releases').then((answer) => {
      releases = (answer?.releases ?? []).map((entry) => ({ release: entry.release ?? entry.number, date: entry.date ?? entry.label ?? '' }))
        .filter((entry) => entry.release);
    }, () => { releasesRead = null; });
    return releasesRead;
  }
  $effect(() => { if (plate?.spec.elements.some((element) => element.basemap === WAYBACK_ID)) untrack(readReleases); });

  // -- the list, and opening ---------------------------------------------------------

  async function refresh() {
    if (!caseId) { plates = []; return; }
    try { plates = await api.get(`/api/cases/${caseId}/map-plates`); } catch { plates = []; }
  }
  async function readTemplates() {
    try { templates = (await api.get('/api/templates')).map ?? []; } catch { templates = []; }
  }
  $effect(() => { if (uiState.tool === 'plate') untrack(() => { refresh(); readTemplates(); }); });
  // Another case: whatever was waiting is written to the case it was made in (the plate carries it), then let go.
  // another case: an export of this one's plate stops, its maps going with the plate
  $effect(() => { void caseId; untrack(() => { exportRun?.abort(); autosave.flush(); plate = null; selection = []; refresh(); }); });

  /**
   * Where a new plate looks: the Map's ground, at the Map's zoom, turned as the Map
   * is; before the Map has looked anywhere, the ground its layers cover, else the
   * ground every layer of the case covers, else the whole world rather than a place
   * the case has nothing to do with.
   */
  function mapGround(names = mapLayers()) {
    const view = uiState.mapView;
    if (view) return { lat: view.lat, lon: view.lon, zoom: Math.max(0, (view.zoom ?? 10) - 1), bearing: -(view.bearing ?? 0) };
    return framed(rows.filter((row) => names.includes(row.name)).map((row) => row.bbox).filter(Boolean))
      ?? framed(rows.map((row) => row.bbox).filter(Boolean))
      ?? WORLD;
  }
  const WORLD = { lat: 20, lon: 0, zoom: 1, bearing: 0 };
  /** A view holding every box `[west, south, east, north]`, on a frame about 700 pixels wide. */
  function framed(boxes) {
    if (!boxes.length) return null;
    const west = Math.min(...boxes.map((box) => box[0]));
    const south = Math.min(...boxes.map((box) => box[1]));
    const east = Math.max(...boxes.map((box) => box[2]));
    const north = Math.max(...boxes.map((box) => box[3]));
    const span = Math.max(east - west, (north - south) * 1.4, 0.005);
    return { lat: (south + north) / 2, lon: (west + east) / 2, zoom: Math.max(1, Math.min(16, Math.log2((360 * 700) / (512 * span * 1.3)))), bearing: 0 };
  }
  /** The layers a new plate draws: those switched on in the Map, else the analyst's own. */
  function mapLayers() {
    const on = addedLayers.drawn.map((row) => row.name);
    return on.length ? on : rows.filter((row) => row.editable).map((row) => row.name);
  }

  function openSpec(next) {
    autosave.cancel();
    selection = []; framing = ''; placing = null; views = {}; handles.clear(); playing = false; playBeat = null;
    history = []; future = [];
    next.spec.elements = mapsFirst(focusApart(next.spec.elements));
    plate = { ...next, caseId };
    opened += 1;
    titleField = next.title;
    saved = signed(next.title, next.spec);
    remember();
    tuckSidebar(true);
  }

  function newPlate(template = null) {
    const spec = template ? fromTemplate(template.data, { view: mapGround(), layers: mapLayers() })
      : houseLayout({ view: mapGround(), layers: mapLayers() });
    startPlate(spec);
  }

  /**
   * A new plate as the questions answered it (`NewPlateDialog`): the house layout, a
   * ready plate laid out for the paper picked (Before and after set on a comparison of
   * the case when one was picked), a blank page, or one of the analyst's templates set
   * on it, over the ground the Map looks at or round the layers picked, in its own look
   * or the one picked.
   */
  async function makePlate({ from, where, layers, format, look, comparison = '' }) {
    creating = false;
    const view = (where === 'layers' && framed(rows.filter((row) => layers.includes(row.name)).map((row) => row.bbox).filter(Boolean))) || mapGround(layers);
    const page = format ? formatPage(format) : null;
    let spec;
    if (from.kind === 'ready') spec = fromTemplate(readyTemplate(from.id, page), { view, layers });
    else if (from.kind === 'empty') spec = { ...houseLayout(page ?? {}), elements: [] };
    else if (from.kind === 'mine') {
      const template = templates.find((entry) => entry.id === from.id);
      if (!template) { toast('That template is no longer kept', 'warn'); return; }
      spec = fromTemplate(template.data, { view, layers });
      if (page) spec = onPaper(spec, page);
    } else spec = houseLayout({ ...(page ?? {}), view, layers });
    if (comparison) {
      const before = { opened, caseId };
      spec = await onComparison(spec, comparison);
      // another plate or case opened while the comparison was read: this one is not wanted now
      if (opened !== before.opened || caseId !== before.caseId) return;
    }
    if (look) spec = inLook(spec, look);
    startPlate(spec);
  }

  /** A new Before and after with its two maps on a comparison's sides and days; as laid out, and said, when the comparison cannot be read. */
  async function onComparison(spec, name) {
    let session;
    try { session = await api.get(`/api/cases/${caseId}/compare/sessions/${encodeURIComponent(name)}`); }
    catch (error) { toast(`${error?.message ?? 'The comparison could not be read'}: the plate starts on its own grounds`, 'warn', 6000); return spec; }
    if ([session?.spec?.a, session?.spec?.b].some((side) => side?.provider === WAYBACK_ID)) await readReleases();
    const made = pairOnComparison(spec.elements, session, { offered: grounds.map(([id]) => id), dayOf: (map) => sideDay(map, { grounds, releases, years }) });
    sayLost(made.lost);
    return { ...spec, elements: made.elements };
  }

  /** Says which sides of a comparison a plate laid on World Imagery, and why. */
  function sayLost(lost) {
    const said = lostSaid(lost, providers);
    if (said) toast(said, 'warn', 8000);
  }

  function startPlate(spec) {
    openSpec({ name: null, title: caseState.current?.name ? `${caseState.current.name} map` : 'Map plate', spec });
    // never written yet: the first save files it, whether or not anything moves
    saved = '';
    autosave.schedule();
  }

  async function open(name) {
    try {
      const loaded = await api.get(`/api/cases/${caseId}/map-plates/${encodeURIComponent(name)}`);
      openSpec({ name: loaded.name, title: loaded.title, spec: loaded.spec, pictured: !!loaded.thumb, savedAt: loaded.updated_at ?? null });
    } catch (error) { toast(error.message, 'danger'); }
  }

  /** The plate just opened shown on the day and the step a page in a note was filed on, as far as the plate still has them. */
  async function landOn({ day = '', step = '' }) {
    await tick();
    if (!plate || plate.template) return;
    if (day) pickDay(day);
    if (step && stepsOf(spec, day || at).some((item) => item.id === step)) pickStep(step);
  }

  /** A template opened to be edited, from Settings or from the list of plates, where Done goes back to. */
  async function editTemplate(id, from = 'plates') {
    await readTemplates();
    const found = templates.find((item) => item.id === id);
    if (!found) { toast('That template is no longer kept', 'warn'); return; }
    openSpec({ template: { id: found.id, name: found.name, from }, title: found.name,
      spec: fromTemplate(found.data, { view: mapGround(), layers: [] }) });
  }

  // Handed over from Files, the Board, Settings or the Map.
  $effect(() => {
    const name = uiState.openPlate;
    if (uiState.tool !== 'plate' || !name || !caseId) return;
    const where = uiState.openPlateAt;
    uiState.openPlate = null;
    uiState.openPlateAt = null;
    untrack(async () => { await open(name); if (where) await landOn(where); });
  });
  $effect(() => {
    const id = uiState.openPlateTemplate;
    if (uiState.tool !== 'plate' || !id) return;
    uiState.openPlateTemplate = null;
    untrack(() => editTemplate(id, 'settings'));
  });
  $effect(() => {
    if (uiState.tool !== 'plate' || !uiState.newPlate || !caseId) return;
    uiState.newPlate = false;
    untrack(async () => { await autosave.flush(); newPlate(); });
  });

  /**
   * The case's own column folds while a plate is open, so the page has the room; it
   * comes back as it was when the plate closes or the tool is left.
   */
  let sidebarWas = null;
  function tuckSidebar(on) {
    if (on && sidebarWas === null) { sidebarWas = uiState.sidebarOpen; uiState.sidebarOpen = false; }
    else if (!on && sidebarWas !== null) { uiState.sidebarOpen = sidebarWas; sidebarWas = null; }
  }
  // folded while a plate is open on this tool, back as it was otherwise, a case change included
  $effect(() => { const on = uiState.tool === 'plate' && !!plate; untrack(() => tuckSidebar(on)); });

  /** A template's edit ends where it began: in Settings, or on the list of plates. */
  async function leaveTemplate() {
    const back = plate?.template?.from;
    await close();
    if (back === 'settings') uiState.tool = 'settings';
  }

  async function close() {
    await autosave.flush();
    // the list shows the plate as it was left: a preview still owed is drawn before its maps go
    await Promise.race([previewNow(), wait(4000)]);
    plate = null;
    tuckSidebar(false);
    refresh();
  }

  // -- room round the page -------------------------------------------------------------

  const listShown = $derived(focus ? floating.list : layout.list);
  const inspectorShown = $derived(focus ? floating.inspector : layout.inspector);
  /** The list or the inspector put away or brought back: beside the page, or over it in focus. */
  function panel(which) {
    if (focus) floating = { ...floating, [which]: !floating[which] };
    else togglePanel(which);
  }
  /**
   * Focus on, and the screen asked for at the same press, as browsers want; a
   * browser that refuses leaves the page the whole window instead. Off, the screen
   * is given back.
   */
  function setFocus(on) {
    focus = on;
    floating = { list: false, inspector: false };
    adding = null;
    if (on && toolEl?.requestFullscreen && !document.fullscreenElement) toolEl.requestFullscreen().catch(() => {});
    if (!on && toolEl && document.fullscreenElement === toolEl) document.exitFullscreen().catch(() => {});
  }
  // Esc leaves the screen without asking the page: focus ends with it
  $effect(() => toolEl ? followFullscreen(toolEl, (held) => { if (!held && focus) setFocus(false); }) : undefined);
  // focus ends with the plate or the tool; while it holds, the app's bars and rail step aside
  $effect(() => { if (uiState.tool !== 'plate' || !plate) untrack(() => { if (focus) setFocus(false); }); });
  $effect(() => { uiState.focusMode = focus; });
  const toggleAdd = (anchor) => { adding = adding ? null : anchor; };

  // -- a tab of its own ----------------------------------------------------------------

  const opening = splitHash(location.hash);
  /** This tab is the plate on its own, opened from another (`lib/hash.js`): the app takes its bars away. */
  const solo = readSolo(opening.params);
  /** The plate the address names, opened once its case is. */
  let waiting = solo && opening.route === 'plate' && opening.params.get('plate')
    ? { caseId: opening.params.get('case'), name: opening.params.get('plate') } : null;
  $effect(() => {
    if (!waiting || !caseId || uiState.tool !== 'plate') return;
    const { caseId: owner, name } = waiting;
    waiting = null;
    if (!owner || owner === caseId) untrack(() => open(name));
  });
  // the address keeps naming the plate shown, so a reload opens it again
  $effect(() => {
    if (!solo || uiState.tool !== 'plate') return;
    const params = { case: caseId ?? '', plate: plate && !plate.template ? plate.name ?? '' : '', solo: '1' };
    untrack(() => settlePlace('plate', params));
  });

  /**
   * The plate in a tab of its own, to put on another screen. It is written first so
   * the tab opens on what is here, and this tab goes back to the list rather than
   * saving over it. The tab is opened at the press, as browsers allow, and pointed
   * at the plate once it is written.
   */
  async function detach() {
    if (!plate || plate.template) return;
    const tab = window.open('', '_blank');
    if (!tab) { toast('The browser refused a new tab. Allow pop-ups for this page', 'warn', 8000); return; }
    const doc = plate;
    try { await autosave.flush(); } catch { /* the save status says what was not written */ }
    if (!doc.name || !doc.caseId) { tab.close(); toast('The plate could not be written, so it stays here', 'warn'); return; }
    tab.location.href = `${location.pathname}${location.search}${buildHash('plate', { case: doc.caseId, plate: doc.name, solo: '1' })}`;
    if (plate === doc) await close();
    toast(`“${doc.title}” is open in its own tab`, 'info', 3000);
  }

  /** One plate, one tab: a tab that opens this plate takes it, and this one writes what it has and lets it go. */
  const tabs = plateTabs({
    onlost: async (held) => {
      const doc = plate;
      if (!doc || doc.caseId !== held.caseId || doc.name !== held.name) return;
      try { await autosave.flush(); } catch { /* the save status says what was not written */ }
      if (plate === doc) { plate = null; refresh(); }
      tabs.saved(held.caseId, held.name);
      toast(`“${doc.title}” is open in another tab now`, 'info', 4000);
    },
    // written by the tab that let it go after this one read it: read it again, unless something was done here meanwhile
    onsaved: (held) => {
      if (plate?.name !== held.name || plate.caseId !== held.caseId || canUndo) return;
      if (signed(plate.title, plate.spec) === saved) open(held.name);
    },
  });
  onDestroy(() => tabs.close());
  $effect(() => {
    const owner = plate && !plate.template ? plate.caseId : null;
    const name = plate?.name ?? null;
    untrack(() => tabs.hold(owner, name));
  });

  // A plate goes to the Trash in one press, as it always has, unless something else in
  // the case leans on it: then the dialog says what before anything goes.
  let removing = $state(null); // { row, target } while that dialog is up
  let asking = null; // the plate whose preview is on its way: a second press waits for it
  async function askRemove(row) {
    if (asking) return;
    asking = row.name;
    try {
      const target = { caseId, named: [{ tool: 'plate', name: row.name }] };
      if (await touchesNothing(target)) await remove(row);
      else removing = { row, target };
    } finally {
      asking = null;
    }
  }

  async function remove(row) {
    try {
      await api.del(`/api/cases/${caseId}/map-plates/${encodeURIComponent(row.name)}`);
      toast(`“${row.title}” is in the Trash`, 'ok');
      refresh();
    } catch (error) { toast(error.message, 'danger'); }
  }

  /** A copy of a plate, to make a variant of it: the same page under the next free name, its preview with it. */
  async function duplicatePlate(row) {
    try {
      const answer = await api.post(`/api/cases/${caseId}/map-plates/${encodeURIComponent(row.name)}/duplicate`, {});
      toast(`“${answer.title}” made`, 'ok');
      await refresh();
    } catch (error) { toast(error.message, 'danger'); }
  }

  /** A copy of a plate on another paper, laid out again for it: the same map for a story, a feed post, a slide. */
  async function copyFor(row, [, label, page]) {
    try {
      const loaded = await api.get(`/api/cases/${caseId}/map-plates/${encodeURIComponent(row.name)}`);
      const answer = await api.post(`/api/cases/${caseId}/map-plates`, { title: `${loaded.title}, ${label.split(',')[0].toLowerCase()}`, spec: relaid(loaded.spec, page) });
      toast(`“${answer.title}” made`, 'ok');
      await refresh();
    } catch (error) { toast(error.message, 'danger'); }
  }

  async function renamePlate(row, title) {
    const name = title.trim();
    if (!name || name === row.title) return;
    try {
      const loaded = await api.get(`/api/cases/${caseId}/map-plates/${encodeURIComponent(row.name)}`);
      await api.post(`/api/cases/${caseId}/map-plates`, { title: name, spec: loaded.spec, rename_from: row.name });
      await refresh();
    } catch (error) { toast(error.message, 'danger'); }
  }

  // -- saving --------------------------------------------------------------------------

  let saved = '';
  /** The plate as written, worked out once a change for the save, the undo and the page, which all watch it. */
  const written = $derived(plate ? JSON.stringify(plate.spec) : '');
  /** What a save is compared on: the name and the plate. */
  const signed = (title, spec, text = JSON.stringify(spec)) => `${title}\u0000${text}`;
  const autosave = createAutosave({ write: () => write() });
  $effect(() => {
    if (!plate) return;
    const signature = signed(plate.title, null, written);
    if (signature !== saved) untrack(() => autosave.schedule());
  });
  $effect(() => { if (uiState.tool !== 'plate') untrack(() => autosave.flush()); });

  /**
   * Write the plate as it is now, into the case it was opened in, whichever case is
   * open by the time the write runs. A name another plate holds is refused by the
   * server; the plate keeps the name it had, and says so, rather than failing every
   * save after it.
   */
  async function write() {
    const doc = plate;
    if (!doc) return;
    // what is sent, read in the same moment the request takes it: an edit made while it travels is written next
    const text = JSON.stringify(doc.spec);
    const signature = signed(doc.title, null, text);
    if (signature === saved) return;
    if (doc.template) {
      await saveTemplate('map', { id: doc.template.id, name: doc.title, data: templateOf(doc.spec) });
      saved = signature;
      return;
    }
    if (!doc.caseId) return;
    let answer;
    try {
      answer = await api.post(`/api/cases/${doc.caseId}/map-plates`, {
        title: doc.title, spec: doc.spec, ...(doc.name ? { rename_from: doc.name } : {}) });
    } catch (error) {
      if (error.status === 409 && doc.name && plate === doc) {
        toast(`${error.message}; the plate keeps the name “${doc.name}”`, 'warn', 6000);
        doc.title = doc.name;
        titleField = doc.name;
        return;
      }
      throw error;
    }
    if (plate !== doc) return;
    saved = signed(answer.title, null, text);
    if (doc.name !== answer.name || doc.title !== answer.title) {
      doc.name = answer.name;
      doc.title = answer.title;
      titleField = answer.title;
    }
    keepPreview();
  }

  function commitTitle() {
    const title = titleField.trim();
    if (!title) { titleField = plate.title; return; }
    plate.title = title;
  }

  // The preview the lists show, drawn a while after the last change, from the maps as they are.
  let previewTimer = null;
  /** A change is written whose preview is not drawn yet. */
  let previewOwed = false;
  function keepPreview() {
    clearTimeout(previewTimer);
    previewOwed = true;
    previewTimer = setTimeout(drawPreview, 4000);
  }
  async function drawPreview() {
    clearTimeout(previewTimer);
    if (!plate?.name || plate.template || !plate.caseId || exporting || plateExport.running || playing) return;
    previewOwed = false;
    const { name, caseId: owner } = plate;
    try {
      // the page as it shows, on the plate's own day
      const canvas = await render(160 / pageSize(plate.spec.page).width, undefined, { quick: true });
      const blob = await canvasBlob(canvas);
      release(canvas);
      const body = new FormData();
      body.append('file', blob, 'preview.png');
      if (plate?.name === name) await api.put(`/api/cases/${owner}/map-plates/${encodeURIComponent(name)}/thumb`, body);
      if (plate?.name === name) plate.pictured = true;
    } catch { /* the list shows the plate without its picture */ }
  }
  /** The preview drawn now when one is owed, or when the plate never had one, before the plate is let go. */
  function previewNow() {
    if (!plate?.name || plate.template || (!previewOwed && plate.pictured)) return Promise.resolve();
    return drawPreview();
  }

  // -- undo ----------------------------------------------------------------------------

  let history = [];
  let future = [];
  let last = '';
  let undoTimer = null;
  /** A change that has held still for half a second is one step back. */
  function remember() { last = JSON.stringify(plate?.spec ?? null); }
  $effect(() => {
    if (!plate) return;
    const now = written;
    untrack(() => {
      clearTimeout(undoTimer);
      undoTimer = setTimeout(() => {
        if (now === last) return;
        history = [...history.slice(-49), last];
        future = [];
        last = now;
        canUndo = true; canRedo = false;
      }, 500);
    });
  });
  let canUndo = $state(false);
  let canRedo = $state(false);
  function undo() {
    if (!history.length || !plate) return;
    clearTimeout(undoTimer);
    future = [JSON.stringify(plate.spec), ...future];
    last = history.at(-1);
    history = history.slice(0, -1);
    plate.spec = JSON.parse(last);
    canUndo = history.length > 0; canRedo = true;
    selection = selection.filter((id) => plate.spec.elements.some((element) => element.id === id));
  }
  function redo() {
    if (!future.length || !plate) return;
    clearTimeout(undoTimer);
    history = [...history, JSON.stringify(plate.spec)];
    last = future[0];
    future = future.slice(1);
    plate.spec = JSON.parse(last);
    canUndo = true; canRedo = future.length > 0;
    selection = selection.filter((id) => plate.spec.elements.some((element) => element.id === id));
  }

  // -- the plate's day -----------------------------------------------------------------

  const spec = $derived(plate?.spec ?? null);
  const elements = $derived(spec?.elements ?? []);

  /** The plate's tracked layers, on any of its maps. */
  const tracked = $derived(rows.filter((row) => isTracked(row) && elements.some((element) => element.kind === 'map'
    && element.layers?.some((entry) => entry.name === row.name))));
  /** Each map's entry of a tracked layer: what one leaves out moves no day of the plate's. */
  const trackedEntries = $derived(elements.filter((element) => element.kind === 'map')
    .flatMap((map) => (map.layers ?? []).filter((entry) => tracked.some((row) => row.name === entry.name))));
  const layerMoments = $derived([...new Set(trackedEntries.flatMap((entry) => keptMoments(addedLayers.collection(entry.name), entry)))].sort());
  /** Whether the plate's layers are dated to the minute, so it may play hour by hour, and whether it does (`hours.js`). */
  const canHours = $derived(hasHours(layerMoments));
  const hourly = $derived(canHours && byHour(spec));
  /** The moments the plate's layers change at, as it plays them: each day once, unless it plays hour by hour. */
  const moments = $derived(momentsAs(layerMoments, hourly));
  /** A layer as the plate reads it: each day as it ended, unless it plays hour by hour. */
  const layerRead = (collection) => (hourly ? collection : byDay(collection));
  const playable = $derived(moments.length > 0 && !plate?.template);
  const time = $derived({ ...(exportTime ?? (playBeat ? { ...(spec?.time ?? {}), at: playBeat.day } : spec?.time) ?? { at: null, trail: true, since: null, window: null }), hours: hourly });
  const at = $derived(time.at ?? null);
  /** The days a played plate goes through: each change of its layers, each day that holds steps, each day added to it. */
  const playedDays = $derived(spec && playable ? daysPlayed(spec, moments, hourly) : moments);
  /** Whether the play goes through the day shown. */
  const dayPlayed = $derived(!playable || playedDays.includes(dayOf(at)));
  /** The played days the video goes through: all but those hidden from it, which the editor still shows. */
  const videoPlayed = $derived(spec && playable ? videoDays(spec, playedDays) : playedDays);
  const daySkipped = $derived(playable && (spec?.skipped ?? []).includes(dayOf(at)));

  /**
   * A plate whose layers change stands on a day of the calendar, never on a now that
   * would slide to the next day. One that stands on none, or keeps something under its
   * page, is put on the day it was last saved, on its layers' clock (today for a new
   * one), and opens there. Settling it is not a step to take back.
   */
  $effect(() => {
    if (!plate || !playable || plate.template || !unsettled(plate.spec)) return;
    untrack(() => {
      const saved = new Date(plate.savedAt ?? Date.now());
      const day = momentNow(hourly ? tracked[0]?.track : { ...tracked[0]?.track, precision: 'day' }, Number.isFinite(saved.getTime()) ? saved : new Date());
      Object.assign(plate.spec, settleOn(plate.spec, day));
      remember();
    });
  });
  // played day by day, a plate left on an hour stands on its day
  $effect(() => {
    if (!plate || !playable || hourly || !timed(plate.spec.time?.at)) return;
    untrack(() => {
      plate.spec.time.at = dayPart(plate.spec.time.at);
      remember();
    });
  });

  /** How many steps each day holds, for the days' track. */
  const stepCounts = $derived(Object.fromEntries(Object.entries(spec?.steps ?? {}).map(([day, list]) => [day, list.length])));
  /** The plate shown on another day, or moment, from its day itself. */
  function pickDay(key) {
    if (playing) stop();
    if (key !== plate.spec.time.at) plate.spec.time.step = null;
    plate.spec.time.at = key;
  }
  /** What the maps show of the past. */
  function setPast(patch) {
    if (playing) stop();
    Object.assign(plate.spec.time, patch);
  }
  /** The plate played hour by hour, or day by day, the steps of each hour following it (`hours.withHours`). */
  function setHours(on) {
    if (playing) stop();
    const made = withHours(spec, on, playDays(spec, layerMoments));
    if (made.full) { toast(`${momentLabel(made.full)} would hold more than ${MAX_STEPS} slides day by day`, 'warn', 6000); return; }
    Object.assign(spec, made);
  }

  // -- the steps of the day ------------------------------------------------------------

  const stepped = $derived(!!spec && hasSteps(spec));
  /** The step shown: the play's, an export's, else the plate's own, while its day holds it. */
  const stepId = $derived(playBeat ? playBeat.step : exportTime ? exportStep : currentStep(spec, at)?.id ?? null);
  const place = $derived(spec ? placeOf(spec, at, stepId) : null);
  const daySteps = $derived(spec ? stepsOf(spec, at) : []);
  /**
   * The play bar under the page: the plate's days and the day's steps. A plate that plays nothing
   * yet keeps it too, as tall, with + Slide, so a sequence is in sight and the first slide moves
   * nothing on the page. A template keeps no steps, and has none.
   */
  const barShown = $derived(!!plate && !plate.template);
  /** The plate plays nothing yet: no days from its layers, no steps. */
  const still = $derived(!moments.length && !daySteps.length);
  const stepIndex = $derived(daySteps.findIndex((item) => item.id === stepId));
  /** How long a played map flies to the next framing: the share of the transition the video gives the move, none where it cuts in. */
  const glide = $derived(transit?.plan.move ? ((transit.plan.first / TWEEN_FPS) * 1000) / speed : 0);

  function pickStep(id) {
    if (playing) stop();
    spec.time.step = id;
    selection = selection.filter((sid) => spec.elements.some((element) => element.id === sid && shownOn(element, at, placeOf(spec, at, id))));
  }
  /** A new step after the one shown, or at the end of the day from the day itself; shown at once. */
  function newStep() {
    if (playing) stop();
    const after = stepId ?? daySteps.at(-1)?.id ?? null;
    const made = addStep(spec, at, after);
    if (!made) { toast(TOO_MANY_STEPS, 'warn'); return null; }
    spec.steps = made.steps;
    spec.time.step = made.step.id;
    selection = [];
    return made.step.id;
  }
  /** A ready sequence of steps after the one shown, the main map framed by each as it looks now, the transitions on. */
  function addSequence(kind) {
    if (playing) stop();
    const main = mainMap(spec);
    const made = withSequence(spec, at, kind, { map: main, view: main ? views[main.id]?.view ?? main.view : null, after: stepId ?? daySteps.at(-1)?.id ?? null });
    if (!made) { toast(TOO_MANY_STEPS, 'warn'); return; }
    Object.assign(spec, { steps: made.steps, framing: made.framing, elements: made.elements, transitions: made.transitions });
    spec.time.step = made.step;
    selection = [];
    toast(`${SEQUENCES[kind].label} added: each slide is renamed, timed or removed from its ⋯`, 'ok', 5000);
  }
  /**
   * The picked elements a played plate shows on some days only, while a day (not a step) is shown:
   * the pill over the page offers them every day, the rule that a mark belongs to its day kept.
   */
  const pickedDated = $derived(spec && playable && !stepId ? spec.elements.filter((element) => selection.includes(element.id) && (element.onward || element.until)) : []);
  function everyDay() {
    for (const element of pickedDated) Object.assign(element, { onward: null, until: null });
  }
  /** The step shown holds nothing of its own yet and follows another step: it can be that one's copy. */
  const emptyStep = $derived(!!spec && stepIndex > 0 && !spec.elements.some((element) => element.step === stepId) && !spec.framing?.[stepId]);
  /** The empty step shown made a copy of the one before it, marks and framing included, in its place. */
  function copyPrevious() {
    const previous = daySteps[stepIndex - 1];
    if (!previous || !emptyStep) return;
    dropStep(stepId);
    duplicateStep(previous.id);
  }
  /** A copy of a step right after it, shown at once. */
  function duplicateStep(id) {
    if (playing) stop();
    const made = duplicatedStep(spec, at, id);
    if (!made) { toast(daySteps.length >= MAX_STEPS ? TOO_MANY_STEPS : TOO_MANY_MAPS, 'warn', 6000); return; }
    Object.assign(spec, { steps: made.steps, framing: made.framing, elements: made.elements });
    spec.time.step = made.step;
    selection = [];
  }
  function dropStep(id) {
    plate.spec = withoutStep(plate.spec, id);
    selection = selection.filter((sid) => plate.spec.elements.some((element) => element.id === sid));
  }
  /** A step as the strip names it: its own name, else its place in the day. */
  const stepName = (index, day = at) => stepsOf(spec, day)[index]?.name || `Slide ${index + 1}`;
  /** The days and steps the play goes through, from the plate's day when it has none followed over time. */
  const sequence = $derived(spec ? beats(spec, playable ? videoPlayed : [at]) : []);
  /** How long the beats `list` run in a played export, each held its own seconds, an MP4's transitions included. */
  const runSeconds = (list, format = 'mp4') => totalSeconds(list)
    + (format === 'mp4' ? list.reduce((sum, _, index) => sum + (transitionInto(list, index)?.frames ?? 0) / TWEEN_FPS, 0) : 0);
  /** How long a played export runs over `days`, as many beats as it draws. */
  const runtime = (days, format = 'mp4') => runSeconds(beats(spec, playable ? days : [at]).slice(0, MOST_BEATS), format);
  /** How the video comes into the beat `index` of `list` from the one before, or null where it cuts (`tween.transitionInto`). */
  const transitionInto = (list, index) => transitionIntoBeat(spec, list, index, order);
  /** What the video plays, at the end of the bar: its days, its slides and how long it runs, counted as the export draws them. */
  const playLine = $derived.by(() => {
    if (!spec) return '';
    const list = sequence.slice(0, MOST_BEATS);
    return playSaid(list, runSeconds(list), !playable ? null : hourly ? 'moment' : 'day');
  });

  // -- framing a map day by day ---------------------------------------------------------

  /** The days and steps in the order they are played, as their framings are kept; a day hidden from the video keeps its place. */
  const framedBeats = $derived(spec ? beats(spec, playable ? playedDays : [at]) : []);
  const order = $derived(beatKeys(framedBeats));
  /** The day or the step shown, as its framing is kept. */
  const shownKey = $derived(beatKey(at, stepId));
  /** How a map is framed on the day or step shown. */
  const framingFor = (map) => framingOf(spec, map, order, shownKey);
  /** What moves with a map framed again by the hand on the day or step shown. */
  const followsMap = (map) => followsFraming(spec, map, framedBeats, { day: at, step: stepId });
  /** The map framed by the hand on the day or step shown: its own framing there, or the map's view on the first. */
  function mapView(map, view) {
    const framed = framingFor(map);
    if (framed.own) spec.framing = framedAs(spec, shownKey, map.id, view);
    else if (framed.first) map.view = view;
  }
  /** The day or step shown keeps the framing before it, or takes a copy of it to frame the map its own way. */
  function keepFraming(map, keep) {
    spec.framing = framedAs(spec, shownKey, map.id, keep ? null : { ...framingFor(map).view });
  }

  /** The map picked alone, whose Sentinel-2 pass the inspector and its bar pick on one calendar. */
  const pickedMap = $derived(selection.length === 1 ? elements.find((element) => element.id === selection[0] && element.kind === 'map') ?? null : null);
  const sentinel = createPlateSentinel({ target: () => pickedMap, place: (map) => { const { lat, lon } = framingFor(map).view; return { lat, lon }; },
    notify: toast, api });

  function changeStep(id, patch) {
    const list = stepsOf(spec, at).map((item) => (item.id === id ? { ...item, ...patch } : item));
    spec.steps = { ...(spec.steps ?? {}), [dayOf(at)]: list };
  }
  /** The day shown held its own seconds in the video, or (null) the plate's again. */
  function holdDay(seconds) {
    const holds = { ...(spec.holds ?? {}) };
    const bound = seconds === null ? null : boundSeconds(seconds);
    if (bound === null) delete holds[dayOf(at)]; else holds[dayOf(at)] = bound;
    spec.holds = holds;
  }
  /** Every day that says nothing of its own held these seconds. */
  function holdPlate(seconds) {
    const bound = boundSeconds(seconds);
    if (bound !== null) spec.time.hold = bound;
  }

  // -- playing -------------------------------------------------------------------------

  let playTimer = null;
  /** The transition the play is going through: its plan, what comes and goes, and how far it has got (`k`, 0 to 1). */
  let transit = $state(null);
  let transitFrame = 0;
  /** The play goes through `plan` over `lead` ms, frame by frame, as the video will; null ends it. */
  function passing(plan, lead = 0) {
    cancelAnimationFrame(transitFrame);
    if (!plan || !(lead > 0)) { transit = null; return; }
    const start = performance.now();
    transit = { plan, fresh: new Set(plan.changed.fresh), gone: new Set(plan.changed.gone), k: 0 };
    const tick = (now) => {
      if (!transit) return;
      const k = Math.min(1, (now - start) / lead);
      if (k >= 1) { transit = null; return; }
      transit = { ...transit, k };
      transitFrame = requestAnimationFrame(tick);
    };
    transitFrame = requestAnimationFrame(tick);
  }
  /** What the page draws of the transition under way: what comes in and what goes. */
  const transitDecor = $derived.by(() => {
    if (!transit) return {};
    const { coming, going, mode } = playedTransit(transit.plan, transit.k);
    return { reveal: { ids: transit.fresh, t: coming, mode }, leaving: { ids: transit.gone, t: going } };
  });
  /**
   * Through the days the plate's layers change on, each followed by its steps, the
   * steps' clips running in their boxes, without writing a day of it until it stops.
   */
  function play() {
    if (playing) { stop(); return; }
    const list = sequence;
    if (list.length < 2) return;
    playing = true;
    let index = list.findIndex((beat) => dayOf(beat.day) === dayOf(spec.time.at) && beat.step === stepId) + 1;
    // from a day hidden from the video, the play starts at the next day it goes through
    if (index <= 0 && daySkipped) index = list.findIndex((beat) => dayOf(beat.day) > dayOf(spec.time.at));
    if (index <= 0 || index >= list.length) index = 0;
    const next = () => {
      if (!playing || !plate) return;
      const beat = list[index];
      // the video comes into the beat by its transition, then holds it its own seconds
      const plan = transitionInto(list, index);
      const lead = plan ? ((plan.frames / TWEEN_FPS) * 1000) / speed : 0;
      passing(plan, lead);
      playBeat = { day: beat.day, step: beat.step };
      const held = lead + (beat.seconds * 1000) / speed;
      index += 1;
      if (index >= list.length) {
        if (!loop) { playTimer = setTimeout(stop, held); return; }
        index = 0;
      }
      playTimer = setTimeout(next, held);
    };
    next();
  }
  /** The play stops on the day and the step it reached, which the plate then keeps. */
  function stop() {
    clearTimeout(playTimer);
    passing(null);
    playing = false;
    if (playBeat && plate) { plate.spec.time.at = playBeat.day; plate.spec.time.step = playBeat.step; }
    playBeat = null;
  }
  $effect(() => { if (!plate || uiState.tool !== 'plate') untrack(() => { if (playing) stop(); }); });

  // -- the page's elements -------------------------------------------------------------

  const measure = $derived(textMeasurer(spec?.theme));
  const birth = () => bornAt(at, playable, stepId);

  /** Put new elements on the page, maps under the rest, and pick the last. */
  function put(...added) {
    spec.elements = mapsFirst([...spec.elements, ...added]);
    selection = [added.at(-1).id];
  }

  const BLOCK_KINDS = new Set(BLOCK_ADDS.map(([kind]) => kind));
  /** Add › From the case: each tile, and the section of the panel it opens on. */
  const FROM_CASE = { comparison: 'comparison', proof: 'proof', located: 'media' };
  function add(kind) {
    if (!spec) return;
    if (kind === 'step') { if (!plate.template) newStep(); return; }
    if (FROM_CASE[kind]) { if (!plate.template) fromCase = { anchor: focus ? focusAdd : addButton, what: FROM_CASE[kind] }; return; }
    if (SEQUENCES[kind]) { if (!plate.template) addSequence(kind); return; }
    const was = placing;
    placing = null;
    const main = mainMap(spec);
    const placed = { label: 'label', number: 'label', note: 'label', arrow: 'arrow', measure: 'measure', ring: 'ring', cone: 'cone', zone: 'zone',
      spotlight: 'zone', line: 'line', symbol: 'symbol', focus: 'focus' };
    if (placed[kind]) {
      if (!main) { toast('Put a map on the page first', 'warn'); return; }
      // a second press on the armed tool puts it down
      placing = was?.preset === kind ? null : { kind: placed[kind], preset: kind };
      return;
    }
    const { width, height } = pageSize(spec.page);
    if (BLOCK_KINDS.has(kind)) {
      const made = block(kind, { width, height, map: main?.box ?? null, theme: spec.theme, id: newId });
      if (stepId) for (const element of made) Object.assign(element, bornAt(at, playable, stepId));
      put(...made);
      return;
    }
    const of = main?.id;
    const needsMap = ['inset', 'legend', 'scale', 'north', 'credits', 'detail'].includes(kind);
    if (needsMap && !of) { toast('Put a map on the page first', 'warn'); return; }
    if (['map', 'detail', 'inset'].includes(kind) && mapCount(spec.elements) >= MAX_MAPS) { toast(TOO_MANY_MAPS, 'warn', 6000); return; }
    const [mx, my, mw, mh] = main?.box ?? [10, 10, width - 20, height - 20];
    const box = (x, y, w, h) => [x, y, w, h].map((value) => Math.round(value * 10) / 10);
    const id = newId(kind);
    let element;
    switch (kind) {
      case 'map': element = { id, kind: 'map', box: box(width * 0.3, height * 0.3, width * 0.4, height * 0.4), view: { ...(main?.view ?? mapGround()) },
        basemap: main?.basemap ?? 'plain', overlays: [...(main?.overlays ?? ['relief'])], grid: 'none',
        // the page's first map draws what a new plate would (a template keeps none), on the ground of the page's look
        layers: main ? JSON.parse(JSON.stringify(main.layers ?? [])) : plate.template ? [] : mapLayers().map((name) => ({ name, hidden: [], stroke: 1, icons: 1 })) };
        if (!main && THEMES[spec.theme.preset]) element = inLook({ theme: spec.theme, elements: [element] }, spec.theme.preset).elements[0];
        break;
      case 'detail': element = { id, kind: 'map', of, box: box(mx + mw - 64, my + 4, 60, 45), view: { ...main.view, zoom: Math.min(20, main.view.zoom + 2.5) },
        basemap: main.basemap, overlays: [...(main.overlays ?? [])], layers: JSON.parse(JSON.stringify(main.layers ?? [])), grid: 'none', name: 'Detail' }; break;
      case 'inset': element = { id, kind: 'inset', of, box: box(mx + mw - 52, my + mh - 42, 48, 38), border: true, zoom: null }; break;
      case 'legend': element = { id, kind: 'legend', of, box: box(mx + 4, my + 4, 55, 40), size: 8, border: true, fill: spec.theme.paper }; break;
      case 'scale': element = { id, kind: 'scale', of, box: box(mx + 4, my + mh - 10, 40, 6), fill: spec.theme.paper }; break;
      case 'north': element = { id, kind: 'north', of, box: box(mx + mw - 12, my + 4, 8, 12), fill: spec.theme.paper }; break;
      case 'credits': element = { id, kind: 'credits', of, box: box(mx, my + mh + 1, mw, 5), size: 5.5, align: 'right' }; break;
      case 'timeline': element = { id, kind: 'timeline', box: box(mx, my + mh - 16, mw, 12), size: 7, fill: spec.theme.paper }; break;
      case 'text': element = { id, kind: 'text', box: box(width / 2 - 40, height / 2 - 5, 80, 10), text: 'Text', size: 11, weight: 400, align: 'left' }; break;
      case 'stamp': element = { id, kind: 'text', name: 'Stamp', box: box(width / 2 - 45, height / 2 - 9, 90, 18), text: 'UNCONFIRMED', size: 28, weight: 700,
        align: 'center', valign: 'middle', colour: spec.theme.accent, border: true, upper: true, tracking: 12, rotate: -12, opacity: 0.6 }; break;
      case 'banner': element = { id, kind: 'text', name: 'Banner', box: box(0, height - 9, width, 9), text: '{case} · {date}', size: 9, weight: 700,
        align: 'center', valign: 'middle', colour: '#ffffff', fill: spec.theme.accent, upper: true, tracking: 6 }; break;
      case 'key': element = { id, kind: 'key', box: box(width - 70, height / 2 - 20, 60, 40), size: 8, border: true, fill: spec.theme.paper }; break;
      case 'table': element = { id, kind: 'table', box: box(width - 90, height / 2 - 30, 80, 60), size: 7, source: 'events', rows: 12, border: true, fill: spec.theme.paper }; break;
      case 'qr': element = { id, kind: 'qr', box: box(width - 30, height - 30, 22, 22), text: '' }; break;
      case 'image': element = { id, kind: 'image', box: box(width / 2 - 25, height / 2 - 20, 50, 40) }; break;
      case 'signature': element = { id, kind: 'signature', box: box(width - 64, height - 15, 56, 9), text: '{handle}\n{today}', size: 7, align: 'right' }; break;
      case 'brand': element = { id, kind: 'brand', box: box(width - 52, height - 7.5, 46, 4.5), text: 'Made with', size: 6, align: 'right' }; break;
      case 'logo': element = { id, kind: 'image', name: 'Logo', src: SIGNATURE, box: box(width - 34, 6, 26, 14) }; break;
      case 'rect': element = { id, kind: 'shape', shape: 'rect', box: box(width / 2 - 30, height / 2 - 20, 60, 40), width: 1, ...birth() }; break;
      case 'ellipse': element = { id, kind: 'shape', shape: 'ellipse', box: box(width / 2 - 25, height / 2 - 20, 50, 40), width: 1, ...birth() }; break;
      case 'rule': element = { id, kind: 'shape', shape: 'line', box: box(width / 2 - 40, height / 2 - 2, 80, 4), width: 1 }; break;
      case 'video': {
        // a video plays on a step: this one while it holds none, else a new one after it
        const free = stepId && !spec.elements.some((item) => item.kind === 'video' && item.step === stepId);
        const on = free ? stepId : newStep();
        if (!on) return;
        element = { id, kind: 'video', box: box(width / 2 - 50, height / 2 - 28, 100, 56.2), step: on, carry: false, src: '', clip: [0, FIRST_SECONDS],
          sound: false, volume: 1, caption: true, text: '', size: 7, fit: 'contain', border: true };
        break;
      }
      default: return;
    }
    // what is made while a step is shown belongs to it
    if (stepId && !element.step) Object.assign(element, bornAt(at, playable, stepId));
    put(element);
  }

  /**
   * A comparison of the case from Add › From the case: as two live maps side by side, each
   * on its side's ground and day, grouped, a badge on each saying its day, and saying what a
   * plate could not draw; or as the newest image kept from it, Compare's marks included.
   */
  /** What Add › From the case picked, laid on the page: a comparison, a proof's picture, a placed file pointing at its place, or files laid as angles. */
  function putFromCase({ what, row, how }) {
    if (what === 'comparison') { putComparison(row, how); return; }
    if (what === 'angles') { layAngles(row, how); return; }
    const main = mainMap(spec);
    if (what === 'proof') {
      const point = row.points?.[0];
      const element = linked('image', main, row.png, point ? [point.lon, point.lat].map((value) => Math.round(value * 1e6) / 1e6) : null);
      if (element) element.name = row.title || row.name;
      return;
    }
    const media = linkedMedia({ media_path: row.path, media_kind: row.media_kind });
    if (!media) return;
    const element = linked(media.as === 'video' ? 'video' : 'image', main, row.path, [row.lon, row.lat].map((value) => Math.round(value * 1e6) / 1e6));
    if (element && row.title) element.name = row.title;
  }
  /**
   * Files filmed from several places laid as angles of one event: on the day, a view cone at
   * each place facing the middle of them all (`lib/plate/angles.js`); then their files,
   * each pointing at its place, either a slide each named for its angle (`apart`), played
   * one after the other, or all on one slide along the foot of the page (`together`),
   * played side by side. One file alone gets its cone facing north. The guess the cones
   * make is said.
   */
  function layAngles(picked, how = 'apart') {
    const main = mainMap(spec);
    if (!main) { toast('Put a map on the page first', 'warn'); return; }
    if (playing) stop();
    const { aimed, cones } = anglesOf(picked.map((row) => [row.lon, row.lat]));
    const day = bornAt(at, playable, null);
    put(...cones.map((cone, index) => ({ id: newId('cone'), kind: 'cone', name: `Angle ${index + 1}`, of: main.id, at: cone.at, box: [0, 0, 1, 1],
      bearing: cone.bearing, spread: 50, reach: cone.reach, look: 'fill', width: 1, size: defaultSize('cone'), ...day })));
    const place = (row) => [row.lon, row.lat].map((value) => Math.round(value * 1e6) / 1e6);
    if (how === 'together' && picked.length > 1) {
      const slide = newStep();
      if (!slide) return;
      changeStep(slide, { name: `${picked.length} angles` });
      const { width, height } = pageSize(spec.page);
      const boxes = angleBoxes(picked.length, width, height);
      put(...picked.map((row, index) => {
        const media = linkedMedia({ media_path: row.path, media_kind: row.media_kind });
        const shared = { id: newId(media?.as === 'video' ? 'video' : 'image'), name: `Angle ${index + 1}`, box: boxes[index], src: row.path,
          at: place(row), of: main.id, leader: 'straight', step: slide, carry: false };
        return media?.as === 'video'
          ? { ...shared, kind: 'video', clip: [0, FIRST_SECONDS], sound: false, volume: 1, caption: true, text: '', size: 7, fit: 'contain', border: true }
          : { ...shared, kind: 'image', fit: 'contain', data: null };
      }));
      for (const element of spec.elements.filter((item) => item.step === slide && item.kind === 'video')) sayCaption(element, element.src);
    } else {
      picked.forEach((row, index) => {
        const slide = newStep();
        if (!slide) return;
        changeStep(slide, { name: `Angle ${index + 1}${row.title ? ` · ${row.title}` : ''}` });
        const media = linkedMedia({ media_path: row.path, media_kind: row.media_kind });
        const element = media && linked(media.as === 'video' ? 'video' : 'image', main, row.path, place(row));
        if (element) element.name = `Angle ${index + 1}`;
      });
    }
    const played = how === 'together' && picked.length > 1 ? 'played together' : 'a slide each';
    toast(picked.length === 1 ? 'Laid with its cone facing north: drag its tip to where the camera looked'
      : `${picked.length} angles laid, ${played}, their cones facing ${aimed ? 'the middle of the places' : 'north'}: drag a tip to turn one`, 'ok', 8000);
  }
  async function putComparison(row, how) {
    const { width, height } = pageSize(spec.page);
    const born = (element) => (stepId && !element.step ? { ...element, ...bornAt(at, playable, stepId) } : element);
    if (how === 'picture') {
      const picture = (row.kept ?? []).at(-1);
      if (!picture) return;
      put(born({ id: newId('image'), kind: 'image', name: row.title || row.session, src: picture.path, fit: 'contain',
        box: [width / 2 - 50, height / 2 - 30, 100, 60].map((value) => Math.round(value * 10) / 10) }));
      return;
    }
    if (mapCount(spec.elements) + 2 > MAX_MAPS) { toast(TOO_MANY_MAPS, 'warn', 6000); return; }
    let session;
    try { session = await api.get(`/api/cases/${plate.caseId ?? caseId}/compare/sessions/${encodeURIComponent(row.session)}`); }
    catch (error) { toast(error?.message ?? 'The comparison could not be read', 'danger'); return; }
    if ([session?.spec?.a, session?.spec?.b].some((side) => side?.provider === WAYBACK_ID)) await readReleases();
    // a pass not picked yet has no day to write: the badge says Before or After
    const made = comparisonOnPlate(session, { width, height, offered: grounds.map(([id]) => id), layers: mainMap(spec)?.layers ?? [],
      theme: spec.theme, newId, group: newId('g'), dayOf: (map) => sideDay(map, { grounds, releases, years }) });
    put(...made.elements.map(born));
    selection = made.elements.map((element) => element.id);
    sayLost(made.lost);
  }

  /** The country under `point` lit on map `of`, the rest of the world drawn back, on the plate's day or step `day`. */
  async function focusAt(of, point, day) {
    const read = world ?? (world = (await import('../lib/plate/world.json')).default);
    const country = countryAt(read, point[0], point[1]);
    if (!country) { toast('No country there: press inside one, a disputed area stands apart', 'warn'); return; }
    put({ id: newId('focus'), kind: 'focus', name: country, of, box: [0, 0, 1, 1], spotlight: { country, dim: 0.55, mode: 'dark' }, ...day });
  }

  /** A text on the map: no leader, standing over its point at `page` (millimetres), moved with it. */
  function textOnMap(of, point, page, text, name = text) {
    const element = { id: newId('label'), kind: 'label', name, of, at: point.map((value) => Math.round(value * 1e6) / 1e6),
      box: [page[0], page[1], 20, 6], text, size: 10, weight: 600, style: 'plain', leader: 'none', end: 'none', ...birth() };
    const [, , w, h] = labelBox(element, measure);
    element.box = [Math.round((page[0] - w / 2) * 10) / 10, Math.round((page[1] - h / 2) * 10) / 10, w, h];
    return element;
  }

  /**
   * A feature's name written as the plate's own text on the map where it was pressed, tied to
   * the feature so it shows when the feature does: it moves and restyles, and the layer's own
   * name for the feature is left out of this map while the label stands (PlatePage's
   * `takenOf`). Deleting the label gives the layer's name back. The layer is never changed.
   */
  function featureNameLabel(map, hit) {
    if (!hit?.name || !hit.key || !hit.at || !hit.point) return;
    const page = [map.box[0] + hit.point[0] / PX_PER_MM, map.box[1] + hit.point[1] / PX_PER_MM];
    put({ ...textOnMap(map.id, hit.at, page, hit.name), ref: { layer: hit.layer, key: hit.key } });
  }
  /** A name of the ground, taken off it, written as the plate's own text on the map where it stood: it moves and restyles. */
  function nameToLabel(map, text, point, page) {
    const element = textOnMap(map.id, point, page, text);
    put(element);
  }

  /** What a press on a map placed, made into its element, on the plate's day when the plate is played. */
  function placed({ map, at: point, to, page, points }) {
    const kind = placing?.kind;
    const preset = placing?.preset;
    const target = placing?.id;
    placing = null;
    if (!kind || !map) return;
    const of = map.id;
    const day = birth();
    if (kind === 'focus') { focusAt(of, point, day); return; }
    if (kind === 'callout') {
      const picture = spec.elements.find((item) => item.id === target);
      if (picture) Object.assign(picture, { at: point.map((value) => Math.round(value * 1e6) / 1e6), of, leader: picture.leader ?? 'straight' });
      return;
    }
    let element;
    // words on the ground are given their size, so the plate saved and opened again writes them as it does now
    const size = (of) => ({ size: defaultSize(of) });
    if (kind === 'label' && preset === 'note') element = textOnMap(of, point, page, 'Text', 'Text on the map');
    else if (kind === 'label') {
      element = { id: newId('label'), kind: 'label', of, at: point.map((value) => Math.round(value * 1e6) / 1e6), box: [page[0] + 3, page[1] - 9, 28, 6],
        text: preset === 'number' ? 'What this number marks' : 'Label', size: 9, weight: 600, style: preset === 'number' ? 'number' : 'bubble', ...day };
      element.box = labelBox(element, measure);
      if (preset === 'number') element.box = [page[0] + 2, page[1] - 8, element.box[2], element.box[3]];
    } else if (kind === 'arrow') element = { id: newId('arrow'), kind: 'arrow', of, at: point, to, box: [0, 0, 1, 1], width: 1.2, ...size('arrow'), ...day };
    else if (kind === 'measure') element = { id: newId('measure'), kind: 'measure', of, at: point, to, box: [0, 0, 1, 1], width: 1, line: 'dashed', ...size('measure'), ...day };
    else if (kind === 'ring') {
      const km = Math.max(0.01, Math.round((distanceKm(point, to)) * 100) / 100);
      element = { id: newId('ring'), kind: 'ring', of, at: point, box: [0, 0, 1, 1], radii: [km, km * 2, km * 3].map((value) => Math.round(value * 100) / 100), look: 'outline', width: 1,
        ...size('ring'), ...day };
    } else if (kind === 'cone') {
      element = { id: newId('cone'), kind: 'cone', of, at: point, box: [0, 0, 1, 1], bearing: Math.round(bearing(point, to)), spread: 60,
        reach: Math.max(0.01, Math.round(distanceKm(point, to) * 100) / 100), look: 'fill', width: 1, ...size('cone'), ...day };
    } else if (kind === 'zone') {
      element = { id: newId('zone'), kind: 'zone', of, points, box: [0, 0, 1, 1], look: preset === 'spotlight' ? 'outline' : 'hatch', width: 1,
        ...(preset === 'spotlight' ? { mask: { on: true, darkness: 0.55 } } : {}), ...size('zone'), ...day };
    } else if (kind === 'line') {
      element = { id: newId('line'), kind: 'line', of, points, box: [0, 0, 1, 1], width: 1.4, line: 'solid', shape: 'line', heads: 'none', ...size('line'), ...day };
    } else if (kind === 'symbol') {
      // the last symbol set, standing over its point; the tool stays in hand for the next one
      const side = lastSymbol.size;
      element = { id: newId('symbol'), kind: 'symbol', of, at: point.map((value) => Math.round(value * 1e6) / 1e6), symbol: lastSymbol.symbol,
        colour: lastSymbol.colour ?? spec.theme.accent, box: [Math.round((page[0] - side / 2) * 10) / 10, Math.round((page[1] - side / 2) * 10) / 10, side, side], ...day };
      put(element);
      placing = { kind: 'symbol', preset: 'symbol' };
      return;
    }
    if (element) put(element);
  }
  const distanceKm = ([lon1, lat1], [lon2, lat2]) => {
    const rad = Math.PI / 180;
    const s = Math.sin(((lat2 - lat1) * rad) / 2) ** 2 + Math.cos(lat1 * rad) * Math.cos(lat2 * rad) * Math.sin(((lon2 - lon1) * rad) / 2) ** 2;
    return 2 * 6378.137 * Math.asin(Math.min(1, Math.sqrt(s)));
  };
  const bearing = ([lon1, lat1], [lon2, lat2]) => {
    const rad = Math.PI / 180;
    const y = Math.sin((lon2 - lon1) * rad) * Math.cos(lat2 * rad);
    const x = Math.cos(lat1 * rad) * Math.sin(lat2 * rad) - Math.sin(lat1 * rad) * Math.cos(lat2 * rad) * Math.cos((lon2 - lon1) * rad);
    return ((Math.atan2(y, x) / rad) + 360) % 360;
  };

  /** Take an element off the page, and with a map all that hangs on it (`withoutMaps`). The last credits stay. */
  function removeElement(element) {
    if (!spec.elements.includes(element)) return;
    if (element.kind === 'map') Object.assign(spec, withoutMaps(spec, [element.id]));
    else if (element.kind === 'credits' && spec.elements.filter((item) => item.kind === 'credits').length < 2) return;
    else spec.elements = spec.elements.filter((item) => item.id !== element.id);
    selection = selection.filter((id) => spec.elements.some((item) => item.id === id));
  }
  function duplicate(element) {
    if (MAP_KINDS.includes(element.kind) && !element.globe && mapCount(spec.elements) >= MAX_MAPS) { toast(TOO_MANY_MAPS, 'warn', 6000); return; }
    const copies = pasted([element], mainMap(spec)?.id, new Set(spec.elements.map((item) => item.id)));
    if (copies.length) put(...copies);
  }
  /** The elements as the list shows them, top first: one step forward or back is among these. */
  const listed = $derived(spec ? listedOf(spec, at, place) : []);
  /** One step forward (`by` 1) or back (-1) among the rows the list shows; nothing when it can go no further. */
  function restackBy(element, by) {
    const to = stepOf(listed, element.id, by);
    if (to !== null) spec.elements = restacked(spec.elements, listed, element.id, to);
  }
  /** The list's drag: the element let go above the row at `index` of the list, top first. */
  function restack(id, index) {
    spec.elements = restacked(spec.elements, listed, id, index);
  }
  /** Another paper: a plate made from a ready plate is laid out again for it (`gallery.relaid`). */
  function paper(page) {
    plate.spec = relaid(plate.spec, page);
  }
  /**
   * A new layer of the case for this map: drawn on it, and opened for editing in the
   * Map where the map looks, so what lasts is drawn with the layer editor. The plate is
   * saved first; Back comes back to it.
   */
  async function newLayerHere(map) {
    const row = await addedLayers.createEditable(`${plate?.title || 'Plate'} layer`);
    if (!row) return;
    map.layers = [...(map.layers ?? []), { name: row.name, hidden: [], stroke: 1, icons: 1 }];
    await autosave.flush();
    // where the map shows the ground now, on the day or step shown
    const view = views[map.id]?.view ?? map.view;
    uiState.editLayer = { name: row.name, title: row.title, view: { lat: view.lat, lon: view.lon, zoom: view.zoom + 1 } };
    uiState.tool = 'satellite';
  }

  /** A layer the analyst draws, opened for editing in the Map where `map` looks; Back comes back to the plate. */
  async function openLayerInMap(map, row) {
    await autosave.flush();
    const view = views[map.id]?.view ?? map.view;
    uiState.editLayer = { name: row.name, title: row.title, view: { lat: view.lat, lon: view.lon, zoom: view.zoom + 1 } };
    uiState.tool = 'satellite';
  }
  /** A map framed as the other map of its group is, on the day or step shown (a comparison's pair). */
  function sameView(map) {
    const other = spec.elements.find((item) => item.kind === 'map' && item.group && item.group === map.group && item.id !== map.id);
    if (other) mapView(map, { ...(views[other.id]?.view ?? framingFor(other).view) });
  }
  /** The list shown on its Layers tab, `map` picked, from the map's own bar. */
  function showLayers(map) {
    selection = [map.id];
    if (!listShown) panel('list');
    layout.tab = 'layers';
    saveLayout();
  }
  /** A layer of `map` on a page of its own, where the inspector stands: its look, what shows of it and its names on that map. */
  function openLayer(map, row) {
    selection = [map.id];
    if (!inspectorShown) panel('inspector');
    layerPage = { map: map.id, name: row.name };
  }
  /** A map picked from the Layers tab, its own settings shown in the inspector. */
  function mapSettings(map) {
    selection = [map.id];
    layerPage = null;
    if (!inspectorShown) panel('inspector');
  }

  /** What was drawn by hand on this map, made into a layer of the case it then draws in its place; Undo puts it back. */
  async function keepDrawn(map) {
    const title = `${plate?.title || 'Plate'}, drawn`;
    const { geojson, used } = annotationsLayer(spec, map.id, title);
    if (!used.length) return;
    const file = new File([JSON.stringify(geojson)], `${title}.geojson`, { type: 'application/geo+json' });
    const row = await addedLayers.importEditable(file, title);
    if (!row) return;
    spec.elements = spec.elements.filter((element) => !used.includes(element.id));
    map.layers = [...(map.layers ?? []), { name: row.name, hidden: [], stroke: 1, icons: 1 }];
    selection = [map.id];
    toast(`Kept as the layer “${row.title}”`, 'ok');
  }

  /** A look set at one press: the page, its face and colours, and every map's ground. */
  function applyTheme(id) {
    if (THEMES[id]) plate.spec = inLook(plate.spec, id);
  }
  function group(on) {
    const id = on ? newId('g') : null;
    for (const element of spec.elements) if (selection.includes(element.id)) element.group = id;
  }

  /**
   * A label for every named feature of a layer the map shows, each tied to its feature
   * (shown when it is), placed so no two cover each other, and each moved by hand
   * afterwards. A feature already labelled is left as it is.
   */
  async function labelFeatures(map, row) {
    const live = views[map.id];
    if (!live) return;
    let collection;
    try { collection = keptOf(layerRead(await addedLayers.drawing(caseId, row.name)), map.layers?.find((entry) => entry.name === row.name)); } catch { return; }
    const labelled = new Set(spec.elements.filter((item) => item.ref?.layer === row.name).map((item) => item.ref.key));
    const day = at ?? '￿';
    const found = [];
    for (const feature of collection.features ?? []) {
      const standing = isTracked(row) && hasHistory(feature) ? stateAt(feature, day) : feature;
      const name = String(standing?.properties?.name ?? '').trim();
      const key = standing?.properties?.key ?? '';
      // a map in 3D places its ground through its own camera
      if (!standing || !name || (key && labelled.has(key)) || !inFrame(standing.geometry, live.view, live.frame, 0, live.project)) continue;
      const point = anchor(standing.geometry);
      if (!point) continue;
      const [px, py] = live.project ? live.project(point) : project(live.view, live.frame, point);
      found.push({ name, key, point, x: map.box[0] + px / PX_PER_MM, y: map.box[1] + py / PX_PER_MM });
    }
    const chosen = found.slice(0, 40);
    if (!chosen.length) { toast(found.length ? 'Every named feature on the map has its label' : 'No named feature of this layer is on the map', 'info'); return; }
    const sizes = chosen.map((item) => labelBox({ text: item.name, size: 7.5, weight: 600, style: 'plain', box: [0, 0, 0, 0] }, measure));
    const taken = spec.elements.filter((item) => item.kind === 'label' || item.kind === 'text').map((item) => item.box);
    const boxes = placeLabels(chosen.map((item, index) => ({ x: item.x, y: item.y, width: sizes[index][2], height: sizes[index][3] })), taken);
    const added = chosen.map((item, index) => ({ id: newId('label'), kind: 'label', of: map.id, at: item.point.map((value) => Math.round(value * 1e6) / 1e6),
      box: boxes[index], text: item.name, size: 7.5, weight: 600, style: 'plain', leader: 'straight', end: 'dot',
      ...(item.key ? { ref: { layer: row.name, key: item.key } } : {}) }));
    spec.elements = mapsFirst([...spec.elements, ...added]);
    toast(found.length > 40 ? `${added.length} labels added, the first 40; press again for the rest` : `${added.length} labels added; drag them where they read best`, 'ok', 4500);
  }

  function anchor(geometry) {
    const walk = (node) => (typeof node?.[0] === 'number' ? [node] : (node ?? []).flatMap(walk));
    const points = walk(geometry?.coordinates);
    if (!points.length) return null;
    if (geometry.type === 'Point') return points[0];
    if (String(geometry.type).includes('Line')) return points[Math.floor(points.length / 2)];
    return [points.reduce((sum, [lon]) => sum + lon, 0) / points.length, points.reduce((sum, [, lat]) => sum + lat, 0) / points.length];
  }

  // -- the keyboard --------------------------------------------------------------------

  /** Where the last press landed: a delete or a nudge acts on the page only after a press there. */
  let pressedOnPage = false;
  function press(event) {
    pressedOnPage = !!event.target?.closest?.('.viewport, .elements .row');
  }

  // -- the right-click menu -----------------------------------------------------------

  /** Whether the clipboard holds elements to paste. */
  function canPaste() {
    try { return Array.isArray(JSON.parse(localStorage.getItem(CLIPBOARD) ?? 'null')); } catch { return false; }
  }
  /**
   * A right-click on an element of the page or the list: it is picked first, unless it
   * is one of the elements picked, then the menu holds what can be done to them.
   */
  function elementMenu(id, at) {
    const element = spec?.elements.find((item) => item.id === id);
    if (!element || plateExport.running) return;
    if (!selection.includes(id)) selection = [id];
    pressedOnPage = true;
    const chosen = spec.elements.filter((item) => selection.includes(item.id));
    contextMenu = chosen.length > 1 ? { at, title: `${chosen.length} picked`, items: [...featureItems(element, at), ...manyItems(chosen)] }
      : { at, title: element.name || KIND_LABELS[element.kind] || 'Element', items: [...featureItems(element, at), ...oneItems(element)] };
  }
  /** On a map, over a feature of one of its layers: hide that feature on this map, and set the file it shows beside it. */
  function featureItems(element, at) {
    const hit = element.kind === 'map' ? handles.get(element.id)?.featureAt?.(at) : null;
    if (!hit) return [];
    const row = rows.find((item) => item.name === hit.layer);
    return [...mediaItems(element, hit), { label: hit.name ? `Hide ${hit.name} on this map` : 'Hide this feature on this map', icon: 'eyeOff',
      title: 'Only this map leaves it out, the layer keeps it', run: () => { element.layers = withHidden(element.layers, hit.layer, hit.id, true); } },
    ...(hit.named && hit.at ? [{ label: 'Make its name a label to move', icon: 'text', title: 'Its name becomes a label of this plate alone, tied to it, to move by hand',
      run: () => featureNameLabel(element, hit) }] : []),
    ...(row && !plate.template ? [{ label: `${row.title} on this map…`, icon: 'layers', title: 'Its look, what shows of it and its names, on this map', run: () => openLayer(element, row) }] : []), 'sep'];
  }
  /**
   * Over a feature that shows a file of the case, and only then: its video played on a
   * step, or its picture set on the page, each pointing at the feature.
   */
  function mediaItems(map, hit) {
    const point = anchor(hit.geometry);
    if (!hit.media || !point || plate.template) return [];
    const at = point.map((value) => Math.round(value * 1e6) / 1e6);
    return hit.media.as === 'video'
      ? [{ label: 'Add video', icon: 'video', title: 'Plays it on a slide, pointing at this place', run: () => linked('video', map, hit.media.path, at) }]
      : [{ label: 'Add linked picture', icon: 'image', title: 'Sets it on the page, pointing at this place', run: () => linked('image', map, hit.media.path, at) }];
  }
  /**
   * A video or a picture added as Add makes it, showing `path` and pointing at `point` on `map`
   * (set on the page alone without a map); a video says its source. The element made, or none.
   */
  function linked(kind, map, path, point) {
    const before = new Set(spec.elements.map((item) => item.id));
    add(kind);
    const element = spec.elements.find((item) => !before.has(item.id) && item.kind === kind);
    if (!element) return null;
    Object.assign(element, { src: path, ...(map && point ? { at: point, of: map.id, leader: 'straight' } : {}), ...(kind === 'image' ? { data: null } : {}) });
    if (kind === 'video') sayCaption(element, path);
    return element;
  }
  /** A video's line saying where it comes from, read from the file's record once it answers; left empty to write by hand when it cannot. */
  function sayCaption(element, path) {
    api.get(`/api/cases/${plate.caseId ?? caseId}/media/item?path=${encodeURIComponent(path)}`)
      .then((item) => { if (element.src === path && !element.text) element.text = captionOf(item); })
      .catch(() => { /* the line stays empty, to be written by hand */ });
  }
  function oneItems(element) {
    const owed = element.kind === 'credits' && spec.elements.filter((item) => item.kind === 'credits').length < 2;
    const items = [];
    if (element.kind !== 'credits') items.push({ label: 'Duplicate', icon: 'copy', keys: 'Ctrl+D', run: () => duplicate(element) });
    items.push({ label: 'Copy', icon: 'clipboard', keys: 'Ctrl+C', run: copySelection });
    if (canPaste()) items.push({ label: 'Paste', icon: 'clipboard', keys: 'Ctrl+V', run: pasteSelection });
    items.push('sep',
      { label: 'Bring forward', icon: 'chevronUp', disabled: stepOf(listed, element.id, 1) === null, run: () => restackBy(element, 1) },
      { label: 'Send back', icon: 'chevronDown', disabled: stepOf(listed, element.id, -1) === null, run: () => restackBy(element, -1) },
      'sep',
      { label: element.hidden ? 'Show it' : 'Hide it', icon: element.hidden ? 'eye' : 'eyeOff', title: 'Hidden from the page and the export',
        run: () => (element.hidden = !element.hidden) },
      { label: element.locked ? 'Unlock' : 'Lock where it is', icon: element.locked ? 'unlock' : 'lock', run: () => (element.locked = !element.locked) });
    items.push(...stepItems(element));
    items.push('sep', { label: 'Remove', icon: 'trash', keys: 'Del', danger: true, disabled: owed,
      title: owed ? 'The map\'s sources are owed their credit' : '', run: () => removeElement(element) });
    return items;
  }
  /** Which steps an element is shown on, as its inspector sets it, while a step is shown. */
  function stepItems(element) {
    if (element.kind === 'video') return [];
    if (element.step) {
      return ['sep',
        element.carry ? { label: 'Only on this slide', icon: 'clock', title: 'Shown on its slide alone', run: () => (element.carry = false) }
          : { label: 'On this slide and the next ones', icon: 'clock', title: 'Shown on its slide and the slides after it', run: () => (element.carry = true) },
        { label: 'Put it on the whole day', icon: 'calendar', run: () => Object.assign(element, { step: null, carry: false, ...bornOn(at, playable) }) }];
    }
    if (stepIndex >= 0 && element.kind !== 'credits' && !MAP_KINDS.includes(element.kind)) {
      return ['sep', { label: `Only on ${stepName(stepIndex)}`, icon: 'clock', run: () => Object.assign(element, { step: stepId, carry: false, onward: null, until: null }) }];
    }
    return [];
  }
  function manyItems(chosen) {
    const locked = chosen.every((item) => item.locked);
    const hidden = chosen.every((item) => item.hidden);
    const grouped = chosen.some((item) => item.group);
    return [
      { label: 'Duplicate', icon: 'copy', keys: 'Ctrl+D', run: () => { for (const element of chosen) if (element.kind !== 'credits') duplicate(element); } },
      { label: 'Copy', icon: 'clipboard', keys: 'Ctrl+C', run: copySelection },
      'sep',
      { label: 'Group', icon: 'layers', keys: 'Ctrl+G', title: 'Picked, moved and sized as one from now on', run: () => group(true) },
      ...(grouped ? [{ label: 'Ungroup', icon: 'layers', keys: 'Ctrl+Shift+G', run: () => group(false) }] : []),
      'sep',
      { label: hidden ? 'Show them' : 'Hide them', icon: hidden ? 'eye' : 'eyeOff', run: () => { for (const element of chosen) element.hidden = !hidden; } },
      { label: locked ? 'Unlock them' : 'Lock them', icon: locked ? 'unlock' : 'lock', run: () => { for (const element of chosen) element.locked = !locked; } },
      'sep',
      { label: 'Remove', icon: 'trash', keys: 'Del', danger: true, title: 'The locked ones stay',
        disabled: chosen.every((element) => element.locked), run: () => { for (const element of chosen) if (!element.locked) removeElement(element); } },
    ];
  }
  /** A right-click on the paper: what adds to the page, and the undo. */
  function pageMenu(at) {
    if (!spec || plateExport.running) return;
    contextMenu = { at, title: '', items: [
      { label: 'Add to the page', icon: 'plus', keys: 'A', run: () => { adding = focus ? focusAdd : addButton; } },
      ...(canPaste() ? [{ label: 'Paste', icon: 'clipboard', keys: 'Ctrl+V', run: pasteSelection }] : []),
      'sep',
      { label: 'Undo', icon: 'undo', keys: 'Ctrl+Z', disabled: !canUndo, run: undo },
      { label: 'Redo', icon: 'redo', keys: 'Ctrl+Shift+Z', disabled: !canRedo, run: redo },
    ] };
  }

  const CLIPBOARD = 'azimut:plate-clipboard';
  function copySelection() {
    const chosen = spec.elements.filter((item) => selection.includes(item.id));
    if (!chosen.length) return;
    // a map copied takes what reads it along
    const ids = new Set(chosen.map((item) => item.id));
    const withDependants = [...chosen, ...spec.elements.filter((item) => item.of && ids.has(item.of) && !ids.has(item.id) && !MAP_KINDS.includes(item.kind))];
    try { localStorage.setItem(CLIPBOARD, JSON.stringify(withDependants)); } catch { /* this browser keeps nothing */ }
    toast(`${withDependants.length === 1 ? 'One element' : `${withDependants.length} elements`} copied; paste them here or on another plate`, 'info', 2400);
  }
  function pasteSelection() {
    let copied = null;
    try { copied = JSON.parse(localStorage.getItem(CLIPBOARD) ?? 'null'); } catch { copied = null; }
    if (!Array.isArray(copied) || !copied.length) return;
    // pasted on a step, everything belongs to it; on the day, nothing belongs to a step, and a video, which needs one, stays out
    const fresh = pasted(copied, mainMap(spec)?.id, new Set(spec.elements.map((item) => item.id)))
      .map(({ step, carry, ...item }) => (stepId || (ON_THE_GROUND.includes(item.kind) && playable) ? { ...item, ...birth() } : item))
      .filter((item) => item.kind !== 'video' || item.step);
    if (!fresh.length) { toast(copied.some((item) => item.kind === 'video') ? 'A video goes on a slide: show one, then paste' : 'Put a map on the page first', 'warn'); return; }
    if (mapCount(spec.elements) + mapCount(fresh) > MAX_MAPS) { toast(TOO_MANY_MAPS, 'warn', 6000); return; }
    spec.elements = mapsFirst([...spec.elements, ...fresh]);
    selection = fresh.map((item) => item.id);
  }

  function keydown(event) {
    // the plate holds still while it is exported
    if (uiState.tool !== 'plate' || !plate || plateExport.running) return;
    const typing = event.target instanceof HTMLElement && event.target.closest('input, textarea, select, [contenteditable="true"]');
    const ctrl = event.ctrlKey || event.metaKey;
    const key = event.key.toLowerCase();
    if (ctrl && key === 'z' && !typing) {
      event.preventDefault();
      if (event.shiftKey) redo(); else undo();
      return;
    }
    // a reference window left open in Satellite is no reason: only an overlay over the plate
    if (typing || overlayHoldsKeys() || document.querySelector('.float-menu')) return;
    if (event.key === 'Escape') {
      if (placing) { placing = null; return; }
      if (!framing && selection.length) { selection = []; return; }
      if (!framing && focus) { setFocus(false); return; }
    }
    // A opens Add, F gives the page the whole window and gives it back
    if (!ctrl && !event.altKey && !event.repeat && (key === 'a' || key === 'f')) {
      event.preventDefault();
      if (key === 'a') adding = focus ? focusAdd : addButton;
      else setFocus(!focus);
      return;
    }
    if (ctrl && key === 'v') { event.preventDefault(); pasteSelection(); return; }
    const chosen = spec.elements.filter((item) => selection.includes(item.id));
    if (!chosen.length) return;
    if (ctrl && key === 'c') { event.preventDefault(); copySelection(); return; }
    if (ctrl && key === 'g') { event.preventDefault(); group(!event.shiftKey); return; }
    if (ctrl && key === 'd') { event.preventDefault(); for (const element of chosen) if (element.kind !== 'credits') duplicate(element); return; }
    // a key that changes the page only after a press on it: a key on a button of the inspector never deletes
    if (!pressedOnPage) return;
    if (event.key === 'Delete' || event.key === 'Backspace') {
      event.preventDefault();
      for (const element of chosen) if (!element.locked) removeElement(element);
    } else if (event.key.startsWith('Arrow')) {
      event.preventDefault();
      const step = event.shiftKey ? 5 : 1;
      const [dx, dy] = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
      for (const element of chosen) {
        if (element.locked || (ON_THE_GROUND.includes(element.kind) && element.kind !== 'label')) continue;
        element.box = [element.box[0] + dx, element.box[1] + dy, element.box[2], element.box[3]];
      }
    }
  }

  // -- what the page shows beside its maps --------------------------------------------

  const symbolNames = Object.fromEntries(symbols.map((choice) => [choice.id, choice.label]));
  /** The day a map draws its dated layers on when it is told its imagery's, else null and the plate's (`source.layersDayOf`). */
  const layersDay = (map) => layersDayOf(map, { releases });
  const since = $derived(time.since === 'previous' ? 'the state before' : momentLabel(time.since));
  const legend = $derived.by(() => {
    if (!spec) return {};
    const out = {};
    for (const element of elements.filter((item) => item.kind === 'legend')) {
      const map = elements.find((item) => item.id === element.of);
      if (!map) continue;
      const live = views[map.id];
      // a map drawing its layers on its imagery's day lists them as they stood then
      const own = layersDay(map);
      out[element.id] = legendRows({ ...map, offmap: element.offmap, off: element.off, order: element.order, names: element.names, extra: element.extra }, {
        rows, collection: (name) => layerRead(addedLayers.collection(name)), view: live?.view, frame: live?.frame, place: live?.project,
        days: own ? [own] : legendDays ?? [at],
        standing: (row, feature, day) => (isTracked(row) && hasHistory(feature) ? stateAt(feature, day ?? '￿') : feature),
        past: (row, collection, day) => (isTracked(row) ? asOf(collection, day, { trail: time.trail !== false, since: time.since ?? null, window: time.window ?? null }).features : []),
        colourName: (hex) => layerPalette.nameOf(hex), symbolName: (id) => symbolNames[id] ?? id, categoryColour, newColour: NEW_COLOUR, ink: spec.theme.ink,
        newLabel: `New on ${momentLabel(own ?? at)}`, trailLabel: (own ?? at) ? `Before ${momentLabel(own ?? at)}` : 'The state before',
        gainedLabel: `Gained since ${since}`, lostLabel: `Lost since ${since}`,
      });
    }
    return out;
  });
  // a table reading a layer no map draws reads it all the same
  $effect(() => {
    const names = elements.filter((element) => element.kind === 'table' && element.layer).map((element) => element.layer);
    if (!caseId || !names.length) return;
    untrack(() => { for (const name of names) if (!addedLayers.collection(name)) addedLayers.drawing(caseId, name).catch(() => {}); });
  });
  /** What a feature hidden on a map is called, and whether a layer is dated at all, for the map's inspector. */
  const featureName = (layer, id) => hiddenName(addedLayers.collection(layer), id);
  const datedLayer = (name) => isDated(addedLayers.collection(name));
  /** The features a set of a map's layers holds, for its tables and its credits, less what `map` leaves out of them. */
  function featuresOf(names, map = null) {
    return names.flatMap((name) => keptOf(layerRead(addedLayers.collection(name)), map?.layers?.find((entry) => entry.name === name))?.features ?? []);
  }
  /** What the plate's maps draw from, for its credits. */
  const creditSources = $derived.by(() => {
    const names = elements.filter((element) => element.kind === 'map').flatMap((map) => (map.layers ?? []).map((entry) => entry.name));
    const extra = [...new Set(featuresOf(names).map((feature) => feature.properties?.credit).filter(Boolean))];
    return { providers, rows, relief, releases, years, extra };
  });
  /** Each credit the plate owes, `{ text, owed }`, for the credits box's inspector. */
  const creditList = $derived(spec ? creditParts(spec, creditSources) : []);
  /** The words of each credits box, by its id, but the credits taken off it. */
  const credits = $derived(spec ? Object.fromEntries(elements.filter((element) => element.kind === 'credits')
    .map((element) => [element.id, plateCredits(spec, creditSources, element.dropped ?? [])])) : {});
  const tables = $derived.by(() => {
    if (!spec) return {};
    const main = mainMap(spec);
    return Object.fromEntries(elements.filter((element) => element.kind === 'table').map((element) => {
      const names = element.layer ? [element.layer] : (main?.layers ?? []).map((entry) => entry.name);
      return [element.id, tableRows(element, featuresOf(names, main), at)];
    }));
  });
  /** A label's feature is on the map on the plate's day, and that map keeps it: a label tied to it follows it. */
  function refShown(element) {
    if (!element.ref) return true;
    const collection = layerRead(addedLayers.collection(element.ref.layer));
    if (!collection) return true;
    const map = elements.find((item) => item.id === element.of);
    const kept = keptOf(collection, map?.layers?.find((entry) => entry.name === element.ref.layer));
    const feature = kept.features?.find((item) => item.properties?.key === element.ref.key);
    if (!feature) return false;
    const row = rows.find((item) => item.name === element.ref.layer);
    return !(row && isTracked(row) && hasHistory(feature)) || !!stateAt(feature, (layersDay(map) ?? at) ?? '￿');
  }
  const numbers = $derived(spec ? numbered(elements, at, refShown, place) : []);
  /** The pictures the main map's features carry, offered to a picture that points at its feature. */
  const featurePictures = $derived.by(() => {
    const main = mainMap(spec);
    if (!main) return [];
    const out = [];
    for (const entry of main.layers ?? []) {
      for (const feature of keptOf(addedLayers.collection(entry.name), entry)?.features ?? []) {
        const said = feature.properties ?? {};
        // the picture a feature names for its card first, as its card shows it
        const path = said.picture_path || said.entity_picture || said.source_picture;
        const point = anchor(feature.geometry);
        if (!path || !point || out.length >= 60) continue;
        out.push({ key: `${entry.name}/${said.key ?? out.length}`, path, title: said.name || said.picture_label || said.entity_label || 'Feature',
          at: point.map((value) => Math.round(value * 1e6) / 1e6), of: main.id });
      }
    }
    return out;
  });
  const updated = $derived(rows.filter((row) => elements.some((element) => element.kind === 'map' && element.layers?.some((entry) => entry.name === row.name)))
    .map((row) => String(row.updated_at ?? '').slice(0, 10)).sort().at(-1) ?? '');
  const imagery = $derived(imagerySaid(mainMap(spec), { releases, years }));
  /** Where the main map looks on the day or step shown: its middle, for `{coords}` and `{mgrs}`. */
  const middle = $derived.by(() => {
    const main = mainMap(spec);
    return main ? views[main.id]?.view ?? main.view : null;
  });
  /** What the main map shows in its frame on the plate's day, as each feature stood then; read only when a text counts it. */
  const counted = $derived.by(() => {
    if (!spec || !elements.some((element) => String(element.text ?? '').includes('{count'))) return [];
    const main = mainMap(spec);
    const live = main ? views[main.id] : null;
    if (!live?.view || !live.frame) return [];
    const place = live.project ? (point) => live.project(point) : null;
    return (main.layers ?? []).flatMap((entry) => {
      const row = rows.find((item) => item.name === entry.name);
      return (keptOf(layerRead(addedLayers.collection(entry.name)), entry)?.features ?? [])
        .map((feature) => (row && isTracked(row) ? stateAt(feature, (layersDay(main) ?? at) ?? '￿') : feature))
        .filter((feature) => feature && !(entry.hidden ?? []).includes(feature.properties?.category) && inFrame(feature.geometry, live.view, live.frame, 0, place));
    });
  });
  const tokens = $derived({ date: at, updated, imagery, caseName: caseState.current?.name ?? '', title: plate?.title ?? '',
    scale: mainMap(spec)?.view ? scaleRatio(mainMap(spec).view, PX_PER_MM) : '', handle: prefs.signatureHandle ?? '',
    coords: middle ? formatCoords(middle.lat, middle.lon, prefs.coordFormat) : '',
    mgrs: middle ? formatMGRS(middle.lat, middle.lon) : '',
    from: playable ? moments[0] ?? '' : '', to: playable ? moments.at(-1) ?? '' : '',
    count: (key) => countFeatures(counted, key) });

  // The pictures the page shows, each loaded once, and again when it changes.
  const sources = new Map();
  $effect(() => {
    const wanted = elements.filter((element) => element.kind === 'image' && (element.src || element.data))
      .map((element) => [pictureKey(element), element.data ? element.data : element.src === SIGNATURE ? myLogoUrl() : caseId ? fileUrl(caseId, element.src) : null]);
    if (spec?.page?.background?.kind === 'image' && spec.page.background.data) wanted.push(['data:background', spec.page.background.data]);
    if (elements.some((element) => element.kind === 'signature')) wanted.push(['@signature', myLogoUrl()]);
    // a video's frame where its clip starts, which an export draws under the running clip
    const posters = caseId ? elements.filter((element) => element.kind === 'video' && element.src) : [];
    untrack(() => {
      for (const element of posters) {
        const key = posterKey(element);
        if (sources.has(key)) continue;
        sources.set(key, key);
        const url = fileUrl(caseId, element.src);
        (isGif(element.src) ? gifPoster(url) : posterOf(url, clipRange(element)[0])).then((still) => { if (still) images = new Map(images).set(key, still); });
      }
    });
    untrack(() => {
      for (const [key, url] of wanted) {
        if (!url || sources.get(key) === url) continue;
        sources.set(key, url);
        const picture = new Image();
        picture.onload = () => { if (sources.get(key) === url) images = new Map(images).set(key, picture); };
        picture.src = url;
      }
    });
  });

  const markers = new Map();
  /** Bumped as an own icon's picture arrives, so a legend drawn before it is drawn again. */
  let iconsRead = $state(0);
  /** A marker's picture, `pixels` wide at least: drawn larger for a symbol on a print, in steps so few are kept. */
  function markerImage(symbol, colour, marks = {}, pixels = MARKER_PIXELS) {
    const times = Math.max(1, Math.min(8, Math.ceil(pixels / MARKER_PIXELS)));
    const own = marks.icon;
    const key = `${own ? `own-${own.key}-${own.mode}` : symbol}|${colour}|${marks.status ?? ''}|${times}`;
    if (markers.has(key)) return markers.get(key);
    let canvas = null;
    if (own) {
      // one of the analyst's icons, from the copy its layer keeps; read once, then drawn
      const url = layerIconUrl(caseId, own.layer, own.key);
      const picture = readyPicture(url);
      if (!picture) { loadPicture(url).then((read) => { if (read) iconsRead += 1; }); return null; }
      const side = ownMarkerSide(picture.image, own.mode);
      canvas = document.createElement('canvas');
      canvas.width = canvas.height = side * times;
      const ctx = canvas.getContext('2d');
      if (ctx) drawOwnMarker(ctx, picture.image, colour, { mode: own.mode, status: marks.status ?? '', box: picture.box }, times);
    } else if (times > 1) {
      canvas = document.createElement('canvas');
      canvas.width = canvas.height = MARKER_PIXELS * times;
      const ctx = canvas.getContext('2d');
      if (ctx) drawMarker(ctx, symbol, colour, marks, times);
    } else {
      const data = isBadge(symbol) ? badgeImage(symbol, colour, marks) : personalMarkerImage(symbol, colour, marks);
      if (data) {
        canvas = document.createElement('canvas');
        canvas.width = data.width; canvas.height = data.height;
        canvas.getContext('2d')?.putImageData(data, 0, 0);
      }
    }
    markers.set(key, canvas);
    return canvas;
  }

  /** Natural Earth's countries for a globe inset or a country lit, read the first time a plate holds one (`globe2d.js`, `spotlight.js`). */
  let world = $state.raw(null);
  $effect(() => {
    if (world || !elements.some((element) => (element.kind === 'inset' && element.globe) || element.kind === 'focus')) return;
    import('../lib/plate/world.json').then((module) => { world = module.default; }, () => {});
  });
  const decor = $derived({ legend, credits, images, markerImage, iconsRead, tokens, world, imperial: prefs.units === 'imperial', numbered: numbers,
    numberOf: (id) => numbers.find((item) => item.id === id)?.number, tables, moments, dayLabel: momentLabel, refShown, place, ...transitDecor });

  // -- export --------------------------------------------------------------------------

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
  /** Maps an export drew before all their tiles were in, so the file is not called whole when it is not. */
  let tilesMissing = 0;

  /**
   * The page drawn at `scale` canvas pixels a millimetre, on the day `day` and its
   * step `step` (`day` undefined: the plate's own day and step, as shown).
   */
  async function render(scale, day, options = {}) {
    const { canvas, context } = await drawBeat(scale, day, options);
    // the maps' pictures are on the page now
    release(...Object.values(context.maps));
    return canvas;
  }

  /**
   * The page drawn as `render` draws it, with what it was drawn from: `{ canvas, context }`,
   * the context holding the maps' pictures, which a transition carries to the next beat.
   * The paper is see-through only when a PNG asks for it, whatever the page says.
   */
  async function drawBeat(scale, day, { quick = false, transparent = false, step = null } = {}) {
    if (day !== undefined) { exportTime = { ...spec.time, at: day }; exportStep = step; await tick(); await wait(quick ? 0 : 250); }
    // the faces are in before a word is written, or the page goes out in the browser's default
    await Promise.all(facesOf(spec).map((face) => document.fonts?.load?.(face)?.catch(() => [])));
    const maps = {};
    const ratio = quick ? Math.min(2, window.devicePixelRatio || 1) : scale / PX_PER_MM;
    let gaps = 0;
    for (const element of elements.filter((item) => item.kind === 'map' || item.kind === 'inset')) {
      const handle = handles.get(element.id);
      if (!handle || element.hidden || !shownOn(element, at, place)) continue;
      const shot = await handle.snapshot(ratio);
      maps[element.id] = shot?.canvas ?? null;
      if (shot && !shot.complete) gaps += 1;
    }
    tilesMissing += gaps;
    const page = { ...spec, page: { ...spec.page, transparent } };
    const context = { ...decor, views, maps, at: (exportTime ?? time).at, tokens: { ...tokens, date: (exportTime ?? time).at } };
    return { canvas: composePage(page, scale, context), context };
  }

  /** What stands over the running clips of the step drawn now, on a see-through page of the same size. */
  function overPage(scale) {
    const { width, height } = pageSize(spec.page);
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(width * scale);
    canvas.height = Math.round(height * scale);
    drawOver(canvas.getContext('2d'), spec, { ...decor, scale, views, at, place, editing: false });
    return canvas;
  }

  /** What runs past its box on the page, by the name the list gives it, for the export to say before it goes out. */
  const pastBox = $derived(elements.filter((element) => overflow.has(element.id) && !element.hidden)
    .map((element) => element.name || KIND_LABELS[element.kind] || element.kind));

  async function openExport() {
    exporting = true;
    exportPreview = '';
    await tick();
    try {
      const canvas = await render(280 / pageSize(spec.page).width, undefined, { quick: true });
      exportPreview = canvas.toDataURL('image/png');
      release(canvas);
    } catch { exportPreview = ''; }
  }

  /** The page on each of `picked` days side by side, as one PNG (`evolutionSheet`); `check` throws when the export was stopped. */
  async function drawSheet(picked, check) {
    const scale = scaleForWidth(spec, 900);
    const pages = [];
    for (const [index, day] of picked.entries()) {
      check();
      exportSays(`Drawing ${momentLabel(day) || 'the page'} (${index + 1} of ${picked.length})…`, index, picked.length);
      pages.push(await render(scale, day));
    }
    check();
    exportSays('Writing…');
    const sheet = evolutionSheet(pages, picked.map((day) => momentLabel(day) || 'The page'), spec.theme);
    const drawn = await canvasBlob(sheet);
    release(sheet, ...pages);
    return drawn;
  }

  /** The export under way, which Cancel stops between two pictures and on its way to the server. */
  let exportRun = null;
  /** The days a played export drew, for what the post is told of them. */
  let shownDays = [];
  const stopped = () => Object.assign(new Error('The export was stopped'), { stopped: true });

  async function runExport({ format, quality, side, days, filename, pixels = 0, transparent = false, post = false }) {
    if (post) {
      // what goes To Post is filed in the case under the plate, which the server reads as saved
      await autosave.flush();
      if (!plate?.name || plate.template) { toast('The plate is not saved yet. Try again in a moment', 'warn'); return; }
    }
    const { width: widthMm, height: heightMm } = pageSize(spec.page);
    const name = filename || plate.title;
    const owed = post ? faceCredits(credits, plateCredits(spec, creditSources)) : '';
    // the day and step shown now, before an export of the days moves them
    const shownAt = at ?? '';
    const filed = post ? plateFiled({ name: plate.name, format, day: shownAt, step: stepId ?? '', credits: owed }) : null;
    shownDays = [];
    const run = new AbortController();
    exportRun = run;
    startExport(name, plate.caseId ?? caseId ?? '', () => run.abort());
    const check = () => { if (run.signal.aborted) throw stopped(); };
    framing = ''; selection = [];
    tilesMissing = 0;
    // a played plate's pictures, sent as they are drawn
    let pictures = null;
    // one video at a time: a thread's animated recap map is waited for
    let over = null;
    try {
      if (format === 'gif' || format === 'mp4') {
        over = await videoTurn({ signal: run.signal, waiting: () => exportSays('Waiting for the recap map to be made…') });
      }
      let answer;
      if (format === 'png' || format === 'pdf') {
        exportSays('Drawing the page…');
        const scale = format === 'png' && pixels ? scaleForWidth(spec, pixels) : scaleFor(spec, QUALITIES[quality].dpi);
        const canvas = await render(scale, undefined, { transparent: format === 'png' && transparent });
        check();
        exportSays('Writing…');
        const page = await canvasBlob(canvas);
        release(canvas);
        answer = await postExport(caseId, { format, frames: [page], widthMm, heightMm, transparent: format === 'png' && transparent,
          filename: name === plate.title ? [name, spec.time.at?.replace('T', ' ').replaceAll(':', 'h'), stepIndex >= 0 ? stepName(stepIndex) : '']
            .filter(Boolean).join(' ') : name, filed, signal: run.signal });
      } else {
        const picked = playable ? days.slice(0, 120) : [at];
        legendDays = picked;
        shownDays = picked;
        if (format === 'sheet') {
          const drawn = await drawSheet(picked, check);
          answer = await postExport(caseId, { format: 'png', frames: [drawn], widthMm, heightMm, filename: `${name} evolution`, filed, signal: run.signal });
        } else {
          // each day, then each of its steps, each held its own seconds; a step's clips run over its picture in an MP4
          const scale = videoSize(spec, side).width / widthMm;
          const list = beats(spec, picked).slice(0, MOST_BEATS);
          pictures = stagedPictures(caseId, { signal: run.signal });
          const sent = [];
          // an MP4 goes from one beat to the next by the plate's transitions, drawn here from the two beats
          const moves = format === 'mp4' ? transitionsOf(spec) : { on: false };
          let before = null;
          for (const [index, beat] of list.entries()) {
            check();
            exportSays(`Drawing ${momentLabel(beat.day) || 'the page'}${beat.step ? `, ${stepName(stepsOf(spec, beat.day).findIndex((item) => item.id === beat.step), beat.day)}` : ''} (${index + 1} of ${list.length})…`,
              index, list.length);
            const drawn = await drawBeat(scale, beat.day, { step: beat.step });
            await pictures.add('frames', await canvasBlob(drawn.canvas, 'image/jpeg', 0.9));
            // a transition is drawn from what the page was drawn from, never from the page itself
            release(drawn.canvas);
            let tween = null;
            if (before && moves.on) {
              const changed = changes(spec, before, drawn);
              const into = beat.step ? stepsOf(spec, beat.day).find((item) => item.id === beat.step) : null;
              const plan = transitionPlan(moves, changed, { cut: into?.transition === 'none', seconds: into?.transition_seconds ?? null });
              // every transition goes in: the server keeps as many as a plate's beats can ask for (`engine/mapplates.MAX_TWEENS`)
              if (plan) {
                const start = pictures.count('tweens');
                // a map on the move is drawn again by its own engine at each frame of the way
                const sitting = (id) => handles.get(id)?.sitting?.(scale / PX_PER_MM) ?? null;
                if (plan.move) exportSays(`Drawing the move to ${momentLabel(beat.day) || 'the next slide'}…`, index, list.length);
                for await (const canvas of tweenFrames(spec, scale, before, drawn, plan, changed, { sitting })) {
                  check();
                  await pictures.add('tweens', await canvasBlob(canvas, 'image/jpeg', 0.88));
                }
                tween = [start, pictures.count('tweens') - start];
              }
            }
            // only the beat just drawn is carried to the next: the maps of the one before go
            if (before) release(...Object.values(before.context.maps));
            before = drawn;
            const clips = format === 'mp4' ? beatClips(spec, beat).map((element) => {
              const [start, end] = clipRange(element);
              const [x, y, w, h] = element.box.map((value) => Math.round(value * scale));
              return { src: element.src, start, end, box: [Math.max(0, x), Math.max(0, y), Math.max(2, w), Math.max(2, h)], fit: element.fit ?? 'contain',
                sound: !!element.sound, volume: element.volume ?? 1 };
            }) : [];
            if (clips.length) {
              const over = overPage(scale);
              await pictures.add('overs', await canvasBlob(over));
              release(over);
            }
            sent.push({ seconds: Math.round(beat.seconds * 1000) / 1000, ...(clips.length ? { clips, over: pictures.count('overs') - 1 } : {}), ...(tween ? { tween } : {}) });
          }
          if (before) release(...Object.values(before.context.maps));
          check();
          exportSays(format === 'mp4' && pictures.count('overs') ? 'Making the video, clips included…' : 'Writing…');
          // beats all held alike and nothing else to say go out as one interval; otherwise each beat says its own
          const held = sent[0]?.seconds ?? 1;
          const alike = !stepped && !pictures.count('tweens') && sent.every((beat) => beat.seconds === held) && held >= 0.15 && held <= 6;
          answer = await pictures.finish({ format, widthMm, heightMm, interval: Math.round(held * 1000), filename: name, beats: alike ? null : sent, filed });
        }
      }
      if (post) {
        await reloadCase();
        toPost(answer, platePostAbout({ title: plate.title, caseName: caseState.current?.name ?? '', format, at: shownAt, days: shownDays, credits: owed }));
        return;
      }
      const show = { label: 'Show', onClick: () => revealPlates(caseId).catch((error) => toast(error.message, 'warn')) };
      if (tilesMissing) toast(`${answer.file} written with blank patches where map tiles had not loaded: export again once the map is drawn`, 'warn', 9000, show);
      else {
        toast(`${answer.file} written`, 'ok', 5200, show);
        workDone();
      }
    } catch (error) {
      // the pictures already sent wait for nothing now
      pictures?.drop();
      if (error.stopped || error.name === 'AbortError' || run.signal.aborted) { toast('The export was stopped; nothing was written', 'info', 3500); throw stopped(); }
      toast(error.message || 'The plate could not be exported', 'danger', 6000);
      throw error;
    } finally {
      over?.();
      if (exportRun === run) exportRun = null;
      exportTime = null;
      exportStep = null;
      legendDays = null;
      endExport();
    }
  }

  /**
   * The export filed in the case goes on in Post, as a Map plate post carrying it. An
   * analyst who went to another tool while it was drawn is asked rather than taken there.
   */
  function toPost(answer, about) {
    const go = () => startPost('plate', [answer.path], about);
    const warned = tilesMissing ? ', but some map tiles had not loaded: a map may have blank patches' : '';
    const said = `${answer.file} ${answer.reused ? 'was already in the case' : 'filed in the case'}${warned}`;
    if (uiState.tool === 'plate') {
      toast(said, warned ? 'warn' : 'ok', warned ? 9000 : 2400);
      go();
    } else {
      toast(said, warned ? 'warn' : 'ok', 9000, { label: 'Open in Post', onClick: go });
    }
  }

  async function copyImage() {
    try {
      const canvas = await render(scaleForWidth(spec, 1600));
      await copyPage(canvas);
      release(canvas);
      toast('The page is on the clipboard', 'ok', 2400);
    } catch (error) {
      toast(error?.message ? `The page could not be copied: ${error.message}` : 'The page could not be copied', 'warn');
      throw error;
    }
  }

  // -- into the note pinned beside -------------------------------------------------------

  /**
   * The page at print resolution, or the plate's days side by side, drawn and filed in the
   * case as a picture of this plate (`POST /map-plates/{name}/figure`), for the pinned
   * note. The plate holds still while it is drawn, as for an export; a page filed in this
   * very state (plate, day, step, size) is cited again rather than filed twice. A map that
   * had not finished loading its tiles is no picture to file: it says so instead.
   */
  async function keepFigure(kind, { signal, days = null } = {}) {
    if (!plate || plate.template || !plate.caseId) throw new Error('Open a plate first');
    if (plateExport.running || playing || exportRun) throw new Error('The plate is busy. Try again in a moment');
    const sheet = kind === 'sheet';
    const picked = sheet ? [...(days ?? videoPlayed)] : [];
    const refusal = sheet ? sheetRefusal(picked.length) : '';
    if (refusal) throw new Error(refusal);
    // the server reads the plate as it was saved
    await autosave.flush();
    if (!plate?.name) throw new Error('The plate is not saved yet');
    const { caseId: owner, name: stem, title } = plate;
    const day = sheet ? '' : at ?? '';
    const step = sheet ? '' : stepId ?? '';
    const stepWords = !sheet && stepIndex >= 0 ? stepName(stepIndex) : '';
    const run = new AbortController();
    signal?.addEventListener('abort', () => run.abort());
    exportRun = run;
    startExport(title, owner, () => run.abort());
    const check = () => { if (run.signal.aborted) throw new DOMException('Stopped', 'AbortError'); };
    framing = ''; selection = [];
    tilesMissing = 0;
    let canvas = null;
    try {
      let blob;
      let size = [0, 0];
      if (sheet) {
        legendDays = picked;
        blob = await drawSheet(picked, check);
      } else {
        exportSays('Drawing the page…');
        const { width: widthMm, height: heightMm } = pageSize(spec.page);
        canvas = await render(figureScale(widthMm, heightMm, scaleFor(spec, QUALITIES.print.dpi)), undefined);
        check();
        size = [canvas.width, canvas.height];
        exportSays('Writing…');
        blob = await canvasBlob(canvas);
      }
      check();
      if (tilesMissing) throw new Error('Some map tiles had not loaded, so the page would have blank patches. Try again once the map is drawn');
      const form = new FormData();
      form.append('frame', blob, 'page.png');
      const label = figureName({ title, day, step: stepWords, sheet });
      form.append('filename', label);
      form.append('kind', sheet ? 'sheet' : 'page');
      if (day) form.append('day', day);
      if (step) form.append('step', step);
      const owed = faceCredits(credits, plateCredits(spec, creditSources)).slice(0, 2000);
      if (owed) form.append('attribution', owed);
      form.append('reuse', 'true');
      const kept = await api.post(`/api/cases/${owner}/map-plates/${encodeURIComponent(stem)}/figure`, form, { signal: run.signal });
      if (!kept.reused) await reloadCase();
      return { entity: { id: kept.entity }, label, fresh: !kept.reused, width: size[0], height: size[1] };
    } finally {
      if (canvas) release(canvas);
      if (exportRun === run) exportRun = null;
      exportTime = null;
      exportStep = null;
      legendDays = null;
      endExport();
    }
  }

  /**
   * Every slide the plate plays (`sequence`: each day, then each of its steps), drawn
   * one after the other at screen resolution and filed as a page of this plate, for a
   * block of steps in the pinned note. A slide filed before in this very state is cited
   * again. Each answers its label and the caption the note writes under it.
   */
  async function keepSlides({ signal } = {}) {
    if (!plate || plate.template || !plate.caseId) throw new Error('Open a plate first');
    if (plateExport.running || playing || exportRun) throw new Error('The plate is busy. Try again in a moment');
    const slides = [...sequence];
    const refusal = slidesRefusal(slides.length);
    if (refusal) throw new Error(refusal);
    await autosave.flush();
    if (!plate?.name) throw new Error('The plate is not saved yet');
    const { caseId: owner, name: stem, title } = plate;
    const run = new AbortController();
    signal?.addEventListener('abort', () => run.abort());
    exportRun = run;
    startExport(title, owner, () => run.abort());
    const check = () => { if (run.signal.aborted) throw new DOMException('Stopped', 'AbortError'); };
    framing = ''; selection = [];
    tilesMissing = 0;
    const owed = faceCredits(credits, plateCredits(spec, creditSources)).slice(0, 2000);
    const { width: widthMm, height: heightMm } = pageSize(spec.page);
    const scale = figureScale(widthMm, heightMm, scaleFor(spec, QUALITIES.screen.dpi));
    const kept = [];
    try {
      for (const [index, beat] of slides.entries()) {
        exportSays(`Drawing slide ${index + 1} of ${slides.length}…`);
        const canvas = await render(scale, beat.day, { step: beat.step });
        let blob;
        try {
          check();
          if (tilesMissing) throw new Error('Some map tiles had not loaded, so a slide would have blank patches. Try again once the map is drawn');
          blob = await canvasBlob(canvas);
        } finally {
          release(canvas);
        }
        const day = beat.day ?? '';
        const stepAt = beat.step ? stepsOf(spec, beat.day).findIndex((item) => item.id === beat.step) : -1;
        const words = stepAt >= 0 ? stepName(stepAt, beat.day) : '';
        const label = figureName({ title, day, step: words });
        const form = new FormData();
        form.append('frame', blob, 'page.png');
        form.append('filename', label);
        form.append('kind', 'page');
        if (day) form.append('day', day);
        if (beat.step) form.append('step', beat.step);
        if (owed) form.append('attribution', owed);
        form.append('reuse', 'true');
        const filed = await api.post(`/api/cases/${owner}/map-plates/${encodeURIComponent(stem)}/figure`, form, { signal: run.signal });
        kept.push({ entity: { id: filed.entity }, label, caption: slideCaption({ day, step: words }), fresh: !filed.reused });
      }
      if (kept.some((slide) => slide.fresh)) await reloadCase();
      return kept;
    } finally {
      if (exportRun === run) exportRun = null;
      exportTime = null;
      exportStep = null;
      endExport();
    }
  }

  const notePage = pageOffer({ keep: (options) => keepFigure('page', options) });
  const noteSlides = stepsOffer({ keep: keepSlides });
  /** The days side by side, of `days` (the export's range) or of every day the plate plays. */
  const noteSheet = (days = null) => sheetOffer({ keep: (options) => keepFigure('sheet', { ...options, days }) });
  // the plate as a map a reader moves and plays in the HTML page, read as it was saved
  const noteMap = mapOffer({
    caseId: () => plate?.caseId,
    hint: 'Its layers, days and slides, played in the HTML page; a picture in the PDF',
    prepare: async () => { await autosave.flush(); if (!plate?.name) throw new Error('The plate is not saved yet'); },
    request: () => ({ title: plate?.title ?? '', plate: plate?.name ?? '' }),
  });
  offerPuts('plate', () => (plate && !plate.template && plate.caseId
    ? [notePage, ...(videoPlayed.length >= 2 ? [noteSheet()] : []), ...(sequence.length >= 2 ? [noteSlides] : []), noteMap] : []));
  onDestroy(() => withdrawNote('plate'));

  // -- templates -----------------------------------------------------------------------

  async function keepAsTemplate(name) {
    try {
      await saveTemplate('map', { name, data: templateOf(spec) });
      toast(`“${name}” kept as a template`, 'ok');
      readTemplates();
    } catch (error) { toast(error.message, 'danger'); }
  }
  async function renameTemplate(template, name) {
    if (!name.trim() || name.trim() === template.name) return;
    try { await saveTemplate('map', { id: template.id, name: name.trim(), data: template.data }); readTemplates(); } catch (error) { toast(error.message, 'danger'); }
  }
  async function dropTemplate(template) {
    try { await deleteTemplate('map', template.id); toast(`“${template.name}” is no longer kept`, 'ok'); readTemplates(); } catch (error) { toast(error.message, 'danger'); }
  }
  /** What a plate's tile says under its name: its paper, turned, and the day it was last changed. */
  function tileSaid(row) {
    const paper = PAPERS[row.paper]?.label.split(',')[0] ?? '';
    const turned = row.paper && row.paper !== 'square' && row.paper !== 'custom' ? (row.orientation === 'portrait' ? ', upright' : ', wide') : '';
    return [paper ? `${paper}${turned}` : '', longDay(String(row.updated_at ?? '').slice(0, 10))].filter(Boolean).join(' · ');
  }
  /** A template drawn as its page: each box in the colour of what it holds. */
</script>

<svelte:window onkeydown={keydown} onpointerdowncapture={press} />

<div class="tool" bind:this={toolEl}>
  {#if plate}
    {#if !focus}
    <div class="tool-header">
      {#if plate.template?.from === 'settings'}
        <BackButton label="Settings" title="Back to the templates in Settings" onclick={leaveTemplate} />
      {:else}
        <BackButton label="Plates" title="Back to the plates" onclick={close} guide="plate.home" />
      {/if}
      {#if plate.template}<span class="kind">Template</span>{/if}
      <input class="input title-input" bind:value={titleField} onblur={commitTitle} maxlength="200" data-guide="plate.name"
        onkeydown={(event) => { if (event.key === 'Enter') event.currentTarget.blur(); }} aria-label="Plate name" />
      {#if autosave.state.status === 'saving' || autosave.state.status === 'pending'}<span class="status">Saving…</span>
      {:else if autosave.state.status === 'saved'}<span class="status"><Icon name="check" size={12} /> Saved</span>
      {:else if autosave.state.status === 'error'}
        <span class="status error"><Icon name="alert" size={12} /> Not saved: {autosave.state.error}</span>
        <button class="btn btn-ghost btn-xs" onclick={() => autosave.flush()}>Retry</button>
      {/if}
      <div class="spacer"></div>
      <button class="btn btn-sm add-btn" class:on={!!adding} bind:this={addButton} aria-haspopup="dialog" aria-expanded={!!adding}
        title="Add to the page (A)" data-guide="plate.add" onclick={() => toggleAdd(addButton)}><Icon name="plus" size={14} /> Add</button>
      <span class="rule" role="presentation"></span>
      <button class="btn btn-ghost btn-sm" title="Undo (Ctrl+Z)" disabled={!canUndo} onclick={undo}><Icon name="undo" size={15} /></button>
      <button class="btn btn-ghost btn-sm" title="Redo (Ctrl+Shift+Z)" disabled={!canRedo} onclick={redo}><Icon name="redo" size={15} /></button>
      <span class="rule" role="presentation"></span>
      <button class="btn btn-ghost btn-sm toggle" class:on={layout.list} aria-pressed={layout.list} aria-label="The list"
        title={layout.list ? 'Hide the list' : 'Show the list'} onclick={() => panel('list')}><Icon name="panelLeft" size={15} /></button>
      <button class="btn btn-ghost btn-sm toggle" class:on={layout.inspector} aria-pressed={layout.inspector} aria-label="The inspector"
        title={layout.inspector ? 'Hide the inspector' : 'Show the inspector'} onclick={() => panel('inspector')}><Icon name="panelRight" size={15} /></button>
      <button class="btn btn-ghost btn-sm" aria-label="Focus on the page" title="Focus on the page, full screen (F)" onclick={() => setFocus(true)}><Icon name="maximize" size={15} /></button>
      {#if !solo && !plate.template}
        <button class="btn btn-ghost btn-sm" aria-label="Open in its own tab" title="Open in its own tab, for another screen" onclick={detach}><Icon name="external" size={15} /></button>
      {/if}
      <span class="rule" role="presentation"></span>
      {#if !plate.template}
        <button class="btn btn-sm" onclick={() => (naming = { value: plate.title })} title="Keep this layout, without its data, to start other plates from">
          <Icon name="save" size={14} /> Keep as template</button>
        <button class="btn btn-primary btn-sm" data-guide="plate.export" onclick={openExport}><Icon name="download" size={14} /> Export</button>
      {:else}
        <button class="btn btn-primary btn-sm" title={plate.template.from === 'settings' ? 'Keep the template and go back to Settings' : 'Keep the template and go back to the plates'}
          onclick={leaveTemplate}><Icon name="check" size={14} /> Done</button>
      {/if}
    </div>
    {/if}

    <div class="work" class:focus style:--below="{barShown ? barHeight : 0}px">
      {#if listShown}
        <div class="dock left" style:width="{layout.listW}px" data-guide="plate.list">
          <PlateElements spec={plate.spec} bind:selection {at} {place} {playable} bind:ghosts {tokens} onrestack={restack} onhide={() => panel('list')}
            oncontext={elementMenu} bind:tab={() => layout.tab, (value) => { layout.tab = value; saveLayout(); }} layers={sourcePanel} />
          {#snippet sourcePanel()}
            <PlateLayers spec={plate.spec} {rows} {grounds} {releases} {years} template={!!plate.template}
              onsettings={mapSettings} onlayer={plate.template ? null : openLayer} onopen={plate.template ? null : openLayerInMap} onnewlayer={plate.template ? null : newLayerHere}
              onkeepdrawn={plate.template ? null : keepDrawn} />
          {/snippet}
          <PanelEdge bind:width={layout.listW} helpers={listWidth} side="right" label="Resize the list" />
        </div>
      {/if}

      <div class="centre">
        {#key opened}
          <PlatePage spec={plate.spec} bind:selection bind:framing {placing} onplace={placed} caseId={plate.caseId ?? caseId ?? ''} {rows} {providers} {relief}
            {time} stepPlace={place} {playing} {speed} bind:views {decor} bind:overflow {grounds} ghosts={ghosts && playable}
            {framingFor} onmapview={mapView} onkeep={keepFraming} beat={shownKey} follows={followsMap} {written} onnamelabel={nameToLabel}
            {glide} oncontext={(id, point) => (id ? elementMenu(id, point) : pageMenu(point))}
            onmap={(id, handle) => handles.set(id, handle)} top={focus ? 44 : 0} onlayers={plate.template ? null : showLayers} onsameview={sameView} {layersDay}
            onfeaturelabel={featureNameLabel} {releases} {years} {sentinel} template={!!plate.template} />
        {/key}
        {#if focus}
          <div class="focus-bar" role="toolbar" aria-label="The plate">
            <button type="button" class="fb add" class:on={!!adding} bind:this={focusAdd} aria-haspopup="dialog" aria-expanded={!!adding}
              title="Add to the page (A)" onclick={() => toggleAdd(focusAdd)}><Icon name="plus" size={14} /> Add</button>
            <span class="fb-rule" role="presentation"></span>
            <button type="button" class="fb" title="Undo (Ctrl+Z)" disabled={!canUndo} onclick={undo}><Icon name="undo" size={15} /></button>
            <button type="button" class="fb" title="Redo (Ctrl+Shift+Z)" disabled={!canRedo} onclick={redo}><Icon name="redo" size={15} /></button>
            <span class="fb-rule" role="presentation"></span>
            <button type="button" class="fb" class:on={floating.list} aria-pressed={floating.list} aria-label="The list"
              title={floating.list ? 'Hide the list' : 'Show the list'} onclick={() => panel('list')}><Icon name="panelLeft" size={15} /></button>
            <button type="button" class="fb" class:on={floating.inspector} aria-pressed={floating.inspector} aria-label="The inspector"
              title={floating.inspector ? 'Hide the inspector' : 'Show the inspector'} onclick={() => panel('inspector')}><Icon name="panelRight" size={15} /></button>
            {#if autosave.state.status === 'error'}
              <button type="button" class="fb error" title={`Not saved: ${autosave.state.error}. Press to try again`} onclick={() => autosave.flush()}>
                <Icon name="alert" size={13} /> Not saved</button>
            {/if}
            <span class="fb-rule" role="presentation"></span>
            {#if !plate.template}
              <button type="button" class="fb" aria-label="Export" title="Export" onclick={openExport}><Icon name="download" size={15} /></button>
            {/if}
            <button type="button" class="fb" aria-label="Leave focus" title="Leave focus (F or Esc)" onclick={() => setFocus(false)}><Icon name="minimize" size={15} /></button>
          </div>
        {/if}
        {#if stepId && !playing}
          <p class="on-step">{stepName(stepIndex)}: what you add shows on it only{#if emptyStep}<button type="button" class="pill-act"
            title="Fills this slide with a copy of the one before it, marks and framing included" onclick={copyPrevious}>Copy the previous slide</button>{/if}</p>
        {:else if playable && at && !playing && !focus}
          <p class="on-step on-day">{momentLabel(at)}: what you add shows on this day only{#if pickedDated.length}<button type="button" class="pill-act"
            title="Shows what is picked on every day the plate plays" data-guide="plate.every-day" onclick={everyDay}>Show {pickedDated.length === 1 ? 'it' : 'them'} every day</button>{/if}</p>
        {/if}
        {#if barShown}
          <!-- the plate's days and the day's steps on one bar; a plate that plays nothing has none, Add holds its first step -->
          <!-- fixed columns: what the day holds never moves the days' track; a narrow bar gives the steps a line of their own -->
          <div class="timebar" data-guide="plate.slides" class:days={moments.length} class:narrow={barWidth > 0 && barWidth < NARROW_BAR} bind:clientHeight={barHeight} bind:clientWidth={barWidth}>
            <div class="controls">
              <button type="button" class="play" aria-label={playing ? 'Pause' : 'Play'} title={playing ? 'Pause' : moments.length ? 'Play the days and their slides' : 'Play the slides'}
                disabled={sequence.length < 2} onclick={play}><Icon name={playing ? 'pause' : 'play'} size={14} /></button>
              <button type="button" class="speed" title="How fast the plate plays" onclick={() => (speed = speed === 1 ? 2 : speed === 2 ? 0.5 : 1)}>{speed}×</button>
              <button type="button" class="speed" class:on={loop} aria-pressed={loop} title="Start again from the beginning" onclick={() => (loop = !loop)}>Loop</button>
            </div>
            {#if moments.length}
              <PlateDays keys={playedDays} {at} {time} faded={spec.skipped ?? []} steps={stepCounts} hours={hourly} {canHours}
                zone={tracked[0]?.track?.zone ?? 'UTC'} onpick={pickDay} onchange={setPast} onhours={setHours} />
            {/if}
            <!-- the day itself and its steps, each tile saying how long it holds in the video -->
            <PlateSteps steps={daySteps} current={stepId} day={dayOf(at)} dayLabel={!at ? 'The page' : timed(at) ? at.slice(11) : momentLabel(at)} elements={plate.spec.elements}
              dated={playable && !!at} {still}
              transitions={transitionsOf(plate.spec).on} transitionSeconds={transitionsOf(plate.spec).seconds} daySeconds={daySeconds(plate.spec, at)} dayOwn={!!plate.spec.holds?.[dayOf(at)]}
              plateSeconds={plateSeconds(plate.spec)} ondayhold={holdDay}
              {dayPlayed} dayPicked={(plate.spec.days ?? []).includes(dayOf(at))}
              onplayday={playable ? (on) => (spec.days = pickedDays(spec, dayOf(at), on)) : null}
              {daySkipped} onskipday={playable ? (on) => (spec.skipped = skippedDays(spec, dayOf(at), on)) : null}
              caseId={plate.caseId ?? caseId ?? ''} onpick={pickStep} onadd={newStep} onremove={dropStep} onchange={changeStep}
              onmove={(id, index) => (spec.steps = movedStep(spec, at, id, index))} onduplicate={duplicateStep} />
            {#if playLine && !(barWidth > 0 && barWidth < SAID_BAR)}
              {@const picture = playLine === STILL_SAID}
              <p class="plays" title={picture ? 'Nothing plays yet, so an export is one picture' : 'What the video plays and how long it runs'}>
                <Icon name={picture ? 'image' : 'video'} size={12} /><span>{playLine}</span></p>
            {/if}
          </div>
        {/if}
      </div>

      {#if inspectorShown}
        <div class="dock right" style:width="{layout.inspectorW}px" data-guide="plate.inspector">
          <PanelEdge bind:width={layout.inspectorW} helpers={inspectorWidth} side="left" label="Resize the inspector" />
          {#if layerMap}
            <PlateLayerPage spec={plate.spec} map={layerMap} name={layerPage.name} {rows} {at} {featureName} {datedLayer} onback={() => (layerPage = null)}
              onmap={(next) => openLayer(next, { name: layerPage.name })} onopen={plate.template ? null : openLayerInMap} onlabels={labelFeatures} />
          {:else}
            <PlateInspector bind:spec={plate.spec} {selection} caseId={plate.caseId ?? caseId ?? ''} {rows} {grounds} {releases} {years} {legend} {creditList} {framing} {at} moments={playable ? moments : []}
              {place} step={stepIndex >= 0 ? { id: stepId, name: stepName(stepIndex) } : null}
              {overflow} {featurePictures} onpaper={paper} ontheme={applyTheme} onremove={removeElement} onduplicate={duplicate} onorder={restackBy} canorder={(element, by) => stepOf(listed, element.id, by) !== null} ongroup={group} onwayback={readReleases}
              {framingFor} onmapview={mapView} onkeep={keepFraming} plays={!plate.template && sequence.length > 1} {sentinel} template={!!plate.template}
              onsymbol={(style) => (lastSymbol = { ...lastSymbol, ...style })}
              onframe={(element) => (framing = framing === element.id ? '' : element.id)}
              onpoint={(element) => { if (!mainMap(spec)) { toast('Put a map on the page first', 'warn'); return; } placing = { kind: 'callout', id: element.id }; }} />
          {/if}
        </div>
      {/if}
    </div>

    <PlateContextMenu menu={contextMenu} onclose={() => (contextMenu = null)} />
    {#if adding}
      <PlateAdd anchor={adding} {placing} template={!!plate.template} onadd={add} onclose={() => (adding = null)} />
    {/if}
    {#if fromCase}
      <PlateFromCase anchor={fromCase.anchor} caseId={plate.caseId ?? caseId ?? ''} room={MAX_MAPS - mapCount(plate.spec.elements)}
        what={fromCase.what} mapped={!!mainMap(plate.spec)} onpick={putFromCase} onclose={() => (fromCase = null)} />
    {/if}
  {:else if !caseState.current}
    <NoCase icon="plate" what="lay out a map plate" />
  {:else}
    <div class="start">
      <div class="start-col">
        <div class="start-head">
          <div>
            <h3>Map plates</h3>
            <p>A page laid out round the case's maps, exported as an image, a PDF or a video.</p>
          </div>
          <button class="btn btn-primary" data-guide="plate.new" onclick={() => (creating = true)}><Icon name="plus" size={15} /> New plate</button>
        </div>
        <p class="hint">A plate opens where the Map is looking. A ready plate starts at once; New plate asks what it shows first.</p>
        <h4>In this case</h4>
        {#if plates.length}
          <div class="tiles">
            {#each plates as row (row.name)}
              <div class="tile">
                <button type="button" class="open" onclick={() => open(row.name)} title={`Open ${row.title}`}>
                  {#if row.thumb}<img src={`${fileUrl(caseId, row.thumb)}?v=${encodeURIComponent(row.updated_at ?? '')}`} alt="" />{:else}<span class="blank"><Icon name="plate" size={22} /></span>{/if}
                  <span class="name">{row.title}</span>
                  <span class="said">{tileSaid(row)}</span></button>
                <button type="button" class="more" aria-label={`Actions for ${row.title}`} title="More" onclick={(event) => (menu = { row, anchor: event.currentTarget })}>
                  <Icon name="more" size={13} /></button>
              </div>
            {/each}
          </div>
        {:else}
          <p class="empty-note">No plate yet. Start from a ready plate below.</p>
        {/if}
        {#if templates.length}
          <h4>Your templates</h4>
          <div class="tiles">
            {#each templates as template (template.id)}
              <div class="tile template">
                <button type="button" class="open" onclick={() => newPlate(template)} title="A new plate laid out as this template">
                  <span class="sketch"><TemplateSketch data={template.data} width={168} /></span>
                  <span class="name">{template.name}</span><span class="said">{PAPERS[template.data?.page?.paper]?.label.split(',')[0] ?? ''}</span></button>
                <button type="button" class="more" aria-label={`Actions for ${template.name}`} title="More"
                  onclick={(event) => (templateMenu = { template, anchor: event.currentTarget })}><Icon name="more" size={13} /></button>
              </div>
            {/each}
          </div>
        {/if}
        <h4>Ready plates</h4>
        <div class="tiles" data-guide="plate.ready">
          {#each GALLERY as entry (entry.id)}
            <div class="tile template">
              <button type="button" class="open" onclick={() => makePlate({ from: { kind: 'ready', id: entry.id }, where: 'map', layers: mapLayers(), format: '', look: '' })}
                title="A new plate from it, where the Map is looking">
                <span class="sketch"><TemplateSketch data={readyTemplate(entry.id)} width={168} /></span>
                <span class="name">{entry.name}</span><span class="said">{entry.note}</span></button>
            </div>
          {/each}
        </div>
      </div>
    </div>
  {/if}
  {#if plate && plateExport.running}
    {@const share = exportShare(plateExport)}
    <!-- the plate holds still while it is exported; the rest of the app does not -->
    <div class="export-lock">
      <div class="export-card" role="status">
        <span class="pulse" aria-hidden="true"></span>
        <div class="export-said"><b>Exporting {plateExport.name}</b><span>{plateExport.said || 'Starting…'}</span>
          {#if share !== null}<span class="export-bar"><i style:width="{share}%"></i></span>{/if}</div>
        <button type="button" class="btn btn-sm" title="Stop the export; nothing is written" onclick={stopExport}>Stop</button>
      </div>
      <p class="export-note">The plate holds still until it is written. Other tools can be used meanwhile.</p>
    </div>
  {/if}
</div>

{#if menu}
  <FloatingMenu anchor={menu.anchor} align="end" width={190} label="Plate actions" onclose={() => (menu = null)}>
    <button type="button" class="fm-item" onclick={() => { const row = menu.row; menu = null; open(row.name); }}><Icon name="edit" size={14} /><span class="fm-grow">Open</span></button>
    <button type="button" class="fm-item" onclick={() => { const row = menu.row; menu = null; duplicatePlate(row); }}><Icon name="copy" size={14} /><span class="fm-grow">Duplicate</span></button>
    <div class="fm-sep"></div>
    <div class="fm-head">Copy, laid out for</div>
    {#each FORMATS as format (format[0])}
      <button type="button" class="fm-item" title="A copy of the plate on this paper, laid out again for it"
        onclick={() => { const row = menu.row; menu = null; copyFor(row, format); }}><span class="fm-grow">{format[1]}</span></button>
    {/each}
    <div class="fm-sep"></div>
    <button type="button" class="fm-item" onclick={() => { const row = menu.row; menu = null; renaming = { kind: 'plate', row, value: row.title }; }}><Icon name="text" size={14} /><span class="fm-grow">Rename…</span></button>
    <div class="fm-sep"></div>
    <button type="button" class="fm-item danger" onclick={() => { const row = menu.row; menu = null; askRemove(row); }}><Icon name="trash" size={14} /><span class="fm-grow">Move to the Trash</span></button>
  </FloatingMenu>
{/if}

{#if removing}
  <ConfirmDialog
    title="Delete this plate?"
    message={`“${removing.row.title}” goes to the Trash.`}
    impact={removing.target}
    restorable={RESTORABLE}
    confirmLabel="Delete"
    icon="trash"
    onconfirm={() => { const row = removing.row; removing = null; remove(row); }}
    oncancel={() => (removing = null)}
  />
{/if}

{#if creating}
  <NewPlateDialog {templates} {rows} layers={mapLayers()} caseId={caseId ?? ''} onmake={makePlate} onclose={() => (creating = false)} />
{/if}

{#if templateMenu}
  <FloatingMenu anchor={templateMenu.anchor} align="end" width={190} label="Template actions" onclose={() => (templateMenu = null)}>
    <button type="button" class="fm-item" onclick={() => { const { template } = templateMenu; templateMenu = null; newPlate(template); }}><Icon name="plus" size={14} /><span class="fm-grow">New plate from it</span></button>
    <button type="button" class="fm-item" onclick={() => { const { template } = templateMenu; templateMenu = null; editTemplate(template.id); }}><Icon name="edit" size={14} /><span class="fm-grow">Edit the template</span></button>
    <button type="button" class="fm-item" onclick={() => { const { template } = templateMenu; templateMenu = null; renaming = { kind: 'template', template, value: template.name }; }}><Icon name="text" size={14} /><span class="fm-grow">Rename…</span></button>
    <div class="fm-sep"></div>
    <button type="button" class="fm-item danger" onclick={() => { const { template } = templateMenu; templateMenu = null; dropTemplate(template); }}><Icon name="trash" size={14} /><span class="fm-grow">Delete</span></button>
  </FloatingMenu>
{/if}

{#if exporting}
  <PlateExportDialog moments={videoPlayed} {stepped} {runtime} past={pastBox} name={plate?.title ?? 'Map plate'} preview={exportPreview} transparent={!!spec?.page?.transparent}
    onpost={(options) => runExport({ ...options, post: true })}
    page={spec?.page} hold={spec ? plateSeconds(spec) : 1} onhold={holdPlate}
    {notePage} {noteSheet} onexport={runExport} oncopy={copyImage} onclose={() => (exporting = false)} />
{/if}

{#if naming}
  <Modal title="Keep as a template" onclose={() => (naming = null)} width="360px">
    <p class="dialog-note">The layout, its paper and its colours, and the pictures kept inside it, without the ground, the layers or what stands on them.</p>
    <form onsubmit={(event) => { event.preventDefault(); const name = naming.value.trim(); if (name) { naming = null; keepAsTemplate(name); } }}>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="input" aria-label="Template name" bind:value={naming.value} maxlength="120" autofocus />
      <div class="dialog-acts"><button type="button" class="btn" onclick={() => (naming = null)}>Cancel</button>
        <button class="btn btn-primary" disabled={!naming.value.trim()}>Keep</button></div>
    </form>
  </Modal>
{/if}

{#if renaming}
  <Modal title={renaming.kind === 'plate' ? 'Rename the plate' : 'Rename the template'} onclose={() => (renaming = null)} width="360px">
    <form onsubmit={(event) => { event.preventDefault(); const job = renaming; renaming = null;
      if (job.kind === 'plate') renamePlate(job.row, job.value); else renameTemplate(job.template, job.value); }}>
      <!-- svelte-ignore a11y_autofocus -->
      <input class="input" aria-label="New name" bind:value={renaming.value} maxlength="120" autofocus />
      <div class="dialog-acts"><button type="button" class="btn" onclick={() => (renaming = null)}>Cancel</button>
        <button class="btn btn-primary" disabled={!renaming.value.trim()}>Rename</button></div>
    </form>
  </Modal>
{/if}

<style>
  .tool { position: relative; display: flex; flex-direction: column; height: 100%; }
  /* the plate's sliders, light: a thin track and a small round grip, the accent under the hand */
  .tool :global(input[type='range']) { -webkit-appearance: none; appearance: none; height: 16px; min-width: 0; margin: 0; padding: 0;
    background: transparent; cursor: pointer; }
  .tool :global(input[type='range']::-webkit-slider-runnable-track) { height: 3px; border-radius: 99px; background: var(--border-strong); }
  .tool :global(input[type='range']::-moz-range-track) { height: 3px; border-radius: 99px; background: var(--border-strong); }
  .tool :global(input[type='range']::-moz-range-progress) { height: 3px; border-radius: 99px; background: var(--text-3); }
  .tool :global(input[type='range']::-webkit-slider-thumb) { -webkit-appearance: none; width: 12px; height: 12px; margin-top: -4.5px; border: 2px solid var(--bg-1);
    border-radius: 50%; background: var(--text-1); box-shadow: 0 0 0 1px var(--border-strong); transition: background .12s; }
  .tool :global(input[type='range']::-moz-range-thumb) { width: 8px; height: 8px; border: 2px solid var(--bg-1); border-radius: 50%; background: var(--text-1);
    box-shadow: 0 0 0 1px var(--border-strong); }
  .tool :global(input[type='range']:hover::-webkit-slider-thumb), .tool :global(input[type='range']:active::-webkit-slider-thumb) { background: var(--accent); }
  .tool :global(input[type='range']:hover::-moz-range-thumb), .tool :global(input[type='range']:active::-moz-range-thumb) { background: var(--accent); }
  .tool :global(input[type='range']:disabled) { opacity: .4; cursor: default; }
  .tool :global(input[type='range']:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 4px; }

  .export-lock { position: absolute; inset: 0; z-index: 40; display: grid; place-content: center; justify-items: center; gap: 8px;
    background: color-mix(in srgb, var(--bg-0, #0d0f12) 45%, transparent); }
  .export-card { display: flex; align-items: center; gap: 12px; min-width: 320px; max-width: 460px; padding: 12px 14px; border: 1px solid var(--border-strong);
    border-radius: var(--r-lg); background: var(--bg-1); box-shadow: var(--shadow-2); }
  .export-card .pulse { flex: none; width: 8px; height: 8px; border-radius: 50%; background: var(--accent); animation: export-pulse 1.4s var(--ease) infinite; }
  @keyframes export-pulse { 0%, 100% { opacity: 1; } 50% { opacity: 0.3; } }
  @media (prefers-reduced-motion: reduce) { .export-card .pulse { animation: none; } }
  .export-said { display: grid; gap: 3px; flex: 1; min-width: 0; color: var(--text-2); font-size: var(--fs-sm); }
  .export-said b { overflow: hidden; color: var(--text-1); text-overflow: ellipsis; white-space: nowrap; }
  .export-bar { display: block; height: 3px; border-radius: 2px; background: var(--bg-3); overflow: hidden; }
  .export-bar i { display: block; height: 100%; background: var(--accent); transition: width .3s var(--ease); }
  .export-note { margin: 0; padding: 3px 8px; border-radius: var(--r-sm); background: var(--bg-1); color: var(--text-3); font-size: var(--fs-xs); }
  .tool:fullscreen { background: var(--bg-0, #0d0f12); }
  .tool-header { display: flex; align-items: center; gap: 8px; padding: 10px 14px; border-bottom: 1px solid var(--border); flex-shrink: 0; }
  .title-input { width: 280px; }
  .kind { padding: 2px 8px; border-radius: 999px; background: var(--accent-soft); color: var(--text-1); font-size: 11px; font-weight: 600; }
  .status { display: flex; align-items: center; gap: 4px; color: var(--text-3); font-size: var(--fs-xs); max-width: 360px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .status.error { color: var(--danger); }
  .spacer { flex: 1; }
  .tool-header .rule { width: 1px; height: 20px; margin: 0 3px; background: var(--border); }
  .add-btn { gap: 5px; }
  .add-btn.on, .toggle.on { color: var(--text-1); }
  .add-btn.on { border-color: var(--accent); background: var(--accent-soft); }
  .toggle { color: var(--text-3); }
  .work { position: relative; flex: 1; min-height: 0; display: flex; }
  .centre { position: relative; flex: 1; min-width: 0; display: flex; flex-direction: column; }
  .dock { position: relative; flex: none; display: flex; min-height: 0; background: var(--bg-1); }
  .dock.left { border-right: 1px solid var(--border); }
  .dock.right { border-left: 1px solid var(--border); }
  /* in focus the panels float over the page rather than push it, and stop above the play bar */
  .work.focus .dock { position: absolute; z-index: 9; top: 62px; bottom: calc(var(--below, 0px) + 12px); border: 1px solid var(--border);
    border-radius: 10px; box-shadow: var(--shadow-2); animation: rise .16s ease-out; }
  .work.focus .dock.left { left: 12px; }
  /* the inspector stops over the page's zoom, which stays in reach */
  .work.focus .dock.right { right: 12px; top: 12px; bottom: calc(var(--below, 0px) + 58px); }
  .work.focus .dock > :global(aside) { border-radius: inherit; }
  @keyframes rise { from { opacity: 0; transform: translateY(-4px); } to { opacity: 1; transform: none; } }
  .focus-bar { position: absolute; top: 12px; left: 12px; z-index: 8; display: flex; align-items: center; gap: 2px; padding: 4px;
    border: 1px solid var(--border); border-radius: 10px; background: color-mix(in srgb, var(--bg-1) 92%, transparent);
    box-shadow: var(--shadow-2); backdrop-filter: blur(8px); animation: rise .16s ease-out; }
  .fb { display: inline-flex; align-items: center; gap: 5px; height: 30px; min-width: 30px; justify-content: center; padding: 0 7px;
    border-radius: 7px; color: var(--text-2); font-size: var(--fs-xs); font-weight: 600; cursor: pointer; }
  .fb:hover:not(:disabled) { background: var(--bg-3); color: var(--text-1); }
  .fb:disabled { opacity: .35; cursor: default; }
  .fb.on { background: var(--accent-soft); color: var(--text-1); }
  .fb.add { padding: 0 10px; background: var(--accent); color: var(--accent-text); }
  .fb.add:hover { background: var(--accent); filter: brightness(1.08); color: var(--accent-text); }
  .fb.error { color: var(--danger); }
  .fb-rule { width: 1px; height: 18px; margin: 0 3px; background: var(--border); }
  .on-step { position: absolute; top: 10px; left: 50%; transform: translateX(-50%); z-index: 7; margin: 0; padding: 3px 12px; border-radius: 999px;
    background: var(--accent); color: var(--accent-text); font-size: 11px; font-weight: 600; pointer-events: none; white-space: nowrap; }
  /* on a day the pill says the rule quietly; a step's is the accent, since what follows belongs to it alone */
  .on-step.on-day { border: 1px solid var(--border); background: var(--bg-1); color: var(--text-2); font-weight: 500; }
  .pill-act { margin-left: 8px; padding: 0 8px; border-radius: 999px; background: rgba(255, 255, 255, .22); color: inherit; font: inherit; font-weight: 700;
    pointer-events: auto; cursor: pointer; }
  .on-day .pill-act { background: var(--accent-soft); color: var(--accent); }
  .pill-act:hover { text-decoration: underline; }
  .timebar { display: grid; grid-template-columns: auto minmax(0, 1fr) auto; align-items: center; gap: 12px; padding: 6px 14px; border-top: 1px solid var(--border); background: var(--bg-1); }
  .timebar.days { grid-template-columns: auto minmax(280px, 34%) minmax(0, 1fr) auto; }
  .controls { display: flex; align-items: center; gap: 8px; }
  .timebar.days > :global(.steps) { padding-left: 12px; border-left: 1px solid var(--border); }
  .timebar.days.narrow { grid-template-columns: auto minmax(0, 1fr) auto; row-gap: 4px; }
  .timebar.days.narrow > :global(.steps) { grid-column: 1 / -1; padding: 6px 0 0; border-left: 0; border-top: 1px solid var(--border); }
  /* what the video plays, said quietly at the end; on a narrow bar it stays beside the days */
  .plays { display: flex; align-items: center; gap: 5px; margin: 0; padding-left: 12px; border-left: 1px solid var(--border); color: var(--text-3);
    font-size: 11px; font-variant-numeric: tabular-nums; white-space: nowrap; }
  .timebar.days.narrow > .plays { grid-row: 1; grid-column: 3; }
  .play { display: grid; place-items: center; width: 32px; height: 32px; border-radius: 50%; background: var(--accent); color: var(--accent-text); cursor: pointer; }
  .play:disabled { opacity: .4; cursor: default; }
  .speed { min-width: 34px; height: 26px; padding: 0 6px; border: 1px solid var(--border); border-radius: var(--r-sm); color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .speed:hover, .speed.on { border-color: var(--accent); color: var(--text-1); }
  .speed.on { background: var(--accent-soft); }
  .start { flex: 1; min-height: 0; overflow: auto; }
  .start-col { max-width: 860px; margin: 0 auto; padding: 28px 20px; }
  .start-head { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
  .start-head h3 { margin: 0 0 4px; }
  .start-head p, .hint, .empty-note { margin: 0; color: var(--text-3); font-size: var(--fs-sm); }
  .hint { margin: 8px 0 18px; font-size: var(--fs-xs); }
  h4 { margin: 18px 0 8px; color: var(--text-3); font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .06em; }
  .tiles { display: grid; grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 10px; }
  .tile { position: relative; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); overflow: hidden; }
  .tile:hover { border-color: var(--accent); }
  .open { display: flex; flex-direction: column; width: 100%; padding: 0; cursor: pointer; text-align: left; }
  /* the whole page shows, whatever its shape, on the tile's ground */
  .open img, .blank, .sketch { display: grid; place-items: center; width: 100%; aspect-ratio: 1.414; object-fit: contain; background: var(--bg-2); color: var(--text-3); }
  .sketch :global(svg) { max-width: 88%; max-height: 88%; width: auto; box-shadow: 0 1px 4px rgba(0, 0, 0, .35); }
  .name { padding: 7px 9px 0; color: var(--text-1); font-size: var(--fs-xs); overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .said { padding: 1px 9px 7px; color: var(--text-3); font-size: 10px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .more { position: absolute; top: 4px; right: 4px; display: grid; place-items: center; width: 26px; height: 26px; border-radius: var(--r-sm);
    background: rgba(0, 0, 0, .6); color: #fff; cursor: pointer; }
  .dialog-note { margin: 0 0 10px; color: var(--text-3); font-size: var(--fs-xs); }
  .dialog-acts { display: flex; justify-content: flex-end; gap: 8px; margin-top: 12px; }
  form .input { width: 100%; }
</style>
