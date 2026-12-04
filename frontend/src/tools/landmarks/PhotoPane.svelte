<script>
  /**
   * The photo of a Landmarks search, and what is clicked and drawn on it.
   *
   * The tools are the plan's too (DrawTools): **Point** asks what is there and puts a numbered clue,
   * **Line** follows a road, a track or a rail, **Outline** goes round a building's foot, a field or a wood,
   * **Horizon** says where the horizon runs. A stroke is dragged, or clicked corner by corner and ended
   * with a double click or Enter; a line is taken for a road and an outline for buildings until the
   * analyst says another. A stroke is tidied as it is drawn (a line straightened, a building squared on
   * the ground), unless the smart drawing is off or Alt is held.
   *
   * What is drawn here lands on the plan through the camera: the horizon (level when none is said) and
   * the eye's height, chosen at the foot with the lens. What is drawn on the plan shows here where it is
   * in view, dashed. A clue is pressed to pick it and dragged to move it, its corners dragged one by one;
   * Delete takes the one picked away and a double click changes its kind.
   *
   * A picture in the case is read by the app itself (lib/landmarks/trace.js, OpenCV on this machine): with
   * the magnet on, a stroke is laid on the edge it follows once drawn, an edit of its own that Ctrl+Z
   * takes back to the stroke as drawn (Alt draws as is); an outline can be filled from a click by colour
   * or cut from a box; the horizon can be found where the picture's edges meet, the edges it was read
   * from shown faintly, Shift and a box aiming it at a road.
   *
   * From above (`search.mode`), the frame is a map: its roads, rail and water are traced as lines, a
   * line's width dragged by its handle, its houses, fields and woods as outlines; the app may suggest
   * light tracks, kept one by one. The switch between the two sits top right, offered while no horizon
   * is drawn or when the file says a drone took it.
   *
   * The wheel looks closer about the pointer and a drag moves the photo once closer, with no tool out
   * or with the middle button; 0 fits it again. A video is read at one moment, chosen with the slider
   * under it: the browser draws it, or the app when the browser cannot play it.
   */
  import { onDestroy, untrack } from 'svelte';
  import Icon from '../../components/Icon.svelte';
  import KindGlyph from './KindGlyph.svelte';
  import KindPicker from './KindPicker.svelte';
  import DrawTools from './DrawTools.svelte';
  import { api } from '../../lib/api.js';
  import { fileUrl } from '../../lib/fileUrl.js';
  import { frameBlob } from '../../lib/landmarks/api.js';
  import { canBeSure, isDrawn, kindOf, SIDES, whereText } from '../../lib/landmarks/clues.js';
  import { drawnText, elementText, EYES, kindsFor, lensCost, strokeForm, TOOL_HINTS, WIDTH_SHARE_MAX } from '../../lib/landmarks/draw.js';
  import { HORIZON_NOTES, horizonAt as levelAt, horizonFromEdges, horizonFromLine, shapeOnPhoto, toGround, toPhoto } from '../../lib/landmarks/sketch/ground.js';
  import { createTracer, magnetic, TOLERANCE, traceTarget } from '../../lib/landmarks/trace.js';
  import { moveShape } from '../../lib/landmarks/sketch/edit.js';
  import { toggleZoom, ZOOMS } from '../../lib/horizon/hints.js';

  let {
    /** The search (state.svelte.js). */
    search,
    /** The open case, which the photo is read from. */
    caseId = null,
    /** Asked to choose the photo. */
    onchoose = () => {},
    units = 'metric',
    /** What reads the picture (lib/landmarks/trace.js), made here unless a test hands one in. */
    tracer = createTracer(),
  } = $props();

  const ZOOM_MAX = 8;
  /** Pixels a press may travel and still be a click. */
  const CLICK_PX = 4;
  /** How near the first corner a click closes an outline, pixels. */
  const CLOSE_PX = 10;
  const uid = `lmp${Math.random().toString(36).slice(2, 8)}`;

  let box = $state();
  let width = $state(0);
  let height = $state(0);
  let zoom = $state(1);
  let pan = $state({ x: 0, y: 0 });
  /** The press under way. */
  let press = null;
  /** A stroke being dragged, `[u, v]` shares. */
  let stroke = $state.raw([]);
  /** A stroke being clicked corner by corner: `{ form, points }`. */
  let clicking = $state.raw(null);
  /** Where the pointer is, for the rubber band of a stroke clicked corner by corner. */
  let hover = $state.raw(null);
  /** Road edges drawn with the horizon out, waiting for a second: `[[a, b], …]`. */
  let edges = $state.raw([]);
  let edgeNote = $state('');
  /** The kind picker, open where it was asked: `{ x, y, click?, change? }`. */
  let asking = $state(null);
  let loaded = $state(false);
  let failed = $state('');

  const picture = $derived(search.picture);
  const src = $derived(picture ? (picture.url ?? (caseId && picture.path ? fileUrl(caseId, picture.path) : null)) : null);
  const tool = $derived(search.tool);
  const view = $derived(search.view);
  /** The picture as the tracing route takes it, or null for a file only this browser reads. */
  const target = $derived(traceTarget(caseId, picture));

  // -- the picture read by the app -------------------------------------------------------------

  /** What the last reading of the picture said, in a line. */
  let traceNote = $state('');
  /** The picture's edges the horizon was found from, shown faintly: `[{ points }]`. */
  let voters = $state.raw([]);
  /** How an outline is made: by hand, by colour from a click, or cut from a box. */
  const OUTLINE_MODES = [
    { id: 'hand', label: 'By hand', title: 'Draw its outline' },
    { id: 'colour', label: 'By colour', title: 'Click inside a field or on a roof to outline it' },
    { id: 'box', label: 'By box', title: 'Drag a box round a building to cut it out' },
  ];
  const OUTLINE_HINTS = { colour: 'Click inside a field or on a roof.', box: 'Drag a box round a building.' };
  let outlineMode = $state('hand');
  /** The mode an outline is made in now: by hand while the picture cannot be read. */
  const outlineNow = $derived(target ? outlineMode : 'hand');
  let tolerance = $state(TOLERANCE.standard);
  /** The last outline filled by colour, so the tolerance slider redoes it: `{ id, point }`. */
  let lastFill = null;
  /** A box being dragged, `[u0, v0, u1, v1]`: to cut a building, or to aim the horizon. */
  let boxDrag = $state.raw(null);

  /** A stroke ended: a road's other edge, or a new clue; then laid on the picture's edges while the magnet is on. */
  function strokeDone(points, form, alt) {
    if (search.edging && form === 'line') {
      const id = search.edging;
      search.setEdge(id, points);
      const from = clueById(id)?.trace?.edge;
      if (from) void snap(id, points, 'line', 'edge', from, alt);
      return;
    }
    const clue = search.addDrawn({ how: aboveMode ? 'frame' : 'photo', form, stroke: points, tidy: search.smart && !alt });
    if (clue) void snap(clue.id, points, form, 'photo', clue.trace.photo, alt);
  }

  // -- from above ---------------------------------------------------------------------------------

  const aboveMode = $derived(search.mode === 'above');
  /** Light tracks the app saw on the frame, offered as lines to keep one by one: `[{ points }]`. */
  let suggested = $state.raw([]);

  async function suggestTracks() {
    if (!target) return;
    traceNote = 'Reading the picture…';
    const said = await tracer.tracks(target);
    suggested = said?.suggestions ?? [];
    traceNote = suggested.length ? `${suggested.length} track${suggested.length === 1 ? '' : 's'} seen: click one to keep it.` : (said?.says ?? 'No track seen here.');
  }

  /** A suggested track kept: a road of the frame, as the app saw it. */
  function keepTrack(index) {
    const track = suggested[index];
    if (!track) return;
    suggested = suggested.filter((_, i) => i !== index);
    search.addDrawn({ how: 'frame', form: 'line', stroke: track.points, kind: 'road', tidy: false });
    traceNote = suggested.length ? `${suggested.length} more: click one to keep it.` : '';
  }

  /** Whether the switch between the ground and above is offered: no horizon drawn, a drone's file, or above already. */
  const offerAbove = $derived(aboveMode || !search.camera.horizon || Boolean(search.aboveMeta?.suggest && Object.keys(search.aboveMeta.suggest).length));
  const droneFile = $derived(Boolean(search.aboveMeta?.suggest && Object.keys(search.aboveMeta.suggest).length));

  // -- a video's moment caught as an image, for Look closer to lay on the imagery ------------------------

  let caughtUrl = null;
  let catchTimer = null;
  function letCaughtGo() {
    if (caughtUrl) URL.revokeObjectURL(caughtUrl);
    caughtUrl = null;
  }
  /** The frame on show drawn into an image, once the slider rests. */
  function catchFrame() {
    clearTimeout(catchTimer);
    catchTimer = setTimeout(() => {
      if (!video || !(video.videoWidth > 0)) return;
      const canvas = document.createElement('canvas');
      canvas.width = video.videoWidth;
      canvas.height = video.videoHeight;
      const pen = canvas.getContext?.('2d');
      if (!pen || !canvas.toBlob) return;
      try {
        pen.drawImage(video, 0, 0);
        canvas.toBlob(
          (blob) => {
            if (!blob) return;
            letCaughtGo();
            caughtUrl = URL.createObjectURL(blob);
            search.setShot(caughtUrl);
          },
          'image/jpeg',
          0.9
        );
      } catch {
        // a frame the browser will not hand over stays uncaught: Look closer goes without it
      }
    }, 250);
  }
  onDestroy(() => {
    clearTimeout(catchTimer);
    letCaughtGo();
  });

  /** The stroke laid on the edge it follows (the magnet): an edit of its own, which an undo takes back. */
  async function snap(id, points, form, part, from, alt) {
    if (!target || !magnetic(search.magnet, { altKey: alt })) return;
    traceNote = 'Snapping to the edges in the picture…';
    const said = await tracer.snapLine(target, points, { closed: form === 'polygon' });
    if (said?.shape && search.snapTo(id, said.shape.points, { from, part })) traceNote = said.says ?? 'Snapped to the picture: Ctrl+Z keeps your stroke.';
    else traceNote = said?.shape ? '' : (said?.says ?? '');
  }

  /** An outline filled from a click by colour: a field, a roof. */
  async function fillAt(p) {
    traceNote = 'Reading the picture…';
    const said = await tracer.wand(target, [p.u, p.v], tolerance);
    if (!said) return;
    traceNote = said.says ?? '';
    if (!said.shape) return;
    const clue = search.addDrawn({ how: 'photo', form: 'polygon', stroke: said.shape.points, tidy: search.smart });
    lastFill = clue ? { id: clue.id, point: [p.u, p.v] } : null;
    // a field, a roof, a wood or water: the colour cannot tell, so the analyst is asked
    if (clue && rect) {
      const at = toScreen(p);
      asking = { x: at.x, y: at.y, change: clue.id };
    }
  }

  /** The tolerance changed: the last outline filled by colour is filled again, an edit of its own. */
  async function refill(level) {
    tolerance = level;
    const was = lastFill;
    const from = was ? clueById(was.id)?.trace?.photo : null;
    if (!from) return;
    const said = await tracer.wand(target, was.point, level);
    if (said?.shape) search.snapTo(was.id, said.shape.points, { from });
    if (said) traceNote = said.says ?? '';
  }

  /** A building cut out of the box dragged round it. */
  async function cutBox(area) {
    traceNote = 'Reading the picture…';
    const said = await tracer.cut(target, { box: area });
    if (!said) return;
    traceNote = said.says ?? '';
    if (said.shape) search.addDrawn({ how: 'photo', form: 'polygon', stroke: said.shape.points, kind: 'buildings', tidy: search.smart });
  }

  /** The horizon found where the picture's edges meet, in a box when one aims it. */
  async function findHorizon(area = null) {
    if (!target) return;
    traceNote = 'Reading the picture…';
    const said = await tracer.horizon(target, area ? { box: area } : undefined);
    voters = said?.suggestions ?? [];
    if (said?.horizon) search.setHorizon(said.horizon);
    traceNote = said?.says ?? (said?.horizon ? 'Found where the edges shown meet.' : 'No horizon found here.');
  }

  /** A box dragged, as the route takes it, or null when too small to mean one. */
  const boxOf = ([u0, v0, u1, v1]) => (Math.abs(u1 - u0) * rect.w >= 8 && Math.abs(v1 - v0) * rect.h >= 8 ? [u0, v0, u1, v1] : null);

  onDestroy(() => tracer.cancel());

  // another tool lets what the picture said go
  $effect(() => {
    const now = tool;
    untrack(() => {
      traceNote = '';
      if (now !== 'horizon') voters = [];
      if (now !== 'outline') lastFill = null;
    });
  });

  // -- where the photo lies -----------------------------------------------------------------

  const rect = $derived.by(() => {
    const aspect = search.aspect;
    if (!(aspect > 0) || !(width > 0) || !(height > 0)) return null;
    const fitW = Math.min(width, height * aspect);
    const fitH = fitW / aspect;
    const w = fitW * zoom;
    const h = fitH * zoom;
    return { x: width / 2 - w / 2 + pan.x, y: height / 2 - h / 2 + pan.y, w, h };
  });
  const toScreen = (p) => ({ x: rect.x + p.u * rect.w, y: rect.y + p.v * rect.h });
  const toPhotoAt = (x, y) => ({ u: (x - rect.x) / rect.w, v: (y - rect.y) / rect.h });
  const inside = (p) => p.u >= 0 && p.u <= 1 && p.v >= 0 && p.v <= 1;
  const held = (p) => ({ u: Math.min(1, Math.max(0, p.u)), v: Math.min(1, Math.max(0, p.v)) });

  function local(event) {
    const bounds = box.getBoundingClientRect();
    return { x: event.clientX - bounds.left, y: event.clientY - bounds.top };
  }

  function fit() {
    zoom = 1;
    pan = { x: 0, y: 0 };
  }

  // -- a video at a moment ------------------------------------------------------------------

  let video = $state();
  let duration = $state(0);
  let fps = $state(25);
  /** A frame the app drew, for a video the browser cannot play: null while the browser draws it. */
  let still = $state(null);
  let stillUrl = null;
  let frameTimer = null;
  let frameAsked = 0;

  function dropStill() {
    if (stillUrl) URL.revokeObjectURL(stillUrl);
    stillUrl = null;
  }
  onDestroy(() => {
    dropStill();
    clearTimeout(frameTimer);
  });

  // a new picture fits, and is said loaded once it shows; a frame still on its way for the one
  // before is dropped, so it can never show over this one
  let shownSrc = null;
  $effect(() => {
    const now = src;
    if (now === shownSrc) return;
    shownSrc = now;
    fit();
    traceNote = '';
    voters = [];
    suggested = [];
    boxDrag = null;
    lastFill = null;
    loaded = false;
    failed = '';
    asking = null;
    stopDrawing();
    edges = [];
    frameAsked += 1;
    clearTimeout(frameTimer);
    dropStill();
    still = null;
    duration = 0;
  });

  // a tool put away lets a stroke under way go, and the road edges waiting for a horizon
  const FORM_OF = { line: 'line', outline: 'polygon' };
  $effect(() => {
    const now = tool;
    if (now !== 'horizon' && edges.length) {
      edges = [];
      edgeNote = '';
    }
    if (clicking && FORM_OF[now] !== clicking.form) {
      clicking = null;
      hover = null;
    }
  });

  function onVideoMeta() {
    if (!video) return;
    if (!(video.videoWidth > 0)) return void fallBack();
    duration = Number.isFinite(video.duration) ? video.duration : 0;
    search.setSize({ width: video.videoWidth, height: video.videoHeight });
    const at = Math.min(picture?.at ?? 0, duration || 0);
    if (Math.abs(video.currentTime - at) > 0.01) video.currentTime = at;
    loaded = true;
  }

  /** The browser cannot play it: the app reads its frames. */
  async function fallBack() {
    if (still !== null || !caseId || !picture?.path) {
      failed = 'This browser cannot play this video.';
      return;
    }
    still = '';
    try {
      const probe = await api.get(`/api/cases/${encodeURIComponent(caseId)}/inspect/probe?path=${encodeURIComponent(picture.path)}`);
      duration = probe?.duration || 0;
      fps = probe?.fps || fps;
      if (probe?.width > 0 && probe?.height > 0) search.setSize({ width: probe.width, height: probe.height });
      await readStill(picture.at ?? 0);
    } catch (failure) {
      failed = failure?.message || 'The app could not read this video.';
    }
  }

  async function readStill(at) {
    const mine = ++frameAsked;
    try {
      const blob = await frameBlob(caseId, picture.path, at);
      if (mine !== frameAsked) return;
      dropStill();
      stillUrl = URL.createObjectURL(blob);
      still = stillUrl;
      search.setShot(stillUrl);
      loaded = true;
    } catch (failure) {
      if (mine === frameAsked) failed = failure?.message || 'The app could not read this frame.';
    }
  }

  function setMoment(at) {
    search.setFrame(at);
    if (still !== null) {
      clearTimeout(frameTimer);
      frameTimer = setTimeout(() => readStill(at), 200);
    } else if (video) video.currentTime = at;
  }

  // a search opened at another moment shows it
  $effect(() => {
    const at = picture?.at ?? 0;
    if (picture?.kind !== 'video' || !video || still !== null || !loaded) return;
    if (Math.abs(video.currentTime - at) > 0.05) video.currentTime = at;
  });

  const clock = (seconds) => {
    const whole = Math.max(0, seconds || 0);
    const m = Math.floor(whole / 60);
    const s = (whole - m * 60).toFixed(1).padStart(4, '0');
    return `${m}:${s}`;
  };

  // -- the horizon ------------------------------------------------------------------------------

  const horizon = $derived(search.horizonNow);
  /** Where the horizon's end handles sit across the photo. */
  const HANDLE_U = [0.06, 0.94];
  /** The horizon's height on the photo at a share across it (sketch: a roll rises to the right). */
  const horizonAt = (u, h = horizon) => levelAt(h, u, search.aspect);
  const tilt = (h) => Math.tan(((h?.roll ?? 0) * Math.PI) / 180) * search.aspect;

  /**
   * A stroke dragged with the horizon out: near level it is the horizon; steeper, a road's edge, and
   * two edges give the horizon where they meet (sketch `horizonFromEdges`).
   */
  function horizonStroke(a, b) {
    edgeNote = '';
    const line = horizonFromLine([a.u, a.v], [b.u, b.v], search.aspect);
    if (line.horizon) {
      edges = [];
      search.setHorizon(line.horizon);
      return;
    }
    if (line.note === 'short') return;
    const next = [...edges.slice(-1), [a, b]];
    if (next.length < 2) {
      edges = next;
      return;
    }
    const [one, two] = next.map(([p, q]) => [
      [p.u, p.v],
      [q.u, q.v],
    ]);
    const met = horizonFromEdges(one, two, search.aspect, { roll: horizon?.roll ?? 0 });
    if (met.horizon) {
      edges = [];
      search.setHorizon(met.horizon);
      if (met.note) edgeNote = HORIZON_NOTES[met.note] ?? '';
    } else {
      edges = next.slice(-1);
      edgeNote = HORIZON_NOTES[met.note] ?? 'These edges do not meet ahead.';
    }
  }

  // -- clicks, strokes and drags ----------------------------------------------------------------

  /** Whether a press lands on the pane's own controls, which take it. */
  const onControls = (event) => Boolean(event.target?.closest?.('button, input, .lm-picker, .lm-chip, .dt, .lm-bar, .lm-tag, .lm-nudge, .lm-tool-hint'));

  function onWheel(event) {
    if (!rect || onControls(event)) return;
    event.preventDefault();
    const at = local(event);
    const before = toPhotoAt(at.x, at.y);
    const unit = event.deltaMode === 1 ? 0.05 : event.ctrlKey ? 0.01 : 0.0015;
    const next = Math.min(ZOOM_MAX, Math.max(1, zoom * Math.exp(-(event.deltaY || event.deltaX) * unit)));
    const w = (rect.w / zoom) * next;
    const h = (rect.h / zoom) * next;
    pan = { x: at.x - before.u * w - (width / 2 - w / 2), y: at.y - before.v * h - (height / 2 - h / 2) };
    zoom = next;
    if (zoom === 1) pan = { x: 0, y: 0 };
  }

  /** A clue from the ground, or an element traced from above, by id. */
  const clueById = (id) => search.items.find((clue) => clue.id === id) ?? null;

  function onPointerDown(event) {
    if (!rect || event.button > 1 || onControls(event)) return;
    event.preventDefault();
    box.focus?.({ preventScroll: true });
    box.setPointerCapture?.(event.pointerId);
    const at = local(event);
    const p = toPhotoAt(at.x, at.y);
    asking = null;
    traceNote = '';
    if (event.button === 1) {
      press = { pan: true, from: at, start: { ...pan }, moved: false };
      return;
    }
    const track = event.target?.closest?.('[data-suggest]');
    if (track) {
      keepTrack(Number(track.getAttribute('data-suggest')));
      return;
    }
    const handle = event.target?.closest?.('[data-handle]');
    if (handle) {
      search.beginGesture();
      press = { handle: handle.getAttribute('data-handle'), id: handle.getAttribute('data-clue'), index: Number(handle.getAttribute('data-index')), from: at, start: horizon };
      return;
    }
    const marker = clicking ? null : event.target?.closest?.('[data-clue]');
    if (marker) {
      const id = marker.getAttribute('data-clue');
      const clue = clueById(id);
      search.setFocus(id);
      if (clue?.how === 'click') {
        search.beginGesture();
        press = { drag: id, from: at, moved: false };
      } else if (clue?.how === 'photo' || clue?.how === 'frame') {
        search.beginGesture();
        press = { move: id, from: at, origin: p, trace: clue.trace, moved: false };
      } else {
        // a clue set on the plan moves on the ground, where the pointer meets it; over the horizon, it is only picked
        const start = clue?.how === 'plan' && clue.shape ? toGround(p, view) : null;
        if (start?.at === 'ground') {
          search.beginGesture();
          press = { ground: id, from: at, origin: start.point, points: clue.shape.points, moved: false };
        } else press = { pick: id, from: at, moved: false };
      }
      return;
    }
    if (clicking) {
      press = { corner: true, from: at };
      return;
    }
    if (tool === 'outline' && outlineNow !== 'hand') {
      press = { [outlineNow === 'colour' ? 'fill' : 'cut']: true, from: at, a: p, moved: false };
      return;
    }
    if (tool === 'line' || tool === 'outline') {
      press = { draw: tool === 'line' ? 'line' : 'polygon', from: at, moved: false };
      stroke = [[p.u, p.v]];
      return;
    }
    if (tool === 'horizon' && event.shiftKey && target) {
      press = { aim: true, from: at, a: p, moved: false };
      return;
    }
    if (tool === 'horizon') {
      press = { level: true, from: at, a: p, moved: false };
      stroke = [[p.u, p.v]];
      return;
    }
    if (tool === 'point') {
      press = { point: true, from: at };
      return;
    }
    press = { pan: true, from: at, start: { ...pan }, moved: false };
  }

  function onPointerMove(event) {
    if (!rect) return;
    const at = local(event);
    const p = toPhotoAt(at.x, at.y);
    hover = clicking ? p : null;
    if (!press) return;
    const dx = at.x - press.from.x;
    const dy = at.y - press.from.y;
    if (!press.moved && Math.hypot(dx, dy) < CLICK_PX) return;
    press.moved = true;
    if (press.pick) return;
    if (press.ground) {
      const now = toGround(p, view);
      if (now.at !== 'ground') return;
      search.reshape(press.ground, moveShape({ points: press.points }, [now.point[0] - press.origin[0], now.point[1] - press.origin[1]]).points);
      return;
    }
    if (press.handle) return void dragHandle(p);
    if (press.drag) return void search.moveClue(press.drag, p);
    if (press.move) {
      const du = p.u - press.origin.u;
      const dv = p.v - press.origin.v;
      const step = (points) => points.map(([u, v]) => [u + du, v + dv]);
      search.retrace(press.move, step(press.trace.photo), press.trace.edge ? step(press.trace.edge) : null);
      return;
    }
    if (press.draw) {
      stroke = [...stroke, [p.u, p.v]];
      return;
    }
    if (press.level) {
      stroke = [[press.a.u, press.a.v], [p.u, p.v]];
      return;
    }
    if (press.cut || press.aim) {
      boxDrag = [press.a.u, press.a.v, p.u, p.v];
      return;
    }
    if (press.pan && zoom > 1) pan = { x: press.start.x + dx, y: press.start.y + dy };
  }

  /** A handle dragged: a corner of a drawn clue, or the horizon's ends or middle. */
  function dragHandle(p) {
    const { handle, id, index } = press;
    if (handle === 'corner') {
      const clue = clueById(id);
      if (clue?.how === 'photo' || clue?.how === 'frame') {
        search.retrace(
          id,
          clue.trace.photo.map((point, i) => (i === index ? [p.u, p.v] : point))
        );
      } else if (clue?.how === 'plan') {
        // a corner of a clue held on the plan lands where the pointer meets the ground
        const ground = toGround(p, view);
        if (ground.at !== 'ground') return;
        search.reshape(
          id,
          clue.shape.points.map((point, i) => (i === index ? ground.point : point))
        );
      }
      return;
    }
    if (handle === 'width') {
      // the width is twice how far the pointer stands off the line's middle
      const item = drawn.find((one) => one.clue.id === id);
      if (!item?.widthAt) return;
      const at = toScreen(p);
      const off = Math.abs((at.x - item.widthAt.mid.x) * item.widthAt.normal.x + (at.y - item.widthAt.mid.y) * item.widthAt.normal.y);
      search.updateClue(id, { width: Math.min(WIDTH_SHARE_MAX, Math.max(0.002, (2 * off) / rect.w)) });
      return;
    }
    const start = press.start ?? { v: 0.5, roll: 0 };
    if (handle === 'h-mid') search.setHorizon({ v: p.v + tilt(start) * (p.u - 0.5), roll: start.roll });
    else {
      const fixedU = handle === 'h-left' ? HANDLE_U[1] : HANDLE_U[0];
      const fixed = [fixedU, horizonAt(fixedU, start)];
      const turned = horizonFromLine(fixed, [p.u, p.v], search.aspect).horizon;
      if (turned) search.setHorizon(turned);
    }
  }

  function onPointerUp(event) {
    if (!press || !rect) return;
    const was = press;
    press = null;
    const at = local(event);
    const p = toPhotoAt(at.x, at.y);
    if (was.handle || was.drag || was.move || was.ground) {
      search.endGesture();
      return;
    }
    if (was.corner) return void addCorner(p, at, event.altKey);
    if (was.draw) {
      const drawn = stroke;
      stroke = [];
      // a click starts a stroke corner by corner; a drag is the stroke
      if (!was.moved) {
        clicking = { form: was.draw, points: [[p.u, p.v]] };
        hover = p;
        return;
      }
      if (drawn.length >= 2) {
        const form = search.edging && was.draw === 'line' ? 'line' : strokeForm(
          drawn.map(([u, v]) => [u * rect.w, v * rect.h]),
          was.draw
        );
        strokeDone(drawn, form, event.altKey);
      }
      return;
    }
    if (was.fill) {
      if (!was.moved && inside(p)) void fillAt(p);
      return;
    }
    if (was.cut || was.aim) {
      const area = boxDrag ? boxOf(boxDrag) : null;
      boxDrag = null;
      if (!area) return;
      if (was.cut) void cutBox(area);
      else void findHorizon(area);
      return;
    }
    if (was.level) {
      stroke = [];
      // a click sets a level horizon at that height
      if (!was.moved) search.setHorizon({ v: p.v, roll: 0 });
      else horizonStroke(was.a, p);
      return;
    }
    if (was.point) {
      if (inside(p)) asking = { x: at.x, y: at.y, click: p };
      return;
    }
    if (was.pan && !was.moved) search.setFocus(null);
  }

  /** A click while a stroke is clicked corner by corner: a corner, or the first one again to close an outline. */
  function addCorner(p, at, alt) {
    const now = clicking;
    if (!now) return;
    const first = toScreen({ u: now.points[0][0], v: now.points[0][1] });
    if (now.form === 'polygon' && now.points.length >= 3 && Math.hypot(first.x - at.x, first.y - at.y) <= CLOSE_PX) return void finishClicking(alt);
    const last = now.points.at(-1);
    const lastAt = toScreen({ u: last[0], v: last[1] });
    if (Math.hypot(lastAt.x - at.x, lastAt.y - at.y) < CLICK_PX) return;
    clicking = { ...now, points: [...now.points, [p.u, p.v]] };
  }

  function finishClicking(alt = false) {
    const now = clicking;
    clicking = null;
    hover = null;
    if (!now) return;
    const enough = now.form === 'polygon' ? 3 : 2;
    if (now.points.length < enough) return;
    strokeDone(now.points, now.form, alt);
  }

  function stopDrawing() {
    clicking = null;
    hover = null;
    stroke = [];
    boxDrag = null;
    press = null;
  }

  function onDoubleClick(event) {
    if (clicking) {
      event.preventDefault();
      // the double click's own two corners are one
      const pts = clicking.points;
      if (pts.length >= 2) {
        const [a, b] = [pts.at(-1), pts.at(-2)];
        const near = Math.hypot((a[0] - b[0]) * rect.w, (a[1] - b[1]) * rect.h) < CLICK_PX * 2;
        if (near) clicking = { ...clicking, points: pts.slice(0, -1) };
      }
      finishClicking(event.altKey);
      return;
    }
    const marker = event.target?.closest?.('[data-clue]');
    if (!marker) return;
    const at = local(event);
    asking = { x: at.x, y: at.y, change: marker.getAttribute('data-clue') };
  }

  function picked(kind) {
    const was = asking;
    asking = null;
    if (!was) return;
    if (was.change) {
      search.updateClue(was.change, { kind, ...(canBeSure(kind) ? {} : { sure: false }) });
      search.setFocus(was.change);
    } else search.addClue(kind, { click: was.click });
    box?.focus?.({ preventScroll: true });
  }

  function onKey(event) {
    if (event.target?.closest?.('input, select, textarea')) return;
    if (clicking && event.key === 'Enter') {
      event.preventDefault();
      finishClicking(event.altKey);
    } else if (event.key === 'Escape' && (clicking || stroke.length || search.edging)) {
      event.preventDefault();
      event.stopPropagation();
      stopDrawing();
      search.setEdging(null);
    } else if ((event.key === 'Delete' || event.key === 'Backspace') && search.focus) {
      event.preventDefault();
      search.removeClue(search.focus);
    } else if (event.key === '0') fit();
  }

  // -- what is drawn ----------------------------------------------------------------------------

  const fmt = (n) => n.toFixed(1);

  const numbered = $derived(search.items.map((clue, index) => ({ clue, n: index + 1, kind: kindOf(clue.kind) })));
  const clicked = $derived(numbered.filter((one) => one.clue.how === 'click' && !one.clue.side));
  const offFrame = $derived(Object.fromEntries(SIDES.map((side) => [side.id, numbered.filter((one) => one.clue.side === side.id)])));

  /** A ground shape as it shows on the photo, in pieces where the lens sees it (sketch `shapeOnPhoto`), pixels. */
  function onPhoto(shape) {
    if (!shape) return [];
    return shapeOnPhoto(shape, view).pieces.map((piece) => ({ closed: piece.closed, pts: piece.points.map(([u, v]) => toScreen({ u, v })) }));
  }

  /** Corners of a trace shown as handles: a trace drawn by hand with many points has none, it moves whole. */
  const CORNERS_MAX = 16;

  /**
   * Each drawn clue as the photo shows it: one drawn here as traced (and, picked, what the ground makes of
   * it, dashed); one drawn on the plan where it is in view, dashed.
   */
  const drawn = $derived.by(() => {
    if (!rect) return [];
    const out = [];
    for (const one of numbered) {
      const { clue } = one;
      if (clue.how === 'frame' && clue.trace?.photo) {
        // traced from above: the frame is the map, nothing is laid on the ground
        const pts = clue.trace.photo.map(([u, v]) => toScreen({ u, v }));
        const label = clue.form === 'line' ? pts[Math.floor((pts.length - 1) / 2)] : centroidScreen(pts);
        const corners = pts.length <= CORNERS_MAX ? pts.map((p, index) => ({ ...p, index })) : [];
        const band = clue.form === 'line' && clue.width > 0 ? clue.width * rect.w : 0;
        out.push({ ...one, form: clue.form, pts, edge: null, read: [], corners, label, from: 'photo', sky: false, band, widthAt: clue.form === 'line' ? widthHandle(pts, band) : null });
      } else if (clue.how === 'photo' && clue.trace?.photo) {
        const pts = clue.trace.photo.map(([u, v]) => toScreen({ u, v }));
        const label = clue.form === 'line' ? pts.reduce((best, p) => (p.y > best.y ? p : best), pts[0]) : centroidScreen(pts);
        const shape = search.shapeOf(clue);
        const read = clue.id === search.focus ? onPhoto(shape) : [];
        const corners = pts.length <= CORNERS_MAX ? pts.map((p, index) => ({ ...p, index })) : [];
        const edge = clue.trace.edge?.map(([u, v]) => toScreen({ u, v })) ?? null;
        out.push({ ...one, form: clue.form, pts, edge, read, corners, label, from: 'photo', sky: !shape });
      } else if (clue.how === 'plan' && clue.shape) {
        const form = clue.shape.kind;
        const runs = onPhoto(clue.shape);
        if (!runs.length) continue;
        if (form === 'point') {
          const at = runs[0].pts[0];
          if (at.x >= rect.x && at.x <= rect.x + rect.w && at.y >= rect.y && at.y <= rect.y + rect.h) out.push({ ...one, form, pts: [at], runs: [], corners: [], label: at, from: 'plan' });
          continue;
        }
        const corners = clue.shape.points
          .map((point, index) => {
            const q = toPhoto(point, view);
            return q.visible && q.inFrame ? { ...toScreen(q), index } : null;
          })
          .filter(Boolean);
        out.push({ ...one, form, runs, corners, label: corners[0] ?? runs[0].pts[0], from: 'plan' });
      }
    }
    return out;
  });

  /** Where a traced line's width is dragged: beside its middle, half its width out. */
  function widthHandle(pts, band) {
    const i = Math.floor((pts.length - 1) / 2);
    const [p, q] = [pts[i], pts[i + 1] ?? pts[i]];
    const length = Math.hypot(q.x - p.x, q.y - p.y) || 1;
    const normal = { x: -(q.y - p.y) / length, y: (q.x - p.x) / length };
    const mid = { x: (p.x + q.x) / 2, y: (p.y + q.y) / 2 };
    const out = Math.max(band / 2, 12);
    return { x: mid.x + normal.x * out, y: mid.y + normal.y * out, mid, normal };
  }

  function centroidScreen(pts) {
    const sum = pts.reduce((acc, p) => ({ x: acc.x + p.x, y: acc.y + p.y }), { x: 0, y: 0 });
    return { x: sum.x / pts.length, y: sum.y / pts.length };
  }

  const focused = $derived(numbered.find((one) => one.clue.id === search.focus) ?? null);
  const focusAt = $derived.by(() => {
    if (!focused || !rect) return null;
    if (focused.clue.how === 'click') return focused.clue.side ? null : toScreen(focused.clue.click);
    return drawn.find((one) => one.clue.id === focused.clue.id)?.label ?? null;
  });
  const askingHeading = $derived(asking?.change ? 'What is it?' : 'What is here?');
  const line = (pts) => pts.map((p) => `${fmt(p.x)},${fmt(p.y)}`).join(' ');

  /** The lens the file says, as its chip reads: a stitched panorama's span, or a focal's degrees. */
  const fileChip = $derived.by(() => {
    const said = search.fileLens;
    if (!said) return null;
    const degrees = Math.round(said.fov);
    return said.projection === 'panorama'
      ? { label: `Panorama · ${degrees}°`, title: `A panorama Azimut stitched, ${degrees}° across` }
      : { label: `File · ${degrees}°`, title: `The lens the file says, ${degrees}° across` };
  });

  /** With no lens picked, what it costs each point: the nudge toward ×1. */
  const noLens = $derived(!search.lens.file && !search.lens.zoom.length);
  const cost = $derived.by(() => {
    if (!noLens) return 0;
    const us = [];
    for (const clue of search.clues) {
      if (clue.how === 'click' && clue.click) us.push(clue.click.u);
      if (clue.how === 'photo' && clue.trace?.photo) for (const [u] of clue.trace.photo) us.push(Math.min(1, Math.max(0, u)));
    }
    return lensCost(us, search.fov);
  });

  const hint = $derived(
    clicking
      ? clicking.form === 'polygon'
        ? 'Click each corner, then the first again (Enter ends, Esc stops).'
        : 'Click along it, then double-click (Enter ends, Esc stops).'
      : search.edging
        ? 'Draw the road’s other edge (Esc stops).'
        : tool === 'outline' && outlineNow !== 'hand'
          ? OUTLINE_HINTS[outlineNow]
          : tool
            ? TOOL_HINTS[tool]
            : ''
  );

  const cursor = $derived(clicking || tool === 'line' || tool === 'outline' || tool === 'point' || tool === 'horizon' ? 'crosshair' : zoom > 1 ? 'grab' : 'default');
</script>

<!-- svelte-ignore a11y_no_noninteractive_tabindex, a11y_no_noninteractive_element_interactions -->
<div
  bind:this={box}
  class="lm-photo dark-surface"
  style:cursor
  bind:clientWidth={width}
  bind:clientHeight={height}
  tabindex="0"
  role="application"
  aria-label="The photo: click or draw what it shows"
  onwheel={onWheel}
  onpointerdown={onPointerDown}
  onpointermove={onPointerMove}
  onpointerup={onPointerUp}
  onpointerleave={() => (hover = clicking ? hover : null)}
  ondblclick={onDoubleClick}
  onkeydown={onKey}
>
  {#if !picture}
    <div class="lm-photo-empty">
      <span class="lm-photo-empty-mark"><Icon name="image" size={22} /></span>
      <p>Add the photo you want to place.</p>
      <button type="button" class="btn btn-primary btn-sm" onclick={onchoose}><Icon name="image" size={14} />Choose a photo</button>
    </div>
  {:else}
    {#if rect && src}
      {#if picture.kind === 'video' && still === null}
        <video
          bind:this={video}
          class="lm-media"
          style:left="{rect.x}px"
          style:top="{rect.y}px"
          style:width="{rect.w}px"
          style:height="{rect.h}px"
          {src}
          preload="auto"
          muted
          playsinline
          onloadedmetadata={onVideoMeta}
          onloadeddata={catchFrame}
          onseeked={catchFrame}
          onerror={fallBack}
        ></video>
      {:else if picture.kind === 'video'}
        {#if still}
          <img class="lm-media" style:left="{rect.x}px" style:top="{rect.y}px" style:width="{rect.w}px" style:height="{rect.h}px" src={still} alt="" draggable="false" />
        {/if}
      {:else}
        <img
          class="lm-media"
          style:left="{rect.x}px"
          style:top="{rect.y}px"
          style:width="{rect.w}px"
          style:height="{rect.h}px"
          {src}
          alt=""
          draggable="false"
          onload={(event) => {
            search.setSize({ width: event.currentTarget.naturalWidth, height: event.currentTarget.naturalHeight });
            loaded = true;
          }}
          onerror={() => (failed = 'The photo could not be read.')}
        />
      {/if}
    {/if}

    {#if rect}
      <svg class="lm-marks" {width} {height} aria-hidden="true">
        <defs>
          <clipPath id="{uid}-clip"><rect x={rect.x} y={rect.y} width={rect.w} height={rect.h} /></clipPath>
        </defs>

        <!-- the horizon: dashed while set, with its handles while its tool is out -->
        {#if horizon}
          {@const a = toScreen({ u: 0, v: horizonAt(0) })}
          {@const b = toScreen({ u: 1, v: horizonAt(1) })}
          <g class="lm-horizon" class:out={tool === 'horizon'} clip-path="url(#{uid}-clip)">
            <line class="lm-horizon-under" x1={a.x} y1={a.y} x2={b.x} y2={b.y} />
            <line class="lm-horizon-line" x1={a.x} y1={a.y} x2={b.x} y2={b.y} />
          </g>
          {#if tool === 'horizon'}
            {#each [['h-left', HANDLE_U[0]], ['h-mid', 0.5], ['h-right', HANDLE_U[1]]] as [id, u] (id)}
              {@const at = toScreen({ u, v: horizonAt(u) })}
              <circle class="lm-handle horizon" data-handle={id} cx={at.x} cy={at.y} r={id === 'h-mid' ? 6.5 : 5.5}>
                <title>{id === 'h-mid' ? 'Drag to raise or lower the horizon' : 'Drag to tilt the horizon'}</title>
              </circle>
            {/each}
          {/if}
        {:else if tool === 'horizon'}
          {@const a = toScreen({ u: 0, v: 0.5 })}
          {@const b = toScreen({ u: 1, v: 0.5 })}
          <line class="lm-horizon-guess" x1={a.x} y1={a.y} x2={b.x} y2={b.y} clip-path="url(#{uid}-clip)" />
        {/if}
        {#each voters as voter, index (index)}
          {@const pts = voter.points.map(([u, v]) => toScreen({ u, v }))}
          <polyline class="lm-voter" points={line(pts)} />
        {/each}
        {#if boxDrag}
          {@const a = toScreen({ u: Math.min(boxDrag[0], boxDrag[2]), v: Math.min(boxDrag[1], boxDrag[3]) })}
          {@const b = toScreen({ u: Math.max(boxDrag[0], boxDrag[2]), v: Math.max(boxDrag[1], boxDrag[3]) })}
          <rect class="lm-box" x={a.x} y={a.y} width={b.x - a.x} height={b.y - a.y} />
        {/if}
        {#each edges as [a, b], index (index)}
          {@const p = toScreen(a)}
          {@const q = toScreen(b)}
          <line class="lm-edge" x1={p.x} y1={p.y} x2={q.x} y2={q.y} />
        {/each}

        <!-- what is drawn: on the photo as traced, from the plan dashed where in view -->
        <g clip-path="url(#{uid}-clip)">
          {#each drawn as one (one.clue.id)}
            {@const on = one.clue.id === search.focus}
            <g class="lm-drawn" class:on class:plan={one.from === 'plan'} class:sky={one.sky} style:--kind={one.kind?.colour}>
              {#each one.read ?? [] as piece, index (index)}
                {#if piece.closed}
                  <polygon class="lm-drawn-read" points={line(piece.pts)} />
                {:else}
                  <polyline class="lm-drawn-read" points={line(piece.pts)} />
                {/if}
              {/each}
              {#if one.form === 'point'}
                <circle class="lm-drawn-point" data-clue={one.clue.id} cx={one.pts[0].x} cy={one.pts[0].y} r="7" />
              {:else if one.from === 'photo'}
                {#if one.form === 'polygon'}
                  <polygon class="lm-drawn-under" points={line(one.pts)} />
                  <polygon class="lm-drawn-shape fill" data-clue={one.clue.id} points={line(one.pts)} />
                {:else}
                  {#if one.band > 2}
                    <polyline class="lm-band" points={line(one.pts)} stroke-width={one.band} />
                  {/if}
                  {#each one.edge ? [one.pts, one.edge] : [one.pts] as pts, index (index)}
                    <polyline class="lm-drawn-under" points={line(pts)} />
                    <polyline class="lm-drawn-shape" data-clue={one.clue.id} points={line(pts)} />
                    <polyline class="lm-drawn-hit" data-clue={one.clue.id} points={line(pts)} />
                  {/each}
                {/if}
              {:else}
                {#each one.runs as run, index (index)}
                  {@const pts = run.closed ? [...run.pts, run.pts[0]] : run.pts}
                  <polyline class="lm-drawn-under" points={line(pts)} />
                  <polyline class="lm-drawn-shape" data-clue={one.clue.id} points={line(pts)} />
                  <polyline class="lm-drawn-hit" data-clue={one.clue.id} points={line(pts)} />
                {/each}
              {/if}
            </g>
          {/each}
        </g>
        {#each suggested as track, index (index)}
          {@const pts = track.points.map(([u, v]) => toScreen({ u, v }))}
          <g class="lm-suggest">
            <polyline class="lm-suggest-line" points={line(pts)} />
            <polyline class="lm-suggest-hit" data-suggest={index} points={line(pts)}><title>Keep this track</title></polyline>
          </g>
        {/each}
        {#each drawn as one (one.clue.id)}
          {@const on = one.clue.id === search.focus}
          <g class="lm-badge" class:on data-clue={one.clue.id} transform="translate({fmt(one.label.x)} {fmt(one.label.y)})" style:--kind={one.kind?.colour}>
            <circle r={on ? 9.5 : 8} />
            <text text-anchor="middle" dy="3.6">{one.n}</text>
          </g>
          {#if on}
            {#each one.corners as corner (corner.index)}
              <circle class="lm-handle" data-handle="corner" data-clue={one.clue.id} data-index={corner.index} cx={corner.x} cy={corner.y} r="5" style:--kind={one.kind?.colour}>
                <title>Drag this corner</title>
              </circle>
            {/each}
            {#if one.widthAt}
              <line class="lm-width-arm" x1={one.widthAt.mid.x} y1={one.widthAt.mid.y} x2={one.widthAt.x} y2={one.widthAt.y} style:--kind={one.kind?.colour} />
              <rect class="lm-handle width" data-handle="width" data-clue={one.clue.id} x={one.widthAt.x - 5} y={one.widthAt.y - 5} width="10" height="10" rx="2" style:--kind={one.kind?.colour}>
                <title>Drag to say how wide it is</title>
              </rect>
            {/if}
          {/if}
        {/each}

        <!-- points clicked -->
        {#if focused?.clue.how === 'click' && focusAt}
          <line class="lm-bearing" x1={focusAt.x} x2={focusAt.x} y1={Math.max(0, rect.y)} y2={Math.min(height, rect.y + rect.h)} stroke={focused.kind?.colour} />
        {/if}
        {#each clicked as one (one.clue.id)}
          {@const at = toScreen(one.clue.click)}
          {@const on = one.clue.id === search.focus}
          <g class="lm-marker" class:on class:none={one.clue.seen === false} data-clue={one.clue.id} transform="translate({at.x.toFixed(1)} {at.y.toFixed(1)})" style:--kind={one.kind?.colour}>
            {#if on}<circle class="lm-marker-halo" r="15" />{/if}
            <circle class="lm-marker-dot" r={on ? 11 : 9.5} />
            <text text-anchor="middle" dy="3.8">{one.n}</text>
          </g>
        {/each}

        <!-- a stroke under way -->
        {#if stroke.length > 1}
          <polyline class="lm-stroke" class:level={tool === 'horizon'} points={line(stroke.map(([u, v]) => toScreen({ u, v })))} />
        {/if}
        {#if clicking}
          {@const pts = clicking.points.map(([u, v]) => toScreen({ u, v }))}
          <polyline class="lm-stroke" points={line(hover ? [...pts, toScreen(hover)] : pts)} />
          {#each pts as p, index (index)}
            <circle class="lm-stroke-corner" class:first={index === 0 && clicking.form === 'polygon'} cx={p.x} cy={p.y} r={index === 0 && clicking.form === 'polygon' ? 5.5 : 3.5} />
          {/each}
        {/if}
      </svg>
    {/if}

    {#if focused && focusAt && !asking}
      <div class="lm-tag" class:flip={focusAt.x > width - 240} style:left="{focusAt.x}px" style:top="{focusAt.y}px" style:--kind={focused.kind?.colour}>
        <button
          type="button"
          class="lm-tag-kind"
          title="Change what it is"
          onclick={(event) => {
            const bounds = box.getBoundingClientRect();
            const own = event.currentTarget.getBoundingClientRect();
            asking = { x: own.left - bounds.left, y: own.bottom - bounds.top + 70, change: focused.clue.id };
          }}
        >
          <KindGlyph kind={focused.clue.kind} size={13} />
          <span>{focused.kind?.label}</span>
          <Icon name="chevronDown" size={10} />
        </button>
        <span class="lm-tag-where">{focused.clue.how === 'frame' ? elementText(focused.clue) : isDrawn(focused.clue) ? drawnText(focused.clue, view, units) : whereText(focused.clue, search.fov)}</span>
      </div>
    {/if}

    {#each SIDES as side (side.id)}
      {#if offFrame[side.id].length}
        <div class="lm-off {side.id}" aria-label="Off the frame, {side.id}">
          {#each offFrame[side.id] as one (one.clue.id)}
            <button
              type="button"
              class="lm-chip"
              class:on={one.clue.id === search.focus}
              class:none={one.clue.seen === false}
              style:--kind={one.kind?.colour}
              title="{one.kind?.label}, off the frame {side.id}"
              aria-label="Clue {one.n}: {one.kind?.label}, off the frame {side.id}"
              onclick={() => search.setFocus(one.clue.id)}
              ondblclick={(event) => {
                const bounds = box.getBoundingClientRect();
                asking = { x: event.clientX - bounds.left, y: event.clientY - bounds.top, change: one.clue.id };
              }}
            >
              <Icon name={side.id === 'left' ? 'chevronLeft' : side.id === 'right' ? 'chevronRight' : 'chevronDown'} size={11} />
              <span class="lm-chip-n">{one.n}</span>
              <KindGlyph kind={one.clue.kind} size={13} />
            </button>
          {/each}
        </div>
      {/if}
    {/each}

    <div class="lm-top">
      <div class="lm-top-left">
        <DrawTools {search} surface="photo" traceable={Boolean(target)} />
        {#if hint || edgeNote || traceNote}
          <div class="lm-tool-hint" class:warn={Boolean(edgeNote)}>
            <span role="status">{edgeNote || traceNote || hint}</span>
            {#if tool === 'outline' && !clicking && !search.edging}
              <span class="lm-modes" role="group" aria-label="How to outline">
                {#each OUTLINE_MODES as mode (mode.id)}
                  {@const locked = mode.id !== 'hand' && !target}
                  <button
                    type="button"
                    class:on={outlineNow === mode.id}
                    aria-pressed={outlineNow === mode.id}
                    disabled={locked}
                    title={locked ? 'Only a picture in the case can be read' : mode.title}
                    onclick={() => (outlineMode = mode.id)}>{mode.label}</button
                  >
                {/each}
              </span>
              {#if outlineNow === 'colour'}
                <input
                  class="lm-tolerance"
                  type="range"
                  min={TOLERANCE.min}
                  max={TOLERANCE.max}
                  step="1"
                  value={tolerance}
                  title="How far a colour may stray from the one clicked"
                  aria-label="Colour tolerance"
                  oninput={(event) => void refill(Number(event.currentTarget.value))}
                />
              {/if}
            {/if}
            {#if aboveMode && tool === 'line' && !clicking}
              <button type="button" disabled={!target} title={target ? 'Show the light tracks the app sees on the frame' : 'Only a picture in the case can be read'} onclick={() => void suggestTracks()}
                >Suggest tracks</button
              >
            {/if}
            {#if tool === 'horizon' && !edgeNote}
              <button
                type="button"
                disabled={!target}
                title={target ? 'Read it where the picture’s edges meet (Shift and a box: aim at a road)' : 'Only a picture in the case can be read'}
                onclick={() => void findHorizon()}>Find it</button
              >
              {#if horizon}
                {#if aboveMode}
                  <button type="button" onclick={() => search.setHorizon(null)} title="Let the horizon go: the tilt it gave stays">No horizon</button>
                {:else}
                  <button type="button" onclick={() => search.setHorizon(null)} title="Read the photo as taken level">Level</button>
                {/if}
              {/if}
            {/if}
          </div>
        {/if}
      </div>
      <span class="lm-gap"></span>
      {#if offerAbove}
        <div class="lm-bar lm-mode" class:told={droneFile && !aboveMode} role="group" aria-label="Where it was taken from">
          <button type="button" class:on={!aboveMode} aria-pressed={!aboveMode} title="A photo taken on the ground: its clues are read through the horizon" onclick={() => search.setMode('ground')}
            >From the ground</button
          >
          <button
            type="button"
            class:on={aboveMode}
            aria-pressed={aboveMode}
            title={droneFile ? 'The file says a drone took it' : 'A drone’s or an aircraft’s frame: traced as a map'}
            onclick={() => search.setMode('above')}>From above</button
          >
        </div>
      {/if}
      <button type="button" class="lm-bar lm-change" onclick={onchoose} title="Read another photo or frame" aria-label="Change the photo">
        <Icon name="image" size={13} /><span>Change</span>
      </button>
    </div>

    <div class="lm-bottom">
      {#if noLens && loaded && !aboveMode}
        <p class="lm-nudge" role="note">
          <span>No lens: ±{cost}° on each point</span>
          <button type="button" title="A phone’s usual camera" onclick={() => search.setLens({ zoom: ['normal'], file: false })}>Use ×1</button>
        </p>
      {/if}
      <div class="lm-bottom-row">
        {#if !aboveMode}
        <div class="lm-bar" role="group" aria-label="The lens" title="None ticked: any lens">
          <span class="lm-bar-name">Lens</span>
          {#if fileChip}
            <button type="button" class:on={search.lens.file} aria-pressed={search.lens.file} title={fileChip.title} onclick={() => search.setLens({ zoom: [], file: !search.lens.file })}
              >{fileChip.label}</button
            >
          {/if}
          {#each ZOOMS as word (word.id)}
            {@const on = !search.lens.file && search.lens.zoom.includes(word.id)}
            <button
              type="button"
              class:on
              aria-pressed={on}
              title={word.title}
              onclick={() => search.setLens({ zoom: toggleZoom(search.lens.file ? [] : search.lens.zoom, word.id), file: false })}>{word.label}</button
            >
          {/each}
        </div>
        <div class="lm-bar" role="group" aria-label="Where the eye stood">
          <span class="lm-bar-name">Eye</span>
          {#each EYES as eye (eye.id)}
            {@const on = search.camera.eye === eye.id}
            <button type="button" class:on aria-pressed={on} title={eye.title} onclick={() => search.setEye(eye.id)}>{eye.label}</button>
          {/each}
          {#if search.camera.eye === 'drone'}
            <label class="lm-eye-m" title="The drone’s height above the ground">
              <input
                class="mono"
                type="number"
                min="1"
                max="500"
                step="5"
                value={search.camera.eye_height_m}
                onchange={(event) => search.setEye('drone', Number(event.currentTarget.value))}
                aria-label="Drone height in metres"
              />m
            </label>
          {/if}
        </div>
        {/if}
        {#if picture.kind === 'video'}
          <div class="lm-bar lm-moment" role="group" aria-label="The moment read">
            <input
              type="range"
              min="0"
              max={Math.max(duration, 0.01)}
              step={1 / (fps || 25)}
              value={picture.at ?? 0}
              disabled={!(duration > 0)}
              oninput={(event) => setMoment(Number(event.currentTarget.value))}
              aria-label="The moment of the video the clues are read on"
            />
            <span class="mono">{clock(picture.at)}</span>
          </div>
        {/if}
        {#if zoom > 1}
          <button type="button" class="lm-bar lm-fit" onclick={fit} title="Show the whole photo (0)">×{zoom.toFixed(1)} Fit</button>
        {/if}
      </div>
    </div>

    {#if !search.items.length && loaded && !clicking && stroke.length < 2 && !suggested.length}
      <p class="lm-hint">{aboveMode ? 'Seen from above, the frame is a map: trace its roads and houses.' : 'Draw the road you stand on: it says the most. A drone looking down? Switch to From above.'}</p>
    {/if}
    {#if failed}
      <p class="lm-note bad">{failed}</p>
    {:else if !loaded}
      <p class="lm-note">Opening…</p>
    {/if}

    {#if asking}
      <KindPicker
        x={asking.x}
        y={asking.y}
        {width}
        {height}
        heading={askingHeading}
        current={asking.change ? (search.items.find((one) => one.id === asking.change)?.kind ?? null) : null}
        only={aboveMode && asking.change ? kindsFor(search.items.find((one) => one.id === asking.change)?.form ?? 'line') : null}
        onpick={picked}
        onclose={() => (asking = null)}
      />
    {/if}
  {/if}
</div>

<style>
  .lm-photo {
    position: relative;
    width: 100%;
    height: 100%;
    overflow: clip;
    background: #0b0d10;
    outline: none;
    touch-action: none;
    user-select: none;
  }
  .lm-photo:focus-visible {
    box-shadow: inset 0 0 0 2px var(--accent);
  }
  .lm-media {
    position: absolute;
    max-width: none;
    object-fit: fill;
    pointer-events: none;
  }
  .lm-marks {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
  }
  .lm-bearing {
    stroke-width: 1.5;
    stroke-dasharray: 5 5;
    opacity: 0.75;
    pointer-events: none;
  }
  /* the horizon: a quiet dashed line, bright while its tool is out */
  .lm-horizon line {
    pointer-events: none;
  }
  .lm-horizon-under {
    stroke: rgba(11, 13, 16, 0.55);
    stroke-width: 3;
  }
  .lm-horizon-line {
    stroke: rgba(255, 255, 255, 0.55);
    stroke-width: 1.25;
    stroke-dasharray: 10 6;
  }
  .lm-horizon.out .lm-horizon-line {
    stroke: var(--accent);
    stroke-width: 1.75;
  }
  .lm-horizon-guess {
    stroke: rgba(255, 255, 255, 0.28);
    stroke-width: 1;
    stroke-dasharray: 2 6;
    pointer-events: none;
  }
  /* a traced line's width on the frame, to scale */
  .lm-band {
    fill: none;
    stroke: var(--kind);
    stroke-linecap: round;
    stroke-linejoin: round;
    opacity: 0.25;
    pointer-events: none;
  }
  /* a track the app saw, to keep or leave */
  .lm-suggest-line {
    fill: none;
    stroke: var(--accent);
    stroke-width: 2;
    stroke-dasharray: 4 5;
    stroke-linecap: round;
    opacity: 0.8;
    pointer-events: none;
  }
  .lm-suggest-hit {
    fill: none;
    stroke: transparent;
    stroke-width: 14;
    cursor: copy;
  }
  .lm-suggest-hit:hover + .lm-suggest-line,
  .lm-suggest:hover .lm-suggest-line {
    opacity: 1;
    stroke-dasharray: none;
  }
  /* the file says a drone took it: the switch says so */
  .lm-mode.told {
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--accent) 60%, transparent);
  }
  /* the edges the horizon was found from, faint, so the analyst can judge them */
  .lm-voter {
    fill: none;
    stroke: var(--accent);
    stroke-width: 1.5;
    stroke-linecap: round;
    opacity: 0.45;
    pointer-events: none;
  }
  .lm-box {
    fill: color-mix(in srgb, var(--accent) 8%, transparent);
    stroke: var(--accent);
    stroke-width: 1.5;
    stroke-dasharray: 6 4;
    pointer-events: none;
  }
  .lm-edge {
    stroke: var(--accent);
    stroke-width: 1.5;
    stroke-dasharray: 6 4;
    pointer-events: none;
  }
  /* drawn things in their kind's colour over a dark edge, so they read on any photo */
  .lm-drawn-under {
    fill: none;
    stroke: rgba(11, 13, 16, 0.7);
    stroke-width: 5;
    stroke-linejoin: round;
    stroke-linecap: round;
    pointer-events: none;
  }
  .lm-drawn-shape {
    fill: none;
    stroke: var(--kind);
    stroke-width: 2.5;
    stroke-linejoin: round;
    stroke-linecap: round;
    cursor: move;
    transition: stroke-width var(--motion-hover) var(--ease);
  }
  .lm-drawn-shape.fill {
    fill: color-mix(in srgb, var(--kind) 18%, transparent);
  }
  .lm-drawn.on .lm-drawn-shape {
    stroke-width: 3.25;
  }
  .lm-drawn.plan .lm-drawn-shape {
    stroke-dasharray: 7 5;
    cursor: pointer;
  }
  .lm-drawn:not(.on) .lm-drawn-shape {
    opacity: 0.85;
  }
  .lm-drawn-hit {
    fill: none;
    stroke: transparent;
    stroke-width: 14;
    cursor: move;
  }
  .lm-drawn.plan .lm-drawn-hit {
    cursor: pointer;
  }
  /* what the ground makes of a stroke, laid back on the photo */
  .lm-drawn-read {
    fill: none;
    stroke: #fff;
    stroke-width: 1.25;
    stroke-dasharray: 3 4;
    opacity: 0.7;
    pointer-events: none;
  }
  /* nothing of it on the ground: a ghost of a stroke */
  .lm-drawn.sky .lm-drawn-shape {
    stroke-dasharray: 2 5;
    opacity: 0.6;
  }
  .lm-drawn-point {
    fill: rgba(11, 13, 16, 0.7);
    stroke: var(--kind);
    stroke-width: 2;
    stroke-dasharray: 3 2;
    cursor: pointer;
  }
  .lm-badge {
    cursor: pointer;
  }
  .lm-badge circle {
    fill: var(--kind);
    stroke: #0b0d10;
    stroke-width: 2;
  }
  .lm-badge.on circle {
    stroke: #fff;
  }
  .lm-badge text,
  .lm-marker text {
    fill: #111;
    font-size: 10.5px;
    font-weight: 700;
    pointer-events: none;
  }
  .lm-handle {
    fill: #fff;
    stroke: var(--kind, var(--accent));
    stroke-width: 2;
    cursor: grab;
    transition: r var(--motion-hover) var(--ease);
  }
  .lm-handle:hover {
    r: 7;
  }
  .lm-width-arm {
    stroke: var(--kind);
    stroke-width: 1.25;
    stroke-dasharray: 2 3;
    pointer-events: none;
  }
  .lm-handle.width {
    cursor: ew-resize;
  }
  .lm-handle.horizon {
    stroke: var(--accent);
  }
  .lm-marker {
    cursor: grab;
  }
  .lm-marker-dot {
    fill: var(--kind);
    stroke: #0b0d10;
    stroke-width: 2;
  }
  .lm-marker-halo {
    fill: none;
    stroke: #fff;
    stroke-width: 2;
    opacity: 0.9;
  }
  .lm-marker text {
    font-size: 11px;
  }
  /* none that way: a ring, the number in its colour */
  .lm-marker.none .lm-marker-dot {
    fill: rgba(11, 13, 16, 0.82);
    stroke: var(--kind);
    stroke-dasharray: 3 2;
  }
  .lm-marker.none text {
    fill: var(--kind);
  }
  .lm-stroke {
    fill: none;
    stroke: var(--accent);
    stroke-width: 2.5;
    stroke-linejoin: round;
    stroke-linecap: round;
    stroke-dasharray: 6 4;
    pointer-events: none;
  }
  .lm-stroke.level {
    stroke-dasharray: 10 6;
  }
  .lm-stroke-corner {
    fill: var(--accent);
    stroke: #0b0d10;
    stroke-width: 1.5;
    pointer-events: none;
  }
  .lm-stroke-corner.first {
    fill: #0b0d10;
    stroke: var(--accent);
    stroke-width: 2;
  }
  .lm-tag {
    position: absolute;
    z-index: 3;
    display: flex;
    align-items: center;
    gap: 6px;
    max-width: 300px;
    padding: 2px 9px 2px 3px;
    border-radius: 999px;
    transform: translate(18px, -50%);
    background: rgba(11, 13, 16, 0.86);
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--kind) 55%, transparent);
    color: var(--kind);
    font-size: var(--fs-xs);
    white-space: nowrap;
    animation: lm-fade var(--motion-pop) var(--ease-out);
  }
  .lm-tag.flip {
    transform: translate(calc(-100% - 18px), -50%);
  }
  .lm-tag-kind {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 22px;
    padding: 0 7px 0 6px;
    border: none;
    border-radius: 999px;
    background: color-mix(in srgb, var(--kind) 14%, transparent);
    color: var(--kind);
    font: inherit;
    cursor: pointer;
  }
  .lm-tag-kind span {
    color: #e8e8e8;
    font-weight: 600;
  }
  .lm-tag-kind:hover {
    background: color-mix(in srgb, var(--kind) 26%, transparent);
  }
  .lm-tag-where {
    overflow: hidden;
    color: #b9b9b9;
    text-overflow: ellipsis;
  }
  /* things off the frame, along the edge they stand past */
  .lm-off {
    position: absolute;
    z-index: 2;
    display: flex;
    gap: 6px;
  }
  .lm-off.left,
  .lm-off.right {
    top: 50%;
    flex-direction: column;
    transform: translateY(-50%);
  }
  .lm-off.left {
    left: 10px;
  }
  .lm-off.right {
    right: 10px;
  }
  .lm-off.behind {
    left: 50%;
    bottom: 96px;
    transform: translateX(-50%);
  }
  .lm-chip {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    height: 26px;
    padding: 0 8px 0 5px;
    border: none;
    border-radius: 999px;
    background: rgba(11, 13, 16, 0.84);
    box-shadow: 0 0 0 1.5px var(--kind);
    color: var(--kind);
    font: inherit;
    font-size: 11px;
    font-weight: 700;
    cursor: pointer;
    transition: box-shadow var(--motion-hover) var(--ease);
  }
  .lm-chip.on {
    box-shadow:
      0 0 0 1.5px var(--kind),
      0 0 0 4px rgba(255, 255, 255, 0.85);
  }
  .lm-chip.none {
    box-shadow: 0 0 0 1.5px color-mix(in srgb, var(--kind) 55%, transparent);
    opacity: 0.85;
  }
  .lm-chip-n {
    color: #e8e8e8;
  }
  .lm-top,
  .lm-bottom {
    position: absolute;
    left: 10px;
    right: 10px;
    z-index: 4;
    display: flex;
    gap: 6px;
    pointer-events: none;
  }
  .lm-top {
    top: 10px;
    align-items: flex-start;
  }
  .lm-top-left {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
    min-width: 0;
  }
  /* clear of the column's enlarge button, bottom right */
  .lm-bottom {
    bottom: 10px;
    right: 48px;
    flex-direction: column;
    align-items: flex-start;
  }
  .lm-bottom-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
  }
  .lm-gap {
    flex: 1;
  }
  .lm-tool-hint {
    display: inline-flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    max-width: 100%;
    margin: 0;
    padding: 4px 10px;
    border-radius: var(--r-md);
    background: rgba(11, 13, 16, 0.8);
    color: #d4d4d4;
    font-size: var(--fs-xs);
    pointer-events: auto;
    animation: lm-fade var(--motion-pop) var(--ease-out);
  }
  .lm-modes {
    display: inline-flex;
    gap: 2px;
  }
  .lm-tool-hint .lm-modes button.on {
    border-color: var(--accent);
    color: var(--accent);
  }
  .lm-tool-hint button:disabled {
    opacity: 0.45;
    cursor: default;
  }
  .lm-tolerance {
    width: 90px;
    accent-color: var(--accent);
  }
  .lm-tool-hint.warn {
    color: var(--warn);
  }
  .lm-tool-hint button,
  .lm-nudge button {
    height: 22px;
    padding: 0 8px;
    border: 1px solid var(--border-strong);
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-1);
    font: inherit;
    cursor: pointer;
  }
  .lm-tool-hint button:hover,
  .lm-nudge button:hover {
    border-color: var(--accent);
    color: var(--accent);
  }
  .lm-nudge {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin: 0;
    padding: 3px 4px 3px 10px;
    border-radius: var(--r-md);
    background: rgba(11, 13, 16, 0.84);
    box-shadow: 0 0 0 1px color-mix(in srgb, var(--warn) 40%, transparent);
    color: #e2d2b0;
    font-size: var(--fs-xs);
    pointer-events: auto;
    animation: lm-fade var(--motion-pop) var(--ease-out);
  }
  .lm-bar {
    display: inline-flex;
    align-items: center;
    gap: 2px;
    padding: 3px;
    border: none;
    border-radius: var(--r-md);
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
    box-shadow: 0 0 0 1px var(--border);
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    pointer-events: auto;
  }
  .lm-bar-name {
    padding: 0 6px 0 5px;
    color: var(--text-3);
    font-size: 10px;
    font-weight: 600;
    letter-spacing: 0.05em;
    text-transform: uppercase;
  }
  .lm-bar button,
  button.lm-bar {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    height: 26px;
    padding: 0 8px;
    border: none;
    border-radius: var(--r-sm);
    background: transparent;
    color: var(--text-2);
    font: inherit;
    font-size: var(--fs-xs);
    cursor: pointer;
    transition:
      background var(--motion-hover) var(--ease),
      color var(--motion-hover) var(--ease);
  }
  button.lm-bar {
    padding: 0 10px 0 8px;
    height: 32px;
    background: color-mix(in srgb, var(--bg-1) 88%, transparent);
  }
  .lm-bar button:hover,
  button.lm-bar:hover {
    color: var(--text-1);
    background: color-mix(in srgb, var(--text-1) 7%, transparent);
  }
  .lm-bar button.on {
    color: var(--accent);
    background: var(--accent-soft);
  }
  .lm-eye-m {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    padding: 0 6px 0 2px;
    color: var(--text-3);
  }
  .lm-eye-m input {
    width: 52px;
    height: 22px;
    padding: 0 5px;
    border: 1px solid var(--border);
    border-radius: var(--r-sm);
    background: var(--bg-0);
    color: var(--text-1);
    font-size: var(--fs-xs);
  }
  .lm-moment {
    gap: 8px;
    padding: 3px 10px;
    flex: 1;
    min-width: 160px;
    max-width: 360px;
  }
  .lm-moment input {
    flex: 1;
    min-width: 0;
    accent-color: var(--accent);
  }
  .lm-moment .mono {
    color: var(--text-1);
  }
  .lm-hint {
    position: absolute;
    left: 50%;
    top: 50%;
    z-index: 2;
    max-width: calc(100% - 48px);
    margin: 0;
    padding: 6px 12px;
    border-radius: 999px;
    transform: translate(-50%, -50%);
    background: rgba(11, 13, 16, 0.78);
    color: #dcdcdc;
    font-size: var(--fs-sm);
    text-align: center;
    pointer-events: none;
    animation: lm-fade var(--motion-pop) var(--ease-out);
  }
  @keyframes lm-fade {
    from {
      opacity: 0;
    }
  }
  .lm-note {
    position: absolute;
    left: 50%;
    top: 50%;
    margin: 0;
    transform: translate(-50%, -50%);
    color: var(--text-2);
    font-size: var(--fs-sm);
    pointer-events: none;
  }
  .lm-note.bad {
    color: var(--danger);
  }
  .lm-photo-empty {
    position: absolute;
    inset: 0;
    display: grid;
    place-content: center;
    justify-items: center;
    gap: 12px;
    color: var(--text-2);
    cursor: default;
  }
  .lm-photo-empty p {
    margin: 0;
  }
  .lm-photo-empty-mark {
    display: grid;
    place-items: center;
    width: 46px;
    height: 46px;
    border-radius: 50%;
    background: var(--bg-2);
    color: var(--text-2);
  }
</style>
