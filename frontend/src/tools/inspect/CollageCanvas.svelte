<script>
  import { untrack } from 'svelte';
  import {
    quadTransform, quadCentroid, rotateQuad, quadEdgeMidpoints, scaleQuad,
    quadsBounds, moveQuads, rotateQuads, scaleQuads, quadUnitAt, fitView, translateQuad,
  } from '../../lib/inspect.js';
  import { BRUSH_MAX, BRUSH_MIN, erase, paint, pieceFrame, strokePoint } from '../../lib/excludeBrush.js';
  import { readWheel } from '../../lib/wheelGesture.js';
  import { uiState } from '../../lib/state.svelte.js';
  import { anyOverlayOpen } from '../../lib/overlayStack.js';
  import { levelShift } from '../../lib/straighten.js';
  import { CUT_MIN_SCREEN, CUT_SNAP_SCREEN, cutOf, dragCut, snapLines } from '../../lib/collageCut.js';
  import { cutBounds } from '../../lib/inspect.js';
  import { leftOutLine, leftOutWords } from '../../lib/leftOut.js';
  import { seamClipPath, seamHoles } from '../../lib/seams.js';
  import { shortcut } from '../../lib/keys.js';
  import Icon from '../../components/Icon.svelte';

  // Interactive collage surface. Each node is a piece (a frame or a case image)
  // placed as a 4-point quad in canvas pixels. Drag the body to move all four
  // corners together; drag a corner handle to warp, for a hand-made panorama. The
  // same quads go to the backend, which renders the full-res warp with PIL (see
  // compose_perspective).
  //
  // Selection is a *set*: shift-click adds/removes a piece. One piece gets the
  // per-piece handles (warp corners, side resize, rotate, toolbar); several get
  // a single block frame that moves/rotates/scales them as one rigid unit.
  // `level` is the line drawn to straighten the collage by (lib/straighten.js): while it is drawn, a click
  // anywhere adds a point to it instead of moving pieces.
  // `view` is how close the canvas is looked at: `zoom` 1 is the collage fitted in the pane, and
  // `x`, `y` the pan in screen pixels. It is the tool's; `fitPieces` frames the pieces whole,
  // and `fitted` says whether the view does.
  // `brush` paints, on a piece, what auto-stitch must not match on (`{ on, size, erase }`,
  // lib/excludeBrush.js). `unstitched` names the pieces the last stitch left where they were,
  // `{ id, why, mode }`: outlined, saying why, until moved.
  // `collage.clip` is the frame its picture is cut to (lib/collageCut.js): the pieces are drawn
  // cut to it. `cut` is that frame being drawn, `{ editing, frame }`: the pieces whole, what lies
  // outside dimmed, its edges and corners in hand.
  let {
    collage, selectedIds = $bindable([]), requestCrop, level = $bindable(null),
    view = $bindable(), brush = $bindable(null), unstitched = $bindable([]), fitted = $bindable(true),
    cut = $bindable(null),
  } = $props();
  // its own while no tool binds one
  const ownView = $state({ zoom: 1, x: 0, y: 0 });
  const cam = $derived(view ?? ownView);

  let wrapEl = $state();
  let availW = $state(800);
  let availH = $state(600);
  let movingIds = $state([]); // pieces being dragged — semi-transparent to align

  const isSel = (id) => selectedIds.includes(id);
  const selectedNodes = $derived(collage.nodes.filter((n) => isSel(n.id)));
  const soloId = $derived(selectedNodes.length === 1 ? selectedNodes[0].id : null);
  // the block frame: only once several pieces are selected
  const groupBox = $derived(
    selectedNodes.length > 1 ? quadsBounds(selectedNodes.map((n) => n.quad)) : null
  );

  function toggleSel(id) {
    selectedIds = isSel(id) ? selectedIds.filter((x) => x !== id) : [...selectedIds, id];
  }

  const cw = $derived(collage.width);
  const ch = $derived(collage.height);
  const fitScale = $derived(Math.min(availW / cw, availH / ch, 1) || 1);
  const scale = $derived(fitScale * cam.zoom);

  function boxOf(node) {
    return { w: node.w || 320, h: node.h || 240, url: node.url };
  }

  // client px -> canvas px (the inner surface is translated then scaled, origin 0 0)
  function toCanvas(e) {
    const r = wrapEl.getBoundingClientRect();
    return [(e.clientX - r.left - cam.x) / scale, (e.clientY - r.top - cam.y) / scale];
  }

  // A mouse wheel and a pinch zoom toward the pointer, so the feature under the cursor
  // stays put: pixel-level alignment needs to get closer than the fitted view. Two
  // fingers on a touchpad pan (lib/wheelGesture.js).
  const wheel = { pad: 0 };
  function onWheel(e) {
    e.preventDefault();
    const asked = readWheel(e, wheel);
    if (!asked) return;
    if (asked.kind === 'pan') {
      cam.x += asked.dx;
      cam.y += asked.dy;
      return;
    }
    const r = wrapEl.getBoundingClientRect();
    const px = e.clientX - r.left;
    const py = e.clientY - r.top;
    const old = scale;
    const next = Math.min(Math.max(cam.zoom * asked.factor, 0.2), 8);
    const k = fitScale * next;
    cam.x = px - ((px - cam.x) / old) * k;
    cam.y = py - ((py - cam.y) / old) * k;
    cam.zoom = next;
  }

  // -- the pieces whole -----------------------------------------------------------------
  // The pieces as the collage shows them: cut to its frame once it has one, whole while the
  // frame is drawn.
  const clipShown = $derived(collage.clip && !cut?.editing ? collage.clip : null);
  const shownBox = $derived(clipShown ? cutBounds(collage.nodes, clipShown) : null);
  const pieceView = $derived(
    fitView(
      shownBox
        ? [[[shownBox.minX, shownBox.minY], [shownBox.minX + shownBox.width, shownBox.minY + shownBox.height]]]
        : collage.nodes.map((n) => n.quad),
      { width: availW, height: availH },
      { width: cw, height: ch },
    ),
  );
  // A view framed as Fit frames it stays framed while the pane changes size (the window,
  // the case sidebar, the bar over the canvas taking one line): `fitPane` is the pane it
  // was framed in, dropped once the analyst moves the view.
  let fitPane = null;
  $effect(() => {
    const at = pieceView;
    const pane = { w: availW, h: availH };
    void [cam.zoom, cam.x, cam.y];
    untrack(() => {
      if (fitPane && (fitPane.w !== pane.w || fitPane.h !== pane.h)) {
        Object.assign(cam, at);
        fitPane = pane;
      }
    });
    fitted = Math.abs(cam.zoom - at.zoom) < 1e-3 && Math.abs(cam.x - at.x) < 0.5 && Math.abs(cam.y - at.y) < 0.5;
    if (!fitted && fitPane && fitPane.w === pane.w && fitPane.h === pane.h) fitPane = null;
  });

  /** Frame every piece, a margin around them; the whole canvas when there is none. */
  export function fitPieces() {
    Object.assign(cam, pieceView);
    fitPane = { w: availW, h: availH };
  }

  // A collage opens framed on its pieces, as Fit frames them, once the pane has its size. A new
  // one opens empty, on the whole canvas, and its first pieces leave the view alone.
  let framedOnOpen = false;
  $effect(() => {
    void [availW, availH];
    if (framedOnOpen || !wrapEl) return;
    if (!collage.nodes.length) {
      framedOnOpen = true;
      return;
    }
    const pane = { width: wrapEl.clientWidth, height: wrapEl.clientHeight };
    if (!(pane.width > 0 && pane.height > 0)) return;
    framedOnOpen = true;
    availW = pane.width;
    availH = pane.height;
    fitPieces();
  });

  // The pieces the last stitch left where they were, by id, with why.
  const leftOut = $derived(new Map(unstitched.map((piece) => [piece.id, piece])));

  // Where the stitched pieces meet, as the saved picture has them (lib/seams.js): what each
  // piece is drawn without. A piece in hand is drawn whole, to be lined up.
  const holes = $derived(seamHoles(collage.nodes));

  /** Pieces moved by hand are no longer the ones a stitch left out. */
  function placed(ids) {
    if (unstitched.length && ids.some((id) => leftOut.has(id))) {
      unstitched = unstitched.filter((piece) => !ids.includes(piece.id));
    }
  }

  // A drag looks around the canvas: on the background, on a piece not in hand, and with the
  // middle button anywhere, so a panorama filling the view still pans. A click that did not
  // move does `pick`: on the background it puts down what was in hand.
  function startPan(e, pick = () => (selectedIds = [])) {
    if (e.button !== 0 && e.button !== 1) return;
    const sx = e.clientX;
    const sy = e.clientY;
    const ox = cam.x;
    const oy = cam.y;
    let moved = false;
    const move = (ev) => {
      // the jitter of a click does not count as a drag
      if (Math.hypot(ev.clientX - sx, ev.clientY - sy) >= 3) moved = true;
      cam.x = ox + ev.clientX - sx;
      cam.y = oy + ev.clientY - sy;
    };
    const up = () => {
      if (!moved && e.button === 0) pick();
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // Only what is in hand moves. Shift-click adds/removes a piece from the block without
  // moving anything. A piece *outside* the block pans on a drag, and a click takes just it
  // in hand; pressing one already *inside* the block keeps the whole selection, so the drag
  // carries every piece — and, if the pointer never really moved, collapses to that single
  // piece on release (a plain click still means "just this one").
  function startMove(e, node) {
    e.preventDefault();
    if (e.button === 1) {
      startPan(e);
      return;
    }
    if (e.button !== 0) return;
    if (brush?.on) {
      startPaint(e, node);
      return;
    }
    if (e.shiftKey) {
      toggleSel(node.id);
      return;
    }
    if (!isSel(node.id)) {
      startPan(e, () => (selectedIds = [node.id]));
      return;
    }
    const group = collage.nodes.filter((n) => isSel(n.id));
    const base = group.map((n) => n.quad.map(([x, y]) => [x, y]));
    const [px, py] = toCanvas(e);
    let moved = false;
    const move = (ev) => {
      const [nx, ny] = toCanvas(ev);
      if (!moved) {
        // ignore the sub-pixel jitter of a click, so it can still collapse the block
        if (Math.hypot(nx - px, ny - py) * scale < 3) return;
        moved = true;
        movingIds = group.map((n) => n.id); // once, not on every move
        placed(movingIds);
      }
      // always re-derive from the quads captured at press: accumulating deltas
      // would drift the piece away from the pointer over a long drag
      const out = moveQuads(base, nx - px, ny - py);
      group.forEach((n, i) => { n.quad = out[i]; });
    };
    const up = () => {
      if (!moved && group.length > 1) selectedIds = [node.id];
      movingIds = [];
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // Block rotate / resize share one shape: snapshot the selected quads and the
  // pivot *once* at press, then map a pure group transform over them until
  // release. Re-deriving the pivot mid-drag would chase the block's own bounding
  // box and walk it away under the pointer.
  function dragGroup(e, transform) {
    e.preventDefault();
    e.stopPropagation();
    const group = collage.nodes.filter((n) => isSel(n.id));
    const base = group.map((n) => n.quad.map(([x, y]) => [x, y]));
    const bounds = quadsBounds(base);
    if (!bounds) return;
    const c = bounds.center;
    const start = toCanvas(e);
    const move = (ev) => {
      const out = transform(base, c, toCanvas(ev), start);
      group.forEach((n, i) => { n.quad = out[i]; });
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // Angle the pointer has swept around the block's centre since the press.
  const startGroupRotate = (e) =>
    dragGroup(e, (base, c, [mx, my], [sx, sy]) =>
      rotateQuads(base, Math.atan2(my - c[1], mx - c[0]) - Math.atan2(sy - c[1], sx - c[0]), c));

  // Uniform scale about the block's centre, tracking the handle's distance from
  // it — the block grows as one, so the pieces spread apart instead of each
  // swelling in place (matches the per-piece side handles' feel).
  const startGroupResize = (e) =>
    dragGroup(e, (base, c, [mx, my], [sx, sy]) => {
      const d0 = Math.hypot(sx - c[0], sy - c[1]) || 1;
      const k = Math.min(20, Math.max(0.05, Math.hypot(mx - c[0], my - c[1]) / d0));
      return scaleQuads(base, k, c);
    });

  function startWarp(e, node, corner) {
    e.preventDefault();
    e.stopPropagation();
    selectedIds = [node.id];
    const move = (ev) => {
      node.quad[corner] = toCanvas(ev);
      node.quad = [...node.quad];
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // Square side handles: uniform scale of the whole piece about its centroid
  // (not a one-axis stretch). Dragging a side out enlarges, in shrinks; the
  // factor tracks the handle's distance from the centre, so it composes with the
  // per-corner warp (round handles) and holds up on an already-warped piece.
  function startEdgeResize(e, node, side) {
    e.preventDefault();
    e.stopPropagation();
    selectedIds = [node.id];
    const c = quadCentroid(node.quad);
    const base = node.quad.map(([x, y]) => [x, y]);
    const mid = quadEdgeMidpoints(base)[side];
    const dl = Math.hypot(mid.x - c[0], mid.y - c[1]) || 1;
    const ux = (mid.x - c[0]) / dl;
    const uy = (mid.y - c[1]) / dl;
    const [sx, sy] = toCanvas(e);
    const d0 = (sx - c[0]) * ux + (sy - c[1]) * uy || dl; // start projection
    const move = (ev) => {
      const [mx, my] = toCanvas(ev);
      const d = (mx - c[0]) * ux + (my - c[1]) * uy;
      const k = Math.min(20, Math.max(0.05, d / d0));
      node.quad = scaleQuad(base, k, c);
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // Nudge the piece one step up/down the stacking order (swap with its
  // neighbour). The right panel keeps the all-the-way Front/Back buttons.
  function stepZ(node, dir) {
    const nodes = collage.nodes;
    const i = nodes.findIndex((n) => n.id === node.id);
    const j = i + dir;
    if (i < 0 || j < 0 || j >= nodes.length) return;
    [nodes[i], nodes[j]] = [nodes[j], nodes[i]];
    collage.nodes = [...nodes];
  }

  // Delete / Backspace removes every selected piece. The Collage tool stays
  // mounted when another tab is shown, so bail unless it is the visible tool —
  // and when typing in a field or when a modal (e.g. the crop editor) is open.
  function onKey(e) {
    if (uiState.tool !== 'collage') return;
    // While the cut is drawn, Enter keeps it and Esc leaves it as it was.
    if (cut?.editing && !anyOverlayOpen()) {
      const t = e.target;
      const typing = t && (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || t.isContentEditable);
      if (!typing && (e.key === 'Enter' || e.key === 'Escape')) {
        e.preventDefault();
        if (e.key === 'Enter') collage.clip = cutOf(cut.frame, collage.nodes);
        cut.editing = false;
        return;
      }
    }
    // While the level line is drawn, or still shown, Ctrl+Z takes its last point back (Collage leaves
    // the layout's undo alone then).
    if (level && (level.drawing || level.points.length) && !anyOverlayOpen()) {
      const t = e.target;
      const typing = t && (t.tagName === 'INPUT' || t.tagName === 'TEXTAREA' || t.isContentEditable);
      const undo = (e.ctrlKey || e.metaKey) && !e.shiftKey && e.key.toLowerCase() === 'z';
      const back = undo || (level.drawing && (e.key === 'Backspace' || e.key === 'Delete'));
      if (!typing && (back || (level.drawing && (e.key === 'Escape' || e.key === 'Enter')))) {
        if (back) level.points = level.points.slice(0, -1);
        else level.drawing = false;
        e.preventDefault();
        return;
      }
      if (level.drawing) return;
    }
    const t = e.target;
    const typing = t && (['INPUT', 'TEXTAREA', 'SELECT'].includes(t.tagName) || t.isContentEditable);
    if (typing || anyOverlayOpen()) return;
    // the brush: Esc puts it down, [ and ] change its size
    if (brush?.on && !(e.ctrlKey || e.metaKey)) {
      const step = e.key === '[' ? -BRUSH_STEP : e.key === ']' ? BRUSH_STEP : 0;
      if (step || e.key === 'Escape') {
        e.preventDefault();
        if (step) brush.size = Math.min(BRUSH_MAX, Math.max(BRUSH_MIN, brush.size + step));
        else brush.on = false;
        return;
      }
    }
    // Ctrl+A takes every piece in hand
    if ((e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey && e.key.toLowerCase() === 'a' && collage.nodes.length) {
      e.preventDefault();
      selectedIds = collage.nodes.map((n) => n.id);
      return;
    }
    if (!selectedIds.length) return;
    // The arrows nudge what is selected a canvas pixel, ten with Shift. A burst of them
    // is one undo, as a drag is (the tool's history waits for the moves to stop).
    const arrow = ARROWS[e.key];
    // a control that moves by the arrows itself keeps them, such as the moment's player bar
    const steers = typeof t?.closest === 'function' && t.closest(STEERED);
    if (arrow && !steers && !(e.ctrlKey || e.metaKey || e.altKey)) {
      e.preventDefault();
      const by = e.shiftKey ? 10 : 1;
      for (const n of collage.nodes) if (isSel(n.id)) n.quad = translateQuad(n.quad, arrow[0] * by, arrow[1] * by);
      placed(selectedIds);
      return;
    }
    if (e.key !== 'Delete' && e.key !== 'Backspace') return;
    e.preventDefault();
    collage.nodes = collage.nodes.filter((n) => !isSel(n.id));
    selectedIds = [];
  }

  const ARROWS = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] };
  const STEERED = '[role="slider"], [role="radiogroup"], [role="menu"], [role="listbox"], [role="tablist"]';
  const BRUSH_STEP = 8;

  // -- the brush --------------------------------------------------------------------------
  // A stroke goes on the piece it starts on, in the picture the stitch receives
  // (lib/excludeBrush.js), and the piece is selected so its strokes can be cleared. Alt,
  // or Erase, takes paint off instead. The size is the ring's, in screen pixels, so the
  // brush feels the same however close the canvas is.
  let ring = $state(null); // where the brush ring is over the pane, screen pixels, and whether it erases

  /** A piece's width on the canvas, along its top and bottom edges. */
  const across = (q) => (Math.hypot(q[1][0] - q[0][0], q[1][1] - q[0][1]) + Math.hypot(q[2][0] - q[3][0], q[2][1] - q[3][1])) / 2 || 1;

  function startPaint(e, node) {
    if (e.button !== 0 || !node.url) return;
    selectedIds = [node.id];
    const frame = pieceFrame(node);
    // the radius as a fraction of the stitched picture's width, fixed for the stroke
    const radius = (brush.size / 2 / (scale * across(node.quad))) * frame.ratio;
    const aspect = node.w > 0 ? node.h / node.w : 1;
    let fresh = true;
    const at = (ev) => {
      const unit = quadUnitAt(node.quad, toCanvas(ev));
      const spot = unit ? frame.toStitch(unit) : null;
      if (!spot) {
        fresh = true;
        return;
      }
      if (brush.erase || ev.altKey) {
        const left = erase(node.exclude, spot, radius, aspect);
        if (left) node.exclude = left;
        fresh = true;
        return;
      }
      const point = strokePoint(spot, radius);
      if (!point) {
        fresh = true;
        return;
      }
      const next = paint(node.exclude, point, radius, { start: fresh });
      if (next) node.exclude = next;
      fresh = false;
    };
    at(e);
    const up = () => {
      window.removeEventListener('pointermove', at);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', at);
    window.addEventListener('pointerup', up);
  }

  function moveRing(e) {
    if (!brush?.on) return;
    const r = wrapEl.getBoundingClientRect();
    ring = { x: e.clientX - r.left, y: e.clientY - r.top, erase: brush.erase || e.altKey };
  }

  /** A piece's strokes as the canvas shows them: in its shown picture's pixels. */
  function strokesShown(node) {
    const frame = pieceFrame(node);
    const w = node.w || 1;
    const h = node.h || 1;
    return (node.exclude ?? []).map((stroke) => {
      const points = stroke.points.map((p) => frame.toShown(p)).map(([x, y]) => [x * w, y * h]);
      return { points, width: ((2 * stroke.radius) / frame.ratio) * w };
    });
  }

  // Where the pointer is over the canvas while the line is drawn: the curve runs on to it, as the
  // next click would make it.
  let levelHover = $state(null);
  const LEVEL_GRAB = 8; // screen pixels around a point that pick it up instead of adding one

  function levelPointAt([x, y]) {
    return level.points.findIndex(([px, py]) => Math.hypot(px - x, py - y) * scale <= LEVEL_GRAB);
  }

  // The line as Straighten will read it: the rounded curve through the clicks (lib/straighten.js),
  // not the clicks joined by straight strokes, and on across the whole collage, level past its ends.
  const levelCurve = $derived.by(() => {
    if (!level) return '';
    const hover = level.drawing && levelHover && levelPointAt(levelHover) < 0 ? [levelHover] : [];
    const bend = levelShift([...level.points, ...hover]);
    if (!bend) return '';
    const box = quadsBounds(collage.nodes.map((n) => n.quad));
    const left = Math.min(bend.from, box?.minX ?? bend.from);
    const right = Math.max(bend.to, box?.maxX ?? bend.to);
    const steps = 160;
    const xs = Array.from({ length: steps + 1 }, (_, i) => left + ((right - left) * i) / steps);
    return [...new Set([...xs, bend.from, bend.to])]
      .sort((a, b) => a - b)
      .map((x) => `${x},${bend.level - bend.shift(x)}`)
      .join(' ');
  });

  // A click puts the next point down; a press on a point already there drags it instead, so a
  // double-click to finish does not add a second one.
  function onLevelDown(e) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const at = toCanvas(e);
    const i = levelPointAt(at);
    if (i < 0) level.points = [...level.points, at];
    else dragLevelPoint(i);
  }

  // A point of the line, drawn or done, follows the pointer until it is let go.
  function grabLevelPoint(e, i) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    dragLevelPoint(i);
  }

  function dragLevelPoint(i) {
    const move = (ev) => {
      level.points = level.points.map((p, j) => (j === i ? toCanvas(ev) : p));
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  // -- the cut -----------------------------------------------------------------------------
  // The frame drawn over the pane in screen pixels, so its handles keep their size however
  // close the canvas is: an edge or a corner follows the pointer, snapping to the pieces' sides
  // (Alt drags freely), and a drag inside carries the frame whole.
  const cutAt = $derived(
    cut?.editing && cut.frame
      ? { x: cam.x + cut.frame.x * scale, y: cam.y + cut.frame.y * scale, w: cut.frame.w * scale, h: cut.frame.h * scale }
      : null,
  );
  const CUT_SIDES = ['n', 'e', 's', 'w'];
  const CUT_CORNERS = ['nw', 'ne', 'se', 'sw'];

  function grabCut(e, handle) {
    if (e.button !== 0) return;
    e.preventDefault();
    e.stopPropagation();
    const start = { ...cut.frame };
    const [sx, sy] = toCanvas(e);
    const snaps = snapLines(collage.nodes);
    const move = (ev) => {
      const [x, y] = toCanvas(ev);
      cut.frame = dragCut(start, handle, [x - sx, y - sy], {
        min: CUT_MIN_SCREEN / scale, snaps: ev.altKey ? null : snaps, reach: CUT_SNAP_SCREEN / scale,
      });
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }

  /** Where a handle sits on the frame, screen pixels: its middle. */
  function cutHandleAt(handle, f) {
    const x = handle.includes('w') ? f.x : handle.includes('e') ? f.x + f.w : f.x + f.w / 2;
    const y = handle.includes('n') ? f.y : handle.includes('s') ? f.y + f.h : f.y + f.h / 2;
    return [x, y];
  }

  // Rotate the piece around its centroid by dragging the rotate handle around
  // the centre — the angle tracks the pointer. Pure quad math (composes w/ warp).
  function startRotate(e, node) {
    e.preventDefault();
    e.stopPropagation();
    selectedIds = [node.id];
    const c = quadCentroid(node.quad);
    const base = node.quad.map(([x, y]) => [x, y]);
    const [sx, sy] = toCanvas(e);
    const startAng = Math.atan2(sy - c[1], sx - c[0]);
    const move = (ev) => {
      const [mx, my] = toCanvas(ev);
      const ang = Math.atan2(my - c[1], mx - c[0]);
      node.quad = rotateQuad(base, ang - startAng, c);
    };
    const up = () => {
      window.removeEventListener('pointermove', move);
      window.removeEventListener('pointerup', up);
    };
    window.addEventListener('pointermove', move);
    window.addEventListener('pointerup', up);
  }
</script>

<svelte:window onkeydown={onKey} />

<!-- svelte-ignore a11y_no_static_element_interactions -->
<div
  class="wrap"
  class:checker={collage.transparent}
  class:drawing={level?.drawing}
  class:brushing={brush?.on}
  class:cutting={!!cutAt}
  bind:this={wrapEl}
  bind:clientWidth={availW}
  bind:clientHeight={availH}
  style:background={collage.transparent ? null : collage.background}
  onpointerdown={startPan}
  onmousedown={(e) => e.button === 1 && e.preventDefault()}
  onpointermove={moveRing}
  onpointerleave={() => (ring = null)}
  onwheel={onWheel}
>
  <div
    class="surface"
    style:width={`${cw}px`}
    style:height={`${ch}px`}
    style:transform={`translate(${cam.x}px, ${cam.y}px) scale(${scale})`}
  >
    <!-- The pieces, cut to the collage's frame once it has one: the frame keeps what the saved
         picture keeps, and a piece is drawn whole again as soon as the frame is drawn. -->
    <div
      class="pieces"
      class:cut={clipShown}
      style:left={clipShown ? `${clipShown.x}px` : null}
      style:top={clipShown ? `${clipShown.y}px` : null}
      style:width={clipShown ? `${clipShown.w}px` : null}
      style:height={clipShown ? `${clipShown.h}px` : null}
    >
      <div class="pieces-in" style:transform={clipShown ? `translate(${-clipShown.x}px, ${-clipShown.y}px)` : null}>
        {#each collage.nodes as node, i (node.id)}
          {@const box = boxOf(node)}
          {@const left = leftOut.get(node.id)}
          {#if !box.url}
            <!-- A piece whose file is gone keeps its place, so the layout still reads
                 and the analyst can see what to replace. One still rendering holds
                 its place the same way, without the warning. -->
            {@const mark = Math.max(16, Math.min(box.w, box.h) / 4)}
            <!-- svelte-ignore a11y_no_static_element_interactions -->
            <div
              class="node placeholder"
              class:missing={node.missing}
              class:selected={isSel(node.id)}
              style:width={`${box.w}px`}
              style:height={`${box.h}px`}
              style:transform={quadTransform(box.w, box.h, node.quad)}
              onpointerdown={(e) => (e.stopPropagation(), startMove(e, node))}
              title={node.missing ? "This piece's file is no longer in the case" : 'Loading this piece'}
            >
              {#if node.missing}
                <Icon name="alert" size={mark} />
              {:else}
                <span class="spinner" style:width={`${mark}px`} style:height={`${mark}px`} style:border-width={`${Math.max(2, mark / 10)}px`}></span>
              {/if}
            </div>
          {:else}
            <img
              class="node"
              class:selected={isSel(node.id)}
              class:ghost={node.ghost || movingIds.includes(node.id)}
              class:unstitched={!!left}
              src={box.url}
              alt="collage piece"
              title={left ? `Auto-stitch left it here. ${leftOutLine(left.why, left.mode)}` : null}
              style:width={`${box.w}px`}
              style:height={`${box.h}px`}
              style:transform={quadTransform(box.w, box.h, node.quad)}
              style:clip-path={node.ghost || movingIds.includes(node.id) ? null : seamClipPath(node, holes[i])}
              style:outline-width={left ? `${2 / scale}px` : null}
              draggable="false"
              onpointerdown={(e) => (e.stopPropagation(), startMove(e, node))}
              ondblclick={() => { if (brush?.on) return; selectedIds = [node.id]; requestCrop?.(node); }}
            />
            {#if node.exclude?.length}
              {#if brush?.on}
                <!-- what is painted out of its stitch, drawn on the piece only while the brush is out -->
                <svg
                  class="paint"
                  width={box.w}
                  height={box.h}
                  viewBox={`0 0 ${box.w} ${box.h}`}
                  style:transform={quadTransform(box.w, box.h, node.quad)}
                  aria-hidden="true"
                  data-testid="piece-paint"
                >
                  <g>
                    {#each strokesShown(node) as stroke, i (i)}
                      {#if stroke.points.length > 1}
                        <polyline points={stroke.points.map((p) => p.join(',')).join(' ')} stroke-width={stroke.width} />
                      {:else}
                        <circle cx={stroke.points[0][0]} cy={stroke.points[0][1]} r={stroke.width / 2} />
                      {/if}
                    {/each}
                  </g>
                </svg>
              {:else}
                <!-- a small mark says the piece holds some, and takes the brush up on it -->
                <button
                  class="ignored"
                  style:left={`${node.quad[0][0]}px`}
                  style:top={`${node.quad[0][1]}px`}
                  style:width={`${20 / scale}px`}
                  style:height={`${20 / scale}px`}
                  style:transform={`translate(${6 / scale}px, ${6 / scale}px)`}
                  onpointerdown={(e) => e.stopPropagation()}
                  onclick={() => { selectedIds = [node.id]; if (brush) brush.on = true; }}
                  aria-label="Areas left out of auto-stitch"
                  title="Areas left out of auto-stitch: paint or erase them"
                  data-testid="piece-ignored"
                >
                  <Icon name="brush" size={11 / scale} />
                </button>
              {/if}
            {/if}
          {/if}
        {/each}
      </div>
    </div>

    <!-- Over every piece: why a stitch left one where it was, and the piece in hand's handles. -->
    {#each collage.nodes as node (node.id)}
      {@const left = leftOut.get(node.id)}
      {#if left && boxOf(node).url}
        {@const words = leftOutWords(left.why, left.mode)}
        <!-- said on the piece itself: the outline alone reads as a selection -->
        <span
          class="left-out"
          style:left={`${node.quad[1][0]}px`}
          style:top={`${node.quad[1][1]}px`}
          style:font-size={`${11 / scale}px`}
          style:padding={`${2 / scale}px ${7 / scale}px`}
          style:gap={`${4 / scale}px`}
          style:transform={`translate(calc(-100% - ${12 / scale}px), ${12 / scale}px)`}
          data-testid="piece-left-out"
        >
          <Icon name="alert" size={11 / scale} />
          <span>{words.say}{#if words.more}<span class="more">: {words.more}</span>{/if}</span>
        </span>
      {/if}
      {#if node.id === soloId && !brush?.on}
        <!-- round corner handles: free perspective warp -->
        {#each node.quad as pt, i (i)}
          <button
            class="handle"
            style:left={`${pt[0]}px`}
            style:top={`${pt[1]}px`}
            style:width={`${16 / scale}px`}
            style:height={`${16 / scale}px`}
            onpointerdown={(e) => startWarp(e, node, i)}
            aria-label={`Warp corner ${i + 1}`}
          ></button>
        {/each}
        <!-- square side handles: resize (slide that edge, opposite edge fixed) -->
        {#each quadEdgeMidpoints(node.quad) as m (m.side)}
          <button
            class="side-handle"
            style:left={`${m.x}px`}
            style:top={`${m.y}px`}
            style:width={`${14 / scale}px`}
            style:height={`${14 / scale}px`}
            onpointerdown={(e) => startEdgeResize(e, node, m.side)}
            aria-label={`Resize side ${m.side + 1}`}
            title="Drag to resize this side"
          ></button>
        {/each}
        <!-- Anchor the knob/bar to the piece's *right edge* along its outward
             normal, so they follow the piece as it rotates and warps. -->
        {@const cen = quadCentroid(node.quad)}
        {@const rmx = (node.quad[1][0] + node.quad[2][0]) / 2}
        {@const rmy = (node.quad[1][1] + node.quad[2][1]) / 2}
        {@const dl = Math.hypot(rmx - cen[0], rmy - cen[1]) || 1}
        {@const ux = (rmx - cen[0]) / dl}
        {@const uy = (rmy - cen[1]) / dl}
        {@const stemAng = Math.atan2(uy, ux)}
        <!-- rotate bar on a short stem off the right edge, pointing outward -->
        <div
          class="rot-stem"
          style:left={`${rmx}px`}
          style:top={`${rmy}px`}
          style:width={`${24 / scale}px`}
          style:height={`${1.5 / scale}px`}
          style:transform={`translateX(${-0.75 / scale}px) rotate(${stemAng}rad)`}
        ></div>
        <button
          class="rot-handle"
          style:left={`${rmx + ux * (24 / scale)}px`}
          style:top={`${rmy + uy * (24 / scale)}px`}
          style:width={`${20 / scale}px`}
          style:height={`${20 / scale}px`}
          onpointerdown={(e) => startRotate(e, node)}
          aria-label="Rotate piece"
          title="Drag to rotate"
        >
          <Icon name="reset" size={13 / scale} />
        </button>
        <!-- ghost preview + one-step stacking order. Anchored off the *bottom*
             edge (opposite the rotate knob) so the two never overlap however the
             piece is turned. Front/Back-all live in the right panel. -->
        {@const bmx = (node.quad[2][0] + node.quad[3][0]) / 2}
        {@const bmy = (node.quad[2][1] + node.quad[3][1]) / 2}
        {@const bdl = Math.hypot(bmx - cen[0], bmy - cen[1]) || 1}
        {@const bux = (bmx - cen[0]) / bdl}
        {@const buy = (bmy - cen[1]) / bdl}
        <div
          class="toolbar"
          style:left={`${bmx + bux * (34 / scale)}px`}
          style:top={`${bmy + buy * (34 / scale)}px`}
          style:gap={`${5 / scale}px`}
          style:padding={`${4 / scale}px ${5 / scale}px`}
        >
          <button
            class="tbtn"
            class:on={node.ghost}
            style:width={`${28 / scale}px`}
            style:height={`${28 / scale}px`}
            onpointerdown={(e) => e.stopPropagation()}
            onclick={() => (node.ghost = !node.ghost)}
            aria-label="Toggle piece transparency"
            title="Fade this piece while aligning; not exported"
          >
            <Icon name="ghost" size={15 / scale} />
          </button>
          <button
            class="tbtn z-up"
            style:width={`${28 / scale}px`}
            style:height={`${28 / scale}px`}
            onpointerdown={(e) => e.stopPropagation()}
            onclick={() => stepZ(node, 1)}
            aria-label="Bring forward one step"
            title="Bring forward (one step)"
          >
            <Icon name="chevronDown" size={15 / scale} />
          </button>
          <button
            class="tbtn"
            style:width={`${28 / scale}px`}
            style:height={`${28 / scale}px`}
            onpointerdown={(e) => e.stopPropagation()}
            onclick={() => stepZ(node, -1)}
            aria-label="Send back one step"
            title="Send back (one step)"
          >
            <Icon name="chevronDown" size={15 / scale} />
          </button>
        </div>
      {/if}
    {/each}

    {#if shownBox}
      <!-- what the saved picture holds: the pieces within the frame -->
      <div
        class="cut-mark"
        style:left={`${shownBox.minX}px`}
        style:top={`${shownBox.minY}px`}
        style:width={`${shownBox.width}px`}
        style:height={`${shownBox.height}px`}
        style:border-width={`${1 / scale}px`}
        aria-hidden="true"
      ></div>
    {/if}

    <!-- Block frame for a multi-piece selection: one axis-aligned box around the
         lot, with corner handles that scale it and a knob that turns it — all
         about the box's centre, so the pieces hold their relative places. The
         box itself never listens, so the pieces under it stay clickable. -->
    {#if level && level.points.length}
      <svg class="level-line" width={cw} height={ch} viewBox={`0 0 ${cw} ${ch}`} aria-hidden="true">
        {#if levelCurve}<polyline points={levelCurve} vector-effect="non-scaling-stroke" />{/if}
        {#each level.points as [x, y], i (i)}
          <circle cx={x} cy={y} r={5 / scale} vector-effect="non-scaling-stroke" />
          {#if !level.drawing}
            <!-- svelte-ignore a11y_no_static_element_interactions -->
            <circle class="grab" cx={x} cy={y} r={LEVEL_GRAB / scale} onpointerdown={(e) => grabLevelPoint(e, i)} />
          {/if}
        {/each}
      </svg>
    {/if}
    {#if groupBox}
      <div
        class="group-box"
        style:left={`${groupBox.minX}px`}
        style:top={`${groupBox.minY}px`}
        style:width={`${groupBox.width}px`}
        style:height={`${groupBox.height}px`}
        style:border-width={`${1.5 / scale}px`}
      ></div>
      {#each [[groupBox.minX, groupBox.minY], [groupBox.maxX, groupBox.minY], [groupBox.maxX, groupBox.maxY], [groupBox.minX, groupBox.maxY]] as corner, i (i)}
        <button
          class="side-handle"
          style:left={`${corner[0]}px`}
          style:top={`${corner[1]}px`}
          style:width={`${14 / scale}px`}
          style:height={`${14 / scale}px`}
          onpointerdown={startGroupResize}
          aria-label="Resize the selected block"
          title="Drag to resize the whole selection"
        ></button>
      {/each}
      <!-- rotate knob on a stem off the block's right edge (mirrors the per-piece one) -->
      <div
        class="rot-stem"
        style:left={`${groupBox.maxX}px`}
        style:top={`${groupBox.center[1]}px`}
        style:width={`${24 / scale}px`}
        style:height={`${1.5 / scale}px`}
        style:transform={`translateY(${-0.75 / scale}px)`}
      ></div>
      <button
        class="rot-handle"
        style:left={`${groupBox.maxX + 24 / scale}px`}
        style:top={`${groupBox.center[1]}px`}
        style:width={`${20 / scale}px`}
        style:height={`${20 / scale}px`}
        onpointerdown={startGroupRotate}
        aria-label="Rotate the selected block"
        title="Drag to rotate the whole selection"
      >
        <Icon name="reset" size={13 / scale} />
      </button>
    {/if}
  </div>

  {#if level?.drawing}
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      class="level-catch"
      class:on-point={levelHover && levelPointAt(levelHover) >= 0}
      onpointerdown={onLevelDown}
      onpointermove={(e) => (levelHover = toCanvas(e))}
      onpointerleave={() => (levelHover = null)}
      ondblclick={() => (level.drawing = false)}
    ></div>
  {/if}

  {#if cutAt}
    <!-- The frame being drawn, in screen pixels: what lies outside is dimmed, the pieces whole
         under it. A press outside pans, as the background does. -->
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div class="cut-layer" onpointerdown={startPan} data-testid="cut-frame">
      <svg class="cut-shade" aria-hidden="true">
        <path
          fill-rule="evenodd"
          d={`M-99999 -99999H99999V99999H-99999Z M${cutAt.x} ${cutAt.y}h${cutAt.w}v${cutAt.h}h${-cutAt.w}Z`}
        />
        <rect class="cut-line" x={cutAt.x} y={cutAt.y} width={cutAt.w} height={cutAt.h} />
        {#each [1, 2] as k (k)}
          <line class="cut-third" x1={cutAt.x + (cutAt.w * k) / 3} y1={cutAt.y} x2={cutAt.x + (cutAt.w * k) / 3} y2={cutAt.y + cutAt.h} />
          <line class="cut-third" x1={cutAt.x} y1={cutAt.y + (cutAt.h * k) / 3} x2={cutAt.x + cutAt.w} y2={cutAt.y + (cutAt.h * k) / 3} />
        {/each}
      </svg>
      <!-- svelte-ignore a11y_no_static_element_interactions -->
      <div
        class="cut-inside"
        style:left={`${cutAt.x}px`}
        style:top={`${cutAt.y}px`}
        style:width={`${cutAt.w}px`}
        style:height={`${cutAt.h}px`}
        onpointerdown={(e) => grabCut(e, 'move')}
      ></div>
      {#each CUT_SIDES as side (side)}
        {@const [hx, hy] = cutHandleAt(side, cutAt)}
        {@const across = side === 'n' || side === 's'}
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div
          class="cut-side"
          class:across
          style:left={`${across ? cutAt.x : hx}px`}
          style:top={`${across ? hy : cutAt.y}px`}
          style:width={across ? `${cutAt.w}px` : null}
          style:height={across ? null : `${cutAt.h}px`}
          onpointerdown={(e) => grabCut(e, side)}
          data-handle={side}
        >
          <span class="cut-grip" style:left={across ? `${cutAt.w / 2}px` : null} style:top={across ? null : `${cutAt.h / 2}px`}></span>
        </div>
      {/each}
      {#each CUT_CORNERS as corner (corner)}
        {@const [hx, hy] = cutHandleAt(corner, cutAt)}
        <!-- svelte-ignore a11y_no_static_element_interactions -->
        <div class={`cut-corner ${corner}`} style:left={`${hx}px`} style:top={`${hy}px`} onpointerdown={(e) => grabCut(e, corner)} data-handle={corner}></div>
      {/each}
    </div>
  {/if}

  {#if brush?.on && ring}
    <div
      class="brush-ring"
      class:erase={ring.erase}
      style:left={`${ring.x}px`}
      style:top={`${ring.y}px`}
      style:width={`${brush.size}px`}
      style:height={`${brush.size}px`}
      aria-hidden="true"
    ></div>
  {/if}

  {#if brush?.on}
    <div class="view-hint level-cue brush-cue" role="status">
      <p class="cue-say">
        <span class="level-dot brush-dot" aria-hidden="true"></span>
        Paint over what moves or was laid over the picture, such as people, vehicles or a watermark. Auto-stitch does not match there.
      </p>
      <p>Alt erases · [ and ] change the size · Esc ends · never in the saved picture</p>
    </div>
  {:else if cutAt}
    <div class="view-hint level-cue cut-cue" role="status">
      <p class="cue-say">
        <span class="level-dot cut-dot" aria-hidden="true"></span>
        Drag an edge or a corner to frame what the saved picture keeps. Every piece stays whole.
      </p>
      <p>drag inside to move it · edges snap to the pieces, Alt drags freely · Enter applies · Esc cancels</p>
    </div>
  {:else if level?.drawing}
    <!-- What to click while the line is drawn, in the corner the keys are said in. -->
    <div class="view-hint level-cue" role="status">
      <p class="cue-say">
        <span class="level-dot" aria-hidden="true"></span>
        Click point by point along something level that crosses the view, such as a shore or a field's far edge.
      </p>
      <p>drag a point to move it · {shortcut('Ctrl+Z')} takes the last one back · double-click or Enter ends</p>
    </div>
  {:else if collage.nodes.length}
    <div class="view-hint">
      wheel or pinch to zoom · drag to pan · click a piece to move it · {shortcut('Ctrl+A')} selects all · shift-click adds · arrows nudge · pull corners to warp
    </div>
  {/if}
</div>

<style>
  .wrap {
    position: relative;
    flex: 1;
    width: 100%;
    height: 100%;
    display: flex;
    align-items: flex-start;
    justify-content: flex-start;
    overflow: hidden;
  }
  .surface {
    position: relative;
    transform-origin: 0 0;
    flex-shrink: 0;
  }
  .level-line {
    position: absolute;
    inset: 0;
    overflow: visible;
    pointer-events: none;
    z-index: 5;
  }
  .level-line polyline {
    fill: none;
    stroke: #ffcc00;
    stroke-width: 3;
  }
  .level-line circle {
    fill: #ffcc00;
    stroke: #12141c;
    stroke-width: 1;
  }
  .level-line circle.grab {
    fill: transparent;
    stroke: none;
    pointer-events: all;
    cursor: grab;
  }
  .level-catch {
    position: absolute;
    inset: 0;
    z-index: 6;
    cursor: crosshair;
  }
  .level-catch.on-point {
    cursor: grab;
  }
  /* The working area fills the whole pane (no boxed canvas): a checkerboard
     across it signals the transparent alpha that will be exported. */
  .wrap.checker {
    background-color: #2a2f3a;
    background-image:
      linear-gradient(45deg, rgba(255, 255, 255, 0.07) 25%, transparent 25%, transparent 75%, rgba(255, 255, 255, 0.07) 75%),
      linear-gradient(45deg, rgba(255, 255, 255, 0.07) 25%, transparent 25%, transparent 75%, rgba(255, 255, 255, 0.07) 75%);
    background-size: 24px 24px;
    background-position: 0 0, 12px 12px;
  }
  .node {
    position: absolute;
    top: 0;
    left: 0;
    /* size is driven by explicit width/height + matrix3d warp; the global
       `img { max-width: 100% }` would shrink oversized frames below their
       box and push the warp handles outside the image. */
    max-width: none;
    transform-origin: 0 0;
    cursor: move;
    user-select: none;
    outline: 1px solid transparent;
  }
  .node.placeholder {
    display: flex;
    align-items: center;
    justify-content: center;
    background: var(--bg-2);
  }
  .node.missing {
    background: repeating-linear-gradient(45deg, var(--bg-2), var(--bg-2) 10px, var(--bg-3) 10px, var(--bg-3) 20px);
    border: 1px dashed var(--warn);
    color: var(--warn);
  }
  .spinner {
    border: 2px solid var(--border);
    border-top-color: var(--accent);
    border-radius: 50%;
    animation: spin 0.8s linear infinite;
  }
  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }
  .node.selected {
    outline: 1px dashed var(--accent);
  }
  .node.ghost {
    opacity: 0.55;
  }
  /* Left where it was by the last auto-stitch, until moved. */
  .node.unstitched {
    outline-style: solid;
    outline-color: var(--warn);
  }
  .left-out {
    position: absolute;
    display: inline-flex;
    align-items: center;
    border-radius: 999px;
    background: rgba(22, 22, 22, 0.9);
    color: var(--warn);
    font-weight: 600;
    line-height: 1.3;
    white-space: nowrap;
    pointer-events: none;
  }
  .left-out .more {
    color: rgba(255, 255, 255, 0.72);
    font-weight: 400;
  }
  /* The pieces' own layer: at the canvas's corner, holding nothing of its own, until a cut
     frames it and hides what lies outside. */
  .pieces {
    position: absolute;
    left: 0;
    top: 0;
    width: 0;
    height: 0;
  }
  .pieces.cut {
    overflow: hidden;
  }
  .pieces-in {
    position: absolute;
    left: 0;
    top: 0;
  }
  /* What the saved picture holds, once cut: a hairline round it. */
  .cut-mark {
    position: absolute;
    box-sizing: border-box;
    border-style: solid;
    border-color: color-mix(in srgb, var(--accent) 70%, transparent);
    pointer-events: none;
  }
  /* Drawing the cut: the pane takes the frame's colour at its edge, the outside dims. */
  .wrap.cutting {
    box-shadow: inset 0 0 0 2px color-mix(in srgb, var(--accent) 70%, transparent);
  }
  .cut-layer {
    position: absolute;
    inset: 0;
    z-index: 6;
    overflow: hidden;
    cursor: grab;
  }
  .cut-shade {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    pointer-events: none;
  }
  .cut-shade path {
    fill: rgba(8, 10, 14, 0.62);
  }
  .cut-line {
    fill: none;
    stroke: var(--accent);
    stroke-width: 1.5;
  }
  .cut-third {
    stroke: rgba(255, 255, 255, 0.22);
    stroke-width: 1;
  }
  .cut-inside {
    position: absolute;
    cursor: move;
  }
  /* An edge is held anywhere along it, a grip in its middle showing where. */
  .cut-side {
    position: absolute;
    width: 14px;
    height: 14px;
    transform: translate(-50%, -50%);
    cursor: ew-resize;
    touch-action: none;
  }
  .cut-side.across {
    transform: translateY(-50%);
    cursor: ns-resize;
  }
  .cut-side:not(.across) {
    transform: translateX(-50%);
  }
  .cut-grip {
    position: absolute;
    left: 50%;
    top: 50%;
    width: 4px;
    height: 22px;
    border-radius: 2px;
    background: #fff;
    box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.55);
    transform: translate(-50%, -50%);
  }
  .cut-side.across .cut-grip {
    width: 22px;
    height: 4px;
  }
  /* A corner is held round its point, its bracket drawn along the frame's two edges. */
  .cut-corner {
    position: absolute;
    width: 24px;
    height: 24px;
    transform: translate(-50%, -50%);
    touch-action: none;
  }
  .cut-corner::before {
    content: '';
    position: absolute;
    width: 16px;
    height: 16px;
    border: 0 solid #fff;
    filter: drop-shadow(0 0 1px rgba(0, 0, 0, 0.85));
  }
  .cut-corner.nw,
  .cut-corner.se {
    cursor: nwse-resize;
  }
  .cut-corner.ne,
  .cut-corner.sw {
    cursor: nesw-resize;
  }
  .cut-corner.nw::before {
    left: 50%;
    top: 50%;
    border-width: 3px 0 0 3px;
    transform: translate(-1.5px, -1.5px);
  }
  .cut-corner.ne::before {
    right: 50%;
    top: 50%;
    border-width: 3px 3px 0 0;
    transform: translate(1.5px, -1.5px);
  }
  .cut-corner.se::before {
    right: 50%;
    bottom: 50%;
    border-width: 0 3px 3px 0;
    transform: translate(1.5px, 1.5px);
  }
  .cut-corner.sw::before {
    left: 50%;
    bottom: 50%;
    border-width: 0 0 3px 3px;
    transform: translate(-1.5px, 1.5px);
  }
  .cut-cue {
    border-color: color-mix(in srgb, var(--accent) 55%, transparent);
  }
  .level-dot.cut-dot {
    background: var(--accent);
  }
  .wrap.brushing .node {
    cursor: none;
  }
  /* What a piece keeps out of its stitch: one wash of the brush's colour, however the
     strokes cross. */
  .paint {
    position: absolute;
    top: 0;
    left: 0;
    transform-origin: 0 0;
    overflow: hidden;
    pointer-events: none;
  }
  .paint g {
    opacity: 0.45;
  }
  .paint polyline {
    fill: none;
    stroke: #ff3b30;
    stroke-linecap: round;
    stroke-linejoin: round;
  }
  .paint circle {
    fill: #ff3b30;
  }
  .ignored {
    position: absolute;
    display: grid;
    place-items: center;
    padding: 0;
    border-radius: 50%;
    background: rgba(22, 22, 22, 0.88);
    color: #ff6b61;
    border: 1px solid rgba(255, 107, 97, 0.7);
    cursor: pointer;
  }
  .ignored:hover {
    background: rgba(40, 22, 22, 0.95);
  }
  .brush-ring {
    position: absolute;
    z-index: 8;
    border-radius: 50%;
    border: 1.5px solid #ff3b30;
    background: rgba(255, 59, 48, 0.12);
    box-shadow: 0 0 0 1px rgba(0, 0, 0, 0.45);
    transform: translate(-50%, -50%);
    pointer-events: none;
  }
  .brush-ring.erase {
    border-color: #f3f3f3;
    border-style: dashed;
    background: rgba(255, 255, 255, 0.08);
  }
  .wrap.brushing {
    box-shadow: inset 0 0 0 2px rgba(255, 59, 48, 0.55);
  }
  .brush-cue {
    border-color: rgba(255, 59, 48, 0.5);
  }
  .level-dot.brush-dot {
    background: #ff3b30;
  }
  /* Frame around a multi-piece selection. Never listens — the pieces it spans
     (and their own handles) must stay clickable through it. */
  .group-box {
    position: absolute;
    border-style: dashed;
    border-color: var(--accent);
    pointer-events: none;
  }
  .tbtn.on {
    background: var(--bg-3);
  }
  /* The keys of the canvas, quiet in its corner; never in the way of a click. */
  .view-hint {
    position: absolute;
    right: 10px;
    bottom: 10px;
    max-width: calc(100% - 20px);
    padding: 3px 8px;
    border-radius: var(--r-md);
    background: rgba(18, 18, 18, 0.78);
    color: rgba(255, 255, 255, 0.62);
    font-size: 11px;
    line-height: 1.4;
    pointer-events: none;
    user-select: none;
    z-index: 7;
  }
  /* Drawing the level line: the pane takes the line's colour at its edge, and says what to click. */
  .wrap.drawing {
    box-shadow: inset 0 0 0 2px rgba(255, 204, 0, 0.7);
  }
  .level-cue {
    display: flex;
    flex-direction: column;
    gap: 3px;
    max-width: min(460px, calc(100% - 20px));
    padding: 7px 11px;
    border: 1px solid rgba(255, 204, 0, 0.5);
    background: rgba(18, 18, 18, 0.9);
  }
  .level-cue p {
    margin: 0;
  }
  .cue-say {
    display: flex;
    align-items: baseline;
    gap: 7px;
    color: #f3f3f3;
    font-size: var(--fs-xs);
  }
  .level-dot {
    flex: none;
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #ffcc00;
    transform: translateY(-1px);
  }
  .handle {
    position: absolute;
    transform: translate(-50%, -50%);
    border-radius: 50%;
    background: var(--accent);
    border: 2px solid #10141c;
    cursor: grab;
    padding: 0;
    touch-action: none;
  }
  .toolbar {
    position: absolute;
    transform: translate(-50%, -50%);
    display: flex;
    align-items: center;
    border-radius: var(--r-md);
    background: rgba(22, 22, 22, 0.92);
    border: 1px solid var(--accent);
    box-shadow: var(--shadow-2);
    touch-action: none;
  }
  .tbtn {
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    background: transparent;
    color: var(--accent);
    border: none;
    padding: 0;
    touch-action: none;
  }
  .tbtn:hover {
    background: rgba(255, 255, 255, 0.09);
  }
  .tbtn.z-up :global(svg) {
    transform: rotate(180deg);
  }
  /* Square side handles resize; round corner handles warp. */
  .side-handle {
    position: absolute;
    transform: translate(-50%, -50%);
    border-radius: 2px;
    background: var(--accent);
    border: 2px solid #10141c;
    cursor: nesw-resize;
    padding: 0;
    touch-action: none;
  }
  .rot-stem {
    position: absolute;
    transform-origin: 0 0;
    background: var(--accent);
    pointer-events: none;
  }
  .rot-handle {
    position: absolute;
    transform: translate(-50%, -50%);
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    background: rgba(22, 22, 22, 0.92);
    color: var(--accent);
    border: 1px solid var(--accent);
    cursor: grab;
    padding: 0;
    touch-action: none;
  }
  .rot-handle:hover {
    background: rgba(255, 255, 255, 0.09);
  }
</style>
