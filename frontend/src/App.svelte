<script>
  import { onDestroy, untrack } from 'svelte';
  import {
    uiState,
    initSession,
    caseState,
    reloadCase,
    reloadCaseSoon,
    toast,
    updateState,
    updatesState,
    prefs,
    checkForUpdatesOnStart,
    toggleTheme,
    appInfo,
    keepOnboarding,
    openCase,
    sessionStarted,
  } from './lib/state.svelte.js';
  import { api } from './lib/api.js';
  import { updateBadges } from './lib/staleness.js';
  import { startEvents, onEvent } from './lib/events.js';
  import { rereadOpenNotesSoon } from './lib/notes/noteDoc.svelte.js';
  import { onPairingAsked, onSceneProof } from './lib/extBridge.js';
  import { takeSceneProof } from './lib/extSceneProof.js';
  import {
    CASE_WORKSPACE,
    HOME_WORKSPACE,
    WORKSPACES,
    TOOL_LABELS,
    TOOL_HOVERS,
    sidebarOpenForWorkspace,
    workspaceOf,
    toolFromHash,
  } from './lib/workspaces.js';
  import { readSolo, splitHash } from './lib/hash.js';
  import { readShown } from './lib/showLink.js';
  import { showTarget } from './lib/plugins/show.js';
  import { caseShown, installBackButton, onAskedLink, showTool } from './lib/backButton.js';
  import { landingFor } from './lib/guide.js';
  import { openExtensionSettings, openGuide, openIssueReport, openTodo } from './lib/navigate.js';
  import { todoHintAt, todoHintGiven } from './lib/sceneHints.js';
  import { listenToGuide } from './lib/guideWindow.js';
  import { pointing, showInApp, stopPointing } from './lib/showInApp.svelte.js';
  import { openFindExample } from './lib/findExample.js';
  import { leaveFullscreen } from './lib/fullscreen.js';
  import { startSupportBeat } from './lib/supportBeat.js';
  import {
    answerLater,
    answerSupport,
    hostSupportCard,
    noteDayOfUse,
    noteQuietDay,
    supportCard,
  } from './lib/supportAsk.svelte.js';
  import { createToolLoader } from './lib/toolLoader.js';
  import { ink } from './lib/motion/ink.js';
  import { loadEntityTypes } from './lib/entityTypes.svelte.js';
  import Icon from './components/Icon.svelte';
  import Logo from './components/Logo.svelte';
  import Wordmark from './components/Wordmark.svelte';
  import CaseSwitcher from './components/CaseSwitcher.svelte';
  import CaseSidebar from './components/CaseSidebar.svelte';
  import ScoutBubble from './components/ScoutBubble.svelte';
  import SidebarToggle from './components/SidebarToggle.svelte';
  import Coachmark from './components/Coachmark.svelte';
  import Toasts from './components/Toasts.svelte';
  import UpdateModal from './components/UpdateModal.svelte';
  import UpdateRestart from './components/UpdateRestart.svelte';
  import { announceRestart, prepareIfTicked, restart } from './lib/selfUpdateState.svelte.js';
  import DetectActivity from './components/DetectActivity.svelte';
  import GeolocatingPill from './components/GeolocatingPill.svelte';
  import PlateActivity from './components/PlateActivity.svelte';
  import SaveButton from './components/saves/SaveButton.svelte';
  import JoinWork from './components/saves/JoinWork.svelte';
  import { closeJoin, joined, saves } from './lib/saves.svelte.js';
  import { plateExport } from './lib/plate/exportRun.svelte.js';
  import WorkspaceStopped from './components/WorkspaceStopped.svelte';
  import ToolHost from './components/ToolHost.svelte';
  import NoteBar from './components/NoteBar.svelte';
  import MoveDialog from './components/MoveDialog.svelte';
  import CommandPalette from './components/CommandPalette.svelte';
  import GuideDialog from './components/GuideDialog.svelte';
  import SupportDialog from './components/SupportDialog.svelte';
  import SupportAsk from './components/SupportAsk.svelte';
  import Onboarding from './components/Onboarding.svelte';
  import { closedThisStart, onStart } from './lib/onboarding.js';
  import CaseChangeGuard from './components/CaseChangeGuard.svelte';
  import { isPaletteKey } from './lib/commandPalette.js';
  import { filedToast, workFolder } from './lib/folders.js';
  import { captureToastAction } from './lib/notes/panelPuts.js';
  import { isNoteKey } from './lib/noteHere.svelte.js';
  import { noteDock, setDockOpen } from './lib/notes/noteDock.svelte.js';
  import { readStatus, stoppedBecause } from './lib/workspace.js';
  import { analysisSearch, leaveAnalysisView } from './lib/analysisSearch.svelte.js';
  import { syncPlugins } from './lib/plugins/host.svelte.js';

  /** The rail's stages and the tabs the pictured guide frames on their own (lib/guide.js). */
  const RAIL_GUIDES = { collect: 'rail.collect', map: 'rail.map', compose: 'rail.compose' };
  const TAB_GUIDES = { media: 'tab.media', satellite: 'tab.satellite', compare: 'tab.compare', horizon: 'tab.horizon', plate: 'tab.plate', notebook: 'tab.notebook' };

  // The rail holds the pipeline workspaces (docs/UI.md §3); tools are tabs
  // inside them. Three workspaces sit apart from the stages: home, the mark in
  // the topbar, which is where the app opens and is not a stage either; the case,
  // under the stages, which is what they file into; and Settings, the gear in the
  // topbar, which is app plumbing and not part of the working flow at all.
  const TOOLS = [
    { id: 'overview', label: TOOL_LABELS.overview, load: () => import('./tools/Overview.svelte') },
    { id: 'board', label: TOOL_LABELS.board, load: () => import('./tools/Board.svelte') },
    { id: 'graph', label: TOOL_LABELS.graph, load: () => import('./tools/Graph.svelte') },
    { id: 'wall', label: TOOL_LABELS.wall, load: () => import('./tools/Wall.svelte') },
    { id: 'timeline', label: TOOL_LABELS.timeline, load: () => import('./tools/Timeline.svelte') },
    { id: 'sheet', label: TOOL_LABELS.sheet, load: () => import('./tools/Sheet.svelte') },
    { id: 'media', label: TOOL_LABELS.media, load: () => import('./tools/MediaLibrary.svelte') },
    { id: 'files', label: TOOL_LABELS.files, load: () => import('./tools/Files.svelte') },
    { id: 'reverse', label: TOOL_LABELS.reverse, load: () => import('./tools/ReverseSearch.svelte') },
    { id: 'inspect', label: TOOL_LABELS.inspect, load: () => import('./tools/Inspector.svelte') },
    { id: 'collage', label: TOOL_LABELS.collage, load: () => import('./tools/Collage.svelte') },
    { id: 'satellite', label: TOOL_LABELS.satellite, load: () => import('./tools/Satellite.svelte') },
    { id: 'compare', label: TOOL_LABELS.compare, load: () => import('./tools/Compare.svelte') },
    { id: 'detect', label: TOOL_LABELS.detect, load: () => import('./tools/Detect.svelte') },
    { id: 'horizon', label: TOOL_LABELS.horizon, load: () => import('./tools/Horizon.svelte') },
    { id: 'landmarks', label: TOOL_LABELS.landmarks, load: () => import('./tools/Landmarks.svelte') },
    { id: 'coordinates', label: TOOL_LABELS.coordinates, load: () => import('./tools/Coordinates.svelte') },
    { id: 'proof', label: TOOL_LABELS.proof, load: () => import('./tools/ProofComposer.svelte') },
    { id: 'post', label: TOOL_LABELS.post, load: () => import('./tools/PostComposer.svelte') },
    { id: 'plate', label: TOOL_LABELS.plate, load: () => import('./tools/MapPlate.svelte') },
    { id: 'notebook', label: TOOL_LABELS.notebook, load: () => import('./tools/Notebook.svelte') },
  ];
  const ALL_TOOLS = [
    ...TOOLS,
    { id: 'settings', label: TOOL_LABELS.settings, load: () => import('./tools/Settings.svelte') },
  ];
  // Settings is the only place anything can be updated from, and it sits out of
  // the working flow — so a dot on its icon is how the app mentions it at all.
  let badges = $derived(updateBadges(updatesState, prefs.updateDismissedVersion));

  const loader = createToolLoader(Object.fromEntries(ALL_TOOLS.map((tool) => [tool.id, tool.load])));
  let toolComponents = $state.raw({});
  let toolErrors = $state.raw({});
  const TOOL_IDS = ALL_TOOLS.map((t) => t.id);
  const toolLabel = (id) => ALL_TOOLS.find((t) => t.id === id)?.label ?? id;
  // Name the tab the `?` will answer about, so the press is not a leap into a document.
  const guideTitle = $derived(
    landingFor(uiState.tool).tool ? `Guide: ${toolLabel(uiState.tool)}` : 'Read the guide'
  );

  // deep links: tool ids (#media, #proof, …) plus workspace aliases
  // (#compose, #compose/post) — see lib/workspaces.js
  const fromHash = toolFromHash(location.hash, TOOL_IDS);
  if (fromHash) uiState.tool = fromHash;
  // The app owns the route; a tool may keep its own place in the query after it
  // (the map's view, the folder Files is in). Each switch of tool is an entry, so the
  // browser's Back and Forward walk the tools, and inside them the places the
  // analyst went to (lib/backButton.js).
  onDestroy(installBackButton(TOOL_IDS));
  // the guide in a tab of its own opens tools here, in the tab it was detached from
  onDestroy(
    listenToGuide({
      tools: TOOL_IDS,
      open: (id) => {
        uiState.guide = null;
        uiState.tool = id;
      },
      report: () => {
        uiState.guide = null;
        openIssueReport();
      },
      example: () => {
        uiState.guide = null;
        openFindExample();
      },
      show: showInApp,
    })
  );
  let firstShow = true;
  $effect(() => {
    const tool = uiState.tool;
    untrack(() => showTool(tool, { first: firstShow, solo }));
    firstShow = false;
  });
  $effect(() => {
    caseState.current?.id;
    untrack(caseShown);
  });
  /**
   * A tab opened to hold one tool and nothing else (`lib/hash.js`).
   *
   * Read once, at load, because it describes the tab rather than a state the
   * app moves through: the way out of it is the address, which is the same way
   * in. Everything it takes away belongs to getting *somewhere else* — the
   * workspace rail, the case bar, the tab strip, the case sidebar — and a
   * second screen showing one map is already somewhere.
   */
  const solo = readSolo(splitHash(location.hash).params);
  /** The app's bars put away: in a tab of its own, or while a tool's focus gives its page the whole window. */
  const bare = $derived(solo || uiState.focusMode);
  // Map windows are numbered per window, and the one that opened the app is the
  // first: a window that was detached carries its own number in the address and
  // leaves the count alone (tools/Satellite.svelte).
  if (!splitHash(location.hash).params.has('w')) {
    try {
      localStorage.setItem('azimut:mapWindows', '1');
    } catch { /* a locked-down profile only loses the numbering */ }
  }

  // A frozen reading belongs to the surface that captured it. Carrying a Graph
  // snapshot into Board made the capture look like an incomplete second case and
  // could leave a hidden Details id waiting for the next live read. Changing tools
  // is therefore leaving the snapshot; live recipes still share their question.
  $effect(() => {
    for (const view of [analysisSearch.catalog.activeView, analysisSearch.timeline.activeView]) {
      if (view?.mode !== 'snapshot' || uiState.tool === view.surface) continue;
      leaveAnalysisView(caseState.current?.id, view.surface, { clear: true });
    }
  });

  // Workspace navigation: clicking a workspace returns to its last-used tab.
  const activeWs = $derived(workspaceOf(uiState.tool));
  const lastTool = $state({});
  const sidebarOpenByWorkspace = $state({});
  let previousTool = null;
  $effect(() => {
    const ws = workspaceOf(uiState.tool);
    if (ws) lastTool[ws.id] = uiState.tool;
  });
  $effect(() => {
    const nextTool = uiState.tool;
    const previousWs = workspaceOf(previousTool);
    const nextWs = workspaceOf(nextTool);
    if (nextWs && previousWs?.id !== nextWs.id) {
      uiState.sidebarOpen = sidebarOpenForWorkspace(nextWs.id, sidebarOpenByWorkspace);
    }
    previousTool = nextTool;
  });
  // Opened from elsewhere (a toast's Show, Go to's To geolocate, `openTodo`), the
  // sidebar stays open in this workspace, as one opened by its toggle does. After
  // the switch above, so a workspace's own default is read first.
  $effect(() => {
    if (!uiState.sidebarOpen) return;
    untrack(() => {
      const ws = workspaceOf(uiState.tool);
      if (ws) sidebarOpenByWorkspace[ws.id] = true;
    });
  });
  // A tool that holds the screen is left with it. Its host is hidden as soon as
  // another tool is picked, and a hidden fullscreen element blacks the screen
  // out with the new tool behind it. Every way across lands here: a toast's
  // action, Open in…, a candidate sent to Compare.
  $effect(() => {
    uiState.tool;
    leaveFullscreen();
  });
  function openWorkspace(ws) {
    uiState.tool = lastTool[ws.id] ?? ws.tools[0];
  }

  // ── Add event, from wherever the analyst is ──────────────────────────────────
  /** A frozen reading takes no new event, and says so rather than hiding the pencil:
   *  a control that is visible and unusable teaches something. */
  const noteFrozen = $derived(
    (['board', 'graph'].includes(uiState.tool) && Boolean(analysisSearch.catalog.snapshotId)) ||
      (uiState.tool === 'timeline' && Boolean(analysisSearch.timeline.snapshotId))
  );
  const noteTitle = $derived(
    noteFrozen ? 'A frozen snapshot takes no new event. Leave it to add one.' : 'Add event about what is on screen (Alt+N)'
  );
  function toggleNote() {
    if (!caseState.current || noteFrozen) return;
    // The Timeline already has its line under the axis: the pencil goes there.
    if (uiState.tool === 'timeline') {
      uiState.noting = false;
      uiState.timelineLineFocus += 1;
      return;
    }
    uiState.noting = !uiState.noting;
  }
  function onGlobalKey(event) {
    if (isPaletteKey(event)) {
      event.preventDefault();
      if (event.target?.closest?.('[role="alertdialog"]')) return;
      if (paletteOpen || !event.target?.closest?.('[role="dialog"]')) paletteOpen = !paletteOpen;
      return;
    }
    if (!isNoteKey(event)) return;
    event.preventDefault();
    toggleNote();
  }
  function toggleSidebar() {
    const open = !uiState.sidebarOpen;
    const ws = workspaceOf(uiState.tool);
    if (ws) sidebarOpenByWorkspace[ws.id] = open;
    uiState.sidebarOpen = open;
  }

  let paletteOpen = $state(false);
  let supportOpen = $state(false);

  // The heart on Tip beats once every ten minutes the app is in sight
  // (lib/supportBeat.js) until Support is opened this session. Settings › General
  // can stop it, and reduced motion never starts it. Each beat re-mounts the heart,
  // so its animation plays once a beat whatever happened to the last one.
  let supportSeen = $state(false);
  let supportBeats = $state(0);
  const lessMotion = globalThis.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches === true;
  $effect(() => {
    if (!prefs.supportHeartbeat || supportSeen || lessMotion) return;
    return startSupportBeat({ beat: () => (supportBeats += 1) });
  });

  function openSupport() {
    answerLater(); // the tip is in there, so its card goes home
    supportOpen = true;
    supportSeen = true;
  }

  // The tip card, once a version under Tip, after finished work (lib/supportAsk.svelte.js).
  // Only the top bar can hold it: a map window or a page in focus has none. The heart
  // beats as the card comes out of it and again as it goes home, and once it has
  // asked, the heart's ten-minute beat rests for the session as it does after Support.
  $effect(() => {
    if (bare) return;
    return hostSupportCard();
  });
  let cardWasOpen = false;
  $effect(() => {
    const open = supportCard.open;
    if (open === cardWasOpen) return;
    cardWasOpen = open;
    untrack(() => {
      if (open) supportSeen = true;
      if (!lessMotion) supportBeats += 1;
    });
  });
  // The update pop-up and What's new have the day to themselves.
  $effect(() => {
    if (uiState.onboarding || updateState.show) untrack(() => noteQuietDay());
  });

  // The first scene ever kept points once at where it waits (lib/sceneHints.js): the
  // sidebar's toggle while it is closed, its To-do tab while it shows another view.
  // With the To-do on screen, the bars put away or a video full screen, there is
  // nothing to point at, and a later scene asks again.
  let sidebarToggle = $state(null);
  let todoPointer = $state.raw(null); // { anchor, within }
  $effect(() => {
    if (!uiState.todoHint) return;
    untrack(() => {
      uiState.todoHint = false;
      const at = bare || document.fullscreenElement ? null : todoHintAt(uiState.sidebarOpen, uiState.sidebarView);
      const anchor = at === 'toggle'
        ? sidebarToggle
        : at === 'tab' ? document.querySelector('aside.sidebar [role="tab"][data-view="todo"]') : null;
      if (!anchor) return;
      todoHintGiven();
      todoPointer = { anchor, within: at === 'tab' ? anchor.closest('aside.sidebar') : null };
    });
  });
  // and goes once what it points at moves: the sidebar opened or shut, another view,
  // tool or case. Read as one value, so a case reloaded under it is no move.
  const pointedFrom = $derived(`${uiState.sidebarOpen} ${uiState.sidebarView} ${uiState.tool} ${caseState.current?.id}`);
  $effect(() => {
    void pointedFrom;
    untrack(() => (todoPointer = null));
  });

  // Tools mount lazily on first visit, then stay mounted (hidden via CSS) so
  // unsaved editor state — a half-composed proof, a collage in progress —
  // survives switching tabs to grab another capture or media.
  const visited = $state({ [uiState.tool]: true });
  async function ensureTool(id) {
    try {
      const component = await loader.load(id);
      toolComponents = { ...toolComponents, [id]: component };
      if (toolErrors[id]) toolErrors = { ...toolErrors, [id]: null };
    } catch (error) {
      toolErrors = { ...toolErrors, [id]: error?.message ?? 'Could not load this tool' };
    }
  }
  $effect(() => {
    const id = uiState.tool;
    visited[id] = true;
    void ensureTool(id);
  });

  // A workspace that can't be worked in replaces the app rather than letting
  // every tool fail one request at a time: a folder that is gone, or one
  // another Azimut holds. The backend refuses case work in both states and
  // touches neither folder, so what is left to do is explain and offer the way
  // out.
  // A newcomer opens on the welcome and the tour, someone who knows Azimut on what
  // their new version brings (lib/onboarding.js), once the case list says which they
  // are. A map window opened on its own is part of a session already under way, so it
  // never does.
  let guideButton = $state(null);
  function onboardOnStart() {
    if (solo || uiState.onboarding) return;
    const version = appInfo.version;
    uiState.onboarding = onStart({
      tour: prefs.tour,
      seen: prefs.whatsNewSeen,
      version,
      hasCases: caseState.list.length > 0,
      closed: closedThisStart(version),
    });
  }
  function onboarded({ guide = false, create = false } = {}) {
    uiState.onboarding = null;
    if (guide) openGuide(guide === true ? uiState.tool : guide);
    if (create) {
      // the front door's own field, where a first case is named
      uiState.tool = 'overview';
      requestAnimationFrame(() => document.getElementById('home-case-name')?.focus());
    }
  }

  let workspaceStopped = $state(null);
  readStatus()
    .then((status) => {
      workspaceStopped = stoppedBecause(status);
    })
    .catch(() => {});

  // The entity vocabulary: types, families, icons and the fields a form is built
  // from. It is code rather than case data, so it is fetched once here and shared —
  // and asking at startup is what keeps a row from painting under a fallback icon
  // before the first surface that needs the registry happens to ask for it.
  loadEntityTypes();

  // Load the case list and reopen the last-used case (survives reloads), then
  // — once preferences have landed — see what is behind: the app, the
  // downloaders, the capture extension. The check reads prefs.updateCheckOnStart
  // and the bundled extension version, so it must follow initSession, which
  // loads them.
  // A tab opened on one thing (`lib/showLink.js`): its case first, then what it names.
  const askedFor = solo ? null : readShown(location.hash);
  const startupCaseId = solo ? splitHash(location.hash).params.get('case') : askedFor?.caseId ?? null;
  async function showAsked({ caseId, target }) {
    if (caseId && caseState.current?.id !== caseId && !(await openCase(caseId).catch(() => false))) {
      toast('Stayed in this case', 'info');
      return;
    }
    const { shown, reason } = await showTarget(target);
    if (!shown) toast(`Not shown: ${reason}`, 'warn');
  }
  // the same tab asked for another thing: its address changes and nothing loads
  onDestroy(onAskedLink((hash) => {
    const next = solo ? null : readShown(hash);
    if (next) sessionStarted().then(() => showAsked(next));
    return Boolean(next);
  }));
  initSession(startupCaseId)
    .catch((error) => {
      if (startupCaseId) {
        toast(`Could not open this ${solo ? 'map' : 'link'}'s case: ${error?.message ?? 'case not found'}`, 'danger', 8000);
      }
    })
    .finally(async () => {
      if (askedFor) await showAsked(askedFor);
      onboardOnStart();
      // a day Azimut was used, counted by its main tab once the settings are read
      if (!solo) noteDayOfUse();
      announceRestart();
      // the box's download follows the check it rides on (lib/selfUpdateState.svelte.js)
      checkForUpdatesOnStart().then(prepareIfTicked);
      // The plugins switched on, mounted over the tools once the case is read. A tab
      // holding one map is part of a session whose main tab already has them.
      if (!solo) syncPlugins();
    });

  // Live nudges from our own backend (SSE, same-origin — still local-first):
  // the capture extension files screenshots while this tab just sits here, and
  // they must show up without a reload. Refresh only what the nudge names.
  startEvents();
  // Filed from another window, so the toast is where the analyst hears which
  // folder it landed in, with Move when the work folder took it.
  async function filedFromExtension(ev, lead, fallback, also = []) {
    if (caseState.current?.id !== ev.case_id) return toast(fallback, 'ok', 5000);
    await reloadCase();
    let entity = null;
    if (workFolder()) {
      try {
        entity = ev.entity_id
          ? (await api.get(`/api/cases/${ev.case_id}/entities/${ev.entity_id}/chain`)).entity
          : (await api.get(`/api/cases/${ev.case_id}/entities/lookup?attr=path&value=${encodeURIComponent(ev.path)}`)).entity;
      } catch {
        /* the toast still says it was filed */
      }
    }
    filedToast(lead, [entity], { fallback, timeout: also.length ? 8000 : 5000, also });
  }
  // A map captured with the extension's tools, outside its notes panel, is one press from
  // the note on the side (`captureToastAction`).
  onEvent('capture', (ev) => {
    const put = captureToastAction(ev);
    filedFromExtension(ev, `“${ev.title}” filed from ${ev.site}`, `Capture filed from ${ev.site}: ${ev.title}`, put ? [put] : []);
  });
  onEvent('bookmark', (ev) => filedFromExtension(ev, `Bookmark “${ev.title}” saved`, `Bookmark saved: ${ev.title}`));
  onEvent('place', (ev) =>
    filedFromExtension(ev, `“${ev.title}” saved from ${ev.site}`, `Place saved from ${ev.site}: ${ev.title}`)
  );
  // The case's saved work, moved from another window onto it: a second app tab,
  // or the map panel the extension draws over someone else's map. Silent, unlike
  // the three above — the analyst did this themselves, just not here — and the
  // reload is what puts it on the map and in the Saved panel.
  onEvent('saved', (ev) => {
    if (caseState.current?.id === ev.case_id) reloadCaseSoon();
  });
  // A program wrote to the case through the API: the MCP server, a plugin, an analyst's
  // agent (server.ProgramWrites). What it filed shows without a reload, read once for a burst.
  onEvent('changed', (ev) => {
    if (caseState.current?.id === ev.case_id) reloadCaseSoon();
    rereadOpenNotesSoon(ev.case_id);
  });
  // Make the proof, pressed on the extension's map panel: this tab is brought to the
  // front and opens Inspect's chooser on the scene; a map window leaves it to the main tab.
  onDestroy(onSceneProof((scene) => takeSceneProof(scene, { solo })));
  // The extension's pairing popup, asking for the token: Settings, on its tab. A map
  // or note window opened on its own has no Settings, so the main tab answers.
  onDestroy(onPairingAsked(() => {
    if (!solo) openExtensionSettings();
  }));
</script>

<div class="shell">
  {#if !bare}
  <header class="topbar">
    <!-- The mark is the way home. It costs no rail seat and needs no label, which is
         the whole reason home lives here: the rail reads as a sequence of stages and
         an overview is not one of them, exactly as the case is not. -->
    <button
      class="brand"
      data-guide="start.home"
      class:topbar-active={activeWs?.id === HOME_WORKSPACE.id}
      title="Home"
      aria-label="Home"
      onclick={() => openWorkspace(HOME_WORKSPACE)}
    >
      <Logo size={27} />
      <span class="brand-name"><Wordmark height={13} /></span>
    </button>
    <div class="case-group" data-guide="start.case" style:--letters={Math.min(14, caseState.current?.name?.length ?? 14)}>
      <CaseSwitcher />
    </div>
    <!-- how that case stands with its saves online, and the way to them -->
    <SaveButton />
    <!-- the scene the case is geolocating, beside the case it belongs to -->
    <GeolocatingPill />
    <div class="spacer"></div>
    <DetectActivity />
    <PlateActivity />
    <!-- Support & feedback, named for the tip it leads with: in the top bar, where its
         heart's beat is seen, grey like the marks beside it until it beats. -->
    <span class="tip-seat">
      <button class="btn btn-ghost btn-sm tip-btn" class:asking={supportCard.open} title="Support & feedback" onclick={openSupport}>
        {#key supportBeats}
          <span class="heart" class:beat={supportBeats > 0}><Icon name="heart" size={16} /></span>
        {/key}
        <span>Tip</span>
      </button>
      {#if supportCard.open}
        <SupportAsk thanked={supportCard.thanked} onsupport={answerSupport} onlater={answerLater} />
      {/if}
    </span>
    <button class="btn btn-ghost btn-sm" title="Go to (Ctrl+K / ⌘K)" aria-label="Go to" data-guide="start.goto"
            aria-keyshortcuts="Control+k Meta+k" onclick={() => (paletteOpen = true)}>
      <Icon name="search" size={16} />
    </button>
    <!-- The one mark that answers "what is this tab I am standing in". It sits in the
         top bar rather than in each toolbar so there is one of it, and it opens the
         guide over the tool on that tool's page. -->
    <!-- A note on the side of every tool, written while the Map or a video is looked at. -->
    {#if caseState.current && !solo}
      <button
        class="btn btn-ghost btn-sm note-btn"
        data-guide="start.note"
        class:on={noteDock.open}
        title={noteDock.open ? 'Hide the note on the side' : 'A note on the side, open as you switch tools'}
        aria-label="Note on the side"
        aria-pressed={noteDock.open}
        onclick={() => setDockOpen(!noteDock.open)}
      >
        <Icon name="note" size={16} />
      </button>
    {/if}
    <!-- The one way into Add event from every tool: quiet like the marks beside it,
         since amber is kept for the main action and the selection. -->
    {#if caseState.current && !solo}
      <button
        class="btn btn-ghost btn-sm note-btn"
        data-guide="start.event"
        class:on={uiState.noting}
        title={noteTitle}
        aria-label="Add an event"
        aria-pressed={uiState.noting}
        disabled={noteFrozen}
        onclick={toggleNote}
      >
        <Icon name="eventAdd" size={16} />
      </button>
    {/if}
    <button
      class="btn btn-ghost btn-sm"
      title={guideTitle}
      aria-label={guideTitle}
      bind:this={guideButton}
      onclick={() => openGuide(uiState.tool)}
    >
      <Icon name="help" size={16} />
    </button>
    <!-- In the top bar, where the eye goes, so its update dot gets seen. -->
    <button
      class="btn btn-ghost btn-sm dotted"
      data-guide="start.settings"
      class:topbar-active={uiState.tool === 'settings'}
      title={badges.any ? 'Settings · something to install or update' : 'Settings'}
      aria-label="Settings"
      onclick={() => (uiState.tool = 'settings')}
    >
      <Icon name="settings" size={16} />
      {#if badges.any}
        <!-- the title says it, so the name stays Settings -->
        <span class="update-dot" aria-hidden="true"></span>
      {/if}
    </button>
    <!-- with the accent's dot while it is closed on scenes waiting to be geolocated -->
    <SidebarToggle bind:button={sidebarToggle} onclick={toggleSidebar} />
  </header>
  {/if}

  <!-- nothing is edited while another save comes into the case: it would be refused, or lost -->
  <div class="main" inert={saves.taking} class:taking={saves.taking}>
    {#if !bare}
    <nav class="rail" use:ink={'y'}>
      {#each WORKSPACES as ws (ws.id)}
        <button
          class="rail-btn"
          data-guide="start.stages"
          class:active={activeWs?.id === ws.id}
          onclick={() => openWorkspace(ws)}
          title={ws.label}
        >
          <span class="rail-face" data-guide={RAIL_GUIDES[ws.id]}>
            <Icon name={ws.icon} size={19} />
            <span>{ws.label}</span>
          </span>
        </button>
      {/each}
      <!-- The case, under the four stages and apart from them: it is what every stage
           files into rather than one of them, and one press from any of them opens its
           Timeline, Board, Graph, Wall and Sheet. -->
      <span class="rail-rule" role="presentation"></span>
      <button
        class="rail-btn case-rail"
        data-guide="start.case-rail"
        class:active={activeWs?.id === CASE_WORKSPACE.id}
        onclick={() => openWorkspace(CASE_WORKSPACE)}
        title="The case: its Timeline, Board, Graph, Wall and Sheet"
      >
        <Icon name={CASE_WORKSPACE.icon} size={19} />
        <span>{CASE_WORKSPACE.label}</span>
      </button>
      <button
        class="rail-btn theme-rail"
        onclick={toggleTheme}
        title={uiState.theme === 'light' ? 'Switch to dark theme' : 'Switch to light theme'}
      >
        <Icon name={uiState.theme === 'light' ? 'moon' : 'sun'} size={19} />
        <span>{uiState.theme === 'light' ? 'Dark' : 'Light'}</span>
      </button>
      <span class="ink" aria-hidden="true"></span>
    </nav>
    {/if}

    <main class="canvas">
      {#if !bare && activeWs && activeWs.tools.length > 1}
        <div class="tabstrip" use:ink={'x'}>
          {#each activeWs.tools as toolId (toolId)}
            <button
              class="tab-btn"
              data-guide="start.tabs"
              class:active={uiState.tool === toolId}
              aria-current={uiState.tool === toolId ? 'page' : undefined}
              title={TOOL_HOVERS[toolId]}
              onclick={() => (uiState.tool = toolId)}
            >
              <span data-guide={TAB_GUIDES[toolId]}>{toolLabel(toolId)}</span>
            </button>
          {/each}
          <span class="ink" aria-hidden="true"></span>
        </div>
      {/if}
      <div class="canvas-body">
        {#each ALL_TOOLS as tool (tool.id)}
          {#if visited[tool.id]}
            {@const ToolComponent = toolComponents[tool.id]}
            <!-- a plate exporting while another tool is open stays laid out, unseen: its maps draw the pictures -->
            <div class="tool-host" class:hidden={uiState.tool !== tool.id} class:working={tool.id === 'plate' && plateExport.running}>
              {#if ToolComponent}
                <ToolHost tool={tool.id} component={ToolComponent} />
              {:else if toolErrors[tool.id]}
                <div class="tool-loading">
                  <p>{toolErrors[tool.id]}</p>
                  <button class="btn btn-sm" onclick={() => ensureTool(tool.id)}>Retry</button>
                </div>
              {:else}
                <div class="tool-loading">Loading {tool.label}…</div>
              {/if}
            </div>
          {/if}
        {/each}
      </div>
    </main>

    <!-- loaded on first open: the note editor is the heavier half of the Notebook -->
    {#if noteDock.open && caseState.current && !bare}
      {#await import('./components/NoteDock.svelte') then { default: NoteDock }}
        <NoteDock />
      {/await}
    {/if}

    {#if uiState.sidebarOpen && !bare}
      <CaseSidebar />
    {/if}
  </div>
</div>

<svelte:window onkeydown={onGlobalKey} />

<NoteBar />
<MoveDialog />
<CommandPalette bind:open={paletteOpen} tools={ALL_TOOLS} />
{#if uiState.guide}
  {#key uiState.guide}
    <GuideDialog at={uiState.guide.at} place={uiState.guide.place} onclose={() => (uiState.guide = null)} />
  {/key}
{/if}
{#if supportOpen}
  <SupportDialog onclose={() => (supportOpen = false)} />
{/if}
<CaseChangeGuard />
{#if !bare && saves.joinOpen && saves.caseId}
  <JoinWork caseId={saves.caseId} onclose={closeJoin} onjoined={joined} />
{/if}
<Toasts />
{#if !solo}
  <ScoutBubble />
{/if}
{#if todoPointer}
  <Coachmark
    anchor={todoPointer.anchor}
    within={todoPointer.within}
    text="Your scenes wait here"
    action="Show"
    onaction={() => {
      todoPointer = null;
      openTodo();
    }}
    onclose={() => (todoPointer = null)}
  />
{/if}
<!-- the guide's "Show me in the app": keyed so a second ask starts its own time -->
{#key pointing.at}
  {#if pointing.at}
    <Coachmark anchor={pointing.at.element} text={pointing.at.label} ring timeout={8000} onclose={stopPointing} />
  {/if}
{/key}

{#if workspaceStopped}
  <WorkspaceStopped {...workspaceStopped} />
{/if}

{#if uiState.onboarding && !workspaceStopped}
  <Onboarding
    start={uiState.onboarding}
    version={appInfo.version}
    anchor={guideButton}
    hasCases={caseState.list.length > 0}
    onkeep={keepOnboarding}
    onclose={onboarded}
  />
{/if}

<!-- after the welcome or the tour, rather than over it -->
{#if updateState.show && !uiState.onboarding}
  <UpdateModal />
{/if}

<!-- Install and restart was pressed: the tab waits for the new version, then reloads -->
{#if restart.phase}
  <UpdateRestart />
{/if}

<style>
  .shell {
    display: flex;
    flex-direction: column;
    height: 100%;
  }
  .topbar {
    height: var(--topbar-h);
    flex-shrink: 0;
    /* own stacking context above the tool canvas: a map's own layers and
       controls otherwise swallow the case switcher's dropdown */
    position: relative;
    z-index: 1200;
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 0 14px;
    border-bottom: 1px solid var(--border);
    background: var(--bg-1);
  }
  .brand {
    display: flex;
    align-items: center;
    gap: 11px;
    padding: 4px 8px 4px 4px;
    margin-left: -4px;
    border-radius: var(--r-sm);
    transition: background var(--motion-hover) var(--ease);
  }
  /* the mark's needle swings and settles like a compass's when the pointer comes */
  .brand :global(.needle) {
    transform-box: view-box;
    transform-origin: 12px 13px;
  }
  .brand:hover :global(.needle) {
    animation: needle-settle 900ms var(--ease) both;
  }
  @keyframes -global-needle-settle {
    14% { transform: rotate(-16deg); }
    32% { transform: rotate(11deg); }
    50% { transform: rotate(-6deg); }
    68% { transform: rotate(3deg); }
    84% { transform: rotate(-1deg); }
    100% { transform: rotate(0); }
  }
  @media (prefers-reduced-motion: reduce) {
    .brand:hover :global(.needle) {
      animation: none;
    }
  }
  .brand:hover {
    background: var(--bg-2);
  }
  .brand-name {
    display: flex;
    align-items: center;
  }
  .spacer {
    flex: 1;
  }
  /* which case: the switcher alone, since the case itself opens from the rail */
  .case-group {
    display: flex;
    align-items: center;
    /* a full bar shortens the case's name first, then the pill's label, then the save button's words */
    flex: 0 10000 auto;
    /* its marks and the start of a long name: never wider than a short one, or a gap would show */
    min-width: calc(73px + var(--letters) * 0.7ch);
  }
  @media (max-width: 1080px) {
    .case-group {
      min-width: 78px;
    }
  }
  .topbar-active {
    color: var(--text-1);
    background: var(--bg-2);
  }
  /* Add event and the note on the side sit with the other icon marks; amber only while open. */
  .note-btn.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .main {
    flex: 1;
    display: flex;
    min-height: 0;
    transition: opacity var(--motion-pop) var(--ease);
  }
  .main.taking { opacity: 0.45; cursor: progress; }
  .rail {
    position: relative;
    width: var(--rail-w);
    flex-shrink: 0;
    display: flex;
    flex-direction: column;
    padding: 4px 0;
    border-right: 1px solid var(--border);
    background: var(--bg-1);
    /* a window shorter than its entries still reaches the last of them */
    overflow-y: auto;
    scrollbar-width: none;
  }
  /* flat, full-bleed segments — active state is the edge bar, not a card */
  .rail-btn {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 3px;
    padding: 10px 0 8px;
    border-left: 2px solid transparent;
    border-right: 2px solid transparent;
    color: var(--text-3);
    font-size: var(--fs-xs);
    font-weight: 500;
  }
  /* the icon and the name as one, so the guide can frame them together */
  .rail-face {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 3px;
  }
  .rail-btn:hover {
    color: var(--text-1);
  }
  .rail-btn.active {
    color: var(--text-1);
  }
  /* The accent mark of the rail's stage and of the tab, one each, sliding to the
     choice (lib/motion/ink.js). */
  .ink {
    position: absolute;
    left: 0;
    pointer-events: none;
    background: var(--accent);
    opacity: 0;
    transition: transform var(--motion-slide) var(--ease-out), opacity var(--motion-hover) var(--ease);
  }
  .ink:global(.ink-instant) {
    transition: none;
  }
  .rail > .ink {
    top: 0;
    width: 2px;
    height: 1px;
    transform-origin: top;
  }
  .tabstrip > .ink {
    bottom: 0;
    width: 1px;
    height: 2px;
    transform-origin: left;
  }
  /* The case under the four stages, a rule and some air between them. */
  .rail-rule {
    flex-shrink: 0;
    height: 1px;
    margin: 14px 14px 10px;
    background: var(--border-strong);
  }
  /* pinned to the foot of the rail, away from the workspace switches */
  .theme-rail {
    margin-top: auto;
  }
  /* grey like its neighbours; warm only while it beats or under the pointer */
  .tip-btn .heart {
    display: flex;
  }
  .tip-btn:hover .heart,
  .tip-btn.asking .heart {
    color: var(--accent);
  }
  /* the tip card hangs from here (components/SupportAsk.svelte) */
  .tip-seat {
    position: relative;
    display: flex;
  }
  .tip-btn .heart.beat {
    animation: heartbeat 1.2s ease-in-out;
  }
  /* the icons are drawn in outline, so the beat fills this one as well */
  .tip-btn .heart.beat :global(svg) {
    animation: heartfill 1.2s ease-in-out;
  }
  @keyframes heartfill {
    0%,
    100% {
      fill: transparent;
    }
    15%,
    60% {
      fill: var(--accent);
    }
  }
  @keyframes heartbeat {
    0%,
    100% {
      transform: scale(1);
      color: inherit;
    }
    15% {
      transform: scale(1.22);
      color: var(--accent);
    }
    30% {
      transform: scale(1);
      color: var(--accent);
    }
    45% {
      transform: scale(1.14);
      color: var(--accent);
    }
    60% {
      transform: scale(1);
      color: var(--accent);
    }
  }
  @media (prefers-reduced-motion: reduce) {
    .tip-btn .heart.beat,
    .tip-btn .heart.beat :global(svg) {
      animation: none;
    }
  }
  .canvas {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    background: var(--bg-0);
  }
  .tabstrip {
    position: relative;
    flex-shrink: 0;
    display: flex;
    align-items: stretch;
    gap: 2px;
    padding: 0 10px;
    background: var(--bg-1);
    border-bottom: 1px solid var(--border);
  }
  .tab-btn {
    padding: 7px 12px;
    font-size: var(--fs-sm);
    font-weight: 500;
    color: var(--text-3);
  }
  .tab-btn:hover {
    color: var(--text-1);
  }
  .tab-btn.active {
    color: var(--text-1);
  }
  .canvas-body {
    flex: 1;
    min-height: 0;
  }
  .tool-host {
    width: 100%;
    height: 100%;
  }
  /* a tool coming into view fades in; it does not travel, a map lives in it */
  .tool-host:not(.hidden) {
    animation: motion-fade-in var(--motion-pop) var(--ease) backwards;
  }
  .tool-host.hidden {
    display: none;
  }
  .tool-host.hidden.working {
    display: block;
    position: fixed;
    inset: 0;
    visibility: hidden;
    pointer-events: none;
    z-index: -1;
  }
  .tool-loading {
    width: 100%;
    height: 100%;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: 10px;
    color: var(--text-3);
    font-size: var(--fs-sm);
  }
</style>
