<script>
  /** A windowed UTC axis over the case's derived temporal projection. */
  import { tick, untrack } from 'svelte';
  import { api } from '../lib/api.js';
  import {
    openAnalysisCase,
    setAnalysisPeriod,
    timelineViews,
  } from '../lib/analysisSearch.svelte.js';
  import { buildCatalogQuery } from '../lib/catalog.js';
  import { closeOnOutsidePointer } from '../lib/dismiss.js';
  import { caseState, reloadCase, toast, uiState } from '../lib/state.svelte.js';
  import { followCase } from '../lib/caseFollow.svelte.js';
  import { entityLabel, entityTypes, loadEntityTypes } from '../lib/entityTypes.svelte.js';
  import { loadRelationTypes, statementType, statementWords } from '../lib/relations.svelte.js';
  import {
    MARKS,
    TIMELINE_CATEGORIES,
    UTC,
    WINDOW_SPANS,
    axisBands,
    axisMinorTicks,
    axisScale,
    axisTicks,
    bucketWindow,
    canDragTemporal,
    cardTop,
    dateAtRatio,
    describePair,
    draftWhen,
    formatTemporalValue,
    temporalZoneWords,
    initialWindow,
    inputWindowValue,
    isoInstant,
    knownZone,
    densityScale,
    densityTicks,
    densityUnit,
    layoutDensityBuckets,
    layoutTimelineItems,
    shareItemRows,
    machineZone,
    moveTemporalRaw,
    nowPosition,
    nudgeTemporalRaw,
    resizeTemporalRaw,
    resizeWindow,
    ribbonBands,
    shiftWindow,
    temporalKindLabel,
    timeAtRatio,
    windowInputValue,
    windowMillis,
    windowWords,
    zoneAbbreviation,
    zoneWords,
    zonedFields,
    zoomWindow,
  } from '../lib/timeline.js';
  import {
    copyTimelineTrack,
    defaultTimelineTracks,
    groupedTimelineTracks,
    moveTimelineTrack,
    normalizeTimelineTracks,
    timelineTrack,
    timelineTrackQuery,
    timelineViewState,
    holdsBackWorkingFiles,
    drawsFiles,
    drawsLayers,
    layerItems,
    situatedFile,
    mediaTrack,
    withWorkingFiles,
    trackPresets,
    trackTint,
  } from '../lib/timelineTracks.js';
  import { chronologyBlock, chronologyMarkdown, chronologyNoteTable, chronologyRows, readChronology } from '../lib/timelineCopy.js';
  import { offerPuts, withdrawNote } from '../lib/noteHere.svelte.js';
  import { fileReading, readingName, readingOffer } from '../lib/notes/readingFigure.js';
  import PutInNote from '../components/PutInNote.svelte';
  import { addedLayers } from '../lib/map/addedLayersState.svelte.js';
  import TimelineLayerCard from '../components/TimelineLayerCard.svelte';
  import { provenance } from '../lib/sheetExport.js';
  import { fileUrl } from '../lib/fileUrl.js';
  import { caseZone, clockReading, rememberClock, rememberedClock } from '../lib/caseClock.js';
  import { fitBands, fitSlots, fitTicks, overviewNeeded } from '../lib/timelineFit.js';
  import { plateFilename } from '../lib/plate.js';
  import { PLATE_PLOT, timelinePlate } from '../lib/timelinePlate.js';
  import AnalysisViews from '../components/AnalysisViews.svelte';
  import PlateExport from '../components/PlateExport.svelte';
  import ConfirmDialog from '../components/ConfirmDialog.svelte';
  import EntityDetails from '../components/EntityDetails.svelte';
  import MediaPreview from '../components/MediaPreview.svelte';
  import DateField from '../components/DateField.svelte';
  import ClockField from '../components/ClockField.svelte';
  import { clockOf, isTimed, settleClock, writesOwnClock } from '../lib/clock.js';
  import { noteAxisZone } from '../lib/caseAxis.svelte.js';
  import EntryLine from '../components/EntryLine.svelte';
  import Icon from '../components/Icon.svelte';
  import Modal from '../components/Modal.svelte';
  import TemporalClaimEditor from '../components/TemporalClaimEditor.svelte';
  import TimelineTrackEditor from '../components/TimelineTrackEditor.svelte';
  import ZonePicker from '../components/ZonePicker.svelte';
  import NoCase from '../components/NoCase.svelte';
  import { shortcut } from '../lib/keys.js';

  /** The case as this tab follows it: what it lists is read again once it is in front. */
  const follow = followCase();

  const PAGE = 200;
  loadEntityTypes();
  loadRelationTypes();
  let trackSpecs = $state(defaultTimelineTracks());
  let trackPages = $state({});
  let groupBy = $state('none');
  let trackEditor = $state(null);
  /** The bar's `⋯`: tracks, grouping, the period handed to another tool, the legend and
   *  full screen. Asked for rarely, so kept out of the way of the axis. */
  let moreMenu = $state(false);
  let moreElement = $state(null);
  let draggedTrack = null;
  let selectedTrackId = $state(null);
  let from = $state('');
  let to = $state('');
  let items = $state([]);
  let total = $state(0);
  let undatedTotal = $state(0);
  let unplacedTotal = $state(0);
  let cursor = $state(null);
  let loading = $state(false);
  let extent = $state(null);
  let overview = $state([]);
  let overviewTruncated = $state(false);
  let selected = $state(null);
  /**
   * The second entry, held against the first (Ctrl-click).
   *
   * What a chronology is read for and never printed: an axis shows that two things
   * are near each other, and the finding is the figure between them. Kept beside
   * `selected` rather than replacing it, so the panel still says what the entry *is*
   * while it measures.
   */
  let against = $state(null);
  /**
   * Which clock the axis is *read* on: `case`, `utc`, `machine`, `zone:<IANA>`, or
   * `place:<id>` for the local time at a point the case has saved.
   *
   * The case is stored in UTC and stays there (`lib/timeline.js`): this moves the
   * ticks and their words, nothing else. It opens on `case`, the zone most of the
   * case's places stand in (`lib/caseClock.js`), because an investigator argues in the
   * local time of the *event*: checking a 19:40 timestamp against UTC, or against a
   * clock in the analyst's own country, is how an hour goes missing. A case with no
   * placed point reads UTC, the one reading that means the same thing everywhere. The
   * clock picked is kept per case.
   *
   * A saved point is the same reading narrowed to one place, and the only one that can
   * carry the daylight ribbon with it: a band of day and night needs coordinates, so it
   * arrives with the zone rather than being a second control.
   */
  let zoneChoice = $state('case');
  /** The case's saved points, for that menu. Bounded like every other list here. */
  let places = $state([]);
  /** The zone most of those points stand in, `{ zone, count, of }`, or null. */
  let caseClock = $state(null);
  /** `{ zone, day, civil, truncated }` for the chosen point over the visible window. */
  let daylight = $state(null);
  let daylightLoading = $state(false);
  let daylightSeq = 0;
  let editor = $state(null);
  let detailsId = $state(null);
  let entityFilter = $state(null);
  /** The entity the reading was scoped from, whole, so the entry line can seat it.
   *  A saved view only keeps the scope's id and label, and then nothing is seated. */
  let scopedEntity = $state(null);
  /** A file the line was asked for from (its entry picked, then Add pressed), seated
   *  with its own dates offered one press each. It follows the pick: another entry
   *  picked, and the line goes back to the one it had. */
  let lineFile = $state(null);
  const lineEntity = $derived(
    scopedEntity && scopedEntity.id === entityFilter?.id ? scopedEntity : lineFile
  );
  let entryLine = $state(null);
  // The topbar's Add event, pressed on the Timeline, is its own line under the axis,
  // about the file whose entry is picked when there is one.
  let lineFocusSeen = uiState.timelineLineFocus;
  $effect(() => {
    const asked = uiState.timelineLineFocus;
    if (asked === lineFocusSeen) return;
    lineFocusSeen = asked;
    if (!snapshotReading) untrack(() => focusLine());
  });

  /** Go to the line, seated on the picked entry's file if it has one. */
  function focusLine() {
    const file = previewEntity;
    lineFile = file ? { id: file.id, label: file.label, type: file.type, attrs: file.attrs ?? {} } : null;
    void tick().then(() => entryLine?.focus());
  }

  // Another entry picked, and a file seated for the last one lets go of the line.
  $effect(() => {
    const picked = previewEntity?.id ?? null;
    untrack(() => {
      if (lineFile && lineFile.id !== picked) lineFile = null;
    });
  });
  let viewMode = $state('plot');
  let expandedTracks = $state({});
  let toolElement = $state(null);
  let fullscreen = $state(false);
  let rangeElement = $state(null);
  let rangeMenu = $state(false);
  let plotElement = $state(null);
  let axisCardElement = $state(null);
  let listPane = $state(null);
  /** The entry under the pointer, on the axis or in the list: the other one lights it. */
  let hovered = $state(null);
  /**
   * How much of the room below the overview the axis takes; the list has the rest.
   *
   * The two are one reading, so both are always there. `view_mode` from a saved view
   * says which of them it favours, and dragging the bar between them moves it for now
   * without rewriting what the view says. The share is a ceiling: lanes with few entries
   * leave the rest to the list, and crowded ones fill it before any `+n`.
   */
  const SHARES = { plot: 0.75, list: 0.28 };
  let axisShare = $state(SHARES.plot);
  let chronologyHeight = $state(0);
  let overviewHeight = $state(0);
  let splitting = null;
  let copyMenu = $state(false);
  let copyMenuElement = $state(null);
  let copying = $state(false);
  /** How many file dates the tracks leave out, said when nothing is on the axis. */
  let fileDates = $state(0);
  let undatedOpen = $state(true);
  let undatedElement = $state(null);
  let landOnUndated = $state(false);
  let plotWidth = $state(1000);
  let overviewWidth = $state(800);
  let tooltip = $state(null);
  /** `{ item, track, x, y }` while an entry is being asked what can be done with it. */
  let itemMenu = $state(null);
  let itemMenuElement = $state(null);
  let inspectorChain = $state(null);
  let inspectorLoading = $state(false);
  let seq = 0;
  let overviewSeq = 0;
  let inspectorSeq = 0;
  let loadedCase = null;
  let pendingSelection = null;
  let navigationBusy = $state(false);
  let navigationTimer = null;
  let panning = $state(null);
  let overviewGesture = $state(null);

  const activeCategories = $derived(
    [...new Set(trackSpecs.flatMap((track) => track.categories))]
  );
  // Only a Timeline view can land in this slot, so its surface no longer needs asking.
  const snapshotReading = $derived(timelineViews.activeView?.mode === 'snapshot');
  const axisWindow = $derived(windowMillis(from, to));
  const ticks = $derived(axisTicks(from, to, plotWidth, zone));
  const minorTicks = $derived(axisMinorTicks(from, to, plotWidth, zone));
  const bands = $derived(axisBands(from, to, plotWidth, zone));
  const nowLeft = $derived(nowPosition(from, to));
  /**
   * An event on the Media lane, drawn as the file it dates: the file's name and its
   * picture, where the analyst put it. The row stays the event's, so picking it opens
   * the event and moving it moves the event's date (`drawsFiles`).
   */
  function asFile(item) {
    const file = situatedFile(item);
    return file ? { ...item, label: file.label || item.label, thumb: file.thumb ?? '', statement: item.label, asFile: true } : item;
  }
  const baseTrackItems = $derived(Object.fromEntries(
    trackSpecs.map((track) => [
      track.id,
      (trackPages[track.id]?.items ?? [])
        .filter((item) => !track.hidden.includes(item.id))
        .map((item) => ({ ...(drawsFiles(track) ? asFile(item) : item), pinned: track.pinned.includes(item.id) })),
    ])
  ));
  const visibleItems = $derived.by(() => {
    const unique = new Map();
    for (const rows of Object.values(baseTrackItems)) {
      // The list reads an event as its sentence: a row drawn as its file on the Media
      // lane gives way to the same row on any other lane.
      for (const item of rows) if (!unique.has(item.id) || unique.get(item.id).asFile) unique.set(item.id, item);
    }
    return [...unique.values()];
  });
  const dated = $derived(visibleItems.filter((item) => item.earliest));
  /**
   * Everything the loaded page holds, including entries hidden only from a track.
   *
   * What the two holding lists below are read from, and the reason they are read from
   * this rather than from `visibleItems`: hiding tidies a **lane**, and an entry with
   * no place on the axis was never in one. Applied to those entries, hiding had exactly
   * one visible effect — it emptied the queue whose whole job is to say *these still
   * need a date* — and the way back was a control on a track that also gave back
   * everything else that track was holding.
   *
   * An entry is in these lists because one of the current tracks asks for it, not
   * because of where it is drawn.
   */
  const pageItems = $derived.by(() => {
    const unique = new Map();
    for (const page of Object.values(trackPages)) {
      for (const item of page?.items ?? []) unique.set(item.id, item);
    }
    return [...unique.values()];
  });
  const unplaced = $derived(pageItems.filter((item) => !item.earliest && item.raw));
  const undated = $derived(pageItems.filter((item) => !item.earliest && !item.raw));
  /**
   * The tracks as they are drawn, laid out against a given axis width.
   *
   * The width is a parameter rather than the measured one, because `layoutTimelineItems`
   * packs lanes by the room a label takes in pixels: it is the width that decides which
   * entries collide, how many lanes a track needs and what ends up in a `+n`. The screen
   * asks at the width it measured, the export at the plate's own.
   *
   * The selected entry is captioned first on screen, so the one being read is never the
   * one left without its name. A plate is not being read by anyone yet, so it asks for
   * no selection and comes out the same whatever was clicked.
   */
  function buildTracks(axisWidth, selectedId = null, height = 0) {
    const drawn = groupedTimelineTracks(trackSpecs, baseTrackItems, groupBy, entityLabel).map((track) => {
      const baseId = track.parentId ?? track.id;
      const expanded = Boolean(expandedTracks[baseId]);
      const dated = track.items.filter((item) => item.earliest);
      return {
        ...track,
        expanded,
        dated,
        total: groupBy === 'none' ? (trackPages[baseId]?.total ?? track.items.length) : track.items.length,
        layout: layoutTimelineItems(dated, from, to, axisWidth, PAGE, { selectedId }),
      };
    });
    // The lanes share the axis's height: what is left once the ruler, the folded lanes
    // and the opened ones are drawn goes to rows of marks, before any `+n`.
    const shared = (track) => !track.expanded && !track.collapsed;
    let room = height - 68;
    for (const track of drawn) {
      if (!shared(track)) room -= track.collapsed ? 43 : Math.max(46, track.layout.height) + 1;
      else room -= MARKS.top + MARKS.row + MARKS.bottom + 1;
    }
    const caps = shareItemRows(drawn.map((track) => shared(track) ? track.layout.rows : null), room / MARKS.row);
    return drawn.map(({ dated, ...track }, index) => {
      const cap = caps[index] ?? (track.collapsed ? 6 : null);
      return cap === null || track.layout.rows <= cap
        ? track
        : { ...track, layout: layoutTimelineItems(dated, from, to, axisWidth, cap, { selectedId }) };
    });
  }
  const tracks = $derived(buildTracks(plotWidth, selected?.id ?? null, axisMax));
  const density = $derived(layoutDensityBuckets(overview, extent));
  /**
   * The date scale under the minimap: one slot per period, named under its own bar.
   *
   * Measured rather than assumed — a fixed 800 chose how many names to print for a
   * minimap that is as wide as the window, so it crowded on a narrow one and left the
   * wide one half empty.
   */
  const overviewTicks = $derived(densityTicks(overview, extent, overviewWidth));
  const selectedReading = $derived(formatTemporalValue(selected?.raw ?? '', selected?.tz, selected?.time_role));
  /** Whether an entry names an instant, which can be read on the axis's clock. A day
   *  has no hour, and printing 00:00 in another zone would invent one. */
  function instantOnClock(item) {
    return zone !== UTC && Boolean(item?.earliest) && ['second', 'subsecond'].includes(item?.precision);
  }
  const onClock = $derived(instantOnClock(selected));
  const selectedTrack = $derived(trackSpecs.find((track) => track.id === selectedTrackId) ?? null);
  const inspectorConnections = $derived.by(() => {
    const grouped = { about: [], joins: [], at: [], cites: [] };
    if (snapshotReading && selected) {
      grouped.about = selected.subject_entities ?? [];
      grouped.joins = selected.joined_entities ?? [];
      grouped.at = selected.place_entities ?? [];
      grouped.cites = selected.source_entities ?? [];
      return grouped;
    }
    for (const row of inspectorChain?.relations ?? []) {
      if (row.direction === 'out' && grouped[row.link.type]) grouped[row.link.type].push(row.entity);
    }
    return grouped;
  });
  /**
   * The file an entry is about, shown at the top of the inspector: the file itself
   * for a file's date, then the file an event is about, then the first one it cites.
   * Seeing it is what a click on a dated file is most often for, and it used to cost
   * Details, then the file. `about` comes first because a proof's date is stated
   * *about* the footage and *cites* the proof: the video is what was dated.
   */
  const PREVIEWS = new Set(['media', 'capture']);
  const previewEntity = $derived.by(() => {
    if (!selected) return null;
    const own = inspectorChain?.entity;
    if (own?.id === selected.owner_id && PREVIEWS.has(own.type)) return own;
    const out = (inspectorChain?.relations ?? []).filter(
      (row) => row.direction === 'out' && PREVIEWS.has(row.entity?.type)
    );
    const file = out.find((row) => row.link?.type === 'about') ?? out.find((row) => row.link?.type === 'cites');
    return file?.entity ?? null;
  });
  /** The picture the row already carried, drawn before the file is known. */
  const previewThumb = $derived(selected?.category === 'media' ? selected.thumb ?? '' : '');

  /** What the list reads: the dated entries the window holds, the same page as the axis. */
  const windowItems = $derived(axisWindow
    ? dated.filter((item) => Date.parse(item.earliest) < axisWindow.end
      && Date.parse(item.latest ?? item.earliest) >= axisWindow.start)
    : dated);
  /** The whole-case strip, only once the window leaves part of the case out
   *  (`lib/timelineFit.js`). Under the axis, so the axis does not move when it comes. */
  const overviewShown = $derived(overviewNeeded(extent, axisWindow));
  const overviewRoom = $derived(overviewShown ? overviewHeight : 0);
  // The strip's height comes out of the list, not the axis: the lanes being read keep
  // their room when the window is zoomed and the strip arrives.
  const axisMax = $derived(Math.max(150, Math.round((chronologyHeight - 130) * axisShare)));
  /** Names on the ruler and the strip, each kept only where it fits. */
  const tickNames = $derived(fitTicks(ticks, plotWidth));
  const bandNames = $derived(fitBands(bands, plotWidth));
  const overviewNames = $derived(fitSlots(overviewTicks, overviewWidth));
  /**
   * The list's link columns, only those some entry of the window fills: three empty
   * columns under `Subjects · Places · Sources` were most of a file date's row.
   */
  const listColumns = $derived({
    subjects: windowItems.some((item) => item.subject_entities?.length),
    places: windowItems.some((item) => item.place_entities?.length),
    sources: windowItems.some((item) => item.source_entities?.length),
  });
  const listTemplate = $derived([
    '150px', 'minmax(200px, 3fr)',
    ...(listColumns.subjects ? ['minmax(70px, 1.1fr)'] : []),
    ...(listColumns.places ? ['minmax(60px, .9fr)'] : []),
    ...(listColumns.sources ? ['minmax(70px, 1.1fr)'] : []),
    'minmax(90px, auto)',
  ].join(' '));
  const listGroups = $derived.by(() => {
    const groups = new Map();
    for (const item of [...windowItems].sort((a, b) => String(a.earliest).localeCompare(String(b.earliest)))) {
      const date = new Date(item.earliest);
      // Grouped by the month the reading falls in, so the list and the axis agree
      // about which month an entry near a midnight belongs to.
      const at = zonedFields(date.getTime(), zone);
      const key = `${at.year}-${String(at.month).padStart(2, '0')}`;
      const label = date.toLocaleDateString('en-GB', { month: 'long', year: 'numeric', timeZone: zone });
      const group = groups.get(key) ?? { key, label, items: [] };
      group.items.push(item);
      groups.set(key, group);
    }
    return [...groups.values()];
  });
  const overviewWindow = $derived.by(() => {
    const scale = densityScale(overview, extent);
    if (!axisWindow || !scale) return { left: 0, width: 100 };
    const span = Math.max(1, scale.span);
    const left = Math.max(0, Math.min(1, (axisWindow.start - scale.first) / span));
    const right = Math.max(left, Math.min(1, (axisWindow.end - scale.first) / span));
    return { left: left * 100, width: Math.max(.35, (right - left) * 100) };
  });
  /**
   * The zone in force. A point's own zone arrives with its daylight, so until that
   * lands the axis stays on UTC rather than flickering through a guess.
   */
  const sunPlace = $derived(
    zoneChoice.startsWith('place:')
      ? places.find((place) => place.id === zoneChoice.slice(6)) ?? null
      : null
  );
  const frozenZone = $derived(
    snapshotReading ? timelineViews.activeView?.spec?.timeline?.timezone ?? null : null
  );
  const zone = $derived.by(() => {
    if (frozenZone && knownZone(frozenZone)) return frozenZone;
    if (zoneChoice === 'case') return caseClock && knownZone(caseClock.zone) ? caseClock.zone : UTC;
    if (zoneChoice === 'machine') return knownZone(localZone) ? localZone : UTC;
    // A zone named outright: the investigation is at the other end of the world and
    // the case has no saved point there yet. It carries no coordinates, so it labels
    // the axis and draws no daylight.
    if (zoneChoice.startsWith('zone:')) {
      const named = zoneChoice.slice(5);
      return knownZone(named) ? named : UTC;
    }
    if (!sunPlace) return UTC;
    const named = daylight?.zone?.name;
    return named && knownZone(named) ? named : UTC;
  });
  // A date typed anywhere in the case opens on the clock the axis reads on.
  $effect(() => {
    if (!snapshotReading) noteAxisZone(caseState.current?.id, zone);
  });
  /** What one tick is worth, and which clock is being read. */
  const zoneWord = $derived(
    zone === UTC ? 'UTC' : zoneAbbreviation(zone, axisWindow?.start ?? 0)
  );
  /**
   * Day and civil twilight across the visible window, drawn only on a local reading.
   *
   * The point of pairing them: a photo stamped 19:40 is argued against the light at
   * the place it claims, and doing that against a UTC axis in another country is
   * where an hour goes missing. Two runs rather than one because dusk is not a line.
   */
  const daylightBands = $derived(
    sunPlace && !daylight?.truncated ? ribbonBands(daylight?.day ?? [], from, to) : []
  );
  const twilightBands = $derived(
    sunPlace && !daylight?.truncated ? ribbonBands(daylight?.civil ?? [], from, to) : []
  );
  /** The machine's own zone is offered rather than assumed: it is a legitimate
   *  reading of a working day and a poor default. */
  const localZone = machineZone();
  /** The pair reading, when a second entry is held against the first. */
  const pairReading = $derived(
    selected && against && selected.id !== against.id ? describePair(selected, against) : null
  );

  $effect(() => {
    if (!plotElement || typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(([entry]) => {
      plotWidth = Math.max(320, Math.round(entry.contentRect.width));
    });
    observer.observe(plotElement);
    return () => observer.disconnect();
  });

  $effect(() => moreMenu ? closeOnOutsidePointer(moreElement, () => (moreMenu = false)) : undefined);
  $effect(() => copyMenu ? closeOnOutsidePointer(copyMenuElement, () => (copyMenu = false)) : undefined);

  // A saved view's mode says which half it favours; applying one moves the bar there.
  $effect(() => {
    axisShare = SHARES[viewMode] ?? SHARES.plot;
  });

  // Nothing on these tracks: say how many dates the files carry that they leave out,
  // from one bounded read, so the empty axis is not mistaken for an empty case. With
  // a Media track that holds back working files and an empty axis, every file date
  // left is one of those.
  const mediaTracks = $derived(trackSpecs.filter((track) => track.categories.includes('media')));
  const workingFilesHeld = $derived(mediaTracks.length > 0 && mediaTracks.every(holdsBackWorkingFiles));
  $effect(() => {
    const caseId = follow.id;
    const empty = !extent?.from && !loading;
    const open = mediaTracks.length > 0 && !workingFilesHeld;
    void follow.rev;
    if (!caseId || !empty || open || snapshotReading) {
      fileDates = 0;
      return;
    }
    let live = true;
    api.get(`/api/cases/${caseId}/timeline?category=media&include_undated=false&limit=1`)
      .then((page) => { if (live) fileDates = Number(page?.total ?? 0); })
      .catch(() => { if (live) fileDates = 0; });
    return () => { live = false; };
  });

  // The Overview's "No date yet" lands on the queue it counted, open. A Claim opened
  // from elsewhere lands on its own entry in the queue that holds it.
  $effect(() => {
    const asked = uiState.timelineQueue;
    if (!asked) return;
    uiState.timelineQueue = null;
    const queue = typeof asked === 'string' ? asked : asked.queue;
    if (queue === 'undated') {
      undatedOpen = true;
      landOnUndated = true;
    }
    if (typeof asked === 'object' && asked.itemId) handOverSelection(asked.itemId, false, asked.item);
  });

  $effect(() => {
    if (!landOnUndated || loading) return;
    const queue = undatedElement;
    if (!queue) {
      // Given up only once the tracks have answered and hold nothing undated.
      if (Object.keys(trackPages).length && !undatedTotal) landOnUndated = false;
      return;
    }
    landOnUndated = false;
    // After the axis and the list have taken their measured room, and after the second
    // read the window's first setting starts: landing before it would scroll to where
    // the queue was, not to where it ends up.
    requestAnimationFrame(() => requestAnimationFrame(() => {
      if (loading) {
        landOnUndated = true;
        return;
      }
      queue.querySelector('.holding-list button')?.focus({ preventScroll: true });
      settleOn(queue);
    }));
  });
  /**
   * Scrolls the queue to the top of its pane, and again while it keeps moving: the axis,
   * the lanes and the pane take their measured room over several frames on a slow
   * machine, and a landing made once is left behind by whatever shifts after it. Ends
   * once the queue has held still for a few frames, or after about a second and a half.
   */
  function settleOn(queue) {
    let last = null;
    let still = 0;
    let frames = 0;
    const step = () => {
      if (!queue.isConnected) return;
      if (queue.getBoundingClientRect().top === last) still += 1;
      else {
        queue.scrollIntoView({ block: 'start' });
        last = queue.getBoundingClientRect().top;
        still = 0;
      }
      frames += 1;
      if (still < 6 && frames < 90) requestAnimationFrame(step);
    };
    step();
  }
  $effect(() => rangeMenu ? closeOnOutsidePointer(rangeElement, () => (rangeMenu = false)) : undefined);

  $effect(() => {
    if (typeof document === 'undefined') return;
    const changed = () => (fullscreen = document.fullscreenElement === toolElement);
    document.addEventListener('fullscreenchange', changed);
    return () => document.removeEventListener('fullscreenchange', changed);
  });

  $effect(() => itemMenu ? closeOnOutsidePointer(itemMenuElement, () => (itemMenu = null)) : undefined);

  function overviewQuery(track, { densityBucket = 'year' } = {}) {
    const params = new URLSearchParams({
      include_undated: 'false',
      limit: '1',
      bucket: densityBucket,
    });
    for (const category of track.categories) {
      params.append('category', category);
    }
    if (entityFilter?.id) params.set('entity', entityFilter.id);
    params.set('track', timelineTrackQuery(track));
    return params;
  }

  function mergeOverviewPages(pages) {
    const buckets = new Map();
    for (const page of pages) {
      for (const row of page.buckets ?? []) {
        const held = buckets.get(row.start)
          ?? { start: row.start, count: 0, categories: {}, first: null, last: null };
        held.count += row.count ?? 0;
        for (const [category, count] of Object.entries(row.categories ?? {})) {
          held.categories[category] = (held.categories[category] ?? 0) + count;
        }
        // One track's bucket and another's cover different days of the same month, and
        // the bar drawn for it has to reach across both.
        if (row.first && (!held.first || row.first < held.first)) held.first = row.first;
        if (row.last && (!held.last || row.last > held.last)) held.last = row.last;
        buckets.set(row.start, held);
      }
    }
    const extents = pages.map((page) => page.extent).filter((value) => value?.from);
    return {
      buckets: [...buckets.values()].sort((left, right) => left.start.localeCompare(right.start)),
      buckets_truncated: pages.some((page) => page.buckets_truncated),
      extent: extents.length ? {
        from: extents.map((value) => value.from).sort()[0],
        to: extents.map((value) => value.to).sort().at(-1),
      } : null,
    };
  }

  /**
   * One page of a lane. `spread` is what makes the page a reading of the window
   * rather than of its first days: a case whose media pile into January filled the
   * page before February, and the lanes then contradicted the overview above them
   * by drawing an empty spring. The server samples the same rows instead, and
   * "Load more" fills the sample in.
   */
  function trackQuery(track, { more = false } = {}) {
    const params = new URLSearchParams({
      include_undated: 'true', limit: String(PAGE), spread: 'true',
    });
    for (const category of track.categories) {
      params.append('category', category);
    }
    if (entityFilter?.id) params.set('entity', entityFilter.id);
    if (from) params.set('from', from);
    if (to) params.set('to', to);
    if (more && trackPages[track.id]?.cursor) params.set('cursor', trackPages[track.id].cursor);
    params.set('track', timelineTrackQuery(track));
    return params;
  }

  async function loadMain({ more = false } = {}) {
    const caseId = caseState.current?.id;
    if (!caseId || !activeCategories.length || snapshotReading) return;
    const targets = trackSpecs.filter((track) => !more || trackPages[track.id]?.cursor);
    if (!targets.length) return;
    const mine = ++seq;
    loading = true;
    try {
      const responses = await Promise.all(targets.map(async (track) => ({
        track,
        page: drawsLayers(track) ? await layersPage(caseId)
          : await api.get(`/api/cases/${caseId}/timeline?${trackQuery(track, { more })}`),
      })));
      if (mine !== seq) return;
      const nextPages = more ? { ...trackPages } : {};
      for (const { track, page } of responses) {
        nextPages[track.id] = {
          items: more
            ? [...(nextPages[track.id]?.items ?? []), ...(page.items ?? [])]
            : page.items ?? [],
          total: page.total ?? 0,
          undated: page.undated ?? 0,
          unplaced: page.unplaced ?? 0,
          cursor: page.next_cursor ?? null,
          extent: page.extent ?? null,
        };
      }
      trackPages = nextPages;
      const unique = new Map();
      for (const page of Object.values(nextPages)) {
        for (const item of page.items ?? []) unique.set(item.id, item);
      }
      items = [...unique.values()];
      total = Object.values(nextPages).reduce((sum, page) => sum + (page.total ?? 0), 0);
      undatedTotal = Object.values(nextPages).reduce((sum, page) => sum + (page.undated ?? 0), 0);
      unplacedTotal = Object.values(nextPages).reduce((sum, page) => sum + (page.unplaced ?? 0), 0);
      cursor = Object.values(nextPages).some((page) => page.cursor) ? 'more' : null;
      const extents = Object.values(nextPages).map((page) => page.extent).filter((value) => value?.from);
      extent = extents.length ? {
        from: extents.map((value) => value.from).sort()[0],
        to: extents.map((value) => value.to).sort().at(-1),
      } : extent;
      if (!from && !to && extent?.from) ({ from, to } = initialWindow(extent));
      if (pendingSelection) {
        selected = items.find((item) => item.id === pendingSelection.id)
          ?? pendingSelection.fallback
          ?? null;
        pendingSelection = null;
      } else if (selected) {
        selected = items.find((item) => item.id === selected.id) ?? null;
      }
    } catch (error) {
      if (mine === seq) toast(error.message, 'danger');
    } finally {
      if (mine === seq) loading = false;
    }
  }

  async function loadOverview() {
    const caseId = caseState.current?.id;
    if (!caseId || !activeCategories.length || snapshotReading) return;
    const targets = trackSpecs;
    if (!targets.length) return;
    const mine = ++overviewSeq;
    try {
      let pages = await Promise.all(targets.map((track) => drawsLayers(track) ? layersOverview(caseId, 'year')
        : api.get(`/api/cases/${caseId}/timeline?${overviewQuery(track)}`)
      ));
      if (mine !== overviewSeq) return;
      let page = mergeOverviewPages(pages);
      // The first reading is by year, which is only ever asked to report the extent:
      // how finely the case can be cut is a question about the span, and the span is
      // what that reading answers.
      const finer = densityUnit(page.extent, overviewWidth);
      if (finer !== 'year') {
        pages = await Promise.all(targets.map((track) => drawsLayers(track) ? layersOverview(caseId, finer)
          : api.get(`/api/cases/${caseId}/timeline?${overviewQuery(track, { densityBucket: finer })}`)
        ));
        if (mine !== overviewSeq) return;
        page = mergeOverviewPages(pages);
      }
      overview = page.buckets ?? [];
      overviewTruncated = Boolean(page.buckets_truncated);
      extent = page.extent ?? null;
    } catch {
      if (mine === overviewSeq) overview = [];
    }
  }

  function snapshotBuckets(rows) {
    const datedRows = rows.filter((item) => item.earliest);
    if (!datedRows.length) return [];
    // Cut by the same rule the server is asked for, so a frozen reading and the live
    // one it was taken from draw the same histogram.
    return bucketsOf(datedRows, densityUnit({
      from: datedRows.map((item) => item.earliest).sort()[0],
      to: datedRows.map((item) => item.latest ?? item.earliest).sort().at(-1),
    }, overviewWidth));
  }

  /**
   * The dated markers of the analyst's layers, as one page of a My layers lane.
   * Read off the layers on disk; nothing here is an event of the case.
   */
  async function layersPage(caseId) {
    const rows = (await api.get(`/api/cases/${caseId}/map-layers`)).filter((row) => row.editable);
    const drawings = await Promise.all(rows.map(async (row) => ({ row, collection: await addedLayers.drawing(caseId, row.name) })));
    const found = layerItems(drawings);
    return {
      items: found, total: found.length, undated: 0, unplaced: 0, next_cursor: null,
      extent: found.length ? { from: found[0].earliest, to: found.map((item) => item.latest).sort().at(-1) } : null,
    };
  }

  /** …and its histogram, cut at the width the server was asked for beside it. */
  async function layersOverview(caseId, unit) {
    const page = await layersPage(caseId);
    return { buckets: bucketsOf(page.items, unit), extent: page.extent };
  }

  function bucketsOf(datedRows, unit) {
    const width = { hour: 13, day: 10, month: 7, year: 4 }[unit];
    const grouped = new Map();
    for (const item of datedRows) {
      const start = item.earliest.slice(0, width);
      const bucket = grouped.get(start)
        ?? { start, count: 0, categories: {}, first: item.earliest, last: item.latest ?? item.earliest };
      bucket.count += 1;
      bucket.categories[item.category] = (bucket.categories[item.category] ?? 0) + 1;
      // The same inner span the server reports beside its counts, so a frozen reading
      // draws its bars across the days its entries are on, exactly as a live one does.
      if (item.earliest < bucket.first) bucket.first = item.earliest;
      const reach = item.latest ?? item.earliest;
      if (reach > bucket.last) bucket.last = reach;
      grouped.set(start, bucket);
    }
    return [...grouped.values()].sort((a, b) => a.start.localeCompare(b.start));
  }

  function captureAnalysisView() {
    return {
      version: 1,
      query: { filter: {}, terms: {}, label: '' },
      timeline: {
        from: from || null,
        to: to || null,
        timezone: zone,
        zone_choice: zoneChoice,
        view_mode: viewMode,
        group_by: groupBy,
        visible_categories: activeCategories,
        tracks: trackSpecs,
        entity: entityFilter,
      },
    };
  }

  /**
   * The axis as a page, for the export dialog.
   *
   * The window, the tracks and the clock are the ones on screen — the plate reads what the
   * analyst is on, never a second answer about it. The *geometry* is the plate's own: the
   * ruler and the lanes are laid out at `PLATE_PLOT`, because both are packed in pixels
   * and reusing the browser's width would make the page depend on the size of the window
   * it was exported from.
   */
  function capturePlate() {
    if (!axisWindow) return null;
    const view = timelineViews.activeView?.name ?? '';
    const at = new Date().toISOString();
    const page = timelinePlate({
      meta: {
        caseName: caseState.current?.name ?? '',
        surface: 'Timeline',
        view,
        title: 'Timeline',
        question: entityFilter ? `Scoped to ${entityFilter.label}` : '',
        window: windowWords(from, to, zone),
        clock: zoneWord,
        // What the axis cannot hold is stated rather than left out silently.
        aside: undatedTotal
          ? `${undatedTotal} undated entr${undatedTotal === 1 ? 'y' : 'ies'} are not on this axis`
          : '',
        at,
      },
      tracks: buildTracks(PLATE_PLOT),
      ticks: axisTicks(from, to, PLATE_PLOT, zone),
      minorTicks: axisMinorTicks(from, to, PLATE_PLOT, zone),
      bands: axisBands(from, to, PLATE_PLOT, zone),
      nowLeft,
      scaleWord: axisScale(from, to, PLATE_PLOT),
      clock: zoneWord,
    });
    return {
      ...page,
      filename: plateFilename({ surface: 'timeline', view, lens: windowWords(from, to, 'UTC'), at }),
    };
  }

  function openRangeIn(tool) {
    if (!caseState.current?.id || !axisWindow) return;
    const period = { from, to, categories: activeCategories };
    if (tool === 'board' || tool === 'graph') {
      setAnalysisPeriod(caseState.current.id, period);
    }
    if (tool === 'graph') {
      uiState.drawInGraph = {
        label: `Fact time · ${windowWords(from, to, 'UTC')}`,
      };
    } else if (tool === 'satellite') {
      uiState.mapTimelineRange = { from, to, categories: activeCategories };
    }
    uiState.tool = tool;
    rangeMenu = false;
  }

  async function applyTimelineView(view) {
    if (!view) return;
    const state = timelineViewState(view.spec?.timeline);
    from = state.from;
    to = state.to;
    viewMode = state.viewMode;
    groupBy = state.groupBy;
    zoneChoice = state.zoneChoice;
    trackSpecs = state.tracks;
    entityFilter = state.entity;
    selected = null;
    selectedTrackId = null;
    expandedTracks = {};
    if (view.mode !== 'snapshot') {
      trackPages = {};
      items = [];
      return;
    }
    const captured = view.spec?.snapshot?.timeline_items ?? [];
    const byId = new Map(captured.map((item) => [item.id, item]));
    const assignments = view.spec?.snapshot?.timeline_tracks ?? {};
    trackPages = Object.fromEntries(state.tracks.map((track) => {
      const ids = assignments[track.id] ?? [];
      const rows = ids.map((id) => byId.get(id)).filter(Boolean);
      return [track.id, {
        items: rows,
        total: rows.length,
        undated: rows.filter((item) => !item.raw).length,
        unplaced: rows.filter((item) => item.raw && !item.earliest).length,
        cursor: null,
        extent: null,
      }];
    }));
    items = captured;
    total = Object.values(trackPages).reduce((sum, page) => sum + page.total, 0);
    undatedTotal = Object.values(trackPages).reduce((sum, page) => sum + page.undated, 0);
    unplacedTotal = Object.values(trackPages).reduce((sum, page) => sum + page.unplaced, 0);
    cursor = null;
    const datedRows = captured.filter((item) => item.earliest);
    extent = datedRows.length ? {
      from: datedRows.map((item) => item.earliest).sort()[0],
      to: datedRows.map((item) => item.latest).sort().at(-1),
    } : null;
    overview = snapshotBuckets(Object.values(trackPages).flatMap((page) => page.items));
    overviewTruncated = false;
  }

  async function openAnalysisView(view) {
    appliedViewId = view.id;
    await applyTimelineView(view);
  }

  async function leaveAnalysisReading() {
    selected = null;
    selectedTrackId = null;
    trackPages = {};
    items = [];
    trackSpecs = defaultTimelineTracks();
    groupBy = 'none';
    zoneChoice = rememberedClock(caseState.current?.id);
    from = '';
    to = '';
    entityFilter = null;
  }

  let appliedViewId = null;
  $effect(() => {
    const view = timelineViews.activeView;
    if (!view) {
      appliedViewId = null;
      return;
    }
    if (view.id === appliedViewId) return;
    appliedViewId = view.id;
    untrack(() => void applyTimelineView(view));
  });

  let observedLiveView = null;
  let observedLiveState = '';
  $effect(() => {
    const view = timelineViews.activeView;
    const current = JSON.stringify(captureAnalysisView().timeline);
    if (!view || view.mode !== 'live') {
      observedLiveView = null;
      observedLiveState = '';
      return;
    }
    const saved = JSON.stringify(timelineViewState(view.spec?.timeline));
    const comparable = JSON.stringify({
      from, to, timezone: zone, zoneChoice, viewMode, groupBy,
      tracks: normalizeTimelineTracks(trackSpecs),
      categories: activeCategories,
      entity: entityFilter,
    });
    if (observedLiveView !== view.id) {
      observedLiveView = view.id;
      observedLiveState = current;
    } else if (current !== observedLiveState) {
      observedLiveState = current;
      timelineViews.changeVersion += 1;
    }
    timelineViews.modified = comparable !== saved;
  });

  $effect(() => {
    const caseId = follow.id;
    follow.rev;
    const chosen = activeCategories.join(',');
    const scoped = entityFilter?.id ?? '';
    const first = from;
    const last = to;
    const navigating = navigationBusy;
    const recipe = JSON.stringify(trackSpecs.map((track) => ({
      id: track.id, categories: track.categories, query: track.query, hidden: track.hidden,
    })));
    if (caseId !== loadedCase) {
      loadedCase = caseId;
      openAnalysisCase(caseId);
      from = '';
      to = '';
      items = [];
      trackSpecs = defaultTimelineTracks();
      trackPages = {};
      groupBy = 'none';
      zoneChoice = rememberedClock(caseId);
      caseClock = null;
      selected = null;
      pendingSelection = null;
      cursor = null;
      expandedTracks = {};
    }
    if (!caseId || !chosen || navigating || snapshotReading) return;
    untrack(() => void loadMain());
    void scoped; void first; void last; void recipe;
  });

  $effect(() => {
    const caseId = follow.id;
    follow.rev;
    const chosen = activeCategories.join(',');
    const scoped = entityFilter?.id ?? '';
    if (!caseId || !chosen || snapshotReading) return;
    untrack(() => void loadOverview());
    void scoped;
  });

  /**
   * The case's saved points, for the local-time menu. One bounded page, and only
   * once per case: this is a menu of reference points, not a list of the case.
   */
  $effect(() => {
    const caseId = caseState.current?.id;
    if (!caseId || snapshotReading) {
      places = [];
      return;
    }
    let live = true;
    api
      .get(buildCatalogQuery(caseId, { types: ['place'], limit: 50 }))
      .then((page) => {
        if (!live || caseState.current?.id !== caseId) return;
        places = (page.items ?? [])
          .filter((entity) => Number.isFinite(Number(entity.attrs?.lat)))
          .map((entity) => ({
            id: entity.id,
            label: entity.label,
            lat: Number(entity.attrs.lat),
            lon: Number(entity.attrs.lon),
          }));
      })
      .catch(() => {
        if (live) places = [];
      });
    return () => {
      live = false;
    };
  });

  /** A point no longer in the case cannot go on labelling the axis. */
  $effect(() => {
    if (zoneChoice.startsWith('place:') && places.length && !sunPlace) zoneChoice = 'case';
  });

  /** Where the case is: the zone its points stand in, read once they are listed. */
  $effect(() => {
    const caseId = caseState.current?.id;
    const points = places;
    if (!caseId || !points.length) {
      caseClock = null;
      return;
    }
    let live = true;
    caseZone(points)
      .then((found) => { if (live && caseState.current?.id === caseId) caseClock = found; })
      .catch(() => { if (live) caseClock = null; });
    return () => { live = false; };
  });

  /**
   * When it was light at the chosen point, over the window on screen.
   *
   * Read on the window because that is what it draws, and the reply carries the
   * point's own civil zone — so picking a point answers both questions in one call.
   * A window wider than the server's bound comes back cut and says so, rather than
   * costing a second to draw a moiré of day and night stripes.
   */
  $effect(() => {
    const place = sunPlace;
    if (!place || !from || !to) {
      daylight = null;
      daylightLoading = false;
      return;
    }
    const mine = ++daylightSeq;
    daylightLoading = true;
    const params = new URLSearchParams({
      lat: String(place.lat), lon: String(place.lon), from, to,
    });
    const timer = setTimeout(() => {
      api
        .get(`/api/geo/daylight?${params}`)
        .then((body) => {
          if (mine === daylightSeq) daylight = body;
        })
        .catch(() => {
          if (mine === daylightSeq) daylight = null;
        })
        .finally(() => {
          if (mine === daylightSeq) daylightLoading = false;
        });
    }, 180);
    return () => clearTimeout(timer);
  });

  /**
   * Take the entry another surface asked to open.
   *
   * The load that a changed window or scope starts is what usually resolves it. When
   * nothing about the reading changed — the Map handing back the very window it was
   * given — no load follows, and a selection waiting for one would never arrive. What
   * is already drawn answers in that case.
   */
  /**
   * A row handed over from elsewhere is a file's date or a filing more often than one
   * would think — Details' Time tab, a mark on the map. The track that holds such a row
   * is added before it is looked for, or the hand-over would land on nothing, and a
   * working file is let back onto the Media track that holds them back: a frame of the
   * person the reading is about is not the person, so the focus does not bring it.
   */
  function ensureTrackFor(itemId, producedHere = false) {
    const category = String(itemId ?? '').startsWith('temporal:media:') ? 'media'
      : String(itemId ?? '').startsWith('temporal:activity:') ? 'case_activity'
        : null;
    if (!category || snapshotReading) return;
    const holding = trackSpecs.filter((track) => track.categories.includes(category));
    if (category === 'media' && producedHere && holding.length && holding.every(holdsBackWorkingFiles)) {
      trackSpecs = trackSpecs.map((track) => (track.id === holding[0].id ? withWorkingFiles(track) : track));
      return;
    }
    if (holding.length) return;
    trackSpecs = [
      ...trackSpecs,
      category === 'media'
        ? mediaTrack(trackSpecs, { collectedOnly: !producedHere })
        : timelineTrack({ id: 'activity', label: 'Case activity', categories: ['case_activity'] }, trackSpecs.length),
    ];
  }

  function handOverSelection(itemId, producedHere = false, fallback = null) {
    ensureTrackFor(itemId, producedHere);
    const held = itemId ? items.find((item) => item.id === itemId) : null;
    selected = held ?? selected;
    pendingSelection = itemId && !held ? { id: itemId, ...(fallback ? { fallback } : {}) } : null;
  }

  $effect(() => {
    const range = uiState.timelineRange;
    if (!range) return;
    uiState.timelineRange = null;
    if (!windowMillis(range.from, range.to)) return;
    from = range.from;
    to = range.to;
    handOverSelection(range.itemId, false, range.item);
  });

  $effect(() => {
    const focus = uiState.timelineFocus;
    if (!focus) return;
    entityFilter = { id: focus.entityId, label: focus.entityLabel || 'Selected entity' };
    scopedEntity = focus.entityType
      ? { id: focus.entityId, label: focus.entityLabel, type: focus.entityType, attrs: focus.entityAttrs ?? {} }
      : null;
    selected = null;
    handOverSelection(focus.itemId, focus.producedHere === true);
    from = '';
    to = '';
    uiState.timelineFocus = null;
  });

  $effect(() => {
    const caseId = follow.id;
    const ownerId = selected?.owner_id;
    follow.rev;
    if (!caseId || !ownerId || snapshotReading) {
      inspectorChain = null;
      inspectorLoading = false;
      return;
    }
    const mine = ++inspectorSeq;
    inspectorLoading = true;
    api.get(`/api/cases/${caseId}/entities/${ownerId}/chain`)
      .then((chain) => { if (mine === inspectorSeq) inspectorChain = chain; })
      .catch(() => { if (mine === inspectorSeq) inspectorChain = null; })
      .finally(() => { if (mine === inspectorSeq) inspectorLoading = false; });
  });

  function setBoundary(which, value) {
    // The control holds a wall clock, and which instant that names depends on the
    // zone the axis is being read in.
    const next = inputWindowValue(value, zone);
    if (!next) return;
    if (which === 'from') from = next;
    else to = next;
  }

  function pan(fraction) {
    // A menu opened on an entry names a spot the axis is about to move out from under.
    itemMenu = null;
    ({ from, to } = shiftWindow(from, to, fraction));
  }

  function zoom(factor, anchor = .5) {
    itemMenu = null;
    ({ from, to } = zoomWindow(from, to, factor, anchor));
  }

  function finishWheelNavigation() {
    clearTimeout(navigationTimer);
    navigationTimer = setTimeout(() => (navigationBusy = false), 140);
  }

  function navigateWheel(event) {
    if (!axisWindow) return;
    const horizontal = Math.abs(event.deltaX) > Math.abs(event.deltaY) * .35;
    event.preventDefault();
    navigationBusy = true;
    itemMenu = null;
    const rect = event.currentTarget.getBoundingClientRect();
    if (!event.shiftKey && !horizontal) {
      const anchor = Math.min(1, Math.max(0, (event.clientX - rect.left) / rect.width));
      const delta = Math.max(-120, Math.min(120, event.deltaY));
      ({ from, to } = zoomWindow(from, to, Math.exp(delta * .0025), anchor));
    } else {
      const delta = horizontal ? event.deltaX : event.deltaY;
      ({ from, to } = shiftWindow(from, to, delta / Math.max(1, rect.width)));
    }
    finishWheelNavigation();
  }

  function navigateKey(event) {
    const key = event.key;
    if (!['ArrowLeft', 'ArrowRight', 'PageUp', 'PageDown', '+', '=', '-', '_', 'Home'].includes(key)) return;
    event.preventDefault();
    if (key === 'ArrowLeft') pan(-.1);
    else if (key === 'ArrowRight') pan(.1);
    else if (key === 'PageUp') pan(-.7);
    else if (key === 'PageDown') pan(.7);
    else if (key === '+' || key === '=') zoom(.5);
    else if (key === '-' || key === '_') zoom(2);
    else showAll();
  }

  function panStart(event) {
    if (event.button !== 0 || !axisWindow) return;
    event.preventDefault();
    navigationBusy = true;
    const rect = event.currentTarget.getBoundingClientRect();
    panning = { pointer: event.pointerId, startX: event.clientX, from, to, width: rect.width };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function showAll() {
    ({ from, to } = initialWindow(extent));
  }

  /** What a track is a reading of, for its hover: the name, then the question that
   *  filled it, so a lane of eleven events can be told from the twelve beside it. */
  function trackTitle(track) {
    const words = track.categories
      .map((category) => TIMELINE_CATEGORIES.find((entry) => entry.id === category)?.short ?? category)
      .join(' · ');
    const asked = track.query?.label?.trim();
    const held = holdsBackWorkingFiles(track) ? 'working files held back' : '';
    return [track.label, [words, asked || 'the whole case', held].filter(Boolean).join(' · ')].join('\n');
  }

  /** A span asked for by name. Absolute where a zoom step is relative: "Week" is the
   *  thing wanted, and pressing minus four times is counting. */
  function setSpan(span) {
    ({ from, to } = resizeWindow(from, to, span));
  }

  function expandTrack(id, expanded = true) {
    expandedTracks = { ...expandedTracks, [id]: expanded };
  }

  /** What a file lane holds, said where it is added. */
  const FILE_LANE_NOTES = { sources: 'your files, where dated', imagery: 'satellite · Compare · Detect' };

  function addPreset(preset) {
    const duplicate = copyTimelineTrack(preset, trackSpecs);
    const used = trackSpecs.some((track) => track.label.toLocaleLowerCase() === preset.label.toLocaleLowerCase());
    trackSpecs = [...trackSpecs, { ...duplicate, label: used ? duplicate.label : preset.label }];
    moreMenu = false;
  }

  function saveTrack(track) {
    if (trackEditor?.mode === 'edit') {
      trackSpecs = trackSpecs.map((entry) => entry.id === trackEditor.track.id ? { ...track, id: entry.id } : entry);
    } else {
      const created = copyTimelineTrack(track, trackSpecs);
      trackSpecs = [...trackSpecs, { ...created, label: track.label }];
    }
    trackEditor = null;
  }

  function duplicateTrack(id) {
    const index = trackSpecs.findIndex((track) => track.id === id);
    if (index < 0) return;
    const next = copyTimelineTrack(trackSpecs[index], trackSpecs);
    trackSpecs = [...trackSpecs.slice(0, index + 1), next, ...trackSpecs.slice(index + 1)];
  }

  function removeTrack(id) {
    if (trackSpecs.length === 1) return;
    trackSpecs = trackSpecs.filter((track) => track.id !== id);
    if (selectedTrackId === id) {
      selectedTrackId = null;
      selected = null;
    }
  }

  function setTrackCollapsed(id, collapsed) {
    trackSpecs = trackSpecs.map((track) => track.id === id ? { ...track, collapsed } : track);
  }

  function dropTrack(targetId) {
    const fromIndex = trackSpecs.findIndex((track) => track.id === draggedTrack);
    const toIndex = trackSpecs.findIndex((track) => track.id === targetId);
    trackSpecs = moveTimelineTrack(trackSpecs, fromIndex, toIndex);
    draggedTrack = null;
  }

  /**
   * The track an entry is being read in: the lane it was clicked in, or failing that
   * the first lane that holds it.
   *
   * Both lane acts need it, and they are reached from three places — the inspector,
   * the entry menu, and the list view, where nothing says which lane a row came from.
   */
  function trackHolding(item, trackId = null) {
    const id = trackId ?? trackSpecs.find((track) =>
      (baseTrackItems[track.id] ?? []).some((entry) => entry.id === item.id)
    )?.id ?? null;
    return trackSpecs.find((track) => track.id === id) ?? null;
  }

  function togglePinned(item = selected, track = selectedTrack) {
    if (!track || !item) return;
    const pinned = track.pinned.includes(item.id)
      ? track.pinned.filter((id) => id !== item.id)
      : [...track.pinned, item.id];
    trackSpecs = trackSpecs.map((entry) => entry.id === track.id ? { ...entry, pinned } : entry);
  }

  function hideFromTrack(item = selected, track = selectedTrack) {
    if (!track || !item) return;
    const hidden = [...new Set([...track.hidden, item.id])];
    trackSpecs = trackSpecs.map((entry) => entry.id === track.id
      ? { ...entry, hidden, pinned: entry.pinned.filter((id) => id !== item.id) }
      : entry
    );
    // What is no longer drawn cannot go on being the entry the panel is about, nor
    // the second half of a measurement.
    if (selected?.id === item.id) {
      selected = null;
      selectedTrackId = null;
    }
    if (against?.id === item.id) against = null;
  }

  function restoreHidden(id) {
    trackSpecs = trackSpecs.map((track) => track.id === id ? { ...track, hidden: [] } : track);
  }

  /**
   * A click selects; **Ctrl-click holds a second entry against the first**, and the
   * panel measures between them.
   *
   * The modifier rather than a mode, because measuring is something an analyst does
   * *while* reading one entry — a "compare" button would be a state to enter, leave
   * and forget you were in. Ctrl-clicking the held entry again lets it go.
   */
  function selectItem(picked, trackId = null, event = null) {
    // A file on the Media lane is its event: the panel reads the event, the file on top.
    const item = picked?.asFile ? pageItems.find((row) => row.id === picked.id) ?? picked : picked;
    if ((event?.ctrlKey || event?.metaKey) && selected && selected.id !== item.id) {
      against = against?.id === item.id ? null : item;
      return;
    }
    selected = item;
    against = null;
    selectedTrackId = trackHolding(item, trackId)?.id ?? null;
  }

  /**
   * What can be done with an entry, said where the pointer is.
   *
   * The inspector already names these four acts, and every one of them cost a
   * selection first: reading a lane meant clicking an entry, losing the entry the
   * panel was on and any pair being measured with it. The menu asks nothing of the
   * selection — right-clicking an entry is a question about it, not a choice of it.
   */
  function openItemMenu(event, item, trackId = null) {
    // On macOS this same press is the Ctrl-click that holds a second entry against
    // the first. One press, one act.
    if (event.ctrlKey && event.button === 0) return;
    event.preventDefault();
    event.stopPropagation();
    tooltip = null;
    itemMenu = {
      item,
      track: trackHolding(item, trackId),
      x: Math.min(window.innerWidth - 206, event.clientX),
      y: Math.min(window.innerHeight - 186, event.clientY),
    };
  }

  /**
   * Run a menu item against the entry the menu is about, then close it.
   *
   * The entry is read *before* the menu is cleared: closing it first destroys what
   * the markup read the entry from, and the act then runs on nothing.
   */
  function fromItemMenu(act) {
    const held = itemMenu;
    itemMenu = null;
    if (held) act(held.item, held.track);
  }

  async function toggleFullscreen() {
    if (!toolElement || typeof document === 'undefined') return;
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await toolElement.requestFullscreen();
    } catch {
      toast('Full screen is not available', 'danger');
    }
  }

  function openBucket(bucket) {
    const range = bucketWindow(bucket);
    if (range) ({ from, to } = range);
  }

  function openEditor(item = null, when = '', options = {}) {
    if (snapshotReading) return;
    editor = { item, when, ...options };
  }

  function addMediaCorrection() {
    if (!inspectorChain?.entity) return;
    openEditor(null, selected?.raw ?? '', {
      subject: inspectorChain.entity,
      statement: 'This media was captured',
      role: 'observed',
    });
  }

  async function editorSaved(saved) {
    editor = null;
    pendingSelection = saved.temporal ? { id: saved.temporal.id, fallback: saved.temporal } : null;
    await reloadCase();
  }

  let drawing = $state(null);
  function drawStart(event, trackId) {
    const track = trackSpecs.find((entry) => entry.id === trackId);
    if (
      snapshotReading || !track?.categories.includes('statement') || drawsFiles(track) ||
      event.button !== 0 || event.target.closest('button')
    ) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = (event.clientX - rect.left) / rect.width;
    drawing = { pointer: event.pointerId, trackId, start: ratio, end: ratio, rect };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  /** A date offered from the axis goes to the entry line, which is where the rest
   *  of the entry is written. */
  function offerDate(when) {
    if (snapshotReading) return;
    entryLine?.offer(when);
  }

  function createFromKeyboard() {
    offerDate(draftWhen(from, to, .5, .5));
  }

  /**
   * Where a line just added went, said when it is not where the analyst is looking:
   * a reading with no Events track, a date outside the window, or no date at all.
   */
  function lineAdded(saved, { undo }) {
    const row = saved.temporal;
    pendingSelection = row ? { id: row.id, fallback: row } : null;
    const statements = trackSpecs.some((track) => track.categories.includes('statement'));
    if (!statements) {
      toast('Added · not in the tracks shown', 'ok', 8000, {
        label: 'Show',
        onClick: () => {
          const events = defaultTimelineTracks()[0];
          trackSpecs = [...trackSpecs, { ...copyTimelineTrack(events, trackSpecs), label: events.label }];
        },
      });
      return;
    }
    if (row && !row.earliest) {
      toast('Added · in Undated', 'ok', 8000, { label: 'Show', onClick: () => { undatedOpen = true; undatedElement?.scrollIntoView?.({ block: 'nearest' }); } });
      return;
    }
    const start = Date.parse(row?.earliest ?? '');
    const end = Date.parse(row?.latest ?? row?.earliest ?? '');
    if (axisWindow && Number.isFinite(start) && (start >= axisWindow.end || end < axisWindow.start)) {
      toast('Added · outside this window', 'ok', 8000, {
        label: 'Go there',
        onClick: () => {
          const half = axisWindow.span / 2;
          const middle = (start + Math.max(start, end)) / 2;
          from = isoInstant(middle - half);
          to = isoInstant(middle + half);
        },
      });
      return;
    }
    toast('Added', 'ok', 8000, { label: 'Undo', onClick: undo });
  }

  /** The instants the minimap spans — the bars', so a drag lands where it looks. */
  function overviewExtent() {
    return densityScale(overview, extent);
  }

  function applyOverviewWindow(left, right) {
    const full = overviewExtent();
    if (!full) return;
    const low = Math.max(0, Math.min(.999, left));
    const high = Math.min(1, Math.max(low + Math.max(.002, 2_000 / full.span), right));
    from = isoInstant(full.first + full.span * low);
    to = isoInstant(full.first + full.span * high);
  }

  function beginOverview(event, mode) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();
    const rect = event.currentTarget.closest('.density-bars').getBoundingClientRect();
    overviewGesture = {
      pointer: event.pointerId, mode, startX: event.clientX, rect,
      left: overviewWindow.left / 100, right: (overviewWindow.left + overviewWindow.width) / 100,
      moved: false,
    };
    navigationBusy = true;
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function overviewRecenter(event) {
    if (event.target.closest('.overview-window') || !axisWindow) return;
    const rect = event.currentTarget.getBoundingClientRect();
    const center = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
    const width = overviewWindow.width / 100;
    applyOverviewWindow(center - width / 2, center + width / 2);
  }

  function overviewKey(event, mode) {
    if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    const delta = event.key === 'ArrowLeft' ? -.02 : .02;
    const left = overviewWindow.left / 100;
    const right = (overviewWindow.left + overviewWindow.width) / 100;
    if (mode === 'move') applyOverviewWindow(left + delta, right + delta);
    else if (mode === 'start') applyOverviewWindow(left + delta, right);
    else applyOverviewWindow(left, right + delta);
  }

  function pointerMove(event) {
    if (overviewGesture?.pointer === event.pointerId) {
      const gesture = overviewGesture;
      const delta = (event.clientX - gesture.startX) / Math.max(1, gesture.rect.width);
      gesture.moved ||= Math.abs(event.clientX - gesture.startX) > 2;
      if (gesture.mode === 'move') {
        const width = gesture.right - gesture.left;
        const left = Math.max(0, Math.min(1 - width, gesture.left + delta));
        applyOverviewWindow(left, left + width);
      } else if (gesture.mode === 'start') applyOverviewWindow(gesture.left + delta, gesture.right);
      else applyOverviewWindow(gesture.left, gesture.right + delta);
      return;
    }
    if (panning?.pointer === event.pointerId) {
      const fraction = -(event.clientX - panning.startX) / Math.max(1, panning.width);
      ({ from, to } = shiftWindow(panning.from, panning.to, fraction));
      return;
    }
    if (drawing?.pointer === event.pointerId) {
      drawing.end = Math.min(1, Math.max(0, (event.clientX - drawing.rect.left) / drawing.rect.width));
      return;
    }
    if (moving?.pointer === event.pointerId) moving.currentX = event.clientX;
  }

  function pointerUp(event) {
    if (overviewGesture?.pointer === event.pointerId) {
      overviewGesture = null;
      navigationBusy = false;
      return;
    }
    if (panning?.pointer === event.pointerId) {
      panning = null;
      navigationBusy = false;
      return;
    }
    if (drawing?.pointer === event.pointerId) {
      const draft = drawing;
      drawing = null;
      offerDate(draftWhen(from, to, draft.start, draft.end));
      return;
    }
    if (!moving || moving.pointer !== event.pointerId) return;
    const edit = moving;
    moving = null;
    const ratio = Math.min(1, Math.max(0, (event.clientX - edit.rect.left) / edit.rect.width));
    let raw = null;
    if (edit.mode === 'move') {
      const delta = ((event.clientX - edit.startX) / edit.rect.width) * axisWindow.span;
      raw = moveTemporalRaw(edit.item, delta);
    } else {
      const value = edit.item.raw.includes('T')
        ? timeAtRatio(from, to, ratio)
        : dateAtRatio(from, to, ratio, edit.item.tz);
      raw = resizeTemporalRaw(edit.item, edit.mode, value);
    }
    if (raw && raw !== edit.item.raw) pendingEdit = { item: edit.item, raw };
  }

  let moving = $state(null);
  let pendingEdit = $state(null);
  let directSaving = $state(false);
  function beginMove(event, item, mode = 'move') {
    // The right button asks what can be done with the entry. Without this, opening
    // that menu on the selected entry also armed a drag of its date.
    if (snapshotReading || event.button !== 0) return;
    event.stopPropagation();
    const rect = event.currentTarget.closest('.track-canvas').getBoundingClientRect();
    moving = { pointer: event.pointerId, item, mode, startX: event.clientX, currentX: event.clientX, rect };
    event.currentTarget.setPointerCapture(event.pointerId);
  }

  function keyboardEdit(event, item, mode) {
    if (snapshotReading) return;
    if (!['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const raw = nudgeTemporalRaw(item, mode, event.key === 'ArrowLeft' ? -1 : 1);
    if (raw && raw !== item.raw) pendingEdit = { item, raw };
  }

  /** A date being changed from the inspector, until it is saved or given up. `picked`
   *  is a clock chosen here, `undefined` while the entry keeps its own. */
  let dateEditing = $state(null); // { id, value, picked }
  const dateSettled = $derived(
    dateEditing
      ? settleClock(dateEditing.value, {
        picked: dateEditing.picked,
        stated: selected?.tz ?? null,
        // an entry on no known clock stays on none until one is picked
        fallback: clockOf(selected?.raw, selected?.tz).zone,
      })
      : null
  );
  const dateEditReady = $derived(
    Boolean(dateEditing?.value) &&
      formatTemporalValue(dateEditing.value).valid &&
      (dateSettled.raw !== (selected?.raw ?? '') || dateSettled.zone !== (selected?.tz ?? null))
  );
  function startDateEdit() {
    if (!selected || snapshotReading) return;
    dateEditing = { id: selected.id, value: selected.raw ?? '', picked: undefined };
  }
  // Through the same old → new confirmation a drag on the axis asks.
  function saveDateEdit() {
    if (!dateEditReady) return;
    pendingEdit = { item: selected, raw: dateSettled.raw, zone: dateSettled.zone };
  }
  $effect(() => {
    const id = selected?.id ?? null;
    untrack(() => {
      if (dateEditing && dateEditing.id !== id) dateEditing = null;
    });
  });

  async function confirmDirectEdit() {
    if (!pendingEdit || directSaving) return;
    directSaving = true;
    try {
      await api.patch(
        `/api/cases/${caseState.current.id}/timeline/claims/${pendingEdit.item.owner_id}`,
        {
          when: pendingEdit.raw,
          // a drag moves the date on the clock it has; the inspector can change the clock
          ...(pendingEdit.zone !== undefined ? { when_zone: pendingEdit.zone } : {}),
        }
      );
      pendingEdit = null;
      dateEditing = null;
      await reloadCase();
      toast('Date updated', 'ok', 1600);
    } catch (error) {
      toast(error.message, 'danger');
    } finally {
      directSaving = false;
    }
  }

  /** What the picked entry is, in the words the tracks use. */
  const HEADINGS = { statement: 'Event', media: 'File date', case_activity: 'Case activity' };

  function categoryName(item) {
    return TIMELINE_CATEGORIES.find((entry) => entry.id === item.category)?.label ?? item.category;
  }

  function unplacedReason(item) {
    if (item.parse_error) return item.parse_error;
    if (item.zone === 'local') return 'Timezone needed';
    return 'Needs review';
  }

  function showItemTooltip(event, item) {
    const reading = formatTemporalValue(item.raw ?? '', item.tz, item.time_role);
    tooltip = {
      x: Math.min(window.innerWidth - 286, event.clientX + 12),
      y: Math.min(window.innerHeight - 132, event.clientY + 12),
      title: item.label,
      date: reading.label,
      // a file on the Media lane says which event dated it
      detail: item.asFile ? item.statement : [categoryName(item), item.time_role, item.confidence].filter(Boolean).join(' · '),
      sentence: item.asFile === true,
    };
  }

  function showFocusedTooltip(event, item) {
    const rect = event.currentTarget.getBoundingClientRect();
    showItemTooltip({ clientX: rect.right, clientY: rect.top }, item);
  }

  /**
   * A line from the entry up to the ruler, and on the ruler the date as it was written.
   *
   * A mark is exactly where its date is, and this is what lets that be read without
   * counting ticks: an instant gets one line, a reduced date or a period one at each
   * end of what it covers.
   */
  let guide = $state(null);
  function showGuide(element, item) {
    const card = axisCardElement?.getBoundingClientRect();
    const ruler = plotElement?.getBoundingClientRect();
    if (!card || !ruler || !element) return;
    const mark = element.getBoundingClientRect();
    const middle = mark.left + mark.width / 2;
    const lines = item.mark === 'point' ? [middle] : [mark.left, mark.right];
    // The card scrolls under its sticky ruler, and the guide is drawn in what scrolls.
    const down = axisCardElement.scrollTop;
    const across = axisCardElement.scrollLeft;
    guide = {
      id: item.id,
      lines: lines.map((x) => x - card.left + across),
      top: ruler.bottom - card.top + down,
      height: Math.max(0, mark.top + mark.height / 2 - ruler.bottom),
      at: Math.min(Math.max(middle, ruler.left + 90), ruler.right - 90) - card.left + across,
      label: formatTemporalValue(item.raw ?? '', item.tz, item.time_role).label,
    };
  }

  function leaveMark(item) {
    tooltip = null;
    if (guide?.id === item.id) guide = null;
    if (hovered === item.id) hovered = null;
  }

  function enterMark(event, item) {
    hovered = item.id;
    showGuide(event.currentTarget, item);
  }

  /** The row of an entry, found by its id rather than by a selector built from it. */
  function rowOf(id) {
    return [...(listPane?.querySelectorAll('[data-row]') ?? [])].find((row) => row.dataset.row === id);
  }

  function markOf(id) {
    return [...(axisCardElement?.querySelectorAll('[data-mark]') ?? [])].find((mark) => mark.dataset.mark === id);
  }

  /** A mark picked on the axis brings its row into the list, without moving the axis. */
  async function revealRow(id) {
    await tick();
    rowOf(id)?.scrollIntoView({ block: 'nearest' });
  }

  function hoverRow(item) {
    hovered = item.id;
    const laid = tracks.flatMap((track) => track.layout.items).find((entry) => entry.id === item.id);
    const mark = laid ? markOf(item.id) : null;
    if (mark) showGuide(mark, laid);
  }

  function leaveRow(item) {
    if (hovered === item.id) hovered = null;
    if (guide?.id === item.id) guide = null;
  }

  function rowKey(event, item) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      selectItem(item, null, event);
      return;
    }
    if (!['ArrowDown', 'ArrowUp'].includes(event.key)) return;
    event.preventDefault();
    const rows = [...(listPane?.querySelectorAll('[data-row]') ?? [])];
    const index = rows.indexOf(event.currentTarget);
    rows[index + (event.key === 'ArrowDown' ? 1 : -1)]?.focus();
  }

  const names = (entries) => (entries ?? []).map((entry) => entry.label || entry.id).join(', ');

  /**
   * What a row still waits for, said as words beside it rather than as a colour.
   *
   * Only a Claim is asked for a source and an assessment: a proof is its own source,
   * and a file's date is not an assessment anybody made.
   */
  function rowFlags(item) {
    const flags = [];
    if (item.status === 'suggested') flags.push({ id: 'suggested', label: 'suggested' });
    if (item.confidence) flags.push({ id: item.confidence === 'refuted' ? 'refuted' : 'assessed', label: item.confidence });
    if (item.kind === 'claim') {
      if (!item.source_entities?.length && !item.sources?.length) flags.push({ id: 'unsourced', label: 'no source' });
      if (!item.confidence) flags.push({ id: 'unassessed', label: 'not assessed' });
    }
    return flags;
  }

  function splitStart(event) {
    if (event.button !== 0) return;
    event.preventDefault();
    splitting = {
      pointer: event.pointerId,
      top: axisCardElement?.getBoundingClientRect().top ?? 0,
      room: Math.max(1, chronologyHeight - overviewRoom - 70),
    };
    event.currentTarget.setPointerCapture?.(event.pointerId);
  }

  function splitMove(event) {
    if (splitting?.pointer !== event.pointerId) return;
    axisShare = Math.min(.85, Math.max(.15, (event.clientY - splitting.top) / splitting.room));
  }

  function splitEnd(event) {
    if (splitting?.pointer === event.pointerId) splitting = null;
  }

  function splitKey(event) {
    const step = { ArrowUp: -.05, ArrowDown: .05 }[event.key];
    if (step === undefined && !['Home', 'End'].includes(event.key)) return;
    event.preventDefault();
    if (event.key === 'Home') axisShare = .15;
    else if (event.key === 'End') axisShare = .85;
    else axisShare = Math.min(.85, Math.max(.15, axisShare + step));
  }

  function setViewMode(mode) {
    viewMode = mode;
    axisShare = SHARES[mode];
  }

  /** What the empty axis counted, put on it: the working files let back onto the
   *  Media track that held them, or a Media track that holds every file. */
  function showFileDates() {
    trackSpecs = workingFilesHeld
      ? trackSpecs.map((track) => (track.id === mediaTracks[0].id ? withWorkingFiles(track) : track))
      : [...trackSpecs, mediaTrack(trackSpecs, { collectedOnly: false })];
  }

  /** Every entry of the window, read whole. A frozen reading is what it froze and asks nothing of the case. */
  async function readWindow(caseId) {
    return snapshotReading
      ? { items: windowItems, truncated: false }
      : readChronology((url) => api.get(url), { caseId, tracks: trackSpecs, from, to, entityId: entityFilter?.id });
  }

  /** The lines quoted above a copied table: the case, the view, the tracks, the window and when. */
  function windowSaid() {
    return provenance({
      caseName: caseState.current?.name ?? '',
      sheet: timelineViews.activeView?.name || 'Timeline',
      filter: [trackSpecs.map((track) => track.label).join(', '), windowWords(from, to, zone), zoneWord]
        .filter(Boolean).join(' · '),
      at: new Date().toISOString(),
    });
  }

  /**
   * The window as a table in the pinned note: the same table Copy writes, its subjects,
   * places and sources cited so a source is numbered in the PDF, cut at a size a
   * report reads, with a line saying so.
   */
  const windowOffer = {
    id: 'table',
    label: 'This window',
    hint: 'The window’s entries as a table, sources cited',
    icon: 'table',
    put: async () => {
      const caseId = caseState.current?.id;
      if (!caseId) throw new Error('No case is open');
      const read = await readWindow(caseId);
      const rows = chronologyRows(read.items);
      if (!rows.length) throw new Error('No dated entry in this window');
      return { text: chronologyNoteTable(rows, windowSaid(), { truncated: read.truncated }) };
    },
  };
  /**
   * The axis as a picture for the pinned note: its plate filed as a PNG, with the snapshot
   * that freezes the reading (the one already open, when a snapshot is). The same reading
   * filed before is cited again.
   */
  async function keepTimelineFigure({ signal } = {}) {
    const caseId = caseState.current?.id;
    const plate = capturePlate();
    if (!caseId || !plate) throw new Error('There is nothing on the axis to freeze yet');
    const open = timelineViews.activeView;
    const frozen = open?.mode === 'snapshot' ? open : null;
    const name = frozen?.name ?? readingName('Timeline', windowWords(from, to, zone));
    const { entity, fresh } = await fileReading({
      caseId, surface: 'timeline', name, spec: captureAnalysisView(), plate, viewId: frozen?.id, signal,
    });
    await reloadCase();
    return { entity, label: name, fresh, width: plate.width, height: plate.height };
  }
  const figureOffer = readingOffer({
    label: 'This window as a picture',
    hint: 'A picture of the axis, frozen as a snapshot you can reopen',
    keep: keepTimelineFigure,
  });
  offerPuts('timeline', () => [...(windowItems.length ? [windowOffer] : []), ...(axisWindow ? [figureOffer] : [])]);
  $effect(() => () => withdrawNote('timeline'));

  /**
   * The window's chronology on the clipboard, as a table for a report or a block for a
   * spreadsheet. A frozen reading copies what it froze and asks nothing of the case.
   */
  async function copyChronology(kind) {
    copyMenu = false;
    const caseId = caseState.current?.id;
    if (!caseId || copying) return;
    copying = true;
    try {
      const read = await readWindow(caseId);
      const rows = chronologyRows(read.items);
      const text = kind === 'markdown' ? chronologyMarkdown(rows, windowSaid()) : chronologyBlock(rows);
      await navigator.clipboard.writeText(text);
      const count = `${rows.length} ${rows.length === 1 ? 'entry' : 'entries'}`;
      toast(read.truncated ? `The first ${count} copied` : `${count} copied`, 'ok', 1800);
    } catch (error) {
      toast(error?.message || 'Copying failed.', 'danger');
    } finally {
      copying = false;
    }
  }

  /**
   * The keys a mark answers to itself. Enter and Space are its own click, so they stop
   * here rather than reaching the canvas, where they would start a new claim. Alt with
   * an arrow walks to the entry before or after it on the same track; every other key
   * goes on to the canvas, which pans and zooms as it always has.
   */
  function markKey(event, track, item) {
    if (event.key === 'Enter' || event.key === ' ') {
      event.stopPropagation();
      return;
    }
    if (!event.altKey || !['ArrowLeft', 'ArrowRight'].includes(event.key)) return;
    event.preventDefault();
    event.stopPropagation();
    const order = [...track.layout.items].sort((a, b) =>
      String(a.earliest).localeCompare(String(b.earliest)) || String(a.id).localeCompare(String(b.id)));
    const index = order.findIndex((entry) => entry.id === item.id);
    const next = order[index + (event.key === 'ArrowLeft' ? -1 : 1)];
    if (!next) return;
    const canvas = event.currentTarget.closest('.track-canvas');
    const target = [...(canvas?.querySelectorAll('[data-mark]') ?? [])]
      .find((element) => element.dataset.mark === next.id);
    target?.focus();
  }

  function showBucketTooltip(event, bucket) {
    const parts = TIMELINE_CATEGORIES
      .map((category) => bucket.categories?.[category.id] ? `${category.short} ${bucket.categories[category.id]}` : '')
      .filter(Boolean)
      .join(' · ');
    tooltip = {
      x: Math.min(window.innerWidth - 286, event.clientX + 12),
      y: Math.min(window.innerHeight - 110, event.clientY + 12),
      title: bucket.start,
      date: `${bucket.count} ${bucket.count === 1 ? 'entry' : 'entries'}`,
      detail: parts,
    };
  }

</script>

<svelte:window
  onpointermove={pointerMove}
  onpointerup={pointerUp}
  onkeydown={(event) => {
    if (event.key !== 'Escape') return;
    if (itemMenu) itemMenu = null;
    else if (moreMenu) moreMenu = false;
    else if (rangeMenu) rangeMenu = false;
  }}
/>

<div class="timeline-tool" class:fullscreen bind:this={toolElement}>
  <!-- One bar: the period, the clock it is read on, and which half gets the room. The
       rest (tracks, grouping, the period handed to another tool, the legend, full
       screen) is asked for rarely and waits under `⋯`. There used to be three rows of
       controls, a title repeating the tab, and a line of mouse hints, and the first
       entry started halfway down the screen. Adding is the line under the axis, which
       the topbar's Add event also goes to, so the bar has no Add of its own. -->
  <header class="timeline-bar">
    {#if entityFilter}
      <button class="scope-chip" disabled={snapshotReading} title="Clear entity filter" onclick={() => { entityFilter = null; from = ''; to = ''; }}>
        <Icon name="crosshair" size={11} /><span>{entityFilter.label}</span><Icon name="x" size={10} />
      </button>
    {/if}

    <!-- The window, read rather than spelled out in controls. The boundaries are typed
         rarely and checked constantly, so the reading is what stays out and the rest
         opens under it. Panning keeps its arrows: stepping through a chronology is the
         frequent move. -->
    <div class="range" bind:this={rangeElement} data-guide="timeline.range">
      <button class="range-step" title="Earlier" aria-label="Earlier" onclick={() => pan(-.7)} disabled={!axisWindow}>
        <Icon name="chevronLeft" size={15} />
      </button>
      <!-- The exact boundaries on hover: the corner of the ruler spelled them in ISO
           beside the words already here. -->
      <button class="range-face" aria-expanded={rangeMenu} title={`${windowInputValue(from, zone).replace('T', ' ')} to ${windowInputValue(to, zone).replace('T', ' ')} · Scroll to zoom, Shift-scroll to pan`} onclick={() => (rangeMenu = !rangeMenu)}>
        {windowWords(from, to, zone)}
      </button>
      <button class="range-step" title="Later" aria-label="Later" onclick={() => pan(.7)} disabled={!axisWindow}>
        <Icon name="chevronRight" size={15} />
      </button>
      {#if rangeMenu}
        <div class="range-menu">
          <label>
            From
            <input class="input input-sm mono" type="datetime-local" step="1" value={windowInputValue(from, zone)} onchange={(event) => setBoundary('from', event.currentTarget.value)} />
          </label>
          <label>
            To
            <input class="input input-sm mono" type="datetime-local" step="1" value={windowInputValue(to, zone)} onchange={(event) => setBoundary('to', event.currentTarget.value)} />
          </label>
          <div class="range-spans" role="group" aria-label="Window span">
            {#each WINDOW_SPANS as span (span.label)}
              <button onclick={() => setSpan(span.ms)} disabled={!axisWindow}>{span.label}</button>
            {/each}
            <button onclick={() => { showAll(); rangeMenu = false; }} disabled={!extent?.from}>All</button>
          </div>
        </div>
      {/if}
    </div>

    <!-- Which clock the axis is read on. Presentation only: the case stores UTC, the
         queries ask in UTC, and this moves the ticks and their words. It opens on the
         zone of the case's places. A saved point also brings its daylight with it,
         since a band of day and night needs coordinates. -->
    <ZonePicker
      bind:choice={zoneChoice}
      {places}
      home={caseClock}
      at={axisWindow?.start ?? 0}
      resolved={zone}
      disabled={snapshotReading}
      onpick={(value) => rememberClock(caseState.current?.id, value)}
    />

    <div class="view-switch" aria-label="Timeline display">
      <button class:active={viewMode === 'plot'} aria-pressed={viewMode === 'plot'} title="Give the axis more room" onclick={() => setViewMode('plot')}>Plot</button>
      <button class:active={viewMode === 'list'} aria-pressed={viewMode === 'list'} title="Give the list more room" onclick={() => setViewMode('list')}>List</button>
    </div>
    {#if snapshotReading}<em class="frozen">Frozen view</em>{/if}

    <div class="bar-end">
      <AnalysisViews
        surface="timeline"
        capture={captureAnalysisView}
        onopen={openAnalysisView}
        onleave={leaveAnalysisReading}
      />
      <PlateExport surface="timeline" plate={capturePlate} figure={figureOffer} disabled={!caseState.current} />
      {#if fullscreen}<button class="btn btn-sm" onclick={toggleFullscreen}>Exit full screen</button>{/if}
      <div class="more" bind:this={moreElement}>
        <button class="btn btn-sm more-btn" aria-expanded={moreMenu} aria-label="More" title="Tracks, grouping, legend, full screen" onclick={() => (moreMenu = !moreMenu)}>
          <Icon name="sliders" size={14} /><span>View</span><Icon name="chevronDown" size={11} />
        </button>
        {#if moreMenu}
          <div class="more-menu">
            <section aria-label="Add a track">
              <strong>Add a track</strong>
              {#each trackPresets(entityTypes()) as preset (preset.id)}
                <button disabled={snapshotReading || trackSpecs.length >= 20} onclick={() => addPreset(preset)}><span>{preset.label}</span><small>{FILE_LANE_NOTES[preset.query.as_files] ?? preset.categories.map((category) => category === 'case_activity' ? 'activity' : category).join(' · ')}</small></button>
              {/each}
              <button class="custom" disabled={snapshotReading || trackSpecs.length >= 20} onclick={() => { trackEditor = { mode: 'new' }; moreMenu = false; }}>
                <span>Custom</span><small>Build with Search+</small>
              </button>
            </section>
            <label class="more-row">Group by
              <select class="input input-sm" bind:value={groupBy} disabled={snapshotReading}>
                <option value="none">None</option>
                <option value="subject">Subject</option>
                <option value="type">Type</option>
                <option value="place">Place</option>
                <option value="source">Evidence</option>
                <option value="role">Time role</option>
              </select>
            </label>
            <!-- The same period asked of another tool. -->
            <div class="more-row range-handoffs" role="group" aria-label="Open range">
              <span>Open this period in</span>
              <div>
                <button onclick={() => { moreMenu = false; openRangeIn('board'); }} disabled={!axisWindow}>Board</button>
                <button onclick={() => { moreMenu = false; openRangeIn('graph'); }} disabled={!axisWindow}>Graph</button>
                <button onclick={() => { moreMenu = false; openRangeIn('satellite'); }} disabled={!axisWindow}>Map</button>
              </div>
            </div>
            <details class="legend">
              <summary>Legend</summary>
              <div class="legend-card">
                <strong>Shape</strong>
                <span><i class="sample shape-point"></i>Instant</span>
                <span><i class="sample shape-bracket"></i>Reduced date, across what it covers</span>
                <span><i class="sample shape-window"></i>Happened once, somewhere between two dates</span>
                <span><i class="sample shape-bar"></i>Period</span>
                <strong>Date quality</strong>
                <span><i class="sample approximate"></i>Approximate date</span>
                <span><i class="sample uncertain"></i>Uncertain date</span>
                <strong>Status</strong>
                <span><i class="sample suggested"></i>Suggested status</span>
                <span><i class="sample refuted"></i>Refuted confidence</span>
                <p>Confidence and date quality are independent.</p>
              </div>
            </details>
            {#if !fullscreen}<button class="more-act" onclick={() => { moreMenu = false; void toggleFullscreen(); }}>Full screen</button>{/if}
          </div>
        {/if}
      </div>
    </div>
  </header>

  <div class="timeline-grid" class:inspecting={Boolean(selected)}>
    <main class="chronology" class:blank={!caseState.current || (!extent?.from && !loading)} bind:clientHeight={chronologyHeight}>
      <!-- The entry line, under the axis. None in a snapshot, which takes no writes. -->
      {#snippet line()}
        {#if caseState.current && !snapshotReading}
          <section class="entry-host" aria-label="Add an event" data-guide="timeline.entry">
            {#key `${caseState.current.id}:${lineEntity?.id ?? ''}`}
              <EntryLine
                bind:this={entryLine}
                caseId={caseState.current.id}
                entity={lineEntity}
                draftKey={`timeline:${lineEntity?.id ?? ''}`}
                announce={false}
                onsaved={lineAdded}
              />
            {/key}
          </section>
        {/if}
      {/snippet}
      <!-- What still waits for a date, under the list or under an empty axis alike. -->
      {#snippet holdings()}
        {#if unplaced.length || unplacedTotal}
          <details class="holding-card" open>
            <summary><span><Icon name="alert" size={14} />Not on UTC axis</span><strong>{unplacedTotal}</strong></summary>
            <p class="holding-note">Add a timezone or correct the value to place these entries.</p>
            <div class="holding-list">
              {#each unplaced as item (item.id)}
                <button onclick={() => selectItem(item)} oncontextmenu={(event) => openItemMenu(event, item)}>
                  <span class={`category-dot ${item.category}`}></span>
                  <span><strong>{item.label}</strong><small><span class="mono">{item.raw}</span> · {unplacedReason(item)}</small></span>
                  {#if item.category === 'statement'}<Icon name="edit" size={12} />{/if}
                </button>
              {/each}
              {#if unplacedTotal > unplaced.length}<p>Load more to see the remaining entries.</p>{/if}
            </div>
          </details>
        {/if}

        {#if undated.length || undatedTotal}
          <details class="holding-card undated-card" bind:open={undatedOpen} bind:this={undatedElement}>
            <summary><span><Icon name="clock" size={14} />Undated</span><strong>{undatedTotal}</strong></summary>
            <div class="holding-list">
              {#each undated as item (item.id)}
                <button onclick={() => selectItem(item)} oncontextmenu={(event) => openItemMenu(event, item)}>
                  <span class={`category-dot ${item.category}`}></span>
                  <span><strong>{item.label}</strong><small>{item.parse_error || categoryName(item)}</small></span>
                  {#if item.category === 'statement'}<Icon name="edit" size={12} />{/if}
                </button>
              {/each}
              {#if undatedTotal > undated.length}<p>Load more to see the remaining undated entries.</p>{/if}
            </div>
          </details>
        {/if}
      {/snippet}
      {#if !caseState.current}
        <NoCase icon="clock" what="build its timeline" />
      {:else if !extent?.from && !loading}
        <div class="blank-state">
          <Icon name="clock" size={24} />
          <h2>Nothing dated yet</h2>
          <p>Date what happened on the line below, or give a proof its date.</p>
          {#if fileDates}
            <p class="blank-files">{fileDates} {fileDates === 1 ? 'date' : 'dates'} read from {workingFilesHeld ? 'working files' : 'files'} · <button class="text-button" onclick={showFileDates}>Show them</button></p>
          {/if}
          <div class="blank-line">{@render line()}</div>
        </div>
        {@render holdings()}
      {:else}
          <section class="axis-card" aria-label="Timeline axis" data-guide="timeline.axis" bind:this={axisCardElement} style:max-height={`${axisMax}px`}>
            <div class="axis-row">
              <!-- Which clock the ruler is in, in words. The window's two boundaries in
                   ISO sat here too, a second spelling of what the bar already says. -->
              <div class="axis-label">
                <span>{zoneWord}</span>
                {#if zone !== UTC}<small>{zoneWords(zone).place} time</small>{/if}
              </div>
              <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
              <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
              <div
                class="axis-ruler"
                class:panning={Boolean(panning)}
                bind:this={plotElement}
                role="application"
                tabindex="0"
                aria-label="Timeline ruler"
                onpointerdown={panStart}
                onwheel={navigateWheel}
                onkeydown={navigateKey}
              >
                <div class="axis-bands">
                  {#each bandNames as band (band.left)}
                    <span style:left={`${band.left}%`} style:width={`${band.width}%`}>{band.label}</span>
                  {/each}
                </div>
                {#each minorTicks as tick (tick.at)}<span class="axis-minor" style:left={`${tick.left}%`}></span>{/each}
                {#each tickNames as tick (tick.at)}
                  <div class="axis-tick" class:end={tick.left > 94} style:left={`${tick.left}%`}>{#if tick.label}<span>{tick.label}</span>{/if}</div>
                {/each}
                {#if nowLeft !== null}<span class="now-line" style:left={`${nowLeft}%`}><small>Now</small></span>{/if}
                <!-- Day and night at the chosen point, on the same scale as the
                     entries above it: a stamp of 19:40 is argued against the light,
                     and the ribbon is where that argument becomes visible. Night is
                     the strip itself, twilight and day are laid over it. -->
                {#if sunPlace}
                  <div class="daylight" aria-hidden="true">
                    {#each twilightBands as band (band.key)}
                      <span class="twilight" style:left={`${band.left}%`} style:width={`${band.width}%`}></span>
                    {/each}
                    {#each daylightBands as band (band.key)}
                      <span class="day" style:left={`${band.left}%`} style:width={`${band.width}%`}></span>
                    {/each}
                  </div>
                {/if}
              </div>
            </div>
            {#if sunPlace}
              <!-- What the ribbon is of, said next to it: a band of day and night
                   nobody can attribute to a point is decoration. -->
              <p class="daylight-note">
                Daylight at {sunPlace.label}{#if daylight?.zone?.name}, {zoneWord}{/if}.
                {#if daylightLoading}
                  Reading…
                {:else if daylight?.truncated}
                  Zoom in past a month to draw it.
                {:else if !daylightBands.length && !twilightBands.length}
                  Dark for the whole window.
                {/if}
              </p>
            {/if}

            <div class="axis-tracks" role="list">
            {#each tracks as track (track.id)}
              {@const baseId = track.parentId ?? track.id}
              <!-- A file lane holds events tied to a file, so a click on it has no file
                   to tie a new one to: a file is dated from its proof or an event about it. -->
              {@const canCreate = track.categories.includes('statement') && !drawsFiles(track) && !snapshotReading}
              {@const shown = track.layout.items.length + track.layout.clusters.reduce((sum, cluster) => sum + cluster.count, 0)}
              <div
                class="track-row"
                class:folded={track.collapsed}
                role="listitem"
                style:--track-tint={trackTint(track.color)}
                style:min-height={track.collapsed ? '42px' : `${Math.max(46, track.layout.height)}px`}
                ondragover={(event) => { if (groupBy === 'none' && !snapshotReading) event.preventDefault(); }}
                ondrop={() => dropTrack(baseId)}
              >
                <div class="track-label" class:movable={groupBy === 'none' && !snapshotReading}>
                  {#if groupBy === 'none' && !snapshotReading}
                    <button
                      class="drag-track"
                      aria-label={`Move ${track.label} track`}
                      title="Drag or press Alt-arrow to reorder"
                      draggable="true"
                      ondragstart={() => (draggedTrack = baseId)}
                      onkeydown={(event) => {
                        if (!event.altKey || !['ArrowUp', 'ArrowDown'].includes(event.key)) return;
                        event.preventDefault();
                        const index = trackSpecs.findIndex((entry) => entry.id === baseId);
                        const next = event.key === 'ArrowUp' ? index - 1 : index + 1;
                        trackSpecs = moveTimelineTrack(trackSpecs, index, next);
                      }}
                    ><Icon name="grip" size={11} /></button>
                  {/if}
                  <button class="fold-track" aria-label={`${track.collapsed ? 'Expand' : 'Fold'} ${track.label}`} title={`${track.collapsed ? 'Expand' : 'Fold'} ${track.label}`} disabled={snapshotReading} onclick={() => setTrackCollapsed(baseId, !track.collapsed)}>
                    <Icon name={track.collapsed ? 'chevronRight' : 'chevronDown'} size={11} />
                  </button>
                  <span class={`category-dot ${drawsFiles(track) ? 'media' : track.categories[0]}`}></span>
                  <!-- The hover says what the lane below is a reading of: the whole
                       name, then the question that filled it. -->
                  <span class="track-name" title={trackTitle(track)}><strong dir="auto">{track.label}</strong>{#if track.groupLabel}<em>{track.groupLabel}</em>{/if}</span>
                  <!-- A count only when there is one: a `0` badge on an empty lane said
                       what the empty lane already shows. -->
                  {#if shown || track.total}<small title={track.total !== track.items.length ? 'A sample across the window. Load more fills it in.' : undefined}>{shown}{#if track.total !== track.items.length} / {track.total}{/if}</small>{/if}
                  {#if groupBy === 'none' && !snapshotReading}
                    <div class="track-actions">
                      <button aria-label={`Edit ${track.label}`} title="Edit track" onclick={() => (trackEditor = { mode: 'edit', track })}><Icon name="edit" size={11} /></button>
                      <button aria-label={`Duplicate ${track.label}`} title="Duplicate track" onclick={() => duplicateTrack(baseId)}><Icon name="copy" size={11} /></button>
                      <button aria-label={`Delete ${track.label}`} title="Delete track" disabled={trackSpecs.length === 1} onclick={() => removeTrack(baseId)}><Icon name="trash" size={11} /></button>
                    </div>
                  {/if}
                  {#if trackSpecs.find((entry) => entry.id === baseId)?.hidden.length}
                    <button class="restore-hidden" disabled={snapshotReading} onclick={() => restoreHidden(baseId)}>Show hidden</button>
                  {/if}
                  {#if track.expanded}<button class="collapse-track" onclick={() => expandTrack(baseId, false)}>Collapse</button>{/if}
                </div>
                <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
                <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
                <div
                  class="track-canvas"
                  class:createable={canCreate}
                  role="application"
                  tabindex="0"
                  aria-label={`${track.label} track`}
                  onpointerdown={(event) => drawStart(event, baseId)}
                  onwheel={navigateWheel}
                  onkeydown={(event) => {
                    if ((event.key === 'Enter' || event.key === ' ') && canCreate) {
                      event.preventDefault(); createFromKeyboard();
                    } else navigateKey(event);
                  }}
                >
                  {#if !track.collapsed}
                  {#each minorTicks as tick (tick.at)}<span class="gridline minor" style:left={`${tick.left}%`}></span>{/each}
                  {#each ticks as tick (tick.at)}<span class="gridline" style:left={`${tick.left}%`}></span>{/each}
                  {#if nowLeft !== null}<span class="track-now" style:left={`${nowLeft}%`}></span>{/if}
                  {#if drawing?.trackId === baseId}
                    <div class="draw-range" style:left={`${Math.min(drawing.start, drawing.end) * 100}%`} style:width={`${Math.max(.35, Math.abs(drawing.end - drawing.start) * 100)}%`}></div>
                  {/if}
                  {#each track.layout.items as item (item.id)}
                    {@const editable = canDragTemporal(item) && !snapshotReading}
                    {@const markTop = MARKS.top + item.row * MARKS.row}
                    <!-- A point is an instant, a bracket a reduced date across what it
                         covers, a dashed window a moment known only between two dates, a
                         bar a period at its true length. The caption and the card are the
                         mark's own button, so reading one is clicking it. -->
                    <div
                      class={`timeline-event ${item.category} ${item.mark}`}
                      class:as-file={item.asFile}
                      class:chosen={selected?.id === item.id}
                      class:against={against?.id === item.id}
                      class:period={item.shape === 'interval'}
                      class:approximate={item.approximate}
                      class:uncertain={item.uncertain}
                      class:suggested={item.status === 'suggested'}
                      class:refuted={item.confidence === 'refuted'}
                      class:pinned={item.pinned}
                      class:axis-editable={editable}
                      class:open-start={item.openStart}
                      class:open-end={item.openEnd}
                      class:guided={guide?.id === item.id}
                      class:lit={hovered === item.id}
                      style:left={item.mark === 'point' ? `calc(${item.left}% - ${MARKS.column / 2}px)` : `${item.left}%`}
                      style:width={item.mark === 'point' ? `${MARKS.column}px` : `${item.width}%`}
                      style:top={`${markTop}px`}
                    >
                      {#if item.shape === 'interval' && editable}
                        <button class="resize start" aria-label="Resize start" title="Resize start" onpointerdown={(event) => beginMove(event, item, 'start')} onkeydown={(event) => keyboardEdit(event, item, 'start')}></button>
                      {/if}
                      <button
                        class="event-select"
                        data-mark={item.id}
                        aria-label={`${item.label}, ${formatTemporalValue(item.raw, item.tz, item.time_role).label}`}
                        onpointerdown={(event) => {
                          // Ctrl is the measure gesture, so it must not also start a drag
                          if (event.ctrlKey || event.metaKey) return;
                          if (selected?.id === item.id && editable) beginMove(event, item);
                        }}
                        onclick={(event) => { event.stopPropagation(); selectItem(item, baseId, event); revealRow(item.id); }}
                        oncontextmenu={(event) => openItemMenu(event, item, baseId)}
                        onpointerenter={(event) => { showItemTooltip(event, item); enterMark(event, item); }}
                        onpointermove={(event) => showItemTooltip(event, item)}
                        onpointerleave={() => leaveMark(item)}
                        onfocus={(event) => { showFocusedTooltip(event, item); enterMark(event, item); }}
                        onblur={() => leaveMark(item)}
                        onkeydown={(event) => markKey(event, track, item)}
                      >
                        <span class="event-shape" aria-hidden="true"></span>
                        {#if item.caption}
                          <span
                            class={`event-caption ${item.caption.side}`}
                            style:left={`${item.caption.offset}px`}
                            style:width={`${item.caption.width}px`}
                            dir="auto"
                          >{item.label}</span>
                        {/if}
                        {#if item.card}
                          {@const drop = cardTop(track.layout, item.card.row) - markTop}
                          <span class="card-stem" style:left={`${item.card.stem}px`} style:height={`${drop - MARKS.row / 2}px`} aria-hidden="true"></span>
                          <span class="event-card" style:left={`${item.card.offset}px`} style:top={`${drop}px`} style:width={`${item.card.width}px`}>
                            {#if (item.category === 'media' || item.asFile) && item.thumb && caseState.current?.id}
                              <img src={fileUrl(caseState.current.id, item.thumb)} alt="" loading="lazy" decoding="async" />
                            {/if}
                            <span class="card-copy">
                              <strong dir="auto">{item.label}</strong>
                              <small>{formatTemporalValue(item.raw, item.tz, item.time_role).label}</small>
                            </span>
                          </span>
                        {/if}
                      </button>
                      {#if editable}
                        <button class="move-grip" aria-label="Move selected date" title="Move date" onpointerdown={(event) => beginMove(event, item)} onkeydown={(event) => keyboardEdit(event, item, 'move')}><Icon name="grip" size={10} /></button>
                      {/if}
                      {#if item.shape === 'interval' && editable}
                        <button class="resize end" aria-label="Resize end" title="Resize end" onpointerdown={(event) => beginMove(event, item, 'end')} onkeydown={(event) => keyboardEdit(event, item, 'end')}></button>
                      {/if}
                    </div>
                  {/each}
                  {#each track.layout.clusters as cluster (cluster.id)}
                    <button
                      class="timeline-cluster"
                      style:left={`${cluster.left}%`}
                      style:top={`${MARKS.top + cluster.row * MARKS.row}px`}
                      aria-label={`${cluster.count} more events near ${formatTemporalValue(cluster.earliest).label}`}
                      onclick={() => expandTrack(baseId)}
                    >+{cluster.count}</button>
                  {/each}
                  {#if canCreate}<span class="track-hint">Click or drag to date a new entry</span>{/if}
                  {#if !track.layout.items.length && !track.layout.clusters.length && !canCreate}<span class="track-empty">{drawsFiles(track) ? 'No file dated in this window. A proof’s date or an event about a file puts it here.' : 'No entries in this window'}</span>{/if}
                  {:else}<span class="folded-note">Track folded</span>{/if}
                </div>
              </div>
            {/each}
            </div>
            {#if guide}
              <div class="time-guide" aria-hidden="true">
                {#each guide.lines as x, index (index)}
                  <span class="guide-line" style:left={`${x}px`} style:top={`${guide.top}px`} style:height={`${guide.height}px`}></span>
                {/each}
                <span class="guide-reading" style:left={`${guide.at}px`} style:top={`${guide.top - 19}px`}>{guide.label}</span>
              </div>
            {/if}
          </section>

          {#if overviewShown}
          <section class="overview-card" aria-label="Timeline overview" bind:clientHeight={overviewHeight}>
            <div class="overview-title">
              <span>Whole case</span>
              <!-- The extent in words rather than the first and last bucket keys, which
                   read as `2026-08-02T03` the moment the case is cut by the hour. -->
              <small>{extent?.from ? windowWords(extent.from, extent.to, 'UTC') : 'No dated entries'}</small>
              <div class="overview-counts">
                {#if unplacedTotal}<span>{unplacedTotal} local</span>{/if}
                {#if undatedTotal}<span>{undatedTotal} undated</span>{/if}
              </div>
              {#if overviewTruncated}<small class="capped">Partial overview</small>{/if}
            </div>
            <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
            <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
            <div class="density-bars" role="application" tabindex="0" aria-label="Timeline minimap" bind:clientWidth={overviewWidth} onclick={overviewRecenter} onkeydown={navigateKey}>
              {#each overviewTicks as slot (slot.key)}
                {#if slot.label && slot.left > 0}
                  <span class="overview-rule" style:left={`${slot.left}%`}></span>
                {/if}
              {/each}
              {#each density as bucket (bucket.start)}
                <button
                  class="density-bucket"
                  aria-label={`${bucket.start}, ${bucket.count} entries`}
                  style:left={`${bucket.left}%`}
                  style:width={`${bucket.width}%`}
                  onclick={(event) => { event.stopPropagation(); openBucket(bucket); }}
                  onpointerenter={(event) => showBucketTooltip(event, bucket)}
                  onpointermove={(event) => showBucketTooltip(event, bucket)}
                  onpointerleave={() => (tooltip = null)}
                >
                  <span class="density-stack" style:height={`${bucket.height}%`}>
                    {#each TIMELINE_CATEGORIES as category (category.id)}
                      {#if bucket.categories?.[category.id]}
                        <i class={category.id} style:flex-grow={bucket.categories[category.id]}></i>
                      {/if}
                    {/each}
                  </span>
                </button>
              {/each}
              <span class="density-baseline"></span>
              {#each overviewNames as slot (slot.key)}
                {#if slot.label}
                  <span
                    class="overview-tick {slot.anchor}"
                    style:left={`${slot.left}%`}
                    style:width={`${slot.width}%`}
                  >{slot.label}</span>
                {/if}
              {/each}
              <!-- What the axis is not showing, dimmed: the brush says where the window
                   is, and these say what it left out. -->
              <span class="overview-shade" style:left="0" style:width={`${overviewWindow.left}%`}></span>
              <span class="overview-shade" style:left={`${overviewWindow.left + overviewWindow.width}%`} style:right="0"></span>
              <div class="overview-window" style:left={`${overviewWindow.left}%`} style:width={`${overviewWindow.width}%`}>
                <button class="overview-drag" aria-label="Move visible range" title="Move visible range" onpointerdown={(event) => beginOverview(event, 'move')} onkeydown={(event) => overviewKey(event, 'move')}></button>
                <button class="overview-handle start" aria-label="Change range start" title="Change range start" onpointerdown={(event) => beginOverview(event, 'start')} onkeydown={(event) => overviewKey(event, 'start')}></button>
                <button class="overview-handle end" aria-label="Change range end" title="Change range end" onpointerdown={(event) => beginOverview(event, 'end')} onkeydown={(event) => overviewKey(event, 'end')}></button>
              </div>
            </div>
          </section>
          {/if}

          <!-- svelte-ignore a11y_no_noninteractive_tabindex -->
          <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
          <div
            class="split"
            role="separator"
            aria-orientation="horizontal"
            aria-label="Share the room between the axis and the list"
            aria-valuemin="15"
            aria-valuemax="85"
            aria-valuenow={Math.round(axisShare * 100)}
            tabindex="0"
            title="Drag to give the axis or the list more room"
            onpointerdown={splitStart}
            onpointermove={splitMove}
            onpointerup={splitEnd}
            onpointercancel={splitEnd}
            onkeydown={splitKey}
          ></div>

          {@render line()}

          <div class="reading-pane" bind:this={listPane}>
            <section class="timeline-list" aria-label="Timeline list" data-guide="timeline.list">
              <header class="list-head">
                <strong>{windowItems.length} {windowItems.length === 1 ? 'entry' : 'entries'} in this window</strong>
                {#if cursor}<small>More below the ones loaded</small>{/if}
                <div class="copy-menu" bind:this={copyMenuElement}>
                  <button class="btn btn-ghost btn-sm" aria-expanded={copyMenu} disabled={!windowItems.length || copying} onclick={() => (copyMenu = !copyMenu)}>
                    <Icon name="copy" size={12} /> Copy
                  </button>
                  {#if copyMenu}
                    <div class="copy-options" role="menu">
                      <button role="menuitem" onclick={() => copyChronology('markdown')}>As a Markdown table</button>
                      <button role="menuitem" onclick={() => copyChronology('block')}>For a spreadsheet</button>
                      <PutInNote offer={windowOffer} class="put-row" icon={false} onput={() => (copyMenu = false)} />
                    </div>
                  {/if}
                </div>
              </header>
              {#if windowItems.length}
                <div class="list-grid" role="grid" aria-label="Chronology" aria-rowcount={windowItems.length + 1} style:--list-columns={listTemplate}>
                  <div class="list-row headings" role="row">
                    <span role="columnheader">{zone === UTC ? 'Date' : `Date · ${zoneWords(zone).place} time`}</span>
                    <span role="columnheader">Statement</span>
                    {#if listColumns.subjects}<span role="columnheader">Subjects</span>{/if}
                    {#if listColumns.places}<span role="columnheader">Places</span>{/if}
                    {#if listColumns.sources}<span role="columnheader">Sources</span>{/if}
                    <span role="columnheader"><span class="sr-only">Waiting for</span></span>
                  </div>
                  {#each listGroups as group (group.key)}
                    <div class="list-row month" role="row">
                      <span role="gridcell" aria-colspan={3 + Object.values(listColumns).filter(Boolean).length}>{group.label}<small>{group.items.length}</small></span>
                    </div>
                    {#each group.items as item (item.id)}
                      <!-- svelte-ignore a11y_no_noninteractive_element_interactions -->
                      <div
                        class="list-row entry"
                        class:chosen={selected?.id === item.id}
                        class:against={against?.id === item.id}
                        class:lit={hovered === item.id}
                        role="row"
                        tabindex="0"
                        data-row={item.id}
                        aria-selected={selected?.id === item.id}
                        onclick={(event) => selectItem(item, null, event)}
                        onkeydown={(event) => rowKey(event, item)}
                        oncontextmenu={(event) => openItemMenu(event, item)}
                        onpointerenter={() => hoverRow(item)}
                        onpointerleave={() => leaveRow(item)}
                        onfocus={() => hoverRow(item)}
                        onblur={() => leaveRow(item)}
                      >
                        <!-- An instant on the axis's clock, so the list and the ruler agree
                             about the hour; a day as it was stated, in its own zone. -->
                        <span role="gridcell" class="list-date" title={`${formatTemporalValue(item.raw, item.tz, item.time_role).label} · ${item.raw}`}>{instantOnClock(item) ? clockReading(item.earliest, zone, { named: false }) : formatTemporalValue(item.raw, item.tz, item.time_role).label}</span>
                        <span role="gridcell" class="list-copy"><span class={`category-dot ${item.category}`}></span><strong dir="auto">{item.label}</strong></span>
                        {#if listColumns.subjects}<span role="gridcell" class="list-links" dir="auto">{names(item.subject_entities)}</span>{/if}
                        {#if listColumns.places}<span role="gridcell" class="list-links" dir="auto">{names(item.place_entities)}</span>{/if}
                        {#if listColumns.sources}<span role="gridcell" class="list-links" dir="auto">{names(item.source_entities)}</span>{/if}
                        <span role="gridcell" class="list-flags">
                          {#each rowFlags(item) as flag (flag.id)}<em class={flag.id}>{flag.label}</em>{/each}
                        </span>
                      </div>
                    {/each}
                  {/each}
                </div>
              {:else}
                <p class="list-empty">No dated entries in this window.</p>
              {/if}
            </section>

            {@render holdings()}

            {#if cursor}
              <button class="btn btn-ghost load-more" disabled={loading} onclick={() => loadMain({ more: true })}>
                {loading ? 'Loading…' : `Load more · ${items.length} of ${total}`}
              </button>
            {/if}
          </div>
      {/if}
      {#if loading}<div class="loading-line"></div>{/if}
    </main>

    <!-- Only while an entry is picked: with nothing to say, it held a third of the width
         for one line asking for a pick. -->
    {#if selected}
    <aside class="inspector">
      {#if selected.kind === 'layer'}
        <TimelineLayerCard item={selected} onclose={() => (selected = null)} />
      {:else}
        <header><span class={`category-dot ${selected.category}`}></span><span>{HEADINGS[selected.category] ?? categoryName(selected)}</span><button title="Close inspector" onclick={() => (selected = null)}><Icon name="x" size={13} /></button></header>
        <div class="inspector-body">
          {#if previewEntity || previewThumb}
            <MediaPreview
              caseId={caseState.current?.id}
              entity={previewEntity}
              thumb={previewThumb}
              label={previewEntity?.label ?? selected.label}
            />
            {#if previewEntity && !snapshotReading}
              <button class="btn btn-ghost btn-sm from-file" title="Cite this file in a new event" onclick={focusLine}>
                <Icon name="plus" size={12} /> Add event from this file
              </button>
            {/if}
          {/if}
          <!-- What kind of date, when the heading has not said it: `Claim` under `Event`
               said the same thing twice. -->
          {#if selected.kind !== 'claim' || selected.time_role}
            <div class="item-kind">{[selected.kind !== 'claim' ? temporalKindLabel(selected.kind) : '', selected.time_role].filter(Boolean).join(' · ')}</div>
          {/if}
          <h2 dir="auto">{selected.label}</h2>
          {#if inspectorLoading}<div class="inspector-loading">Loading details…</div>{/if}
          <!-- The date on the clock the axis is read on, first: a camera's 17:07 UTC in
               Sanaa is read as 20:07 there. The value as it was stated follows it. Only
               for a value that names an instant: a date has no time of day, and printing
               00:00 in another zone would invent an hour the source never gave. -->
          <div class="date-reading">
            <Icon name="clock" size={15} />
            <div>
              {#if onClock}
                <strong>{clockReading(selected.earliest, zone)}</strong>
                <small class="as-stated">{selectedReading.label}</small>
              {:else}
                <strong>{selectedReading.label}</strong>
              {/if}
            </div>
          </div>
          <!-- The date is changed where it is read. Dragging the mark and the full editor
               still do it; a picked entry just no longer hides how. A file's own date is
               never rewritten: it is corrected by a sourced event beside it. -->
          {#if selected.kind === 'claim' && !snapshotReading}
            {#if dateEditing?.id === selected.id}
              <form class="date-edit" onsubmit={(event) => { event.preventDefault(); saveDateEdit(); }}>
                <DateField
                  id="inspector-when"
                  label="When"
                  placeholder="dd/mm/yyyy hh:mm"
                  calendar
                  value={dateEditing.value}
                  zone={dateSettled.zone}
                  onchange={(value) => (dateEditing = {
                    ...dateEditing,
                    value,
                    // a clock typed into the value itself (`14:30 UTC`) takes over
                    picked: writesOwnClock(value) ? undefined : dateEditing.picked,
                  })}
                />
                <ClockField
                  value={dateEditing.value}
                  clock={dateSettled.clock}
                  timed={isTimed(dateEditing.value)}
                  onpick={(zone) => (dateEditing = { ...dateEditing, picked: zone })}
                />
                <div class="date-edit-acts">
                  <button type="button" class="btn btn-ghost btn-sm" onclick={() => (dateEditing = null)}>Cancel</button>
                  <button type="submit" class="btn btn-primary btn-sm" disabled={!dateEditReady}>Save date</button>
                </div>
              </form>
            {:else}
              <button class="btn btn-sm date-change" onclick={startDateEdit}>
                <Icon name="edit" size={12} /> {selected.raw ? 'Change the date' : 'Give it a date'}
              </button>
            {/if}
          {:else if selected.category === 'media' && !snapshotReading}
            <button
              class="btn btn-sm date-change"
              disabled={!inspectorChain?.entity}
              title="File a sourced correction to this date"
              onclick={addMediaCorrection}
            >
              <Icon name="edit" size={12} /> Correct this date
            </button>
          {/if}

          <!-- What the case knows about the time between two entries. The wording is
               `lib/timeline.js`: a gap printed as one number when the dates only allow
               a range is the invented precision this whole panel exists to avoid. -->
          {#if pairReading}
            <section class="pair" aria-label="Time between the two held entries">
              <header>
                <span>against {against.label}</span>
                <button title="Let the second entry go" onclick={() => (against = null)}>
                  <Icon name="x" size={11} />
                </button>
              </header>
              <strong>{pairReading.headline}</strong>
              <small>{pairReading.detail}</small>
              {#each pairReading.notes as note (note)}<small class="caveat">{note}</small>{/each}
            </section>
          {/if}
          <div class="badges">
            {#if selected.approximate}<span>Date: approximate</span>{/if}
            {#if selected.uncertain}<span>Date: uncertain</span>{/if}
            {#if selected.confidence}<span>Confidence: {selected.confidence}</span>{/if}
            {#if selected.status === 'suggested'}<span>Status: suggested</span>{/if}
          </div>
          {#if selected.parse_error}<p class="warning">{selected.parse_error}</p>{/if}
          {#if selected.raw && !selected.earliest && selected.zone === 'local'}<p class="warning">Add a timezone to place this time on the UTC axis.</p>{/if}

          {#if inspectorChain?.entity?.attrs?.method}
            <section class="inspector-note"><h3>Method</h3><p dir="auto">{inspectorChain.entity.attrs.method}</p></section>
          {/if}
          {#if inspectorChain?.entity?.attrs?.verbatim}
            <section class="inspector-note"><h3>Source wording</h3><blockquote dir="auto">{inspectorChain.entity.attrs.verbatim}</blockquote></section>
          {/if}

          {#if inspectorConnections.about.length || inspectorConnections.at.length || inspectorConnections.cites.length}
            <section class="inspector-connections">
              {#if inspectorConnections.about.length}
                <h3>About</h3>
                {#each inspectorConnections.about as entry (entry.id)}<button disabled={snapshotReading} onclick={() => (detailsId = entry.id)}><span>{entry.label}</span><small>{entry.type}</small><Icon name="arrowRight" size={11} /></button>{/each}
              {/if}
              <!-- a dated tie: its other end under the words that join them -->
              {#if inspectorConnections.joins.length}
                <h3>{statementWords(selected.states, selected) || 'Tied to'}</h3>
                {#each inspectorConnections.joins as entry (entry.id)}<button disabled={snapshotReading} onclick={() => (detailsId = entry.id)}><span>{entry.label}</span><small>{entry.type}</small><Icon name="arrowRight" size={11} /></button>{/each}
              {/if}
              {#if inspectorConnections.at.length}
                <h3>{(statementType(selected.states)?.target === 'at' && statementWords(selected.states, selected)) || 'Place'}</h3>
                {#each inspectorConnections.at as entry (entry.id)}<button disabled={snapshotReading} onclick={() => (detailsId = entry.id)}><span>{entry.label}</span><small>{entry.type}</small><Icon name="arrowRight" size={11} /></button>{/each}
              {/if}
              {#if inspectorConnections.cites.length}
                <h3>Evidence</h3>
                {#each inspectorConnections.cites as entry (entry.id)}<button disabled={snapshotReading} onclick={() => (detailsId = entry.id)}><span>{entry.label}</span><small>{entry.type}</small><Icon name="arrowRight" size={11} /></button>{/each}
              {/if}
            </section>
          {/if}

          <!-- How the date is held, for whoever needs to check it: the stored value, its
               precision and zone, who states it. Folded, since reading a chronology
               rarely needs it and it was most of the panel. -->
          <details class="date-more">
            <summary>About this date</summary>
            <div class="date-reading plain">
              <div>
                {#if selected.raw}<code>{selected.raw}</code>{/if}<small>{selected.precision || 'No global position'}{#if selected.tz || selected.zone} · {selected.tz || selected.zone}{/if}</small>
              </div>
            </div>
            <dl class="temporal-facts">
              <div><dt>Precision</dt><dd>{selected.precision || 'Not set'}</dd></div>
              <div><dt>Timezone</dt><dd>{temporalZoneWords(selected)}</dd></div>
              <div><dt>Authority</dt><dd>{selected.authority || selected.category}</dd></div>
              {#if selected.time_role}<div><dt>Time role</dt><dd>{selected.time_role}</dd></div>{/if}
              {#if selected.status}<div><dt>Status</dt><dd>{selected.status}</dd></div>{/if}
              {#if selected.confidence}<div><dt>Confidence</dt><dd>{selected.confidence}</dd></div>{/if}
            </dl>
            {#if canDragTemporal(selected) && !snapshotReading}<p class="axis-edit-help">{selected.shape === 'interval' ? 'Drag it on the axis to move it, or either edge to resize.' : 'Drag it on the axis to move it.'}</p>{/if}
            {#if !pairReading}<p class="measure-hint">{shortcut('Ctrl-click a second entry to measure between them.')}</p>{/if}
          </details>

          <!-- Both acts are about a lane: pinning keeps an entry out of that lane's
               density overflow, hiding takes it out of that lane. An entry with no
               place on the axis is in neither, so it is offered neither — a control
               that can only take a row out of the Undated queue is a trapdoor. -->
          {#if selectedTrack && selected.earliest && !snapshotReading}
            <section class="track-item-actions">
              <h3>{selectedTrack.label}</h3>
              <button onclick={() => togglePinned()}><Icon name="pushpin" size={12} />{selectedTrack.pinned.includes(selected.id) ? 'Unpin from track' : 'Pin in track'}</button>
              <button onclick={() => hideFromTrack()}><Icon name="eyeOff" size={12} />Hide from track</button>
            </section>
          {/if}
        </div>
        <!-- A file's date is corrected with the button under it; the footer only opens
             what the entry belongs to, or edits the event whole. -->
        <footer>
          <button class="btn btn-ghost" disabled={snapshotReading} onclick={() => (detailsId = selected.owner_id)}>Details</button>
          {#if selected.category === 'statement'}<button class="btn btn-primary" disabled={snapshotReading} onclick={() => openEditor(selected)}>Edit claim</button>{/if}
        </footer>
      {/if}
    </aside>
    {/if}
  </div>

  <!-- Inside the tool, not beside it: this screen goes to full screen, and nothing
       outside the element being shown is drawn there. -->
  {#if itemMenu}
    {@const item = itemMenu.item}
    {@const track = itemMenu.track}
    <div class="item-menu" bind:this={itemMenuElement} style:left={`${itemMenu.x}px`} style:top={`${itemMenu.y}px`}>
      <p class="meta">{item.label}</p>
      <ul>
        <!-- Both lane acts, on the same rule the inspector follows: an entry with no
             place on the axis is in no lane, so neither is offered for it. -->
        {#if track && item.earliest && !snapshotReading}
          <li>
            <button onclick={() => fromItemMenu(togglePinned)}>
              <Icon name="pushpin" size={12} />{track.pinned.includes(item.id) ? 'Unpin from' : 'Pin in'} {track.label}
            </button>
          </li>
          <li>
            <button onclick={() => fromItemMenu(hideFromTrack)}>
              <Icon name="eyeOff" size={12} />Hide from {track.label}
            </button>
          </li>
        {/if}
        <li>
          <button disabled={snapshotReading} onclick={() => fromItemMenu((entry) => (detailsId = entry.owner_id))}>
            <Icon name="inspect" size={12} />Details
          </button>
        </li>
        {#if item.category === 'statement'}
          <li>
            <button disabled={snapshotReading} onclick={() => fromItemMenu((entry) => openEditor(entry))}>
              <Icon name="edit" size={12} />Edit claim
            </button>
          </li>
        {/if}
      </ul>
    </div>
  {/if}
</div>

{#if tooltip}
  <div class="timeline-tooltip" style:left={`${tooltip.x}px`} style:top={`${tooltip.y}px`} role="tooltip">
    <strong>{tooltip.title}</strong><span>{tooltip.date}</span>{#if tooltip.detail}<small class:sentence={tooltip.sentence}>{tooltip.detail}</small>{/if}
  </div>
{/if}

{#if editor}
  <Modal title={editor.item ? 'Edit claim' : 'Add event'} onclose={() => (editor = null)} width="660px">
    <TemporalClaimEditor
      caseId={caseState.current.id}
      item={editor.item}
      subject={editor.subject}
      initialWhen={editor.when}
      initialStatement={editor.statement ?? ''}
      initialRole={editor.role ?? ''}
      onsaved={editorSaved}
      oncancel={() => (editor = null)}
    />
  </Modal>
{/if}

{#if trackEditor}
  <Modal title={trackEditor.mode === 'edit' ? 'Edit track' : 'Add track'} onclose={() => (trackEditor = null)} width="720px">
    <TimelineTrackEditor
      caseId={caseState.current.id}
      caseFolders={caseState.current?.folders ?? []}
      track={trackEditor.mode === 'edit' ? trackEditor.track : null}
      onsave={saveTrack}
      oncancel={() => (trackEditor = null)}
    />
  </Modal>
{/if}

{#if detailsId}
  <Modal title="Details" onclose={() => (detailsId = null)} width="640px">
    <EntityDetails entityId={detailsId} onclose={() => (detailsId = null)} ondeleted={() => (detailsId = null)} />
  </Modal>
{/if}

{#if pendingEdit}
  <ConfirmDialog
    title={!pendingEdit.item.raw ? 'Date this entry?' : pendingEdit.item.shape === 'interval' ? 'Change this period?' : 'Move this date?'}
    message={pendingEdit.item.label}
    detail={`${pendingEdit.item.raw ? formatTemporalValue(pendingEdit.item.raw, pendingEdit.item.tz, pendingEdit.item.time_role).label : 'Undated'} → ${formatTemporalValue(pendingEdit.raw, pendingEdit.zone === undefined ? pendingEdit.item.tz : pendingEdit.zone, pendingEdit.item.time_role).label}`}
    confirmLabel="Update date"
    icon="clock"
    busy={directSaving}
    onconfirm={confirmDirectEdit}
    oncancel={() => (pendingEdit = null)}
  />
{/if}

<style>
  /* Plain surface, like every other tool. The glow that used to sit behind the head
     was decoration this screen had no more claim to than the Board does. */
  .timeline-tool {
    height: 100%; min-height: 0; display: flex; flex-direction: column;
    --track-statement: var(--timeline-statement); --track-media: var(--timeline-media); --track-activity: var(--timeline-activity);
    background: var(--bg-0);
    color: var(--text-1);
  }
  /* The one bar: the period, its clock and the split, then Views, Export and `⋯` at the
     end. One row of controls where there were three. */
  .timeline-bar { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; padding: 10px 24px; border-bottom: 1px solid var(--border); }
  .bar-end { margin-left: auto; display: flex; align-items: center; gap: 5px; }
  .frozen { color: var(--accent); font-size: 10px; font-style: normal; }
  /* One segmented group: step back, the window itself, step on. */
  .range { position: relative; display: flex; align-items: center; }
  .range-step, .range-face {
    height: 28px; border: 1px solid var(--border); background: var(--bg-2);
    color: var(--text-2); cursor: pointer;
  }
  .range-step { width: 28px; display: grid; place-items: center; padding: 0; }
  .range-step:first-child { border-radius: var(--r-sm) 0 0 var(--r-sm); }
  .range-step:last-of-type { border-radius: 0 var(--r-sm) var(--r-sm) 0; }
  .range-face { min-width: 190px; margin: 0 -1px; padding: 0 12px; color: var(--text-1); font-size: var(--fs-sm); }
  .range-step:hover, .range-face:hover, .range-face[aria-expanded='true'] { border-color: var(--border-strong); color: var(--text-1); }
  .range-step:disabled { opacity: .4; cursor: default; }
  .range-menu {
    position: absolute; z-index: 80; top: calc(100% + 6px); left: 0; width: 244px;
    display: grid; gap: 9px; padding: 11px; border: 1px solid var(--border-strong);
    border-radius: var(--r-md); background: var(--bg-1); box-shadow: var(--shadow-2);
  }
  .range-menu label { display: grid; gap: 4px; color: var(--text-3); font-size: var(--fs-xs); }
  .range-spans { display: flex; flex-wrap: wrap; gap: 4px; padding-top: 9px; border-top: 1px solid var(--border); }
  .range-spans button {
    flex: 1 1 30%; padding: 5px 0; border: 1px solid var(--border); border-radius: var(--r-sm);
    background: var(--bg-2); color: var(--text-2); font-size: var(--fs-xs); cursor: pointer;
  }
  /* The three tools welded into one segmented control, so they read as one choice. */
  .range-handoffs > div { display: flex; }
  .range-handoffs button {
    height: 24px;
    padding: 0 10px;
    border: 1px solid var(--border);
    background: var(--bg-2);
    color: var(--text-2);
    font-size: var(--fs-xs);
    cursor: pointer;
  }
  .range-handoffs button + button { margin-left: -1px; }
  .range-handoffs button:first-of-type { border-radius: var(--r-sm) 0 0 var(--r-sm); }
  .range-handoffs button:last-of-type { border-radius: 0 var(--r-sm) var(--r-sm) 0; }
  .range-handoffs button:hover { position: relative; border-color: var(--border-strong); color: var(--text-1); }
  .range-handoffs button:disabled { opacity: .4; cursor: default; }
  .range-spans button:hover { border-color: var(--border-strong); color: var(--text-1); }
  .range-spans button:disabled { opacity: .4; cursor: default; }
  .timeline-tool:fullscreen { width: 100vw; height: 100vh; }
  /* What `⋯` holds, grouped the way it is asked for: a track to add, how lanes split,
     the period handed on, what the marks mean, the whole screen. */
  .more { position: relative; }
  .more-btn { display: inline-flex; align-items: center; gap: 4px; }
  .more-menu {
    position: absolute; z-index: 70; top: calc(100% + 5px); right: 0; width: 264px;
    max-height: min(70vh, 560px); overflow: auto; display: grid; gap: 4px; padding: 7px;
    border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-1);
    box-shadow: var(--shadow-2);
  }
  .more-menu > section { display: grid; padding-bottom: 5px; border-bottom: 1px solid var(--border); }
  .more-menu > section > strong { padding: 5px 7px 5px; color: var(--text-3); font-size: 9px; letter-spacing: .07em; text-transform: uppercase; }
  .more-menu > section > button, .more-act { display: flex; justify-content: space-between; gap: 8px; padding: 7px; border: 0; border-radius: var(--r-sm); background: none; color: var(--text-2); font-size: var(--fs-xs); text-align: left; cursor: pointer; }
  .more-menu > section > button:hover:not(:disabled), .more-act:hover { background: var(--bg-2); color: var(--text-1); }
  .more-menu > section > button:disabled { opacity: .45; cursor: default; }
  .more-menu > section > button small { color: var(--text-3); font-size: 9px; }
  .more-menu .custom { margin-top: 3px; border-top: 1px solid var(--border); border-radius: 0 0 var(--r-sm) var(--r-sm); }
  .more-row { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 5px 7px; color: var(--text-3); font-size: 10px; }
  .more-row select { width: 118px; }
  .category-dot { width: 7px; height: 7px; flex: 0 0 auto; border-radius: 50%; background: var(--text-3); }
  /* `--track-tint` is the colour the analyst gave this track, set on its row. Unset
     everywhere else, so the category keeps its own colour and the legend stays true. */
  .category-dot.statement { background: var(--track-tint, var(--track-statement)); box-shadow: 0 0 0 3px color-mix(in srgb, var(--track-tint, var(--track-statement)) 15%, transparent); }
  .category-dot.media { border-radius: 2px; background: var(--track-tint, var(--track-media)); box-shadow: 0 0 0 3px color-mix(in srgb, var(--track-tint, var(--track-media)) 15%, transparent); }
  .category-dot.case_activity { background: var(--track-tint, var(--track-activity)); box-shadow: 0 0 0 3px color-mix(in srgb, var(--track-tint, var(--track-activity)) 15%, transparent); }
  .scope-chip { display: inline-flex; align-items: center; gap: 5px; max-width: 220px; padding: 5px 8px; border: 1px solid color-mix(in srgb, var(--accent) 35%, var(--border)); border-radius: 999px; background: color-mix(in srgb, var(--accent) 8%, var(--bg-2)); color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .scope-chip span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .view-switch { display: flex; padding: 2px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-1); }
  .view-switch button { padding: 3px 7px; border: 0; border-radius: 2px; background: none; color: var(--text-3); font-size: 10px; cursor: pointer; }
  .view-switch button.active { background: var(--bg-3); color: var(--text-1); }
  .legend { border-block: 1px solid var(--border); }
  .legend > summary { padding: 7px; color: var(--text-2); font-size: var(--fs-xs); cursor: pointer; }
  .legend-card { display: grid; gap: 7px; padding: 4px 7px 10px; }
  .legend-card > strong { margin-top: 2px; color: var(--text-3); font-size: 9px; letter-spacing: .06em; text-transform: uppercase; }
  .legend-card > span { display: flex; align-items: center; gap: 8px; color: var(--text-2); font-size: var(--fs-xs); }
  .legend-card p { margin: 2px 0 0; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.35; }
  .legend-card small { margin-top: 2px; color: var(--text-3); line-height: 1.35; }
  .sample { position: relative; width: 28px; height: 11px; display: inline-block; border: 1px solid var(--track-statement); border-radius: 3px; background: color-mix(in srgb, var(--track-statement) 12%, var(--bg-1)); }
  .sample.approximate { border-style: dashed; }
  .sample.uncertain { background-image: repeating-linear-gradient(135deg, transparent, transparent 3px, color-mix(in srgb, var(--text-2) 18%, transparent) 3px, color-mix(in srgb, var(--text-2) 18%, transparent) 5px); }
  .sample.suggested::after { content: ''; position: absolute; top: 2px; right: 2px; width: 4px; height: 4px; border-radius: 50%; background: var(--track-statement); box-shadow: 0 0 0 1px var(--bg-1); }
  .sample.refuted { position: relative; opacity: .8; }
  .sample.refuted::after { content: ''; position: absolute; left: 2px; right: 2px; top: 4px; border-top: 1px solid var(--text-2); transform: rotate(-8deg); }
  .sample.shape-point { width: 8px; height: 8px; margin-inline: 10px; border: 0; border-radius: 50%; background: var(--track-statement); }
  .sample.shape-bracket { height: 8px; border: 0; border-inline: 2px solid var(--track-statement); border-radius: 0; background: linear-gradient(to bottom, transparent 3px, var(--track-statement) 3px, var(--track-statement) 5px, transparent 5px); }
  .sample.shape-window { height: 8px; border: 0; border-inline: 1.5px solid var(--track-statement); border-radius: 0; background: repeating-linear-gradient(90deg, var(--track-statement) 0 4px, transparent 4px 7px) center / 100% 1.5px no-repeat; }
  .sample.shape-bar { height: 8px; border-radius: 2px; background: color-mix(in srgb, var(--track-statement) 32%, var(--bg-1)); }
  .timeline-grid { min-height: 0; flex: 1; display: grid; grid-template-columns: minmax(0, 1fr); grid-template-rows: minmax(0, 1fr); }
  .timeline-grid.inspecting { grid-template-columns: minmax(0, 1fr) 330px; }
  /* The overview, the axis, the bar between and the list: one reading in one column,
     where the axis and the list scroll each on their own, so picking an entry in one
     never scrolls the other out of view. */
  .chronology { position: relative; min-width: 0; min-height: 0; display: flex; flex-direction: column; overflow: auto hidden; padding: 14px 24px 16px; }
  /* A column rather than a grid of fixed rows: the strip under the axis comes and goes,
     and a snapshot has no entry line, and neither may move the list into the wrong row. */
  .chronology > * { flex: none; }
  .chronology > .reading-pane { flex: 1 1 0; }
  .chronology.blank { display: block; overflow: auto; padding-bottom: 28px; }
  /* A panel is a border and a fill. The 35px drop shadow under each one read as a
     floating card, which is a look rather than a reading of the case. */
  .axis-card, .overview-card, .holding-card, .timeline-list { border: 1px solid var(--border); border-radius: var(--r); background: var(--bg-1); overflow: hidden; }
  .axis-card { position: relative; min-height: 0; overflow: hidden auto; }
  /* The ruler stays over the tracks it measures however far they scroll. */
  .axis-row { position: sticky; top: 0; z-index: 6; background: var(--bg-1); }
  /* One width for the gutter, and wide enough for a name the analyst chose: at 132px
     "Events" arrived as "E." and a track nobody can read is a colour with a count. */
  .axis-card, .overview-card { --gutter: 178px; }
  .axis-row, .track-row { display: grid; grid-template-columns: var(--gutter) minmax(500px, 1fr); }
  .axis-row { min-height: 66px; border-bottom: 1px solid var(--border); }
  .axis-label, .track-label { padding: 12px 14px; border-right: 1px solid var(--border); }
  .axis-label { display: grid; align-content: center; }
  .axis-label span { color: var(--text-2); font: 600 var(--fs-xs) var(--mono); }
  .axis-label small { color: var(--text-3); font-size: 9px; overflow-wrap: anywhere; }
  .axis-ruler, .track-canvas { position: relative; min-width: 500px; }
  .axis-ruler { cursor: grab; touch-action: none; background: linear-gradient(to bottom, transparent, color-mix(in srgb, var(--bg-2) 70%, transparent)); }
  .axis-ruler.panning { cursor: grabbing; }
  .axis-bands { position: absolute; inset: 0 0 auto; height: 24px; overflow: hidden; border-bottom: 1px solid var(--border); }
  .axis-bands span { position: absolute; height: 24px; overflow: hidden; padding: 5px 7px; border-right: 1px solid var(--border); color: var(--text-2); font: 9px var(--mono); white-space: nowrap; }
  .axis-minor { position: absolute; bottom: 0; height: 11px; border-left: 1px solid color-mix(in srgb, var(--border) 70%, transparent); }
  /* The daylight ribbon: a strip at the foot of the ruler, on the ruler's own scale.
     The strip is the night, and the two runs of spans are laid over it — dusk is not
     a line, so twilight has to be a band of its own rather than an edge. */
  .daylight { position: absolute; inset: auto 0 0; height: 5px; background: color-mix(in srgb, var(--text-1) 22%, transparent); }
  .daylight span { position: absolute; inset: 0; }
  .daylight .twilight { background: color-mix(in srgb, var(--text-1) 45%, transparent); }
  .daylight .day { background: color-mix(in srgb, var(--warn) 70%, transparent); }
  .daylight-note { margin: 0; padding: 5px 14px; border-top: 1px solid var(--border); color: var(--text-3); font-size: 9px; }
  .axis-tick { position: absolute; top: 24px; bottom: 0; border-left: 1px solid var(--border-strong); }
  .axis-tick span { position: absolute; top: 14px; left: 5px; color: var(--text-3); font: 10px var(--mono); white-space: nowrap; }
  .axis-tick.end span { left: -5px; transform: translateX(-100%); }
  .now-line, .track-now { position: absolute; z-index: 1; inset-block: 24px 0; border-left: 1px solid var(--danger); pointer-events: none; }
  .now-line small { position: absolute; top: 2px; left: 4px; color: var(--danger); font: 8px var(--mono); text-transform: uppercase; }
  .track-row { border-bottom: 1px solid color-mix(in srgb, var(--border) 78%, transparent); transition: min-height .16s ease; }
  .track-row.folded { min-height: 42px; }
  .track-row:last-child { border-bottom: 0; }
  .track-label { display: grid; grid-template-columns: auto auto minmax(0, 1fr) auto; align-content: start; align-items: center; gap: 7px; padding: 14px 10px; }
  .track-label.movable { grid-template-columns: auto auto auto minmax(0, 1fr) auto; }
  .drag-track, .fold-track { display: grid; place-items: center; padding: 2px; border: 0; background: none; color: var(--text-3); cursor: pointer; }
  .drag-track { cursor: grab; }
  .drag-track:active { cursor: grabbing; }
  .track-name { min-width: 0; display: grid; }
  /* Two lines before the ellipsis: "Case activity" and "Vessel movements" are the
     names people actually write, and one line of 60px cannot hold either. */
  .track-name strong { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; line-clamp: 2; }
  .track-name em { overflow: hidden; color: var(--text-3); font-size: 8px; font-style: normal; text-overflow: ellipsis; white-space: nowrap; }
  .track-label strong { font-size: var(--fs-xs); }
  .track-label small { padding: 1px 5px; border-radius: 999px; background: var(--bg-3); color: var(--text-3); font-size: 9px; }
  .track-actions { grid-column: 3 / -1; display: flex; gap: 2px; }
  /* A lane's own tools come with the pointer. Always shown, they were a grip and three
     icons under every name, read by nobody who was reading the lane. */
  .drag-track, .track-actions { opacity: 0; transition: opacity .12s ease; }
  .track-row:hover .drag-track, .track-row:hover .track-actions,
  .track-label:focus-within .drag-track, .track-label:focus-within .track-actions { opacity: 1; }
  @media (hover: none) { .drag-track, .track-actions { opacity: 1; } }
  .track-label.movable .track-actions { grid-column: 4 / -1; }
  .track-actions button { display: grid; place-items: center; padding: 3px; border: 0; background: none; color: var(--text-3); cursor: pointer; }
  .track-actions button:hover { color: var(--text-1); }
  .track-actions button:disabled { opacity: .35; cursor: default; }
  .collapse-track, .restore-hidden { grid-column: 3 / -1; justify-self: start; margin-top: 1px; padding: 3px 7px; border: 1px solid var(--border); border-radius: 999px; background: var(--bg-2); color: var(--text-2); font-size: 9px; cursor: pointer; }
  .track-label.movable .collapse-track, .track-label.movable .restore-hidden { grid-column: 4 / -1; }
  .restore-hidden + .collapse-track { margin-left: 72px; }
  .collapse-track:hover { border-color: var(--border-strong); color: var(--accent); }
  .track-canvas { overflow: hidden; background: linear-gradient(90deg, transparent 49.9%, color-mix(in srgb, var(--accent) 3%, transparent) 50%, transparent 50.1%); cursor: default; }
  .track-canvas.createable { cursor: crosshair; }
  .gridline { position: absolute; inset-block: 0; border-left: 1px solid color-mix(in srgb, var(--border) 65%, transparent); pointer-events: none; }
  .gridline.minor { border-left-color: color-mix(in srgb, var(--border) 35%, transparent); }
  .track-now { inset-block: 0; opacity: .7; }
  .track-hint, .track-empty { position: absolute; right: 12px; top: 2px; color: color-mix(in srgb, var(--text-3) 65%, transparent); font-size: 9px; pointer-events: none; }
  .track-empty { left: 14px; right: auto; top: 26px; font-size: var(--fs-xs); }
  .folded-note { position: absolute; top: 13px; left: 14px; color: var(--text-3); font-size: 9px; }
  .draw-range { position: absolute; inset-block: 12px; z-index: 6; border: 1px solid color-mix(in srgb, var(--accent) 70%, transparent); border-radius: 4px; background: color-mix(in srgb, var(--accent) 14%, transparent); pointer-events: none; }
  /* One row of marks is 18px: a point is an 8px dot centred on its instant, a bracket a
     2px line with a stop at each end of the period a reduced date covers, a window the
     same line dashed, a bar an 8px band as long as its period. Nothing is nudged sideways, so a mark sits exactly on
     its date whichever way the axis is scrolled. */
  .timeline-event { --event-color: var(--track-tint, var(--track-statement)); position: absolute; z-index: 2; height: 18px; color: var(--text-1); }
  .timeline-event.media, .timeline-event.as-file { --event-color: var(--track-tint, var(--track-media)); }
  .timeline-event.case_activity { --event-color: var(--track-tint, var(--track-activity)); }
  .timeline-event.chosen, .timeline-event.against, .timeline-event.guided { z-index: 8; }
  .event-select { position: absolute; inset: 0; display: block; padding: 0; border: 0; background: none; color: inherit; font: inherit; cursor: pointer; }
  /* 8px to the eye, 20px to the pointer. */
  .point .event-select::before { content: ''; position: absolute; inset: 0 -5px; }
  .event-shape { position: absolute; box-sizing: border-box; pointer-events: none; }
  .point .event-shape { top: 5px; left: calc(50% - 4px); width: 8px; height: 8px; border-radius: 50%; background: var(--event-color); box-shadow: 0 0 0 1.5px var(--bg-1); }
  .bracket .event-shape { inset: 5px 0; border-inline: 2px solid var(--event-color); background: linear-gradient(to bottom, transparent 3px, var(--event-color) 3px, var(--event-color) 5px, transparent 5px); }
  .bar .event-shape { inset: 5px 0; border: 1px solid var(--event-color); border-radius: 2px; background: color-mix(in srgb, var(--event-color) 32%, var(--bg-1)); }
  /* A window: one moment, somewhere between its stops. Dashed so it never reads as a period. */
  .window .event-shape { inset: 5px 0; border-inline: 1.5px solid var(--event-color); background: repeating-linear-gradient(90deg, var(--event-color) 0 4px, transparent 4px 7px) center / 100% 1.5px no-repeat; }
  /* A span running past the window has no stop on that side: it goes on. */
  .bracket.open-start .event-shape { border-left-width: 0; }
  .bracket.open-end .event-shape { border-right-width: 0; }
  .window.open-start .event-shape { border-left-width: 0; }
  .window.open-end .event-shape { border-right-width: 0; }
  .bar.open-start .event-shape { border-left-style: dotted; border-top-left-radius: 0; border-bottom-left-radius: 0; }
  .bar.open-end .event-shape { border-right-style: dotted; border-top-right-radius: 0; border-bottom-right-radius: 0; }
  .timeline-event.approximate.point .event-shape { box-shadow: none; outline: 1.5px dashed var(--event-color); outline-offset: 1px; }
  .timeline-event.approximate.bracket .event-shape, .timeline-event.approximate.window .event-shape { border-inline-style: dashed; }
  .timeline-event.approximate.bar .event-shape { border-style: dashed; }
  .timeline-event.uncertain.point .event-shape { background: repeating-linear-gradient(135deg, var(--event-color) 0 2px, var(--bg-1) 2px 3px); }
  .timeline-event.uncertain.bracket .event-shape { background: repeating-linear-gradient(90deg, var(--event-color) 0 3px, transparent 3px 5px) center / 100% 2px no-repeat; }
  .timeline-event.uncertain.bar .event-shape { background-image: repeating-linear-gradient(135deg, transparent, transparent 3px, color-mix(in srgb, var(--text-2) 22%, transparent) 3px, color-mix(in srgb, var(--text-2) 22%, transparent) 5px); }
  /* A proposal is hollow, the way every surface draws one. */
  .timeline-event.suggested.point .event-shape { border: 2px solid var(--event-color); background: var(--bg-1); }
  .timeline-event.suggested.bracket .event-shape, .timeline-event.suggested.window .event-shape { border-inline-style: dotted; opacity: .75; }
  .timeline-event.suggested.bar .event-shape { border-style: dotted; background: color-mix(in srgb, var(--event-color) 10%, var(--bg-1)); }
  .timeline-event.refuted { opacity: .55; }
  .timeline-event.refuted .event-caption, .timeline-event.refuted .card-copy strong { text-decoration: line-through; text-decoration-thickness: 1px; }
  .timeline-event.pinned::before { content: ''; position: absolute; z-index: 3; top: 0; left: calc(50% - 4px); width: 8px; height: 2px; border-radius: 1px; background: var(--accent); pointer-events: none; }
  .timeline-event.chosen.point .event-shape { box-shadow: 0 0 0 2px var(--bg-1), 0 0 0 4px var(--accent); }
  .timeline-event.chosen:not(.point) .event-shape { box-shadow: 0 0 0 1px var(--bg-1), 0 0 0 3px var(--accent); }
  /* The entry held against the selected one. Marked apart rather than as a second
     selection: only one of the two is the one being read. */
  .timeline-event.against .event-shape { outline: 1px dashed var(--text-2); outline-offset: 3px; }
  .event-caption { position: absolute; top: 3px; height: 12px; box-sizing: content-box; overflow: hidden; color: var(--text-1); font-size: 10px; font-weight: 600; line-height: 12px; text-align: left; text-overflow: ellipsis; white-space: nowrap; }
  .event-caption.left { text-align: right; }
  .bracket .event-caption.inside, .window .event-caption.inside { padding: 0 3px; background: var(--bg-1); }
  /* A name inside a span interrupts its line rather than sitting on it, so it reads on
     any tint. */
  .bar .event-caption.inside { padding: 0 4px; border-radius: 3px; background: var(--bg-1); }
  .timeline-event.chosen .event-caption { color: var(--accent); }
  .card-stem { position: absolute; top: 13px; width: 0; border-left: 1px solid color-mix(in srgb, var(--event-color) 65%, transparent); pointer-events: none; }
  .event-card { position: absolute; height: 40px; box-sizing: border-box; display: flex; align-items: center; gap: 7px; padding: 4px 8px; border: 1px solid color-mix(in srgb, var(--event-color) 55%, var(--border)); border-radius: 6px; background: color-mix(in srgb, var(--event-color) 8%, var(--bg-1)); box-shadow: 0 3px 10px color-mix(in srgb, var(--bg-0) 45%, transparent); text-align: left; }
  .timeline-event.chosen .event-card { border-color: var(--accent); }
  .event-card img { width: 32px; height: 30px; flex: 0 0 auto; border-radius: 3px; object-fit: cover; }
  .card-copy { min-width: 0; display: grid; line-height: 1.15; }
  .card-copy strong, .card-copy small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .card-copy strong { font-size: 10px; font-weight: 650; }
  .card-copy small { margin-top: 2px; color: var(--text-3); font: 9px var(--font-mono); }
  .move-grip { display: none; position: absolute; z-index: 3; top: 100%; left: calc(50% - 9px); width: 18px; height: 14px; place-items: center; padding: 0; border: 1px solid var(--border); border-radius: 4px; background: var(--bg-2); color: var(--text-3); cursor: ew-resize; }
  .timeline-event.chosen .move-grip { display: grid; }
  .resize { display: none; position: absolute; z-index: 3; top: 2px; bottom: 2px; width: 7px; padding: 0; border: 0; border-radius: 3px; background: var(--accent); cursor: ew-resize; }
  .timeline-event.chosen .resize { display: block; }
  .resize.start { left: -4px; } .resize.end { right: -4px; }
  .timeline-cluster { position: absolute; z-index: 7; min-width: 26px; height: 16px; margin-top: 1px; padding: 0 6px; border: 1px solid var(--border-strong); border-radius: 999px; background: var(--bg-3); color: var(--text-2); font: 700 9px var(--font-mono); line-height: 14px; transform: translateX(-50%); cursor: pointer; }
  .time-guide { position: absolute; inset: 0; z-index: 30; pointer-events: none; }
  .guide-line { position: absolute; width: 0; border-left: 1px solid color-mix(in srgb, var(--accent) 75%, transparent); }
  .guide-reading { position: absolute; transform: translateX(-50%); padding: 2px 7px; border: 1px solid color-mix(in srgb, var(--accent) 55%, var(--border)); border-radius: 999px; background: var(--bg-1); color: var(--text-1); font: 600 10px var(--font-mono); white-space: nowrap; box-shadow: var(--shadow-1); }
  /* The list under the axis: one row per dated entry of the window, grouped by month
     on the axis's clock, with what each is about, where, on what, and what it still
     waits for. */
  .reading-pane { min-height: 0; overflow: auto; }
  .timeline-list { display: grid; }
  .list-head { position: sticky; top: 0; z-index: 3; display: flex; align-items: center; gap: 10px; padding: 8px 12px; border-bottom: 1px solid var(--border); background: var(--bg-1); }
  .list-head strong { font-size: var(--fs-xs); }
  .list-head small { color: var(--text-3); font-size: 10px; }
  .copy-menu { position: relative; margin-left: auto; }
  .copy-options { position: absolute; z-index: 40; top: calc(100% + 4px); right: 0; display: grid; min-width: 170px; padding: 4px; border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-1); box-shadow: var(--shadow-2); }
  .copy-options button { padding: 6px 8px; border: 0; border-radius: var(--r-sm); background: none; color: var(--text-2); font-size: var(--fs-xs); text-align: left; cursor: pointer; }
  .copy-options button:hover { background: var(--bg-3); color: var(--text-1); }
  .copy-options :global(.put-row) { margin-top: 3px; padding: 7px 8px 6px; border: 0; border-top: 1px solid var(--border); border-radius: 0 0 var(--r-sm) var(--r-sm); background: none; color: var(--text-2); font-size: var(--fs-xs); text-align: left; cursor: pointer; }
  .copy-options :global(.put-row:hover) { background: var(--bg-3); color: var(--text-1); }
  .list-grid { display: grid; padding-bottom: 5px; }
  /* The columns are the ones the window fills (`listTemplate`), set on the grid. */
  .list-row { display: grid; grid-template-columns: var(--list-columns, 150px minmax(200px, 3fr) minmax(70px, 1.1fr) minmax(60px, .9fr) minmax(70px, 1.1fr) minmax(90px, auto)); align-items: center; gap: 10px; padding: 6px 12px; }
  .list-row.headings { padding-block: 5px; color: var(--text-3); font-size: 9px; letter-spacing: .06em; text-transform: uppercase; }
  .list-row.month { display: block; padding: 7px 12px; border-top: 1px solid var(--border); background: var(--bg-2); color: var(--text-2); font-size: var(--fs-xs); font-weight: 650; }
  .list-row.month small { margin-left: 8px; color: var(--text-3); font-weight: 400; }
  .list-row.entry { margin: 2px 6px 0; border: 1px solid transparent; border-radius: var(--r-sm); color: var(--text-2); cursor: pointer; }
  .list-row.entry:hover, .list-row.entry.lit { background: var(--bg-2); }
  .list-row.entry:focus-visible { outline: 2px solid var(--accent); outline-offset: 1px; }
  .list-row.entry.chosen { border-color: var(--accent); background: var(--accent-soft); }
  .list-row.entry.against { border-color: var(--text-3); border-style: dashed; }
  .list-date, .list-links { min-width: 0; overflow: hidden; font-size: var(--fs-xs); text-overflow: ellipsis; white-space: nowrap; }
  .list-date { color: var(--text-1); font-variant-numeric: tabular-nums; }
  .list-links { color: var(--text-3); }
  .list-copy { min-width: 0; display: flex; align-items: center; gap: 7px; }
  .list-copy strong { min-width: 0; overflow: hidden; color: var(--text-1); font-size: var(--fs-sm); font-weight: 600; text-overflow: ellipsis; white-space: nowrap; }
  .list-flags { display: flex; gap: 4px; justify-content: flex-end; }
  .list-flags em { padding: 1px 6px; border: 1px solid var(--border); border-radius: 999px; color: var(--text-3); font-size: 9px; font-style: normal; white-space: nowrap; }
  .list-flags em.suggested { border-style: dashed; color: var(--text-2); }
  .list-flags em.assessed { border-color: transparent; background: var(--bg-3); color: var(--text-2); }
  .list-flags em.refuted { text-decoration: line-through; }
  .list-empty { margin: 0; padding: 14px 12px; color: var(--text-3); font-size: var(--fs-xs); }
  .sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }
  /* The mark and the row of the entry under the pointer light each other. */
  .timeline-event.lit .event-shape { box-shadow: 0 0 0 2px var(--bg-1), 0 0 0 4px color-mix(in srgb, var(--accent) 45%, transparent); }
  .timeline-event.lit .event-caption { color: var(--accent); }
  .entry-host { margin: 4px 0 10px; padding: 9px 10px 7px; border: 1px solid var(--border); border-radius: var(--r-md); background: var(--bg-1); }
  .blank-line { width: min(860px, 62vw); margin-top: 14px; text-align: left; }
  .blank-line .entry-host { margin: 0; }
  .split { position: relative; height: 12px; cursor: row-resize; touch-action: none; }
  .split::before { content: ''; position: absolute; top: 4px; left: calc(50% - 22px); width: 44px; height: 4px; border-radius: 2px; background: var(--border-strong); }
  .split:hover::before, .split:focus-visible::before { background: var(--accent); }
  .split:focus-visible { outline: none; }
  /* Under the axis, so the axis stays where it was when the strip arrives. */
  .overview-card { display: grid; grid-template-columns: var(--gutter) minmax(500px, 1fr); min-height: 84px; margin-top: 10px; }
  .overview-title { display: grid; align-content: center; gap: 2px; padding: 10px 12px; border-right: 1px solid var(--border); }
  .overview-title > span { font-size: var(--fs-xs); font-weight: 700; }
  .overview-title small { color: var(--text-3); font-size: 9px; }
  .overview-title .capped { color: var(--warn); }
  .overview-counts { display: flex; flex-wrap: wrap; gap: 3px; margin-top: 3px; }
  .overview-counts span { padding: 1px 4px; border-radius: 2px; background: var(--bg-3); color: var(--text-3); font-size: 8px; }
  .density-bars { position: relative; min-width: 500px; height: 68px; margin: 8px 10px; overflow: hidden; border-radius: 3px; background: color-mix(in srgb, var(--bg-2) 40%, transparent); cursor: crosshair; }
  /* One column per bin, as wide as the bin, stacked by category — a histogram, which
     is only readable because the bins are cut as fine as they can be drawn. The floor
     keeps a lone day visible and clickable at a scale where a day is under a pixel.

     Above the brush, and only the column answers the pointer. Underneath it, a column
     the window covered could not be clicked at all: the surface you drag the brush by
     took the press, so clicking a bar in view did nothing and nudging it moved the
     window instead. The empty height over a short column stays part of that surface. */
  .density-bucket { position: absolute; z-index: 6; bottom: 17px; height: 46px; min-width: 2px; display: flex; align-items: end; border: 0; background: none; pointer-events: none; }
  .density-stack { width: 100%; display: flex; flex-direction: column-reverse; overflow: hidden; border-radius: 1px 1px 0 0; opacity: .85; cursor: pointer; pointer-events: auto; }
  .density-stack i { display: block; min-height: 1px; }
  .density-stack i.statement { background: var(--track-statement); }
  .density-stack i.media { background: var(--track-media); }
  .density-stack i.case_activity { background: var(--track-activity); }
  .density-bucket:hover .density-stack { opacity: 1; box-shadow: 0 0 0 1px var(--accent); }
  .density-baseline { position: absolute; z-index: 3; right: 0; bottom: 16px; left: 0; border-top: 1px solid var(--border-strong); pointer-events: none; }
  .overview-rule { position: absolute; z-index: 1; top: 0; bottom: 16px; border-left: 1px solid var(--border); pointer-events: none; }
  /* Centred on the period it names, so the name sits under its own bar. The two
     outermost lean inward instead, or a name wider than its slot would be clipped by
     the edge of the minimap. */
  .overview-tick { position: absolute; z-index: 7; bottom: 2px; color: var(--text-3); font: 8px var(--mono); text-align: center; white-space: nowrap; pointer-events: none; }
  .overview-tick.start { text-align: left; }
  .overview-tick.end { text-align: right; }
  .overview-shade { position: absolute; z-index: 4; top: 0; bottom: 16px; background: color-mix(in srgb, var(--bg-1) 62%, transparent); pointer-events: none; }
  .overview-window { position: absolute; z-index: 5; inset: 3px auto 16px; min-width: 8px; border: 1px solid color-mix(in srgb, var(--accent) 74%, transparent); border-radius: 3px; background: color-mix(in srgb, var(--accent) 5%, transparent); }
  .overview-drag { position: absolute; inset: 0 5px; padding: 0; border: 0; background: none; cursor: grab; }
  .overview-handle { position: absolute; z-index: 2; top: 5px; bottom: 5px; width: 5px; padding: 0; border: 0; border-radius: 2px; background: var(--accent); cursor: ew-resize; }
  .overview-handle.start { left: -3px; } .overview-handle.end { right: -3px; }
  .holding-card { margin-top: 12px; }
  .holding-card summary { display: flex; justify-content: space-between; align-items: center; padding: 11px 14px; cursor: pointer; }
  .holding-card summary span { display: inline-flex; align-items: center; gap: 7px; font-size: var(--fs-sm); font-weight: 700; }
  .holding-card summary strong { min-width: 24px; padding: 2px 6px; border-radius: 999px; background: var(--bg-3); color: var(--text-3); font-size: var(--fs-xs); text-align: center; }
  .holding-note { margin: -5px 14px 9px; color: var(--text-3); font-size: var(--fs-xs); }
  .holding-list { display: grid; grid-template-columns: repeat(auto-fill, minmax(250px, 1fr)); gap: 6px; padding: 0 12px 12px; }
  .holding-list button { display: grid; grid-template-columns: auto minmax(0,1fr) auto; align-items: center; gap: 8px; padding: 8px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-2); text-align: left; cursor: pointer; }
  .holding-list button > span:nth-child(2) { display: grid; min-width: 0; }
  .holding-list strong, .holding-list small { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .holding-list strong { font-size: var(--fs-xs); }
  .holding-list small { color: var(--text-3); font-size: 9px; }
  .holding-list p { margin: 0; padding: 8px; color: var(--text-3); font-size: var(--fs-xs); }
  .load-more { display: flex; margin: 14px auto 0; }
  .loading-line { position: sticky; bottom: 0; height: 2px; margin-top: -2px; background: linear-gradient(90deg, transparent, var(--accent), transparent); animation: pulse 1.2s ease-in-out infinite; }
  @keyframes pulse { 50% { opacity: .35; } }
  .blank-state { height: 100%; min-height: 340px; display: grid; place-content: center; justify-items: center; gap: 8px; color: var(--text-3); text-align: center; }
  .blank-state h2 { margin: 0; color: var(--text-1); font-size: var(--fs-md); font-weight: 600; }
  .blank-state p { max-width: 360px; margin: 0 0 6px; }
  .text-button { padding: 0; border: 0; background: none; color: var(--accent); font: inherit; text-decoration: underline; text-underline-offset: 2px; cursor: pointer; }
  .inspector { min-height: 0; display: flex; flex-direction: column; border-left: 1px solid var(--border); background: color-mix(in srgb, var(--bg-1) 97%, transparent); }
  .inspector > header { display: flex; align-items: center; gap: 7px; min-height: 45px; padding: 0 13px; border-bottom: 1px solid var(--border); color: var(--text-3); font-size: 10px; font-weight: 700; text-transform: uppercase; letter-spacing: .08em; }
  .inspector > header button { display: grid; margin-left: auto; padding: 4px; border: 0; background: none; color: var(--text-3); cursor: pointer; }
  .inspector-body { min-height: 0; overflow: auto; padding: 16px; }
  .inspector-loading { margin: -7px 0 9px; color: var(--text-3); font-size: 9px; }
  .from-file { margin: -6px 0 12px; }
  .date-change { margin-top: 8px; }
  .date-edit { display: grid; gap: 8px; margin-top: 8px; padding: 10px; border: 1px solid var(--accent); border-radius: var(--r-sm); background: var(--bg-2); }
  .date-edit-acts { display: flex; justify-content: flex-end; gap: 6px; }
  .item-kind { color: var(--accent); font-size: 9px; font-weight: 800; letter-spacing: .08em; text-transform: uppercase; }
  .inspector h2 { margin: 4px 0 16px; font-size: 17px; line-height: 1.3; }
  .date-reading { display: flex; gap: 9px; padding: 10px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); }
  .date-reading :global(> svg) { color: var(--accent); }
  .date-reading div { min-width: 0; display: grid; }
  .date-reading strong, .date-reading code { overflow-wrap: anywhere; }
  .date-reading strong { font-size: var(--fs-xs); }
  .date-reading code { margin-top: 3px; color: var(--text-3); font-size: 9px; }
  .date-reading small { margin-top: 3px; color: var(--text-3); font-size: 9px; }
  .date-reading .as-stated { color: var(--text-2); }
  .date-reading.plain { padding: 0; border: 0; background: none; }
  .date-more { margin-top: 14px; border-top: 1px solid var(--border); }
  .date-more > summary { padding: 9px 0 3px; color: var(--text-3); font-size: 10px; cursor: pointer; }
  .date-more[open] > summary { color: var(--text-2); }
  .date-more .temporal-facts { margin-top: 10px; }
  /* The measurement between two entries. The figure reads first, what it rests on
     under it, and every caveat the reading carries below that — a gap printed bare is
     true and misleading in the same breath. */
  .pair { display: grid; gap: 3px; margin-top: 10px; padding: 10px; border: 1px solid var(--border-strong); border-radius: var(--r-sm); background: var(--bg-2); }
  .pair header { display: flex; align-items: center; gap: 6px; color: var(--text-3); font-size: 9px; }
  .pair header span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
  .pair header button { display: grid; margin-left: auto; padding: 2px; border: 0; background: none; color: var(--text-3); cursor: pointer; }
  .pair header button:hover { color: var(--text-1); }
  .pair > strong { font-size: var(--fs-sm); font-variant-numeric: tabular-nums; }
  .pair > small { color: var(--text-2); font-size: var(--fs-xs); }
  .pair .caveat { color: var(--text-3); font-size: 9px; line-height: 1.4; }
  .measure-hint { margin: 8px 0 0; color: var(--text-3); font-size: 9px; }
  .badges { display: flex; flex-wrap: wrap; gap: 4px; margin-top: 10px; }
  .badges span { padding: 3px 6px; border: 1px solid var(--border); border-radius: 999px; color: var(--text-3); font-size: 9px; text-transform: capitalize; }
  .warning { padding: 8px; border-radius: var(--r-sm); background: var(--danger-soft); color: var(--danger); font-size: var(--fs-xs); }
  .axis-edit-help { margin: 10px 0 0; color: var(--text-3); font-size: var(--fs-xs); }
  dl { display: grid; gap: 8px; margin: 16px 0 0; }
  dl div { display: flex; justify-content: space-between; gap: 8px; }
  dt { color: var(--text-3); font-size: var(--fs-xs); } dd { margin: 0; font-size: var(--fs-xs); }
  .temporal-facts { padding-bottom: 13px; border-bottom: 1px solid var(--border); }
  .temporal-facts dd { color: var(--text-2); text-transform: capitalize; }
  .inspector-note, .inspector-connections { display: grid; gap: 5px; margin-top: 14px; }
  .inspector-note h3, .inspector-connections h3 { margin: 0; color: var(--text-3); font-size: 9px; text-transform: uppercase; letter-spacing: .07em; }
  .inspector-note p, .inspector-note blockquote { margin: 0; color: var(--text-2); font-size: var(--fs-xs); line-height: 1.45; overflow-wrap: anywhere; }
  .inspector-note blockquote { padding-left: 9px; border-left: 2px solid var(--border-strong); }
  .inspector-connections h3:not(:first-child) { margin-top: 7px; }
  .inspector-connections button { display: grid; grid-template-columns: minmax(0, 1fr) auto auto; align-items: center; gap: 6px; padding: 7px 8px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-2); text-align: left; cursor: pointer; }
  .inspector-connections button:hover { border-color: var(--border-strong); }
  .inspector-connections button span { overflow: hidden; color: var(--text-1); font-size: var(--fs-xs); text-overflow: ellipsis; white-space: nowrap; }
  .inspector-connections button small { color: var(--text-3); font-size: 9px; text-transform: capitalize; }
  .track-item-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 5px; margin-top: 14px; padding-top: 12px; border-top: 1px solid var(--border); }
  .track-item-actions h3 { grid-column: 1 / -1; margin: 0 0 2px; color: var(--text-3); font-size: 9px; text-transform: uppercase; letter-spacing: .07em; }
  .track-item-actions button { display: inline-flex; align-items: center; gap: 5px; padding: 6px 7px; border: 1px solid var(--border); border-radius: var(--r-sm); background: var(--bg-2); color: var(--text-2); font-size: 10px; cursor: pointer; }
  .inspector footer { display: flex; justify-content: flex-end; gap: 5px; padding: 12px; border-top: 1px solid var(--border); }
  .timeline-tooltip { position: fixed; z-index: 100; width: 270px; display: grid; gap: 3px; padding: 9px 10px; border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-1); box-shadow: var(--shadow-2); color: var(--text-2); pointer-events: none; }
  .timeline-tooltip strong { color: var(--text-1); font-size: var(--fs-xs); }
  .timeline-tooltip span { font: 10px var(--mono); }
  .timeline-tooltip small { color: var(--text-3); font-size: 9px; text-transform: capitalize; }
  .timeline-tooltip small.sentence { text-transform: none; }
  /* Over the pointer, above the tooltip it replaces: a hover reading and a menu about
     the same entry cannot both be answered, so the menu is the one on top. */
  .item-menu { position: fixed; z-index: 110; width: 196px; padding: 6px; border: 1px solid var(--border-strong); border-radius: var(--r-md); background: var(--bg-1); box-shadow: var(--shadow-2); }
  .item-menu .meta { margin: 2px 6px 5px; overflow: hidden; color: var(--text-3); font-size: 10px; text-overflow: ellipsis; white-space: nowrap; }
  .item-menu ul { list-style: none; margin: 0; padding: 0; }
  .item-menu button { display: flex; width: 100%; align-items: center; gap: 7px; padding: 6px; border: 0; border-radius: var(--r-sm); background: none; color: var(--text-2); font-size: var(--fs-xs); text-align: left; cursor: pointer; }
  .item-menu button:hover:not(:disabled) { background: var(--bg-3); color: var(--text-1); }
  .item-menu button:disabled { color: var(--text-3); cursor: default; }
  :global(.timeline-tool button:focus-visible), .axis-ruler:focus-visible, .track-canvas:focus-visible, .density-bars:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
  @media (max-width: 1160px) {
    .timeline-grid.inspecting { grid-template-columns: minmax(0, 1fr) 250px; }
  }
  @media (max-width: 760px) {
    .timeline-bar { padding-inline: 14px; }
    .range { flex: 1 1 100%; }
    .range-face { flex: 1; }
    .chronology { padding: 12px 14px 22px; }
    .timeline-grid, .timeline-grid.inspecting { position: relative; grid-template-columns: minmax(0, 1fr); }
    .inspector { position: absolute; z-index: 30; right: 0; bottom: 0; top: 0; width: min(310px, 88vw); box-shadow: -12px 0 32px color-mix(in srgb, var(--bg-0) 70%, transparent); }
    .list-row { grid-template-columns: 110px minmax(0, 1fr) auto; }
    .list-row .list-links, .list-row.headings > :nth-child(n + 3):not(:last-child) { display: none; }
  }
</style>
